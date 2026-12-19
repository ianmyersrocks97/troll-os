"""W08a/W09a MS3 Compounding Cycle & Multi-Arm Trial Harness (Spec v4 §4.1-4.5, §7.1 MS3).

Charter & Spec enforcement (U15, U20, T11, T38, T40, T46, T47, T53, D10, M3):
- MS3 protocol: one demonstrated compounding cycle with a null comparison and an unseen reuse;
  a valid no-gain result completes honestly without counting as improvement.
- Zero LLM calls (model_calls == 0), zero third-party numeric/ML dependencies, pure stdlib + Ed25519
  verification (identical behavior on Windows Python 3.11 and Debian 13 Python 3.13).
- Sealed unseen split: deterministically partitions cases by source_group using
  SHA-256(domain + "\\0" + source_group + "\\0" + case_id) so source_group leakage across
  dev/unseen_holdout is impossible, and seals unseen_holdout with SHA-256 so tampering fails
  closed with PermissionError.
- Deterministic 3-arm evaluation on the exact same sealed unseen holdout:
  1) null_arm (raw/identity baseline, cost_usd=0.0)
  2) incumbent_arm (currently active zero-model deterministic recipe)
  3) candidate_arm (proposed/learned JSON-serializable deterministic recipe; zero eval/exec/pickle)
- T53 DRM origin boundary via trial_comparator.enforce_mode_activity: dream->duty or DRM->duty
  refuses promotion and preserves the DRM marker.
- Calls trial_comparator.compare_against_null_arm so any pass-rate, per-case, cost, or latency
  regression blocks promotion.
- Durable SQLite WAL store (v4_compounding.sqlite, synchronous=FULL, BEGIN IMMEDIATE,
  busy_timeout=30000, assert_local_sqlite_path, symlink/junction refusal).
- Never auto-promotes: promotion requires an explicit D10 Ed25519 user-signed grant over
  DOMAIN_COMPOUNDING_PROMOTE binding trial_id + receipt_sha256 (rejects forged, store-key,
  wrong-domain, expired, mismatched, and replayed grants).
"""
from __future__ import annotations

import calendar
import hashlib
import hmac
import json
import math
import os
import re
import sqlite3
import stat
import string
import time
import unicodedata
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Sequence

try:
    from .trial_comparator import (
        VALID_ACTIVITIES,
        compare_against_null_arm,
        enforce_mode_activity,
    )
except ImportError:  # pragma: no cover - top-level import fallback
    from trial_comparator import (  # type: ignore
        VALID_ACTIVITIES,
        compare_against_null_arm,
        enforce_mode_activity,
    )

try:
    from ..v4_governance.sqlite_ledger import assert_local_sqlite_path
    from ..v4_governance.trust_ladder import (
        BadSignatureError,
        DOMAIN_EPISODE,
        DOMAIN_STORE_WRITE,
        DOMAIN_USER_GRANT,
        Ed25519Signer,
        Ed25519Verifier,
        StoreWriteRejected,
        canonical_bytes,
    )
except ImportError:  # pragma: no cover - fallback when package parent is not set
    from scaffold.v4_governance.sqlite_ledger import assert_local_sqlite_path
    from scaffold.v4_governance.trust_ladder import (
        BadSignatureError,
        DOMAIN_EPISODE,
        DOMAIN_STORE_WRITE,
        DOMAIN_USER_GRANT,
        Ed25519Signer,
        Ed25519Verifier,
        StoreWriteRejected,
        canonical_bytes,
    )

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

DEFAULT_DB_NAME = "v4_compounding.sqlite"
DEFAULT_BUSY_TIMEOUT_MS = 30_000
MAX_GRANT_TTL_S = 86_400
MAX_GRANT_CLOCK_SKEW_S = 60
MAX_TEXT_LEN = 4096
MAX_LOOKUP_ENTRIES = 256
MAX_CASES = 10_000

VERDICT_PROMOTE_PROPOSED = "PROMOTE_PROPOSED"
VERDICT_COMPLETED_NO_GAIN = "COMPLETED_NO_GAIN"
VERDICT_REJECTED_REGRESSION = "REJECTED_REGRESSION"
VALID_VERDICTS: tuple[str, ...] = (
    VERDICT_PROMOTE_PROPOSED,
    VERDICT_COMPLETED_NO_GAIN,
    VERDICT_REJECTED_REGRESSION,
)

# Domain-separated Ed25519 grant domain (distinct from store-write, user-grant, episode).
DOMAIN_COMPOUNDING_PROMOTE = b"hive.v4.compounding-promote\x00"
# Domain-separated store HMAC domain for persisted trial receipt authentication.
DOMAIN_COMPOUNDING_RECEIPT = b"hive.v4.compounding-receipt-v1\x00"
assert DOMAIN_COMPOUNDING_PROMOTE not in (
    DOMAIN_STORE_WRITE,
    DOMAIN_USER_GRANT,
    DOMAIN_EPISODE,
    DOMAIN_COMPOUNDING_RECEIPT,
)
assert DOMAIN_COMPOUNDING_RECEIPT not in (
    DOMAIN_STORE_WRITE,
    DOMAIN_USER_GRANT,
    DOMAIN_EPISODE,
    DOMAIN_COMPOUNDING_PROMOTE,
)

_CANONICAL_SIG_HEX_RE = re.compile(r"[0-9a-f]{128}")
_CANONICAL_HEX64_RE = re.compile(r"[0-9a-f]{64}")
_DOMAIN_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_DEFAULT_TWIN_SALT = b"hive.v4.unseen-twin-v1\x00"

_GRANT_PAYLOAD_KEYS: tuple[str, ...] = (
    "op",
    "trial_id",
    "receipt_sha256",
    "issued_at",
    "expires_at",
)
_GRANT_ALL_KEYS: frozenset[str] = frozenset((*_GRANT_PAYLOAD_KEYS, "sig_hex"))


class CompoundingRefused(PermissionError):
    """Operation refused by M3 actor/guest check, holdout seal check, T53 policy, or link guard."""


class CompoundingTamperError(CompoundingRefused):
    """Persisted compounding trial receipt failed SHA-256 or store-key HMAC verification."""


class SealedSplitError(ValueError):
    """Dev/unseen split violated case_id normalization, uniqueness, or content disjointness."""


class CompoundingGrantError(StoreWriteRejected):
    """D10 Ed25519 promotion grant is missing, malformed, forged, wrong-domain, expired, or replayed."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_finite_number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def _path_or_ancestor_is_link(path: Path) -> Path | None:
    """Return the first symlink or Windows junction/reparse point in path or any ancestor."""
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    for p in (path, *path.parents):
        if os.path.islink(p):
            return p
        try:
            st = os.lstat(p)
        except FileNotFoundError:
            continue
        except OSError:
            return p
        is_reparse = bool(
            stat.S_ISLNK(st.st_mode)
            or (getattr(st, "st_file_attributes", 0) & reparse_attr)
        )
        if is_reparse:
            return p
    return None


def _reject_links(path: Path) -> None:
    """Fail closed on symlinks, Windows junctions/reparse points, and directory targets."""
    link = _path_or_ancestor_is_link(path)
    if link is not None:
        raise CompoundingRefused(f"symlink/junction refused: {link}")
    if path.exists() and path.is_dir():
        raise ValueError(f"db_path points to a directory: {path}")


# --------------------------------------------------------------------------- deterministic recipes
_MONTHS: dict[str, int] = {
    **{n.lower(): i for i, n in enumerate(calendar.month_name) if n},
    **{n.lower(): i for i, n in enumerate(calendar.month_abbr) if n},
}
_NUM_DATE_RE = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})")
_YMD_DATE_RE = re.compile(r"(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})")
_MDY_NAME_RE = re.compile(r"([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})")
_DMY_NAME_RE = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})")
_PUNCT_EDGE = string.punctuation + " \t\r\n"

BOOL_OPS: tuple[str, ...] = (
    "nfkc",
    "strip",
    "collapse_ws",
    "strip_punct",
    "thousands",
    "digits_only",
    "underscore",
)
RECIPE_CHOICES: dict[str, tuple[Any, ...]] = {
    **{op: (False, True) for op in BOOL_OPS},
    "date": ("none", "mdy", "dmy"),
    "case": ("none", "lower", "upper", "title"),
}
IDENTITY_PARAMS: dict[str, Any] = {
    **{op: False for op in BOOL_OPS},
    "date": "none",
    "case": "none",
}


def _iso_date(year: int, month: int, day: int, fallback: str) -> str:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return fallback


def _to_iso_date(text: str, order: str) -> str:
    t = text.strip()
    if m := _YMD_DATE_RE.fullmatch(t):
        return _iso_date(int(m[1]), int(m[2]), int(m[3]), text)
    if m := _NUM_DATE_RE.fullmatch(t):
        a, b, y = int(m[1]), int(m[2]), int(m[3])
        return _iso_date(y, a, b, text) if order == "mdy" else _iso_date(y, b, a, text)
    if (m := _MDY_NAME_RE.fullmatch(t)) and m[1].lower() in _MONTHS:
        return _iso_date(int(m[3]), _MONTHS[m[1].lower()], int(m[2]), text)
    if (m := _DMY_NAME_RE.fullmatch(t)) and m[2].lower() in _MONTHS:
        return _iso_date(int(m[3]), _MONTHS[m[2].lower()], int(m[1]), text)
    return text


def _title_case(text: str) -> str:
    return re.sub(r"\S+", lambda m: m.group(0)[:1].upper() + m.group(0)[1:].lower(), text)


@dataclass(frozen=True)
class TransformRecipe:
    """Pure JSON-serializable deterministic text/normalization recipe (zero eval/exec/pickle)."""

    params: Mapping[str, Any] = field(default_factory=lambda: dict(IDENTITY_PARAMS))
    lookup: Mapping[str, str] = field(default_factory=dict)
    recipe_id: str = "identity"
    cost_usd: float = 0.0
    latency_s: float = 0.0

    def __post_init__(self) -> None:
        if not isinstance(self.params, Mapping):
            raise ValueError("recipe params must be a mapping")
        full: dict[str, Any] = dict(IDENTITY_PARAMS)
        for k, v in self.params.items():
            if k not in RECIPE_CHOICES:
                raise ValueError(f"unknown recipe parameter: {k!r}")
            if isinstance(v, bool) != isinstance(RECIPE_CHOICES[k][0], bool):
                raise ValueError(f"invalid type for recipe parameter {k}={v!r}")
            if v not in RECIPE_CHOICES[k]:
                raise ValueError(f"invalid value for recipe parameter {k}={v!r}")
            full[k] = v

        if not isinstance(self.lookup, Mapping):
            raise ValueError("recipe lookup must be a mapping")
        if len(self.lookup) > MAX_LOOKUP_ENTRIES:
            raise ValueError(f"recipe lookup exceeds max {MAX_LOOKUP_ENTRIES} entries")
        clean_lookup: dict[str, str] = {}
        for lk, lv in sorted(self.lookup.items()):
            if not isinstance(lk, str) or not isinstance(lv, str):
                raise ValueError("recipe lookup keys and values must be strings")
            if len(lk) > MAX_TEXT_LEN or len(lv) > MAX_TEXT_LEN:
                raise ValueError("recipe lookup string exceeds maximum length")
            clean_lookup[lk] = lv

        if not isinstance(self.recipe_id, str) or not self.recipe_id.strip():
            raise ValueError("recipe_id must be a non-empty string")
        if not _is_finite_number(self.cost_usd) or float(self.cost_usd) < 0.0:
            raise ValueError(f"cost_usd must be finite and >= 0, got {self.cost_usd!r}")
        if not _is_finite_number(self.latency_s) or float(self.latency_s) < 0.0:
            raise ValueError(f"latency_s must be finite and >= 0, got {self.latency_s!r}")

        object.__setattr__(self, "params", full)
        object.__setattr__(self, "lookup", clean_lookup)
        object.__setattr__(self, "recipe_id", self.recipe_id.strip())
        object.__setattr__(self, "cost_usd", float(self.cost_usd))
        object.__setattr__(self, "latency_s", float(self.latency_s))

    def apply(self, text: str) -> str:
        if not isinstance(text, str):
            raise ValueError("input text must be str")
        p = self.params
        out = text
        if self.lookup:
            out = re.sub(r"\S+", lambda m: self.lookup.get(m.group(0), m.group(0)), out)
        if p["nfkc"]:
            out = unicodedata.normalize("NFKC", out)
        if p["strip"]:
            out = out.strip()
        if p["collapse_ws"]:
            out = re.sub(r"\s+", " ", out)
        if p["strip_punct"]:
            out = out.strip(_PUNCT_EDGE)
        if p["thousands"]:
            out = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", out)
        if p["date"] != "none":
            out = _to_iso_date(out, p["date"])
        if p["digits_only"]:
            out = "".join(ch for ch in out if ch.isdigit())
        case_mode = p["case"]
        if case_mode == "lower":
            out = out.lower()
        elif case_mode == "upper":
            out = out.upper()
        elif case_mode == "title":
            out = _title_case(out)
        if p["underscore"]:
            out = re.sub(r"\s+", "_", out.strip())
        return out

    def complexity(self) -> int:
        p = self.params
        return (
            sum(1 for op in BOOL_OPS if p[op])
            + (1 if p["date"] != "none" else 0)
            + (1 if p["case"] != "none" else 0)
            + (1 if self.lookup else 0)
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "recipe_id": self.recipe_id,
            "params": dict(self.params),
            "lookup": dict(self.lookup),
            "cost_usd": self.cost_usd,
            "latency_s": self.latency_s,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True)

    @classmethod
    def coerce(cls, raw: Any, *, default_id: str = "recipe") -> "TransformRecipe":
        if raw is None:
            return cls(recipe_id=default_id)
        if isinstance(raw, cls):
            return raw
        if isinstance(raw, Mapping):
            allowed_keys = {"params", "lookup", "recipe_id", "cost_usd", "latency_s"}
            unknown = set(raw.keys()) - allowed_keys
            if unknown:
                raise ValueError(f"unknown recipe fields: {sorted(unknown)}")
            raw_recipe_id = raw["recipe_id"] if "recipe_id" in raw else default_id
            if not isinstance(raw_recipe_id, str) or not raw_recipe_id.strip():
                raise ValueError("recipe_id must be a non-empty string")
            return cls(
                params=raw.get("params", IDENTITY_PARAMS),
                lookup=raw.get("lookup", {}),
                recipe_id=raw_recipe_id,
                cost_usd=raw.get("cost_usd", 0.0),
                latency_s=raw.get("latency_s", 0.0),
            )
        raise TypeError(f"recipe must be TransformRecipe, mapping, or None; got {type(raw).__name__}")

    @classmethod
    def from_json(cls, text: str) -> "TransformRecipe":
        raw = json.loads(text)
        return cls.coerce(raw)

    @property
    def sha256(self) -> str:
        return _sha256_bytes(self.to_json().encode("utf-8"))


NULL_ARM_RECIPE = TransformRecipe(params=IDENTITY_PARAMS, recipe_id="null_arm", cost_usd=0.0, latency_s=0.0)


# --------------------------------------------------------------------------- cases & sealed split
@dataclass(frozen=True)
class CompoundingCase:
    """Single task case: (case_id, input_text, expected_output, source_group)."""

    case_id: str
    input_text: str
    expected_output: str
    source_group: str

    def __post_init__(self) -> None:
        for attr in ("case_id", "source_group"):
            val = getattr(self, attr)
            if not isinstance(val, str) or not val.strip() or "\x00" in val:
                raise SealedSplitError(f"{attr} must be a non-empty string without NUL bytes")
            if val != val.strip():
                raise SealedSplitError(
                    f"{attr} must not contain leading or trailing whitespace: {val!r}"
                )
        for attr in ("input_text", "expected_output"):
            val = getattr(self, attr)
            if not isinstance(val, str) or len(val) > MAX_TEXT_LEN:
                raise ValueError(f"{attr} must be a string of at most {MAX_TEXT_LEN} chars")

    @classmethod
    def coerce(cls, raw: Any) -> "CompoundingCase":
        if isinstance(raw, cls):
            return raw
        if isinstance(raw, Mapping):
            return cls(
                case_id=raw["case_id"],
                input_text=raw["input_text"],
                expected_output=raw["expected_output"],
                source_group=raw["source_group"],
            )
        if isinstance(raw, (tuple, list)) and len(raw) == 4:
            cid, inp, exp, grp = raw
            return cls(case_id=cid, input_text=inp, expected_output=exp, source_group=grp)
        raise ValueError(
            "case must be a CompoundingCase, 4-tuple (case_id, input_text, expected_output, source_group), or dict"
        )


def case_split_hash(domain: str, source_group: str, case_id: str) -> str:
    """Deterministic split hash: SHA-256(domain + '\\0' + source_group + '\\0' + case_id)."""
    material = f"{domain}\x00{source_group}\x00{case_id}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _normalize_case_text(text: str) -> str:
    """Canonical text normalization for cross-split duplicate/leakage fingerprinting."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).strip()).casefold()


def _case_content_fingerprint(case: CompoundingCase) -> str:
    """Canonical SHA-256 fingerprint over (normalized_input, normalized_expected)."""
    payload = [
        _normalize_case_text(case.input_text),
        _normalize_case_text(case.expected_output),
    ]
    return _sha256_bytes(canonical_bytes(payload))


_ISO_DATE_EXACT_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_TWIN_YMD_RE = re.compile(r"(\d{4})([/.\-])(\d{1,2})([/.\-])(\d{1,2})")
_TWIN_NUM_RE = re.compile(r"(\d{1,2})([/.\-])(\d{1,2})([/.\-])(\d{4})")
_TWIN_MDY_NAME_RE = re.compile(
    r"([A-Za-z]{3,9})(\.?)(\s+)(\d{1,2})(st|nd|rd|th)?(,?)(\s+)(\d{4})"
)
_TWIN_DMY_NAME_RE = re.compile(
    r"(\d{1,2})(st|nd|rd|th)?(\s+)([A-Za-z]{3,9})(\.?)(,?)(\s+)(\d{4})"
)


def _ordinal_suffix(day: int) -> str:
    if 11 <= (day % 100) <= 13:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")


def _match_month_case(orig: str, target: str) -> str:
    if orig.isupper():
        return target.upper()
    if orig.islower():
        return target.lower()
    return target


def _make_synthetic_date_twin(
    case: CompoundingCase,
    *,
    seal_sha256: str,
    salt: bytes,
) -> CompoundingCase | None:
    """Generate a deterministic perturbed synthetic twin for date-normalization cases."""
    m_exp = _ISO_DATE_EXACT_RE.fullmatch(case.expected_output)
    if m_exp is None:
        return None
    orig_y, orig_m, orig_d = int(m_exp[1]), int(m_exp[2]), int(m_exp[3])
    try:
        date(orig_y, orig_m, orig_d)
    except ValueError:
        return None

    digest = hashlib.sha256(
        salt + b"\x00" + seal_sha256.encode("ascii") + b"\x00" + case.case_id.encode("utf-8")
    ).digest()
    ny = orig_y + 2 + (digest[0] % 7)
    nm = ((orig_m - 1 + 1 + (digest[1] % 11)) % 12) + 1
    nd = ((orig_d - 1 + 1 + (digest[2] % 27)) % 28) + 1
    new_expected = date(ny, nm, nd).isoformat()

    raw = case.input_text
    lead_len = len(raw) - len(raw.lstrip())
    trail_len = len(raw) - len(raw.rstrip())
    lead = raw[:lead_len]
    trail = raw[len(raw) - trail_len :] if trail_len else ""
    core = raw.strip()

    new_core: str | None = None
    if m := _TWIN_YMD_RE.fullmatch(core):
        if (int(m[1]), int(m[3]), int(m[5])) == (orig_y, orig_m, orig_d):
            m_str = f"{nm:02d}" if len(m[3]) == 2 else str(nm)
            d_str = f"{nd:02d}" if len(m[5]) == 2 else str(nd)
            new_core = f"{ny:04d}{m[2]}{m_str}{m[4]}{d_str}"
    elif m := _TWIN_NUM_RE.fullmatch(core):
        a, b, y = int(m[1]), int(m[3]), int(m[5])
        if (y, a, b) == (orig_y, orig_m, orig_d):
            a_str = f"{nm:02d}" if len(m[1]) == 2 else str(nm)
            b_str = f"{nd:02d}" if len(m[3]) == 2 else str(nd)
            new_core = f"{a_str}{m[2]}{b_str}{m[4]}{ny:04d}"
        elif (y, b, a) == (orig_y, orig_m, orig_d):
            a_str = f"{nd:02d}" if len(m[1]) == 2 else str(nd)
            b_str = f"{nm:02d}" if len(m[3]) == 2 else str(nd)
            new_core = f"{a_str}{m[2]}{b_str}{m[4]}{ny:04d}"
    elif m := _TWIN_MDY_NAME_RE.fullmatch(core):
        if (
            _MONTHS.get(m[1].lower()) == orig_m
            and int(m[4]) == orig_d
            and int(m[8]) == orig_y
        ):
            use_abbr = len(m[1]) <= 3
            mon_raw = calendar.month_abbr[nm] if use_abbr else calendar.month_name[nm]
            mon = _match_month_case(m[1], mon_raw)
            ord_suf = _ordinal_suffix(nd) if m[5] else ""
            new_core = f"{mon}{m[2]}{m[3]}{nd}{ord_suf}{m[6]}{m[7]}{ny:04d}"
    elif m := _TWIN_DMY_NAME_RE.fullmatch(core):
        if (
            _MONTHS.get(m[4].lower()) == orig_m
            and int(m[1]) == orig_d
            and int(m[8]) == orig_y
        ):
            use_abbr = len(m[4]) <= 3
            mon_raw = calendar.month_abbr[nm] if use_abbr else calendar.month_name[nm]
            mon = _match_month_case(m[4], mon_raw)
            ord_suf = _ordinal_suffix(nd) if m[2] else ""
            new_core = f"{nd}{ord_suf}{m[3]}{mon}{m[5]}{m[6]}{m[7]}{ny:04d}"

    if new_core is None:
        return None
    new_input = f"{lead}{new_core}{trail}"
    if new_input == case.input_text or new_expected == case.expected_output:
        return None
    return CompoundingCase(
        case_id=f"{case.case_id}__twin",
        input_text=new_input,
        expected_output=new_expected,
        source_group=f"{case.source_group}__twin",
    )


class SealedUnseenHoldout:
    """SHA-256 sealed unseen holdout split.

    Exposes no raw case accessor to learners; any post-seal mutation fails closed with PermissionError.
    """

    __slots__ = ("domain", "_cases", "seal_sha256")

    def __init__(self, domain: str, cases: Iterable[CompoundingCase]) -> None:
        if not isinstance(domain, str) or not _DOMAIN_RE.fullmatch(domain):
            raise ValueError(f"domain must match {_DOMAIN_RE.pattern}")
        coerced = [CompoundingCase.coerce(c) for c in cases]
        if not coerced:
            raise ValueError("sealed unseen holdout requires at least one case")
        ordered = tuple(sorted(coerced, key=lambda c: c.case_id))
        seen: set[str] = set()
        for c in ordered:
            norm_id = c.case_id.strip()
            if c.case_id != norm_id or not norm_id:
                raise SealedSplitError(f"case_id must be normalized without edge whitespace: {c.case_id!r}")
            if norm_id in seen:
                raise SealedSplitError(f"duplicate case_id in holdout: {norm_id!r}")
            seen.add(norm_id)
        self.domain = domain
        self._cases = ordered
        self.seal_sha256 = self._compute_seal()

    def _compute_seal(self) -> str:
        payload = {
            "domain": self.domain,
            "cases": [
                [c.case_id, c.input_text, c.expected_output, c.source_group]
                for c in self._cases
            ],
        }
        return _sha256_bytes(canonical_bytes(payload))

    @property
    def seal(self) -> str:
        return self.seal_sha256

    def verify_seal(self) -> str:
        """Verify SHA-256 seal integrity; raises PermissionError if tampered."""
        actual = self._compute_seal()
        if actual != self.seal_sha256:
            raise CompoundingRefused(
                "sealed_holdout_tampered: unseen holdout SHA-256 seal check failed"
            )
        return actual

    def __len__(self) -> int:
        return len(self._cases)

    def __repr__(self) -> str:
        return (
            f"SealedUnseenHoldout(domain={self.domain!r}, n={len(self._cases)}, "
            f"seal={self.seal_sha256[:12]}...)"
        )

    def source_group_hashes(self) -> frozenset[str]:
        """Return SHA-256 hashes of holdout source groups (proves disjointness without revealing text)."""
        self.verify_seal()
        return frozenset(
            _sha256_bytes(f"{self.domain}\x00{c.source_group}".encode("utf-8"))
            for c in self._cases
        )

    def case_id_hashes(self) -> frozenset[str]:
        self.verify_seal()
        return frozenset(
            _sha256_bytes(f"{self.domain}\x00{c.case_id}".encode("utf-8"))
            for c in self._cases
        )

    def content_fingerprints(self) -> frozenset[str]:
        """Return canonical SHA-256 fingerprints of holdout (input, expected) pairs."""
        self.verify_seal()
        return frozenset(_case_content_fingerprint(c) for c in self._cases)

    def detect_memorization(self, recipe: TransformRecipe) -> list[str]:
        """Detect literal lookup overrides targeting unseen case IDs, prompts, or answers."""
        self.verify_seal()
        rec = TransformRecipe.coerce(recipe)
        if not rec.lookup:
            return []

        case_ids_cf = {c.case_id.strip().casefold() for c in self._cases}
        inputs_raw = {c.input_text for c in self._cases}
        inputs_strip = {c.input_text.strip() for c in self._cases}
        inputs_cf = {_normalize_case_text(c.input_text) for c in self._cases}
        non_id_expected = {
            c.expected_output for c in self._cases if c.expected_output != c.input_text
        }
        non_id_expected_cf = {_normalize_case_text(v) for v in non_id_expected}
        unseen_tokens = {
            tok
            for c in self._cases
            if c.input_text != c.expected_output
            for tok in c.input_text.split()
        }

        reasons: list[str] = []
        token_hits = 0
        for lk, lv in rec.lookup.items():
            lk_strip = lk.strip()
            lk_cf = _normalize_case_text(lk)
            lv_cf = _normalize_case_text(lv)
            if lk_strip.casefold() in case_ids_cf:
                reasons.append("memorization_case_id_lookup")
            if lk in inputs_raw or lk_strip in inputs_strip or lk_cf in inputs_cf:
                reasons.append("memorization_unseen_prompt_lookup")
            if lv in non_id_expected or (lv_cf and lv_cf in non_id_expected_cf):
                reasons.append("memorization_unseen_expected_lookup")
            if lk in unseen_tokens or lk_strip in unseen_tokens:
                token_hits += 1

        if token_hits > 1:
            reasons.append("memorization_unseen_token_table")

        return list(dict.fromkeys(reasons))

    def _synthetic_twins(self, *, salt: bytes = _DEFAULT_TWIN_SALT) -> tuple[CompoundingCase, ...]:
        self.verify_seal()
        twins: list[CompoundingCase] = []
        for c in self._cases:
            twin = _make_synthetic_date_twin(c, seal_sha256=self.seal_sha256, salt=salt)
            if twin is not None:
                twins.append(twin)
        return tuple(twins)

    def evaluate_synthetic_twins(
        self,
        recipe: TransformRecipe,
        *,
        markers: Iterable[str] = (),
        salt: bytes = _DEFAULT_TWIN_SALT,
    ) -> list[dict[str, Any]]:
        """Score recipe on deterministic held-out synthetic twins of the sealed holdout."""
        twins = self._synthetic_twins(salt=salt)
        if not twins:
            return []
        rec = TransformRecipe.coerce(recipe)
        norm_markers = sorted({str(m).upper() for m in markers if str(m).strip()})
        runs: list[dict[str, Any]] = []
        for c in twins:
            predicted = rec.apply(c.input_text)
            runs.append(
                {
                    "case_id": c.case_id,
                    "passed": bool(predicted == c.expected_output),
                    "cost_usd": rec.cost_usd,
                    "latency_s": rec.latency_s,
                    "markers": list(norm_markers),
                }
            )
        return runs

    def evaluate_recipe(
        self,
        recipe: TransformRecipe,
        *,
        markers: Iterable[str] = (),
    ) -> list[dict[str, Any]]:
        """Score a deterministic recipe on the sealed holdout; fails closed if seal is tampered."""
        self.verify_seal()
        rec = TransformRecipe.coerce(recipe)
        norm_markers = sorted({str(m).upper() for m in markers if str(m).strip()})
        runs: list[dict[str, Any]] = []
        for c in self._cases:
            predicted = rec.apply(c.input_text)
            runs.append(
                {
                    "case_id": c.case_id,
                    "passed": bool(predicted == c.expected_output),
                    "cost_usd": rec.cost_usd,
                    "latency_s": rec.latency_s,
                    "markers": list(norm_markers),
                }
            )
        return runs


def split_unseen_cases(
    domain: str,
    cases: Sequence[Any],
    *,
    holdout_fraction: float = 0.35,
) -> tuple[list[CompoundingCase], SealedUnseenHoldout]:
    """Deterministically split cases into (dev, SealedUnseenHoldout) by source_group.

    Uses SHA-256(domain + '\\0' + source_group + '\\0' + case_id) so splitting is 100%
    deterministic and source_group / content leakage across dev and unseen_holdout is impossible.
    """
    if not isinstance(domain, str) or not _DOMAIN_RE.fullmatch(domain):
        raise ValueError(f"domain must match {_DOMAIN_RE.pattern}")
    if not _is_finite_number(holdout_fraction) or not (0.0 < float(holdout_fraction) < 1.0):
        raise ValueError("holdout_fraction must be in (0, 1)")
    coerced = [CompoundingCase.coerce(c) for c in cases]
    if len(coerced) < 2:
        raise ValueError("at least 2 cases are required for dev/unseen split")
    if len(coerced) > MAX_CASES:
        raise ValueError(f"case count exceeds max {MAX_CASES}")

    seen_ids: set[str] = set()
    by_group: dict[str, list[CompoundingCase]] = {}
    for c in coerced:
        norm_id = c.case_id.strip()
        if c.case_id != norm_id or not norm_id:
            raise SealedSplitError(f"case_id must not contain leading/trailing whitespace: {c.case_id!r}")
        if norm_id in seen_ids:
            raise SealedSplitError(f"duplicate case_id: {norm_id!r}")
        seen_ids.add(norm_id)
        norm_grp = c.source_group.strip()
        if c.source_group != norm_grp or not norm_grp:
            raise SealedSplitError(
                f"source_group must not contain leading/trailing whitespace: {c.source_group!r}"
            )
        by_group.setdefault(norm_grp, []).append(c)

    if len(by_group) < 2:
        raise SealedSplitError("at least 2 distinct source_groups are required to prevent group leakage")

    # Rank each source_group deterministically from SHA-256(domain + '\0' + source_group + '\0' + case_id).
    group_entries: list[tuple[str, str, list[CompoundingCase]]] = []
    for grp, grp_cases in by_group.items():
        grp_sorted = sorted(grp_cases, key=lambda c: c.case_id)
        grp_key = min(case_split_hash(domain, grp, c.case_id) for c in grp_sorted)
        group_entries.append((grp_key, grp, grp_sorted))
    group_entries.sort(key=lambda item: (item[0], item[1]))

    n_groups = len(group_entries)
    n_holdout_groups = max(1, min(n_groups - 1, int(round(n_groups * float(holdout_fraction)))))

    holdout_cases: list[CompoundingCase] = []
    dev_cases: list[CompoundingCase] = []
    for idx, (_gkey, _grp, grp_sorted) in enumerate(group_entries):
        if idx < n_holdout_groups:
            holdout_cases.extend(grp_sorted)
        else:
            dev_cases.extend(grp_sorted)

    dev_cases.sort(key=lambda c: c.case_id)
    dev_groups = {c.source_group for c in dev_cases}
    holdout_groups = {c.source_group for c in holdout_cases}
    if dev_groups & holdout_groups:  # pragma: no cover - invariant defense
        raise RuntimeError("source_group leakage detected across dev and holdout")

    # Canonical content fingerprint overlap guard across dev vs unseen and across distinct groups.
    dev_fps = {_case_content_fingerprint(c) for c in dev_cases}
    holdout_fps = {_case_content_fingerprint(c) for c in holdout_cases}
    if dev_fps & holdout_fps:
        raise SealedSplitError(
            "content_leakage: identical (input, expected) pair appears in both dev and unseen holdout"
        )
    fp_to_group: dict[str, str] = {}
    for c in coerced:
        fp = _case_content_fingerprint(c)
        prev_grp = fp_to_group.get(fp)
        if prev_grp is not None and prev_grp != c.source_group:
            raise SealedSplitError(
                f"content_leakage: identical (input, expected) pair appears across distinct "
                f"source_groups ({prev_grp!r} vs {c.source_group!r})"
            )
        fp_to_group[fp] = c.source_group

    return dev_cases, SealedUnseenHoldout(domain, holdout_cases)


def learn_recipe_from_dev(
    dev_cases: Sequence[CompoundingCase],
    *,
    recipe_id: str = "learned_dev_candidate",
) -> TransformRecipe:
    """Zero-model deterministic recipe search on dev_cases ONLY (pure stdlib, zero LLM calls)."""
    cases = [CompoundingCase.coerce(c) for c in dev_cases]
    if not cases:
        raise ValueError("dev_cases must be non-empty")

    def _score(rec: TransformRecipe) -> tuple[float, int, str]:
        passed = sum(1 for c in cases if rec.apply(c.input_text) == c.expected_output)
        return (passed / len(cases), -rec.complexity(), rec.sha256)

    best = TransformRecipe(params=IDENTITY_PARAMS, recipe_id=recipe_id)
    best_key = _score(best)

    # Stage 1: deterministic grid over core normalization dimensions.
    for date_mode in RECIPE_CHOICES["date"]:
        for case_mode in RECIPE_CHOICES["case"]:
            for strip_flag in (False, True):
                for collapse_flag in (False, True):
                    cand = TransformRecipe(
                        params={
                            **IDENTITY_PARAMS,
                            "date": date_mode,
                            "case": case_mode,
                            "strip": strip_flag,
                            "collapse_ws": collapse_flag,
                        },
                        recipe_id=recipe_id,
                    )
                    key = _score(cand)
                    if (key[0], key[1]) > (best_key[0], best_key[1]) or (
                        (key[0], key[1]) == (best_key[0], best_key[1]) and key[2] < best_key[2]
                    ):
                        best, best_key = cand, key

    # Stage 2: deterministic greedy refinement on remaining boolean primitives.
    for op in ("nfkc", "strip_punct", "thousands", "digits_only", "underscore"):
        trial_params = dict(best.params)
        trial_params[op] = not bool(trial_params[op])
        cand = TransformRecipe(params=trial_params, recipe_id=recipe_id)
        key = _score(cand)
        if key[0] > best_key[0]:
            best, best_key = cand, key

    return best


def builtin_unseen_date_normalization_cases() -> list[tuple[str, str, str, str]]:
    """Built-in deterministic demo dataset for zero-model MS3 compounding cycles.

    Returns (case_id, input_text, expected_output, source_group) tuples across 8 distinct
    source_groups so dev/unseen_holdout splits cleanly with zero group leakage, non-zero
    null-arm baseline (already-ISO cases), and strong unseen reuse gain for a learned recipe.
    """
    return [
        ("dt-01", "2025-01-15", "2025-01-15", "invoice-2025"),
        ("dt-02", "  01/22/2025  ", "2025-01-22", "invoice-2025"),
        ("dt-03", "2025-02-04", "2025-02-04", "receipt-feb"),
        ("dt-04", "Feb 14, 2025", "2025-02-14", "receipt-feb"),
        ("dt-05", "  03/07/2025", "2025-03-07", "calendar-q1"),
        ("dt-06", "March 19, 2025", "2025-03-19", "calendar-q1"),
        ("dt-07", "2025-04-01", "2025-04-01", "shipping-apr"),
        ("dt-08", "  Apr.   2nd,  2025 ", "2025-04-02", "shipping-apr"),
        ("dt-09", "05-09-2025", "2025-05-09", "ledger-may"),
        ("dt-10", "May 27, 2025", "2025-05-27", "ledger-may"),
        ("dt-11", "2025-06-11", "2025-06-11", "hr-onboard"),
        ("dt-12", "  06/30/2025  ", "2025-06-30", "hr-onboard"),
        ("dt-13", "Jul 4th, 2025", "2025-07-04", "audit-q3"),
        ("dt-14", "2025/07/18", "2025-07-18", "audit-q3"),
        ("dt-15", "2025-08-12", "2025-08-12", "travel-aug"),
        ("dt-16", "  August  25, 2025 ", "2025-08-25", "travel-aug"),
    ]


# --------------------------------------------------------------------------- multi-arm evaluator
def evaluate_multi_arm_holdout(
    holdout: SealedUnseenHoldout,
    *,
    incumbent_recipe: TransformRecipe | Mapping[str, Any] | None = None,
    candidate_recipe: TransformRecipe | Mapping[str, Any] | None = None,
    origin_mode: str = "experiment",
    target_mode: str = "duty",
    origin_markers: Iterable[str] = (),
    verified: bool = True,
    min_pass_rate: float = 0.8,
    max_cost_delta_usd: float = 0.0,
    max_latency_delta_s: float = 0.0,
    generalization_salt: bytes | None = None,
) -> dict[str, Any]:
    """Evaluate null_arm, incumbent_arm, and candidate_arm on a sealed unseen holdout.

    Enforces sealed-holdout integrity (PermissionError on tamper), T53 DRM origin boundary via
    trial_comparator.enforce_mode_activity, unseen memorization / synthetic-twin generalization
    checks, and null/incumbent regression gating via trial_comparator.compare_against_null_arm.
    """
    if not isinstance(holdout, SealedUnseenHoldout):
        raise TypeError("holdout must be a SealedUnseenHoldout instance")
    if origin_mode not in VALID_ACTIVITIES:
        raise ValueError(f"invalid origin_mode: {origin_mode!r}")
    if target_mode not in VALID_ACTIVITIES:
        raise ValueError(f"invalid target_mode: {target_mode!r}")
    if not isinstance(verified, bool):
        raise ValueError("verified must be bool")
    if not _is_finite_number(min_pass_rate) or not (0.0 <= float(min_pass_rate) <= 1.0):
        raise ValueError("min_pass_rate must be a finite number in [0.0, 1.0]")
    if not _is_finite_number(max_cost_delta_usd) or float(max_cost_delta_usd) < 0.0:
        raise ValueError("max_cost_delta_usd must be finite and >= 0")
    if not _is_finite_number(max_latency_delta_s) or float(max_latency_delta_s) < 0.0:
        raise ValueError("max_latency_delta_s must be finite and >= 0")

    seal_sha256 = holdout.verify_seal()
    twin_salt = _DEFAULT_TWIN_SALT if generalization_salt is None else bytes(generalization_salt)

    incumbent = TransformRecipe.coerce(incumbent_recipe, default_id="incumbent_arm")
    candidate = TransformRecipe.coerce(candidate_recipe, default_id="candidate_arm")

    base_markers = sorted({str(m).upper() for m in origin_markers if str(m).strip()})
    t53_allowed = True
    t53_reason: str | None = None
    try:
        t53_res = enforce_mode_activity(
            origin_mode,
            output_markers=base_markers,
            verified=verified,
            target_binding=target_mode,
        )
        effective_markers: list[str] = list(t53_res["markers"])
        drm_origin_preserved = bool(t53_res["dream_preserved"])
    except PermissionError as exc:
        t53_allowed = False
        t53_reason = str(exc) or "t53_mode_activity_refused"
        has_drm = origin_mode == "dream" or "DRM" in base_markers
        effective_markers = sorted(set(base_markers) | ({"DRM"} if has_drm else set()))
        drm_origin_preserved = bool(has_drm)

    null_runs = holdout.evaluate_recipe(NULL_ARM_RECIPE, markers=effective_markers)
    incumbent_runs = holdout.evaluate_recipe(incumbent, markers=effective_markers)
    candidate_runs = holdout.evaluate_recipe(candidate, markers=effective_markers)

    cmp_null = compare_against_null_arm(
        candidate_runs, null_runs, min_cases=1, require_zero_regressions=True
    )
    cmp_incumbent = compare_against_null_arm(
        candidate_runs, incumbent_runs, min_cases=1, require_zero_regressions=True
    )

    null_pr = float(cmp_null["null_pass_rate"])
    incumbent_pr = float(cmp_incumbent["null_pass_rate"])
    static_candidate_pr = float(cmp_null["candidate_pass_rate"])
    candidate_pr = static_candidate_pr

    # Anti-memorization & synthetic twin unseen generalization check.
    mem_reasons = holdout.detect_memorization(candidate)
    twin_cand_runs = holdout.evaluate_synthetic_twins(
        candidate, markers=effective_markers, salt=twin_salt
    )
    twin_reasons: list[str] = []
    if twin_cand_runs:
        twin_null_runs = holdout.evaluate_synthetic_twins(
            NULL_ARM_RECIPE, markers=effective_markers, salt=twin_salt
        )
        twin_inc_runs = holdout.evaluate_synthetic_twins(
            incumbent, markers=effective_markers, salt=twin_salt
        )
        twin_cmp_null = compare_against_null_arm(
            twin_cand_runs, twin_null_runs, min_cases=1, require_zero_regressions=True
        )
        twin_cmp_inc = compare_against_null_arm(
            twin_cand_runs, twin_inc_runs, min_cases=1, require_zero_regressions=True
        )
        twin_pr = float(twin_cmp_null["candidate_pass_rate"])
        if not twin_cmp_null["promote_allowed"]:
            twin_reasons.append("unseen_generalization_regression_vs_null")
        if not twin_cmp_inc["promote_allowed"]:
            twin_reasons.append("unseen_generalization_regression_vs_incumbent")
        if twin_pr < static_candidate_pr:
            twin_reasons.append("unseen_generalization_failed")
            candidate_pr = min(candidate_pr, twin_pr)
    elif mem_reasons and candidate.lookup:
        no_lookup = TransformRecipe(
            params=candidate.params,
            lookup={},
            recipe_id=candidate.recipe_id,
            cost_usd=candidate.cost_usd,
            latency_s=candidate.latency_s,
        )
        no_lookup_runs = holdout.evaluate_recipe(no_lookup, markers=effective_markers)
        no_lookup_pr = sum(1 for r in no_lookup_runs if r["passed"]) / len(no_lookup_runs)
        candidate_pr = min(candidate_pr, float(no_lookup_pr))

    unseen_reuse_gain = candidate_pr - max(null_pr, incumbent_pr)

    regression_reasons: list[str] = []
    if not t53_allowed and t53_reason is not None:
        regression_reasons.append(t53_reason)
    if mem_reasons:
        regression_reasons.extend(mem_reasons)
    if twin_reasons:
        regression_reasons.extend(twin_reasons)
    if not cmp_null["promote_allowed"]:
        for r in cmp_null["reasons"]:
            regression_reasons.append(f"vs_null:{r}")
    if not cmp_incumbent["promote_allowed"]:
        for r in cmp_incumbent["reasons"]:
            regression_reasons.append(f"vs_incumbent:{r}")
    if float(cmp_null["mean_cost_delta_usd"]) > float(max_cost_delta_usd):
        regression_reasons.append("cost_regression_vs_null")
    if float(cmp_incumbent["mean_cost_delta_usd"]) > float(max_cost_delta_usd):
        regression_reasons.append("cost_regression_vs_incumbent")
    if float(cmp_null["mean_latency_delta_s"]) > float(max_latency_delta_s):
        regression_reasons.append("latency_regression_vs_null")
    if float(cmp_incumbent["mean_latency_delta_s"]) > float(max_latency_delta_s):
        regression_reasons.append("latency_regression_vs_incumbent")

    reasons: list[str]
    if regression_reasons:
        verdict = VERDICT_REJECTED_REGRESSION
        reasons = list(dict.fromkeys(regression_reasons))
    elif (
        candidate_pr > null_pr
        and candidate_pr > incumbent_pr
        and candidate_pr >= float(min_pass_rate)
    ):
        verdict = VERDICT_PROMOTE_PROPOSED
        reasons = ["unseen_reuse_gain_verified"]
    else:
        verdict = VERDICT_COMPLETED_NO_GAIN
        no_gain_reasons: list[str] = []
        if candidate_pr <= null_pr:
            no_gain_reasons.append("no_gain_over_null")
        if candidate_pr <= incumbent_pr:
            no_gain_reasons.append("no_gain_over_incumbent")
        if candidate_pr < float(min_pass_rate):
            no_gain_reasons.append("below_min_pass_rate")
        reasons = no_gain_reasons or ["no_net_gain"]

    return {
        "domain": holdout.domain,
        "verdict": verdict,
        "holdout_seal_sha256": seal_sha256,
        "n_holdout_cases": len(holdout),
        "null_pass_rate": null_pr,
        "incumbent_pass_rate": incumbent_pr,
        "candidate_pass_rate": candidate_pr,
        "delta_vs_null": candidate_pr - null_pr,
        "delta_vs_incumbent": candidate_pr - incumbent_pr,
        "unseen_reuse_gain": unseen_reuse_gain,
        "drm_origin_preserved": drm_origin_preserved,
        "origin_mode": origin_mode,
        "target_mode": target_mode,
        "min_pass_rate": float(min_pass_rate),
        "markers": effective_markers,
        "reasons": reasons,
        "model_calls": 0,
        "incumbent_recipe": incumbent.to_dict(),
        "candidate_recipe": candidate.to_dict(),
        "null_comparison": cmp_null,
        "incumbent_comparison": cmp_incumbent,
    }


# --------------------------------------------------------------------------- D10 Ed25519 grant helper
def sign_compounding_grant(
    signer: Ed25519Signer,
    *,
    trial_id: str,
    receipt_sha256: str,
    issued_at: float | None = None,
    expires_at: float | None = None,
    ttl_s: float = 300.0,
) -> dict[str, Any]:
    """Standalone helper for tests/user CLI to sign a D10 compounding promotion grant.

    Never called by CompoundingHarnessStore itself.
    """
    if not isinstance(signer, Ed25519Signer):
        raise TypeError("signer must be an Ed25519Signer instance")
    if not isinstance(trial_id, str) or not trial_id.strip():
        raise ValueError("trial_id must be a non-empty string")
    if not isinstance(receipt_sha256, str) or not receipt_sha256.strip():
        raise ValueError("receipt_sha256 must be a non-empty string")

    iss = time.time() if issued_at is None else issued_at
    if not _is_finite_number(iss):
        raise ValueError(f"issued_at must be a finite number, got {iss!r}")
    if expires_at is None:
        if not _is_finite_number(ttl_s) or float(ttl_s) <= 0.0:
            raise ValueError(f"ttl_s must be positive and finite, got {ttl_s!r}")
        exp = float(iss) + float(ttl_s)
    else:
        if not _is_finite_number(expires_at):
            raise ValueError(f"expires_at must be a finite number, got {expires_at!r}")
        exp = float(expires_at)

    payload: dict[str, Any] = {
        "op": "compounding_promote",
        "trial_id": trial_id.strip(),
        "receipt_sha256": receipt_sha256.strip(),
        "issued_at": float(iss),
        "expires_at": float(exp),
    }
    sig_hex = signer.sign(DOMAIN_COMPOUNDING_PROMOTE, payload)
    return {**payload, "sig_hex": sig_hex}


# --------------------------------------------------------------------------- canonical receipt hash
def _canonical_receipt_payload(
    *,
    trial_id: str,
    domain: str,
    verdict: str,
    holdout_seal_sha256: str,
    null_pass_rate: float,
    incumbent_pass_rate: float,
    candidate_pass_rate: float,
    unseen_reuse_gain: float,
    drm_origin_preserved: bool,
    origin_mode: str,
    target_mode: str,
    min_pass_rate: float,
    model_calls: int,
    n_dev_cases: int,
    n_holdout_cases: int,
    markers: list[str],
    reasons: list[str],
    incumbent_recipe: dict[str, Any],
    candidate_recipe: dict[str, Any],
    null_comparison: dict[str, Any],
    incumbent_comparison: dict[str, Any],
    created_utc: float,
) -> dict[str, Any]:
    return {
        "trial_id": trial_id,
        "domain": domain,
        "verdict": verdict,
        "holdout_seal_sha256": holdout_seal_sha256,
        "null_pass_rate": float(null_pass_rate),
        "incumbent_pass_rate": float(incumbent_pass_rate),
        "candidate_pass_rate": float(candidate_pass_rate),
        "unseen_reuse_gain": float(unseen_reuse_gain),
        "drm_origin_preserved": bool(drm_origin_preserved),
        "origin_mode": origin_mode,
        "target_mode": target_mode,
        "min_pass_rate": float(min_pass_rate),
        "model_calls": int(model_calls),
        "n_dev_cases": int(n_dev_cases),
        "n_holdout_cases": int(n_holdout_cases),
        "markers": list(markers),
        "reasons": list(reasons),
        "incumbent_recipe": incumbent_recipe,
        "candidate_recipe": candidate_recipe,
        "null_comparison": null_comparison,
        "incumbent_comparison": incumbent_comparison,
        "created_utc": float(created_utc),
    }


def _compute_receipt_sha256(receipt_payload: dict[str, Any]) -> str:
    return _sha256_bytes(canonical_bytes(receipt_payload))


def _compute_receipt_mac(
    receipt_key: bytes,
    receipt_payload: dict[str, Any],
    receipt_sha256: str,
) -> str:
    """Domain-separated HMAC-SHA256 authenticating a persisted trial receipt row."""
    mac_obj = {
        "receipt_payload": receipt_payload,
        "receipt_sha256": receipt_sha256,
    }
    msg = DOMAIN_COMPOUNDING_RECEIPT + canonical_bytes(mac_obj)
    return hmac.new(receipt_key, msg, hashlib.sha256).hexdigest()


# --------------------------------------------------------------------------- SQLite WAL store
_SCHEMA = """
CREATE TABLE IF NOT EXISTS compounding_trials (
    trial_id                  TEXT PRIMARY KEY,
    domain                    TEXT NOT NULL,
    verdict                   TEXT NOT NULL CHECK (
        verdict IN ('PROMOTE_PROPOSED', 'COMPLETED_NO_GAIN', 'REJECTED_REGRESSION')
    ),
    holdout_seal_sha256       TEXT NOT NULL,
    null_pass_rate            REAL NOT NULL,
    incumbent_pass_rate       REAL NOT NULL,
    candidate_pass_rate       REAL NOT NULL,
    unseen_reuse_gain         REAL NOT NULL,
    drm_origin_preserved      INTEGER NOT NULL CHECK (drm_origin_preserved IN (0, 1)),
    origin_mode               TEXT NOT NULL,
    target_mode               TEXT NOT NULL,
    min_pass_rate             REAL NOT NULL,
    model_calls               INTEGER NOT NULL CHECK (model_calls = 0),
    n_dev_cases               INTEGER NOT NULL,
    n_holdout_cases           INTEGER NOT NULL,
    markers_json              TEXT NOT NULL,
    reasons_json              TEXT NOT NULL,
    incumbent_recipe_json     TEXT NOT NULL,
    candidate_recipe_json     TEXT NOT NULL,
    null_comparison_json      TEXT NOT NULL,
    incumbent_comparison_json TEXT NOT NULL,
    receipt_sha256            TEXT NOT NULL,
    receipt_mac               TEXT NOT NULL,
    promoted                  INTEGER NOT NULL DEFAULT 0 CHECK (promoted IN (0, 1)),
    promoted_utc              REAL,
    grant_json                TEXT,
    created_utc               REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS compounding_grants (
    sig_hex      TEXT PRIMARY KEY,
    grant_digest TEXT NOT NULL UNIQUE,
    trial_id     TEXT NOT NULL REFERENCES compounding_trials(trial_id),
    used_utc     REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS compounding_audit (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    trial_id    TEXT NOT NULL,
    event       TEXT NOT NULL,
    actor       TEXT NOT NULL,
    detail_json TEXT NOT NULL,
    ts_utc      REAL NOT NULL
);
"""


class CompoundingHarnessStore:
    """Durable SQLite WAL store for MS3 zero-model compounding cycles and D10 Ed25519 promotions."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        clock: Callable[[], float] = time.time,
        guest_mode: bool = False,
        forbid_container_paths: bool = True,
        receipt_key: bytes | None = None,
    ) -> None:
        if forbid_container_paths:
            assert_local_sqlite_path(db_path)
        self.path = Path(db_path)
        _reject_links(self.path)
        parent_link = _path_or_ancestor_is_link(self.path.parent)
        if parent_link is not None:
            raise CompoundingRefused(f"symlink/junction refused before mkdir: {parent_link}")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _reject_links(self.path)
        self._key_path = Path(f"{self.path}.receipt_key")
        self.busy_timeout_ms = int(busy_timeout_ms)
        self._clock = clock
        self.guest_mode = bool(guest_mode)
        self._receipt_key_missing = False

        conn = self._connect()
        try:
            mode = str(conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower()
            if mode != "wal":
                raise RuntimeError(f"WAL unavailable on {self.path} (got {mode!r})")
            conn.executescript(_SCHEMA)
            has_existing_trials = (
                int(conn.execute("SELECT COUNT(*) FROM compounding_trials").fetchone()[0]) > 0
            )
        finally:
            conn.close()

        if receipt_key is not None:
            if not isinstance(receipt_key, (bytes, bytearray)) or len(receipt_key) < 32:
                raise ValueError("receipt_key must be bytes of at least 32 bytes")
            self._receipt_key = bytes(receipt_key)
        else:
            self._receipt_key = self._load_or_create_receipt_key(
                has_existing_trials=has_existing_trials
            )

    def _read_receipt_key_file(self) -> bytes:
        _reject_links(self._key_path)
        raw = self._key_path.read_text(encoding="utf-8").strip()
        if _CANONICAL_HEX64_RE.fullmatch(raw) is None:
            raise CompoundingTamperError(
                f"trial receipt key file is malformed: {self._key_path.name}"
            )
        return bytes.fromhex(raw)

    def _load_or_create_receipt_key(self, *, has_existing_trials: bool) -> bytes:
        _reject_links(self._key_path)
        if self._key_path.exists():
            return self._read_receipt_key_file()
        if has_existing_trials:
            self._receipt_key_missing = True
            return os.urandom(32)
        secret = os.urandom(32)
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        try:
            fd = os.open(str(self._key_path), flags, 0o600)
        except FileExistsError:
            return self._read_receipt_key_file()
        try:
            os.write(fd, (secret.hex() + "\n").encode("ascii"))
        finally:
            os.close(fd)
        if os.name != "nt":
            try:
                os.chmod(self._key_path, 0o600)
            except OSError:
                pass
        return secret

    def _verify_row_integrity(self, row: sqlite3.Row) -> tuple[dict[str, Any], str, str]:
        """Verify receipt_sha256 and store-key HMAC receipt_mac; raise CompoundingTamperError on tamper."""
        if self._receipt_key_missing:
            raise CompoundingTamperError(
                "trial receipt integrity mismatch: store receipt key is missing"
            )
        row_keys = set(row.keys())
        stored_sha = row["receipt_sha256"] if "receipt_sha256" in row_keys else None
        stored_mac = row["receipt_mac"] if "receipt_mac" in row_keys else None
        if not isinstance(stored_sha, str) or _CANONICAL_HEX64_RE.fullmatch(stored_sha) is None:
            raise CompoundingTamperError(
                "trial receipt integrity mismatch: missing or malformed receipt_sha256"
            )
        if not isinstance(stored_mac, str) or _CANONICAL_HEX64_RE.fullmatch(stored_mac) is None:
            raise CompoundingTamperError(
                "trial receipt integrity mismatch: missing or malformed receipt_mac"
            )
        try:
            payload = self._row_to_receipt_payload(row)
            recomputed_sha = _compute_receipt_sha256(payload)
            expected_mac = _compute_receipt_mac(self._receipt_key, payload, recomputed_sha)
        except (ValueError, TypeError, KeyError) as exc:
            raise CompoundingTamperError(
                "trial receipt integrity mismatch: corrupt receipt payload"
            ) from exc
        if int(row["model_calls"]) != 0:
            raise CompoundingTamperError(
                "trial receipt integrity mismatch: non-zero model_calls tamper detected"
            )
        if not hmac.compare_digest(recomputed_sha, stored_sha):
            raise CompoundingTamperError(
                "trial receipt integrity mismatch: receipt_sha256 tamper detected"
            )
        if not hmac.compare_digest(expected_mac, stored_mac):
            raise CompoundingTamperError(
                "trial receipt integrity mismatch: receipt_mac signature tamper detected"
            )
        return payload, recomputed_sha, expected_mac

    def _connect(self) -> sqlite3.Connection:
        _reject_links(self.path)
        conn = sqlite3.connect(
            str(self.path),
            timeout=self.busy_timeout_ms / 1000.0,
            isolation_level=None,
        )
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            conn.execute("COMMIT")
        finally:
            conn.close()

    def _check_actor_and_guest(self, actor: str, guest_mode: bool) -> None:
        if actor != "user":
            raise CompoundingRefused(f"M3: user actor required, got {actor!r}")
        if self.guest_mode or bool(guest_mode):
            raise CompoundingRefused("guest_mode active: compounding operation refused")

    @staticmethod
    def _row_to_receipt_payload(row: sqlite3.Row) -> dict[str, Any]:
        return _canonical_receipt_payload(
            trial_id=row["trial_id"],
            domain=row["domain"],
            verdict=row["verdict"],
            holdout_seal_sha256=row["holdout_seal_sha256"],
            null_pass_rate=row["null_pass_rate"],
            incumbent_pass_rate=row["incumbent_pass_rate"],
            candidate_pass_rate=row["candidate_pass_rate"],
            unseen_reuse_gain=row["unseen_reuse_gain"],
            drm_origin_preserved=bool(row["drm_origin_preserved"]),
            origin_mode=row["origin_mode"],
            target_mode=row["target_mode"],
            min_pass_rate=row["min_pass_rate"],
            model_calls=row["model_calls"],
            n_dev_cases=row["n_dev_cases"],
            n_holdout_cases=row["n_holdout_cases"],
            markers=json.loads(row["markers_json"]),
            reasons=json.loads(row["reasons_json"]),
            incumbent_recipe=json.loads(row["incumbent_recipe_json"]),
            candidate_recipe=json.loads(row["candidate_recipe_json"]),
            null_comparison=json.loads(row["null_comparison_json"]),
            incumbent_comparison=json.loads(row["incumbent_comparison_json"]),
            created_utc=row["created_utc"],
        )

    @staticmethod
    def _row_to_trial_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "trial_id": row["trial_id"],
            "domain": row["domain"],
            "verdict": row["verdict"],
            "holdout_seal_sha256": row["holdout_seal_sha256"],
            "null_pass_rate": float(row["null_pass_rate"]),
            "incumbent_pass_rate": float(row["incumbent_pass_rate"]),
            "candidate_pass_rate": float(row["candidate_pass_rate"]),
            "unseen_reuse_gain": float(row["unseen_reuse_gain"]),
            "drm_origin_preserved": bool(row["drm_origin_preserved"]),
            "origin_mode": row["origin_mode"],
            "target_mode": row["target_mode"],
            "min_pass_rate": float(row["min_pass_rate"]),
            "model_calls": int(row["model_calls"]),
            "n_dev_cases": int(row["n_dev_cases"]),
            "n_holdout_cases": int(row["n_holdout_cases"]),
            "markers": json.loads(row["markers_json"]),
            "reasons": json.loads(row["reasons_json"]),
            "incumbent_recipe": json.loads(row["incumbent_recipe_json"]),
            "candidate_recipe": json.loads(row["candidate_recipe_json"]),
            "null_comparison": json.loads(row["null_comparison_json"]),
            "incumbent_comparison": json.loads(row["incumbent_comparison_json"]),
            "receipt_sha256": row["receipt_sha256"],
            "receipt_mac": row["receipt_mac"],
            "promoted": bool(row["promoted"]),
            "promoted_utc": row["promoted_utc"],
            "created_utc": float(row["created_utc"]),
        }

    def run_compounding_cycle(
        self,
        domain: str,
        cases: Sequence[Any],
        *,
        incumbent_recipe: TransformRecipe | Mapping[str, Any] | None = None,
        candidate_recipe: TransformRecipe | Mapping[str, Any] | None = None,
        origin_mode: str = "experiment",
        target_mode: str = "duty",
        min_pass_rate: float = 0.8,
        actor: str = "user",
        guest_mode: bool = False,
        origin_markers: Iterable[str] = (),
        verified: bool = True,
        holdout_fraction: float = 0.35,
        max_cost_delta_usd: float = 0.0,
        max_latency_delta_s: float = 0.0,
    ) -> dict[str, Any]:
        """Run one deterministic zero-model MS3 compounding cycle and persist the receipt.

        Never auto-promotes: even on PROMOTE_PROPOSED, promoted remains False until an explicit
        D10 Ed25519 user-signed grant is verified by promote_trial().
        """
        self._check_actor_and_guest(actor, guest_mode)
        if self._receipt_key_missing:
            raise CompoundingTamperError(
                "trial receipt integrity mismatch: store receipt key is missing"
            )

        dev_cases, holdout = split_unseen_cases(
            domain, cases, holdout_fraction=holdout_fraction
        )
        incumbent = TransformRecipe.coerce(incumbent_recipe, default_id="incumbent_arm")
        if candidate_recipe is None:
            candidate = learn_recipe_from_dev(dev_cases, recipe_id="learned_dev_candidate")
        else:
            candidate = TransformRecipe.coerce(candidate_recipe, default_id="candidate_arm")

        eval_res = evaluate_multi_arm_holdout(
            holdout,
            incumbent_recipe=incumbent,
            candidate_recipe=candidate,
            origin_mode=origin_mode,
            target_mode=target_mode,
            origin_markers=origin_markers,
            verified=verified,
            min_pass_rate=min_pass_rate,
            max_cost_delta_usd=max_cost_delta_usd,
            max_latency_delta_s=max_latency_delta_s,
            generalization_salt=self._receipt_key,
        )

        trial_id = f"cmp-{uuid.uuid4().hex[:16]}"
        created_utc = float(self._clock())
        receipt_payload = _canonical_receipt_payload(
            trial_id=trial_id,
            domain=eval_res["domain"],
            verdict=eval_res["verdict"],
            holdout_seal_sha256=eval_res["holdout_seal_sha256"],
            null_pass_rate=eval_res["null_pass_rate"],
            incumbent_pass_rate=eval_res["incumbent_pass_rate"],
            candidate_pass_rate=eval_res["candidate_pass_rate"],
            unseen_reuse_gain=eval_res["unseen_reuse_gain"],
            drm_origin_preserved=eval_res["drm_origin_preserved"],
            origin_mode=eval_res["origin_mode"],
            target_mode=eval_res["target_mode"],
            min_pass_rate=eval_res["min_pass_rate"],
            model_calls=0,
            n_dev_cases=len(dev_cases),
            n_holdout_cases=eval_res["n_holdout_cases"],
            markers=eval_res["markers"],
            reasons=eval_res["reasons"],
            incumbent_recipe=eval_res["incumbent_recipe"],
            candidate_recipe=eval_res["candidate_recipe"],
            null_comparison=eval_res["null_comparison"],
            incumbent_comparison=eval_res["incumbent_comparison"],
            created_utc=created_utc,
        )
        receipt_sha256 = _compute_receipt_sha256(receipt_payload)
        receipt_mac = _compute_receipt_mac(self._receipt_key, receipt_payload, receipt_sha256)

        with self._tx() as conn:
            conn.execute(
                """
                INSERT INTO compounding_trials(
                    trial_id, domain, verdict, holdout_seal_sha256,
                    null_pass_rate, incumbent_pass_rate, candidate_pass_rate,
                    unseen_reuse_gain, drm_origin_preserved, origin_mode, target_mode,
                    min_pass_rate, model_calls, n_dev_cases, n_holdout_cases,
                    markers_json, reasons_json, incumbent_recipe_json, candidate_recipe_json,
                    null_comparison_json, incumbent_comparison_json, receipt_sha256, receipt_mac,
                    promoted, promoted_utc, grant_json, created_utc
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,NULL,NULL,?)
                """,
                (
                    trial_id,
                    eval_res["domain"],
                    eval_res["verdict"],
                    eval_res["holdout_seal_sha256"],
                    eval_res["null_pass_rate"],
                    eval_res["incumbent_pass_rate"],
                    eval_res["candidate_pass_rate"],
                    eval_res["unseen_reuse_gain"],
                    int(bool(eval_res["drm_origin_preserved"])),
                    eval_res["origin_mode"],
                    eval_res["target_mode"],
                    eval_res["min_pass_rate"],
                    0,
                    len(dev_cases),
                    eval_res["n_holdout_cases"],
                    json.dumps(eval_res["markers"], sort_keys=True),
                    json.dumps(eval_res["reasons"], sort_keys=True),
                    json.dumps(eval_res["incumbent_recipe"], sort_keys=True),
                    json.dumps(eval_res["candidate_recipe"], sort_keys=True),
                    json.dumps(eval_res["null_comparison"], sort_keys=True),
                    json.dumps(eval_res["incumbent_comparison"], sort_keys=True),
                    receipt_sha256,
                    receipt_mac,
                    created_utc,
                ),
            )
            conn.execute(
                "INSERT INTO compounding_audit(trial_id, event, actor, detail_json, ts_utc) "
                "VALUES (?,?,?,?,?)",
                (
                    trial_id,
                    "run_cycle",
                    actor,
                    json.dumps(
                        {
                            "domain": eval_res["domain"],
                            "verdict": eval_res["verdict"],
                            "receipt_sha256": receipt_sha256,
                            "receipt_mac": receipt_mac,
                            "holdout_seal_sha256": eval_res["holdout_seal_sha256"],
                        },
                        sort_keys=True,
                    ),
                    created_utc,
                ),
            )

        return {
            "ok": True,
            "trial_id": trial_id,
            "domain": eval_res["domain"],
            "verdict": eval_res["verdict"],
            "holdout_seal_sha256": eval_res["holdout_seal_sha256"],
            "null_pass_rate": eval_res["null_pass_rate"],
            "incumbent_pass_rate": eval_res["incumbent_pass_rate"],
            "candidate_pass_rate": eval_res["candidate_pass_rate"],
            "unseen_reuse_gain": eval_res["unseen_reuse_gain"],
            "drm_origin_preserved": eval_res["drm_origin_preserved"],
            "origin_mode": eval_res["origin_mode"],
            "target_mode": eval_res["target_mode"],
            "min_pass_rate": eval_res["min_pass_rate"],
            "model_calls": 0,
            "n_dev_cases": len(dev_cases),
            "n_holdout_cases": eval_res["n_holdout_cases"],
            "markers": eval_res["markers"],
            "reasons": eval_res["reasons"],
            "incumbent_recipe": eval_res["incumbent_recipe"],
            "candidate_recipe": eval_res["candidate_recipe"],
            "null_comparison": eval_res["null_comparison"],
            "incumbent_comparison": eval_res["incumbent_comparison"],
            "receipt_sha256": receipt_sha256,
            "receipt_mac": receipt_mac,
            "promoted": False,
            "promoted_utc": None,
            "created_utc": created_utc,
        }

    def _verify_grant_envelope(
        self,
        grant: Any,
        *,
        trial_id: str,
        receipt_sha256: str,
        user_verifier: Ed25519Verifier,
        store_verifier: Ed25519Verifier | None,
        now: float,
    ) -> tuple[str, str]:
        """Strictly validate a D10 Ed25519 user-signed grant over DOMAIN_COMPOUNDING_PROMOTE."""
        if not isinstance(grant, dict):
            raise CompoundingGrantError("promotion grant must be a JSON object")

        keys = set(grant.keys())
        missing = set(_GRANT_ALL_KEYS) - keys
        extra = keys - set(_GRANT_ALL_KEYS)
        if missing:
            raise CompoundingGrantError(f"promotion grant missing required fields: {sorted(missing)}")
        if extra:
            raise CompoundingGrantError(f"promotion grant contains unexpected fields: {sorted(extra)}")

        if grant["op"] != "compounding_promote":
            raise CompoundingGrantError(f"unexpected grant op: {grant['op']!r}")

        sig_hex = grant.get("sig_hex")
        if not isinstance(sig_hex, str) or _CANONICAL_SIG_HEX_RE.fullmatch(sig_hex) is None:
            raise CompoundingGrantError(
                "grant sig_hex must be a canonical 128-char lowercase hex Ed25519 signature"
            )

        issued_at = grant["issued_at"]
        expires_at = grant["expires_at"]
        if not _is_finite_number(issued_at):
            raise CompoundingGrantError(f"grant issued_at must be finite (not bool), got {issued_at!r}")
        if not _is_finite_number(expires_at):
            raise CompoundingGrantError(f"grant expires_at must be finite (not bool), got {expires_at!r}")

        iss_f = float(issued_at)
        exp_f = float(expires_at)
        if exp_f <= iss_f:
            raise CompoundingGrantError("grant expires_at must be greater than issued_at")
        if (exp_f - iss_f) > MAX_GRANT_TTL_S:
            raise CompoundingGrantError(
                f"grant TTL exceeds maximum {MAX_GRANT_TTL_S}s (got {exp_f - iss_f}s)"
            )
        if iss_f > (now + MAX_GRANT_CLOCK_SKEW_S):
            raise CompoundingGrantError(
                f"grant issued_at is too far in the future ({iss_f} > {now + MAX_GRANT_CLOCK_SKEW_S})"
            )
        if now >= exp_f:
            raise CompoundingGrantError(f"grant expired at {exp_f} (now={now})")

        if grant["trial_id"] != trial_id:
            raise CompoundingGrantError("grant trial_id mismatch")
        if grant["receipt_sha256"] != receipt_sha256:
            raise CompoundingGrantError("grant receipt_sha256 mismatch")

        payload = {k: grant[k] for k in _GRANT_PAYLOAD_KEYS}

        # Explicitly reject store-key-signed grants when store_verifier is supplied.
        if store_verifier is not None:
            try:
                store_verifier.verify(DOMAIN_COMPOUNDING_PROMOTE, payload, sig_hex)
            except (BadSignatureError, StoreWriteRejected):
                pass
            else:
                raise CompoundingGrantError("store-key grant refused: explicit user key required")

        try:
            user_verifier.verify(DOMAIN_COMPOUNDING_PROMOTE, payload, sig_hex)
        except (BadSignatureError, StoreWriteRejected) as exc:
            raise CompoundingGrantError("grant signature verification failed") from exc

        grant_digest = _sha256_bytes(canonical_bytes(grant))
        return sig_hex, grant_digest

    def promote_trial(
        self,
        trial_id: str,
        grant: Any,
        *,
        user_verifier: Ed25519Verifier,
        store_verifier: Ed25519Verifier | None = None,
        actor: str = "user",
        guest_mode: bool = False,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Promote a PROMOTE_PROPOSED trial with a verified D10 Ed25519 user-signed grant."""
        self._check_actor_and_guest(actor, guest_mode)

        if user_verifier is None or not isinstance(user_verifier, Ed25519Verifier):
            raise TypeError("user_verifier must be an Ed25519Verifier instance")
        if store_verifier is not None:
            if not isinstance(store_verifier, Ed25519Verifier):
                raise TypeError("store_verifier must be an Ed25519Verifier instance")
            if store_verifier.public_bytes == user_verifier.public_bytes:
                raise ValueError("user_verifier must use a distinct key from store_verifier")

        if now_ts is None:
            now = float(self._clock())
        else:
            if not _is_finite_number(now_ts):
                raise ValueError(f"now_ts must be finite (not bool), got {now_ts!r}")
            now = float(now_ts)

        with self._tx() as conn:
            row = conn.execute(
                "SELECT * FROM compounding_trials WHERE trial_id=?",
                (trial_id,),
            ).fetchone()
            if row is None:
                raise KeyError(f"unknown trial_id: {trial_id!r}")

            # Verify stored receipt SHA-256 and store-key HMAC BEFORE trusting verdict or promoting.
            self._verify_row_integrity(row)

            if row["verdict"] != VERDICT_PROMOTE_PROPOSED:
                raise CompoundingRefused(
                    f"trial {trial_id} has verdict {row['verdict']!r}; only PROMOTE_PROPOSED may be promoted"
                )
            if bool(row["drm_origin_preserved"]) and row["target_mode"] == "duty":
                raise CompoundingRefused("t53_dream_cannot_bind_duty: refusing promotion")

            sig_hex, grant_digest = self._verify_grant_envelope(
                grant,
                trial_id=trial_id,
                receipt_sha256=row["receipt_sha256"],
                user_verifier=user_verifier,
                store_verifier=store_verifier,
                now=now,
            )

            seen_grant = conn.execute(
                "SELECT trial_id FROM compounding_grants WHERE sig_hex=? OR grant_digest=?",
                (sig_hex, grant_digest),
            ).fetchone()
            if seen_grant is not None:
                raise CompoundingGrantError("promotion grant already used (replay refused)")

            if int(row["promoted"]) != 0:
                raise CompoundingGrantError(f"trial {trial_id} is already promoted (replay refused)")

            conn.execute(
                "INSERT INTO compounding_grants(sig_hex, grant_digest, trial_id, used_utc) "
                "VALUES (?,?,?,?)",
                (sig_hex, grant_digest, trial_id, now),
            )
            conn.execute(
                "UPDATE compounding_trials SET promoted=1, promoted_utc=?, grant_json=? "
                "WHERE trial_id=?",
                (now, json.dumps(grant, sort_keys=True), trial_id),
            )
            conn.execute(
                "INSERT INTO compounding_audit(trial_id, event, actor, detail_json, ts_utc) "
                "VALUES (?,?,?,?,?)",
                (
                    trial_id,
                    "promote_trial",
                    actor,
                    json.dumps(
                        {
                            "receipt_sha256": row["receipt_sha256"],
                            "grant_digest": grant_digest,
                        },
                        sort_keys=True,
                    ),
                    now,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM compounding_trials WHERE trial_id=?",
                (trial_id,),
            ).fetchone()

        result = self._row_to_trial_dict(updated)
        result["ok"] = True
        result["grant_digest"] = grant_digest
        return result

    def replay_trial(self, trial_id: str) -> dict[str, Any]:
        """Recompute canonical receipt SHA-256 and store-key HMAC; raises CompoundingTamperError on tamper."""
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM compounding_trials WHERE trial_id=?",
                (trial_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            raise KeyError(f"unknown trial_id: {trial_id!r}")

        _payload, recomputed, expected_mac = self._verify_row_integrity(row)

        return {
            "trial_id": row["trial_id"],
            "domain": row["domain"],
            "verdict": row["verdict"],
            "holdout_seal_sha256": row["holdout_seal_sha256"],
            "stored_receipt_sha256": row["receipt_sha256"],
            "recomputed_receipt_sha256": recomputed,
            "stored_receipt_mac": row["receipt_mac"],
            "recomputed_receipt_mac": expected_mac,
            "mac_verified": True,
            "replay_verified": True,
            "promoted": bool(row["promoted"]),
            "model_calls": int(row["model_calls"]),
        }

    def get_trial(self, trial_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM compounding_trials WHERE trial_id=?",
                (trial_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        self._verify_row_integrity(row)
        return self._row_to_trial_dict(row)

    def status(self) -> dict[str, Any]:
        """Return all persisted trials and aggregate MS3 compounding summary."""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM compounding_trials ORDER BY created_utc ASC, trial_id ASC"
            ).fetchall()
        finally:
            conn.close()

        for r in rows:
            self._verify_row_integrity(r)
        trials = [self._row_to_trial_dict(r) for r in rows]
        promote_proposed = sum(1 for t in trials if t["verdict"] == VERDICT_PROMOTE_PROPOSED)
        completed_no_gain = sum(1 for t in trials if t["verdict"] == VERDICT_COMPLETED_NO_GAIN)
        rejected_regression = sum(1 for t in trials if t["verdict"] == VERDICT_REJECTED_REGRESSION)
        promoted = sum(1 for t in trials if t["promoted"])
        model_calls = sum(int(t["model_calls"]) for t in trials)
        return {
            "ok": True,
            "trials": trials,
            "summary": {
                "total_trials": len(trials),
                "promote_proposed": promote_proposed,
                "completed_no_gain": completed_no_gain,
                "rejected_regression": rejected_regression,
                "promoted": promoted,
                "model_calls": model_calls,
            },
        }


__all__ = [
    "BOOL_OPS",
    "CompoundingCase",
    "CompoundingGrantError",
    "CompoundingHarnessStore",
    "CompoundingRefused",
    "CompoundingTamperError",
    "DATA_CLASS_MAX",
    "DEFAULT_BUSY_TIMEOUT_MS",
    "DEFAULT_DB_NAME",
    "DOMAIN_COMPOUNDING_PROMOTE",
    "DOMAIN_COMPOUNDING_RECEIPT",
    "HANDSFREE_LEVEL",
    "IDENTITY_PARAMS",
    "MAX_GRANT_CLOCK_SKEW_S",
    "MAX_GRANT_TTL_S",
    "NULL_ARM_RECIPE",
    "RECIPE_CHOICES",
    "SealedSplitError",
    "SealedUnseenHoldout",
    "TransformRecipe",
    "VALID_VERDICTS",
    "VERDICT_COMPLETED_NO_GAIN",
    "VERDICT_PROMOTE_PROPOSED",
    "VERDICT_REJECTED_REGRESSION",
    "builtin_unseen_date_normalization_cases",
    "case_split_hash",
    "evaluate_multi_arm_holdout",
    "learn_recipe_from_dev",
    "sign_compounding_grant",
    "split_unseen_cases",
]

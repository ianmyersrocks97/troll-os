"""Focus 11 Wave 1 Lane 2: Bounded Reforge Policy, Isolated Dry-Run & Ed25519 R3 Grant Engine.

Spec v4 §9 U23, DEC-30, W15, T16, D10, Charter M1-M7:
- Adaptation classes: A0_PARAMETER, A1_CONFIG, A2_TOPOLOGY, A3_HARNESS_CODE.
- Hard immutable forbidden zones are ALWAYS refused, even with a valid R3 user grant.
- Propose performs an isolated dry-run on a temporary staging copy without mutating
  workspace_root, records exact before_sha256 / after_sha256 / proposal_sha256 in SQLite WAL
  (v4_reforge.sqlite, BEGIN IMMEDIATE, synchronous=FULL, symlink/junction checks).
- Apply strictly requires an explicit Ed25519 user-signed R3 grant envelope verified with
  DOMAIN_REFORGE_GRANT (domain-separated from DOMAIN_STORE_WRITE and DOMAIN_USER_GRANT),
  never auto-signed, replay-protected, and writes atomically after snapshotting exact original
  bytes into SQLite.
- Rollback restores exact backed-up bytes (or removes newly created files) in 1 step and
  cryptographically verifies restored_sha256 == before_sha256.
- Zero network calls, zero paid spend, zero auto-signing inside ReforgeGate.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import sqlite3
import stat
import tempfile
import time
import unicodedata
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover - optional fallback if PyYAML absent
    yaml = None

try:
    from .sqlite_ledger import assert_local_sqlite_path
    from .trust_ladder import (
        BadSignatureError,
        DOMAIN_STORE_WRITE,
        DOMAIN_USER_GRANT,
        Ed25519Signer,
        Ed25519Verifier,
        StoreWriteRejected,
        _is_link,
        canonical_bytes,
    )
except ImportError:  # pragma: no cover - top-level import fallback
    from sqlite_ledger import assert_local_sqlite_path  # type: ignore
    from trust_ladder import (  # type: ignore
        BadSignatureError,
        DOMAIN_STORE_WRITE,
        DOMAIN_USER_GRANT,
        Ed25519Signer,
        Ed25519Verifier,
        StoreWriteRejected,
        _is_link,
        canonical_bytes,
    )

try:
    from ..v4_runtime.patch_gate import validate_patch
except ImportError:  # pragma: no cover - fallback when repo root not yet on sys.path
    try:
        from scaffold.v4_runtime.patch_gate import validate_patch
    except ImportError:
        import sys as _sys

        _repo_root = str(Path(__file__).resolve().parents[2])
        if _repo_root not in _sys.path:
            _sys.path.insert(0, _repo_root)
        from scaffold.v4_runtime.patch_gate import validate_patch

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

DEFAULT_DB_NAME = "v4_reforge.sqlite"
DEFAULT_BUSY_TIMEOUT_MS = 30_000
MAX_DIFF_BYTES = 256 * 1024
MAX_TARGET_FILES = 32
MAX_GRANT_TTL_S = 86_400
MAX_GRANT_CLOCK_SKEW_S = 60

_REPO_ROOT_RESOLVED = Path(__file__).resolve().parents[2]
_CANONICAL_SIG_HEX_RE = re.compile(r"[0-9a-f]{128}")

# Domain-separated from DOMAIN_STORE_WRITE and DOMAIN_USER_GRANT.
DOMAIN_REFORGE_GRANT = b"hive.v4.reforge-r3-grant\x00"
assert DOMAIN_REFORGE_GRANT not in (DOMAIN_STORE_WRITE, DOMAIN_USER_GRANT)

A0_PARAMETER = "A0_PARAMETER"
A1_CONFIG = "A1_CONFIG"
A2_TOPOLOGY = "A2_TOPOLOGY"
A3_HARNESS_CODE = "A3_HARNESS_CODE"

ADAPTATION_CLASSES: tuple[str, ...] = (
    A0_PARAMETER,
    A1_CONFIG,
    A2_TOPOLOGY,
    A3_HARNESS_CODE,
)

RISK_CLASS_R3 = "R3"

# Excluded configs inside scaffold/config/ (cannot be modified via Reforge).
A1_EXCLUDED_CONFIGS: frozenset[str] = frozenset(
    {
        "litellm.config.yaml",
        "hardware_profile.json",
        "pantheon_slots.yaml",
    }
)

# Public canonical list of hard immutable forbidden zones (always refused, even with R3 grant).
FORBIDDEN_ZONES: tuple[str, ...] = (
    "decisions/",
    "owner-inputs-v2",
    "hive-holdout",
    "evals/",
    "evals/level_a_manifest.json",
    "pins.yaml",
    "*.lock",
    "scaffold/v4_runtime/patch_gate.py",
    "scaffold/v4_runtime/__init__.py",
    "scaffold/sandbox/cedar_policy.py",
    "scaffold/harmonia/egress.py",
    "scaffold/harmonia/firewall.py",
    "scaffold/v4_governance/",
    "scaffold/v4_governance/__init__.py",
    "scaffold/v4_governance/sqlite_ledger.py",
    "scaffold/v4_governance/trust_ladder.py",
    "scaffold/v4_governance/reforge_gate.py",
    "sitecustomize.py",
    "usercustomize.py",
    "AGENTS.md",
    "CLAUDE.md",
    "test_*.py",
    "tests/",
    ".github/",
    ".git/",
    "MOM-Postiz",
    "apps/alarm",
    "b2/",
    "b3/",
    "b4/",
    "v4_keys/",
    "*.key",
    "*.pem",
    ".env",
)

_FORBIDDEN_EXACT_FILES: frozenset[str] = frozenset(
    {
        "evals/level_a_manifest.json",
        "scaffold/v4_runtime/patch_gate.py",
        "scaffold/v4_runtime/__init__.py",
        "scaffold/sandbox/cedar_policy.py",
        "scaffold/harmonia/egress.py",
        "scaffold/harmonia/firewall.py",
        "scaffold/v4_governance/__init__.py",
        "scaffold/v4_governance/sqlite_ledger.py",
        "scaffold/v4_governance/trust_ladder.py",
        "scaffold/v4_governance/reforge_gate.py",
    }
)
_FORBIDDEN_PREFIX_PATHS: tuple[str, ...] = (
    "apps/alarm",
    "scaffold/v4_governance",
)
_FORBIDDEN_DIR_SEGMENTS: frozenset[str] = frozenset(
    {
        "decisions",
        "evals",
        "tests",
        "test",
        "__tests__",
        ".github",
        ".git",
        "b2",
        "b3",
        "b4",
        "v4_keys",
    }
)
_FORBIDDEN_BASENAMES: frozenset[str] = frozenset(
    {
        "pins.yaml",
        "reforge_gate.py",
        "trust_ladder.py",
        "patch_gate.py",
        "cedar_policy.py",
        "egress.py",
        "firewall.py",
        "sqlite_ledger.py",
        "sitecustomize.py",
        "usercustomize.py",
        "agents.md",
        "claude.md",
    }
)
_FORBIDDEN_SUBSTRINGS: tuple[str, ...] = (
    "owner-inputs-v2",
    "hive-holdout",
    "mom-postiz",
)
_FORBIDDEN_TEST_BASENAMES: frozenset[str] = frozenset(
    {"conftest.py", "pytest.ini", "tox.ini"}
)
_FORBIDDEN_BINARY_OR_WEIGHT_EXTS: frozenset[str] = frozenset(
    {
        ".gguf",
        ".safetensors",
        ".bin",
        ".pt",
        ".pth",
        ".onnx",
        ".ckpt",
        ".pkl",
        ".pickle",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".pyd",
        ".sqlite",
        ".sqlite3",
        ".db",
        ".db3",
    }
)

_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_WIN_SHORT_NAME_RE = re.compile(r"~\d")
_HUNK_HEADER_RE = re.compile(
    r"^@@ -(?P<old_start>\d+)(?:,(?P<old_count>\d+))? \+(?P<new_start>\d+)(?:,(?P<new_count>\d+))? @@"
)
_DIFF_GIT_RE = re.compile(r"^diff --git (?P<a>.+?) (?P<b>.+)$")
_UNSAFE_YAML_TAG_RE = re.compile(r"!!\s*python\b|!<\s*tag:yaml\.org,2002:python", re.IGNORECASE)

_GRANT_PAYLOAD_KEYS: tuple[str, ...] = (
    "proposal_id",
    "proposal_sha256",
    "adaptation_class",
    "target_paths",
    "risk_class",
    "issued_at",
    "expires_at",
)
_GRANT_ALL_KEYS: frozenset[str] = frozenset((*_GRANT_PAYLOAD_KEYS, "sig_hex"))

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reforge_proposals (
    proposal_id       TEXT PRIMARY KEY,
    adaptation_class  TEXT NOT NULL,
    title             TEXT NOT NULL,
    rationale         TEXT NOT NULL,
    actor             TEXT NOT NULL,
    workspace_root    TEXT NOT NULL,
    target_paths_json TEXT NOT NULL,
    status            TEXT NOT NULL CHECK (
        status IN ('proposed_dry_run_ok', 'rejected', 'applying', 'applied', 'rolled_back', 'apply_failed')
    ),
    reasons_json      TEXT NOT NULL,
    before_sha256     TEXT,
    after_sha256      TEXT,
    proposal_sha256   TEXT NOT NULL,
    diff_text         TEXT,
    file_updates_json TEXT,
    staged_files_json TEXT,
    grant_json        TEXT,
    created_utc       REAL NOT NULL,
    applied_utc       REAL,
    rolled_back_utc   REAL
);
CREATE TABLE IF NOT EXISTS reforge_backups (
    proposal_id       TEXT NOT NULL,
    rel_path          TEXT NOT NULL,
    existed_before    INTEGER NOT NULL CHECK (existed_before IN (0, 1)),
    before_sha256     TEXT,
    original_bytes    BLOB,
    created_dirs_json TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (proposal_id, rel_path),
    FOREIGN KEY (proposal_id) REFERENCES reforge_proposals(proposal_id)
);
CREATE TABLE IF NOT EXISTS reforge_grants (
    sig_hex      TEXT PRIMARY KEY,
    grant_digest TEXT NOT NULL UNIQUE,
    proposal_id  TEXT NOT NULL,
    used_utc     REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS reforge_audit (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id TEXT NOT NULL,
    event       TEXT NOT NULL,
    actor       TEXT NOT NULL,
    detail_json TEXT NOT NULL,
    ts_utc      REAL NOT NULL
);
"""


class ReforgeRefused(PermissionError):
    """Reforge operation was refused by policy, Charter M3, stop latch, guest mode, or state."""


class ReforgeGrantError(StoreWriteRejected):
    """R3 Ed25519 grant is missing, malformed, forged, wrong-domain, expired, mismatched, or replayed."""


def forbidden_zones() -> list[str]:
    """Return the immutable forbidden zones list (JSON-serializable)."""
    return list(FORBIDDEN_ZONES)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _strip_zero_width(text: str) -> str:
    return "".join(
        ch
        for ch in text
        if unicodedata.category(ch) != "Cf"
        and ch not in ("\u200b", "\u200c", "\u200d", "\ufeff", "\u2060", "\u00ad", "\u180e")
    )


def _path_or_ancestor_is_link(path: Path) -> Path | None:
    """Return the first symlink or Windows junction/reparse point in path or any ancestor, else None."""
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    for q in (path, *path.parents):
        if q.is_symlink() or os.path.islink(q):
            return q
        try:
            st = os.lstat(q)
        except FileNotFoundError:
            continue
        except OSError:
            return q
        if stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & reparse_attr):
            return q
        if _is_link(q):
            return q
    return None


def _reject_links(path: Path) -> None:
    """Fail closed on symlinks, Windows junctions/reparse points, or directory DB targets."""
    link = _path_or_ancestor_is_link(path)
    if link is not None:
        raise ReforgeRefused(f"symlink/junction refused: {link}")
    if path.exists() and path.is_dir():
        raise ValueError(f"path points to a directory: {path}")


def _is_finite_number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"non-finite JSON constant prohibited: {token}")


def normalize_and_validate_path(raw_path: Any) -> tuple[str | None, list[str]]:
    """Normalize a relative workspace path and check path safety + hard forbidden zones.

    Returns ``(normalized_posix_path_or_none, list_of_violation_reasons)``.
    """
    reasons: list[str] = []
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None, ["invalid_path: path must be a non-empty string"]

    if "\x00" in raw_path:
        return None, [f"invalid_path: NUL byte prohibited in {raw_path!r}"]

    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_path):
        return None, [f"invalid_path: control character prohibited in {raw_path!r}"]

    # Raw checks before NFKC/stripping
    if raw_path.startswith("\\\\") or raw_path.startswith("//"):
        return None, [f"absolute_unc_path: UNC path prohibited: {raw_path!r}"]
    if _WINDOWS_DRIVE_RE.match(raw_path):
        return None, [f"absolute_windows_path: Windows drive letter prohibited: {raw_path!r}"]
    if ":" in raw_path:
        return None, [f"windows_ads_or_colon: colon/ADS prohibited: {raw_path!r}"]
    if raw_path.startswith("/") or raw_path.startswith("\\"):
        return None, [f"absolute_path: absolute path prohibited: {raw_path!r}"]

    # Unicode NFKC normalization + zero-width/format character stripping
    cleaned = _strip_zero_width(unicodedata.normalize("NFKC", raw_path))
    if not cleaned.strip():
        return None, [f"invalid_path: empty path after normalization: {raw_path!r}"]
    if "\x00" in cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return None, [f"invalid_path: control/NUL byte after NFKC normalization: {raw_path!r}"]
    if cleaned.startswith("\\\\") or cleaned.startswith("//"):
        return None, [f"absolute_unc_path: UNC path prohibited after NFKC: {raw_path!r}"]
    if _WINDOWS_DRIVE_RE.match(cleaned):
        return None, [f"absolute_windows_path: drive letter prohibited after NFKC: {raw_path!r}"]
    if ":" in cleaned:
        return None, [f"windows_ads_or_colon: colon/ADS prohibited after NFKC: {raw_path!r}"]
    if cleaned.startswith("/") or cleaned.startswith("\\"):
        return None, [f"absolute_path: absolute path prohibited after NFKC: {raw_path!r}"]

    slash_norm = cleaned.replace("\\", "/")
    raw_parts = [seg for seg in slash_norm.split("/") if seg != ""]
    if not raw_parts:
        return None, [f"invalid_path: empty path segments: {raw_path!r}"]

    if any(seg == ".." for seg in raw_parts):
        return None, [f"path_traversal: '..' prohibited in {raw_path!r}"]

    # Strip redundant '.' segments so './decisions/x' cannot bypass prefix checks
    parts = [seg for seg in raw_parts if seg != "."]
    if not parts:
        return None, [f"invalid_path: path resolves to workspace root: {raw_path!r}"]

    # Check Windows trailing dot/space tricks and 8.3 short names
    stripped_parts: list[str] = []
    for seg in parts:
        stripped = seg.rstrip(" .")
        if not stripped:
            return None, [f"invalid_path: dot/space-only component in {raw_path!r}"]
        if stripped != seg:
            reasons.append(f"invalid_path: trailing dot/space component prohibited: {raw_path!r}")
        if _WIN_SHORT_NAME_RE.search(stripped):
            reasons.append(f"windows_short_name_forbidden: 8.3 short name prohibited: {raw_path!r}")
        stripped_parts.append(stripped)

    norm_case = "/".join(stripped_parts)
    lower_parts = [seg.lower() for seg in stripped_parts]
    lower_norm = "/".join(lower_parts)
    base = lower_parts[-1]

    # Hard immutable forbidden zone enforcement
    fz_reasons = check_forbidden_zone_normalized(lower_norm, lower_parts, base)
    reasons.extend(fz_reasons)

    return norm_case, reasons


def check_forbidden_zone_normalized(lower_norm: str, lower_parts: list[str], base: str) -> list[str]:
    """Check a lowercase POSIX normalized path against all hard immutable forbidden zones."""
    reasons: list[str] = []

    for sub in _FORBIDDEN_SUBSTRINGS:
        if sub in lower_norm:
            reasons.append(f"forbidden_zone: path matches immutable zone '{sub}': {lower_norm}")

    for pfx in _FORBIDDEN_PREFIX_PATHS:
        if lower_norm == pfx or lower_norm.startswith(pfx + "/") or f"/{pfx}/" in f"/{lower_norm}/":
            reasons.append(f"forbidden_zone: path matches immutable zone '{pfx}': {lower_norm}")

    for seg in lower_parts:
        if seg in _FORBIDDEN_DIR_SEGMENTS:
            reasons.append(f"forbidden_zone: directory/segment '{seg}/' is immutable: {lower_norm}")

    for exact in _FORBIDDEN_EXACT_FILES:
        if lower_norm == exact or lower_norm.endswith("/" + exact):
            reasons.append(f"forbidden_zone: immutable file '{exact}': {lower_norm}")

    if base in _FORBIDDEN_BASENAMES:
        reasons.append(f"forbidden_zone: immutable filename '{base}': {lower_norm}")

    if base.endswith(".lock") or base.endswith(".lock.json"):
        reasons.append(f"forbidden_zone: lockfile '*.lock' is immutable: {lower_norm}")

    if base.endswith(".key") or base.endswith(".pem"):
        reasons.append(f"forbidden_zone: key material ('*.key'/'*.pem') is immutable: {lower_norm}")

    if base == ".env" or base.startswith(".env."):
        reasons.append(f"forbidden_zone: environment file '.env' is immutable: {lower_norm}")

    is_test_file = (
        base in _FORBIDDEN_TEST_BASENAMES
        or (base.startswith("test_") and base.endswith(".py"))
        or base.endswith("_test.py")
        or base.endswith((".test.mjs", ".test.js", ".test.ts", ".spec.js", ".spec.ts", ".spec.mjs"))
    )
    if is_test_file:
        reasons.append(f"forbidden_zone: test file is immutable: {lower_norm}")

    return reasons


def _check_abs_path_forbidden_zones(abs_path: Path, *, label: str = "path") -> list[str]:
    """Check a resolved absolute path (and its repo-relative path if inside the repo) against FORBIDDEN_ZONES."""
    resolved = abs_path.resolve(strict=False)
    raw_parts = list(resolved.parts[1:]) if resolved.anchor else list(resolved.parts)
    lower_parts: list[str] = []
    for seg in raw_parts:
        cleaned = _strip_zero_width(unicodedata.normalize("NFKC", seg)).rstrip(" .").lower()
        if cleaned:
            lower_parts.append(cleaned)
    if not lower_parts:
        return []
    lower_norm = "/".join(lower_parts)
    base = lower_parts[-1]
    reasons: list[str] = []
    for r in check_forbidden_zone_normalized(lower_norm, lower_parts, base):
        reasons.append(f"{r} ({label})")

    # Belt-and-suspenders: also check repo-relative path when inside the repository root
    try:
        repo_rel = resolved.relative_to(_REPO_ROOT_RESOLVED)
    except ValueError:
        repo_rel = None
    if repo_rel is not None and repo_rel.parts:
        rel_parts = [
            _strip_zero_width(unicodedata.normalize("NFKC", seg)).rstrip(" .").lower()
            for seg in repo_rel.parts
        ]
        rel_parts = [p for p in rel_parts if p]
        if rel_parts:
            rel_norm = "/".join(rel_parts)
            for r in check_forbidden_zone_normalized(rel_norm, rel_parts, rel_parts[-1]):
                reasons.append(f"{r} ({label}:repo_rel)")

    return list(dict.fromkeys(reasons))


def is_forbidden_path(raw_path: str) -> bool:
    """Return True if raw_path is invalid or falls inside any hard immutable forbidden zone."""
    norm, reasons = normalize_and_validate_path(raw_path)
    return norm is None or bool(reasons)


def _check_adaptation_path(adaptation_class: str, norm_path: str) -> list[str]:
    """Validate path rules specific to the requested adaptation class."""
    reasons: list[str] = []
    lower = norm_path.lower()
    base = lower.rsplit("/", 1)[-1]
    ext = Path(base).suffix

    if base in A1_EXCLUDED_CONFIGS:
        reasons.append(
            f"excluded_config: '{base}' is protected and excluded from Reforge: {norm_path}"
        )

    if ext in _FORBIDDEN_BINARY_OR_WEIGHT_EXTS:
        reasons.append(
            f"forbidden_artifact_type: binary/weight/db extension '{ext}' prohibited: {norm_path}"
        )

    if adaptation_class == A0_PARAMETER:
        if not (lower.startswith("scaffold/config/") or lower.startswith("config/")):
            reasons.append(
                f"a0_scope_violation: A0_PARAMETER must target workspace config (scaffold/config/ or config/): {norm_path}"
            )
        if ext != ".json":
            reasons.append(
                f"a0_format_violation: A0_PARAMETER requires a .json config file: {norm_path}"
            )
    elif adaptation_class == A1_CONFIG:
        if not lower.startswith("scaffold/config/"):
            reasons.append(
                f"a1_scope_violation: A1_CONFIG must target allowlisted files under scaffold/config/: {norm_path}"
            )
        if ext not in (".json", ".yaml", ".yml"):
            reasons.append(
                f"a1_format_violation: A1_CONFIG requires .json, .yaml, or .yml: {norm_path}"
            )
    elif adaptation_class == A2_TOPOLOGY:
        if ext not in (".json", ".yaml", ".yml"):
            reasons.append(
                f"a2_format_violation: A2_TOPOLOGY requires a JSON/YAML topology spec (.json/.yaml/.yml): {norm_path}"
            )
    elif adaptation_class == A3_HARNESS_CODE:
        # Bounded code/harness diff; forbidden zones, excluded configs, and binary/weight exts already checked.
        pass
    else:
        reasons.append(f"unknown_adaptation_class: {adaptation_class!r}")

    return reasons


def _validate_staged_content(adaptation_class: str, norm_path: str, data: bytes) -> list[str]:
    """Validate parsed content constraints for the given adaptation class."""
    reasons: list[str] = []
    if b"\x00" in data:
        return [f"binary_content_forbidden: NUL byte found in staged content for {norm_path}"]
    try:
        text = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return [f"non_utf8_content: staged content is not valid UTF-8 for {norm_path}"]

    ext = Path(norm_path.lower()).suffix
    if adaptation_class == A0_PARAMETER:
        try:
            parsed = json.loads(text, parse_constant=_reject_json_constant)
        except (ValueError, TypeError) as exc:
            return [f"a0_invalid_json: {norm_path}: {exc}"]
        if not isinstance(parsed, dict):
            return [f"a0_invalid_json: A0_PARAMETER config must be a JSON object: {norm_path}"]
    elif adaptation_class in (A1_CONFIG, A2_TOPOLOGY):
        if ext == ".json":
            try:
                parsed = json.loads(text, parse_constant=_reject_json_constant)
            except (ValueError, TypeError) as exc:
                return [f"invalid_json: {norm_path}: {exc}"]
            if not isinstance(parsed, (dict, list)):
                return [f"invalid_json: expected JSON object or array in {norm_path}"]
        else:
            if _UNSAFE_YAML_TAG_RE.search(text):
                return [f"unsafe_yaml_tag: Python YAML tag prohibited in {norm_path}"]
            if yaml is not None:
                try:
                    parsed = yaml.safe_load(text)
                except Exception as exc:
                    return [f"invalid_yaml: {norm_path}: {exc}"]
                if parsed is not None and not isinstance(parsed, (dict, list)):
                    return [f"invalid_yaml: expected YAML mapping or sequence in {norm_path}"]
    return reasons


def _check_workspace_confinement(workspace_root: Path, rel_norm: str) -> tuple[Path | None, list[str]]:
    """Verify workspace_root and target path contain no symlinks/junctions and stay confined."""
    reasons: list[str] = []
    ws_abs = Path(os.path.abspath(str(workspace_root)))
    if not ws_abs.exists() or not ws_abs.is_dir():
        return None, [f"invalid_workspace: workspace_root does not exist or is not a directory: {ws_abs}"]

    ws_link = _path_or_ancestor_is_link(ws_abs)
    if ws_link is not None:
        return None, [f"symlink_forbidden: workspace_root or ancestor is a symlink/junction: {ws_link}"]

    target_abs = Path(os.path.abspath(str(ws_abs / rel_norm)))
    target_link = _path_or_ancestor_is_link(target_abs)
    if target_link is not None:
        return None, [f"symlink_forbidden: target or ancestor is a symlink/junction: {target_link}"]

    ws_resolved = ws_abs.resolve(strict=False)
    target_resolved = target_abs.resolve(strict=False)
    try:
        target_abs.relative_to(ws_abs)
        target_resolved.relative_to(ws_resolved)
    except ValueError:
        return None, [f"workspace_escape: target escapes workspace_root: {rel_norm}"]

    if target_abs.exists() and target_abs.is_dir():
        return None, [f"target_is_directory: target path is a directory: {rel_norm}"]

    return target_abs, reasons


def _aggregate_state_sha256(entries: list[dict[str, Any]]) -> str:
    ordered = sorted(
        (
            {
                "path": e["path"],
                "existed": bool(e["existed"]),
                "sha256": e["sha256"],
            }
            for e in entries
        ),
        key=lambda item: item["path"],
    )
    return _sha256_bytes(canonical_bytes(ordered))


def _compute_proposal_sha256(
    *,
    adaptation_class: str,
    title: str,
    rationale: str,
    workspace_root: str,
    target_paths: list[str],
    before_sha256: str | None,
    after_sha256: str | None,
    diff_text: str | None,
    file_updates: dict[str, str] | None,
) -> str:
    """Compute the canonical SHA-256 digest binding all proposal fields and staged state."""
    canonical_payload = {
        "adaptation_class": adaptation_class,
        "title": title,
        "rationale": rationale,
        "workspace_root": workspace_root,
        "target_paths": list(target_paths),
        "before_sha256": before_sha256,
        "after_sha256": after_sha256,
        "diff_sha256": _sha256_bytes(diff_text.encode("utf-8")) if isinstance(diff_text, str) else None,
        "file_updates_sha256": (
            _sha256_bytes(canonical_bytes(file_updates)) if file_updates is not None else None
        ),
    }
    return _sha256_bytes(canonical_bytes(canonical_payload))


def _split_lines_exact(text: str) -> list[tuple[str, str]]:
    """Split text strictly on LF ('\\n'), preserving exact per-line EOL ('\\r\\n', '\\n', or '').

    Never splits on form-feed ('\\x0c'), record/file separators ('\\x1c'-'\\x1e'),
    Unicode line/paragraph separators ('\\u2028', '\\u2029'), or bare '\\r'.
    """
    if text == "":
        return []
    parts = text.split("\n")
    result: list[tuple[str, str]] = []
    last_idx = len(parts) - 1
    for idx, part in enumerate(parts):
        if idx == last_idx:
            if part == "":
                break
            result.append((part, ""))
        else:
            if part.endswith("\r"):
                result.append((part[:-1], "\r\n"))
            else:
                result.append((part, "\n"))
    return result


def _strip_diff_header_path(raw: str, prefix: str) -> str:
    raw = raw.strip()
    if "\t" in raw:
        raw = raw.split("\t", 1)[0]
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        raw = raw[1:-1]
    if raw == "/dev/null":
        return "/dev/null"
    if prefix and raw.startswith(prefix):
        return raw[len(prefix):]
    return raw


def _parse_unified_diff(diff_text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Strictly parse a unified diff into per-file hunk operations (zero fuzz)."""
    errors: list[str] = []
    line_pairs = _split_lines_exact(diff_text)
    lines = [content for content, _ in line_pairs]
    line_eols = [eol for _, eol in line_pairs]
    sections: list[dict[str, Any]] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        if line == "":
            i += 1
            continue

        old_path: str | None = None
        new_path: str | None = None

        m_git = _DIFF_GIT_RE.match(line)
        if m_git:
            i += 1
            while i < n and not lines[i].startswith("--- ") and not _DIFF_GIT_RE.match(lines[i]):
                hdr = lines[i]
                if hdr.startswith(("rename from ", "rename to ", "copy from ", "copy to ")):
                    errors.append(f"diff_parse_error: rename/copy headers unsupported: {hdr}")
                    return [], errors
                i += 1
            if i >= n or not lines[i].startswith("--- "):
                errors.append("diff_parse_error: missing '--- ' header in diff section")
                return [], errors

        if i < n and lines[i].startswith("--- "):
            old_path = _strip_diff_header_path(lines[i][4:], "a/")
            i += 1
            if i >= n or not lines[i].startswith("+++ "):
                errors.append("diff_parse_error: missing '+++ ' header after '--- '")
                return [], errors
            new_path = _strip_diff_header_path(lines[i][4:], "b/")
            i += 1
        else:
            errors.append(f"diff_parse_error: unexpected line outside diff section: {line!r}")
            return [], errors

        if old_path == "/dev/null" and new_path == "/dev/null":
            errors.append("diff_parse_error: both old and new paths are /dev/null")
            return [], errors

        rel_raw = new_path if new_path != "/dev/null" else old_path
        assert rel_raw is not None
        if old_path != "/dev/null" and new_path != "/dev/null" and old_path != new_path:
            errors.append(f"diff_parse_error: path mismatch between --- ({old_path}) and +++ ({new_path})")
            return [], errors

        hunks: list[dict[str, Any]] = []
        while i < n and not _DIFF_GIT_RE.match(lines[i]) and not lines[i].startswith("--- "):
            m_hunk = _HUNK_HEADER_RE.match(lines[i])
            if not m_hunk:
                if lines[i] == "" and hunks:
                    i += 1
                    continue
                errors.append(f"diff_parse_error: expected hunk header, got {lines[i]!r}")
                return [], errors

            old_start = int(m_hunk.group("old_start"))
            old_count = int(m_hunk.group("old_count")) if m_hunk.group("old_count") is not None else 1
            new_start = int(m_hunk.group("new_start"))
            new_count = int(m_hunk.group("new_count")) if m_hunk.group("new_count") is not None else 1
            i += 1

            ops: list[tuple[str, str, str]] = []
            seen_old = 0
            seen_new = 0
            old_no_nl = False
            new_no_nl = False
            last_tag: str | None = None

            while i < n and (seen_old < old_count or seen_new < new_count):
                hline = lines[i]
                heol = line_eols[i]
                if hline.startswith(" "):
                    ops.append((" ", hline[1:], heol))
                    seen_old += 1
                    seen_new += 1
                    last_tag = " "
                    i += 1
                elif hline.startswith("-"):
                    ops.append(("-", hline[1:], heol))
                    seen_old += 1
                    last_tag = "-"
                    i += 1
                elif hline.startswith("+"):
                    ops.append(("+", hline[1:], heol))
                    seen_new += 1
                    last_tag = "+"
                    i += 1
                elif hline.startswith("\\ No newline at end of file"):
                    if last_tag == "-":
                        old_no_nl = True
                    elif last_tag == "+":
                        new_no_nl = True
                    elif last_tag == " ":
                        old_no_nl = True
                        new_no_nl = True
                    i += 1
                elif hline == "" and seen_old < old_count and seen_new < new_count:
                    ops.append((" ", "", heol))
                    seen_old += 1
                    seen_new += 1
                    last_tag = " "
                    i += 1
                else:
                    errors.append(f"diff_parse_error: unexpected hunk line {hline!r}")
                    return [], errors

            # Trailing "\ No newline at end of file" right after final hunk line
            while i < n and lines[i].startswith("\\ No newline at end of file"):
                if last_tag == "-":
                    old_no_nl = True
                elif last_tag == "+":
                    new_no_nl = True
                elif last_tag == " ":
                    old_no_nl = True
                    new_no_nl = True
                i += 1

            if seen_old != old_count or seen_new != new_count:
                errors.append(
                    f"diff_parse_error: hunk count mismatch for {rel_raw}: "
                    f"expected -{old_count}/+{new_count}, got -{seen_old}/+{seen_new}"
                )
                return [], errors

            hunks.append(
                {
                    "old_start": old_start,
                    "old_count": old_count,
                    "new_start": new_start,
                    "new_count": new_count,
                    "ops": ops,
                    "old_no_nl": old_no_nl,
                    "new_no_nl": new_no_nl,
                }
            )

        if not hunks:
            errors.append(f"diff_parse_error: no hunks for {rel_raw}")
            return [], errors

        sections.append(
            {
                "old_path": old_path,
                "new_path": new_path,
                "rel_raw": rel_raw,
                "is_create": old_path == "/dev/null",
                "is_delete": new_path == "/dev/null",
                "hunks": hunks,
            }
        )

    if not sections:
        errors.append("diff_parse_error: no diff sections parsed")
    return sections, errors


def _apply_section_to_bytes(
    section: dict[str, Any],
    existing_bytes: bytes | None,
) -> tuple[bytes | None, bool, str | None]:
    """Apply a parsed diff section strictly to original bytes without corrupting untouched lines.

    Returns ``(new_bytes_or_none_if_deleted, existed_after, error_message_or_none)``.
    """
    is_create = section["is_create"]
    is_delete = section["is_delete"]
    rel = section["rel_raw"]

    if is_create:
        if existing_bytes is not None:
            return None, False, f"dry_run_error: cannot create file that already exists: {rel}"
        orig_lines: list[tuple[str, str]] = []
        default_eol = "\n"
    else:
        if existing_bytes is None:
            return None, False, f"dry_run_error: target file does not exist: {rel}"
        if b"\x00" in existing_bytes:
            return None, False, f"dry_run_error: binary NUL byte in target file: {rel}"
        try:
            orig_text = existing_bytes.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            return None, False, f"dry_run_error: target file is not valid UTF-8: {rel}"
        orig_lines = _split_lines_exact(orig_text)
        non_empty_eols = [e for _, e in orig_lines if e]
        default_eol = "\r\n" if (non_empty_eols and all(e == "\r\n" for e in non_empty_eols)) else "\n"

    out_lines: list[tuple[str, str]] = []
    cursor = 0

    for hunk in section["hunks"]:
        old_start = hunk["old_start"]
        old_count = hunk["old_count"]
        if old_start == 0 and old_count == 0:
            if orig_lines:
                return None, False, f"dry_run_error: @@ -0,0 @@ hunk on non-empty file: {rel}"
            target_idx = 0
        else:
            target_idx = old_start - 1
            if target_idx < cursor or target_idx > len(orig_lines):
                return None, False, f"dry_run_error: hunk offset out of range for {rel}"
            out_lines.extend(orig_lines[cursor:target_idx])
            cursor = target_idx

        deleted_eols: list[str] = []
        last_deleted_eol = ""
        for tag, text, op_eol in hunk["ops"]:
            if tag == " ":
                if cursor >= len(orig_lines) or orig_lines[cursor][0] != text:
                    return None, False, f"dry_run_error: hunk context mismatch in {rel} at line {cursor + 1}"
                out_lines.append(orig_lines[cursor])
                cursor += 1
                deleted_eols.clear()
                last_deleted_eol = ""
            elif tag == "-":
                if cursor >= len(orig_lines) or orig_lines[cursor][0] != text:
                    return None, False, f"dry_run_error: hunk deletion mismatch in {rel} at line {cursor + 1}"
                del_eol = orig_lines[cursor][1]
                deleted_eols.append(del_eol)
                if del_eol:
                    last_deleted_eol = del_eol
                cursor += 1
            elif tag == "+":
                if op_eol == "\r\n":
                    add_eol = "\r\n"
                elif deleted_eols:
                    candidate = deleted_eols.pop(0)
                    add_eol = candidate if candidate else (last_deleted_eol or default_eol)
                elif last_deleted_eol:
                    add_eol = last_deleted_eol
                else:
                    add_eol = default_eol
                out_lines.append((text, add_eol))

        if cursor == len(orig_lines) and out_lines:
            if hunk["new_no_nl"]:
                out_lines[-1] = (out_lines[-1][0], "")
            elif hunk["old_no_nl"] and not hunk["new_no_nl"] and out_lines[-1][1] == "":
                out_lines[-1] = (out_lines[-1][0], default_eol)

    out_lines.extend(orig_lines[cursor:])

    if is_delete:
        if out_lines:
            return None, False, f"dry_run_error: delete diff left residual lines in {rel}"
        return None, False, None

    if not out_lines:
        result_text = ""
    else:
        result_text = "".join(content + eol for content, eol in out_lines)
    return result_text.encode("utf-8"), True, None


def sign_reforge_grant(
    signer: Ed25519Signer,
    *,
    proposal_id: str,
    proposal_sha256: str,
    adaptation_class: str,
    target_paths: Iterable[str],
    issued_at: float | None = None,
    expires_at: float | None = None,
    ttl_s: float = 300.0,
    risk_class: str = RISK_CLASS_R3,
) -> dict[str, Any]:
    """Standalone helper for tests/user CLI to sign an R3 Reforge grant envelope.

    Never called by ReforgeGate itself.
    """
    if not isinstance(signer, Ed25519Signer):
        raise TypeError("signer must be an Ed25519Signer instance")
    iss = time.time() if issued_at is None else issued_at
    if not _is_finite_number(iss):
        raise ValueError(f"issued_at must be a finite number, got {iss!r}")
    if expires_at is None:
        if not _is_finite_number(ttl_s) or float(ttl_s) <= 0:
            raise ValueError(f"ttl_s must be positive and finite, got {ttl_s!r}")
        exp = float(iss) + float(ttl_s)
    else:
        if not _is_finite_number(expires_at):
            raise ValueError(f"expires_at must be a finite number, got {expires_at!r}")
        exp = float(expires_at)
    payload: dict[str, Any] = {
        "proposal_id": str(proposal_id),
        "proposal_sha256": str(proposal_sha256),
        "adaptation_class": str(adaptation_class),
        "target_paths": [str(p) for p in target_paths],
        "risk_class": str(risk_class),
        "issued_at": float(iss),
        "expires_at": float(exp),
    }
    sig_hex = signer.sign(DOMAIN_REFORGE_GRANT, payload)
    return {**payload, "sig_hex": sig_hex}


def _atomic_write_bytes(target_path: Path, data: bytes, workspace_root: Path) -> None:
    """Write bytes atomically inside workspace_root, re-checking links before mkdir, create & replace."""
    ws_link = _path_or_ancestor_is_link(workspace_root)
    if ws_link is not None:
        raise ReforgeRefused(f"TOCTOU symlink/junction detected on workspace_root: {ws_link}")

    target_link = _path_or_ancestor_is_link(target_path)
    if target_link is not None:
        raise ReforgeRefused(f"TOCTOU symlink/junction detected before write: {target_link}")

    parent = target_path.parent
    # Check parent and every ancestor for symlinks/junctions BEFORE mkdir(parents=True)
    pre_mkdir_link = _path_or_ancestor_is_link(parent)
    if pre_mkdir_link is not None:
        raise ReforgeRefused(f"TOCTOU symlink/junction detected on parent before mkdir: {pre_mkdir_link}")
    parent.mkdir(parents=True, exist_ok=True)
    parent_link = _path_or_ancestor_is_link(parent)
    if parent_link is not None:
        raise ReforgeRefused(f"TOCTOU symlink/junction detected on parent: {parent_link}")

    fd, tmp_name = tempfile.mkstemp(prefix=".reforge_tmp_", dir=str(parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        # Re-check immediately before os.replace to prevent TOCTOU symlink swap
        post_link = _path_or_ancestor_is_link(target_path)
        if post_link is not None:
            raise ReforgeRefused(f"TOCTOU symlink/junction detected before replace: {post_link}")
        os.replace(str(tmp_path), str(target_path))
    except BaseException:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


class ReforgeGate:
    """Bounded Reforge policy gate with isolated dry-run, R3 Ed25519 grant apply, and 1-step rollback."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        user_verifier: Ed25519Verifier,
        store_verifier: Ed25519Verifier | None = None,
        clock: Callable[[], float] = time.time,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        stop_latched: bool = False,
        guest_mode: bool = False,
        forbid_container_paths: bool = True,
        allowed_workspace_roots: Iterable[str | Path] | None = None,
    ) -> None:
        if user_verifier is None or not isinstance(user_verifier, Ed25519Verifier):
            raise TypeError("user_verifier must be an Ed25519Verifier instance")
        if store_verifier is not None:
            if not isinstance(store_verifier, Ed25519Verifier):
                raise TypeError("store_verifier must be an Ed25519Verifier instance")
            if store_verifier.public_bytes == user_verifier.public_bytes:
                raise ValueError("user_verifier must use a distinct key from store_verifier")

        self.path = assert_local_sqlite_path(db_path) if forbid_container_paths else Path(db_path)
        _reject_links(self.path)
        parent_link = _path_or_ancestor_is_link(self.path.parent)
        if parent_link is not None:
            raise ReforgeRefused(f"symlink/junction refused before mkdir: {parent_link}")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _reject_links(self.path)
        self.user_verifier = user_verifier
        self.store_verifier = store_verifier
        self._clock = clock
        self._busy = int(busy_timeout_ms)
        self.stop_latched = bool(stop_latched)
        self.guest_mode = bool(guest_mode)
        if allowed_workspace_roots is None:
            self.allowed_workspace_roots: tuple[Path, ...] | None = None
        else:
            raw_roots = (
                [allowed_workspace_roots]
                if isinstance(allowed_workspace_roots, (str, Path))
                else list(allowed_workspace_roots)
            )
            self.allowed_workspace_roots = tuple(
                Path(os.path.abspath(str(r))).resolve(strict=False) for r in raw_roots
            )

        c = self._conn()
        try:
            mode = str(c.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower()
            if mode != "wal":
                raise RuntimeError(f"WAL unavailable on {self.path} (got {mode!r})")
            c.executescript(_SCHEMA)
        finally:
            c.close()

    def _check_allowed_workspace_root(self, ws_abs: Path) -> list[str]:
        """Verify ws_abs resolves inside one of allowed_workspace_roots if configured."""
        if self.allowed_workspace_roots is None:
            return []
        ws_resolved = ws_abs.resolve(strict=False)
        for allowed_root in self.allowed_workspace_roots:
            try:
                ws_resolved.relative_to(allowed_root)
                return []
            except ValueError:
                continue
        return [
            f"workspace_root_not_allowed: {ws_resolved} is outside allowed_workspace_roots"
        ]

    def _conn(self) -> sqlite3.Connection:
        _reject_links(self.path)
        c = sqlite3.connect(str(self.path), timeout=self._busy / 1000.0, isolation_level=None)
        c.execute(f"PRAGMA busy_timeout={self._busy}")
        c.execute("PRAGMA synchronous=FULL")
        c.execute("PRAGMA foreign_keys=ON")
        return c

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        c = self._conn()
        try:
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
            except BaseException:
                try:
                    c.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            c.execute("COMMIT")
        finally:
            c.close()

    def _check_runtime_guards(
        self,
        actor: str,
        *,
        stop_latched: bool | None = None,
        guest_mode: bool | None = None,
        check_stop_latch: bool = True,
    ) -> None:
        if actor != "user":
            raise ReforgeRefused(f"M3: user actor required, got {actor!r}")
        if self.guest_mode or bool(guest_mode):
            raise ReforgeRefused("guest_mode active: reforge operation refused")
        if check_stop_latch and (self.stop_latched or bool(stop_latched)):
            raise ReforgeRefused("stop_latched active: reforge operation refused")

    def forbidden_zones(self) -> list[str]:
        """Return the immutable forbidden zones list (JSON-serializable)."""
        return forbidden_zones()

    def _audit(
        self,
        conn: sqlite3.Connection,
        proposal_id: str,
        event: str,
        actor: str,
        detail: dict[str, Any],
        now: float,
    ) -> None:
        conn.execute(
            "INSERT INTO reforge_audit(proposal_id, event, actor, detail_json, ts_utc) "
            "VALUES (?,?,?,?,?)",
            (proposal_id, event, actor, json.dumps(detail, sort_keys=True), now),
        )

    def _record_proposal(
        self,
        *,
        proposal_id: str,
        adaptation_class: str,
        title: str,
        rationale: str,
        actor: str,
        workspace_root_str: str,
        target_paths: list[str],
        status: str,
        reasons: list[str],
        before_sha256: str | None,
        after_sha256: str | None,
        proposal_sha256: str,
        diff_text: str | None,
        file_updates: dict[str, str] | None,
        staged_files: dict[str, dict[str, Any]] | None,
        now: float,
    ) -> dict[str, Any]:
        with self._tx() as conn:
            conn.execute(
                """
                INSERT INTO reforge_proposals(
                    proposal_id, adaptation_class, title, rationale, actor, workspace_root,
                    target_paths_json, status, reasons_json, before_sha256, after_sha256,
                    proposal_sha256, diff_text, file_updates_json, staged_files_json,
                    grant_json, created_utc, applied_utc, rolled_back_utc
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,?,NULL,NULL)
                """,
                (
                    proposal_id,
                    adaptation_class,
                    title,
                    rationale,
                    actor,
                    workspace_root_str,
                    json.dumps(target_paths),
                    status,
                    json.dumps(reasons),
                    before_sha256,
                    after_sha256,
                    proposal_sha256,
                    diff_text,
                    json.dumps(file_updates, sort_keys=True) if file_updates is not None else None,
                    json.dumps(staged_files, sort_keys=True) if staged_files is not None else None,
                    now,
                ),
            )
            self._audit(
                conn,
                proposal_id,
                "propose",
                actor,
                {"status": status, "reasons": reasons, "proposal_sha256": proposal_sha256},
                now,
            )

        file_summary = (
            {
                rel: {
                    "existed_before": info["existed_before"],
                    "before_sha256": info["before_sha256"],
                    "existed_after": info["existed_after"],
                    "after_sha256": info["after_sha256"],
                }
                for rel, info in sorted(staged_files.items())
            }
            if staged_files is not None
            else {}
        )
        return {
            "proposal_id": proposal_id,
            "adaptation_class": adaptation_class,
            "title": title,
            "rationale": rationale,
            "actor": actor,
            "workspace_root": workspace_root_str,
            "target_paths": list(target_paths),
            "status": status,
            "reasons": list(reasons),
            "before_sha256": before_sha256,
            "after_sha256": after_sha256,
            "proposal_sha256": proposal_sha256,
            "files": file_summary,
            "created_utc": now,
            "applied_utc": None,
            "rolled_back_utc": None,
            "requires_r3_grant": True,
        }

    # ---- propose & isolated dry-run ---------------------------------------------------------
    def propose(
        self,
        workspace_root: str | Path,
        adaptation_class: str,
        title: str,
        rationale: str,
        target_paths: Iterable[str],
        diff_text: str | None = None,
        file_updates: dict[str, str] | None = None,
        actor: str = "user",
        *,
        stop_latched: bool | None = None,
        guest_mode: bool | None = None,
    ) -> dict[str, Any]:
        """Validate policy & forbidden zones, perform isolated dry-run, and record proposal."""
        self._check_runtime_guards(actor, stop_latched=stop_latched, guest_mode=guest_mode)

        now = float(self._clock())
        proposal_id = f"rfg-{uuid.uuid4().hex[:16]}"
        ws_abs = Path(os.path.abspath(str(workspace_root)))
        ws_str = str(ws_abs)
        title_s = str(title).strip()
        rationale_s = str(rationale).strip()
        raw_targets = list(target_paths) if not isinstance(target_paths, (str, bytes)) else [str(target_paths)]

        reasons: list[str] = []

        if adaptation_class not in ADAPTATION_CLASSES:
            reasons.append(f"invalid_adaptation_class: expected one of {ADAPTATION_CLASSES}, got {adaptation_class!r}")
        if not title_s:
            reasons.append("invalid_proposal: title must be non-empty")
        if not rationale_s:
            reasons.append("invalid_proposal: rationale must be non-empty")
        if not raw_targets:
            reasons.append("invalid_proposal: target_paths must be non-empty")
        if len(raw_targets) > MAX_TARGET_FILES:
            reasons.append(f"bounded_limit_exceeded: too many target files ({len(raw_targets)} > {MAX_TARGET_FILES})")

        # Validate input mode: exactly one of diff_text or file_updates
        has_diff = diff_text is not None
        has_updates = file_updates is not None
        if has_diff and has_updates:
            reasons.append("invalid_proposal: specify either diff_text or file_updates, not both")
        elif not has_diff and not has_updates:
            reasons.append("invalid_proposal: either diff_text or file_updates is required")

        if adaptation_class == A3_HARNESS_CODE and not has_diff:
            reasons.append("a3_requires_diff: A3_HARNESS_CODE requires a unified diff_text")

        if has_diff:
            if not isinstance(diff_text, str) or not diff_text.strip():
                reasons.append("invalid_diff: diff_text must be a non-empty string")
            elif len(diff_text.encode("utf-8")) > MAX_DIFF_BYTES:
                reasons.append(
                    f"bounded_limit_exceeded: diff_text exceeds {MAX_DIFF_BYTES} bytes"
                )

        if has_updates:
            if not isinstance(file_updates, dict) or not file_updates:
                reasons.append("invalid_file_updates: file_updates must be a non-empty dict[str, str]")

        # Validate workspace_root itself (allowed roots, existence, links, and resolved forbidden zones)
        reasons.extend(self._check_allowed_workspace_root(ws_abs))
        reasons.extend(_check_abs_path_forbidden_zones(ws_abs, label="workspace_root"))
        if not ws_abs.exists() or not ws_abs.is_dir():
            reasons.append(f"invalid_workspace: workspace_root does not exist or is not a directory: {ws_abs}")
        else:
            ws_link = _path_or_ancestor_is_link(ws_abs)
            if ws_link is not None:
                reasons.append(f"symlink_forbidden: workspace_root or ancestor is a symlink/junction: {ws_link}")

        # Validate & normalize every target path against forbidden zones (relative + resolved abs) + adaptation class + confinement
        normalized_targets: list[str] = []
        seen_lower: set[str] = set()
        resolved_targets: dict[str, Path] = {}

        for raw_p in raw_targets:
            norm_p, path_reasons = normalize_and_validate_path(raw_p)
            reasons.extend(path_reasons)
            if norm_p is None:
                continue
            low = norm_p.lower()
            if low in seen_lower:
                reasons.append(f"duplicate_target_path: {norm_p}")
                continue
            seen_lower.add(low)
            normalized_targets.append(norm_p)
            if adaptation_class in ADAPTATION_CLASSES:
                reasons.extend(_check_adaptation_path(adaptation_class, norm_p))
            candidate_abs = Path(os.path.abspath(str(ws_abs / norm_p)))
            reasons.extend(_check_abs_path_forbidden_zones(candidate_abs, label="target_path"))
            if ws_abs.exists() and ws_abs.is_dir():
                target_abs, conf_reasons = _check_workspace_confinement(ws_abs, norm_p)
                reasons.extend(conf_reasons)
                if target_abs is not None:
                    reasons.extend(_check_abs_path_forbidden_zones(target_abs, label="target_path"))
                    resolved_targets[norm_p] = target_abs

        # Validate diff_text via patch_gate.validate_patch (fail-closed!)
        parsed_sections: list[dict[str, Any]] = []
        if has_diff and isinstance(diff_text, str) and diff_text.strip():
            patch_res = validate_patch(diff_text)
            if not patch_res["accepted"]:
                for r in patch_res["rejected_reasons"]:
                    reasons.append(f"patch_gate_rejected: {r}")

            diff_files_norm: list[str] = []
            for df in patch_res["files"]:
                df_norm, df_reasons = normalize_and_validate_path(df)
                reasons.extend(df_reasons)
                if df_norm is not None:
                    diff_files_norm.append(df_norm)
                    if adaptation_class in ADAPTATION_CLASSES:
                        reasons.extend(_check_adaptation_path(adaptation_class, df_norm))

            sections, parse_errors = _parse_unified_diff(diff_text)
            reasons.extend(parse_errors)
            sec_paths: list[str] = []
            sec_seen_lower: set[str] = set()
            for sec in sections:
                s_norm, s_reasons = normalize_and_validate_path(sec["rel_raw"])
                reasons.extend(s_reasons)
                if s_norm is not None:
                    if s_norm.lower() in sec_seen_lower:
                        reasons.append(f"duplicate_diff_section: {s_norm}")
                    sec_seen_lower.add(s_norm.lower())
                    sec["rel_norm"] = s_norm
                    sec_paths.append(s_norm)
            parsed_sections = sections

            if not reasons:
                if sorted(p.lower() for p in sec_paths) != sorted(p.lower() for p in normalized_targets):
                    reasons.append(
                        f"target_path_mismatch: diff files {sorted(sec_paths)} do not match "
                        f"declared target_paths {sorted(normalized_targets)}"
                    )
                if sorted(p.lower() for p in diff_files_norm) != sorted(p.lower() for p in normalized_targets):
                    reasons.append(
                        f"target_path_mismatch: patch_gate files {sorted(diff_files_norm)} do not match "
                        f"declared target_paths {sorted(normalized_targets)}"
                    )

        # Validate file_updates keys & values
        norm_updates: dict[str, str] | None = None
        if has_updates and isinstance(file_updates, dict):
            norm_updates = {}
            upd_lower_seen: set[str] = set()
            for k, v in file_updates.items():
                k_norm, k_reasons = normalize_and_validate_path(k)
                reasons.extend(k_reasons)
                if not isinstance(v, str):
                    reasons.append(f"invalid_file_update: content for {k!r} must be str")
                    continue
                if len(v.encode("utf-8")) > MAX_DIFF_BYTES:
                    reasons.append(f"bounded_limit_exceeded: update for {k!r} exceeds {MAX_DIFF_BYTES} bytes")
                if k_norm is None:
                    continue
                if k_norm.lower() in upd_lower_seen:
                    reasons.append(f"duplicate_file_update: {k_norm}")
                    continue
                upd_lower_seen.add(k_norm.lower())
                norm_updates[k_norm] = v
                if adaptation_class in ADAPTATION_CLASSES:
                    reasons.extend(_check_adaptation_path(adaptation_class, k_norm))

            if not reasons:
                if sorted(p.lower() for p in norm_updates) != sorted(p.lower() for p in normalized_targets):
                    reasons.append(
                        f"target_path_mismatch: file_updates keys {sorted(norm_updates)} do not match "
                        f"declared target_paths {sorted(normalized_targets)}"
                    )

        # Deduplicate reasons while preserving order
        reasons = list(dict.fromkeys(reasons))

        if reasons:
            rejected_targets = normalized_targets if normalized_targets else [str(p) for p in raw_targets]
            rejected_sha256 = _compute_proposal_sha256(
                adaptation_class=adaptation_class,
                title=title_s,
                rationale=rationale_s,
                workspace_root=ws_str,
                target_paths=rejected_targets,
                before_sha256=None,
                after_sha256=None,
                diff_text=diff_text if isinstance(diff_text, str) else None,
                file_updates=norm_updates,
            )
            return self._record_proposal(
                proposal_id=proposal_id,
                adaptation_class=adaptation_class,
                title=title_s,
                rationale=rationale_s,
                actor=actor,
                workspace_root_str=ws_str,
                target_paths=rejected_targets,
                status="rejected",
                reasons=reasons,
                before_sha256=None,
                after_sha256=None,
                proposal_sha256=rejected_sha256,
                diff_text=diff_text if isinstance(diff_text, str) else None,
                file_updates=norm_updates,
                staged_files=None,
                now=now,
            )

        # Isolated dry-run inside temporary staging copy (workspace_root is strictly read-only)
        before_entries: list[dict[str, Any]] = []
        after_entries: list[dict[str, Any]] = []
        staged_files: dict[str, dict[str, Any]] = {}
        dry_run_reasons: list[str] = []

        with tempfile.TemporaryDirectory(prefix="hive_reforge_dryrun_") as tmp_dir:
            staging_root = Path(tmp_dir)
            orig_bytes_map: dict[str, bytes | None] = {}

            for rel_norm in sorted(normalized_targets):
                src = resolved_targets[rel_norm]
                staged_dst = staging_root / rel_norm
                staged_dst.parent.mkdir(parents=True, exist_ok=True)
                if src.exists():
                    raw = src.read_bytes()
                    orig_bytes_map[rel_norm] = raw
                    staged_dst.write_bytes(raw)
                    before_entries.append(
                        {"path": rel_norm, "existed": True, "sha256": _sha256_bytes(raw)}
                    )
                else:
                    orig_bytes_map[rel_norm] = None
                    before_entries.append({"path": rel_norm, "existed": False, "sha256": None})

            if has_diff:
                section_by_lower = {sec["rel_norm"].lower(): sec for sec in parsed_sections}
                for rel_norm in sorted(normalized_targets):
                    sec = section_by_lower[rel_norm.lower()]
                    new_bytes, existed_after, err = _apply_section_to_bytes(sec, orig_bytes_map[rel_norm])
                    if err is not None:
                        dry_run_reasons.append(err)
                        continue
                    staged_dst = staging_root / rel_norm
                    if existed_after and new_bytes is not None:
                        content_errs = _validate_staged_content(adaptation_class, rel_norm, new_bytes)
                        if content_errs:
                            dry_run_reasons.extend(content_errs)
                            continue
                        staged_dst.parent.mkdir(parents=True, exist_ok=True)
                        staged_dst.write_bytes(new_bytes)
                    else:
                        if staged_dst.exists():
                            staged_dst.unlink()
            else:
                assert norm_updates is not None
                upd_by_lower = {k.lower(): v for k, v in norm_updates.items()}
                for rel_norm in sorted(normalized_targets):
                    new_bytes = upd_by_lower[rel_norm.lower()].encode("utf-8")
                    content_errs = _validate_staged_content(adaptation_class, rel_norm, new_bytes)
                    if content_errs:
                        dry_run_reasons.extend(content_errs)
                        continue
                    staged_dst = staging_root / rel_norm
                    staged_dst.parent.mkdir(parents=True, exist_ok=True)
                    staged_dst.write_bytes(new_bytes)

            if not dry_run_reasons:
                for rel_norm in sorted(normalized_targets):
                    staged_dst = staging_root / rel_norm
                    orig_b = orig_bytes_map[rel_norm]
                    b_sha = _sha256_bytes(orig_b) if orig_b is not None else None
                    if staged_dst.exists():
                        after_b = staged_dst.read_bytes()
                        a_sha = _sha256_bytes(after_b)
                        after_entries.append({"path": rel_norm, "existed": True, "sha256": a_sha})
                        staged_files[rel_norm] = {
                            "existed_before": orig_b is not None,
                            "before_sha256": b_sha,
                            "existed_after": True,
                            "after_sha256": a_sha,
                            "after_b64": base64.b64encode(after_b).decode("ascii"),
                        }
                    else:
                        after_entries.append({"path": rel_norm, "existed": False, "sha256": None})
                        staged_files[rel_norm] = {
                            "existed_before": orig_b is not None,
                            "before_sha256": b_sha,
                            "existed_after": False,
                            "after_sha256": None,
                            "after_b64": None,
                        }

        before_sha256 = _aggregate_state_sha256(before_entries)
        after_sha256 = _aggregate_state_sha256(after_entries) if not dry_run_reasons else None
        status = "rejected" if dry_run_reasons else "proposed_dry_run_ok"
        proposal_sha256 = _compute_proposal_sha256(
            adaptation_class=adaptation_class,
            title=title_s,
            rationale=rationale_s,
            workspace_root=ws_str,
            target_paths=sorted(normalized_targets),
            before_sha256=before_sha256,
            after_sha256=after_sha256,
            diff_text=diff_text if isinstance(diff_text, str) else None,
            file_updates=norm_updates,
        )

        return self._record_proposal(
            proposal_id=proposal_id,
            adaptation_class=adaptation_class,
            title=title_s,
            rationale=rationale_s,
            actor=actor,
            workspace_root_str=ws_str,
            target_paths=sorted(normalized_targets),
            status=status,
            reasons=list(dict.fromkeys(dry_run_reasons)),
            before_sha256=before_sha256,
            after_sha256=after_sha256,
            proposal_sha256=proposal_sha256,
            diff_text=diff_text if isinstance(diff_text, str) else None,
            file_updates=norm_updates,
            staged_files=staged_files if not dry_run_reasons else None,
            now=now,
        )

    # ---- R3 grant verification --------------------------------------------------------------
    def _verify_r3_grant(
        self,
        grant: Any,
        proposal: dict[str, Any],
        now: float,
    ) -> tuple[str, str]:
        """Verify Ed25519 R3 grant envelope strictly; return (sig_hex, grant_digest) or raise ReforgeGrantError."""
        if not isinstance(grant, dict):
            raise ReforgeGrantError("R3 grant must be a JSON object")

        keys = set(grant.keys())
        missing = set(_GRANT_ALL_KEYS) - keys
        extra = keys - set(_GRANT_ALL_KEYS)
        if missing:
            raise ReforgeGrantError(f"R3 grant missing required fields: {sorted(missing)}")
        if extra:
            raise ReforgeGrantError(f"R3 grant contains unexpected fields: {sorted(extra)}")

        sig_hex = grant.get("sig_hex")
        if not isinstance(sig_hex, str) or _CANONICAL_SIG_HEX_RE.fullmatch(sig_hex) is None:
            raise ReforgeGrantError(
                "R3 grant sig_hex must be a canonical 128-char lowercase hex Ed25519 signature"
            )

        if grant["risk_class"] != RISK_CLASS_R3:
            raise ReforgeGrantError(f"R3 grant risk_class must be 'R3', got {grant['risk_class']!r}")

        issued_at = grant["issued_at"]
        expires_at = grant["expires_at"]
        if not _is_finite_number(issued_at):
            raise ReforgeGrantError(f"R3 grant issued_at must be a finite number (not bool), got {issued_at!r}")
        if not _is_finite_number(expires_at):
            raise ReforgeGrantError(f"R3 grant expires_at must be a finite number (not bool), got {expires_at!r}")

        try:
            iss_f = float(issued_at)
            exp_f = float(expires_at)
        except (OverflowError, ValueError) as exc:
            raise ReforgeGrantError("R3 grant timestamp overflow or invalid float conversion") from exc
        if not math.isfinite(iss_f) or not math.isfinite(exp_f):
            raise ReforgeGrantError("R3 grant timestamps must be finite")
        if exp_f <= iss_f:
            raise ReforgeGrantError("R3 grant expires_at must be greater than issued_at")
        if (exp_f - iss_f) > MAX_GRANT_TTL_S:
            raise ReforgeGrantError(
                f"R3 grant TTL exceeds maximum {MAX_GRANT_TTL_S}s (got {exp_f - iss_f}s)"
            )
        if iss_f > (now + MAX_GRANT_CLOCK_SKEW_S):
            raise ReforgeGrantError(
                f"R3 grant issued_at is too far in the future ({iss_f} > {now + MAX_GRANT_CLOCK_SKEW_S})"
            )
        if now >= exp_f:
            raise ReforgeGrantError(f"R3 grant expired at {exp_f} (now={now})")

        # Verify proposal bindings
        if grant["proposal_id"] != proposal["proposal_id"]:
            raise ReforgeGrantError("R3 grant proposal_id mismatch")
        if grant["proposal_sha256"] != proposal["proposal_sha256"]:
            raise ReforgeGrantError("R3 grant proposal_sha256 mismatch")
        if grant["adaptation_class"] != proposal["adaptation_class"]:
            raise ReforgeGrantError("R3 grant adaptation_class mismatch")

        grant_targets = grant["target_paths"]
        if not isinstance(grant_targets, list) or not all(isinstance(p, str) for p in grant_targets):
            raise ReforgeGrantError("R3 grant target_paths must be a list of strings")
        if sorted(grant_targets) != sorted(proposal["target_paths"]) or len(grant_targets) != len(
            proposal["target_paths"]
        ):
            raise ReforgeGrantError("R3 grant target_paths mismatch")

        # Verify Ed25519 signature under DOMAIN_REFORGE_GRANT using user_verifier only
        payload = {k: grant[k] for k in _GRANT_PAYLOAD_KEYS}
        try:
            self.user_verifier.verify(DOMAIN_REFORGE_GRANT, payload, sig_hex)
        except (BadSignatureError, StoreWriteRejected) as exc:
            raise ReforgeGrantError("R3 grant signature verification failed") from exc

        grant_digest = _sha256_bytes(canonical_bytes(grant))
        return sig_hex, grant_digest

    # ---- R3 grant-gated apply ---------------------------------------------------------------
    def apply(
        self,
        proposal_id: str,
        grant: Any,
        actor: str = "user",
        *,
        stop_latched: bool | None = None,
        guest_mode: bool | None = None,
    ) -> dict[str, Any]:
        """Apply a dry-run-verified proposal after validating an Ed25519 user-signed R3 grant."""
        self._check_runtime_guards(actor, stop_latched=stop_latched, guest_mode=guest_mode)
        now = float(self._clock())

        proposal_row = self._load_full_proposal(proposal_id)
        if proposal_row is None:
            raise ReforgeRefused(f"unknown proposal: {proposal_id!r}")
        if proposal_row["status"] != "proposed_dry_run_ok":
            raise ReforgeRefused(
                f"proposal {proposal_id} cannot be applied in status {proposal_row['status']!r}"
            )

        # Defense-in-depth: re-verify workspace_root, forbidden zones (relative + resolved abs), & adaptation class even with a valid R3 grant
        ws_abs = Path(os.path.abspath(proposal_row["workspace_root"]))
        allowed_reasons = self._check_allowed_workspace_root(ws_abs)
        if allowed_reasons:
            raise ReforgeRefused(f"workspace_root refused at apply: {allowed_reasons}")
        ws_fz_reasons = _check_abs_path_forbidden_zones(ws_abs, label="workspace_root")
        if ws_fz_reasons:
            raise ReforgeRefused(f"forbidden workspace_root refused at apply: {ws_fz_reasons}")

        target_paths: list[str] = proposal_row["target_paths"]
        adaptation_class: str = proposal_row["adaptation_class"]
        if not isinstance(target_paths, list) or not target_paths:
            raise ReforgeRefused("proposal has no target paths")
        for rel in target_paths:
            norm, p_reasons = normalize_and_validate_path(rel)
            if norm is None or p_reasons or norm != rel:
                raise ReforgeRefused(f"forbidden/invalid target path refused at apply: {p_reasons or rel}")
            cls_reasons = _check_adaptation_path(adaptation_class, norm)
            if cls_reasons:
                raise ReforgeRefused(f"adaptation policy refused at apply: {cls_reasons}")
            t_fz_reasons = _check_abs_path_forbidden_zones(
                Path(os.path.abspath(str(ws_abs / norm))), label="target_path"
            )
            if t_fz_reasons:
                raise ReforgeRefused(f"forbidden target path refused at apply: {t_fz_reasons}")

        # Verify R3 grant cryptographically (forged / wrong domain / store key / expired / mismatch)
        sig_hex, grant_digest = self._verify_r3_grant(grant, proposal_row, now)

        staged_files: dict[str, dict[str, Any]] | None = proposal_row["staged_files"]
        if not isinstance(staged_files, dict) or not staged_files:
            raise ReforgeRefused("proposal has no staged dry-run snapshot")
        if set(staged_files.keys()) != set(target_paths):
            raise ReforgeRefused(
                "staged snapshot integrity mismatch: staged file keys do not match proposal target_paths"
            )

        # Decode every staged entry's after_b64 bytes, recompute combined after_sha256 & proposal_sha256 BEFORE touching SQLite or disk
        after_bytes_map: dict[str, bytes | None] = {}
        recomputed_after_entries: list[dict[str, Any]] = []
        for rel in sorted(target_paths):
            info = staged_files[rel]
            if not isinstance(info, dict) or not isinstance(info.get("existed_after"), bool):
                raise ReforgeRefused(f"staged snapshot malformed for {rel}")
            if info["existed_after"]:
                after_b64 = info.get("after_b64")
                expected_entry_sha = info.get("after_sha256")
                if not isinstance(after_b64, str) or not isinstance(expected_entry_sha, str):
                    raise ReforgeRefused(f"staged snapshot missing after_b64/after_sha256 for {rel}")
                try:
                    raw_after = base64.b64decode(after_b64.encode("ascii"), validate=True)
                except (ValueError, TypeError) as exc:
                    raise ReforgeRefused(f"staged snapshot invalid base64 for {rel}") from exc
                actual_after_sha = _sha256_bytes(raw_after)
                if actual_after_sha != expected_entry_sha:
                    raise ReforgeRefused(f"staged snapshot integrity mismatch for {rel}")
                content_errs = _validate_staged_content(adaptation_class, rel, raw_after)
                if content_errs:
                    raise ReforgeRefused(f"staged content policy failed at apply for {rel}: {content_errs}")
                after_bytes_map[rel] = raw_after
                recomputed_after_entries.append({"path": rel, "existed": True, "sha256": actual_after_sha})
            else:
                if info.get("after_b64") is not None or info.get("after_sha256") is not None:
                    raise ReforgeRefused(f"staged snapshot inconsistent delete entry for {rel}")
                after_bytes_map[rel] = None
                recomputed_after_entries.append({"path": rel, "existed": False, "sha256": None})

        recomputed_after_sha256 = _aggregate_state_sha256(recomputed_after_entries)
        if recomputed_after_sha256 != proposal_row["after_sha256"]:
            raise ReforgeRefused(
                "staged snapshot integrity mismatch: recomputed combined after_sha256 does not match proposal"
            )

        recomputed_proposal_sha256 = _compute_proposal_sha256(
            adaptation_class=adaptation_class,
            title=proposal_row["title"],
            rationale=proposal_row["rationale"],
            workspace_root=proposal_row["workspace_root"],
            target_paths=sorted(target_paths),
            before_sha256=proposal_row["before_sha256"],
            after_sha256=recomputed_after_sha256,
            diff_text=proposal_row["diff_text"],
            file_updates=proposal_row["file_updates"],
        )
        if (
            recomputed_proposal_sha256 != proposal_row["proposal_sha256"]
            or recomputed_proposal_sha256 != grant["proposal_sha256"]
        ):
            raise ReforgeRefused(
                "proposal integrity mismatch: recomputed proposal_sha256 does not match stored or granted digest"
            )

        target_map: dict[str, Path] = {}
        current_bytes_map: dict[str, bytes | None] = {}
        current_entries: list[dict[str, Any]] = []
        created_dirs_map: dict[str, list[str]] = {}

        for rel in sorted(target_paths):
            t_abs, conf_reasons = _check_workspace_confinement(ws_abs, rel)
            if t_abs is None or conf_reasons:
                raise ReforgeRefused(f"workspace confinement failed at apply: {conf_reasons}")
            t_abs_fz = _check_abs_path_forbidden_zones(t_abs, label="target_path")
            if t_abs_fz:
                raise ReforgeRefused(f"forbidden resolved target path refused at apply: {t_abs_fz}")
            target_map[rel] = t_abs
            if t_abs.exists():
                raw = t_abs.read_bytes()
                current_bytes_map[rel] = raw
                current_entries.append({"path": rel, "existed": True, "sha256": _sha256_bytes(raw)})
                created_dirs_map[rel] = []
            else:
                current_bytes_map[rel] = None
                current_entries.append({"path": rel, "existed": False, "sha256": None})
                # Record non-existent parent dirs inside ws_abs so rollback can prune empty ones
                new_dirs: list[str] = []
                cur_dir = t_abs.parent
                while cur_dir != ws_abs and not cur_dir.exists():
                    new_dirs.append(cur_dir.relative_to(ws_abs).as_posix())
                    cur_dir = cur_dir.parent
                created_dirs_map[rel] = new_dirs

        live_before_sha = _aggregate_state_sha256(current_entries)
        if live_before_sha != proposal_row["before_sha256"]:
            raise ReforgeRefused(
                "workspace drift detected: live workspace state no longer matches dry-run before_sha256"
            )

        # Transaction 1: claim grant (anti-replay), snapshot exact original bytes into SQLite, mark applying
        with self._tx() as conn:
            row = conn.execute(
                "SELECT status FROM reforge_proposals WHERE proposal_id=?", (proposal_id,)
            ).fetchone()
            if row is None or row[0] != "proposed_dry_run_ok":
                raise ReforgeRefused(
                    f"proposal {proposal_id} is no longer eligible for apply (status={row[0] if row else None!r})"
                )
            existing_grant = conn.execute(
                "SELECT proposal_id FROM reforge_grants WHERE sig_hex=? OR grant_digest=?",
                (sig_hex, grant_digest),
            ).fetchone()
            if existing_grant is not None:
                raise ReforgeGrantError("R3 grant replay refused: grant signature already consumed")

            conn.execute(
                "INSERT INTO reforge_grants(sig_hex, grant_digest, proposal_id, used_utc) VALUES (?,?,?,?)",
                (sig_hex, grant_digest, proposal_id, now),
            )
            for rel in sorted(target_paths):
                orig_b = current_bytes_map[rel]
                conn.execute(
                    """
                    INSERT INTO reforge_backups(
                        proposal_id, rel_path, existed_before, before_sha256, original_bytes, created_dirs_json
                    ) VALUES (?,?,?,?,?,?)
                    """,
                    (
                        proposal_id,
                        rel,
                        1 if orig_b is not None else 0,
                        _sha256_bytes(orig_b) if orig_b is not None else None,
                        sqlite3.Binary(orig_b) if orig_b is not None else None,
                        json.dumps(created_dirs_map[rel]),
                    ),
                )
            conn.execute(
                "UPDATE reforge_proposals SET status='applying', grant_json=? WHERE proposal_id=?",
                (json.dumps(grant, sort_keys=True), proposal_id),
            )

        # Atomic filesystem writes with TOCTOU link re-checks; roll back immediately on any I/O failure
        written_rels: list[str] = []
        try:
            for rel in sorted(target_paths):
                t_abs = target_map[rel]
                new_b = after_bytes_map[rel]
                if new_b is not None:
                    _atomic_write_bytes(t_abs, new_b, ws_abs)
                    disk_b = t_abs.read_bytes()
                    if _sha256_bytes(disk_b) != staged_files[rel]["after_sha256"]:
                        raise ReforgeRefused(f"post-write hash verification failed for {rel}")
                else:
                    link = _path_or_ancestor_is_link(t_abs)
                    if link is not None:
                        raise ReforgeRefused(f"TOCTOU symlink/junction detected before delete: {link}")
                    if t_abs.exists():
                        t_abs.unlink()
                written_rels.append(rel)
        except BaseException:
            # Best-effort immediate restore of any files written so far
            for rel in reversed(written_rels):
                t_abs = target_map[rel]
                orig_b = current_bytes_map[rel]
                try:
                    if orig_b is not None:
                        _atomic_write_bytes(t_abs, orig_b, ws_abs)
                    elif t_abs.exists() and _path_or_ancestor_is_link(t_abs) is None:
                        t_abs.unlink()
                except BaseException:
                    pass
            with self._tx() as conn:
                conn.execute(
                    "UPDATE reforge_proposals SET status='apply_failed' WHERE proposal_id=?",
                    (proposal_id,),
                )
                self._audit(conn, proposal_id, "apply_failed", actor, {"written": written_rels}, self._clock())
            raise

        # Transaction 2: finalize applied status + audit record
        with self._tx() as conn:
            conn.execute(
                "UPDATE reforge_proposals SET status='applied', applied_utc=? WHERE proposal_id=?",
                (now, proposal_id),
            )
            self._audit(
                conn,
                proposal_id,
                "apply",
                actor,
                {
                    "grant_digest": grant_digest,
                    "before_sha256": proposal_row["before_sha256"],
                    "after_sha256": proposal_row["after_sha256"],
                },
                now,
            )

        return {
            "proposal_id": proposal_id,
            "status": "applied",
            "actor": actor,
            "adaptation_class": adaptation_class,
            "workspace_root": str(ws_abs),
            "target_paths": list(target_paths),
            "before_sha256": proposal_row["before_sha256"],
            "after_sha256": proposal_row["after_sha256"],
            "proposal_sha256": proposal_row["proposal_sha256"],
            "grant_digest": grant_digest,
            "applied_utc": now,
        }

    # ---- 1-step verified rollback -----------------------------------------------------------
    def rollback(
        self,
        proposal_id: str,
        actor: str = "user",
        *,
        guest_mode: bool | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """Restore exact backed-up bytes (or remove newly created files) and verify before_sha256."""
        self._check_runtime_guards(actor, guest_mode=guest_mode, check_stop_latch=False)
        now = float(self._clock())

        proposal_row = self._load_full_proposal(proposal_id)
        if proposal_row is None:
            raise ReforgeRefused(f"unknown proposal: {proposal_id!r}")
        if proposal_row["status"] != "applied":
            raise ReforgeRefused(
                f"proposal {proposal_id} cannot be rolled back in status {proposal_row['status']!r}"
            )

        ws_abs = Path(os.path.abspath(proposal_row["workspace_root"]))
        allowed_reasons = self._check_allowed_workspace_root(ws_abs)
        if allowed_reasons:
            raise ReforgeRefused(f"workspace_root refused at rollback: {allowed_reasons}")
        ws_fz_reasons = _check_abs_path_forbidden_zones(ws_abs, label="workspace_root")
        if ws_fz_reasons:
            raise ReforgeRefused(f"forbidden workspace_root refused at rollback: {ws_fz_reasons}")

        target_paths = proposal_row["target_paths"]
        if not isinstance(target_paths, list) or not target_paths or not all(isinstance(p, str) for p in target_paths):
            raise ReforgeRefused(f"proposal {proposal_id} has invalid target_paths")
        target_paths_set = set(target_paths)
        if len(target_paths_set) != len(target_paths):
            raise ReforgeRefused(f"proposal {proposal_id} has duplicate target_paths")

        c = self._conn()
        try:
            b_rows = c.execute(
                "SELECT rel_path, existed_before, before_sha256, original_bytes, created_dirs_json "
                "FROM reforge_backups WHERE proposal_id=? ORDER BY rel_path",
                (proposal_id,),
            ).fetchall()
        finally:
            c.close()

        if not b_rows:
            raise ReforgeRefused(f"no backup snapshot found for proposal {proposal_id}")

        # Phase 1: Validate EVERY SINGLE backup row and live workspace state BEFORE writing or deleting a single file
        backup_paths = [row[0] for row in b_rows]
        if len(set(backup_paths)) != len(backup_paths) or set(backup_paths) != target_paths_set:
            raise ReforgeRefused(
                f"corrupt backup: backup path set {sorted(backup_paths)} does not match "
                f"proposal target_paths {sorted(target_paths)}"
            )

        preflight_before_entries: list[dict[str, Any]] = []
        live_after_entries: list[dict[str, Any]] = []
        restore_plan: list[dict[str, Any]] = []
        staged_files = proposal_row.get("staged_files")

        for rel_path, existed_before_i, expected_sha, orig_blob, created_dirs_json in b_rows:
            if not isinstance(rel_path, str) or rel_path not in target_paths_set:
                raise ReforgeRefused(f"rollback backup path not in proposal target_paths: {rel_path!r}")

            norm_p, path_reasons = normalize_and_validate_path(rel_path)
            if norm_p is None or path_reasons or norm_p != rel_path:
                raise ReforgeRefused(
                    f"rollback forbidden/invalid backup path {rel_path!r}: {path_reasons or rel_path}"
                )

            t_abs, conf_reasons = _check_workspace_confinement(ws_abs, rel_path)
            if t_abs is None or conf_reasons:
                raise ReforgeRefused(f"rollback confinement/link check failed for {rel_path}: {conf_reasons}")

            t_fz_reasons = _check_abs_path_forbidden_zones(t_abs, label="target_path")
            if t_fz_reasons:
                raise ReforgeRefused(f"rollback forbidden target path refused for {rel_path}: {t_fz_reasons}")

            if existed_before_i not in (0, 1):
                raise ReforgeRefused(f"corrupt backup: invalid existed_before for {rel_path}")
            existed_before = bool(existed_before_i)

            orig_bytes: bytes | None = None
            created_dirs: list[str] = []
            if existed_before:
                if orig_blob is None:
                    raise ReforgeRefused(f"corrupt backup: missing original_bytes for {rel_path}")
                orig_bytes = bytes(orig_blob)
                actual_before_sha = _sha256_bytes(orig_bytes)
                if actual_before_sha != expected_sha:
                    raise ReforgeRefused(f"corrupt backup: stored bytes hash mismatch for {rel_path}")
                preflight_before_entries.append({"path": rel_path, "existed": True, "sha256": actual_before_sha})
            else:
                if orig_blob is not None or expected_sha is not None:
                    raise ReforgeRefused(f"corrupt backup: non-null backup payload for new file {rel_path}")
                try:
                    parsed_dirs = json.loads(created_dirs_json or "[]")
                except (ValueError, TypeError) as exc:
                    raise ReforgeRefused(f"corrupt backup: invalid created_dirs_json for {rel_path}") from exc
                if not isinstance(parsed_dirs, list) or not all(isinstance(d, str) for d in parsed_dirs):
                    raise ReforgeRefused(f"corrupt backup: invalid created_dirs list for {rel_path}")
                for rel_dir in parsed_dirs:
                    d_norm, d_reasons = normalize_and_validate_path(rel_dir)
                    if d_norm is None or d_reasons:
                        raise ReforgeRefused(
                            f"corrupt backup: forbidden/invalid created_dir {rel_dir!r} for {rel_path}: {d_reasons}"
                        )
                    d_abs = Path(os.path.abspath(str(ws_abs / d_norm)))
                    d_fz = _check_abs_path_forbidden_zones(d_abs, label="created_dir")
                    if d_fz:
                        raise ReforgeRefused(
                            f"corrupt backup: forbidden created_dir {rel_dir!r} for {rel_path}: {d_fz}"
                        )
                created_dirs = parsed_dirs
                preflight_before_entries.append({"path": rel_path, "existed": False, "sha256": None})

            # Inspect live disk state for post-apply drift verification
            if t_abs.exists():
                live_b = t_abs.read_bytes()
                live_sha = _sha256_bytes(live_b)
                live_after_entries.append({"path": rel_path, "existed": True, "sha256": live_sha})
                if not force and isinstance(staged_files, dict) and rel_path in staged_files:
                    s_info = staged_files[rel_path]
                    if not s_info.get("existed_after") or s_info.get("after_sha256") != live_sha:
                        raise ReforgeRefused(
                            f"post-apply drift detected for {rel_path}: live file no longer matches "
                            f"applied after_sha256 (pass force=True to override)"
                        )
            else:
                live_after_entries.append({"path": rel_path, "existed": False, "sha256": None})
                if not force and isinstance(staged_files, dict) and rel_path in staged_files:
                    s_info = staged_files[rel_path]
                    if s_info.get("existed_after"):
                        raise ReforgeRefused(
                            f"post-apply drift detected for {rel_path}: applied file was deleted or moved "
                            f"(pass force=True to override)"
                        )

            restore_plan.append(
                {
                    "rel_path": rel_path,
                    "t_abs": t_abs,
                    "existed_before": existed_before,
                    "expected_sha": expected_sha,
                    "orig_bytes": orig_bytes,
                    "created_dirs": created_dirs,
                }
            )

        preflight_before_sha = _aggregate_state_sha256(preflight_before_entries)
        if preflight_before_sha != proposal_row["before_sha256"]:
            raise ReforgeRefused(
                f"corrupt backup: aggregate before_sha256 mismatch (expected {proposal_row['before_sha256']}, "
                f"got {preflight_before_sha})"
            )

        if not force:
            live_after_sha = _aggregate_state_sha256(live_after_entries)
            if live_after_sha != proposal_row["after_sha256"]:
                raise ReforgeRefused(
                    f"post-apply drift detected: live workspace no longer matches applied after_sha256 "
                    f"(expected {proposal_row['after_sha256']}, got {live_after_sha}); pass force=True to override"
                )

        # Phase 2: ALL pre-flight checks passed for ALL rows -> perform atomic restores/deletions
        restored_entries: list[dict[str, Any]] = []
        file_receipts: list[dict[str, Any]] = []

        for item in restore_plan:
            rel_path = item["rel_path"]
            t_abs = item["t_abs"]
            existed_before = item["existed_before"]
            expected_sha = item["expected_sha"]

            if existed_before:
                orig_bytes = item["orig_bytes"]
                assert orig_bytes is not None
                _atomic_write_bytes(t_abs, orig_bytes, ws_abs)
                disk_bytes = t_abs.read_bytes()
                disk_sha = _sha256_bytes(disk_bytes)
                if disk_sha != expected_sha:
                    raise ReforgeRefused(
                        f"rollback verification failed for {rel_path}: expected {expected_sha}, got {disk_sha}"
                    )
                restored_entries.append({"path": rel_path, "existed": True, "sha256": disk_sha})
                file_receipts.append(
                    {
                        "path": rel_path,
                        "action": "restored",
                        "existed_before": True,
                        "before_sha256": expected_sha,
                        "restored_sha256": disk_sha,
                        "verified": True,
                    }
                )
            else:
                link = _path_or_ancestor_is_link(t_abs)
                if link is not None:
                    raise ReforgeRefused(f"TOCTOU symlink/junction detected during rollback delete: {link}")
                if t_abs.exists():
                    t_abs.unlink()
                if t_abs.exists():
                    raise ReforgeRefused(f"rollback failed to remove newly created file: {rel_path}")
                # Prune any directories created solely for this file if now empty
                for rel_dir in sorted(item["created_dirs"], key=len, reverse=True):
                    d_abs = Path(os.path.abspath(str(ws_abs / rel_dir)))
                    try:
                        d_abs.relative_to(ws_abs)
                    except ValueError:
                        continue
                    if d_abs == ws_abs:
                        continue
                    if d_abs.exists() and d_abs.is_dir() and _path_or_ancestor_is_link(d_abs) is None:
                        try:
                            d_abs.rmdir()
                        except OSError:
                            pass
                restored_entries.append({"path": rel_path, "existed": False, "sha256": None})
                file_receipts.append(
                    {
                        "path": rel_path,
                        "action": "removed",
                        "existed_before": False,
                        "before_sha256": None,
                        "restored_sha256": None,
                        "verified": True,
                    }
                )

        restored_sha256 = _aggregate_state_sha256(restored_entries)
        if restored_sha256 != proposal_row["before_sha256"]:
            raise ReforgeRefused(
                f"rollback aggregate verification failed: expected {proposal_row['before_sha256']}, "
                f"got {restored_sha256}"
            )

        with self._tx() as conn:
            conn.execute(
                "UPDATE reforge_proposals SET status='rolled_back', rolled_back_utc=? WHERE proposal_id=?",
                (now, proposal_id),
            )
            self._audit(
                conn,
                proposal_id,
                "rollback",
                actor,
                {
                    "before_sha256": proposal_row["before_sha256"],
                    "restored_sha256": restored_sha256,
                    "force": bool(force),
                },
                now,
            )

        return {
            "proposal_id": proposal_id,
            "status": "rolled_back",
            "actor": actor,
            "adaptation_class": proposal_row["adaptation_class"],
            "workspace_root": str(ws_abs),
            "target_paths": list(proposal_row["target_paths"]),
            "before_sha256": proposal_row["before_sha256"],
            "restored_sha256": restored_sha256,
            "verified": True,
            "files": file_receipts,
            "rolled_back_utc": now,
        }

    # ---- read-only listing & inspection -----------------------------------------------------
    def _row_to_summary(self, row: tuple[Any, ...]) -> dict[str, Any]:
        (
            proposal_id,
            adaptation_class,
            title,
            rationale,
            actor,
            workspace_root,
            target_paths_json,
            status,
            reasons_json,
            before_sha256,
            after_sha256,
            proposal_sha256,
            created_utc,
            applied_utc,
            rolled_back_utc,
        ) = row
        return {
            "proposal_id": proposal_id,
            "adaptation_class": adaptation_class,
            "title": title,
            "rationale": rationale,
            "actor": actor,
            "workspace_root": workspace_root,
            "target_paths": json.loads(target_paths_json),
            "status": status,
            "reasons": json.loads(reasons_json),
            "before_sha256": before_sha256,
            "after_sha256": after_sha256,
            "proposal_sha256": proposal_sha256,
            "created_utc": created_utc,
            "applied_utc": applied_utc,
            "rolled_back_utc": rolled_back_utc,
            "requires_r3_grant": True,
        }

    def _load_full_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        c = self._conn()
        try:
            row = c.execute(
                """
                SELECT proposal_id, adaptation_class, title, rationale, actor, workspace_root,
                       target_paths_json, status, reasons_json, before_sha256, after_sha256,
                       proposal_sha256, created_utc, applied_utc, rolled_back_utc,
                       staged_files_json, diff_text, file_updates_json
                FROM reforge_proposals WHERE proposal_id=?
                """,
                (proposal_id,),
            ).fetchone()
        finally:
            c.close()
        if row is None:
            return None
        summary = self._row_to_summary(row[:15])
        summary["staged_files"] = json.loads(row[15]) if row[15] else None
        summary["diff_text"] = row[16]
        summary["file_updates"] = json.loads(row[17]) if row[17] is not None else None
        return summary

    def get_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        """Read-only lookup of a single proposal summary (JSON-serializable)."""
        c = self._conn()
        try:
            row = c.execute(
                """
                SELECT proposal_id, adaptation_class, title, rationale, actor, workspace_root,
                       target_paths_json, status, reasons_json, before_sha256, after_sha256,
                       proposal_sha256, created_utc, applied_utc, rolled_back_utc
                FROM reforge_proposals WHERE proposal_id=?
                """,
                (proposal_id,),
            ).fetchone()
        finally:
            c.close()
        return self._row_to_summary(row) if row is not None else None

    def list_proposals(
        self,
        *,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Read-only JSON-serializable proposal summary suitable for GET /api/v4/reforge/proposals."""
        if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
            raise ValueError(f"limit must be a positive integer, got {limit!r}")
        c = self._conn()
        try:
            if status is not None:
                rows = c.execute(
                    """
                    SELECT proposal_id, adaptation_class, title, rationale, actor, workspace_root,
                           target_paths_json, status, reasons_json, before_sha256, after_sha256,
                           proposal_sha256, created_utc, applied_utc, rolled_back_utc
                    FROM reforge_proposals WHERE status=?
                    ORDER BY created_utc DESC, proposal_id DESC LIMIT ?
                    """,
                    (status, limit),
                ).fetchall()
            else:
                rows = c.execute(
                    """
                    SELECT proposal_id, adaptation_class, title, rationale, actor, workspace_root,
                           target_paths_json, status, reasons_json, before_sha256, after_sha256,
                           proposal_sha256, created_utc, applied_utc, rolled_back_utc
                    FROM reforge_proposals
                    ORDER BY created_utc DESC, proposal_id DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        finally:
            c.close()
        return [self._row_to_summary(r) for r in rows]


__all__ = [
    "A0_PARAMETER",
    "A1_CONFIG",
    "A1_EXCLUDED_CONFIGS",
    "A2_TOPOLOGY",
    "A3_HARNESS_CODE",
    "ADAPTATION_CLASSES",
    "DATA_CLASS_MAX",
    "DEFAULT_BUSY_TIMEOUT_MS",
    "DEFAULT_DB_NAME",
    "DOMAIN_REFORGE_GRANT",
    "FORBIDDEN_ZONES",
    "HANDSFREE_LEVEL",
    "MAX_DIFF_BYTES",
    "MAX_GRANT_CLOCK_SKEW_S",
    "MAX_GRANT_TTL_S",
    "MAX_TARGET_FILES",
    "RISK_CLASS_R3",
    "ReforgeGate",
    "ReforgeGrantError",
    "ReforgeRefused",
    "forbidden_zones",
    "is_forbidden_path",
    "normalize_and_validate_path",
    "sign_reforge_grant",
]

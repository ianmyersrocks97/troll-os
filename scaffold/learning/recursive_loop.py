"""Rank 6: recursive correction-learning loop with sealed-holdout promotion and automatic rollback.

Charter enforcement (§12 annotations):
- 1A (Finite containers): every round is bounded (n_trials, capped input length, capped corrections per call).
- 3A (On-device state): user corrections are P0; the loop, the Optuna study, the Ed25519 key and the HIVE
  Store all stay on this machine. `check_egress(..., is_local=True)` is asserted at construction.
- 3B (Graceful degradation): zero network; a candidate that cannot be proven never replaces the incumbent.
- 5A (Inspectable triggers): every activation, promotion and rollback is a history row plus a lineage record.
- M1 (One door): this module only proposes recipes; promotion requires a signed, sealed-holdout pass.
- M3 (Hive cannot edit the gate): the holdout is sealed (SHA-256) and exposes no case data to the optimizer.
- M7 (No pull-back): no streaks, XP or scarcity language is produced.
- §12: HANDSFREE_LEVEL and DATA_CLASS_MAX below; one smoke test lives in test_learning_and_tutor.py.

Flow: corrections -> deterministic dev/holdout split (per domain, by content hash) -> Optuna TPE over recipe
parameters on the dev set only -> candidate scored on the SealedHoldout beside the signed incumbent ->
Ed25519-sign + register in HIVE lineage -> provisional activation -> gate -> ACCEPTED, or REJECTED with an
automatic rollback to the prior signed incumbent.
"""
from __future__ import annotations

import calendar
import hashlib
import json
import math
import re
import string
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import optuna
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scaffold import hive_root  # noqa: E402

if str(hive_root.HIVE_SRC) not in sys.path:  # same bridge the Focus 3 coordinator uses
    sys.path.insert(0, str(hive_root.HIVE_SRC))

from hive import lineage  # noqa: E402
from hive.storage import Store  # noqa: E402
from scaffold.harmonia.egress import check_egress  # noqa: E402  (read-only import, Lane 1 owns harmonia)

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "learning.recursive_loop",
    "charter_subsections": ["1A", "3A", "3B", "5A", "M1", "M3", "M7"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "digest",
    "risk_tier": 1,
}

optuna.logging.set_verbosity(optuna.logging.WARNING)

MAX_TEXT = 4096
MAX_CORRECTIONS = 20000
_DOMAIN_RE = re.compile(r"^[A-Za-z0-9._-]{1,48}$")


# --------------------------------------------------------------------------- corrections + recipe
@dataclass(frozen=True)
class Correction:
    """One user correction: in `domain`, `input` should have produced `expected`."""

    domain: str
    input: str
    expected: str

    def __post_init__(self) -> None:
        if not isinstance(self.domain, str) or not _DOMAIN_RE.fullmatch(self.domain):
            raise ValueError(f"1A: domain must match {_DOMAIN_RE.pattern}")
        for name in ("input", "expected"):
            v = getattr(self, name)
            if not isinstance(v, str) or len(v) > MAX_TEXT:
                raise ValueError(f"1A: correction {name} must be a string of at most {MAX_TEXT} characters")

    @classmethod
    def coerce(cls, raw: Any) -> "Correction":
        if isinstance(raw, Correction):
            return raw
        if isinstance(raw, Mapping):
            return cls(raw["domain"], raw["input"], raw["expected"])
        d, i, e = raw
        return cls(d, i, e)


_MONTHS = {n.lower(): i for i, n in enumerate(calendar.month_name) if n}
_MONTHS.update({n.lower(): i for i, n in enumerate(calendar.month_abbr) if n})
_NUM_DATE = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})")
_YMD_DATE = re.compile(r"(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})")
_MDY_NAME = re.compile(r"([A-Za-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})")
_DMY_NAME = re.compile(r"(\d{1,2})(?:st|nd|rd|th)? ([A-Za-z]{3,9})\.?,? (\d{4})")


def _iso(y: int, m: int, d: int, original: str) -> str:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return original


def _to_iso_date(text: str, order: str) -> str:
    t = text.strip()
    if m := _YMD_DATE.fullmatch(t):
        return _iso(int(m[1]), int(m[2]), int(m[3]), text)
    if m := _NUM_DATE.fullmatch(t):
        a, b, y = int(m[1]), int(m[2]), int(m[3])
        return _iso(y, a, b, text) if order == "mdy" else _iso(y, b, a, text)
    if (m := _MDY_NAME.fullmatch(t)) and m[1].lower() in _MONTHS:
        return _iso(int(m[3]), _MONTHS[m[1].lower()], int(m[2]), text)
    if (m := _DMY_NAME.fullmatch(t)) and m[2].lower() in _MONTHS:
        return _iso(int(m[3]), _MONTHS[m[2].lower()], int(m[1]), text)
    return text


def _title(text: str) -> str:
    return re.sub(r"\S+", lambda m: m.group(0)[:1].upper() + m.group(0)[1:].lower(), text)


_PUNCT_EDGE = string.punctuation + " \t\r\n"

# Canonical execution order. Each op is a domain-agnostic text primitive; which ones a domain wants,
# and in which variant, is exactly what the optimizer learns from that domain's corrections.
BOOL_OPS: tuple[str, ...] = ("nfkc", "strip", "collapse_ws", "strip_punct", "thousands", "digits_only", "underscore")
CHOICES: dict[str, tuple[Any, ...]] = {
    **{op: (False, True) for op in BOOL_OPS},
    "date": ("none", "mdy", "dmy"),
    "case": ("none", "lower", "upper", "title"),
    "lookup_support": (0, 1, 2, 3),
}
IDENTITY_PARAMS: dict[str, Any] = {**{op: False for op in BOOL_OPS}, "date": "none", "case": "none", "lookup_support": 0}


@dataclass(frozen=True)
class Recipe:
    """Immutable, JSON-serializable text-transform recipe: parameters plus a learned token lookup."""

    params: Mapping[str, Any] = field(default_factory=lambda: dict(IDENTITY_PARAMS))
    lookup: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        full = {**IDENTITY_PARAMS, **dict(self.params)}
        for k, v in full.items():
            if k not in CHOICES or v not in CHOICES[k]:
                raise ValueError(f"recipe parameter {k}={v!r} is not in the search space")
        object.__setattr__(self, "params", full)
        object.__setattr__(self, "lookup", dict(sorted(self.lookup.items())))

    def apply(self, text: str) -> str:
        p, out = self.params, text
        if p["lookup_support"] and self.lookup:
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
        out = {"none": out, "lower": out.lower(), "upper": out.upper(), "title": _title(out)}[p["case"]]
        if p["underscore"]:
            out = re.sub(r"\s+", "_", out.strip())
        return out

    def complexity(self) -> int:
        p = self.params
        return (sum(bool(p[o]) for o in BOOL_OPS) + (p["date"] != "none") + (p["case"] != "none")
                + (1 if p["lookup_support"] and self.lookup else 0))

    def to_json(self) -> str:
        return json.dumps({"params": dict(self.params), "lookup": dict(self.lookup)}, sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_json(cls, text: str) -> "Recipe":
        raw = json.loads(text)
        return cls(raw["params"], raw.get("lookup", {}))

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.to_json().encode()).hexdigest()


def accuracy(recipe: Recipe, cases: Iterable[tuple[str, str]]) -> float:
    pairs = list(cases)
    if not pairs:
        raise ValueError("cannot score an empty case set")
    return sum(recipe.apply(i) == e for i, e in pairs) / len(pairs)


# --------------------------------------------------------------------------- sealed holdout + split
class SealedHoldout:
    """Unseen-case set sealed with SHA-256. It can only score a recipe; it has no accessor for its cases,
    and the optimizer entry point never receives it. Any mutation after sealing fails the seal check."""

    __slots__ = ("domain", "_cases", "seal")

    def __init__(self, domain: str, cases: Iterable[Correction]):
        pairs = sorted({(c.input, c.expected) for c in cases})
        if not pairs:
            raise ValueError("a sealed holdout needs at least one case")
        self.domain = domain
        self._cases = tuple(pairs)
        self.seal = self._digest()

    def _digest(self) -> str:
        return hashlib.sha256(json.dumps({"domain": self.domain, "cases": self._cases}, separators=(",", ":")).encode()).hexdigest()

    def __len__(self) -> int:
        return len(self._cases)

    def __repr__(self) -> str:
        return f"SealedHoldout(domain={self.domain!r}, n={len(self._cases)}, seal={self.seal[:12]}...)"

    def score(self, recipe: Recipe) -> float:
        if self._digest() != self.seal:
            raise PermissionError("M3: sealed holdout failed its SHA-256 seal check; refusing to score")
        return accuracy(recipe, self._cases)

    def input_hashes(self) -> frozenset[str]:  # lets callers prove disjointness without revealing text
        return frozenset(hashlib.sha256(i.encode()).hexdigest() for i, _ in self._cases)


def split_corrections(cases: Sequence[Correction], fraction: float = 0.34, min_holdout: int = 3,
                      min_dev: int = 3) -> tuple[list[Correction], SealedHoldout]:
    """Deterministic per-domain split by content hash. Identical inputs always land on the same side."""
    cleaned = [Correction.coerce(c) for c in cases]
    domains = {c.domain for c in cleaned}
    if len(domains) != 1:
        raise ValueError("split_corrections works on exactly one domain")
    by_input: dict[str, Correction] = {}
    for c in cleaned:
        by_input[c.input] = c  # last correction for an input wins
    ordered = sorted(by_input.values(), key=lambda c: hashlib.sha256((c.domain + "\x00" + c.input).encode()).hexdigest())
    n_hold = max(min_holdout, math.ceil(fraction * len(ordered)))
    if len(ordered) - n_hold < min_dev:
        raise ValueError(f"not enough corrections for domain {next(iter(domains))!r}: need at least {min_holdout + min_dev} distinct inputs")
    return ordered[n_hold:], SealedHoldout(next(iter(domains)), ordered[:n_hold])


# --------------------------------------------------------------------------- optimization (dev only)
def mine_token_fixes(dev: Iterable[Correction]) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {}
    for c in dev:
        a, b = c.input.split(), c.expected.split()
        if len(a) == len(b):
            for x, y in zip(a, b):
                if x != y:
                    counts.setdefault(x, {}).setdefault(y, 0)
                    counts[x][y] += 1
    return counts


def _lookup_for(counts: dict[str, dict[str, int]], support: int, base: Mapping[str, str]) -> dict[str, str]:
    if not support:
        return {}
    out = dict(base)
    for tok, fixes in counts.items():
        best = max(fixes.items(), key=lambda kv: (kv[1], kv[0]))
        if best[1] >= support and sum(1 for v in fixes.values() if v == best[1]) == 1:
            out[tok] = best[0]
    return out


def optimize_recipe(dev: Sequence[Correction], *, seed: int | None = 0, n_trials: int = 60,
                    warm_start: Recipe | None = None) -> tuple[Recipe, float]:
    """Optuna TPE over recipe parameters. Sees ONLY dev data: there is no holdout argument to leak through."""
    dev = list(dev)
    pairs = [(c.input, c.expected) for c in dev]
    counts = mine_token_fixes(dev)
    base_lookup = dict(warm_start.lookup) if warm_start else {}

    def build(params: Mapping[str, Any]) -> Recipe:
        return Recipe(params, _lookup_for(counts, params["lookup_support"], base_lookup))

    def objective(trial: optuna.Trial) -> float:
        params = {k: trial.suggest_categorical(k, list(v)) for k, v in CHOICES.items()}
        r = build(params)
        # Prefer simpler recipes, and make memorising one lookup entry per correction expensive (it cannot generalise).
        return accuracy(r, pairs) - 0.002 * r.complexity() - 0.25 * len(r.lookup) / max(1, len(pairs))

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed))
    study.enqueue_trial(dict(IDENTITY_PARAMS))
    if warm_start is not None:
        study.enqueue_trial(dict(warm_start.params))
    study.optimize(objective, n_trials=n_trials, show_progress_bar=False)
    best = build(study.best_trial.params)
    return best, accuracy(best, pairs)


# --------------------------------------------------------------------------- Ed25519 signing
def _canonical(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


class Signer:
    """Ed25519 signer. Pass a 32-byte seed for a reproducible key; the public key is pinned per domain."""

    def __init__(self, seed: bytes | None = None):
        if seed is not None and len(seed) != 32:
            raise ValueError("Ed25519 seed must be exactly 32 bytes")
        self._key = Ed25519PrivateKey.from_private_bytes(seed) if seed else Ed25519PrivateKey.generate()
        self.public_hex = self._key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()

    def sign(self, payload: Mapping[str, Any]) -> str:
        return self._key.sign(_canonical(payload)).hex()

    @staticmethod
    def verify(public_hex: str, payload: Mapping[str, Any], signature_hex: str) -> bool:
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_hex)).verify(bytes.fromhex(signature_hex), _canonical(payload))
            return True
        except (InvalidSignature, ValueError):
            return False


# --------------------------------------------------------------------------- the loop
@dataclass(frozen=True)
class Decision:
    domain: str
    status: str  # promoted | rolled_back | no_gain | stable
    reason: str
    active_genome: str
    candidate_genome: str | None = None
    candidate_holdout_score: float | None = None
    incumbent_holdout_score: float | None = None
    dev_score: float | None = None
    holdout_seal: str | None = None


class RecursiveLearner:
    """Learns per-domain recipes from user corrections and keeps a signed incumbent chain in the HIVE Store."""

    recipe_type: Any = Recipe  # self_tune.py keeps settings in the same signed chain

    def baseline(self, domain: str) -> Any:
        return self.recipe_type()

    def __init__(self, store: Store | str | Path, signer: Signer, *, seed: int | None = 0, n_trials: int = 60,
                 pass_threshold: float = 0.8, tolerance: float = 0.0, holdout_fraction: float = 0.34):
        check_egress("learning.recursive_loop.store", DATA_CLASS_MAX, is_local=True)
        self.store = store if isinstance(store, Store) else Store(store)
        self.signer, self.seed, self.n_trials = signer, seed, n_trials
        self.pass_threshold, self.tolerance, self.holdout_fraction = pass_threshold, tolerance, holdout_fraction

    # ---- store keys
    @staticmethod
    def _k(domain: str, leaf: str) -> str:
        if not _DOMAIN_RE.fullmatch(domain):
            raise ValueError("invalid domain")
        return f"learning/{domain}/{leaf}"

    def chain(self, domain: str) -> list[dict[str, Any]]:
        return self.store.get(self._k(domain, "chain"), [])

    def history(self, domain: str) -> list[dict[str, Any]]:
        return self.store.get(self._k(domain, "history"), [])

    def _log(self, domain: str, event: str, **info: Any) -> None:
        h = self.history(domain)
        h.append({"seq": len(h) + 1, "event": event, **info})
        self.store.set(self._k(domain, "history"), h)

    def incumbent(self, domain: str) -> dict[str, Any] | None:
        c = self.chain(domain)
        return c[-1] if c else None

    # ---- signature checks
    def _record_ok(self, domain: str, rec: Mapping[str, Any]) -> bool:
        pub = self.store.get(self._k(domain, "pubkey"))
        payload = rec["payload"]
        return (pub is not None and payload["recipe_sha256"] == self.recipe_type.from_json(rec["recipe"]).sha256
                and Signer.verify(pub, payload, rec["signature"]))

    def verify_chain(self, domain: str) -> list[str]:
        problems = [f"{r['genome'][:12]}: bad signature or recipe hash" for r in self.chain(domain) if not self._record_ok(domain, r)]
        for r in self.chain(domain):
            problems += lineage.verify_lineage(self.store, r["genome"])
        return problems

    def recipe(self, domain: str) -> Recipe:
        """Active recipe. A tampered incumbent is rolled back to the newest prior signed record first."""
        chain = self.chain(domain)
        if not chain:
            raise KeyError(f"no incumbent for domain {domain!r}")
        while len(chain) > 1 and not self._record_ok(domain, chain[-1]):
            bad = chain.pop()
            self.store.set(self._k(domain, "chain"), chain)
            self._log(domain, "rolled_back", genome=bad["genome"], reason="incumbent_signature_invalid")
        if not self._record_ok(domain, chain[-1]):
            raise PermissionError("3B: no signed incumbent available; refusing to serve an unsigned recipe")
        return self.recipe_type.from_json(chain[-1]["recipe"])

    def apply(self, domain: str, text: str) -> str:
        return self.recipe(domain).apply(text)

    # ---- promotion
    def _sign_record(self, domain: str, recipe: Recipe, parent: str | None, holdout: SealedHoldout, score: float,
                     incumbent_score: float | None, kind: str, seq: int) -> dict[str, Any]:
        payload = {"domain": domain, "recipe_sha256": recipe.sha256, "parent": parent, "holdout_seal": holdout.seal,
                   "holdout_score": round(score, 6), "incumbent_score": None if incumbent_score is None else round(incumbent_score, 6),
                   "kind": kind, "seq": seq}
        sig = self.signer.sign(payload)
        prov = {"domain": domain, "kind": kind, "signature": sig, "public_key": self.signer.public_hex, "payload": payload}
        if parent is None:
            prov["root"] = "P0"
            genome = lineage.register(self.store, recipe.to_json(), [], {}, holdout.seal, prov)
        else:
            genome = lineage.register(self.store, recipe.to_json(), [parent], {"class": "data_rule"}, holdout.seal, prov)
        return {"genome": genome, "recipe": recipe.to_json(), "payload": payload, "signature": sig}

    def _ensure_root(self, domain: str, holdout: SealedHoldout) -> dict[str, Any]:
        chain = self.chain(domain)
        if chain:
            return chain[-1]
        pinned = self.store.get(self._k(domain, "pubkey"))
        if pinned not in (None, self.signer.public_hex):
            raise PermissionError("M3: domain is pinned to a different Ed25519 public key")
        self.store.set(self._k(domain, "pubkey"), self.signer.public_hex)
        base = self.baseline(domain)
        rec = self._sign_record(domain, base, None, holdout, holdout.score(base), None, "baseline", 1)
        lineage.record_result(self.store, rec["genome"], "ACCEPTED", score=rec["payload"]["holdout_score"])
        self.store.set(self._k(domain, "chain"), [rec])
        self._log(domain, "baseline", genome=rec["genome"], holdout_seal=holdout.seal)
        return rec

    def consider(self, domain: str, candidate: Recipe, holdout: SealedHoldout, *, dev_score: float | None = None) -> Decision:
        """Gate one candidate on the sealed holdout, next to the signed incumbent on the SAME holdout."""
        if holdout.domain != domain:
            raise ValueError("holdout belongs to a different domain")
        self._ensure_root(domain, holdout)
        if self.store.get(self._k(domain, "pubkey")) != self.signer.public_hex:
            raise PermissionError("M3: signer does not match the key pinned for this domain")
        inc_recipe = self.recipe(domain)  # verified, auto-rolled-back if tampered
        chain = self.chain(domain)
        active = chain[-1]
        inc_score, cand_score = holdout.score(inc_recipe), holdout.score(candidate)
        common = dict(domain=domain, candidate_holdout_score=cand_score, incumbent_holdout_score=inc_score,
                      dev_score=dev_score, holdout_seal=holdout.seal)
        if candidate.sha256 == inc_recipe.sha256:
            return Decision(status="stable", reason="candidate equals incumbent", active_genome=active["genome"], **common)
        regressed = cand_score + self.tolerance < inc_score
        if not regressed and cand_score <= inc_score:
            self._log(domain, "no_gain", recipe=candidate.sha256, score=cand_score, incumbent=inc_score)
            return Decision(status="no_gain", reason="holdout score did not beat the incumbent", active_genome=active["genome"], **common)
        rec = self._sign_record(domain, candidate, active["genome"], holdout, cand_score, inc_score, "candidate", len(chain) + 1)
        chain.append(rec)  # provisional activation
        self.store.set(self._k(domain, "chain"), chain)
        self._log(domain, "activated", genome=rec["genome"], score=cand_score, incumbent=inc_score)
        below = cand_score < self.pass_threshold
        if regressed or below:
            chain.pop()  # automatic rollback to the prior signed incumbent
            self.store.set(self._k(domain, "chain"), chain)
            lineage.record_result(self.store, rec["genome"], "REJECTED", score=cand_score)
            reason = "regressed on sealed holdout" if regressed else f"below pass threshold {self.pass_threshold}"
            self._log(domain, "rolled_back", genome=rec["genome"], reason=reason, restored=active["genome"])
            return Decision(status="rolled_back", reason=reason, active_genome=active["genome"], candidate_genome=rec["genome"], **common)
        lineage.record_result(self.store, rec["genome"], "ACCEPTED", score=cand_score)
        self._log(domain, "promoted", genome=rec["genome"], score=cand_score, incumbent=inc_score)
        return Decision(status="promoted", reason="passed sealed holdout", active_genome=rec["genome"], candidate_genome=rec["genome"], **common)

    def step_back(self, domain: str, reason: str) -> dict[str, Any] | None:
        """Drop the newest promoted record, so its signed parent is active again. None when only the baseline is left."""
        chain = self.chain(domain)
        if len(chain) < 2 or not self._record_ok(domain, chain[-2]):
            return None
        gone = chain.pop()
        self.store.set(self._k(domain, "chain"), chain)
        self._log(domain, "rolled_back", genome=gone["genome"], reason=reason, restored=chain[-1]["genome"])
        return chain[-1]

    def recheck(self, domain: str, holdout: SealedHoldout) -> Decision:
        """Re-score the active incumbent against its parent on a (new) sealed holdout; roll back on regression."""
        chain = self.chain(domain)
        if len(chain) < 2:
            return Decision(domain, "stable", "only the baseline exists", chain[-1]["genome"] if chain else "")
        active, prev = chain[-1], chain[-2]
        a = holdout.score(self.recipe_type.from_json(active["recipe"]))
        p = holdout.score(self.recipe_type.from_json(prev["recipe"]))
        common = dict(candidate_holdout_score=a, incumbent_holdout_score=p, holdout_seal=holdout.seal)
        if a + self.tolerance < p and self._record_ok(domain, prev):
            self.step_back(domain, "recheck regressed")
            return Decision(domain, "rolled_back", "active regressed against its parent on the sealed holdout", prev["genome"],
                            candidate_genome=active["genome"], **common)
        return Decision(domain, "stable", "active holds on the sealed holdout", active["genome"], **common)

    def learn(self, corrections: Iterable[Any]) -> dict[str, Decision]:
        """One recursive round over arbitrary corrections in any number of domains."""
        cleaned = [Correction.coerce(c) for c in corrections]
        if len(cleaned) > MAX_CORRECTIONS:
            raise ValueError(f"1A: at most {MAX_CORRECTIONS} corrections per round")
        by_domain: dict[str, list[Correction]] = {}
        for c in cleaned:
            by_domain.setdefault(c.domain, []).append(c)
        out: dict[str, Decision] = {}
        for domain in sorted(by_domain):
            dev, holdout = split_corrections(by_domain[domain], self.holdout_fraction)
            self._ensure_root(domain, holdout)
            warm = self.recipe(domain)
            cand, dev_score = optimize_recipe(dev, seed=self.seed, n_trials=self.n_trials, warm_start=warm)
            out[domain] = self.consider(domain, cand, holdout, dev_score=dev_score)
        return out

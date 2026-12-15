"""Host-only HIVE-566 rehearsal. Synthetic controls can never award rubric credit."""
from fractions import Fraction
import hashlib
import hmac
import json
from pathlib import Path
from typing import NamedTuple
import types

# Load the incumbent from the same checked bytes, independent of module search.
_path = Path(__file__).resolve().with_name("extract_verifier.py")
_pin = "f13c75ae41724f596200b47a1251f04f22b1c4bb157e18aa75211c3cba53f36a"
_source = _path.read_bytes().replace(b"\r\n", b"\n")
if hashlib.sha256(_source).hexdigest() != _pin:
    raise ImportError("incumbent unavailable")
_host = types.ModuleType("extract_verifier")
_host.__file__ = str(_path)
exec(compile(_source, str(_path), "exec", dont_inherit=True), vars(_host))

_DOCUMENT = "Fact city: Oslo\nClaim city: Lima\n"
_SCOPE = ("synthetic", "HIVE-429", "city-coverage-support-v1", "example-v1", "calibration-v1")
_ROLES = ("synthetic-worker", "synthetic-anchor", "synthetic-left", "synthetic-right")
# Illustrative only. Percentage points, then maximum ages in whole days.
_LIMITS = (80, 75, 75, 20, 75, 90, 30, 7)


class Pair(NamedTuple):
    item: str
    anchor: int
    left: int | None
    right: int | None


class Evidence(NamedTuple):
    scope: tuple[str, ...]
    roles: tuple[str, ...]
    proposal_sha256: str
    days: tuple[int, int, int]
    reference: tuple[Pair, ...]
    calibration: tuple[Pair, ...]
    marks: tuple[int, int]


class Synthetic(NamedTuple):
    evidence: Evidence
    tag: str


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


# Distinct public synthetic inputs, in canonical order for both cohorts.
_ITEMS = tuple(_digest(f"Fact city: City{2*i}\nClaim city: City{2*i+1}\n") for i in range(10))


def _tag(key, *fields):
    wire = json.dumps([_pin, _SCOPE, _LIMITS, *fields], sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode()
    return hmac.digest(key, wire, "sha256").hex()


def _tuple(values, n):
    _host._require(type(values) is tuple and len(values) == n)


def _grade(value):
    _host._require(type(value) is int and 0 <= value <= 2)


def _validate(packet, key, binding, completion):
    require = _host._require
    require(type(packet) is Synthetic and len(packet) == 2)
    require(type(packet.evidence) is Evidence and len(packet.evidence) == 7)
    e = packet.evidence
    for values, expected in ((e.scope, _SCOPE), (e.roles, _ROLES)):
        _tuple(values, len(expected))
        for value in values:
            _host._text(value, 32)
    require(e.scope == _SCOPE)
    _host._text(e.proposal_sha256, 64)
    require(e.proposal_sha256 == _digest(completion))
    _tuple(e.days, 3)
    require(all(type(day) is int and 0 <= day <= 2**31-1 for day in e.days))
    _tuple(e.marks, 2)
    for mark in e.marks:
        _grade(mark)
    _tuple(e.reference, 5)
    _tuple(e.calibration, 5)
    rows = e.reference + e.calibration
    for row in rows:
        require(type(row) is Pair and len(row) == 4)
        _host._text(row.item, 64)
        _grade(row.anchor)
        for label in (row.left, row.right):
            if label is not None:
                _grade(label)
    items = tuple(row.item for row in rows)
    require(items == _ITEMS and len(set(items) | {_digest(_DOCUMENT), e.proposal_sha256}) == 12)
    _host._text(packet.tag, 64)
    require(hmac.compare_digest(packet.tag, _tag(key, "synthetic-input", binding, e)))


def _metrics(rows):
    pairs = [p for p in rows if p.left is not None and p.right is not None]
    n = len(pairs)
    if not n or {p.anchor for p in pairs} != {0, 1, 2}:
        return None
    hits = (Fraction(sum(p.left == p.anchor for p in pairs), n),
            Fraction(sum(p.right == p.anchor for p in pairs), n))
    agreement = Fraction(sum(p.left == p.right for p in pairs), n)
    return Fraction(n, len(rows)), hits, agreement


def _simulate(e, today, exact):
    coverage, accuracy, agreement, drift, minimum, *ages = _LIMITS
    if e.roles != _ROLES:
        return "dependent_or_unknown_panel", None
    if not e.days[0] < e.days[1] <= e.days[2] <= today:
        return "invalid_chronology", None
    if any(today - day > age for day, age in zip(e.days, ages)):
        return "stale", None
    old, new = _metrics(e.reference), _metrics(e.calibration)
    if old is None or new is None:
        return "insufficient_pairs", None
    covered = min(old[0], new[0])
    calibrated = min(*old[1], *new[1])
    agreed = min(old[2], new[2])
    shift = max(abs(a - b) for a, b in zip(old[1], new[1]))
    checks = ((exact, "exact_mismatch"), (100 * covered >= coverage, "insufficient_coverage"),
              (100 * calibrated >= accuracy, "uncalibrated"), (100 * agreed >= agreement, "disagreement"),
              (100 * shift <= drift, "drift"), (e.marks[0] == e.marks[1], "disputed"),
              (100 * sum(e.marks) >= 4 * minimum, "low_marks"))
    failed = next((reason for ok, reason in checks if not ok), None)
    metrics = dict(coverage=float(covered), calibration=float(calibrated), agreement=float(agreed),
                   drift=float(shift), would_meet=failed is None)
    return failed or "missing_human_anchors", metrics


def verify(job: dict, out: dict, *, binding_key: bytes, today: int, synthetic: Synthetic | None = None):
    """Only out crosses from the producer. Always abstain on human scoring."""
    result = dict(incumbent=None, score=None, reason="unsupported_case", simulation=None, audit=None)
    try:
        _host._shape(job, {"work_id", "route", "version", "document"})
        _host._text(job["document"], 128)
        _host._require(job["document"] == _DOCUMENT)
        _host._shape(out, {"completion"})
        completion = out["completion"]
        _host._text(completion, 2048)
        span = dict(start=11, end=15, quote="Oslo", value="Oslo")
        target = dict(name=None, code=None, city=dict(status="value", spans=[span]))
        exact = _host.verify(job, {"completion": completion}, target, binding_key=binding_key)
        if exact["binding"] is None:
            return result
        result.update(incumbent=exact, reason="invalid_evidence")
        _host._require(type(today) is int and 0 <= today <= 2**31-1)
        if synthetic is None:
            reason, metrics = "missing_human_anchors", None
        else:
            _validate(synthetic, binding_key, exact["binding"], completion)
            reason, metrics = _simulate(synthetic.evidence, today, exact["passed"])
        tag = _tag(binding_key, "rubric-audit", today, exact, synthetic, reason, metrics)
        result.update(reason=reason, simulation=metrics, audit=tag)
    except Exception:
        pass
    return result


def audit_matches(tag: str, job: dict, out: dict, **host) -> bool:
    """Compare a private audit tag after recomputation. Even abstentions can match."""
    if type(tag) is not str or len(tag) != 64 or not tag.isascii():
        return False
    fresh = verify(job, out, **host)
    return fresh["audit"] is not None and hmac.compare_digest(tag, fresh["audit"])

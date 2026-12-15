"""Host-only public W09 checks. Only the proposal and echoed nonce come from the producer."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import sys
import time
import types
from typing import NamedTuple

_ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
_HERE = _ROOT / "scaffold/durable"
_THIS = _HERE / "checked_families.py"
_LEDGER = _ROOT / "ledger/overseer"
_PACKET = _LEDGER / "packets/W09-DEV/a1"
_TRACE = _LEDGER / "packets/W09/a1/s9-trace.json"
_TRACE_SHA = "b833e4a4851e2df2df206f64236e3c86a4fa95ddc4f5a08eceba8e01bea200da"
_INSPECT_SHA = "901fd512eadf9fa3362ed1af3cbcb6f24b3f29d0902c9d478d71593d184f8b4a"
_TEST_SHA = "cda671303b7b6be981a523953841127081f27b5b1ba78cf81b15af8df8a4fbf9"
_CATALOG = _ROOT / "catalog/HIVE_catalog_620_flagged_v2.csv"
_CATALOG_SHA = "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae"


def _require(ok):
    if not ok:
        raise ValueError


def _bytes(path, pin=None):
    _require(path.resolve(strict=True) == path)
    with path.open("rb") as stream:
        data = stream.read(131073)
    _require(0 < len(data) <= 131072 and (pin is None or hashlib.sha256(data).hexdigest() == pin))
    return data


def _load(path, pin):
    module = types.ModuleType(path.stem)
    module.__file__ = str(path)
    exec(compile(_bytes(path, pin), str(path), "exec", dont_inherit=True), vars(module))
    return module


_CODE = hashlib.sha256(_bytes(_THIS)).hexdigest()
_inspect = _load(_HERE / "inspect_verification.py", _INSPECT_SHA)
_extract = _inspect._host
_test = _load(_HERE / "regression_verifier.py", _TEST_SHA)
_wire = _test._wire
_shape = _extract._shape

# Fixed host references only. The public documents belong to W03.
SQL = ("HIVE-156", _inspect._SQL_POLICY, _inspect._QUESTION)
CITY = ("HIVE-429", _inspect._SPAN_POLICY, _inspect._DOCUMENTS[0])
REORDERED = ("HIVE-429", _inspect._SPAN_POLICY, _inspect._DOCUMENTS[1])
CONFLICT = ("HIVE-429", _extract._POLICY, "City: York\nOffice: York\nCity: Bern\nOffice: Bern\n")
TRACE = ("HIVE-173", "w05-trace-choice-v1", _TRACE_SHA)


class Request(NamedTuple):
    work_id: str
    case: tuple
    nonce: str
    issued_ns: int
    grant: str


def _tag(key, purpose, *parts):
    _require(type(key) is bytes and len(key) == 32)
    return hmac.digest(key, _wire(["W09-development-v1", _CODE, purpose, *parts]), "sha256").hex()


def _guard():
    _require(os.name == "nt" and sys.flags.isolated and sys.dont_write_bytecode
             and sys.version_info[:3] == (3, 11, 9) and Path(sys.executable) == _test._PYTHON
             and Path.cwd() == _ROOT == _ROOT.resolve(strict=True) and Path(__file__) == _THIS
             and _PACKET.resolve(strict=True) == _PACKET and _PACKET.is_dir()
             and not any((p / "STOP").exists() for p in (_ROOT, _LEDGER, _PACKET)))
    _bytes(_THIS, _CODE)
    _bytes(_HERE / "inspect_verification.py", _INSPECT_SHA)
    _bytes(_HERE / "regression_verifier.py", _TEST_SHA)
    _bytes(_HERE / "extract_verifier.py", _inspect._PINS["scaffold/durable/extract_verifier.py"])
    _bytes(_CATALOG, _CATALOG_SHA)


def _identity(work_id, case):
    _require(type(work_id) is str and re.fullmatch("[A-Za-z0-9_-]{1,80}", work_id)
             and type(case) is tuple and len(case) == 3
             and all(type(x) is str and len(x) <= 128 for x in case)
             and case in (SQL, CITY, REORDERED, CONFLICT, TRACE))


def _current(r):
    _require(type(r.issued_ns) is int and 0 <= r.issued_ns < 2**64
             and 0 <= time.monotonic_ns() - r.issued_ns < 180_000_000_000)
    _guard()


def _check(r, key):
    _require(type(r) is Request)
    _identity(r.work_id, r.case)
    _current(r)
    _require(type(r.nonce) is str and re.fullmatch("[a-f0-9]{32}", r.nonce)
             and type(r.grant) is str and len(r.grant) == 64
             and hmac.compare_digest(r.grant, _tag(key, "grant", *r[:-1])))
    if r.case == TRACE:
        _test._preflight()
        _bytes(_TRACE, _TRACE_SHA)
    else:
        _bytes(_extract._SCORER, _extract._PIN)
        if r.case != CONFLICT:
            _bytes(_inspect._DB, _inspect._PINS["evals/hive_sql/data/shop.sqlite"])
            _bytes(_ROOT / "evals/hive_sql/sqlcheck.py", _inspect._PINS["evals/hive_sql/sqlcheck.py"])
            _require(not any(os.path.lexists(str(_inspect._DB) + tail)
                             for tail in ("-journal", "-shm", "-wal")))


def prepare(work_id, case, *, binding_key):
    """Trusted host only. Issue once before accepting the producer projection."""
    try:
        _identity(work_id, case)
        fields = work_id, case, os.urandom(16).hex(), time.monotonic_ns()
        r = Request(*fields, _tag(binding_key, "grant", *fields))
        _check(r, binding_key)
        return r
    except Exception:
        return None


def _bound(evidence, tag):
    _require(type(evidence) is dict and type(evidence.get("passed")) is bool
             and type(evidence.get("binding")) is str and hmac.compare_digest(evidence["binding"], tag))


def _measure(out, expected, exact):
    # Only reached after W03's exact _case grammar. Reuse its checked loader
    # and read-only checker. The transient name is needed by @dataclass.
    name = "_w09_pinned_sqlcheck"
    _require(name not in sys.modules)
    try:
        checker = _inspect._module(name, "evals/hive_sql/sqlcheck.py", register=True)
        result = checker.check(_inspect._DB, out["completion"], expected, False, False)
    finally:
        sys.modules.pop(name, None)
    _require(result.passed is exact and result.reason == ("result matches" if exact else "result differs")
             and _wire(result.rows) == _wire([[40 if exact else 39]]))
    return result.rows[0][0]


def _score(request, job, out, key):
    policy = request.case[1]
    prompt, target, scorer, exact = _inspect._case(job, out, policy)
    _require(_inspect._preflight() == _INSPECT_SHA)
    count = None
    if request.case == SQL:
        _current(request)
        count = _measure(out, target, exact)
    _current(request)
    proof = _inspect.verify(job, out, policy=policy, binding_key=key)
    # Authenticate the W03 tag over the independent case and exact expected decision.
    verdict = dict(route=job["route"], policy=policy, inspect=_inspect._VERSION, scorer=scorer,
                   schema=True, exact=exact, accuracy=float(exact), passed=exact)
    payload = [_inspect._PREFLIGHT, _inspect._PROBE, _inspect._PAIR, _inspect._PINS,
               _INSPECT_SHA, job, prompt, target, out, verdict]
    _shape(proof, verdict.keys() | {"binding"})
    _require(_wire({k: proof[k] for k in verdict}) == _wire(verdict))
    _bound(proof, hmac.digest(key, _wire(payload), "sha256").hex())
    return exact, count, proof


def _conflict(job, out, key):
    doc = job["document"]
    spans = []
    start = 0
    for line in doc.splitlines(keepends=True):
        if line.startswith("City: "):
            value = line[6:-1]
            spans.append(dict(quote=value, value=value, start=start + 6, end=start + len(line) - 1))
        start += len(line)
    target = dict(name=None, code=None, city=dict(status="conflict", spans=spans))
    text = out["completion"]
    answer = json.loads(text, object_pairs_hook=_inspect._unique)
    normalize, _ = _extract._load()
    _extract._validate_target(doc, answer, normalize)
    # Both verbatim spans must be city assertions, not identical office names.
    fact = answer["city"]
    exact = (answer["name"] is answer["code"] is None and fact is not None
             and fact["status"] == "conflict"
             and sorted((s["start"], s["end"]) for s in fact["spans"])
             == [(s["start"], s["end"]) for s in spans])
    proof = _extract.verify(job, out, target, binding_key=key)
    _shape(proof, {"passed", "binding"})
    payload = [_extract._POLICY, _extract._PIN, job, target, text, exact]
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    _bound(proof, hmac.digest(key, data, "sha256").hex())
    _require(proof["passed"] is exact)
    return exact, None, proof


# Typed choices about two different defects in the old writer. Never code or a diff.
_CAUSES = ("valid receipt with another work ID was treated as partial and renamed",
           "stale-file cleanup could unlink a concurrent writer's stage")
_FIXES = ("validate independently of the incoming ID and reject every differing valid receipt",
          "use a unique temporary stage and remove only the writer's own stage")
_RED = "a28dc3b209100a6a3ed67cdf5edbdaba22395187f80ae04afa4d090f77a19683"
_GREEN = "f0352e6afd90bafed5454f33431815c3b17f60696c30a039d3807168072e173d"


def _choice(out):
    trace = json.loads(_bytes(_TRACE, _TRACE_SHA))["evidence"]
    red, green = trace["trials"]
    frame = red["trace"]
    _require(trace["oracle"] == _test._ORACLE and red["sha256"] == _test._WRITERS[_test._PRIOR]
             and green["sha256"] == _test._WRITERS[_test._FIXED]
             and red["exit"] == 1 and green["exit"] == 0 and green["trace"] is None
             and frame == dict(frame="test_receipt_effect.py", line=38, test="test_replay_and_conflict",
                               exception="AssertionError", observed="Conflict not raised"))
    _require(out["module"] == _test._WRITER and out["prior"] == _test._PRIOR
             and out["revision"] == _test._FIXED and out["writer"] == green["sha256"]
             and out["oracle"] == trace["oracle"] and out["frame"] == frame["frame"]
             and type(out["line"]) is int and out["line"] == frame["line"]
             and type(out["cause_line"]) is int and 1 <= out["cause_line"] <= 94
             and out["cause"] in _CAUSES and out["fix"] in _FIXES)
    return out["cause_line"] == 70 and out["cause"] == _CAUSES[0] and out["fix"] == _FIXES[0]


def _repair(work_id, matched, key):
    job = dict(work_id=work_id, version="1", route="HIVE-167", artifact="w05-receipt-writer",
               revision=_test._FIXED, oracle=_test._CASE)
    out = dict(sha256=_test._WRITERS[_test._FIXED])
    proof = _test.verify(job, out, policy=_test._POLICY, binding_key=key)
    _shape(proof, {"route", "policy", "adapter", "challenge", "revision", "original", "repaired",
                   "passed", "binding"})
    _require(proof["passed"] is True and proof["route"] == job["route"] and proof["policy"] == _test._POLICY
             and proof["revision"] == _test._FIXED and proof["adapter"] == _TEST_SHA
             and re.fullmatch("[0-9a-f]{64}", proof["challenge"]))
    _bound(proof, _test._bind(job, out, {k: v for k, v in proof.items() if k != "binding"}, key))
    for name, status, digest in (("original", 1, _RED), ("repaired", 0, _GREEN)):
        report = proof[name].copy()
        _require(report.pop("report_sha256") == digest and _wire(report.pop("exit")) == _wire(status)
                 and _test._sha(_wire(report)) == digest)
    return matched, None, proof


def _proposal(r, out):
    repair = r.case == TRACE
    fields = {"module", "prior", "revision", "writer", "oracle", "frame", "line",
              "cause_line", "cause", "fix"} if repair else {"completion"}
    _shape(out, fields | {"request"})
    data = out.copy()
    nonce = data.pop("request")
    _require(type(nonce) is str and nonce == r.nonce)
    if repair:
        for name in fields - {"line", "cause_line"}:
            _extract._text(data[name], 128)
        matched = _choice(data)
    else:
        _extract._text(data["completion"], 2048)
        matched = None
    return data, matched


def verify(request, out, *, binding_key):
    """None means unusable. A measured negative has passed=False and a valid binding."""
    try:
        _check(request, binding_key)
        data, matched = _proposal(request, out)
        route, policy, source = request.case
        # A child response is usable only for this invocation, even on a retry.
        child_key = bytes.fromhex(_tag(binding_key, "child", request, data, os.urandom(16).hex()))
        if request.case == TRACE:
            passed, count, proof = _repair(request.work_id, matched, child_key)
        else:
            job = dict(work_id=request.work_id, version="1", route=route)
            job["question" if request.case == SQL else "document"] = source
            if request.case == CONFLICT:
                passed, count, proof = _conflict(job, data, child_key)
            else:
                passed, count, proof = _score(request, job, data, child_key)
        _check(request, binding_key)
        evidence = dict(route=route, policy=policy, passed=passed, count=count, proof=_wire(proof).decode())
        return dict(evidence, binding=_tag(binding_key, "result", request, data, evidence))
    except Exception:
        return None


def replay(original, request, out, *, binding_key):
    """Check the private attestation and current pins. No child, SQL, producer or publication."""
    try:
        _check(request, binding_key)
        data, _ = _proposal(request, out)
        _shape(original, {"route", "policy", "passed", "count", "proof", "binding"})
        evidence = original.copy()
        tag = evidence.pop("binding")
        _require(type(tag) is str and len(tag) == 64 and evidence["passed"] is True
                 and all(type(evidence[k]) is str and len(evidence[k]) <= 4096
                         for k in ("route", "policy", "proof"))
                 and (evidence["route"], evidence["policy"]) == request.case[:2])
        if request.case == SQL:
            _require(type(evidence["count"]) is int and evidence["count"] == 40)
        else:
            _require(evidence["count"] is None)
        _require(hmac.compare_digest(tag, _tag(binding_key, "result", request, data, evidence)))
        if request.case in (SQL, CITY, REORDERED):
            _require(_inspect._preflight() == _INSPECT_SHA)
        _check(request, binding_key)
        return True
    except Exception:
        return False

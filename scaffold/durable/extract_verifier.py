"""Host-only HIVE-429 acceptance. Project durable output down to completion."""
import hashlib
import hmac
import json
from pathlib import Path

_SCORER = Path(__file__).resolve().parents[2] / "evals/hive_extract/extractcheck.py"
_PIN = "cbd535e44e7f1d07295e6ad7ca6d2986c54b7dbd7fd4d98db586033baded5530"
_POLICY = "extract-exact-spans-v1"
_LIMIT = 50_000


def _require(condition):
    if not condition:
        raise ValueError


def _load():
    # Hash and execute the same immutable LF bytes. Never resolve a module by name.
    with _SCORER.open("rb") as source:
        code = source.read(16_385)
    _require(len(code) <= 16_384)
    code = code.replace(b"\r\n", b"\n")
    _require(hashlib.sha256(code).hexdigest() == _PIN)
    scope = {}
    exec(compile(code, "extractcheck.py", "exec", dont_inherit=True), scope)
    return scope["normalize"], scope["check"]


def _shape(row, keys):
    # Check exact builtins before comparing or indexing any producer data.
    _require(type(row) is dict and len(row) == len(keys))
    _require(all(type(k) is str and len(k) <= 32 for k in row))
    _require(row.keys() == keys)


def _text(value, limit):
    _require(type(value) is str and 0 < len(value) <= limit and value.strip())
    value.encode("utf-8", "strict")


def _validate_target(document, expected, normalize):
    _shape(expected, {"name", "city", "code"})
    for fact in expected.values():
        if fact is None:
            continue
        _shape(fact, {"status", "spans"})
        status, spans = fact["status"], fact["spans"]
        _text(status, 8)
        _require(status in ("value", "conflict"))
        count = 2 if status == "conflict" else 1
        _require(type(spans) is list and len(spans) == count)
        values = set()
        for span in spans:
            _shape(span, {"value", "quote", "start", "end"})
            start, end = span["start"], span["end"]
            _require(type(start) is int and type(end) is int and 0 <= start < end <= len(document))
            _text(span["quote"], _LIMIT)
            _require(span["quote"] == document[start:end])
            _text(span["value"], _LIMIT)
            value = normalize(span["value"])
            _require(value and value == normalize(span["quote"]))
            values.add(value)
        _require(len(values) == count)


def verify(job: dict, out: dict, expected: dict, *, binding_key: bytes) -> dict:
    """Only out is producer data. Keep the key, target and verdict on the host."""
    try:
        _shape(out, {"completion"})
        completion = out["completion"]
        _text(completion, _LIMIT)
        _require(type(binding_key) is bytes and len(binding_key) == 32)
        _shape(job, {"work_id", "route", "version", "document"})
        _text(job["work_id"], 128)
        _text(job["route"], 8)
        _text(job["version"], 8)
        _require(job["route"] == "HIVE-429" and job["version"] == "1")
        document = job["document"]
        _text(document, _LIMIT)
        normalize, check = _load()
        _validate_target(document, expected, normalize)
        result = check(document, expected, completion)
        _require(type(result) is tuple and len(result) == 2)
        _require(type(result[0]) is bool and type(result[1]) is str)
        passed = result[0]
        # A public digest of these inputs would let observers guess small targets.
        payload = json.dumps([_POLICY, _PIN, job, expected, completion, passed],
                             sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        binding = hmac.digest(binding_key, payload.encode(), "sha256").hex()
        return {"passed": passed, "binding": binding}
    except Exception:
        return {"passed": False, "binding": None}

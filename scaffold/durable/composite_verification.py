"""Host-only W03 development check for a bounded HIVE-429 city index."""
import hashlib
import hmac
import json
from pathlib import Path
import re
import types
from typing import NamedTuple


class Source(NamedTuple):
    source_id: str
    document: str


class Job(NamedTuple):
    work_id: str
    route: str
    version: str
    policy: str
    sources: tuple[Source, ...]


class Citation(NamedTuple):
    source_id: str
    start: int
    end: int


class City(NamedTuple):
    quote: str
    count: int
    citations: tuple[Citation, ...]


class Index(NamedTuple):
    documents: int
    distinct: int
    cities: tuple[City, ...]


_POLICY = "city-index-v1"
_HOST = "194262119c7aab218826ab72e4e6fc67a92eeed481c56c7b23c7d33eaabb1248"
_ADAPTER = "0e9fc6ae6808f6feaf755aa62ad62042de83386f03996fb69a363c02552a0c04"
_SCORER = "cbd535e44e7f1d07295e6ad7ca6d2986c54b7dbd7fd4d98db586033baded5530"
_CATALOG = "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae"
_HERE = Path(__file__).resolve()
_PRODUCER = _HERE.with_name("extract_host.py")
_SELF = hashlib.sha256(_HERE.read_bytes()).hexdigest()


def _require(ok):
    if not ok:
        raise ValueError


def _checked(path, pin, limit=16_384):
    with path.open("rb") as file:
        data = file.read(limit + 1)
    _require(len(data) <= limit and hashlib.sha256(data).hexdigest() == pin)
    return data


# Load the checked incumbent without import search or bytecode caches.
_host = types.ModuleType("extract_host")
_host.__file__ = str(_PRODUCER)
exec(compile(_checked(_PRODUCER, _HOST), str(_PRODUCER), "exec"), vars(_host))


class Result(NamedTuple):
    children: tuple[_host.Evidence, ...]
    index: Index | None
    passed: bool
    binding: str


def _encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def _tag(key, domain, value):
    return hmac.digest(key, b"W03/composite/v1/" + domain + b"\0" + _encode(value), "sha256")


def _poll(cancel):
    _require(cancel is None or not cancel.is_set())
    _require(not (_host._OVERSEER / "STOP").exists(follow_symlinks=False))


def _record(item, kind):
    _require(type(item) is kind and len(item) == len(kind._fields))


def _id(value):
    _require(type(value) is str and re.fullmatch("[A-Z][A-Z0-9]{0,15}", value))


def _sequence(items):
    _require(type(items) is tuple and 1 <= len(items) <= 8)


def _plan(job, expected, key):
    _record(job, Job)
    _require(type(key) is bytes and len(key) == 32)
    _require(type(job.work_id) is str and re.fullmatch("[A-Za-z0-9_-]{1,64}", job.work_id))
    _require(all(type(x) is str for x in job[1:4]) and job[1:4] == ("HIVE-429", "1", _POLICY))
    _sequence(job.sources)
    _require(len(job.sources) >= 2)
    for source in job.sources:
        _record(source, Source)
        _id(source.source_id)
        _host._verifier._text(source.document, 4096)
    ids = {s.source_id for s in job.sources}
    _require(len(ids) == len(job.sources) == len({s.document for s in job.sources}))
    _require(sum(len(s.document.encode()) for s in job.sources) <= 32_768)
    _host._verifier._shape(expected, ids)

    _host._platform()
    _checked(_HERE, _SELF)
    _checked(_HERE.parents[2] / "catalog/HIVE_catalog_620_flagged_v2.csv", _CATALOG, 131_072)
    _checked(_PRODUCER, _HOST)
    _checked(_HERE.with_name("extract_verifier.py"), _ADAPTER)
    verifier = _host._verifier
    _require(_host._PIN == _ADAPTER and verifier._PIN == _SCORER
             and verifier._POLICY == "extract-exact-spans-v1")
    normalize, _ = verifier._load()
    # Independent reference relation, one trusted source slice per identity.
    reference = {}
    for sid, document in job.sources:
        target = expected[sid]
        verifier._validate_target(document, target, normalize)
        city = target["city"]
        _require(city is not None and city["status"] == "value")
        span, = city["spans"]
        start, end = span["start"], span["end"]
        _require(6 <= start and document[start-6:start] == "city: "
                 and (start == 6 or document[start-7] == "\n")
                 and (end == len(document) or document[end] in "\r\n"))
        quote = document[start:end]
        _require(len(quote) <= 128 and "\n" not in quote and "\r" not in quote)
        reference[sid] = (quote, start, end)
    _require(len(_encode(expected)) <= 65_536)
    pins = (_SELF, _HOST, _ADAPTER, _SCORER, _CATALOG, verifier._POLICY)
    return reference, _tag(key, b"task", (pins, job, expected, reference))


def _project(parts):
    """Candidate only. Receives source IDs and exact completions, no targets."""
    groups = {}
    for sid, completion in parts:
        span, = json.loads(completion)["city"]["spans"]
        groups.setdefault(span["quote"], []).append(Citation(sid, span["start"], span["end"]))
    rows = tuple(City(name, len(refs), tuple(sorted(refs))) for name, refs in sorted(groups.items()))
    return Index(len(parts), len(rows), rows)


def _count(value):
    _require(type(value) is int and 1 <= value <= 8)


def _oracle(index, reference):
    """Check a bijection and ordering against trusted slices without regrouping."""
    _record(index, Index)
    _count(index.documents)
    _count(index.distinct)
    _sequence(index.cities)
    correct = index.documents == len(reference) and index.distinct == len(index.cities)
    remaining = reference.copy()
    prior_city = ""
    for row in index.cities:
        _record(row, City)
        _host._verifier._text(row.quote, 128)
        _count(row.count)
        _sequence(row.citations)
        correct &= prior_city < row.quote and row.count == len(row.citations)
        prior_city = row.quote
        prior_id = ""
        for ref in row.citations:
            _record(ref, Citation)
            sid, start, end = ref
            _id(sid)
            _require(type(start) is int and type(end) is int and 0 <= start < end <= 4096)
            correct &= prior_id < sid and remaining.pop(sid, None) == (row.quote, start, end)
            prior_id = sid
    _require(len(_encode(index)) <= 2048)
    return correct and not remaining


def _binding(value):
    _require(type(value) is str and re.fullmatch("[0-9a-f]{64}", value))


def _accepted(child, task, target, key):
    _record(child, _host.Evidence)
    _binding(child.binding)
    _host._verifier._text(child.completion, 50_000)
    if child.passed is True:
        _require(_host.replay(child, task, target, binding_key=key) is True)
        return True
    # Incumbent replay only admits passes. Authenticate a genuine rejection
    # separately so a false flag or unusable transport cannot become a score.
    _require(child.passed is False)
    fresh = _host._verifier.verify(task, {"completion": child.completion}, target, binding_key=key)
    _binding(fresh["binding"])
    _require(fresh["passed"] is False and hmac.compare_digest(fresh["binding"], child.binding))
    return False


def _evaluate(job, expected, key, cancel, supplied=None, *, _failure=None):
    stage = "poll"
    try:
        _poll(cancel)
        stage = "plan"
        reference, context = _plan(job, expected, key)
        if supplied is not None:
            stage = "membership"
            children, answer = supplied
            _require(type(children) is tuple and len(children) == len(job.sources))
        checked = []
        total = 0
        accepted = True
        for position, (sid, document) in enumerate(job.sources):
            stage = "poll"
            _poll(cancel)
            stage = "child setup"
            task = dict(work_id=f"{job.work_id}/{sid}", route=job.route,
                        version=job.version, document=document)
            child_key = _tag(context, b"child", (position, sid))
            if supplied is None:
                _checked(_PRODUCER, _HOST)
                stage = "host"
                child = _host.run(task, expected[sid], binding_key=child_key, cancel=cancel)
            else:
                child = children[position]
            stage = "child evidence"
            accepted &= _accepted(child, task, expected[sid], child_key)
            total += len(child.completion.encode())
            _require(total <= 65_536)
            checked.append(child)
        stage = "poll"
        _poll(cancel)
        stage = "projection"
        if supplied is None:
            parts = tuple((s.source_id, c.completion) for s, c in zip(job.sources, checked, strict=True))
            answer = _project(parts) if accepted else None
        if not accepted:
            _require(answer is None)
        stage = "oracle"
        passed = accepted and _oracle(answer, reference)
        _require(type(passed) is bool)
        stage = "binding"
        tag = _tag(context, b"decision", (checked, answer, passed)).hex()
        stage = "poll"
        _poll(cancel)
        return Result(tuple(checked), answer, passed, tag)
    except Exception as exc:
        # Only tests supply a fresh list. Never retain exception text or caller data.
        if type(_failure) is list:
            if (stage == "host" and type(exc) is _host.BoundaryError
                    and len(exc.args) == 1 and type(exc.args[0]) is str):
                if exc.args[0] == "timeout":
                    stage = "host timeout"
                elif exc.args[0] == "cancelled":
                    stage = "host cancellation"
            _failure[:] = [stage]
        return None


def run(job, expected, *, binding_key, cancel=None):
    """Detached trusted inputs. None means there is no usable decision."""
    return _evaluate(job, expected, binding_key, cancel)


def verify(job, expected, children, index, *, binding_key, cancel=None):
    """Score a supplied candidate against all required host evidence."""
    return _evaluate(job, expected, binding_key, cancel, (children, index))


def replay(original, job, expected, *, binding_key, cancel=None):
    """Only an authenticated prior pass can recur. No producer or publication."""
    try:
        _record(original, Result)
        _binding(original.binding)
        _require(original.passed is True)
        fresh = verify(job, expected, original.children, original.index,
                       binding_key=binding_key, cancel=cancel)
        return (fresh is not None and fresh.passed is True
                and hmac.compare_digest(fresh.binding, original.binding))
    except Exception:
        return False

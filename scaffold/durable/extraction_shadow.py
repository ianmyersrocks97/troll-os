"""Private W25 development comparison. No registration, persistence or activation."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import time
import types
from typing import NamedTuple

_HERE = Path(__file__).resolve()
_ROOT = _HERE.parents[2]
_PACKETS = _ROOT / "ledger/overseer/packets"
_PLAN = "a22e4f6b1180e4c24331731a918bb3e7b1d5feee2d81c3a5ea10d9dfc26ef838"
_CATALOG = "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae"
_HOST = "194262119c7aab218826ab72e4e6fc67a92eeed481c56c7b23c7d33eaabb1248"
_DEV = "2baf5c7ff138bb1448cae13d95893263251ec6068472dbb974062c5713ed85b0"
_EVAL = "381847003ba3805cff448901a2f7b05235c36831a03e689eb7b2f2c2dbf0c7f4"
_RULES = ("first", "last", "correction")
_LIMITS = dict(minimum_development_cases=6, minimum_evaluation_cases=10, producer_timeout_s=4,
               max_document_characters=2048, max_retries=0, model_calls=0, paid_usd=0)


def _require(ok):
    if not ok:
        raise ValueError("invalid shadow evidence")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _checked(path, pin):
    _require(path.resolve(strict=True) == path)
    with path.open("rb") as file:
        data = file.read(131073)
    _require(len(data) <= 131072 and _sha(data) == pin)
    return data


# Execute only the fixed checked bytes. The host pins its verifier in turn.
_SELF = _sha(_HERE.read_bytes())
_host = types.ModuleType("extract_host")
_host.__file__ = str(_HERE.with_name("extract_host.py"))
exec(compile(_checked(Path(_host.__file__), _HOST), _host.__file__, "exec"), vars(_host))
_verifier = _host._verifier


def project(document, rule):
    """Mask surplus labels only. Offsets, values and line endings are invariant."""
    _require(type(rule) is str and rule in _RULES)
    _verifier._text(document, 2048)
    if rule == "first":
        return document
    chosen = {}
    out = list(document)
    for match in re.finditer(r"^(correction\r?\n)?(name|city|code): ([^\r\n]+)",
                             document, re.MULTILINE):
        marker, field, value = match.groups()
        if not value.strip():
            continue
        start = match.start(2)
        if field in chosen:
            hide = chosen[field] if rule == "last" or marker else start
            out[hide:hide + 4] = "    "
            if hide == start:
                continue
        chosen[field] = start
    return "".join(out)


# Open fixtures. Columns are ID, original, then independently labelled
# (quote, zero-based Unicode offset) for name, city, code. Null means missing.
_DEVELOPMENT = r'''[
["D1","code: 14\ncorrection\ncode: 28\n",null,null,["28",26]],
["D2","name: P\nname: Q\ncity: R\n",["P",6],["R",22],null],
["D3","city: 東京\ncode: 55\ncorrection\ncity: 高知\ncity: 奥\n",null,["高知",35],["55",15]],
["D4","name: A\ncorrection\nname: B\ncorrection\nname: C",["C",44],null,null],
["D5","marker\ncode: a\ncity: β\nname: 🌿",["🌿",29],["β",21],["a",13]],
["D6","name: L\ncode: X\ncorrection\ncode: Y\ncorrection\nname: M\n",["M",52],null,["Y",33]]
]'''
_EVALUATION = r'''[
["E01","city: X\ncorrection\ncity: Y\ncity: Z",null,["Y",25],null],
["E02","name: N\ncode: C\ncity: T\n",["N",6],["T",22],["C",14]],
["E03","name: M\ncode: B\ncorrection\nname: A\ncorrection\ncode: F\nname: L",["A",33],null,["F",52]],
["E04","correction \nname: H\nCorrection\nname: I\ncode: D\n",["H",18],null,["D",45]],
["E05","city: 湘\ncity: 浪\ncorrection\ncity: 東\ncorrection\ncity: 西",null,["西",52],null],
["E06","correction\n\nname: \ncode:  \ncity: \n",null,null,null],
["E07","🌐\r\nname: A\r\ncorrection\r\nname: Ü\r\ncode: ０７",["Ü",30],null,["０７",39]],
["E08","city: Same\ncorrection\ncity: Same\n",null,["Same",28],null],
["E09","code: P\ncorrection\nunknown: value\ncode: S\nname: K\ncorrection\ncity: W\n",["K",48],["W",67],["P",6]],
["E10","city: Z\ncorrection\ncode: K\ncity: Ú\ncorrection\ncode: E\ncode: V\n",null,["Z",6],["E",52]]
]'''


class Evidence(NamedTuple):
    # Each private stage contains raw completions. Never log these bytes.
    development: bytes
    evaluation: bytes | None


class _Stop:
    def __init__(self, cancel):
        self.cancel = cancel

    def is_set(self):
        return ((self.cancel is not None and self.cancel.is_set())
                or any(p.exists(follow_symlinks=False) for p in (
                    _host._OVERSEER / "STOP", _ROOT / "STOP", _PACKETS / "W25-SHADOW/a1/STOP")))

    def check(self):
        if self.is_set():
            raise _host.BoundaryError("cancelled")


def _preflight(key, stop):
    stop.check()
    _require(type(key) is bytes and len(key) == 32 and Path.cwd() == _ROOT)
    _host._platform()
    _checked(_HERE, _SELF)
    _checked(_ROOT / "catalog/HIVE_catalog_620_flagged_v2.csv", _CATALOG)
    manifest = json.loads(_checked(_PACKETS / "W25/a1/s9-shadow-plan.json", _PLAN))
    _require(manifest["files"]["scaffold/durable/extract_host.py"]["checkout"] == _HOST
             and manifest["plan"]["limits"] == _LIMITS and _host._TIMEOUT == 4
             and _host._MAX_BYTES == 200000 and _verifier._POLICY == "extract-exact-spans-v1")
    for name, pins in manifest["files"].items():
        if name == "evals/hive_extract/extractcheck.py":
            _require(_verifier._PIN == pins["LF"])
            _verifier._load()
        else:
            data = _checked(_ROOT / name, pins["checkout"])
            if name.endswith("hive.capability.yaml"):
                _require(b"  can_promote: false" in data.splitlines())
    for task, pins in manifest["integrations"].items():
        directory = _PACKETS / task / ("a2" if task == "W03-COMPOSITE" else "a1")
        _checked(directory / "integration.json", pins["integration_sha256"])
        _checked(directory / "review.md", pins["review_sha256"])
    stop.check()


def _batch(evaluation, previous=()):
    text, pin = (_EVALUATION, _EVAL) if evaluation else (_DEVELOPMENT, _DEV)
    _require(_sha(text.encode()) == pin)
    rows = json.loads(text)
    _require(len(rows) == (10 if evaluation else 6))
    ids = {job["work_id"] for job, _ in previous}
    documents = {job["document"] for job, _ in previous}
    normalize, _ = _verifier._load()
    batch = []
    for case, document, name, city, code in rows:
        _verifier._text(document, 2048)
        _require(case not in ids and document not in documents)
        ids.add(case)
        documents.add(document)
        job = dict(work_id=case, route="HIVE-429", version="1", document=document)
        target = dict.fromkeys(("name", "city", "code"))
        for field, ref in zip(target, (name, city, code)):
            if ref is not None:
                value, start = ref
                span = dict(value=value, quote=value, start=start, end=start + len(value))
                target[field] = dict(status="value", spans=[span])
        _verifier._validate_target(document, target, normalize)
        batch.append((job, target))
    return batch


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def _schedule(batch, choice=None):
    for i, (job, target) in enumerate(batch):
        if choice is None:
            offset = i % len(_RULES)
            rules = _RULES[offset:] + _RULES[:offset]
            arms = zip(rules, rules)
        else:
            pair = (("baseline", "first"), ("selected", choice))
            arms = reversed(pair) if i % 2 else pair
        for arm, rule in arms:
            document = project(job["document"], rule)
            identity = dict(case=job["work_id"], arm=arm, rule=rule, job=_sha(_encode(job)),
                            projected=_sha(document.encode()))
            yield identity, job, target, document


def _observe(identity, job, target, document, key, stop):
    stop.check()
    _checked(Path(_host.__file__), _HOST)
    start = time.monotonic_ns()
    row = dict(identity, calls=1, completion=None, passed=None, binding=None, unavailable=None)
    try:
        row["completion"] = _host._produce(document, stop)
    except (_host.BoundaryError, OSError, ValueError, RuntimeError) as exc:
        if isinstance(exc, _host.BoundaryError) and str(exc) == "cancelled":
            raise
        timeout = isinstance(exc, _host.BoundaryError) and str(exc) == "timeout"
        row["unavailable"] = "timeout" if timeout else "host"
    else:
        verdict = _verifier.verify(job, {"completion": row["completion"]}, target, binding_key=key)
        if verdict["binding"] is None:
            row["unavailable"] = "verifier"
        else:
            row.update(verdict)
    row["wall_ns"] = time.monotonic_ns() - start
    stop.check()
    return row


def _choose(rows):
    """One complete development pass. Any tie for highest keeps the incumbent."""
    if any(row["passed"] is None for row in rows):
        return None
    score = {r: sum(row["passed"] for row in rows if row["arm"] == r) for r in _RULES}
    best = [r for r in _RULES if score[r] == max(score.values())]
    return best[0] if len(best) == 1 else "first"


def _summary(rows, choice, evaluation):
    arms = ("baseline", "selected") if evaluation else _RULES
    costs = {}
    cases = {}
    for arm in arms:
        group = [r for r in rows if r["arm"] == arm]
        costs[arm] = dict(calls=sum(r["calls"] for r in group),
                          wall_ns=sum(r["wall_ns"] for r in group),
                          exact=sum(r["passed"] is True for r in group),
                          wrong=sum(r["passed"] is False for r in group),
                          unavailable=sum(r["passed"] is None for r in group))
    for row in rows:
        cases.setdefault(row["case"], {})[row["arm"]] = row["passed"]
    summary = dict(choice=choice, cases=cases, costs=costs, can_promote=False,
                   unavailable=[[r["case"], r["arm"], r["unavailable"]]
                                for r in rows if r["unavailable"]])
    if evaluation:
        wins, losses, tied, unknown = [], [], [], []
        for case, pair in cases.items():
            base, selected = pair["baseline"], pair["selected"]
            if None in (base, selected):
                unknown.append(case)
            elif base == selected:
                tied.append(case)
            elif selected:
                wins.append(case)
            else:
                losses.append(case)
        summary.update(wins=wins, regressions=losses, tied=tied, unknown=unknown,
                       favorable=None if unknown else bool(wins) and not losses)
    return summary


def _tag(key, prior, body):
    # The second stage commits to this particular frozen development witness.
    context = ["W25-shadow-v1", _PLAN, _SELF, _CATALOG, _DEV, _EVAL, _LIMITS,
               "development" if prior is None else "evaluation", _sha(prior) if prior else None]
    return hmac.digest(key, _encode(context) + b"\0" + body, "sha256")


def _stage(batch, key, stop, choice=None, prior=None):
    rows = [_observe(*trial, key, stop) for trial in _schedule(batch, choice)]
    if prior is None:
        choice = _choose(rows)
    summary = _summary(rows, choice, prior is not None)
    body = _encode([os.urandom(16).hex(), rows, summary])
    return _tag(key, prior, body) + body, summary


def run(*, binding_key, cancel=None):
    """Return private evidence and redacted measurements. Cancel aborts the run."""
    stop = _Stop(cancel)
    _preflight(binding_key, stop)
    train = _batch(False)
    dev, results = _stage(train, binding_key, stop)
    stop.check()
    test, measured = None, None
    if results["choice"] is not None:
        test, measured = _stage(_batch(True, train), binding_key, stop, results["choice"], dev)
    _preflight(binding_key, stop)
    return Evidence(dev, test), (results, measured)


def _recheck(sealed, batch, key, stop, choice=None, prior=None):
    _require(type(sealed) is bytes and 32 < len(sealed) <= 524288)
    tag, body = sealed[:32], sealed[32:]
    _require(hmac.compare_digest(tag, _tag(key, prior, body)))
    _, rows, summary = json.loads(body)
    for row, trial in zip(rows, _schedule(batch, choice), strict=True):
        stop.check()
        identity, job, target, _ = trial
        _require(row["unavailable"] is None and type(row["wall_ns"]) is int and row["wall_ns"] >= 0)
        out = {"completion": row["completion"]}
        fresh = _verifier.verify(job, out, target, binding_key=key)
        _require(fresh["binding"] is not None
                 and hmac.compare_digest(fresh["binding"], row["binding"]))
        expected = dict(identity, calls=1, unavailable=None, wall_ns=row["wall_ns"], **out, **fresh)
        _require(_encode(row) == _encode(expected))
    # Consume the authenticated development choice, never select again on replay.
    if prior is None:
        choice = summary["choice"]
    _require(choice in _RULES and _encode(summary) == _encode(_summary(rows, choice, prior is not None)))
    return summary


def replay(original, *, binding_key, cancel=None):
    """Return rechecked summaries or None. No launch, retry, training or acceptance."""
    try:
        stop = _Stop(cancel)
        _preflight(binding_key, stop)
        _require(type(original) is Evidence and original.evaluation is not None)
        train = _batch(False)
        results = _recheck(original.development, train, binding_key, stop)
        measured = _recheck(original.evaluation, _batch(True, train), binding_key, stop,
                            results["choice"], original.development)
        stop.check()
        return results, measured
    except (ValueError, OSError, TypeError, KeyError, RuntimeError, _host.BoundaryError):
        return None

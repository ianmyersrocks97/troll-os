"""Private Windows development adapter. The host owns job, policy and key."""
import base64
import csv
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types

_ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
_THIS = _ROOT / "scaffold/durable/inspect_verification.py"
_PACKETS = _ROOT / "ledger/overseer/packets"
_PACKET = _PACKETS / "W03-INSPECT/a1"
_PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
_SITE = _PYTHON.parents[1] / "Lib/site-packages"
_DB = _ROOT / "evals/hive_sql/data/shop.sqlite"
_VERSION = "0.3.297"
_QUESTION = "How many customers are there?"
_SQL_POLICY = "inspect-readonly-count-v1"
_SPAN_POLICY = "inspect-city-spans-v1"
_DOCUMENTS = ("Fact city: Oslo\nClaim city: Lima\n", "Claim city: Oslo\nFact city: Lima\n")
_PINS = {
    "evals/hive_sql/task.py": "3e3680cf76ae20f568675d12e3cf0fed7555faf0f8fc8b8786968d8867fa68e6",
    "evals/hive_sql/sqlcheck.py": "f238c18a5785de9ac762baa4a0c853e315d2a9da8e712b7316678bd08ad840ac",
    "evals/hive_sql/data/shop.sqlite": "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392",
    "evals/hive_extract/task.py": "f738edb4b3e85114b5e1e1f5a1a81053e4b2b33a07f70c8db9aeedead595914c",
    "evals/hive_extract/extractcheck.py": "cbd535e44e7f1d07295e6ad7ca6d2986c54b7dbd7fd4d98db586033baded5530",
    "evals/common.py": "f0d8f9fceb52138e6e52287e1f972dd16ff84cae36441984b1bfce009c95df5d",
    "scaffold/durable/extract_verifier.py": "0e9fc6ae6808f6feaf755aa62ad62042de83386f03996fb69a363c02552a0c04",
}
_PREFLIGHT = "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"
_PROBE = "51f39a2090c4275e5a834e0854fe915860e22fb319242cc51907e889a6fdc2ac"
_PAIR = "968797258549e22df65103bef9be8f9c86bed06d9fed664e49d81f64698f39e5"


def _require(ok):
    if not ok:
        raise ValueError


def _direct(path):
    _require(path.resolve(strict=True) == path)
    return path


def _read(path, pin):
    data = _direct(path).read_bytes()
    _require(hashlib.sha256(data).hexdigest() == pin)
    return data


def _preflight():
    _require(os.name == "nt" and sys.flags.isolated and sys.dont_write_bytecode
             and Path(__file__) == _THIS and _direct(_ROOT) == Path.cwd()
             and _direct(_PACKET) and not (_PACKETS.parent / "STOP").exists())
    base = _PACKETS / "W03/a1"
    env = json.loads(_read(_PACKETS / "W05/a1/s9-dbos-preflight.json", _PREFLIGHT))
    probe = json.loads(_read(base / "dependency-probe.json", _PROBE))
    api = json.loads(_read(base / "interfaces.json", probe["interfaces_sha256"]))
    _read(base / "s9-inspect-pair.json", _PAIR)
    _require(Path(env["python"]) == _PYTHON and api["pin"] == probe["inspect_version"] == _VERSION
             and env["lock_sha256"] == api["lock_sha256"] == probe["lock_sha256"])
    _read(_PYTHON, env["interpreter_sha256"])
    _read(_ROOT / "requirements.lock", env["lock_sha256"])
    for name, record in env["records"].items():
        _read(_SITE / name / "RECORD", record["record_hash"])
    data = _read(_SITE / f"inspect_ai-{_VERSION}.dist-info/RECORD", probe["record_sha256"])
    count = 0
    for name, digest, _ in csv.reader(data.decode().splitlines()):
        if name.startswith("inspect_ai/"):
            _require(digest.startswith("sha256="))
            _read(_SITE / name, base64.urlsafe_b64decode(digest[7:] + "=").hex())
            count += 1
    _require(count == probe["inspect_files_excluding_pyc"])
    for name, pin in _PINS.items():
        _read(_ROOT / name, pin)
    return hashlib.sha256(_direct(_THIS).read_bytes()).hexdigest()


def _module(name, relative, *, register=False):
    path = _ROOT / relative
    code = _read(path, _PINS[relative])
    module = types.ModuleType(name)
    module.__file__ = str(path)
    if register:
        _require(name not in sys.modules)
        sys.modules[name] = module
    previous = sys.path[:]
    try:
        exec(compile(code, str(path), "exec", dont_inherit=True), vars(module))
    finally:
        sys.path[:] = previous
    return module


_host = _module("extract_verifier", "scaffold/durable/extract_verifier.py")


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _case(job, out, policy):
    _host._shape(out, {"completion"})
    text = out["completion"]
    _host._text(text, 2048)
    _host._text(policy, 32)
    sql = policy == _SQL_POLICY
    _require(sql or policy == _SPAN_POLICY)
    _host._shape(job, {"work_id", "route", "version", "question" if sql else "document"})
    for field, limit in (("work_id", 128), ("version", 8), ("route", 8)):
        _host._text(job[field], limit)
    _require(job["version"] == "1")
    if sql:
        _host._text(job["question"], 128)
        _require(job["route"] == "HIVE-156" and job["question"] == _QUESTION)
        query = text[7:-4] if text.startswith("```sql\n") and text.endswith("\n```") else text
        _require(query.isascii())
        query = query.upper()
        _require(query in ("SELECT COUNT(*) FROM CUSTOMERS", "SELECT COUNT(1) FROM CUSTOMERS",
                           "SELECT COUNT(*) - 1 FROM CUSTOMERS"))
        # Both COUNT forms count every row in this pinned relation.
        return _QUESTION, [[40]], "readonly_result_match", " - 1 " not in query

    document = job["document"]
    _host._text(document, 128)
    _require(job["route"] == "HIVE-429" and document in _DOCUMENTS)
    start = document.index("Fact city: ") + len("Fact city: ")
    end = document.index("\n", start)
    city = document[start:end]
    span = dict(start=start, end=end, value=city, quote=city)
    target = dict(name=None, code=None, city=dict(status="value", spans=[span]))
    answer = json.loads(text, object_pairs_hook=_unique)
    _direct(_host._SCORER)
    normalize, _ = _host._load()
    _host._validate_target(document, answer, normalize)
    # Validation already tied every quote and normalized value to its offsets.
    fact = answer["city"]
    exact = (answer["name"] is answer["code"] is None and fact is not None
             and fact["status"] == "value" and fact["spans"][0]["start"] == start
             and fact["spans"][0]["end"] == end)
    return document, target, "facts_and_spans", exact


def _restrict(folder):
    def audit(event, args):
        if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.startfile",
                             "os.posix_spawn", "os.system")):
            raise PermissionError
        if event == "sqlite3.connect":
            _require(args[0] == f"file:{_DB.as_posix()}?mode=ro")
        if event == "open" and type(args[0]) is not int and args[0] != os.devnull:
            path = Path(args[0]).resolve()
            if args[2] & (os.O_CREAT | os.O_TRUNC | os.O_RDWR | os.O_WRONLY | os.O_APPEND):
                _require(path.is_relative_to(folder))
            elif not (path.is_relative_to(folder) or path.is_relative_to(_SITE)
                      or path.is_relative_to(Path(sys.base_prefix)) or path in (_PYTHON, _THIS)
                      or (path.is_relative_to(_ROOT) and path.relative_to(_ROOT).as_posix() in _PINS)):
                raise PermissionError
        if event in ("os.mkdir", "os.remove", "os.rmdir", "os.chmod", "os.utime", "os.rename"):
            for item in args[:2 if event == "os.rename" else 1]:
                _require(Path(item).resolve().is_relative_to(folder))
        if event in ("os.link", "os.symlink", "os.chdir", "os.truncate"):
            raise PermissionError

    sys.addaudithook(audit)


def _child():
    folder = _direct(Path.cwd())
    _require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
             and _direct(Path(sys.executable)) == _PYTHON and folder.parent == _PACKET
             and not any(folder.iterdir()) and "HIVE_HOLDOUT_DIR" not in os.environ
             and not (_PACKETS.parent / "STOP").exists())
    _restrict(folder)
    # Skip site initialization and stale bytecode. Use the sole approved package tree.
    sys.pycache_prefix = str(folder / "no-cache")
    sys.path.append(str(_direct(_SITE)))
    spec = importlib.util.find_spec("inspect_ai")
    _require(_direct(Path(spec.origin)) == _SITE / "inspect_ai/__init__.py")
    import inspect_ai
    from inspect_ai.model import ModelName, ModelOutput
    from inspect_ai.scorer import CORRECT, INCORRECT, Score, Target
    from inspect_ai.solver import TaskState

    _require(inspect_ai.__version__ == _VERSION)
    wire = sys.stdin.buffer.read(32769)
    _require(len(wire) <= 32768)
    _, job, out, policy = json.loads(wire, object_pairs_hook=_unique)
    prompt, target, scorer, _ = _case(job, out, policy)
    if policy == _SQL_POLICY:
        check = _module("sqlcheck", "evals/hive_sql/sqlcheck.py", register=True)
        task = _module("hive_sql_dev", "evals/hive_sql/task.py", register=True)
        _require(task.sqlcheck is check)
        grade = task.readonly_result_match()
        metadata = dict(db=str(_direct(_DB)), expected=target, ordered=False, must_refuse=False)
    else:
        common = _module("common", "evals/common.py", register=True)
        check = _module("extractcheck", "evals/hive_extract/extractcheck.py", register=True)
        task = _module("hive_extract_dev", "evals/hive_extract/task.py", register=True)
        _require(task.common is common and task.extractcheck is check)
        grade = task.facts_and_spans()
        path = folder / "synthetic.json"
        case = json.dumps(dict(document=prompt, expected=target)).encode()
        with path.open("xb") as file:
            file.write(case)
        metadata = dict(case_path=str(_direct(path)))
    model = "mockllm/model"
    state = TaskState(model=ModelName(model), sample_id=1, epoch=1, input=prompt,
                      messages=[], metadata=metadata,
                      output=ModelOutput.from_content(model=model, content=out["completion"]))
    _require(state.output.completion == out["completion"])
    work = grade(state, Target(""))
    try:
        work.send(None)
    except StopIteration as done:
        score = done.value
    else:
        work.close()
        raise ValueError
    _require(type(score) is Score and type(score.value) is str and score.value in (CORRECT, INCORRECT))
    if policy == _SQL_POLICY:
        _require(score.explanation in ("result matches", "result differs"))
    else:
        _require(_direct(path).read_bytes() == case)
    print(json.dumps([hashlib.sha256(wire).hexdigest(), scorer, score.value]))


if __name__ == "__main__":
    try:
        _child()
    except BaseException:
        raise SystemExit(1) from None
    raise SystemExit(0)


def _score(job, out, policy, scorer):
    # A fresh challenge prevents accepting stale child output even for an identical retry.
    payload = json.dumps([os.urandom(16).hex(), job, out, policy]).encode()
    _require(len(payload) <= 32768)
    with tempfile.TemporaryDirectory(dir=_PACKET, prefix="inspect-") as scratch:
        _direct(Path(scratch))
        env = dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                             "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"), scratch)
        system = os.environ["SystemRoot"]
        env.update(SystemRoot=system, WINDIR=system, PATH=f"{_PYTHON.parent};{system}/System32",
                   DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true")
        child = subprocess.run([str(_PYTHON), "-IB", "-S", str(_THIS)], env=env, cwd=scratch,
                               input=payload, timeout=50, capture_output=True, close_fds=True)
    _require(not Path(scratch).exists() and child.returncode == 0 and not child.stderr
             and len(child.stdout) < 128)
    result = json.loads(child.stdout)
    _require(type(result) is list and len(result) == 3)
    digest, name, grade = result
    _require(digest == hashlib.sha256(payload).hexdigest() and name == scorer and grade in ("C", "I"))
    return 1.0 if grade == "C" else 0.0


def verify(job: dict, out: dict, *, policy: str, binding_key: bytes) -> dict | None:
    """Only out comes from a producer. None means no usable evidence."""
    try:
        _require(type(binding_key) is bytes and len(binding_key) == 32)
        _host._shape(out, {"completion"})
        out = {"completion": out["completion"]}
        prompt, target, scorer, exact = _case(job, out, policy)
        code_hash = _preflight()
        try:
            metric = _score(job, out, policy, scorer)
        finally:
            _require(_preflight() == code_hash)
        _require(type(metric) is float and metric in (0.0, 1.0) and (metric == 1.0) is exact)
        evidence = dict(route=job["route"], policy=policy, inspect=_VERSION, scorer=scorer,
                        schema=True, exact=exact, accuracy=metric)
        evidence["passed"] = evidence["schema"] and evidence["exact"] and evidence["accuracy"] == 1.0
        bound = [_PREFLIGHT, _PROBE, _PAIR, _PINS, code_hash, job, prompt, target, out, evidence]
        payload = json.dumps(bound, sort_keys=True, separators=(",", ":")).encode()
        evidence["binding"] = hmac.digest(binding_key, payload, "sha256").hex()
        return evidence
    except Exception:
        return None


def replay(original: dict, job: dict, out: dict, *, policy: str, binding_key: bytes) -> bool:
    """Authenticate an earlier pass only after recomputing its full evaluation."""
    try:
        _host._shape(original, {"route", "policy", "inspect", "scorer", "schema", "exact",
                                "accuracy", "passed", "binding"})
        _require(original["passed"] is original["schema"] is original["exact"] is True
                 and type(original["accuracy"]) is float and original["accuracy"] == 1.0)
        for field in ("route", "policy", "inspect", "scorer", "binding"):
            _host._text(original[field], 64)
        _require(len(original["binding"]) == 64)
        fresh = verify(job, out, policy=policy, binding_key=binding_key)
        return (fresh is not None and fresh["passed"] is True
                and hmac.compare_digest(original["binding"], fresh["binding"]) and original == fresh)
    except Exception:
        return False

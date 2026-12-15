"""Host-only HIVE-167 development check. Two fixed writers and one reviewed test."""
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
_PACKETS = _ROOT / "ledger/overseer/packets"
_PACKET = _PACKETS / "W03-TEST/a1"
_THIS = _ROOT / "scaffold/durable/regression_verifier.py"
_PYTHON = Path("C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe")
_GIT = Path("C:/Program Files/Git/cmd/git.exe")
_PREFLIGHT = "15fed99ce268cbc734e0ada94d61e5ae9bfb0f41f47d054ae33e2d88ce811389"
_PY_SHA = "5f7b89a612c9b8af1d6456cdfcd1dbe5ca630849e79aebced9bee9a6694952ec"
_GIT_SHA = "7b7971dd13f0c3a284e538601f2f9770b3a87dfaccb5fb52d68141c67ed22364"
_PRIOR = "4c00967e87a87ce4ae0ec2e1d6af29be9cfdf494"
_FIXED = "3b7f94fac0e037a74a08b2287929e246251d2780"
_WRITER = "scaffold/durable/receipt_effect.py"
_TEST = "scaffold/durable/test_receipt_effect.py"
_WRITERS = {_PRIOR: "3711d8cf1512ad5ddd8256f8556fb64997c1847c2b4ae2e40f80e421e3f8dc0d",
            _FIXED: "bd6eb0425f2de148b1d4a194193fe6e898cfd603238df3469bcc4241d23676c8"}
_ORACLE = "441f9f7a1fdbb98cfb504c3cbd295d78f1131e917170a443597a38c8b2280a6f"
_CASE = "test_receipt_effect.Publication.test_replay_and_conflict"
_POLICY = "w05-receipt-conflict-v1"


def _require(ok):
    if not ok:
        raise ValueError


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _wire(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode()


def _direct(path):
    _require(path.resolve(strict=True) == path)
    return path


def _read(path, limit=32768):
    with _direct(path).open("rb") as f:
        data = f.read(limit + 1)
    _require(0 < len(data) <= limit)
    return data


_LOADED = _sha(_read(_THIS))


def _guard():
    _require(os.name == "nt" and sys.flags.isolated and sys.dont_write_bytecode
             and Path(__file__) == _THIS and Path(sys.executable) == _PYTHON
             and Path.cwd() == _direct(_ROOT) and _direct(_ROOT / ".git").is_file()
             and _direct(_PACKET).is_dir()
             and not any((p / "STOP").exists() for p in (_PACKET, _PACKETS.parent, _ROOT)))


def _preflight():
    _guard()
    _require(_sha(_read(_PYTHON, 1048576)) == _PY_SHA
             and _sha(_read(_GIT, 1048576)) == _GIT_SHA
             and _sha(_read(_PACKETS / "W03/a1/s9-test-pair.json")) == _PREFLIGHT
             and _sha(_read(_ROOT / _WRITER).replace(b"\r\n", b"\n")) == _WRITERS[_FIXED]
             and _sha(_read(_ROOT / _TEST).replace(b"\r\n", b"\n")) == _ORACLE)
    _require(_sha(_read(_THIS)) == _LOADED)
    return _LOADED


def _exchange(process, limit, payload=b""):
    # Bound reads at the pipes, including during a timeout. Neither tool spawns jobs.
    def feed():
        with process.stdin as stream:
            stream.write(payload)

    with process, ThreadPoolExecutor(3) as pool:
        try:
            stdout = pool.submit(process.stdout.read, limit + 1)
            stderr = pool.submit(process.stderr.read, 1)
            writer = pool.submit(feed)
            status = process.wait(timeout=5)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
        writer.result()
        data = stdout.result()
        _require(not stderr.result() and 0 < len(data) <= limit)
        return status, data


def _sources():
    def git(*args):
        _guard()
        env = dict(SystemRoot=r"C:\Windows", GIT_CONFIG_GLOBAL="NUL", GIT_CONFIG_NOSYSTEM="1",
                   GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0",
                   GIT_CEILING_DIRECTORIES=str(_ROOT.parent))
        status, data = _exchange(subprocess.Popen(
            [_GIT, "--no-optional-locks", "--no-replace-objects", *args], cwd=_ROOT, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE), 8192)
        _require(status == 0)
        return data

    def blob(revision, path, pin):
        _require(git("rev-parse", "--show-toplevel") == _ROOT.as_posix().encode() + b"\n")
        data = git("show", revision + ":" + path)
        _require(_sha(data) == pin)
        return data.decode("ascii")

    return ({r: blob(r, _WRITER, pin) for r, pin in _WRITERS.items()}, blob(_FIXED, _TEST, _ORACLE))


def _restrict(scratch, counts):
    opens = 0

    def audit(event, args):
        nonlocal opens
        if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.system",
                             "os.startfile", "os.symlink", "os.chdir", "os.truncate")):
            raise PermissionError
        if event == "open" and type(args[0]) is not int:
            path = Path(args[0]).resolve()
            if args[2] & (os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_RDWR | os.O_APPEND):
                opens += 1
                _require(opens <= 4 and path.is_relative_to(scratch))
            else:
                _require(path.is_relative_to(scratch) or path.is_relative_to(Path(sys.base_prefix)))
        if event in ("os.mkdir", "os.rmdir", "os.remove", "os.chmod", "os.rename", "os.link"):
            for path in args[:2 if event in ("os.rename", "os.link") else 1]:
                _require(Path(path).resolve().is_relative_to(scratch))
        if event == "os.link":
            _require(Path(args[1]).name == "out.json" and 0 < Path(args[0]).stat().st_size <= 1024)
        if event in counts:
            counts[event] += 1
            _require(counts[event] <= 2)

    sys.addaudithook(audit)


def _exercise(writer, oracle, folder):
    # No on-disk imports of either module, including through the test's sys.path entry.
    _require(__name__ == "__main__" and _sha(writer) in _WRITERS.values() and _sha(oracle) == _ORACLE)
    _require("receipt_effect" not in sys.modules and "test_receipt_effect" not in sys.modules)
    effect = sys.modules["receipt_effect"] = types.ModuleType("receipt_effect")
    test = sys.modules["test_receipt_effect"] = types.ModuleType("test_receipt_effect")
    effect.__file__, test.__file__ = str(folder / _WRITER), str(folder / _TEST)
    exec(compile(writer, effect.__file__, "exec", dont_inherit=True), vars(effect))
    exec(compile(oracle, test.__file__, "exec", dont_inherit=True), vars(test))
    packet = folder / "ledger/overseer/packets/W05-RECEIPT/a1"
    _require(test.effect is effect and test.PACKET == packet)
    packet.mkdir(parents=True)
    case = test.Publication("test_replay_and_conflict")
    method = test.Publication.test_replay_and_conflict.__code__
    _require(type(case) is test.Publication and case.id() == _CASE)
    checks = []

    def observe(frame, event, arg):
        if event != "call" or frame.f_back.f_code is not method:
            return
        if frame.f_code is unittest.TestCase.assertEqual.__code__:
            value = frame.f_locals["first"]
            if type(value) is dict:
                _require(list(value) == ["out.json"])
                value = "single_file"
            checks.append(value)
        if frame.f_code is unittest.TestCase.assertRaises.__code__:
            _require(frame.f_locals["expected_exception"] is effect.Conflict)
            change = frame.f_back.f_locals["change"]
            _require(len(change) == 1)
            checks.append(next(iter(change)))

    class Result(unittest.TestResult):
        verdict = None

        def addFailure(self, item, err):
            tb = err[2]
            while tb and tb.tb_frame.f_code is not method:
                tb = tb.tb_next
            _require(item is case and err[0] is AssertionError
                     and str(err[1]) == "Conflict not raised by write_once"
                     and tb and tb.tb_frame.f_locals["change"] == {"work_id": "second"})
            self.verdict = "missed_work_id_conflict"
            self.failures.append((item, self.verdict))

        def addSuccess(self, item):
            _require(item is case)
            self.verdict = "passed"

    result = Result()
    sys.setprofile(observe)
    try:
        case.run(result)
    finally:
        sys.setprofile(None)
    _require(result.verdict and result.testsRun == 1 and not any(packet.iterdir())
             and not (result.skipped or result.errors or result.expectedFailures or result.unexpectedSuccesses))
    return dict(case=case.id(), tests=result.testsRun, checks=checks, verdict=result.verdict,
                failures=len(result.failures), passed=result.wasSuccessful())


def _child():
    folder = _direct(Path.cwd())
    _require(folder.parent == _direct(_PACKET) and folder.name.startswith("regression-")
             and not any(folder.iterdir()) and sys.flags.no_site and sys.flags.isolated
             and sys.dont_write_bytecode and Path(sys.executable) == _PYTHON
             and Path(__file__) == _THIS and not (_PACKETS.parent / "STOP").exists())
    wire = sys.stdin.buffer.read(16385)
    _require(len(wire) <= 16384)
    challenge, rev, source, oracle = json.loads(wire)
    writer, test = source.encode("ascii"), oracle.encode("ascii")
    _require(re.fullmatch("[a-f0-9]{64}", challenge) and _sha(writer) == _WRITERS[rev]
             and _sha(test) == _ORACLE)
    counts = {"os.link": 0, "os.rename": 0}
    _restrict(folder, counts)
    report = _exercise(writer, test, folder)
    report.update(revision=rev, writer=_sha(writer), oracle=_sha(test), operations=counts)
    sys.stdout.buffer.write(_sha(wire).encode() + b"\n" + _wire(report))
    return int(not report["passed"])


if __name__ == "__main__":
    try:
        status = _child()
    except BaseException:
        raise SystemExit(2) from None
    raise SystemExit(status)


def _trial(rev, writer, test, challenge):
    _require(_sha(writer.encode("ascii")) == _WRITERS[rev] and _sha(test.encode("ascii")) == _ORACLE)
    payload = _wire([challenge, rev, writer, test])
    _guard()
    with tempfile.TemporaryDirectory(dir=_PACKET, prefix="regression-") as scratch:
        _direct(Path(scratch))
        env = dict(SystemRoot=r"C:\Windows", TMP=scratch, TEMP=scratch, USERPROFILE=scratch)
        status, data = _exchange(subprocess.Popen(
            [_PYTHON, "-IB", "-S", _THIS], cwd=scratch, env=env, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE), 1024, payload)
    _require(not Path(scratch).exists())
    return _report(rev, payload, status, data)


def _report(rev, payload, status, data):
    response, _, raw = data.partition(b"\n")
    prior = rev == _PRIOR
    checks = ["created", "exists_identical", "work_id"]
    if not prior:
        checks.extend(["status", "usage", "single_file"])
    expected = dict(case=_CASE, tests=1, checks=checks, failures=int(prior), passed=not prior,
                    revision=rev, writer=_WRITERS[rev], oracle=_ORACLE,
                    verdict="missed_work_id_conflict" if prior else "passed",
                    operations={"os.link": 2 if prior else 1, "os.rename": int(prior)})
    # Exact canonical bytes reject duplicate keys, trailing text and bool/int coercion.
    _require(type(status) is int and status == int(prior) and response == _sha(payload).encode()
             and raw == _wire(expected))
    return dict(json.loads(raw), exit=status, report_sha256=_sha(raw))


def _fields(obj, keys):
    _require(type(obj) is dict and len(obj) == len(keys)
             and all(type(k) is str and len(k) <= 32 for k in obj) and obj.keys() == keys)


def _bind(job, out, evidence, key):
    inputs = [_PREFLIGHT, _PY_SHA, _GIT_SHA, _WRITERS, _ORACLE, job, out, evidence]
    return hmac.digest(key, _wire(inputs), "sha256").hex()


def verify(job: dict, out: dict, *, policy: str, binding_key: bytes) -> dict | None:
    """Only out is producer data. Always reproduce both sides before issuing evidence."""
    try:
        _require(type(binding_key) is bytes and len(binding_key) == 32
                 and type(policy) is str and policy == _POLICY)
        _fields(job, {"work_id", "route", "version", "artifact", "revision", "oracle"})
        _fields(out, {"sha256"})
        job, out = job.copy(), out.copy()
        _require(all(type(v) is str and len(v) <= 128 for v in job.values())
                 and re.fullmatch("[a-zA-Z0-9_-]{1,128}", job["work_id"])
                 and job["route"] == "HIVE-167" and job["version"] == "1"
                 and job["artifact"] == "w05-receipt-writer" and job["oracle"] == _CASE
                 and type(out["sha256"]) is str and out["sha256"] == _WRITERS[job["revision"]])
        code = _preflight()
        challenge = _sha(os.urandom(32) + _wire([code, job, out, policy, _PREFLIGHT]))
        try:
            sources, test = _sources()
            before = _trial(_PRIOR, sources[_PRIOR], test, challenge)
            after = _trial(_FIXED, sources[_FIXED], test, challenge)
        finally:
            _require(_preflight() == code)
        _require(before["passed"] is False and before["verdict"] == "missed_work_id_conflict"
                 and after["passed"] is True and after["verdict"] == "passed")
        evidence = dict(route=job["route"], policy=policy, adapter=code, challenge=challenge,
                        revision=job["revision"], original=before, repaired=after,
                        passed=job["revision"] == _FIXED and after["passed"])
        return dict(evidence, binding=_bind(job, out, evidence, binding_key))
    except Exception:
        return None


def _same(actual, expected):
    _require(type(actual) is type(expected))
    if type(expected) is dict:
        _fields(actual, expected.keys())
        for key in expected:
            _same(actual[key], expected[key])
    elif type(expected) is list:
        _require(len(actual) == len(expected))
        for a, b in zip(actual, expected):
            _same(a, b)
    else:
        _require(actual == expected)


def replay(original: dict, job: dict, out: dict, *, policy: str, binding_key: bytes) -> bool:
    """Check a prior authenticated pass against new trials with a fresh challenge."""
    try:
        _fields(original, {"route", "policy", "adapter", "challenge", "revision", "original",
                           "repaired", "passed", "binding"})
        _require(original["passed"] is True and all(
            type(original[k]) is str and re.fullmatch("[a-f0-9]{64}", original[k])
            for k in ("binding", "challenge")))
        fresh = verify(job, out, policy=policy, binding_key=binding_key)
        _require(fresh and fresh["passed"] and fresh["challenge"] != original["challenge"])
        fresh["challenge"] = original["challenge"]
        del fresh["binding"]
        _require(hmac.compare_digest(original["binding"], _bind(job, out, fresh, binding_key)))
        _same(original, dict(fresh, binding=original["binding"]))
        return True
    except Exception:
        return False

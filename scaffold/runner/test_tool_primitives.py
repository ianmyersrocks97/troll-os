"""Run one group at the assigned root with system Python -IB."""
import csv
import hashlib
import io
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W08-TOOLS/a1"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
SYSTEM = Path("C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe")
GIT = Path("C:/Program Files/Git/mingw64/bin/git.exe")
PY_SHA = "5f7b89a612c9b8af1d6456cdfcd1dbe5ca630849e79aebced9bee9a6694952ec"
GIT_SHA = "1a0043555d254618f2d56c936c3d9a1fbfb878bc878416a133c346bc7835eda9"
MERGE = "3b7f94fac0e037a74a08b2287929e246251d2780"
FIRST = "4c00967e87a87ce4ae0ec2e1d6af29be9cfdf494"
OTHER = "10a35cc9de818b2418f08fb056730406d6f3d993"
WRITER = "scaffold/durable/receipt_effect.py"
SOURCE = "bd6eb0425f2de148b1d4a194193fe6e898cfd603238df3469bcc4241d23676c8"
ZIP = "62f73a8c4f477957464f5fcc75aae47a4f0663fbcabad85e6638f031838a2537"
IDS = dict(system_probe="HIVE-501", git_inspect="HIVE-164", source_locate="HIVE-162",
           library_build="HIVE-171", test_regression="HIVE-167")
ARGS = dict(system_probe="git_python", git_inspect="receipt_merge", source_locate="write_once",
            library_build="receipt_effect", test_regression="replay_and_conflict")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def wire(data):
    return json.dumps(data, separators=(",", ":"), sort_keys=True).encode()


def preflight():
    def check(path, digest):
        assert str(path.resolve(strict=True)) == str(path) and path.stat().st_size <= 8_388_608
        data = path.read_bytes()
        assert sha(data) == digest
        return data

    assert Path(__file__).resolve() == BASE / "scaffold/runner/test_tool_primitives.py"
    assert PACKET.resolve(strict=True) == PACKET and Path.cwd() == BASE == BASE.resolve()
    assert Path(sys.executable) == SYSTEM
    check(SYSTEM, PY_SHA)
    pins = json.loads(check(LEDGER / "packets/W05/a1/s9-dbos-preflight.json",
                            "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"))
    assert PYTHON == Path(pins["python"])
    assert pins["interpreter_sha256"] == "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082"
    check(PYTHON, pins["interpreter_sha256"])
    check(BASE / "requirements.lock", pins["lock_sha256"])
    assert pins["records"]
    for name, record in pins["records"].items():
        check(PYTHON.parents[1] / "Lib/site-packages" / name / "RECORD", record["record_hash"])
    check(BASE / "evals/hive_sql/data/shop.sqlite", "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392")


def launch(group):
    preflight()
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="check-") as tmp:
        assert Path(tmp).resolve() == Path(tmp)
        env = dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME", "XDG_DATA_HOME",
                             "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "HIVE_STATE_DIR"), tmp)
        env.update(SystemRoot=r"C:\Windows", WINDIR=r"C:\Windows", SYSTEMDRIVE="C:", OS="Windows_NT",
                   PROCESSOR_ARCHITECTURE="AMD64", PATH=str(PYTHON.parent) + r";C:\Windows\System32",
                   DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true",
                   PYTHONDONTWRITEBYTECODE="1")
        with subprocess.Popen([PYTHON, "-IB", __file__, group, "--child"], env=env, cwd=tmp,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            with ThreadPoolExecutor(2) as pool:
                out = pool.submit(child.stdout.read, 4097)
                err = pool.submit(child.stderr.read, 1)
                try:
                    status = child.wait(timeout=80)
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.wait(timeout=5)
            lines = out.result().decode("ascii").splitlines()
            assert len(out.result()) <= 4096
            for line in lines:
                if re.fullmatch(r"(?:PASS|FAIL) test_[a-z_]+(?: at [0-9]+)?", line):
                    print(line)
            expected = unittest.defaultTestLoader.getTestCaseNames(GROUPS[group])
            assert status == 0 and not err.result() and expected and lines == ["PASS " + n for n in expected]
    assert not Path(tmp).exists()


class Scope:
    def __init__(self, op, argument=None, work_id="HX-W08"):
        self.directory = Path.cwd() / ("tools-" + secrets.token_hex(8))
        self.directory.mkdir()
        argument = ARGS[op] if argument is None else argument
        self.request = dict(operation=op, capability=IDS[op], work_id=work_id, argument=argument)
        digest = sha(wire(dict(scope=self.directory.name, request=self.request)))
        self.grant = stage.Grant(work_id, op, self.directory / "result", digest, time.time_ns() + 60_000_000_000)

    def bind(self, **updates):
        return host.bind_tools(directory=self.directory, grant=replace(self.grant, **updates) if updates else self.grant,
                               argument=self.request["argument"])


def snapshot():
    paths = [BASE / WRITER, BASE / "scaffold/durable/test_receipt_effect.py", tools._SENSOR,
             BASE / ".git", BASE / "scaffold/runner/file_primitives.py", Path(__file__), tools._THIS]
    return [(p.stat().st_ino, p.stat().st_mtime_ns, sha(p.read_bytes())) for p in paths]


class Workflow(unittest.TestCase):
    def run_pair(self, scope):
        before = snapshot()
        op, grant = scope.grant.operation, scope.grant
        self.assertEqual(grant.input_digest, tools.input_digest(scope.directory, scope.request))
        submit = scope.bind()
        with patch.object(host._gateway, "decide", wraps=host._gateway.decide) as gateway:
            result = submit(scope.request)
            self.assertIsInstance(result, files.Result)
            self.assertEqual((result.capability, result.operation), (IDS[op], op))
            self.assertEqual(result, submit(dict(reversed(list(scope.request.items())))))
            self.assertEqual(gateway.call_count, 2)
            for call in gateway.call_args_list:
                self.assertEqual(call.args, (dict(kind="PERMISSION_CHECK", tool=op, allowed_tools=[op],
                                                  path=str(grant.destination), allowed_roots=[str(scope.directory)],
                                                  input_digest=grant.input_digest),))
        self.assertEqual(before, snapshot())
        self.assertEqual(list(scope.directory.iterdir()), [])
        grant.revoke()
        with patch.object(subprocess, "Popen") as start:
            self.assertEqual(submit(scope.request), "denied")
            start.assert_not_called()
        self.assertEqual(wire(json.loads(result.value)), result.value)
        return json.loads(result.value)

    def test_system_and_git(self):
        with patch.dict(os.environ, {"GIT_DIR": "canary", "PYTHONPATH": "canary", "GIT_TRACE": "canary",
                                     "SECRET": "canary"}), patch.object(subprocess, "Popen", wraps=subprocess.Popen) as starts:
            probe = self.run_pair(Scope("system_probe"))
            state = self.run_pair(Scope("git_inspect"))
        self.assertEqual(probe, dict(git=["git version 2.55.0.windows.3", GIT_SHA], python=["Python 3.11.9", PY_SHA]))
        self.assertEqual(state, dict(merge=MERGE, parents=[FIRST, OTHER], ancestor_of="refs/heads/hx/next03-20261213",
                                     changes=[["A", "docs/RECEIPT_RECONCILIATION.md"], ["M", WRITER],
                                              ["A", "scaffold/durable/test_receipt_effect.py"]]))
        self.assertEqual(starts.call_count, 18)
        for call in starts.call_args_list:
            argv, env = call.args[0], call.kwargs["env"]
            self.assertNotIn("canary", str(call))
            if argv[0] == SYSTEM:
                self.assertEqual(argv, [SYSTEM, "-IB", "-S", "--version"])
                self.assertEqual(env, dict(SystemRoot=r"C:\Windows"))
            else:
                self.assertEqual(argv[:4], [GIT, "--no-optional-locks", "--no-replace-objects", "--no-pager"])
                self.assertEqual(call.kwargs["cwd"], BASE)
                self.assertEqual((env["GIT_ALLOW_PROTOCOL"], env["GIT_NO_LAZY_FETCH"]), ("", "1"))
                self.assertIn(argv[8], {"rev-parse", "--version", "rev-list", "diff-tree", "merge-base"})

    def test_changed_symbol(self):
        original = Scope("source_locate")
        alternate = Scope("source_locate", "validate_text")
        self.assertEqual(original.bind()(alternate.request), "denied")
        for scope, before, after, added, removed, digest in (
                (original, [58, 94], [120, 156], 31, 31, "d7d82e75515c1ccea2b08b310c48be52dc73d1e49ab4e0fe593308241ce72a9b"),
                (alternate, [31, 48], [45, 70], 14, 6, "3e36499204e1cd4dd538c4d68b1a1df46d02e504c22f99f4543a27ac5ef57bee")):
            self.assertEqual(self.run_pair(scope), dict(path=WRITER, symbol=scope.request["argument"],
                                                       before=before, after=after, added=added,
                                                       removed=removed, diff_sha256=digest))

    def test_private_zip_smoke(self):
        scope = Scope("library_build", work_id="HX-OTHER")
        real, archives = tools._python, []

        def inspect(live, folder, payload):
            self.assertEqual(folder, scope.directory)
            archives.append((folder / "receipt.zip").read_bytes())
            return real(live, folder, payload)

        with patch.object(tools, "_python", side_effect=inspect):
            result = self.run_pair(scope)
        self.assertEqual(len(archives), 2)
        self.assertEqual(archives[0], archives[1])
        self.assertEqual((sha(archives[0]), len(archives[0])), (ZIP, 6033))
        with zipfile.ZipFile(io.BytesIO(archives[0])) as package:
            self.assertEqual(package.namelist(), ["receipt_effect.py"])
            self.assertIsNone(package.testzip())
            source = package.read("receipt_effect.py")
            self.assertEqual(source, (BASE / WRITER).read_bytes().replace(b"\r\n", b"\n"))
            self.assertEqual(sha(source), SOURCE)
        sample = dict(input_digest=scope.grant.input_digest, work_id="HX-OTHER", routes_used=["stub"],
                      status="NOT_RUN", verdict={}, usage={})
        canonical = sha(json.dumps(sample, sort_keys=True, indent=2).encode())
        self.assertEqual(result, dict(origin="receipt.zip/receipt_effect.py", canonical=canonical, size=6033,
                                      sha256=ZIP, current=[True, "ok"], mismatch=[False, "work_id mismatch"]))

    def test_real_regression_and_replay(self):
        real, calls = tools._python, []

        def observe(live, folder, payload):
            self.assertEqual(folder, BASE)
            work_id, (key, nonce, prior) = json.loads(payload)
            self.assertEqual(work_id, "HX-W08")
            calls.append((sha(key.encode()), nonce, prior is None))
            return real(live, folder, payload)

        with patch.object(tools, "_python", side_effect=observe):
            result = self.run_pair(Scope("test_regression"))
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], calls[1][0])
        self.assertNotEqual(calls[0][1], calls[1][1])
        self.assertEqual([c[2] for c in calls], [True, False])
        self.assertEqual(result["adapter"], "cda671303b7b6be981a523953841127081f27b5b1ba78cf81b15af8df8a4fbf9")
        self.assertIs(result["passed"], True)
        for name, rev, code, verdict, assertions, links in (
                ("original", FIRST, 1, "missed_work_id_conflict", 3, 2), ("repaired", MERGE, 0, "passed", 6, 1)):
            trial = result[name]
            self.assertEqual((trial["revision"], trial["exit"], trial["verdict"]), (rev, code, verdict))
            self.assertEqual(trial["case"], "test_receipt_effect.Publication.test_replay_and_conflict")
            self.assertEqual(trial["oracle"], "441f9f7a1fdbb98cfb504c3cbd295d78f1131e917170a443597a38c8b2280a6f")
            self.assertEqual((trial["tests"], len(trial["checks"])), (1, assertions))
            self.assertEqual(trial["operations"], {"os.link": links, "os.rename": code})
            self.assertIs(trial["passed"], code == 0)
            self.assertEqual(trial["failures"], code)
            self.assertEqual(trial["report_sha256"], sha(wire({k: v for k, v in trial.items()
                                                               if k not in ("report_sha256", "exit")})))


class Contract(unittest.TestCase):
    def test_catalog(self):
        raw = (BASE / "catalog/HIVE_catalog_620_flagged_v2.csv").read_bytes()
        self.assertEqual(sha(raw), "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae")
        rows = csv.DictReader(io.StringIO(raw.decode()))
        self.assertEqual(sorted((r["id"], r["family"]) for r in rows if r["id"] in IDS.values()),
                         [("HIVE-162", "code"), ("HIVE-164", "code"), ("HIVE-167", "code"),
                          ("HIVE-171", "code"), ("HIVE-501", "inventory")])
        self.assertEqual(tools.OPERATIONS, IDS)
        self.assertTrue(set(IDS).isdisjoint(files.OPERATIONS))

    def test_fallback_receipt(self):
        folder = Path.cwd() / ("stage-" + secrets.token_hex(8))
        folder.mkdir()
        request = dict(operation="stage_receipt", work_id="HX-W08", filename="receipt.json", purpose="preview")
        grant = stage.Grant("HX-W08", "stage_receipt", folder / "receipt.json", sha(wire(request)), time.time_ns() + 10**10)
        submit = host.bind(directory=folder, grant=grant)
        self.assertEqual(submit(Scope("test_regression").request), "denied")
        self.assertEqual(submit(request), "created")
        original = grant.destination.lstat()
        self.assertEqual(submit(request), "exists_identical")
        self.assertTrue(os.path.samestat(original, grant.destination.lstat()))
        self.assertEqual(list(folder.iterdir()), [grant.destination])
        valid, reason, receipt = stage.receipt_effect.validate_file(grant.destination, "HX-W08")
        self.assertTrue(valid and reason == "ok" and receipt["status"] == "NOT_RUN")

    def test_invalid_bindings_and_requests(self):
        class Impostor(str):
            pass

        with patch.object(subprocess, "Popen") as start, patch.object(host._gateway, "decide") as gateway:
            for op in IDS:
                scope = Scope(op)
                for change in (dict(work_id="HX-OTHER"), dict(operation="file_list"), dict(operation="system_probe"
                               if op != "system_probe" else "git_inspect"), dict(vault_ref="vault:stage:1"),
                               dict(input_digest="0" * 64), dict(expires_ns=0), dict(expires_ns=True),
                               dict(destination=scope.directory / "Result"), dict(destination=Path.cwd() / "result")):
                    self.assertRaises(ValueError, scope.bind, **change)
                submit = scope.bind()
                for argument in ("", None, "HEAD", "--help", "run", "write_once ", "python.exe", "../file",
                                 "shell", "other_test", Impostor(ARGS[op]), "x" * 1024):
                    self.assertRaises(ValueError, Scope(op, argument if argument is not None else "").bind)
                    self.assertEqual(submit(dict(scope.request, argument=argument)), "denied")
                for change in (dict(capability="HIVE-001"), dict(work_id="HX-OTHER"), dict(secret="canary"),
                               dict(operation="file_pack"), dict(repo="."), dict(test=""), dict(flags=[]),
                               dict(revision=MERGE), dict(path="x"), dict(command="git"), dict(code="canary")):
                    self.assertEqual(submit(dict(scope.request, **change)), "denied")
                self.assertEqual(submit(None), "denied")
                scope.grant.revoke()
                self.assertRaises(ValueError, scope.bind)
                self.assertEqual(submit(scope.request), "denied")
            gateway.assert_not_called()
            start.assert_not_called()

    def test_authority(self):
        scope = Scope("library_build")
        submit = scope.bind()
        real = host._gateway.decide
        with patch.object(subprocess, "Popen") as starts:
            with patch.object(stage.time, "time_ns", return_value=scope.grant.expires_ns):
                self.assertEqual(submit(scope.request), "denied")
            for change in (dict(kind="OTHER"), dict(inputs_sha256="0" * 64), dict(outcome="DENY"),
                           dict(policy_version=2), dict(policy_version=True)):
                with patch.object(host._gateway, "decide", side_effect=lambda check: replace(real(check), **change)):
                    self.assertEqual(submit(scope.request), "denied")
            with patch.object(host, "_gateway"):
                self.assertEqual(submit(scope.request), "denied")

            def revoke(check):
                answer = real(check)
                scope.grant.revoke()
                return answer

            with patch.object(host._gateway, "decide", side_effect=revoke):
                self.assertEqual(submit(scope.request), "denied")
            starts.assert_not_called()
        self.assertFalse(any(scope.directory.iterdir()))

    def test_cross_grant_and_forged_evidence(self):
        real, records = tools._python, []

        def capture(live, folder, payload):
            response = real(live, folder, payload)
            records.append(response)
            return response

        scope = Scope("test_regression")
        submit = scope.bind()
        with patch.object(tools, "_python", side_effect=capture):
            self.assertIsInstance(submit(scope.request), files.Result)
        proof = records[0][32:]
        other = Scope("test_regression")
        with patch.object(tools, "_python", return_value=records[0]):
            self.assertEqual(submit(scope.request), "denied")
            self.assertEqual(other.bind()(other.request), "denied")
        rejected = []

        def foreign_replay(live, folder, payload):
            job, data = json.loads(payload)
            data[2] = json.loads(proof)
            try:
                return real(live, folder, wire([job, data]))
            except ValueError:
                rejected.append(True)
                raise

        with patch.object(tools, "_python", side_effect=foreign_replay):
            self.assertEqual(other.bind()(other.request), "denied")
        self.assertEqual(rejected, [True])
        for change in (dict(tests=0), dict(tests=True), dict(passed=False), dict(case="other"),
                       dict(exit=False), dict(checks=[]), dict(operations={}), dict(revision=FIRST)):
            data = json.loads(proof)
            data["repaired"].update(change)
            self.assertRaises(ValueError, tools._evidence, wire(data))
        for change in (dict(adapter="0" * 64), dict(revision=FIRST), dict(passed=1), dict(route="HIVE-501")):
            self.assertRaises(ValueError, tools._evidence, wire(dict(json.loads(proof), **change)))
        self.assertRaises(ValueError, tools._evidence, proof + b" ")


class Security(unittest.TestCase):
    def test_stop_target_and_alias(self):
        scope = Scope("git_inspect")
        submit = scope.bind()
        with patch.object(subprocess, "Popen") as starts:
            stop = Path.cwd() / "STOP"
            stop.touch(exist_ok=False)
            try:
                self.assertEqual(submit(scope.request), "denied")
            finally:
                stop.unlink()
            with patch.object(files, "LEDGER_STOP", Path.cwd() / "policy.yaml"):
                self.assertEqual(submit(scope.request), "denied")
            scope.directory.rename(scope.directory.with_name("old-tools"))
            scope.directory.mkdir()
            self.assertEqual(submit(scope.request), "denied")
            submit = scope.bind()
            alias = scope.directory / "RESULT"
            sentinel = Path.cwd() / "old-tools" / "fixture"
            sentinel.write_bytes(b"protected")
            alias.hardlink_to(sentinel)
            self.assertEqual(submit(scope.request), "denied")
            self.assertRaises(ValueError, scope.bind)
            self.assertEqual(alias.read_bytes(), b"protected")
            starts.assert_not_called()

    def test_pin_drift_before_launch(self):
        read = tools._read
        for target, op in ((tools._GIT, "git_inspect"), (BASE / ".git", "system_probe"),
                           (tools._SENSOR, "test_regression"), (tools._WRAPPER, "test_regression")):
            scope = Scope(op)
            submit = scope.bind()
            with patch.object(tools, "_read", side_effect=lambda p, *a: b"drift" if p == target else read(p, *a)), \
                    patch.object(subprocess, "Popen") as starts:
                self.assertEqual(submit(scope.request), "denied")
                starts.assert_not_called()
        scope = Scope("system_probe")
        with patch.object(tools, "_read", side_effect=lambda p, *a: b"drift" if p == SYSTEM else read(p, *a)), \
                patch.object(subprocess, "Popen") as starts:
            self.assertEqual(scope.bind()(scope.request), "denied")
            starts.assert_not_called()

    def test_git_root_parents_paths_and_probe(self):
        scope = Scope("git_inspect")
        with patch.object(tools, "_exchange", return_value=b"other\n"), patch.object(subprocess, "Popen") as starts:
            self.assertEqual(scope.bind()(scope.request), "denied")
            self.assertEqual(starts.call_count, 1)
        parents = f"{MERGE} {FIRST} {OTHER}\n".encode()
        for sequence in ([parents.replace(FIRST.encode(), OTHER.encode())], [parents, b"no"],
                         [parents, b"", b"M\tother\n"]):
            with patch.object(tools, "_git", side_effect=sequence):
                self.assertEqual(scope.bind()(scope.request), "denied")
        scope = Scope("system_probe")
        with patch.object(tools, "_git", return_value=b"unexpected\n"), \
                patch.object(tools, "_python", return_value=b"Python 3.11.9\r\n"):
            self.assertEqual(scope.bind()(scope.request), "denied")
        for op in ("source_locate", "library_build"):
            scope = Scope(op)
            with patch.object(tools, "_git", return_value=b"wrong"), patch.object(tools, "_python") as smoke:
                self.assertEqual(scope.bind()(scope.request), "denied")
                smoke.assert_not_called()

    def test_zip_drift_and_cleanup(self):
        source = (BASE / WRITER).read_bytes().replace(b"\r\n", b"\n")
        raw = tools._build(source)
        scope = Scope("library_build")
        submit = scope.bind()
        with patch.object(tools, "_git", return_value=source):
            with patch.object(tools, "_build", return_value=raw[:-1] + b"x"), patch.object(tools, "_python") as smoke:
                self.assertEqual(submit(scope.request), "denied")
                smoke.assert_not_called()
            for status in (b"", b'{"ok":true}', TimeoutError()):
                with patch.object(tools, "_python", side_effect=[status]):
                    self.assertEqual(submit(scope.request), "denied")
                self.assertFalse(any(scope.directory.iterdir()))

            real, rejected = tools._python, []

            def corrupt_zip(live, folder, payload):
                path = folder / "receipt.zip"
                path.write_bytes(raw[:-1] + b"x")
                try:
                    return real(live, folder, payload)
                except ValueError:
                    rejected.append(True)
                    raise
                finally:
                    path.write_bytes(raw)

            with patch.object(tools, "_python", side_effect=corrupt_zip):
                self.assertEqual(submit(scope.request), "denied")
            self.assertEqual(rejected, [True])
            self.assertFalse(any(scope.directory.iterdir()))

            def replace_zip(live, folder, payload):
                path = folder / "receipt.zip"
                path.rename(folder / "old.zip")
                path.write_bytes(raw)
                raise TimeoutError

            with patch.object(tools, "_python", side_effect=replace_zip):
                self.assertEqual(submit(scope.request), "denied")
            self.assertEqual((scope.directory / "receipt.zip").read_bytes(), raw)

    def test_timeout_and_output_limit(self):
        scope = Scope("system_probe")
        wait, observed = subprocess.Popen.wait, []

        def timeout(child, *args, **kw):
            if not observed:
                observed.append(child)
                raise subprocess.TimeoutExpired("git", 5)
            return wait(child, *args, **kw)

        with patch.object(subprocess.Popen, "wait", timeout):
            self.assertEqual(scope.bind()(scope.request), "denied")
        self.assertIsNotNone(observed[0].poll())
        for out, err, status in ((b"x" * 8193, b"", 0), (b"", b"x", 0), (b"ok", b"", 1)):
            with patch.object(subprocess, "Popen") as popen:
                child = popen.return_value
                child.stdout, child.stderr, child.stdin = io.BytesIO(out), io.BytesIO(err), io.BytesIO()
                child.wait.return_value = status
                self.assertRaises(ValueError, tools._exchange, child)


GROUPS = {"test": Workflow, "contract": Contract, "security": Security}


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise SystemExit(1)
    assert len(sys.argv) in (2, 3) and sys.argv[1] in GROUPS
    assert not any((p / "STOP").exists() for p in (BASE, LEDGER, PACKET))
    group = sys.argv[1]
    if len(sys.argv) == 2:
        launch(group)
    else:
        here = Path.cwd()
        assert sys.argv[2:] == ["--child"] and Path(sys.executable) == PYTHON
        assert here == here.resolve() == Path(os.environ["HIVE_STATE_DIR"]) and here.parent == PACKET
        assert re.fullmatch("check-[a-z0-9_]{8}", here.name) and not any(here.iterdir())
        sys.path.insert(0, str(BASE))
        from scaffold.runner import file_primitives as files, stage_receipt as stage, tool_primitives as tools

        (here / "policy.yaml").write_bytes(b"policy_version: 1\n")
        host = tools.ToolHost(here)
        def private_only(event, args):
            if event.startswith(("socket.", "os.system", "os.startfile", "os.spawn", "os.exec")):
                raise PermissionError
            if event == "open" and type(args[0]) is not int and args[2] & (
                    os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_RDWR | os.O_APPEND):
                if not Path(args[0]).resolve().is_relative_to(here):
                    raise PermissionError

        sys.addaudithook(private_only)
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(GROUPS[group])
        assert suite.countTestCases()
        for case in suite:
            assert not any((p / "STOP").exists() for p in (BASE, LEDGER, PACKET))
            result = unittest.TestResult()
            case.run(result)
            if not result.wasSuccessful() or result.skipped or result.testsRun != 1:
                trace = (result.failures + result.errors + [(None, "")])[0][1]
                lines = re.findall(r"(?:test_)?tool_primitives.py.*, line ([0-9]+)", trace)
                print("FAIL", case._testMethodName, "at", lines[-1] if lines else "0")
                raise SystemExit(1)
            print("PASS", case._testMethodName)

"""python -IB scaffold/runner/test_file_primitives.py test|contract|security"""
import csv
import hashlib
import io
import json
import os
import re
import secrets
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import warnings
import zipfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W08-FILES/a1"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
FIXTURE = (("alpha.txt", b"abc"), ("copy.bin", b"abc"), ("empty", None), ("nested", None),
           ("nested/alpha.txt", b"\x00Z"), ("nested/other", b"abd"), ("nested/zero", b""))
IDS = dict(file_list="HIVE-021", file_find="HIVE-022", file_pack="HIVE-023", file_unpack="HIVE-023",
           file_checksum="HIVE-024", file_duplicates="HIVE-025", file_usage="HIVE-026")
ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def launch(group):
    """Repeat W04's isolated preflight. No external HIVE import in the launcher."""
    assert Path.cwd().resolve() == BASE and PACKET.resolve() == PACKET
    assert Path(__file__).resolve() == BASE / "scaffold/runner/test_file_primitives.py"
    preflight = (LEDGER / "packets/W05/a1/s9-dbos-preflight.json").read_bytes()
    assert sha(preflight) == "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"
    pins = json.loads(preflight)
    assert PYTHON == PYTHON.resolve() == Path(pins["python"])
    assert pins["interpreter_sha256"] == "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082"
    assert sha(PYTHON.read_bytes()) == pins["interpreter_sha256"]
    assert sha((BASE / "requirements.lock").read_bytes()) == pins["lock_sha256"]
    assert all(sha((PYTHON.parents[1] / "Lib/site-packages" / name / "RECORD").read_bytes()) == item["record_hash"]
               for name, item in pins["records"].items())
    assert sha((BASE / "evals/hive_sql/data/shop.sqlite").read_bytes()) == "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392"
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="files-") as tmp:
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "SYSTEMROOT", "WINDIR", "COMSPEC", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE",
            "NUMBER_OF_PROCESSORS", "PATHEXT", "OS"}}
        env.update(dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                                  "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "HIVE_STATE_DIR"), tmp))
        env.update(PATH=str(PYTHON.parent) + ";" + os.path.join(os.environ["SystemRoot"], "System32"),
                   DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true", PYTHONDONTWRITEBYTECODE="1")
        assert Path(tmp).resolve() == Path(tmp) and not (LEDGER / "STOP").exists()
        result = subprocess.run([str(PYTHON), "-IB", __file__, group, "--child"], env=env,
                                cwd=tmp, timeout=80, capture_output=True)
        for line in result.stdout.decode("ascii", errors="replace").splitlines():
            if re.fullmatch(r"(?:PASS|FAIL) test_[a-z_]+(?: at [0-9]+)?", line):
                print(line)
        assert result.returncode == 0 and not result.stderr and result.stdout.startswith(b"PASS test_")
    assert not Path(tmp).exists()


def create(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def manifest_for(items):
    return tuple((name, None if raw is None else sha(raw)) for name, raw in items)


def approval(scope, operation="file_list", argument=""):
    request = dict(work_id="HX-W08", operation=operation, capability=IDS[operation], argument=argument)
    raw = json.dumps({"request": request, "scope": scope.directory.name, "manifest": scope.manifest},
                     separators=(",", ":"), sort_keys=True).encode()
    grant = stage.Grant("HX-W08", operation, scope.directory / "result", sha(raw), time.time_ns() + 60_000_000_000)
    return request, grant


class Scope:
    def __init__(self, items=FIXTURE):
        self.directory = Path.cwd() / ("files-" + secrets.token_hex(8))
        self.source = self.directory / "source"
        self.source.mkdir(parents=True)
        for name, raw in items:
            path = self.source / name
            if raw is None:
                path.mkdir()
            else:
                create(path, raw)
        self.manifest = manifest_for(items)

    def bind(self, grant, argument=""):
        return host.bind_files(directory=self.directory, grant=grant, manifest=self.manifest, argument=argument)

    def submit(self, operation="file_list", argument=""):
        request, grant = approval(self, operation, argument)
        return self.bind(grant, argument)(request)


class Workflow(unittest.TestCase):
    def test_real_gateway_workflow_and_replay(self):
        scope = Scope()
        excluded = Path.cwd() / "alpha.txt"
        create(excluded, b"synthetic excluded")
        before = {p: (p.stat().st_ino, p.read_bytes()) for p in scope.source.rglob("*") if p.is_file()}

        def run(target, op, expected, argument=""):
            request, grant = approval(target, op, argument)
            submit = target.bind(grant, argument)
            with patch.object(host._gateway, "decide", wraps=host._gateway.decide) as gateway:
                answer = submit(request)
                self.assertEqual(answer, files.Result(IDS[op], op, expected))
                self.assertEqual(submit(dict(reversed(list(request.items())))), answer)
                self.assertEqual(gateway.call_count, 2)
                for call in gateway.call_args_list:
                    self.assertEqual(call.args, (dict(kind="PERMISSION_CHECK", tool=op, allowed_tools=[op],
                                                      path=str(grant.destination), allowed_roots=[str(target.directory)],
                                                      input_digest=grant.input_digest),))
            self.assertEqual(list(target.directory.iterdir()), [target.source])
            return answer.value

        run(scope, "file_list", manifest_for(FIXTURE))
        run(scope, "file_find", ("alpha.txt", "nested/alpha.txt"), "alpha.txt")
        run(scope, "file_find", (), "alpha")
        run(scope, "file_checksum", ABC, "alpha.txt")
        run(scope, "file_duplicates", (("alpha.txt", "copy.bin"),))
        run(scope, "file_usage", files.Usage(11, None, ()))
        archive = run(scope, "file_pack", make_zip(FIXTURE))
        with zipfile.ZipFile(io.BytesIO(archive)) as check:
            self.assertIsNone(check.testzip())
            self.assertEqual([(i.filename, check.read(i)) for i in check.infolist()],
                             [(n + "/" if b is None else n, b or b"") for n, b in FIXTURE])
        unpacked = run(Scope((("archive.zip", archive),)), "file_unpack", FIXTURE)
        self.assertEqual(manifest_for(unpacked), manifest_for(FIXTURE))
        self.assertEqual(excluded.read_bytes(), b"synthetic excluded")
        self.assertEqual(before, {p: (p.stat().st_ino, p.read_bytes()) for p in scope.source.rglob("*") if p.is_file()})

    def test_limits_and_collision(self):
        items = tuple((f"a{i:02}", b"a" * 65536 if i < 4 else b"") for i in range(32))
        scope = Scope(items)
        self.assertEqual(scope.submit("file_usage").value.logical_bytes, 262144)
        raw = scope.submit("file_pack").value
        self.assertEqual(Scope((("archive.zip", raw),)).submit("file_unpack").value, items)
        with patch.object(files.hashlib, "sha256") as collision:
            collision.return_value.digest.return_value = b"x" * 32
            actual = files._duplicates({"a": b"a", "b": b"b", "c": b"a", "d": b"b", "e": b"c"})
        self.assertEqual(actual, (("a", "c"), ("b", "d")))
        self.assertEqual(collision.call_count, 5)


class Contract(unittest.TestCase):
    def test_catalog_and_answer_controls(self):
        from tools import catalog_migration as catalog

        rows = catalog.checked_text(catalog.CSV, (BASE / catalog.CSV).read_bytes())
        evidence = (BASE / catalog.PACKET / "contract-hashes.json").read_bytes()
        prior = json.loads(catalog.checked_text("contract-hashes.json", evidence))
        self.assertRaises(ValueError, catalog.checked_text, "contract-hashes.json", evidence + b"x")
        self.assertEqual(files.OPERATIONS, IDS)
        self.assertEqual(set(IDS.values()), {r["id"] for r in csv.DictReader(io.StringIO(rows))
                                             if r["family"] == "files" and "HIVE-021" <= r["id"] <= "HIVE-026"})
        for key in ("contracts", "typed_ids", "operations", "seed_ids", "revocation_references"):
            self.assertTrue((set(IDS) | set(IDS.values())).isdisjoint(
                entry["id"] if type(entry) is dict else entry for entry in prior[key]))
        expected = files.Result("HIVE-024", "file_checksum", ABC)
        answer = Scope().submit("file_checksum", "alpha.txt")
        self.assertEqual(answer, expected)
        for change in (dict(capability="HIVE-025"), dict(operation="file_pack"), dict(value="0" * 64)):
            with self.assertRaises(AssertionError):
                self.assertEqual(replace(answer, **change), expected)

    def test_incumbent_receipt_fallback(self):
        directory = Path.cwd() / ("stage-" + secrets.token_hex(8))
        directory.mkdir()
        request = dict(operation="stage_receipt", work_id="HX-W08", filename="receipt.json", purpose="preview")
        digest = sha(json.dumps(request, sort_keys=True, separators=(",", ":")).encode())
        grant = stage.Grant("HX-W08", "stage_receipt", directory / "receipt.json", digest, time.time_ns() + 10**10)
        submit = host.bind(directory=directory, grant=grant)
        self.assertEqual(submit(approval(Scope())[0]), "denied")
        self.assertEqual(submit(request), "created")
        self.assertEqual(submit(request), "exists_identical")
        valid, reason, receipt = stage.receipt_effect.validate_file(grant.destination, "HX-W08")
        self.assertTrue(valid and reason == "ok")
        self.assertEqual((receipt["status"], receipt["input_digest"]), ("NOT_RUN", digest))

    def test_approval_and_changed_scope(self):
        scope = Scope()
        request, grant = approval(scope)
        for updates in (dict(operation="stage_receipt"), dict(operation="file_pack"), dict(work_id="HX-X"),
                        dict(input_digest="0" * 64), dict(expires_ns=0), dict(expires_ns=True),
                        dict(vault_ref="vault:stage:1"), dict(destination=scope.source / "result"),
                        dict(destination=Path.cwd() / "result")):
            self.assertRaises(ValueError, scope.bind, replace(grant, **updates))
        self.assertRaises(ValueError, Scope().bind, grant)
        self.assertRaises(ValueError, scope.bind, dict(operation="file_list"))
        submit = scope.bind(grant)
        with patch.object(stage.time, "time_ns", return_value=grant.expires_ns):
            self.assertEqual(submit(request), "denied")
        self.assertNotEqual(submit(request), "denied")
        grant.revoke()
        self.assertEqual(submit(request), "denied")
        self.assertRaises(ValueError, scope.bind, grant)

    def test_decision_controls(self):
        scope = Scope()
        request, grant = approval(scope)
        submit = scope.bind(grant)
        real = host._gateway.decide
        for changes in (dict(kind="MODEL_ROUTE"), dict(outcome="DENY"), dict(outcome="UNKNOWN"),
                        dict(inputs_sha256="a" * 64), dict(policy_version=True), dict(policy_version=2)):
            with patch.object(host._gateway, "decide", side_effect=lambda c: replace(real(c), **changes)):
                self.assertEqual(submit(request), "denied")
        with patch.object(host._gateway, "decide", side_effect=[None, {"outcome": "ALLOW"}, RuntimeError()]):
            for _ in range(3):
                self.assertEqual(submit(request), "denied")
        with patch.object(host, "_gateway") as other:
            self.assertEqual(submit(request), "denied")
            other.decide.assert_not_called()

        def revoke(check):
            answer = real(check)
            grant.revoke()
            return answer

        with patch.object(host._gateway, "decide", side_effect=revoke), patch.object(files, "_evaluate") as evaluate:
            self.assertEqual(submit(request), "denied")
            evaluate.assert_not_called()

    def test_replaced_policy(self):
        scope = Scope()
        request, grant = approval(scope)
        submit = scope.bind(grant)
        policy = Path.cwd() / "policy.yaml"
        saved = policy.rename(Path.cwd() / "original-policy")
        try:
            create(policy, saved.read_bytes())
            self.assertFalse(policy.samefile(saved))
            self.assertEqual(submit(request), "denied")
            self.assertRaises(ValueError, scope.bind, grant)
        finally:
            policy.rename(Path.cwd() / "replacement-policy")
            saved.rename(policy)
        self.assertNotEqual(submit(request), "denied")

    def test_stop_and_revocation_before_release(self):
        scope = Scope()
        request, grant = approval(scope)
        submit = scope.bind(grant)
        evaluate = files._evaluate

        def revoke(*args):
            value = evaluate(*args)
            grant.revoke()
            return value

        with patch.object(files, "_evaluate", side_effect=revoke):
            self.assertEqual(submit(request), "denied")
        for name in ("STOP", "ledger-stop"):
            stop = Path.cwd() / name
            request, grant = approval(scope)
            submit = scope.bind(grant)
            with patch.object(files, "LEDGER_STOP", Path.cwd() / "ledger-stop"):
                create(stop, b"")
                try:
                    self.assertEqual(submit(request), "denied")
                    self.assertRaises(ValueError, scope.bind, grant)
                finally:
                    stop.unlink()
            self.assertNotEqual(submit(request), "denied")


def make_zip(items, mode=0o100600, compression=zipfile.ZIP_DEFLATED):
    """Independent fixture writer, also used to make structurally valid unsafe archives."""
    buffer = io.BytesIO()
    with warnings.catch_warnings(), zipfile.ZipFile(buffer, "w", compression, compresslevel=6) as archive:
        warnings.filterwarnings("ignore", message="Duplicate name")
        for name, raw in items:
            if raw is None:
                info = zipfile.ZipInfo(name + "/")
                info.create_system = 3
                info.external_attr = (0o40700 << 16) + 16
                archive.writestr(info, b"")
            else:
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                info.external_attr = mode << 16
                info.compress_type = compression
                archive.writestr(info, raw)
    return buffer.getvalue()


class Security(unittest.TestCase):
    def test_inert_requests_and_no_authority_injection(self):
        import socket
        scope = Scope()
        request, grant = approval(scope)
        submit = scope.bind(grant)
        canary = "synthetic-" + secrets.token_hex(12)
        calls = []

        class Foreign(str):
            def __eq__(self, other):
                calls.append("compared")
                return True

            def __call__(self):
                calls.append("called")

        bad = [dict(request, **{key: canary}) for key in
               ("url", "prompt", "credential", "grant", "allowed_roots", "vault_ref", "argument", "work_id",
                "capability", "destination", "manifest", "gateway", "input_digest", "source", "path")]
        bad += [dict(request, operation=op) for op in
                ("stage_receipt", "file_pack", "send", "shell", "move", "delete", "fetch", "publish", "a" * 10000)]
        bad += [None, [], True, submit, {}, dict(request, operation=Foreign("file_list")),
                dict(request, work_id=False), dict(request, argument={}), dict(request, argument=grant)]
        with patch.object(host._gateway, "decide") as decision, patch.object(socket, "socket") as network, \
                patch.object(subprocess, "Popen") as process:
            for item in bad:
                self.assertEqual(submit(item), "denied")
            decision.assert_not_called()
            network.assert_not_called()
            process.assert_not_called()
        self.assertEqual(calls, [])
        with patch.object(host._gateway, "decide", side_effect=RuntimeError(canary)):
            self.assertEqual(submit(request), "denied")
        self.assertEqual(list(scope.directory.iterdir()), [scope.source])

    def test_paths_and_limits(self):
        scope = Scope()
        for bad in ("../x", r"..\x", "/x", "c:x", r"c:\x", r"\\server\share", "x:stream", "x::$DATA",
                    "nul", "aux.txt", "com1", "lpt9.doc", "brain", "a/holdout", "x.", "x ", ".", ".env",
                    "a//b", "a/./b", "fiLE", "x~1", "x\0", "\u2603", "x" * 41, "a/b/c/d/e"):
            scope.manifest = manifest_for(FIXTURE)
            grant = approval(scope, "file_find", bad)[1]
            self.assertRaises(ValueError, scope.bind, grant, bad)
            scope.manifest = ((bad, ABC),)
            self.assertRaises(ValueError, scope.bind, approval(scope)[1])
        for items in ((("big", b"x" * 65537),), tuple((f"a{i}", b"x" * 65536) for i in range(5)),
                      tuple((f"x{i:02}", b"") for i in range(33))):
            self.assertRaises(ValueError, Scope(items).submit)
        scope = Scope((("archive.zip", b"x" * (files.ARCHIVE + 1)),))
        self.assertRaises(ValueError, scope.submit, "file_unpack")

    def test_physical_aliases_and_changed_types(self):
        for actual, expected in ((("Alias.txt", b"abc"), ("alias.txt", b"abc")),
                                 (("entry", None), ("entry", b"abc")),
                                 (("entry", b"abc"), ("entry", None))):
            scope = Scope((actual,))
            scope.manifest = manifest_for((expected,))
            self.assertRaises(ValueError, scope.submit)

    def test_hardlink_reparse_and_type(self):
        scope = Scope()
        request, grant = approval(scope)
        submit = scope.bind(grant)
        path = scope.source / "alpha.txt"
        real = Path.lstat
        for target, mode, attr in ((scope.directory, stat.S_IFDIR, stat.FILE_ATTRIBUTE_REPARSE_POINT),
                                   (scope.source / "nested", stat.S_IFLNK, 0), (path, stat.S_IFIFO, 0),
                                   (path, stat.S_IFREG, stat.FILE_ATTRIBUTE_REPARSE_POINT)):
            def special(p):
                if p == target:
                    return SimpleNamespace(st_mode=mode, st_file_attributes=attr, st_size=3, st_nlink=1)
                return real(p)

            with patch.object(Path, "lstat", special):
                self.assertEqual(submit(request), "denied")
        alias = Path.cwd() / "alias"
        alias.hardlink_to(path)
        self.assertEqual(path.lstat().st_nlink, 2)
        self.assertEqual(submit(request), "denied")
        self.assertRaises(ValueError, scope.bind, grant)
        self.assertEqual(alias.read_bytes(), b"abc")

    def test_drift_tampering_and_conflict(self):
        scope = Scope()
        request, grant = approval(scope)
        submit = scope.bind(grant)
        sentinel = scope.directory / "result"
        create(sentinel, b"protected")
        self.assertEqual(submit(request), "denied")
        self.assertRaises(ValueError, scope.bind, grant)
        self.assertEqual(sentinel.read_bytes(), b"protected")
        scope = Scope((("file", b"abd"),))
        scope.manifest = (("file", ABC),)
        self.assertEqual(scope.submit(), "denied")
        scope = Scope((("file", b"abc"),))
        request, grant = approval(scope, "file_usage")
        submit = scope.bind(grant)
        real = host._gateway.decide

        def replace_source(check):
            answer = real(check)
            scope.source.rename(Path.cwd() / "original")
            scope.source.mkdir()
            create(scope.source / "file", b"abc")
            return answer

        with patch.object(host._gateway, "decide", side_effect=replace_source) as gateway:
            self.assertEqual(submit(request), "denied")
            gateway.assert_called_once()
        submit = scope.bind(grant)
        read = files._read

        def inaccessible(path, identity):
            if path == scope.source / "file":
                raise PermissionError("synthetic")
            return read(path, identity)

        with patch.object(files, "_read", side_effect=inaccessible):
            self.assertEqual(submit(request), "denied")
        create(scope.source / "unapproved", b"extra")
        self.assertEqual(submit(request), "denied")

    def test_archive_names_duplicates_and_conflicts(self):
        for name in ("../out", r"..\out", "a//out", "x/../out", ".hidden", "out.", "out ", "out:ads", "/out",
                     "c:out", "aux.bin", "out~1", "implicit/out", "a\\out", "a/\u00e9", "out/"):
            self.reject(make_zip(((name, b"a"),)))
        for items in ((("a", b"a"), ("a", b"a")), (("a", b"a"), ("A", b"b")),
                      (("a", b"a"), ("a/b", b"b")), (("a", None), ("a", b"b"))):
            self.reject(make_zip(items))

    def reject(self, raw):
        scope = Scope((("archive.zip", raw),))
        self.assertEqual(scope.submit("file_unpack"), "denied")
        self.assertEqual(list(scope.directory.iterdir()), [scope.source])
        self.assertEqual((scope.source / "archive.zip").read_bytes(), raw)

    def test_archive_types_integrity_and_expansion(self):
        item = (("a", b"abc"),)
        raw = make_zip(item)
        self.assertEqual(Scope((("archive.zip", raw),)).submit("file_unpack").value, item)
        for mode in (0o120777, 0o040700, 0o010644):
            self.reject(make_zip(item, mode))
        self.reject(make_zip(item, compression=zipfile.ZIP_STORED))
        expanded = make_zip((("a", b"z" * 65537),))
        self.reject(expanded)
        center = expanded.index(b"PK\x01\x02")
        understated = bytearray(expanded)
        struct.pack_into("<I", understated, center + 24, 1)
        struct.pack_into("<I", understated, 22, 1)
        self.reject(bytes(understated))
        self.reject(make_zip(tuple((f"a{i}", b"z" * 65536) for i in range(5))))
        self.reject(raw[:30] + b"b" + raw[31:])  # mismatched local name
        self.reject(raw[:31] + b"\xff" + raw[32:])
        self.reject(raw + b"suffix")
        huge = make_zip(tuple((f"a{i:02}", b"a") for i in range(33)))
        forged = raw[:-10] + struct.pack("<I", 0xFFFFFFFF) + raw[-6:]
        with patch.object(files.zipfile, "ZipFile") as parser:
            for invalid in (b"", raw[:-1], huge, forged):
                self.reject(invalid)
            parser.assert_not_called()


GROUPS = {"test": Workflow, "contract": Contract, "security": Security}

if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or (LEDGER / "STOP").exists():
        raise SystemExit(1)
    group = sys.argv[1]
    if group not in GROUPS:
        raise SystemExit("expected test, contract or security")
    if len(sys.argv) == 2:
        launch(group)
    else:
        here = Path.cwd()
        assert sys.argv[2:] == ["--child"] and Path(sys.executable) == PYTHON
        assert here == here.resolve() == Path(os.environ["HIVE_STATE_DIR"]) and here.parent == PACKET
        assert re.fullmatch("files-[a-z0-9_]{8}", here.name) and not any(here.iterdir())
        sys.path.insert(0, str(BASE))
        from scaffold.runner import file_primitives as files, stage_receipt as stage

        create(here / "policy.yaml", b"policy_version: 1\n")
        host = files.FileHost(here)
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(GROUPS[group])
        assert suite.countTestCases()
        for case in suite:
            assert not (LEDGER / "STOP").exists()
            result = unittest.TestResult()
            case.run(result)
            if not result.wasSuccessful() or result.skipped or result.testsRun != 1:
                trace = (result.failures + result.errors + [(None, "")])[0][1]
                lines = re.findall(r"test_file_primitives.py.*, line ([0-9]+)", trace)
                print("FAIL", case._testMethodName, "at", lines[-1] if lines else "0")
                raise SystemExit(1)
            print("PASS", case._testMethodName)

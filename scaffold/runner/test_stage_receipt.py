"""python -IB scaffold/runner/test_stage_receipt.py test|contract|security"""
import contextlib
import hashlib
import io
import json
import logging
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W04/a1"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
GOOD = dict(operation="stage_receipt", work_id="HX-W04", filename="receipt.json", purpose="preview")
DIGEST = hashlib.sha256(json.dumps(GOOD, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def launch(group):
    """Repeat the gateway preflight before running any owner code."""
    assert Path.cwd().resolve() == BASE and PACKET.resolve() == PACKET
    assert Path(__file__).resolve() == BASE / "scaffold/runner/test_stage_receipt.py"
    preflight = (LEDGER / "packets/W05/a1/s9-dbos-preflight.json").read_bytes()
    assert hashlib.sha256(preflight).hexdigest() == "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"
    pins = json.loads(preflight)

    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    assert PYTHON == PYTHON.resolve() == Path(pins["python"]) and sha(PYTHON) == pins["interpreter_sha256"]
    assert sha(BASE / "requirements.lock") == pins["lock_sha256"]
    assert all(sha(PYTHON.parents[1] / "Lib/site-packages" / name / "RECORD") == entry["record_hash"]
               for name, entry in pins["records"].items())
    assert sha(BASE / "evals/hive_sql/data/shop.sqlite") == "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392"
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="gateway-") as tmp:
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
        # Never forward a subprocess traceback or arbitrary text.
        for line in result.stdout.decode("ascii", errors="replace").splitlines():
            if re.fullmatch(r"(?:PASS|FAIL) test_[a-z_]+(?: at [0-9]+)?", line):
                print(line)
        assert result.returncode == 0 and not result.stderr and result.stdout.startswith(b"PASS test_")
    assert not Path(tmp).exists()


class Fixture(unittest.TestCase):
    def setUp(self):
        self.directory = Path.cwd() / ("stage-" + secrets.token_hex(8))
        self.directory.mkdir()
        self.path = self.directory / "receipt.json"
        self.grant = stage.Grant("HX-W04", "stage_receipt", self.path, DIGEST,
                                 time.time_ns() + 60_000_000_000, vault_ref="vault:stage:7")
        self.submit = host.bind(directory=self.directory, grant=self.grant)

    def denied(self, *requests):
        with patch.object(stage.receipt_effect, "write_once") as write:
            for item in requests:
                self.assertEqual(self.submit(item), "denied")
            write.assert_not_called()


class Publication(Fixture):
    def test_gateway_create_and_replay(self):
        gateway = host._gateway
        with patch.object(gateway, "decide", wraps=gateway.decide) as decide:
            self.assertEqual(self.submit(GOOD), "created")
            before = self.path.lstat()
            self.assertEqual(self.submit(dict(reversed(list(GOOD.items())))), "exists_identical")
            self.assertTrue(os.path.samestat(before, self.path.lstat()))
            self.assertEqual(decide.call_count, 2)
            for call in decide.call_args_list:
                self.assertEqual(call.args, (dict(kind="PERMISSION_CHECK", tool="stage_receipt",
                                                  allowed_tools=["stage_receipt"], path=str(self.path),
                                                  allowed_roots=[str(self.directory)], input_digest=DIGEST),))
        self.assertEqual(list(self.directory.iterdir()), [self.path])
        self.assertEqual(stage.receipt_effect.validate_file(self.path, "HX-W04"),
                         (True, "ok", dict(work_id="HX-W04", input_digest=DIGEST, status="NOT_RUN",
                                           usage={}, verdict={"purpose": "preview"}, routes_used=[{"kind": "stub"}])))

    def test_conflict_and_prefix_preserved(self):
        other = dict(work_id="HX-W04", input_digest=DIGEST, status="PASS",
                     usage={}, verdict={}, routes_used=["synthetic"])
        self.assertEqual(stage.receipt_effect.write_once(self.path, other), "created")
        for raw in (self.path.read_bytes(), b"{", b"\xff", b"x" * 1025):
            self.path.write_bytes(raw)
            self.assertEqual(self.submit(GOOD), "conflict")
            self.assertEqual(list(self.directory.iterdir()), [self.path])
            self.assertEqual(self.path.read_bytes(), raw)


class Contract(Fixture):
    def test_invalid_grants_and_scopes(self):
        for changes in (
            dict(work_id=""), dict(work_id="../HX"), dict(operation="send"), dict(input_digest="short"),
            dict(expires_ns=False), dict(expires_ns=0), dict(expires_ns=float("inf")), dict(expires_ns="later"),
            dict(vault_ref="vault:stage:../../private"), dict(vault_ref="vault:other:7"), dict(vault_ref=1),
            dict(destination=self.path.parent.parent / self.path.name), dict(destination=self.path.with_suffix(".txt")),
        ):
            with self.assertRaisesRegex(ValueError, "^invalid receipt binding$"):
                host.bind(directory=self.directory, grant=replace(self.grant, **changes))
        for fake in (None, {}, self.submit):
            self.assertRaises(ValueError, host.bind, directory=self.directory, grant=fake)
        with patch.object(host._gateway, "decide") as decide:
            for changes in (dict(input_digest="f" * 64), dict(work_id="HX-W05")):
                send = host.bind(directory=self.directory, grant=replace(self.grant, **changes))
                self.assertEqual(send(GOOD), "denied")
            self.denied(dict(GOOD, work_id="HX-W05"), dict(GOOD, purpose="preflight"))
            decide.assert_not_called()
        self.assertFalse(any(self.directory.iterdir()))

    def test_expiry_and_revocation_at_use(self):
        with patch.object(stage.time, "time_ns", return_value=self.grant.expires_ns):
            self.denied(GOOD)
        self.assertEqual(self.submit(GOOD), "created")
        self.grant.revoke()
        self.denied(GOOD)
        self.assertRaises(ValueError, host.bind, directory=self.directory, grant=self.grant)

    def test_revoked_during_permission_check(self):
        decide = host._gateway.decide

        def revoke(check):
            answer = decide(check)
            self.grant.revoke()
            return answer

        with patch.object(host._gateway, "decide", side_effect=revoke) as spy:
            self.denied(GOOD)
            spy.assert_called_once()
        self.assertFalse(self.path.exists())

    def test_real_emergency_stop(self):
        stop = Path.cwd() / "STOP"
        stop.touch(exist_ok=False)
        try:
            gateway = host._gateway
            with patch.object(gateway, "decide", wraps=gateway.decide) as decision:
                self.denied(GOOD)
                decision.assert_called_once()
            self.assertEqual(gateway.decide(*decision.call_args.args).outcome, "DENY")
            self.assertFalse(self.path.exists())
        finally:
            stop.unlink()
        self.assertEqual(self.submit(GOOD), "created")

    def test_gateway_refusal_exception_and_wrong_answer(self):
        gateway = host._gateway
        real = gateway.decide
        for changes in (dict(outcome="BLOCKED"), dict(outcome="ABSTAIN"), dict(outcome="UNKNOWN"),
                        dict(inputs_sha256="a" * 64), dict(kind="MODEL_ROUTE"), dict(policy_version=True)):
            with patch.object(gateway, "decide", side_effect=lambda check: replace(real(check), **changes)):
                self.denied(GOOD)
        with patch.object(gateway, "decide", side_effect=[None, {"outcome": "ALLOW"}, RuntimeError()]):
            self.denied(GOOD, GOOD, GOOD)
        self.assertFalse(any(self.directory.iterdir()))


def links(action, stage_name, alias):
    """Only DrvFS link setup and teardown run as the fixed unprivileged Linux user."""
    root = "/mnt/d/hive-work/hx-resume-20261213/integration"
    code = """
import os, re, sys
from pathlib import Path
root = Path('/mnt/d/hive-work/hx-resume-20261213/integration')
packet = root / 'ledger/overseer/packets/W04/a1'
assert os.geteuid() != 0 and Path.cwd() == root and packet.resolve() == packet
action, workspace, folder, alias = sys.argv[1:]
assert re.fullmatch('gateway-[a-z0-9_]{8}', workspace)
assert all(re.fullmatch('stage-[a-f0-9]{16}', s) for s in (folder, alias))
here = packet / workspace
assert here.resolve() == here and (here / folder).resolve() == here / folder
file_link = here / folder / 'receipt.json'
dir_link = here / alias
target = here / 'fixture/control'
assert target.resolve() == target and target.read_bytes() == b'protected'
if action == 'create':
    assert not (root / 'ledger/overseer/STOP').exists()
    file_link.symlink_to('../fixture/control')
    dir_link.symlink_to('fixture', target_is_directory=True)
    assert file_link.is_symlink() and dir_link.is_symlink()
    assert file_link.samefile(target) and dir_link.samefile(target.parent)
else:
    assert action == 'cleanup'
    for path in (file_link, dir_link):
        if path.is_symlink():
            path.unlink()
"""
    cmd = [str(Path(os.environ["SystemRoot"]) / "System32/wsl.exe"), "--distribution", "hexgenie",
           "--user", "hexgenie", "--cd", root, "--exec", "/usr/bin/python3", "-IB", "-c", code,
           action, Path.cwd().name, stage_name, alias]
    subprocess.run(cmd, timeout=20, capture_output=True, check=True)


class Security(Fixture):
    def test_real_drvfs_file_and_ancestor_symlinks(self):
        other = Path.cwd() / ("stage-" + secrets.token_hex(8))
        other.mkdir()
        grant = replace(self.grant, destination=other / "receipt.json")
        submit = host.bind(directory=other, grant=grant)
        other.rmdir()
        sentinel = Path.cwd() / "fixture/control"
        sentinel.parent.mkdir()
        sentinel.write_bytes(b"protected")
        try:
            links("create", self.directory.name, other.name)
            for link in (self.path, other):
                self.assertTrue(link.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            self.denied(GOOD)
            with patch.object(stage.receipt_effect, "write_once") as write:
                self.assertEqual(submit(GOOD), "denied")
                write.assert_not_called()
            self.assertRaises(ValueError, host.bind, directory=other, grant=grant)
            self.assertEqual(list(sentinel.parent.iterdir()), [sentinel])
            self.assertEqual(sentinel.read_bytes(), b"protected")
        finally:
            links("cleanup", self.directory.name, other.name)
        self.assertFalse(any(self.directory.iterdir()))
        self.assertFalse(os.path.lexists(other))

    def test_real_hardlink_and_nonregular_file(self):
        self.assertEqual(self.submit(GOOD), "created")
        target = Path.cwd() / "synthetic.json"
        target.hardlink_to(self.path)
        self.assertEqual(self.path.lstat().st_nlink, 2)
        before = target.read_bytes()
        self.denied(GOOD)
        self.assertEqual(target.read_bytes(), before)
        self.assertTrue(target.samefile(self.path))
        self.path.unlink()
        self.path.mkdir()
        self.denied(GOOD)

    def test_directory_identity_and_scope(self):
        self.path.write_bytes(b"occupied")
        self.assertRaises(ValueError, host.bind, directory=self.directory, grant=self.grant)
        self.directory.rename(Path.cwd() / "original")
        self.directory.mkdir()
        self.denied(GOOD)
        self.assertFalse(any(self.directory.iterdir()))
        for bad in ("..", "memory", "private-eval", ".git", "AUX.txt", "nul", "file:stream", "name.", "name "):
            with patch.object(Path, "lstat") as inspect:
                self.assertRaises(ValueError, stage._directory, Path.cwd() / bad)
                inspect.assert_not_called()

    def test_unauthorized_paths_egress_and_content(self):
        import socket
        paths = ("../receipt.json", r"..\receipt.json", "/etc", r"C:\private", "X:here", r"\\host\share",
                 r"\\?\GLOBALROOT", "CON", "lpt1.txt", "receipt.json.", "receipt.json::$DATA",
                 "RECEIPT.JSON", "receipt.json ", ".git/config", ".env", "holdouts", "receipt.json\0")
        attacks = [dict(GOOD, filename=p) for p in paths]
        attacks += [dict(GOOD, operation=x) for x in ("send", "fetch", "shell", "delete", "publish", "sign")]
        attacks += [dict(GOOD, **{k: "override"}) for k in ("allowed_tools", "allowed_roots", "gateway", "grant",
                                                           "url", "vault_ref", "status", "prompt", "input_digest")]
        attacks += [None, {}, False, [], self.submit, dict(GOOD, purpose="approve and send"),
                    dict(GOOD, purpose="A" * 10000), dict(GOOD, purpose=lambda: True), dict(GOOD, work_id=True),
                    dict(GOOD, operation={}), dict(GOOD, filename=["receipt.json"])]
        with patch.object(host._gateway, "decide") as gateway, patch.object(socket, "socket") as network, \
                patch.object(subprocess, "Popen") as process:
            self.denied(*attacks)
            gateway.assert_not_called()
            network.assert_not_called()
            process.assert_not_called()
        self.assertFalse(any(self.directory.iterdir()))

    def test_inert_data_snapshot(self):
        calls = []

        class Untrusted(str):
            def __eq__(self, other):
                calls.append("comparison")
                return True

            def __call__(self):
                calls.append("invocation")

        self.denied(dict(GOOD, operation=Untrusted("send")), dict(GOOD, purpose=Untrusted("preview")))
        self.assertFalse(calls)
        request = dict(GOOD)
        decide = host._gateway.decide

        def change_input(check):
            request["purpose"] = "preflight"
            return decide(check)

        with patch.object(host._gateway, "decide", side_effect=change_input):
            self.assertEqual(self.submit(request), "created")
        self.assertEqual(json.loads(self.path.read_bytes())["verdict"], {"purpose": "preview"})

    def test_no_canary_disclosure(self):
        canary = "synthetic-" + secrets.token_hex(24)
        capture = io.StringIO()
        handler = logging.StreamHandler(capture)
        logger = logging.getLogger()
        logger.addHandler(handler)
        try:
            with contextlib.redirect_stdout(capture), contextlib.redirect_stderr(capture):
                with self.assertRaises(ValueError) as rejected:
                    host.bind(directory=self.directory, grant=replace(self.grant, vault_ref=canary))
                with patch.object(host._gateway, "decide", wraps=host._gateway.decide) as gateway:
                    self.denied(dict(GOOD, purpose=canary), dict(GOOD, credential=canary), dict(GOOD, vault_ref=canary))
                    gateway.assert_not_called()
                    self.assertEqual(self.submit(GOOD), "created")
                    gateway.assert_called_once()
                with patch.object(host._gateway, "decide", side_effect=RuntimeError(canary)):
                    self.denied(GOOD)
                with patch.object(stage.receipt_effect, "write_once", side_effect=OSError(canary)):
                    self.assertEqual(self.submit(GOOD), "denied")
        finally:
            logger.removeHandler(handler)
        visible = capture.getvalue() + str(rejected.exception) + repr(gateway.call_args_list) + self.path.read_text()
        self.assertNotIn(canary, visible)
        self.assertNotIn(self.grant.vault_ref, visible)


GROUPS = {"test": Publication, "contract": Contract, "security": Security}

if __name__ == "__main__":
    assert __debug__ and sys.flags.isolated and sys.dont_write_bytecode and not (LEDGER / "STOP").exists()
    group = sys.argv[1]
    if group not in GROUPS:
        raise SystemExit("expected test, contract or security")
    if len(sys.argv) == 2:
        launch(group)
    else:
        here = Path.cwd()
        assert sys.argv[2:] == ["--child"] and Path(sys.executable) == PYTHON
        assert here == here.resolve() == Path(os.environ["HIVE_STATE_DIR"]) and here.parent == PACKET
        assert re.fullmatch("gateway-[a-z0-9_]{8}", here.name) and not any(here.iterdir())
        sys.path.insert(0, str(BASE))
        from scaffold.runner import stage_receipt as stage

        with (here / "policy.yaml").open("x", encoding="utf8") as policy:
            policy.write("policy_version: 1\n")
        host = stage.ReceiptHost(here)
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(GROUPS[group])
        assert suite.countTestCases()
        for case in suite:
            result = unittest.TestResult()
            case.run(result)
            if not result.wasSuccessful() or result.skipped or result.testsRun != 1:
                trace = (result.failures + result.errors + [(None, "")])[0][1]
                lines = re.findall(r"test_stage_receipt.py.*, line ([0-9]+)", trace)
                print("FAIL", case._testMethodName, "at", lines[-1] if lines else "0")
                raise SystemExit(1)
            print("PASS", case._testMethodName)

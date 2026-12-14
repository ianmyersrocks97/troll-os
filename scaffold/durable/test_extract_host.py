"""Synthetic only. Run with /usr/bin/python3 -IB inside the dedicated distro."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import threading
import types
import unittest
from unittest.mock import Mock, patch

path = Path(__file__).resolve().with_name("extract_host.py")
host = types.ModuleType("extract_host")
host.__file__ = str(path)
exec(compile(path.read_bytes(), str(path), "exec"), vars(host))

KEY = secrets.token_bytes(32)
JOB = dict(work_id="host-only", route="HIVE-429", version="1",
           document="note 🌿\nname: Léa\ncity: 広島\ncode: ５１\n")


def fact(quote, start):
    span = dict(value=quote, quote=quote, start=start, end=start + len(quote))
    return dict(status="value", spans=[span])


TARGET = dict(name=fact("Léa", 13), city=fact("広島", 23), code=fact("５１", 32))


def run(job=JOB, target=TARGET, **kwargs):
    return host.run(job, target, binding_key=KEY, **kwargs)


class Tracked(unittest.TestCase):
    def setUp(self):
        host._platform()
        self.fds = set(os.listdir("/proc/self/fd"))
        self.children = []
        self.directories = []
        spawn = subprocess.Popen

        def launch(args, **options):
            directory = Path(options["cwd"])
            self.directories.append(directory)
            self.assertEqual(directory.parent, host._PACKET)
            self.assertEqual(len((directory / "target.sentinel").read_bytes()), 32)
            self.assertEqual((directory / "write.sentinel").read_bytes(), b"unchanged")
            child = spawn(args, **options)
            self.children.append(child)
            return child

        self.enterContext(patch.object(subprocess, "Popen", side_effect=launch))

    def tearDown(self):
        for child in self.children:
            self.assertIsNotNone(child.returncode)
            self.assertTrue(child.stdin.closed and child.stdout.closed)
            with self.assertRaises(ChildProcessError):
                os.waitpid(child.pid, os.WNOHANG)
        self.assertTrue(all(not d.exists() for d in self.directories))
        self.assertEqual(set(os.listdir("/proc/self/fd")), self.fds)

    def intercept(self, transform):
        # Faults touch the parent test's pipe reads only. Never change producer code.
        read = os.read

        def receive(fd, count):
            data = read(fd, count)
            if self.children and not self.children[-1].stdout.closed:
                if fd == self.children[-1].stdout.fileno():
                    return transform(data)
            return data

        return patch.object(os, "read", side_effect=receive)


class Scoring(Tracked):
    def test_unicode_and_replay_calls_without_second_child(self):
        with patch.object(host._verifier, "verify", wraps=host._verifier.verify) as verify:
            result = run()
            self.assertTrue(result.passed)
            self.assertEqual(json.loads(result.completion), TARGET)
            self.assertTrue(host.replay(result, JOB, TARGET, binding_key=KEY))
            self.assertEqual(verify.call_count, 2)
            self.assertTrue(verify.call_args_list[0] == verify.call_args_list[1])
        self.assertEqual(len(self.children), 1)

    def test_wrong_valid_quote_reaches_real_scorer(self):
        job = dict(JOB, document="code: 37\nrevision\ncode: 93\n")
        target = dict(name=None, city=None, code=fact("93", 24))
        wrong = run(job, target)
        self.assertEqual(json.loads(wrong.completion)["code"], fact("37", 6))
        _, check = host._verifier._load()
        self.assertEqual(check(job["document"], target, wrong.completion),
                         (False, "fact/span mismatch"))
        self.assertFalse(wrong.passed)
        self.assertIsNotNone(wrong.binding)
        self.assertFalse(host.replay(wrong, job, target, binding_key=KEY))

    def test_malformed_json_is_bound_negative(self):
        with self.intercept(lambda data: b"{" if data and data != host._READY else data):
            result = run()
        self.assertEqual(result.completion, "{")
        self.assertFalse(result.passed)
        self.assertIsNotNone(result.binding)


class Contract(Tracked):
    def test_binding_rejects_changes_even_when_rescore_passes(self):
        result = run()
        equivalent = dict(TARGET, code=fact("５１", 32))
        equivalent["code"]["spans"][0]["value"] = "51"
        for old, job, target, key in (
                (result._replace(completion=result.completion + " "), JOB, TARGET, KEY),
                (result, dict(JOB, work_id="different"), TARGET, KEY),
                (result, dict(JOB, document=JOB["document"] + " "), TARGET, KEY),
                (result, JOB, equivalent, KEY),
                (result, JOB, TARGET, secrets.token_bytes(32))):
            fresh = host._verifier.verify(job, {"completion": old.completion}, target, binding_key=key)
            self.assertTrue(fresh["passed"])
            self.assertFalse(host.replay(old, job, target, binding_key=key))
        for changes in (dict(binding=None), dict(binding="0" * 64), dict(passed=1),
                        dict(passed=False), dict(completion="{}")):
            self.assertFalse(host.replay(result._replace(**changes), JOB, TARGET, binding_key=KEY))
        self.assertFalse(host.replay(result, JOB, {}, binding_key=KEY))
        self.assertEqual(len(self.children), 1)

    def test_reject_invalid_input_before_startup(self):
        for fields in (dict(document=" "), dict(document="x"*50_001), dict(document="\ud800"),
                       dict(route="other"), dict(version=1), dict(command="foreign")):
            with self.assertRaises(host.BoundaryError):
                run(dict(JOB, **fields))
        with self.assertRaises(host.BoundaryError):
            host.run(JOB, TARGET, binding_key=b"")
        subprocess.Popen.assert_not_called()

    def test_maximum_document_and_large_output(self):
        full = dict(JOB, document="🌿"*50_000)
        self.assertTrue(run(full, dict.fromkeys(TARGET)).passed)
        with self.assertRaises(host.BoundaryError):
            run(dict(JOB, document="name: " + "x"*49_990))
        self.assertNotEqual(self.children[-1].returncode, 0)

    def test_transport_failure_never_reaches_scorer(self):
        with patch.object(host._verifier, "verify") as verify:
            for payload in (b"", b" ", b"\xff", b"x"*50_001, b"x"*(host._MAX_BYTES+1)):
                with self.intercept(lambda data: payload if data and data != host._READY else data):
                    with self.assertRaises(host.BoundaryError):
                        run()
            verify.assert_not_called()


class Security(Tracked):
    def test_real_denials_before_document_only_no_inherited_env_or_handles(self):
        def pins():
            return [hashlib.sha256(p.read_bytes()).digest()
                    for p in (Path(host._verifier.__file__), host._verifier._SCORER)]

        before = pins()
        ready = []
        sent = bytearray()
        write = os.write

        def capture(data):
            if data == host._READY:
                ready.append(True)
            return data

        def send(fd, data):
            self.assertEqual(ready, [True])
            sent.extend(data)
            return write(fd, data)

        # Deliberately inheritable host-only pipe. Nothing in it is logged.
        reader, writer = os.pipe()
        try:
            os.set_inheritable(reader, True)
            write(writer, secrets.token_bytes(16))
            os.putenv("W03_HOST_ONLY", secrets.token_hex(16))
            with self.intercept(capture), patch.object(os, "write", side_effect=send):
                self.assertTrue(run().passed)
        finally:
            os.unsetenv("W03_HOST_ONLY")
            os.close(reader)
            os.close(writer)
        self.assertEqual(ready, [True])
        self.assertTrue(sent == JOB["document"].encode())
        self.assertEqual(before, pins())

    def test_indirect_packet_refused_before_scratch_creation(self):
        indirect = host._PACKET / ".." / "a1"
        with patch.object(host, "_PACKET", indirect), patch.object(host.tempfile, "TemporaryDirectory") as create:
            with self.assertRaises(host.BoundaryError):
                run()
            create.assert_not_called()
        subprocess.Popen.assert_not_called()

    def test_stop_checked_before_launch(self):
        exists = Path.exists

        def requested(path, **kwargs):
            return path == host._OVERSEER / "STOP" or exists(path, **kwargs)

        with patch.object(Path, "exists", requested), self.assertRaisesRegex(host.BoundaryError, "cancelled"):
            run()
        subprocess.Popen.assert_not_called()

    def test_failed_start_and_bad_environment_send_nothing(self):
        def failed_launch(args, **options):
            self.directories.append(Path(options["cwd"]))
            raise OSError

        with patch.object(os, "write") as send, patch.object(host._verifier, "verify") as verify:
            with patch.object(subprocess, "Popen", side_effect=failed_launch), self.assertRaises(host.BoundaryError):
                run()
            with patch.object(host, "_ENV", dict(host._ENV, unexpected="test")):
                with self.assertRaises(host.BoundaryError):
                    run()
            self.assertNotEqual(self.children[-1].returncode, 0)
            with self.intercept(lambda data: b"bad"), self.assertRaises(host.BoundaryError):
                run()
            send.assert_not_called()
            verify.assert_not_called()

    def test_reject_missing_landlock_or_restriction_errors(self):
        # No host policy change. Simulate only failures, closing our own test fd.
        for replies, prctl in (([-1], 0), ([6], 0), ([7, -1], 0),
                               ([7, None], -1), ([7, None, -1], 0)):
            api = Mock()
            if None in replies:
                fd = os.dup(1)
                replies[1] = fd
            api.syscall.side_effect = replies
            api.prctl.return_value = prctl
            with patch.object(host.ctypes, "CDLL", return_value=api):
                with self.assertRaises(host.BoundaryError):
                    host._restrict()

    def test_timeout_and_cancellation_after_real_handshake(self):
        for reason in ("timeout", "cancelled"):
            event = threading.Event()

            def stop(data):
                if data == host._READY:
                    os.kill(self.children[-1].pid, signal.SIGSTOP)
                    if reason == "cancelled":
                        event.set()
                return data

            with self.intercept(stop), patch.object(host, "_TIMEOUT", 1.0):
                with self.assertRaisesRegex(host.BoundaryError, reason):
                    run(cancel=event)
            self.assertEqual(self.children[-1].returncode, -signal.SIGKILL)


if __name__ == "__main__":
    mode, = sys.argv[1:]
    case = {"test": Scoring, "contract": Contract, "security": Security}[mode]
    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2)
    unittest.main(argv=[sys.argv[0], case.__name__], testRunner=runner)

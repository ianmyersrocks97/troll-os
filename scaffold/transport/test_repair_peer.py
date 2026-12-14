"""Bounded Linux controls. No engine, filesystem socket or payload execution."""
import os
import re
import secrets
import socket
import subprocess
import sys
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exec_core import ExecCore, Failed, Limits, Rejected
from repair_peer import repair_peer
from test_exec_core import CID, IMAGE, SyntheticEngine


def address():
    return b"\0hive-repair-" + secrets.token_hex(16).encode()


def serve(mode, name):
    assert re.fullmatch("hive-repair-[0-9a-f]{32}", name) and mode in {"exchange", "probe", "idle"}
    with socket.socket(fileno=0) as control:
        control.settimeout(5)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.settimeout(5)
            listener.bind(b"\0" + name.encode())
            listener.listen(0)
            control.sendall(b"R")
            if mode == "exchange":
                fake = SyntheticEngine(stdout=b"ok\0", stderr=b"err", code=7)
                for _ in range(4):
                    stream, _ = listener.accept()
                    stream.settimeout(2)
                    fake.serve(stream)
                assert not fake.errors and fake.stdin == b"sample" and fake.eof_seen
            elif mode == "probe":
                stream, _ = listener.accept()
                with stream:
                    stream.settimeout(2)
                    assert stream.recv(1) == b"", "received payload"
            else:
                assert mode == "idle" and control.recv(1) == b""
                return
        control.sendall(b"C")  # listener released, process still live
        assert control.recv(1) == b""


@contextmanager
def peer(name, mode="idle"):
    host, remote = socket.socketpair()
    with host, remote:
        host.settimeout(5)
        child = subprocess.Popen([sys.executable, "-IB", __file__, mode, name[1:].decode()],
                                 stdin=remote)
        remote.close()
        try:
            assert host.recv(1) == b"R"
            yield child, host
        finally:
            host.close()
            try:
                code = child.wait(3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(2)
                raise
            assert code == 0


class Exchange(unittest.TestCase):
    def test_four_authenticated_streams(self):
        name = address()
        with peer(name, "exchange") as (child, control), repair_peer(child, name) as connect:
            result = ExecCore(connect, CID, IMAGE, Limits(wall_seconds=3)).run(
                ["fixed-synthetic"], stdin=b"sample")
            self.assertEqual((result.stdout, result.stderr, result.exit_code), (b"ok\0", b"err", 7))
            self.assertEqual(control.recv(1), b"C")


class Contract(unittest.TestCase):
    def test_deadlines_and_saturated_listener(self):
        name = address()
        with peer(name) as (child, _), repair_peer(child, name) as connect:
            for value in (None, True, "1", float("nan"), float("inf"), 10**1000):
                self.assertRaisesRegex(Rejected, "^peer_deadline$", connect, value)
            self.assertRaisesRegex(Rejected, "^timeout$", connect, time.monotonic())
            with connect(time.monotonic() + 1):
                start = time.monotonic()
                self.assertRaisesRegex(Rejected, "^peer_connect$", connect, start + 1)
                self.assertLess(time.monotonic() - start, 1)

    def test_missing_listener_and_closed_scope(self):
        with peer(address()) as (child, _):
            with repair_peer(child, address()) as connect:
                self.assertRaisesRegex(Rejected, "^peer_connect$", connect, time.monotonic() + 1)
            self.assertRaisesRegex(Rejected, "^peer_closed$", connect, time.monotonic() + 1)
            self.assertIsNone(child.poll())

    def test_invalid_binding(self):
        with peer(address()) as (child, _):
            for handle, name in [(child.pid, address()), (child, ("localhost", 1)),
                                 (child, b"/tmp/x"), (child, b"\0"), (child, address() + b"\0")]:
                with self.assertRaises(Rejected), repair_peer(handle, name):
                    self.fail("invalid binding accepted")


class Security(unittest.TestCase):
    def test_rebound_same_name_and_user_before_second_request(self):
        name = address()
        with peer(name, "probe") as (child, ctrl), repair_peer(child, name) as connect:
            connect(time.monotonic() + 1).close()
            self.assertEqual(ctrl.recv(1), b"C")
            with peer(name, "probe") as (other, witness):
                self.assertNotEqual(child.pid, other.pid)
                with self.assertRaisesRegex(Failed, "^peer_mismatch$"):
                    ExecCore(connect, CID, IMAGE, Limits(wall_seconds=2)).run(["synthetic"])
                self.assertEqual(witness.recv(1), b"C")  # observed EOF before even a header

    def test_uid_gid_mismatch_and_root(self):
        for getter in ("getresuid", "getresgid"):
            name = address()
            with peer(name, "probe") as (child, ctrl):
                with patch.object(os, getter, return_value=(0,) * 3):
                    with self.assertRaisesRegex(Rejected, "^peer_privilege$"), repair_peer(child, name):
                        self.fail("privileged host accepted")
                wrong = getattr(os, getter)()[0] + 1
                with patch.object(os, getter, return_value=(wrong,) * 3), repair_peer(child, name) as connect:
                    self.assertRaisesRegex(Rejected, "^peer_mismatch$", connect, time.monotonic() + 1)
                self.assertEqual(ctrl.recv(1), b"C")

    def test_exit_during_authentication_closes_stream_and_pidfd(self):
        name = address()
        streams = []

        class ExitAfterCredentials(socket.socket):
            def getsockopt(self, *args):
                value = super().getsockopt(*args)
                streams.append(self)
                ctrl.close()
                child.wait(2)
                return value

        with peer(name) as (child, ctrl):
            fd = os.pidfd_open(child.pid)
            with patch.object(os, "pidfd_open", return_value=fd), repair_peer(child, name) as connect:
                with patch.object(socket, "socket", ExitAfterCredentials):
                    self.assertRaisesRegex(Rejected, "^peer_dead$", connect, time.monotonic() + 3)
                self.assertEqual(streams[0].fileno(), -1)
            self.assertRaises(OSError, os.fstat, fd)

    def test_dead_child_and_stale_handle(self):
        name = address()
        with peer(name) as (child, ctrl), repair_peer(child, name) as connect:
            ctrl.close()
            self.assertEqual(child.wait(2), 0)
            with peer(name):
                self.assertRaisesRegex(Rejected, "^peer_dead$", connect, time.monotonic() + 1)
                with self.assertRaisesRegex(Rejected, "^peer_dead$"), repair_peer(child, name):
                    self.fail("stale child accepted")


if __name__ == "__main__":
    if sys.platform != "linux" or not os.geteuid() or not os.getegid() or not __debug__:
        sys.exit("requires unprivileged Linux with assertions enabled")
    if len(sys.argv) == 3:
        serve(*sys.argv[1:])
    else:
        group = {"test": Exchange, "contract": Contract, "security": Security}[sys.argv[1]]
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(group)
        sys.exit(not unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite).wasSuccessful())

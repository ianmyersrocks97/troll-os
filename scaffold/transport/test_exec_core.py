"""Deterministic protocol controls, not an engine or Inspect acceptance test.

socketpair uses private connected sockets, never a listening engine endpoint.
Synthetic fixed behaviors do not execute submitted argv. Files stay in evidence.
"""
import json
from pathlib import Path
import socket
import struct
import tempfile
import threading
import time
import unittest

from exec_core import ExecCore, Failed, Limits, Rejected

CID, EID = "a" * 64, "b" * 64
IMAGE = "docker.io/library/python@sha256:" + "c" * 64
EVIDENCE = Path(__file__).resolve().parents[2] / "evidence" / "rec-01"


def frame(stream, data):
    return struct.pack(">BBBBI", stream, 0, 0, 0, len(data)) + data


def profile():
    return {"Id": CID, "Config": {"Image": IMAGE, "User": "65534:65534", "Tty": False},
            "State": {"Running": True}, "Mounts": [],
            "HostConfig": {"ReadonlyRootfs": True, "NetworkMode": "none", "Privileged": False,
                           "CapDrop": ["ALL"], "SecurityOpt": ["no-new-privileges"],
                           "PidsLimit": 64, "Memory": 268435456, "NanoCpus": 1000000000,
                           "Tmpfs": {"/workspace": "size=16m,mode=1777", "/tmp": "size=16m,mode=1777"}}}


class SyntheticEngine:
    def __init__(self, mode="normal", *, stdout=b"", stderr=b"", code=0):
        self.mode, self.stdout, self.stderr, self.code = mode, stdout, stderr, code
        self.profile = profile()
        self.requests, self.threads, self.sockets, self.errors = [], [], [], []
        self.child_alive = threading.Event()
        self.deleted = threading.Event()
        self.started = threading.Event()
        self.eof_seen = None
        self.stdin = b""
        self.file = None

    def connect(self, deadline):
        if time.monotonic() >= deadline:
            raise TimeoutError()
        client, peer = socket.socketpair()
        client.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        peer.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        peer.settimeout(2)
        self.sockets.append(peer)
        worker = threading.Thread(target=self.serve, args=(peer,), daemon=True)
        self.threads.append(worker)
        worker.start()
        return client

    def response(self, sock, status, body=None):
        raw = b"" if body is None else json.dumps(body).encode()
        sock.sendall(f"HTTP/1.1 {status} Control\r\nContent-Length: {len(raw)}\r\n\r\n".encode() + raw)

    def serve(self, sock):
        try:
            raw = b""
            while b"\r\n\r\n" not in raw:
                data = sock.recv(4096)
                if not data:
                    return
                raw += data
            head, body = raw.split(b"\r\n\r\n", 1)
            lines = head.split(b"\r\n")
            method, path, _ = lines[0].decode().split()
            headers = dict(line.split(b": ", 1) for line in lines[1:])
            length = int(headers[b"Content-Length"])
            while len(body) < length:
                body += sock.recv(length - len(body))
            self.requests.append((method, path))
            if path == f"/v1.40/containers/{CID}/json":
                if self.mode == "header_limit":
                    sock.sendall(b"HTTP/1.1 200 Control\r\nX-Large: " + b"x" * 20000 + b"\r\n\r\n")
                elif self.mode == "json_limit":
                    sock.sendall(b"HTTP/1.1 200 Control\r\nContent-Length: 999999999\r\n\r\n")
                elif self.mode == "chunked":
                    sock.sendall(b"HTTP/1.1 200 Control\r\nTransfer-Encoding: chunked\r\n\r\n")
                elif self.mode == "duplicate_json":
                    raw = b'{"Id":1,"Id":2}'
                    sock.sendall(f"HTTP/1.1 200 Control\r\nContent-Length: {len(raw)}\r\n\r\n".encode() + raw)
                else:
                    self.response(sock, 200, self.profile)
            elif path == f"/v1.40/containers/{CID}/exec":
                self.create = json.loads(body[:length])
                self.child_alive.set()
                if self.mode == "bad_create":
                    self.response(sock, 201, {"Id": "unsafe/path"})
                else:
                    self.response(sock, 201, {"Id": EID})
            elif path == f"/v1.40/exec/{EID}/start":
                self.started.set()
                if self.mode == "reject_upgrade":
                    self.response(sock, 200, {})
                    return
                if self.mode == "duplicate_header":
                    sock.sendall(b"HTTP/1.1 101 Control\r\nUpgrade: tcp\r\nConnection: Upgrade\r\nConnection: Upgrade\r\n\r\n")
                    return
                sock.sendall(b"HTTP/1.1 101 Control\r\nUpgrade: tcp\r\nConnection: Upgrade\r\n\r\n")
                if self.mode in ("stall", "cleanup_fail"):
                    self.deleted.wait(2)
                    return
                if self.mode == "invalid_frame":
                    sock.sendall(frame(3, b"x"))
                    return
                if self.mode == "truncated":
                    sock.sendall(struct.pack(">BBBBI", 1, 0, 0, 0, 4) + b"x")
                    return
                # Large pre-input output proves simultaneous stdout/stdin pumping.
                if self.mode == "duplex":
                    sock.sendall(frame(2, self.stderr))
                if self.create["AttachStdin"]:
                    while True:
                        data = sock.recv(4096)
                        if not data:
                            self.eof_seen = True
                            break
                        self.stdin += data
                    if self.file:
                        self.file.write_bytes(self.stdin)
                else:
                    # Regression model: client FIN before output causes silent loss.
                    sock.settimeout(.02)
                    try:
                        data = sock.recv(1)
                        self.eof_seen = data == b""
                    except socket.timeout:
                        self.eof_seen = False
                    finally:
                        sock.settimeout(2)
                if not self.eof_seen or self.create["AttachStdin"]:
                    payload = frame(1, self.stdout)
                    if self.mode != "duplex":
                        payload += frame(2, self.stderr)
                    # Deliberately fragmented frame header and payload.
                    for pos in range(0, min(32, len(payload)), 1):
                        sock.sendall(payload[pos:pos + 1])
                    sock.sendall(payload[min(32, len(payload)):])
                self.child_alive.clear()
            elif path == f"/v1.40/exec/{EID}/json":
                self.response(sock, 200, {"ID": EID, "ContainerID": CID,
                                         "Running": self.mode == "running_forever", "ExitCode": self.code})
            elif path == f"/v1.40/containers/{CID}?force=true" and method == "DELETE":
                if self.mode == "cleanup_fail":
                    self.response(sock, 500, {"message": "synthetic secret must never enter evidence"})
                else:
                    self.child_alive.clear()
                    self.deleted.set()
                    self.response(sock, 204)
            else:
                self.response(sock, 403, {})
        except (OSError, ValueError) as ex:
            # Expected close on rejected/timeout connections; no payload logging.
            self.errors.append(type(ex).__name__)
        finally:
            sock.close()

    def close(self):
        self.deleted.set()
        for sock in self.sockets:
            sock.close()
        for worker in self.threads:
            worker.join(2)
            if worker.is_alive():
                raise AssertionError("synthetic_worker_leaked")


class Controls(unittest.TestCase):
    def core(self, engine, **kw):
        self.addCleanup(engine.close)
        return ExecCore(engine.connect, CID, IMAGE, Limits(**kw))

    def test_argv_quoting_is_json_array_no_shell(self):
        engine = SyntheticEngine(stdout=b"ok")
        argv = ["python", "a b", "'\"", "$() & | ; > <", "line\nnext", "back\\slash", "\u2603", ""]
        result = self.core(engine).run(argv)
        self.assertEqual(engine.create["Cmd"], argv)
        self.assertEqual(engine.create["User"], "65534:65534")
        self.assertEqual(engine.create["WorkingDir"], "/workspace")
        self.assertFalse(engine.create["Tty"])
        self.assertFalse(engine.create["Privileged"])
        self.assertEqual(result.stdout, b"ok")
        self.assertFalse(engine.eof_seen)

    def test_full_binary_stdout_stderr_and_nonzero_exit(self):
        out, err = bytes(range(256)) * 4096, bytes(reversed(range(256))) * 1024
        engine = SyntheticEngine(stdout=out, stderr=err, code=7)
        result = self.core(engine).run(["fixed-control"])
        self.assertEqual((result.stdout, result.stderr, result.exit_code), (out, err, 7))
        self.assertEqual(result.evidence()["stdout_bytes"], len(out))

    def test_stdin_eof_and_binary_file_roundtrip(self):
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="control-", dir=EVIDENCE) as directory:
            data = bytes(range(256)) * 2048
            writer = SyntheticEngine()
            writer.file = Path(directory) / "file.bin"
            self.core(writer).run(["fixed-write-control"], stdin=data)
            self.assertTrue(writer.eof_seen)
            self.assertEqual(writer.file.read_bytes(), data)
            reader = SyntheticEngine(stdout=writer.file.read_bytes())
            self.assertEqual(self.core(reader).run(["fixed-read-control"]).stdout, data)

    def test_empty_stdin_still_sends_eof(self):
        engine = SyntheticEngine(stdout=b"EOF")
        result = self.core(engine).run(["fixed-eof-control"], stdin=b"")
        self.assertTrue(engine.create["AttachStdin"])
        self.assertTrue(engine.eof_seen)
        self.assertEqual(result.stdout, b"EOF")

    def test_duplex_output_before_input_does_not_deadlock(self):
        engine = SyntheticEngine("duplex", stdout=b"done", stderr=b"E" * 524288)
        data = b"I" * 524288
        result = self.core(engine).run(["fixed-duplex-control"], stdin=data)
        self.assertEqual(engine.stdin, data)
        self.assertEqual(result.stderr, b"E" * 524288)

    def test_timeout_deletes_owned_container_and_synthetic_child(self):
        engine = SyntheticEngine("stall")
        started = time.monotonic()
        with self.assertRaises(Failed) as raised:
            self.core(engine, wall_seconds=.15).run(["fixed-stall-control"])
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual(raised.exception.evidence["reason"], "timeout")
        self.assertEqual(raised.exception.evidence["cleanup"], "owned_container_delete_acknowledged")
        self.assertFalse(engine.child_alive.is_set())

    def test_cancel_deletes_owned_container_and_synthetic_child(self):
        engine, cancel = SyntheticEngine("stall"), threading.Event()
        def trigger():
            engine.started.wait(1)
            cancel.set()
        worker = threading.Thread(target=trigger)
        worker.start()
        try:
            with self.assertRaises(Failed) as raised:
                self.core(engine).run(["fixed-cancel-control"], cancel=cancel)
            self.assertEqual(raised.exception.evidence["reason"], "cancelled")
            self.assertFalse(engine.child_alive.is_set())
        finally:
            worker.join(2)

    def test_failed_cleanup_explicitly_reports_unknown_lifecycle_no_traffic(self):
        engine = SyntheticEngine("cleanup_fail")
        with self.assertRaises(Failed) as raised:
            self.core(engine, wall_seconds=.1).run(["private-argv-canary"])
        evidence = raised.exception.evidence
        self.assertEqual(evidence["cleanup"], "FAILED_remote_lifecycle_unknown")
        self.assertTrue(engine.child_alive.is_set())
        self.assertNotIn("private", json.dumps(evidence))
        self.assertNotIn("secret", json.dumps(evidence))

    def test_output_limit_preserves_failure_and_deletes(self):
        engine = SyntheticEngine(stdout=b"okay", stderr=b"E" * 64)
        with self.assertRaises(Failed) as raised:
            self.core(engine, output_bytes=32).run(["fixed-limit-control"])
        self.assertEqual(raised.exception.stdout, b"okay")
        self.assertEqual(raised.exception.evidence["reason"], "output_limit")
        self.assertTrue(engine.deleted.is_set())

    def test_protocol_faults_fail_closed_and_delete(self):
        for mode in ("bad_create", "reject_upgrade", "duplicate_header", "invalid_frame", "truncated", "running_forever"):
            with self.subTest(mode=mode):
                engine = SyntheticEngine(mode)
                with self.assertRaises(Failed):
                    self.core(engine, wall_seconds=.15).run(["fixed-fault-control"])
                self.assertTrue(engine.deleted.is_set())

    def test_restrictions_reject_host_network_mount_root_privilege_and_limits(self):
        cases = [("HostConfig", "NetworkMode", "host"), ("HostConfig", "Privileged", True),
                 ("HostConfig", "ReadonlyRootfs", False), ("Config", "User", "root"),
                 ("HostConfig", "CapAdd", ["SYS_ADMIN"]), ("HostConfig", "PidsLimit", -1),
                 ("HostConfig", "Memory", 0), ("HostConfig", "NanoCpus", 0),
                 ("HostConfig", "PidMode", "host"), ("HostConfig", "IpcMode", "host"),
                 ("HostConfig", "UsernsMode", "host"), ("HostConfig", "PortBindings", {"80": []}),
                 ("Config", "Image", "python:latest"), ("HostConfig", "Binds", ["/:/host"])]
        for section, key, value in cases:
            with self.subTest(key=key):
                engine = SyntheticEngine()
                engine.profile[section][key] = value
                with self.assertRaises(Failed) as raised:
                    self.core(engine).run(["fixed-restriction-control"])
                self.assertEqual(raised.exception.evidence["reason"], "container_restrictions")
                self.assertEqual(len(engine.requests), 1)
                self.assertFalse(engine.deleted.is_set())
        engine = SyntheticEngine()
        engine.profile["Mounts"] = [{"Type": "bind", "Destination": "/workspace"}]
        with self.assertRaises(Failed):
            self.core(engine).run(["fixed-mount-control"])
        engine = SyntheticEngine()
        del engine.profile["HostConfig"]["ReadonlyRootfs"]
        with self.assertRaises(Failed):
            self.core(engine).run(["fixed-missing-field-control"])
        engine = SyntheticEngine()
        engine.profile["Mounts"] = {}
        with self.assertRaises(Failed):
            self.core(engine).run(["fixed-malformed-profile-control"])

    def test_header_json_size_and_framing_limits(self):
        for mode, reason in (("header_limit", "header_limit"),
                             ("json_limit", "response_limit_or_framing"),
                             ("chunked", "transfer_encoding_unsupported"),
                             ("duplicate_json", "invalid_json")):
            with self.subTest(mode=mode):
                engine = SyntheticEngine(mode)
                with self.assertRaises(Failed) as raised:
                    self.core(engine).run(["fixed-framing-control"])
                self.assertEqual(raised.exception.evidence["reason"], reason)
                self.assertEqual(len(engine.requests), 1)

    def test_invalid_inputs_make_no_connection(self):
        def forbidden(deadline):
            self.fail("unexpected_connector_call")
        core = ExecCore(forbidden, CID, IMAGE)
        for argv in ([], "shell string", ["bad\0arg"], [1]):
            with self.assertRaises(Rejected):
                core.run(argv)
        with self.assertRaises(Rejected):
            core.run(["fixed-control"], stdin="not-bytes")
        with self.assertRaises(Rejected):
            core.run(["fixed-control"], stdin=b"x" * (1024 * 1024 + 1))
        with self.assertRaises(Rejected):
            ExecCore(forbidden, "../unsafe", IMAGE)
        with self.assertRaises(Rejected):
            ExecCore(forbidden, CID, "python:latest")
        with self.assertRaises(Rejected):
            ExecCore(forbidden, CID, IMAGE, Limits(wall_seconds=601))
        with self.assertRaises(Rejected):
            ExecCore(forbidden, CID, IMAGE, Limits(output_bytes=1.5))

    def test_single_use_prevents_exec_retry(self):
        engine = SyntheticEngine()
        core = self.core(engine)
        core.run(["fixed-control"])
        with self.assertRaises(Rejected):
            core.run(["fixed-control"])
        self.assertEqual(sum(path.endswith("/exec") for _, path in engine.requests), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

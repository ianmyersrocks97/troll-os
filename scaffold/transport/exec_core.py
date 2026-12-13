"""REC-01 review candidate. No CLI, socket connector, listener, or Inspect hook.

Direct Docker-compatible API v1.40 exec on one explicitly owned container.
The injected connector is the activation boundary. This module does not confer
ownership, create containers, authorize an engine, or claim sandbox isolation.
"""
from __future__ import annotations

import json
import re
import select
import socket
import struct
import threading
import time
from dataclasses import dataclass
from typing import Callable


class Rejected(Exception):
    """Local policy or protocol rejection; message is a fixed code only."""


class Failed(Exception):
    """Operation failure with content-free evidence and in-memory partial output."""

    def __init__(self, code, stdout=b"", stderr=b"", cleanup="not_needed"):
        super().__init__(code)
        self.stdout, self.stderr = stdout, stderr
        self.evidence = {"status": "FAIL", "reason": code,
                         "stdout_bytes": len(stdout), "stderr_bytes": len(stderr),
                         "cleanup": cleanup}


@dataclass(frozen=True)
class Limits:
    wall_seconds: float = 30
    cleanup_seconds: float = 3
    output_bytes: int = 4 * 1024 * 1024
    input_bytes: int = 1024 * 1024
    header_bytes: int = 16384
    json_bytes: int = 65536

    def validate(self):
        if not (type(self.wall_seconds) in (int, float) and type(self.cleanup_seconds) in (int, float)
                and all(type(v) is int for v in (self.output_bytes, self.input_bytes, self.header_bytes, self.json_bytes))
                and 0 < self.wall_seconds <= 600 and 0 < self.cleanup_seconds <= 10
                and 0 < self.output_bytes <= 16 * 1024 * 1024
                and 0 <= self.input_bytes <= 4 * 1024 * 1024
                and 256 <= self.header_bytes <= 32768
                and 256 <= self.json_bytes <= 131072):
            raise Rejected("invalid_limits")


@dataclass(frozen=True)
class Result:
    stdout: bytes
    stderr: bytes
    exit_code: int

    def evidence(self):
        return {"status": "PASS", "stdout_bytes": len(self.stdout),
                "stderr_bytes": len(self.stderr), "exit_code": self.exit_code}


class Wire:
    def __init__(self, sock, deadline, cancelled):
        self.sock, self.deadline, self.cancelled = sock, deadline, cancelled
        self.buffer = bytearray()

    def check(self):
        if self.cancelled.is_set():
            raise Rejected("cancelled")
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise Rejected("timeout")
        self.sock.settimeout(min(.05, remaining))

    def send(self, data):
        view = memoryview(data)
        while view:
            self.check()
            try:
                n = self.sock.send(view)
                if not n:
                    raise Rejected("send_closed")
                view = view[n:]
            except socket.timeout:
                continue

    def receive(self, maximum):
        while True:
            self.check()
            try:
                return self.sock.recv(maximum)
            except socket.timeout:
                continue

    def exact(self, n):
        while len(self.buffer) < n:
            data = self.receive(min(65536, n - len(self.buffer)))
            if not data:
                raise Rejected("truncated_stream")
            self.buffer.extend(data)
        result = bytes(self.buffer[:n])
        del self.buffer[:n]
        return result

    def headers(self, maximum):
        while b"\r\n\r\n" not in self.buffer:
            if len(self.buffer) >= maximum:
                raise Rejected("header_limit")
            data = self.receive(min(4096, maximum - len(self.buffer)))
            if not data:
                raise Rejected("truncated_headers")
            self.buffer.extend(data)
        raw, rest = self.buffer.split(b"\r\n\r\n", 1)
        self.buffer = bytearray(rest)
        lines = bytes(raw).split(b"\r\n")
        if not re.fullmatch(rb"HTTP/1\.[01] [0-9]{3}(?: [\x20-\x7e]*)?", lines[0]):
            raise Rejected("invalid_status")
        headers = {}
        for line in lines[1:]:
            if b":" not in line:
                raise Rejected("invalid_header")
            k, v = line.split(b":", 1)
            k = k.lower()
            if not re.fullmatch(rb"[a-z0-9-]+", k) or k in headers:
                raise Rejected("invalid_header")
            headers[k] = v.strip().lower()
        if b"transfer-encoding" in headers:
            raise Rejected("transfer_encoding_unsupported")
        return int(lines[0].split()[1]), headers


class ExecCore:
    """Single-use adapter; connector(deadline) returns an already scoped socket.

    Connector must honor the deadline and return a NEW socket each call. No
    retries. Never share this object across calls or change container ownership.
    Any uncertainty after exec creation deletes the entire owned container;
    deleting a client process alone cannot prove a remote exec child died.
    """

    def __init__(self, connector: Callable, container_id: str, image: str,
                 limits=Limits()):
        limits.validate()
        if not re.fullmatch(r"[0-9a-f]{64}", container_id):
            raise Rejected("container_id")
        if not re.fullmatch(r"[a-z0-9./:_-]+@sha256:[0-9a-f]{64}", image):
            raise Rejected("image_pin")
        self.connector, self.cid, self.image = connector, container_id, image
        self.limits, self.used = limits, False
        self._lock = threading.Lock()

    def _open(self, method, path, body, deadline, cancelled, upgrade=False):
        sock = self.connector(deadline)
        try:
            wire = Wire(sock, deadline, cancelled)
            data = json.dumps(body, separators=(",", ":"), ensure_ascii=True).encode() if body is not None else b""
            if len(data) > self.limits.json_bytes:
                raise Rejected("request_limit")
            head = (f"{method} /v1.40{path} HTTP/1.1\r\nHost: scoped-engine\r\n"
                    f"Content-Length: {len(data)}\r\nContent-Type: application/json\r\n"
                    + ("Connection: Upgrade\r\nUpgrade: tcp\r\n" if upgrade else "Connection: close\r\n")
                    + "\r\n").encode("ascii")
            wire.send(head + data)
            status, headers = wire.headers(self.limits.header_bytes)
            return wire, status, headers
        except BaseException:
            sock.close()
            raise

    def _json(self, method, path, body, deadline, cancelled, expected):
        wire, status, headers = self._open(method, path, body, deadline, cancelled)
        try:
            if status != expected:
                raise Rejected("http_status")
            if status == 204:
                if headers.get(b"content-length", b"0") != b"0" or wire.buffer:
                    raise Rejected("unexpected_delete_body")
                return None
            length = headers.get(b"content-length", b"")
            if not re.fullmatch(rb"[0-9]+", length) or int(length) > self.limits.json_bytes:
                raise Rejected("response_limit_or_framing")
            raw = wire.exact(int(length))
            if wire.buffer:
                raise Rejected("extra_response_bytes")
            try:
                def unique(pairs):
                    out = {}
                    for key, value in pairs:
                        if key in out:
                            raise ValueError()
                        out[key] = value
                    return out
                obj = json.loads(raw, object_pairs_hook=unique)
            except (ValueError, UnicodeError, RecursionError):
                raise Rejected("invalid_json") from None
            if not isinstance(obj, dict):
                raise Rejected("invalid_json")
            return obj
        finally:
            wire.sock.close()

    def _attest(self, obj):
        """Fail closed for the narrow diagnosis sandbox profile only."""
        try:
            conf, host, state = obj["Config"], obj["HostConfig"], obj["State"]
            okay = (obj["Id"] == self.cid and conf["Image"] == self.image
                    and conf["User"] == "65534:65534" and state["Running"] is True
                    and conf.get("Tty", False) is False
                    and host["ReadonlyRootfs"] is True and host["NetworkMode"] == "none"
                    and host["Privileged"] is False and host["CapDrop"] == ["ALL"]
                    and not host.get("CapAdd") and not host.get("Binds")
                    and not host.get("Devices") and not host.get("DeviceRequests")
                    and not host.get("PortBindings") and not host.get("VolumesFrom")
                    and not host.get("Links") and not host.get("ExtraHosts")
                    and host.get("PidMode", "") == "" and host.get("IpcMode", "private") == "private"
                    and host.get("UTSMode", "") == "" and not host.get("PublishAllPorts")
                    and host.get("UsernsMode", "") == "" and host.get("CgroupnsMode", "private") == "private"
                    and not host.get("DeviceCgroupRules") and not host.get("GroupAdd")
                    and host["SecurityOpt"] == ["no-new-privileges"]
                    and type(host["PidsLimit"]) is int and 1 <= host["PidsLimit"] <= 64
                    and type(host["Memory"]) is int and 1 <= host["Memory"] <= 268435456
                    and type(host["NanoCpus"]) is int and 1 <= host["NanoCpus"] <= 1000000000
                    and host["Tmpfs"] == {"/workspace": "size=16m,mode=1777", "/tmp": "size=16m,mode=1777"}
                    and not conf.get("Volumes") and isinstance(obj["Mounts"], list)
                    and all(m["Type"] == "tmpfs" and m["Destination"] in ("/tmp", "/workspace")
                            for m in obj["Mounts"]))
        except (KeyError, TypeError):
            okay = False
        if not okay:
            raise Rejected("container_restrictions")

    def _capture(self, wire, stdin, stdout, stderr):
        """Pump both directions: a child may write before it reads stdin."""
        sock = wire.sock
        pending = memoryview(stdin if stdin is not None else b"")
        eof_sent = stdin is None  # no stdin: keep the write half open
        remaining_frame, target = 0, None
        sock.setblocking(False)
        while True:
            # Parse a frame header only after its entire fixed-size header arrives.
            while wire.buffer:
                if remaining_frame == 0:
                    if len(wire.buffer) < 8:
                        break
                    stream, a, b, c, length = struct.unpack(">BBBBI", wire.buffer[:8])
                    del wire.buffer[:8]
                    if stream not in (1, 2) or a or b or c:
                        raise Rejected("invalid_frame")
                    if length > self.limits.output_bytes - len(stdout) - len(stderr):
                        raise Rejected("output_limit")
                    target = stdout if stream == 1 else stderr
                    remaining_frame = length
                    if length == 0:
                        continue
                n = min(remaining_frame, len(wire.buffer))
                target.extend(wire.buffer[:n])
                del wire.buffer[:n]
                remaining_frame -= n
            if wire.cancelled.is_set():
                raise Rejected("cancelled")
            remaining = wire.deadline - time.monotonic()
            if remaining <= 0:
                raise Rejected("timeout")
            if not pending and not eof_sent:
                sock.shutdown(socket.SHUT_WR)
                eof_sent = True  # honest EOF even for stdin=b""
            readable, writable, _ = select.select([sock], [sock] if pending else [], [], min(.05, remaining))
            if readable:
                try:
                    data = sock.recv(65536)
                except BlockingIOError:
                    data = None
                if data == b"":
                    if remaining_frame or wire.buffer:
                        raise Rejected("truncated_stream")
                    if pending or not eof_sent:
                        raise Rejected("stdin_incomplete")
                    return
                if data:
                    wire.buffer.extend(data)
            if writable:
                try:
                    n = sock.send(pending[:65536])
                    if not n:
                        raise Rejected("send_closed")
                    pending = pending[n:]
                except BlockingIOError:
                    pass

    def run(self, argv, *, stdin=None, cancel=None):
        if not isinstance(argv, list) or not argv or len(argv) > 128 or any(
                not isinstance(a, str) or "\0" in a or len(a) > 8192 for a in argv):
            raise Rejected("argv")
        if stdin is not None and (not isinstance(stdin, bytes) or len(stdin) > self.limits.input_bytes):
            raise Rejected("stdin")
        cancelled = cancel if cancel is not None else threading.Event()
        with self._lock:
            if self.used:
                raise Rejected("single_use")
            self.used = True
        deadline = time.monotonic() + self.limits.wall_seconds
        stdout, stderr = bytearray(), bytearray()
        may_have_exec = False
        wire = None
        try:
            self._attest(self._json("GET", f"/containers/{self.cid}/json", None, deadline, cancelled, 200))
            may_have_exec = True  # uncertain create response still requires cleanup
            created = self._json("POST", f"/containers/{self.cid}/exec",
                                 {"AttachStdin": stdin is not None, "AttachStdout": True,
                                  "AttachStderr": True, "Tty": False, "Privileged": False,
                                  "User": "65534:65534", "WorkingDir": "/workspace", "Cmd": argv},
                                 deadline, cancelled, 201)
            eid = created.get("Id", "")
            if not isinstance(eid, str) or not re.fullmatch(r"[0-9a-f]{64}", eid):
                raise Rejected("exec_id")
            wire, status, headers = self._open("POST", f"/exec/{eid}/start",
                                               {"Detach": False, "Tty": False}, deadline, cancelled, True)
            if status != 101 or headers.get(b"upgrade") != b"tcp" or headers.get(b"connection") != b"upgrade" or b"content-length" in headers:
                raise Rejected("upgrade_required")
            self._capture(wire, stdin, stdout, stderr)
            wire.sock.close()
            wire = None
            while True:
                state = self._json("GET", f"/exec/{eid}/json", None, deadline, cancelled, 200)
                if state.get("ContainerID") != self.cid or state.get("ID") != eid or type(state.get("Running")) is not bool:
                    raise Rejected("exec_state")
                if not state["Running"]:
                    code = state.get("ExitCode")
                    if type(code) is not int or not 0 <= code <= 255:
                        raise Rejected("exit_code")
                    return Result(bytes(stdout), bytes(stderr), code)
                if cancelled.wait(min(.05, max(0, deadline - time.monotonic()))):
                    raise Rejected("cancelled")
                if time.monotonic() >= deadline:
                    raise Rejected("timeout")
        except (Exception, KeyboardInterrupt) as ex:
            code = str(ex) if isinstance(ex, Rejected) else ("interrupted" if isinstance(ex, KeyboardInterrupt) else "transport_error")
            cleanup = "not_needed"
            if may_have_exec:
                try:
                    self._json("DELETE", f"/containers/{self.cid}?force=true", None,
                               time.monotonic() + self.limits.cleanup_seconds, threading.Event(), 204)
                    cleanup = "owned_container_delete_acknowledged"
                except (Exception, KeyboardInterrupt):
                    cleanup = "FAILED_remote_lifecycle_unknown"
            raise Failed(code, bytes(stdout), bytes(stderr), cleanup) from None
        finally:
            if wire is not None:
                wire.sock.close()

"""Host-side coordinator UDS + Sway IPC. Stdlib only. No gi / WebKit."""
from __future__ import annotations

import http.client
import json
import os
import socket
import struct
from typing import Any

from kiosk_contract import COORD_SOCK, SWAY_IPC_TYPES, SWAY_SOCK_ENV
from kiosk_protocol import (
    ProtocolError,
    TokenStore,
    authorize_coord,
    authorize_sway,
    call_with_token_refresh,
    resync,
)

SWAY_MAGIC = b"i3-ipc"
MAX_SWAY_PAYLOAD = 1_048_576


class UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, sock_path: str, timeout: float = 10):
        super().__init__("localhost", timeout=timeout)
        self.sock_path = sock_path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self.sock_path)
        self.sock = sock


class CoordinatorNative:
    """Talks to the coordinator with the native token. Origin is omitted (UDS)."""

    def __init__(self, store: TokenStore, sock_path: str = COORD_SOCK):
        self.store = store
        self.sock_path = sock_path

    def _connect_path(self) -> str:
        return self.store.uds or self.sock_path

    def request(self, method: str, path: str, body: Any = None) -> Any:
        authorize_coord(method, path, body)

        def call(token: str) -> tuple[int, Any]:
            conn = UnixHTTPConnection(self._connect_path())
            try:
                headers = {"X-HG-Token": token, "Accept": "application/json"}
                if method == "GET" and path == "/api/health":
                    # The page cannot operate the microphone or release STOP.
                    # Keep native session generations out of the renderer.
                    headers["X-HG-Read-Only-Kiosk"] = "1"
                payload = None
                if body is not None:
                    headers["Content-Type"] = "application/json"
                    payload = json.dumps(body).encode("utf-8")
                conn.request(method, path, body=payload, headers=headers)
                resp = conn.getresponse()
                raw = resp.read()
                try:
                    parsed = json.loads(raw.decode("utf-8") or "null")
                except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
                    raise ProtocolError("coordinator_error", "coordinator returned invalid JSON") from exc
                return resp.status, parsed
            except ProtocolError:
                raise
            except OSError as exc:
                raise ProtocolError("disconnect", str(exc)) from exc
            finally:
                conn.close()

        return call_with_token_refresh(self.store, call)

    def resync(self) -> dict[str, Any]:
        return resync(lambda path: self.request("GET", path, None))


class MemoryCoordinator:
    """In-process stand-in for unit tests (no sockets)."""

    def __init__(self):
        self.token = "tok-a"
        self.tasks: list[dict[str, Any]] = []
        self.broker = {"protocol": "ag-ui/1.0", "seq": 0, "type": "STATE_SNAPSHOT", "payload": {"last_seq": 0}}
        self.alive = True
        self.calls: list[tuple[str, str]] = []

    def rotate(self, token: str) -> None:
        self.token = token

    def restart(self, token: str) -> None:
        self.alive = True
        self.token = token
        self.broker = {"protocol": "ag-ui/1.0", "seq": 0, "type": "STATE_SNAPSHOT", "payload": {"last_seq": 0}}

    def request(self, method: str, path: str, body: Any, token: str) -> tuple[int, Any]:
        self.calls.append((method, path))
        if not self.alive:
            raise ProtocolError("disconnect", "coordinator down")
        if token != self.token:
            return 401, {"detail": "Invalid or missing coordinator token"}
        authorize_coord(method, path, body)
        if path == "/api/health":
            return 200, {"ok": True, "mode": "live"}
        if path == "/api/agui/snapshot":
            return 200, dict(self.broker)
        if path.split("?", 1)[0] == "/api/snapshot":
            return 200, {"ok": True, "tasks": list(self.tasks)}
        if path.split("?", 1)[0] == "/api/tasks":
            return 200, {"tasks": list(self.tasks)}
        if path.startswith("/api/tasks/"):
            tid = path.split("/api/tasks/", 1)[1].split("/", 1)[0]
            for task in self.tasks:
                if task.get("id") == tid:
                    return 200, task
            return 404, {"detail": "missing"}
        return 200, {"ok": True, "path": path}


def sway_ipc(op: str, sock_path: str | None = None) -> Any:
    authorize_sway(op)
    path = sock_path or os.environ.get(SWAY_SOCK_ENV) or "/run/hexgenie/sway-ipc.sock"
    kind = SWAY_IPC_TYPES[op]
    payload = b""
    header = SWAY_MAGIC + struct.pack("<II", len(payload), kind)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(5)
        sock.connect(path)
        sock.sendall(header + payload)
        reply_hdr = _recvexact(sock, 14)
        if reply_hdr[:6] != SWAY_MAGIC:
            raise ProtocolError("sway_error", "bad sway magic")
        length, _rtype = struct.unpack("<II", reply_hdr[6:])
        if length > MAX_SWAY_PAYLOAD:
            raise ProtocolError("sway_error", "sway payload too large")
        body = _recvexact(sock, length)
        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
            raise ProtocolError("sway_error", "sway returned invalid JSON") from exc
    except ProtocolError:
        raise
    except OSError as exc:
        raise ProtocolError("disconnect", str(exc)) from exc
    finally:
        sock.close()


def _recvexact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ProtocolError("disconnect", "sway socket closed")
        buf.extend(chunk)
    return bytes(buf)


def _error_reply(req_id: str, cap: str, code: str) -> dict[str, Any]:
    from kiosk_protocol import make_reply

    return make_reply(req_id, cap, ok=False, error=code)


def dispatch_coord(session, raw, coord_request, *, uri: str | None, top_frame: bool) -> dict[str, Any]:
    from kiosk_protocol import make_reply, parse_coord_request, peek_request_identity

    req_id, cap = peek_request_identity(raw)
    try:
        msg = parse_coord_request(raw)
        req_id, cap = msg["id"], msg["cap"]
        session.check(cap, uri=uri, top_frame=top_frame)
        authorize_coord(msg["method"], msg["path"], msg["body"])
        bare = msg["path"].split("?", 1)[0]
        if bare == "/api/kiosk/resync":
            result = coord_request("RESYNC", "/api/kiosk/resync", None)
        else:
            result = coord_request(msg["method"], msg["path"], msg["body"])
        return make_reply(req_id, cap, ok=True, result=result)
    except ProtocolError as exc:
        return _error_reply(req_id, cap, exc.code)
    except Exception:
        return _error_reply(req_id, cap, "malformed")


def dispatch_sway(session, raw, sway_request, *, uri: str | None, top_frame: bool) -> dict[str, Any]:
    from kiosk_protocol import make_reply, parse_sway_request, peek_request_identity

    req_id, cap = peek_request_identity(raw)
    try:
        msg = parse_sway_request(raw)
        req_id, cap = msg["id"], msg["cap"]
        session.check(cap, uri=uri, top_frame=top_frame)
        authorize_sway(msg["op"])
        result = sway_request(msg["op"])
        return make_reply(req_id, cap, ok=True, result=result)
    except ProtocolError as exc:
        return _error_reply(req_id, cap, exc.code)
    except Exception:
        return _error_reply(req_id, cap, "malformed")

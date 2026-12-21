"""Test-image control socket for H1a guest gates. No capability is written to disk."""
from __future__ import annotations

import json
import os
import socket
import threading

GATE_SOCK = "/run/hexgenie/kiosk-gate.sock"
TEST_DIR = "/usr/libexec/hexgenie/test"


def test_overlay_present(path: str = TEST_DIR) -> bool:
    return os.path.isdir(path)


def start_gate_socket(GLib, view, session, on_eval):
    """Listen on a local Unix socket. Guest gates send one JSON object per line."""
    if not test_overlay_present():
        return None
    try:
        if os.path.exists(GATE_SOCK):
            os.remove(GATE_SOCK)
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(GATE_SOCK)
        os.chmod(GATE_SOCK, 0o600)
        sock.listen(4)
        sock.setblocking(False)
    except OSError:
        return None

    def _serve():
        while True:
            try:
                conn, _addr = sock.accept()
            except BlockingIOError:
                threading.Event().wait(0.05)
                continue
            except OSError:
                break
            try:
                raw = conn.recv(65536)
                req = json.loads(raw.decode("utf-8") or "{}")
                done = threading.Event()
                box = {}

                def _run():
                    try:
                        box["reply"] = on_eval(req if isinstance(req, dict) else {})
                    except Exception as exc:
                        box["reply"] = {"ok": False, "error": type(exc).__name__}
                    done.set()
                    return False

                GLib.idle_add(_run)
                if not done.wait(15):
                    box["reply"] = {"ok": False, "error": "timeout"}
                reply = box.get("reply") or {"ok": False}
                async_box = reply.get("box") if isinstance(reply, dict) else None
                if isinstance(async_box, dict):
                    for _ in range(150):
                        if async_box.get("done"):
                            break
                        threading.Event().wait(0.1)
                    reply = {"ok": async_box.get("error") is None and async_box.get("done") is True,
                             "value": async_box.get("value"), "error": async_box.get("error")}
                conn.sendall((json.dumps(reply, separators=(",", ":")) + "\n").encode("utf-8"))
            except Exception as exc:
                try:
                    conn.sendall((json.dumps({"ok": False, "error": type(exc).__name__}) + "\n").encode("utf-8"))
                except OSError:
                    pass
            finally:
                conn.close()

    thread = threading.Thread(target=_serve, name="kiosk-gate", daemon=True)
    thread.start()
    return sock

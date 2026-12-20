"""Offline Switch mirror for the Debian guest. The coordinator never runs nft or acquires capabilities."""
from __future__ import annotations

import os
import socket
import struct
import threading
from contextlib import closing

from fastapi import HTTPException


def required() -> bool:
    return os.environ.get("HEXGENIE_HOST_POLICY") == "1"


def apply(offline: bool) -> None:
    if not required():
        return
    import pwd

    command = b"1" if offline else b"0"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(3)
        peer.connect("/run/hxpolicy/control")
        _, uid, _ = struct.unpack("3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != pwd.getpwnam("hxpolicy").pw_uid:
            raise OSError("host policy peer rejected")
        peer.sendall(command)
        peer.shutdown(socket.SHUT_WR)
        if peer.recv(4, socket.MSG_WAITALL) != b"OK" + command:
            raise OSError("host policy not confirmed")


class Mirror:
    """Only a confirmed transition can clear Offline. Never hold the F17 lock across a socket wait."""

    def __init__(self, open_membrane, publish):
        self.open = open_membrane
        self.publish = publish
        self._lock = threading.Lock()
        self._epoch = 0

    def ticket(self):
        return self._epoch

    def _save(self, m, enabled, validate_release=None):
        state = m.set_offline_switch(enabled, actor="user", validate_release=validate_release)
        self.publish({"type": "override", "kind": "offline_switch", "control_state": state})
        return state

    def restore(self):
        # The service starts with offline and no-grant rules. Keep local STOP available
        # even if nft cannot start, and force the application switch closed on failure.
        with self._lock, closing(self.open()) as m:
            try:
                apply(bool(m.control_state()["offline_switch"]))
            except (KeyError, OSError):
                self._save(m, True)

    def change(self, enabled, ticket, validate):
        with self._lock, closing(self.open()) as m:
            validate()
            if not enabled:
                if ticket != self._epoch:
                    raise HTTPException(409, detail="A later Offline Switch action won.")
                before = m.control_state()
                if before["stop_latched"]:
                    raise HTTPException(423, detail="Stopped.")
            self._epoch += 1
            if enabled:
                state = self._save(m, True)
            try:
                apply(enabled)
                if not enabled:
                    def validate_release(stopped, generation):
                        validate()
                        if stopped:
                            raise HTTPException(423, detail="Stopped.")
                        if generation != before["generation"]:
                            raise HTTPException(409, detail="A Stop interrupted the request.")

                    state = self._save(m, False, validate_release)
                return state
            except Exception as exc:
                if not enabled:
                    try:
                        self._save(m, True)
                    finally:
                        try:
                            apply(True)
                        except (KeyError, OSError):
                            pass  # no-grant rules, namespaces and AppArmor still deny egress
                if isinstance(exc, (KeyError, OSError)):
                    raise HTTPException(503, detail="Offline policy could not be confirmed.") from None
                raise

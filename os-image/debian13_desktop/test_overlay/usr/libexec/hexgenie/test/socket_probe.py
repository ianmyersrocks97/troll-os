#!/usr/bin/python3.13 -IB
"""Test image only. Executed *inside* each real sandbox, without coordinator credentials."""
import json
import os
import socket


def attempt(family, path=None):
    try:
        with socket.socket(family, socket.SOCK_STREAM) as conn:
            if path:
                conn.connect(path)
        return 0
    except OSError as exc:
        return exc.errno


local, remote = socket.socketpair()
with local, remote:
    local.sendall(b"x")
    assert remote.recv(1) == b"x"
status = dict(line.rstrip("\n").split(":\t", 1) for line in open("/proc/self/status") if ":\t" in line)
interfaces = sorted(line.split(":", 1)[0].strip() for line in open("/proc/net/dev") if ":" in line)
print("HX_SOCKET_PROBE " + json.dumps({
    "zero_caps": int(status["CapEff"], 16) == int(status["CapPrm"], 16) == 0,
    "interfaces": interfaces,
    "label": open("/proc/self/attr/apparmor/current").read().strip(),
    "uds": attempt(socket.AF_UNIX, "/run/hexgenie/coordinator.sock"),
    "policy": attempt(socket.AF_UNIX, "/run/hxpolicy/control"),
    "unix": attempt(socket.AF_UNIX),
    "x11": attempt(socket.AF_UNIX, "/tmp/.X11-unix/X98"),
    "display_alias": attempt(socket.AF_UNIX, "/run/hx-proof-display/X98"),
    "ipv4": attempt(socket.AF_INET), "ipv6": attempt(socket.AF_INET6),
    "private": not any(os.path.exists(p) for p in
                       ("/run/hexgenie/coordinator.json", "/var/lib/hexgenie/coordinator", "/tmp/.X11-unix/X98")),
    "flatpak": os.path.exists("/.flatpak-info"),
    "podman": os.path.exists("/run/.containerenv"),
    "no_new_privileges": "NoNewPrivs:\t1" in open("/proc/self/status").read(),
    "display": bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")),
}), flush=True)

#!/usr/bin/python3 -IB
"""Approve this system copy only when a login or desktop is really drawing and the sealed AI core answers.
Being offline is not a failure: a dead router must never make the PC throw away a good update."""
import http.client
import json
import os
import socket
import subprocess
import time


def out(*argv):
    return subprocess.run(argv, capture_output=True, text=True, timeout=30).stdout.strip()


def shell_drawing():
    # gnome-shell must exist and hold a screen device open, so an empty session cannot count as healthy.
    for pid in out("pgrep", "-x", "gnome-shell").split():
        try:
            if any(os.readlink(f"/proc/{pid}/fd/{f}").startswith("/dev/dri/card") for f in os.listdir(f"/proc/{pid}/fd")):
                return True
        except OSError:
            continue
    return False


def core_answers():
    info = json.load(open("/run/hexgenie/coordinator.json"))
    c = http.client.HTTPConnection("localhost", timeout=10)
    c.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    c.sock.settimeout(10)
    c.sock.connect(info["uds"])
    c.request("GET", "/api/health", headers={"Authorization": "Bearer " + info["token"]})
    return json.loads(c.getresponse().read()).get("ok") is True


def core_sealed():
    pid = out("systemctl", "show", "-p", "MainPID", "--value", "hexgenie-coordinator.service")
    rows = open(f"/proc/{int(pid)}/net/dev").read().splitlines()[2:]
    return [r.split(":")[0].strip() for r in rows] == ["lo"]


def wait(check, seconds):
    end = time.monotonic() + seconds
    while True:
        try:
            if check():
                return True
        except Exception:
            pass
        if time.monotonic() > end:
            return False
        time.sleep(2)


checks = {"screen": wait(shell_drawing, 120), "ai_core": wait(core_answers, 180), "ai_core_sealed": wait(core_sealed, 10),
          "firewall": "policy drop" in out("nft", "list", "chain", "inet", "troll_firewall", "input")}
good = all(checks.values())
if good:
    good = subprocess.run(["rauc", "status", "mark-good"], capture_output=True, timeout=60).returncode == 0
line = "HX_TROLL_HEALTH:" + json.dumps({"pass": good, "checks": checks})
print(line)
try:
    with open("/dev/ttyS0", "w") as tty:
        tty.write("\n" + line + "\n")
except OSError:
    pass
raise SystemExit(0 if good else 1)

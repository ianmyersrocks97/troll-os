#!/usr/bin/python3 -IB
"""Approve this system copy only when a login or desktop is really drawing and the sealed AI core answers.
Being offline is not a failure: a dead router must never make the PC throw away a good update."""
import glob
import http.client
import json
import os
import re
import socket
import subprocess
import time
from pathlib import Path


def out(*argv):
    return subprocess.run(argv, capture_output=True, text=True, timeout=30).stdout.strip()


def holds(name, device):
    """A program of this name has the device open."""
    for pid in out("pgrep", "-x", name).split():
        try:
            if any(os.readlink(f"/proc/{pid}/fd/{f}").startswith(device) for f in os.listdir(f"/proc/{pid}/fd")):
                return True
        except OSError:
            continue
    return False


def age(name):
    """Seconds since the oldest program of this name began, 0 when there is none."""
    ages = out("ps", "-C", name, "-o", "etimes=").split()
    return max(map(int, ages), default=0)


def through_x(name):
    """It draws on the firmware's picture (troll-graphics.py): X has that open, and what draws has lasted. Whatever cannot use its
    X server ends at once and is started again and again."""
    return holds("Xorg", "/dev/fb0") and age(name) >= 10


def shell_drawing():
    # gnome-shell must exist and hold a screen device open, so an empty session cannot count as healthy.
    return holds("gnome-shell", "/dev/dri/card") or through_x("gnome-shell")


def connected():
    return any(Path(s).read_text().strip() == "connected" for s in glob.glob("/sys/class/drm/card*-*/status"))


def safe_drawing():
    """The safe screen. Sway also runs with no screen at all and calls that a success, so its running says nothing."""
    return through_x("sway") or connected() and holds("sway", "/dev/dri/card")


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


def boot_is_ours():
    """The start-up settings that are about to change are on the drive this system runs from."""
    drive = lambda path: os.path.dirname(os.path.realpath("/sys/dev/block/%d:%d" % (os.major(d := os.stat(path).st_dev), os.minor(d))))
    return drive("/") == drive("/boot")


def patience(least, uptime):
    """Slow is not broken: a PC that took long to get this far gets four times that long, up to 10 minutes.
    On a normal drive this stays short, so a really broken copy is left quickly."""
    return min(600, max(least, 4 * uptime))


def should_restart(checks, slot, env, person_logged_in):
    """Start the other copy now, but only if it is ready to be tried and nobody can lose open work."""
    other = {"A": "B", "B": "A"}.get(slot)
    ready = env.get(f"{other}_OK") == "1" and env.get(f"{other}_TRY") == "0"
    return ready and not (checks["screen"] and person_logged_in)


def main():
    up = time.monotonic()  # counts from the moment the PC started
    checks = {"screen": wait(shell_drawing, patience(120, up)), "ai_core": wait(core_answers, patience(180, up)), "ai_core_sealed": wait(core_sealed, 10),
              "firewall": "policy drop" in out("nft", "list", "chain", "inet", "troll_firewall", "input"), "own_drive": boot_is_ours()}
    good = all(checks.values())
    if good:
        good = subprocess.run(["rauc", "status", "mark-good"], capture_output=True, timeout=60).returncode == 0
        # GRUB does not read ext4's journal. Freezing for a moment settles the change where GRUB will find it.
        subprocess.run("fsfreeze -f /boot && fsfreeze -u /boot", shell=True, timeout=60)
    slot = "".join(re.findall(r"rauc\.slot=([AB])\b", open("/proc/cmdline").read()))
    line = "HX_TROLL_HEALTH:" + json.dumps({"pass": good, "slot": slot, "checks": checks})
    print(line)
    try:
        with open("/dev/ttyS0", "w") as tty:
            tty.write("\n" + line + "\n")
    except OSError:
        pass
    if not good and checks["own_drive"]:
        env = dict(r.split("=", 1) for r in out("grub-editenv", "/boot/grub/grubenv", "list").splitlines() if "=" in r)
        person = any(1000 <= int(u) < 60000 for u in os.listdir("/run/user") if u.isdigit())
        if should_restart(checks, slot, env, person):
            print("This copy did not start properly. Restarting into the other one.", flush=True)
            subprocess.run(["systemctl", "reboot"])
    raise SystemExit(0 if good else 1)


if __name__ == "__main__":
    main()

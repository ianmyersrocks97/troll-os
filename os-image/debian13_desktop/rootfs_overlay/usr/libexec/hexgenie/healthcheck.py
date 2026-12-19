#!/usr/bin/python3
"""HexGenie boot healthcheck. Pass: mark the booted slot good (clears <slot>_TRY in grubenv).
Fail: never marks good, prints a deterministic HX_HEALTH marker on /dev/ttyS0 and reboots, so GRUB
skips the untrusted slot on the next boot (its TRY flag stays set).
"""
import http.client
import json
import os
import socket
import subprocess
import sys
import time

READY, SOCK = "/run/hexgenie/coordinator.json", "/run/hexgenie/coordinator.sock"
SWAYSOCK = "/run/hexgenie/sway-ipc.sock"
INJECT = "/etc/hexgenie/inject-healthcheck-fail"
FAIL_HOOK = "/usr/libexec/hexgenie/test/on-health-fail"  # present only in test images
WAIT_S = 240
# RAUC `rauc-WARNING: Failed getting primary slot: grub backend: No bootable slot found in ORDER` is expected
# and non-fatal on a try-boot: grub.cfg sets <slot>_TRY=1 BEFORE boot, and r_boot_get_primary() accepts a slot
# only when <slot>_OK==1 && <slot>_TRY==0 across ORDER. Boot 1 (ORDER=A B, A_TRY=1, B_OK=0) and boot 3
# (ORDER=B A, A_TRY=1, B_OK=1 B_TRY=1) have no such slot, so any RAUC code path that asks for the primary slot
# while TRY is still set warns. We must NOT clear A_TRY early (that would weaken GRUB's TRY-before-boot
# fallback). `rauc status mark-good` does call that path; the D-Bus Mark("good","booted") method addresses the
# booted slot directly and is tried first (python3-gi is in the pinned lock; busctl/gdbus are not).
# Whether D-Bus Mark is warning-free is proven only by the next KVM boot; the CLI result is kept as fallback.
BENIGN_WARNING = "Failed getting primary slot: grub backend: No bootable slot found in ORDER"


def mounts():
    rows = {}
    for line in open("/proc/self/mounts"):
        dev, mnt, fstype, opts = line.split()[:4]
        rows[mnt] = (dev, fstype, opts.split(","))
    return rows


def booted_slot():
    for arg in open("/proc/cmdline").read().split():
        if arg.startswith("rauc.slot="):
            return arg.split("=", 1)[1]
    return None


def tcp_listeners():
    n = 0
    for path in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            for line in open(path).read().splitlines()[1:]:
                if line.split()[3] == "0A":
                    n += 1
        except FileNotFoundError:
            pass
    return n


def coordinator_health():
    info = json.load(open(READY))

    class U(http.client.HTTPConnection):
        def connect(self):
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(10)
            self.sock.connect(info["uds"])
    c = U("localhost", timeout=10)
    c.request("GET", "/api/health", headers={"Authorization": "Bearer " + info["token"]})
    r = c.getresponse()
    body = json.loads(r.read())
    return r.status == 200 and body.get("ok") is True and info["uds"] == SOCK


def pid_of(unit):
    out = subprocess.run(["systemctl", "show", "-p", "MainPID", "--value", unit], capture_output=True, text=True)
    return int(out.stdout.strip() or 0)


def apparmor_enforced(unit, profile):
    pid = pid_of(unit)
    if not pid:
        return False
    try:
        label = open(f"/proc/{pid}/attr/apparmor/current").read().strip()
    except FileNotFoundError:
        label = open(f"/proc/{pid}/attr/current").read().strip()
    loaded = open("/sys/kernel/security/apparmor/profiles").read()
    return label == f"{profile} (enforce)" and f"{profile} (enforce)" in loaded


def sway_bound():
    env = dict(os.environ, SWAYSOCK=SWAYSOCK)
    ver = subprocess.run(["swaymsg", "-t", "get_version"], env=env, capture_output=True, text=True, timeout=10)
    cfg = subprocess.run(["swaymsg", "-t", "get_config", "-r"], env=env, capture_output=True, text=True, timeout=10)
    text = json.loads(cfg.stdout or "{}").get("config", "") if cfg.returncode == 0 else ""
    return ver.returncode == 0 and "$mod+Escape exec /usr/libexec/hexgenie/hardware-stop.sh" in text \
        and "XF86Stop exec /usr/libexec/hexgenie/hardware-stop.sh" in text


def wait(pred, seconds):
    end = time.monotonic() + seconds
    while True:
        try:
            if pred():
                return True
        except Exception:
            pass
        if time.monotonic() > end:
            return False
        time.sleep(2)


def run_checks():
    m = mounts()
    none = ("", "", [])
    state = m.get("/var/lib/hexgenie", none)
    checks = {
        "root_ro": "ro" in m.get("/", none)[2],
        "state_rw": "rw" in state[2] and os.path.realpath(state[0])
        == os.path.realpath("/dev/disk/by-partlabel/HEXGENIE_STATE"),
        "no_inject_flag": not os.path.lexists(INJECT),
    }
    checks["coordinator_uds"] = wait(lambda: os.path.exists(READY) and coordinator_health(), WAIT_S)
    checks["apparmor_coordinator_enforce"] = wait(lambda: apparmor_enforced("hexgenie-coordinator.service",
                                                                            "hexgenie-coordinator"), 30)
    checks["apparmor_sway_enforce"] = wait(lambda: apparmor_enforced("hexgenie-sway.service", "hexgenie-sway"), 30)
    checks["tcp_listeners_zero"] = tcp_listeners() == 0
    checks["sway_stop_bound"] = wait(sway_bound, 60)
    return checks


def emit(obj):
    line = "HX_HEALTH:" + json.dumps(obj, sort_keys=True)
    print(line, flush=True)
    try:
        with open("/dev/ttyS0", "w") as tty:
            tty.write("\n" + line + "\n")
    except OSError:
        pass


def mark_good_dbus():
    """RAUC Installer.Mark("good", "booted") over the system bus -> (slot_name, message)."""
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    r = bus.call_sync("de.pengutronix.rauc", "/", "de.pengutronix.rauc.Installer", "Mark",
                      GLib.Variant("(ss)", ("good", "booted")), GLib.VariantType("(ss)"),
                      Gio.DBusCallFlags.NONE, 30000, None)
    return r.unpack()


def mark_good():
    try:
        name, msg = mark_good_dbus()
        return {"mark_good_rc": 0, "mark_good": f"dbus Mark good booted: {name}: {msg}"[-300:], "mark_good_via": "dbus"}
    except Exception as exc:  # no gi / bus / service yet: fall back to the CLI (same grubenv write)
        mg = subprocess.run(["rauc", "status", "mark-good"], capture_output=True, text=True, timeout=60)
        out = (mg.stdout + mg.stderr).strip()
        return {"mark_good_rc": mg.returncode, "mark_good": out[-300:], "mark_good_via": "cli",
                "mark_good_dbus_error": f"{type(exc).__name__}: {exc}"[:200],
                "mark_good_benign_warning": BENIGN_WARNING in out}


def main():
    slot = booted_slot()
    checks = run_checks()
    ok = all(checks.values())
    result = {"slot": slot, "checks": checks, "pass": ok}
    if ok:
        result.update(mark_good())
        result["pass"] = result["mark_good_rc"] == 0
        if result["pass"]:
            emit(result)
            return 0
    else:
        result["mark_good"] = "refused"
    result["action"] = "reboot-for-fallback"
    emit(result)
    if os.access(FAIL_HOOK, os.X_OK):
        subprocess.run([FAIL_HOOK, json.dumps(result)], timeout=180)
    subprocess.run(["systemctl", "--no-block", "reboot"])
    return 1


if __name__ == "__main__":
    sys.exit(main())

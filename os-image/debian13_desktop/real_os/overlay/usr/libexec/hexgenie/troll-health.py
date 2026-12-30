#!/usr/bin/python3 -IB
"""Approve this system copy only when a login or desktop is really drawing and the sealed AI core answers.
Being offline is not a failure: a dead router must never make the PC throw away a good update."""
import collections
import glob
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe


def out(*argv):
    return subprocess.run(argv, capture_output=True, text=True, timeout=30).stdout.strip()


def holding(name, device):
    """The programs of this name that have the device open."""
    for pid in out("pgrep", "-x", name).split():
        try:
            fds = os.listdir(f"/proc/{pid}/fd")
        except OSError:
            continue
        for f in fds:
            try:
                if os.readlink(f"/proc/{pid}/fd/{f}").startswith(device):
                    yield int(pid)
                    break
            except OSError:              # closed while we looked. The next one may be it
                continue


def holds(name, device):
    return any(True for _ in holding(name, device))


def shell_drawing():
    """Is there a desktop at all? For the watchdog, who asks all the time, also with the screen off or another console in front."""
    return holds("gnome-shell", "/dev/dri/card") or holds("Xorg", "/dev/fb0") and bool(out("pgrep", "-x", "gnome-shell"))


# ---- is there a picture? Only asked when a start is judged ----
def connected():
    """A screen is plugged in and on."""
    for path in glob.glob("/sys/class/drm/card*-*/status"):
        try:
            with open(path) as f:
                if f.read().strip() == "connected":
                    return True
        except OSError:
            continue
    return False


def unplugged():
    """The desktop runs on a graphics card and no screen is on. Nobody can see it, and no other start could change that."""
    return holds("gnome-shell", "/dev/dri/card") and not connected()


def started(pid):
    """Seconds since this program began."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - int(open(f"/proc/{pid}/stat").read().rpartition(")")[2].split()[19]) / os.sysconf("SC_CLK_TCK")


def words(pid, what):
    with open(f"/proc/{pid}/{what}", "rb") as f:
        return f.read().decode("utf-8", "replace").split("\0")


# A window that can be seen and covers most of the screen, on the X server that DISPLAY and XAUTHORITY name.
WINDOW = """
import sys
from ctypes import *
x = CDLL("libX11.so.6")
W, U = c_ulong, c_uint
class A(Structure):
    _fields_ = [("x", c_int), ("y", c_int), ("w", c_int), ("h", c_int), ("bw", c_int), ("depth", c_int), ("visual", c_void_p), ("root", W), ("cls", c_int), ("bg", c_int), ("wg", c_int),
                ("store", c_int), ("planes", W), ("pixel", W), ("under", c_int), ("cmap", W), ("inst", c_int), ("map", c_int), ("all", c_long), ("your", c_long), ("no", c_long), ("over", c_int), ("screen", c_void_p)]
x.XOpenDisplay.restype = c_void_p; x.XDefaultRootWindow.restype = W; x.XDefaultRootWindow.argtypes = [c_void_p]
x.XGetWindowAttributes.argtypes = [c_void_p, W, POINTER(A)]
x.XQueryTree.argtypes = [c_void_p, W, POINTER(W), POINTER(W), POINTER(POINTER(W)), POINTER(U)]
d = x.XOpenDisplay(None)
if not d: sys.exit(2)
def look(w):
    a = A(); x.XGetWindowAttributes(d, w, byref(a)); return a
root = x.XDefaultRootWindow(d); full = look(root)
r, p, kids, n = W(), W(), POINTER(W)(), U()
x.XQueryTree(d, root, byref(r), byref(p), byref(kids), byref(n))
wins = list(kids[:n.value])
try:                                    # where a desktop that composes everything draws. It is in no list of windows
    c = CDLL("libXcomposite.so.1"); c.XCompositeGetOverlayWindow.restype = W; c.XCompositeGetOverlayWindow.argtypes = [c_void_p, W]
    over = c.XCompositeGetOverlayWindow(d, root)
    x.XQueryTree(d, over, byref(r), byref(p), byref(kids), byref(n)); wins += kids[:n.value]
except (OSError, AttributeError): pass
seen = [a for a in map(look, wins) if a.map == 2 and a.cls == 1 and a.w * a.h * 2 > full.w * full.h]
sys.exit(0 if seen else 1)
"""


def window(display, key):
    return subprocess.run([sys.executable, "-I", "-c", WINDOW], env={"DISPLAY": display, "XAUTHORITY": key, "PATH": "/usr/bin"}, timeout=20,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def one_colour(fb="/dev/fb0", at="/sys/class/graphics/fb0"):
    """Every eighth line of the picture itself. A mouse pointer on an empty screen is no picture either."""
    def of(name):
        with open(f"{at}/{name}") as f:
            return f.read().strip()
    (width, height), deep, line = map(int, of("virtual_size").split(",")), int(of("bits_per_pixel")) // 8, int(of("stride"))
    seen = collections.Counter()
    with open(fb, "rb", buffering=0) as f:
        for y in range(0, height, 8):
            row = os.pread(f.fileno(), width * deep, y * line)
            seen.update(row[i:i + min(deep, 3)] for i in range(0, len(row), deep))
    return not seen or seen.most_common(1)[0][1] > sum(seen.values()) * 0.999


def through_x(name, owner, display=None, key=None):
    """This program draws on the firmware's picture, and that can be seen: an X server of this account has /dev/fb0 and its console
    is in front, the program is on that same server and has lasted (what cannot use its X server ends at once and is started
    again and again), a window is up, and there is more than one colour."""
    front = open("/sys/class/tty/tty0/active").read().strip().replace("tty", "vt")
    for x in holding("Xorg", "/dev/fb0"):
        argv = words(x, "cmdline")
        if os.stat(f"/proc/{x}").st_uid != owner or front not in argv or "-auth" not in argv:
            continue
        for pid in map(int, out("pgrep", "-x", "-U", str(owner), name).split()):
            env = dict(w.split("=", 1) for w in words(pid, "environ") if "=" in w)
            if started(pid) >= 10 and (key or env.get("XAUTHORITY")) == argv[argv.index("-auth") + 1]:
                return window(display or env.get("DISPLAY", ""), key or env["XAUTHORITY"]) and not one_colour()
    return False


def shell_shown():
    """The login screen or a desktop can be seen. The basic screen has no graphics card and draws through X (troll-graphics.py)."""
    if holds("gnome-shell", "/dev/dri/card"):
        return connected()
    row = safe.seat()
    return row.get("Type") == "x11" and row.get("Active") == "yes" and through_x("gnome-shell", int(row["User"]))


def safe_shown():
    """The safe screen. Sway also runs with no screen at all and calls that a success, so its running says nothing."""
    if holds("sway", "/dev/dri/card"):
        return connected()
    at = "/run/troll-screen"
    return through_x("sway", os.stat(at).st_uid, f"unix:{at}/x/X0", at + "/key")


def people():
    """Somebody logged in by hand: "screen" when that was at the login screen, which they must have seen, "text" for anything else.
    None: nobody, or only the automatic login."""
    code, names = safe.run("loginctl", "list-sessions", "--no-legend", timeout=10)
    if code:                             # logind does not answer: any open account may be a person
        return "text" if any(1000 <= int(u) < 60000 for u in os.listdir("/run/user") if u.isdigit()) else None
    found = None
    for name in [r.split()[0] for r in names.splitlines() if r.split()]:
        row = dict(r.split("=", 1) for r in safe.run("loginctl", "show-session", name, "-p", "Class", "-p", "Service", "-p", "Type", timeout=10)[1].splitlines() if "=" in r)
        if row.get("Class") != "user" or row.get("Service") == "gdm-autologin":
            continue
        if row.get("Service", "").startswith("gdm") and row.get("Type") in ("x11", "wayland"):
            return "screen"
        found = "text"
    return found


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


def other_ready(slot, env):
    """The other copy is approved and not tried yet."""
    other = {"A": "B", "B": "A"}.get(slot)
    return env.get(f"{other}_OK") == "1" and env.get(f"{other}_TRY") == "0"


def should_restart(slot, env, person):
    """Start the other copy now, but only if it is ready to be tried and nobody can lose open work, whatever a check says. With no
    screen switched on the other copy cannot show more."""
    return other_ready(slot, env) and not person and not unplugged()


def main():
    up = time.monotonic()  # counts from the moment the PC started
    checks = {"screen": wait(shell_shown, patience(120, up)) or people() == "screen", "ai_core": wait(core_answers, patience(180, up)), "ai_core_sealed": wait(core_sealed, 10),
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
        if should_restart(slot, env, people()):
            print("This copy did not start properly. Restarting into the other one.", flush=True)
            subprocess.run(["systemctl", "reboot"])
    raise SystemExit(0 if good else 1)


if __name__ == "__main__":
    main()

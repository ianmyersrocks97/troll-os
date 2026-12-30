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


def opened(name, device):
    """(program, device file) for every device file of this kind that a program of this name has open."""
    for pid in out("pgrep", "-x", name).split():
        try:
            fds = os.listdir(f"/proc/{pid}/fd")
        except OSError:
            continue
        for f in fds:
            try:
                at = os.readlink(f"/proc/{pid}/fd/{f}")
            except OSError:              # closed while we looked. The next one may be it
                continue
            if at.startswith(device):
                yield int(pid), at


def holding(name, device):
    """The programs of this name that have the device open."""
    return list(dict.fromkeys(pid for pid, _ in opened(name, device)))


def holds(name, device):
    return bool(holding(name, device))


def shell_drawing():
    """Is there a desktop at all? For the watchdog, who asks all the time, also with the screen off or another console in front."""
    return holds("gnome-shell", "/dev/dri/card") or holds("Xorg", "/dev/fb0") and bool(out("pgrep", "-x", "gnome-shell"))


# ---- is there a picture? Only asked when a start is judged ----
PICTURE = "/run/troll-safety/picture.json"       # what troll-graphics.py found. One answer for the whole start


def connectors(card="card*", at="/sys/class/drm"):
    """What the driver says about each place on this card where a screen can be plugged in."""
    rows = []
    for path in sorted(glob.glob(f"{at}/{card}-*/status")):
        row = {"name": path.split("/")[-2]}
        for what in ("status", "enabled", "dpms"):
            try:
                with open(os.path.join(os.path.dirname(path), what)) as f:
                    row[what] = f.read().strip()
            except OSError:
                row[what] = None
        rows.append(row)
    return rows


def connected(card="card*"):
    """A screen is plugged in and on. None: there is nowhere to plug one in, so no graphics driver runs."""
    rows = connectors(card)
    return any(r["status"] == "connected" for r in rows) if rows else None


def on_card(name, owner=None):
    """This program (of this account) has a graphics card open, and a screen is plugged into that same card.
    This is where it ends, on purpose. A desktop that has the card and shows only black passes. "enabled" and "dpms" would say more, but
    nobody has seen what the NVIDIA driver answers there, and a wrong no would take a good version away from a healthy PC. So they
    are only written to the log (troll-graphics.py). The person's way out of a black desktop is the start menu."""
    for pid, device in opened(name, "/dev/dri/card"):
        try:
            if (owner is None or os.stat(f"/proc/{pid}").st_uid == owner) and connected(os.path.basename(device)):
                return True
        except OSError:                  # it ended while we looked
            continue
    return False


GRAPHICAL = ("x11", "wayland")
GRACE = 30          # seconds a screen gets to draw again after the monitor or the console came back


def covered():
    """The program behind a text console, or None. Somebody switched to that console, and a login screen, desktop or safe screen
    that lasts is alive behind it. It cannot be judged from there. With nothing alive behind it, a text console in front means that nothing draws."""
    try:
        row = safe.seat()
        if row.get("Active") == "yes" and row.get("Type") in GRAPHICAL:
            return None
        lasts = lambda name, owner: next((p for p in out("pgrep", "-x", "-U", str(owner), name).split() if started(int(p)) >= 10), None)
        front = open("/sys/class/tty/tty0/active").read().strip().replace("tty", "vt")
        servers = holding("Xorg", "/dev/fb0")
        if any(front in words(x, "cmdline") for x in servers):
            return None
        for x in servers:                # the safe screen is no session of logind
            if pid := lasts("sway", os.stat(f"/proc/{x}").st_uid):
                return pid
        for name in [r.split()[0] for r in safe.run("loginctl", "list-sessions", "--no-legend", timeout=10)[1].splitlines() if r.split()]:
            text = safe.run("loginctl", "show-session", name, "-p", "User", "-p", "Type", "-p", "Seat", "-p", "State", timeout=10)[1]
            row = dict(r.split("=", 1) for r in text.splitlines() if "=" in r)
            if row.get("Type") in GRAPHICAL and row.get("Seat") == "seat0" and row.get("State") == "online" and (pid := lasts("gnome-shell", row["User"])):
                return pid
    except Exception:                    # something ended while we looked
        pass
    return None


def picture(shown, seconds):
    """yes: it was seen once, and that stays so for this start. no: it was not, although it could have been seen all the time at the
    end. unknown: no monitor was connected or a text console was in front, at the end or just before it, so nobody can tell."""
    hidden, behind = [float("-inf")], set()
    def look_first():
        if pid := covered():
            behind.add(pid)              # the login screen and then the desktop. A third one means that they fail and start again
        if connected() is False or pid and len(behind) <= 2:
            hidden[0] = time.monotonic()
    def look():
        look_first()
        return shown()
    if wait(look, seconds):
        return "yes"
    look_first()
    return "unknown" if time.monotonic() - hidden[0] < GRACE else "no"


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


def one_colour(fb="/dev/fb0", at="/sys/class/graphics/fb0", pointer=128):
    """Every eighth line of the picture itself. A mouse pointer on an empty screen is no picture either, so what is not the background
    must not all fit into one small square. How much of it there is does not matter: a login screen on a very large screen is
    nearly empty, but it has the clock at the top and the names in the middle."""
    def of(name):
        with open(f"{at}/{name}") as f:
            return f.read().strip()
    (width, height), deep, line = map(int, of("virtual_size").split(",")), int(of("bits_per_pixel")) // 8, int(of("stride"))
    seen, rows = collections.Counter(), []
    with open(fb, "rb", buffering=0) as f:
        for y in range(0, height, 8):
            row = os.pread(f.fileno(), width * deep, y * line)
            rows.append([row[i:i + min(deep, 3)] for i in range(0, len(row), deep)])
            seen.update(rows[-1])
    if not seen:
        return True
    ground = seen.most_common(1)[0][0]
    at = [(x, y * 8) for y, row in enumerate(rows) for x, colour in enumerate(row) if colour != ground]
    return not at or all(max(v) - min(v) < pointer for v in zip(*at))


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
    row = safe.seat()                    # the login screen or a person, whoever is in front
    if row.get("Active") != "yes" or row.get("Type") not in GRAPHICAL:
        return False
    owner = int(row["User"])
    return on_card("gnome-shell", owner) or row.get("Type") == "x11" and through_x("gnome-shell", owner)


def safe_shown():
    """The safe screen. Sway also runs with no screen at all and calls that a success, so its running says nothing."""
    if on_card("sway"):
        return True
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
    """The start menu would take the other copy (grub.cfg): approved, not tried yet, and not given up on."""
    other = {"A": "B", "B": "A"}.get(slot)
    return env.get(f"{other}_OK") == "1" and env.get(f"{other}_TRY") == "0" and env.get(f"HX_PRE_{other}") != "xxx"


def should_restart(slot, env, person):
    """Start the other copy now, but only if it is ready to be tried and nobody can lose open work, whatever a check says."""
    return other_ready(slot, env) and not person


def verdict(checks):
    """good, bad, or later: all is well, only nobody could see the screen (picture()). That blames nothing and approves nothing: the next start
    tries this same version again."""
    if not all(v for k, v in checks.items() if k != "screen"):
        return "bad"
    return {"yes": "good", "unknown": "later"}.get(checks["screen"], "bad")


def main():
    up = time.monotonic()  # counts from the moment the PC started
    # troll-graphics.py has just decided it. Only when it could not is it asked here. Who logged in at the login screen has seen it.
    screen = safe.load(PICTURE).get("picture") or picture(shell_shown, patience(120, up))
    if screen != "yes" and people() == "screen":
        screen = "yes"
    checks = {"screen": screen, "ai_core": wait(core_answers, patience(180, up)), "ai_core_sealed": wait(core_sealed, 10),
              "firewall": "policy drop" in out("nft", "list", "chain", "inet", "troll_firewall", "input"), "own_drive": boot_is_ours()}
    found = verdict(checks)
    good = found == "good"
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
    if found == "later":
        print("No monitor was connected or a text console was in front, so this version is not judged. The next start tries it again.", flush=True)
        safe.set_grub_env(f"{slot}_TRY=0")
    elif not good and checks["own_drive"]:
        env = dict(r.split("=", 1) for r in out("grub-editenv", "/boot/grub/grubenv", "list").splitlines() if "=" in r)
        if should_restart(slot, env, people()):
            print("This copy did not start properly. Restarting into the other one.", flush=True)
            subprocess.run(["systemctl", "reboot"])
    raise SystemExit(0 if good else 1)


if __name__ == "__main__":
    main()

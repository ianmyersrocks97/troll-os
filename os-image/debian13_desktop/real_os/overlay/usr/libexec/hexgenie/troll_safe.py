"""What the safety services share: who is asking, who is at the screen, small files that survive a power cut, plain facts.
Runs as root. Everything another account can write is read as data, with a limit, and never followed as a link."""
import contextlib
import fcntl
import importlib.util
import json
import os
import pwd
import re
import select
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import troll_owner

STATE = troll_owner.HOME                       # /var/lib/troll-os: root writes, everyone may read what is not secret
CORE_BACK = 180                                   # seconds. By then the AI core works again after STOP, or it does not come back
LATCH = STATE / "STOP"                         # troll-ai.slice refuses to start while this exists
CORE_LATCH = Path("/var/lib/hexgenie/STOP")    # the AI core's own durable mark (scaffold/coordinator/native_stop.py)
CORE_PENDING = Path("/var/lib/hexgenie/coordinator/stop_pending.json")   # there while the core is in the middle of a STOP
CORE_NOW = Path("/run/hexgenie/STOP")          # the core could not write its mark on the drive (native_stop.py)
CORE_CLEARING = Path("/run/hexgenie/STOP.clearing")   # the core took its mark away and is not done with the clear yet. Not a STOP
KEYS_NOW = Path("/run/troll-stop-keys/STOP")   # the STOP keys were pressed, and the STOP service has not said yet that all is done (troll-stop-keys.py)
MARKS = (LATCH, CORE_LATCH, CORE_PENDING, CORE_NOW, KEYS_NOW)     # any one of them: STOP is on. Also in troll_apps.py, the units and kiosk_contract.py
EVENTS = STATE / "events.jsonl"
EVENTS_MAX = 256 << 10
SO_PEERPIDFD = 77


def part(name):
    """One of the other programs here as a module. Their names have a dash."""
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), HERE / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(*argv, timeout=20, stop=None, **kw):
    """(exit code, what it printed). A tool that is missing or hangs is a failure like any other, never an exception. stop(): it is
    asked twice a second, and a yes ends the tool."""
    if stop:
        return _run_until(stop, [str(a) for a in argv], time.monotonic() + timeout, **kw)
    try:
        p = subprocess.run([str(a) for a in argv], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                           timeout=timeout, **({"stdin": subprocess.DEVNULL} if "input" not in kw else {}), **kw)
        return p.returncode, p.stdout.strip()
    except subprocess.TimeoutExpired:
        return 124, "took too long"
    except OSError as exc:
        return 127, type(exc).__name__


def _run_until(stop, argv, end, input=None, stdin=subprocess.DEVNULL):
    said = input
    try:
        p = subprocess.Popen(argv, stdin=stdin if said is None else subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, errors="replace")
    except OSError as exc:
        return 127, type(exc).__name__
    while True:
        try:
            text = p.communicate(said, timeout=0.5)[0]
            return p.returncode, text.strip()
        except subprocess.TimeoutExpired:
            said = None
        if stop() or time.monotonic() > end:
            p.kill()
            return 124, "took too long"


def tell(line, to=None):
    """For the log and the serial line. to: where the log is, when standard output is a person's screen."""
    print(line, file=to, flush=True)
    try:
        with open("/dev/ttyS0", "w") as tty:
            tty.write("\n" + line + "\n")
    except OSError:
        pass


def save(path, row, mode=0o644):
    path = Path(path)
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    troll_owner.write(path, json.dumps(row, sort_keys=True), mode)


class InUse(Exception):
    """Another job here has it."""


LOCKS = Path("/run/troll-safety/locks")        # root only. A lock matters for as long as its program lives, so /run is enough


@contextlib.contextmanager
def only_one(name, wait=30):
    """One job at a time, whichever program it is in. The kernel lets go when that program ends, however it ends."""
    LOCKS.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, end = os.open(LOCKS / name, os.O_RDWR | os.O_CREAT, 0o600), time.monotonic() + wait
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    raise InUse(name) from None
                time.sleep(0.1)
        yield fd                               # a helper program that must not outlive the lock gets this too
    finally:
        os.close(fd)


def load(path, limit=1 << 20):
    """The saved row, or {} when there is none or it is damaged."""
    try:
        with open(path, "rb", opener=lambda p, f: os.open(p, f | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))) as f:
            row = json.loads(f.read(limit))
        return row if isinstance(row, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def note(kind, about, home=None, **facts):
    """One line for the page "What went wrong": a fixed word, a part of the system, numbers. Never text from a program or
    a person, because a log line can hold a file name or a sentence. Keeps the newest half when the file is full."""
    path = (home or STATE) / EVENTS.name
    for v in (kind, about, *facts.values()):
        if not isinstance(v, (int, float)) and not re.fullmatch(r"[A-Za-z0-9._:@ -]{0,80}", str(v)):
            raise ValueError("not a fact")
    if os.path.exists(path) and path.stat().st_size > EVENTS_MAX:      # ponytail: a line that comes at this very moment is lost
        troll_owner.write(path, path.read_bytes()[-EVENTS_MAX // 2:].partition(b"\n")[2].decode("utf-8", "replace"))
    line = json.dumps({"at": int(time.time()), "kind": kind, "about": about, **facts}).encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o644)      # appended: two at once are two lines
    try:
        os.fchmod(fd, 0o644)
        os.write(fd, b"\n" + line + b"\n")                           # the first newline ends a line a power cut left half
        os.fsync(fd)
    finally:
        os.close(fd)


def notes(home=None):
    rows = []
    try:
        for line in ((home or STATE) / EVENTS.name).read_text("utf-8", "replace").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and {"at", "kind", "about"} <= row.keys():
                rows.append(row)
    except OSError:
        pass
    return rows


# ---- who is asking ------------------------------------------------------------------------------------------------
def seat():
    """logind's facts about the session in front on this PC's own screen, or {}."""
    code, name = run("loginctl", "show-seat", "seat0", "-p", "ActiveSession", "--value", timeout=5)
    if code or not name:
        return {}
    code, text = run("loginctl", "show-session", name, *[x for p in ("Id", "User", "Class", "Type", "Remote", "Active", "LockedHint")
                                                         for x in ("-p", p)], timeout=5)
    return dict(r.split("=", 1) for r in text.splitlines() if "=" in r) if not code else {}


def at_the_screen(row, uid):
    """This account's own session is in front, on this PC's screen or text console, and not locked."""
    return (uid is not None and row.get("User") == str(uid) and row.get("Class") == "user" and row.get("Remote") == "no"
            and row.get("Active") == "yes" and row.get("LockedHint") == "no" and row.get("Type") in ("wayland", "x11", "tty"))


def logins(uid):
    """[(id, the first program of it)] of everything this account is logged in to, on any screen or from outside. What logind does
    not tell counts as one more login, so doubt never looks like certainty. [] when it says nothing at all."""
    code, names = run("loginctl", "show-user", uid, "-p", "Sessions", "--value", timeout=5)
    out = []
    for name in names.split() if not code else ():
        code, text = run("loginctl", "show-session", name, "-p", "Class", "-p", "Leader", timeout=5)
        row = dict(r.split("=", 1) for r in text.splitlines() if "=" in r) if not code else {}
        if not row.get("Class", "").startswith("manager"):                 # systemd --user itself, which all logins share
            out.append((name, row.get("Leader")))
    return out


def born(pid):
    """When a process began, on the kernel's clock. With the number of the process this is one process and no other."""
    return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]


def now():
    """The clock that born() is about. It goes on while the PC sleeps, and nobody can set it."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def older(group, since):
    """Something in this control group began before that moment. What cannot be looked at counts as older."""
    try:
        with open(group + "/cgroup.procs") as f:
            for pid in f.read().split():
                try:
                    if int(born(pid)) / os.sysconf("SC_CLK_TCK") < since:
                        return True
                except (FileNotFoundError, ProcessLookupError):      # it has just ended
                    pass
    except FileNotFoundError:
        return False
    except (OSError, ValueError, IndexError):
        return True
    return False


INSTALLING = Path("/run/troll-stop/installing")      # from before RAUC is told to write an update until its writer is known to be gone


def owner_uid():
    try:
        one = troll_owner.owner()
        return one["uid"] if one and troll_owner.is_owner(one["uid"], troll_owner.now()) else None
    except OSError:
        return None


def which(path):
    """Which file this is, as two numbers. A mark that was taken away and made again is another one. (0, 0): there is none. (1, 1): it
    cannot be read, and that counts as there."""
    try:
        s = os.lstat(path)
        return s.st_ino, s.st_ctime_ns
    except (FileNotFoundError, NotADirectoryError):
        return 0, 0
    except OSError:
        return 1, 1


def there(path):
    return which(path) != (0, 0)


class Peer:
    """The program at the other end of a socket, as the kernel knows it."""

    def __init__(self, line):
        self.pid, self.uid, _ = struct.unpack("3i", line.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        self.session = None                    # the login this program belongs to, once that is known for certain
        self.fd = line.getsockopt(socket.SOL_SOCKET, SO_PEERPIDFD)   # OSError: it is already gone
        try:
            self.born = born(self.pid)
            self.group = Path(f"/proc/{self.pid}/cgroup").read_text()
            import signal
            try:
                signal.pidfd_send_signal(self.fd, 0)   # still the same process, so the two lines above were about it
            except PermissionError:
                pass                           # it is there and belongs to another account. One that is gone is another error
        except BaseException:
            os.close(self.fd)
            raise

    def close(self):
        os.close(self.fd)

    def login(self):
        """The login session this very program belongs to, or None when that cannot be said. Never a guess from what is in front.
        The kernel's control group says it: session-N.scope is one login. The account cannot make or enter such a group, only
        groups below its own user@.service. Programs in there, such as Trollie's window, serve every login of the account: they
        belong to one only while there is just one, and when they began after it did."""
        path = next((r[3:] for r in self.group.splitlines() if r.startswith("0::")), "")
        first, _, rest = path.removeprefix(f"/user.slice/user-{self.uid}.slice/").partition("/")
        if first == path.partition("/")[0]:
            return None                        # not below this account's own part of the tree
        scope = re.fullmatch(r"session-([A-Za-z0-9_-]{1,64})\.scope", first)
        if scope:
            return scope[1]
        if first != f"user@{self.uid}.service" or not rest:
            return None
        all_ = logins(self.uid)
        try:
            return all_[0][0] if len(all_) == 1 and int(born(int(all_[0][1]))) <= int(self.born) else None
        except (OSError, ValueError, TypeError, IndexError):
            return None

    def is_owner_here(self, certain=False):
        """certain: it is also known which login asks, and that one is in front. Every yes with a password needs that. A program that
        has ended asks for nothing any more, also one whose number is still there."""
        if select.select([self.fd], [], [], 0)[0]:
            return False
        row = seat()
        if self.uid != owner_uid() or not at_the_screen(row, self.uid) or "troll-help" in self.group:
            return False
        mine = self.login()
        if mine is None:
            return not certain
        if mine != row.get("Id") or self.session not in (None, mine):
            return False
        self.session = mine
        return True

    def password(self, action, **details):
        """The system's own window asks the owner for their password. The names in it come from here, not from the caller."""
        if not self.is_owner_here(certain=True):
            return False
        more = [x for k, v in details.items() for x in ("--detail", k, str(v)[:200])]
        code, _ = run("pkcheck", "--action-id", "online.mominc.troll-safety." + action, "--process",
                      f"{self.pid},{self.born},{self.uid}", "--allow-user-interaction", *more, timeout=170)
        return code == 0 and self.is_owner_here(certain=True)   # typing takes a while; they must still be there


# ---- is the PC doing something that must not stutter ---------------------------------------------------------------
def running(*names):
    for p in Path("/proc").glob("[0-9]*/comm"):
        try:
            if p.read_text().strip() in names:
                return True
        except OSError:
            continue
    return False


def desktop(uid=None):
    """What the owner's desktop last said about itself (extension troll-safety), or {} when that is not from now."""
    uid = owner_uid() if uid is None else uid
    row = load(f"/run/user/{uid}/troll-desktop.json", 4096) if uid is not None else {}
    at = row.get("at")
    return row if isinstance(at, (int, float)) and 0 <= time.clock_gettime(time.CLOCK_BOOTTIME) - at < 60 else {}


def busy():
    """Why background work must wait now, or None."""
    if running("obs", "obs-studio"):
        return "OBS is open"
    if desktop().get("full") is True:
        return "a game or another full-screen app is open"
    return None


def stopped():
    return any(os.path.lexists(p) for p in (CORE_NOW, KEYS_NOW)) or troll_owner.there(MARKS)      # in memory first: the drive may be dead


def ask_stop(word, keep=False, path="/run/troll-stop/sock"):
    """One word to the STOP service. {} when it does not answer. keep: also the open line, which holds a yes (troll-stop.py)."""
    line = socket.socket(socket.AF_UNIX)
    try:
        line.settimeout(10)
        line.connect(path)
        line.sendall(word.encode() + b"\n")
        row = json.loads(line.recv(4096))
    except (OSError, ValueError):
        row = {}
    if keep:
        return row, line
    line.close()
    return row


def no_stop_since(asked):
    """STOP is off, and it was off all the time since the STOP service gave this number. No answer is a no."""
    row = ask_stop("state")
    return bool(asked) and row.get("id") == asked and row.get("stopped") is False


def core_token():
    """The core's own address book entry. The address is fixed here: the file only supplies the token."""
    token = load("/run/hexgenie/coordinator.json", 65536).get("token")
    if not isinstance(token, str) or not re.fullmatch(r"[\x21-\x7e]{8,512}", token):
        raise OSError("the AI core has not said how to reach it")
    return token


def core(method, path, body=None, timeout=5, headers=()):
    """(status, reply) from the AI core. Any trouble, silence included, is an OSError or ValueError."""
    import http.client
    line = http.client.HTTPConnection("localhost", timeout=timeout)
    line.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        line.sock.settimeout(timeout)
        line.sock.connect("/run/hexgenie/coordinator.sock")
        line.request(method, path, body=body, headers={"Authorization": "Bearer " + core_token(), "Content-Type": "application/json", **dict(headers)})
        got = line.getresponse()
        return got.status, json.loads(got.read(8 << 20))
    except http.client.HTTPException as exc:
        raise OSError(type(exc).__name__) from None
    finally:
        line.close()


# ---- words on the desktop ------------------------------------------------------------------------------------------
NOTICES = Path("/run/troll-safety/notices")    # the desktop's own extension (troll-safety) shows what is in here


def notice(name, title=None, text="", **more):
    """Show a message until it is taken away again with notice(name). It is there for whoever is at the screen."""
    path = NOTICES / (name + ".json")
    if title is None:
        path.unlink(missing_ok=True)
    else:
        save(path, {"title": title, "text": text, **more})


# ---- the start-up menu's memory ------------------------------------------------------------------------------------
def slot():
    found = re.search(r"\brauc\.slot=([AB])\b", Path("/proc/cmdline").read_text())
    return found[1] if found else None


def grub_env():
    return part("troll-spare").read_env()


def set_grub_env(*pairs):
    """Only on the drive this system runs from, and settled so that GRUB, which cannot read ext4's journal, finds it."""
    spare = part("troll-spare")
    spare.one_drive([os.stat("/").st_dev, os.stat("/boot").st_dev])
    spare.set_env(*pairs)
    run("sh", "-c", "fsfreeze -f /boot && fsfreeze -u /boot", timeout=60)

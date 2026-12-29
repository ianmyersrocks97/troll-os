#!/usr/bin/python3 -IB
"""STOP, as a service of its own. It needs neither Trollie, nor GNOME, nor an answer from the AI core.

  stop    from the STOP keys, the AI core or root. What is running is ended at once, because writing can hang on a broken drive.
          Then it is written down, twice, so it outlives a power cut:
            /var/lib/troll-os/STOP   root's own. troll-ai.slice does not start while it exists.
            /var/lib/hexgenie/STOP   the AI core's. The core refuses all work while it exists (native_stop.py).
          Then troll-ai.slice is ended as a whole (downloads, models, backups, updates, remote help), and the core is
          told to stop its jobs. A core that does not confirm that within seconds is ended and started again.
          "durable" in the answer: both marks are on the drive. One that could not be written is tried again and again.
          "ended": what was running in the slice when this word came is gone. Whoever asked counts on nothing less.
  permit ID SESSION   only from troll-safety.py, right after the owner typed their password in that login session. It is for the
          STOP with this ID, once, for a minute, and it ends when that program hangs up, when the screen is locked, when another
          session comes to the front, and with the next STOP. While it lasts the
          core may take its own mark away. If the mark goes away without it, it is put back: the core cannot free itself.
          The safe screen has nobody to ask, so STOP stays on there. It never keeps anybody from logging in as usual.
  state   what is going on, for the tests and the Safety page.

When this service is missing or hangs, troll-stop-fallback.py ends the slice as soon as one of the marks is there, and the core too
if it does not confirm in time.

Nothing else is ever ended here: the person's own apps and OBS are not in the slice."""
import errno
import fcntl
import json
import os
import pwd
import select
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe
import troll_owner

SLICE = "/sys/fs/cgroup/troll.slice/troll-ai.slice"
CORE = "hexgenie-coordinator.service"
CORE_GROUP = "/sys/fs/cgroup/system.slice/" + CORE
UPDATE, RAUC = SLICE + "/troll-update.service", "/sys/fs/cgroup/system.slice/rauc.service"   # RAUC writes the update, but D-Bus starts it
CLEAR_SECONDS, TELL_SECONDS, ROOT = 60, 5, 0
MAX_LINES = 16


def alive(group):
    """Some process is still in this control group or below it."""
    try:
        with open(group + "/cgroup.events") as f:
            return "populated 1" in f.read()
    except FileNotFoundError:
        return False
    except OSError:                              # not known is not gone
        return True


def kill(group):
    """The kernel ends everything in the group in one step. It needs no cooperation, also not from systemd."""
    try:
        with open(group + "/cgroup.kill", "w") as f:
            f.write("1")
    except OSError as exc:
        if exc.errno != errno.ENOENT:
            print("could not end", group, exc.strerror, flush=True)


class Pc:
    """What STOP does to the real system."""

    def kill_ai(self):
        if alive(UPDATE):
            kill(RAUC)
        kill(SLICE)

    def end_ai(self):
        self.kill_ai()
        safe.run("systemctl", "stop", "--no-block", "troll-ai.slice", timeout=5)   # also stops what would start again

    def ai_alive(self):
        return alive(SLICE)

    def tell_core(self):
        """In a program of its own, because the core asks this service in turn, and that question must be answered meanwhile."""
        return subprocess.Popen([os.path.abspath(__file__), "tell-core"], stdin=subprocess.DEVNULL)

    def restart_core(self):
        kill(CORE_GROUP)
        safe.run("systemctl", "restart", "--no-block", CORE, timeout=5)

    def start_ai(self):
        safe.run("systemctl", "start", "--no-block", "troll-ai.target", timeout=5)

    def owner_here(self, session):
        row = safe.seat()
        return bool(session) and row.get("Id") == session and safe.at_the_screen(row, safe.owner_uid())

    def mark_core(self, only_if_missing=False):
        """As the core's own account, exactly like hardware-stop.sh: the folder belongs to the core, so root writes nothing there."""
        who, path = pwd.getpwnam("hexgenie"), str(safe.CORE_LATCH)
        os.setegid(who.pw_gid); os.seteuid(who.pw_uid)
        try:
            if only_if_missing and os.path.lexists(path):
                sync(path); sync(os.path.dirname(path))     # that it is there does not say that it is on the drive
                return
            tmp = f"{path}.{os.urandom(10).hex()}"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            try:
                try:
                    os.write(fd, time.strftime("%Y-%m-%dT%H:%M:%SZ\n", time.gmtime()).encode())
                except OSError:
                    pass   # a full drive: an empty mark counts too
                os.fsync(fd)
            finally:
                os.close(fd)
            guard = os.open(path + ".guard", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            try:
                for _ in range(50):          # the core holds this only for one rename
                    try:
                        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        time.sleep(0.001)
                os.replace(tmp, path)        # STOP wins, with or without the lock
            finally:
                os.close(guard)
            sync(os.path.dirname(path))
        finally:
            os.seteuid(0); os.setegid(0)


def sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Stop:
    def __init__(self, pc, latch=safe.LATCH, core_latch=safe.CORE_LATCH, pending=safe.CORE_PENDING, clock=time.monotonic, keyed=safe.KEYS_NOW, core_now=safe.CORE_NOW):
        self.pc, self.latch, self.core_latch, self.pending, self.clock, self.keyed = pc, latch, core_latch, pending, clock, keyed
        self.may_clear, self.holder, self.session, self.last, self.id = 0, None, None, None, os.urandom(8).hex()
        self.core_now = core_now                 # the core is at its own STOP, or could not write it down
        self.telling = None                      # (the program that is telling the core, until when)

    def mark(self, only_if_missing=False):
        """Both marks. Returns what did not work."""
        problems = []
        for name, write in (("own", self._write), ("core", lambda: self.pc.mark_core(only_if_missing=only_if_missing))):
            try:
                write()
            except (OSError, KeyError) as exc:   # a broken drive must not keep the next step from happening
                problems.append(f"{name} mark: {type(exc).__name__}")
        return problems

    def press(self, by, tell_core=True):
        self.revoke()
        self.id = os.urandom(8).hex()            # an older yes was not for this STOP
        self.pc.kill_ai()                        # first of all, and it waits for nothing: the drive may hang
        problems = self.mark(only_if_missing=not tell_core)
        self.pc.end_ai()
        self.last = {"by": by, "core": "stopped", "problems": problems}
        if self.telling or tell_core:            # one word at a time is enough: nothing can clear STOP before it was answered
            self.last["core"] = "asked"
        if tell_core and not self.telling:
            try:
                self.telling = self.pc.tell_core(), self.clock() + TELL_SECONDS
            except OSError:
                self.pc.restart_core()
                self.last["core"] = "restarted"
        for _ in range(20):                      # the kernel needs a moment
            if not self.pc.ai_alive():
                break
            time.sleep(0.05)
        safe.tell("HX_TROLL_STOP:" + json.dumps(self.last))

    def told(self):
        """Looks after the word to the core. A core that did not confirm it in time is ended the hard way."""
        if not self.telling:
            return
        child, end = self.telling
        code = child.poll()
        if code is None and self.clock() < end:
            return
        if code is None:
            child.kill(); child.wait()
        self.telling = None
        if code != 0:
            self.pc.restart_core()
        self.last = {**(self.last or {"by": "?", "problems": []}), "core": "restarted" if code != 0 else "stopped"}
        safe.tell("HX_TROLL_STOP:" + json.dumps(self.last))

    def begin(self):
        """Before the first question is answered. Marks that are there already can be from a run of this program that ended while it
        waited for the drive. So they are written down again before anybody hears that they are on it."""
        if os.path.lexists(self.latch) and os.path.lexists(self.core_latch):
            self.last = {"by": "restart", "core": "stopped", "problems": ["not confirmed yet"]}
        self.tick()

    def _write(self):
        try:
            troll_owner.write(self.latch, "")
        except OSError:
            os.close(os.open(self.latch, os.O_WRONLY | os.O_CREAT, 0o644))   # full drive: the name alone is enough
            sync(self.latch.parent)

    def permit(self, which, session, line=None):
        if which != self.id or not self.state()["complete"] or not self.pc.owner_here(session):
            return False
        self.revoke()
        self.may_clear, self.holder, self.session = self.clock() + CLEAR_SECONDS, line, session
        return True

    def revoke(self, word=b""):
        self.may_clear, line, self.holder, self.session = 0, self.holder, None, None
        if line:
            try:
                line.sendall(word)
            except OSError:
                pass
            line.close()

    def unwritten(self):
        return self.last["problems"] if self.last else []

    def tick(self):
        self.told()
        if self.unwritten():                 # it counts already, but a power cut could undo it: try again
            self.last["problems"] = self.mark(only_if_missing=True)
            if self.pc.ai_alive():
                self.pc.end_ai()
            return
        mine, cores = os.path.lexists(self.latch), os.path.lexists(self.core_latch)
        pending = os.path.lexists(self.pending)
        if self.may_clear and self.clock() >= self.may_clear:
            self.revoke()
        if cores and not mine:               # the safe screen's own key writes only the core's mark
            self.press("mark")
        elif pending and not mine:           # a STOP the core began, or was cut off in. It knows, so it is not told
            self.press("core-unfinished", tell_core=False)
        elif mine and not cores:
            if self.may_clear and pending:
                pass                         # the core is still putting its own things in order
            elif self.may_clear and self.pc.owner_here(self.session):
                os.unlink(self.latch); sync(self.latch.parent)
                self.last = None
                self.revoke(b"cleared\n")
                self.pc.start_ai()
                safe.tell("HX_TROLL_STOP_CLEARED:")
            else:
                safe.tell("HX_TROLL_STOP_KEPT:")
                self.press("kept")
        elif mine and self.pc.ai_alive():
            self.pc.end_ai()                 # something was started while systemd was busy

    def state(self):
        marks = [os.path.lexists(self.latch), os.path.lexists(self.core_latch)]
        keyed = os.path.lexists(self.keyed)      # the keys got no whole answer: troll-stop-fallback.py takes it away when all is on the drive
        keyed = keyed or os.path.lexists(self.core_now)
        on = any(marks) or bool(self.unwritten()) or os.path.lexists(self.pending) or keyed
        running = self.pc.ai_alive()
        durable, ended = all(marks) and not self.unwritten() and not keyed, not self.telling and not running
        return {"stopped": on, "complete": durable and ended, "durable": durable, "ended": ended, "id": self.id,
                "ai_running": running, "last": self.last}


def may(word, peer, keys, core):
    """Who may say what. peer: safe.Peer."""
    if word == "state":
        return True
    return word == "stop" and peer.uid in (ROOT, keys, core)


def serve(server, stop, keys, core, once=False):
    """Many callers at a time and none may hold up another: a line that says nothing for two seconds is closed."""
    lines = {}
    while True:
        ready, _, _ = select.select([server, *lines, *([stop.holder] if stop.holder else [])], [], [], 0.1 if stop.telling else 1)
        for s in ready:
            if s is stop.holder:             # hung up: the screen was locked, or the window is closed
                stop.revoke()
            if s.fileno() < 0:
                continue
            if s is server:
                line, _ = server.accept()
                line.setblocking(False)
                if len(lines) >= MAX_LINES:
                    lines.pop(old := next(iter(lines))); old.close()
                lines[line] = [b"", time.monotonic() + 2]
                continue
            try:
                got = s.recv(64)
            except OSError:
                got = b""
            lines[s][0] += got
            text = lines[s][0]
            if got and b"\n" not in text and len(text) < 64:
                continue
            del lines[s]
            try:
                answer(s, text.partition(b"\n")[0].decode("ascii", "replace"), stop, keys, core)
            finally:
                if s is not stop.holder:
                    s.close()
        for s in [s for s, (_, end) in lines.items() if end < time.monotonic()]:
            del lines[s]; s.close()
        try:
            stop.tick()
        except OSError as exc:
            print("STOP could not look at its marks:", exc.strerror, flush=True)
        notify("WATCHDOG=1")
        if once and not lines:
            return


def answer(line, word, stop, keys, core):
    # STOP counts even when the caller has already hung up, so its account is read without needing it alive.
    uid = safe.struct.unpack("3i", line.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]
    if word == "stop" and uid in (ROOT, keys, core):
        stop.press({keys: "keys", core: "core"}.get(uid, "root"), tell_core=uid != core)
        reply = {"ok": True, "durable": not stop.unwritten(), "ended": not stop.pc.ai_alive()}
    elif word.startswith("permit ") and uid == ROOT:
        which, _, session = word[7:].partition(" ")
        reply = {"ok": stop.permit(which, session, line)}
    else:
        try:
            peer = safe.Peer(line)
        except OSError:
            return
        try:
            ok = may(word, peer, keys, core)
        finally:
            peer.close()
        reply = {"ok": ok, **(stop.state() if ok and word == "state" else {})}
    try:
        line.settimeout(1)
        line.sendall(json.dumps(reply).encode() + b"\n")
    except OSError:
        pass


def notify(text):
    where = os.environ.get("NOTIFY_SOCKET")
    if where:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            try:
                s.sendto(text.encode(), "\0" + where[1:] if where[0] == "@" else where)
            except OSError:
                pass


def tell_core():
    """0: the core itself confirmed that it stopped."""
    try:
        return 0 if safe.core("POST", "/api/stop", b"{}", timeout=3)[0] == 200 else 1
    except (OSError, ValueError):
        return 1


def main():
    if sys.argv[1:] == ["tell-core"]:
        sys.exit(tell_core())
    server, stop = socket.socket(fileno=3), Stop(Pc())
    stop.begin()                             # what a crash or a power cut left half done, before anything that waits for this service
    notify("READY=1")
    serve(server, stop, pwd.getpwnam("trollkeys").pw_uid, pwd.getpwnam("hexgenie").pw_uid)


if __name__ == "__main__":
    main()

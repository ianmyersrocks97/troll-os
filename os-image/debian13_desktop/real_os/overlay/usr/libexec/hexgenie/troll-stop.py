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
          One rule for all of it: this service vouches only for the very two marks that it settled on the drive itself. Any other pair,
          whoever made it, is a new STOP, and nothing about it is confirmed until all of the above was done for it.
  permit ID SESSION   only from troll-safety.py, right after the owner typed their password in that login session. It is for the
          STOP with this ID, once, for a minute, and it ends when that program hangs up, when the screen is locked, when another
          session comes to the front, and with the next STOP. While it lasts the
          core may take its own mark away. If the mark goes away without it, it is put back: the core cannot free itself.
          Clearing gives a new ID too, so whatever was asked for before it is out of date.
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
RAUC = "/sys/fs/cgroup/system.slice/rauc.service"      # it writes the update, but D-Bus starts it, so it is not in the slice
CLEAR_SECONDS, TELL_SECONDS, SYSTEMD_SECONDS, ROOT = 60, 5, 30, 0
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
        kill(SLICE)
        if safe.there(safe.INSTALLING):
            kill(RAUC)

    def slice_alive(self):
        return alive(SLICE)

    def ai_alive(self):
        """Also a program outside the slice that may still be writing an update. RAUC with nothing to do does not count."""
        return alive(SLICE) or safe.there(safe.INSTALLING)

    def tell_systemd(self):
        """It stops what would start again, and it is done with everything it was told before when this program ends."""
        return subprocess.Popen(["systemctl", "stop", "troll-ai.slice", *(["rauc.service"] if safe.there(safe.INSTALLING) else [])], stdin=subprocess.DEVNULL)

    def writer_gone(self):
        """Asked when the slice was empty and systemd has stopped RAUC after that, so nobody can begin an install any more."""
        if not alive(RAUC):
            safe.INSTALLING.unlink(missing_ok=True)

    def tell_core(self):
        """In a program of its own, because the core asks this service in turn, and that question must be answered meanwhile. None: it
        is not running. It looks at the marks before it does anything."""
        return None if not alive(CORE_GROUP) else subprocess.Popen([os.path.abspath(__file__), "tell-core"], stdin=subprocess.DEVNULL)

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
        self.known = None                        # the two marks this service looked after itself. last["problems"]: what is wrong with them
        self.telling = {}                        # "core", "systemd": (the program that is telling it, until when)
        self.down = self.clean = False           # systemd has stopped the slice, asked when it was empty already

    def pair(self):
        return safe.which(self.latch), safe.which(self.core_latch)

    def mark(self, new):
        """Both marks on the drive. new: made anew. If not, only what is missing. Returns what did not work. The pair as it was before it
        was settled is the one this service knows, so a mark that somebody made meanwhile is not taken for it."""
        self.known, problems = self.pair(), []
        for name, write in (("own", lambda: self._write(new)), ("core", lambda: self.pc.mark_core(only_if_missing=not new))):
            try:
                write()
            except (OSError, KeyError) as exc:   # a broken drive must not keep the next step from happening
                problems.append(f"{name} mark: {type(exc).__name__}")
        return problems

    def press(self, by, tell_core=True):
        self.revoke()
        self.id = os.urandom(8).hex()            # an older yes was not for this STOP
        self.pc.kill_ai()                        # first of all, and it waits for nothing: the drive may hang
        self.last = {"by": by, "core": "stopped", "problems": self.mark(tell_core) or self.mark(False)}
        self.pc.kill_ai()
        self.down = self.clean = False
        self.tell_systemd()
        if tell_core and "core" not in self.telling:       # one word at a time is enough: nothing can clear STOP before it was answered
            try:
                if child := self.pc.tell_core():
                    self.telling["core"] = child, self.clock() + TELL_SECONDS
            except OSError:
                self.pc.restart_core()
                self.last["core"] = "restarted"
        if "core" in self.telling:
            self.last["core"] = "asked"
        for _ in range(20):                      # the kernel needs a moment
            if not self.pc.ai_alive():
                break
            time.sleep(0.05)
        safe.tell("HX_TROLL_STOP:" + json.dumps(self.last))

    def tell_systemd(self):
        """Not waited for here: it can take as long as systemd does."""
        if "systemd" in self.telling:
            return                               # it was asked too early for this. tick() asks again
        self.clean = not self.pc.slice_alive()
        try:
            self.telling["systemd"] = self.pc.tell_systemd(), self.clock() + SYSTEMD_SECONDS
        except OSError:
            pass

    def told(self):
        """Looks after the words to the core and to systemd. A core that did not confirm it in time is ended the hard way."""
        for what, (child, end) in list(self.telling.items()):
            code = child.poll()
            if code is None and self.clock() < end:
                continue
            if code is None:
                child.kill(); child.wait()
            del self.telling[what]
            if what == "systemd":
                self.down = code == 0 and self.clean
                if self.down:
                    self.pc.writer_gone()
                continue
            if code != 0:
                self.pc.restart_core()
            self.last = {**(self.last or {"by": "?", "problems": []}), "core": "restarted" if code != 0 else "stopped"}
            safe.tell("HX_TROLL_STOP:" + json.dumps(self.last))

    def _write(self, new=True):
        if not new and os.path.lexists(self.latch):
            sync(self.latch); sync(self.latch.parent)      # that it is there does not say that it is on the drive
            return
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
            self.last["problems"] = self.mark(False)
            return self.keep_down()
        pair, pending = self.pair(), os.path.lexists(self.pending)
        mine, cores = (m != (0, 0) for m in pair)
        if self.may_clear and self.clock() >= self.may_clear:
            self.revoke()
        if mine and not cores and self.known and pair[0] == self.known[0] and self.may_clear and (pending or self.pc.owner_here(self.session)):
            if pending:
                return                       # the core is still putting its own things in order
            os.unlink(self.latch)
            self.last = self.known = None
            try:
                sync(self.latch.parent)
            except OSError:
                pass                             # then it can be back after a power cut, and that is the safe side
            self.id = os.urandom(8).hex()
            self.revoke(b"cleared\n")
            self.pc.start_ai()
            safe.tell("HX_TROLL_STOP_CLEARED:")
        elif (mine or cores) and pair != self.known:       # the safe screen's own key, troll-stop-fallback.py, or from before this service began
            if mine and not cores:
                safe.tell("HX_TROLL_STOP_KEPT:")
            self.press("kept" if mine and not cores else "mark")
        elif pending and not mine:           # a STOP the core began, or was cut off in. It knows, so it is not told
            self.press("core-unfinished", tell_core=False)
        elif mine:
            self.keep_down()

    def keep_down(self):
        if self.pc.ai_alive():               # something was started while systemd was busy, or does not end yet
            self.pc.kill_ai()
            self.down = False
        if not self.down:
            self.tell_systemd()

    def state(self):
        marks = [os.path.lexists(self.latch), os.path.lexists(self.core_latch)]
        keyed = os.path.lexists(self.keyed)      # the keys got no whole answer: troll-stop-fallback.py takes it away when all is on the drive
        keyed = keyed or os.path.lexists(self.core_now)
        on = any(marks) or bool(self.unwritten()) or os.path.lexists(self.pending) or keyed
        running = self.pc.ai_alive()
        sure = self.last is not None and self.pair() == self.known and not keyed
        durable, ended = sure and all(marks) and not self.unwritten(), sure and self.down and not self.telling and not running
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
    stop.tick()                              # what a crash or a power cut left half done, before anything that waits for this service
    notify("READY=1")
    serve(server, stop, pwd.getpwnam("trollkeys").pw_uid, pwd.getpwnam("hexgenie").pw_uid)


if __name__ == "__main__":
    main()

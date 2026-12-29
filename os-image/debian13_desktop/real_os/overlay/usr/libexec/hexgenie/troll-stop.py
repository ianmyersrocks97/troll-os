#!/usr/bin/python3 -IB
"""STOP, as a service of its own. It needs neither Trollie, nor GNOME, nor an answer from the AI core.

  stop    from the STOP keys, the AI core or root. Written down first, twice, so it outlives a power cut:
            /var/lib/troll-os/STOP   root's own. troll-ai.slice does not start while it exists.
            /var/lib/hexgenie/STOP   the AI core's. The core refuses all work while it exists (native_stop.py).
          Then everything in troll-ai.slice ends at once (downloads, models, backups, updates, remote help), and the core is
          told to stop its jobs. A core that does not confirm that within seconds is ended and started again.
          "durable" in the answer: both marks are on the drive. One that could not be written is tried again and again.
  permit ID   only from troll-safety.py, right after the owner typed their password. It is for the STOP with this ID, once, for a
          minute, and it ends when that program hangs up, when the screen is locked, and with the next STOP. While it lasts the
          core may take its own mark away. If the mark goes away without it, it is put back: the core cannot free itself.
          The safe screen has nobody to ask, so STOP stays on there. It never keeps anybody from logging in as usual.
  state   what is going on, for the tests and the Safety page.

Nothing else is ever ended here: the person's own apps and OBS are not in the slice."""
import errno
import fcntl
import json
import os
import pwd
import select
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe
import troll_owner

SLICE = "/sys/fs/cgroup/troll.slice/troll-ai.slice"
CORE = "hexgenie-coordinator.service"
CORE_GROUP = "/sys/fs/cgroup/system.slice/" + CORE
CLEAR_SECONDS, ROOT = 60, 0
MAX_LINES = 16


def alive(group):
    """Some process is still in this control group or below it."""
    try:
        with open(group + "/cgroup.events") as f:
            return "populated 1" in f.read()
    except OSError:
        return False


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

    def end_ai(self):
        kill(SLICE)
        safe.run("systemctl", "stop", "--no-block", "troll-ai.slice", timeout=5)   # also stops what would start again

    def ai_alive(self):
        return alive(SLICE)

    def stop_core(self):
        """"stopped" when the core itself confirmed it, otherwise it was ended the hard way."""
        try:
            if safe.core("POST", "/api/stop", b"{}", timeout=3)[0] == 200:
                return "stopped"
        except (OSError, ValueError):
            pass
        kill(CORE_GROUP)
        safe.run("systemctl", "restart", "--no-block", CORE, timeout=5)
        return "restarted"

    def start_ai(self):
        safe.run("systemctl", "start", "--no-block", "troll-ai.target", timeout=5)

    def owner_here(self):
        return safe.at_the_screen(safe.seat(), safe.owner_uid())

    def mark_core(self, only_if_missing=False):
        """As the core's own account, exactly like hardware-stop.sh: the folder belongs to the core, so root writes nothing there."""
        who, path = pwd.getpwnam("hexgenie"), str(safe.CORE_LATCH)
        if only_if_missing and os.path.lexists(path):
            return
        os.setegid(who.pw_gid); os.seteuid(who.pw_uid)
        try:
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


def sync(folder):
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Stop:
    def __init__(self, pc, latch=safe.LATCH, core_latch=safe.CORE_LATCH, pending=safe.CORE_PENDING, clock=time.monotonic):
        self.pc, self.latch, self.core_latch, self.pending, self.clock = pc, latch, core_latch, pending, clock
        self.may_clear, self.holder, self.last, self.id = 0, None, None, os.urandom(8).hex()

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
        problems = self.mark(only_if_missing=not tell_core)
        self.pc.end_ai()
        core = self.pc.stop_core() if tell_core else "stopped"
        self.last = {"by": by, "core": core, "problems": problems}
        safe.tell("HX_TROLL_STOP:" + json.dumps(self.last))

    def _write(self):
        try:
            troll_owner.write(self.latch, "")
        except OSError:
            os.close(os.open(self.latch, os.O_WRONLY | os.O_CREAT, 0o644))   # full drive: the name alone is enough
            sync(self.latch.parent)

    def permit(self, which, line=None):
        if which != self.id or self.unwritten():
            return False
        self.revoke()
        self.may_clear, self.holder = self.clock() + CLEAR_SECONDS, line
        return True

    def revoke(self, word=b""):
        self.may_clear, line, self.holder = 0, self.holder, None
        if line:
            try:
                line.sendall(word)
            except OSError:
                pass
            line.close()

    def unwritten(self):
        return self.last["problems"] if self.last else []

    def tick(self):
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
            elif self.may_clear and self.pc.owner_here():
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
        on = any(marks) or bool(self.unwritten()) or os.path.lexists(self.pending)
        return {"stopped": on, "complete": all(marks) and not self.unwritten(), "id": self.id, "ai_running": self.pc.ai_alive(), "last": self.last}


def may(word, peer, keys, core):
    """Who may say what. peer: safe.Peer."""
    if word == "state":
        return True
    return word == "stop" and peer.uid in (ROOT, keys, core)


def serve(server, stop, keys, core, once=False):
    """Many callers at a time and none may hold up another: a line that says nothing for two seconds is closed."""
    lines = {}
    while True:
        ready, _, _ = select.select([server, *lines, *([stop.holder] if stop.holder else [])], [], [], 1)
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
        reply = {"ok": True, "durable": not stop.unwritten()}
    elif word.startswith("permit ") and uid == ROOT:
        reply = {"ok": stop.permit(word[7:], line)}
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


def main():
    server, stop = socket.socket(fileno=3), Stop(Pc())
    stop.tick()                              # what a crash or a power cut left half done, before anything that waits for this service
    notify("READY=1")
    serve(server, stop, pwd.getpwnam("trollkeys").pw_uid, pwd.getpwnam("hexgenie").pw_uid)


if __name__ == "__main__":
    main()

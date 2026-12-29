#!/usr/bin/python3 -IB
"""STOP, as a service of its own. It needs neither Trollie, nor GNOME, nor an answer from the AI core.

  stop    from the STOP keys, the AI core or root. Written down first, twice, so it outlives a power cut:
            /var/lib/troll-os/STOP   root's own. troll-ai.slice does not start while it exists.
            /var/lib/hexgenie/STOP   the AI core's. The core refuses all work while it exists (native_stop.py).
          Then everything in troll-ai.slice ends at once (downloads, models, backups, updates, remote help), and the core is
          told to stop its jobs. A core that does not confirm that within seconds is ended and started again.
  clear   from the owner of this PC, at the unlocked screen. Trollie says it right before he asks the core to clear STOP.
          If the core's mark goes away without it, it is put back: the core cannot free itself.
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
CLEAR_SECONDS = 60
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

    def safe_screen(self):
        """The sealed safe screen has no login. Whoever sits there is the person at the screen."""
        return safe.run("systemctl", "is-active", "hexgenie-sway.service", timeout=5)[1] == "active"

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
    def __init__(self, pc, latch=safe.LATCH, core_latch=safe.CORE_LATCH, clock=time.monotonic):
        self.pc, self.latch, self.core_latch, self.clock = pc, latch, core_latch, clock
        self.may_clear, self.last = 0, None

    def press(self, by, tell_core=True):
        self.may_clear = 0
        problems = []
        for name, write in (("own", self._write), ("core", lambda: self.pc.mark_core(only_if_missing=not tell_core))):
            try:
                write()
            except (OSError, KeyError) as exc:   # a broken drive must not keep the next step from happening
                problems.append(f"{name} mark: {type(exc).__name__}")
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

    def permit(self):
        self.may_clear = self.clock() + CLEAR_SECONDS

    def tick(self):
        mine, cores = os.path.lexists(self.latch), os.path.lexists(self.core_latch)
        if cores and not mine:               # the safe screen's own key writes only the core's mark
            self.press("mark")
        elif mine and not cores:
            if self.clock() < self.may_clear or self.pc.safe_screen():
                os.unlink(self.latch); sync(self.latch.parent)
                self.may_clear = 0
                self.pc.start_ai()
                safe.tell("HX_TROLL_STOP_CLEARED:")
            else:
                safe.tell("HX_TROLL_STOP_KEPT:")
                self.press("kept")
        elif mine and self.pc.ai_alive():
            self.pc.end_ai()                 # something was started while systemd was busy

    def state(self):
        return {"stopped": os.path.lexists(self.latch) or os.path.lexists(self.core_latch), "ai_running": self.pc.ai_alive(), "last": self.last}


def may(word, peer, keys, core):
    """Who may say what. peer: safe.Peer."""
    if word == "state":
        return True
    if word == "stop":
        return peer.uid in (0, keys, core)
    return word == "clear" and peer.is_owner_here()


def serve(server, stop, keys, core, once=False):
    """Many callers at a time and none may hold up another: a line that says nothing for two seconds is closed."""
    lines = {}
    while True:
        ready, _, _ = select.select([server, *lines], [], [], 1)
        for s in ready:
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
    if word == "stop" and uid in (0, keys, core):
        stop.press({keys: "keys", core: "core"}.get(uid, "root"), tell_core=uid != core)
        reply = {"ok": True}
    else:
        try:
            peer = safe.Peer(line)
        except OSError:
            return
        try:
            ok = may(word, peer, keys, core)
        finally:
            peer.close()
        if ok and word == "clear":
            stop.permit()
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
    server = socket.socket(fileno=3)
    notify("READY=1")
    serve(server, Stop(Pc()), pwd.getpwnam("trollkeys").pw_uid, pwd.getpwnam("hexgenie").pw_uid)


if __name__ == "__main__":
    main()

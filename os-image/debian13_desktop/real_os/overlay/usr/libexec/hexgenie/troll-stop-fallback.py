#!/usr/bin/python3 -IB
"""STOP without the STOP service: when that one is missing or hangs, a mark alone still ends what is running. As long as one of
the marks is there nothing in troll-ai.slice stays alive, and an AI core that does not confirm STOP in time is ended as well.
It only ever ends things. STOP is cleared by troll-stop.py alone.

It must also work when the drive is dead, so it runs from the start of the PC, keeps itself in memory, and its loop touches nothing
but memory: the marks in /run, the control groups, and a pipe. Everything that can hang is done by a helper, a copy of this
process that needs nothing from the drive to begin. There is one of each kind at a time. One that hangs stops nobody:
  look    are the marks on the drive there. It is asked each time anew, because STOP may just have been cleared
  write   puts STOP on the drive, both marks, and answers when it would survive a power cut. Tried again until then
  ask     tells the AI core to stop. No yes in CORE_SECONDS, and the core is ended by the kernel
  system  tells systemd, which also stops what would start again
The marks in memory (the STOP keys', the core's) go away only when both others are on the drive and the core has stopped.

What a helper did counts for the STOP it was begun for and for no other: a mark that was taken away and made again is another STOP.
When STOP is off, and when this process ends, its helpers are ended. A sign of life goes to systemd with every turn of the loop."""
import ctypes
import os
import pwd
import select
import signal
import socket
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import http.client  # noqa: F401 - safe.core() needs it, and there may be no drive to read it from later
import troll_safe as safe

SLICE = "/sys/fs/cgroup/troll.slice/troll-ai.slice"
CORE_GROUP = "/sys/fs/cgroup/system.slice/hexgenie-coordinator.service"
# RAUC writes the update for troll-update.service, but D-Bus starts it, so it is not in the slice.
HELPS = {SLICE + "/troll-update.service": "/sys/fs/cgroup/system.slice/rauc.service"}
CORE_SECONDS, AGAIN, TICK = 6, 1, 0.5
LIBC = ctypes.CDLL(None)
MARK = struct.Struct("=QQ")


def which(path):
    """Which mark this is, as two numbers. (0, 0): there is none. One that cannot be read counts as there."""
    try:
        s = os.lstat(path)
        return s.st_ino, s.st_ctime_ns
    except (FileNotFoundError, NotADirectoryError):
        return 0, 0
    except OSError:
        return 1, 1


def there(path):
    return which(path) != (0, 0)


def with_parent(parent):
    """In a helper: the kernel ends it when the guard ends. It forgets that when a process changes its account."""
    LIBC.prctl(1, signal.SIGKILL)             # PR_SET_PDEATHSIG
    if os.getppid() != parent:
        os._exit(1)


def runs(group):
    try:
        with open(group + "/cgroup.events") as f:
            return "populated 0" not in f.read()
    except FileNotFoundError:
        return False
    except OSError:
        return True


def kill(group):
    """The kernel ends everything in the group in one step. True: it took the word, or there is no such group."""
    try:
        with open(group + "/cgroup.kill", "w") as f:
            f.write("1")
    except FileNotFoundError:
        pass
    except OSError:
        return False
    return True


def say(text):
    """The log can hang on the drive too, and nobody waits for it."""
    try:
        os.write(1, text.encode() + b"\n")
    except OSError:
        pass


def settle(path, asked):
    """The mark and its name in the folder, both on the drive. asked(): it must be made if it is missing. The mark is looked for
    first and asked() comes second: whoever clears STOP takes away what asks for a mark before the mark itself, so this never puts
    back a STOP that was just cleared."""
    if not there(path):
        if not asked():
            return
        try:
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
        except FileExistsError:
            pass
    for p in (path, os.path.dirname(path)):
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        os.fsync(fd)
        os.close(fd)


class Guard:
    """root: another folder instead of /, for the tests."""

    def __init__(self, root=""):
        self.root = root
        at = lambda p: root + str(p)
        self.own, self.core, self.pending = map(at, (safe.LATCH, safe.CORE_LATCH, safe.CORE_PENDING))
        self.memory = self.now, self.keys = at(safe.CORE_NOW), at(safe.KEYS_NOW)
        self.who = None if root else pwd.getpwnam("hexgenie")
        self.kids = {}                    # what: its process
        self.void = set()                 # those of kids whose word counts for nothing any more
        self.next = {}                    # what: not before
        self.seen = ((0, 0),) * 3         # what the drive said last: own, core, pending
        self.asked = self.look = None     # the pipes to and from the one that looks
        self.safe = self.writing = None   # which marks in memory (the core's, the keys') were there when this STOP was put on the drive
        self.deadline = None              # until when the core has time. 0: it has stopped
        self.told = ()                    # for which marks in memory that is
        self.quiet = False

    # ---- the helpers. What they do can hang. Each one ends with this process or when it is done.
    def helper(self, what, do, keep=()):
        if what in self.kids or time.monotonic() < self.next.get(what, 0):
            return False
        parent = os.getpid()
        try:
            pid = os.fork()
        except OSError:                   # no memory, or too many processes. The loop goes on ending things
            self.next[what] = time.monotonic() + AGAIN
            return False
        if pid == 0:
            code = 1
            try:
                with_parent(parent)
                for fd in (self.asked, self.look):
                    if fd is not None and fd not in keep:
                        os.close(fd)
                code = 0 if do() else 1
            except BaseException:         # noqa: BLE001 - nothing of it may ever reach the loop below
                pass
            finally:
                os._exit(code)
        self.kids[what] = pid
        return True

    def ended(self):
        """{what: its exit code} of those that are done."""
        done = {}
        for what, pid in list(self.kids.items()):
            got, status = os.waitpid(pid, os.WNOHANG)
            if got:
                del self.kids[what]
                self.next[what] = time.monotonic() + AGAIN
                if what in self.void:
                    self.void.discard(what); del self.next[what]
                else:
                    done[what] = os.waitstatus_to_exitcode(status)
        return done

    def drop(self, what):
        """Its STOP is over. The kernel ends it, at the latest when the drive lets go of it, and it does nothing more before that."""
        if what in self.kids and what not in self.void:
            self.void.add(what)
            os.kill(self.kids[what], signal.SIGKILL)

    def on_the_drive(self):
        return b"".join(MARK.pack(*which(p)) for p in (self.own, self.core, self.pending))

    def begin_looking(self):
        if "look" in self.kids:
            return
        for fd in (self.asked, self.look):
            if fd is not None:
                os.close(fd)
        (ask_r, self.asked), (self.look, say_w) = os.pipe(), os.pipe()
        def look():
            while os.read(ask_r, 1):
                os.write(say_w, self.on_the_drive())
        ours = self.asked, self.look
        def begin():
            for fd in ours:
                os.close(fd)
            look()
        self.helper("look", begin, keep=ours)
        os.close(ask_r); os.close(say_w)
        self.waiting = False              # for its answer

    def write(self):
        """In a helper. True: this STOP outlives a power cut."""
        settle(self.own, lambda: any(map(there, (self.core, self.pending, *self.memory))))
        if self.who:                      # that folder belongs to the core, so root writes nothing there
            parent = os.getppid()         # the saved account stays root's: without CAP_KILL the guard could not end this otherwise
            os.setgroups([]); os.setresgid(self.who.pw_gid, self.who.pw_gid, 0); os.setresuid(self.who.pw_uid, self.who.pw_uid, 0)
            with_parent(parent)
        settle(self.core, lambda: any(map(there, self.memory)))
        return True

    def ask(self):
        return safe.core("POST", "/api/stop", b"{}", timeout=CORE_SECONDS - 1)[0] == 200

    def system(self):
        say("Something was still running under STOP. It was ended.")
        if self.root:
            return True
        signal.alarm(10)                  # it counts on in the program that takes this one's place, so that is all there is to end
        os.execvp("systemctl", ["systemctl", "stop", "--no-block", "troll-ai.slice"])

    # ---- what the loop does. Nothing here waits.
    def end_what_runs(self):
        if runs(self.root + SLICE):
            for part, helps in HELPS.items():
                if runs(self.root + part):
                    kill(self.root + helps)
            kill(self.root + SLICE)
            self.helper("system", self.system)
        else:
            self.drop("system")           # its work is done. STOP can only be cleared after this, so it never comes too late

    def end_core(self, tell, wait, done):
        """tell: it does not know of this STOP. wait: it does, and says so by taking its mark in memory away."""
        if not tell and not wait and self.deadline in (0, None):
            self.deadline = None
            return
        if self.deadline == 0 and any(m != (0, 0) and m not in self.told for m in self.marks):
            self.deadline = None          # another press. That the core stopped before says nothing about it
        if self.deadline is None:
            self.deadline = time.monotonic() + CORE_SECONDS
            self.telling = tell
        if self.deadline == 0:
            return
        self.told = self.marks
        if tell and not self.telling:     # the STOP keys, while the core was at its own STOP
            self.telling = True
        if self.telling:
            if done.get("ask") == 0:
                self.deadline = 0
                return
            if "ask" not in done:
                self.helper("ask", self.ask)
            late = "ask" in done          # it said no, or it is not there
        else:
            late = False
            if not wait:
                self.deadline = 0
                return
        if (late or time.monotonic() >= self.deadline) and kill(self.root + CORE_GROUP):
            self.deadline = 0
            self.drop("ask")
            say("The AI core did not confirm STOP. It was ended.")

    def turn(self, fresh):
        """fresh: the drive has just answered. Only then does a mark there count, because STOP may have been cleared since."""
        done = self.ended()
        self.marks = tuple(map(which, self.memory))
        now, keys = (m != (0, 0) for m in self.marks)
        own, core, pending = (m != (0, 0) for m in self.seen)
        if now or keys or fresh and (own or core or pending):
            self.end_what_runs()
        on = now or keys or own or core or pending
        if not on:
            self.quiet, self.safe = False, None
            for what in ("write", "ask", "system"):
                self.drop(what)
        if done.get("write") == 0:
            self.safe = self.writing
        elif "write" in done and not self.quiet:
            self.quiet = True
            say("STOP is not written down yet. It counts, and I keep trying.")
        if fresh and not own:
            self.safe = None
        written = self.safe is not None and all(m == (0, 0) or m in self.safe for m in self.marks)
        if on and not written and self.helper("write", self.write):
            self.writing = self.marks
        # Only the core's mark: somebody pressed STOP in the safe screen, and the STOP service has not taken it up.
        self.end_core(keys or core and not own, now, done)
        if written and self.deadline == 0:
            for p, was in zip(self.memory, (now, keys)):
                if was:
                    try:
                        os.unlink(p)
                    except OSError:
                        pass

    def run(self):
        while True:
            self.begin_looking()
            if not self.waiting:
                try:
                    os.write(self.asked, b"?"); self.waiting = True
                except OSError:
                    pass
            fresh, end = False, time.monotonic() + TICK
            if select.select([self.look], [], [], TICK)[0]:
                got = os.read(self.look, 3 * MARK.size)
                if len(got) == 3 * MARK.size:
                    seen, fresh, self.waiting = tuple(MARK.iter_unpack(got)), True, False
                    if (0, 0) != self.seen[0] != seen[0]:
                        self.safe = self.writing = None      # taken away and made again since the last look: written down for another STOP
                    self.seen = seen
            self.turn(fresh)
            alive()
            time.sleep(max(0, end - time.monotonic()))


def alive(to=[]):
    """The sign of life for systemd (WatchdogSec). It goes from memory to memory and never waits."""
    where = os.environ.get("NOTIFY_SOCKET")
    if not where:
        return
    if not to:
        to.append(socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK))
    try:
        to[0].sendto(b"WATCHDOG=1", "\0" + where[1:] if where[0] == "@" else where)
    except OSError:
        pass


def stay_in_memory():
    if LIBC.mlockall(3):     # MCL_CURRENT | MCL_FUTURE
        say("I could not keep myself in memory.")


def main():
    signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    os.set_blocking(1, False)
    guard = Guard()
    stay_in_memory()
    guard.run()


if __name__ == "__main__":
    main()

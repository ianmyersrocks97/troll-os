#!/usr/bin/python3 -IB
"""STOP without the STOP service: when that one is missing or hangs, a mark alone still ends what is running. As long as one of
the marks is there nothing in troll-ai.slice stays alive, and an AI core that does not confirm STOP in time is ended as well.
It only ever ends things. STOP is cleared by troll-stop.py alone.

It must also work when the drive is dead, so it runs from the start of the PC, keeps itself in memory, and its loop touches nothing
but memory: the marks in /run, the control groups, and a pipe. Everything that can hang is done by a helper, a copy of this
process that needs nothing from the drive to begin. There is one of each kind at a time. One that hangs stops nobody:
  look    which marks are on the drive. It is asked each time anew, because STOP may just have been cleared
  write   puts STOP on the drive, both marks. Tried again until it is there
  ask     tells the AI core to stop. No yes in CORE_SECONDS, and the core is ended by the kernel
The marks in memory (the STOP keys', the core's) go away only when both others are on the drive and the core has stopped.

The rule is the one of troll-stop.py: only a pair of marks that was there before it was settled on the drive, and is still there, counts
as saved. When STOP is off everything about it is forgotten, and its helpers are ended. They also end with this process.
A sign of life goes to systemd with every turn of the loop."""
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
from troll_safe import there

SLICE = "/sys/fs/cgroup/troll.slice/troll-ai.slice"
CORE_GROUP = "/sys/fs/cgroup/system.slice/hexgenie-coordinator.service"
RAUC = "/sys/fs/cgroup/system.slice/rauc.service"      # it writes the update, but D-Bus starts it, so it is not in the slice
CORE_SECONDS, AGAIN, TICK = 6, 1, 0.5
LIBC = ctypes.CDLL(None)
MARK, NO = struct.Struct("=QQ"), (0, 0)            # troll_safe.which()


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
        self.done = {}                    # what: its exit code, until the loop has looked at it
        self.next = {}                    # what: not before
        self.seen = (NO,) * 3             # what the drive said last: own, core, pending
        self.asked = self.look = None     # the pipes to and from the one that looks
        self.marks = self.before = (NO, NO)       # those in memory (the core's, the keys'): now, and when the drive was last asked
        self.safe = self.writing = None   # the pair on the drive that is settled, and the one that is being settled
        self.forget_core()
        self.quiet = False

    def forget_core(self):
        self.deadline = None              # until when the core has time. 0: it has stopped
        self.heard = set()                # the marks that is about
        self.telling = False              # it must be told. If not, it is only waited for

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
        for what, pid in list(self.kids.items()):
            got, status = os.waitpid(pid, os.WNOHANG)
            if got:
                del self.kids[what]
                self.next[what] = time.monotonic() + AGAIN
                if what in self.void:
                    self.void.discard(what); del self.next[what]
                else:
                    self.done[what] = os.waitstatus_to_exitcode(status)

    def drop(self, what):
        """Its STOP is over. The kernel ends it, at the latest when the drive lets go of it, and it does nothing more before that."""
        if what in self.kids and what not in self.void:
            self.void.add(what)
            os.kill(self.kids[what], signal.SIGKILL)

    def on_the_drive(self):
        core, own, pending = map(safe.which, (self.core, self.own, self.pending))     # in this order: write() makes the core's last
        return b"".join(MARK.pack(*m) for m in (own, core, pending))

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
        """In a helper. True: what was there when it began is on the drive."""
        settle(self.own, lambda: any(map(there, (self.core, self.pending, *self.memory))))
        if self.who:                      # that folder belongs to the core, so root writes nothing there
            parent = os.getppid()         # the saved account stays root's: without CAP_KILL the guard could not end this otherwise
            os.setgroups([]); os.setresgid(self.who.pw_gid, self.who.pw_gid, 0); os.setresuid(self.who.pw_uid, self.who.pw_uid, 0)
            with_parent(parent)
        settle(self.core, lambda: any(map(there, self.memory)))
        return True

    def ask(self):
        return safe.core("POST", "/api/stop", b"{}", timeout=CORE_SECONDS - 1)[0] == 200

    # ---- what the loop does. Nothing here waits.
    def end_what_runs(self):
        if there(self.root + str(safe.INSTALLING)):
            kill(self.root + RAUC)
        if runs(self.root + SLICE):
            kill(self.root + SLICE)

    def end_core(self, done):
        """The keys' mark, and the core's own on the drive while root's is missing: it may not know of that STOP. Its mark in memory: it
        does, and says that it is done by taking it away."""
        now, keys = self.marks
        news = {m for m in (keys, self.seen[1] if self.seen[0] == NO else NO) if m != NO} - self.heard
        if news or now != NO and now not in self.heard:
            self.heard |= news | {now}
            if not self.deadline:
                self.deadline = time.monotonic() + CORE_SECONDS
            if news:
                self.telling = True
                self.drop("ask"); done.pop("ask", None)       # that was about another STOP
        if not self.deadline:
            return
        if self.telling and "ask" not in done:
            self.helper("ask", self.ask)
        if done.get("ask") == 0 or not self.telling and now == NO:
            self.deadline, self.telling = 0, False
        elif ("ask" in done or time.monotonic() >= self.deadline) and kill(self.root + CORE_GROUP):      # it said no, or nothing
            self.deadline, self.telling = 0, False
            self.drop("ask")
            say("The AI core did not confirm STOP. It was ended.")

    def turn(self, fresh):
        """fresh: the drive has just answered. Only then does a mark there count, because STOP may have been cleared since."""
        self.ended()
        self.marks = tuple(map(safe.which, self.memory))
        if {*self.marks, *self.seen} == {NO}:
            self.quiet, self.safe = False, None
            self.forget_core()
            for what in ("write", "ask"):
                self.drop(what); self.done.pop(what, None)
            return
        if self.marks == (NO, NO) and not fresh:
            return
        done, self.done = self.done, {}
        self.end_what_runs()
        self.end_core(done)
        pair = self.seen[:2]
        if done.get("write") == 0:
            self.safe = self.writing
        elif "write" in done and not self.quiet:
            self.quiet = True
            say("STOP is not written down yet. It counts, and I keep trying.")
        if pair != self.safe or NO in pair and self.marks != (NO, NO):
            if self.helper("write", self.write):
                self.writing = pair
        elif fresh and self.deadline == 0 and NO not in pair:
            for p, was in zip(self.memory, self.before):       # there before the drive was asked, and the pair was still there after that
                if was != NO and safe.which(p) == was:
                    try:
                        os.unlink(p)
                    except OSError:
                        pass

    def run(self):
        alive(b"READY=1")
        while True:
            self.begin_looking()
            if not self.waiting:
                self.before = tuple(map(safe.which, self.memory))
                try:
                    os.write(self.asked, b"?"); self.waiting = True
                except OSError:
                    pass
            fresh, end = False, time.monotonic() + TICK
            if select.select([self.look], [], [], TICK)[0]:
                got = os.read(self.look, 3 * MARK.size)
                if len(got) == 3 * MARK.size:
                    self.seen, fresh, self.waiting = tuple(MARK.iter_unpack(got)), True, False
            self.turn(fresh)
            alive()
            time.sleep(max(0, end - time.monotonic()))


def alive(word=b"WATCHDOG=1", to=[]):
    """The sign of life for systemd (WatchdogSec). It goes from memory to memory and never waits."""
    where = os.environ.get("NOTIFY_SOCKET")
    if not where:
        return
    if not to:
        to.append(socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK))
    try:
        to[0].sendto(word, "\0" + where[1:] if where[0] == "@" else where)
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

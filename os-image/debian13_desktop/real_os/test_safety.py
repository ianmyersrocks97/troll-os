"""STOP, the running watchdog and the basic screen (lane S). Needs Linux; runs as a normal user in folders of its own.
python3 -B -m unittest test_safety"""
import contextlib
import errno
import http.client
import importlib.util
import io
import json
import os
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
LIB = HERE / "overlay/usr/libexec/hexgenie"
UNITS = HERE / "overlay/etc/systemd/system"
if sys.platform == "win32":
    raise unittest.SkipTest("needs Linux")
sys.path.insert(0, str(LIB))
import troll_safe as safe  # noqa: E402

stop, keys, watch, graphics = (safe.part(n) for n in ("troll-stop", "troll-stop-keys", "troll-watch", "troll-graphics"))


class Folder(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="hx-lane-s-")
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.said = []
        for p in (mock.patch.object(safe, "tell", self.said.append), mock.patch.object(os, "fsync")):   # settling a busy drive takes minutes here
            p.start(); self.addCleanup(p.stop)


def event(code, value, kind=1):
    return keys.EVENT.pack(0, 0, kind, code, value)


class StopKeys(Folder):
    def test_which_presses_count(self):
        k = keys.Keys()
        self.assertFalse(k.feed("a", event(1, 1)))                                      # Escape alone
        self.assertTrue(k.feed("a", event(125, 1) + event(1, 1)))                       # Super+Escape
        self.assertFalse(k.feed("a", event(1, 2)))                                      # held down: once is enough
        self.assertFalse(k.feed("a", event(1, 0) + event(125, 0) + event(1, 1)))        # Super let go first
        self.assertTrue(k.feed("b", event(126, 1)) or k.feed("a", event(1, 1)))         # Super on one keyboard, Escape on another
        k.forget("b")
        self.assertFalse(k.feed("a", event(1, 1)))                                      # unplugged while Super was down
        k.feed("a", event(125, 1))
        self.assertFalse(k.feed("a", event(3, 0, kind=0) + event(1, 1)))                # the kernel lost events
        self.assertTrue(k.feed("a", event(128, 1)))                                     # a Stop key of its own

    def test_reads_a_keyboard_that_comes_later_and_survives_one_that_goes(self):
        pressed = threading.Event()
        def go():
            keys.LOOK_EVERY = 0.1
            keys.watch(self.dir, (lambda fd: True, lambda fd: None), lambda: pressed.set() or True)
        threading.Thread(target=go, daemon=True).start()
        for n in (1, 2):
            pipe = self.dir / f"event{n}"
            os.mkfifo(pipe)
            with open(pipe, "wb", buffering=0) as f:
                f.write(event(125, 1) + event(1, 1))
                self.assertTrue(pressed.wait(20), n)
            pressed.clear()
            pipe.unlink()

    def test_a_keyboard_without_the_filter_is_never_read(self):
        os.mkfifo(self.dir / "event1")
        w = os.open(self.dir / "event1", os.O_RDWR)
        os.write(w, event(125, 1) + event(1, 1))
        said = []
        def refuses(fd):
            raise OSError(22, "no")
        polls = iter([[], [], RuntimeError])
        class Poll:
            def register(self, *a): said.append("read")
            def poll(self, _):
                got = next(polls)
                if got is RuntimeError:
                    raise got
                return got
        with mock.patch.object(keys.select, "poll", Poll), self.assertRaises(RuntimeError):
            keys.watch(self.dir, (lambda fd: True, refuses), lambda: said.append("stop"))
        self.assertEqual(said, [])
        os.close(w)

    def test_the_numbers_are_the_kernels(self):
        source = "#include <linux/input.h>\n#include <stdio.h>\nint main(){printf(\"%lu %lu %d %d %d %d %zu\",(unsigned long)EVIOCSMASK," \
                 "(unsigned long)EVIOCGBIT(EV_KEY,96),KEY_ESC,KEY_LEFTMETA,KEY_RIGHTMETA,KEY_STOP,sizeof(struct input_event));}"
        try:
            subprocess.run(["cc", "-x", "c", "-", "-o", self.dir / "n"], input=source.encode(), check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("no C compiler here")
        got = subprocess.run([self.dir / "n"], capture_output=True, text=True).stdout.split()
        self.assertEqual([int(n) for n in got], [keys.EVIOCSMASK, keys.EVIOCGBIT_KEY, keys.ESC, *keys.META, keys.STOP, keys.EVENT.size])


def boot():
    """The kernel's clock, from which it says when a process began."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


class FakePc:
    def __init__(self, core_latch):
        self.core_latch, self.did, self.alive, self.here, self.stubborn = core_latch, [], False, "s1", False
        self.child, self.systemd = mock.Mock(poll=lambda: 0), mock.Mock(poll=lambda: 0)
        self.core, self.frozen_core = None, False           # when the AI core began, on the kernel's clock. None: it does not run

    def kill_ai(self): self.did.append("kill"); self.alive = self.stubborn
    def end_ai(self): self.did.append("end_ai"); self.alive = self.stubborn             # the service before round 6
    def ai_alive(self): return self.alive
    def slice_alive(self): return self.alive
    def tell_systemd(self): self.did.append("systemd"); return self.systemd
    def writer_gone(self): pass
    def core_older(self, since): return self.core is not None and self.core < since
    def kill_core(self): self.did.append("kill_core"); self.core = self.core if self.frozen_core else None
    def tell_core(self): return self.child                                              # the service before round 7. It says yes
    def restart_core(self): pass
    def start_ai(self): self.did.append("start_ai")
    said = None
    def say(self, on): self.said = on
    def clear_core(self, mark, pending, was): pending.unlink(missing_ok=True); os.replace(mark, f"{mark}.left")
    def owner_here(self, session): return self.here == session
    def mark_core(self, only_if_missing=False):
        if not (only_if_missing and self.core_latch.exists()):
            self.core_latch.write_text("now")


def run_service(*a):
    with contextlib.suppress(OSError, ValueError):                        # the test is over and closed its socket
        stop.serve(*a)


class StopFolder(Folder):
    def setUp(self):
        super().setUp()
        self.own, self.cores = self.dir / "STOP", self.dir / "core-STOP"
        self.pend = self.dir / "stop_pending.json"
        self.pc, self.now = FakePc(self.cores), 100
        self.stop = stop.Stop(self.pc, self.own, self.cores, clock=lambda: self.now)
        self.stop.pending, self.stop.keyed, self.stop.core_now = self.pend, self.dir / "keys-STOP", self.dir / "now"
        self.stop.clearing = self.dir / "clearing"

    def whole(self, turns=6):
        for _ in range(turns):
            self.stop.tick()
        return self.stop.state()["complete"]


class StopService(StopFolder):
    def test_a_password_window_from_before_a_press_clears_nothing(self):
        """The press came after tick() had listened, and the guard put it away. Nobody had said yes yet: the window was only open."""
        for word in ("permit", "free"):
            with self.subTest(word):
                self.stop.press("keys"); self.assertTrue(self.whole()); self.stop.since -= safe.CORE_BACK
                asked, saved, pair = self.stop.state()["id"], Path(f"{self.stop.keyed}.saved"), self.stop.pair
                with mock.patch.object(self.stop, "pair", side_effect=lambda: saved.touch() or pair()):
                    self.stop.tick()
                saved.unlink(missing_ok=True); self.assertTrue(self.whole()); self.pc.did.clear()
                self.assertFalse(self.stop.free(asked, "s1") if word == "free" else self.stop.permit(asked, "s1", None, "r"))
                self.assertTrue(self.stop.state()["stopped"]); self.assertNotIn("start_ai", self.pc.did)

    def test_a_yes_that_ends_while_the_screen_is_looked_at_is_over(self):
        self.stop.press("keys"); self.assertTrue(self.whole())
        for ends in ("nothing", "the window is closed", "three minutes"):
            with self.subTest(ends):
                ours, theirs = socket.socketpair(); self.addCleanup(ours.close); self.addCleanup(theirs.close)
                self.assertTrue(self.stop.permit(self.stop.state()["id"], "s1", ours, "r"))
                def look(session):
                    if ends == "three minutes":
                        self.now += stop.CLEAR_SECONDS
                    elif ends != "nothing":
                        theirs.close()
                    return True
                with mock.patch.object(self.pc, "owner_here", look):
                    self.assertEqual(self.stop.use("r"), ends == "nothing")

    def test_what_runs_ends_before_anything_is_written(self):
        """The drive can hang at the very first mark. What was running is gone by then."""
        self.pc.alive, seen = True, []
        with mock.patch.object(self.stop, "_write", side_effect=lambda *_: seen.append(self.pc.alive)):
            self.stop.press("keys")
        self.assertEqual(set(seen), {False})

    def test_a_stop_only_the_keys_know_of_is_on_and_not_finished(self):
        self.stop.keyed.touch()
        self.assertEqual((self.stop.state()["stopped"], self.stop.state()["complete"]), (True, False))
        self.stop.press("keys"); self.stop.tick()
        self.assertFalse(self.stop.state()["complete"], "until it is on the drive nobody can clear it")
        self.assertFalse(self.stop.permit(self.stop.id, "s1"))
        self.stop.keyed.unlink(); self.stop.core_now.touch()
        self.assertFalse(self.stop.state()["complete"], "the core is still at it")
        self.stop.core_now.unlink()
        self.assertTrue(self.stop.state()["complete"])

    def test_stop_is_written_down_and_ends_the_ai(self):
        self.pc.alive = True
        self.stop.press("keys")
        self.assertTrue(self.own.exists() and self.cores.exists())
        self.assertEqual(self.pc.did, ["kill", "kill_core", "kill", "systemd"])
        self.stop.tick()
        again = stop.Stop(FakePc(self.cores), self.own, self.cores, clock=lambda: 0)
        again.pending = self.pend          # after a power cut
        again.tick()
        self.assertTrue(again.state()["stopped"])

    def test_the_core_cannot_free_itself(self):
        self.stop.press("keys")
        self.cores.unlink()
        self.stop.tick()
        self.assertTrue(self.own.exists() and self.cores.exists())
        self.assertIn("HX_TROLL_STOP_KEPT:", self.said)
        self.assertNotIn("start_ai", self.pc.did)

    def yes(self):
        """A yes that is held open, like troll-safety.py does."""
        a, b = socket.socketpair(); self.addCleanup(a.close); self.addCleanup(b.close)
        self.stop.tick()                            # systemd has answered
        self.assertTrue(self.stop.permit(self.stop.id, "s1", a))
        return b

    def later(self):
        """Three minutes after this STOP, by the kernel's clock."""
        self.stop.since -= safe.CORE_BACK

    def core_clears(self):
        self.cores.unlink(); self.stop.tick()
        return not self.own.exists()

    def test_a_yes_is_for_this_stop_once_and_not_for_long(self):
        self.stop.press("keys")
        self.assertFalse(self.stop.permit("another", "s1"))
        self.yes(); self.now += stop.CLEAR_SECONDS + 1
        self.assertFalse(self.core_clears(), "too late")
        old = self.stop.id
        self.yes(); self.stop.press("keys")
        self.assertFalse(self.core_clears(), "a new STOP cancels an older yes")
        self.assertFalse(self.stop.permit(old, "s1"))
        for now in (None, "s2"):
            self.yes(); self.pc.here = now
            self.assertFalse(self.core_clears(), "the screen is locked, or it is another login of the same person")
            self.assertFalse(self.stop.permit(self.stop.id, "s1"))
            self.pc.here = "s1"
        line = self.yes(); self.now += 5
        self.pend.touch()                           # the core clears its mark first and its own notes after that
        self.assertFalse(self.core_clears()); self.assertFalse(self.cores.exists(), "not put back while the core is at it")
        self.pend.unlink(); self.stop.tick()
        self.assertFalse(self.own.exists() or self.cores.exists() or self.stop.state()["stopped"])
        self.assertEqual((self.pc.did[-1], line.recv(16)), ("start_ai", b"cleared\n"))
        self.stop.press("keys")
        self.assertFalse(self.core_clears(), "one yes, one time")

    def test_the_safe_screens_own_key_counts_and_nothing_there_clears(self):
        self.cores.write_text("now")                # hardware-stop.sh wrote only the core's mark
        self.stop.tick()
        self.assertTrue(self.own.exists())
        with mock.patch.object(safe, "run", lambda *a, **k: (0, "active")):       # the safe screen is on
            self.assertFalse(self.core_clears())

    def test_a_stop_the_core_did_not_finish_becomes_a_whole_one(self):
        """The core wrote that it is stopping, and then the power went or the STOP service was away."""
        self.pend.write_text("{}")
        self.assertTrue(self.stop.state()["stopped"]); self.assertFalse(self.stop.state()["complete"])
        self.stop.tick()                            # main() does this before it says READY
        self.assertTrue(self.own.exists() and self.cores.exists() and self.whole())
        self.assertEqual(self.pc.did, ["kill", "kill", "systemd"], "the core is not ended yet: it may be waiting for this very answer")
        text = (LIB / "troll-stop.py").read_text()
        self.assertLess(text.index("stop.tick()                              #"), text.index('notify("READY=1")'))
        unit = (UNITS / "troll-ai.slice").read_text()
        self.assertIn("After=troll-stop.service", unit)
        for p in (safe.LATCH, safe.CORE_LATCH, safe.CORE_PENDING):
            self.assertIn(f"AssertPathExists=!{p}\n", unit)

    def test_marks_of_a_run_that_was_cut_are_written_down_again(self):
        """It was ended while it waited for the drive, and began anew. The marks are there, and nobody knows whether they are saved, or
        whether the core heard of them. So all of it is done again."""
        self.own.touch(); self.cores.touch(); bad = []
        self.pc.mark_core = lambda only_if_missing=False: bad and (_ for _ in ()).throw(OSError(5, "io"))
        self.assertEqual([self.stop.state()[k] for k in ("stopped", "complete", "durable", "ended")], [True, False, False, False])
        bad.append(1); self.assertFalse(self.whole()); self.assertFalse(self.stop.state()["durable"])
        bad.clear(); self.pc.core = boot(); self.assertFalse(self.whole(), "a core from before the marks were saved may not know of them")
        self.now += 5; self.assertTrue(self.whole()); self.assertTrue(self.stop.state()["durable"]); self.assertIsNone(self.pc.core)

    def test_marks_somebody_else_made_are_a_new_stop_and_nothing_is_confirmed(self):
        """The safe screen's own key made the core's mark, and troll-stop-fallback.py root's. Neither is on the drive yet."""
        for before in ("nothing", "an older STOP"):
            with self.subTest(before):
                if before != "nothing":
                    self.stop.press("keys"); self.assertTrue(self.whole())
                    self.cores.rename(self.dir / "old"); self.own.rename(self.dir / "old2")      # the new ones are other files for certain
                old = self.stop.id
                self.cores.write_text("a"); self.own.write_text("b")
                got = self.stop.state()
                self.assertEqual([got[k] for k in ("stopped", "complete", "durable", "ended")], [True, False, False, False])
                self.assertFalse(self.stop.permit(old, "s1"))
                self.pc.core, self.pc.systemd = boot(), mock.Mock(poll=lambda: None)
                self.stop.tick(); self.assertNotEqual(self.stop.id, old)
                got = self.stop.state(); self.assertEqual((got["durable"], got["ended"]), (True, False))
                self.now += 5; self.stop.tick(); self.assertIsNone(self.pc.core); self.assertFalse(self.stop.state()["ended"], "systemd has not answered")
                self.stop.telling = mock.Mock(poll=lambda: 0), 1e9
                self.assertTrue(self.whole()); self.pc.systemd = mock.Mock(poll=lambda: 0)

    def test_a_mark_that_is_replaced_while_it_is_settled_is_not_taken_for_the_other(self):
        self.stop.press("keys"); self.assertTrue(self.whole()); real = self.pc.mark_core
        def late(only_if_missing=False):
            real(only_if_missing)
            if only_if_missing:
                self.cores.rename(self.dir / "old"); self.cores.write_text("pressed again, on the safe screen")
        self.pc.mark_core = late
        for who in ({"keys_uid": os.getuid()}, {"core_uid": os.getuid()}):
            got = self.ask("stop", **who); self.assertEqual((got["durable"], self.stop.state()["durable"]), (False, False), "the reply says what the state says")
        self.pc.mark_core = real; self.assertTrue(self.whole())
        self.assertTrue(self.ask("stop", keys_uid=os.getuid())["durable"])

    def test_the_keys_mark_alone_says_nothing_about_the_core(self):
        self.stop.keyed.touch()
        self.assertEqual([self.stop.state()[k] for k in ("stopped", "ended")], [True, False])

    def test_clearing_gives_a_new_number(self):
        self.stop.press("keys"); old = self.stop.id
        self.yes(); self.assertTrue(self.core_clears()); self.assertNotEqual(self.stop.id, old)

    def test_systemd_must_have_answered_before_a_yes(self):
        """A stop that systemd has not carried out yet would end what is started after the clear."""
        self.pc.systemd = mock.Mock(poll=lambda: None); self.stop.press("keys")
        self.stop.tick(); self.assertFalse(self.stop.state()["complete"]); self.assertFalse(self.stop.permit(self.stop.id, "s1"))
        self.now += 31; self.pc.systemd = mock.Mock(poll=lambda: 1)
        self.stop.tick(); self.assertFalse(self.whole(), "no answer, or a no, is not a yes")
        self.pc.systemd = mock.Mock(poll=lambda: 0); self.assertTrue(self.whole())

    def test_an_update_that_may_still_be_written_is_not_finished(self):
        """RAUC writes outside the slice, and here the kernel cannot end it at once: it waits for the drive. RAUC with nothing to do is no reason."""
        real, slice_, rauc = stop.Pc(), self.dir / "slice", self.dir / "rauc"; note = self.dir / "installing"
        for g in (slice_, slice_ / "troll-update.service", rauc):
            g.mkdir(); (g / "cgroup.events").write_text("populated 1\n"); (g / "cgroup.kill").touch()
        for name in ("kill_ai", "ai_alive", "slice_alive", "writer_gone"):
            if hasattr(real, name):
                setattr(self.pc, name, getattr(real, name))
        self.pc.end_ai = self.pc.kill_ai
        with mock.patch.multiple(stop, create=True, SLICE=str(slice_), RAUC=str(rauc), UPDATE=str(slice_ / "troll-update.service")), \
                mock.patch.object(safe, "INSTALLING", note, create=True), mock.patch.object(stop.time, "sleep"):
            note.touch(); self.stop.press("keys"); self.assertEqual((rauc / "cgroup.kill").read_text(), "1")
            for g in (slice_, slice_ / "troll-update.service"):
                (g / "cgroup.events").write_text("populated 0\n")
            self.assertFalse(self.whole(), "it can still write"); self.assertFalse(self.stop.permit(self.stop.id, "s1"))
            (rauc / "cgroup.kill").write_text(""); self.stop.tick(); self.assertEqual((rauc / "cgroup.kill").read_text(), "1", "tried again")
            (rauc / "cgroup.events").write_text("populated 0\n"); self.assertTrue(self.whole()); self.assertFalse(note.exists())
            (rauc / "cgroup.events").write_text("populated 1\n"); (rauc / "cgroup.kill").write_text("")
            self.stop.press("keys"); self.assertTrue(self.whole()); self.assertEqual((rauc / "cgroup.kill").read_text(), "", "it was not at work")

    def test_the_safe_screens_key_tells_first_and_saves_then(self):
        """hardware-stop.sh. It says that its mark is saved only when the drive said so, and no drive holds up the word to the core."""
        text = (HERE.parent / "rootfs_overlay/usr/libexec/hexgenie/hardware-stop.sh").read_text()
        body = text.split("<<'PY'\n")[1].rsplit("\nPY", 1)[0].replace("/var/lib/hexgenie/STOP", str(self.cores)).replace("/run/hexgenie/", str(self.dir) + "/")
        (self.dir / "coordinator.json").write_text('{"token": "t"}')
        for works, replaced in ((True, False), (False, False), (True, True)):
            order, synced, server = [], set(), socket.socket(socket.AF_UNIX); self.addCleanup(server.close)
            (self.dir / "coordinator.sock").unlink(missing_ok=True); server.bind(str(self.dir / "coordinator.sock")); server.listen()
            def core():
                line, _ = server.accept()
                with line:
                    said = b""
                    while not said.endswith(b"{}"):
                        said += line.recv(4096)
                    if replaced:                          # by whoever answers this STOP
                        (self.dir / "other").write_text("x"); (self.dir / "other").replace(self.cores)
                    order.append("told"); line.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}")
            t = threading.Thread(target=core, daemon=True); t.start()
            def fsync(fd):
                order.append("saved"); synced.add(os.fstat(fd).st_ino)
                if not works:
                    raise OSError(5, "io")
            said = io.StringIO()
            with mock.patch.object(os, "fsync", fsync), contextlib.redirect_stdout(said), self.assertRaises(SystemExit) as end:
                exec(compile(body, "hardware-stop", "exec"), {"__name__": "x"})
            t.join(5); row = json.loads(said.getvalue())
            self.assertEqual((order[0], "saved" in order, row.get("saved"), end.exception.code == 0), ("told", True, works, works))
            self.assertIn(self.cores.stat().st_ino, synced, "what it says is about the mark that is there")

    def test_a_mark_that_was_not_written_is_tried_again(self):
        self.pc.alive = True
        with mock.patch.object(self.stop, "_write", side_effect=OSError(28, "full")), mock.patch.object(self.pc, "mark_core", side_effect=OSError(28, "full")):
            self.stop.press("keys")
            self.assertEqual((self.stop.state()["stopped"], self.stop.state()["complete"]), (True, False))
            self.assertFalse(self.stop.permit(self.stop.id, "s1"))
            self.pc.alive = True; self.stop.tick()
            self.assertFalse(self.pc.alive, "nothing starts, although no mark says so")
        self.assertTrue(self.whole() and self.own.exists() and self.cores.exists())

    def test_nothing_is_promised_while_the_cores_own_mark_is_missing(self):
        """The core looks at its own mark and at memory, not at root's. A core that began now would not be stopped."""
        with mock.patch.object(self.pc, "mark_core", side_effect=OSError(28, "full")):
            self.stop.press("root"); self.pc.core = boot() + 1; self.assertFalse(self.whole())
            self.assertTrue(self.own.exists()); self.assertFalse(self.stop.old_core(), "that the old one is gone is still known")
            self.assertEqual([self.stop.state()[k] for k in ("stopped", "ended", "durable")], [True, False, False])
        self.assertTrue(self.whole())

    def test_a_broken_drive_does_not_keep_the_jobs_alive(self):
        self.pc.alive = True
        with mock.patch.object(self.stop, "_write", side_effect=OSError(5, "io")), \
                mock.patch.object(self.pc, "mark_core", side_effect=OSError(28, "full")):
            self.stop.press("keys")
        self.assertEqual(self.pc.did, ["kill", "kill_core", "kill", "systemd"])
        self.assertEqual(self.stop.last["problems"], ["own mark: OSError", "core mark: OSError"])

    def test_what_starts_while_stopped_is_ended(self):
        self.stop.press("keys"); self.assertTrue(self.whole()); self.pc.did.clear(); self.pc.alive = True
        self.stop.tick()
        self.assertEqual(self.pc.did, ["kill", "systemd"]); self.assertFalse(self.stop.state()["complete"], "until systemd has answered again")
        self.assertTrue(self.whole())

    def ask(self, word, keys_uid=-1, core_uid=-1):
        a, b = socket.socketpair()
        with a, b:
            stop.answer(a, word, self.stop, keys_uid, core_uid)
            b.settimeout(5)
            return json.loads(b.recv(4096))

    @unittest.skipIf(os.geteuid() == 0, "root may say every word, so this needs an account that may not")
    def test_who_may_say_what(self):
        me = os.getuid()
        self.assertFalse(self.ask("stop")["ok"])                          # just any account
        self.assertFalse(self.own.exists())
        self.assertTrue(self.ask("stop", keys_uid=me)["ok"])
        self.assertTrue(self.ask("state")["stopped"])
        here = {"Id": "7", "User": str(me), "Class": "user", "Remote": "no", "Active": "yes", "LockedHint": "no", "Type": "wayland"}
        for change in ({"LockedHint": "yes"}, {"Remote": "yes"}, {"Active": "no"}, {"Class": "greeter"}, {"User": str(me + 1)}):
            with mock.patch.object(safe, "seat", lambda: {**here, **change}), mock.patch.object(safe, "owner_uid", lambda: me):
                self.assertFalse(self.ask("clear")["ok"], change)
        with mock.patch.object(safe, "seat", lambda: here), mock.patch.object(safe, "owner_uid", lambda: me):
            self.assertFalse(self.ask("clear")["ok"], "the owner's own programs cannot do it without the password")
            self.stop.tick(); self.pc.here = "7"
            self.assertFalse(self.ask(f"permit {self.stop.id} 7")["ok"])
            self.assertEqual(self.stop.may_clear, 0)
            with mock.patch.object(stop, "ROOT", me):
                self.assertFalse(self.ask("permit x 7")["ok"])
                self.assertFalse(self.ask(f"permit {self.stop.id}")["ok"], "for no session")
                self.assertFalse(self.ask(f"permit {self.stop.id} 8")["ok"], "for another session")
                self.assertTrue(self.ask(f"permit {self.stop.id} 7")["ok"])
        self.assertGreater(self.stop.may_clear, 0)
        self.stop.revoke()
        self.assertFalse(self.ask("rm -rf")["ok"])

    def test_done_means_that_what_was_running_is_gone(self):
        self.pc.alive = self.pc.stubborn = True
        with mock.patch.object(stop.time, "sleep"):
            row = self.ask("stop", keys_uid=os.getuid())
        self.assertEqual((row["durable"], row["ended"]), (True, False))
        self.stop.tick()
        self.assertFalse(self.stop.state()["complete"]); self.assertFalse(self.stop.permit(self.stop.id, "s1"))
        self.pc.stubborn = False
        self.assertTrue(self.whole())
        self.assertTrue(self.ask("stop", keys_uid=os.getuid())["ended"])

    def test_not_knowing_what_runs_is_not_nothing_runs(self):
        (self.dir / "g").mkdir()
        self.assertFalse(stop.alive(str(self.dir / "none")))
        (self.dir / "g/cgroup.events").mkdir()                            # it cannot be read
        self.assertTrue(stop.alive(str(self.dir / "g")))

    def test_stop_is_finished_when_the_core_from_before_is_gone(self):
        """Whoever pressed, and whatever the core said or did not say."""
        for by, at_once in (("keys", True), ("root", True), ("core", False), ("mark", False)):
            with self.subTest(by):
                self.setUp(); self.pc.core, self.pc.frozen_core = boot(), True          # it does not end, as when it waits for a dead drive
                self.cores.write_text("now") if by == "mark" else self.stop.press(by)
                self.stop.tick(); self.assertEqual("kill_core" in self.pc.did, at_once, "it may still have to answer the page that asked")
                for _ in range(6):
                    self.now += 2; self.assertFalse(self.whole(), "it is still there"); self.assertFalse(self.stop.permit(self.stop.id, "s1"))
                self.assertIn("kill_core", self.pc.did)
                self.assertTrue(self.stop.state()["durable"]); self.pc.core = None
                self.assertTrue(self.whole(), "none runs"); self.pc.core = boot() + 1
                self.pc.did.clear(); self.assertTrue(self.whole(), "one that began after the marks"); self.assertEqual(self.pc.did, [], "and it is left alone")

    def dies(self, times=8):
        """A core that systemd starts again and again, and that never lives for long."""
        for _ in range(times):
            self.pc.core = boot() + 1; self.now += 3; self.stop.tick(); self.pc.core = None; self.stop.tick()

    def test_a_core_that_keeps_dying_changes_nothing_about_a_finished_stop(self):
        self.stop.press("keys"); self.assertTrue(self.whole()); was = self.stop.id, self.stop.pair(); self.pc.did.clear()
        self.assertTrue(self.stop.permit(self.stop.id, "s1")); self.dies()
        self.assertTrue(self.stop.may_clear, "the yes of the owner holds"); self.assertTrue(self.stop.state()["complete"])
        self.assertEqual(((self.stop.id, self.stop.pair()), self.pc.did), (was, []))

    def test_the_owner_can_clear_stop_when_the_core_does_not_come_back(self):
        for name, left in (("no core at all", False), ("it dies in the middle of its own STOP, again and again", True)):
            with self.subTest(name):
                self.stop.press("keys"); self.assertTrue(self.whole())
                if left:
                    self.pend.write_text("{}"); self.dies()
                self.assertFalse(self.stop.free(self.stop.id, "s1"), "the core gets its three minutes"); self.assertTrue(self.stop.state()["complete"])
                self.stop.since -= safe.CORE_BACK - 1; self.assertFalse(self.stop.free(self.stop.id, "s1")); self.stop.since -= 1
                self.pc.did.clear(); self.assertTrue(self.stop.free(self.stop.id, "s1"))
                self.assertEqual([p.exists() for p in (self.own, self.cores, self.pend, self.dir / "core-STOP.left")], [False] * 3 + [True], "the core begins stopped if it ever works")
                self.dies(); self.assertEqual((self.stop.state()["stopped"], self.pc.did), (False, ["kill_core", "start_ai"]))
        self.stop.press("keys"); self.assertTrue(self.whole() and self.own.exists() and self.cores.exists(), "the next STOP is a whole one")

    @unittest.skipIf(os.geteuid() == 0, "root may say free, so this needs an account that may not")
    def test_without_the_core_stop_ends_only_with_a_yes_that_counts(self):
        self.pc.alive = self.pc.stubborn = True; self.stop.press("keys"); self.whole(); self.assertFalse(self.stop.free(self.stop.id, "s1"), "something still runs")
        self.pc.alive = self.pc.stubborn = False; self.assertTrue(self.whole()); self.later()
        self.assertFalse(self.stop.free("an older STOP", "s1")); self.assertFalse(self.stop.free(self.stop.id, "another login"))
        with mock.patch.object(self.pc, "clear_core", side_effect=OSError(30, "read-only")):
            self.assertFalse(self.stop.free(self.stop.id, "s1"))
        self.assertTrue(self.whole() and self.own.exists() and self.cores.exists()); self.later(); was = self.stop.id
        self.assertFalse(self.ask(f"free {was} s1", core_uid=os.getuid())["ok"], "the core cannot free itself"); self.assertTrue(self.own.exists())
        with mock.patch.object(stop, "ROOT", os.getuid()):
            self.assertTrue(self.ask(f"free {was} s1")["ok"], "and only that was wrong with it")

    def test_the_desktop_says_what_happens_while_the_ai_is_away(self):
        self.assertIsNone(self.pc.said); self.pc.alive = True
        with mock.patch.object(self.stop, "_write", side_effect=lambda *a, real=self.stop._write: self.assertTrue(self.pc.said, "before the drive is touched") or real(*a)):
            self.stop.press("keys")
        self.assertTrue(self.whole()); self.later(); self.stop.free(self.stop.id, "s1"); self.assertIs(self.pc.said, False)
        with mock.patch.object(safe, "NOTICES", self.dir / "notices"):
            pc = stop.Pc(); pc.say(True); said = json.loads((self.dir / "notices/stop.json").read_text())
            self.assertEqual(said["title"], "STOP is on"); self.assertIn("The AI itself restarts", said["text"]); pc.say(False); self.assertFalse((self.dir / "notices/stop.json").exists())
        with mock.patch.object(safe, "notice", side_effect=OSError(28, "full")):
            stop.Pc().say(True)
        self.assertIn("RuntimeDirectory=troll-safety\nRuntimeDirectoryPreserve=yes", (UNITS / "troll-stop.service").read_text(), "or it may not write there")

    def test_the_core_gets_its_answer_before_it_is_ended(self):
        self.pc.core = boot(); got = self.ask("stop", core_uid=os.getuid())
        self.assertEqual((got["ended"], got["durable"]), (True, True)); self.assertFalse(self.stop.state()["ended"])
        self.assertNotIn("kill_core", self.pc.did); self.now += 5; self.assertTrue(self.whole()); self.assertIsNone(self.pc.core)

    def test_when_a_process_began_is_read_from_the_kernel(self):
        group = self.dir / "group"; self.assertFalse(safe.older(str(group), 1e12)); group.mkdir(); self.assertFalse(safe.older(str(group), 1e12))
        before = boot(); time.sleep(0.05); p = subprocess.Popen(["sleep", "60"]); self.addCleanup(p.wait); self.addCleanup(p.kill); time.sleep(0.05)
        (group / "cgroup.procs").write_text(f"{p.pid}\n"); self.assertEqual([safe.older(str(group), t) for t in (before, boot())], [False, True])
        (group / "cgroup.procs").write_text("999999999\n"); self.assertFalse(safe.older(str(group), 1e12))
        (group / "cgroup.procs").unlink(); (group / "cgroup.procs").mkdir(); self.assertTrue(safe.older(str(group), 0), "not known is not gone")

    def test_silent_callers_hold_nobody_up(self):
        path = str(self.dir / "sock")
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(path); server.listen(64)
            quiet = [socket.socket(socket.AF_UNIX) for _ in range(20)]
            threading.Thread(target=run_service, args=(server, self.stop, os.getuid(), -1), daemon=True).start()
            for q in quiet:
                q.connect(path)
            begun = time.monotonic()
            self.assertEqual(keys.press(path, mark=self.dir / "keys"), "done")
            while not self.own.exists() and time.monotonic() - begun < 20:
                time.sleep(0.02)
            self.assertTrue(self.own.exists())
            self.assertLess(time.monotonic() - begun, 10)
            for q in quiet:
                q.close()


def loaded(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); sys.modules[name] = mod; spec.loader.exec_module(mod)
    return mod


class CoreTellsStop(StopFolder):
    """The core's half and the real STOP service, over a real socket."""
    def setUp(self):
        super().setUp()
        self.native = loaded("native_stop", HERE.parents[2] / "scaffold/coordinator/native_stop.py")
        self.path, self.mark = str(self.dir / "sock"), self.cores
        for p in (mock.patch.dict(os.environ, {"HEXGENIE_STOP_SERVICE": self.path}), mock.patch.object(self.native, "NOW_STOP", self.dir / "now", create=True),
                  mock.patch.object(self.native, "CLEARING", self.dir / "clearing", create=True),
                  mock.patch.object(self.native, "SYSTEM_STOP", self.own, create=True)):       # the last one: this test on the code before
            p.start(); self.addCleanup(p.stop)

    def service(self, serve=True, who="core"):
        server = socket.socket(socket.AF_UNIX); self.addCleanup(server.close)
        server.bind(self.path); server.listen(4)
        if serve:
            t = threading.Thread(target=run_service, args=(server, self.stop, *((-1, os.getuid()) if who == "core" else (os.getuid(), -1))), daemon=True); t.start()
            def end():                                                    # or it still writes while the folder of the test goes
                self.stop.tick = mock.Mock(side_effect=ValueError); t.join(10)
            self.addCleanup(end)
        return server

    def test_a_clear_on_a_busy_drive_does_not_bring_stop_back(self):
        """30 Dec 2026, virtual PC: the core took its mark away and its note "I am clearing" reached the drive seconds later. The STOP service
        looked in between and took the clear for done, and the note was then a new STOP."""
        self.service(); self.stop.press("keys"); native = self.native
        def until(what):
            end = time.monotonic() + 10
            while not what() and time.monotonic() < end:
                time.sleep(0.02)
            return what()
        for works in (True, False):
            with self.subTest(works=works):
                self.assertTrue(until(lambda: self.stop.state()["complete"])); self.pc.did.clear()
                self.assertTrue(self.stop.permit(self.stop.id, "s1")); latched, seen = [True], []
                def begin(*, actor, validate_release):
                    validate_release(True, 1); latched[0] = False; return {"stop_latched": False}
                def order(*, actor):
                    time.sleep(2.5); seen.append(self.own.exists())       # the service looks every second
                    self.pend.touch(); time.sleep(1.5); seen.append(self.own.exists())
                    if not works:
                        raise OSError("the drive")
                    self.pend.unlink()
                core = mock.Mock(control_state=lambda: {"generation": 1, "stop_latched": latched[0]}, clear_stop=begin)
                mode = mock.Mock(exit_safe_mode=order)
                go = lambda: native.release(self.mark, {"hardware_stamp": native.stamp(self.mark), "control_generation": 1}, core, mode, lambda: None)
                if works:
                    go(); self.assertTrue(until(lambda: not self.own.exists())); time.sleep(2.5)
                    self.assertFalse(self.stop.state()["stopped"]); self.assertEqual(self.pc.did, ["start_ai"])
                    self.stop.press("keys")
                else:
                    self.assertRaises(OSError, go); time.sleep(2.5)
                    self.assertTrue(self.own.exists() and self.mark.exists()); self.assertNotIn("start_ai", self.pc.did)
                    self.assertTrue(until(lambda: self.stop.state()["complete"]))      # the service has nothing left to write
                self.assertEqual(seen, [True, True]); self.assertFalse(self.stop.clearing.exists())

    def test_a_clear_that_the_core_gave_up_during_the_look_is_no_clear(self):
        """Check 11: the look at the marks was from before the core put its own back."""
        self.stop.press("keys"); self.assertTrue(self.whole()); self.assertTrue(self.stop.permit(self.stop.id, "s1")); self.pc.did.clear()
        self.cores.unlink(); self.stop.clearing.touch()
        def gave_up(session):                                             # between the look at the marks and the one at the sign
            if self.stop.clearing.exists():
                self.cores.write_text("back"); self.stop.clearing.unlink()
            return True
        with mock.patch.object(self.pc, "owner_here", gave_up):
            self.stop.tick()
        self.assertTrue(self.own.exists()); self.assertTrue(self.whole()); self.assertNotIn("start_ai", self.pc.did)

    def test_no_service_no_word(self):
        with mock.patch.dict(os.environ, {"HEXGENIE_STOP_SERVICE": ""}):      # on Windows and in the sealed image
            self.assertIsNone(self.native.tell_system(self.mark))
        self.assertFalse(self.mark.exists())

    def test_it_counts_only_when_it_is_on_the_drive(self):
        self.service()
        self.assertIsNone(self.native.tell_system(self.mark))
        self.assertTrue(self.own.exists() and self.cores.exists())

    def test_a_service_that_is_away_or_silent_makes_the_stop_incomplete(self):
        self.assertIn("stop_service", self.native.tell_system(self.mark))
        self.assertTrue(self.mark.exists(), "the core's own mark is what everything outside looks for")
        self.mark.unlink()
        self.service(serve=False)                                         # it is there and never answers
        begun = time.monotonic()
        self.assertIn("no answer", self.native.tell_system(self.mark))
        self.assertLess(time.monotonic() - begun, 2.9, "the STOP service ends a core that needs 3 seconds")
        self.stop.tick()
        self.assertTrue(self.own.exists())

    def test_a_core_that_begins_again_and_again_is_not_a_new_stop(self):
        """It was cut off in the middle of its own STOP each time (stop_pending.json). A yes of the owner must outlast that."""
        self.service(); self.native.settle(self.mark, True); self.assertTrue(self.whole()); was = self.stop.id
        for _ in range(5):
            self.native.settle(self.mark, True); time.sleep(0.05)
        self.assertEqual((self.stop.id, self.stop.state()["complete"]), (was, True))

    def test_a_core_that_begins_while_the_service_waits_for_the_drive_stays_stopped(self):
        """Seen on the test PC under a heavy backup: the service was at its marks for half a minute, and the new core got no answer."""
        drive, real = threading.Event(), self.stop._write
        self.addCleanup(drive.set); self.service()
        with mock.patch.object(self.stop, "_write", side_effect=lambda *a: drive.wait(30) and real(*a)):
            self.assertIn("no answer", self.native.tell_system(self.mark))
            self.mark.unlink(); self.pc.core = boot()                     # the keys' STOP is only in memory so far, and systemd began the next core
            begun = time.monotonic(); self.native.settle(self.mark, True)
            self.assertLess(time.monotonic() - begun, 4); self.assertTrue(self.mark.exists(), "it begins under its own mark, so stopped")
            drive.set(); end = time.monotonic() + 15
            while not self.stop.state()["complete"] and time.monotonic() < end:
                self.now += 1; time.sleep(0.05)
        self.assertTrue(self.stop.state()["complete"]); self.assertIsNone(self.pc.core, "it may not know of the whole STOP, so it begins once more")
        self.pc.core, was = boot() + 0.01, (self.stop.id, self.pc.did.count("kill_core")); self.native.settle(self.mark, True); self.now += 60; time.sleep(1.5)
        self.assertEqual(((self.stop.id, self.pc.did.count("kill_core")), self.stop.state()["complete"], self.pc.core is not None), (was, True, True))

    def test_a_mark_from_before_is_no_answer(self):
        """The service wrote its mark and hangs right there, before it ended anything. Or the mark is from last week."""
        self.service(serve=False)
        self.own.touch(); self.pc.alive = True
        self.assertIn("no answer", self.native.tell_system(self.mark) or "called done, and the job still runs")
        self.assertTrue(self.mark.exists())

    def test_work_that_does_not_end_is_said(self):
        self.service()
        self.pc.alive = self.pc.stubborn = True
        self.assertIn("still running", self.native.tell_system(self.mark) or "")
        for junk in (b"{}\n", b"[]\n", b"no\n", b"", b'{"durable": true}\n', b'{"durable": true, "ended": 1}\n'):
            a, b = socket.socketpair(); b.sendall(junk); b.shutdown(socket.SHUT_WR)
            with mock.patch.object(socket, "socket", lambda *_: a), mock.patch.object(a.__class__, "connect", lambda *_: None), a, b:
                self.assertIsNotNone(self.native.tell_system(self.mark), junk)

    def test_when_no_drive_takes_a_mark_it_is_kept_in_memory(self):
        self.assertIn("own mark", self.native.tell_system(self.dir / "gone/STOP"))
        self.assertTrue((self.dir / "now").exists())
        self.native.retire(self.dir / "STOP-of-the-core", None)           # cleared: that one goes too
        self.assertFalse((self.dir / "now").exists())

    def test_the_core_says_in_memory_that_it_is_at_it(self):
        now, n = self.dir / "now", self.native
        n.begin(self.mark); self.assertTrue(now.exists() and n.in_memory())
        n.begin(self.mark); n.finish(self.mark, True, True); self.assertTrue(now.exists(), "a second STOP is still at it")
        n.finish(self.mark, True, True); self.assertFalse(now.exists() or n.in_memory())
        n.begin(self.mark); n.finish(self.mark, True, False); self.assertTrue(now.exists(), "a job did not end"); n._begun = 0
        n.begin(self.mark); n.finish(self.dir / "gone/STOP", False, True); self.assertTrue(now.exists(), "it is not on the drive"); n._begun = 0
        n.begin(self.mark); n.finish(self.mark, False, True); self.assertTrue(self.mark.exists()); self.assertFalse(now.exists())
        with mock.patch.object(n, "KEYS_STOP", self.dir / "keys"):
            self.assertFalse(n.in_memory()); (self.dir / "keys").touch(); self.assertTrue(n.in_memory())

    def test_a_drive_that_cannot_be_written_is_said(self):
        self.service()
        with mock.patch.object(self.stop, "_write", side_effect=OSError(5, "io")), mock.patch.object(self.pc, "mark_core", side_effect=OSError(5, "io")):
            self.assertIn("could not be written", self.native.tell_system(self.mark))

    def test_a_cut_stop_is_settled_before_the_core_works(self):
        self.native.settle(self.mark, False)
        self.assertFalse(self.mark.exists())
        self.native.settle(self.mark, True)                               # the service is away: at least the core's own mark
        self.assertTrue(self.mark.exists())
        with self.assertRaises(RuntimeError):
            self.native.settle(self.dir / "gone/STOP", True)


class ThreeMinutes(StopFolder):
    def test_they_go_on_while_the_pc_sleeps(self):
        """The yes is over then, in the STOP service and in the Safety service."""
        self.stop = stop.Stop(self.pc, self.own, self.cores, self.pend, keyed=self.dir / "keys-STOP", core_now=self.dir / "now")
        self.stop.press("keys"); self.assertTrue(self.whole()); self.assertTrue(self.stop.permit(self.stop.id, "s1", None, "r"))
        real = time.clock_gettime
        with mock.patch.object(time, "clock_gettime", lambda which: real(which) + (stop.CLEAR_SECONDS + 1) * (which == time.CLOCK_BOOTTIME)):
            self.assertFalse(self.stop.use("r"))
        with mock.patch.object(time, "clock_gettime", side_effect=[0.0, 181.0]), mock.patch.object(select, "select", side_effect=AssertionError("it goes on")):
            safe.part("troll-safety").hold(mock.Mock(), None, None)


class OwnersYes(StopFolder):
    """Trollie's window, the Safety service and the STOP service together, over real sockets. Only the password window is replaced."""
    def setUp(self):
        super().setUp()
        sys.path.append(str(HERE.parent / "rootfs_overlay/usr/libexec/hexgenie"))
        self.kiosk = loaded("kiosk_intent", HERE.parent / "rootfs_overlay/usr/libexec/hexgenie/kiosk_intent.py")
        self.door, self.typed, self.here = safe.part("troll-safety"), [], [True]
        self.paths = str(self.dir / "stop.sock"), str(self.dir / "safety.sock")
        real = safe.ask_stop
        self.pc.here = "s1"
        peer = mock.Mock(session="s1", password=lambda action, **k: self.typed.append(action) or self.answer, is_owner_here=lambda certain=False: self.here[0])
        self.answer = True
        for p in (mock.patch.object(stop, "ROOT", os.getuid()), mock.patch.object(safe, "ask_stop", lambda word, keep=False: real(word, keep, self.paths[0]))):
            p.start(); self.addCleanup(p.stop)
        servers = []
        for path in self.paths:
            s = socket.socket(socket.AF_UNIX); self.addCleanup(s.close); s.bind(path); s.listen(4); servers.append(s)
        threading.Thread(target=run_service, args=(servers[0], self.stop, -1, -1), daemon=True).start()
        def safety():                                                     # what troll-safety.py's main() does for one caller
            while True:
                try:
                    line, _ = servers[1].accept()
                except OSError:
                    return
                with line:
                    self.door.HELD.clear()
                    line.sendall(json.dumps(self.door.answer(peer, line.recv(4096).strip())).encode() + b"\n")
                    if self.door.HELD:
                        self.door.hold(peer, line, self.door.HELD[0]); self.door.HELD[0].close()
        threading.Thread(target=safety, daemon=True).start()
        self.stop.press("keys"); self.assertTrue(self.until(lambda: self.stop.state()["complete"]))

    def yes(self, review=""):
        return self.kiosk.NativeIntent._owners_yes(review, *self.paths)

    def until(self, what):
        end = time.monotonic() + 10
        while not what() and time.monotonic() < end:
            time.sleep(0.02)
        return what()

    def test_with_the_password_it_is_cleared(self):
        with self.yes():
            self.cores.unlink()                                           # the core does its part
        self.assertFalse(self.own.exists())
        self.assertEqual(self.typed, ["stop"])

    def test_without_the_password_nothing_happens(self):
        self.answer = False
        with self.assertRaisesRegex(self.kiosk.IntentError, "no yes with your password"), self.yes():
            self.fail("the core was asked")
        self.assertTrue(self.own.exists() and not self.stop.may_clear)

    def test_a_clear_that_worked_is_not_called_a_failure_on_a_busy_pc(self):
        """30 Dec 2026, virtual PC: STOP was off, and the window said "The local connection failed" because the next answer came late."""
        kiosk, review = self.kiosk, self.kiosk.StopReview(1, 2, 3, None)
        row = {"ok": True, "stop_latched": False, "control_state": {"generation": 3}, "safe_mode": {"active": False}}
        for answers, want in (([TimeoutError(), ConnectionResetError(), json.JSONDecodeError("cut off", "{", 1), http.client.IncompleteRead(b"{"), ({}, None)], None), ([({}, None)], None), ([TimeoutError(), ({}, review)], "couldn't verify"),
                              ([TimeoutError()] * 9, "STOP was cleared, but the PC is too busy"), ([kiosk.SessionChanged("other profile")], "other profile"), ([TimeoutError()] * 9, "pressed again and is on")):
            me, now = kiosk.NativeIntent.__new__(kiosk.NativeIntent), [0]
            me.profile_kind = "adult"
            with mock.patch.multiple(me, create=True, status=mock.Mock(side_effect=[({}, review), *answers]), _exchange=lambda *a, **k: row, _owners_yes=lambda *a: contextlib.nullcontext()), \
                 mock.patch.object(kiosk, "stop_marked", lambda *a: want == "pressed again and is on"), \
                 mock.patch.object(kiosk.time, "sleep", lambda s: now.__setitem__(0, now[0] + 10)), mock.patch.object(kiosk.time, "monotonic", lambda: now[0]):
                if want:
                    with self.assertRaisesRegex(kiosk.IntentError, want):
                        me._release(review, "keyboard")
                else:
                    self.assertEqual(me._release(review, "keyboard").message, "STOP cleared. No job was restarted.")

    def test_a_core_that_never_answers_the_clear_leaves_stop_on_and_the_owner_hears_what_to_do(self):
        with self.assertRaisesRegex(self.kiosk.IntentError, "AI did not answer.*clear it again.*Safety.*without the AI"), self.yes():
            raise TimeoutError()
        self.assertTrue(self.until(lambda: not self.stop.may_clear)); self.here[0] = False
        with self.assertRaisesRegex(self.kiosk.IntentError, "at its own unlocked screen"), self.yes():
            self.fail("nobody gives a yes at a locked screen")
        self.cores.unlink()                                               # it does its part after all, much too late
        self.assertTrue(self.until(self.cores.exists))
        self.assertTrue(self.own.exists())

    def test_the_yes_ends_with_the_window_and_with_the_lock(self):
        with self.assertRaises(ZeroDivisionError), self.yes():
            self.assertTrue(self.stop.may_clear)
            1 / 0                                                         # the core said no, or the window was closed
        self.assertTrue(self.until(lambda: not self.stop.may_clear))
        with self.assertRaisesRegex(self.kiosk.IntentError, "still on"), self.yes():
            self.here[0] = False                                          # Super+L
            self.assertTrue(self.until(lambda: not self.stop.may_clear))
        self.assertTrue(self.own.exists())

    def test_pressed_again_while_typing(self):
        real = self.door.sure
        def again(*a, **k):
            real(*a, **k); self.stop.press("keys"); self.until(lambda: self.stop.state()["complete"])
        with mock.patch.object(self.door, "sure", again):
            with self.assertRaisesRegex(self.kiosk.IntentError, "pressed again"), self.yes():
                self.fail("the core was asked")

    def alone(self):
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(self.paths[1]); s.sendall(b'{"do": "clear-stop-alone"}\n'); return json.loads(s.makefile().readline())

    def test_a_core_that_does_not_come_back_locks_nobody_in(self):
        self.assertIn("three minutes", self.alone()["why"]); self.assertEqual(self.typed, []); self.stop.since -= safe.CORE_BACK
        self.answer = False; self.assertIn("no yes", self.alone()["why"]); self.assertTrue(self.own.exists())
        self.answer = True; said = self.alone(); self.assertTrue(said["ok"], said); self.assertIn("The AI itself stays stopped", said["say"])
        self.assertFalse(self.own.exists() or self.cores.exists() or self.stop.state()["stopped"]); self.assertEqual(self.typed, ["stop"] * 2)
        self.assertIn("not on", self.alone()["why"])
        with self.yes():                                                  # weeks later the core works again, and Trollie clears what is left
            pass
        self.assertEqual(self.typed, ["stop"] * 3, "never without the password")

    def test_a_slow_drive_at_the_press_and_at_the_clear_does_not_bring_stop_back(self):
        """Seen on the test PC: a backup kept the drive busy, the keys and the core got no answer in time, the owner cleared STOP with the
        password, and two minutes later STOP was on. The core had taken its mark away after the yes had run out."""
        def slow(*a, real=self.stop._write):
            time.sleep(3.3); real(*a)
        self.pc.child.poll = lambda: 1                                    # the service before round 7 asked the core, and it did not answer
        keyed = self.dir / "keys-STOP"
        for pressed in (False, True):
            with self.subTest(pressed=pressed):
                with mock.patch.object(self.stop, "_write", side_effect=slow):
                    self.assertEqual(keys.press(self.paths[0], mark=keyed), "left for the fallback")
                    self.assertTrue(self.until(self.own.exists))
                keyed.rename(f"{keyed}.saved")                            # the guard, once both marks are on the drive
                self.assertTrue(self.until(lambda: self.stop.state()["complete"]))
                if pressed:
                    with self.assertRaises(self.kiosk.IntentError), self.yes():
                        self.now += 100; self.assertEqual(keys.press(self.paths[0], mark=keyed), "done")
                        raise self.kiosk.IntentError("STOP changed")      # the core sees that the mark is another one
                else:
                    with contextlib.suppress(self.kiosk.IntentError), self.yes():     # what counts is what is on the drive in the end
                        self.now += 100; time.sleep(1.5); self.cores.unlink()
                for _ in range(3):                                        # everything that could still try again has its turn
                    self.now += 600; self.pc.core = boot() + 1; time.sleep(1.2)
                self.assertEqual([self.stop.state()["stopped"], self.own.exists(), self.cores.exists()], [pressed] * 3)

    def test_the_core_lets_go_only_with_a_yes_for_this_very_review(self):
        """The core asks the STOP service itself, also when STOP is off for everything else. Any program of the owner can talk to the core."""
        native, path = loaded("native_stop", HERE.parents[2] / "scaffold/coordinator/native_stop.py"), str(self.dir / "core.sock")
        server = socket.socket(socket.AF_UNIX); self.addCleanup(server.close); server.bind(path); server.listen()
        def core_asks():
            with contextlib.suppress(OSError):
                while True:
                    line, _ = server.accept()
                    with line:
                        stop.answer(line, line.recv(200).decode().strip(), self.stop, -1, os.getuid())
        threading.Thread(target=core_asks, daemon=True).start()
        env = mock.patch.dict(os.environ, {"HEXGENIE_STOP_SERVICE": path}); env.start(); self.addCleanup(env.stop)
        reviews, sent = [{"profile_generation": 0, "stop_generation": n, "control_generation": n, "hardware_stamp": None, "input_modality": "keyboard"} for n in (1, 2)], []
        def refused(review):
            with self.assertRaises(OSError):
                native.has_yes(review)
        def confirm(during, review=reviews[0]):
            """Trollie's own way through, with the core's side in place of the request to it."""
            me = self.kiosk.NativeIntent(); fields = {k: v for k, v in review.items() if k != "input_modality"}
            me.status, me.profile_kind, me.check = lambda: ({}, self.kiosk.StopReview(**fields)), "adult", lambda: None
            me._exchange = lambda path, body: (sent.append(body["native_review"]), during(), (_ for _ in ()).throw(self.kiosk.IntentError("seen enough")))
            with mock.patch.object(self.kiosk.NativeIntent, "_owners_yes", staticmethod(lambda asked: real(asked, *self.paths))), self.assertRaises(self.kiosk.IntentError):
                me._release(self.kiosk.StopReview(**fields), "keyboard")
            self.assertTrue(self.until(lambda: not self.stop.may_clear), "it ends with the window")
        real = self.kiosk.NativeIntent._owners_yes
        for off in (False, True):
            with self.subTest(off=off):
                if off:
                    self.stop.since -= safe.CORE_BACK; self.assertTrue(self.stop.free(self.stop.id, "s1")); self.assertFalse(self.stop.state()["stopped"])
                refused(reviews[0]); self.typed.clear()
                def during():
                    refused(reviews[1]); native.has_yes(sent[-1]); refused(sent[-1])         # another review, this one, and once more
                    return True
                confirm(during); self.assertEqual(self.typed, ["stop"]); self.assertEqual(sent[-1], reviews[0]); refused(reviews[0])
                def locked():
                    self.pc.here = None; refused(sent[-1]); self.pc.here = "s1"; return True
                confirm(locked)
                def pressed():
                    self.stop.keyed.touch(); refused(sent[-1]); self.stop.keyed.unlink(); return True
                self.assertEqual(self.stop.state()["stopped"], not off)
                confirm(pressed); self.answer = False; sent.clear(); confirm(lambda: True); self.assertEqual(sent, [], "without the password the core is not asked"); self.answer = True

    def test_the_safe_screen_says_how(self):
        with self.assertRaisesRegex(self.kiosk.IntentError, "log in as usual"), self.kiosk.NativeIntent._owners_yes("", self.paths[0], str(self.dir / "closed")):
            self.fail("the core was asked")
        with self.kiosk.NativeIntent._owners_yes("", str(self.dir / "no-service"), "/nowhere"):
            pass                                                          # the sealed image: as before


class OneSession(Folder):
    def peer(self, group):
        """This process, as if the kernel had it in that control group."""
        a, b = socket.socketpair(); self.addCleanup(a.close); self.addCleanup(b.close)
        peer = safe.Peer(a); self.addCleanup(peer.close)
        peer.group = f"0::/user.slice/user-{os.getuid()}.slice/{group}\n"
        return peer

    def two_logins(self, front="3", all_=("3", "4"), **more):
        """What loginctl says when the same person is logged in twice, both on this PC's own screen."""
        me = os.getuid()
        self.front, self.all_, self.asked = [front], list(all_), []
        def run(*argv, **k):
            argv = [str(a) for a in argv]
            if argv[0] == "pkcheck":
                self.asked.append(argv); self.typing()
                return 0, ""
            if "show-seat" in argv:
                return 0, self.front[0]
            if "show-user" in argv:
                return 0, " ".join(self.all_ + ["m1"])
            name = argv[2]
            if name in more:
                return more[name]
            return 0, (f"Id={name}\nUser={me}\nClass={'manager' if name == 'm1' else 'user'}\nType=wayland\nRemote=no\nActive={'yes' if name == self.front[0] else 'no'}\n"
                       f"LockedHint=no\nLeader={os.getpid()}")
        self.typing = lambda: None
        return mock.patch.multiple(safe, run=run, owner_uid=lambda: me)

    def test_whose_login_asks_is_never_read_from_the_front(self):
        """Two logins of the same person at once. The program of login 4 asks while login 3 is in front: that was taken for 3."""
        app = f"user@{os.getuid()}.service/app.slice/troll-home.service"
        with self.two_logins(front="3"):
            other = self.peer("session-4.scope")
            self.assertFalse(other.is_owner_here()); self.assertFalse(other.password("stop")); self.assertEqual((self.asked, other.session), ([], None))
            mine = self.peer("session-3.scope")
            self.assertTrue(mine.password("stop")); self.assertEqual(mine.session, "3")
            for back in (["4"], ["3"]):                                   # switched while the password is typed, and at any time after
                self.front[:] = back
                self.assertEqual((mine.is_owner_here(certain=True), other.is_owner_here(certain=True)), (back == ["3"], back == ["4"]))
            self.typing = lambda: self.front.__setitem__(0, "4")
            self.assertFalse(self.peer("session-3.scope").password("stop"), "the other login came to the front meanwhile")
            self.front[0], self.typing = "3", lambda: None
            shared = self.peer(app)                                       # it can be of either login
            self.assertFalse(shared.password("stop") or shared.is_owner_here(certain=True) or shared.session)
            self.assertTrue(shared.is_owner_here(), "looking, and switching remote help off, needs no certainty")
            self.all_[:] = ["3"]
            self.assertTrue(shared.password("stop")); self.assertEqual(shared.session, "3")
            self.typing = lambda: self.all_.append("4")                   # a second login while the password is typed
            self.assertFalse(shared.password("stop"))
        with self.two_logins(front="3", all_=("3", "4"), **{"4": (1, "")}):
            self.assertFalse(self.peer(app).password("stop"), "a login that logind does not explain is one more login")
        with self.two_logins(front="3", all_=("3",), **{"3": (0, f"Id=3\nUser={os.getuid()}\nClass=user\nType=wayland\nRemote=no\nActive=yes\nLockedHint=no\nLeader={os.getpid()}")}):
            old = self.peer(app); old.born = "1"
            self.assertFalse(old.password("stop"), "it is older than this login, so it came from another one")
            for group in ("session-3.scope.evil", "user@99999.service/app.slice/x", f"user@{os.getuid()}.service", ""):
                self.assertFalse(self.peer(group).password("stop"), group)
            for whole in ("", "0::/system.slice/x.service\n", "0::/user.slice/user-99999.slice/session-3.scope\n", "0::/\n", "1:cpu:/user.slice\n"):
                p = self.peer(""); p.group = whole
                self.assertFalse(p.password("stop"), whole)
            inner = self.peer(f"user@{os.getuid()}.service/session-9.scope")   # the account can make a group with such a name in its own part
            self.assertTrue(inner.is_owner_here(certain=True)); self.assertEqual(inner.session, "3")
        door = safe.part("troll-safety")
        with self.two_logins(), mock.patch.object(safe, "ask_stop", lambda word, keep=False: {"stopped": True, "complete": True, "id": "x"} if word == "state" else self.fail("asked to clear")):
            got = door.answer(self.peer(app), b'{"do": "clear-stop"}')
        self.assertFalse(got["ok"]); self.assertIn("log out of the other one", got["why"]); self.assertEqual(self.asked, [])

    def test_a_program_that_has_ended_asks_for_nothing(self):
        """Its number, its account and its login are still known, also while it waits to be collected."""
        a, b = socket.socketpair(); self.addCleanup(a.close)
        path = str(self.dir / "s"); server = socket.socket(socket.AF_UNIX); self.addCleanup(server.close); server.bind(path); server.listen(); a.close()
        for when in ("before", "at the password", "while the yes lasts"):
            with self.subTest(when), self.two_logins(front="3"):
                child = subprocess.Popen([sys.executable, "-c", f"import socket,sys;s=socket.socket(1);s.connect({path!r});sys.stdin.read()"], stdin=subprocess.PIPE)
                self.addCleanup(child.wait); self.addCleanup(child.kill)
                line, _ = server.accept(); peer = safe.Peer(line); self.addCleanup(peer.close); self.addCleanup(line.close)
                peer.group = f"0::/user.slice/user-{os.getuid()}.slice/session-3.scope\n"
                self.assertTrue(peer.is_owner_here(certain=True))
                def end():
                    child.stdin.close(); os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
                if when == "at the password":
                    self.typing = end; self.assertFalse(peer.password("stop"))
                elif when == "before":
                    end(); self.assertFalse(peer.is_owner_here())
                else:
                    held, ours = socket.socketpair(); self.addCleanup(held.close); self.addCleanup(ours.close); mine, theirs = socket.socketpair()
                    self.addCleanup(mine.close); self.addCleanup(theirs.close); end(); begun = time.monotonic()
                    safe.part("troll-safety").hold(peer, mine, held, seconds=5); self.assertLess(time.monotonic() - begun, 2)

    def test_a_yes_never_counts_in_another_login_of_the_same_person(self):
        me, row = os.getuid(), {}
        peer = self.peer("session-3.scope")
        here = {"Id": "3", "User": str(me), "Class": "user", "Remote": "no", "Active": "yes", "LockedHint": "no", "Type": "wayland"}
        def pkcheck(*argv, **k):
            row.update(typing)
            return 0, ""
        with mock.patch.object(safe, "seat", lambda: dict(row)), mock.patch.object(safe, "owner_uid", lambda: me), mock.patch.object(safe, "run", pkcheck):
            row.update(here); typing = {}
            self.assertTrue(peer.is_owner_here() and peer.password("stop"))
            row["Id"] = "4"                                               # switched straight to a second login, nothing was locked
            self.assertFalse(peer.is_owner_here()); self.assertFalse(peer.password("stop"))
            row["Id"] = "3"; typing = {"Id": "4"}                         # while the password was typed
            self.assertFalse(peer.password("stop"))
        with mock.patch.object(safe, "seat", lambda: dict(row)), mock.patch.object(safe, "owner_uid", lambda: me):
            row.clear(); row.update({**here, "Id": "3"})
            self.assertTrue(stop.Pc().owner_here("3"))
            for change, session in (({"Id": "4"}, "3"), ({"LockedHint": "yes"}, "3"), ({}, ""), ({"Id": ""}, "")):
                row.clear(); row.update({**here, **change})
                self.assertFalse(stop.Pc().owner_here(session), (change, session))


def as_unit(unit, code, *args):
    """argv: Python with exactly the rights this unit file gives. A user namespace has a root of its own and other accounts, and there
    the kernel checks the rights as on the PC. Our other tests run as one normal user, who owns everything they touch."""
    text = (UNITS / unit).read_text()
    caps = re.search(r"(?m)^CapabilityBoundingSet=(.*)$", text)
    keep = ["--bounding-set=" + ",".join(["-all", *("+" + c.removeprefix("CAP_").lower() for c in caps[1].split())])] if caps else []
    return ["unshare", "--user", "--map-root-user", "--map-auto", "setpriv", *keep, "--inh-caps=-all",
            *(["--no-new-privs"] if "\nNoNewPrivileges=true\n" in text else []), sys.executable, "-IBc", code, *map(str, args)]


@unittest.skipIf(subprocess.run(["unshare", "--user", "--map-root-user", "--map-auto", "true"], capture_output=True).returncode, "no user namespaces with other accounts")
class RealRights(Folder):
    """What the services do with the rights of their own unit files, and no more."""
    def run_as(self, unit, code, *args):
        r = subprocess.run(as_unit(unit, code, *args), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout.splitlines()[-1])

    ASK = """import json, os, socket, sys, threading
sys.path.insert(0, sys.argv[1])
import troll_safe as safe
stop = safe.part("troll-stop")
class Off:
    holder = None
    def state(self): return {"stopped": False}
def one(uid, word):
    path = "hx" + os.urandom(8).hex()
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(chr(0) + path); server.listen()
        r, w = os.pipe()
        pid = os.fork()
        if not pid:
            try:
                os.setgid(uid); os.setuid(uid)
                with socket.socket(socket.AF_UNIX) as s:
                    s.settimeout(10); s.connect(chr(0) + path); s.sendall(b"x"); os.write(w, s.recv(4096) or b"no answer")
            finally:
                os._exit(0)
        line, _ = server.accept(); line.recv(1)
        stop.answer(line, word, Off(), 5001, 5002); line.close()
        os.waitpid(pid, 0)
        return os.read(r, 4096).decode()
print(json.dumps([one(uid, word) for uid, word in ((0, "state"), (1000, "state"), (1000, "clear"), (1000, "stop"), (1000, "permit x 1"))]))"""

    def test_everybody_gets_an_answer_from_the_stop_service(self):
        """It may not signal another account's program, and the kernel says so with an error. That program is there all the same."""
        root, state, *no = self.run_as("troll-stop.service", self.ASK, LIB)
        self.assertEqual([json.loads(root), json.loads(state)], [{"ok": True, "stopped": False}] * 2)
        self.assertEqual([json.loads(n) if n != "no answer" else n for n in no], [{"ok": False}] * 3)

    def test_the_cores_mark_is_settled_with_the_cores_own_rights(self):
        """Missing: made. There already: settled on the drive too, before anybody hears that it is."""
        made, again, owner, me = self.run_as("troll-stop.service", """import json, os, sys, tempfile
sys.path.insert(0, sys.argv[1])
import troll_safe as safe
stop = safe.part("troll-stop"); real, synced = os.fsync, []
home = tempfile.mkdtemp(); os.chmod(home, 0o777); os.seteuid(1000); os.mkdir(home + "/core"); os.seteuid(0)
safe.CORE_LATCH = safe.Path(home, "core/STOP")
os.fsync = lambda fd: synced.append(os.readlink(f"/proc/self/fd/{fd}").rpartition("/")[2].partition(".")[0])
out = []
for _ in range(2):
    synced.clear(); stop.Pc().mark_core(only_if_missing=True); out.append(sorted(synced))
print(json.dumps([*out, os.stat(safe.CORE_LATCH).st_uid, os.geteuid()]))
os.seteuid(1000); os.unlink(safe.CORE_LATCH); os.unlink(str(safe.CORE_LATCH) + ".guard"); os.rmdir(home + "/core"); os.seteuid(0); os.rmdir(home)""", LIB)
        self.assertEqual((made, again), (["STOP", "core"],) * 2); self.assertEqual((owner, me), (1000, 0))

    def test_the_cores_mark_is_taken_away_with_the_cores_own_rights(self):
        """Only the one the yes was about. The core's folder belongs to the core, and root has no right of its own there."""
        newer, gone, me = self.run_as("troll-stop.service", """import json, os, sys, tempfile
sys.path.insert(0, sys.argv[1])
import troll_safe as safe
stop = safe.part("troll-stop")
home = tempfile.mkdtemp(); os.chmod(home, 0o777); os.seteuid(1000); os.makedirs(home + "/core/coordinator", 0o700); os.close(os.open(home + "/core/coordinator/stop_pending.json", os.O_CREAT)); os.seteuid(0)
mark, pending = safe.CORE_LATCH, _ = safe.Path(home, "core/STOP"), safe.Path(home, "core/coordinator/stop_pending.json")
pc = stop.Pc(); pc.mark_core(); was = safe.which(mark); pc.mark_core()
try: pc.clear_core(mark, pending, was); newer = "taken"
except OSError: newer = [mark.exists(), pending.exists()]
pc.clear_core(mark, pending, safe.which(mark))
print(json.dumps([newer, sorted(os.listdir(home + "/core")) + os.listdir(home + "/core/coordinator"), os.geteuid()]))
os.seteuid(1000); __import__("shutil").rmtree(home + "/core"); os.seteuid(0); os.rmdir(home)""", LIB)
        self.assertEqual((newer, gone, me), ([True, True], ["STOP.guard", "STOP.left", "coordinator"], 0))

    def test_the_guard_can_end_its_own_helpers(self):
        """The one that writes changes to the core's account, and the guard may not signal other accounts."""
        owner, dropped, orphan = self.run_as("troll-stop-fallback.service", """import importlib.util, json, os, pwd, sys, tempfile, time
spec = importlib.util.spec_from_file_location("fallback", sys.argv[1]); it = importlib.util.module_from_spec(spec); spec.loader.exec_module(it)
root = tempfile.mkdtemp(); os.chmod(root, 0o777)
for d in ("var/lib/troll-os", "run/troll-stop-keys", "run/hexgenie"): os.makedirs(root + "/" + d)
os.chmod(root + "/var/lib", 0o777); os.seteuid(1000); os.mkdir(root + "/var/lib/hexgenie"); os.seteuid(0)
key = root + "/run/troll-stop-keys/STOP"; os.close(os.open(key, os.O_CREAT, 0o600))
who = pwd.struct_passwd(("hexgenie", "x", 1000, 1000, "", "/", "/bin/false"))
def guard():
    g = it.Guard(root); g.who = who; return g
def until(what):
    end = time.monotonic() + 10
    while not what() and time.monotonic() < end: time.sleep(0.02)
    return bool(what())
g = guard(); g.helper("write", g.write)
until(lambda: g.ended() or g.done)
owner = [g.done.get("write"), os.stat(root + "/var/lib/hexgenie/STOP").st_uid]
real = os.fsync
def hang(fd):
    if os.geteuid(): open(root + "/var/lib/hexgenie/hangs", "w").close(); time.sleep(60)
    real(fd)
os.fsync = hang; hangs = root + "/var/lib/hexgenie/hangs"
g = guard(); g.helper("write", g.write); until(lambda: os.path.exists(hangs))
g.drop("write"); dropped = until(lambda: g.ended() or not g.kids) and not g.done
os.unlink(hangs); r, w = os.pipe()
if not os.fork():
    os.close(r); g = guard(); g.helper("write", g.write); until(lambda: os.path.exists(hangs)); os.kill(os.getpid(), 9)
os.close(w); import select
orphan = bool(select.select([r], [], [], 10)[0])
print(json.dumps([owner, dropped, orphan])); sys.stdout.flush()
os.seteuid(1000)
for f in ("hangs", "STOP"): os.unlink(root + "/var/lib/hexgenie/" + f)
os.rmdir(root + "/var/lib/hexgenie"); os.seteuid(0)
import shutil; shutil.rmtree(root)""", LIB / "troll-stop-fallback.py")
        self.assertEqual(owner, [0, 1000]); self.assertTrue(dropped, "it lives on after the clear"); self.assertTrue(orphan, "it outlives the guard")

    def test_a_program_that_is_gone_is_still_gone(self):
        gone = self.run_as("troll-stop.service", """import json, os, socket, sys
sys.path.insert(0, sys.argv[1])
import troll_safe as safe
with socket.socket(socket.AF_UNIX) as server:
    server.bind(chr(0) + "hx" + str(os.getpid())); server.listen()
    pid = os.fork()
    if not pid:
        os.setuid(1000); s = socket.socket(socket.AF_UNIX); s.connect(chr(0) + "hx" + str(os.getppid())); os._exit(0)
    line, _ = server.accept(); os.waitpid(pid, 0)
    try:
        safe.Peer(line); print("true")
    except OSError as exc:
        print(json.dumps(type(exc).__name__))""", LIB)
        self.assertIn(gone, ("ProcessLookupError", "FileNotFoundError", "OSError"))


class Fallback(Folder):
    """troll-stop-fallback.py with a folder in place of /, and real programs in place of the slice's job and the AI core."""
    TOOL = LIB / "troll-stop-fallback.py"
    DRIVER = """import importlib.util, os, signal, sys, time
spec = importlib.util.spec_from_file_location("fallback", sys.argv[1]); it = importlib.util.module_from_spec(spec); spec.loader.exec_module(it)
signal.signal(signal.SIGPIPE, signal.SIG_IGN)
root, main, fsync, which = sys.argv[2], os.getpid(), os.fsync, it.safe.which
it.Guard.ask = lambda self: True                # the guard before round 7 asked the core, and it said yes
exec(sys.argv[3])
it.Guard(root).run()"""
    HANGING_LOOK = "it.safe.which = lambda p: time.sleep(300) if '/var/' in p and os.getpid() != main else (_ for _ in ()).throw(SystemExit('the loop looked at the drive')) if '/var/' in p else which(p)"

    def setUp(self):
        super().setUp()
        self.slice = self.dir / "sys/fs/cgroup/troll.slice/troll-ai.slice"
        for d in (self.slice, self.dir / "var/lib/troll-os", self.dir / "var/lib/hexgenie/coordinator", self.dir / "run/hexgenie", self.dir / "run/troll-stop-keys"):
            d.mkdir(parents=True)
        self.job = subprocess.Popen(["sleep", "300"]); self.addCleanup(self.job.wait); self.addCleanup(self.job.kill)
        self.populated(1); (self.slice / "cgroup.kill").touch()
        threading.Thread(target=self.kernel, args=(self.slice, self.job), daemon=True).start()

    def populated(self, n, group=None):
        group = group or self.slice
        new = group / "new"; new.write_text(f"populated {n}\nfrozen 0\n"); new.replace(group / "cgroup.events")

    def kernel(self, group, job):
        """What cgroup.kill does."""
        while job.poll() is None:
            with contextlib.suppress(OSError):
                if (group / "cgroup.kill").read_text().strip() == "1":
                    job.kill(); job.wait(); (group / "cgroup.procs").write_text(""); self.populated(0, group)
            time.sleep(0.02)

    def another(self, name):
        """One more program in a group of its own, such as the AI core with its job."""
        group = self.dir / "sys/fs/cgroup" / name; group.mkdir(parents=True, exist_ok=True)
        job = subprocess.Popen(["sleep", "300"]); self.addCleanup(job.wait); self.addCleanup(job.kill)
        (group / "cgroup.kill").write_text(""); (group / "cgroup.procs").write_text(f"{job.pid}\n"); self.populated(1, group)
        threading.Thread(target=self.kernel, args=(group, job), daemon=True).start()
        return job

    CORE = "system.slice/hexgenie-coordinator.service"

    def marks(self):
        return [self.dir / str(p).lstrip("/") for p in safe.MARKS]

    def until(self, what, seconds=10):
        end = time.monotonic() + seconds
        while not what() and time.monotonic() < end:
            time.sleep(0.02)
        return what()

    def begin(self, change="", **env):
        """change: a line of Python that breaks something in it, such as the drive."""
        self.log = open(self.dir / "log", "a+"); self.addCleanup(self.log.close)
        p = subprocess.Popen([sys.executable, "-IB", "-c", self.DRIVER, self.TOOL, self.dir, change], stdout=self.log, stderr=self.log, start_new_session=True, env={**os.environ, **env})
        def end():
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, 9)
            p.wait()
        self.addCleanup(end)
        return p

    def another_job(self):
        """Something that was started all the same. True once it was ended too."""
        self.job = subprocess.Popen(["sleep", "300"]); self.addCleanup(self.job.wait); self.addCleanup(self.job.kill)
        (self.slice / "cgroup.kill").write_text(""); self.populated(1)
        threading.Thread(target=self.kernel, args=(self.slice, self.job), daemon=True).start()
        return self.until(lambda: self.job.poll() is not None)

    @unittest.skipIf(os.geteuid() == 0, "root may write into a folder that is read-only for everybody else")
    def test_a_drive_that_cannot_be_written_keeps_nothing_alive(self):
        """A read-only or full volume. The mark in memory stays, and is taken away only when both others are on the drive."""
        own, core, _, _, keyed = self.marks()
        keyed.touch()
        for d in (own.parent, core.parent):
            d.chmod(0o500); self.addCleanup(d.chmod, 0o700)
        p = self.begin()
        self.assertTrue(self.until(lambda: self.job.poll() is not None), "the job was left running")
        self.assertTrue(self.another_job(), "it goes on ending things")
        self.assertIsNone(p.poll())
        self.assertTrue(keyed.exists() and not own.exists() and not core.exists(), "nothing else knows of this STOP")
        own.parent.chmod(0o700); self.assertTrue(self.until(own.exists))
        time.sleep(1.5); self.assertTrue(keyed.exists(), "one of two is not both")
        core.parent.chmod(0o700)
        self.assertTrue(self.until(lambda: core.exists() and not keyed.exists()), "it was tried again")
        self.assertIn("not written down yet", (self.dir / "log").read_text())

    def test_a_drive_that_hangs_keeps_nothing_alive(self):
        """Neither a look at the drive nor a write to it that never comes back. The AI core hangs on the same drive, with its job."""
        own, core, _, now, keyed = self.marks()
        stuck = lambda name: f"os.fsync = lambda fd: (open(root + '/syncs-{name}', 'a').write('x'), time.sleep(300)) if '{name}' in os.readlink(f'/proc/self/fd/{{fd}}') else fsync(fd)"
        for name, change in (("look", self.HANGING_LOOK), ("troll-os", stuck("troll-os")), ("hexgenie", stuck("hexgenie"))):
            for mark in (keyed, now):
                with self.subTest(name, mark=str(mark)):
                    working = self.another(self.CORE); mark.touch()
                    p, begun = self.begin(change), time.monotonic()
                    self.assertTrue(self.another_job(), "the job was left running")
                    self.assertLess(time.monotonic() - begun, 4)
                    self.assertTrue(self.until(lambda: working.poll() is not None, 12), "the AI core was left working")
                    self.assertTrue(self.another_job(), "it goes on ending things")
                    time.sleep(2.5)
                    self.assertTrue(mark.exists(), "not on the drive yet, so the mark in memory stays")
                    if name != "look":
                        self.assertLessEqual(len((self.dir / f"syncs-{name}").read_text()), 1, "a second one is never begun beside one that hangs")
                    self.assertIsNone(p.poll(), (self.dir / "log").read_text())
                    os.killpg(p.pid, 9); p.wait()
                    for m in (*self.marks(), *self.dir.glob("syncs-*")):
                        m.unlink(missing_ok=True)

    def test_no_core_from_before_the_marks_lives_on_and_the_next_one_does(self):
        """The STOP service hangs. It has answered the STOP keys already, so only the two marks on the drive say that STOP is on."""
        own, core, _, now, keyed = self.marks()
        for name, marks, first in (("they come while it looks", (own, core), False), ("they were there when it began", (own, core), True), ("the keys' own", (keyed,), False), ("the core's own", (now,), False)):
            with self.subTest(name):
                working = self.another(self.CORE)
                if not first:
                    p = self.begin(); time.sleep(1.5)
                for m in marks:
                    m.touch()
                if first:
                    p = self.begin()
                self.assertTrue(self.until(lambda: working.poll() is not None, 12), "the core from before STOP was left working")
                again = self.another(self.CORE); now.touch()               # systemd started it again, and it goes through this STOP
                self.assertTrue(self.until(lambda: own.exists() and core.exists() and not keyed.exists() and not now.exists()))
                time.sleep(8); self.assertIsNone(again.poll(), "once is enough")
                with self.subTest("and pressed again: the core's mark is another one, root's is the same"):
                    core.rename(self.dir / "old"); core.touch()
                    self.assertTrue(self.until(lambda: again.poll() is not None, 12))
                os.killpg(p.pid, 9); p.wait(); again.kill()
                for m in self.marks():
                    m.unlink(missing_ok=True)

    def test_the_safe_screens_own_key_reaches_a_core_too(self):
        core, working = self.marks()[1], self.another(self.CORE); core.touch()
        self.begin(); self.assertTrue(self.until(lambda: working.poll() is not None))

    def test_the_program_that_writes_an_update_ends_with_it(self):
        rauc, keyed = self.another("system.slice/rauc.service"), self.marks()[4]
        keyed.touch(); self.begin(); self.assertTrue(self.until(lambda: self.job.poll() is not None)); self.assertIsNone(rauc.poll(), "no update runs")
        time.sleep(1.5); self.assertIsNone(rauc.poll())
        note = self.dir / "run/troll-stop/installing"; note.parent.mkdir(); note.touch()
        self.assertTrue(self.until(lambda: rauc.poll() is not None), "the slice was empty already, and it wrote on")

    def test_a_helper_that_went_away_is_begun_again(self):
        keyed = self.marks()[4]; keyed.touch()
        self.begin("""once = lambda n: os.path.exists(root + n) or (open(root + n, "w").close(), os.kill(os.getpid(), 9))
os.fsync = lambda fd: once("/once") and fsync(fd)
it.safe.which = lambda p: which(p) if os.getpid() == main or "/var/" not in p or once("/twice") else None""")
        self.assertTrue(self.until(lambda: not keyed.exists())); self.assertTrue((self.dir / "twice").exists())

    def test_no_helper_outlives_it(self):
        p = self.begin(); time.sleep(1.5); p.kill(); p.wait()
        self.assertTrue(self.until(lambda: subprocess.run(["pgrep", "-g", str(p.pid)], capture_output=True).returncode == 1))

    def test_a_helper_that_hangs_ends_with_it_too(self):
        self.marks()[4].touch()
        p = self.begin("os.fsync = lambda fd: (open(root + '/hangs', 'w').close(), time.sleep(300))")
        self.assertTrue(self.until((self.dir / "hangs").exists)); p.kill(); p.wait()
        self.assertTrue(self.until(lambda: subprocess.run(["pgrep", "-g", str(p.pid)], capture_output=True).returncode == 1), "it would go on beside the next one")

    def test_a_late_helper_does_nothing_after_stop_was_cleared(self):
        """Each one had begun its work and was held up. Then STOP was cleared, and it could go on."""
        own, core, _, _, keyed = self.marks()
        late = lambda name: f"(open(root + '/begun-{name}', 'w').close(), time.sleep(3), open(root + '/late-{name}', 'w').close())"
        for name, change in (("write", f"real = os.open\nos.open = lambda p, f, *a: ({late('write')} if f & os.O_CREAT and str(p).endswith('STOP') else 0, real(p, f, *a))[1]"),):
            with self.subTest(name):
                self.job = self.another("troll.slice/troll-ai.slice"); keyed.touch(); p = self.begin(change)
                self.assertTrue(self.until((self.dir / f"begun-{name}").exists))
                self.assertTrue(self.until(lambda: self.job.poll() is not None))
                for m in self.marks():
                    m.unlink(missing_ok=True)
                time.sleep(4)
                self.assertFalse((self.dir / f"late-{name}").exists(), "it acted after the clear")
                self.assertFalse(own.exists() or core.exists(), "it put STOP back")
                keyed.touch(); self.assertTrue(self.until(lambda: own.exists() or (self.dir / f"late-{name}").exists()), "the next STOP has helpers again")
                os.killpg(p.pid, 9); p.wait()
                for m in (*self.marks(), *self.dir.glob("begun-*"), *self.dir.glob("late-*")):
                    m.unlink(missing_ok=True)

    def test_after_a_clear_the_core_is_not_ended(self):
        """Its time was still running when the owner cleared STOP."""
        core, working = self.marks()[1], self.another(self.CORE); core.touch(); p = self.begin()
        self.assertTrue(self.until(lambda: self.job.poll() is not None)); time.sleep(0.8)
        for m in self.marks():
            m.unlink(missing_ok=True)
        job = self.another("troll.slice/troll-ai.slice"); time.sleep(9)       # CORE_SECONDS is 6
        self.assertEqual((working.poll(), job.poll(), p.poll()), (None,) * 3); self.assertEqual([m.exists() for m in self.marks()], [False] * 5)
        core.touch(); self.assertTrue(self.until(lambda: working.poll() is not None, 12), "the next STOP counts again")

    def by_hand(self):
        """The guard without its processes: turn(write=0) is one turn of its loop in which the one that writes says yes."""
        spec = importlib.util.spec_from_file_location("fallback", self.TOOL); it = importlib.util.module_from_spec(spec); spec.loader.exec_module(it)
        self.job.kill(); self.job.wait(); self.populated(0)
        guard, begun, done = it.Guard(str(self.dir)), [], {}
        guard.helper = lambda what, do: begun.append(what) or True
        guard.ended = lambda: guard.done.update(done) if hasattr(guard, "done") else dict(done)
        def turn(fresh=False, **says):
            begun.clear(); done.clear(); done.update(says)
            if fresh:
                guard.seen = tuple(it.MARK.iter_unpack(guard.on_the_drive()))
            guard.turn(fresh)
            return sorted(begun)
        return it, guard, begun, turn

    def test_a_second_press_inherits_nothing_from_the_first(self):
        """Cleared and pressed again between two looks: the same marks are there, but it is another STOP."""
        it, guard, begun, turn = self.by_hand()
        own, core, _, _, keyed = self.marks()
        def look():
            guard.before = tuple(map(safe.which, guard.memory))
        keyed.touch(); self.assertEqual(turn(), ["write"])
        own.touch(); core.touch(); look(); turn(True, write=0)
        self.assertTrue(keyed.exists(), "the one that writes made them. It was not there before, so nobody knows that they are saved")
        self.assertIn("write", begun); turn(write=0); self.assertTrue(keyed.exists(), "the drive was not looked at after that")
        with self.subTest("other marks by now"):
            own.rename(self.dir / "a"); own.touch(); look(); self.assertIn("write", turn(True)); self.assertTrue(keyed.exists())
            turn(write=0)
        with self.subTest("cleared and pressed since the drive was asked"):
            look(); keyed.rename(self.dir / "b"); keyed.touch(); turn(True); self.assertTrue(keyed.exists())
        with self.subTest("the core from before is still there"):
            guard.since = boot() + 1; working = self.another(self.CORE); look(); turn(True); self.assertTrue(keyed.exists()); working.kill(); working.wait()
        look(); turn(True); self.assertFalse(keyed.exists(), "saved, and that core is gone")

    def test_a_press_that_only_the_guard_heard_wins_over_an_older_yes(self):
        """STOP is on and saved, the owner says yes, and then the keys are pressed again. The STOP service lost that word. The mark is there
        before the guard looks, and the pair on the drive is the same. Then the core takes its mark away."""
        it, guard, begun, turn = self.by_hand(); own, core, pending, now, keyed = self.marks()
        for name in ("the guard has looked after it", "the guard has not looked yet", "the core asks after it", "the yes comes after it"):
            with self.subTest(name):
                pc = FakePc(core); service = stop.Stop(pc, own, core, pending, keyed=keyed, core_now=now)
                service.press("keys"); [service.tick() for _ in range(4)]; self.assertTrue(service.state()["complete"]); old = service.id
                def look():
                    guard.before = tuple(map(safe.which, guard.memory)); turn(True)
                turn(True); turn(write=0); look(); self.assertEqual(guard.safe, service.pair())
                if name != "the yes comes after it":
                    self.assertTrue(service.permit(old, "s1"))
                keyed.touch()
                if name != "the guard has not looked yet":
                    look(); self.assertFalse(keyed.exists(), "it is saved")
                if name == "the core asks after it" and hasattr(service, "use"):
                    self.assertFalse(service.use(""))
                self.assertFalse(service.permit(old, "s1")); self.assertEqual(service.may_clear, 0) if name == "the yes comes after it" else None
                core.unlink(); [service.tick() for _ in range(3)]
                self.assertEqual([own.exists(), core.exists(), service.state()["stopped"]], [True] * 3)
                for m in self.marks():
                    m.unlink(missing_ok=True)
                turn(True)

    def test_a_press_that_stop_was_cleared_over_is_a_new_stop_without_the_service_too(self):
        it, guard, begun, turn = self.by_hand(); own, core, _, _, keyed = self.marks(); saved = Path(f"{keyed}.saved")
        own.touch(); core.touch(); saved.touch(); turn(True); self.assertFalse(keyed.exists(), "STOP is on, and that is for troll-stop.py to look after")
        core.unlink(); own.unlink(); turn(); self.assertFalse(keyed.exists(), "only what the drive says now counts")
        turn(True); self.assertTrue(keyed.exists() and not saved.exists()); self.assertIn("write", begun)
        self.assertRegex((UNITS / "troll-stop.service").read_text(), r"\nReadWritePaths=.* -/run/troll-stop-keys\n", "or it cannot take the mark away")

    def test_a_press_at_any_moment_of_a_clear_wins(self):
        """Every line of both ways to clear, one after the other. The keys are pressed right there and the STOP service loses the word. The guard
        looks at the drive there or later, and does its part there or later, or the STOP service dies there or later and begins again. In the
        end it is STOP, nothing runs, and nothing was started if the press came before STOP was off."""
        it, guard, begun, turn = self.by_hand(); own, core, pending, now, keyed = self.marks(); saved = Path(f"{keyed}.saved"); left = Path(f"{core}.left")
        class Dies(BaseException):
            pass
        class Pc(FakePc):
            def start_ai(pc):
                pc.did.append("start_ai"); pc.alive = not any(m.exists() for m in (own, core, keyed))       # as the slice does
        def look():
            guard.before = tuple(map(safe.which, guard.memory)); guard.seen = tuple(it.MARK.iter_unpack(guard.on_the_drive()))
        def run(how, at):
            """at: {line: what happens before it}. Returns how many lines it has, and what went wrong."""
            for m in (*self.marks(), saved, left):
                m.unlink(missing_ok=True)
            turn(True); pc = Pc(core); clock = [1000.0]; new = lambda: stop.Stop(pc, own, core, pending, clock=lambda: clock[0], keyed=keyed, core_now=now)
            service = new(); service.press("keys"); [service.tick() for _ in range(3)]
            for _ in range(3):
                turn(True, write=0); look()
            self.assertTrue(service.state()["complete"] and guard.safe == service.pair()); service.since -= safe.CORE_BACK; pc.did.clear()
            if how == "with the core":
                self.assertTrue(service.permit(service.id, "s1", None, "r"))
            n, early, code = [0], [None], stop.Stop.tick.__code__.co_filename
            def line():
                for what in at.get(n[0], ()):
                    if what == "press":
                        early[0] = own.exists(); keyed.touch()
                    elif what == "look":
                        look()
                    elif what == "turn":
                        guard.turn(True)
                    else:
                        n[0] += 1; raise Dies()
                n[0] += 1
            def trace(frame, event, arg):
                if frame.f_code.co_filename != code:
                    return None
                if event == "line":
                    line()
                return trace
            before = sys.gettrace(); sys.settrace(trace)
            try:
                if how == "with the core":
                    if service.use("r"):
                        line(); core.unlink()
                    line(); service.tick()
                else:
                    service.free(service.id, "s1")
                line()
            except Dies:
                sys.settrace(None); service = new()
            finally:
                sys.settrace(before)
            lines = n[0]
            for k in sorted(k for k in at if k >= lines):                    # what was to come after it died
                n[0] = k
                try:
                    line()
                except Dies:
                    service = new()
            for _ in range(3):
                service.tick(); turn(True); look(); turn(True, write=0); clock[0] += 10
            [service.tick() for _ in range(2)]
            if not any("press" in w for w in at.values()):
                return lines, None if (own.exists(), pc.alive, keyed.exists() or saved.exists()) == (False, True, False) else "it was not cleared"
            wrong = [w for w, bad in (("STOP is off", not (own.exists() and core.exists())), ("something runs", pc.alive), ("it was started", early[0] and "start_ai" in pc.did),
                                      ("the press is never done with", not service.state()["complete"])) if bad]
            return lines, ", ".join(wrong) or None
        def plan(*steps):
            at = {}
            for k, what in steps:
                at.setdefault(k, []).append(what)
            return at
        for how in ("with the core", "without the core"):
            n, wrong = run(how, {}); self.assertIsNone(wrong, how); self.assertGreater(n, 30); bad, runs = [], 0
            for i in range(n):
                for j in range(i, n + 1):
                    for steps in (((i, "press"), (j, "look"), (j, "turn")), ((i, "press"), (i, "look"), (j, "turn")), ((i, "press"), (i, "look"), (i, "turn"), (j, "dies")),
                                  ((i, "press"), (j, "dies")), ((i, "dies"), (n + 1, "press"), (n + 1, "look"), (n + 2, "turn")) if j == i else ()):
                        if steps:
                            runs += 1; wrong = run(how, plan(*steps))[1]
                            if wrong:
                                bad.append((wrong, steps))
            with self.subTest(how):
                self.assertEqual((len(bad), bad[:3]), (0, []), f"of {runs}")

    def test_it_goes_on_when_no_helper_can_be_begun(self):
        own, _, _, _, keyed = self.marks(); keyed.touch()
        p = self.begin("""fork, end = os.fork, time.monotonic() + 4
def no():
    if time.monotonic() < end:
        raise BlockingIOError(11, "no more processes")
    return fork()
os.fork = no""")
        self.assertTrue(self.until(lambda: self.job.poll() is not None)); self.assertTrue(self.another_job(), "it goes on ending things")
        self.assertFalse(own.exists()); self.assertTrue(self.until(lambda: own.exists() and not keyed.exists()), "tried again"); self.assertIsNone(p.poll())

    def test_it_shows_that_it_lives_also_on_a_drive_that_hangs(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as systemd:
            systemd.bind(str(self.dir / "notify")); systemd.settimeout(20)
            self.marks()[4].touch(); p = self.begin(self.HANGING_LOOK, NOTIFY_SOCKET=str(self.dir / "notify"))
            self.assertEqual([systemd.recv(99) for _ in range(5)], [b"READY=1"] + [b"WATCHDOG=1"] * 4)
            time.sleep(3); self.assertIsNone(p.poll())
        self.assertTrue(self.another_job(), "nobody listens, and it goes on")

    @unittest.skipIf(subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True).returncode, "no systemd of one's own")
    def test_systemd_begins_one_that_froze_anew(self):
        text = (UNITS / "troll-stop-fallback.service").read_text()
        said = [line for line in text.splitlines() if line.startswith(("Type=", "Restart=", "RestartSec=", "WatchdogSignal=", "KillMode="))]
        self.assertIn("\nWatchdogSec=30\n", text); self.assertIn("Type=notify", said, "the time for signs of life begins when it is ready, not while a slow drive loads it")
        self.assertIn("\nTimeoutStartSec=120\n", text)
        unit = f"hx-guard-{os.getpid()}.service"
        self.addCleanup(subprocess.run, ["systemctl", "--user", "stop", unit], capture_output=True)
        subprocess.run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={unit}", *(f"--property={s}" for s in (*said, "WatchdogSec=3")),
                        sys.executable, "-IB", "-c", self.DRIVER, self.TOOL, self.dir, ""], check=True)
        pid = lambda: int(subprocess.run(["systemctl", "--user", "show", "-P", "MainPID", unit], capture_output=True, text=True).stdout or 0)
        first = pid(); self.assertTrue(first); time.sleep(5); self.assertEqual(pid(), first, "one that lives is left alone")
        os.kill(first, signal.SIGSTOP)
        self.assertTrue(self.until(lambda: pid() not in (0, first), 15), "it stayed frozen")
        self.marks()[4].touch(); self.assertTrue(self.until(lambda: self.job.poll() is not None))

    def test_both_beside_each_other_do_no_harm(self):
        """After a crash the new one can meet the old one's writer."""
        own, core, _, _, keyed = self.marks(); keyed.touch()
        a, b = self.begin(), self.begin()
        self.assertTrue(self.until(lambda: own.exists() and core.exists() and not keyed.exists()))
        self.assertTrue(self.until(lambda: self.job.poll() is not None))
        Path(f"{keyed}.saved").unlink(); core.unlink(); own.unlink(); time.sleep(2.5)     # cleared, and troll-stop.py had seen the press
        self.assertEqual([m.exists() for m in self.marks()], [False] * 5); self.assertEqual((a.poll(), b.poll()), (None, None))
        self.assertTrue(self.another_job_lives(), "after STOP was cleared nothing is ended")
        self.assertIn("\nKillMode=process\n", (UNITS / "troll-stop-fallback.service").read_text(), "a writer that hangs holds up no new start")

    def another_job_lives(self, seconds=2):
        self.job = self.another("troll.slice/troll-ai.slice"); time.sleep(seconds)
        return self.job.poll() is None

    def test_every_mark_alone_ends_the_job_that_is_running(self):
        own, core, pending, now, keyed = self.marks()
        p = self.begin()                                                    # the same one all the time, as on the PC
        for mark in self.marks():
            with self.subTest(mark.name):
                self.assertTrue(self.another_job_lives(1.2))
                mark.touch()
                self.assertTrue(self.until(lambda: self.job.poll() is not None), "the job was left running")
                self.assertTrue(self.until(own.exists), "it would not survive a power cut")
                self.assertTrue(self.until(lambda: not keyed.exists() and not now.exists(), 40))
                self.assertEqual(core.exists(), mark in (core, now, keyed), "the core's mark is made only for a mark in memory: it may be clearing just now")
                for m in (Path(f"{keyed}.saved"), now, core, pending, own):         # troll-stop.py has seen the press before it is cleared
                    m.unlink(missing_ok=True)
                time.sleep(1.5)
                self.assertFalse(own.exists() or core.exists(), "it never puts a STOP back that was cleared")
                self.assertIsNone(p.poll(), (self.dir / "log").read_text())

    def test_without_a_mark_nothing_is_ended(self):
        core = self.another(self.CORE); p = self.begin(); time.sleep(3)
        self.assertEqual((self.job.poll(), core.poll(), p.poll()), (None,) * 3)

    def test_what_starts_later_ends_too(self):
        self.marks()[0].touch(); self.populated(0)
        self.begin(); time.sleep(0.8)
        self.assertIsNone(self.job.poll())
        self.populated(1)
        self.assertTrue(self.until(lambda: self.job.poll() is not None))

    def test_the_real_kernel_ends_both_groups(self):
        """Real control groups, from the systemd of the account that runs this test."""
        names = [f"hx-r4-{os.getpid()}-{n}" for n in ("job", "core")]
        group = {}
        for n in names:
            if subprocess.run(["systemd-run", "--user", "-q", "--unit", n, "sh", "-c", "sleep 300 & setsid sleep 300 & wait"], capture_output=True).returncode:
                self.skipTest("no systemd for this account")
            self.addCleanup(subprocess.run, ["systemctl", "--user", "stop", n], capture_output=True)
            self.addCleanup(subprocess.run, ["systemctl", "--user", "reset-failed", n], capture_output=True)
            group[n] = "/sys/fs/cgroup" + subprocess.run(["systemctl", "--user", "show", "-P", "ControlGroup", n], capture_output=True, text=True).stdout.strip()
        there = lambda n: Path(group[n]).exists() and "populated 1" in Path(group[n], "cgroup.events").read_text()
        self.assertTrue(all(map(there, names)))
        for g in group.values():                                            # the guard looks below its own root
            at = Path(str(self.dir) + g); at.parent.mkdir(parents=True, exist_ok=True); at.symlink_to(g)
        self.marks()[4].touch()
        self.begin(f"it.SLICE, it.CORE_GROUP = {[group[n] for n in names]}\n{self.HANGING_LOOK}")
        self.assertTrue(self.until(lambda: not any(map(there, names)), 12))

    def test_a_half_download_goes_although_stop_ends_everything_again_and_again(self):
        """The real units with real systemd, for this account and in a folder of the test. A stop step of the service itself is in the
        slice too, and the second and third blow of STOP ended that as well (seen in the virtual PC, image 6c0d91d0)."""
        env = {**os.environ, "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"}
        name, at = f"hxr5s{os.getpid()}", Path(env["XDG_RUNTIME_DIR"], "systemd/user")
        ctl = lambda *a: subprocess.run(["systemctl", "--user", *a], capture_output=True, text=True, env=env)
        if ctl("show-environment").returncode:
            self.skipTest("no systemd for this account")
        home = self.dir / "scout"
        ours = lambda text: re.sub(r"(?m)^(User|Group|ProtectSystem|ReadWritePaths|ProtectHome|Private\w+|CapabilityBoundingSet|NoNewPrivileges)=.*\n", "", text).replace(
            "/var/lib/troll-scout", str(home)).replace("troll-scout", name).replace("troll-ai.slice", name + ".slice")
        at.mkdir(parents=True, exist_ok=True)
        text = (UNITS / "troll-scout.service.d/stop.conf").read_text()
        for unit, text in ((name + ".service", ours(text) + "ExecStart=/bin/sleep 300\n"), (name + "-tidy.service", ours((UNITS / "troll-scout-tidy.service").read_text()))):
            (at / unit).write_text(text); self.addCleanup(ctl, "daemon-reload"); self.addCleanup((at / unit).unlink)
        self.addCleanup(ctl, "stop", name + ".slice")
        ctl("daemon-reload")
        for how in ("killed", "stopped"):
            with self.subTest(how):
                for d in ("part/x", "ready/x", "kept"):
                    (home / d).mkdir(parents=True, exist_ok=True)
                self.assertEqual(ctl("start", name).returncode, 0)
                group = "/sys/fs/cgroup" + ctl("show", "-P", "ControlGroup", name + ".slice").stdout.strip()
                if how == "killed":
                    for _ in range(40):
                        stop.kill(group); time.sleep(0.01)
                ctl("stop", "--no-block", name + ".slice")
                self.assertTrue(self.until(lambda: sorted(os.listdir(home)) == ["kept"]), os.listdir(home))
                self.assertTrue(self.until(lambda: ctl("is-active", name + "-tidy").stdout.strip() == "inactive"))

    def test_a_silent_or_missing_service_gets_the_keys_to_leave_a_mark(self):
        mark, path = self.dir / "run/troll-stop-keys/STOP", str(self.dir / "sock")
        self.assertIn("fallback", keys.press(path, mark=mark)); self.assertTrue(mark.exists()); mark.unlink(); there = []
        for row, whole in (({"ended": True}, False), ({"durable": True}, False), ({"ended": True, "durable": False}, False), ({"ended": False, "durable": True}, False),
                           ({"ended": True, "durable": True}, True)):
            def one(server):
                line, _ = server.accept()
                with line:
                    line.recv(16); there.append(mark.exists()); line.sendall(json.dumps({"ok": True, **row}).encode() + b"\n")
            with self.subTest(row), socket.socket(socket.AF_UNIX) as server:
                server.bind(path); server.listen(1)
                t = threading.Thread(target=one, args=(server,)); t.start()
                self.assertEqual(keys.press(path, mark=mark) == "done", whole); self.assertEqual(mark.exists(), not whole)
                t.join(); mark.unlink(missing_ok=True); os.unlink(path)
        self.assertEqual(there, [True] * 5, "30 Dec 2026, virtual PC: new AI jobs began for seconds, until the drive had the marks")
        with socket.socket(socket.AF_UNIX) as server:                     # it is there, takes the word and hangs
            server.bind(path); server.listen(4)
            begun = time.monotonic()
            self.assertIn("fallback", keys.press(path, mark=mark)); self.assertTrue(mark.exists())
            self.assertLess(time.monotonic() - begun, 5)

    def test_one_press_is_one_stop(self):
        """Check 10: a second mark, made after the service gave no answer, brought STOP back when its owner had cleared it meanwhile. And a mark
        that could not be taken away again made 20 STOPs of one press."""
        path, said = str(self.dir / "sock"), []
        def serve(server, row, then):
            with contextlib.suppress(OSError):
                while True:
                    line, _ = server.accept()
                    with line:
                        said.append(line.recv(16)); then()
                        if row:
                            line.sendall(json.dumps(row).encode() + b"\n")
        def go(mark, row=None, then=lambda: None):
            said.clear()
            with socket.socket(socket.AF_UNIX) as server:
                server.bind(path); server.listen(4)
                t = threading.Thread(target=serve, args=(server, row, then)); t.start()
                try:
                    return keys.press(path, tries=3, mark=mark)
                finally:
                    server.shutdown(socket.SHUT_RDWR); t.join(); os.unlink(path)
        mark, done = self.dir / "run/troll-stop-keys/STOP", {"ended": True, "durable": True}
        self.assertIn("fallback", go(mark, then=mark.unlink)); self.assertFalse(mark.exists(), "settled and cleared: it stays cleared"); self.assertEqual(len(said), 1)
        self.assertEqual(go(mock.Mock(unlink=mock.Mock(side_effect=OSError(errno.EROFS, "read-only"))), done), "done"); self.assertEqual(len(said), 1)
        full = mock.Mock(touch=mock.Mock(side_effect=OSError(errno.ENOSPC, "full")))
        self.assertIsNone(go(full)); self.assertEqual(len(said), 3, "with no mark and no answer it asks again")
        self.assertEqual(go(full, done), "done"); self.assertEqual(len(said), 1)

    def test_the_units_look_for_every_mark(self):
        for name, word in (("troll-stop-fallback.path", "PathExists="), ("troll-ai.slice", "AssertPathExists=!"), ("troll-backup.service", "ConditionPathExists=!"), ("troll-update.service", "ConditionPathExists=!"),
                           ("troll-models.service", "ConditionPathExists=!"), ("troll-models-keep.service", "ConditionPathExists=!"), ("troll-scout.service.d/stop.conf", "ConditionPathExists=!")):
            text = (UNITS / name).read_text()
            for p in safe.MARKS:
                self.assertIn(f"\n{word}{p}\n", text, name)
        sys.path.append(str(HERE.parent / "rootfs_overlay/usr/libexec/hexgenie"))
        import kiosk_contract
        import troll_apps
        self.assertEqual({str(p) for p in safe.MARKS}, set(troll_apps.STOP_MARKERS))
        self.assertEqual({str(p) for p in safe.MARKS}, {kiosk_contract.HARDWARE_STOP, *kiosk_contract.MORE_STOP_MARKS})
        self.assertEqual(self.marks()[0], self.dir / "var/lib/troll-os/STOP")
        on = (HERE / "builder.sh").read_text()
        for name in ("troll-stop-fallback.path", "troll-stop-fallback.service"):
            self.assertEqual(on.count(name), 2, "switched on, and the build fails when it is not")
        text = (UNITS / "troll-stop-fallback.service").read_text()
        self.assertIn("\nRestart=always\n", text); self.assertIn("WantedBy=sysinit.target", text, "a dead drive could not start it later")
        for name in ("troll-stop-fallback.service", "troll-stop-keys.service"):
            self.assertIn("\nLimitMEMLOCK=infinity\n", (UNITS / name).read_text())
        self.assertNotIn("troll-ai.slice", (UNITS / "troll-stop-fallback.service").read_text().replace("troll-ai.slice alive", ""))


class DeadDrive(unittest.TestCase):
    """Everything outside the slice that asks for itself: installs, copies, the camera, the microphone, the Safety page."""
    def test_a_look_that_hangs_counts_as_stop_and_holds_up_nobody(self):
        sys.path.append(str(HERE.parent / "rootfs_overlay/usr/libexec/hexgenie"))
        import kiosk_contract
        import troll_apps
        real, memory = os.path.lexists, set()
        def lexists(p):
            if str(p).startswith("/var/"):
                time.sleep(3)
            return str(p) in memory
        for asks in (safe.stopped, troll_apps.marked, kiosk_contract.stop_marked):
            with self.subTest(asks.__module__), mock.patch.object(os.path, "lexists", lexists):
                for on, most in ((set(), 2.9), ({"/run/troll-stop-keys/STOP"}, 0.5), ({"/run/hexgenie/STOP"}, 0.5)):
                    memory = on; begun = time.monotonic()
                    self.assertTrue(asks()); self.assertLess(time.monotonic() - begun, most)
                memory = set(); time.sleep(3.2)
        for asks in (safe.stopped, troll_apps.marked, kiosk_contract.stop_marked):
            with mock.patch.object(os.path, "lexists", lambda p: False):
                self.assertFalse(asks(), "the drive is back")

    def test_what_the_safety_page_started_ends_on_stop(self):
        with tempfile.TemporaryDirectory() as t:
            begun, asked = time.monotonic(), []
            self.assertEqual(safe.run("sleep", "30", stop=lambda: asked.append(1) or len(asked) > 1)[0], 124)
            self.assertLess(time.monotonic() - begun, 5)
            self.assertEqual(safe.run("sh", "-c", "cat; sleep 1; echo b; exit 3", input="a\n", stop=lambda: False), (3, "a\nb"))
        door = safe.part("troll-safety")
        for on, asked, why in ((True, ["n"], "STOP is on"), (False, [None], "in the meantime"), (False, ["old"], "in the meantime"), (False, [], "does not answer")):
            for word in ("newkey", "drives"):                             # looking at a drive opens it, and that can write to it
                with mock.patch.object(safe, "stopped", lambda: on), mock.patch.object(safe, "ask_stop", lambda w: {"id": "n", "stopped": False}), mock.patch.object(door, "ASKED", asked), mock.patch.object(safe, "run", side_effect=AssertionError), self.assertRaisesRegex(door.No, why):
                    door.tool("troll-backup", word)


class InTheSlice(StopFolder):
    """What the Safety page starts, with real control groups and the systemd of the account that runs this test. The STOP service is the
    real one, on a real socket. Only the folders, the names and the slow part of a check are the test's own."""
    CHECK = """import importlib.util, os, sys, time
from pathlib import Path
spec = importlib.util.spec_from_file_location("update", {tool!r}); it = importlib.util.module_from_spec(spec); spec.loader.exec_module(it)
home = Path({home!r}); it.HOME, it.CONF, it.safe.LOCKS = home / "update", home / "system.conf", home / "locks"
it.check.__defaults__ = (home / "update", home / "system.conf", None, ("true",))
real = it.shutil.copyfileobj
def slow(f, g, n):
    for _ in range(int(Path({home!r}, "steps").read_text())):
        g.write(b"x"); g.flush(); Path({home!r}, "beat").write_text(str(os.getpid())); time.sleep(0.05)
it.shutil.copyfileobj, it.judge = slow, lambda *a: "202701010000"
it.safe.run = lambda *a, **k: (0, "{{}}")
sys.exit(it.main(sys.argv[1:]))"""

    def setUp(self):
        super().setUp()
        env = {**os.environ, "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"}
        self.slice = f"hxr5{os.getpid()}.slice"
        self.ctl = lambda *a: subprocess.run(["systemctl", "--user", *a], capture_output=True, text=True, env=env)
        if subprocess.run(["systemd-run", "--user", "-q", "--wait", "--slice", self.slice, "true"], capture_output=True, env=env).returncode:
            self.skipTest("no systemd for this account")
        self.addCleanup(self.ctl, "stop", self.slice)
        self.group = "/sys/fs/cgroup" + self.ctl("show", "-P", "ControlGroup", self.slice).stdout.strip()
        (self.dir / "update").mkdir(); (self.dir / "ca.pem").touch(); (self.dir / "system.conf").write_text("[system]\ncompatible=x\n[keyring]\npath=ca.pem\n")
        self.sock, self.door = str(self.dir / "stop.sock"), safe.part("troll-safety")
        server = socket.socket(socket.AF_UNIX); self.addCleanup(server.close); server.bind(self.sock); server.listen(8)
        for name, text in (("troll-update.py", self.CHECK.format(tool=str(LIB / "troll-update.py"), home=str(self.dir))),
                           ("troll-safety.py", f"import sys; sys.path.insert(0, {str(LIB)!r}); import troll_safe as safe; real = safe.ask_stop\n"
                                               f"safe.ask_stop = lambda word: real(word, path={self.sock!r}); door = safe.part('troll-safety'); door.NOW = safe.Path({str(self.dir / 'now-wish')!r}); sys.exit(door.main())")):
            (self.dir / name).write_text(f"#!{sys.executable} -IB\n{text}\n"); (self.dir / name).chmod(0o755)
        real, stopped = safe.ask_stop, lambda: any(m.exists() for m in (self.own, self.cores, self.pend))
        for thing, new in ((safe, {"HERE": self.dir, "ask_stop": lambda word: real(word, path=self.sock), "stopped": stopped}),
                           (stop, {"SLICE": self.group}), (self.door, {"RUN": "hx-run", "SLICE": self.slice, "SELF": str(self.dir / "troll-safety.py"), "WALLS": []})):
            p = mock.patch.multiple(thing, **new); p.start(); self.addCleanup(p.stop)
        pc = stop.Pc()
        self.pc.kill_ai = self.pc.end_ai = lambda: stop.kill(self.group)
        self.pc.ai_alive = pc.ai_alive
        bin_ = self.dir / "bin"; bin_.mkdir(); (bin_ / "hx-run").write_text('#!/bin/sh\nexec systemd-run --user "$@"\n'); (bin_ / "hx-run").chmod(0o755)
        self.pc.slice_alive = lambda: stop.alive(self.group); self.pc.tell_systemd = lambda: subprocess.Popen(["systemctl", "--user", "stop", self.slice], env=env)
        p = mock.patch.object(safe, "INSTALLING", self.dir / "installing", create=True); p.start(); self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {"PATH": f"{bin_}:{os.environ['PATH']}", "XDG_RUNTIME_DIR": env["XDG_RUNTIME_DIR"]}); p.start(); self.addCleanup(p.stop)
        threading.Thread(target=run_service, args=(server, self.stop, os.getuid(), -1), daemon=True).start()
        self.file = self.dir / "a.raucb"; self.file.write_bytes(b"signed")
        self.peer = mock.Mock(uid=os.getuid(), session="s1")
        self.steps(4)

    def steps(self, n):
        (self.dir / "steps").write_text(str(n))

    def look(self, got):
        with mock.patch.object(self.door, "update_file", lambda uid: os.open(self.file, os.O_RDONLY)), mock.patch.object(self.door.safe, "part", lambda name: mock.Mock(switched_on=lambda: True)):
            got.append(self.door.answer(self.peer, b'{"do": "update-check"}'))

    def until(self, what, seconds=20):
        end = time.monotonic() + seconds
        while not what() and time.monotonic() < end:
            time.sleep(0.02)
        return what()

    def clear(self):
        self.assertTrue(self.until(lambda: self.stop.state()["complete"]), self.stop.state())
        self.assertTrue(self.stop.permit(self.stop.id, "s1")); self.cores.unlink()
        self.assertTrue(self.until(lambda: self.stop.tick() or not self.own.exists()))

    def test_a_check_works_and_its_answer_comes_back(self):
        got = []; self.look(got)
        self.assertEqual(got, [{"ok": True, "version": "202701010000"}])
        self.assertTrue((self.dir / "update/new.raucb").exists())

    def test_stop_ends_a_paused_copy_and_nothing_goes_on_after_the_clear(self):
        self.steps(100000); got, beat = [], self.dir / "beat"
        t = threading.Thread(target=self.look, args=(got,), daemon=True); t.start()
        self.assertTrue(self.until(beat.exists)); time.sleep(0.2); pid = int(beat.read_text())
        os.kill(pid, 19)                                                  # paused in the middle of the copy
        self.assertTrue(self.stop.state()["ai_running"])
        self.assertEqual(keys.press(self.sock, mark=self.dir / "keys"), "done")
        self.assertFalse(Path(f"/proc/{pid}/cgroup").exists() and self.group.rpartition("/")[2] in Path(f"/proc/{pid}/cgroup").read_text())
        self.clear()
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, 18)                                              # resumed
        t.join(20); self.assertFalse(got[0]["ok"])
        size = (self.dir / "update/new.part").stat().st_size; time.sleep(0.5)
        self.assertEqual((self.dir / "update/new.part").stat().st_size, size); self.assertFalse((self.dir / "update/new.raucb").exists())
        self.steps(2); got.clear(); self.look(got); self.assertTrue(got[0]["ok"], "and a new one works, over what was left")

    def test_a_question_that_slept_through_a_whole_stop_begins_nothing(self):
        """The page's helper itself hung, for example at the password, while STOP was pressed and cleared."""
        got, real = [], safe.run
        def late(*a, **k):
            if a[0] == "hx-run":
                self.stop.press("keys"); self.clear()
            return real(*a, **k)
        with mock.patch.object(safe, "run", late):
            self.look(got)
        self.assertRegex(got[0]["why"], "STOP was .* in the meantime"); self.assertEqual(list((self.dir / "update").iterdir()), [])

    def test_a_wish_that_slept_through_a_whole_stop_is_not_written_down(self):
        """The helper hung right after it had asked whether STOP was on."""
        (self.dir / "backup").mkdir(); (self.dir / "backup/config.json").write_text('{"recovery": {"confirmed": true}}'); wish, real, slept = self.dir / "now-wish", self.door.still, []
        def still():
            asked = real()
            if not slept:
                slept.append(1); self.stop.press("keys"); self.clear()
            return asked
        with mock.patch.object(self.door, "NOW", wish), mock.patch.object(safe, "STATE", self.dir), mock.patch.object(safe, "busy", lambda: None):
            with mock.patch.object(self.door, "still", still):
                got = self.door.answer(self.peer, b'{"do": "backup-now"}')
            self.assertFalse(wish.exists()); self.assertFalse(got["ok"], got)
            self.assertTrue(self.door.answer(self.peer, b'{"do": "backup-now"}')["ok"]); self.assertTrue(wish.exists(), "and a new one counts")

    def test_nothing_begins_under_stop(self):
        self.stop.press("keys"); got = []; self.look(got)
        self.assertIn("STOP is on", got[0]["why"]); self.assertEqual(list((self.dir / "update").iterdir()), [])


class Watching(Folder):
    def setUp(self):
        super().setUp()
        self.now, self.slept, self.state, self.fixes, self.facts, self.notices = 1000, 0, "ok", 0, [], {}

    def watch(self, fix=True, **kw):
        def fixer(state):
            self.fixes += bool(fix)
            return fix
        part = watch.Part("core", lambda: self.state, fixer, **kw)
        def notice(name, title=None, text=""):
            self.notices.pop(name, None)
            if title:
                self.notices[name] = title + text
        return watch.Watch([part], lambda: self.now, lambda: self.slept, lambda kind, about: self.facts.append(kind), notice)

    def looks(self, w, n):
        for _ in range(n):
            w.look(); self.now += 15

    def test_restarts_three_times_then_offers_the_safe_screen(self):
        w = self.watch()
        self.looks(w, 1)
        self.state = "no answer"
        self.looks(w, 3)
        self.assertEqual(self.fixes, 0, "a short silence is not a fault")
        self.looks(w, 60)
        self.assertEqual((self.fixes, self.facts), (3, ["restarted"] * 3 + ["gave-up"]))
        self.assertIn("safe screen", self.notices["watch-core"])
        self.state = "ok"; self.looks(w, 1)
        self.assertEqual(self.notices, {})

    def test_after_sleep_nothing_counts_at_first(self):
        w = self.watch()
        self.looks(w, 1)
        self.state = "no answer"; self.looks(w, 3)
        self.slept = 3600
        self.looks(w, 4)
        self.assertEqual(self.fixes, 0)
        self.looks(w, 5)
        self.assertEqual(self.fixes, 1)

    def test_slow_first_start_and_not_needed(self):
        w = self.watch()
        self.state = "no answer"; self.looks(w, 39)
        self.assertEqual(self.fixes, 0)
        self.looks(w, 6)
        self.assertEqual(self.fixes, 1)
        self.state = "not needed now"; self.looks(w, 50)
        self.assertEqual(self.fixes, 1)

    def test_a_core_that_stop_has_just_ended_is_not_restarted(self):
        silent = mock.patch.object(safe, "core", side_effect=ConnectionRefusedError)
        for age, fine in ((3, True), (179, True), (180, False), (None, False)):
            with self.subTest(age), silent, mock.patch.object(safe, "ask_stop", lambda word: {"age": age}):
                if fine:
                    self.assertEqual(watch.core(), watch.IDLE)
                else:
                    self.assertRaises(OSError, watch.core)

    def test_a_check_that_breaks_is_not_healthy(self):
        def broken():
            raise ValueError
        w = watch.Watch([watch.Part("core", broken, lambda s: True)], lambda: self.now, lambda: 0, lambda *a: None, lambda *a: None)
        self.looks(w, 1)
        self.assertIn("ValueError", w.parts[0].state)

    def desktop(self, drawing=True, row=None, answers=0, said=None, dm="active", obs=False, console=False):
        me = os.getuid()
        front = lambda: (me if row is None else None, row or {"Class": "user", "Type": "wayland"})
        d = watch.Desktop(mock.Mock(shell_drawing=lambda: drawing, on_console=lambda: console), lambda: obs, front, lambda kind, about: self.facts.append(kind))
        with mock.patch.object(safe, "run", lambda *a, **k: (0, dm)), mock.patch.object(watch, "as_person", lambda *a, **k: (answers, "")), \
                mock.patch.object(safe, "desktop", lambda uid: said or {}):
            return d, d.check()

    def test_what_a_healthy_desktop_is(self):
        self.assertEqual(self.desktop()[1], "ok")
        self.assertEqual(self.desktop(drawing=False)[1], "gone")
        self.assertEqual(self.desktop(answers=1)[1], "frozen")
        self.assertEqual(self.desktop(answers=124)[1], "frozen")
        self.assertEqual(self.desktop(said={"dark": True})[1], "blank")
        self.assertEqual(self.desktop(dm="inactive")[1], watch.IDLE)
        self.assertEqual(self.desktop(dm="failed", drawing=False)[1], "gone")
        self.assertEqual(self.desktop(row={"Type": "tty"}, drawing=False)[1], watch.IDLE)
        self.assertEqual(self.desktop(row={"LockedHint": ""}, drawing=False)[1], "gone")
        self.assertEqual(self.desktop(row={"LockedHint": ""}, drawing=False, console=True)[1], watch.IDLE, "a text console, not logged in yet: the login screen ended itself")
        self.assertEqual(self.desktop(row={"Class": "greeter"})[1], "ok")

    def test_obs_is_never_ended_for_a_picture(self):
        d, _ = self.desktop(obs=True)
        with mock.patch.object(watch, "restart", lambda unit: lambda state: True):
            self.assertIsNone(d.fix("frozen")); self.assertIsNone(d.fix("blank"))
            self.assertEqual(self.facts, ["left-alone-obs"])
            self.assertTrue(d.fix("gone"))

    def test_no_cable_is_not_a_fault(self):
        for code, text, want in ((0, "disconnected", "ok"), (0, "connected (local only)", "ok"), (8, "", "no answer"), (124, "", "no answer")):
            with mock.patch.object(safe, "run", lambda *a, **k: (code, text)):
                self.assertEqual(watch.network(), want)


class Graphics(Folder):
    def test_decisions(self):
        def go(**kw):
            row = dict(slot="A", drew=True, basic=False, card=True, driver=True, secure=False, fresh=False, person=False)
            return graphics.decide(**{**row, **kw})
        fine = ["HX_DRAWN=1", "HX_PRE_A="]
        self.assertEqual(go(), (fine, None, False))
        self.assertEqual(go(card=False, driver=False), (fine, None, False))                        # no NVIDIA card: nothing is wrong
        self.assertEqual(go(driver=False), (["HX_GFX_A=basic", *fine], "driver", False))
        self.assertEqual(go(driver=False, secure=True)[1], "unsigned")
        self.assertEqual(go(driver=False, basic=True), (fine, None, False))
        self.assertEqual(go(drew=False), (["HX_GFX_A=basic", "A_TRY=0"], "dark", True))
        self.assertEqual(go(drew=False, person=True)[2], False)                                              # nobody loses open work
        self.assertEqual(go(drew=False, fresh=True), ([], None, False))                                      # the update goes back instead
        self.assertEqual(go(drew=False, basic=True), (["HX_NEXT=safe"], "dark", True))
        self.assertEqual({r for r in (go(drew=False)[1], go(driver=False)[1], go(driver=False, secure=True)[1])} - graphics.SAY.keys(), set())

    def test_a_new_version_starts_with_a_clean_record(self):
        update = safe.part("troll-update")
        with mock.patch.multiple(update.safe, slot=lambda: "A", run=lambda *a, **k: (0, ""), set_grub_env=mock.DEFAULT, notice=mock.DEFAULT) as m, mock.patch.object(update, "say"):
            update.activate({"slot": "B", "kernel": "6.12", "version": "202701010000"})
        self.assertLessEqual({"HX_PRE_B=", "HX_EARLY_B=", "HX_GFX_B="}, set(m["set_grub_env"].call_args_list[0][0]))
        self.assertEqual(m["set_grub_env"].call_args_list[-1][0], ("B_TRY=0",), "only then it may start")

    def test_the_copy_that_comes_next(self):
        env = dict(ORDER="A B", A_OK="1", B_OK="1", A_TRY="0", B_TRY="0")
        for more, want in (({}, "A"), ({"ORDER": "B A"}, "B"), ({"A_TRY": "1"}, "B"), ({"A_TRY": "1", "B_TRY": "1"}, "A"), ({"A_OK": "0"}, "B"), ({"HX_PRE_A": "xxx"}, "B"),
                           ({"ORDER": "B A", "B_OK": "0"}, "A"), ({"A_OK": "0", "B_OK": "0"}, None)):
            self.assertEqual(graphics.next_copy({**env, **more}), want, more)

    def test_reading_the_pc(self):
        for name, vendor, kind in (("0", "0x8086", "0x030000"), ("1", "0x10de", "0x040300")):               # an NVIDIA sound part is no screen
            (self.dir / name).mkdir(); (self.dir / name / "vendor").write_text(vendor + "\n"); (self.dir / name / "class").write_text(kind + "\n")
        self.assertFalse(graphics.nvidia_card(self.dir))
        (self.dir / "1/class").write_text("0x030000\n")
        self.assertTrue(graphics.nvidia_card(self.dir))
        self.assertIsNone(graphics.secure_boot(self.dir / "none"))
        (self.dir / "efivars").mkdir()
        var = self.dir / "efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
        for raw, want in ((b"\6\0\0\0\1", True), (b"\6\0\0\0\0", False), (b"", None)):
            var.write_bytes(raw)
            self.assertIs(graphics.secure_boot(self.dir), want if raw else False)


class Picture(Folder):
    """A program that runs is not a picture. Real processes with these names; pretended are the device, the seat, and the look at the
    X server and the picture itself, which test_screen.py does for real."""
    def setUp(self):
        super().setUp()
        self.h = h = safe.part("troll-health")
        self.fb = self.dir / "fb0"; self.fb.write_text("")
        self.card = self.dir / "card1"; self.card.write_text("")
        self.key, self.vt, self.window, self.flat, self.status = str(self.dir / "key"), "tty2", True, False, {}
        device = {str(self.fb): "/dev/fb0", str(self.card): "/dev/dri/card1"}
        link = os.readlink
        self.asked = []
        def window(display, key):
            self.asked.append((display, key)); return self.window
        for p in (mock.patch.object(h.os, "readlink", lambda p: device.get(link(p), link(p))), mock.patch.object(h, "window", window),
                  mock.patch.object(h, "one_colour", lambda: self.flat), mock.patch.object(h, "started", lambda pid: self.age), mock.patch.object(h, "connected", lambda card="card*": any(on for name, on in self.status.items() if card in ("card*", name)) if self.status else None),
                  mock.patch.object(h.safe, "seat", lambda: self.seat),
                  mock.patch.object(h, "open", lambda p, *a, **k: io.StringIO(self.vt + "\n") if p == "/sys/class/tty/tty0/active" else open(p, *a, **k), create=True)):
            p.start(); self.addCleanup(p.stop)
        self.getty = None                # the console where one waits for a login
        def run(*a, **k):
            self.assertEqual(a[:2], ("systemctl", "is-active"))
            return (0, "active") if f"getty@{self.getty}.service" in a else (3, "inactive")
        p = mock.patch.object(h.safe, "run", run); p.start(); self.addCleanup(p.stop)
        self.age, self.seat = 99, {"Type": "x11", "Active": "yes", "User": str(os.getuid())}

    def runs(self, name, *args, holding=None, **env):
        """A program with this name, these words and this environment. It does nothing."""
        exe = self.dir / name
        if not exe.exists():
            shutil.copy(sys.executable, exe)
        with open(holding or os.devnull) as f:
            p = subprocess.Popen([exe, "-c", "import time; time.sleep(60)", *args], stdin=f, env={"PATH": "/usr/bin", **env})
        self.addCleanup(p.wait); self.addCleanup(p.kill)
        end = time.monotonic() + 10
        while name not in Path(f"/proc/{p.pid}/comm").read_text() and time.monotonic() < end:
            time.sleep(0.05)
        return p

    def x(self, vt="vt2", key=None):
        return self.runs("Xorg", ":0", vt, "-auth", key or self.key, holding=self.fb)

    def test_running_without_a_screen_is_no_picture(self):
        self.runs("sway"); self.runs("gnome-shell")
        with mock.patch.object(self.h.os, "stat", lambda p, real=os.stat, **k: real(self.dir if p == "/run/troll-screen" else p, **k)):
            self.assertEqual((self.h.safe_shown(), self.h.shell_shown(), self.h.shell_drawing()), (False, False, False))

    def test_a_desktop_through_x(self):
        shown = self.h.shell_shown
        self.runs("gnome-shell", DISPLAY=":0", XAUTHORITY=self.key)
        self.assertFalse(shown(), "no X server")
        server = self.x()
        self.assertTrue(shown())
        self.assertEqual(self.asked[-1], (":0", self.key))
        for name, bad in (("another console is in front", {"vt": "tty3"}), ("no window", {"window": False}), ("one flat colour", {"flat": True}), ("it fails and starts again", {"age": 9}),
                          ("somebody else's session", {"seat": {**self.seat, "User": "1"}}), ("not in front", {"seat": {**self.seat, "Active": "no"}}), ("a text console", {"seat": {**self.seat, "Type": "tty"}}),
                          ("nobody", {"seat": {}})):
            with self.subTest(name), mock.patch.multiple(self, **bad):
                self.assertFalse(shown())
        self.assertTrue(shown())
        server.kill(); server.wait()
        self.x(key="/other/key")
        self.assertFalse(shown(), "the desktop is on another X server")

    def test_the_safe_screen_through_x(self):
        real = os.stat
        with mock.patch.object(self.h.os, "stat", lambda p, **k: real(self.dir if p == "/run/troll-screen" else p, **k)):
            self.vt = "tty7"
            self.runs("sway"); server = self.x("vt7", "/run/troll-screen/key")
            self.assertTrue(self.h.safe_shown())
            self.assertEqual(self.asked[-1], ("unix:/run/troll-screen/x/X0", "/run/troll-screen/key"))
            with mock.patch.multiple(self, vt="tty1"):
                self.assertFalse(self.h.safe_shown())
            server.kill(); server.wait()
            self.assertFalse(self.h.safe_shown())

    def test_a_graphics_card_needs_a_screen_on_that_card_and_a_session_in_front(self):
        self.seat["Type"] = "wayland"
        self.runs("gnome-shell", holding=self.card); self.runs("sway", holding=self.card)
        real = os.stat
        with mock.patch.object(self.h.os, "stat", lambda p, **k: real(self.dir if p == "/run/troll-screen" else p, **k)):
            for status, want in (({"card1": True}, True), ({"card0": False, "card1": True}, True), ({"card1": False}, False), ({"card0": True, "card1": False}, False), ({"card0": True}, False)):
                self.status = status
                self.assertEqual((self.h.shell_shown(), self.h.safe_shown(), self.h.shell_drawing()), (want, want, True), status)
        self.status = {"card1": True}
        for bad in ({"User": "1"}, {"Active": "no"}, {"Type": "tty"}, None):
            with mock.patch.object(self, "seat", {**self.seat, **bad} if bad else {}):
                self.assertFalse(self.h.shell_shown(), bad)
        self.assertTrue(self.h.shell_shown())
        with mock.patch.object(self, "age", 9):                                                 # 30 Dec 2026, virtual PC: a desktop that crashed twice a second was approved
            self.assertEqual((self.h.shell_shown(), self.h.shell_drawing(), self.h.picture(self.h.shell_shown, 0)), (False, True, "no"))
        self.assertEqual(self.h.picture(self.h.shell_shown, 0), "yes")

    def test_what_the_driver_says_about_its_screens(self):
        h = safe.part("troll-health")
        self.assertIsNone(h.connected("card7"))
        for name, status in (("card1-DP-1", "connected"), ("card1-HDMI-A-1", "disconnected"), ("card10-DP-1", "disconnected"), ("card1", None)):
            (self.dir / "drm" / name).mkdir(parents=True)
            if status:
                (self.dir / "drm" / name / "status").write_text(status + "\n")
        (self.dir / "drm/card1-DP-1/enabled").write_text("disabled\n")
        at = str(self.dir / "drm")
        self.assertEqual(h.connectors("card1", at), [{"name": "card1-DP-1", "status": "connected", "enabled": "disabled", "dpms": None}, {"name": "card1-HDMI-A-1", "status": "disconnected", "enabled": None, "dpms": None}])
        with mock.patch.object(h, "connectors", lambda card, real=h.connectors: real(card, at)):
            self.assertEqual((h.connected(), h.connected("card1"), h.connected("card10"), h.connected("card2")), (True, True, False, None), "enabled is only for the log")

    def test_one_answer_for_a_start(self):
        """29 Dec 2026, Codex: a monitor that went away between two looks cost a good new version."""
        for shown, screens, want in ((True, [False], "yes"), (False, [False, False], "unknown"), (False, [True, False], "unknown"), (False, [False, True], "unknown"), (False, [True, True], "no"),
                                     (False, [None, None], "no")):
            with mock.patch.object(self.h, "connected", mock.Mock(side_effect=screens)):
                self.assertEqual(self.h.picture(lambda: shown, 0), want, (shown, screens))

    def test_a_monitor_that_came_back_gets_time_to_draw(self):
        """29 Dec 2026, Codex: plugged in again just before the last look, and a good version was called broken."""
        now = [0]
        def seen(gone):
            now[0] = 0
            with mock.patch.object(self.h, "connected", lambda *a: now[0] not in gone), mock.patch.object(self.h.time, "monotonic", lambda: now[0]), \
                 mock.patch.object(self.h.time, "sleep", lambda s: now.__setitem__(0, now[0] + s)):
                return self.h.picture(lambda: False, 120)
        self.assertEqual([seen(g) for g in ((), (0, 2, 4), (90,), (100,), (118,), (120,))], ["no", "no", "no", "unknown", "unknown", "unknown"])

    def test_a_desktop_that_comes_at_the_last_moment_counts(self):
        """30 Dec 2026, Codex: it began 115 seconds after the wait did, was 7 seconds old at the end, and a healthy PC stepped down."""
        begins = []
        class Seen(Exception): pass
        def picture(shown, seconds):
            begins.append(seconds); raise Seen
        for main, h in ((graphics.main, None), (self.h.main, self.h)):
            health = h or self.h
            with mock.patch.multiple(health, picture=picture, patience=lambda least, up: least), mock.patch.object(graphics.safe, "part", lambda name: health), mock.patch.object(graphics.sys, "argv", ["x"]), \
                 mock.patch.object(graphics.safe, "slot", lambda: "A"), mock.patch.object(health.safe, "load", lambda p: {}), self.assertRaises(Seen):
                main()
        self.assertEqual(begins, [120 + self.h.LASTS] * 2)

    def test_a_text_console_that_somebody_opened_proves_nothing(self):
        """30 Dec 2026, virtual PC: Ctrl+Alt+F3 before the first look. The login screen ended itself, and a healthy PC went to the basic screen."""
        ask = lambda: self.h.picture(lambda: False, 0)
        self.status, self.getty = {"card1": True}, "tty3"
        text = {"Type": "tty", "Active": "yes", "User": "1"}
        for vt, getty, seat, want in (("tty3", "tty3", {}, "unknown"), ("tty3", "tty3", text, "unknown"), ("tty6", "tty6", {}, "unknown"),
                                      ("tty1", "tty1", {}, "no"), ("tty2", "tty2", {}, "no"), ("tty3", "tty6", {}, "no"), ("tty3", "tty3", self.seat, "no"), ("", "", {}, "no")):
            with self.subTest((vt, getty, seat)), mock.patch.multiple(self, vt=vt, getty=getty, seat=seat):
                self.assertEqual(ask(), want)

    def test_a_descriptor_that_closes_does_not_hide_the_next_one(self):
        server = self.x()
        real = os.listdir
        with mock.patch.object(self.h.os, "listdir", lambda p: ["99999", *real(p)] if str(p).startswith("/proc/") else real(p)):
            self.assertEqual(list(self.h.holding("Xorg", "/dev/fb0")), [server.pid])

    def test_colours(self):
        h, at = safe.part("troll-health"), self.dir / "sys"
        at.mkdir()
        for k, v in dict(virtual_size="64,64", bits_per_pixel="32", stride="256").items():
            (at / k).write_text(v + "\n")
        flat = bytearray(b"\x20\x30\x40\x00" * 64 * 64)
        def look(b):
            self.fb.write_bytes(b); return h.one_colour(str(self.fb), str(at))
        self.assertTrue(look(flat))
        self.assertTrue(look(bytes(64 * 64 * 4)))
        for n in range(64):                                                                     # the fourth byte is no colour
            flat[n * 4 + 3] = n
        self.assertTrue(look(flat))
        (at / "virtual_size").write_text("3840,2160\n"); (at / "stride").write_text("15424\n")   # a nearly empty login screen on 4K, with lines longer than the picture
        big = bytearray(b"\x20\x30\x40\x00" * 3856 * 2160)
        def square(x, y, n):
            for row in range(y, y + n):
                big[row * 15424 + x * 4:row * 15424 + (x + n) * 4] = b"\xff\xff\xff\x00" * n
        for row in range(2160):
            big[row * 15424 + 15360:(row + 1) * 15424] = b"\xff" * 64
        self.assertTrue(look(big), "what is behind the end of a line is no picture")
        square(1900, 1000, 64)
        self.assertTrue(look(big), "only the mouse pointer")
        square(1910, 8, 16)
        self.assertFalse(look(big), "and a clock")

    def test_who_is_a_person(self):
        rows = {}
        def run(*a, **k):
            return (0, "".join(f"{n} 1000 x seat0\n" for n in rows)) if a[1] == "list-sessions" else (0, "\n".join(f"{k}={v}" for k, v in rows[a[2]].items()))
        with mock.patch.object(self.h.safe, "run", run):
            for want, *all_ in ((None,), (None, ("greeter", "gdm-launch-environment", "x11")), (None, ("user", "gdm-autologin", "x11")), ("screen", ("user", "gdm-password", "wayland")),
                                ("text", ("user", "login", "tty")), ("text", ("user", "sshd", "tty")), ("screen", ("user", "login", "tty"), ("user", "gdm-password", "x11")),
                                (None, ("manager", "systemd-user", "unspecified"))):
                rows = {str(n): dict(zip(("Class", "Service", "Type"), r)) for n, r in enumerate(all_)}
                self.assertEqual(self.h.people(), want, all_)
        with mock.patch.object(self.h.safe, "run", lambda *a, **k: (1, "")), mock.patch.object(self.h.os, "listdir", lambda p: ["0", "1000"]):
            self.assertEqual(self.h.people(), "text", "not known is not nobody")


class StartCheck(Folder):
    """main() of troll-health.py after troll-graphics.py has written down what it saw."""
    def go(self, seen, core=True, person=None, other="1"):
        """(written for GRUB, approved, restarted)."""
        h, env, ran = safe.part("troll-health"), [], []
        (self.dir / "picture.json").write_text(json.dumps({"picture": seen} if seen else {}))
        def out(*argv):
            return {"nft": "policy drop", "grub-editenv": f"A_OK=1\nA_TRY=1\nB_OK={other}\nB_TRY=0"}.get(argv[0], "")
        def run(argv, **k):
            ran.append(argv); return mock.Mock(returncode=0)
        def read(p, *a, **k):
            if p == "/dev/ttyS0": raise OSError
            return io.StringIO("ro rauc.slot=A") if p == "/proc/cmdline" else open(p, *a, **k)
        with mock.patch.multiple(h, PICTURE=self.dir / "picture.json", create=True), \
             mock.patch.multiple(h, out=out, patience=lambda *a: 0, core_answers=lambda: core, core_sealed=lambda: True, boot_is_ours=lambda: True, people=lambda: person, connected=lambda *a: self.monitor,
                                 shell_shown=lambda: self.looked.append(1), wait=lambda f, s: bool(f())), \
             mock.patch.object(h, "open", read, create=True), mock.patch.object(h.subprocess, "run", run), mock.patch.object(h.safe, "set_grub_env", lambda *p: env.extend(p)), \
             contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            h.main()
        return env, ["rauc", "status", "mark-good"] in ran, ["systemctl", "reboot"] in ran

    def test_what_was_seen_once_is_the_answer(self):
        self.looked, self.monitor = [], False
        self.assertEqual(self.go("yes"), ([], True, False), "the monitor went away afterwards")
        self.assertEqual(self.go("unknown"), (["A_TRY=0"], False, False), "nobody could see it: the same version is tried again")
        self.monitor = True
        self.assertEqual(self.go("unknown"), (["A_TRY=0"], False, False), "it came back")
        self.assertEqual(self.go("no"), ([], False, True))
        self.assertEqual(self.go("no", other="0"), ([], False, False))
        self.assertEqual(self.looked, [], "nothing is looked at again")
        for seen in ("yes", "unknown", "no"):
            self.assertEqual(self.go(seen, core=False), ([], False, True), "a broken AI core counts by itself")
            self.assertEqual(self.go(seen, core=False, person="text"), ([], False, False))
        for seen in ("unknown", "no"):
            self.assertEqual(self.go(seen, person="screen"), ([], True, False), "who logged in has seen it")
        self.assertEqual(self.looked, [])
        self.assertEqual(self.go(None), ([], False, True), "troll-graphics.py left no answer")
        self.assertEqual(self.looked, [1])


class BasicScreen(Folder):
    def test_what_is_set_up_and_when(self):
        env, ran = [], []
        with mock.patch.multiple(safe, set_grub_env=lambda *p: env.extend(p), run=lambda *a, **k: (ran.append(a[1:]), (0, ""))[1]), \
             mock.patch.object(graphics, "BASIC", HERE / "overlay/usr/share/troll-os/basic"):
            graphics.due(False, self.dir)
            self.assertEqual((env, ran, list(self.dir.iterdir())), (["HX_DRAWN=0"], [], []), "a normal start: no X, nothing else changes")
            graphics.due(True, self.dir)
        self.assertEqual(ran, [("set", "daemon", "XorgEnable", "true"), ("set", "daemon", "WaylandEnable", "false")])
        self.assertIn("GDK_BACKEND=x11", (self.dir / "systemd/user/troll-home.service.d/basic.conf").read_text())
        with mock.patch.object(safe, "set_grub_env", side_effect=OSError):
            graphics.due(False, self.dir)                                                       # the desktop still starts

    def go(self, line, drew, writes=True, person=None, known=None, unplugged=False, update=None):
        """main() of one start: (what was written for GRUB, commands, notices, last words)."""
        env, ran, told, last = [], [], [], []
        (self.dir / "update.json").write_text(json.dumps(update or {}))
        def write(*p):
            if not writes: raise OSError
            env.extend(p)
        health = mock.Mock(picture=lambda f, *a: "yes" if drew else "unknown" if unplugged else "no", PICTURE=self.dir / "picture.json", connectors=lambda: [], people=lambda: person, patience=lambda *a: 0, LASTS=10,
                           other_ready=safe.part("troll-health").other_ready)
        real = Path.read_text
        read = lambda p, *a, **k: line if str(p) == "/proc/cmdline" else real(p, *a, **k)
        with mock.patch.multiple(safe, part=lambda n: health, set_grub_env=write, grub_env=lambda: {**(known or {}), **dict(x.split("=", 1) for x in env)}, slot=lambda: "A",
                                 run=lambda *a, **k: (ran.append(a), (0, ""))[1], note=lambda *a, **k: None, notice=lambda *a: told.append(a)), \
             mock.patch.multiple(graphics, nvidia_card=lambda: False, WHY=self.dir / "why.json", UPDATE=self.dir / "update.json", last_words=last.append), \
             mock.patch.object(Path, "read_text", read), mock.patch.object(sys, "argv", ["x"]):
            graphics.main()
        return env, ran, told, last

    BASIC, SAFE = "ro troll.graphics=basic", "ro systemd.wants=hexgenie-sway.service troll.graphics=basic"

    def test_each_screen_steps_down(self):
        again = [("systemctl", "reboot")]
        self.assertEqual(self.go("ro", False)[:2], (["HX_GFX_A=basic", "A_TRY=0"], again))
        self.assertEqual(self.go(self.BASIC, False)[:2], (["HX_NEXT=safe"], again))
        self.assertEqual(self.go(self.SAFE, False)[:2], (["HX_NEXT=rescue"], again))
        for line in ("ro", self.BASIC, self.SAFE):
            self.assertEqual(self.go(line, False, person="text")[1], [], "somebody works on a text console")
        self.assertEqual(self.go(self.BASIC, False, person="screen")[:2], (["HX_DRAWN=1", "HX_PRE_A="], []), "who logged in at the login screen has seen it")

    def test_no_monitor_blames_nothing(self):
        for line in ("ro", self.BASIC):
            env, ran, _, last = self.go(line, False, unplugged=True)
            self.assertEqual((env, ran, last), (["HX_DRAWN="], [], []), line)

    def test_what_was_seen_is_written_down_for_the_start_check(self):
        for want, how in (("yes", dict(drew=True)), ("yes", dict(drew=False, person="screen")), ("unknown", dict(drew=False, unplugged=True)), ("no", dict(drew=False))):
            self.go("ro", **how)
            self.assertEqual(safe.load(self.dir / "picture.json"), {"picture": want})
        self.assertRegex((UNITS / "troll-graphics.service").read_text(), r"(?m)^Before=troll-health\.service$")

    def test_a_new_version_goes_back_only_to_a_copy_that_can_start(self):
        trial = {"state": "trying", "slot": "A"}
        self.assertEqual(self.go("ro", False, update=trial, known={"B_OK": "1", "B_TRY": "0"})[:2], ([], []), "troll-health.py starts the old one")
        for known in ({"B_OK": "0", "B_TRY": "0"}, {"B_OK": "1", "B_TRY": "1"}, {}):
            self.assertEqual(self.go("ro", False, update=trial, known=known)[0], ["HX_GFX_A=basic", "A_TRY=0"], known)

    def test_when_nothing_can_be_written_it_says_so_and_stays(self):
        for line in ("ro", self.BASIC, self.SAFE):
            env, ran, _, last = self.go(line, False, writes=False)
            self.assertEqual((env, ran, len(last)), ([], [], 1), line)
        self.assertEqual(self.go("ro", True, writes=False)[3], [])

    def test_the_person_is_told_why_and_the_way_back(self):
        basic = {"HX_GFX_A": "basic"}
        self.assertEqual(self.go("ro", True)[2], [])
        self.go("ro", False)
        said = self.go(self.BASIC, True, known=basic)[2][0][2]
        self.assertTrue(said.startswith("To go back") and "showed no picture" in said and "local AI models, model downloads, self-tuning and HIVE reviews are off" in said, said)
        self.assertTrue(said.startswith("To go back: Trollie, Safety, Try the graphics card again. The last"), said)
        self.assertEqual(said, graphics.text(safe.load(self.dir / "why.json")["why"], True), "the Safety page has the same words, whole")
        env, _, told, _ = self.go("ro", True, known=basic)                                      # a normal start that only plans the basic screen
        self.assertEqual(told[0][1], "The next start uses the basic screen")
        self.assertNotIn(" off", told[0][2])
        self.go("ro", False)
        self.go("ro", True)                                                                     # back to normal: the old reason is forgotten
        self.assertIn("only lost power", self.go(self.BASIC, True, known=basic)[2][0][2])
        self.assertIn(safe.load(self.dir / "why.json")["why"], graphics.SAY)                    # the Safety page says the same
        self.assertIn("next start is a normal one", self.go(self.BASIC, True)[2][0][2])
        self.assertEqual(self.go(self.SAFE, True)[2], [])                                       # Sway has its own words

    def test_x_is_only_for_the_basic_screen(self):
        root = HERE / "overlay"
        for conf in (root / "etc/gdm3/daemon.conf", HERE / "proof/etc/gdm3/daemon.conf"):
            self.assertRegex(conf.read_text(), r"(?m)^XorgEnable=false$", conf)
            self.assertNotIn("WaylandEnable", conf.read_text())
        names = {p["name"] for p in json.loads((HERE / "real-os.lock.json").read_text())["packages"]}
        self.assertLessEqual({"xserver-xorg-core", "xserver-xorg-video-fbdev", "xserver-xorg-input-libinput", "gnome-session-xsession"}, names)
        self.assertFalse({n for n in names if n in ("xserver-xorg-legacy", "xserver-xorg", "xinit") or n.startswith("xserver-xorg-video-") and n != "xserver-xorg-video-fbdev"})
        rule = [r for r in (root / "usr/lib/udev/rules.d/65-troll-basic.rules").read_text().splitlines() if r and r[0] != "#"]
        self.assertNotRegex("".join(rule), "GROUP|MODE|OWNER|RUN")
        out = lambda line: subprocess.run(["unshare", "-rm", "sh", "-c", "mount -t tmpfs t /run/udev && mkdir /run/udev/rules.d && cat > /run/udev/rules.d/65-t.rules && udevadm test --action=add /sys/class/mem/null"],
                                          input="\n".join(rule).replace('"graphics"', '"mem"').replace('"fb0"', '"null"') + "\n", capture_output=True, text=True, env={**os.environ, "SYSTEMD_PROC_CMDLINE": line})
        for line, want in ((self.BASIC, True), ("ro quiet", False), ("ro troll.graphics=no", False)):
            p = out(line)
            self.assertIn("DEVNAME=/dev/null", p.stdout + p.stderr)
            self.assertEqual(bool(re.search(r"(?m)TAGS=.*:uaccess:", p.stdout + p.stderr)), want, "udev's own answer: " + line)

    def test_ai_work_is_off_where_keys_can_be_faked(self):
        """The socket and the service behind it, so that nothing starts the service another way."""
        for unit in ("troll-models", "troll-models-keep", "troll-scout"):
            for kind in (".socket", ".service"):
                text = (UNITS / (unit + kind)).read_text("utf8")
                self.assertRegex(text.split("\n[Socket]")[0].split("\n[Service]")[0], r"(?m)^ConditionKernelCommandLine=!troll\.graphics=basic$", unit + kind)

    def test_what_draws_the_safe_screen_is_there(self):
        """29 Dec 2026: these could be taken away and every test still passed."""
        at = HERE / "overlay"
        key = lambda unit, name: re.findall(rf"(?m)^{name}=(.*)$", (UNITS / unit).read_text("utf8"))
        sway = "hexgenie-sway.service.d/troll.conf"
        self.assertEqual(key(sway, "ExecStart"), ["", "/usr/libexec/hexgenie/troll-safe-screen.sh"])
        self.assertEqual((key(sway, "BindPaths"), key(sway, "Environment")), (["/run/troll-screen:/run/hexgenie/xdg"], ["SWAYSOCK=/run/hexgenie/xdg/sway-ipc.sock"]))
        self.assertEqual(set(key(sway, "Wants")[0].split()), {"troll-safe-x.service", "troll-safe-words.service"})
        self.assertEqual(key(sway, "After"), ["troll-safe-x.service"])
        self.assertTrue((LIB / "troll-safe-screen.sh").exists())                                  # what it does: test_screen.py
        for unit, script in (("troll-safe-x", "troll-safe-x.sh"), ("troll-safe-words", "troll-safe-words.py")):
            name = unit + ".service"
            self.assertEqual((key(name, "ExecStart"), key(name, "AppArmorProfile"), key(name, "User"), key(name, "PartOf")),
                             (["/usr/libexec/hexgenie/" + script], [unit], ["hexgenie"], ["hexgenie-sway.service"]))
            self.assertTrue((LIB / script).exists() and (at / "etc/apparmor.d" / unit).exists())
            self.assertRegex((at / "etc/apparmor.d" / unit).read_text(), rf"(?m)^profile {unit} flags=\(attach_disconnected\) \{{$")
            self.assertEqual((key(name, "NoNewPrivileges"), key(name, "CapabilityBoundingSet"), key(name, "PrivateNetwork")), (["true"], [""], ["true"]))
        self.assertEqual((key("troll-safe-x.service", "TTYPath"), key("troll-safe-x.service", "BindPaths")), (["/dev/tty7"], ["/run/troll-screen/x:/tmp/.X11-unix"]))
        conf = (at / "usr/share/X11/xorg.conf.d/90-troll-basic.conf").read_text()
        for line in ('Option "AutoAddGPU" "false"', 'Driver "fbdev"', 'Option "fbdev" "/dev/fb0"'):
            self.assertIn(line, conf)
        self.assertEqual(sorted(re.findall(r"(?m)^d (\S+) (\d+) (\S+) (\S+) -$", (at / "etc/tmpfiles.d/troll-screen.conf").read_text())),
                         [("/run/troll-screen", "0700", "hexgenie", "hexgenie"), ("/run/troll-screen/x", "0700", "hexgenie", "hexgenie")])

    def test_nvidia_is_hidden_from_everything_before_anything_draws(self):
        where = {"/usr/share/glvnd/egl_vendor.d/10_nvidia.json", "/usr/share/vulkan/icd.d/nvidia_icd.json"}
        found = set()
        builder = (HERE / "builder.sh").read_text("utf8")
        for unit in UNITS.glob("*.mount"):
            text = unit.read_text("utf8")
            at = re.search(r"(?m)^Where=(.*)$", text)[1]; found.add(at)
            self.assertEqual(subprocess.run(["systemd-escape", "-p", "--suffix=mount", at], capture_output=True, text=True).stdout.strip(), unit.name)
            for line in ("ConditionKernelCommandLine=troll.graphics=basic", "What=/run/systemd/inaccessible/reg", "Options=bind", "WantedBy=local-fs.target"):
                self.assertRegex(text, "(?m)^" + re.escape(line) + "$")
            before = re.search(r"(?m)^Before=(.*)$", text)[1].split()
            self.assertLessEqual({"display-manager.service", "hexgenie-sway.service", "troll-safe-x.service"}, set(before))
            self.assertNotIn("RequiredBy", text)                                                # when it fails, the start goes on
            self.assertEqual(len(re.findall(rf"(?m)(?:^|\s){re.escape(unit.name)}(?:\s|$)", builder)), 2, "switched on, and it must be")
        self.assertEqual(found, where)

    def test_the_ai_core_cannot_reach_what_controls_the_safe_screen(self):
        """Both run as one account. The core's shipped settings are used on a real folder with a real socket and key."""
        root = HERE.parent / "rootfs_overlay"
        shut = [p.lstrip("-") for f in (root / "etc/systemd/system/hexgenie-coordinator.service", *(UNITS / "hexgenie-coordinator.service.d").glob("*.conf"))
                for v in re.findall(r"(?m)^InaccessiblePaths=(.*)$", f.read_text("utf8")) for p in v.split()]
        self.assertIn("/run/troll-screen", shut)
        profile = (root / "etc/apparmor.d/hexgenie-coordinator").read_text("utf8")
        for line in ("deny /run/troll-screen/{,**} rwklx,", "deny ptrace (read, trace) peer=hexgenie-sway*,", "deny ptrace (read, trace) peer=troll-safe-*,"):
            self.assertIn("\n  " + line + "\n", profile)
        self.assertNotRegex(profile, r"(?m)^\s*(allow )?ptrace|^\s*capability sys_ptrace")
        if subprocess.run(["systemd-run", "--user", "--pipe", "--wait", "-q", "true"], capture_output=True).returncode:
            self.skipTest("no systemd for this user")
        t = Path(tempfile.mkdtemp(prefix="hx-screen-", dir=Path.home())); self.addCleanup(shutil.rmtree, t)
        (t / "key").write_text("secret")
        s = socket.socket(socket.AF_UNIX); self.addCleanup(s.close); s.bind(str(t / "sway-ipc.sock")); s.listen()
        attempt = ("import socket, sys\nfor f in (lambda: open(sys.argv[1] + '/key').read(), lambda: socket.socket(socket.AF_UNIX).connect(sys.argv[1] + '/sway-ipc.sock')):\n"
                   "    try: f(); print('REACHED')\n    except OSError as e: print('refused', e.errno)")
        def go(*settings):
            return subprocess.run(["systemd-run", "--user", "--pipe", "--wait", "-q", *settings, sys.executable, "-c", attempt, str(t)], capture_output=True, text=True, timeout=60).stdout.split("\n")[:2]
        self.assertEqual(go(), ["REACHED", "REACHED"], "without the setting this account can")
        for said in go(*[f"-pInaccessiblePaths=-{t if p == '/run/troll-screen' else p}" for p in shut if p == "/run/troll-screen"]):
            self.assertIn(said, ("refused 13", "refused 2"), "no permission, or not there at all: that depends on who runs systemd here")

    def test_the_kiosk_profile_is_everybodys_and_stays_as_it_was(self):
        text = (HERE.parent / "rootfs_overlay/etc/apparmor.d/hexgenie-sway").read_text("utf8")
        self.assertNotRegex(text, "fb0|/dev/input|local/|X0|xkm|/dev/shm/sway")
        for name in ("troll-safe-x", "troll-safe-words"):
            text = (HERE / "overlay/etc/apparmor.d" / name).read_text("utf8")
            self.assertNotRegex(text, r"(?m)^\s*(owner )?(/\*\*|/tmp/\*\*|/dev/\*\*|/dev/shm/\*\*|/run/\*\*|/var/lib/hexgenie/\*\*) ")

    def test_both_sides_may_hold_the_memory_a_picture_is_handed_over_in(self):
        """29 Dec 2026, virtual PC: black. AppArmor also asks whoever is given an open file. WSL does not enforce it, so this reads the rules."""
        own = HERE / "overlay/etc/apparmor.d"
        shipped = (HERE.parent / "rootfs_overlay/etc/apparmor.d/hexgenie-sway").read_text("utf8")
        line = re.search(r"(?m)^sed -i (?=.*local.*/t/etc/apparmor\.d/hexgenie-sway$)(.*) /t/etc", (HERE / "builder.sh").read_text("utf8"))[1]
        image = subprocess.run(["sh", "-c", "sed " + line], input=shipped, capture_output=True, text=True, check=True).stdout
        added = "  include if exists <local/hexgenie-sway>\n"
        self.assertEqual((image.count(added), image.replace(added, "")), (1, shipped), "one line, and nothing else")
        self.assertLess(image.index("profile hexgenie-sway "), image.index(added)); self.assertLess(image.index(added), image.index("profile bwrap "))
        local = [r for r in (own / "local/hexgenie-sway").read_text("utf8").splitlines() if r and r[0] != "#"]
        self.assertEqual(local, ["owner /dev/shm/sway-* rw,"], "narrow")
        rules = lambda text: re.findall(r"(?m)^ *owner (/dev/shm/\S+) (\w+),$", text)
        sway = rules(image) + rules("\n".join(local))
        for memory, giver, taker in (("/dev/shm/wlroots-*", sway, rules((own / "troll-safe-x").read_text("utf8"))), ("/dev/shm/sway-*", rules((own / "troll-safe-words").read_text("utf8")), sway)):
            for side in (giver, taker):
                self.assertLessEqual({"r", "w"}, set(dict(side).get(memory, "")), memory)

    def test_the_words_know_whether_stop_is_on(self):
        w, a, b = safe.part("troll-safe-words"), self.dir / "a", self.dir / "b"
        self.assertEqual(w.stop((a, b), a), "off")
        b.touch()
        self.assertEqual(w.stop((a, b), a), "pressed", "not the STOP service's own mark")
        a.touch()
        self.assertEqual(w.stop((a, b), a), "on")
        a.unlink(); b.unlink()
        self.assertEqual(w.stop((b / "x", a), a), "off", "no such folder")
        b.touch()
        self.assertEqual(w.stop((b / "x",), a), "unknown", "a file where the folder should be")
        b.unlink()
        self.assertEqual(w.stop.__defaults__[:2], (safe.MARKS, safe.LATCH))
        real = os.lstat
        def refuse(p):
            if p == a: raise PermissionError
            return real(p)
        with mock.patch.object(w.os, "lstat", refuse):
            self.assertEqual(w.stop((a, b), a), "unknown", "not nothing")
            b.touch()
            self.assertEqual(w.stop((a, b), a), "pressed")
        with mock.patch.object(w.os, "lstat", lambda p: str(p).startswith("/run/") or time.sleep(5)):
            self.assertEqual(w.stop((a,), a, 0.2), "unknown", "the drive does not answer")
            self.assertEqual(w.stop((a, Path("/run/x")), a, 0.2), "pressed", "what is known does not wait for the drive")
        profile = (HERE / "overlay/etc/apparmor.d/troll-safe-words").read_text()
        for mark in safe.MARKS:                                                                 # it may look at every one
            self.assertRegex(profile, rf"(?m)^  {mark.parent}/\{{,{mark.name}\}} r,$")

    def test_the_words_about_stop_promise_only_what_is_known(self):
        w = safe.part("troll-safe-words")
        self.assertEqual(set(w.STOP), {"on", "pressed", "unknown"})
        self.assertEqual(w.STOP["pressed"], "STOP was pressed. I cannot confirm yet that all AI work has stopped.")
        self.assertEqual(w.STOP["unknown"], "I cannot check STOP. To stop AI work, press Super and Escape.")
        self.assertEqual(w.STOP["on"], "STOP is on. To turn it off: start the PC normally, sign in, and clear STOP in Trollie.")
        self.assertFalse([k for k, text in w.STOP.items() if "restart" in text or "sure" in text], "a mark can be there although it could not be saved")


class Facts(Folder):
    def test_only_facts_and_never_too_many(self):
        for bad in ("/home/ian/secret plan.txt", "a\nb", "x" * 81, "müller"):
            with self.assertRaises(ValueError):
                safe.note("restarted", bad, self.dir)
        with mock.patch.object(safe, "EVENTS_MAX", 2000):
            for n in range(100):
                safe.note("restarted", "core", self.dir, count=n)
        rows = safe.notes(self.dir)
        self.assertEqual(rows[-1]["count"], 99)
        self.assertLess((self.dir / "events.jsonl").stat().st_size, 2200)
        with (self.dir / "events.jsonl").open("a") as f:
            f.write('{"half')
        self.assertEqual(safe.notes(self.dir)[-1]["count"], 99)
        safe.note("restarted", "core", self.dir, count=100)
        self.assertEqual(safe.notes(self.dir)[-1]["count"], 100)


class Units(unittest.TestCase):
    def test_systemd_reads_them(self):
        """Our own units have no mistakes systemd can see. Programs that only exist in the image are left out of the answer."""
        with tempfile.TemporaryDirectory(prefix="hx-lane-s-") as t:
            units = Path(t, "system"); shutil.copytree(UNITS, units, symlinks=True, copy_function=shutil.copyfile)    # plain files: on a Windows drive each one is executable
            env = {**os.environ, "SYSTEMD_UNIT_PATH": f"{units}:/usr/lib/systemd/system"}
            for unit in sorted(p for p in units.iterdir() if p.is_file() and p.name.startswith("troll-")):
                r = subprocess.run(["systemd-analyze", "verify", "--man=no", "--recursive-errors=no", str(unit)], capture_output=True, text=True, env=env, timeout=120)
                wrong = [x for x in r.stderr.splitlines() if str(units) in x or "nknown" in x]
                wrong = [x for x in wrong if "is not executable" not in x and "Failed to find" not in x]
                self.assertEqual(wrong, [], unit.name)

    def test_the_second_way_starts_on_a_drive_that_cannot_be_written(self):
        """systemd makes these folders on the drive before it starts a program, and gives up when it cannot."""
        for name in ("troll-stop-fallback.service", "troll-stop-keys.service"):
            text = (UNITS / name).read_text()
            for word in ("StateDirectory=", "PrivateTmp=", "CacheDirectory=", "LogsDirectory="):
                self.assertNotIn("\n" + word, text, name)
            for line in re.findall(r"(?m)^ReadWritePaths=(.*)$", text):
                self.assertTrue(all(p[0] == "-" or p == "/sys/fs/cgroup" for p in line.split()), line)

    def test_everything_new_is_ended_by_stop(self):
        for name in ("troll-stop.service", "troll-stop-fallback.service", "troll-stop-keys.service", "troll-watch.service", "troll-graphics.service"):
            self.assertNotIn("Slice=", (UNITS / name).read_text())
        for name in ("troll-scout.service.d/stop.conf", "troll-scout.socket.d/stop.conf", "troll-backup.service", "troll-update.service"):
            self.assertIn("Slice=troll-ai.slice", (UNITS / name).read_text())


if __name__ == "__main__":
    unittest.main()

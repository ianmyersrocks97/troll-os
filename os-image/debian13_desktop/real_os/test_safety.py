"""STOP, the running watchdog and the basic screen (lane S). Needs Linux; runs as a normal user in folders of its own.
python3 -B -m unittest test_safety"""
import contextlib
import importlib.util
import json
import os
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


class FakePc:
    def __init__(self, core_latch):
        self.core_latch, self.did, self.alive, self.here = core_latch, [], False, True

    def end_ai(self): self.did.append("end_ai"); self.alive = False
    def ai_alive(self): return self.alive
    def stop_core(self): self.did.append("stop_core"); return "stopped"
    def start_ai(self): self.did.append("start_ai")
    def owner_here(self): return self.here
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
        self.stop.pending = self.pend


class StopService(StopFolder):
    def test_stop_is_written_down_first_and_ends_the_ai(self):
        self.pc.alive = True
        self.stop.press("keys")
        self.assertTrue(self.own.exists() and self.cores.exists())
        self.assertEqual(self.pc.did, ["end_ai", "stop_core"])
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
        self.assertTrue(self.stop.permit(self.stop.id, a))
        return b

    def core_clears(self):
        self.cores.unlink(); self.stop.tick()
        return not self.own.exists()

    def test_a_yes_is_for_this_stop_once_and_not_for_long(self):
        self.stop.press("keys")
        self.assertFalse(self.stop.permit("another"))
        self.yes(); self.now += 61
        self.assertFalse(self.core_clears(), "too late")
        old = self.stop.id
        self.yes(); self.stop.press("keys")
        self.assertFalse(self.core_clears(), "a new STOP cancels an older yes")
        self.assertFalse(self.stop.permit(old))
        self.yes(); self.pc.here = False
        self.assertFalse(self.core_clears(), "the screen is locked")
        self.pc.here = True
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
        self.assertTrue(self.own.exists() and self.cores.exists() and self.stop.state()["complete"])
        self.assertEqual(self.pc.did, ["end_ai"], "the core is not asked: it may be waiting for this very answer")
        text = (LIB / "troll-stop.py").read_text()
        self.assertLess(text.index("stop.tick()                              #"), text.index('notify("READY=1")'))
        unit = (UNITS / "troll-ai.slice").read_text()
        self.assertIn("After=troll-stop.service", unit)
        for p in (safe.LATCH, safe.CORE_LATCH, safe.CORE_PENDING):
            self.assertIn(f"AssertPathExists=!{p}\n", unit)

    def test_a_mark_that_was_not_written_is_tried_again(self):
        self.pc.alive = True
        with mock.patch.object(self.stop, "_write", side_effect=OSError(28, "full")), mock.patch.object(self.pc, "mark_core", side_effect=OSError(28, "full")):
            self.stop.press("keys")
            self.assertEqual((self.stop.state()["stopped"], self.stop.state()["complete"]), (True, False))
            self.assertFalse(self.stop.permit(self.stop.id))
            self.pc.alive = True; self.stop.tick()
            self.assertFalse(self.pc.alive, "nothing starts, although no mark says so")
        self.stop.tick()
        self.assertTrue(self.own.exists() and self.cores.exists() and self.stop.state()["complete"])

    def test_a_broken_drive_does_not_keep_the_jobs_alive(self):
        self.pc.alive = True
        with mock.patch.object(self.stop, "_write", side_effect=OSError(5, "io")), \
                mock.patch.object(self.pc, "mark_core", side_effect=OSError(28, "full")):
            self.stop.press("keys")
        self.assertEqual(self.pc.did, ["end_ai", "stop_core"])
        self.assertEqual(self.stop.last["problems"], ["own mark: OSError", "core mark: OSError"])

    def test_what_starts_while_stopped_is_ended(self):
        self.stop.press("keys"); self.pc.did.clear(); self.pc.alive = True
        self.stop.tick()
        self.assertEqual(self.pc.did, ["end_ai"])

    def ask(self, word, keys_uid=-1, core_uid=-1):
        a, b = socket.socketpair()
        with a, b:
            stop.answer(a, word, self.stop, keys_uid, core_uid)
            b.settimeout(5)
            return json.loads(b.recv(4096))

    def test_who_may_say_what(self):
        me = os.getuid()
        self.assertFalse(self.ask("stop")["ok"])                          # just any account
        self.assertFalse(self.own.exists())
        self.assertTrue(self.ask("stop", keys_uid=me)["ok"])
        self.assertTrue(self.ask("state")["stopped"])
        here = {"User": str(me), "Class": "user", "Remote": "no", "Active": "yes", "LockedHint": "no", "Type": "wayland"}
        for change in ({"LockedHint": "yes"}, {"Remote": "yes"}, {"Active": "no"}, {"Class": "greeter"}, {"User": str(me + 1)}):
            with mock.patch.object(safe, "seat", lambda: {**here, **change}), mock.patch.object(safe, "owner_uid", lambda: me):
                self.assertFalse(self.ask("clear")["ok"], change)
        with mock.patch.object(safe, "seat", lambda: here), mock.patch.object(safe, "owner_uid", lambda: me):
            self.assertFalse(self.ask("clear")["ok"], "the owner's own programs cannot do it without the password")
            self.assertFalse(self.ask("permit " + self.stop.id)["ok"])
            self.assertEqual(self.stop.may_clear, 0)
            with mock.patch.object(stop, "ROOT", me):
                self.assertFalse(self.ask("permit x")["ok"])
                self.assertTrue(self.ask("permit " + self.stop.id)["ok"])
        self.assertGreater(self.stop.may_clear, 0)
        self.stop.revoke()
        self.assertFalse(self.ask("rm -rf")["ok"])

    def test_silent_callers_hold_nobody_up(self):
        path = str(self.dir / "sock")
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(path); server.listen(64)
            quiet = [socket.socket(socket.AF_UNIX) for _ in range(20)]
            threading.Thread(target=run_service, args=(server, self.stop, os.getuid(), -1), daemon=True).start()
            for q in quiet:
                q.connect(path)
            begun = time.monotonic()
            self.assertTrue(keys.press(path))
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
        for p in (mock.patch.dict(os.environ, {"HEXGENIE_STOP_SERVICE": self.path}), mock.patch.object(self.native, "SYSTEM_STOP", self.own)):
            p.start(); self.addCleanup(p.stop)

    def service(self, serve=True):
        server = socket.socket(socket.AF_UNIX); self.addCleanup(server.close)
        server.bind(self.path); server.listen(4)
        if serve:
            threading.Thread(target=run_service, args=(server, self.stop, -1, os.getuid()), daemon=True).start()
        return server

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

    def test_two_that_wait_for_each_other_do_not(self):
        """The STOP keys: the service tells the core, and the core tells the service, which is busy waiting for the core."""
        self.service(serve=False)
        self.own.touch()                                                  # its own mark comes before it asks the core
        begun = time.monotonic()
        self.assertIsNone(self.native.tell_system(self.mark))
        self.assertLess(time.monotonic() - begun, 1)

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


class OwnersYes(StopFolder):
    """Trollie's window, the Safety service and the STOP service together, over real sockets. Only the password window is replaced."""
    def setUp(self):
        super().setUp()
        sys.path.append(str(HERE.parent / "rootfs_overlay/usr/libexec/hexgenie"))
        self.kiosk = loaded("kiosk_intent", HERE.parent / "rootfs_overlay/usr/libexec/hexgenie/kiosk_intent.py")
        self.door, self.typed, self.here = safe.part("troll-safety"), [], [True]
        self.paths = str(self.dir / "stop.sock"), str(self.dir / "safety.sock")
        real = safe.ask_stop
        peer = mock.Mock(password=lambda action, **k: self.typed.append(action) or self.answer, is_owner_here=lambda: self.here[0])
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
        self.stop.press("keys")

    def yes(self):
        return self.kiosk.NativeIntent._owners_yes(*self.paths)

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
        with mock.patch.object(self.door, "sure", lambda *a, **k: real(*a, **k) or self.stop.press("keys")):
            with self.assertRaisesRegex(self.kiosk.IntentError, "pressed again"), self.yes():
                self.fail("the core was asked")

    def test_the_safe_screen_says_how(self):
        with self.assertRaisesRegex(self.kiosk.IntentError, "log in as usual"), self.kiosk.NativeIntent._owners_yes(self.paths[0], str(self.dir / "closed")):
            self.fail("the core was asked")
        with self.kiosk.NativeIntent._owners_yes(str(self.dir / "no-service"), "/nowhere"):
            pass                                                          # the sealed image: as before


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

    def test_a_check_that_breaks_is_not_healthy(self):
        def broken():
            raise ValueError
        w = watch.Watch([watch.Part("core", broken, lambda s: True)], lambda: self.now, lambda: 0, lambda *a: None, lambda *a: None)
        self.looks(w, 1)
        self.assertIn("ValueError", w.parts[0].state)

    def desktop(self, drawing=True, row=None, answers=0, said=None, dm="active", obs=False):
        me = os.getuid()
        front = lambda: (me if row is None else None, row or {"Class": "user", "Type": "wayland"})
        d = watch.Desktop(mock.Mock(shell_drawing=lambda: drawing), lambda: obs, front, lambda kind, about: self.facts.append(kind))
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
        self.assertEqual(go(), (["HX_DRAWN=1"], None, False))
        self.assertEqual(go(card=False, driver=False), (["HX_DRAWN=1"], None, False))                        # no NVIDIA card: nothing is wrong
        self.assertEqual(go(driver=False), (["HX_GFX_A=basic", "HX_DRAWN=1"], "driver", False))
        self.assertEqual(go(driver=False, secure=True)[1], "unsigned")
        self.assertEqual(go(driver=False, basic=True), (["HX_DRAWN=1"], None, False))
        self.assertEqual(go(drew=False), (["HX_GFX_A=basic", "A_TRY=0"], "dark", True))
        self.assertEqual(go(drew=False, person=True)[2], False)                                              # nobody loses open work
        self.assertEqual(go(drew=False, fresh=True), ([], None, False))                                      # the update goes back instead
        self.assertEqual(go(drew=False, basic=True), (["HX_NEXT=safe"], "dark", True))
        self.assertEqual({r for r in (go(drew=False)[1], go(driver=False)[1], go(driver=False, secure=True)[1])} - graphics.SAY.keys(), set())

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
            env = {**os.environ, "SYSTEMD_UNIT_PATH": f"{UNITS}:/usr/lib/systemd/system"}
            for unit in sorted(p for p in UNITS.iterdir() if p.is_file() and p.name.startswith("troll-")):
                r = subprocess.run(["systemd-analyze", "verify", "--man=no", "--recursive-errors=no", str(unit)], capture_output=True, text=True, env=env, timeout=120)
                wrong = [x for x in r.stderr.splitlines() if str(UNITS) in x or "nknown" in x]
                wrong = [x for x in wrong if "is not executable" not in x and "Failed to find" not in x]
                self.assertEqual(wrong, [], unit.name)

    def test_everything_new_is_ended_by_stop(self):
        for name in ("troll-stop.service", "troll-stop-keys.service", "troll-watch.service", "troll-graphics.service"):
            self.assertNotIn("troll-ai.slice", (UNITS / name).read_text())
        for name in ("troll-scout.service.d/stop.conf", "troll-scout.socket.d/stop.conf", "troll-backup.service", "troll-update.service"):
            self.assertIn("Slice=troll-ai.slice", (UNITS / name).read_text())


if __name__ == "__main__":
    unittest.main()

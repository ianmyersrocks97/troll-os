"""The Safety page and the service behind it (lane S). Needs Linux; no root, no desktop: the window toolkit is a stand-in.
python3 -B -m unittest test_safety_page"""
import contextlib
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock
from unittest.mock import MagicMock

HERE = Path(__file__).resolve().parent
LIB = HERE / "overlay/usr/libexec/hexgenie"
if sys.platform == "win32":
    raise unittest.SkipTest("needs Linux")
sys.path.insert(0, str(LIB))
import troll_safe as safe  # noqa: E402
import troll_safety_ui as ui  # noqa: E402

door = safe.part("troll-safety")
GOOD = {"ok": True, "stopped": False,
        "backup": {"set_up": True, "drive": "Blue (USB)", "last_stored": 1_800_000_000, "last_complete": 1_800_000_000, "result": "ok", "test": "ok", "last_test": 1_800_000_000, "skipped": 0, "databases_not_checked": 0, "running": False, "key_confirmed": True, "key_waiting": False, "key_gen": "G1", "key_removing": False, "key_name": "Key 3, 29 December 2026", "key_asked": "Key 3, 29 December 2026"},
        "update": {"on": False, "why": "Updates are switched off", "version": "202612280000"},
        "graphics": {"basic": False, "why": None, "secure_boot": False, "signed": True}, "help": {"on": False, "until": None}, "events": []}


def but(part, **new):
    return {**GOOD, part: {**GOOD[part], **new}}


def page(s, now=1_800_000_100):
    return {title: (text, dict(buttons)) for title, text, buttons in ui.sections(s, now)}


class Words(unittest.TestCase):
    def test_the_page_tells_what_is_true(self):
        p = page(GOOD)
        self.assertIn("Last complete backup", p["Backups"][0]); self.assertNotIn("gaps", p["Backups"][0])
        self.assertIn("a twelfth", p["Backups"][0]); self.assertNotIn("is good", p["Backups"][0]); self.assertNotIn("week", p["Backups"][0])
        self.assertEqual(p["Updates"][1], {}); self.assertIn("switched off", p["Updates"][0])
        self.assertIn("needs no signature", p["Screen"][0])
        for s, title, words in ((but("backup", set_up=None), "Backups", "no backup"), (but("backup", key_confirmed=False), "Backups", "Nothing is backed up yet"),
                                (but("backup", key_waiting=True, key_asked="Key 5, x"), "Backups", "new recovery key, Key 5, x, and did not confirm it. The one you confirmed before, Key 3, 29 December 2026, still works. Keep all your papers"),
                                (but("backup", key_waiting=True, key_removing=True), "Backups", "you confirmed is Key 3, 29 December 2026: keep that paper"),
                                (but("backup", key_waiting=True, key_removing=True, key_name=""), "Backups", "Keep all your papers"), (but("backup", key_waiting=True, key_name="", key_asked=""), "Backups", "Keep all your papers"),
                                (GOOD, "Backups", "Your recovery key is Key 3, 29 December 2026."), (but("backup", key_name=""), "Backups", "Keep all your papers"),
                                (but("backup", queued=True), "Backups", "is queued"), (but("backup", queued=True, waits_for="OBS is open"), "Backups", "waits, because OBS is open"),
                                (but("backup", running=True, waits_for="OBS is open"), "Backups", "has begun and waits"),
                                (but("backup", last_stored=None, last_complete=None), "Backups", "never"), (but("backup", last_stored=1, last_complete=1), "Backups", "more than a week"),
                                (but("backup", last_complete=1_799_000_000, result="partial", skipped=1), "Backups", "newer one from"), (but("backup", last_complete=None, result="partial", skipped=1), "Backups", "1 file could not"),
                                (but("backup", last_complete=None, result="partial", databases_not_checked=2), "Backups", "2 databases were in use or damaged"),
                                (but("backup", last_complete=None, result="partial", databases_not_checked=1, databases=["/home/sam/a.db"]), "Backups", "checked copy: /home/sam/a.db. What"),
                                (but("backup", last_complete=1, result="partial", databases_not_checked=5, databases=["/a", "/b", "/c", "/d", "/e"]), "Backups", "checked copy: /a, /b, /c and 2 more. What"),
                                (but("backup", result="The backup drive is full."), "Backups", "drive is full"), (but("backup", test="damaged"), "Backups", "DAMAGE"),
                                (but("backup", skipped=3), "Backups", "3 files"), ({**GOOD, "stopped": True, "stop_confirmed": True, "stop_durable": True, "stop_ended": True}, "STOP is on", "your password"), (but("graphics", secure_boot=True, signed=False), "Screen", "sudo troll-sign"),
                                (but("graphics", basic=True, why="It was dark."), "Screen", "It was dark."), (but("help", on=True, until=1), "Remote help is ON", "Until"),
                                (but("update", on=True, state="undone", new="9"), "Updates", "went back")):
            with self.subTest(words):
                self.assertIn(words, page(s)[title][0])

    def test_the_screen_is_not_switched_while_the_start_is_checked(self):
        """29 Dec 2026, Codex: pressed too early it changed the other copy, and the next start was the same again."""
        for basic, name in ((True, "Try the graphics card again"), (False, "Use the basic screen next time")):
            for settled in (True, False):
                text, buttons = page(but("graphics", basic=basic, settled=settled))["Screen"]
                self.assertEqual((name in buttons, "still being checked" in text, "Use the safe screen next time" in buttons), (settled, not settled, True))
        for do in (door.graphics_card, door.graphics_basic):
            for tried, check, may in (("0", "activating", True), ("1", "activating", False), ("1", "inactive", False), ("1", "failed", True)):
                with mock.patch.multiple(door.safe, slot=lambda: "A", grub_env=lambda: {"ORDER": "A B", "A_OK": "1", "B_OK": "1", "A_TRY": tried, "B_TRY": "0"}, run=lambda *a, **k: (0, check),
                                         set_grub_env=mock.DEFAULT, notice=mock.DEFAULT) as m:
                    if may:
                        self.assertIn("next start", do(None, None)["say"])
                    else:
                        with self.assertRaisesRegex(door.No, "still being checked"):
                            do(None, None)
                    self.assertEqual(m["set_grub_env"].called, may, (tried, check))

    def test_a_restart_is_only_promised_once_stop_is_saved(self):
        """The drive can hang, or the STOP service can be away. Then one mark in memory is all there is, and a restart loses it."""
        on = {**GOOD, "stopped": True, "stop_confirmed": True}
        both = page({**on, "stop_complete": True, "stop_durable": True, "stop_ended": True})["STOP is on"][0]
        self.assertIn("still on after a restart", both); self.assertIn("Clear STOP in Trollie", both)
        for row, words, never in (({"stop_complete": False}, ("could lose it", "cannot confirm yet that all", "look here first"), ("othing new starts", "still on after", "has stopped, and", "restart the PC.", "Clear STOP in")),
                                  ({"stop_ended": True}, ("could lose it", "All AI work has stopped"), ("still on after", "restart the PC.", "Clear STOP in")),
                                  ({"stop_durable": True}, ("still on after a restart", "cannot confirm yet that all", "restart the PC"), ("could lose it", "Clear STOP in"))):
            with self.subTest(row):
                text = page({**on, **row})["STOP is on"][0]
                for w in words:
                    self.assertIn(w, text)
                for w in never:
                    self.assertNotIn(w, text)

    def test_when_the_ai_does_not_come_back_the_page_says_so_and_has_a_way_out(self):
        on = {**GOOD, "stopped": True, "stop_confirmed": True, "stop_complete": True, "stop_durable": True, "stop_ended": True}
        text, buttons = page({**on, "stop_back": False, "stop_late": False})["STOP is on"]
        self.assertIn("starting again", text); self.assertEqual(buttons, {})
        text, buttons = page({**on, "stop_back": False, "stop_late": True})["STOP is on"]
        for words in ("DOES NOT ANSWER", "only just begun again", "it did not come back", "files are fine", "your password", "restart the PC", "drive is full", "rescue screen", "put a backup back"):
            self.assertIn(words, text)
        self.assertEqual(buttons, {"Clear STOP without the AI": {"do": "clear-stop-alone"}})
        text, buttons = page({**on, "stop_back": True, "stop_late": True})["STOP is on"]          # it answers, but its database may be broken
        self.assertIn("If that does not work, use the button", text); self.assertEqual(list(buttons), ["Clear STOP without the AI"])
        self.assertEqual(page({**on, "stop_complete": False, "stop_ended": False, "stop_back": False, "stop_late": True})["STOP is on"][1], {}, "not before it is complete")

    def test_a_core_that_dies_every_few_seconds_is_not_back(self):
        for said, lived, age, want in ((OSError(), True, 999, False), ((500, {}), True, 999, False), ((200, {"ok": True}), False, 999, False), ((200, {"ok": True}), True, 999, True), ((200, {"ok": True}), False, 20, True)):
            with self.subTest(said=said, lived=lived), mock.patch.multiple(safe, core=MagicMock(side_effect=[said]), older=lambda *_: lived, now=lambda: 0.0, part=MagicMock()):
                self.assertIs(door.core_back(age), want)

    def test_a_sign_of_stop_that_nobody_confirms_promises_nothing(self):
        """A drive that only did not answer in time counts as STOP too. Then nobody ends anything."""
        text = page({**GOOD, "stopped": True, "stop_ended": True, "stop_durable": True})["STOP is not confirmed"][0]
        self.assertIn("does not confirm it", text); self.assertIn("Super+Escape again", text)
        for never in ("othing new starts", "I am ending", "has stopped, and", "still on after", "Clear STOP in"):
            self.assertNotIn(never, text)

    def test_what_stop_leaves_running_is_said(self):
        for s, title in ((GOOD, "STOP"), ({**GOOD, "stopped": True, "stop_confirmed": True}, "STOP is on"), ({**GOOD, "stopped": True}, "STOP is not confirmed")):
            for words in ("apps you opened yourself", "OBS", "spare system", "App installs, copies from Windows and the camera are not part of it", "can miss STOP"):
                self.assertIn(words, page(s)[title][0])

    def test_no_old_key_is_promised_once_a_new_one_is_confirmed(self):
        text, buttons = page(but("backup", key_waiting=True, key_removing=True))["Backups"]
        self.assertNotIn("still works", text); self.assertNotIn("I have the key on paper", buttons)

    def test_a_button_only_when_it_can_work(self):
        self.assertNotIn("Install version 5", page(but("update", on=True, ready=False, checked="5"))["Updates"][1])
        self.assertIn("Install version 5", page(but("update", on=True, ready=True, checked="5"))["Updates"][1])
        known = {b["do"] for s in (GOOD, but("backup", set_up=False), but("backup", key_confirmed=False), but("update", on=True, ready=True, checked="5"), but("graphics", basic=True), but("help", on=True))
                 for _, buttons in page(s).values() for b in buttons.values()} | {"backup-setup", "backup-written", "state", "clear-stop", "clear-stop-alone"}   # clear-stop is for the Ask window
        self.assertEqual(known, set(door.CAN))


class Window(unittest.TestCase):
    def setUp(self):
        self.sent, self.answers, self.made = [], {"state": GOOD}, []
        class Kiosk:
            def __init__(me, Gtk, GLib, parent, *rest):
                me._gtk, me._stack, me._profiles, me._intent = Gtk, MagicMock(), MagicMock(), MagicMock()
                me._idle = lambda fn: fn()
                me._intent.closed.is_set.return_value = False
        gtk = MagicMock()
        def button(label="", **_):
            b = MagicMock(); b.text = label
            b.connect.side_effect = lambda _, fn: setattr(b, "go", lambda: fn(b))
            self.made.append(b)
            return b
        gtk.Button.side_effect = button
        self.checks = []
        gtk.CheckButton.side_effect = lambda **k: self.checks.append(MagicMock()) or self.checks[-1]
        self.labels = []
        def label(**_):
            one = MagicMock(); self.labels.append(one)
            return one
        gtk.Label.side_effect = label
        self.w = ui.with_safety(Kiosk)(gtk, MagicMock(), MagicMock(), "", None, None)
        self.w._safety_ask = lambda request, done: (self.sent.append(request), done(self.answers.get(request["do"], {"ok": True})))

    def click(self, text):
        [b for b in self.made if b.text == text][-1].go()

    def shown(self):
        return " ".join(str(c.args[0]) for one in self.labels for c in one.set_text.call_args_list + one.set_markup.call_args_list)

    def test_from_no_backup_to_the_first_one(self):
        self.answers.update({"state": but("backup", set_up=None), "backup-setup": {"ok": True, "recovery_key": "ABCD-EFGH", "key_name": "Key 7, today", "key_gen": "G2"},
                             "backup-drives": {"ok": True, "drives": [{"uuid": "u1", "name": "Blue", "size": 10**12, "windows": False, "problem": None},
                                                                      {"uuid": "u2", "name": "Old", "size": 1, "windows": False, "problem": "It is locked."}]}})
        self.click("_Safety"); self.click("Set up backups")
        self.assertEqual(len([b for b in self.made if b.text == "Use this drive"]), 1)
        self.click("Use this drive")
        self.assertEqual(self.sent[-1], {"do": "backup-setup", "uuid": "u1"})
        self.assertIn("ABCD-EFGH", self.shown()); self.assertIn("only this once", self.shown()); self.assertIn("Key 7, today", self.shown())
        typed = self.w._gtk.Entry.return_value.get_text
        typed.return_value = " wrong "                            # nothing starts before the key was typed from the paper
        self.answers["backup-written"] = {"ok": False, "why": "That is not the whole key."}
        self.answers["state"] = but("backup", key_confirmed=False, key_waiting=True, key_gen="G2")
        self.click("This is my key")
        self.assertEqual(self.sent[-2:], [{"do": "backup-written", "key": "wrong", "new": True, "gen": "G2"}, {"do": "state"}])
        self.assertIn("not the whole key", self.shown()); self.assertEqual(self.shown().count("ABCD-EFGH"), 2 * 2, "a slip keeps the key on the screen"); self.assertEqual(self.shown().count("Key 7, today"), 2 * 2)
        self.answers["backup-written"] = {"ok": True, "say": "Confirmed."}
        typed.return_value = "abcd efgh"
        self.click("This is my key")
        self.assertEqual([s["do"] for s in self.sent[-2:]], ["backup-written", "state"]); self.assertEqual(self.sent[-2]["gen"], "G2")
        self.assertIn("Confirmed.", self.shown())

    def test_a_lost_answer_is_settled_by_what_is_written_down(self):
        """The key was accepted, or not, and the word about it never arrived. In both directions."""
        lost = {"ok": False, "why": ui.LOST}
        keyed = lambda **k: but("backup", key_gen="G2", **k)
        for now, says, retry in ((keyed(key_waiting=False), "Your recovery key is Key 3, ", False),
                                 (keyed(key_waiting=True, key_removing=True), "you confirmed is Key 3, 29 December 2026: keep that paper", False),
                                 (keyed(key_waiting=True), "Keep every recovery key", True), ({"ok": False}, "Keep every recovery key", True)):
            with self.subTest(says):
                self.w._safety_key("ABCD-EFGH", "G2")
                self.answers.update({"backup-written": lost, "state": now})
                del self.labels[:], self.sent[:]
                self.click("This is my key")
                self.assertEqual([s["do"] for s in self.sent], ["backup-written", "state"])
                shown = self.shown()
                self.assertIn(says, shown); self.assertIn(ui.LOST, shown)
                self.assertEqual("ABCD-EFGH" in shown, retry, "the only place that key is ever shown")
                self.assertNotIn("works until then", shown)

    def test_a_key_already_on_paper_is_typed_without_a_new_one(self):
        self.answers["state"] = but("backup", key_confirmed=False)
        self.click("_Safety"); self.click("I have the key on paper")
        self.assertEqual([s["do"] for s in self.sent], ["state"])
        self.w._gtk.Entry.return_value.get_text.return_value = "abcd"
        self.click("This is my key")
        self.assertIn({"do": "backup-written", "key": "abcd", "new": False, "gen": "G1"}, self.sent)

    def test_windows_drive_sends_the_folder_and_the_yes(self):
        self.answers["backup-drives"] = {"ok": True, "drives": [{"uuid": "w", "name": "Games", "size": 1, "windows": True, "problem": None}]}
        self.click("_Safety"); self.click("Use another drive")
        self.w._gtk.Entry.return_value.get_text.return_value = " Backups "
        self.checks[-1].get_active.return_value = False
        self.click("Use this folder")
        self.assertIn({"do": "backup-setup", "uuid": "w", "folder": "Backups", "windows_yes": False}, self.sent)

    def test_a_no_is_shown_and_a_silent_service_too(self):
        self.answers["help-on"] = {"ok": False, "why": "STOP is on. Clear STOP first."}
        self.click("_Safety"); self.click("On for 1 hour")
        self.assertIn("STOP is on. Clear STOP first.", self.shown())
        self.answers["state"] = {"ok": False}
        self.click("_Safety")
        self.assertIn(ui.LOST, self.shown())
        self.assertFalse(ui.ask({"do": "state"}, "/nowhere")["ok"])


class Service(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="hx-lane-s-"); self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.calls = []
        for thing, new in ((safe, {"STATE": self.dir, "stopped": lambda: False, "LOCKS": self.dir / "locks", "run": self.runs, "ask_stop": lambda word: {"id": "n1", "stopped": False}}),
                           (door, {"NOW": self.dir / "backup/now"}), (os, {"fsync": lambda fd: None})):
            p = mock.patch.multiple(thing, **new); p.start(); self.addCleanup(p.stop)
        (self.dir / "backup").mkdir()
        self.peer = MagicMock(uid=os.getuid())
        self.peer.is_owner_here.return_value = True
        self.peer.password.return_value = True

    def runs(self, *argv, **kw):
        self.calls.append(argv := self.bare(argv)); said = io.StringIO()
        if argv[0] == "write":
            with contextlib.redirect_stdout(said):
                door.write(*argv[1:])
        return 0, said.getvalue()

    def bare(self, argv):
        """What runs in the slice, without the program around it."""
        argv = [str(x) for x in argv]
        if argv[0] != door.RUN:
            self.assertNotIn(Path(argv[0]).name, ("troll-backup.py", "troll-update.py", "troll-help.py"), "outside the slice")
            return argv
        self.assertEqual(argv[argv.index("--slice") + 1], "troll-ai.slice"); self.assertIn("--wait", argv)
        at = argv.index("work"); self.assertEqual((argv[at - 1], argv[at + 1]), (door.SELF, "n1"))
        return argv[at + 2:]

    def say(self, **row):
        return door.answer(self.peer, json.dumps(row).encode())

    def test_nobody_else_gets_anything(self):
        self.peer.is_owner_here.return_value = False
        for do in door.CAN:
            self.assertFalse(self.say(do=do)["ok"], do)
        self.assertEqual(self.calls, [])
        self.peer.is_owner_here.return_value = True
        for line in (b"", b"[]", b"{", b'{"do": ["state"]}', b'{"do": "main"}', b"\xff"):
            self.assertFalse(door.answer(self.peer, line)["ok"], line)

    def test_no_password_no_step(self):
        self.peer.password.return_value = False
        ran = []
        with mock.patch.object(door, "tool", lambda name, *a, **k: ran.append(a) or {"ok": True, "drives": [{"uuid": "u", "name": "Blue"}]}), \
             mock.patch.object(door, "go", lambda unit: ran.append(unit)):
            self.assertFalse(self.say(do="backup-setup", uuid="u")["ok"])
            self.assertFalse(self.say(do="backup-newkey")["ok"])
        self.assertEqual(ran, [("drives",)])                       # looked, and that is all

    def test_key_first_backup_after(self):
        key = {"ok": True, "drives": [{"uuid": "u", "name": "Blue"}], "recovery_key": "K", "name": "Key 1, d", "gen": "G3"}
        with mock.patch.object(door, "tool", lambda *a, **k: key):
            self.assertEqual(self.say(do="backup-setup", uuid="u"), {"ok": True, "recovery_key": "K", "key_name": "Key 1, d", "key_gen": "G3"})
            self.assertFalse(self.say(do="backup-setup", uuid="other")["ok"])
        self.assertEqual(list((self.dir / "backup").iterdir()), [])        # never written anywhere
        start, config = ["systemctl", "start", "--no-block", "troll-backup.service"], self.dir / "backup/config.json"
        config.write_text('{"recovery": {"confirmed": false}}')
        self.assertIn("on paper", self.say(do="backup-now")["why"])
        with mock.patch.object(safe, "run", lambda *a, **k: (1, '{"ok": false, "why": "That key does not open this backup."}')):
            self.assertIn("does not open", self.say(do="backup-written", key="x", gen="")["why"])
            self.assertIn("proper choice", self.say(do="backup-written", key="x")["why"], "an answer to no question")
        self.assertFalse(door.NOW.exists() or start in self.calls)
        def confirm(*a, **k):
            if self.bare(a)[0] == "write":
                return self.runs(*a)
            self.calls.append(self.bare(a) + [k.get("input")])
            config.write_text('{"recovery": {"confirmed": true, "waiting": false}}')
            return 0, '{"ok": true, "name": "Key 1, d", "removing": false}'
        with mock.patch.object(safe, "run", confirm):
            said = self.say(do="backup-written", key="AB CD", new=True, gen="G3")["say"]
            self.assertIn("backup is queued", said); self.assertIn("confirmed: Key 1, d. Keep that paper. The others I replaced with it no longer work", said)
        self.assertEqual(self.calls[0][1:], ["confirm", "--gen=G3", "--new", "AB CD\n"])   # by standard input: other programs can read an argument
        self.assertTrue(door.NOW.exists())
        self.assertIn(start, [c[:4] for c in self.calls])

    def test_only_the_stop_service_can_confirm(self):
        """A drive that is slow counts as STOP at once (safe.stopped), and that is no word about what is saved."""
        part = lambda name: MagicMock(STATUS="/none", HOME=Path("/none"), WHY="/none")
        for said, want in (({}, (False, False, False)), ({"stopped": True, "complete": False, "durable": False, "ended": True}, (False, False, True)),
                           ({"stopped": True, "complete": True, "durable": True, "ended": True}, (True, True, True))):
            with mock.patch.object(safe, "part", part), mock.patch.multiple(safe, slot=lambda: "A", grub_env=lambda: {}, busy=lambda: None, stopped=lambda: True, ask_stop=lambda word: said):
                got = door.state()
                self.assertEqual(tuple(got[k] for k in ("stop_complete", "stop_durable", "stop_ended")), want)
                if not said.get("durable"):
                    self.assertIn("could lose it", self.say(do="clear-stop")["why"])

    def test_the_button_also_backs_up_when_nothing_is_due(self):
        backup, jobs = safe.part("troll-backup"), []
        b = MagicMock(own=self.dir / "backup"); b.due.return_value = []; b.attempt.side_effect = lambda j: jobs.append(j) or True
        with mock.patch.multiple(backup, Backup=lambda: b, private_mounts=lambda: None), mock.patch.object(safe, "busy", lambda: "OBS is open"):
            backup.main(["due"])
            self.assertEqual(jobs, [])
            door.NOW.touch(); backup.main(["due"])
            self.assertEqual((jobs, door.NOW.exists()), ([], True), "it waits for OBS, and is not forgotten")
            with mock.patch.object(safe, "busy", lambda: None):
                backup.main(["due"]); backup.main(["due"])
        self.assertEqual(jobs, [["backup"]])

    def test_nothing_is_written_for_a_question_from_before_or_under_a_stop(self):
        """STOP was pressed and cleared while the password was typed, or the question itself is from the time when STOP was on."""
        (self.dir / "backup/config.json").write_text('{"recovery": {"confirmed": true}}'); safe.save(self.dir / "backup/checked.json", {"version": "202701010000"})
        update = MagicMock(HOME=self.dir / "backup", APPROVED=self.dir / "approved.json"); update.alone = lambda do, *a, wait: do(*a)
        update.No = type("No", (Exception,), {})
        help_ = MagicMock(); help_.No = type("No", (Exception,), {})
        for name, first in (("pressed and cleared", {"id": "n0", "stopped": False}), ("asked under STOP", {"id": "n1", "stopped": True}), ("nobody said", {})):
            for do, part, more in (("backup-now", None, {}), ("update-install", update, {}), ("help-on", help_, {"hours": 1})):
                with self.subTest(name, do=do):
                    said = [first]; self.calls.clear()
                    with mock.patch.object(safe, "ask_stop", lambda word: said.pop() if said else {"id": "n1", "stopped": False}), mock.patch.object(safe, "part", lambda name: part):
                        self.assertFalse(self.say(do=do, **more)["ok"])
                    self.assertFalse(door.NOW.exists() or (self.dir / "approved.json").exists()); self.assertEqual(self.calls, [])

    def test_queued_until_it_is_stored(self):
        """Nobody here knows that a backup began, so nobody says so. Two presses are one wish."""
        config = self.dir / "backup/config.json"; config.write_text('{"recovery": {"confirmed": true, "waiting": false, "name": "Key 1, d"}}')
        part = lambda name: MagicMock(STATUS="/none", HOME=Path("/none"), WHY="/none")
        for _ in range(2):
            got = self.say(do="backup-now"); self.assertTrue(got["ok"]); self.assertIn("queued", got["say"]); self.assertNotIn("start", got["say"].lower())
        with mock.patch.object(safe, "busy", lambda: "OBS is open"):
            self.assertIn("because OBS is open", self.say(do="backup-now")["say"])
        with mock.patch.object(safe, "part", part), mock.patch.multiple(safe, slot=lambda: "A", grub_env=lambda: {}, busy=lambda: None):
            see = lambda: {k: v for k, v in door.state()["backup"].items() if k in ("queued", "running", "key_name")}
            self.assertEqual(see(), {"queued": True, "running": False, "key_name": "Key 1, d"})
            door.NOW.rename(door.NOW.with_name("now.begun"))
            self.assertTrue(see()["queued"], "it began once and was cut")
            with mock.patch.object(door, "busy", lambda unit: True):
                self.assertEqual((see()["queued"], see()["running"]), (False, True))
                door.NOW.touch(); self.assertTrue(see()["queued"], "pressed again while one runs")
            door.NOW.unlink(); door.NOW.with_name("now.begun").unlink(); self.assertFalse(see()["queued"])
            with mock.patch.object(safe, "stopped", lambda: True):
                self.assertIn("STOP is on", self.say(do="backup-now")["why"]); self.assertFalse(door.NOW.exists())

    def test_an_answer_that_was_cut_does_not_say_that_nothing_happened(self):
        with mock.patch.object(safe, "run", lambda *a, **k: (124, "took too long")):
            why = self.say(do="backup-written", key="x", gen="")["why"]
        self.assertNotIn("Nothing was changed", why); self.assertIn("do not know", why)

    def test_update_version_comes_from_the_checked_file(self):
        update = MagicMock(HOME=self.dir / "backup"); update.FILE.exists.return_value = True
        safe.save(self.dir / "backup/checked.json", {"version": "202701010000"})
        with mock.patch.object(safe, "part", lambda name: update):
            self.assertTrue(self.say(do="update-install", version="something nice")["ok"])
        self.peer.password.assert_called_once_with("update", version="202701010000")

    def test_real_socket_with_the_kernels_own_word_for_who_asks(self):
        """The whole program on a real socket. The asker is us, and we are not an enrolled owner, so the answer is no."""
        ours, theirs = socket.socketpair()
        ours.settimeout(60)
        p = subprocess.Popen([sys.executable, "-IB", str(LIB / "troll-safety.py")], stdin=theirs, stderr=subprocess.PIPE)
        theirs.close()
        ours.sendall(b'{"do": "state"}\n')
        got = json.loads(ours.recv(4096))
        self.assertEqual(p.wait(60), 0, p.stderr.read()); p.stderr.close(); ours.close()
        self.assertFalse(got["ok"]); self.assertIn("owner", got["why"])

    def test_every_password_question_exists_and_is_never_remembered(self):
        import re
        tree = ET.parse(HERE / "overlay/usr/share/polkit-1/actions/online.mominc.troll-safety.policy")
        ids = {a.get("id").rsplit(".", 1)[1] for a in tree.iter("action")}
        used = set(re.findall(r'sure\(peer, "([a-z]+)"', (LIB / "troll-safety.py").read_text("utf-8")))
        self.assertEqual(ids, used)
        self.assertEqual({d.text for d in tree.iter("allow_active")}, {"auth_self"})
        self.assertEqual({d.text for n in ("allow_any", "allow_inactive") for d in tree.iter(n)}, {"no"})


class Image(unittest.TestCase):
    def test_everything_is_switched_on_in_the_image(self):
        """Debian's preset starts nothing by itself here, so a service that is not in builder.sh would never run."""
        import re
        text = (HERE / "builder.sh").read_text("utf-8").replace("\\\n", " ")
        on = {u for line in re.findall(r"systemctl enable (.*)", text) for u in line.split()}
        units = HERE / "overlay/etc/systemd/system"
        want = {u.name for u in units.iterdir() if u.is_file() and u.name.startswith("troll-") and "[Install]" in u.read_text("utf-8")}
        self.assertEqual({u for u in want if u not in on}, {"troll-resolvers.service"} & want)
        dconf = (HERE / "overlay/etc/dconf/db/troll.d/00-troll").read_text("utf-8")
        for ext in (HERE / "overlay/usr/share/gnome-shell/extensions").iterdir():
            self.assertIn(f"'{ext.name}'", dconf)
            self.assertEqual(json.loads((ext / "metadata.json").read_text("utf-8"))["uuid"], ext.name)


if __name__ == "__main__":
    unittest.main()

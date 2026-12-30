"""What went wrong, sleep, remote help and the rescue screen (lane S). Needs Linux; runs as a normal user in folders of its own.
The parts that need root (mount, cryptsetup, e2fsck on a drive) are proven by proof/safety_proof.py in a virtual PC.
python3 -B -m unittest test_rescue"""
import contextlib
import errno
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
LIB = HERE / "overlay/usr/libexec/hexgenie"
if sys.platform == "win32":
    raise unittest.SkipTest("needs Linux")
sys.path.insert(0, str(LIB))
import troll_safe as safe  # noqa: E402
os.environ["PATH"] += ":/usr/sbin:/sbin"
TOOLS = os.environ.get("HX_INSTALL_TOOLS")

evidence, sleep, help_, rescue = (safe.part(n) for n in ("troll-evidence", "troll-sleep", "troll-help", "troll-rescue"))
OOPS = """<1>[ 12.3] BUG: kernel NULL pointer dereference, address: 0000000000000008
<4>[ 12.3] CPU: 3 PID: 4242 Comm: my secret app Tainted: P
<4>[ 12.3] RIP: 0010:nv_open_q+0x1a/0x90 [nvidia]
<6>[ 12.3] usb 1-2: SerialNumber: 0123PRIVATE
<4>[ 12.3]  ? __die_body+0x1b/0x60
<4>[ 12.3]  do_syscall_64+0x5f/0x130
<3>[ 12.3] NVRM: Xid (PCI:0000:01:00): 79, pid=4242, name=letter-to-anna.odt, GPU has fallen off the bus.
<0>[ 12.4] Kernel panic - not syncing: Fatal exception
"""


class Folder(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="hx-lane-s-")
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        for p in (mock.patch.object(safe, "tell", lambda line: None), mock.patch.object(os, "fsync"), mock.patch.object(os, "sync"),
                  mock.patch.object(safe, "LOCKS", self.dir / "locks", create=True)):
            p.start(); self.addCleanup(p.stop)

    def patch(self, thing, **new):
        for k, v in new.items():
            p = mock.patch.object(thing, k, v)
            p.start(); self.addCleanup(p.stop)


class Evidence(Folder):
    def setUp(self):
        super().setUp()
        self.patch(evidence, RUNNING=self.dir / "running", CRASHES=self.dir / "crashes", PSTORE=self.dir / "pstore")
        self.patch(safe, STATE=self.dir)

    def test_a_crash_leaves_only_function_names(self):
        (self.dir / "pstore/1").mkdir(parents=True)
        (self.dir / "pstore/1/dmesg.txt").write_text(OOPS)
        self.assertEqual(evidence.take_crashes(evidence.PSTORE, evidence.CRASHES), 1)
        kept = "".join(p.read_text() for p in evidence.CRASHES.glob("*.txt")) + (self.dir / "events.jsonl").read_text()
        for private in ("secret", "PRIVATE", "anna", "4242"):
            self.assertNotIn(private, kept)
        for wanted in ("nv_open_q+0x1a/0x90 [nvidia]", "__die_body", "do_syscall_64", '"xid": 79', '"panic": 1'):
            self.assertIn(wanted, kept)
        self.assertEqual(evidence.take_crashes(evidence.PSTORE, evidence.CRASHES), 0)       # told once

    def test_never_more_than_five_reports_of_64_kb(self):
        evidence.CRASHES.mkdir()
        for n in range(9):
            (evidence.CRASHES / f"2026010{n}-000000.txt").write_text("old")
        evidence.PSTORE.mkdir()
        (evidence.PSTORE / "dmesg").write_text("] do_x+0x1/0x2\n" * 50_000)
        evidence.take_crashes(evidence.PSTORE, evidence.CRASHES)
        files = sorted(evidence.CRASHES.iterdir())
        self.assertEqual(len(files), evidence.KEEP)
        self.assertLessEqual(files[-1].stat().st_size, evidence.MAX + 1)

    def test_the_log_becomes_facts(self):
        failed = {"MESSAGE_ID": evidence.UNIT_FAILED}
        units = [{**failed, "UNIT": "cups.service"}, {**failed, "UNIT": "cups.service"}, {**failed, "UNIT": "backup-anna letter.service"},
                 {**failed, "UNIT": "user@1000.service"}, {**failed, "UNIT": ["x"][0]}, {"MESSAGE_ID": evidence.OUT_OF_MEMORY}]
        kernel = [{"MESSAGE": "blk_update_request: I/O error, dev sda, sector 9"}, {"MESSAGE": "NVRM: Xid (PCI:0): 31, x"}, {"MESSAGE": [1, 2]}]
        got = evidence.last_time(units, kernel)
        self.assertEqual([(k, a) for k, a, _ in got], [("service-failed", "cups.service"), ("out-of-memory", "memory"), ("graphics-card-error", "graphics"), ("drive-error", "drive")])
        self.assertEqual(evidence.last_time([], []), [])

    def test_power_lost_is_noticed_and_a_proper_end_is_not(self):
        self.patch(evidence, last_time=lambda *a: [], journal=lambda *a, **k: [])
        evidence.start()
        self.assertEqual(safe.notes(), [])                            # the very first start
        evidence.start()
        self.assertEqual(safe.notes(), [])                            # only the service again
        safe.save(evidence.RUNNING, {"boot": "another"})
        evidence.start()
        self.assertEqual([r["kind"] for r in safe.notes()], ["power-lost"])
        self.patch(safe, run=lambda *a, **k: (0, "running"))
        evidence.stop()
        self.assertTrue(evidence.RUNNING.exists())                    # a restart of the service is not the end of the PC
        self.patch(safe, run=lambda *a, **k: (1, "stopping"))
        evidence.stop()
        self.assertFalse(evidence.RUNNING.exists())

    def test_every_word_that_is_written_down_has_a_sentence(self):
        import re
        used = set()
        for f in LIB.glob("*.py"):
            used |= set(re.findall(r"""safe\.note\(\s*"([a-z-]+)\"""", f.read_text("utf-8")))
        self.assertGreater(len(used), 5)
        used |= {start + end for start in used if start.endswith("-") for end in ({"graphics-": ("dark", "driver", "unsigned"), "update-": ("done", "undone", "interrupted", "failed")}[start])}
        self.assertEqual({u for u in used if not u.endswith("-")} - evidence.WORDS.keys(), set())
        for kind in (*evidence.WORDS, "new-kind"):
            row = evidence.tell_plain({"at": 1, "kind": kind, "about": "core"})
            self.assertNotRegex(row["what"] + row["meaning"], r"[{}]")


class Sleep(Folder):
    def test_only_a_clear_answer_counts_as_no_work(self):
        def says(code, row):
            return lambda *a, **k: (code, row)
        self.assertFalse(sleep.working(says(200, {"tasks": []})))
        self.assertFalse(sleep.working(says(200, {"tasks": [{"run": {"state": "completed"}}, {"run": None}]})))
        self.assertTrue(sleep.working(says(200, {"tasks": [{"run": {"state": "running"}}]})))
        for bad in (says(500, {}), says(200, {}), says(200, {"tasks": None}), says(200, [])):
            self.assertTrue(sleep.working(bad))
        def silent(*a, **k):
            raise socket.timeout()
        self.assertTrue(sleep.working(silent))

    def test_work_ends_with_stop_and_nothing_comes_back_under_stop(self):
        ran, pressed = [], []
        self.patch(safe, run=lambda *a, **k: ran.append(a[1:]) or (0, ""), note=lambda *a, **k: None, notice=lambda *a, **k: None, stopped=lambda: False)
        self.patch(sleep, working=lambda: False)
        sleep.before(lambda: pressed.append(1))
        self.assertEqual((pressed, ran), ([], [("stop", "troll-ai.slice")]))
        self.patch(sleep, working=lambda: True)
        sleep.before(lambda: pressed.append(1))
        self.assertEqual(pressed, [1])
        ran.clear(); sleep.after()
        self.assertIn("troll-ai.target", ran[0])
        pressed = []
        self.patch(safe, run=lambda *a, **k: (124, "took too long"))
        self.patch(sleep, working=lambda: False)
        sleep.before(lambda: pressed.append(1))
        self.assertEqual(pressed, [1], "work that did not end would go on after the sleep")
        self.patch(safe, stopped=lambda: True)
        ran.clear(); sleep.after()
        self.assertEqual(ran, [])


class Help(Folder):
    def setUp(self):
        super().setUp()
        self.ran = []
        self.answers = {}
        def run(*a, **k):
            self.ran.append([str(x) for x in a])
            return self.answers.get(a[0], (0, ""))
        self.patch(safe, run=run, stopped=lambda: False, NOTICES=self.dir / "notices")
        self.patch(safe, LOCKS=self.dir / "locks", ask_stop=lambda word: {"id": "n", "stopped": False})
        self.patch(help_, STATE=self.dir / "help.json", ISSUE=self.dir / "issue.d/h.issue", OFFLINE=self.dir / "offline")
        self.answers["systemctl"] = (3, "inactive")
        self.uid = os.getuid()

    def test_every_reason_not_to_start(self):
        for hours in (0, 3, 24, "1"):
            with self.assertRaises(help_.No):
                help_.may_start(self.uid, hours)
        self.assertTrue(help_.may_start(self.uid, 1))
        for change in (lambda: self.patch(safe, stopped=lambda: True), lambda: (self.dir / "offline").write_text("offline\n"),
                       lambda: self.answers.update(systemctl=(0, "active")), lambda: self.answers.update(runuser=(1, ""))):
            with self.subTest(change):
                self.setUp()
                change()
                with self.assertRaises(help_.No):
                    help_.on(self.uid, 1)
                self.assertFalse([r for r in self.ran if r[0] == "systemd-run"])

    def test_it_is_limited_visible_and_gone_afterwards(self):
        until = help_.on(self.uid, 2)
        self.assertAlmostEqual(until, time.time() + 7200, delta=5)
        argv = next(r for r in self.ran if r[0] == "systemd-run")
        for wanted in ("troll-ai.slice", "RuntimeMaxSec=7200", "NoNewPrivileges=yes", "CapabilityBoundingSet=", str(self.uid)):
            self.assertIn(wanted, argv)
        self.assertTrue((self.dir / "notices/help.json").exists() and "ON until" in help_.ISSUE.read_text())
        self.assertTrue([r for r in self.ran if r[0] == "wall"])
        help_.off()
        self.assertFalse(list((self.dir / "notices").iterdir()) or help_.ISSUE.exists() or help_.STATE.exists())

    def test_a_yes_from_before_a_stop_starts_nothing(self):
        """systemd can take its time, and STOP can be pressed and cleared before T3 Code begins. So the service itself asks first, as root."""
        help_.alone(help_.start, self.uid, 1, "n0")
        argv = next(r for r in self.ran if r[0] == "systemd-run")
        first = next(a for a in argv if a.startswith("ExecStartPre=+")).split(); self.assertEqual(first[1:], ["still", "n0"])
        self.assertEqual(help_.main(first[1:]), 1); self.assertEqual(help_.main(["still", "n"]), 0)
        for no in ({}, {"id": "n"}, {"id": "n", "stopped": True}, {"id": None, "stopped": False}):
            self.patch(safe, ask_stop=lambda word: no); self.assertEqual(help_.main(["still", "n"]), 1)
        self.patch(safe, stopped=lambda: True); self.patch(help_, t3=lambda home: ([sys.executable, "-c", f"open({str(self.dir / 'ran')!r}, 'w')"], {}))
        self.assertEqual(help_.serve(self.dir), 1); self.assertFalse((self.dir / "ran").exists())

    def test_failed_start_leaves_no_sign_that_it_is_on(self):
        self.answers["systemd-run"] = (1, "")
        with self.assertRaises(help_.No):
            help_.on(self.uid, 1)
        self.assertFalse(help_.STATE.exists() or help_.ISSUE.exists())

    def test_switched_on_twice_at_once(self):
        """The second start fails because the first one runs. What says that help is on stays."""
        real, both, on = safe.run, threading.Barrier(2), []
        def run(*a, **k):
            if a[0] == "systemctl":
                return (0, "active") if on else (3, "inactive")
            if a[0] == "systemd-run":
                if on:
                    return 1, "exists already"
                on.append(1)
            if a[0] == "runuser":
                try:
                    both.wait(1)                       # without a lock both have looked by now, and both saw that it is off
                except threading.BrokenBarrierError:
                    pass
            return 0, ""
        self.patch(safe, run=run)
        said = []
        def one():
            try:
                said.append(help_.on(self.uid, 1))
            except help_.No as exc:
                said.append(str(exc))
        todo = [threading.Thread(target=one) for _ in "ab"]
        [t.start() for t in todo]; [t.join() for t in todo]
        self.assertEqual(sum(isinstance(s, int) for s in said), 1, said)
        self.assertTrue(help_.STATE.exists() and help_.ISSUE.exists() and (self.dir / "notices/help.json").exists(), "it is on and nothing says so")

    def test_never_says_off_while_it_may_be_on(self):
        help_.on(self.uid, 1)
        for answer in ((0, "active"), (0, "deactivating"), (124, "took too long")):
            self.answers["systemctl"] = answer
            with self.subTest(answer):
                with self.assertRaisesRegex(help_.No, "could not be switched off"):
                    help_.off()
                help_.tidy()
                self.assertTrue(help_.STATE.exists() and help_.ISSUE.exists())
        self.answers["systemctl"] = (3, "inactive")
        help_.tidy()
        self.assertFalse(help_.STATE.exists() or help_.ISSUE.exists())

    def test_never_on_without_saying_so(self):
        self.patch(help_, ISSUE=Path("/proc/nothing-here/h.issue"))
        with self.assertRaises(help_.No):
            help_.on(self.uid, 1)
        self.assertIn(["systemctl", "stop", help_.UNIT], self.ran)
        self.assertFalse(help_.STATE.exists())

    def test_finds_t3_and_ends_it_when_the_pc_goes_offline(self):
        self.assertIsNone(help_.t3(self.dir))
        app = self.dir / ".local/share/troll-apps/t3code"
        (app / "resources").mkdir(parents=True); (app / "resources/app.asar").touch()
        for name in ("AppRun", "chrome-sandbox", "libffmpeg.so", "t3code"):
            (app / name).touch(); (app / name).chmod(0o755)
        self.assertEqual(Path(help_.t3(self.dir)[0][0]).name, "t3code")
        own = self.dir / ".local/bin/t3"
        own.parent.mkdir(parents=True)
        own.write_text(f"#!/bin/sh\nenv > {self.dir}/env\necho \"$@\" > {self.dir}/args\nexec sleep 60\n"); own.chmod(0o755)
        real = time.sleep
        def nap(_):
            real(0.05)
            if (self.dir / "args").exists() and (self.dir / "args").read_text():
                help_.OFFLINE.write_text("offline")
        self.patch(help_.time, sleep=nap)
        begin = time.monotonic()
        self.assertEqual(help_.serve(self.dir), 0)
        self.assertLess(time.monotonic() - begin, 30)
        self.assertEqual((self.dir / "args").read_text(), "serve\n")
        self.assertIn("T3CODE_HOST=127.0.0.1\n", (self.dir / "env").read_text())
        self.assertIn("T3CODE_LAN=false\n", (self.dir / "env").read_text())


class Rescue(Folder):
    def test_finds_only_whole_troll_systems(self):
        def disk(name, labels):
            return {"name": name, "type": "disk", "size": 10**12, "model": "X ", "children": [{"path": f"/dev/{name}{i}", "partlabel": n} for i, n in enumerate(labels, 1)]}
        tree = {"blockdevices": [disk("sda", rescue.NEEDED), disk("sdb", ["Basic data partition", "EFI"]), disk("sdc", rescue.NEEDED[:4]), {"name": "sr0", "type": "rom"}]}
        got = rescue.systems(tree)
        self.assertEqual([s["name"] for s in got], ["sda"])
        self.assertEqual(got[0]["parts"]["HEXGENIE_STATE"], "/dev/sda4")

    def test_the_menus_memory(self):
        new = rescue.menu_memory({"ORDER": "B A", "A_TRY": "1", "HX_GFX_A": "basic", "JUNK": "x"}, {"A": "6.12", "B": None})
        self.assertEqual((new["ORDER"], new["A_OK"], new["B_OK"], new["A_TRY"], new["HX_KVER_A"], new["HX_GFX_A"]), ("B A", "1", "0", "0", "6.12", "basic"))
        self.assertFalse({"JUNK", "HX_KVER_B"} & new.keys())
        self.assertEqual(rescue.menu_memory({"ORDER": "rm -rf"}, {"A": None, "B": "1"})["ORDER"], "A B")

    @unittest.skipUnless((shutil.which("grub-editenv") or TOOLS and os.path.isfile(TOOLS + "/run-debian")) and shutil.which("mkfs.ext4") and shutil.which("e2fsck"), "needs grub-editenv (or HX_INSTALL_TOOLS with run-debian) and e2fsprogs")
    def test_repairs_a_broken_start_on_drive_files(self):
        """The real e2fsck and grub-editenv; only the mounting is replaced, because that needs root."""
        root, parts, places = self.dir / "root", {}, {}
        if not shutil.which("grub-editenv"):
            (self.dir / "bin").mkdir()
            (self.dir / "bin/grub-editenv").write_text(f'#!/bin/sh\nexec {TOOLS}/run-debian grub-editenv "$@"\n'); (self.dir / "bin/grub-editenv").chmod(0o755)
            p = mock.patch.dict(os.environ, PATH=f"{self.dir}/bin:" + os.environ["PATH"])
            p.start(); self.addCleanup(p.stop)
        for path in ("boot/grub/grub.cfg", "usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed", "usr/lib/shim/mmx64.efi.signed", "usr/lib/shim/shimx64.efi.signed"):
            (root / path).parent.mkdir(parents=True, exist_ok=True); (root / path).write_text("good " + path)
        for name in rescue.NEEDED:
            parts[name] = str(self.dir / name)
            places[parts[name]] = self.dir / ("in-" + name)
            places[parts[name]].mkdir()
            subprocess.run(["truncate", "-s", "8M", parts[name]], check=True)
            subprocess.run(["mkfs.ext4", "-q", "-F", parts[name]], check=True)
        a = places[parts["HEXGENIE_ROOT_A"]]
        (a / "boot").mkdir(); (a / "boot/vmlinuz-6.12").write_text("k"); (a / "boot/initrd.img-6.12").write_text("i")
        with open(parts["HEXGENIE_ROOT_B"], "r+b") as f:
            f.write(bytes(64 << 10))                                                          # this copy is destroyed
        boot, esp = places[parts["HEXGENIE_BOOT"]], places[parts["HEXGENIE_ESP"]]
        (boot / "grub").mkdir(); (boot / "grub/grub.cfg").write_text("broken"); (boot / "grub/grubenv").write_text("short")
        @contextlib.contextmanager
        def opened(dev, name, how="ro", fs="ext4"):
            yield places[dev]
        self.patch(rescue, opened=opened, AT=str(self.dir))
        system = {"parts": parts}
        good = rescue.repair(system, root, say=lambda t: None)
        self.assertEqual(good, {"A": "6.12", "B": None})
        self.assertEqual((boot / "grub/grub.cfg").read_text(), "good boot/grub/grub.cfg")
        listed = subprocess.run(["grub-editenv", boot / "grub/grubenv", "list"], capture_output=True, text=True, check=True).stdout
        self.assertIn("A_OK=1\n", listed); self.assertIn("B_OK=0\n", listed)
        self.assertIn(b"gpt2", (esp / "EFI/debian/grub.cfg").read_bytes())
        self.assertEqual((esp / "EFI/BOOT/BOOTX64.EFI").read_text(), "good usr/lib/shim/shimx64.efi.signed")
        with open(parts["HEXGENIE_ROOT_A"], "r+b") as f:
            f.write(bytes(64 << 10))
        with self.assertRaises(rescue.Trouble):                                                # nothing left to start: say so
            rescue.repair(system, root, say=lambda t: None)

    def test_copies_everything_it_can_and_names_the_rest(self):
        src, dst = self.dir / "home", self.dir / "usb"
        (src / "sam/.cache").mkdir(parents=True); (src / "sam/.cache/x").touch(); dst.mkdir()
        (src / "sam/a:b").write_text("one"); (src / "sam/a?b").write_text("two"); (src / "sam/Grüße.txt").write_bytes(os.urandom(70_000))
        (src / "sam/link").symlink_to("/etc/passwd"); os.mkfifo(src / "sam/pipe")
        (src / "sam/locked").write_text("x"); (src / "sam/locked").chmod(0)
        bad, count = rescue.copy_all(str(src), str(dst), say=lambda t: None)
        self.assertEqual({os.path.basename(b) for b in bad}, set() if os.geteuid() == 0 else {"locked"})
        self.assertEqual(sorted(p.name for p in (dst / "sam").iterdir() if p.name != "locked"), sorted(["a_b", "a_b (2)", "Grüße.txt"]))
        self.assertEqual({(dst / "sam/a_b").read_text(), (dst / "sam/a_b (2)").read_text()}, {"one", "two"})
        self.assertEqual((dst / "sam/Grüße.txt").read_bytes(), (src / "sam/Grüße.txt").read_bytes())

    def test_a_restore_that_was_cut_short_is_finished_or_undone_first(self):
        backup = rescue.backup
        for typed, want in (("1", "new"), ("2", "old")):
            at = self.dir / want
            for p in backup.PARTS:
                (at / p).mkdir(parents=True); (at / p / "who").write_text("new" if p != "hexgenie" else "old")
                there = "before-restore-20270101-000000" if p != "hexgenie" else "restore.part/all"
                (at / there / p).mkdir(parents=True); (at / there / p / "who").write_text("old" if p != "hexgenie" else "new")
            (at / backup.JOURNAL).write_text('{"aside": "before-restore-20270101-000000"}')
            @contextlib.contextmanager
            def files(dev, write=False):
                yield at
            self.patch(rescue, files=files, storage=lambda system, ask=None: contextlib.nullcontext("/dev/x"), other_drive=lambda *a: self.fail("asked for a drive first"))
            words = iter(["0", typed])
            with contextlib.redirect_stdout(io.StringIO()), mock.patch("builtins.input", lambda q="": next(words)):
                rescue.bring_back({})
                self.assertTrue((at / backup.JOURNAL).exists())
                rescue.bring_back({})
            self.assertEqual({(at / p / "who").read_text() for p in backup.PARTS}, {want})
            self.assertFalse((at / backup.JOURNAL).exists())

    def test_a_full_drive_says_so(self):
        (self.dir / "a").mkdir(); (self.dir / "a/f").write_text("x"); (self.dir / "b").mkdir()
        def full(a, b):
            Path(b).touch()
            raise OSError(errno.ENOSPC, "full")
        self.patch(rescue.shutil, copyfile=full)
        with self.assertRaisesRegex(rescue.Trouble, "full"):
            rescue.copy_all(str(self.dir / "a"), str(self.dir / "b"), say=lambda t: None)
        self.assertEqual(list((self.dir / "b").iterdir()), [])                                 # no half file

    # ---- where rescue may write ------------------------------------------------------------------------------------
    def windows_pc(self, windows=True, **more):
        """A drive with real folders behind it. Returns (its row, its folder, [how it was opened])."""
        at, how = self.dir / "drive", []
        for n in ("Windows", "Users", "My files", "$Recycle.Bin"):
            (at / n).mkdir(parents=True, exist_ok=True)
        @contextlib.contextmanager
        def mounted(uuid, place, write=True):
            how.append((uuid, write))
            yield "/dev/x"
        row = {"uuid": "U-1", "name": "Disk", "size": 10**12, "windows": windows, "problem": None, **more}
        self.patch(rescue, DRIVE=str(at), other_drive=lambda *a: row)
        self.patch(rescue.backup, mounted=mounted)
        return row, at, how

    def typing(self, *words):
        words = iter(words)
        return mock.patch("builtins.input", lambda q="": next(words))

    def test_a_windows_drive_needs_a_folder_and_a_typed_yes(self):
        row, at, how = self.windows_pc()
        quiet = lambda: contextlib.redirect_stdout(io.StringIO())
        with quiet(), self.typing("1", "YES"):
            self.assertEqual(rescue.place_on(row), at / "My files")
        self.assertEqual(how, [("U-1", False)], "only looked at, never opened for writing before the yes")
        for no in ("yes", "", "y"):
            with quiet(), self.typing("1", no), self.assertRaisesRegex(rescue.Trouble, "Windows"):
                rescue.place_on(row)
        with quiet(), self.typing("0"):
            self.assertIsNone(rescue.place_on(row))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.typing("0"):
            rescue.place_on(row)
        self.assertNotIn("Recycle", out.getvalue()); self.assertNotIn("1  Windows", out.getvalue())
        self.assertEqual(rescue.place_on({**row, "windows": False}), at)
        with self.assertRaisesRegex(rescue.Trouble, "locked"):
            rescue.place_on({**row, "windows": False, "problem": "locked"})

    def test_the_report_and_the_copy_keep_those_rules_and_the_free_space(self):
        row, at, how = self.windows_pc()
        home = self.dir / "state/home/sam"; home.mkdir(parents=True); (home / "a").write_text("one"); (home / "b").write_text("two")
        self.patch(rescue, storage=lambda s, ask=None: contextlib.nullcontext("/dev/x"), files=lambda dev, write=False: contextlib.nullcontext(self.dir / "state"),
                   opened=lambda *a, **k: contextlib.nullcontext(self.dir))
        self.patch(safe, run=lambda *a, **k: (0, ""))
        system, before = {"parts": {"HEXGENIE_BOOT": "/x"}}, lambda: sorted(p.name for p in at.iterdir())
        was = before()
        for job in (rescue.copy_off, rescue.collect):
            with contextlib.redirect_stdout(io.StringIO()), self.typing("1", "no"), self.assertRaises(rescue.Trouble):
                job(system)
            with contextlib.redirect_stdout(io.StringIO()), self.typing("1", "YES"):
                job(system)
            self.assertEqual(before(), was, "nothing beside the folder they chose")
        made = sorted((at / "My files").iterdir())
        self.assertEqual([p.name[:14] for p in made], ["Troll OS files", "Troll OS repor"])
        self.assertEqual((made[0] / "sam/a").read_text(), "one")
        left = iter([9**12, rescue.backup.SPARE + 4, rescue.backup.SPARE + 1])                  # before it starts, then room for one of the two files
        self.patch(rescue.backup, free=lambda p: next(left)); self.patch(rescue.time, strftime=lambda f: "Troll OS again")
        with contextlib.redirect_stdout(io.StringIO()), self.typing("1", "YES"), self.assertRaisesRegex(rescue.Trouble, "full"):
            rescue.copy_off(system)
        self.assertEqual(len(list((at / "My files/Troll OS again/sam").iterdir())), 1)
        self.patch(rescue.backup, free=lambda p: rescue.backup.SPARE)
        self.patch(rescue.time, strftime=lambda f: "Troll OS report.txt")
        with contextlib.redirect_stdout(io.StringIO()), self.typing("1", "YES"), self.assertRaisesRegex(rescue.Trouble, "too full"):
            rescue.collect(system)
        self.patch(rescue.backup, free=lambda p: 9**12)
        (at / "My files/Troll OS report.txt").write_text("mine")
        with contextlib.redirect_stdout(io.StringIO()), self.typing("1", "YES"), self.assertRaises(FileExistsError):
            rescue.collect(system)
        self.assertEqual((at / "My files/Troll OS report.txt").read_text(), "mine")

    # ---- locked storage --------------------------------------------------------------------------------------------
    def crypt(self, *codes, device="/x", ids=("id-1",)):
        """A stand-in for cryptsetup with a real folder as /dev/mapper. Returns [what was asked of it]."""
        said, codes, ids = [], list(codes), list(ids)
        self.patch(rescue, MAPPER=self.dir / "mapper"); (self.dir / "mapper").mkdir(exist_ok=True)
        self.patch(rescue.time, sleep=lambda s: None)
        def cryptsetup(argv, input, capture_output):
            said.append((argv[1], input)); code = codes.pop(0)
            if code == 0 and "--test-passphrase" not in argv:
                (self.dir / "mapper" / argv[-1]).touch()
            return types.SimpleNamespace(returncode=code)
        def run(*argv, **k):
            if argv[0] == "lsblk":
                return 0, ids.pop(0) if len(ids) > 1 else ids[0]
            if argv[:2] == ("cryptsetup", "close"):
                said.append(("close", argv[2])); (self.dir / "mapper" / argv[2]).unlink()
            return 0, f"  type: LUKS2\n  device:  {device}\n" if argv[1] == "status" else ""
        self.patch(safe, run=run); self.patch(rescue.subprocess, run=cryptsetup)
        return said

    SYSTEM = {"id": "id-1", "parts": {"HEXGENIE_STATE": "/x"}}

    def test_storage_is_open_for_one_job_only(self):
        said = self.crypt(0, 0, 0)
        left, names = lambda: [p.name for p in (self.dir / "mapper").iterdir()], []
        with rescue.storage(self.SYSTEM, lambda q: "right") as dev:
            names.append(Path(dev).name); self.assertEqual(left(), names)
        self.assertEqual(left(), [])
        for end in (rescue.Trouble("x"), KeyboardInterrupt(), OSError()):
            said = self.crypt(0)
            with self.assertRaises(type(end)), rescue.storage(self.SYSTEM, lambda q: "right") as dev:
                names.append(Path(dev).name)
                raise end
            self.assertEqual((left(), said[-1][0]), ([], "close"), end)
        self.assertEqual(len(set(names)), 4, "never the name of an earlier job")

    def test_a_drive_that_was_changed_is_not_opened_or_not_kept(self):
        said = self.crypt(0, ids=("other",))
        with self.assertRaisesRegex(rescue.Trouble, "changed"), rescue.storage(self.SYSTEM, lambda q: self.fail("asked")):
            self.fail("opened")
        self.assertEqual(said, [])
        for kw in (dict(device="/dev/another"), dict(device=""), dict(ids=("id-1", "other"))):
            self.crypt(0, **kw)
            with self.assertRaises(rescue.Trouble, msg=kw), rescue.storage(self.SYSTEM, lambda q: "right"):
                self.fail("used")
            self.assertEqual(list((self.dir / "mapper").iterdir()), [])

    def test_what_a_dead_screen_left_open_is_locked(self):
        self.crypt(); (self.dir / "mapper/troll-rescue-00ff").touch(); (self.dir / "mapper/someone-else").touch()
        self.patch(sys, argv=["x", "close"])
        rescue.main()
        self.assertEqual([p.name for p in (self.dir / "mapper").iterdir()], ["someone-else"])
        unit = (HERE / "overlay/etc/systemd/system/troll-rescue.service").read_text()
        self.assertIn("\nExecStopPost=/usr/libexec/hexgenie/troll-rescue.py close\n", unit)

    def test_storage_that_will_not_lock_ends_all_other_work(self):
        """A job left it open and it stays busy. Then the screen is started again, and it is still open."""
        class Off(BaseException):
            """systemctl poweroff took this program's place"""
        self.crypt(0); busy, run = [True], safe.run
        self.patch(safe, run=lambda *a, **k: (5, "busy") if a[:2] == ("cryptsetup", "close") and busy[0] else run(*a, **k), tell=lambda *_: None, LOCKS=self.dir / "locks")
        ran, shown = [], io.StringIO()
        def used(system):
            with rescue.storage(self.SYSTEM, lambda q: "right"):
                ran.append("job")
        def execvp(*a):
            raise Off
        self.patch(rescue, look=lambda: [{"name": "sda", "model": "Disk", "size": 1, **self.SYSTEM}], copy_off=used, check_storage=lambda s: ran.append("another"), AT=str(self.dir / "at"))
        self.patch(rescue.backup, private_mounts=lambda: None)
        self.patch(rescue.os, system=lambda *_: None, execvp=execvp)
        self.patch(sys, argv=["x"])
        for words, want in ((["3", "", "", "4", "off"], ["job"]), (["4", "", "OFF"], ["job"])):      # the second time: after a restart of the service
            with contextlib.redirect_stdout(shown), self.typing(*words), self.assertRaises(Off):
                rescue.main()
            self.assertEqual(ran, want, "a job ran while the storage was open")
            self.assertEqual(shown.getvalue().count("STILL OPEN"), 4 if len(words) == 5 else 7)
        def freed(q=""):
            busy[0] = False; words = iter(["4", ""])
            self.patch(rescue, check_storage=lambda s: ran.append("another") or (_ for _ in ()).throw(Off()))
            self.patch(__import__("builtins"), input=lambda q="": next(words))
            return ""
        with contextlib.redirect_stdout(io.StringIO()), mock.patch("builtins.input", freed), self.assertRaises(Off):
            rescue.main()
        self.assertEqual(ran, ["job", "another"])

    def test_the_drive_must_have_taken_the_copy(self):
        rescue.on_the_drive(self.dir)
        with mock.patch.object(rescue.ctypes, "CDLL", lambda *a, **k: types.SimpleNamespace(syncfs=lambda fd: -1)), self.assertRaisesRegex(rescue.Trouble, "Do not rely"):
            rescue.on_the_drive(self.dir)

    def test_the_report_quotes_the_system_and_nobody_else(self):
        rows = [{"_TRANSPORT": "kernel", "MESSAGE": "usb 1-1: device error"}, {"_PID": "1", "_COMM": "systemd", "MESSAGE": "x.service: Failed"},
                {"_PID": "99", "_COMM": "llama-server", "MESSAGE": "CANARY my private sentence"}, {"_PID": "7", "SYSLOG_IDENTIFIER": "app", "MESSAGE": [67, 65]}]
        text = rescue.log_facts("junk\n" + "\n".join(json.dumps({"__REALTIME_TIMESTAMP": "1800000000000000", "PRIORITY": "4", **r}) for r in rows))
        self.assertIn("usb 1-1: device error", text); self.assertIn("x.service: Failed", text); self.assertIn("llama-server priority 4\n", text)
        self.assertNotIn("CANARY", text); self.assertNotIn("67", text); self.assertEqual(len(text.splitlines()), 4)
        source = (HERE / "overlay/usr/libexec/hexgenie/troll-rescue.py").read_text()
        self.assertNotIn("short-iso", source)

    # ---- the command line -----------------------------------------------------------------------------------------
    def shell(self, luks, *typed, codes=()):
        """Whether a shell was started after these answers."""
        self.crypt(*codes); shells, crypt, run = [], rescue.subprocess.run, safe.run
        self.patch(rescue.subprocess, run=lambda argv, **k: shells.append(k["env"]["TMOUT"]) if argv[0] == "bash" else crypt(argv, **k))
        self.patch(safe, run=lambda *a, **k: (0 if luks else 1, "") if a[1] == "isLuks" else run(*a, **k))
        self.patch(rescue, files=lambda dev, write=False: contextlib.nullcontext(self.dir / "state"))
        words = iter(typed)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.suppress(rescue.Trouble):
            rescue.command_line(self.SYSTEM, lambda q: next(words))
        self.assertEqual(list((self.dir / "mapper").iterdir()), [], "a shell never comes with open storage")
        return shells

    def test_a_root_shell_needs_what_opens_the_files(self):
        sams, eves = (subprocess.run(["openssl", "passwd", "-6", w], capture_output=True, text=True, check=True).stdout.strip() for w in ("sams word", "eves word"))
        self.assertEqual(self.shell(True, "right", codes=(0,)), ["600"])
        self.assertEqual(self.shell(True, "wrong", "right", codes=(2, 0)), ["600"])
        self.assertEqual(self.shell(True, "wrong", "", codes=(2,)), [])
        self.assertEqual(self.shell(False, "x"), [], "no owner known, so nothing to check against")
        etc, home = self.dir / "state/system/etc/upper", self.dir / "state/system/var/upper/lib/troll-os"
        etc.mkdir(parents=True); home.mkdir(parents=True)
        (etc / "passwd").write_text("root:x:0:0::/root:/bin/sh\nsam:x:1000:1000::/home/sam:/bin/bash\neve:x:1001:1001::/home/eve:/bin/bash\n")
        (etc / "shadow").write_text(f"root:*:1::::::\nsam:{sams}:1::::::\neve:{eves}:1::::::\n")
        self.assertEqual(self.shell(False, "sams word"), [], "still no owner")
        (home / "owner.json").write_text('{"name": "sam", "uid": 1000}')
        self.assertEqual(self.shell(False, "sams word"), ["600"])
        self.assertEqual(self.shell(False, "eves word", "", "sams word"), ["600"])
        self.assertEqual(self.shell(False, "eves word", "*", "nope", "sams word"), [], "three tries")
        today = int(time.time() // 86400)
        for shell_, rest, works in (("/bin/bash", f"1::::::", True), ("/bin/bash", f"{today}:0:90:7:30:{today + 1}:", True), ("/bin/bash", f"1:::::{today}:", False),
                                    ("/bin/bash", "1:::::1:", False), ("/bin/bash", f"{today - 200}:0:90:7:30::", False), ("/bin/bash", f"{today - 100}:0:90:7:30::", True),
                                    ("/usr/sbin/nologin", "1::::::", False), ("/bin/false", "1::::::", False)):
            (etc / "passwd").write_text(f"sam:x:1000:1000::/home/sam:{shell_}\n"); (etc / "shadow").write_text(f"sam:{sams}:{rest}\n")
            self.assertEqual(self.shell(False, "sams word"), ["600"] if works else [], (shell_, rest))
        (etc / "passwd").write_text("sam:x:1000:1000::/home/sam:/bin/bash\n")
        (etc / "shadow").write_text("sam:!:1::::::\n")
        self.assertEqual(self.shell(False, "!", "", "x"), [], "an account without a password opens nothing")

    def test_locked_storage_wrong_then_right_then_gone(self):
        said, words = self.crypt(2, 0), iter(["wrong", "right"])
        with contextlib.redirect_stdout(io.StringIO()), rescue.storage(self.SYSTEM, lambda q: next(words)) as dev:
            self.assertTrue(dev.startswith(str(self.dir / "mapper/troll-rescue-")))
        self.assertEqual(said[:2], [("open", b"wrong"), ("open", b"right")])
        with self.assertRaises(rescue.Trouble), rescue.storage(self.SYSTEM, lambda q: ""):
            self.fail("opened")
        self.crypt(1)
        with self.assertRaisesRegex(rescue.Trouble, "damaged"), rescue.storage(self.SYSTEM, lambda q: "right"):       # not called a wrong passphrase
            self.fail("opened")


    def test_every_question_is_on_the_screen_and_not_in_the_log(self):
        import pty
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import troll_safe as s; r = s.part('troll-rescue'); r.choose(['one'], 'Which?')\n"
                "s.tell('for the log', sys.stderr)\n"
                "import re, inspect; assert not re.search(r'safe\\.tell\\((?!.*sys\\.stderr\\))', inspect.getsource(r)); assert len(re.findall(r'\\binput\\(\\)', inspect.getsource(r))) == 2 and not re.search(r'\\binput\\([^)]', inspect.getsource(r))")
        screen, theirs = pty.openpty()
        try:
            p = subprocess.Popen([sys.executable, "-B", "-c", code, os.path.dirname(safe.__file__)], stdin=theirs, stdout=theirs, stderr=subprocess.PIPE)
            os.write(screen, b"0\n")
            log = p.communicate(timeout=30)[1].decode()
            self.assertEqual((p.returncode, log), (0, "for the log\n"))
            self.assertIn("Type a number, then press Enter", os.read(screen, 4096).decode())
        finally:
            os.close(screen); os.close(theirs)

    def test_the_command_line_shows_its_prompt_and_errors_and_ends_by_itself(self):
        import pty
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import troll_safe as s; r = s.part('troll-rescue'); run = r.subprocess.run\n"
                "r.state_of = lambda system: 'x'; r.with_passphrase = lambda *a: None; r.safe.run = lambda *a, **k: (0, '')\n"
                "def short(argv, env, **k): assert env['TMOUT'] == '600'; return run(argv, env={**env, 'TMOUT': '2'}, **k)\n"
                "r.subprocess.run = short; r.command_line(None)")
        screen, theirs = pty.openpty()
        p = None
        try:
            with tempfile.TemporaryDirectory() as home:
                p = subprocess.Popen([sys.executable, "-B", "-c", code, os.path.dirname(safe.__file__)], stdin=theirs, stdout=theirs, stderr=subprocess.PIPE,
                                     start_new_session=True, env={**os.environ, "HOME": home, "TERM": "dumb"})
                os.write(screen, b"no-such-tool\n")
                log = p.communicate(timeout=30)[1].decode()
            shown = os.read(screen, 65536).decode()
            self.assertEqual((p.returncode, log), (0, ""))
            self.assertRegex(shown, r"[#$] ")
            self.assertIn("command not found", shown)
            self.assertIn("timed out waiting for input", shown)
        finally:
            if p and p.poll() is None:
                os.killpg(p.pid, 9); p.wait()
            os.close(screen); os.close(theirs)


if __name__ == "__main__":
    unittest.main()

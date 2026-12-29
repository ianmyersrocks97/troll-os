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
        for p in (mock.patch.object(safe, "tell", lambda line: None), mock.patch.object(os, "fsync")):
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

    def test_failed_start_leaves_no_sign_that_it_is_on(self):
        self.answers["systemd-run"] = (1, "")
        with self.assertRaises(help_.No):
            help_.on(self.uid, 1)
        self.assertFalse(help_.STATE.exists() or help_.ISSUE.exists())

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

    @unittest.skipUnless((shutil.which("grub-editenv") or TOOLS) and shutil.which("mkfs.ext4") and shutil.which("e2fsck"), "needs grub-editenv (or HX_INSTALL_TOOLS) and e2fsprogs")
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
            self.patch(rescue, files=files, storage=lambda system, ask=None: "/dev/x", other_drive=lambda *a: self.fail("asked for a drive first"))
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

    def test_locked_storage_wrong_then_right_then_gone(self):
        codes, tried = [2, 0], []
        def cryptsetup(argv, input, capture_output):
            tried.append(input)
            return types.SimpleNamespace(returncode=codes.pop(0))
        self.patch(safe, run=lambda *a, **k: (0, ""))
        self.patch(rescue.subprocess, run=cryptsetup)
        words = iter(["wrong", "right"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(rescue.storage({"parts": {"HEXGENIE_STATE": "/x"}}, lambda q: next(words)).startswith("/dev/mapper/"))
        self.assertEqual(tried, [b"wrong", b"right"])
        with self.assertRaises(rescue.Trouble):
            rescue.storage({"parts": {"HEXGENIE_STATE": "/x"}}, lambda q: "")
        codes.append(1)
        with self.assertRaises(rescue.Trouble):                                                # damage is not called a wrong passphrase
            rescue.storage({"parts": {"HEXGENIE_STATE": "/x"}}, lambda q: "right")


if __name__ == "__main__":
    unittest.main()

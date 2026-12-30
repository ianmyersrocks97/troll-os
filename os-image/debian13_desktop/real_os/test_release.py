"""Signed updates and signed drivers, with throwaway keys made here and gone afterwards (lane S). Needs Linux and openssl; the
update files also need rauc: HX_RAUC="$(bash release/test_tools.sh) rauc" python3 -B -m unittest test_release"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
LIB = HERE / "overlay/usr/libexec/hexgenie"
if sys.platform == "win32":
    raise unittest.SkipTest("needs Linux")
sys.path.insert(0, str(LIB))
import troll_safe as safe  # noqa: E402

sign, update, spare = (safe.part(n) for n in ("troll-sign", "troll-update", "troll-spare"))
spec = importlib.util.spec_from_file_location("make_release", HERE / "release/make_release.py")
release = importlib.util.module_from_spec(spec); spec.loader.exec_module(release)
RAUC = os.environ.get("HX_RAUC", "").split() or ([shutil.which("rauc")] if shutil.which("rauc") else [])
os.environ["PATH"] = "/usr/sbin:/sbin:" + os.environ["PATH"]
PASS = "a test passphrase"


def image(raw, version, first="TROLL_TEST_ONLY", name="HEXGENIE_ROOT_A", also=()):
    """A very small disk image with the same layout as the real one."""
    with tempfile.TemporaryDirectory() as t:
        root = Path(t, "root")
        (root / "usr/lib").mkdir(parents=True); (root / "boot").mkdir()
        (root / "usr/lib/os-release").write_text(f"ID=debian\nIMAGE_VERSION={version}\n")
        for p in also:
            (root / p[1:]).parent.mkdir(parents=True, exist_ok=True); (root / p[1:]).write_text("x")
        (root / "filler").write_bytes(os.urandom(1 << 20))
        for n in ("vmlinuz-6.12.200+deb13-amd64", "initrd.img-6.12.200+deb13-amd64"):
            (root / "boot" / n).write_text(n)
        subprocess.run(["mkfs.ext4", "-q", "-F", "-d", root, t + "/fs", "8M"], check=True)
        with open(raw, "wb") as f:
            f.truncate(32 << 20)
        subprocess.run(["sgdisk", "-n1:2048:+1M", "-c1:" + first, "-n2:0:+1M", "-n3:0:+8M", "-c3:" + name, raw], check=True, stdout=subprocess.DEVNULL)
        start = release.partition(raw, 3)[1]
        with open(raw, "r+b") as f:
            f.seek(start * 512); f.write(Path(t, "fs").read_bytes())


class Keys(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="hx-lane-s-"); self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def test_a_real_key_is_never_made_by_a_test_or_where_it_could_leak(self):
        with mock.patch.object(release, "online", lambda: True), self.assertRaisesRegex(SystemExit, "connected to a network"):
            release.keys(self.dir / "k")
        with mock.patch.object(release, "online", lambda: False), mock.patch.object(sys, "stdin", io.StringIO()), self.assertRaisesRegex(SystemExit, "typed by a person"):
            release.keys(self.dir / "k")
        (self.dir / "repo/.git").mkdir(parents=True); (self.dir / "there").mkdir()
        with self.assertRaisesRegex(SystemExit, "Git"):
            release.keys(self.dir / "repo/deep/k", True)
        with self.assertRaisesRegex(SystemExit, "never written over"):
            release.keys(self.dir / "there", True)
        self.assertFalse((self.dir / "k").exists() or (self.dir / "repo/deep").exists())

    def test_no_key_in_the_image_sources(self):
        """The product's rauc settings trust nothing, so updates are off, and the page says why."""
        conf = HERE / "overlay/etc/rauc/system.conf"
        self.assertFalse(update.switched_on(conf))
        with self.assertRaisesRegex(update.No, "switched off"):
            update.check("/anything", self.dir, conf)
        self.assertEqual(update.config(conf)["system"]["compatible"], release.COMPATIBLE)
        self.assertEqual(update.config(conf)["system"]["activate-installed"], "false")


@unittest.skipUnless(RAUC, "needs rauc (HX_RAUC)")
class Bundles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = tempfile.TemporaryDirectory(prefix="hx-lane-s-"); cls.addClassCleanup(t.cleanup)
        cls.dir = Path(t.name)
        release.RAUC = RAUC
        for name in ("good", "other"):
            with contextlib.redirect_stdout(io.StringIO()):
                release.keys(cls.dir / name, True)
        for v in ("202612280100", "202701010000"):
            image(cls.dir / f"{v}.raw", v)
        cls.new = cls.dir / "new.raucb"
        release.bundle(cls.dir / "202701010000.raw", cls.dir / "good", cls.new, True)
        release.bundle(cls.dir / "202612280100.raw", cls.dir / "good", cls.dir / "old.raucb", True)
        release.bundle(cls.dir / "202701010000.raw", cls.dir / "other", cls.dir / "forged.raucb", True)
        shutil.copy(cls.dir / "good/root.cert.pem", cls.dir / "keyring.pem")
        text = (HERE / "overlay/etc/rauc/system.conf").read_text().replace("/var/lib/hexgenie/rauc.status", str(cls.dir / "status"))
        (cls.dir / "system.conf").write_text(text + "\n[keyring]\npath=keyring.pem\ncheck-purpose=codesign\n")

    def check(self, name, mine="202612280100", **kw):
        return update.check(self.dir / name, self.dir / "home", self.dir / "system.conf", mine, RAUC, **kw)

    def test_a_newer_signed_version_is_taken(self):
        self.assertTrue(update.switched_on(self.dir / "system.conf"))
        self.assertEqual(self.check("new.raucb"), "202701010000")
        self.assertEqual((self.dir / "home/new.raucb").read_bytes(), self.new.read_bytes())
        self.assertEqual((self.dir / "home").stat().st_mode & 0o777, 0o700)

    def test_everything_else_is_refused(self):
        raw = bytearray(self.new.read_bytes())
        for name, at in (("bent-front.raucb", 5000), ("bent-end.raucb", len(raw) - 300)):
            bad = bytearray(raw); bad[at] ^= 1
            (self.dir / name).write_bytes(bad)
        (self.dir / "short.raucb").write_bytes(raw[:len(raw) // 2]); (self.dir / "text.raucb").write_text("hello"); (self.dir / "empty.raucb").touch()
        (self.dir / "link.raucb").symlink_to("new.raucb"); os.mkfifo(self.dir / "pipe.raucb")
        for name, mine, why in (("forged.raucb", "202612280100", "not a genuine"), ("bent-end.raucb", "202612280100", "not a genuine"),
                                ("short.raucb", "202612280100", "not a genuine"), ("text.raucb", "202612280100", "not a genuine"), ("empty.raucb", "202612280100", "not an update"),
                                ("link.raucb", "202612280100", "could not be read"), ("pipe.raucb", "202612280100", "not an update"), ("gone.raucb", "202612280100", "could not be read"),
                                ("new.raucb", "202701010000", "already running"), ("old.raucb", "202701010000", "older version")):
            with self.assertRaisesRegex(update.No, why, msg=name):
                self.check(name, mine)
            self.assertFalse((self.dir / "home/new.part").exists())
        self.check("new.raucb")                                     # the same call with the good file still works

    def test_no_file_is_looked_at_while_one_is_installed(self):
        """An install is under way. A second file is refused and the one being installed stays as it was; and what is under way
        is not called interrupted."""
        with tempfile.TemporaryDirectory() as t, mock.patch.object(update.safe, "LOCKS", Path(t, "locks")), mock.patch.object(update, "FILE", Path(t, "home/new.raucb")), \
             mock.patch.object(update, "HOME", Path(t, "home")), mock.patch.object(update, "STATUS", Path(t, "s.json")), mock.patch.object(update, "say") as say:
            Path(t, "home").mkdir(); update.FILE.write_bytes(b"being installed")
            begun, end = threading.Event(), threading.Event()
            p = threading.Thread(target=lambda: update.alone(lambda: (begun.set(), end.wait(30))))
            p.start(); begun.wait(10)
            try:
                with self.assertRaisesRegex(update.No, "right now"):
                    update.alone(update.check, self.new, Path(t, "home"), self.dir / "system.conf", "202612280100", RAUC, wait=0)
                self.assertEqual(update.FILE.read_bytes(), b"being installed")
                with self.assertRaises(update.No):
                    update.alone(update.result, wait=0)
                say.assert_not_called()
            finally:
                end.set(); p.join()

    def test_only_the_version_with_a_yes_is_installed(self):
        with tempfile.TemporaryDirectory() as t:
            ran, home = [], Path(t)
            def run(*a, **k):
                ran.append(a[:2])
                return 0, json.dumps({"compatible": "x", "version": "202701010000"})
            fake = mock.Mock(**{"other_slot.return_value": "/dev/null"})
            with mock.patch.multiple(update, FILE=home / "f", APPROVED=home / "a.json", STATUS=home / "s.json", switched_on=lambda: True, version_of=lambda *_: "202612280100",
                                     config=lambda: {"system": {"compatible": "x"}}), \
                 mock.patch.multiple(update.safe, run=run, part=lambda n: fake, slot=lambda: "A", set_grub_env=mock.DEFAULT, tell=mock.DEFAULT) as m, mock.patch.object(update.subprocess, "run") as rauc:
                note, there = home / "installing", []; update.safe.INSTALLING = note
                rauc.side_effect = lambda *a, **k: there.append(note.exists()) or rauc.return_value
                rauc.return_value.returncode = 1
                for yes in (None, "202612300000"):
                    if yes:
                        update.safe.save(update.APPROVED, {"version": yes})
                    with self.assertRaisesRegex(update.No, "not the version you said yes to"):
                        update.install()
                    m["set_grub_env"].assert_not_called(); rauc.assert_not_called()
                update.safe.save(update.APPROVED, {"version": "202701010000"})      # and with the right yes it goes on
                with self.assertRaisesRegex(update.No, "could not be installed"):
                    update.install()
                rauc.assert_called_once(); self.assertEqual((there, note.exists()), ([True], True), "RAUC may still write, and STOP looks for this")
                rauc.return_value.returncode = 0
                with mock.patch.object(update.tempfile, "TemporaryDirectory", side_effect=update.No), self.assertRaises(update.No):      # what comes next needs root
                    update.install()
                self.assertFalse(note.exists())

    def test_an_install_that_breaks_says_so(self):
        for bad in (OSError("x"), ValueError("x"), subprocess.TimeoutExpired("rauc", 1)):
            with tempfile.TemporaryDirectory() as t, mock.patch.object(update.safe, "LOCKS", Path(t)), mock.patch.object(update, "install", side_effect=bad), \
                 mock.patch.object(update, "say") as say, mock.patch.multiple(update.safe, note=mock.DEFAULT, notice=mock.DEFAULT), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(update.main(["install"]), 1)
                self.assertEqual(say.call_args[0], ("failed",))

    def test_two_changes_to_the_start_menu_at_once_both_stay(self):
        with tempfile.TemporaryDirectory() as t:
            env, both = Path(t, "env"), threading.Barrier(2)
            env.write_text("A=0\nB=0\n")
            def edit(argv, **k):
                try:
                    both.wait(1)                                    # without a lock both have read the old one by now
                except threading.BrokenBarrierError:
                    pass
                p, (name, _, value) = Path(argv[1]), argv[3].partition("=")
                p.write_text("".join(f"{name}={value}\n" if r.startswith(name) else r + "\n" for r in p.read_text().splitlines()))
            with mock.patch.object(spare.subprocess, "run", edit):
                todo = [threading.Thread(target=spare.set_env, args=(f"{n}=1",), kwargs={"env": env}) for n in "AB"]
                [x.start() for x in todo]; [x.join() for x in todo]
            self.assertEqual(env.read_text(), "A=1\nB=1\n")

    def test_a_missing_rauc_is_a_refusal(self):
        with self.assertRaises(update.No):
            update.check(self.new, self.dir / "home2", self.dir / "system.conf", "202612280100", ("/no/such/rauc",))

    def test_real_and_test_never_mix(self):
        image(self.dir / "product.raw", "202701010000", first="HEXGENIE_BIOS")
        with self.assertRaisesRegex(SystemExit, "only for a test image"):
            release.bundle(self.dir / "product.raw", self.dir / "good", self.dir / "x.raucb", True)
        with self.assertRaisesRegex(SystemExit, "throwaway keys"):
            release.bundle(self.dir / "product.raw", self.dir / "good", self.dir / "x.raucb")
        self.assertFalse((self.dir / "x.raucb").exists())


class Private(unittest.TestCase):
    """What build.py --owner makes is for one person. Real keys are never made in a test, so the gate itself is asked."""

    def test_a_private_image_is_never_a_release(self):
        with tempfile.TemporaryDirectory(prefix="hx-lane-s-") as t:
            t = Path(t); raw = t / "troll-os.raw"
            def judged(*also, throwaway=False, **kw):
                image(raw, "202701010000", also=also, **kw)
                first, count = release.partition(raw, 3)[1:]
                with open(raw, "rb") as f:
                    f.seek(first * 512); (t / "root").write_bytes(f.read(count * 512))
                return release.not_private(t / "root", throwaway)
            judged(); judged("/usr/share/troll-os/other")                                  # the product passes
            for path in (release.MARK, *release.PRIVATE):
                with self.assertRaisesRegex(SystemExit, "private image", msg=path):
                    judged(path)
            judged(release.PRIVATE[1], throwaway=True)                                     # the proof image may have speech in it
            with self.assertRaisesRegex(SystemExit, "private image"):
                judged(release.MARK, throwaway=True)
            (t / "root").write_bytes(bytes(1 << 20))
            with self.assertRaisesRegex(SystemExit, "could not be searched"):              # not readable is not "nothing found"
                release.not_private(t / "root", False)

    @unittest.skipUnless(RAUC, "needs rauc (HX_RAUC)")
    def test_the_tool_asks_the_gate(self):
        with tempfile.TemporaryDirectory(prefix="hx-lane-s-") as t, contextlib.redirect_stdout(io.StringIO()):
            t = Path(t); release.RAUC = RAUC
            release.keys(t / "k", True); image(t / "x.raw", "202701010000", also=(release.MARK,))
            with self.assertRaisesRegex(SystemExit, "private image"):
                release.bundle(t / "x.raw", t / "k", t / "out.raucb", True)
            self.assertFalse((t / "out.raucb").exists())

    def test_the_builder_marks_it_and_calls_it_something_else(self):
        text = (HERE / "builder.sh").read_text("utf-8")
        self.assertIn("PRIVATE_MARK=" + release.MARK + "\n", text)
        self.assertRegex(text, r"(?s)if \[ -f /payload/owner \]; then\n.*?> /t\$PRIVATE_MARK\nelse\n  test ! -e /t\$PRIVATE_MARK\nfi")
        self.assertIn('raw = PRIVATE if owner else RAW\n', (HERE / "build.py").read_text("utf-8"))


class Update(unittest.TestCase):
    def test_judging(self):
        ok = {"compatible": "c", "version": "202701010000"}
        self.assertEqual(update.judge(ok, "0", "c"), "202701010000")
        for change in ({"compatible": "other"}, {"version": "9"}, {"version": None}, {"version": "202512310000"}):
            with self.assertRaises(update.No):
                update.judge({**ok, **change}, "202601010000", "c")

    def test_what_happened(self):
        trying = {"state": "trying", "slot": "B"}
        self.assertEqual(update.outcome(trying, "B", True, {"B_TRY": "0"}), ("done", []))
        self.assertEqual(update.outcome(trying, "B", False, {"B_TRY": "1"}), (None, []))
        self.assertEqual(update.outcome(trying, "A", True, {"B_TRY": "0"}), (None, []))
        self.assertEqual(update.outcome(trying, "A", True, {"B_TRY": "1"}), ("undone", ["B_OK=0", "ORDER=A B"]))
        self.assertEqual(update.outcome({"state": "installing", "slot": "B"}, "A", True, {}), ("interrupted", []))
        self.assertEqual(update.outcome({"state": "done", "slot": "B"}, "B", True, {}), (None, []))
        self.assertEqual(update.outcome({}, "A", True, {}), (None, []))

    def test_the_new_copy_is_looked_at(self):
        with tempfile.TemporaryDirectory(prefix="hx-lane-s-") as t:
            boot = Path(t, "boot"); boot.mkdir()
            with self.assertRaises(update.No):
                update.kernels(t)
            (boot / "vmlinuz-6.12.200+deb13-amd64").touch()
            with self.assertRaises(update.No):
                update.kernels(t)
            (boot / "initrd.img-6.12.200+deb13-amd64").touch()
            self.assertEqual(update.kernels(t), "6.12.200+deb13-amd64")
            self.assertEqual(update.version_of(t), "0")

    def test_the_second_copy_keeps_the_kernel_of_the_first(self):
        self.assertEqual(spare.kernel_too("A", "B", {"HX_KVER_A": "6.1", "HX_KVER_B": "9"}), "HX_KVER_B=6.1")
        self.assertIsNone(spare.kernel_too("A", "B", {}))


class Signing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = tempfile.TemporaryDirectory(prefix="hx-lane-s-"); cls.addClassCleanup(t.cleanup)
        cls.dir = Path(t.name)
        cls.home = cls.dir / "signing"
        cls.name = sign.make_key(cls.home, PASS)

    def system(self, name, *files, kernel="6.12.121+deb13-amd64"):
        folder = self.dir / name / "usr/lib/modules" / kernel / "updates/nvidia"
        folder.mkdir(parents=True)
        for n, data in files:
            (folder / n).write_bytes(data)
        return self.dir / name

    def test_the_key_is_locked_and_only_for_drivers(self):
        self.assertIn("ENCRYPTED", (self.home / "key.pem").read_text().splitlines()[0])
        self.assertEqual((self.home / "key.pem").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.home.stat().st_mode & 0o777, 0o700)
        self.assertNotEqual(sign.openssl("pkey", "-in", self.home / "key.pem", "-passin", "stdin", "-noout", secret="wrong one")[0], 0)
        self.assertEqual(sign.openssl("pkey", "-in", self.home / "key.pem", "-passin", "stdin", "-noout", secret=PASS)[0], 0)
        text = subprocess.run(["openssl", "x509", "-in", self.home / "cert.pem", "-noout", "-text"], capture_output=True, text=True).stdout
        self.assertIn(self.name, text); self.assertIn("Code Signing", text); self.assertIn(sign.ONLY_DRIVERS, text); self.assertIn("CA:FALSE", text)

    def test_signed_drivers_are_what_the_kernel_reads(self):
        real = os.environ.get("HX_NVIDIA_MODULE")
        data = Path(real).read_bytes() if real else b"\x7fELF" + os.urandom(100_000)
        root = self.system("one", ("nvidia.ko", data), ("nvidia-uvm.ko", b"\x7fELF" + os.urandom(5000)))
        (_, folder), = sign.drivers(root)
        with mock.patch.object(sign.shutil, "disk_usage", lambda p: mock.Mock(free=1 << 40)):
            self.assertTrue(sign.sign_all(folder, self.home, PASS))
            self.assertFalse(sign.sign_all(folder, self.home, PASS), "the same drivers in the other copy need no second signature")
        out = (self.home / "modules" / sign.name_of(folder) / "nvidia.ko").read_bytes()
        self.assertTrue(out.endswith(sign.MAGIC)); body = out[:-len(sign.MAGIC)]
        algo, digest, kind, _, _, size = struct.unpack(">BBBBB3xI", body[-12:])
        self.assertEqual((algo, digest, kind, body[:-12 - size]), (0, 0, 2, data))
        (self.dir / "sig").write_bytes(body[-12 - size:-12])
        for content, want in ((data, 0), (data + b"x", 4)):
            (self.dir / "content").write_bytes(content)
            r = subprocess.run(["openssl", "cms", "-verify", "-binary", "-inform", "DER", "-in", self.dir / "sig", "-content", self.dir / "content", "-certfile", self.home / "cert.pem",
                                "-noverify", "-out", "/dev/null"], capture_output=True)
            self.assertEqual(r.returncode, want, r.stderr)
        if real:
            info = subprocess.run(["modinfo", self.home / "modules" / sign.name_of(folder) / "nvidia.ko"], capture_output=True, text=True).stdout
            self.assertRegex(info, r"(?m)^signer: +" + self.name); self.assertRegex(info, r"(?m)^sig_hashalgo: +sha256")
        # Other drivers in a new version are not covered by the old signatures.
        other = self.system("two", ("nvidia.ko", data + b"new"), ("nvidia-uvm.ko", b"x"))
        graphics = mock.Mock(secure_boot=lambda: True, nvidia_card=lambda: True)
        with mock.patch.object(safe, "part", lambda name: graphics):
            self.assertTrue(sign.covered(root, self.home)); self.assertFalse(sign.covered(other, self.home))

    def test_a_wrong_passphrase_leaves_nothing_behind(self):
        root = self.system("three", ("nvidia.ko", os.urandom(1000)))
        (_, folder), = sign.drivers(root)
        with mock.patch.object(sign.shutil, "disk_usage", lambda p: mock.Mock(free=1 << 40)), self.assertRaises(ValueError):
            sign.sign_all(folder, self.home, "not the passphrase")
        self.assertFalse((self.home / "modules" / sign.name_of(folder)).exists())
        self.assertEqual([p.name for p in (self.home / "modules").iterdir() if len(p.name) != 64], [])

    def test_nothing_happens_without_need_or_a_yes(self):
        def go(secure, card, *answers):
            out, home = io.StringIO(), self.dir / "untouched"
            with contextlib.redirect_stdout(out), mock.patch.object(safe, "part", lambda n: mock.Mock(secure_boot=lambda: secure, nvidia_card=lambda: card)), \
                    mock.patch.object(sign.os, "geteuid", lambda: 0), mock.patch.object(sys, "stdin", mock.Mock(isatty=lambda: True)), \
                    mock.patch.object(out, "isatty", lambda: True, create=True), mock.patch("builtins.input", mock.Mock(side_effect=answers)), \
                    mock.patch.object(sign.subprocess, "run", side_effect=AssertionError("something was started")):
                sign.guide(home)
            self.assertFalse(home.exists())
            return out.getvalue()
        self.assertIn("Nothing is needed", go(False, True)); self.assertIn("Nothing is needed", go(None, True))
        self.assertIn("no NVIDIA card", go(True, False))
        for answer in ("", "no", "y", "yess"):
            self.assertIn("Stopped", go(True, True, answer))

    def test_loading_puts_only_the_matching_set_in_place(self):
        me = os.uname().release
        root = self.system("four", ("nvidia.ko", b"four"), kernel=me)
        (_, folder), = sign.drivers(root)
        ran = []
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(safe, "part", lambda n: mock.Mock(secure_boot=lambda: True)), \
                mock.patch.object(safe, "run", lambda *a, **k: ran.append(a) or (0, "")):
            (self.home / "modules").mkdir(exist_ok=True)
            sign.load(self.home, root); self.assertEqual(ran, [])
            (self.home / "modules" / sign.name_of(folder)).mkdir()
            sign.load(self.home, root); self.assertEqual(len(ran), 1); self.assertEqual(ran[0][-1], folder)
            (folder / "nvidia.ko").write_bytes(b"changed")
            sign.load(self.home, root); self.assertEqual(len(ran), 1)


if __name__ == "__main__":
    unittest.main()

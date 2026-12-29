"""Backup and restore with the real restic, on folders of our own (lane S). Needs Linux and restic: in PATH, or in
$HX_LANE_TOOLS/usr/bin (dpkg-deb -x of the pinned package). Small drives are made in memory, in a private user namespace.
python3 -B -m unittest test_backup"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import signal
import sqlite3
import stat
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
if sys.platform == "win32":
    raise unittest.SkipTest("needs Linux")
sys.path.insert(0, str(LIB))
import troll_safe as safe  # noqa: E402

backup = safe.part("troll-backup")
RESTIC = shutil.which("restic") or os.path.join(os.environ.get("HX_LANE_TOOLS", "/none"), "usr/bin/restic")
MIB = 1 << 20
HOME = os.environ.get("HX_LANE_HOME") or tempfile.gettempdir()


def tree(root):
    """Everything about every file: kind, rights, time, bytes, link target."""
    out = {}
    for base, dirs, files in os.walk(root):
        for name in dirs + files:
            p = os.path.join(base, name)
            st = os.lstat(p)
            what = os.readlink(p) if stat.S_ISLNK(st.st_mode) else hashlib.sha256(Path(p).read_bytes()).hexdigest() if stat.S_ISREG(st.st_mode) else None
            out[os.path.relpath(p, root)] = (stat.S_IFMT(st.st_mode), stat.S_IMODE(st.st_mode), what, None if stat.S_ISDIR(st.st_mode) else st.st_mtime_ns)
    return out


def storage(root, fill=True):
    for p in backup.PARTS:
        (root / p).mkdir(parents=True)
    for d in ("etc", "var"):
        (root / "system" / d / "work").mkdir()
    if not fill:
        (root / "system/etc/upper/machine-id").write_text("new-pc\n")
        return root
    home = root / "home/sam"
    (home / "Pictures").mkdir(parents=True)
    (home / "Pictures/Grüße 1.jpg").write_bytes(os.urandom(3 * MIB))
    (home / "empty").touch(); (home / "Pictures/link").symlink_to("Grüße 1.jpg"); (home / "secret.txt").write_text("a private sentence"); (home / "secret.txt").chmod(0o600)
    os.utime(home / "secret.txt", ns=(10**18, 10**18 + 123456789))
    for skip in (".cache/x/big", ".local/share/Trash/files/old", "models/tiny.gguf"):
        (home / skip).parent.mkdir(parents=True, exist_ok=True); (home / skip).write_text("not needed")
    (root / "hexgenie/memory").mkdir(); (root / "hexgenie/STOP").write_text("x")
    (root / "system/etc/upper/machine-id").write_text("old-pc\n"); (root / "system/etc/upper/hostname").write_text("troll\n")
    (root / "system/var/upper/lib/troll-os/signing").mkdir(parents=True); (root / "system/var/upper/lib/troll-os/signing/key").write_text("private")
    return root


@unittest.skipUnless(os.access(RESTIC, os.X_OK), "needs restic")
class Real(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory(prefix="hx-lane-s-", dir=HOME)
        cls.root = Path(cls.t.name)
        cls.state = storage(cls.root / "state")
        cls.drive = cls.root / "drive"; cls.drive.mkdir()
        cls.b = cls.make(cls.root / "own", cls.state)
        cls.db = cls.state / "hexgenie/memory/live.db"
        cls.writer = sqlite3.connect(cls.db, isolation_level=None, check_same_thread=False)
        cls.writer.execute("PRAGMA journal_mode=WAL"); cls.writer.execute("CREATE TABLE t(n INTEGER)")
        cls.writer.execute("INSERT INTO t VALUES (1)")
        time.sleep(0.2)
        cls.paper = cls.b.create(str(cls.drive), {"uuid": "x", "folder": "", "drive": "Test"})
        cls.repo = cls.drive / backup.FOLDER
        cls.snap = cls.b.back_up(str(cls.repo))

    @classmethod
    def tearDownClass(cls):
        cls.writer.close(); cls.t.cleanup()

    @staticmethod
    def make(own, state, **kw):
        return backup.Backup(state, own / "backup", RESTIC, **{"busy": lambda: None, "spare": MIB, **kw})

    def opened(self, key=None, repo=None, work="work2"):
        return backup.Store(repo or self.repo, backup.typed_key(self.paper) if key is None else key, self.root / work, RESTIC)

    def copy_of_repo(self, name):
        to = self.root / name
        shutil.copytree(self.repo, to)
        subprocess.run(["chmod", "-R", "u+w", to], check=True)
        return to

    def test_restore_to_an_empty_pc_is_the_same_byte_for_byte(self):
        new = storage(self.root / "new", fill=False)
        got = backup.restore(self.opened(key=backup.typed_key(self.paper.lower().replace("-", " "))), new, spare=MIB, say=lambda *_: None)
        want, have = tree(self.state), tree(new)
        left_out = {k for k in want if k.startswith(("home/sam/.cache", "home/sam/.local/share/Trash", "hexgenie/STOP", "hexgenie/memory/live.db",
                                                     "system/var/upper/lib/troll-os/signing")) or k.endswith(".gguf")}
        have = {k: v for k, v in have.items() if not k.startswith("before-restore-")}
        self.assertEqual((new / "system/etc/upper/machine-id").read_text(), "new-pc\n")
        for row in (want, have):
            row.pop("system/etc/upper/machine-id")
        with contextlib.closing(sqlite3.connect(new / "hexgenie/memory/live.db")) as db:      # what was only in the -wal file is there
            self.assertEqual(db.execute("SELECT count(*) FROM t").fetchone()[0], 1)
        self.assertFalse((new / "hexgenie/memory/live.db-wal").exists())
        have = {k: v for k, v in have.items() if not k.startswith("hexgenie/memory/live.db")}
        self.assertGreater(len(have), 12)
        self.assertEqual({k: v for k, v in want.items() if k not in left_out}, have)
        self.assertTrue(os.path.isdir(got["aside"] + "/home"))
        with self.assertRaisesRegex(backup.Trouble, "already files"):
            backup.restore(self.opened(), new, spare=MIB)
        backup.restore(self.opened(), new, replace=True, spare=MIB, say=lambda *_: None)
        self.assertEqual((new / "home/sam/secret.txt").read_text(), "a private sentence")

    def test_only_the_right_key(self):
        for bad in ("", "00000", backup.typed_key(backup.new_recovery_key())):
            with self.assertRaisesRegex(backup.Trouble, "does not open|error"):
                self.opened(key=bad).snapshots()
        with self.assertRaisesRegex(backup.Trouble, "does not open"):
            backup.restore(self.opened(key="A" * 30), storage(self.root / "wrong", fill=False), spare=MIB)
        self.assertEqual(sorted(p.name for p in (self.root / "wrong").iterdir()), ["hexgenie", "home", "system"])

    def test_nothing_readable_on_the_drive(self):
        blob = b"".join(p.read_bytes() for p in self.repo.rglob("*") if p.is_file())
        self.assertGreater(len(blob), 3 * MIB)
        for word in (b"a private sentence", b"secret.txt", b"sam", backup.typed_key(self.paper).encode(), (self.b.own / "key").read_bytes()):
            self.assertNotIn(word, blob if len(word) > 3 else b"")
        self.assertEqual(stat.S_IMODE((self.b.own / "key").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.b.own.stat().st_mode), 0o700)
        self.assertNotIn(self.paper, b"".join(p.read_bytes() for p in self.b.own.rglob("*") if p.is_file()).decode("latin1"))
        self.assertFalse((self.b.own / "staging").exists())
        self.assertEqual([p for p in (self.b.own / "work").iterdir() if p.is_file()], [], "a key was left lying about")

    def test_a_new_recovery_key_ends_the_old_one(self):
        repo = self.copy_of_repo("rekey")
        b = self.b
        paper = b.store(repo).new_recovery_key()
        with self.assertRaisesRegex(backup.Trouble, "does not open"):
            self.opened(repo=repo).snapshots()
        self.assertEqual(len(self.opened(key=backup.typed_key(paper), repo=repo).snapshots()), len(self.opened().snapshots()))
        self.assertTrue(b.store(repo).snapshots())

    def test_damage_is_found_and_never_restored(self):
        repo = self.copy_of_repo("damaged")
        self.b.store(repo).run("--no-cache", "check", "--read-data")      # the same test passes before the damage
        for pack in (repo / "data").rglob("*"):
            if pack.is_file():
                raw = bytearray(pack.read_bytes()); raw[len(raw) // 3] ^= 0xFF; pack.write_bytes(raw)
        b = self.make(self.b.own.parent, self.state)
        before = b.status()
        with self.assertRaisesRegex(backup.Trouble, "damaged data"):
            with mock.patch.object(backup.time, "gmtime", lambda *_: mock.Mock(tm_mon=1)), mock.patch.object(backup.Store, "run", all_data(backup.Store.run)):
                b.test(repo)
        self.assertEqual(b.status()["test"], "damaged")
        b.status(**before)
        new = storage(self.root / "from-damaged", fill=False)
        with self.assertRaises(backup.Trouble):
            backup.restore(self.opened(repo=repo), new, spare=MIB, say=lambda *_: None)
        self.assertEqual(sorted(p.name for p in new.iterdir()), ["hexgenie", "home", "system"])
        self.assertEqual(list((new / "home").iterdir()), [])

    def test_monthly_test_passes_on_a_good_drive(self):
        self.b.test(self.repo)
        self.assertEqual(self.b.status()["test"], "ok")

    def test_an_interrupted_backup_keeps_the_last_good_one(self):
        repo = self.copy_of_repo("cut")
        state = storage(self.root / "cut-state")
        for n in range(6):
            (state / f"home/sam/new{n}").write_bytes(os.urandom(8 * MIB))
        real, own = backup.subprocess.Popen, self.root / "cut-own"
        shutil.copytree(self.b.own.parent, own, ignore=shutil.ignore_patterns("work"))
        b, killed = self.make(own, state), []
        def popen(argv, **kw):
            p = real(argv, **kw)
            if "backup" in argv:                      # the power goes while data is being written
                size = lambda: sum(f.stat().st_size for f in list((repo / "data").rglob("*")) if f.is_file())
                begun, end = size(), time.monotonic() + 60
                while size() < begun + MIB and p.poll() is None and time.monotonic() < end:
                    time.sleep(0.005)
                p.kill(); killed.append(p.wait())
            return p
        good = b.status()["last_good"]
        with mock.patch.object(backup.subprocess, "Popen", popen), self.assertRaises(backup.Trouble):
            b.back_up(repo)
        self.assertEqual(killed, [-signal.SIGKILL])
        self.assertEqual(b.status()["last_good"], good)
        self.assertFalse(b.staging.exists())
        self.assertEqual(len(self.opened(repo=repo).snapshots()), 1)
        new = storage(self.root / "after-cut", fill=False)
        backup.restore(self.opened(repo=repo), new, spare=MIB, say=lambda *_: None)
        self.assertEqual((new / "home/sam/secret.txt").read_text(), "a private sentence")
        b.back_up(repo)                               # and the next one simply works
        self.assertNotEqual(self.opened(repo=repo).snapshots()[0]["id"], self.snap)

    def test_it_waits_for_obs_and_ends_when_told(self):
        state = storage(self.root / "busy-state")
        for n in range(8):
            (state / f"home/sam/new{n}").write_bytes(os.urandom(8 * MIB))
        drive = self.root / "busy-drive"; drive.mkdir()
        seen, busy = [], [True]
        def is_busy():
            for p in Path("/proc").glob("[0-9]*"):
                with contextlib.suppress(OSError):
                    if (p / "comm").read_text().strip() == "restic" and str(drive).encode() in (p / "environ").read_bytes():
                        seen.append((p / "stat").read_text().rsplit(")", 1)[1].split()[0])
            if len(seen) >= 3:
                busy[0] = False
            return busy[0]
        b = self.make(self.root / "busy-own", state, busy=is_busy)
        b.create(str(drive), {})
        real = backup.subprocess.Popen
        def slow(argv, **kw):                         # so slow that it is still going when it is looked at
            return real([argv[0], *(("--limit-upload", "4000") if "backup" in argv else ()), *argv[1:]], **kw)
        with mock.patch.object(backup.subprocess, "Popen", slow):
            b.back_up(str(drive / backup.FOLDER))
        self.assertIn("T", seen, "it was not paused")
        self.assertEqual(b.status()["result"], "ok")

    def test_due(self):
        now = [10**9]
        b = self.make(self.root / "due", self.state, clock=lambda: now[0])
        (self.root / "due").mkdir()
        self.assertEqual(b.due(), ["backup"])
        b.status(last_good=now[0]); self.assertEqual(b.due(), [])
        now[0] += 21 * 3600; self.assertEqual(b.due(), ["backup", "test"])
        b.status(last_good=now[0], last_test=now[0]); now[0] += 3600; self.assertEqual(b.due(), [])
        b.status(last_good=now[0] + 27 * 86400); now[0] += 28 * 86400; self.assertEqual(b.due(), ["backup", "test"])
        b.status(last_good=now[0] + 999999); self.assertIn("backup", b.due())

    def test_full_drives(self):
        """On real, small file systems in memory: the backup drive fills up, and the new PC is too small."""
        r = subprocess.run(["unshare", "-Urm", "--", sys.executable, "-B", __file__, "full-drives", str(self.root / "full")], capture_output=True, text=True, timeout=600)
        if "Operation not permitted" in r.stderr and "unshare" in r.stderr:
            self.skipTest("no user namespaces here")
        self.assertEqual((r.returncode, r.stdout.strip().splitlines()[-1:]), (0, ["full-drives: ok"]), r.stdout + r.stderr)


def all_data(run):
    """The monthly test reads one twelfth. A small test repository may have nothing in it, so read all of it."""
    return lambda self, *a, **k: run(self, *["--read-data" if str(x).startswith("--read-data-subset") else x for x in a], **k)


def full_drives(root):
    root = Path(root); root.mkdir()
    small, state = root / "small", storage(root / "state")
    small.mkdir()
    subprocess.run(["mount", "-t", "tmpfs", "-o", "size=30m", "tmpfs", small], check=True)
    b = Real.make(root / "own", state)
    b.create(str(small), {})
    repo = small / backup.FOLDER
    b.back_up(str(repo))
    good = b.status()
    (state / "home/sam/huge").write_bytes(os.urandom(60 * MIB))
    try:
        b.back_up(str(repo))
        raise SystemExit("a full drive was called a good backup")
    except backup.Trouble as exc:
        assert "full" in str(exc), exc
    assert b.status()["last_good"] == good["last_good"] and not b.staging.exists()
    assert len(b.store(repo).snapshots()) == 1
    (state / "home/sam/huge").unlink()
    b.back_up(str(repo))                              # the space it had taken comes back
    tiny = root / "tiny"; tiny.mkdir()
    subprocess.run(["mount", "-t", "tmpfs", "-o", "size=4m", "tmpfs", tiny], check=True)
    storage(tiny / "s", fill=False)
    try:
        backup.restore(b.store(repo), tiny / "s", spare=MIB, say=lambda *_: None)
        raise SystemExit("restored to a drive that is too small")
    except backup.Trouble as exc:
        assert "enough free space" in str(exc), exc
    assert sorted(p.name for p in (tiny / "s").iterdir()) == ["hexgenie", "home", "system"]
    print("full-drives: ok")


class Databases(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="hx-lane-s-", dir=HOME); self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def test_copies_of_a_database_that_is_being_written_are_whole(self):
        src, go = self.dir / "busy.db", threading.Event()
        with contextlib.closing(sqlite3.connect(src)) as db:
            db.execute("PRAGMA journal_mode=WAL"); db.execute("CREATE TABLE t(a INTEGER, b INTEGER)")
        def write():
            with contextlib.closing(sqlite3.connect(src, isolation_level=None)) as db:
                db.execute("PRAGMA synchronous=OFF")
                n = 0
                while not go.is_set():
                    db.execute("BEGIN"); db.execute("INSERT INTO t VALUES (?, ?)", (n, 1)); db.execute("INSERT INTO t VALUES (?, ?)", (n, -1)); db.execute("COMMIT")
                    n += 1
                    if n % 50 == 0:
                        time.sleep(0.3)
        t = threading.Thread(target=write); t.start()
        try:
            time.sleep(0.5)
            good = sum(backup.copy_database(src, self.dir / f"copy{n}.db", tries=12, sleep=lambda s: time.sleep(0.07)) for n in range(5))
        finally:
            go.set(); t.join()
        self.assertGreater(good, 0)
        for copy in self.dir.glob("copy*.db"):
            with contextlib.closing(sqlite3.connect(copy)) as db:
                rows, total = db.execute("SELECT count(*), sum(b) FROM t").fetchone()
                self.assertEqual((rows % 2, total), (0, 0))
        self.assertEqual({p.suffix for p in self.dir.glob("copy*")}, {".db"})

    def test_what_is_not_a_good_database_is_not_called_one(self):
        good = self.dir / "a.db"
        with contextlib.closing(sqlite3.connect(good)) as db:
            db.execute("CREATE TABLE t(x)"); db.executemany("INSERT INTO t VALUES (?)", [("x" * 500,)] * 200); db.commit()
        raw = bytearray(good.read_bytes()); raw[4096:8192] = b"\xff" * 4096
        (self.dir / "b.db").write_bytes(raw)
        (self.dir / "c.db").write_text("just text"); (self.dir / "d.db").symlink_to("a.db"); os.mkfifo(self.dir / "e.db")
        time.sleep(0.1)
        self.assertEqual(sorted(p.name for p in backup.databases(self.dir)), ["a.db", "b.db"])
        self.assertTrue(backup.copy_database(good, self.dir / "x.db"))
        self.assertEqual((self.dir / "x.db").stat().st_mtime_ns, good.stat().st_mtime_ns)
        self.assertFalse(backup.copy_database(self.dir / "b.db", self.dir / "y.db"))
        self.assertFalse((self.dir / "y.db").exists())


class Drives(unittest.TestCase):
    def disk(self, *parts, **kw):
        return {"blockdevices": [{"name": "sdb", "model": "Stick", "children": [{"uuid": "AAAA-0001", "size": 5, "mountpoints": [None], **p} for p in parts], **kw}]}

    def test_which_drives(self):
        go = lambda *p, peek=lambda x: False, **k: backup.drives(self.disk(*p, **k), peek)
        self.assertEqual(go({"fstype": "ext4", "mountpoints": ["/state"]}, {"fstype": "ext4"}), [], "never the drive Troll OS is on")
        self.assertEqual(go({"fstype": "crypto_LUKS", "children": [{"fstype": "ext4", "uuid": "b", "mountpoints": ["/home"]}]}), [])
        one, = go({"fstype": "exfat", "label": "Backup"})
        self.assertEqual((one["name"], one["windows"], one["problem"]), ("Backup (Stick)", False, None))
        self.assertTrue(go({"parttype": backup.MSR.upper()}, {"fstype": "ntfs"})[0]["windows"])
        self.assertTrue(go({"fstype": "BitLocker"}, {"fstype": "ntfs"})[0]["windows"])
        self.assertTrue(go({"fstype": "ntfs"}, peek=lambda p: True)[0]["windows"])
        for row in ({"fstype": "crypto_LUKS"}, {"fstype": "iso9660"}, {"fstype": "ext4", "ro": True}, {"fstype": "ntfs", "parttype": min(backup.DYNAMIC)}):
            self.assertTrue(go(row)[0]["problem"], row)
        self.assertEqual(go({"fstype": "vfat", "parttype": backup.ESP}), [])

    def test_windows_needs_a_folder_and_a_yes(self):
        win, plain = {"windows": True, "problem": None}, {"windows": False, "problem": None}
        self.assertEqual(backup.allowed_place(plain, "", False), [])
        self.assertEqual(backup.allowed_place(win, "My stuff/Backups", True), ["My stuff", "Backups"])
        for args in ((win, "", True), (win, "My stuff", False), (win, "Windows/Temp", True), (win, "PROGRAM FILES", True), (win, "$Recycle.Bin", True),
                     (plain, "../etc", True), (win, "a/../Windows", True), (None, "", True), ({**plain, "problem": "locked"}, "", True)):
            with self.assertRaises(backup.Trouble, msg=args):
                backup.allowed_place(*args)

    def test_keys_people_can_copy(self):
        key = backup.new_recovery_key()
        self.assertRegex(key, r"^([0-9A-HJKMNP-TV-Z]{5}-){5}[0-9A-HJKMNP-TV-Z]{5}$")
        self.assertEqual(backup.typed_key(" " + key.lower().replace("-", " ").replace("0", "o").replace("1", "l")), key.replace("-", ""))
        self.assertNotEqual(key, backup.new_recovery_key())

    def test_a_drive_name_is_never_a_command(self):
        for bad in ("", "x; rm", "../../sda", "a b", "LABEL=x"):
            with self.assertRaises(backup.Trouble), backup.mounted(bad, "/nowhere"):
                pass

    def test_say_so_when_it_is_not_set_up(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(backup, "Backup", lambda: mock.Mock(config=lambda: {})):
            self.assertEqual(backup.main(["now"]), 1)
        self.assertIn("not set up", json.loads(out.getvalue())["why"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["full-drives"]:
        full_drives(sys.argv[2])
    else:
        unittest.main()

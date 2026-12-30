"""Backup and restore with the real restic, on folders of our own (lane S). Needs Linux and restic: in PATH, or in
$HX_LANE_TOOLS/usr/bin (dpkg-deb -x of the pinned package). Small drives are made in memory, in a private user namespace.
python3 -B -m unittest test_backup"""
import contextlib
import hashlib
import io
import json
import os
import re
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
import resource  # noqa: E402 - not on Windows
import troll_safe as safe  # noqa: E402

backup = safe.part("troll-backup")
RESTIC = shutil.which("restic") or os.path.join(os.environ.get("HX_LANE_TOOLS", "/none"), "usr/bin/restic")
MIB = 1 << 20
HOME = os.environ.get("HX_LANE_HOME") or tempfile.gettempdir()


def setUpModule():
    t = tempfile.TemporaryDirectory(prefix="hx-lane-s-", dir=HOME)
    unittest.addModuleCleanup(t.cleanup)
    p = mock.patch.object(safe, "LOCKS", Path(t.name, "run/locks"), create=True)      # create: so the same tests run on the code before the lock
    for one in (p, mock.patch.object(os, "sync")):                                    # all drives of the PC this runs on: minutes, when others write
        one.start(); unittest.addModuleCleanup(one.stop)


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


PROGRAM = """import os, sqlite3, sys
path, mode, act = sys.argv[1:4]
db = sqlite3.connect(path, isolation_level=None)
if act == "alone": db.execute("PRAGMA locking_mode=EXCLUSIVE")
db.execute("PRAGMA journal_mode=" + mode); db.execute("PRAGMA cache_size=5"); db.execute("CREATE TABLE IF NOT EXISTS t(half INTEGER, b BLOB)")
db.execute("BEGIN"); db.executemany("INSERT INTO t VALUES (0, randomblob(2000))", [()] * 100); db.execute("COMMIT")
if act == "half": db.execute("BEGIN"); db.execute("UPDATE t SET half=1, b=randomblob(2000)")
print("ready", flush=True); sys.stdin.readline()
if act == "crash": os.kill(os.getpid(), 9)
if act == "half": db.execute("ROLLBACK")
db.close()"""


@contextlib.contextmanager
def program(path, mode, act="open"):
    """Another program with 100 finished rows in a database. half: and with a change to all of them that is not finished, on its way to
    the drive already, because it is more than fits its memory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with subprocess.Popen([sys.executable, "-c", PROGRAM, path, mode, act], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as p:
        try:
            assert p.stdout.readline() == "ready\n"
            time.sleep(0.1)
            yield p
        finally:
            with contextlib.suppress(BrokenPipeError):
                p.stdin.close()


def rows_of(path):
    """(how many rows, how many of them half done), or None when it is no whole database"""
    try:
        with contextlib.closing(sqlite3.connect(path)) as db:
            return db.execute("SELECT count(*), sum(half) FROM t").fetchone() if db.execute("PRAGMA integrity_check").fetchone() == ("ok",) else None
    except sqlite3.Error:
        return None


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
        b = backup.Backup(state, own / "backup", RESTIC, **{"busy": lambda: None, "spare": MIB, **kw})
        b.live = {}                                       # no overlay here: programs open the files where they are
        return b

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
        self.assertEqual([k for k in want if k.startswith("backup")], ["backup"], "nothing is left of the safe copies"); del want["backup"]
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
        for word in (b"a private sentence", b"secret.txt", b"sam", backup.typed_key(self.paper).encode(), self.b.store("x").key.encode()):
            self.assertNotIn(word, blob if len(word) > 3 else b"")
        self.assertEqual([stat.S_IMODE(p.stat().st_mode) for p in self.b.own.glob("key*")], [0o600])
        self.assertEqual(stat.S_IMODE(self.b.own.stat().st_mode), 0o700)
        self.assertNotIn(self.paper, b"".join(p.read_bytes() for p in self.b.own.rglob("*") if p.is_file()).decode("latin1"))
        self.assertFalse(self.b.staging.exists())
        self.assertEqual([p for p in (self.b.own / "work").iterdir() if p.is_file()], [], "a key was left lying about")

    def opens(self, repo, paper):
        try:
            return bool(self.opened(key=backup.typed_key(paper), repo=repo).snapshots())
        except backup.Trouble:
            return False

    def rekeyed(self, name, confirmed=True):
        repo, own = self.copy_of_repo(name), self.root / (name + "-own")
        shutil.copytree(self.b.own.parent, own, ignore=shutil.ignore_patterns("work"))
        b = self.make(own, self.state)
        if confirmed:
            b.recovery(confirmed=True, waiting=False, new=None, name=b.recovery()["asked"])
        return b, repo

    def test_the_old_recovery_key_works_until_the_new_one_is_typed_from_paper(self):
        b, repo = self.rekeyed("rekey")
        paper = b.new_key(repo)
        self.assertTrue(self.opens(repo, self.paper) and self.opens(repo, paper))
        self.assertEqual((b.recovery()["confirmed"], b.recovery()["waiting"]), (True, True))
        for typed, why in (("", "whole key"), (paper[:-1], "whole key"), (backup.new_recovery_key(), "does not open"), (self.paper, "That is Key 1, .*not the one on this page, Key 2, .*Nothing was changed")):
            with self.assertRaisesRegex(backup.Trouble, why):
                b.confirm(repo, typed, new=True)
        self.assertTrue(self.opens(repo, self.paper) and self.opens(repo, paper))
        self.assertTrue(b.confirm(repo, paper.lower().replace("-", " "), new=True).startswith("Key 2, "))
        self.assertFalse(self.opens(repo, self.paper)); self.assertTrue(self.opens(repo, paper))
        self.assertEqual((b.recovery()["confirmed"], b.recovery()["waiting"]), (True, False))
        self.assertTrue(b.store(repo).snapshots(), "this PC's own key is not one of them")
        lost = b.new_key(repo)                          # its answer never reached the person: the one on paper stays
        self.assertTrue(b.confirm(repo, paper).startswith("Key 2, "))
        self.assertFalse(self.opens(repo, lost)); self.assertTrue(self.opens(repo, paper))
        self.assertNotIn(paper, "".join(p.read_text("latin1") for p in b.own.rglob("*") if p.is_file()))

    def cut_after(self, n, fn):
        left = [n]
        def step(real):
            def one(*a, **k):
                got = real(*a, **k)
                left[0] -= 1
                if not left[0]:
                    raise Cut
                return got
            return one
        with mock.patch.object(backup.Store, "run", step(backup.Store.run)), mock.patch.object(safe, "save", step(safe.save)):
            try:
                fn()
                return False
            except Cut:
                return True

    def test_a_cut_anywhere_while_the_key_changes(self):
        """After every program run and every note. One key that is really on paper always works, and nothing is called done too early."""
        cut_after = self.cut_after
        n, going = 0, True
        while going:                                     # while it is made: the old one is on paper, the new one not yet
            n += 1
            b, repo = self.rekeyed(f"made{n}")
            going = cut_after(n, lambda: b.new_key(repo))
            self.assertTrue(self.opens(repo, self.paper), n)
            self.assertEqual((b.recovery()["confirmed"], b.recovery()["waiting"]), (True, n > 1), n)            # after the first run nothing was asked for yet
        self.assertGreater(n, 5)
        n, going = 0, True
        while going:                                     # while it is confirmed: the new one is on paper
            n += 1
            b, repo = self.rekeyed(f"typed{n}")
            paper = b.new_key(repo)
            going = cut_after(n, lambda: b.confirm(repo, paper, new=True))
            self.assertTrue(self.opens(repo, paper), n)
            if not b.recovery()["waiting"]:
                self.assertFalse(self.opens(repo, self.paper), "called done, but the old key still works")
            b.confirm(repo, paper, new=True) if going else None
            self.assertFalse(self.opens(repo, self.paper)); self.assertFalse(b.recovery()["waiting"])
        self.assertGreater(n, 4)

    def test_a_cut_while_moving_to_another_drive_leaves_the_old_backup_whole(self):
        for n in range(1, 4):
            b, repo = self.rekeyed(f"moving{n}")
            before, drive = b.config(), self.root / f"other{n}"
            drive.mkdir()
            real, left = safe.troll_owner.write, [n]
            def write(path, text, *mode):
                if path.parent == b.own:
                    left[0] -= 1
                    if not left[0]:
                        raise Cut
                real(path, text, *mode)
            with mock.patch.object(safe.troll_owner, "write", write), contextlib.suppress(Cut):
                b.create(str(drive), {"uuid": "y", "folder": "", "drive": "Other"})
            if n < 3:
                self.assertEqual(b.config(), before)
                self.assertTrue(b.store(repo).snapshots())
            else:
                self.assertEqual((b.config()["uuid"], b.recovery()["confirmed"]), ("y", False))
                b.store(drive / backup.FOLDER).run("cat", "config")
                self.assertEqual(len(list(b.own.glob("key*"))), 1)

    @contextlib.contextmanager
    def on_this_pc(self, b, repo):
        """main() with this PC's one backup, on a folder instead of a drive."""
        run = self.root / ("run-" + repo.name)
        run.mkdir(exist_ok=True)
        with contextlib.suppress(FileExistsError):
            (run / "drive").symlink_to(repo.parent)
        safe.save(b.own / "config.json", {**b.config(), "name": repo.name}, 0o600)
        with mock.patch.multiple(backup, Backup=lambda: b, private_mounts=lambda: None, mounted=lambda *a, **k: contextlib.nullcontext(), RUN=str(run)), \
             mock.patch.multiple(safe, NOTICES=self.root / "notices", busy=lambda: None, tell=lambda *_: None):
            yield

    def both(self, *jobs):
        """Jobs at the same time. [(exit code, what it said)]"""
        got, said = {}, threading.local()
        class Out:
            def write(self, text): said.__dict__.setdefault("text", []).append(text)
            def flush(self): pass
        class In:
            def readline(self, *_): return said.typed
        def go(n, name, argv, typed):
            said.typed = typed
            code = backup.main(argv)
            got[n] = code, json.loads("".join(said.__dict__.get("text", ["{}"])) or "{}")
        with contextlib.redirect_stdout(Out()), mock.patch.object(sys, "stdin", In()):
            all_ = [threading.Thread(target=go, args=(n, *j), name=j[0]) for n, j in enumerate(jobs)]
            for t in all_: t.start()
            for t in all_: t.join(120)
        self.assertEqual(len(got), len(jobs), "one of them hangs")
        return [got[n] for n in range(len(jobs))]

    def test_two_windows_confirm_two_keys_at_once(self):
        """One has the new key, one the old key. Both have looked before either removes anything."""
        for n, first in enumerate(("new", "old")):
            b, repo = self.rekeyed(f"windows{n}")
            paper = b.new_key(repo)
            meet, real = threading.Barrier(2), backup.Store.paper_keys
            def paper_keys(store):
                got = real(store)
                if store.key in (backup.typed_key(paper), backup.typed_key(self.paper)):
                    with contextlib.suppress(threading.BrokenBarrierError):
                        meet.wait(6)                      # with a lock the other one never comes here
                    if threading.current_thread().name != first:
                        time.sleep(4)                     # restic has a lock of its own, for each command
                return got
            with self.on_this_pc(b, repo), mock.patch.object(backup.Store, "paper_keys", paper_keys):
                got = self.both(("new", ["confirm", "--new"], paper), ("old", ["confirm"], self.paper))
            works = {"new": self.opens(repo, paper), "old": self.opens(repo, self.paper)}
            self.assertEqual(sum(works.values()), 1, (works, got))
            for name, (code, row) in zip(("new", "old"), got):
                self.assertEqual(code == 0, works[name], "told that a key is confirmed, and it does not work" if code == 0 else row)
            self.assertFalse(b.recovery()["waiting"])

    def test_a_new_backup_place_and_the_timer_at_once(self):
        """The timer has seen that the key is confirmed, and then the person sets backups up on another drive."""
        b, repo = self.rekeyed("timer")
        other, seen, made, did = self.root / "timer-other", threading.Event(), threading.Event(), []
        other.mkdir()
        def due():
            seen.set(); made.wait(6)
            return ["backup"]
        def pick(*a):
            paper = b.create(str(other), {"uuid": "y", "folder": "", "drive": "Other"})
            made.set()
            return paper
        real = backup.main
        with self.on_this_pc(b, repo), mock.patch.object(b, "due", due), mock.patch.object(backup, "pick", pick), \
             mock.patch.object(b, "attempt", lambda jobs: did.append(b.recovery()["confirmed"]) or True), \
             mock.patch.object(backup, "main", lambda argv: seen.wait(6) and real(argv) if argv[0] == "setup" else real(argv)):
            got = self.both(("due", ["due"], ""), ("setup", ["setup", "y"], ""))
        self.assertEqual(did, [True], "a backup was begun that no key on paper opens")
        self.assertEqual([c for c, _ in got], [0, 0], got)
        self.assertEqual((b.config()["uuid"], b.recovery()["confirmed"]), ("y", False))

    def test_the_timer_leaves_when_somebody_is_at_it_and_the_wish_stays(self):
        b, repo = self.rekeyed("wish")
        (b.own / "now").touch()
        with self.on_this_pc(b, repo), mock.patch.object(b, "attempt", lambda jobs: self.fail("two at once")), safe.only_one("backup"):
            self.assertEqual(self.both(("due", ["due"], "")), [(0, {})])
        self.assertTrue((b.own / "now").exists())

    def wished(self, b):
        return sorted(p.name for p in b.own.glob("now*"))

    def test_a_wish_is_only_over_when_its_backup_is_stored(self):
        b, repo = self.rekeyed("wishes")
        did, went = [], [False, None, True, True]
        def attempt(jobs):
            did.append(jobs)
            if len(did) == 3:
                (b.own / "now").touch()                                    # pressed again while it runs: what changed since is not in it
            return went[len(did) - 1]
        with self.on_this_pc(b, repo), mock.patch.object(b, "attempt", attempt), mock.patch.object(b, "due", lambda: []):
            (b.own / "now").touch(); (b.own / "now").touch()
            self.assertEqual(self.both(("due", ["due"], ""))[0][0], 1); self.assertTrue(self.wished(b), "the drive was away")
            self.assertEqual(self.both(("due", ["due"], ""))[0][0], 0); self.assertTrue(self.wished(b), "it was put off")
            with mock.patch.object(safe, "busy", lambda: "OBS is open"):
                self.both(("due", ["due"], ""))
            self.assertEqual((len(did), len(self.wished(b))), (2, 1), "not begun while OBS is open, and not forgotten")
            self.both(("due", ["due"], ""))
            self.assertEqual((did, self.wished(b)), ([["backup"]] * 4, []))
            self.both(("due", ["due"], "")); self.assertEqual(len(did), 4)

    def test_what_happened_to_the_keys_is_told_right_after_a_cut_anywhere(self):
        """The page is asked after every cut, for both keys the person can type. The one it says to keep must work, and when it names
        none it must say to keep both. Typing it again ends with the same answer."""
        sys.path.insert(0, str(HERE))
        import test_safety_page as pages
        door = safe.part("troll-safety")
        def page(b):
            with mock.patch.object(safe, "STATE", b.own.parent), mock.patch.object(door, "NOW", b.own / "now"), mock.patch.object(safe, "run", lambda *a, **k: (1, "")), \
                 mock.patch.object(safe, "part", lambda name: mock.MagicMock(STATUS="/none", HOME=Path("/none"), WHY="/none")), mock.patch.object(safe, "slot", lambda: "A", create=True), mock.patch.object(safe, "grub_env", lambda: {}, create=True):
                row = door.state()["backup"]
            return pages.page(pages.but("backup", **{k: v for k, v in row.items() if k.startswith("key_")}))["Backups"][0]
        called = {"new": "Key 2, ", "earlier": "Key 1, "}
        for typed in ("new", "earlier"):
            n, going = 0, True
            while going:
                n += 1
                b, repo = self.rekeyed(f"told-{typed}{n}")
                paper = {"earlier": self.paper, "new": b.new_key(repo)}
                going = self.cut_after(n, lambda: b.confirm(repo, paper[typed]))
                for again in (False, True):
                    if again:
                        self.assertTrue(b.confirm(repo, paper[typed]).startswith(called[typed]), (typed, n))
                    text, works = page(b), {k: self.opens(repo, v) for k, v in paper.items()}
                    names = {k: f"recovery key is {v}" in text or f"you confirmed is {v}" in text for k, v in called.items()}
                    self.assertTrue(works[typed], (typed, n))
                    if any(names.values()):
                        self.assertEqual([k for k, v in names.items() if v], [typed], (n, text))
                    else:
                        self.assertIn("Keep all your papers", text, n); self.assertRegex(text, "asked for a new recovery key, Key 2, .*confirmed before, Key 1, .*still works"); self.assertEqual(works, {"new": True, "earlier": True})
                if typed == "earlier":                                        # and the wrong paper is told what it is, never that it is the one to keep
                    with self.assertRaisesRegex(backup.Trouble, "does not open"):
                        b.confirm(repo, paper["new"])
            self.assertGreater(n, 3)

    def test_the_wrong_paper_while_the_other_key_is_being_removed(self):
        b, repo = self.rekeyed("wrong-paper")
        paper = b.new_key(repo)
        with mock.patch.object(b, "retire", side_effect=backup.Trouble("away")), contextlib.redirect_stderr(io.StringIO()):
            self.assertTrue(b.confirm(repo, self.paper).startswith("Key 1, "))
            with self.assertRaisesRegex(backup.Trouble, "It is Key 2, .*being removed. The one to keep is Key 1, "):
                b.confirm(repo, paper)

    def test_three_keys_and_the_answer_is_lost(self):
        """A is confirmed, B and C were asked for and not confirmed. Then A or B is typed and nobody hears the answer. The name that is
        written down is the one on the paper that works, before and after the others are gone."""
        for typed in (0, 1, 2):
            b, repo = self.rekeyed(f"three{typed}")
            papers, names = [self.paper], [b.recovery()["asked"]]
            for _ in range(2):
                papers.append(b.new_key(repo)); names.append(b.recovery()["asked"])
            self.assertEqual([n.split(",")[0] for n in names], ["Key 1", "Key 2", "Key 3"]); self.assertEqual(b.recovery()["name"], names[0])
            with mock.patch.object(b, "retire", side_effect=backup.Trouble("away")), contextlib.redirect_stderr(io.StringIO()):
                b.confirm(repo, papers[typed])
            self.assertEqual(b.recovery()["name"], names[typed])
            b.retire(repo)
            self.assertEqual(b.recovery()["name"], names[typed]); self.assertEqual([self.opens(repo, p) for p in papers], [i == typed for i in range(3)])
            b.recovery(number=0)                                              # an older copy of this PC's note gives no number twice
            b.new_key(repo); self.assertEqual(b.recovery()["asked"].split(",")[0], f"Key {max(typed + 2, 2)}")

    def test_a_key_from_an_older_version_has_no_name_and_gets_none(self):
        b, repo = self.rekeyed("nameless")
        paper, new = b.store(repo).new_recovery_key("abc")
        b.recovery(old=[], new=new, waiting=True, name="", asked="", gen="abc")
        self.assertEqual(b.confirm(repo, paper), ""); self.assertEqual(b.recovery()["name"], ""); self.assertTrue(self.opens(repo, paper))

    def test_the_lock_outlives_nobody_and_nobody_outlives_the_lock(self):
        """The program is killed while restic is paused. restic ends too, and only then somebody else gets the lock."""
        tool, mark = self.root / "slow-restic", self.root / "slow-pid"
        tool.write_text(f"#!/bin/sh\necho $$ > {mark}\nexec sleep 300\n"); tool.chmod(0o755)
        pid = os.fork()
        if not pid:
            try:
                with safe.only_one("outlive") as fd:
                    with mock.patch.multiple(backup, LOCK=(fd,), TICK=0.1, PAUSE_MOST=1000):
                        backup.Store("x", "k", self.root / "outlive", str(tool)).run("backup", watch=lambda: "pause")
            finally:
                os._exit(1)
        def state(p):
            try:
                return Path(f"/proc/{p}/stat").read_text().rsplit(")", 1)[1].split()[0]
            except (FileNotFoundError, ProcessLookupError):
                return "gone"
        self.assertTrue(self.until(lambda: mark.exists() and mark.read_text().strip() and state(int(mark.read_text())) == "T"))
        child = int(mark.read_text())
        self.assertIn(str(safe.LOCKS / "outlive"), [os.readlink(p) for p in Path(f"/proc/{child}/fd").iterdir()], "restic holds the lock too")
        with self.assertRaises(safe.InUse), safe.only_one("outlive", 0):
            pass
        os.kill(pid, signal.SIGKILL); os.waitpid(pid, 0)
        with safe.only_one("outlive", 10):
            self.assertIn(state(child), ("Z", "gone"), "it was still running")

    def until(self, what, seconds=10):
        end = time.monotonic() + seconds
        while not what() and time.monotonic() < end:
            time.sleep(0.02)
        return what()

    def test_a_pause_and_a_standstill_have_an_end(self):
        """Also for a restic that hears nothing. When it is over the program is gone, not only told to go."""
        pid = self.root / "pid"
        for name, body, watch, limits, error in (
                ("paused", "sleep 300", lambda: "pause", {"PAUSE_MOST": 0.5}, backup.Later),
                ("stands still", "sleep 300", None, {"STALL_MOST": 0.5}, backup.Trouble),
                ("hears nothing", "trap '' INT TERM; sleep 300 & while :; do wait; done", lambda: "pause", {"PAUSE_MOST": 0.5}, backup.Later)):
            tool = self.root / "stuck-restic"
            tool.write_text(f"#!/bin/sh\necho $$ > {pid}\n{body}\n"); tool.chmod(0o755)
            with self.subTest(name), mock.patch.multiple(backup, **{"TICK": 0.1, "GRACE": 0.5, "PAUSE_MOST": 1000, "STALL_MOST": 1000, **limits}):
                begun = time.monotonic()
                with self.assertRaises(error) as got:
                    backup.Store("x", "k", self.root / "stuck", str(tool)).run("backup", watch=watch)
                self.assertEqual(type(got.exception), error); self.assertLess(time.monotonic() - begun, 10)
                self.assertFalse(os.path.exists("/proc/" + pid.read_text().strip()))
        busy = self.root / "busy-restic"                                     # one that works is never ended for being slow
        busy.write_text("#!/bin/sh\nn=0; while [ $n -lt 20 ]; do n=$((n+1)); echo $n; sleep 0.2; done\n"); busy.chmod(0o755)
        with mock.patch.multiple(backup, TICK=0.1, STALL_MOST=2):
            self.assertIn("20", backup.Store("x", "k", self.root / "stuck", str(busy)).run("backup"))

    def test_put_off_is_no_fault_and_no_notice(self):
        b, repo = self.rekeyed("later")
        with self.on_this_pc(b, repo), mock.patch.object(b, "back_up", side_effect=backup.Later("later")), mock.patch.object(safe, "note") as note, \
             mock.patch.object(safe, "notice") as notice, contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(b.attempt(["backup"]))
        self.assertEqual((note.call_count, notice.call_count, b.status()["result"]), (0, 0, "later"))

    def test_an_answer_for_another_request_or_another_backup(self):
        b, repo = self.rekeyed("answers")
        first = b.new_key(repo); gen = b.recovery()["gen"]
        second = b.new_key(repo)
        foreign = self.rekeyed("foreign")
        with self.on_this_pc(b, repo):
            (code, row), = self.both(("late", ["confirm", "--new", "--gen=" + gen], first))
            self.assertEqual((code, row["ok"]), (1, False)); self.assertIn("in the meantime", row["why"])
            self.assertTrue(all(self.opens(repo, k) for k in (self.paper, first, second)))
            stranger = foreign[0].new_key(foreign[1])
            with self.assertRaisesRegex(backup.Trouble, "does not open"):
                b.confirm(repo, stranger)
            stray = b.store(repo).new_recovery_key("somebody")             # a key this PC wrote nothing down about stays alone
            self.assertEqual(self.both(("ok", ["confirm", "--new", "--gen=" + b.recovery()["gen"]], second))[0][0], 0)
        self.assertEqual([self.opens(repo, k) for k in (self.paper, first, second, stray[0])], [False, False, True, True])

    def test_confirmed_but_the_old_key_would_not_go(self):
        """The new key was typed from paper and the drive went away. From then on that key is the one to keep, and it is said so."""
        b, repo = self.rekeyed("goes")
        paper, real = b.new_key(repo), backup.Store.run
        def run(store, *a, **k):
            if a[:2] == ("key", "remove"):
                raise backup.Trouble("The backup drive was taken out.")
            return real(store, *a, **k)
        with self.on_this_pc(b, repo):
            with mock.patch.object(backup.Store, "run", run), contextlib.redirect_stderr(io.StringIO()):
                (code, row), = self.both(("x", ["confirm", "--new"], paper))
            self.assertEqual((code, row["removing"]), (0, True))
            self.assertTrue(self.opens(repo, paper) and self.opens(repo, self.paper))
            with self.assertRaisesRegex(backup.Trouble, "It is Key 1, .*The one to keep is Key 2, "):
                b.confirm(repo, self.paper)
            self.assertTrue(self.opens(repo, paper), "the key the person was told to keep")
            with mock.patch.object(b, "back_up", lambda repo: None), mock.patch.object(b, "due", lambda: ["backup"]):
                self.both(("due", ["due"], ""))                            # the next backup finishes it
        self.assertFalse(self.opens(repo, self.paper)); self.assertTrue(self.opens(repo, paper))
        self.assertFalse(b.recovery()["waiting"] or b.recovery()["keep"])

    def test_no_key_on_the_disk_after_a_real_cut(self):
        """The program is killed, not asked: at every program run, while keys are made, checked and typed."""
        n, words, found = 0, [backup.typed_key(self.paper)], 0
        while True:
            n += 1
            b, repo = self.rekeyed(f"killed{n}")
            place = self.root / f"killed{n}-own"
            r, w = os.pipe()
            pid = os.fork()
            if not pid:
                real, left = subprocess.Popen, [n]
                make = backup.new_recovery_key
                def popen(argv, **kw):
                    p = real(argv, **kw)
                    left[0] -= 1
                    if not left[0]:
                        os.kill(os.getpid(), signal.SIGKILL)
                    return p
                def made():
                    key = make(); os.write(w, backup.typed_key(key).encode() + b"\n"); return key
                backup.subprocess.Popen, backup.new_recovery_key = popen, made
                try:
                    paper = b.new_key(repo)
                    b.confirm(repo, paper, new=True)
                finally:
                    os._exit(0)
            os.close(w)
            killed = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == -signal.SIGKILL
            with open(r) as f:
                keys = f.read().split()
            for p in place.rglob("*"):
                if p.is_file():
                    blob = p.read_bytes()
                    for key in words + keys:
                        self.assertNotIn(key.encode(), blob, f"cut {n}: the paper key is in {p.name}")
                    if self.b.store("x").key.encode() in blob:
                        self.assertEqual((p.parent, p.name[:3], stat.S_IMODE(p.stat().st_mode)), (place / "backup", "key", 0o600))
            found += len(keys)
            if not killed:
                break
        self.assertGreater(n, 7); self.assertGreater(found, 4)

    def test_what_older_versions_left_is_cleaned_at_the_start(self):
        root = self.root / "old-version"
        for p in ("var/lib/troll-os/backup/work/tmpabc", "var/lib/troll-os/backup/work/cache/keep", "state/restore-work/tmpabc", "state/home/keep",
                  "state/backup/staging/db/live.db", "var/lib/troll-os/backup/staging/db/live.db"):
            (root / p).parent.mkdir(parents=True, exist_ok=True); (root / p).write_text("KEY")
        conf = HERE / "overlay/etc/tmpfiles.d/troll-backup.conf"
        for how in ([], ["--boot"]):                       # at the start only, never under a job that is running
            subprocess.run(["systemd-tmpfiles", "--remove", *how, f"--root={root}", conf], check=True)
            self.assertEqual([(root / p / "backup/staging").exists() for p in ("state", "var/lib/troll-os")], [not how] * 2, "copies of databases, from a run that was cut")
            self.assertEqual((root / "var/lib/troll-os/backup/work/tmpabc").exists() or (root / "state/restore-work").exists(), not how)
        self.assertTrue((root / "var/lib/troll-os/backup/work/cache/keep").exists() and (root / "state/home/keep").exists())

    def test_no_backup_before_a_key_is_confirmed(self):
        b, repo = self.rekeyed("early", confirmed=False)
        jobs, out = [], io.StringIO()
        with mock.patch.multiple(backup, Backup=lambda: b, private_mounts=lambda: None), mock.patch.object(b, "attempt", lambda j: jobs.append(j) or True), \
             mock.patch.multiple(safe, NOTICES=self.root / "notices", busy=lambda: None), mock.patch.object(b, "due", lambda: ["backup"]), contextlib.redirect_stdout(out):
            self.assertEqual((backup.main(["due"]), backup.main(["now"]), jobs), (0, 1, []))
            self.assertIn("Confirm your recovery key", (self.root / "notices/backup.json").read_text())
            b.confirm(repo, self.paper)
            self.assertEqual((backup.main(["due"]), backup.main(["now"]), jobs), (0, 0, [["backup"]] * 2))
        self.assertIn("on paper", out.getvalue())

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

    def test_an_interrupted_backup_keeps_the_last_stored_one(self):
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
        good = b.status()["last_stored"]
        with mock.patch.object(backup.subprocess, "Popen", popen), self.assertRaises(backup.Trouble):
            b.back_up(repo)
        self.assertEqual(killed, [-signal.SIGKILL])
        self.assertEqual(b.status()["last_stored"], good)
        self.assertFalse(b.staging.exists())
        self.assertEqual(len(self.opened(repo=repo).snapshots()), 1)
        new = storage(self.root / "after-cut", fill=False)
        backup.restore(self.opened(repo=repo), new, spare=MIB, say=lambda *_: None)
        self.assertEqual((new / "home/sam/secret.txt").read_text(), "a private sentence")
        b.back_up(repo)                               # and the next one simply works
        self.assertNotEqual(self.opened(repo=repo).snapshots()[0]["id"], self.snap)

    def test_a_backup_with_gaps_is_not_called_complete(self):
        """A file nobody can read, then a damaged database: both are stored as far as possible, and both are told."""
        state, now = storage(self.root / "gaps-state"), [10**9]
        drive = self.root / "gaps-drive"; drive.mkdir()
        b = self.make(self.root / "gaps-own", state, clock=lambda: now[0])
        b.create(str(drive), {})
        repo, facts = drive / backup.FOLDER, lambda: [b.status().get(k) for k in ("last_complete", "last_stored", "result", "skipped", "databases_not_checked")]
        b.back_up(str(repo)); self.assertEqual(facts(), [10**9, 10**9, "ok", 0, 0])
        now[0] += 86400
        if os.geteuid():
            closed = state / "home/sam/closed"; closed.write_text("x"); closed.chmod(0)
            b.back_up(str(repo)); self.assertEqual(facts(), [10**9, now[0], "partial", 1, 0])
            closed.unlink(); now[0] += 86400
        bad = state / "home/sam/bad.sqlite"; bad.write_bytes(b"SQLite format 3\0" + os.urandom(9000)); os.utime(bad, (1, 1))
        with contextlib.redirect_stdout(io.StringIO()) as log:
            b.back_up(str(repo))
        self.assertEqual(facts(), [10**9, now[0], "partial", 0, 1])
        self.assertIn("1 x damaged", log.getvalue()); self.assertNotIn("bad.sqlite", log.getvalue(), "the system log is not only for its owner")
        self.assertEqual(safe.load(b.own / "gaps.json")["databases"], ["/home/sam/bad.sqlite"]); self.assertEqual(stat.S_IMODE((b.own / "gaps.json").stat().st_mode), 0o600)
        self.assertNotIn("bad.sqlite", b.own.with_name("backup-status.json").read_text(), "everybody here can read that")
        self.assertEqual(backup.called("hexgenie/memory/a\n.db"), "/var/lib/hexgenie/memory/a?.db (the AI's own data)")
        self.assertEqual(b.due(), [])                                                       # it is stored, so it is not made again every hour
        bad.unlink(); now[0] += 86400
        b.back_up(str(repo)); self.assertEqual(facts(), [now[0], now[0], "ok", 0, 0]); self.assertEqual(safe.load(b.own / "gaps.json")["databases"], [])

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
        b.status(last_stored=now[0]); self.assertEqual(b.due(), [])
        now[0] += 21 * 3600; self.assertEqual(b.due(), ["backup", "test"])
        b.status(last_stored=now[0], last_test=now[0]); now[0] += 3600; self.assertEqual(b.due(), [])
        b.status(last_stored=now[0] + 27 * 86400); now[0] += 28 * 86400; self.assertEqual(b.due(), ["backup", "test"])
        b.status(last_stored=now[0] + 999999); self.assertIn("backup", b.due())

    def test_a_backup_that_lacks_what_it_was_given_does_not_count(self):
        """restic says that all is well, but something is not in it: one database, all of them, or the file that is read back."""
        real, good, had = backup.subprocess.Popen, self.b.status(), len(self.opened().snapshots())
        for lost in ("*/staging/db/hexgenie/memory/live.db", "*/staging/db", "*/staging/canary", "*/staging/*"):
            with self.subTest(lost):
                left_out = lambda argv, **kw: real([*argv, *(("--exclude", lost) if "backup" in argv else ())], **kw)
                with mock.patch.object(backup.subprocess, "Popen", left_out), contextlib.redirect_stdout(io.StringIO()) as log, self.assertRaisesRegex(backup.Trouble, "not whole.*AI's memory"):
                    self.b.back_up(self.repo)
                self.assertNotIn("live.db", log.getvalue(), "the system log is not only for its owner")
                self.assertEqual(self.b.status(), good); self.assertEqual(len(self.opened().snapshots()), had, "somebody could put it back")
                self.assertFalse(self.b.staging.exists())

    def test_a_database_with_a_strange_name_is_no_reason_to_fail(self):
        state = storage(self.root / "names-state"); drive = self.root / "names-drive"; drive.mkdir()
        for name in (b"Gr\xfc\xdfe \xe2\x82.db", "Grüße 'n\n\"x\".db".encode()):
            with contextlib.closing(sqlite3.connect(os.fsencode(state) + b"/home/sam/" + name)) as db:
                db.execute("CREATE TABLE t(n)")
        time.sleep(0.2)
        b = self.make(self.root / "names-own", state); b.create(str(drive), {}); b.back_up(str(drive / backup.FOLDER))
        self.assertEqual((b.status()["result"], b.status()["databases_not_checked"]), ("ok", 0))

    def test_a_backup_from_before_the_safe_copies_moved_can_be_put_back(self):
        state = storage(self.root / "older-state"); drive = self.root / "older-drive"; drive.mkdir()
        with contextlib.closing(sqlite3.connect(state / "hexgenie/memory/a.db")) as db:
            db.execute("CREATE TABLE t(n)")
        time.sleep(0.2)
        b = self.make(self.root / "older-own", state); b.staging = b.own / "staging"      # where they were
        paper = b.create(str(drive), {}); b.back_up(str(drive / backup.FOLDER))
        new, said = storage(self.root / "older-new", fill=False), []
        backup.restore(self.opened(backup.typed_key(paper), drive / backup.FOLDER), new, spare=MIB, say=said.append)
        self.assertTrue((new / "hexgenie/memory/a.db").exists()); self.assertEqual(len(said), 1, said)

    def test_it_never_copies_its_own_copies(self):
        """The folder for them, or what an older version left, can lie in what is looked through."""
        for n, place in enumerate(("system/var/upper/lib/troll-os/backup/staging", "hexgenie/own/staging", None)):
            with self.subTest(place):
                state = storage(self.root / f"walk{n}"); (state / "system/var/upper/lib/troll-os/backup/staging/db").mkdir(parents=True)
                for p in ("hexgenie/memory/a.db", *(("system/var/upper/lib/troll-os/backup/staging/db/old.db",) if not place else ())):
                    with contextlib.closing(sqlite3.connect(state / p)) as db:
                        db.execute("CREATE TABLE t(n)")
                time.sleep(0.2)
                b = self.make(self.root / f"walk{n}-own", state); b.own.mkdir(parents=True)
                if place:
                    b.staging = state / place; b.staging.parent.mkdir(parents=True, exist_ok=True)
                self.assertFalse(b.stage())
                self.assertEqual([str(p.relative_to(b.staging)) for p in b.staging.rglob("*.db")], ["db/hexgenie/memory/a.db"])

    def test_where_the_safe_copies_lie(self):
        """Straight on the storage, for root alone, in none of the folders that are backed up, and the service may write there."""
        b = backup.Backup(); self.assertEqual(b.staging, Path("/state/backup/staging"))
        self.assertFalse([p for p in backup.PARTS if b.staging.is_relative_to("/state/" + p)])
        unit = (HERE / "overlay/etc/systemd/system/troll-backup.service").read_text()
        self.assertIn("/state/backup", next(line for line in unit.splitlines() if line.startswith("ReadWritePaths=")))
        self.assertIn("\nd /state/backup 0711 root root -\n", (HERE / "overlay/etc/tmpfiles.d/troll-backup.conf").read_text())
        seen, real = [], self.b.read_back
        def look(*a):
            seen.extend(stat.S_IMODE(os.stat(p).st_mode) for p in (self.b.staging, self.b.staging.parent)); real(*a)
        with mock.patch.object(self.b, "read_back", look):
            self.b.back_up(self.repo)
        self.assertEqual(seen, [0o700, 0o711])

    def test_with_the_walls_of_the_service(self):
        """The unit's own lines, in a service of this account's systemd: it can write where it has to, and nowhere else."""
        root = Path(tempfile.mkdtemp(prefix="hx-lane-s-", dir="/tmp")); self.addCleanup(shutil.rmtree, root, True)      # /home and /dev are never closed by this
        state = storage(root / "state"); (state / "backup").mkdir(mode=0o700); own = root / "troll-os"; own.mkdir()
        with contextlib.closing(sqlite3.connect(state / "hexgenie/memory/a.db")) as db:
            db.execute("CREATE TABLE t(n)")
        drive = Path(tempfile.mkdtemp(prefix="hx-lane-s-", dir="/dev/shm")); self.addCleanup(shutil.rmtree, drive, True)      # not in /tmp: there it is closed too, and restic then tries again for minutes
        b = self.make(own, state); b.create(str(drive), {})
        lines = [x for x in (HERE / "overlay/etc/systemd/system/troll-backup.service").read_text().partition("[Service]")[2].splitlines()
                 if x.startswith(("ProtectSystem=", "ReadWritePaths=", "PrivateNetwork=", "ProtectKernel", "NoNewPrivileges=", "RestrictAddressFamilies="))]
        self.assertGreater(len(lines), 5)
        code = ("import sys, time; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import troll_safe as safe; b = safe.part('troll-backup')\n"
                "state, own, restic, repo = sys.argv[2:]\n"
                "try: open(state + '/home/sam/x', 'w'); sys.exit('no walls')\nexcept OSError: pass\n"
                "it = b.Backup(state, Path(own), restic, busy=lambda: None, spare=1 << 20); it.live = {}; it.back_up(repo); print(it.status()['result'])")
        def run(lines):
            lines = [x.replace("/var/lib/troll-os", str(own)).replace("/state/", str(state) + "/") for x in lines]
            r = subprocess.run(["systemd-run", "--user", "--wait", "--pipe", "-q", "--collect", "-p", "PrivateUsers=yes", *(a for x in lines for a in ("-p", x)),
                                sys.executable, "-B", "-c", code, LIB, state, own / "backup", RESTIC, drive / backup.FOLDER], capture_output=True, text=True, timeout=300)
            return r.returncode, r.stdout.strip(), r.stderr
        if subprocess.run(["systemd-run", "--user", "--wait", "-q", "true"], capture_output=True).returncode:
            self.skipTest("no systemd for this account")
        self.assertEqual(run(lines)[:2], (0, "ok"), run(lines))
        ended, out, err = run([x.replace(" -/state/backup", "") for x in lines])
        self.assertTrue(ended and "Read-only file system" in err, (out, err))

    def fresh(self, name):
        """(a storage, its backup, the folder on the drive, the paper key)"""
        state, drive = storage(self.root / f"{name}-state"), self.root / f"{name}-drive"
        drive.mkdir()
        b = self.make(self.root / f"{name}-own", state)
        paper = b.create(str(drive), {})
        return state, b, drive / backup.FOLDER, backup.typed_key(paper)

    def put_back(self, name, repo, key, said=None, newest=True):
        """newest: whatever it lacks, as somebody can choose it. Else what a restore takes by itself."""
        new, store = storage(self.root / f"{name}-new", fill=False), self.opened(key, repo)
        done = [r for r in store.rows("snapshots") if r["tags"] != ["unchecked"]] if newest else []
        backup.restore(store, new, max(done, key=lambda r: r["time"])["id"] if done else None, spare=MIB, say=said.append if said is not None else lambda *_: None)
        return new

    def test_a_copy_that_was_cut_short_never_takes_the_place_of_the_database(self):
        """The drive takes 64 KiB and then no more, while the copy is made. From there to the restore on another PC."""
        for mode in ("delete", "wal"):
            with self.subTest(mode):
                state, b, repo, key = self.fresh("short-" + mode)
                with program(state / "hexgenie/memory/a.db", mode):
                    real, had = b.stage, resource.getrlimit(resource.RLIMIT_FSIZE)
                    def stage():
                        resource.setrlimit(resource.RLIMIT_FSIZE, (64 << 10, had[1]))
                        try:
                            return real()
                        finally:
                            resource.setrlimit(resource.RLIMIT_FSIZE, had)
                    with mock.patch.object(b, "stage", stage), contextlib.redirect_stdout(io.StringIO()):
                        b.back_up(str(repo))
                self.assertEqual((b.status()["result"], b.status()["databases_not_checked"]), ("partial", 1))
                self.assertEqual(rows_of(self.put_back("short-" + mode, repo, key) / "hexgenie/memory/a.db"), (100, 0), "the whole one was in the backup too")

    def test_a_piece_that_an_older_version_stored_does_not_take_its_place_either(self):
        state, b, repo, key = self.fresh("piece")
        with program(state / "hexgenie/memory/a.db", "delete"):
            pass
        real, said = b.stage, []
        def stage():
            bad = real(); os.truncate(b.staging / "db/hexgenie/memory/a.db", 64 << 10)
            return bad
        with mock.patch.object(b, "stage", stage):
            b.back_up(str(repo))
        self.assertEqual(rows_of(self.put_back("piece", repo, key, said) / "hexgenie/memory/a.db"), (100, 0)); self.assertIn("not whole", said[-1])

    def test_nothing_half_done_is_ever_in_a_copy(self):
        """Every way SQLite has of writing, by another program. It is copied whole as it was before the change, or it is a named gap."""
        state, b, repo, key = self.fresh("half")
        at, ways = state / "home/sam", [(m, "half") for m in ("delete", "persist", "memory", "wal")] + [("wal", "alone")]
        with contextlib.ExitStack() as all_, contextlib.redirect_stdout(io.StringIO()):
            for mode, act in ways:
                all_.enter_context(program(at / f"{mode}-{act}.db", mode, act))
            before = {p.name for p in at.iterdir()}
            b.back_up(str(repo))
            self.assertEqual({p.name for p in at.iterdir()}, before, "nothing is left beside them")
        gaps = safe.load(b.own / "gaps.json")["databases"]
        self.assertEqual(sorted(gaps), sorted(f"/home/sam/{m}-{a}.db" for m, a in ways if (m, a) != ("wal", "half")))
        found = [r for r in self.opened(key, repo).rows("ls", "latest", "--recursive") if r.get("type") == "file"]
        staged = sorted(os.path.basename(r["path"]) for r in found if "/staging/db/" in r["path"])
        self.assertEqual(staged, ["wal-half.db"])
        raw = {os.path.basename(r["path"]) for r in found if "/home/sam/" in r["path"] and "/staging/" not in r["path"]}
        self.assertLessEqual({f"{m}-{a}.db" for m, a in ways} | {"delete-half.db-journal"}, raw, "the files themselves are in the backup all the same")
        self.assertEqual(rows_of(self.put_back("half", repo, key) / "home/sam/wal-half.db"), (100, 0))

    def test_every_quiet_database_is_copied(self):
        """Open or not, after a crash too. A program that waits for its turn gets it."""
        state, b, repo, key = self.fresh("quiet")
        at = state / "home/sam"
        with program(at / "crash.db", "wal", "crash"), program(at / "closed.db", "wal"), program(at / "plain.db", "delete"):
            pass
        self.assertTrue((at / "crash.db-wal").exists()); self.assertFalse((at / "closed.db-wal").exists())
        with program(at / "open.db", "wal"), program(at / "open2.db", "persist"):
            self.assertFalse(b.stage())
            for name in ("crash", "closed", "plain", "open", "open2"):
                self.assertEqual(rows_of(b.staging / f"db/home/sam/{name}.db"), (100, 0), name)
        self.assertEqual({p.name for p in b.staging.parent.iterdir()}, {"staging"})

    def test_a_copy_ends_when_the_drive_fills_up_or_it_takes_too_long(self):
        state, b, repo, key = self.fresh("ends")
        with program(state / "home/sam/a.db", "delete", "half"):
            for why, change in (("no room", mock.patch.object(backup, "free", mock.Mock(side_effect=[10**12, *[0] * 99]))), ("too long", mock.patch.object(backup, "COPY_MOST", 0.5))):
                with self.subTest(why), change, contextlib.redirect_stdout(io.StringIO()):
                    begun = time.monotonic(); (_, said), = b.stage()
                    self.assertIn(why, said); self.assertLess(time.monotonic() - begun, 5); self.assertEqual({p.name for p in b.staging.parent.iterdir()}, {"staging"})
        self.assertEqual([p for p in Path("/proc").glob("[0-9]*/cmdline") if backup.__file__.encode() + b"\0copy" in self.said_by(p)], [], "its helper is gone")

    def said_by(self, path):
        try:
            return path.read_bytes()
        except OSError:
            return b""

    def test_a_backup_that_was_not_read_back_is_never_the_one_to_put_back(self):
        """It is cut after every step, as when the drive is pulled out: from then on nothing on it answers."""
        _, b, repo, key = self.fresh("mark")
        good, n = b.back_up(str(repo)), 0
        while True:
            n += 1
            real, left, checked = backup.Store.run, [n], []
            def run(store, *a, **k):
                if left[0] <= 0:
                    raise backup.Trouble("The backup drive was taken out.")
                got = real(store, *a, **k); left[0] -= 1
                checked.append(a)
                return got
            with mock.patch.object(backup.Store, "run", run):
                try:
                    done = b.back_up(str(repo))
                except backup.Trouble:
                    done = None
            newest = self.opened(key, repo).snapshots()[0]
            if any("restore" in a for a in checked):
                if newest["id"] != good:
                    good = newest["id"]
            self.assertEqual(newest["id"], good, f"step {n}: {checked[-1][:2]}")
            if done and not left[0] <= 0:
                break
        self.assertGreater(n, 6)
        self.assertEqual({tuple(r["tags"]) for r in self.opened(key, repo).rows("snapshots")}, {("troll",)}, "what was cut is taken off the list by the next one")
        with mock.patch.object(backup.Path, "read_bytes", side_effect=OSError(5, "x")), self.assertRaises((OSError, backup.Trouble)):
            b.back_up(str(repo))                          # the small file cannot be read here
        self.assertEqual(self.opened(key, repo).snapshots()[0]["id"], good if done is None else done)
        self.assertTrue((self.put_back("mark", repo, key) / "home/sam/secret.txt").exists())

    def rescued(self, name, repo, key, *typed):
        """The rescue screen with the real restic, and somebody who types. (what it said, the new storage)"""
        rescue, new, out, typed = safe.part("troll-rescue"), storage(self.root / f"{name}-rescued", fill=False), io.StringIO(), iter(typed)
        with mock.patch.multiple(rescue, DRIVE=str(Path(repo).parent), other_drive=lambda *a: {"uuid": "x"}, files=lambda dev, write=False: contextlib.nullcontext(new)), \
             mock.patch.multiple(rescue.backup, mounted=lambda *a, **k: contextlib.nullcontext(), Store=lambda *a: backup.Store(*a, RESTIC)), \
             mock.patch.object(rescue.getpass, "getpass", lambda q: key), mock.patch("builtins.input", lambda q="": next(typed)), contextlib.redirect_stdout(out):
            rescue.put_back_from("/dev/x")
        self.assertEqual(list(typed), [], "it asked for less")
        return out.getvalue(), new

    def test_rescue_puts_back_the_last_whole_one_unless_somebody_asks_for_another(self):
        """A good backup, and then one while a program with its journal in memory was half way: only the raw file is in that, with half a change."""
        state, b, repo, key = self.fresh("offer")
        with program(state / "home/sam/a.db", "memory"):
            pass
        time.sleep(0.1); good = b.back_up(str(repo)); self.assertEqual(b.status()["result"], "ok")
        with program(state / "home/sam/a.db", "memory", "half"), contextlib.redirect_stdout(io.StringIO()):
            gaps = b.back_up(str(repo))
        self.assertEqual(b.status()["result"], "partial")
        said, new = self.rescued("offer", repo, key, "1")
        self.assertEqual(rows_of(new / "home/sam/a.db"), (100, 0), said)
        self.assertIn("newest without a known gap", said); self.assertRegex(said, r"\n  2  Show the backups in which something is missing"); self.assertNotIn("SOMETHING", said)
        self.assertEqual(rows_of(self.put_back("offer", repo, key, newest=False) / "home/sam/a.db"), (100, 0), "nobody chose, so the whole one")
        said, new = self.rescued("offer2", repo, key, "2", "1")
        self.assertIn("SOMETHING IS MISSING", said); self.assertIn("half done", said); self.assertNotIn("Everything from the backup of", said)
        self.assertTrue((new / "home/sam/secret.txt").exists()); self.assertNotEqual(rows_of(new / "home/sam/a.db"), (100, 0), "this one had the raw file only")
        self.assertEqual({r["id"]: r["tags"] for r in self.opened(key, repo).rows("snapshots")}, {good: ["troll"], gaps: ["partial"]})

    def test_only_backups_with_gaps(self):
        state, b, repo, key = self.fresh("onlygaps")
        with program(state / "home/sam/a.db", "delete", "half"), contextlib.redirect_stdout(io.StringIO()):
            b.back_up(str(repo))
        with self.assertRaisesRegex(backup.Trouble, "Choose one of them yourself"):
            self.put_back("onlygaps", repo, key, newest=False)
        said, new = self.rescued("onlygaps", repo, key, "0")
        self.assertEqual(list((new / "home").iterdir()), [])
        shutil.rmtree(new); said, new = self.rescued("onlygaps", repo, key, "1")
        self.assertIn("There is no complete backup in that place", said); self.assertTrue((new / "home/sam/secret.txt").exists())

    def test_many_with_gaps_never_push_out_the_last_whole_one(self):
        _, b, repo, key = self.fresh("push")
        store, one = b.store(str(repo)), self.root / "push-file"
        one.write_text("x")
        for day in range(1, 15):                          # 2 November 2026 is a Monday. The one before it is there because restic never lets go of the oldest
            store.run("backup", "--tag", getattr(backup, "PARTIAL", "troll") if day > 2 else "troll", "--time", f"2026-11-{day:02} 12:00:00", one)
        b.tidy(store)
        left = {r["time"][:10]: r["tags"][0] for r in store.rows("snapshots")}
        self.assertEqual(left.get("2026-11-02"), "troll", left); self.assertEqual(len(left), 10, "the two whole ones, the last seven days of the others, and their oldest")

    def test_a_copy_whose_folder_is_gone_does_not_stop_the_rest(self):
        """Moved away between the copy and the backup of the files, and what may stand there instead."""
        outside = self.root / "outside"; outside.mkdir()
        for name, instead in (("gone", lambda at: None), ("link", lambda at: at.symlink_to(outside)), ("file", lambda at: at.write_text("x")), ("folder", lambda at: (at / "a.db").mkdir(parents=True))):
            with self.subTest(name):
                state, b, repo, key = self.fresh("homeless-" + name)
                for p in ("home/sam/project/a.db", "home/sam/stays.db"):
                    with program(state / p, "delete"):
                        pass
                time.sleep(0.1); real, said = b.stage, []
                def stage():
                    bad = real(); shutil.rmtree(state / "home/sam/project"); instead(state / "home/sam/project")
                    return bad
                with mock.patch.object(b, "stage", stage):
                    b.back_up(str(repo))
                new = self.put_back("homeless-" + name, repo, key, said)
                self.assertEqual((rows_of(new / "home/sam/stays.db"), (new / "home/sam/secret.txt").read_text()), ((100, 0), "a private sentence"))
                kept, = new.glob("databases-from-backup-*")
                self.assertEqual((rows_of(kept / "home/sam/project/a.db"), stat.S_IMODE(kept.stat().st_mode)), ((100, 0), 0o700)); self.assertIn(kept.name, said[-1])
                self.assertEqual(list(outside.iterdir()), [], "the link was followed")

    def test_a_cut_inside_the_last_step(self):
        """restic makes the entry with the new tag and then removes the old one. The power goes while it does, and in between the two."""
        _, b, repo, key = self.fresh("cut-tag")
        b.back_up(str(repo)); real = backup.subprocess.Popen
        entries = lambda: {p.name: p.read_bytes() for p in (repo / "snapshots").iterdir()}
        for between in (False, True):
            old = {r["id"] for r in self.opened(key, repo).snapshots()}
            def popen(argv, **kw):
                before = entries() if "tag" in argv else None
                p = real(argv, **kw)
                if before is not None:
                    if between:                               # as it lies there then: the new entry, and the old one too
                        p.wait()
                        for name in before.keys() - entries().keys():
                            (repo / "snapshots" / name).write_bytes(before[name])
                    while p.poll() is None and entries().keys() == before.keys():
                        time.sleep(0.001)
                    p.kill(); p.wait(); p.returncode = -9
                return p
            with mock.patch.object(backup.subprocess, "Popen", popen), self.assertRaises(backup.Trouble):
                b.back_up(str(repo))
            rows = self.opened(key, repo).rows("--no-lock", "snapshots")
            if between:
                self.assertEqual(sorted(r["tags"][0] for r in rows if r["id"] not in old), ["troll", "unchecked"])
            self.assertTrue((self.put_back(f"cut-tag{between}", repo, key, newest=False) / "home/sam/secret.txt").exists())
            last = b.back_up(str(repo)); rows = self.opened(key, repo).rows("snapshots")
            self.assertEqual({r["tags"][0] for r in rows}, {"troll"}); self.assertIn(last, {r["id"] for r in rows})

    def test_nobody_else_can_read_a_copy_on_its_way_or_its_name(self):
        """Not where root's own one lies before it is moved in, and not in the list of what is running."""
        state, b, repo, key = self.fresh("private")
        with program(state / "home/sam/a-private-name.db", "delete"):
            pass
        time.sleep(0.1); ran, moved, popen, rename = [], [], backup.subprocess.Popen, os.rename
        def look(a, b_):
            moved.append(stat.S_IMODE(os.stat(os.path.dirname(a)).st_mode)); rename(a, b_)
        with mock.patch.object(backup.subprocess, "Popen", lambda argv, **kw: ran.append(argv) or popen(argv, **kw)), mock.patch.object(backup.os, "rename", look):
            self.assertFalse(b.stage())
        with self.subTest("where it lies"):
            self.assertEqual(moved, [0o700])
        with self.subTest("its name"):
            self.assertEqual(len(ran), 1); self.assertNotIn("a-private-name", str(ran))

    def test_a_very_long_list_is_read_to_its_end(self):
        _, b, repo, key = self.fresh("long")
        real = b.stage
        def stage():
            bad = real(); (b.staging / "db/x").mkdir(parents=True)
            for n in range(14000):
                (b.staging / f"db/x/{n:05}{'x' * 230}").touch()
            return bad
        with mock.patch.object(b, "stage", stage):
            snap = b.back_up(str(repo))
        rows = self.opened(key, repo).rows("ls", snap, "--recursive")
        self.assertGreater(sum(len(json.dumps(r)) for r in rows if "/staging/" in r.get("path", "")), 8 << 20)
        self.assertEqual((self.opened(key, repo).snapshots()[0]["id"], b.status()["result"]), (snap, "ok"))

    def test_two_names_that_look_the_same_in_the_list(self):
        """No UTF-8, the same length and the same size. One of them is not in the backup."""
        for n, (one, two) in enumerate(((b"a\xff.db", b"a\xff\xff.db"), (b"a\xfe.db", b"a\xff.db"))):
            state, b, repo, key = self.fresh(f"same{n}")
            for name in (one, two):
                with contextlib.closing(sqlite3.connect(os.fsencode(state) + b"/home/sam/" + name)) as db:
                    db.execute("CREATE TABLE t(n)")
            time.sleep(0.2); b.back_up(str(repo)); self.assertEqual(b.status()["result"], "ok")
            real = backup.subprocess.Popen
            left_out = lambda argv, **kw: real([*argv, *(("--exclude", b"*/staging/db/home/sam/" + one) if "backup" in argv else ())], **kw)
            with mock.patch.object(backup.subprocess, "Popen", left_out), contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(backup.Trouble, "1 of the 3"):
                b.back_up(str(repo))

    def test_the_owners_own_rights_behind_the_walls_of_the_service(self):
        """Files of three accounts, everything but the service's own folders read-only, and only the unit's own rights."""
        if not all(p.stat().st_mode & 0o001 for p in LIB.parents):       # the copy is made by a program that runs as another account
            self.skipTest("other accounts cannot read the folder these files are in: run it from another one")
        text = (HERE / "overlay/etc/systemd/system/troll-backup.service").read_text()
        caps = re.search(r"(?m)^CapabilityBoundingSet=(.*)$", text)[1].split()
        self.in_a_space_of_its_own("other-accounts", then=["setpriv", "--no-new-privs", "--inh-caps=-all", "--bounding-set=-all," + ",".join("+" + c.removeprefix("CAP_").lower() for c in caps)])

    def test_on_a_real_overlay_like_the_one_on_the_pc(self):
        """/var is an overlay with its two layers on different drives. Back up, lose the storage, put it back, compare."""
        self.in_a_space_of_its_own("on-an-overlay")

    def in_a_space_of_its_own(self, word, then=()):
        r = subprocess.run(["unshare", "-Urm", "--map-auto", "--", *then, sys.executable, "-B", __file__, word, str(self.root / word)], capture_output=True, text=True, timeout=600)
        if "Operation not permitted" in r.stderr and "unshare" in r.stderr:
            self.skipTest("no user namespaces here")
        self.assertEqual((r.returncode, r.stdout.strip().splitlines()[-1:]), (0, [word + ": ok"]), r.stdout + r.stderr)

    def test_full_drives(self):
        """On real, small file systems in memory: the backup drive fills up, and the new PC is too small."""
        self.in_a_space_of_its_own("full-drives")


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
    assert b.status()["last_stored"] == good["last_stored"] and not b.staging.exists()
    assert len(b.store(repo).snapshots()) == 1
    (state / "home/sam/huge").unlink()
    b.back_up(str(repo))                              # the space it had taken comes back
    # A new PC with room for everything once: 25 MiB of a database, and as much again for its checked copy.
    with contextlib.closing(sqlite3.connect(state / "home/sam/big.db")) as db:
        db.execute("CREATE TABLE t(half INTEGER, b BLOB)"); db.executemany("INSERT INTO t VALUES (0, zeroblob(1000000))", [()] * 25); db.commit()
    time.sleep(0.2); b.back_up(str(repo)); assert b.status()["result"] == "ok"
    once = root / "once"; once.mkdir()
    subprocess.run(["mount", "-t", "tmpfs", "-o", "size=66m", "tmpfs", once], check=True)
    storage(once / "s", fill=False)
    backup.restore(b.store(repo), once / "s", spare=MIB, say=lambda *_: None)
    assert rows_of(once / "s/home/sam/big.db") == (25, 0)
    tiny = root / "tiny"; tiny.mkdir()
    subprocess.run(["mount", "-t", "tmpfs", "-o", "size=4m", "tmpfs", tiny], check=True)
    storage(tiny / "s", fill=False)
    try:
        backup.restore(b.store(repo), tiny / "s", spare=MIB, say=lambda *_: None)
        raise SystemExit("restored to a drive that is too small")
    except backup.Trouble as exc:
        assert "enough free space" in str(exc), exc
    assert sorted(p.name for p in (tiny / "s").iterdir()) == ["hexgenie", "home", "system"]
    # This PC's own drive really fills up while a copy is made, because something else took the room after it was counted.
    tight = root / "tight"; tight.mkdir()
    subprocess.run(["mount", "-t", "tmpfs", "-o", "size=30m", "tmpfs", tight], check=True)
    state = storage(tight / "s"); at = "home/sam/a.db"
    with contextlib.closing(sqlite3.connect(state / at)) as db:
        db.execute("CREATE TABLE t(half INTEGER, b BLOB)"); db.executemany("INSERT INTO t VALUES (0, zeroblob(1000000))", [()] * 15); db.commit()
    time.sleep(0.2)
    b = Real.make(root / "tight-own", state); (root / "tight-drive").mkdir(); b.create(str(root / "tight-drive"), {}); repo = root / "tight-drive" / backup.FOLDER
    real = b.stage
    def stage():
        with mock.patch.object(backup, "free", lambda path: 10**12):
            return real()
    b.stage = stage
    with contextlib.redirect_stdout(io.StringIO()):
        b.back_up(str(repo))
    assert b.status()["databases_not_checked"] == 1 and not b.staging.exists(), b.status()
    backup.restore(b.store(repo), storage(root / "tight-new", fill=False), b.store(repo).snapshots(backup.PARTIAL)[0]["id"], spare=MIB, say=lambda *_: None)
    assert rows_of(root / "tight-new" / at) == (15, 0), "a piece took the place of the whole one"
    print("full-drives: ok")


def other_accounts(root):
    """As root, but only with the rights of the unit, and a mount of its own like ProtectSystem=strict makes."""
    root = Path(root); root.mkdir(); os.chmod(root, 0o755)
    for p in root.parents:
        if os.access(p, os.W_OK) and p.stat().st_uid == 0:
            os.chmod(p, p.stat().st_mode | 0o011)
    os.umask(0o077)
    state, own = root / "state", root / "own"; own.mkdir(); state.mkdir(mode=0o755)
    os.chmod(state, 0o755); storage(state)
    for p in ("home", "system", "system/var", "system/var/upper", "system/var/upper/lib"):
        os.chmod(state / p, 0o755)
    sam, core = 1000, 5001
    def as_(uid, code, *args):
        """What a program of that account does."""
        r = subprocess.run([sys.executable, "-c", code, *map(str, args)], user=uid, group=uid, extra_groups=[], capture_output=True, text=True, input="\n")
        assert r.returncode in (0, -9), r.stderr
        return r.stdout
    for base, dirs, files in os.walk(state / "home/sam"):
        for p in (base, *(os.path.join(base, f) for f in files)):
            os.chown(p, sam, sam, follow_symlinks=False)
    for base, _, _ in os.walk(state / "hexgenie"):
        os.chown(base, core, core)
    as_(sam, PROGRAM, state / "home/sam/closed.db", "wal", "open"); as_(sam, PROGRAM, state / "home/sam/crash.db", "wal", "crash")
    as_(core, PROGRAM, state / "hexgenie/memory/core.db", "wal", "crash"); as_(0, PROGRAM, state / "system/var/upper/lib/root.db", "delete", "open")
    as_(0, PROGRAM, state / "home/sam/of-root.db", "delete", "open"); os.chmod(state / "home/sam/of-root.db", 0o644)
    as_(core, PROGRAM, state / "hexgenie/memory/moved.db", "delete", "open"); os.rename(state / "hexgenie/memory/moved.db", state / "home/sam/of-the-core.db")
    (state / "backup").mkdir(mode=0o711); os.chmod(state / "backup", 0o711)
    b = Real.make(own, state)
    drive = root / "drive"; drive.mkdir(); b.create(str(drive), {}); repo = str(drive / backup.FOLDER)
    kept = root / "kept"; kept.mkdir()
    for how in (["--bind", state / "backup", kept], ["--bind", state, state], ["-o", "remount,bind,ro", state], ["--bind", kept, state / "backup"]):
        subprocess.run(["mount", *how], check=True)
    try:
        look_at_accounts(root, state, b, repo, sam, core)
    finally:                                               # so that who ran this can remove it
        for place in (state / "backup", state):
            subprocess.run(["umount", place], stderr=subprocess.DEVNULL)
        for base, dirs, files in os.walk(root):
            for p in (base, *(os.path.join(base, f) for f in files)):
                os.chown(p, 0, 0, follow_symlinks=False)
    print("other-accounts: ok")


def look_at_accounts(root, state, b, repo, sam, core):
    try:
        (state / "home/sam/x").touch(); raise SystemExit("no walls")
    except OSError:
        pass
    beside = sorted(p.name for d in ("home/sam", "hexgenie/memory", "system/var/upper/lib") for p in (state / d).iterdir())
    seen, real = {}, b.read_back
    def look(*a):
        for p in (b.staging / "db").rglob("*.db"):
            st = p.stat(); seen[p.name] = st.st_uid, stat.S_IMODE(st.st_mode), rows_of(p)
        assert [p.name for p in b.staging.parent.iterdir()] == ["staging"]
        real(*a)
    b.read_back = look
    with contextlib.redirect_stdout(io.StringIO()):
        b.back_up(repo)
    assert safe.load(b.own / "gaps.json")["databases"] == ["/home/sam/of-the-core.db"], (safe.load(b.own / "gaps.json"), seen)
    whole = (100, 0)
    assert {k: (v[0], v[2]) for k, v in seen.items()} == {"closed.db": (sam, whole), "crash.db": (sam, whole), "core.db": (core, whole), "root.db": (0, whole), "of-root.db": (0, whole)}, seen
    assert beside == sorted(p.name for d in ("home/sam", "hexgenie/memory", "system/var/upper/lib") for p in (state / d).iterdir()), "something was left beside them"
    # Sam puts a link to the core's database in place of a file of root, right after it was looked at. What copies has only Sam's rights.
    shelf, was = root / "shelf", backup.whose
    subprocess.run(["umount", state / "backup"], check=True); subprocess.run(["umount", state], check=True)
    def whose(place, path):
        who = was(place, path)
        if path.name == "of-root.db":
            os.rename(path, shelf); os.symlink(state / "hexgenie/memory/core.db", path)
        return who
    backup.whose, src = whose, state / "home/sam/of-root.db"
    real_lstat = os.lstat
    backup.os.lstat = lambda p, **k: real_lstat(shelf if str(p) == str(src) and shelf.exists() else p, **k)
    b.staging.mkdir(parents=True, exist_ok=True)
    why = b.copy("home", src, time.monotonic() + 60)
    assert why and not list(b.staging.rglob("*.db")), "Sam would get the core's data back from a backup"


def on_an_overlay(root):
    root = Path(root); root.mkdir()
    def drive(name):
        at = root / name; at.mkdir()
        subprocess.run(["mount", "-t", "tmpfs", "tmpfs", at], check=True)
        return at
    def over(state):
        """What the initramfs does (hexgenie-state)."""
        subprocess.run(["mount", "-t", "overlay", "overlay", "-o", f"userxattr,lowerdir={lower},upperdir={state}/system/var/upper,workdir={state}/system/var/work", var], check=True)
    def database(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, isolation_level=None)
        db.execute("PRAGMA journal_mode=WAL"); db.execute("CREATE TABLE t(n INTEGER)"); db.execute("INSERT INTO t VALUES (7)")
        return db                                          # open and in use, with the row in the -wal file only
    lower, var, state = drive("system"), root / "var", storage(drive("storage"))
    var.mkdir(); (lower / "lib/debian").mkdir(parents=True); (lower / "lib/debian/of-the-system").write_text("system")
    over(state)
    own = var / "lib/troll-os/backup"; own.mkdir(parents=True); (own / "f").touch()
    assert os.stat(own).st_dev != os.stat(own / "f").st_dev, "this overlay does not have the trap, so the test says nothing"
    (own / "f").unlink()
    held = {p: database(at / p) for at, p in ((state, "hexgenie/memory/live.db"), (state, "home/sam/notes.sqlite"), (state / "system/var/upper", "lib/app/app.db"))}
    (var / "lib/debian/changed").write_text("by the person")
    time.sleep(0.2)
    b = backup.Backup(state, own, RESTIC, busy=lambda: None, spare=MIB)
    b.live = {"system/var/upper": var}
    paper = b.create(str(drive("backup")), {}); repo = root / "backup" / backup.FOLDER
    # A program that opened its database below /var, and is half way. Its locks are not seen by who comes through the storage.
    with program(var / "lib/app/half.db", "memory", "half"), contextlib.redirect_stdout(io.StringIO()):
        b.stage()
        found = rows_of(b.staging / "db/system/var/upper/lib/app/half.db") if (b.staging / "db/system/var/upper/lib/app/half.db").exists() else None
        assert found in (None, (100, 0)), f"half a change is in the copy: {found}"
    (var / "lib/app/half.db").unlink()
    b.back_up(str(repo)); b.back_up(str(repo))
    row = b.status()
    assert (row["result"], row["skipped"], row["databases_not_checked"]) == ("ok", 0, 0) and row["last_complete"], row
    want = tree(state)
    for db in held.values():
        db.close()
    subprocess.run(["umount", var], check=True); subprocess.run(["umount", state], check=True)      # the drive with all of it is lost
    new = storage(drive("new-storage"), fill=False)
    backup.restore(backup.Store(repo, backup.typed_key(paper), root / "work", RESTIC), new, spare=MIB, say=lambda *_: None)
    have = tree(new)
    for p in ("hexgenie/memory/live.db", "home/sam/notes.sqlite", "system/var/upper/lib/app/app.db"):
        with contextlib.closing(sqlite3.connect(new / p)) as db:
            assert db.execute("SELECT n FROM t").fetchall() == [(7,)], p
        assert not (new / (p + "-wal")).exists()
    same = lambda rows: {k: v for k, v in rows.items() if k.startswith(("home/", "hexgenie/", "system/var/upper/lib/debian")) and ".db" not in k and ".sqlite" not in k
                         and not k.startswith(("home/sam/.cache", "home/sam/.local/share/Trash", "hexgenie/STOP")) and not k.endswith(".gguf")}
    assert same(have) == same(want) and len(same(want)) > 10, (same(have), same(want))
    over(new)
    assert (var / "lib/debian/of-the-system").read_text() + (var / "lib/debian/changed").read_text() == "systemby the person"
    print("on-an-overlay: ok")


class Unexpected(unittest.TestCase):
    """An error nobody thought of: plain words for the owner, and what it was in the system log, without anything secret."""
    def test_it_is_in_the_log_and_the_owner_hears_of_it(self):
        with tempfile.TemporaryDirectory(prefix="hx-lane-s-", dir=HOME) as t:
            b = backup.Backup(t, Path(t, "own"), busy=lambda: None)
            safe.save(b.own / "config.json", {"uuid": "x", "name": "n"})
            for exc, words in ((FileNotFoundError(2, "No such file", "/home/sam/KEY-ON-PAPER"), "2 No such file or directory"), (KeyError("name"), "name"), (ValueError("KEY-ON-PAPER"), "left out"), (TypeError("KEY-ON-PAPER"), "left out")):
                with self.subTest(type(exc).__name__), mock.patch("syslog.syslog") as log, mock.patch.object(safe, "NOTICES", Path(t, "notices")), \
                        mock.patch.object(safe, "note", create=True), mock.patch.object(backup, "mounted", side_effect=exc), contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertIs(b.attempt(["backup"]), False)
                    with mock.patch.object(backup, "locked", side_effect=exc):
                        self.assertEqual(backup.main(["newkey"]), 1)
                    self.assertEqual(b.status()["result"], "The backup stopped with an error.")
                    self.assertEqual(json.loads(out.getvalue().splitlines()[-1])["why"], f"The backup stopped with an error ({type(exc).__name__}).")
                    said = [c.args[-1] for c in log.call_args_list]; self.assertEqual(len(said), 2)
                    for line, place in zip(said, ("attempt", "main")):
                        self.assertIn(type(exc).__name__ + ": ", line); self.assertIn(words, line); self.assertRegex(line, rf"troll-backup\.py:\d+ {place}")
                    self.assertNotIn("KEY-ON-PAPER", "".join(said) + out.getvalue())


class Cut(Exception):
    """The power goes."""


class Interrupted(unittest.TestCase):
    """A restore that is cut after any rename, on the way in and on the way back. No restic needed: the copy is made by hand."""
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="hx-lane-s-", dir=HOME); self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def ready(self, name):
        """A storage with the old files."""
        state = self.dir / name
        storage(state, fill=False)
        for p in backup.PARTS:
            (state / p / "who").write_text("old " + p)
        return state

    class Store:
        """restic's side of it: the files of the backup, one named after each part."""
        def snapshots(self, *tags):
            return [{"id": "1", "short_id": "1", "time": "2027", "paths": ["/state/home", "/own/backup/staging"]}]

        def rows(self, *a):
            return [{"total_size": 1}]

        def run(self, *a, **k):
            to = Path(a[a.index("--target") + 1])
            to.mkdir()
            for p in backup.PARTS if to.name == "all" else ():
                (to / p).mkdir(parents=True); (to / p / "who").write_text("new " + p)

    def who(self, state):
        return {(state / p / "who").read_text().split()[0] for p in backup.PARTS}

    def cut_after(self, n, fn):
        """fn(), with the power gone right after the n-th rename. False: it was over before that."""
        real, left = os.rename, [n]
        def rename(a, b):
            real(a, b)
            left[0] -= 1
            if not left[0]:
                raise Cut
        with mock.patch.object(backup.os, "rename", rename):
            try:
                fn()
            except Cut:
                return True
        return False

    def start(self, state):
        return lambda: backup.restore(self.Store(), str(state), replace=True, spare=0, say=lambda *_: None)

    def test_a_cut_after_every_rename_can_be_finished_or_undone(self):
        for undo, want in ((False, "new"), (True, "old")):
            n = 0
            while True:
                n += 1
                state = self.ready(f"{want}{n}")
                was_cut = self.cut_after(n, self.start(state))
                self.assertEqual((state / "restore.json").exists(), was_cut, f"cut after rename {n}: nothing says so")
                if not was_cut:
                    break
                again = 0
                while True:                              # and the finishing is cut too, at each of its own renames
                    again += 1
                    if not self.cut_after(1, lambda: backup.finish_restore(str(state), undo)):
                        break
                    self.assertIsNotNone(backup.pending(state))
                self.assertEqual(self.who(state), {want}, (n, again))
                self.assertIsNone(backup.pending(state))
                self.assertFalse((state / "restore.part").exists())
                self.assertEqual([list((state / "system" / d / "work").iterdir()) for d in ("etc", "var")], [[], []])
                kept = {p.read_text().split()[0] for p in state.glob("before-restore-*/**/who")}
                self.assertEqual(kept, {"old"} if want == "new" else set(), "what was there is never deleted")
            self.assertEqual(n, 2 * len(backup.PARTS) + 1)

    def test_changing_ones_mind_half_way(self):
        for n in range(1, 9):
            state = self.ready(f"mind{n}")
            self.assertTrue(self.cut_after(n, self.start(state)))
            self.cut_after(1, lambda: backup.finish_restore(str(state), True))
            self.cut_after(1, lambda: backup.finish_restore(str(state), False))
            backup.finish_restore(str(state), True)
            self.assertEqual(self.who(state), {"old"})

    def test_an_empty_folder_a_start_made_in_between_is_kept_apart(self):
        state = self.ready("between")
        self.cut_after(1, self.start(state))
        (state / "home").mkdir(); (state / "home/who").write_text("third")
        backup.finish_restore(str(state))
        self.assertEqual(self.who(state), {"new"})
        self.assertEqual(sorted(p.read_text().split()[0] for p in state.glob("before-restore-*/**/who")), ["old"] * 4 + ["third"])

    def test_the_note_is_on_the_drive_before_the_first_rename_and_goes_last(self):
        state, order = self.ready("order"), []
        (state / "system/etc/upper/machine-id").unlink()
        for name in ("fsync", "rename", "replace", "unlink", "sync"):
            real = getattr(os, name)
            def watch(*a, real=real, name=name, **k):
                order.append((name, "restore.json" in str(a), (state / "restore.json").exists()))
                return real(*a, **k)
            p = mock.patch.object(backup.os, name, watch); p.start(); self.addCleanup(p.stop)
        self.start(state)()
        first = next(i for i, r in enumerate(order) if r[0] == "rename")
        self.assertIn(("replace", True, False), order[:first])
        self.assertEqual(order[first - 1][0], "fsync")
        self.assertTrue(any(r[0] == "sync" for r in order[:order.index(("replace", True, False))]), "the restored files are on the drive before the note")
        self.assertTrue(all(r[2] for r in order if r[0] == "rename"))

    def test_nothing_else_starts_while_one_is_waiting(self):
        state = self.ready("waiting")
        self.cut_after(3, self.start(state))
        with self.assertRaisesRegex(backup.Trouble, "cut short"):
            backup.restore(None, str(state), replace=True)
        for bad in ("[]", '{"aside": "../../etc"}', '{"aside": "home"}', ""):
            (state / backup.JOURNAL).write_text(bad)
            with self.assertRaisesRegex(backup.Trouble, "damaged"):
                backup.finish_restore(str(state))
        self.assertIsNone(backup.pending(self.dir))


def copied(src, dst):
    """The copy, by the program that makes it (Backup.copy starts it)."""
    return subprocess.run([sys.executable, "-IB", backup.__file__, "copy"], input=json.dumps([str(src), str(dst), 1 << 30]).encode(), stdout=subprocess.DEVNULL).returncode == 0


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
            good = sum(copied(src, self.dir / f"copy{n}.db") for n in range(5))
        finally:
            go.set(); t.join()
        self.assertGreater(good, 0)
        for copy in self.dir.glob("copy*.db"):
            with contextlib.closing(sqlite3.connect(copy)) as db:
                rows, total = db.execute("SELECT count(*), sum(b) FROM t").fetchone()
                self.assertEqual((rows % 2, total), (0, 0))
        self.assertEqual({p.suffix for p in self.dir.glob("copy*")}, {".db"})

    def test_one_that_is_written_to_all_the_time_can_be_copied(self):
        """As the AI core writes: a -wal, and never a moment of silence."""
        src, go, wrote = self.dir / "always.db", threading.Event(), [0]
        with contextlib.closing(sqlite3.connect(src)) as db:
            db.execute("PRAGMA journal_mode=WAL"); db.execute("CREATE TABLE t(a INTEGER, b BLOB)"); db.executemany("INSERT INTO t VALUES (1, randomblob(4000))", [()] * 5000); db.commit()
        def write():
            with contextlib.closing(sqlite3.connect(src, isolation_level=None)) as db:
                db.execute("PRAGMA synchronous=OFF")
                while not go.is_set():
                    db.execute("BEGIN"); db.execute("INSERT INTO t VALUES (0, randomblob(400))"); db.execute("INSERT INTO t VALUES (0, randomblob(400))"); db.execute("COMMIT")
                    wrote[0] += 1; time.sleep(0.004)
        t = threading.Thread(target=write); t.start()
        try:
            time.sleep(0.5)
            for n in range(8):
                before = wrote[0]
                self.assertTrue(copied(src, self.dir / f"copy{n}.db"), f"copy {n}")
                with contextlib.closing(sqlite3.connect(self.dir / f"copy{n}.db")) as db:
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                    old, new = (db.execute("SELECT count(*) FROM t WHERE a=?", (a,)).fetchone()[0] for a in (1, 0))
                    self.assertEqual((old, new % 2), (5000, 0)); self.assertGreaterEqual(new, 2 * before, "what was finished before is in it")
        finally:
            go.set(); t.join()

    def test_a_folder_that_a_group_may_write_to(self):
        """The group of the account alone is no second account. With somebody else in it, it is."""
        import grp, pwd
        me, place = pwd.getpwuid(os.getuid()), self.dir / "shared"
        place.mkdir(); (place / "a.db").touch(); os.chown(place, me.pw_uid, me.pw_gid); place.chmod(0o775)
        who, other = lambda: backup.whose(str(self.dir), place / "a.db"), pwd.struct_passwd(("anna", "x", 4711, 4711, "", "/", "/bin/sh"))
        users = pwd.getpwall()
        self.assertEqual(who()[0], me.pw_uid)
        with mock.patch.object(pwd, "getpwall", lambda: [*users, other]):
            self.assertEqual(who()[0], me.pw_uid)
            with mock.patch.object(grp, "getgrgid", lambda gid: grp.struct_group(("g", "x", gid, ["anna"]))):
                self.assertIsNone(who())
        with mock.patch.object(pwd, "getpwall", lambda: [*users, pwd.struct_passwd(("anna", "x", 4711, me.pw_gid, "", "/", "/bin/sh"))]):
            self.assertIsNone(who())
            place.chmod(0o755); self.assertEqual(who()[0], me.pw_uid)

    def test_what_is_not_a_good_database_is_not_called_one(self):
        good = self.dir / "a.db"
        with contextlib.closing(sqlite3.connect(good)) as db:
            db.execute("CREATE TABLE t(x)"); db.executemany("INSERT INTO t VALUES (?)", [("x" * 500,)] * 200); db.commit()
        raw = bytearray(good.read_bytes()); raw[4096:8192] = b"\xff" * 4096
        (self.dir / "b.db").write_bytes(raw)
        (self.dir / "c.db").write_text("just text"); (self.dir / "d.db").symlink_to("a.db"); os.mkfifo(self.dir / "e.db")
        time.sleep(0.1)
        self.assertEqual(sorted(p.name for p in backup.databases(self.dir)), ["a.db", "b.db"])
        self.assertTrue(copied(good, self.dir / "x.db"))
        self.assertFalse(copied(self.dir / "b.db", self.dir / "y.db"))

    def test_an_order_only_its_own_program_knows_is_not_damage(self):
        """Every WebKit window, Trollie's own too, keeps such a database (IDBKEY). It made every backup one with a gap."""
        src = self.dir / "IndexedDB.sqlite3"
        with contextlib.closing(sqlite3.connect(src)) as db:
            db.create_collation("IDBKEY", lambda a, b: (a < b) - (a > b))         # backwards, so a plain compare finds it wrong
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE r(k TEXT COLLATE IDBKEY NOT NULL, v, id INTEGER PRIMARY KEY)"); db.execute("CREATE UNIQUE INDEX i ON r(k)")
            db.execute("CREATE TABLE w(k TEXT COLLATE IDBKEY PRIMARY KEY, v) WITHOUT ROWID")
            for t in "rw":
                db.executemany(f"INSERT INTO {t}(k, v) VALUES (?, ?)", [(f"{n:04}", "x" * 500) for n in range(200)])
            db.commit()
            self.assertTrue(copied(src, self.dir / "open.db"))
        time.sleep(0.1)
        self.assertTrue(copied(src, self.dir / "shut.db"))
        with contextlib.closing(sqlite3.connect(self.dir / "shut.db")) as db:
            db.create_collation("IDBKEY", lambda a, b: (a < b) - (a > b))
            self.assertEqual([db.execute(f"SELECT count(v) FROM {t}").fetchone() for t in "rw"], [(200,)] * 2)
        raw = bytearray(src.read_bytes())
        for page in range(4096, len(raw), 4096):                                  # any page but the first: damage is still damage
            bad = self.dir / "bad.db"; bad.write_bytes(raw[:page] + b"\xff" * 4096 + raw[page + 4096:])
            self.assertFalse(backup.sound(bad), page)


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
        twins = {"blockdevices": self.disk({"fstype": "exfat"})["blockdevices"] + self.disk({"fstype": "exfat"}, {"fstype": "exfat", "uuid": "BBBB-0002"})["blockdevices"]}
        self.assertEqual(["same ID" in str(d["problem"]) for d in backup.drives(twins)], [True, True, False])

    def test_twins_are_never_opened(self):
        ran = []
        def run(*argv, **k):
            ran.append(argv[0])
            return 0, "/dev/sdb1\n/dev/sdc1" if argv[0] == "blkid" else ""
        with mock.patch.object(safe, "run", run), self.assertRaisesRegex(backup.Trouble, "same ID"), backup.mounted("AAAA-0001", "/nowhere"):
            self.fail("opened")
        self.assertEqual(ran, ["blkid"])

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
    if there := {"full-drives": full_drives, "on-an-overlay": on_an_overlay, "other-accounts": other_accounts}.get("".join(sys.argv[1:2])):
        there(sys.argv[2])
    else:
        unittest.main()

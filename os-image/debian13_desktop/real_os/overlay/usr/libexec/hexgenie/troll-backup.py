#!/usr/bin/python3 -IB
"""Encrypted backups of everything the people on this PC made, to a drive they choose, and the way back.

  troll-backup.py due       the timer: back up when the last one is older than 20 hours, test the drive once a month
  troll-backup.py now       back up now
  troll-backup.py drives    which drives could be used, as JSON
  troll-backup.py setup UUID [FOLDER --yes-windows]    make the backup there. Prints the recovery key, once
  troll-backup.py newkey    one more recovery key. The old one works until the new one is confirmed
  troll-backup.py confirm [--new] [--gen=ID]    a recovery key somebody typed from paper, on standard input: it stays, all others end.
                            No backup is made before the first one is confirmed. --new: only the newest key counts. --gen: only for this request
  troll-backup.py copy      only this program itself uses that, as the owner of a database (Backup.copy)
The way back to an empty new installation is in troll-rescue.py, which uses restore() below.

restic does the storing. Its data is always encrypted. This PC opens it with a key of its own (backup/key, root only), and
the person has a second key on paper. Nothing here ever formats a drive or changes anything outside its own folder on it."""
import collections
import contextlib
import ctypes
import grp
import json
import os
import pwd
import re
import resource
import secrets
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import syslog
import tempfile
import time
import traceback
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe

RUN = "/run/troll-backup"
FOLDER = "Troll OS Backup"
PARTS = ("home", "hexgenie", "system/etc/upper", "system/var/upper")     # inside the storage partition
# Optional parts introduced later (such as Closed Home Ecosystem): backed up & restored when present,
# never required on older pre-ecosystem backups so old restores never fail as "not complete".
OPTIONAL_PARTS = ("hive-ecosystem",)
# Where programs open the same files. For a database that matters: on an overlay a lock is only seen by who came the same way.
LIVE = {**dict(zip(PARTS, ("/home", "/var/lib/hexgenie", "/etc", "/var"))), "hive-ecosystem": "/var/lib/hive-ecosystem"}
# Left out: what can be downloaded or made again, and what belongs to this one PC and its own keys.
LEAVE_OUT = ("*.gguf", "*.safetensors", "*.onnx", "*.ggml", "{s}/home/*/.cache", "{s}/home/*/.local/share/Trash",
             "{s}/home/*/.local/share/flatpak", "{s}/home/*/.local/share/containers", "{s}/home/*/.var/app/*/cache",
             "{s}/home/lost+found", "{s}/hexgenie/STOP*", "{s}/hexgenie/rauc.status", "{s}/system/etc/upper/machine-id",
             "{s}/hive-ecosystem/containers", "{s}/hive-ecosystem/media",
             *("{s}/system/var/upper/" + p for p in ("cache", "tmp", "log/journal", "lib/flatpak", "lib/containers", "lib/systemd",
               "lib/troll-scout", "lib/troll-os/backup", "lib/troll-os/signing", "lib/troll-os/STOP", "lib/troll-os/update.json",
               "lib/troll-os/graphics.json")))
WRITABLE = ("ext4", "btrfs", "xfs", "vfat", "exfat", "ntfs")
SPARE = 500 << 20                              # what stays free on either drive, whatever happens
DUE, TEST_EVERY, PRUNE_EVERY = 20 * 3600, 28 * 86400, 7 * 86400
# On a backup in the list. It only becomes one of the first two when it was read back. PARTIAL: something is missing in it. An older version
# said "troll" to those too, so of an old one that is not known.
TAG, PARTIAL, UNCHECKED = "troll", "partial", "unchecked"
LETTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"   # no I, L, O and U: they look like other letters on paper
MSR, RECOVERY = "e3c9e316-0b5c-4db8-817d-f92df00215ae", "de94bba4-06d1-4d40-a16a-bfd50179d6ac"
DYNAMIC = {"5808c8aa-7e8f-42e0-85d2-e1e90434cfb3", "af9b60a0-1431-4f62-bc68-3311714a69ad"}
ESP = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
OF_WINDOWS = ("windows", "program files", "program files (x86)", "programdata", "boot", "efi", "recovery", "system volume information")


PAUSE_MOST, STALL_MOST, GRACE, TICK = 15 * 60, 10 * 60, 60, 2      # seconds: waiting for OBS, without any progress, for a proper end, between two looks
COPY_MOST, COPIES_MOST = 20 * 60, 3600         # seconds for the copy of one database, and for all in one of the PARTS
LOCK = ()                                     # main() puts the open lock here. restic holds it too, so it lasts as long as either lives
LIBC = ctypes.CDLL(None)


class Trouble(Exception):
    """Something the person has to know, in words for them."""


class Later(Trouble):
    """Nothing is wrong. It is tried again by itself."""


def log(exc):
    """An error nobody expected, for the system log: what it was and where. The owner gets plain words instead. No name of a file, and
    only the messages of errors about a setting, because any other one can quote the data that was being read."""
    text = (f"{exc.errno} {os.strerror(exc.errno or 0)}" if isinstance(exc, OSError) else
            str(exc) if isinstance(exc, (KeyError, json.JSONDecodeError)) else "(its message is left out, it can quote data)")
    where = " < ".join(f"{os.path.basename(f.filename)}:{f.lineno} {f.name}" for f in reversed(traceback.extract_tb(exc.__traceback__)))
    syslog.openlog("troll-backup")
    syslog.syslog(syslog.LOG_ERR, f"{type(exc).__name__}: {text} at {where}")


# ---- keys ----------------------------------------------------------------------------------------------------------
def new_recovery_key():
    return "-".join("".join(secrets.choice(LETTERS) for _ in range(5)) for _ in range(6))   # 150 bits


def key_name(number, clock=time.time):
    """What the person writes on the paper beside the key, so two papers are never mixed up. It says nothing about the key."""
    return f"Key {number}, {time.strftime('%d %B %Y', time.localtime(clock())).lstrip('0')}"


def typed_key(text):
    """What somebody copied from paper, whatever they did with dashes, spaces and capitals."""
    return "".join({"O": "0", "I": "1", "L": "1", "U": "V"}.get(c, c) for c in text.upper() if c.isalnum())


# ---- drives --------------------------------------------------------------------------------------------------------
def walk(node):
    yield node
    for child in node.get("children") or ():
        yield from walk(child)


def drives(tree, peek=lambda part: False):
    """The places a backup could go. tree is lsblk's answer. The drive this system runs from is not in the list at all.
    peek(part) says whether Windows is on it, for what the partition table does not tell."""
    out = []
    ids = [p.get("uuid") for disk in tree.get("blockdevices", ()) for p in walk(disk)]
    for disk in tree.get("blockdevices", ()):
        parts = list(walk(disk))
        if any(str(p.get("partlabel") or "").startswith("HEXGENIE_") for p in parts):
            continue                                      # a drive with Troll OS on it, this one or another
        if any(m in ("/", "/boot", "/state", "/home", "[SWAP]") for p in parts for m in p.get("mountpoints") or () if m):
            continue
        kinds = {str(p.get("parttype") or "").lower() for p in parts}
        rows = [p for p in parts if p.get("fstype") and p.get("uuid") and not p.get("children") and p["fstype"] not in ("BitLocker", "swap")
                and str(p.get("parttype") or "").lower() not in (MSR, RECOVERY, ESP)]
        windows = bool(kinds & {MSR, RECOVERY}) or any(p.get("fstype") == "BitLocker" for p in parts) or any(peek(p) for p in rows)
        for p in rows:
            problem = ("Another drive in this PC has the same ID, so the two cannot be told apart. Take one of them out." if ids.count(p["uuid"]) > 1 else
                       "It is a Windows dynamic disk. Trollie leaves those alone." if kinds & DYNAMIC else
                       "It is locked. Open it in Files first." if p["fstype"] == "crypto_LUKS" else
                       "Trollie cannot write to this kind of drive. You can prepare another one in Disks; Trollie never erases a drive." if p["fstype"] not in WRITABLE else
                       "It is write-protected." if p.get("ro") else None)
            name = str(p.get("label") or "").strip() or "Drive without a name"
            out.append({"uuid": p["uuid"], "name": f"{name} ({str(disk.get('model') or disk.get('name')).strip()})",
                        "size": int(p.get("size") or 0), "windows": windows, "problem": problem})
    return out


def lsblk():
    code, text = safe.run("lsblk", "-J", "-b", "-o", "NAME,PATH,TYPE,FSTYPE,LABEL,UUID,PARTTYPE,PARTLABEL,SIZE,RO,MOUNTPOINTS,MODEL", timeout=30)
    if code:
        raise Trouble("Trollie could not look at the drives in this PC.")
    return json.loads(text)


def has_windows(part):
    """Looks inside, reading only. What cannot be looked at is treated with the most care."""
    if part.get("fstype") not in ("ntfs", "vfat"):
        return False
    with tempfile.TemporaryDirectory(dir=RUN) as t, contextlib.suppress(Trouble), mounted(part["uuid"], t, write=False):
        return bool({n.casefold() for n in os.listdir(t)} & {"windows", "bootmgr", "$winreagent"}) or os.path.isdir(t + "/EFI/Microsoft")
    return True


@contextlib.contextmanager
def mounted(uuid, at, write=True):
    """The drive at a private place only this program sees. No link on it is ever followed, so nothing planted there can
    send root somewhere else."""
    if not re.fullmatch(r"[0-9A-Fa-f-]{4,40}", uuid):
        raise Trouble("That is not a drive.")
    code, dev = safe.run("blkid", "-o", "device", "-t", "UUID=" + uuid)
    if code or not dev.startswith("/dev/"):
        raise Trouble("The backup drive is not connected.")
    if len(dev.split()) != 1:
        raise Trouble("Two drives in this PC have the same ID, so they cannot be told apart. Take one of them out.")
    fs = safe.run("blkid", "-o", "value", "-s", "TYPE", dev)[1]
    guard = "nosuid,nodev,noexec,nosymfollow"
    if safe.run("mount", "-t", {"ntfs": "ntfs3"}.get(fs, fs), "-o", ("rw," if write else "ro,") + guard, dev, at, timeout=120)[0]:
        # Already open on the desktop, perhaps: then the same place is used.
        code, text = safe.run("findmnt", "-J", "-o", "TARGET,OPTIONS", "-S", dev)
        there = json.loads(text)["filesystems"][0] if not code else None
        if not there or write and "ro" in there["options"].split(",") or safe.run("mount", "-o", "bind," + guard, there["target"], at)[0]:
            raise Trouble("The drive could not be opened. If it comes from a Windows PC, start Windows there and shut it down completely first."
                          if fs == "ntfs" else "The drive could not be opened.")
    try:
        yield dev
    finally:
        if write:
            os.sync()
        for _ in range(10):
            if safe.run("umount", at, timeout=120)[0] == 0:
                break
            time.sleep(1)
        else:
            safe.run("umount", "-l", at)


def private_mounts():
    """What is mounted here is seen by nobody else, and gone when this program ends, however it ends."""
    os.unshare(os.CLONE_NEWNS)
    if safe.run("mount", "--make-rslave", "/")[0]:
        raise Trouble("The backup could not get a private place to work.")
    os.makedirs(RUN + "/drive", mode=0o700, exist_ok=True)
    os.chmod(RUN, 0o700)


# ---- restic --------------------------------------------------------------------------------------------------------
WORDS = {10: "There is no backup in that place.", 11: "The backup is being used by another program.", 12: "That key does not open this backup."}


def progress(pid):
    """What a program has done so far, on the processor and with files. The same twice: it did nothing in between."""
    try:
        stat_ = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return stat_[11:13], Path(f"/proc/{pid}/io").read_text()
    except (OSError, IndexError):
        return None


def with_parent():
    """In the new program, before it is restic: it ends when this one does, also when it is paused."""
    LIBC.prctl(1, signal.SIGKILL)             # PR_SET_PDEATHSIG


class Store:
    """One restic repository and one key that opens it."""

    def __init__(self, repo, key, work, restic="restic"):
        self.repo, self.key, self.work, self.restic, self.code = str(repo), key, Path(work), restic, None
        self.work.mkdir(mode=0o700, parents=True, exist_ok=True)

    @contextlib.contextmanager
    def secret(self, text):
        """A file in memory that has no name anywhere. Only the program it is handed to can open it, and no cut leaves it behind."""
        fd = os.memfd_create("key")
        try:
            os.write(fd, text.encode())
            yield fd
        finally:
            os.close(fd)

    def run(self, *args, ok=(0,), watch=None, hand=(), rows=None):
        """What restic printed, the last 8 MiB of it. rows: a list that gets every line of JSON, however many there are. watch() is asked every two seconds: "pause", "go", or the reason to end. hand: more open secrets.
        It ends by itself: a pause and a standstill have a limit, and who does not end when asked is killed. It is really gone
        when this returns, so whoever gets the lock next is alone. (The kernel can keep a program that waits for a broken drive.
        Then the lock is kept too, because that program may still write.)"""
        why, paused, waited, end = None, None, 0, 0
        with self.secret(self.key) as key, tempfile.TemporaryFile(dir=self.work) as out:
            env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": str(self.work), "RESTIC_REPOSITORY": self.repo, "RESTIC_PASSWORD_FILE": f"/proc/self/fd/{key}",
                   "RESTIC_CACHE_DIR": str(self.work / "cache"), "RESTIC_PROGRESS_FPS": "0.2", "GOMAXPROCS": "2", "TMPDIR": str(self.work)}
            try:
                p = subprocess.Popen([self.restic, *map(str, args)], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env, pass_fds=(key, *hand, *LOCK), preexec_fn=with_parent)
            except OSError:
                raise Trouble("The backup program is missing.") from None
            try:
                did, since = None, time.monotonic()
                while True:
                    try:
                        self.code = p.wait(TICK)
                        break
                    except subprocess.TimeoutExpired:
                        now = time.monotonic()
                    if why:
                        if now > end:
                            p.kill()
                        continue
                    word = watch() if watch else "go"
                    if word == "pause":
                        if paused is None:
                            paused = now
                            p.send_signal(signal.SIGSTOP)
                        elif waited + now - paused > PAUSE_MOST:
                            why = Later("The backup was put off, because OBS or a full-screen app is open. It is tried again by itself.")
                    elif word == "go":
                        if paused is not None:
                            waited, paused, did = waited + now - paused, None, None
                            p.send_signal(signal.SIGCONT)
                        if did is None or progress(p.pid) != did:
                            did, since = progress(p.pid), now
                        elif now - since > STALL_MOST:
                            why = Trouble("The backup drive does not answer. Take it out, connect it again, and try once more.")
                    else:
                        why = Trouble(word)
                    if why:
                        end = now + GRACE
                        p.send_signal(signal.SIGINT); p.send_signal(signal.SIGCONT)
            finally:
                if p.poll() is None:
                    p.kill(); p.wait()
            out.seek(max(0, out.seek(0, 2) - (8 << 20)))
            text = out.read().decode("utf-8", "replace")
            out.seek(0)
            for line in out if rows is not None else ():
                with contextlib.suppress(ValueError):
                    got = json.loads(line.decode("utf-8", "replace"))
                    rows += [r for r in (got if isinstance(got, list) else [got]) if isinstance(r, dict)]
        if why:
            raise why
        if self.code not in ok:
            if "no space left" in text.lower() or "not enough space" in text.lower():
                raise Trouble("The backup drive is full.")
            raise Trouble(WORDS.get(self.code, "The backup program stopped with an error."))
        return text

    def rows(self, *args, **kw):
        out = []
        self.run("--json", *args, rows=out, **kw)
        return out

    def snapshots(self, *tags):
        """Newest first. Only those without a known gap, unless other tags are asked for."""
        return sorted(self.rows("--no-lock", "snapshots", *(x for t in tags or (TAG,) for x in ("--tag", t))), key=lambda r: r["time"], reverse=True)

    def paper_keys(self):
        """{id: True for the one that is open now}"""
        return {i: now for i, (now, _, _) in self.known_keys().items()}

    def known_keys(self):
        """{id: (it is open now, the request it was made for, its name on the paper)}. The name is kept in the backup itself, beside
        the key it belongs to, so it cannot be mixed up. A key from an older version has none: ''."""
        out = {}
        for r in self.rows("--no-lock", "key", "list"):
            if r.get("userName") == "recovery":
                gen, _, name = str(r.get("hostName")).removeprefix("troll-").partition(" ")
                out[r["id"]] = r.get("current") is True, gen, name
        return out

    def made_for(self, gen):
        """The recovery keys of one request, also when it was cut before their ids were written down."""
        return [i for i, (_, made, _) in self.known_keys().items() if made == gen]

    def new_recovery_key(self, gen, name=""):
        """(a key for paper, its id). It is tried here, it is kept nowhere, and every older one goes on working."""
        paper = new_recovery_key()
        with self.secret(typed_key(paper)) as f:
            self.run("key", "add", "--new-password-file", f"/proc/self/fd/{f}", "--user", "recovery", "--host", f"troll-{gen} {name}".strip(), hand=(f,))
        new = self.made_for(gen)
        if len(new) != 1 or new != [i for i, now in Store(self.repo, typed_key(paper), self.work, self.restic).paper_keys().items() if now]:
            raise Trouble("The new recovery key could not be checked. Nothing else was changed.")
        return paper, *new


# ---- databases in use ----------------------------------------------------------------------------------------------
def databases(root, but=()):
    """SQLite files below root. Links are not followed, and the folders in but are not looked into."""
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".cache", "Trash", "flatpak", "containers", "cache") and os.path.join(base, d) not in but]
        for name in files:
            if name.endswith((".db", ".sqlite", ".sqlite3", ".db3")):
                with contextlib.suppress(OSError):
                    with open(os.open(os.path.join(base, name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
                        if stat.S_ISREG(os.fstat(f.fileno()).st_mode) and f.read(16) == b"SQLite format 3\0":
                            yield Path(base, name)


def looks(path):
    """Which file this is, and that nobody changed it: the last number cannot be set back. And if a -wal lies beside it."""
    st = os.lstat(path)
    return st.st_ino, st.st_size, st.st_ctime_ns, os.path.lexists(str(path) + "-wal")


def sound(path):
    """A database that is whole, in this one file."""
    try:
        with contextlib.closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            own = set()
            while True:
                try:
                    said = {r for r, in db.execute("PRAGMA quick_check")}
                    break
                except sqlite3.OperationalError as exc:   # sorted by a rule only its own program has, as every WebKit window's storage is
                    name = str(exc).partition("no such collation sequence: ")[2]
                    if not name or name in own or len(own) > 20:
                        raise
                    own.add(name); db.create_collation(name, lambda a, b: (a > b) - (a < b))
            if own:                                       # everything else is still checked, but that order nobody here can judge
                said = {r for r in said if not r.startswith("row not in PRIMARY KEY order")} or {"ok"}
            return said == {"ok"} and db.execute("PRAGMA journal_mode=DELETE").fetchone() == ("delete",)
    except sqlite3.Error:
        return False                                      # damaged, or only its own program can read it


IN_USE, NOT_SOUND, WAITS = 3, 4, 100                      # two exit codes of copy_out(), and how often it asks again, ten times a second
WHY = {IN_USE: "in use all the time", NOT_SOUND: "damaged, or only its own program can open it", None: "no room for a copy", "slow": "it took too long",
       "place": "its folder is not its owner's alone", "changed": "the copy was not whole"}


def copy_out(src, out, most):
    """A copy of a database that may be in use, by SQLite itself (its online backup), so nothing half done is ever in it. This runs as
    a program of its own, with the rights of the database's owner and no others. It only reads src. out: at most so many bytes."""
    resource.setrlimit(resource.RLIMIT_FSIZE, (int(most),) * 2)
    waits, code = 0, IN_USE

    def step(state, *_):
        nonlocal waits
        waits += state in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
        if waits > WAITS:
            raise TimeoutError

    for n in range(5):
        if n:
            time.sleep(0.1 * 2 ** n)
        Path(out).unlink(missing_ok=True)
        try:
            before = looks(src)
            with open(src, "rb") as f:
                wal = f.read(20)[18:] == b"\2\2"
            # A database of that kind that nobody has open has no -wal. SQLite would have to make one to look at it, which is not for us
            # to do. So it is read as a file that does not change, and that is proven afterwards.
            alone = wal and not before[3]
            if alone and time.time_ns() - before[2] < 50_000_000:
                continue                                  # so fresh that a second change could carry the same time
            with contextlib.closing(sqlite3.connect(f"file:{quote(os.fsencode(src))}?mode=ro" + "&immutable=1" * alone, uri=True, timeout=0)) as a, \
                 contextlib.closing(sqlite3.connect(out)) as b:
                b.execute("PRAGMA journal_mode=OFF")
                # With a -wal the owner's programs go on writing meanwhile. Without, they wait for each piece, and after a change it begins again.
                a.backup(b, pages=-1 if wal else 2000, progress=step, sleep=0.1)
            if not alone or looks(src) == before:
                return 0 if sound(out) else NOT_SOUND
            code = IN_USE
        except TimeoutError:
            return IN_USE
        except (OSError, sqlite3.Error):                  # also when its program ended just now and took the -wal along
            code = NOT_SOUND
    return code


def alone(folder):
    """Nobody but root and its owner can put something into this folder."""
    if folder.st_mode & 0o002 and not folder.st_mode & stat.S_ISVTX:
        return False
    try:                                                  # an account's own group, as every person here has, is no second account
        named = grp.getgrgid(folder.st_gid).gr_mem if folder.st_mode & 0o020 else None
    except KeyError:
        named = []
    return named is None or {p.pw_uid for p in pwd.getpwall() if p.pw_gid == folder.st_gid or p.pw_name in named} <= {0, folder.st_uid}


def whose(place, path):
    """(uid, gid) to open this database with: nobody who could put another file or a link in its place gets more than their own rights.
    None: more than one account could. place: the folder above, on the way to path."""
    way = [os.lstat(p) for p in (place, *reversed([p for p in path.parents if p.is_relative_to(place) and p != Path(place)]), path)]
    if not all(stat.S_ISDIR(r.st_mode) and alone(r) for r in way[:-1]) or not stat.S_ISREG(way[-1].st_mode):
        return None
    if len({r.st_uid for r in way} - {0}) > 1:
        return None
    r = next((r for r in reversed(way) if r.st_uid), way[-1])
    return r.st_uid, r.st_gid


# ---- the backup ----------------------------------------------------------------------------------------------------
def called(path):
    """A file of the storage as people know it. path: from the storage on."""
    for part, place in LIVE.items():
        if path.startswith(part + "/"):
            path = place + path[len(part):]
            break
    return "".join(c if c.isprintable() else "?" for c in path) + (" (the AI's own data)" if path.startswith("/var/lib/hexgenie/") else "")


def free(path):
    s = os.statvfs(path)
    return s.f_bavail * s.f_frsize


class Backup:
    def __init__(self, state="/state", own=safe.STATE / "backup", restic="restic", busy=safe.busy, clock=time.time, spare=SPARE):
        self.state, self.own, self.restic, self.busy, self.clock, self.spare = str(state), Path(own), restic, busy, clock, spare
        # Straight on the storage, not below /var. That is an overlay, where a folder and its files can have different device numbers,
        # and with --one-file-system restic then leaves out every file without a word. The path ends as it always did, for restore().
        self.staging, self.canary, self.live = Path(self.state, "backup/staging"), b"", LIVE

    def status(self, **new):
        """What everyone may know. It is kept apart from the keys."""
        path = self.own.with_name("backup-status.json")
        row = {**safe.load(path), **new}
        if new:
            safe.save(path, row)
        return row

    def config(self):
        return safe.load(self.own / "config.json")

    def recovery(self, **new):
        """What is known about the key on paper. Only read or changed by whoever has the lock (main).
        confirmed: somebody typed one from paper. waiting: a newer one was asked for and that is not finished.
        gen: which request that was, so an answer from paper counts for this one only. new: its id, once it exists.
        old: the ids there were before it. keep: this id was typed from paper, and the ones in retire are being removed.
        name: what stands on the paper of the confirmed one. It stays until another one is confirmed. asked: the same for the newest
        one. "": not known. number: how many there were."""
        config = self.config()
        row = {"confirmed": False, "waiting": True, "gen": "", "new": None, "old": None, "keep": None, "retire": [], "name": "", "asked": "", "number": 0, **(config.get("recovery") or {}), **new}
        if new:
            safe.save(self.own / "config.json", {**config, "recovery": row}, 0o600)
        return row

    def new_key(self, repo):
        if self.recovery()["keep"]:
            self.retire(repo)
        store, gen = self.store(repo), secrets.token_hex(8)
        known = store.known_keys()
        used = [int(m[1]) for _, _, name in known.values() if (m := re.match(r"Key (\d+),", name))]          # this PC's note can be an older copy
        number = max(used + [self.recovery()["number"]]) + 1
        name = key_name(number, self.clock)
        self.recovery(waiting=True, new=None, gen=gen, asked=name, number=number, old=sorted(known))      # first the note, so a cut from here on is never called finished
        paper, new = store.new_recovery_key(gen, name)
        self.recovery(new=new)
        return paper

    def confirm(self, repo, typed, new=False, gen=None):
        """The key from paper stays and the ones it replaces end, in this order: tried, written down, and only then the others.
        Returns its name on the paper, or "" when it has none. gen: the request the person had on the screen. Typing the key that
        stays once more changes nothing and says the same, for whoever did not get the first answer."""
        key, was = typed_key(typed), self.recovery()
        if gen is not None and gen != was["gen"]:
            raise Trouble("Your backup or its recovery key was changed in the meantime. Nothing was done with this key. Open Safety again and look there.")
        if len(key) != 30:
            raise Trouble("That is not the whole key. It has 30 letters and numbers.")
        store = self.store(repo)
        keys = Store(repo, key, self.own / "work", self.restic).known_keys()
        mine = next((i for i, (now, _, _) in keys.items() if now), None)
        if mine is None or keys.keys() != store.paper_keys().keys():          # this PC's own key opens the same backup
            raise Trouble("That is not a recovery key of this backup.")
        if was["keep"] and mine != was["keep"]:
            stays = f"The one to keep is {was['name']}." if was["name"] else "Keep every other paper and try those keys."
            raise Trouble(f"That is not the key you confirmed. It is {keys[mine][2] or 'a key without a number'}, and it is being removed. {stays}")
        if new and was["waiting"] and mine != was["new"]:
            raise Trouble(f"That is {keys[mine][2] or 'a key without a number'}, not the one on this page" + (f", {was['asked']}" if was["asked"] else "") +
                          ". Nothing was changed. Keep all your papers and type the one from this page.")
        if was["confirmed"] and not was["waiting"] and was["old"]:           # nothing is open: this only looks
            if mine not in was["old"]:
                raise Trouble("That key opens this backup, but it is not the one you confirmed here. Keep all your papers.")
            return keys[mine][2]
        if not was["keep"]:                                                  # old is None in a note from an older version
            others = {*(keys if was["old"] is None else was["old"]), was["new"], *(store.made_for(was["gen"]) if was["gen"] else ())}
            self.recovery(confirmed=True, waiting=True, keep=mine, name=keys[mine][2], retire=sorted(others - {mine, None}))
        try:
            self.retire(repo)
        except Trouble as exc:                                               # confirmed is confirmed. The rest is done with the next backup
            print("older keys were not removed yet:", exc, file=sys.stderr, flush=True)
        return keys[mine][2]

    def retire(self, repo):
        """Removes the ids that were written down when their successor was typed from paper, and nothing else."""
        row, store = self.recovery(), self.store(repo)
        there = store.paper_keys()
        if row["keep"] not in there:
            raise Trouble("The recovery key that you confirmed is no longer in this backup. Make a new recovery key.")
        for other in row["retire"]:
            if other in there:
                store.run("key", "remove", other)
        if set(row["retire"]) & store.paper_keys().keys():
            raise Trouble("An older recovery key could not be removed yet.")
        self.recovery(waiting=False, new=None, old=[row["keep"]], keep=None, retire=[])

    def store(self, repo):
        try:
            return Store(repo, (self.own / self.config().get("key", "key")).read_text().strip(), self.own / "work", self.restic)
        except OSError:
            raise Trouble("Backups are not set up yet.") from None

    def create(self, place, config):
        """A new, empty backup in a folder of its own. Returns the recovery key."""
        if free(place) < 4 * self.spare:
            raise Trouble("There is too little free space on that drive.")
        name = next(n for n in (FOLDER, *(f"{FOLDER} {i}" for i in range(2, 1000))) if not os.path.lexists(os.path.join(place, n)))
        repo = os.path.join(place, name)
        self.own.mkdir(mode=0o700, parents=True, exist_ok=True); os.chmod(self.own, 0o700)
        os.mkdir(repo, 0o700)
        store = Store(repo, secrets.token_hex(32), self.own / "work", self.restic)
        store.run("init")
        gen, number = secrets.token_hex(8), self.recovery()["number"] + 1        # it goes on counting: the old drive's paper is still about
        name = key_name(number, self.clock)
        paper, new = store.new_recovery_key(gen, name)
        # The key for the new place gets a name of its own, so a cut leaves either all of the old backup or all of the new one.
        key = "key-" + secrets.token_hex(4)
        safe.troll_owner.write(self.own / key, store.key, 0o600)
        safe.save(self.own / "config.json", {**config, "name": os.path.join(config.get("folder", ""), os.path.basename(repo)), "key": key,
                                             "recovery": {"confirmed": False, "waiting": True, "new": new, "old": [], "gen": gen, "asked": name, "number": number}}, 0o600)
        for old in self.own.glob("key*"):
            if old.name != key:
                old.unlink()
        self.status(set_up=True, drive=config.get("drive", ""), last_stored=None, last_complete=None, last_try=None, result=None,
                    skipped=0, databases_not_checked=0, last_test=None, test=None, pruned=None)
        return paper

    def stage(self):
        """Good copies of the databases, beside the files themselves. Returns [(name, why)] of those that could not be copied safely.
        Only a copy that is finished and checked ever gets into the folder that is backed up."""
        shutil.rmtree(self.staging, ignore_errors=True)
        self.staging.parent.mkdir(exist_ok=True)
        os.chmod(self.staging.parent, 0o711)              # the owner of a database has to get to the folder made for them, and sees nothing else
        self.staging.mkdir(mode=0o700)
        (self.staging / "canary").write_bytes(self.canary)
        bad = []
        active_parts = (*PARTS, *(p for p in OPTIONAL_PARTS if os.path.isdir(os.path.join(self.state, p))))
        for part in active_parts:
            end = time.monotonic() + COPIES_MOST          # each its own, so nobody's files in /home use up the time for the AI's
            # Not where nothing is backed up either, so never copies of the copies.
            for src in databases(os.path.join(self.state, part), {str(self.staging), *(e.format(s=self.state) for e in LEAVE_OUT)}):
                try:
                    why = self.copy(part, src, min(end, time.monotonic() + COPY_MOST))
                except OSError as exc:
                    why = os.strerror(exc.errno or 0)
                if why and os.path.lexists(src):          # else its program has removed it in the meantime
                    bad.append((called(str(src.relative_to(self.state))), why))
        if bad:
            print("databases without a checked copy:", *(f"{n} x {why};" for why, n in collections.Counter(why for _, why in bad).items()), flush=True)
        return bad

    def copy(self, part, src, end):
        """One database into the staging folder. Returns why not. Its owner's rights make the copy, in a folder for them alone. Then root
        makes one of its own from that, which nobody else ever had in hand, and only that one is moved in."""
        top, to = os.path.join(self.state, part), self.staging / "db" / src.relative_to(self.state)
        place = self.live.get(part, top)
        there, st, room = Path(place, src.relative_to(top)), os.lstat(src), (free(self.state) - 2 * self.spare) // 2
        work, mine = self.staging.with_name("copying"), self.staging.with_name("checked") / "db"     # the second is for root alone
        who = whose(place, there)
        if who is None or os.lstat(there).st_ino != st.st_ino:       # something else can be mounted over it
            return WHY["place"]
        if sum(os.lstat(p).st_size for p in (str(src), f"{src}-wal") if os.path.lexists(p)) > room:
            return WHY[None]
        try:
            for folder in (work, mine.parent):
                shutil.rmtree(folder, ignore_errors=True); folder.mkdir(mode=0o700)
            rights = {}
            if os.geteuid() == 0:
                os.chown(work, *who)
                rights = {"user": who[0], "group": who[1], "extra_groups": []}
            p = subprocess.Popen([sys.executable, "-IB", os.path.abspath(__file__), "copy"], cwd="/", env={"PATH": "/usr/bin:/bin"},
                                 stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=with_parent, **rights)
            try:
                with contextlib.suppress(BrokenPipeError), p.stdin:      # not as arguments: everybody here can read those
                    p.stdin.write(json.dumps([str(there), str(work / "db"), room]).encode())
                while True:
                    with contextlib.suppress(subprocess.TimeoutExpired):
                        code = p.wait(0.2)
                        break
                    if free(self.state) < self.spare:     # the -wal beside it can grow for as long as it is read
                        return WHY[None]
                    if time.monotonic() > end:
                        return WHY["slow"]
            finally:
                if p.poll() is None:
                    p.kill(); p.wait()
            if code:
                return WHY.get(code, "the copy ended with an error")
            with open(os.open(work / "db", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as a, open(mine, "wb") as b:
                left = os.fstat(a.fileno()).st_size
                if left > room:
                    return WHY[None]
                while left and (piece := a.read(min(left, 1 << 20))):
                    left -= b.write(piece)
            if left or not mine.stat().st_size:
                return WHY["changed"]
            if os.geteuid() == 0:
                os.chown(mine, st.st_uid, st.st_gid)
            os.chmod(mine, stat.S_IMODE(st.st_mode))
            os.utime(mine, ns=(st.st_atime_ns, st.st_mtime_ns))
            to.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.rename(mine, to)
        finally:
            for folder in (work, mine.parent):
                shutil.rmtree(folder, ignore_errors=True)

    def watch(self, repo):
        def ask():
            try:
                if free(repo) < self.spare:
                    return "The backup drive is full."
            except OSError:
                return "The backup drive was taken out."
            if free(self.own) < self.spare:
                return "This PC's own drive is almost full."
            return "pause" if self.busy() else "go"
        return ask

    def back_up(self, repo):
        """One backup into an open repository. Stored means: a small file of this run was read back from the drive with this PC's
        own key. Complete means: also every file could be read, and every database was copied whole. Until it was read back it has
        another tag, so whatever ends this in between, the drive too, it is never the one that somebody puts back."""
        self.canary = secrets.token_bytes(4096)
        store, watch = self.store(repo), self.watch(repo)
        store.run("unlock")                               # only locks of a run that ended without tidying up
        for row in store.snapshots(UNCHECKED):            # of a run that was cut
            store.run("forget", row["id"])
        if free(repo) < 2 * self.spare:
            self.tidy(store, prune=True)
            if free(repo) < 2 * self.spare:
                raise Trouble("The backup drive is full.")
        if not all(os.path.isdir(os.path.join(self.state, p)) for p in PARTS):
            raise Trouble("The storage of this PC does not look right, so nothing was backed up.")
        try:
            unsafe = self.stage()
            active_parts = (*PARTS, *(p for p in OPTIONAL_PARTS if os.path.isdir(os.path.join(self.state, p))))
            rows = store.rows("backup", "--tag", UNCHECKED, "--host", "troll", "--one-file-system", "--exclude-caches",
                              *[x for e in LEAVE_OUT for x in ("--exclude", e.format(s=self.state))],
                              *[os.path.join(self.state, p) for p in active_parts], self.staging, ok=(0, 3), watch=watch)
            done = next((r for r in rows if r.get("message_type") == "summary"), {})
            skipped = max(sum(r.get("message_type") == "error" for r in rows), int(store.code == 3))
            if not done.get("snapshot_id"):
                raise Trouble("The backup did not finish.")
            self.read_back(store, done["snapshot_id"])
            whole = not skipped and not unsafe
            snap = next((r["new_snapshot_id"] for r in store.rows("tag", "--set", TAG if whole else PARTIAL, done["snapshot_id"]) if r.get("message_type") == "changed"), None)
            if not snap:
                raise Trouble("The backup did not finish.")
        finally:
            shutil.rmtree(self.staging, ignore_errors=True)
        now = int(self.clock())
        safe.save(self.own / "gaps.json", {"databases": [n for n, _ in unsafe[:20]], "why": [w for _, w in unsafe[:20]]}, 0o600)         # names of people's files are not for everybody here, unlike the status
        self.status(last_stored=now, last_try=now, result="ok" if whole else "partial", **({"last_complete": now} if whole else {}), skipped=skipped, databases_not_checked=len(unsafe),
                    files=done.get("total_files_processed", 0), bytes=done.get("total_bytes_processed", 0), drive_free=free(repo))
        prune = self.clock() - (self.status().get("pruned") or 0) > PRUNE_EVERY
        try:
            self.tidy(store, prune, watch)
            if prune:
                self.status(pruned=int(self.clock()))
        except Trouble as exc:                            # the backup itself is good
            print("old versions were not tidied up:", exc, flush=True)
        return snap

    def read_back(self, store, snap):
        """restic can leave a file out and still say that all is well. So what it says it has is compared with what it was given."""
        # A name that is no UTF-8 is listed with a sign for each byte that is not. Two can look the same then, so they are counted.
        plain = lambda path: re.sub("[\udc80-\udcff]", "\ufffd", os.fsdecode(path))
        given = collections.Counter((plain(p), p.stat().st_size) for p in self.staging.rglob("*") if p.is_file())
        there = collections.Counter((plain(r["path"]), r.get("size")) for r in store.rows("--no-cache", "ls", "--recursive", snap, self.staging) if r.get("type") == "file")
        if lost := given - there:
            safe.save(self.own / "gaps.json", {**safe.load(self.own / "gaps.json"), "lost": sorted(called(os.path.relpath(p, self.staging / "db")) for p, _ in lost)[:20]}, 0o600)
            raise Trouble(f"The backup is not whole, so it does not count: {lost.total()} of the {given.total()} safe copies I made for it, such as the AI's memory, are not in it. "
                          "The backups from before are as they were.")
        with tempfile.TemporaryDirectory(dir=self.own / "work") as t:
            store.run("--no-cache", "restore", f"{snap}:{self.staging}", "--include", "canary", "--target", t)
            back = Path(t) / "canary"
            if not back.is_file() or back.read_bytes() != self.canary:
                raise Trouble("What was read back from the drive is not what was written. Use another drive.")

    def tidy(self, store, prune=False, watch=None):
        """Each kind on its own, so those with gaps never push out the last whole one."""
        store.run("forget", "--tag", TAG, "--tag", PARTIAL, "--group-by", "tags", "--keep-daily", "7", "--keep-weekly", "5", "--keep-monthly", "12",
                  *(("--prune", "--max-unused", "10%") if prune else ()), watch=watch)

    def test(self, repo):
        """Once a month: the whole table of contents, and a twelfth of all data, so a year reads everything."""
        store = self.store(repo)
        store.run("unlock")
        try:
            store.run("--no-cache", "check", f"--read-data-subset={time.gmtime(self.clock()).tm_mon}/12", watch=self.watch(repo))
        except Trouble as exc:
            if "error" not in str(exc):
                raise                                     # paused, unplugged or stopped: that says nothing about the data
            self.status(test="damaged", last_test=int(self.clock()))
            raise Trouble("The test found damaged data on the backup drive. Make a new backup on another drive soon.") from None
        self.status(test="ok", last_test=int(self.clock()))

    def due(self):
        """What the timer should do now."""
        row, now = self.status(), self.clock()
        good, tested = row.get("last_stored") or 0, row.get("last_test") or 0
        out = ["backup"] if now - good > DUE or good > now else []        # a time in the future: the clock was wrong once
        if good and now - (tested or good) > (TEST_EVERY if tested else DUE):
            out.append("test")
        return out

    def attempt(self, jobs):
        """On the real drive. Every ending is written down for the person. None: put off, and nothing is wrong."""
        config = self.config()
        try:
            with mounted(config["uuid"], RUN + "/drive"):
                repo = os.path.join(RUN, "drive", config["name"])
                if not os.path.isdir(repo):
                    raise Trouble("The backup folder is no longer on that drive.")
                if self.recovery()["keep"]:                               # confirmed, but the older ones were not all removed
                    try:
                        self.retire(repo)
                    except Trouble as exc:                            # the backup itself does not wait for that
                        print("older keys were not removed yet:", exc, flush=True)
                for job in jobs:
                    self.back_up(repo) if job == "backup" else self.test(repo)
            row = self.status()
            if row.get("result") == "partial" and self.clock() - (row.get("last_complete") or 0) > 7 * 86400:
                safe.notice("backup", "Backups have gaps", "Backups are being made, but for more than a week none had everything in it. Trollie says more, under Safety.")
            else:
                safe.notice("backup")
            return True
        except Later as exc:
            self.status(last_try=int(self.clock()), result=str(exc))
            print(exc, flush=True)
            return None
        except Trouble as exc:
            text = str(exc)
        except Exception as exc:                          # noqa: BLE001 - whatever it is, the person hears that there is no backup
            log(exc)
            text = "The backup stopped with an error."
        self.status(last_try=int(self.clock()), result=text)
        absent, last = "not connected" in text, self.status().get("last_stored")
        if not absent:
            safe.note("backup-failed", "backup")
        if not absent or not last or self.clock() - last > 7 * 86400:            # an unplugged drive is normal for a week
            when = time.strftime("%d %B %Y", time.localtime(last)) if last else None
            safe.notice("backup", "No new backup", text + (f" The last one on the drive is from {when}." if last else " There is no backup yet."))
        print(text, flush=True)
        return False


# ---- the way back --------------------------------------------------------------------------------------------------
def find_backups(place):
    """Folders on an open drive that hold one of our backups, at the top or one folder deep. No link is followed."""
    out = []
    for base in (place, *(e.path for e in os.scandir(place) if e.is_dir(follow_symlinks=False))):
        with contextlib.suppress(OSError):
            out += [e.path for e in os.scandir(base) if e.name.startswith(FOLDER) and e.is_dir(follow_symlinks=False) and os.path.isfile(e.path + "/config")]
    return sorted(out)


def in_use(state):
    """Somebody already made an account or files in this storage."""
    return any(files for _, _, files in os.walk(os.path.join(state, "home")))


JOURNAL = "restore.json"                       # in the storage while its folders are being exchanged. The start-up looks for it


def pending(state):
    """The note of a restore that was cut short, or None."""
    path = os.path.join(state, JOURNAL)
    if not os.path.lexists(path):
        return None
    row = safe.load(path)
    if not re.fullmatch(r"before-restore-[0-9-]+\+*", str(row.get("aside"))):
        raise Trouble("A restore was cut short and its note is damaged. Nothing was changed. The files are still in the storage; ask for help.")
    return row


def move(a, b):
    """One rename, on the drive when this returns."""
    os.makedirs(os.path.dirname(b), 0o700, exist_ok=True)
    os.rename(a, b)
    for d in {os.path.dirname(a), os.path.dirname(b)}:
        fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def finish_restore(state, undo=False):
    """Go on with a restore that was cut short, or put everything back as it was. Which folders are where says how far it
    got, so either way can be cut and done again as often as it takes. None: nothing was waiting."""
    row = pending(state)
    if row is None:
        return None
    aside, part = os.path.join(state, row["aside"]), os.path.join(state, "restore.part")
    there = os.path.lexists
    for p in (*PARTS, *OPTIONAL_PARTS):
        required = p in PARTS
        here, old, new = os.path.join(state, p), os.path.join(aside, p), os.path.join(part, "all", p)
        if not required and not (there(here) or there(old) or there(new)):
            continue
        if there(here) and there(old) and there(new):         # made by something else in between: kept, but not in the way
            n = next(n for n in range(1, 1000) if not there(os.path.join(aside, f"between-{n}", p)))
            move(here, os.path.join(aside, f"between-{n}", p))
        if undo:
            if there(old):
                if there(here):
                    move(here, new)
                move(old, here)
        elif there(new):
            if there(here):
                move(here, old)
            move(new, here)
        if required and not there(here):
            raise Trouble("A part of the storage is missing. Nothing was deleted. Ask for help before you change anything.")
    for d in ("etc", "var"):                                                 # the layer's scratch folder belongs to the old layer
        shutil.rmtree(os.path.join(state, "system", d, "work"), ignore_errors=True)
        os.makedirs(os.path.join(state, "system", d, "work"))
    if undo:
        for base, _, _ in os.walk(aside, topdown=False):
            with contextlib.suppress(OSError):
                os.rmdir(base)                                               # only the empty ones
    os.sync()
    os.unlink(os.path.join(state, JOURNAL))
    os.sync()
    shutil.rmtree(part, ignore_errors=True)
    return row


def put_in_place(state, aside):
    """The restored copy in restore.part becomes the storage, and what is there now goes to aside. From the note on, a normal
    start waits (initramfs, hexgenie-state) and the rescue screen can finish this or undo it."""
    os.sync()                                                                # the copy itself, before the note that relies on it
    safe.save(os.path.join(state, JOURNAL), {"aside": os.path.basename(aside)}, 0o600)
    finish_restore(state)


def settle_copy(src, name, whole):
    """Puts the checked copy src in place of the file name below whole. False when it has no place there: its folder is gone, or is a
    link or a file now. Nothing on the way is followed."""
    *folders, last = Path(name).parts
    at = os.open(whole, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for folder in folders:
            up, at = at, os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=at)
            os.close(up)
        there = [last + end for end in ("", "-wal", "-shm", "-journal") if last + end in os.listdir(at)]
        if any(stat.S_ISDIR(os.lstat(n, dir_fd=at).st_mode) for n in there):
            return False
        for n in there:
            if n != last:
                os.unlink(n, dir_fd=at)
        os.replace(src, last, dst_dir_fd=at)
        return True
    except (FileNotFoundError, NotADirectoryError):       # a link is the second
        return False
    finally:
        os.close(at)


def restore(store, state, snap=None, replace=False, spare=SPARE, say=print, watch=None):
    """The newest backup without a known gap (or snap, whatever it is) into the storage of an installation that is not running. What was there is moved aside,
    never deleted. Until put_in_place() the storage is as it was, so a restore cut before that is simply started again."""
    if pending(state):
        raise Trouble("An earlier restore was cut short. Finish it or undo it first.")
    if not all(os.path.isdir(os.path.join(state, p)) for p in PARTS):
        raise Trouble("Troll OS has to be started once on this PC before a backup can be put back. Start it, answer the storage "
                      "question, switch it off again, and come back here.")
    if in_use(state) and not replace:
        raise Trouble("There are already files on this PC.")
    row = next((r for r in store.snapshots(*((TAG, PARTIAL) if snap else ())) if snap in (None, r["short_id"], r["id"])), None)
    if row is None:
        raise Trouble("There is no finished backup in that place." if snap or not store.snapshots(PARTIAL) else
                      "In every backup in that place something is missing. Choose one of them yourself.")
    was = next((p[:-len("/home")] for p in row["paths"] if p.endswith("/home")), None)
    staged = next((p for p in row["paths"] if p.endswith("/backup/staging")), None)
    if was is None or staged is None:
        raise Trouble("That is not a backup of Troll OS.")
    part = os.path.join(state, "restore.part")
    shutil.rmtree(part, ignore_errors=True)
    size = next((r["total_size"] for r in store.rows("--no-lock", "stats", "--mode", "restore-size", row["id"]) if "total_size" in r), None)
    if size is None or size + 2 * spare > free(state):
        raise Trouble("There is not enough free space on this PC for everything in the backup.")
    os.makedirs(part, 0o700)
    when, homeless = time.strftime("%Y%m%d-%H%M%S"), 0
    whole, copies = os.path.join(part, "all"), part + "/staging"
    inside = staged.startswith(was + "/")                 # the copies come along with everything else then, and need no room twice
    try:
        say("Copying from the backup. This can take hours. Leave the PC on.")
        store.run("--no-lock", "restore", f"{row['id']}:{was}", "--target", whole, "--verify", watch=watch)
        if inside:
            copies = os.path.join(whole, os.path.relpath(staged, was))
        else:                                             # from an older version
            store.run("--no-lock", "restore", f"{row['id']}:{staged}", "--target", copies, "--verify", watch=watch)
        if not os.path.isfile(copies + "/canary"):
            say("This backup has no checked copies of the databases. You get them as they were on the drive at that moment.")
        for src in list(databases(copies + "/db")):
            if not sound(src):                            # an older version could store a piece of one. The file itself is there too
                say("The checked copy of one database is not whole. You get it as it was on the drive at that moment.")
                continue
            name = os.path.relpath(src, copies + "/db")
            if not settle_copy(src, name, whole):         # its folder was moved or removed while the backup was made
                homeless += 1
                to = os.path.join(part, "homeless", name)
                os.makedirs(os.path.join(part, "homeless"), 0o700, exist_ok=True)   # for root only: makedirs gives that mode to the last one alone
                os.makedirs(os.path.dirname(to), exist_ok=True)
                os.rename(src, to)
        if not all(os.path.isdir(os.path.join(whole, p)) for p in PARTS):
            raise Trouble("The backup is not complete.")
        if homeless:                                      # before the exchange, which removes what is left in part
            to = os.path.join(state, "databases-from-backup-" + when)
            while os.path.lexists(to):
                to += "+"
            os.rename(os.path.join(part, "homeless"), to)
            say(f"Checked copies of databases that have no place any more, because their folder was moved or removed during the backup: {homeless}. "
                f"They are kept in the storage, in {os.path.basename(to)} . Everything else goes on as usual.")
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)
        raise
    aside = os.path.join(state, "before-restore-" + when)
    while os.path.lexists(aside):
        aside += "+"
    mine = os.path.join(state, "system/etc/upper/machine-id")
    if os.path.isfile(mine) and not os.path.islink(mine):
        shutil.copy2(mine, os.path.join(whole, "system/etc/upper/machine-id"))   # this PC stays this PC
    put_in_place(state, aside)
    return {"from": row["time"], "aside": aside}


# ---- the program ---------------------------------------------------------------------------------------------------
def of_windows(name):
    return name.casefold() in OF_WINDOWS or name.startswith("$")


def folders(place):
    return sorted(e.name for e in os.scandir(place) if e.is_dir(follow_symlinks=False))


def allowed_place(found, folder, windows_yes):
    """The folder's names, or Trouble. found: a row of drives(), or None."""
    if found is None:
        raise Trouble("That drive cannot be used.")
    if found["problem"]:
        raise Trouble(found["problem"])
    parts = [p for p in folder.split("/") if p]
    if {"..", "."} & set(parts) or "\0" in folder:
        raise Trouble("That is not a folder.")
    if found["windows"]:
        if not parts or not windows_yes:
            raise Trouble("There may be Windows on that drive. Choose a folder on it yourself and confirm, or use another drive.")
        if of_windows(parts[0]):
            raise Trouble("That folder belongs to Windows. Choose another one.")
    return parts


def pick(uuid, folder, windows_yes):
    """Makes the backup on that drive after every check. Returns the recovery key."""
    found = next((d for d in drives(lsblk(), has_windows) if d["uuid"] == uuid), None)
    parts = allowed_place(found, folder, windows_yes)
    with mounted(uuid, RUN + "/drive"):
        place = os.path.join(RUN, "drive", *parts)
        # Windows drives also answer to short names like WINDOW~1, so the name has to be one that is really listed.
        if not os.path.isdir(place) or parts and parts[0] not in folders(os.path.join(RUN, "drive")):
            raise Trouble("That folder is not on the drive.")
        return Backup().create(place, {"uuid": uuid, "folder": "/".join(parts), "drive": found["name"]})


BUSY = "Something else is being done with your backup right now. Wait until that is finished, then try again."


def main(argv):
    """Everything but looking at the drives is done under one lock, taken before the settings are read and held to the very end,
    so what was read still holds when it is used."""
    global LOCK
    os.umask(0o077)
    word = argv[0] if argv else ""
    if word == "copy":
        return copy_out(*json.load(sys.stdin))
    if word not in ("due", "now", "drives", "setup", "newkey", "confirm"):
        print(__doc__)
        return 2
    try:
        if word == "drives":
            private_mounts()
            print(json.dumps({"ok": True, "drives": drives(lsblk(), has_windows)}))
            return 0
        typed = sys.stdin.readline(200) if word == "confirm" else ""
        with safe.only_one("backup", 0 if word == "due" else 30) as fd:
            LOCK = (fd,)
            try:
                return locked(word, argv, typed)
            finally:
                LOCK = ()
    except safe.InUse:
        if word == "due":                                      # the timer comes back in an hour
            return 0
        print(json.dumps({"ok": False, "why": BUSY}))
    except Trouble as exc:
        print(json.dumps({"ok": False, "why": str(exc)}))
    except Exception as exc:                                   # noqa: BLE001
        log(exc)
        print(json.dumps({"ok": False, "why": f"The backup stopped with an error ({type(exc).__name__})."}))
    return 1


def locked(word, argv, typed):
    b = Backup()
    if word in ("due", "now"):
        if not b.config():
            raise Trouble("Backups are not set up yet.")
        if not b.recovery()["confirmed"]:
            if word == "due":
                safe.notice("backup", "Backups wait for you", "Nothing is backed up yet. Confirm your recovery key in Trollie, under Safety.")
                return 0
            raise Trouble("First confirm that you have the recovery key on paper.")
        # The person pressed the button (troll-safety.py). That wish is only over when a backup that began after it is stored:
        # it outlives a drive that is away, a STOP and a power cut, and it is one wish, however often it was pressed.
        asked, begun, private = b.own / "now", b.own / "now.begun", False
        while True:
            if word == "due" and safe.busy():                  # the timer comes back in an hour
                return 0
            if asked.exists():
                os.replace(asked, begun)
            wish = begun.exists()
            jobs = ["backup"] if word == "now" or wish else b.due()
            if not jobs:
                return 0
            if not private:
                private_mounts(); private = True
            went = b.attempt(jobs)
            if went is not True:
                return 0 if went is None else 1
            if wish:
                begun.unlink(missing_ok=True)
            if not asked.exists():                             # pressed again in the meantime
                return 0
    private_mounts()
    if word == "setup":
        if len(argv) < 2:
            raise Trouble("That is not a drive.")
        row = {"recovery_key": pick(argv[1], argv[2] if len(argv) > 2 else "", "--yes-windows" in argv[3:])}
        row["name"] = b.recovery()["asked"]
    else:
        config = b.config()
        with mounted(config.get("uuid", ""), RUN + "/drive"):
            repo = os.path.join(RUN, "drive", config["name"])
            if word == "newkey":
                row = {"recovery_key": b.new_key(repo), "name": b.recovery()["asked"]}
            else:
                gen = next((a.partition("=")[2] for a in argv if a.startswith("--gen=")), None)
                row = {"name": b.confirm(repo, typed, "--new" in argv, gen), "removing": bool(b.recovery()["keep"])}
                safe.notice("backup")
    print(json.dumps({"ok": True, **row, "gen": b.recovery()["gen"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

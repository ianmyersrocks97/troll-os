#!/usr/bin/python3 -IB
"""The rescue screen: a plain text menu for when Troll OS does not start. In the start menu it is called Rescue. It also works
from a USB drive with Troll OS on it, for the Troll OS on another drive in the same PC.

Nothing is changed before the person chose it. No drive is ever formatted, and nothing is sent anywhere.
  troll-rescue.py close     locks storage that a rescue screen left open (troll-rescue.service, when it ends)"""
import contextlib
import ctypes
import errno
import filecmp
import getpass
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe

backup = safe.part("troll-backup")
Trouble = backup.Trouble
AT = "/run/troll-rescue"
NEEDED = ("HEXGENIE_BOOT", "HEXGENIE_ROOT_A", "HEXGENIE_ROOT_B", "HEXGENIE_STATE", "HEXGENIE_ESP")
OPENED, MAPPER = "troll-rescue-", Path("/dev/mapper")                  # each job opens the storage under a new name
DRIVE = backup.RUN + "/drive"


def systems(tree):
    """[{name, model, size, id, parts: {PARTLABEL: path}}] of the drives with a Troll OS on them. id: the storage's own ID."""
    out = []
    for disk in tree.get("blockdevices", ()):
        parts = {p["partlabel"]: p for p in disk.get("children") or () if p.get("partlabel")}
        if set(NEEDED) <= parts.keys():
            out.append({"name": disk["name"], "model": str(disk.get("model") or disk["name"]).strip(), "size": int(disk.get("size") or 0),
                        "id": parts["HEXGENIE_STATE"].get("partuuid"), "parts": {n: parts[n]["path"] for n in NEEDED}})
    return out


def answer(question):
    """input() writes its question to the error output, and for this screen that is the system log (troll-rescue.service)."""
    print(question, end="", flush=True)
    return input()


def look():
    code, text = safe.run("lsblk", "-J", "-b", "-o", "NAME,PATH,TYPE,PARTLABEL,PARTUUID,SIZE,MODEL", timeout=30)
    if code:
        raise Trouble("The drives in this PC could not be read.")
    return systems(json.loads(text))


@contextlib.contextmanager
def opened(dev, name, how="ro", fs="ext4"):
    at = f"{AT}/{name}"
    os.makedirs(at, 0o700, exist_ok=True)
    if safe.run("mount", "-t", fs, "-o", how + ",nosuid,nodev,noexec", dev, at, timeout=120)[0]:
        raise Trouble("That part of the drive could not be opened.")
    try:
        yield Path(at)
    finally:
        os.sync()
        safe.run("umount", at, timeout=300)


# ---- the person's storage ------------------------------------------------------------------------------------------
def state_of(system):
    """The storage partition, when it is still the one the person chose. Another drive can have come under the same name."""
    dev = system["parts"]["HEXGENIE_STATE"]
    code, now = safe.run("lsblk", "-d", "-n", "-o", "PARTUUID", dev, timeout=30)
    if code or not system["id"] or now.strip() != system["id"]:
        raise Trouble("The drives in this PC changed. Nothing was opened. Choose the drive again.")
    return dev


def with_passphrase(ask, *argv):
    """cryptsetup with the passphrase from the person, until it is right or they go back."""
    while True:
        secret = ask("The files on this drive are locked. Passphrase (nothing shows, empty to go back): ")
        if not secret:
            raise Trouble("Not opened. Nothing was changed.")
        code = subprocess.run(["cryptsetup", "open", "--type", "luks2", "--key-file=-", *argv], input=secret.encode(), capture_output=True).returncode
        if code == 0:
            return
        if code != 2:
            raise Trouble("The storage could not be opened. The drive may be damaged. Nothing was changed.")
        print("That passphrase is not right. Check Caps Lock. The keys work like a US keyboard here.")


def lock(name):
    """True when that storage is locked again."""
    for n in range(10):
        if not os.path.lexists(MAPPER / name) or safe.run("cryptsetup", "close", name, timeout=60)[0] == 0:
            return True
        if os.path.ismount(AT + "/files"):
            safe.run("umount", AT + "/files", timeout=300)
        time.sleep(1)
    return False


class StillOpen(Trouble):
    """The storage was opened for a job and does not lock again."""


def lock_all():
    """What a job, or a rescue screen that was ended, left open. False: something is still open."""
    left = [p.name for p in MAPPER.glob(OPENED + "*") if not lock(p.name)]
    if left:
        safe.tell("HX_TROLL_RESCUE_OPEN:" + str(len(left)), sys.stderr)
    return not left


def switch_off():
    os.execvp("systemctl", ["systemctl", "poweroff"])


def only_when_locked():
    """While the storage is open nothing else is done here, also after this program was started again: try again, or switch off."""
    while not lock_all():
        print("\nTHE STORAGE WITH THE FILES IS STILL OPEN. It could not be locked again, so nothing else can be done here now.\n"
              "Whoever is at this PC could read the files. Switching the PC off locks them.")
        with contextlib.suppress(KeyboardInterrupt):
            if answer("Press Enter to try to lock it again, or type OFF to switch the PC off: ").strip().upper() == "OFF":
                switch_off()


@contextlib.contextmanager
def storage(system, ask=getpass.getpass):
    """The device with the files, for one job. A locked one is opened with the passphrase from the person and locked again
    when the job ends, however it ends. The next job asks again."""
    dev = state_of(system)
    if safe.run("cryptsetup", "isLuks", dev)[0]:
        yield dev
        return
    name = OPENED + secrets.token_hex(4)
    try:
        with_passphrase(ask, dev, name)
        got = re.search(r"(?m)^\s*device:\s*(\S+)", safe.run("cryptsetup", "status", name)[1])
        if not got or os.path.realpath(got[1]) != os.path.realpath(dev) or state_of(system) != dev:
            raise Trouble("What was opened is not the drive you chose. It was closed again, and nothing was changed.")
        yield str(MAPPER / name)
    finally:
        if not lock(name):
            raise StillOpen("The storage with the files could not be locked again.")


# ---- the command line ----------------------------------------------------------------------------------------------
def is_password(secret, stored):
    """The way login checks it. stored: the second field of a line in /etc/shadow."""
    if not secret or not stored.startswith("$"):
        return False
    crypt = ctypes.CDLL("libcrypt.so.1").crypt
    crypt.restype, crypt.argtypes = ctypes.c_char_p, (ctypes.c_char_p, ctypes.c_char_p)
    return secrets.compare_digest(crypt(secret.encode(), stored.encode()) or b"", stored.encode())


def owners_secret(at):
    """What the login of this PC's owner is checked against, or None. An account that could not log in has no password here either."""
    etc = at / "system/etc/upper"
    one = safe.troll_owner.owner(at / "system/var/upper/lib/troll-os")
    passwd, shadow = (etc / "passwd").read_text(), (etc / "shadow").read_text()
    rows = safe.troll_owner.people(passwd, shadow)
    secret = next((r[3] for r in rows if one and (r[0], r[1]) == (one["name"], one["uid"])), None)
    return secret if secret and may_log_in(one["name"], passwd, shadow) else None


def may_log_in(name, passwd, shadow, today=None):
    """What login looks at besides the password (pam_unix): a shell that is one, an account that did not expire, and a password
    that is not older than it may be."""
    field = lambda text: next((r.split(":") for r in text.splitlines() if r.startswith(name + ":")), [])
    who, row = field(passwd), field(shadow)
    if len(who) != 7 or len(row) != 9 or who[6].rsplit("/", 1)[-1] in ("nologin", "false"):
        return False
    changed, most, idle, ends = (int(row[i]) if row[i].isdigit() else None for i in (2, 4, 6, 7))
    today = int(time.time() // 86400) if today is None else today
    old = changed and most is not None and idle is not None and today - changed > most + idle
    return not (ends is not None and today >= ends or old)


def command_line(system, ask=getpass.getpass):
    """A root shell, only for somebody who could open the files anyway: with the passphrase of locked storage, else with the
    owner's login password. Both are checked on this PC alone. When neither can be checked there is no shell. It ends after ten
    minutes without a key, and the storage is not open in it."""
    print("\nOn this command line a mistake can destroy everything on this PC. Use it only with a helper you trust.")
    dev = state_of(system)
    if safe.run("cryptsetup", "isLuks", dev)[0] == 0:
        with_passphrase(ask, "--test-passphrase", dev)
    else:
        with files(dev) as at:
            try:
                stored = owners_secret(at)
            except OSError:
                stored = None
        if not stored:
            raise Trouble("There is no owner's account on this drive that could log in, so there is no command line.")
        for _ in range(3):
            if is_password(ask("The password the owner of this PC logs in with (nothing shows, empty to go back): "), stored):
                break
            time.sleep(3)
        else:
            raise Trouble("That password is not right. There is no command line without it.")
    # Errors go to the screen too: this service's own go to the log, and bash without them on a terminal shows no prompt and never times out.
    subprocess.run(["bash", "-l"], env={**os.environ, "TMOUT": "600"}, stderr=subprocess.STDOUT)


@contextlib.contextmanager
def files(dev, write=False):
    """Reading must work on a damaged file system too, so the second try changes nothing at all, not even the journal."""
    for how in ("rw",) if write else ("ro", "ro,noload"):
        place = opened(dev, "files", how)
        try:
            at = place.__enter__()
            break
        except Trouble:
            continue
    else:
        raise Trouble("The files could not be opened. Choose  Check the storage with my files , or ask for help before you change anything.")
    try:
        yield at
    finally:
        place.__exit__(None, None, None)


# ---- repair --------------------------------------------------------------------------------------------------------
def fsck(dev, *how):
    """True when the file system is good now."""
    return safe.run("e2fsck", *how, dev, timeout=7200)[0] in (0, 1, 2)


def usable(dev):
    """A system copy that could start: its file system is whole and it has a kernel with its start-up files."""
    if not fsck(dev, "-f", "-n"):
        return None
    with contextlib.suppress(Trouble, OSError):
        with opened(dev, "copy") as at:
            for k in sorted(Path(at, "boot").glob("vmlinuz-*")):
                if k.stat().st_size and Path(at, "boot", "initrd.img-" + k.name[8:]).is_file():
                    return k.name[8:]
    return None


def put_back(src, dst):
    """A start-up file that is missing or changed is written again from this system's own copy. Whole or not at all."""
    if dst.is_file() and not dst.is_symlink() and filecmp.cmp(src, dst, shallow=False):
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(dst.name + ".new")
    shutil.copyfile(src, part)
    with open(part, "rb") as f:
        os.fsync(f.fileno())
    os.replace(part, dst)
    return True


STUB = b'regexp --set=1:hxdisk "^(hd[0-9]+)" "$root"\nset root=$hxdisk,gpt2\nset prefix=($root)/grub\nconfigfile $prefix/grub.cfg\n'


def menu_memory(env, good):
    """The start menu's memory for these usable copies. env: what could still be read. good: {"A": kernel or None, "B": ...}"""
    order = env.get("ORDER") if env.get("ORDER") in ("A B", "B A") else "A B"
    new = {"ORDER": order, **{f"{s}_OK": str(int(bool(k))) for s, k in good.items()}, "A_TRY": "0", "B_TRY": "0", "HX_NEXT": "", "HX_DRAWN": ""}
    return {**new, **{f"HX_KVER_{s}": k for s, k in good.items() if k}, **{k: env[k] for k in ("HX_GFX_A", "HX_GFX_B") if k in env}}


def repair(system, root=Path("/"), say=print):
    """Everything that is needed to start, checked and put back. The person's files are only checked."""
    parts = system["parts"]
    say("Checking the two copies of the system. This takes a few minutes.")
    good = {s: usable(parts["HEXGENIE_ROOT_" + s]) for s in "AB"}
    for s, k in good.items():
        say(f"  Copy {s}: " + ("good" if k else "not usable, or never filled"))
    if not any(good.values()):
        raise Trouble("Neither copy of the system is usable. Your files may still be fine: copy them to another drive, then install Troll OS again.")
    if not fsck(parts["HEXGENIE_BOOT"], "-f", "-p") and not fsck(parts["HEXGENIE_BOOT"], "-f", "-y"):
        raise Trouble("The start-up area is damaged and could not be repaired. Copy your files to another drive, then install Troll OS again.")
    with opened(parts["HEXGENIE_BOOT"], "boot", "rw") as at:
        if put_back(root / "boot/grub/grub.cfg", at / "grub/grub.cfg"):
            say("  The start menu was put back.")
        env, spare = {}, safe.part("troll-spare")
        memory = at / "grub/grubenv"
        with contextlib.suppress(Exception):
            env = spare.read_env(memory)
        if not env or memory.stat().st_size != 1024:
            memory.unlink(missing_ok=True)
            if safe.run("grub-editenv", memory, "create")[0]:
                raise Trouble("The start menu's memory could not be made.")
            say("  The start menu's memory was made again.")
        spare.set_env(*(f"{k}={v}" for k, v in menu_memory(env, good).items()), env=memory)
    safe.run("fsck.vfat", "-a", parts["HEXGENIE_ESP"], timeout=600)
    with opened(parts["HEXGENIE_ESP"], "esp", "rw", "vfat") as at:
        stub = Path(AT, "stub"); stub.write_bytes(STUB)
        lib, changed = root / "usr/lib", 0
        for folder in ("EFI/BOOT", "EFI/debian"):
            for src, name in ((lib / "grub/x86_64-efi-signed/grubx64.efi.signed", "grubx64.efi"), (lib / "shim/mmx64.efi.signed", "mmx64.efi"), (stub, "grub.cfg")):
                changed += put_back(src, at / folder / name)
        changed += put_back(lib / "shim/shimx64.efi.signed", at / "EFI/BOOT/BOOTX64.EFI")
        if changed:
            say(f"  {changed} start-up files were put back.")
    say("The start is repaired. Your files were not touched.")
    return good


def check_files(dev, ask):
    if fsck(dev, "-f", "-p"):
        return print("The storage with your files is in order.")
    print("The storage with your files has damage that needs decisions. Copy your files to another drive FIRST, if you have not.")
    if ask("Repair it now? Files that are damaged can be lost. Type REPAIR to go on: ") == "REPAIR":
        print("Repaired." if fsck(dev, "-f", "-y") else "It could not be repaired completely.")


# ---- copying off ---------------------------------------------------------------------------------------------------
def copy_all(src, dst, say=print, keep=0):
    """Every file it can read, while more than keep bytes stay free. Returns [names that could not be copied]. Links are left
    out: they mean nothing elsewhere."""
    bad, count = [], 0
    def failed(exc):
        bad.append(str(exc.filename))
    for base, dirs, names in os.walk(src, onerror=failed):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(base, d)) and not os.path.join(base, d).endswith(("/.cache", "/Trash")))
        here = os.path.relpath(base, src)
        to = os.path.join(dst, *(re.sub(r'[<>:"\\|?*\x00-\x1f]', "_", p) for p in here.split("/")) if here != "." else ())
        try:
            os.makedirs(to, exist_ok=True)
        except OSError:
            bad.append(base); dirs.clear()
            continue
        for name in names:
            a, b = os.path.join(base, name), os.path.join(to, re.sub(r'[<>:"\\|?*\x00-\x1f]', "_", name))
            if not os.path.isfile(a) or os.path.islink(a):
                continue
            try:
                n = 1
                while os.path.lexists(b):            # two names that became the same one
                    n += 1; b = re.sub(r"( \(\d+\))?$", f" ({n})", b)
                if backup.free(dst) - os.path.getsize(a) < keep:
                    raise OSError(errno.ENOSPC, "full")
                shutil.copyfile(a, b)
                with contextlib.suppress(OSError):
                    os.utime(b, ns=(os.stat(a).st_atime_ns, os.stat(a).st_mtime_ns))
                if os.path.getsize(a) != os.path.getsize(b):
                    raise OSError
                count += 1
                if count % 500 == 0:
                    say(f"  {count} files copied")
            except OSError as exc:
                bad.append(a)
                with contextlib.suppress(OSError):
                    os.unlink(b)
                if exc.errno == errno.ENOSPC:
                    raise Trouble(f"The other drive is full. {count} files were copied. Use a bigger drive for the rest.") from None
    return bad, count


# ---- asking --------------------------------------------------------------------------------------------------------
def choose(rows, title):
    print("\n" + title)
    for n, row in enumerate(rows, 1):
        print(f"  {n}  {row}")
    print("  0  Go back")
    while True:
        text = answer("Type a number, then press Enter: ").strip()
        if text.isdigit() and int(text) <= len(rows):
            return int(text) - 1 if int(text) else None


def other_drive(title):
    every = backup.drives(backup.lsblk(), backup.has_windows)
    rows = [d for d in every if not d["problem"]]
    for d in every:
        if d["problem"]:
            print(f"Not possible: {d['name']}. {d['problem']}")
    if not rows:
        raise Trouble("There is no other drive to use. Plug one in, wait ten seconds and choose this again.")
    n = choose([f"{d['name']}, {d['size'] // 10**9} GB" for d in rows], title)
    return rows[n] if n is not None else None


def place_on(drive):
    """The folder to write in, by the same rules as for backups: where Windows is or could be, a folder the person chose, and a
    typed yes. None: they went back."""
    if not drive["windows"]:
        return Path(DRIVE, *backup.allowed_place(drive, "", False))
    with backup.mounted(drive["uuid"], DRIVE, write=False):
        names = [n for n in backup.folders(DRIVE) if not backup.of_windows(n)]
    if not names:
        raise Trouble("There may be Windows on that drive, and it has no folder of your own to write in. Use another drive.")
    n = choose(names, "There may be Windows on that drive. In which folder may new files be written? Nothing there is changed or erased.")
    if n is None:
        return None
    yes = answer(f"\nThis writes to a Windows drive, only in a new folder or file inside  {names[n]} .\nType YES to go on: ") == "YES"
    return Path(DRIVE, *backup.allowed_place(drive, names[n], yes))


def keep_free(drive):
    """Windows needs room to start, so its drive gets the same reserve as with backups. On any other drive only the end is left."""
    return backup.SPARE if drive["windows"] else 64 << 20


def copy_off(system):
    target = other_drive("Copy your files to which drive? Nothing on it is erased.")
    place = target and place_on(target)
    if not place:
        return
    with storage(system) as dev, files(dev) as at, backup.mounted(target["uuid"], DRIVE):
        if backup.pending(at):
            raise Trouble("Putting a backup back was cut short, so your files are in two places. Choose  Put a backup back  first.")
        home = at / "home"
        size = sum(os.lstat(os.path.join(b, f)).st_size for b, _, fs in os.walk(home) for f in fs)
        keep = keep_free(target)
        if size + keep > backup.free(place):
            print(f"That drive has too little free space for everything ({size // 10**9 + 1} GB are needed). It copies what fits.")
        to = place / time.strftime("Troll OS files %Y-%m-%d %H-%M-%S")
        os.mkdir(to)
        bad, count = copy_all(home, to, keep=keep)
        on_the_drive(place)
        if bad:
            (to / "NOT COPIED.txt").write_text("\n".join(x.removeprefix(str(home)) for x in bad), "utf-8", "replace")
    print(f"\n{count} files are now in the folder  {to.name} ." + (f" {len(bad)} could not be read. Their names are in  NOT COPIED.txt ." if bad else ""))


def on_the_drive(place):
    """Everything written there has really arrived, or Trouble. A drive can fail long after a program wrote to it."""
    fd = os.open(place, os.O_RDONLY | os.O_DIRECTORY)
    try:
        if ctypes.CDLL(None, use_errno=True).syncfs(fd):
            raise Trouble("The drive did not take everything that was written to it. Do not rely on this copy. Use another drive.")
    finally:
        os.close(fd)


def settle(at):
    """A restore that was cut short: on, or back. True when there was one."""
    if not backup.pending(at):
        return False
    print("\nPutting a backup back was cut short here. Nothing is lost.")
    n = choose(["Finish it: the files from the backup take their place", "Undo it: everything as it was before"], "What do you want?")
    if n is None:
        print("Nothing was changed. Troll OS does not start normally until one of the two is done.")
    else:
        backup.finish_restore(str(at), undo=n == 1)
        print("Done. Everything is as it was before the restore." if n else "Done. Everything from the backup is back.", "Restart the PC.")
    return True


def bring_back(system):
    with safe.only_one("backup"), storage(system) as dev:
        put_back_from(dev)


def which_backup(store):
    """The one the person chooses, or None. One with a gap is never in the first list, only behind an entry that says so."""
    good, gaps = store.snapshots(), store.snapshots(backup.PARTIAL)
    if not good and not gaps:
        raise Trouble("There is no finished backup in that place.")
    day = lambda r: r["time"][:16].replace("T", " at ")
    if good:
        good = good[:15]
        n = choose([*map(day, good), *([f"Show the backups in which something is missing. The newest of those is from {day(gaps[0])}"] if gaps else [])],
                   "Which day? The first one is the newest without a known gap.")
        if n is None or n < len(good):
            return n if n is None else good[n]
    else:
        print("\nThere is no complete backup in that place. In every one there something is missing.")
    print("\nSOMETHING IS MISSING in each of these: files that could not be read, or a safe copy of a database that was in use. Such a database may\n"
          "not open, or may hold a change that was only half done. Everything else in them is there.")
    n = choose([day(r) for r in gaps[:15]], "Which day? The first one is the newest.")
    return None if n is None else gaps[n]


def put_back_from(dev):
    with files(dev, write=True) as at:
        if settle(at):
            return
    source = other_drive("On which drive is the backup?")
    if not source:
        return
    with backup.mounted(source["uuid"], DRIVE, write=False):
        found = backup.find_backups(DRIVE)
        if not found:
            raise Trouble("There is no Troll OS backup on that drive.")
        n = 0 if len(found) == 1 else choose([os.path.basename(f) for f in found], "Which backup?")
        if n is None:
            return
        with files(dev, write=True) as at:
            work = at / "restore-work"
            shutil.rmtree(work, ignore_errors=True)
            try:
                store = backup.Store(found[n], backup.typed_key(getpass.getpass("Recovery key from your paper (nothing shows, dashes do not matter): ")), work)
                row = which_backup(store)
                if row is None:
                    return
                replace = backup.in_use(at)
                if replace and answer("\nThere are already files on this PC. On a new PC those are only the ones Troll OS made itself. They are moved aside, not deleted, and the backup takes their place.\nType REPLACE to go on: ") != "REPLACE":
                    return print("Stopped. Nothing was changed.")
                got = backup.restore(store, str(at), row["id"], replace)
            finally:
                shutil.rmtree(work, ignore_errors=True)
    print("\nWhat is in the backup of" if backup.PARTIAL in (row.get("tags") or ()) else "\nEverything from the backup of", got["from"][:10], "is back. Restart the PC and log in with the name and password from that time.\n"
          "Then set backups up again in Trollie, under Safety. What was here before is kept in the storage, in", os.path.basename(got["aside"]), ".")


def log_facts(text):
    """The log without what programs wrote: that can be a sentence, a file name or a password somebody typed. Only the kernel and
    systemd are quoted."""
    out = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
            when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(row["__REALTIME_TIMESTAMP"]) // 10**6))
        except (ValueError, KeyError, TypeError):
            continue
        system = row.get("_TRANSPORT") == "kernel" or row.get("_PID") == "1"
        who = "kernel" if row.get("_TRANSPORT") == "kernel" else row.get("_COMM") or row.get("SYSLOG_IDENTIFIER") or "?"
        out.append(f"{when} {who} priority {row.get('PRIORITY')}" + (f": {row.get('MESSAGE')}" if system else ""))
    return "\n".join(out)[-400_000:] + "\n"


def collect(system):
    print("\nThis writes one text file to a drive you choose. Nothing is sent anywhere. It holds the start-up settings, the list of drives and\n"
          "the last 3000 warnings of the system log: the words of the system itself, and from every other program only its name and the time.\n"
          "Names of apps and drives can be in there. Read it before you give it to somebody.")
    target = other_drive("Write it to which drive?")
    place = target and place_on(target)
    if not place:
        return
    out = []
    def part(title, *argv):
        out.append(f"==== {title}\n{safe.run(*argv, timeout=120)[1][-400_000:]}\n")
    part("drives", "lsblk", "-o", "NAME,SIZE,TYPE,FSTYPE,PARTLABEL,MODEL")
    part("this start", "dmesg", "--level=emerg,alert,crit,err,warn")
    with contextlib.suppress(Trouble):
        with opened(system["parts"]["HEXGENIE_BOOT"], "boot") as at:
            part("start menu", "grub-editenv", at / "grub/grubenv", "list")
    try:
        with storage(system) as dev, files(dev) as at:
            var = at / "system/var/upper"
            out.append("==== system log\n" + log_facts(safe.run("journalctl", "-D", var / "log/journal", "-p", "warning", "-n", "3000", "--no-pager", "-o", "json", timeout=120)[1]))
            home = var / "lib/troll-os"
            out.append("==== what went wrong\n" + "\n".join(str(r) for r in safe.notes(home)))
            for f in sorted((home / "crashes").glob("*.txt")) if (home / "crashes").is_dir() else ():
                out.append(f"==== {f.name}\n{f.read_text('utf-8', 'replace')[:65536]}")
    except Trouble as exc:
        out.append("==== the storage was not opened: " + str(exc))
    with backup.mounted(target["uuid"], DRIVE):
        name, text = time.strftime("Troll OS report %Y-%m-%d %H-%M-%S.txt"), "\n".join(out).encode("utf-8", "replace")
        if backup.free(place) - len(text) < keep_free(target):
            raise Trouble("That drive is too full. Nothing was written.")
        with open(place / name, "xb") as f:                          # never over a file that is there
            f.write(text); f.flush(); os.fsync(f.fileno())
    print("\nThe report is on that drive:", name)


def graphics(system):
    with opened(system["parts"]["HEXGENIE_BOOT"], "boot", "rw") as at:
        safe.part("troll-spare").set_env("HX_GFX_A=basic", "HX_GFX_B=basic", env=at / "grub/grubenv")
    print("The next start uses the basic screen, without the graphics card's driver.")


def check_storage(system):
    with storage(system) as dev:
        check_files(dev, input)


DARK = """
  WHY YOU SEE THIS: the last starts showed no picture, also on the basic and the safe screen, or ended before they could.
  Your files are fine. Restarting tries again. If this screen comes back, try another screen or cable, or  Repair the start .
  If the PC ever hangs with nothing on the screen, hold its power button for ten seconds: that is the only way out of it."""


def main():
    if sys.argv[1:] == ["close"]:
        lock_all()
        return
    backup.private_mounts()
    os.makedirs(AT, 0o700, exist_ok=True)
    safe.run("udevadm", "settle", "--timeout=20")
    safe.tell("HX_TROLL_RESCUE:ready", sys.stderr)
    own = Path("/run/troll-disk/rescue")
    own = own.read_text().strip() if own.is_file() else ""
    system, dark = None, "troll.dark" in Path("/proc/cmdline").read_text().split()
    while True:
        only_when_locked()
        os.system("clear")
        if dark:
            print(DARK)
        try:
            found = look()
            if not found:
                print("There is no complete Troll OS on any drive in this PC.")
            system = next((s for s in found if system and (s["name"], s["id"]) == (system["name"], system["id"])), None) or (found[0] if len(found) == 1 else None)
            if found and not system:
                n = choose([f"{s['model']}, {s['size'] // 10**9} GB" + (" (the drive this screen was started from)" if s["name"] == own else "") for s in found],
                           "More than one drive has Troll OS. Which one needs help?")
                if n is None:
                    continue
                system = found[n]
            jobs = [("Repair the start", lambda: repair(system)), ("Use the basic screen next time (for a black screen)", lambda: graphics(system)),
                    ("Copy my files to another drive", lambda: copy_off(system)), ("Check the storage with my files", lambda: check_storage(system)),
                    ("Put a backup back", lambda: bring_back(system)), ("Write a report for a helper", lambda: collect(system)), ("Command line, for a helper", lambda: command_line(system))] if system else []
            jobs += [("Restart the PC", lambda: os.execvp("systemctl", ["systemctl", "reboot"])), ("Switch the PC off", switch_off)]
            print("\n  TROLL OS RESCUE" + (f"        Drive: {system['model']}" if system else "") + "\n  Nothing changes until you choose it.")
            n = choose([j[0] for j in jobs], "What do you want to do?")
            if n is not None:
                jobs[n][1]()
                safe.tell("HX_TROLL_RESCUE:" + json.dumps({"job": n + 1, "ok": True}), sys.stderr)
        except StillOpen:
            safe.tell("HX_TROLL_RESCUE:" + json.dumps({"ok": False, "why": "StillOpen"}), sys.stderr)
            continue
        except safe.InUse:
            print("\nAnother rescue screen is at work on the backup. Wait until it is done.")
        except (Trouble, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            safe.tell("HX_TROLL_RESCUE:" + json.dumps({"ok": False, "why": type(exc).__name__}), sys.stderr)
            print("\n" + (str(exc) if isinstance(exc, Trouble) else f"That did not work ({type(exc).__name__}: {exc})."))
        except (KeyboardInterrupt, EOFError):
            continue
        answer("\nPress Enter to go back to the menu.")


if __name__ == "__main__":
    main()

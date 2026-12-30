#!/usr/bin/python3 -IB
"""Fill the other system slot with a checked copy of the running one, so a broken start has something to fall back to.

The running system is read-only, so its partition does not change while it is copied. The other slot stays marked as
not usable until every byte has been read back and matches. A power cut only means the copy continues next time."""
import fcntl
import json
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path

CHUNK = 4 << 20
ENV = Path("/boot/grub/grubenv")


def size(fd):
    return os.lseek(fd, 0, os.SEEK_END)


def copy(src, dst, total, chunk=CHUNK):
    """Writes only what differs, so an interrupted copy continues where it was."""
    wrote = 0
    for at in range(0, total, chunk):
        want = os.pread(src, min(chunk, total - at), at)
        if os.pread(dst, len(want), at) != want:
            view = memoryview(want)
            while view:
                n = os.pwrite(dst, view, at + len(want) - len(view))
                view, wrote = view[n:], wrote + n
        for fd in (src, dst):
            os.posix_fadvise(fd, 0, at, os.POSIX_FADV_DONTNEED)
    os.fsync(dst)
    return wrote


def same(src, dst, total, chunk=CHUNK):
    os.posix_fadvise(dst, 0, 0, os.POSIX_FADV_DONTNEED)  # from the drive, not from memory
    for at in range(0, total, chunk):
        n = min(chunk, total - at)
        want = os.pread(src, n, at)
        if len(want) != n or os.pread(dst, n, at) != want:
            return False
        for fd in (src, dst):
            os.posix_fadvise(fd, 0, at, os.POSIX_FADV_DONTNEED)
    return True


def read_env(env=ENV):
    out = subprocess.run(["grub-editenv", str(env), "list"], capture_output=True, text=True, check=True).stdout
    return dict(r.split("=", 1) for r in out.splitlines() if "=" in r)


def set_env(*pairs, env=ENV):
    """In place, like GRUB itself: GRUB cannot read a file that was moved but not yet settled on the drive. Locked from reading to
    writing, so of two that change something at once neither undoes the other."""
    with env.open("r+b") as f, tempfile.TemporaryDirectory() as tmp:
        fcntl.flock(f, fcntl.LOCK_EX)
        new = Path(tmp, "env")
        new.write_bytes(f.read()); f.seek(0)
        subprocess.run(["grub-editenv", str(new), "set", *pairs], check=True, timeout=60)
        blob = new.read_bytes()
        if os.fstat(f.fileno()).st_size != len(blob):
            raise ValueError("start-up settings have the wrong size")
        f.write(blob); f.flush(); os.fsync(f.fileno())


def other_slot(slot, root_dev, sys=Path("/sys")):
    """The other slot on the same drive as the running system, never one on another drive."""
    drive = (sys / f"dev/block/{os.major(root_dev)}:{os.minor(root_dev)}").resolve().parent
    name = "HEXGENIE_ROOT_" + "BA"["AB".index(slot)]
    found = [p.parent.name for p in drive.glob("*/partition") if f"PARTNAME={name}" in (p.parent / "uevent").read_text().split()]
    if len(found) != 1:
        raise ValueError("the other slot was not found on this drive")
    return "/dev/" + found[0]


def one_drive(devs, sys=Path("/sys")):
    """Every device number is a partition of the same drive. The start-up settings must never be another drive's."""
    drives = {(sys / f"dev/block/{os.major(d)}:{os.minor(d)}").resolve().parent for d in devs}
    if len(drives) != 1:
        raise ValueError("the start-up area belongs to another drive, so nothing was changed")


def kernel_too(slot, other, env):
    """The start menu's note of which kernel a copy has goes along with the copy (troll-update.py)."""
    return f"HX_KVER_{other}=" + kernel if (kernel := env.get("HX_KVER_" + slot)) else None


def forgotten(slot):
    """What the start menu remembers about how this copy's old content started (grub.cfg). For new content it is not true."""
    return [f"HX_PRE_{slot}=", f"HX_EARLY_{slot}=", f"HX_GFX_{slot}="]


def fill(slot, src, dst, env=ENV):
    """src and dst are open files. Returns what happened."""
    other = "BA"["AB".index(slot)]
    total = size(src)
    if not total or size(dst) != total:
        raise ValueError("the two slots differ in size")
    set_env(f"{other}_OK=0", env=env)
    wrote = copy(src, dst, total)
    if not same(src, dst, total):
        raise ValueError("the second copy does not match, it stays switched off")
    kernel = kernel_too(slot, other, read_env(env))
    set_env(*([kernel] if kernel else []), *forgotten(other), f"{other}_OK=1", f"{other}_TRY=0", env=env)
    return {"pass": True, "from": slot, "wrote_mib": wrote >> 20}


def tell(line):
    print(line, flush=True)
    try:
        with open("/dev/ttyS0", "w") as tty:
            tty.write("\n" + line + "\n")
    except OSError:
        pass


def main():
    slot = re.search(r"rauc\.slot=([AB])\b", Path("/proc/cmdline").read_text())[1]
    one_drive([os.stat("/").st_dev, os.stat("/boot").st_dev])
    if read_env().get("BA"["AB".index(slot)] + "_OK") == "1":
        return tell("HX_TROLL_SPARE:" + json.dumps({"pass": True, "already": True}))
    if not os.statvfs("/").f_flag & os.ST_RDONLY:
        raise SystemExit("the running system is not read-only, so it cannot be copied safely")
    dev = os.stat("/").st_dev
    src = os.open(f"/dev/block/{os.major(dev)}:{os.minor(dev)}", os.O_RDONLY)
    dst = os.open(other_slot(slot, dev), os.O_RDWR | os.O_EXCL)  # O_EXCL: refused while anything uses it
    if not all(stat.S_ISBLK(os.fstat(fd).st_mode) for fd in (src, dst)):
        raise SystemExit("not a drive")
    tell("HX_TROLL_SPARE_START:")
    tell("HX_TROLL_SPARE:" + json.dumps(fill(slot, src, dst)))


if __name__ == "__main__":
    main()

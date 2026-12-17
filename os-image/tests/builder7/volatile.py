"""Disposable QEMU overlay on an existing Linux tmpfs. No mount or cache-policy change."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil
import stat

SHM = Path("/dev/shm")
GIB = 1 << 30


def need(ok, message):
    if not ok:
        raise ValueError(message)


def available():
    raw = Path("/proc/meminfo").read_text(encoding="ascii")
    row = re.search(r"(?m)^MemAvailable:\s+(\d+) kB$",raw)
    need(row is not None, "missing memory measurement")
    return int(row[1]) * 1024


def qualify(lines, free, memory, vm):
    mounts = [line for line in lines if line.split()[4] == "/dev/shm"]
    need(len(mounts) == 1 and " - tmpfs " in mounts[0]
         and {"rw","nodev","nosuid"} <= set(mounts[0].split()[5].split(",")), "unsafe temporary filesystem")
    need(vm in (4,6) and free >= 7*GIB and memory >= (vm+12)*GIB, "temporary storage headroom")
    return dict(filesystem="tmpfs",vm_gib=vm,free_before=free,available_before=memory)


def resources(vm):
    need(SHM.resolve(strict=True) == SHM and SHM.is_dir() and bool(SHM.stat().st_mode & stat.S_ISVTX)
         and os.getuid() == os.geteuid() == 1000, "wrong temporary storage")
    return qualify(Path("/proc/self/mountinfo").read_text().splitlines(),
                   shutil.disk_usage(SHM).free, available(), vm)


def directory(token):
    need(type(token) is str and re.fullmatch("[0-9a-f]{32}",token), "trial identity")
    return SHM/("hexgenie-build-"+token)


def private(path):
    s = path.lstat()
    need(path.resolve(strict=True) == path and stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid()
         and stat.S_IMODE(s.st_mode) == 0o700, "scratch changed")
    return s.st_dev, s.st_ino


@contextmanager
def fresh(base, trial, guard, witness, vm=4):
    guard(trial)
    witness["volatile"] = resources(vm)
    work = directory(witness["challenge"])
    need(work.parent == SHM and not os.path.lexists(work), "temporary name occupied")
    work.mkdir(mode=0o700)
    origin = private(work)
    scratch = work/"tmp"
    child = None
    try:
        scratch.mkdir(mode=0o700)
        child = private(scratch)
        def check(candidate):
            need(candidate == work and private(work) == origin and private(scratch) == child, "scratch identity")
            need(not os.path.lexists(work/"STOP") and not os.path.lexists(scratch/"STOP"), "STOP")
            guard(trial)
            need(available() > 3*GIB and shutil.disk_usage(SHM).free > GIB, "low memory while building")
        check(work)
        yield scratch, check
    finally:
        need(private(work) == origin, "scratch parent replaced")
        if os.path.lexists(scratch):
            need(private(scratch) == child, "scratch replaced")
            base.clean(scratch,work)
        work.rmdir()
        need(not os.path.lexists(work), "temporary storage residue")
        witness["cleaned"] = True

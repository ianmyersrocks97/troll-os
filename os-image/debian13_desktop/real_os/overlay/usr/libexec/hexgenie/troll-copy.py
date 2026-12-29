#!/usr/bin/python3 -IB
"""Copy to Troll OS: the files chosen in Files (Open With) go to ~/From Windows. Any size. STOP ends it.

A copy has no name at all while it is written, and gets one when it is whole. So a half file is never seen, nothing is left
behind after a power cut, and a file that is already there is never opened, replaced or deleted. Some drives cannot do that.
There the copy is written under a hidden name of its own, .troll-copy-*.part, and only a power cut can leave that behind.
"""
import errno
import os
import secrets
import shutil
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_apps

CHUNK = 8 << 20
SPARE = 1 << 30


CANNOT = (errno.EOPNOTSUPP, errno.ENOSYS, errno.EINVAL, errno.EISDIR, errno.EPERM)     # how file systems say they have no such thing


def give_name(publish, name, stopped):
    """The finished file gets the first free name. The kernel refuses a name that is taken, also by a link or a second copy."""
    stem, suffix, out, n = Path(name).stem, Path(name).suffix, name, 1
    while True:
        if stopped():
            raise troll_apps.Refused("STOP ended the copy.")
        try:
            publish(out)
            return out
        except FileExistsError:
            n += 1
            out = f"{stem} ({n}){suffix}"


def fill(src, dst, size, name, stopped):
    while chunk := src.read(CHUNK):
        if stopped():
            raise troll_apps.Refused("STOP ended the copy.")
        dst.write(chunk)
    dst.flush()
    os.fsync(dst.fileno())
    if os.fstat(dst.fileno()).st_size != size:
        raise troll_apps.Refused(f"{name} changed while it was copied.")


def without_a_name(src, at, size, name, stopped):
    with open(os.open(".", os.O_TMPFILE | os.O_WRONLY, 0o666, dir_fd=at), "wb") as dst:
        fill(src, dst, size, name, stopped)
        return give_name(lambda out: os.link(f"/proc/self/fd/{dst.fileno()}", out, dst_dir_fd=at), name, stopped)


def with_a_hidden_name(src, at, size, name, stopped):
    part = f".troll-copy-{secrets.token_hex(8)}.part"
    with open(os.open(part, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o666, dir_fd=at), "wb") as dst:
        try:
            fill(src, dst, size, name, stopped)
            return give_name(lambda out: troll_apps.rename(part, out, troll_apps.NOREPLACE, at), name, stopped)
        except OSError as exc:
            if exc.errno in CANNOT:
                raise troll_apps.Refused("The drive with that folder cannot keep files that are already there safe, so nothing was copied into it.") from None
            raise
        finally:
            try:                                          # still under that name: it is ours, and it did not get its real one
                if os.path.samestat(os.stat(part, dir_fd=at, follow_symlinks=False), os.fstat(dst.fileno())):
                    os.unlink(part, dir_fd=at)
            except FileNotFoundError:
                pass


def copy(source, folder, stopped=lambda: False):
    source, folder = Path(source), Path(folder)
    if not source.is_file():
        raise troll_apps.Refused(f"{source.name} is not a file. Drag folders across in Files.")
    size = source.stat().st_size
    folder.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free < size + SPARE:
        raise troll_apps.Refused(f"There is not enough room for {source.name} ({size >> 20} MB).")
    try:
        at = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        raise troll_apps.Refused(f"“{folder.name}” is not a normal folder, so nothing was copied into it.") from None
    try:
        with open(source, "rb") as src:
            try:
                name = without_a_name(src, at, size, source.name, stopped)
            except OSError as exc:
                if exc.errno not in CANNOT:
                    raise
                src.seek(0)
                name = with_a_hidden_name(src, at, size, source.name, stopped)
        try:
            os.fsync(at)                                  # the name too is on the drive now
        except OSError as exc:
            if exc.errno not in CANNOT:
                raise
        return folder / name
    finally:
        os.close(at)


def main(argv):
    folder = Path.home() / "From Windows"
    done, failed = 0, []
    if argv:
        troll_apps.notify("Copying to Troll OS", f"{len(argv)} file(s). Super+Escape stops it.")
    for name in argv:
        try:
            copy(name, folder, troll_apps.marked)
            done += 1
        except (troll_apps.Refused, OSError) as exc:
            failed.append(str(exc))
    troll_apps.notify(f"Copied {done} of {len(argv)} to Troll OS", "; ".join(failed)[:200] or "They are in “From Windows”.")
    return 1 if failed or not argv else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

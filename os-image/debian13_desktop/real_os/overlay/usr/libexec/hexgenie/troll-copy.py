#!/usr/bin/python3 -IB
"""Copy to Troll OS: the files chosen in Files (Open With) go to ~/From Windows. Any size. STOP ends it.

A copy has no name at all while it is written, and gets one when it is whole. So a half file is never seen, nothing is left
behind after a power cut, and a file that is already there is never opened, replaced or deleted.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_apps

CHUNK = 8 << 20
SPARE = 1 << 30


def give_name(fd, at, name):
    """The finished file gets the first free name. The kernel refuses a name that is taken, also by a link or a second copy."""
    stem, suffix, out, n = Path(name).stem, Path(name).suffix, name, 1
    while True:
        try:
            os.link(f"/proc/self/fd/{fd}", out, dst_dir_fd=at)
            return out
        except FileExistsError:
            n += 1
            out = f"{stem} ({n}){suffix}"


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
        with open(source, "rb") as src, open(os.open(".", os.O_TMPFILE | os.O_WRONLY, 0o666, dir_fd=at), "wb") as dst:
            while chunk := src.read(CHUNK):
                if stopped():
                    raise troll_apps.Refused("STOP ended the copy.")
                dst.write(chunk)
            dst.flush()
            os.fsync(dst.fileno())
            if os.fstat(dst.fileno()).st_size != size:
                raise troll_apps.Refused(f"{source.name} changed while it was copied.")
            if stopped():
                raise troll_apps.Refused("STOP ended the copy.")
            return folder / give_name(dst.fileno(), at, source.name)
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
    subprocess.run(["sync"], timeout=600, check=False)
    return 1 if failed or not argv else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

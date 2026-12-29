#!/usr/bin/python3 -IB
"""Copy to Troll OS: the files chosen in Files (Open With) go to ~/From Windows. Any size. STOP ends it.

A copy is written under another name and renamed when it is whole, so a half file never looks finished.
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


def free_name(folder, name):
    out, stem, suffix, n = folder / name, Path(name).stem, Path(name).suffix, 1
    while out.exists():
        n += 1
        out = folder / f"{stem} ({n}){suffix}"
    return out


def copy(source, folder, stopped=lambda: False):
    source, folder = Path(source), Path(folder)
    if not source.is_file():
        raise troll_apps.Refused(f"{source.name} is not a file. Drag folders across in Files.")
    size = source.stat().st_size
    folder.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free < size + SPARE:
        raise troll_apps.Refused(f"There is not enough room for {source.name} ({size >> 20} MB).")
    part = folder / f".{source.name}.part"
    try:
        with open(source, "rb") as src, open(part, "wb") as dst:
            while chunk := src.read(CHUNK):
                if stopped():
                    raise troll_apps.Refused("STOP ended the copy.")
                dst.write(chunk)
            dst.flush()
            os.fsync(dst.fileno())
        if part.stat().st_size != size:
            raise troll_apps.Refused(f"{source.name} changed while it was copied.")
        out = free_name(folder, source.name)
        os.rename(part, out)
    finally:
        part.unlink(missing_ok=True)
    return out


def main(argv):
    folder = Path.home() / "From Windows"
    done, failed = 0, []
    if argv:
        troll_apps.notify("Copying to Troll OS", f"{len(argv)} file(s). Super+Escape stops it.")
    for name in argv:
        try:
            copy(name, folder, lambda: os.path.lexists(troll_apps.STOP_MARKER))
            done += 1
        except (troll_apps.Refused, OSError) as exc:
            failed.append(str(exc))
    troll_apps.notify(f"Copied {done} of {len(argv)} to Troll OS", "; ".join(failed)[:200] or "They are in “From Windows”.")
    subprocess.run(["sync"], timeout=600, check=False)
    return 1 if failed or not argv else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

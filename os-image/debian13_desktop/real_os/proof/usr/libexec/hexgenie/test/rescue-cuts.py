#!/usr/bin/python3 -IB
"""Virtual-machine test only. The real rescue screen. With troll-safety=cut-restore it stops for a while after every rename of a
restore, so that proof/safety_proof.py can pull the plug exactly there. The rename itself is the real one. It also says which
storage's files are in which place after it: a fingerprint of the accounts, the owner's note and the marks of safety-guest.py."""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import troll_safe as safe

rescue = safe.part("troll-rescue")


KNOWN_BY = ("passwd", "shadow", "machine-id", "lib/troll-os/owner.json", "lib/hx-newer", "hx-newer", "trolltest/newer-than-the-backup.txt")


def whose(at):
    """A fingerprint, or None when nothing is there."""
    if not os.path.lexists(at):
        return None
    h = hashlib.sha256()
    for name in KNOWN_BY:
        p = Path(at, name)
        h.update(f"{name}\0{p.read_bytes() if p.is_file() else None}\0".encode())
    return h.hexdigest()[:16]


def slow(move, finish):
    at = {}
    def begin(state, undo=False):
        row = rescue.backup.pending(state)
        at.update({"live": Path(state), "staged": Path(state, "restore.part/all"), **({"aside": Path(state, row["aside"])} if row else {})})
        return finish(state, undo)
    def one(a, b):
        move(a, b)
        short = lambda p: next(f"{k}/{Path(p).relative_to(at[k])}" for k in ("staged", "aside", "live") if k in at and Path(p).is_relative_to(at[k]))
        safe.tell("HX_TROLL_MOVED:" + json.dumps([short(a), short(b), {p: {k: whose(d / p) for k, d in at.items()} for p in rescue.backup.PARTS}]))
        time.sleep(40)
    return one, begin


if __name__ == "__main__":
    if any(b"troll-safety=cut-restore" in p.read_bytes() for p in Path("/sys/firmware/dmi/entries").glob("11-*/raw")):
        rescue.backup.move, rescue.backup.finish_restore = slow(rescue.backup.move, rescue.backup.finish_restore)
    rescue.main()

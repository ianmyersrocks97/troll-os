#!/usr/bin/python3 -IB
"""Virtual-machine test only. The real rescue screen. With troll-safety=cut-restore it stops for a while after every rename of a
restore, so that proof/safety_proof.py can pull the plug exactly there. The rename itself is the real one."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import troll_safe as safe

rescue = safe.part("troll-rescue")


def slow(move):
    def one(a, b):
        move(a, b)
        safe.tell("HX_TROLL_MOVED:" + json.dumps([str(a), str(b)]))
        time.sleep(40)
    return one


if __name__ == "__main__":
    if any(b"troll-safety=cut-restore" in p.read_bytes() for p in Path("/sys/firmware/dmi/entries").glob("11-*/raw")):
        rescue.backup.move = slow(rescue.backup.move)
    rescue.main()

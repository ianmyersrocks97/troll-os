#!/usr/bin/python3 -IB
"""Sleep and wake. Work that runs when the PC falls asleep does not go on by itself afterwards.

  before   everything in troll-ai.slice ends: downloads, backups, remote help. If Trollie had a task running, or the AI core
           does not say, that is STOP: it stays stopped until the person clears it. With nothing running nobody has to do anything.
  after    what waits to be asked comes back, unless STOP is on. troll-watch.py looks after the parts that do not wake up."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe


def working(core=safe.core):
    """The AI core has a task running, or cannot say so."""
    try:
        code, row = core("GET", "/api/tasks", timeout=3)
        return code != 200 or any((t.get("run") or {}).get("state") == "running" for t in row["tasks"])
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return True


def before(press):
    if not safe.stopped() and working():
        press()
        safe.note("slept-while-working", "core")
        safe.notice("sleep", "I stopped my work when the PC went to sleep", "Nothing goes on without you. Clear STOP to continue.")
    if safe.run("systemctl", "stop", "troll-ai.slice", timeout=20)[0]:
        press()                                  # what did not end now must not go on after the sleep either


def after():
    if not safe.stopped():
        safe.run("systemctl", "start", "--no-block", "troll-ai.target", timeout=10)


if __name__ == "__main__":
    before(safe.part("troll-stop-keys").press) if sys.argv[1:] == ["before"] else after()

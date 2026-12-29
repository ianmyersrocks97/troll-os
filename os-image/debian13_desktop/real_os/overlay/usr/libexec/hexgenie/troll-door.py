#!/usr/bin/python3 -IB
"""Give the owner of this PC, while they are at the screen, and nobody else, the way in to the sealed AI core.

The core keeps its token in a 0600 file inside a 0750 folder of its own account. This adds one ACL entry for one user to
the core's things: pass through three folders, which shows whether a STOP mark is there and nothing else, and read the token
file. Logging out, switching user or the login screen
takes it away again. The same person may also hand their yes to the Model Scout's download service. The owner is the first
account the welcome screens made (troll_owner.py), recorded here when it logs in. Other accounts get their own desktop
but not the owner's AI core. Nothing is asked from the caller: who is at the screen comes from systemd-logind.
"""
import os
import pwd
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_owner

GRANTS = (("/run/hexgenie", "--x"), ("/var/lib/hexgenie", "--x"), ("/var/lib/hexgenie/coordinator", "--x"), ("/run/hexgenie/coordinator.json", "r--"),
          ("/run/troll-scout/door.sock", "rw-"), ("/run/troll-models/keep.sock", "rw-"),
          ("/run/troll-stop/sock", "rw-"), ("/run/troll-safety/sock", "rw-"))


def ask(*argv):
    return subprocess.run(argv, capture_output=True, text=True, timeout=20, check=True).stdout


def person():
    """The uid of the graphical session now on seat0. None for the login screen, first setup, a text or a remote login."""
    session = ask("loginctl", "show-seat", "seat0", "-p", "ActiveSession", "--value").strip()
    if not session:
        return None
    got = dict(line.split("=", 1) for line in ask("loginctl", "show-session", session, "-p", "User", "-p", "Class",
                                                  "-p", "Type", "-p", "Remote").splitlines() if "=" in line)
    return allowed(got)


def owner_only(uid, home=troll_owner.HOME, rows=None):
    """uid when it is the recorded owner. The very first login records them."""
    if uid is None:
        return None
    rows = troll_owner.now() if rows is None else rows
    if troll_owner.record(uid, rows, home):
        print("this PC now belongs to:", rows[0][0], flush=True)
    return uid if troll_owner.is_owner(uid, rows, home) else None


def allowed(got):
    if got.get("Class") != "user" or got.get("Type") not in ("wayland", "x11") or got.get("Remote") != "no":
        return None
    uid = int(got["User"])
    return uid if 1000 <= uid < 60000 else None


def apply(uid, grants=GRANTS):
    """True when something had to change. Changing nothing matters: every change wakes troll-door.path again."""
    changed = False
    for path, perm in grants:
        if not os.path.exists(path):
            continue
        want = [f"user:{uid}:{perm}"] if uid is not None else []
        # A masked entry prints "#effective:" after it, so it never counts as already right.
        have = [row for row in ask("getfacl", "-Pcpn", path).splitlines()
                if row.startswith(("user:", "group:", "default:")) and not row.startswith(("user::", "group::"))]
        if have != want:
            # -P: the core owns these names, so a symlink it plants must not lead root to another file.
            ask("setfacl", "-P", "-b", *(("-m", want[0]) if want else ()), "--", path)
            changed = True
    return changed


def main():
    # systemd does not watch while this runs, so look again until nothing moves.
    for _ in range(15):
        try:
            uid = owner_only(person())
        except (subprocess.SubprocessError, OSError, ValueError, KeyError) as exc:
            print("cannot tell who is at the screen, closing the door:", type(exc).__name__)
            uid = None
        try:
            changed = apply(uid)
        except subprocess.CalledProcessError:
            changed = True  # the core replaced the file under us
        if not changed:
            break
        name = pwd.getpwuid(uid).pw_name if uid is not None else "nobody"
        print("AI core door open for:", name, flush=True)
        time.sleep(1)


if __name__ == "__main__":
    main()

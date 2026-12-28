#!/usr/bin/python3 -IB
"""The welcome screens make the account first and set its password a moment later. If the power goes between the two,
the only account is one nobody can log in to, and the welcome screens would not come back. This removes that account,
and only that: it must have been written down before that the welcome screens were due and nobody had finished them,
and the account must be the only one, never used, and never given a password. Files are not touched."""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_owner


def half_made(rows, setup_open, used):
    """useradd writes exactly "!" until a password is set. "!" and more is a password somebody locked on purpose."""
    if setup_open and len(rows) == 1 and rows[0][3] == "!" and not used(rows[0][2]):
        return rows[0][0]
    return None


def main(home=troll_owner.HOME):
    due = home / "setup-open"
    home.mkdir(mode=0o755, exist_ok=True)
    rows = troll_owner.now()
    if (home / "owner.json").exists():
        due.unlink(missing_ok=True)
        return
    name = half_made(rows, due.exists(), lambda folder: os.path.exists(folder + "/.config/gnome-initial-setup-done"))
    if name:
        print("the first account was not finished, the welcome screens start again:", name)
        subprocess.run(["userdel", name], check=True)
        Path("/var/lib/AccountsService/users", name).unlink(missing_ok=True)
        rows = []
    if not rows:
        troll_owner.write(due, "")
    elif rows[0][3] != "!":
        due.unlink(missing_ok=True)


if __name__ == "__main__":
    main()

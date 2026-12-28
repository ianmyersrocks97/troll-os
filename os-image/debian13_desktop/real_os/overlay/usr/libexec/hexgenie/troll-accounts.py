#!/usr/bin/python3 -IB
"""The welcome screens make the account first and set its password a moment later. If the power goes between the two,
the only account is one nobody can log in to, and the welcome screens would not come back. This removes that account,
and only that: never when anyone can log in, never one that has been used. Files are not touched."""
import os
import subprocess
from pathlib import Path


def half_made(passwd, shadow, used):
    people = {f[0]: f[5] for f in (r.split(":") for r in passwd.splitlines()) if len(f) > 5 and 1000 <= int(f[2]) < 60000}
    secret = {f[0]: f[1] for f in (r.split(":") for r in shadow.splitlines()) if len(f) > 1}
    # useradd writes "!" until a password is set. Anything else was somebody's decision.
    if any(not secret.get(name, "*").startswith("!") or used(home) for name, home in people.items()):
        return []
    return list(people)


if __name__ == "__main__":
    used = lambda home: os.path.exists(home + "/.config/gnome-initial-setup-done")
    for name in half_made(Path("/etc/passwd").read_text(), Path("/etc/shadow").read_text(), used):
        print("the first account was not finished, the welcome screens start again:", name)
        subprocess.run(["userdel", name], check=True)
        Path("/var/lib/AccountsService/users", name).unlink(missing_ok=True)

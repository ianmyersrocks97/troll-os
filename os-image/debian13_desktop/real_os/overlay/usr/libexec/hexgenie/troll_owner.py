"""Who this PC belongs to: the first account the welcome screens made. Written down once, never changed by itself.

/var/lib/troll-os/setup-open   the welcome screens were due at the last start and nobody had finished them
/var/lib/troll-os/owner.json   {"name", "uid"}, readable by everyone, written by root only
"""
import json
import os
import tempfile
import threading
from pathlib import Path

HOME = Path("/var/lib/troll-os")


def people(passwd, shadow):
    """[(name, uid, home, secret)] of the accounts that belong to persons. secret is None when it is missing."""
    secret = {f[0]: f[1] for f in (r.split(":") for r in shadow.splitlines()) if len(f) > 1}
    return [(f[0], int(f[2]), f[5], secret.get(f[0])) for f in (r.split(":") for r in passwd.splitlines())
            if len(f) > 5 and 1000 <= int(f[2]) < 60000]


def now():
    return people(Path("/etc/passwd").read_text(), Path("/etc/shadow").read_text())


_looking = None


def there(paths, wait=2):
    """One of them is there, or the drive did not say so in time: what cannot be told counts as STOP. Who asks can never hang here."""
    global _looking
    if _looking and _looking.is_alive():
        _looking.join(wait)
        if _looking.is_alive():
            return True
    said = []
    _looking = threading.Thread(target=lambda: said.append(any(os.path.lexists(p) for p in paths)), daemon=True)
    _looking.start()
    _looking.join(wait)
    return said[0] if said else True


def owner(home=HOME):
    try:
        row = json.loads((home / "owner.json").read_text())
        return {"name": str(row["name"]), "uid": int(row["uid"])}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def write(path, text, mode=0o644):
    """Whole or not at all, also when the power goes. Two at once: one of the two is there afterwards, whole."""
    fd, part = tempfile.mkstemp(prefix=path.name + ".", suffix=".part", dir=path.parent)      # 0600 until it is complete
    try:
        with open(fd, "w") as f:
            f.write(text); f.flush(); os.fchmod(f.fileno(), mode); os.fsync(f.fileno())
        os.replace(part, path)
    except BaseException:
        os.unlink(part)
        raise
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def record(uid, rows, home=HOME):
    """The person at the screen becomes the owner, once: when nobody is yet, and theirs is the only account, with a password."""
    if (home / "owner.json").exists() or len(rows) != 1 or rows[0][1] != uid or not str(rows[0][3]).startswith("$"):
        return False
    write(home / "owner.json", json.dumps({"name": rows[0][0], "uid": uid}))
    (home / "setup-open").unlink(missing_ok=True)
    return True


def is_owner(uid, rows, home=HOME):
    """The recorded account still exists under the same name and number."""
    one = owner(home)
    return one is not None and uid == one["uid"] and any((r[0], r[1]) == (one["name"], uid) for r in rows)

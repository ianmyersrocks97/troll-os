"""HIVE-156 guest recheck. A trusted supervisor pins this file before launch."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import types

PINS = {
    "cases.json": "3de9d461156ee49a183318752bd03fadbd602b541e4d5f803a9cb90d31a96ec5",
    "sqlcheck.py": "f238c18a5785de9ac762baa4a0c853e315d2a9da8e712b7316678bd08ad840ac",
    "shop.sqlite": "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392",
}
DRIVER = "comparison_fixture.py"


def require(condition):
    if not condition:
        raise ValueError("invalid fixture")


def deny(event, args):
    if event.startswith(("socket.", "subprocess.", "ctypes.", "winreg.", "os.exec",
                         "os.spawn", "os.fork", "os.startfile", "os.posix_spawn",
                         "sqlite3.load_extension", "sqlite3.enable_load_extension")) or event in {
        "os.system", "os.remove", "os.rename", "os.mkdir", "os.rmdir", "os.link",
        "os.symlink", "os.chmod", "os.truncate", "_winapi.CreateProcess",
    }:
        raise PermissionError(event)
    if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
        raise PermissionError(event)


def inspect_profile(folder):
    # No tree walk through a link. The supervisor owns a new exclusive profile.
    require(folder.is_absolute() and not any(c in folder.as_posix() for c in "?#%"))
    for directory in (*reversed(folder.parents), folder):
        s = directory.lstat()
        require(stat.S_ISDIR(s.st_mode) and not getattr(s, "st_file_attributes", 0) & 1024)
    names = set(PINS) | {DRIVER}
    for path in folder.iterdir():
        require(path.name in names)
        names.remove(path.name)
    require(not names)
    result = {}
    for name in (DRIVER, *PINS):
        path = folder / name
        s = path.lstat()
        require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_size <= 32768
                and not getattr(s, "st_file_attributes", 0) & 1024)
        with path.open("rb") as f:
            require(os.path.samestat(s, os.fstat(f.fileno())))
            data = f.read(32769)
        require(len(data) == s.st_size)
        if name in PINS:
            require(hashlib.sha256(data).hexdigest() == PINS[name])
        result[name] = data
    return result


def run(folder, trial):
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    require(os.name == "nt" or os.getuid() == os.geteuid() != 0)
    require(re.fullmatch("[0-9a-f]{32}", trial))
    sys.addaudithook(deny)
    inputs = inspect_profile(folder)
    checker = types.ModuleType("sqlcheck")
    require(checker.__name__ not in sys.modules)
    sys.modules[checker.__name__] = checker
    # Execute only the pinned public module bytes. No loader, path search or pyc.
    exec(compile(inputs["sqlcheck.py"], "sqlcheck.py", "exec"), checker.__dict__)
    rows = []
    for sql, expected, ordered in json.loads(inputs["cases.json"]):
        require(inspect_profile(folder) == inputs)
        result = checker.check(folder / "shop.sqlite", sql, expected, ordered, False)
        rows.append([result.sql, result.rows, result.reason, result.passed])
    require(inspect_profile(folder) == inputs)
    return {"trial": trial, "observed": rows,
            "files": {k: hashlib.sha256(v).hexdigest() for k, v in inputs.items()}}


if __name__ == "__main__":
    require(sys.argv[1:] == ["recheck"] and Path(__file__) == Path.cwd() / DRIVER)
    challenge = sys.stdin.buffer.read(34)
    require(len(challenge) == 33 and challenge.endswith(b"\n"))
    observation = run(Path.cwd(), challenge[:-1].decode("ascii"))
    sys.stdout.buffer.write(json.dumps(observation, sort_keys=True, separators=(",", ":")).encode())

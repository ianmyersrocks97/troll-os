"""Exercise ONLY the two constant I/O snippets on synthetic ext4 files, never a submitted program."""
import ast
import hashlib
import json
import os
from pathlib import Path
import pwd
import subprocess
import sys
import tempfile
import time


def main():
    home = Path("/home/hexgenie")
    if os.getuid() != 1000 or pwd.getpwuid(os.getuid()).pw_name != "hexgenie":
        raise SystemExit("requires dedicated unprivileged user")
    if subprocess.check_output(["/usr/bin/findmnt", "-n", "-o", "FSTYPE", "-T", home]).strip() != b"ext4":
        raise SystemExit("requires owned ext4 fixture path")
    source = Path(__file__).with_name("inspect_repair.py").read_bytes()
    # No importing Inspect, starting a container, opening a listener or accessing real fixtures.
    scripts = {node.targets[0].id: ast.literal_eval(node.value) for node in ast.parse(source).body
               if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
               and node.targets[0].id in ("_READ", "_WRITE")}
    start = time.monotonic()
    cases = {}
    with tempfile.TemporaryDirectory(prefix="rec01-io-", dir=home) as folder:
        root = Path(folder)
        name = root / "mock file with spaces"
        def run(operation, data=b"", length=None):
            cmd = [sys.executable, "-B", "-I", "-c", scripts[operation], str(name)]
            if operation == "_WRITE":
                cmd.append(str(len(data) if length is None else length))
            return subprocess.run(cmd, input=data, cwd=root, timeout=5, capture_output=True,
                                  env={"HOME": folder, "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
        for case, data in (("empty", b""), ("utf8", "caf\u00e9".encode()), ("all_bytes_at_limit", bytes(range(256))*4096)):
            write = run("_WRITE", data)
            read = run("_READ")
            cases[case] = (write.returncode == read.returncode == 0 and not write.stdout
                           and not write.stderr and not read.stderr and read.stdout == b"R"+data)
        cases["short_input_refused"] = run("_WRITE", b"x", 2).returncode == 2 and name.read_bytes() == data
        outside = root / "untouched"
        outside.write_bytes(b"keep")
        name.unlink()
        name.symlink_to(outside)
        cases["symlink_read_denied"] = run("_READ").returncode != 0
        cases["replace_link_only"] = run("_WRITE", b"new").returncode == 0 and not name.is_symlink() and outside.read_bytes() == b"keep"
        name.unlink()
        os.link(outside, name)
        cases["hardlink_read_denied"] = run("_READ").returncode != 0
        cases["replace_hardlink_only"] = run("_WRITE", b"new").returncode == 0 and outside.read_bytes() == b"keep"
        name.unlink()
        os.mkfifo(name)
        cases["fifo_read_denied"] = run("_READ").returncode != 0
    print(json.dumps({"scope":"non-root ext4 synthetic files only, no engine", "uid":os.getuid(),
                      "version":sys.version,"source_sha256":hashlib.sha256(source).hexdigest(),
                      "checks":cases,"elapsed_seconds":time.monotonic()-start}))
    return int(not all(cases.values()))


if __name__ == "__main__":
    sys.exit(main())

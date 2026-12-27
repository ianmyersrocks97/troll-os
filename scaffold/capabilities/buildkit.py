"""Offline compilation of HIVE-authored templates, with no user-supplied source or flags."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile

from .core import Blocked
from .productivity_base import integer, require

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_TEMPLATE = """// HIVE local numeric utility. Source supplied with the executable.
package main

import (
    "flag"
    "fmt"
    "os"
)

func main() {
    value := flag.Int64("value", 0, "Input integer from -100000 to 100000")
    flag.Parse()
    if flag.NArg() != 0 || *value < -100000 || *value > 100000 {
        fmt.Fprintln(os.Stderr, "Enter a number between -100000 and 100000.")
        os.Exit(2)
    }
    fmt.Println(*value * (%d) + (%d))
}
"""


def native_source(multiplier, offset):
    return _TEMPLATE % (integer(multiplier, -100000, 100000), integer(offset, -100000, 100000))


def offline_env(folder):
    # Only standard OS locations are inherited. No credentials, shell configuration,
    # compiler flags, plugin paths, language runtimes, signing keys or repository state.
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "ComSpec", "PATHEXT") if k in os.environ}
    search = (str(Path(env.get("SystemRoot", r"C:\Windows")) / "System32")
              if os.name == "nt" else "/usr/bin:/bin")
    env.update(PATH=search, HOME=str(folder), USERPROFILE=str(folder), TMP=str(folder),
               TMPDIR=str(folder), TEMP=str(folder), LANG="C", LC_ALL="C")
    return env


def isolated(command, directory, env, timeout=30, *, data=None):
    try:
        from .process_lease import captured
        return captured(command, directory, env, timeout, data=data)
    except InterruptedError:
        raise
    except (subprocess.TimeoutExpired, OSError):
        raise Blocked("The installed development tool could not complete this bounded local run.") from None


def build_native(multiplier, offset, *, root, windows=False):
    """Generate, compile and smoke-test a narrow native app on the current host."""
    program = native_source(multiplier, offset)
    if windows and os.name != "nt":
        raise Blocked("Building and checking this Windows executable requires an approved Windows worker.")
    paths = ((Path("C:/Program Files/Go/bin/go.exe"),) if os.name == "nt"
             else (Path("/usr/bin/go"), Path("/usr/local/go/bin/go")))
    go = next((p for p in paths if p.is_file()), None)
    if not go:
        raise Blocked("An installed local Go compiler is needed for this native target.")
    with tempfile.TemporaryDirectory(prefix="hive-native-", dir=root) as folder:
        root = Path(folder).resolve()
        env = offline_env(root)
        env.update(GOWORK="off", GOENV="off", GOTOOLCHAIN="local", GOPROXY="off", GOSUMDB="off",
                   GOPATH=str(root/"gp"), GOCACHE=str(root/"cache"), GOTELEMETRY="off",
                   CGO_ENABLED="0", GO111MODULE="off", GOMAXPROCS="2")
        path = root / ("utility.exe" if os.name == "nt" else "utility")
        (root/"main.go").write_text(program, encoding="ascii", newline="\n")
        result = isolated([go, "build", "-p=2", "-trimpath", "-buildvcs=false", "-ldflags=-s -w",
                           "-o", path, "main.go"], root, env, 240)
        if result.returncode:
            raise Blocked("The installed Go SDK could not build the bundled template offline.")
        require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size < 8 << 20)
        binary = path.read_bytes()
        require(binary.startswith(b"MZ" if os.name == "nt" else b"\x7fELF"), "Unexpected executable format.")
        for value in (-3, 0, 17):
            smoke = isolated([path, "--value", str(value)], root, env, 20)
            require(smoke.returncode == 0 and smoke.stdout.strip() == str(multiplier*value + offset).encode())
        refused = isolated([path, "--value", "100001"], root, env, 20)
        require(refused.returncode != 0)
        return binary, program, int(smoke.stdout)

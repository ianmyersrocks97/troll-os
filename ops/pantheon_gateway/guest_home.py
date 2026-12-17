"""Disposable W14 diagnostic. Image contains only this guest's true(1), libc and loader."""
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

if (sys.platform != "linux" or os.getuid() != 1000 or Path.cwd() != Path("/opt/hx")
        or [p.name for p in Path("/sys/class/net").iterdir()] != ["lo"]
        or len(Path("/proc/net/route").read_text().splitlines()) != 1
        or not any(m.split()[1:3] == ["/opt/hx", "tmpfs"] for m in Path("/proc/mounts").read_text().splitlines())):
    raise SystemExit(2)
state = {}
POD = ["/usr/bin/podman", "--cgroup-manager=cgroupfs", "--events-backend=file"]
WORDS = ("permission", "mount", "selinux", "read-only", "options", "relabel", "disabled",
         "cgroup", "crun", "capabilities", "user namespace", "runtime", "operation not permitted",
         "conflict", "invalid", "network", "home", "flag", "cannot", "tmpfs", "host",
         "not allowed", "incorrect", "path", "not supported", "volume", "not found",
         "conmon", "log driver", "rootless", "namespace", "dbus", "duplicate", "unknown",
         "incompatible", "already", "configure", "image", "requires", "device", "security",
         "pids", "memory", "statfs", "creating", "not set", "executable", "container storage",
         "oci", "mapping", "lsetxattr", "exceeds", "rootfs", "private", "systemd", "uid", "sysctl")


def trial(scratch):
    env = dict(os.environ, XDG_RUNTIME_DIR=scratch, TMPDIR="/tmp", DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent")
    def command(tag, args):
        proc = subprocess.run(POD+args, capture_output=True, timeout=25, env=env)
        state[tag+"_exit"] = proc.returncode
        if proc.returncode:
            log = proc.stderr.lower()
            error = log[log.rfind(b"error:"):] if b"error:" in log else log
            for i in (0, 32):
                state[tag+"_info"+str(i)] = sum((1 << j) for j,w in enumerate(WORDS[i:i+32]) if w.encode() in error)
        return proc
    if not json.loads(command("info", ["info", "--format=json"]).stdout)["host"]["security"]["rootless"]:
        raise SystemExit(2)
    with tarfile.open("true.tar", "x:", dereference=True) as tar:
        for src, dst in (("/usr/bin/true", "app/.venv/bin/python"), ("/usr/lib64/libc.so.6", "lib64/libc.so.6"),
                         ("/usr/lib64/ld-linux-x86-64.so.2", "lib64/ld-linux-x86-64.so.2")):
            tar.add(src, arcname=dst, recursive=False)
        for path in ("tmp", "hx-cache"):
            entry = tarfile.TarInfo(path)
            entry.type = tarfile.DIRTYPE
            entry.mode = 0o755
            tar.addfile(entry)
    created = command("create", ["import", "true.tar", "localhost/hx-fixture:probe"])
    if created.returncode:
        return
    image = created.stdout.decode().strip().removeprefix("sha256:")
    if not re.fullmatch("[0-9a-f]{64}", image):
        raise SystemExit(2)
    Path("tiktoken").mkdir()
    Path("tiktoken/test").write_bytes(b"fixed-public-fixture")
    original = env["HOME"]
    for i in (0, 1, 2):
        tag = ("control", "drift", "fixed")[i]
        env["HOME"] = "/tmp" if tag == "drift" else original
        args = ["run", "--pull=never", "--name=hx-"+tag, "--network=host", "--read-only",
                "--cap-drop=all", "--security-opt=no-new-privileges",
                "--log-driver=none", "--user=65532:65532"]
        args += ["--cgroups=disabled", "--tmpfs=/tmp:rw,nosuid,nodev,size=96m",
                 "-v", "/opt/hx/tiktoken:/hx-cache:ro,Z"]
        args += ["--entrypoint=/app/.venv/bin/python", "--env", "HOME=/tmp" if tag == "fixed" else "HOME", image, "-c", "pass"]
        command(tag, args)
        info = command(tag+"meta", ["info","--format=json"])
        if not info.returncode:
            graph = json.loads(info.stdout)["store"]["graphRoot"]
            state[tag+"_tmpstore"] = graph.startswith("/tmp/")
            state[tag+"_homestore"] = graph.startswith("/home/fedora/")


try:
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        trial(folder)
except Exception as exc:
    state.update(error_code=getattr(exc, "errno", None) or -1, timeout=isinstance(exc, subprocess.TimeoutExpired),
                 error_line=exc.__traceback__.tb_next.tb_lineno if exc.__traceback__.tb_next else -1)
print(json.dumps(state))

#!/usr/bin/python3 -IB
"""Operator-only launch. No shipped permits, command line, package manager, IPC broker or network grant."""
import os
from pathlib import Path
import pwd
import re
import stat
import sys


def command(kind, permit):
    if kind == "flat" and re.fullmatch(r"[A-Za-z][\w-]*(?:\.[A-Za-z][\w-]*){2,}", permit, re.ASCII):
        # The system deployment is read-only and prepared separately. No per-user remotes.
        return ["/usr/bin/flatpak", "run", "--system", "--sandbox", "--die-with-parent",
                "--unshare=network", "--unshare=ipc", "--nosocket=x11", "--nosocket=fallback-x11",
                "--nosocket=wayland", "--nofilesystem=host", permit]
    if kind in ("pod", "browse") and permit == "offline-rootfs-v1":
        base = "/usr/lib/hexgenie-hosted/" + kind
        if kind == "pod":
            return ["/usr/bin/podman", "--runtime=/usr/bin/runc", "--storage-driver=vfs", "--events-backend=file",
                    "--cgroup-manager=cgroupfs", "run", "--rm", "--network=none",
                    "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges", "--rootfs",
                    base, "/usr/bin/hexgenie-app"]
        return ["/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
                "--ro-bind", base, "/", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
                "--tmpfs", "/run", "--clearenv", "--setenv", "PATH", "/usr/bin", "--chdir", "/",
                "/usr/bin/hexgenie-app"]
    raise SystemExit("No approved local deployment.")


def main(args):
    if len(args) != 1 or args[0] not in {"flat", "pod", "browse"}:
        raise SystemExit("Unknown host.")
    kind = args[0]
    if os.getuid() == 0 or pwd.getpwuid(os.getuid()).pw_name != "hx" + kind:
        raise SystemExit("Wrong hosting account.")
    path = Path("/etc/hexgenie/hosted") / (kind + ".permit")
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid or st.st_mode & 0o022 or st.st_size > 128:
        raise SystemExit("Invalid launch permit.")
    argv = command(kind, path.read_text(encoding="ascii").strip())
    home = "/run/hx" + kind
    env = dict(HOME=home, XDG_RUNTIME_DIR=home, TMPDIR="/tmp", PATH="/usr/bin:/usr/sbin", LANG="C.UTF-8")
    os.execve(argv[0], argv, env)


if __name__ == "__main__":
    main(sys.argv[1:])

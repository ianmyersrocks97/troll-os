"""Isolated Linux guest service only. Never use caller-supplied HOME or config paths."""
import http.client
import json
import os
from pathlib import Path
import select
import signal
import stat
import subprocess
import sys
import tempfile
import time

MODE = "approval-required"
BINARY = "/usr/lib/hexgenie-t3/t3/t3"
PORT = 3773


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    parsed = dict(pairs)
    require(len(pairs) == len(parsed), "duplicate settings key")
    return parsed


def verify(raw):
    data = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(data, dict) and data.get("defaultRuntimeMode") == MODE,
            "supervised mode required")


def canonical(home, ordinary=Path("/home"), atomic=Path("/var/home")):
    # Only the system-owned /home prefix may be redirected on an atomic system.
    home = Path(home)
    require(home.parent in (ordinary, atomic) and home.name not in (".", ".."), "passwd home")
    prefix = home.parent.resolve(strict=True)
    require(prefix in (home.parent, atomic), "unexpected home alias")
    result = prefix / home.name
    require(result.resolve(strict=True) == result and result.is_dir(), "indirect profile")
    return result


def owned(info, uid):
    require(info.st_uid == uid and not info.st_mode & 0o022, "unsafe owner or permissions")


def check_file(path, uid):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1, "unsafe settings")
    if uid is not None:
        owned(before, uid)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        after = os.fstat(stream.fileno())
        require(os.path.samestat(before, after) and after.st_nlink == 1 and
                after.st_size <= 1024 * 1024, "settings changed")
        verify(stream.read(1024 * 1024 + 1))


def publish(directory):
    target = directory / "settings.json"
    if not os.path.lexists(target):
        # Publish complete bytes without replacing a competing user's file.
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
            scratch = Path(temp.name)
            temp.write(json.dumps({"defaultRuntimeMode": MODE}).encode())
            temp.flush()
            os.fsync(temp.fileno())
        try:
            try:
                os.link(scratch, target)
            except FileExistsError:
                pass
        finally:
            scratch.unlink()


def profile(home, uid, create):
    # Pin each directory by fd. No symlink lookup below the canonical home.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(home, flags)
    try:
        owned(os.fstat(fd), uid)
        for component in (".t3", "userdata"):
            if create:
                try:
                    os.mkdir(component, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(component, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            owned(os.fstat(fd), uid)
        directory = Path("/proc/self/fd") / str(fd)
        if create:
            publish(directory)
            os.fsync(fd)
        check_file(directory / "settings.json", uid)
        require(os.path.samestat(os.fstat(fd), (home / ".t3/userdata").stat()) and
                directory.resolve(strict=True) == home / ".t3/userdata", "profile replaced")
    finally:
        os.close(fd)


def network(guest, interfaces, routes, ipv6):
    require(guest in ("kvm", "qemu"), "isolated development VM required")
    require(interfaces == ["lo"], "non-loopback interface")
    require(len(routes) == 1 and routes[0].split()[0] == "Iface", "IPv4 route")
    # The kernel installs unreachable default entries on lo with RTF_REJECT.
    for row in ipv6:
        fields = row.split()
        require(len(fields) == 10 and fields[-1] == "lo" and
                ((fields[0] == "0"*31+"1" and fields[1] == "80") or
                 (fields[0] == "0"*32 and int(fields[8], 16) & 0x200)), "IPv6 route")


def isolated():
    guest = subprocess.check_output(["/usr/bin/systemd-detect-virt", "--vm"],
                                    timeout=3, text=True).strip()
    network(guest, sorted(x.name for x in Path("/sys/class/net").iterdir()),
            Path("/proc/net/route").read_text().splitlines(),
            Path("/proc/net/ipv6_route").read_text().splitlines())


def listener(pid=None):
    rows = [row.split() for row in Path("/proc/net/tcp").read_text().splitlines()[1:]]
    matches = [row for row in rows if row[3] == "0A" and row[1].endswith(f":{PORT:04X}")]
    if not matches:
        return False
    require(len(matches) == 1 and matches[0][1] == f"0100007F:{PORT:04X}" and
            int(matches[0][7]) == os.getuid(), "unexpected listener")
    require(pid is not None, "port already occupied")
    # The packaged runtime can be non-dumpable. Never request ptrace access or
    # depend on /proc/PID/fd. Check the manager-provided main PID and service
    # control group, then bind readiness to the unchanged loopback socket inode.
    service_group(pid)
    inode = int(matches[0][9])
    return inode if inode > 0 else False


def service_group(pid):
    main = Path("/proc", str(pid))
    require(main.stat().st_uid == os.getuid(), "main process owner changed")
    group = main.joinpath("cgroup").read_text().splitlines()
    own = Path("/proc/self/cgroup").read_text().splitlines()
    require(len(group) == len(own) == 1 and group[0].startswith("0::/") and
            group[0].endswith("/hexgenie-t3.service") and
            own[0] in (group[0], group[0]+"/.control"), "unexpected service cgroup")
    return group[0][3:]


def check_peer(pid, mode):
    require(pid > 1, "invalid service process")
    group = service_group(pid if mode == "serve" else os.getpid())
    peer = Path("/proc", str(pid))
    require(peer.stat().st_uid == os.getuid() and
            peer.joinpath("cgroup").read_text().strip() in ("0::"+group, "0::"+group+"/.control") and
            peer.joinpath("cmdline").read_bytes().split(b"\0") ==
            [b"/usr/bin/python3", b"-IB", b"/usr/lib/hexgenie-t3/supervised.py", mode.encode(), b""],
            "unexpected stop peer")
    return group


def request_stop(pid):
    # Hold the manager's main process by pidfd through shutdown. Returning early
    # would cause systemd to send SIGTERM to the entire control group.
    fd = os.pidfd_open(pid)
    try:
        check_peer(pid, "serve")
        poller = select.poll()
        poller.register(fd, select.POLLIN)
        signal.pidfd_send_signal(fd, signal.SIGUSR1)
        require(any(flags & select.POLLIN for _, flags in poller.poll(18000)), "stop timeout")
    finally:
        os.close(fd)


def released(group, helper):
    members = Path("/sys/fs/cgroup"+group, "cgroup.procs").read_text().split()
    require(set(map(int, members)) <= {os.getpid(), helper}, "remaining service process")
    for table in ("tcp", "tcp6"):
        rows = Path("/proc/net", table).read_text().splitlines()[1:]
        require(not any(row.split()[3] == "0A" and row.split()[1].endswith(f":{PORT:04X}")
                        for row in rows), "remaining T3 listener")


def supervise(child, receive):
    while child.poll() is None:
        request = receive()
        if request is None:
            continue
        group = check_peer(request.si_pid, "stop")
        require(child.poll() is None, "T3 exited before stop")
        # Only this private child session is signalled. Never infer intentional
        # shutdown from exit status alone, including a spontaneous clean exit.
        os.killpg(child.pid, signal.SIGTERM)
        status = child.wait(timeout=12)
        require(status in (0, 130), "T3 shutdown failed")
        released(group, request.si_pid)
        return
    raise ValueError("unexpected T3 exit")


def ready(pid):
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        inode = listener(pid)
        if inode:
            conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=2)
            try:
                conn.request("GET", "/")
                response = conn.getresponse()
                if response.status == 200 and b"<html" in response.read(1048576).lower() and listener(pid) == inode:
                    return
            except (OSError, http.client.HTTPException):
                pass
            finally:
                conn.close()
        time.sleep(0.25)
    raise ValueError("T3 readiness timeout")


def main(mode):
    import pwd
    uid = os.getuid()
    require(uid == os.geteuid() and uid > 0, "ordinary user required")
    require(mode in ("pre", "serve", "ready", "stop"), "unknown operation")
    isolated()
    if mode == "stop":
        request_stop(int(os.environ["MAINPID"]))
        return
    home = canonical(pwd.getpwuid(uid).pw_dir)
    os.umask(0o077)
    profile(home, uid, mode == "pre")
    if mode == "serve":
        require(not listener(), "port already occupied")
        os.environ.update(HOME=str(home), DO_NOT_TRACK="1", T3CODE_TELEMETRY_ENABLED="false",
                          T3CODE_LAN="false")
        child = subprocess.Popen([BINARY, "serve", "--host", "127.0.0.1", "--port", str(PORT),
                                  "--base-dir", str(home / ".t3")], start_new_session=True)
        # Block only in the supervisor, after spawning, before readiness.
        signals = {signal.SIGUSR1}
        signal.pthread_sigmask(signal.SIG_BLOCK, signals)
        supervise(child, lambda: signal.sigtimedwait(signals, 0.2))
    elif mode == "ready":
        pid = int(os.environ["MAINPID"])
        require(pid > 1, "invalid main process")
        ready(pid)
        isolated()
        profile(home, uid, False)


if __name__ == "__main__":
    main(sys.argv[1])

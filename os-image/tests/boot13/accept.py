"""Entry for a sealed disposable Debian root. PID 1 owns shutdown and the emitter unit."""
import os

CONSOLE = "/dev/ttyS0"  # Opened directly so a wrong stdout cannot hide the stop marker.


def emit(line):
    """Best effort, os only: write one whole line to the serial device, else to fd 1 if that is a
    character device (a root without CAP_DAC_OVERRIDE may be refused the node PID 1 opened). Never raises."""
    try:
        try:
            fd = os.open(CONSOLE, os.O_WRONLY | os.O_APPEND | getattr(os, "O_NOCTTY", 0))  # absent on Windows
        except OSError:
            if os.fstat(1).st_mode & 0o170000 != 0o020000:  # S_IFCHR, without importing stat
                return
            fd = None
        try:
            data = memoryview(line)
            while data:
                wrote = os.write(1 if fd is None else fd, data)
                if wrote <= 0:
                    break
                data = data[wrote:]
        finally:
            if fd is not None:
                os.close(fd)
    except Exception:
        pass


try:
    from pathlib import Path
    import re
    import selectors
    import signal
    import sqlite3
    import stat
    import subprocess
    import sys
    import time

    if __name__ == "__main__":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    import frames as f
except Exception:
    emit(b"\nHX_BOOT13_STAGE:import:other\n")
    raise

ROOT = Path("/")
CONTROL = ROOT / "usr/lib/hexgenie-boot13"
NOTES = ROOT / "usr/lib/hexgenie-linux-notes13/guest_test.py"
STAGED = ROOT / "run/hexgenie-product-v1.frame"
USED = ROOT / "run/hexgenie-boot13.used"
PYTHON = "/usr/bin/python3"
CAPS = (1 << 5) | (1 << 6) | (1 << 7)  # kill, setgid, setuid


def guard():
    for path in ("/STOP", "/run/STOP", "/tmp/STOP", "/ledger/overseer/STOP", CONTROL / "STOP",
                 "/usr/lib/hexgenie/STOP", "/usr/lib/hexgenie/ledger/overseer/STOP", NOTES.parent / "STOP",
                 "/usr/lib/hexgenie-runtime13/STOP", "/run/hexgenie-product-probe/STOP",
                 "/usr/libexec/hexgenie-product-probe/STOP"):
        f.need(not os.path.lexists(path), "STOP")


def read(path, maximum, *, pseudo=False, immutable=False):
    path = Path(path)
    st = path.lstat()
    f.need(stat.S_ISREG(st.st_mode) and path.resolve(strict=True) == path, "file-kind")
    if not pseudo:
        f.need(st.st_uid == 0 and not st.st_mode & 0o022 and 0 < st.st_size <= maximum, "ownership")
    if immutable:
        f.need(st.st_uid == st.st_gid == 0 and stat.S_IMODE(st.st_mode) == 0o444 and st.st_nlink == 1,
               "overlay-mode")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        f.need(os.path.samestat(os.fstat(stream.fileno()), st), "file-race")
        body = stream.read(maximum + 1)
    f.need(0 < len(body) <= maximum and (pseudo or st.st_size == len(body))
           and os.path.samestat(st, path.lstat()), "read")
    return body


def cmdline(raw):
    f.need(0 < len(raw) <= 8192 and re.fullmatch(rb"[\x20-\x7e\t]+\n?", raw), "cmdline")
    args = raw.split()
    for key, required in ((b"rdinit", b"/lib/systemd/systemd"), (b"systemd.unit", b"hexgenie-check.service")):
        f.need([item for item in args if item.partition(b"=")[0] == key] == [key + b"=" + required],
               "boot-command")
    consoles = [a for a in args if a.partition(b"=")[0] == b"console"]
    f.need(len(consoles) == 1 and re.fullmatch(rb"console=ttyS0(?:,[1-9][0-9]{2,6}(?:n8)?)?", consoles[0]),
           "console")
    f.need(not any(a.partition(b"=")[0] in (b"init", b"ip", b"nfsroot", b"BOOTIF")
                   for a in args), "alternate-boot")
    keys = [a for a in args if b"hexgenie.challenge" in a]
    f.need(len(keys) == 1 and keys[0].startswith(b"hexgenie.challenge="), "challenge-channel")
    return f.challenge(keys[0].partition(b"=")[2].decode("ascii"))


def capability(raw, key):
    values = [s.split(b":", 1)[1].strip() for s in raw.splitlines() if s.startswith(key + b":")]
    f.need(len(values) == 1 and re.fullmatch(b"[0-9a-f]{16}", values[0]), "cap-format")
    return int(values[0], 16)


def process_status(raw):
    """Exactly kill, setgid and setuid in the bounding, permitted and effective sets; none inherited.
    Each set and direction has its own code: '-extra' is a privilege leak, '-missing' a lost capability."""
    for key, name in ((b"CapBnd", "bnd"), (b"CapPrm", "prm"), (b"CapEff", "eff")):
        value = capability(raw, key)
        f.need(not value & ~CAPS, "cap-" + name + "-extra")
        f.need(value == CAPS, "cap-" + name + "-missing")
    f.need(capability(raw, b"CapAmb") == 0, "cap-ambient")
    f.need(capability(raw, b"CapInh") == 0, "cap-inheritable")
    f.need([s.split() for s in raw.splitlines() if s.startswith(b"NoNewPrivs:")]
           == [[b"NoNewPrivs:", b"1"]], "no-new-privs")


def identity():
    guard()
    f.need(sys.platform == "linux" and sys.executable == PYTHON and sys.implementation.name == "cpython"
           and sys.version_info[:3] == (3, 13, 5) and sys._is_gil_enabled()
           and sqlite3.sqlite_version == "3.46.1" and sys.flags.isolated and sys.dont_write_bytecode
           and sys.flags.no_site and not sys.flags.optimize and sys.argv == [str(CONTROL / "accept.py")]
           and Path(__file__).resolve() == CONTROL / "accept.py" and Path.cwd() == ROOT
           and os.getresuid() == os.getresgid() == (0, 0, 0) and os.getppid() == 1
           and os.uname().release == f.KERNEL and os.uname().machine == "x86_64", "debian-guest")
    f.need(stat.S_ISCHR(os.fstat(1).st_mode) and os.fstat(1).st_rdev == os.stat("/dev/ttyS0").st_rdev,
           "serial")
    f.need(read("/proc/1/comm", 32, pseudo=True) == b"systemd\n"
           and Path("/lib/systemd/systemd").resolve(strict=True) == Path("/usr/lib/systemd/systemd"),
           "init")
    process_status(read(f"/proc/{os.getpid()}/status", 32768, pseudo=True))
    f.need(os.listdir("/sys/class/net") == ["lo"], "network")
    token = cmdline(read("/proc/cmdline", 8192, pseudo=True))
    boot_id = f.boot(read("/proc/sys/kernel/random/boot_id", 37, pseudo=True).removesuffix(b"\n").decode("ascii"))
    return token, boot_id


def packages(raw, desired):
    f.need(0 < len(raw) <= 4 << 20 and b"\x00" not in raw and b"\r" not in raw, "dpkg")
    found = {}
    for section in raw.rstrip(b"\n").split(b"\n\n"):
        row = {}
        for line in section.split(b"\n"):
            if line.startswith((b" ", b"\t")):
                continue
            key, sep, value = line.partition(b": ")
            if key not in (b"Package", b"Architecture", b"Version", b"Status"):
                continue
            f.need(sep and key not in row and value, "dpkg-fields")
            row[key] = value.decode("ascii")
        f.need(len(row) == 4 and row[b"Status"] == "install ok installed"
               and row[b"Package"] not in found, "dpkg-state")
        found[row[b"Package"]] = [row[b"Version"], row[b"Architecture"]]
    frozen = "".join(name + "\0" + found[name][0] + "\n" for name in sorted(found)).encode("ascii")
    f.need(found == desired and len(found) == 111 and f.sha(frozen) == f.TARGET, "package-set")


def check_path(path, spec):
    path = Path(path)
    if "link" in spec:
        f.need(path.is_symlink() and path.lstat().st_uid == 0 and os.readlink(path) == spec["link"]
               and path.resolve(strict=True).exists(), "package-link")
    else:
        data = read(path, spec["size"])
        f.need(len(data) == spec["size"] and f.sha(data) == spec["sha256"], "package-data")


def measure():
    raw = read(CONTROL / "measure.json", 8192, immutable=True)
    f.need(f.sha(raw) == f.MEASURE and raw.endswith(b"\n"), "measurement-lock")
    plan = f.canonical(raw[:-1])
    packages(read("/var/lib/dpkg/status", 4 << 20), plan["packages"])
    f.need(len(plan["paths"]) == 29 and f.sha(f.wire(plan["paths"])) == f.RUNTIME_PATHS, "path-lock")
    for name, spec in plan["paths"].items():
        guard()
        check_path(name, spec)
    f.need(read("/usr/libexec/hexgenie-product-probe/image-id", 129, immutable=True)
           == f.IMAGE.encode("ascii") + b"\n", "image-id")
    roster = {key: f.sha(read(ROOT / key, 65536, immutable=True)) for key in f.FILES}
    return f.sha(f.wire(roster))


def claim(token):
    fd = os.open(USED, os.O_CREAT | os.O_WRONLY | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        f.need(stream.write(token.encode("ascii")) == 32, "claim")
        stream.flush()
        os.fsync(stream.fileno())
    f.need(read(USED, 32) == token.encode("ascii"), "claim-readback")


def staged(data, token, boot_id):
    stamp = f.STAMP + token.encode("ascii") + b"\n"
    f.need(data.endswith(stamp), "missing-success-stamp")
    line = data[:-len(stamp)]
    f.product(line, token, boot_id)
    return line


def deliver(line):
    guard()
    # A leading blank line isolates records from any partial kernel status line.
    data = memoryview(b"\n" + line)
    while data:
        wrote = os.write(1, data)
        f.need(wrote > 0, "serial-write")
        data = data[wrote:]


def notes():
    guard()
    f.need(f.sha(read(NOTES, 16384, immutable=True)) ==
           "e21607a1cb38fe85dde25b5a17b23a293df8aab339b26f52317f4cbc4a347fb7", "notes-supervisor")
    child = subprocess.Popen(
        [PYTHON, "-IB", "-S", str(NOTES)], user=65534, group=65534, extra_groups=[],
        env={"LANG": "C.UTF-8", "PATH": "/usr/bin", "HOME": "/nonexistent"},
        cwd="/", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        close_fds=True, start_new_session=True, umask=0o077, shell=False)
    try:
        deadline = time.monotonic() + 580
        data = bytearray()
        with selectors.DefaultSelector() as poll:
            poll.register(child.stdout, selectors.EVENT_READ)
            while True:
                guard()
                f.need(time.monotonic() < deadline, "notes-timeout")
                if not poll.select(timeout=1):
                    continue
                piece = os.read(child.stdout.fileno(), 4097 - len(data))
                if not piece:
                    break
                data.extend(piece)
                f.need(len(data) <= 4096, "notes-overflow")
        f.need(child.wait(timeout=5) == 0, "notes-exit")
        return bytes(data)
    finally:
        if child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait(timeout=5)
        child.stdout.close()


def stop(phase, error):
    """Best effort: one fixed-vocabulary serial line before an early exit. Never raises."""
    try:
        emit(f.stage(phase, error))
    except Exception:
        pass


def main():
    phase = "identity"
    try:
        token, boot_id = identity()
        os.umask(0o077)
        os.environ.clear()
        phase = "measure"
        overlay = measure()
        phase = "claim"
        claim(token)
        phase = "product"
        try:
            line = staged(read(STAGED, f.MAX_PRODUCT + 128), token, boot_id)
        except (OSError, ValueError):
            line = None
            deliver(f.REFUSED + b"product\n")
        else:
            deliver(line)
        phase = "notes"
        raw = notes()
        phase = "postflight"
        f.need(identity() == (token, boot_id) and measure() == overlay
               and read(USED, 32) == token.encode("ascii"), "postflight")
        record = f.binding(token, boot_id, overlay, line, raw)
        deliver(f.encode(f.NOTES, record))
    except Exception as error:
        stop(phase, error)
        if phase in ("notes", "postflight"):
            deliver(f.REFUSED + b"notes\n")
            return 1
        raise
    return int(line is None)


if __name__ == "__main__":
    sys.exit(main())

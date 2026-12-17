"""Diskless boot13 transport. The caller owns approval, challenge and the tmpfs lifetime.

No CLI. Only launch() starts QEMU. A good transport result says *nothing* about
acceptance of the product or Notes. Pass the returned bytes to boot13/verify.py.
"""
from contextlib import contextmanager
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import signal
import stat
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
B7 = HERE.parent / "builder7"
sys.path[:0] = [str(HERE), str(B7)]
try:
    import proof
    import ticket
    import virtual
    import volatile
    from proof import canonical, need, unique
finally:
    del sys.path[:2]
need(Path(ticket.__file__).resolve() == HERE / "ticket.py", "ticket import")
for _module in (proof, virtual, volatile):
    need(Path(_module.__file__).resolve() == B7 / (_module.__name__ + ".py"), "builder7 import")

KERNEL = (12195776, "1d041a799fbe403db42d6f7f5b446bf8f8ae61266b7884690fab0d84dcb144b0")
QROOT = Path("/home/hexgenie/hx-probe/root")
QEMU = QROOT / "usr/bin/qemu-system-x86_64"
QEMU_HASH = "774bfda7b6e41beece5b3abff3568b08b268e0df126eb3b301c1d533a25f2510"
MIB = 1 << 20
MAX_SERIAL = 4 * MIB
MAX_WALL = 800
PAUSED_WALL = 35
FLAGS = ("rdinit=/lib/systemd/systemd console=ttyS0,115200n8 systemd.unit=hexgenie-check.service "
         "apparmor=1 security=apparmor quiet loglevel=3 systemd.show_status=0 hexgenie.challenge=")
# First four functions in the verified B7 i440FX machine. No virtio controller remains.
CHIPSET = [0x600, 0x601, 0x101, 0x680]
BASE = ("qmp_capabilities", "query-kvm", "query-status", "query-block", "query-pci")
COMMANDS = BASE + ("query-named-block-nodes", "query-cpus-fast", "query-memory-size-summary", "query-chardev")


def _token(value):
    need(type(value) is str and re.fullmatch("[0-9a-f]{32}", value)
         and len(set(bytes.fromhex(value))) > 1, "challenge")
    return value


def _environment(scratch):
    return dict(PATH="/usr/bin:/bin", LANG="C", LC_ALL="C", TMPDIR=str(scratch),
                HOME=str(scratch), XDG_CACHE_HOME=str(scratch),
                LD_LIBRARY_PATH=":".join(str(QROOT / s) for s in
                                         ("usr/lib/x86_64-linux-gnu", "lib/x86_64-linux-gnu")))


def _argv(fds, token):
    need(len(fds) == 3 and all(type(f) is int and f >= 3 for f in fds)
         and len(set(fds)) == 3, "inherited descriptors")
    kernel, ram, serial = ("/proc/self/fd/" + str(f) for f in fds)
    args = [str(QEMU), "-no-user-config", "-nodefaults", "-no-reboot", "-S",
            "-machine", "pc,accel=kvm,usb=off", "-cpu", "host", "-smp", "2", "-m", "6144",
            "-display", "none", "-monitor", "none", "-qmp", "stdio", "-nic", "none",
            "-chardev", "file,id=hxserial,path=" + serial, "-serial", "chardev:hxserial",
            "-sandbox", "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny"]
    for directory in ("usr/share/qemu", "usr/share/seabios", "usr/lib/ipxe/qemu"):
        args += ["-L", str(QROOT / directory)]
    return args + ["-kernel", kernel, "-initrd", ram, "-append", FLAGS + _token(token)]


def _manifest(row):
    need(type(row) is dict and {"kernel_bytes", "kernel_sha256", "initrd_bytes", "initrd_sha256",
                               "media_sha256"} <= row.keys(), "transfer")
    need(type(row["kernel_bytes"]) is int and (row["kernel_bytes"], row["kernel_sha256"]) == KERNEL
         and type(row["initrd_bytes"]) is int and 1024 <= row["initrd_bytes"] < 480 * MIB
         and all(type(row[k]) is str and re.fullmatch("[0-9a-f]{64}", row[k])
                 for k in ("initrd_sha256", "media_sha256")), "transfer pins")
    return row.copy()


def _identity(st, device, size):
    need(stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode) == 0o400 and st.st_nlink == 1
         and st.st_uid == 1000 and st.st_dev == device and st.st_size == size, "RAM input")
    return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns


def _open(path):
    return os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")


def _measure(streams, row, guard):
    combined = hashlib.sha256()
    for key, stream in zip(("kernel", "initrd"), streams, strict=True):
        stream.seek(0)
        part = hashlib.sha256()
        left = row[key + "_bytes"]
        while left:
            if left % (16 * MIB) < MIB:
                guard()
            data = stream.read(min(MIB, left))
            need(data and len(data) <= left, "short RAM input")
            part.update(data)
            combined.update(data)
            left -= len(data)
        need(not stream.read(1) and part.hexdigest() == row[key + "_sha256"], "RAM input digest")
        stream.seek(0)
    need(combined.hexdigest() == row["media_sha256"], "combined RAM digest")
    guard()


@contextmanager
def _media(scratch, paths, row, check):
    need(paths == (scratch / "vmlinuz", scratch / "root.cpio.gz"), "boot filenames")
    device = volatile.SHM.stat().st_dev
    need(scratch.stat().st_dev == device and set(scratch.iterdir()) == set(paths), "RAM directory")
    sizes = (row["kernel_bytes"], row["initrd_bytes"])
    start = [_identity(p.lstat(), device, n) for p, n in zip(paths, sizes)]
    need(start[0][:2] != start[1][:2], "aliased media")
    with _open(paths[0]) as kernel, _open(paths[1]) as initrd:
        streams = (kernel, initrd)

        def guard():
            check(scratch.parent)
            for path, length, identity, stream in zip(paths, sizes, start, streams):
                need(_identity(path.lstat(), device, length) == identity ==
                     _identity(os.fstat(stream.fileno()), device, length), "RAM input changed")

        guard()
        _measure(streams, row, guard)
        yield (kernel.fileno(), initrd.fileno()), guard
        guard()
        _measure(streams, row, guard)


def _inspect(replies, serial_fd):
    need(replies.keys() == set(COMMANDS) and replies["query-block"] == []
         and replies["query-named-block-nodes"] == [], "diskless machine")
    result = virtual.inspect({op: replies[op] for op in BASE}, [])
    need(result["pci_classes"] == CHIPSET, "unapproved chipset")
    cpus, memory = replies["query-cpus-fast"], replies["query-memory-size-summary"]
    need(type(cpus) is list and len(cpus) == 2
         and all(c["target"] == "x86_64" and type(c["cpu-index"]) is int
                 and type(c["thread-id"]) is int and c["thread-id"] > 0 for c in cpus)
         and {c["cpu-index"] for c in cpus} == {0, 1} and len({c["thread-id"] for c in cpus}) == 2,
         "vCPU topology")
    need(type(memory.get("base-memory")) is int and memory["base-memory"] == 6144 * MIB
         and type(memory.get("plugged-memory", 0)) is int and memory.get("plugged-memory", 0) == 0,
         "RAM topology")
    channels = replies["query-chardev"]
    need(type(channels) is list and len(channels) == 2 and all(c["frontend-open"] is True for c in channels),
         "character devices")
    paths = {c["label"]: c["filename"] for c in channels}
    need(paths.get("compat_monitor0") == "stdio" and paths.get("hxserial") in
         ("file", "file:/proc/self/fd/" + str(serial_fd)), "unexpected channel")
    return dict(result, vcpus=2, memory_bytes=memory["base-memory"], serial="pipe", named_nodes=[])


class _Session:
    """Strict QMP framing. No commands after the single resume and status check."""

    def __init__(self, serial_fd, send, guard, witness):
        self.serial_fd, self.send, self.guard, self.witness = serial_fd, send, guard, witness
        self.pending, self.replies, self.events = bytearray(), {}, []
        self.greeting = self.launched = False

    def _record(self, row):
        need(type(row) is dict and "error" not in row, "QMP error")
        if not self.greeting:
            need(set(row) == {"QMP"} and canonical(row["QMP"]["version"]["qemu"]) ==
                 canonical(dict(major=8, minor=2, micro=2)), "QMP version")
            self.greeting = True
            for op in COMMANDS:
                self.send(op, op)
        elif "event" in row:
            need(self.launched and not ({"return", "id", "QMP"} & row.keys()), "premature event")
            event = row["event"]
            if event == "RESUME":
                need(not self.events, "repeated resume")
            elif event == "SHUTDOWN":
                need(self.events == ["RESUME"] and canonical(row.get("data")) ==
                     canonical(dict(guest=True, reason="guest-shutdown")), "guest poweroff")
            else:
                raise ValueError("unexpected VM event")
            self.events.append(event)
        else:
            need(row.keys() == {"return", "id"} and row["id"] not in self.replies and
                 row["id"] in (("cont", "active") if self.launched else COMMANDS), "QMP reply")
            self.replies[row["id"]] = row["return"]

    def feed(self, data):
        self.pending.extend(data)
        while b"\n" in self.pending:
            line, _, rest = self.pending.partition(b"\n")
            self.pending[:] = rest
            self._record(json.loads(line.decode("utf8"), object_pairs_hook=unique))
        if not self.launched and len(self.replies) == len(COMMANDS):
            need(not self.pending, "trailing prelaunch message")
            self.witness["qmp"] = _inspect(self.replies, self.serial_fd)
            self.guard()
            self.launched = True
            self.send("cont", "cont")
            self.send("query-status", "active")

    def finish(self):
        active = self.replies.get("active", {})
        need(not self.pending and self.launched and self.replies.get("cont") == {}
             and active.get("running") is True and active.get("status") == "running"
             and self.events == ["RESUME", "SHUTDOWN"], "incomplete QMP transcript")
        self.witness["qmp"].update(events=self.events, shutdown=[dict(guest=True, reason="guest-shutdown")])


@contextmanager
def _pipe():
    # One host-to-QEMU QMP channel on stdio and a separate output-only serial
    # pipe. Never forward the console into a monitor or a host terminal.
    read, write = os.pipe()
    try:
        with os.fdopen(write, "wb", buffering=0) as writer:
            yield read, writer
    finally:
        os.close(read)


def _stop(vm):
    if vm.poll() is None:
        vm.terminate()
        try:
            vm.wait(timeout=6)
        except subprocess.TimeoutExpired:
            vm.kill()
            vm.wait(timeout=6)


def _diagnostics(console, stderr):
    """Fixed counters are hints only. In particular the kernel arguments can contain 'systemd'."""
    result = ticket.diagnostics(bytes(console))
    extra = {"systemd": b"systemd", "systemd_pid1": b"systemd[1]", "hive": b"hive_",
             "refusal": b"refused", "apparmor": b"apparmor", "selinux": b"selinux",
             "failure": b"fail", "panic_any": b"panic"}
    host = {"kvm": b"kvm", "invalid": b"invalid", "failure": b"fail", "permission": b"permission denied",
            "open": b"could not open", "load": b"could not load", "denied": b"denied", "error": b"error"}
    serial, errors = console.lower(), stderr.lower()
    result["counts"].update({k: serial.count(v) for k, v in extra.items()})
    result["qemu_counts"] = {k: errors.count(v) for k, v in host.items()}
    return result


def _monitor(base, scratch, env, witness, guard, files, token):
    parent = os.getpid()

    def restrict():
        base.restrictions()
        prctl = ctypes.CDLL(None).prctl
        if prctl(1, signal.SIGKILL, 0, 0, 0) or os.getppid() != parent or prctl(38, 1, 0, 0, 0):
            os._exit(122)

    console, stdout, stderr = bytearray(), bytearray(), bytearray()
    with _pipe() as (reader, writer), selectors.DefaultSelector() as selector:
        fds = files + (writer.fileno(),)
        args = _argv(fds, token)
        witness.update(started=base.now().isoformat(), argv=args[:-1] + [FLAGS + "<challenge>"])
        guard()
        started = time.monotonic()
        with subprocess.Popen(args, env=env, cwd=scratch, preexec_fn=restrict, close_fds=True,
                              pass_fds=fds, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as vm:
            def send(op, label):
                vm.stdin.write(canonical(dict(execute=op, id=label)) + b"\n")
                vm.stdin.flush()

            try:
                writer.close()  # Only QEMU can now keep the serial stream alive.
                selector.register(reader, selectors.EVENT_READ, console)
                selector.register(vm.stdout, selectors.EVENT_READ, stdout)
                selector.register(vm.stderr, selectors.EVENT_READ, stderr)
                session = _Session(fds[-1], send, guard, witness)
                while vm.poll() is None or selector.get_map():
                    guard()
                    need(time.monotonic() - started < (MAX_WALL if session.launched else PAUSED_WALL),
                         "VM deadline")
                    for key, _ in selector.select(timeout=0.35):
                        chunk = os.read(key.fd, 8192)
                        if not chunk:
                            selector.unregister(key.fd)
                            continue
                        sink = key.data
                        need(len(sink) + len(chunk) <= (MAX_SERIAL if sink is console else MIB),
                             "transport byte limit")
                        sink.extend(chunk)
                        if sink is stdout:
                            session.feed(chunk)
                        elif sink is console:
                            need(session.launched, "premature serial")
                need(vm.returncode == 0, "VM exit")
                session.finish()
                guard()
            finally:
                _stop(vm)
                witness.update(exit=vm.returncode, elapsed_seconds=round(time.monotonic() - started, 3),
                               stderr_sha256=base.sha(stderr), qmp_sha256=base.sha(stdout),
                               console_bytes=len(console), console_sha256=base.sha(console),
                               transport_diagnostics=_diagnostics(console, stderr))
    return bytes(console)


def launch(base, scratch, env, witness, check, kernel_path, initrd_path, token):
    """Run only inside the approved builder7 volatile.fresh(..., vm=6) context.

    The caller pins the full host toolchain before and after, supplies the merged
    B8 image + transfer record, and removes its two RAM files on every exit.
    The transport independently re-pins QEMU and the bytes it will hand to it.
    """
    _token(token)
    base.launch_context()
    need(base.QROOT == QROOT and base.QEMU == QEMU and env == _environment(scratch), "QEMU environment")
    need(scratch == volatile.directory(witness["challenge"]) / "tmp", "scratch root")
    check(scratch.parent)
    volatile.resources(6)
    volatile.private(scratch.parent)
    volatile.private(scratch)
    base.pin(QEMU, QEMU_HASH)
    row = _manifest(witness["transfer"])
    with _media(scratch, (kernel_path, initrd_path), row, check) as (files, guard):
        result = _monitor(base, scratch, _environment(scratch), witness, guard, files, token)
    check(scratch.parent)
    return result

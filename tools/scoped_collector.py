"""Own one pinned Windows collector for a fresh, trusted Class A work root."""
from contextlib import contextmanager
from contextvars import Context
import ctypes as ct
from ctypes import wintypes as w
from dataclasses import dataclass
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys
import tarfile
import time

if __package__:
    from . import receipt_sender, telemetry
else:
    import receipt_sender, telemetry


_PINS = Path(__file__).absolute().parents[1] / "pins.yaml"
_RUNTIME = Path("D:/Plans/hexGenieOS/runtime")
_ARCHIVE = _RUNTIME / "downloads/otelcol-contrib_0.167.0_windows_amd64.tar.gz"
_BINARY = _RUNTIME / "tools/otel-collector/0.167.0/otelcol-contrib.exe"
_PINS_SHA = "9dede5ce54992b4e5450cda472cfaab8b8880c977c21007f8db8a23ca8b58049"  # canonical JSON of tools.otel-collector
_ARCHIVE_SHA = "ef35fd842f49c3627c3b252a4ff59842114753160fd97fdac877b3dc218dd51a"
_BINARY_SHA = "fef1495514d972638687635813a3c0a624decb2ef8044c716363713271ad2826"
_TEMPLATE_SHA = "1a7b3dddf80b9b5eda05f37de483d68fd81b8be5508ca52fd43c6afe6f0e2628"


@dataclass(frozen=True)
class Collector:
    root: Path
    ledger: Path
    port: int
    pid: int
    config_sha256: str


def _plain(path, *, file=False):
    # Reject device/UNC paths, redirects, ADS, ambiguous names and config interpolation.
    if (type(path) is not type(Path()) or not path.is_absolute()
            or not re.fullmatch("[A-Za-z]:", path.drive)
            or ct.windll.kernel32.GetDriveTypeW(path.anchor) != 3):
        raise ValueError("expected an absolute local path")
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        if (not re.fullmatch(r"[A-Za-z0-9_ .()-]+", part)
                or part.endswith((" ", ".")) or current.is_reserved()):
            raise ValueError("unsafe path component")
        info = current.lstat()
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("redirected path")
        if file and current == path:
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("expected an unlinked regular file")
        elif not stat.S_ISDIR(info.st_mode):
            raise ValueError("expected a directory")
    if path == Path(path.anchor):
        raise ValueError("drive root is not a workspace")
    return info


@contextmanager
def _locked(path):
    """Deny writes and replacement while checking and using the same file."""
    import msvcrt
    _plain(path, file=True)
    open_file = ct.WinDLL("kernel32", use_last_error=True).CreateFileW
    open_file.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    open_file.restype = w.HANDLE
    # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, OPEN_REPARSE_POINT
    handle = open_file(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
    if handle == w.HANDLE(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
    except BaseException:
        ct.windll.kernel32.CloseHandle(w.HANDLE(handle))
        raise
    with os.fdopen(fd, "rb") as stream:
        _plain(path, file=True)
        if not os.path.samestat(path.stat(), os.fstat(fd)):
            raise ValueError("file identity changed")
        yield stream


def _verify(pins, archive, binary):
    try:
        pin = json.loads(pins.read())["tools"]["otel-collector"]
    except (ValueError, KeyError, TypeError):
        raise ValueError("collector pins changed") from None
    used = json.dumps({"tools": {"otel-collector": pin}}, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    if hashlib.sha256(used).hexdigest() != _PINS_SHA:
        raise ValueError("collector pins changed")
    if (pin["version"] != "0.167.0" or pin["sha256"] != _ARCHIVE_SHA
            or pin["url"].rsplit("/", 1)[-1] != _ARCHIVE.name
            or Path(pin["runtime_path"]) != _BINARY.parent):
        raise ValueError("unexpected collector pin")
    if hashlib.file_digest(archive, "sha256").hexdigest() != _ARCHIVE_SHA:
        raise ValueError("collector archive changed")
    archive.seek(0)
    with tarfile.open(fileobj=archive, mode="r:gz") as bundle:
        matches = [m for m in bundle if Path(m.name).name.lower() == _BINARY.name]
        if len(matches) != 1 or matches[0].name != _BINARY.name or not matches[0].isreg():
            raise ValueError("unexpected collector member")
        with bundle.extractfile(matches[0]) as member:
            if hashlib.file_digest(member, "sha256").hexdigest() != _BINARY_SHA:
                raise ValueError("collector member changed")
    if hashlib.file_digest(binary, "sha256").hexdigest() != _BINARY_SHA:
        raise ValueError("installed collector changed")


def _encode(config):
    return json.dumps(config, sort_keys=True, separators=(",", ":")).encode()


def _config(ledger, port):
    # Build in a separate context so even validation cannot route host traffic.
    with telemetry.collector_scope(port):
        config = telemetry.collector_config(ledger)
    raw = _encode(config)
    normalized = json.loads(raw)
    http = normalized["receivers"]["otlp"]["protocols"]["http"]
    exporter = normalized["exporters"]["file"]
    if http["endpoint"] != f"127.0.0.1:{port}" or exporter["path"] != str(ledger):
        raise ValueError("collector destination changed")
    # Pin the full S0-07 privacy transforms and topology, modulo these two fields.
    http["endpoint"], exporter["path"] = "127.0.0.1:49152", "ledger.jsonl"
    if hashlib.sha256(_encode(normalized)).hexdigest() != _TEMPLATE_SHA:
        raise ValueError("unreviewed collector configuration")
    return raw


def _environment(scratch):
    system = telemetry.os_environment()["SYSTEMROOT"]
    env = {name: str(scratch) for name in ("TEMP", "TMP", "TMPDIR", "USERPROFILE", "HOME",
                                           "APPDATA", "LOCALAPPDATA", "PROGRAMDATA")}
    env.update(SYSTEMROOT=system, WINDIR=system, HOMEDRIVE=scratch.drive,
               HOMEPATH=str(scratch)[len(scratch.drive):])
    return env


# Same kill-on-close lease as scaffold/runner/processes.py. The synchronous
# owned_run cannot retain a Popen handle across the host's context manager.
class _Basic(ct.Structure):
    _fields_ = [("user_times", ct.c_longlong * 2), ("flags", w.DWORD),
                ("working_sets", ct.c_size_t * 2), ("active", w.DWORD),
                ("affinity", ct.c_size_t), ("priorities", w.DWORD * 2)]


class _Extended(ct.Structure):
    _fields_ = [("basic", _Basic), ("io", ct.c_ulonglong * 6), ("memory", ct.c_size_t * 4)]


@contextmanager
def _job():
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = w.HANDLE
    job = w.HANDLE(kernel.CreateJobObjectW(None, None))
    if not job:
        raise ct.WinError(ct.get_last_error())
    try:
        limits = _Extended()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(job, 9, ct.byref(limits), ct.sizeof(limits)):
            raise ct.WinError(ct.get_last_error())
        yield kernel, job
    finally:
        if not kernel.CloseHandle(job):
            raise ct.WinError(ct.get_last_error())


@contextmanager
def _child(root, expected, *, validate, probe=None):
    scratch = root / "scratch"
    config = scratch / "collector.json"
    log = scratch / ("validation.log" if validate else "collector.log")
    with (_locked(_PINS) as pins, _locked(_ARCHIVE) as archive, _locked(_BINARY) as binary,
          _locked(config) as source, log.open("xb") as output):
        _verify(pins, archive, binary)
        if source.read() != expected:
            raise ValueError("collector config changed")
        folder = root / "ledger/otel"
        _plain(folder)
        if any(folder.iterdir()):
            raise ValueError("existing ledger")
        args = [str(_BINARY)] + (["validate"] if validate else []) + ["--config", str(config)]
        process = None
        try:
            with _job() as (kernel, job):
                if probe is not None:
                    port = probe.getsockname()[1]
                    probe.close()  # reserve through both verifications
                process = subprocess.Popen(args, cwd=scratch, env=_environment(scratch),
                                           stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                                           creationflags=subprocess.CREATE_NO_WINDOW | 4)  # suspended
                handle = w.HANDLE(process._handle)
                if not kernel.AssignProcessToJobObject(job, handle):
                    raise ct.WinError(ct.get_last_error())
                if ct.WinDLL("ntdll").NtResumeProcess(handle):
                    raise OSError("cannot resume collector")
                yield process
        finally:
            if process is not None:
                # Also cover failures between suspended creation and assignment.
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=5)
                process._handle.Close()
                if probe is not None:
                    _released(process.pid, port)


def _released(pid, port):
    # The Windows TCP table may still show a listener after the process signals.
    deadline = time.monotonic() + 5
    while any(state == 2 and owner == pid and socket.ntohs(local & 65535) == port
              for state, _, local, _, _, owner in receipt_sender._tcp_rows()):
        if time.monotonic() >= deadline:
            raise TimeoutError("collector listener not released")
        time.sleep(.025)


def _ready(process, port):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("collector exited before readiness")
        if receipt_sender._owned(port, process.pid, deadline):
            return receipt_sender.receipt_sender(process, port)
        try:
            process.wait(timeout=.05)
        except subprocess.TimeoutExpired:
            continue
    raise TimeoutError("no unique collector listener")


@contextmanager
def scoped_collector(root: Path):
    """Route the calling context to one private collector during the with block."""
    if sys.platform != "win32":
        raise OSError("Windows required")
    directories = {root: _plain(root)}
    if any(root.iterdir()):
        raise ValueError("expected a fresh empty work root")
    scratch = root / "scratch"
    scratch.mkdir()
    folder = root / "ledger/otel"
    for path in (folder.parent, folder):
        path.mkdir()
        directories[path] = _plain(path)

    def check_workspace():
        for path, original in directories.items():
            if not original.st_ino or not os.path.samestat(original, _plain(path)):
                raise ValueError("collector workspace changed")
        if os.path.lexists(root / "STOP"):
            raise InterruptedError("collector workspace stopped")

    day = dt.datetime.now(dt.timezone.utc).date()
    ledger = folder / f"{day}.jsonl"
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        raw = Context().run(_config, ledger, port)
        with (scratch / "collector.json").open("xb") as stream:
            stream.write(raw)
        check_workspace()
        with _child(root, raw, validate=True) as check:
            if check.wait(timeout=30):
                raise RuntimeError("collector validation failed")
        check_workspace()
        with _child(root, raw, validate=False, probe=probe) as process:
            send = _ready(process, port)
            pid, handle = process.pid, process._handle
            active = True

            def binding():
                # Context copies share this lifetime even after the original resets.
                if (not active or telemetry._receipt_sender.get() is not send
                        or telemetry._collector_endpoint.get() != f"http://127.0.0.1:{port}"):
                    raise ValueError("inactive or mismatched collector scope")
                if (process._handle is not handle or handle.closed or process.pid != pid
                        or process.poll() is not None or not receipt_sender._owned(port, pid, time.monotonic() + 2)):
                    raise RuntimeError("lost scoped collector")
                check_workspace()
                return root, ledger.name

            with telemetry.collector_scope(port, receipt_sender=send):
                token = telemetry._private_ledger.set(binding)
                try:
                    binding()
                    yield Collector(root, ledger, port, pid, hashlib.sha256(raw).hexdigest())
                    binding()
                finally:
                    active = False
                    telemetry._private_ledger.reset(token)

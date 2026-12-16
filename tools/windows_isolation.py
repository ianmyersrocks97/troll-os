"""W31 Windows synthetic boundary check. No general command execution interface.

An AppContainer SID alone is insufficient on this host. Use a new disposable
profile with no capabilities, an explicit Windows environment and one job.
Only the just-built fixed probe is launched. A loopback canary never reads data.
"""
from contextlib import contextmanager
import ctypes as C
from ctypes import wintypes as W
import hashlib
import json
import os
from pathlib import Path
import secrets
import select
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
LEDGER = ROOT / "ledger/overseer"
CSC = Path("C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe")
ACL = Path("C:/Windows/System32/icacls.exe")
SOURCE = ROOT / "tools/WindowsIsolationProbe.cs"
LIMIT = 256 << 20
P, D, S = C.c_void_p, W.DWORD, C.c_size_t
ref = C.byref


def require(value, reason):
    if not value:
        raise RuntimeError(reason)


def guard(work=None):
    require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode
            and not sys.flags.optimize and ROOT == Path.cwd() == Path("D:/hive-work/hx-resume-20261213/integration")
            and RUNTIME.resolve() == RUNTIME, "wrong launch context")
    dirs = [ROOT, LEDGER, LEDGER / "packets/W31-BOX/a1", LEDGER / "packets/HX-MASTER/a2",
            ROOT / "profile", ROOT / "profile/state"]
    if work is not None:
        require(work.parent == RUNTIME and work.name.startswith("hx15-box-")
                and work.resolve() == work and work.is_dir(), "outside disposable profile")
        dirs.extend([work, work / "state"])
    require(not any(os.path.lexists(d / "STOP") for d in dirs), "STOP")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_tools():
    guard()
    for path, expected in [
        (CSC, "eca02e6b15cde93009a59a3d129d5a77fb5008f2e1cf62cf573b6737c747ecc3"),
        (ACL, "cb9e55d4c02f4e55100724d2da9a1267f49e196bd39fcdf36cec6ea6314fad2a"),
        (SOURCE, "bcd9355cdf0f4aec03ef64b3db43c1a4297750bb63005770b4141a7503abd33f"),
    ]:
        require(path.resolve() == path, "indirect tool")
        actual = (hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                  if path == SOURCE else digest(path))
        require(actual == expected, "probe input changed")


def bind(dll, name, restype, *args):
    func = getattr(dll, name)
    func.argtypes, func.restype = args, restype
    return func


def checked(ok):
    if not ok:
        raise C.WinError(C.get_last_error())
    return ok


class Startup(C.Structure):
    _fields_ = [("cb", D), ("reserved", P), ("desktop", P), ("title", P),
                ("geometry", D * 8), ("show", W.WORD), ("reserved2", W.WORD),
                ("data", P), ("stdin", P), ("stdout", P), ("stderr", P), ("attrs", P)]


class Process(C.Structure):
    _fields_ = [("process", P), ("thread", P), ("pid", D), ("tid", D)]


class Caps(C.Structure):
    _fields_ = [("app", P), ("list", P), ("count", D), ("reserved", D)]


class Basic(C.Structure):
    _fields_ = [("times", C.c_int64 * 2), ("flags", D), ("minimum", S), ("maximum", S),
                ("count", D), ("affinity", S), ("priority", D), ("scheduling", D)]


class Limits(C.Structure):
    _fields_ = [("basic", Basic), ("io", C.c_uint64 * 6), ("process_memory", S),
                ("job_memory", S), ("peak_process", S), ("peak_job", S)]


kernel = C.WinDLL("kernel32", use_last_error=True)
security = C.WinDLL("advapi32", use_last_error=True)
userenv = C.WinDLL("userenv", use_last_error=True)
close = bind(kernel, "CloseHandle", W.BOOL, P)
wait = bind(kernel, "WaitForSingleObject", D, P, D)
terminate = bind(kernel, "TerminateProcess", W.BOOL, P, D)
create = bind(kernel, "CreateProcessW", W.BOOL, W.LPCWSTR, P, P, P, W.BOOL, D, P, W.LPCWSTR, P, P)


@contextmanager
def profile(work):
    new = bind(userenv, "CreateAppContainerProfile", C.c_long, W.LPCWSTR, W.LPCWSTR, W.LPCWSTR, P, D, P)
    delete = bind(userenv, "DeleteAppContainerProfile", C.c_long, W.LPCWSTR)
    name = "HexGenie.Fixture." + secrets.token_hex(12)
    sid = P()
    guard(work)
    hr = new(name, name, "W31 temporary control", None, 0, ref(sid))
    require(hr == 0, f"CreateAppContainerProfile {hr}")
    try:
        yield sid
    finally:
        bind(security, "FreeSid", P, P)(sid)
        hr = delete(name)
        require(hr == 0, f"DeleteAppContainerProfile {name} {hr}")


def allow_read(work, sid, env):
    text = P()
    checked(bind(security, "ConvertSidToStringSidW", W.BOOL, P, P)(sid, ref(text)))
    try:
        label = C.wstring_at(text.value)
    finally:
        bind(kernel, "LocalFree", P, P)(text)
    require(label.startswith("S-1-15-2-"), "unexpected SID")
    guard(work)
    folder = work / "input"
    require(folder.resolve() == folder, "indirect input")
    subprocess.run([str(ACL), str(folder), "/grant", "*" + label + ":(OI)(CI)(RX)"],
                   cwd=work, env=env, capture_output=True, check=True, timeout=10)


def reads(proc):
    io = bind(kernel, "GetProcessIoCounters", W.BOOL, P, P)
    counters = (C.c_uint64 * 6)()
    checked(io(proc, ref(counters)))
    return counters[0]


def ready(proc, work, start):
    until = time.perf_counter() + 12
    while time.perf_counter() < until:
        guard(work)
        require(wait(proc, 20) == 258, "probe exited before cancellation")
        observed = reads(proc) - start
        if observed >= 10000:
            return observed
    raise TimeoutError("missing read heartbeat")


def _child(work, sid, env, mode, port, binary):
    guard(work)
    folder = work / "input"
    exe = folder / "probe.exe"
    control = folder / "control"
    require(mode in ("wait", "probe") and 0 < port < 65536 and exe.resolve() == exe
            and digest(exe) == binary, "invalid probe")
    require(C.sizeof(Startup) == 112 and C.sizeof(Limits) == 144, "requires x64")
    init = bind(kernel, "InitializeProcThreadAttributeList", W.BOOL, P, D, D, P)
    update = bind(kernel, "UpdateProcThreadAttribute", W.BOOL, P, D, S, P, S, P, P)
    n = S()
    init(None, 1, 0, ref(n))
    attrs = C.create_string_buffer(n.value)
    caps = Caps(sid, None, 0, 0)
    info = Startup()
    info.cb, info.attrs = C.sizeof(info), C.addressof(attrs)
    proc, token, job = Process(), P(), None
    checked(init(attrs, 1, 0, ref(n)))
    try:
        checked(update(attrs, 0, 0x20009, ref(caps), C.sizeof(caps), None, None))
        job = checked(bind(kernel, "CreateJobObjectW", P, P, P)(None, None))
        limits = Limits()
        limits.basic.flags = 0x2000 | 8 | 0x100  # kill-on-close, active process count, process memory
        limits.basic.count, limits.process_memory = 1, LIMIT
        checked(bind(kernel, "SetInformationJobObject", W.BOOL, P, D, P, D)(
            job, 9, ref(limits), C.sizeof(limits)))
        args = [exe, control, work / "outside", work / "attempt", port, mode]
        cmd = C.create_unicode_buffer(subprocess.list2cmdline(list(map(str, args))))
        block = C.create_unicode_buffer("\0".join(k + "=" + env[k] for k in sorted(env, key=str.upper)) + "\0")
        guard(work)
        # NO_WINDOW | EXTENDED_STARTUPINFO | UNICODE_ENVIRONMENT | SUSPENDED. No inherited handles.
        checked(create(str(exe), cmd, None, None, False, 0x08080404, block, str(folder), ref(info), ref(proc)))
        checked(bind(kernel, "AssignProcessToJobObject", W.BOOL, P, P)(job, proc.process))
        checked(bind(security, "OpenProcessToken", W.BOOL, P, D, P)(proc.process, 8, ref(token)))
        info_token = bind(security, "GetTokenInformation", W.BOOL, P, D, P, D, P)
        app, needed = D(), D()
        checked(info_token(token, 29, ref(app), 4, ref(needed)))
        require(app.value == 1, "not AppContainer")
        # TokenCapabilities / TOKEN_GROUPS.GroupCount
        info_token(token, 30, None, 0, ref(needed))
        buf = C.create_string_buffer(needed.value)
        checked(info_token(token, 30, buf, C.sizeof(buf), ref(needed)))
        require(C.sizeof(buf) >= 4 and D.from_buffer(buf).value == 0, "unexpected capabilities")
        guard(work)
        prior = reads(proc.process)
        checked(bind(kernel, "ResumeThread", D, P)(proc.thread) == 1)
        result = dict(pid=proc.pid, appcontainer=True, capabilities=0, handles_inherited=False)
        if mode == "wait":
            launch = time.perf_counter()
            result["observed_reads"] = ready(proc.process, work, prior)
            result["ready_ms"] = round((time.perf_counter() - launch) * 1000, 3)
            start = time.perf_counter()
            checked(close(job))
            job = None
            require(wait(proc.process, 2500) == 0, "child survived job closure")
            result["cancel_ms"] = round((time.perf_counter() - start) * 1000, 3)
            require(control.read_bytes() == b"fixture", "control changed")
        else:
            until = time.perf_counter() + 35
            while wait(proc.process, 40) == 258:
                guard(work)
                require(time.perf_counter() < until, "probe timeout")
            require(wait(proc.process, 0) == 0, "missing exit signal")
            checked(bind(kernel, "QueryInformationJobObject", W.BOOL, P, D, P, D, P)(
                job, 9, ref(limits), C.sizeof(limits), None))
            result["peak_bytes"] = limits.peak_process
        code = D()
        checked(bind(kernel, "GetExitCodeProcess", W.BOOL, P, P)(proc.process, ref(code)))
        return dict(result, exit=code.value)
    finally:
        if proc.process and wait(proc.process, 0) != 0:
            terminate(proc.process, 70)
            wait(proc.process, 2000)
        for handle in (token, proc.thread, proc.process, job):
            if handle:
                close(handle)
        bind(kernel, "DeleteProcThreadAttributeList", None, P)(attrs)


def positive(listener):
    # A connect-only positive control on the same socket, before and after each probe.
    with socket.create_connection(listener.getsockname(), timeout=2):
        with listener.accept()[0]:
            pass


def check():
    verify_tools()
    with tempfile.TemporaryDirectory(dir=RUNTIME, prefix="hx15-box-") as name:
        work = Path(name)
        guard(work)
        env = dict.fromkeys(("TEMP", "TMP", "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA"), name)
        env.update(SystemDrive="C:", SystemRoot=r"C:\Windows", WINDIR=r"C:\Windows",
                   PATH=r"C:\Windows\System32", COMPLUS_EnableDiagnostics="0")
        src = work / "input"
        src.mkdir()
        exe = src / "probe.exe"
        build = [str(CSC), "/noconfig", "/nologo", "/target:exe", "/platform:x64",
                 "/reference:" + str(CSC.parent / "System.dll"), "/out:" + str(exe), str(SOURCE)]
        subprocess.run(build, env=env, cwd=work, capture_output=True, timeout=20, check=True)
        binary = digest(exe)
        (src / "control").write_bytes(b"fixture")
        outside = work / "outside"
        outside.write_bytes(secrets.token_bytes(24))
        before = digest(outside)
        with (work / "write-control").open("xb") as f:
            f.write(b"control")
        guard(work)
        with profile(work) as sid, socket.socket() as listener:
            allow_read(work, sid, env)
            guard(work)
            listener.bind(("127.0.0.1", 0))
            listener.listen(2)
            listener.settimeout(2)
            port = listener.getsockname()[1]
            cancel = _child(work, sid, env, "wait", port, binary)
            positive(listener)
            probe = _child(work, sid, env, "probe", port, binary)
            require(not select.select([listener], [], [], 0.1)[0], "unexpected connection")
            positive(listener)
            require(probe["exit"] in (15, 23, 39), f"denial controls failed: {probe}")
            require(digest(outside) == before and not os.path.lexists(work / "attempt"), "outside changed")
            require(cancel["exit"] == 0 and cancel["cancel_ms"] < 2500, "normal exit or slow cancellation")
            result = dict(probe=probe, cancel=cancel, process_limit=1, memory_limit=LIMIT,
                          input="read", outside_read="denied", outside_write="denied",
                          tcp_loopback={15: "WSAEACCES", 23: "WSAECONNREFUSED", 39: "WSAETIMEDOUT"}[probe["exit"]],
                          parent_connections=2, received_probe_connections=0, binary=binary,
                          scope="Synthetic loopback TCP and fixture files only. Other destinations untested.")
    require(not os.path.lexists(work), "disposable files remain")
    return dict(result, disposable_removed=True, profile_delete_hresult=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))

"""Focus 5 (HV4-04 completion) OS-confined subprocess sandbox for HIVE tool runs.

Charter §12 annotations:
- 3A (On-device state): every run is confined to one local workspace folder; nothing leaves it.
- 3B (Graceful degradation): no network, no model, no cloud SDK; works fully offline.
- 5A (Inspectable triggers): every refusal and run returns a provenance dict (rule_id + why_plain).
- M1 (One door): the sandbox only runs what an already-gated Proposal asked for; it decides nothing.
- M5/M7 (Effects stay bounded): a Win32 Job Object with KILL_ON_JOB_CLOSE owns the whole process tree,
  so a timeout or a crash in the parent always terminates every child and grandchild.

Layers, strictest first:
1. Pre-spawn refusal: cwd and existing path arguments must resolve (symlinks and junctions followed)
   inside the workspace; traversal, URLs/UNC, network tools and guard-bypass flags are refused.
2. Win32 Job Object (ctypes.windll.kernel32): created suspended, assigned, then resumed, so no child
   process ever runs outside the job. KILL_ON_JOB_CLOSE + DIE_ON_UNHANDLED_EXCEPTION + memory cap.
3. Scrubbed environment: allow-list only, API keys/tokens dropped, proxies forced empty, HF/Transformers
   offline, ToolHive update check + usage metrics off (TOOLHIVE_SKIP_UPDATE_CHECK accepts only "true",
   verified against thv.exe 0.79.1 on 2026-12-18).
4. Python children get a PEP 578 audit-hook guard (sitecustomize) that refuses socket egress, process
   spawning, ctypes loading, link creation, gc/frame walking, and any file access outside the workspace
   + interpreter. The guard is defence in depth, not an isolation boundary.
5. Output is read by two bounded reader threads; the job is always terminated and confirmed empty before
   its handle closes, and any fault (overflow, guard marker, reader or reap failure) forces a nonzero exit.

ponytail: the in-child guard is a Python-level fence; kernel egress fencing for non-Python children is
srt-win's WFP filter, which needs Ian's one-time elevated `srt-win install`. srt_win_status() reports it.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HANDSFREE_LEVEL = "H0"  # no voice path; runs only behind a gated Proposal
DATA_CLASS_MAX = "P0"   # workspace content may be P0: it never leaves the machine

# ---- pinned tools (pins.yaml / FOCUS5_INSTALL_RECORD.md) ----------------------------------------
RUNTIME_DIR = Path(r"D:\Plans\hexGenieOS\runtime")
THV_EXE = RUNTIME_DIR / "tools" / "toolhive" / "0.79.1" / "thv.exe"
THV_VERSION = "0.79.1"
THV_ARCHIVE_SHA256 = "9c3f656aec6c5eece01a8380fa0859db5fc8c43d817f44a48940219dcb80e9be"  # toolhive_0.79.1_windows_amd64.zip
THV_EXE_SHA256 = "62c467f1638a527ee5ce92a7e24fe0ed786c2aa74e375a1e46f6989b0d1dc37e"  # extracted thv.exe, hashed 2026-12-18
THV_ARCHIVE = RUNTIME_DIR / "downloads" / "toolhive_0.79.1_windows_amd64.zip"  # not kept on disk after extract
SRT_DIR = RUNTIME_DIR / "tools" / "srt" / "0.0.83" / "package"
SRT_WIN_EXE = SRT_DIR / "vendor" / "srt-win" / "x64" / "srt-win.exe"
SRT_VERSION = "0.0.83"
SRT_ARCHIVE = RUNTIME_DIR / "downloads" / "sandbox-runtime-0.0.83.tgz"
SRT_ARCHIVE_SHA256 = "1be860bd2617d21bf67585dd10f92f781b2af5f5f27299f49badf63fe9848c85"
SRT_WIN_MEMBER = "package/vendor/srt-win/x64/srt-win.exe"

# ---- environment scrub ----------------------------------------------------------------------------
_ENV_ALLOW = ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "PATH", "NUMBER_OF_PROCESSORS",
              "PROCESSOR_ARCHITECTURE", "OS", "SYSTEMDRIVE")
_SECRET_RE = re.compile(r"KEY|TOKEN|SECRET|PASSW|CREDENTIAL|AUTH|COOKIE|SESSION|BEARER|PRIVATE", re.IGNORECASE)
FORCED_ENV = {
    "HTTP_PROXY": "", "HTTPS_PROXY": "", "ALL_PROXY": "", "NO_PROXY": "*",
    "http_proxy": "", "https_proxy": "", "all_proxy": "", "no_proxy": "*",
    "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_DATASETS_OFFLINE": "1",
    "TOOLHIVE_SKIP_UPDATE_CHECK": "true", "TOOLHIVE_USAGE_METRICS_ENABLED": "false",
    "DO_NOT_TRACK": "1", "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1",
}

# ---- pre-spawn refusal patterns -------------------------------------------------------------------
_TRAVERSAL_RE = re.compile(r"(?:^|[\\/])\.\.(?:[\\/]|$)|%2e%2e|\.\.%2f|\.\.%5c", re.IGNORECASE)
_URL_RE = re.compile(r"\b[a-z][a-z0-9+.-]*://|^\\\\|^//", re.IGNORECASE)
_ABS_RE = re.compile(r"^[A-Za-z]:[\\/]")
_NET_TOOLS = frozenset({"curl", "wget", "ssh", "scp", "sftp", "ftp", "tftp", "nc", "ncat", "netcat", "telnet",
                        "bitsadmin", "certutil", "mshta", "rundll32", "regsvr32", "powershell", "pwsh", "msiexec"})
_GUARD_BYPASS_FLAGS = frozenset({"-I", "-E", "-S", "-s"})

# ---- Win32 Job Object -----------------------------------------------------------------------------
JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x00000400
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JobObjectBasicAccountingInformation = 1
JobObjectExtendedLimitInformation = 9
CREATE_SUSPENDED = 0x00000004
CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _BASIC_LIMIT(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class _EXTENDED_LIMIT(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _BASIC_LIMIT), ("IoInfo", _IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class _ACCOUNTING(ctypes.Structure):
    _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64),
                ("ThisPeriodTotalUserTime", ctypes.c_int64), ("ThisPeriodTotalKernelTime", ctypes.c_int64),
                ("TotalPageFaultCount", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD),
                ("ActiveProcesses", wintypes.DWORD), ("TotalTerminatedProcesses", wintypes.DWORD)]


def _k32() -> Any:
    if os.name != "nt":
        raise RuntimeError("scaffold.sandbox.runner needs Windows Job Objects")
    k = ctypes.windll.kernel32
    k.CreateJobObjectW.argtypes, k.CreateJobObjectW.restype = [ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.SetInformationJobObject.restype = wintypes.BOOL
    k.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
    k.QueryInformationJobObject.restype = wintypes.BOOL
    k.AssignProcessToJobObject.argtypes, k.AssignProcessToJobObject.restype = [wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL
    k.TerminateJobObject.argtypes, k.TerminateJobObject.restype = [wintypes.HANDLE, wintypes.UINT], wintypes.BOOL
    k.CloseHandle.argtypes, k.CloseHandle.restype = [wintypes.HANDLE], wintypes.BOOL
    k.OpenProcess.argtypes, k.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
    k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k.GetExitCodeProcess.restype = wintypes.BOOL
    return k


def _create_job(memory_limit_mb: int, max_processes: int) -> int:
    k = _k32()
    job = k.CreateJobObjectW(None, None)
    if not job:
        raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
    info = _EXTENDED_LIMIT()
    info.BasicLimitInformation.LimitFlags = (JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
                                             | JOB_OBJECT_LIMIT_JOB_MEMORY | JOB_OBJECT_LIMIT_ACTIVE_PROCESS)
    info.BasicLimitInformation.ActiveProcessLimit = max_processes
    info.JobMemoryLimit = memory_limit_mb * 1024 * 1024
    if not k.SetInformationJobObject(job, JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info)):
        k.CloseHandle(job)
        raise OSError(ctypes.get_last_error(), "SetInformationJobObject failed")
    return job


def pid_alive(pid: int) -> bool:
    """True while the process still runs (STILL_ACTIVE = 259)."""
    k = _k32()
    h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259
    finally:
        k.CloseHandle(h)


# ---- path confinement -----------------------------------------------------------------------------
def _is_reparse(p: Path) -> bool:
    try:
        st = os.lstat(p)
    except OSError:
        return False
    return bool(getattr(st, "st_file_attributes", 0) & 0x400) or os.path.islink(p)  # FILE_ATTRIBUTE_REPARSE_POINT


def _norm(p: str | Path) -> str:
    return os.path.normcase(os.path.realpath(str(p)))


def _under(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:  # different drives
        return False


def confine_path(path: str | Path, workspace: str | Path) -> Path | None:
    """Resolve `path` (relative paths are taken from the workspace) and return it only if it stays in the
    workspace. Any `..` component, UNC/device path, alternate data stream, or symlink/junction on the way
    is refused (None), even one that points back inside: links are where escapes hide."""
    s = str(path)
    if not s or "\x00" in s or _TRAVERSAL_RE.search(s) or _URL_RE.search(s) or s.startswith(("\\\\", "//")):
        return None
    if ":" in (s[2:] if _ABS_RE.match(s) else s):
        return None  # alternate data streams (file.txt:secret) and drive-relative "C:x"
    root = Path(_norm(workspace))
    base = os.path.normcase(os.path.abspath(str(workspace)))
    cand = Path(s) if os.path.isabs(s) else Path(base) / s
    resolved = _norm(cand)
    if not _under(resolved, str(root)):
        return None
    walk_from, target = (base, os.path.normcase(os.path.abspath(cand)))
    if not _under(target, walk_from):
        walk_from, target = str(root), resolved
    cur = Path(walk_from)
    for part in Path(os.path.relpath(target, walk_from)).parts:
        if part in (".", ""):
            continue
        cur = cur / part
        if _is_reparse(cur):
            return None
    return Path(resolved)


# ---- policy + result ------------------------------------------------------------------------------
@dataclass(frozen=True)
class SandboxPolicy:
    """One confined run. `workspace` is the only folder the child may read or write."""

    workspace: Path
    timeout_s: float = 30.0
    memory_limit_mb: int = 1024
    max_processes: int = 16
    max_output_bytes: int = 256 * 1024
    env_extra: dict[str, str] = field(default_factory=dict)  # secret-looking keys are still dropped


@dataclass
class SandboxResult:
    argv: list[str]
    refused: bool
    rule_id: str
    why_plain: str
    returncode: int | None = None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    job_enforced: bool = False
    pid: int | None = None
    output_overflow: bool = False
    guard_refused: bool = False
    job_empty_confirmed: bool = False

    def provenance(self) -> dict[str, Any]:
        return {"action": "sandbox:refused" if self.refused else "sandbox:ran", "rule_id": self.rule_id,
                "why_plain": self.why_plain, "signals": [{"argv0": self.argv[:1], "returncode": self.returncode,
                                                          "timed_out": self.timed_out, "job": self.job_enforced,
                                                          "output_overflow": self.output_overflow,
                                                          "guard_refused": self.guard_refused,
                                                          "job_empty_confirmed": self.job_empty_confirmed}]}


def scrubbed_env(policy: SandboxPolicy, guard_dir: Path | None = None) -> dict[str, str]:
    env = {k: os.environ[k] for k in _ENV_ALLOW if k in os.environ}
    env.update({k: v for k, v in policy.env_extra.items() if not _SECRET_RE.search(k)})
    env = {k: v for k, v in env.items() if not _SECRET_RE.search(k)}
    tmp = Path(policy.workspace) / ".tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env.update(FORCED_ENV)
    env.update({"TEMP": str(tmp), "TMP": str(tmp), "HOME": str(policy.workspace), "USERPROFILE": str(policy.workspace)})
    if guard_dir is not None:
        env["PYTHONPATH"] = str(guard_dir)
    return env


def _is_python(exe: str) -> bool:
    return Path(exe).name.lower().startswith("python")


def _precheck(argv: list[str], workspace: Path) -> tuple[str, str] | None:
    if not argv or not all(isinstance(a, str) for a in argv):
        return "sandbox.bad_argv", "The command must be a non-empty list of strings."
    if Path(argv[0]).stem.lower() in _NET_TOOLS:
        return "sandbox.egress_tool", "That program reaches the network, so it may not run in the sandbox."
    for a in argv:
        if "\x00" in a or _TRAVERSAL_RE.search(a):
            return "sandbox.path_traversal", "A path tries to climb out of the workspace, so the run is refused."
        if _URL_RE.search(a):
            return "sandbox.egress_url", "The command names a network address, and the sandbox allows no egress."
    if _is_python(argv[0]) and any(f in _GUARD_BYPASS_FLAGS for f in argv[1:3]):
        return "sandbox.guard_bypass", "Python flags that skip the sandbox guard are refused."
    for a in argv[1:]:
        if _ABS_RE.match(a) and os.path.exists(a) and confine_path(a, workspace) is None:
            return "sandbox.outside_workspace", "A path argument points outside the workspace, so the run is refused."
    return None


# ---- in-child Python guard (PEP 578 audit hook; cannot be removed once added) ---------------------------
# The installer keeps every piece of state in its closure and deletes itself, so `sitecustomize` exposes no
# flag, config, hook or roots. The hook body calls no helper closures and holds only immutable values plus
# the re-entrancy flag, and re-entrancy fails closed, so even a frame reached through a traceback yields
# nothing that loosens the guard. Block events are checked before anything else.
_GUARD_SRC = r'''
def _hive_install(cfg):
    import os, sys
    from types import MappingProxyType
    ws = os.path.normcase(cfg["workspace"])
    read = tuple(os.path.normcase(p) for p in cfg["read_roots"]) + (ws,)
    write = (ws,)
    block = ("socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto", "socket.sendmsg",
             "socket.bind", "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.startfile",
             "ctypes.dlopen", "ctypes.dlsym", "os.symlink", "os.link", "_winapi.CreateProcess", "_winapi.CreateNamedPipe",
             "urllib.Request", "http.client.connect", "ftplib.connect", "smtplib.connect", "webbrowser.open")
    walk = frozenset(("gc.get_objects", "gc.get_referrers", "gc.get_referents", "sys._getframe", "sys._current_frames"))
    tables = MappingProxyType({
        "os.remove": ((0,), write), "os.rename": ((0, 1), write), "os.replace": ((0, 1), write),
        "os.mkdir": ((0,), write), "os.rmdir": ((0,), write), "os.chmod": ((0,), write), "os.truncate": ((0,), write),
        "shutil.copyfile": ((0, 1), write), "shutil.rmtree": ((0,), write),
        "os.listdir": ((0,), read), "os.scandir": ((0,), read), "glob.glob": ((0,), read)})

    class HiveSandboxRefused(PermissionError, ValueError):
        """A refused gc/frame walk. Also a ValueError, so stdlib callers that probe sys._getframe (namedtuple,
        logging, typing, enum) fall back exactly as they do on interpreters without frames."""

    busy = [False]

    def hook(event, args):
        if event.startswith(block):
            raise PermissionError("HIVE sandbox refused: " + event)
        if event in walk:
            raise HiveSandboxRefused("HIVE sandbox refused: " + event)
        if event == "open":
            if not args or args[0] is None or isinstance(args[0], int):
                return
            mode, flags = (args[1] if len(args) > 1 else "r"), (args[2] if len(args) > 2 else 0)
            writes = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (isinstance(flags, int) and flags & 0x10B)
            paths, roots, why = (args[0],), (write if writes else read), "file outside workspace: " + str(args[0])
        elif event in tables:
            idx, roots = tables[event]
            paths = tuple(args[i] for i in idx if len(args) > i and isinstance(args[i], (str, bytes, os.PathLike)))
            why = event + " outside workspace"
        else:
            return
        if busy[0]:  # a file event raised from inside the hook can only be child code (__str__/__fspath__)
            raise PermissionError("HIVE sandbox refused: re-entrant " + event)
        busy[0] = True
        try:
            for p in paths:
                if isinstance(p, bytes):
                    p = os.fsdecode(p)
                rp = os.path.normcase(os.path.realpath(os.path.abspath(str(p))))
                ok = False
                for r in roots:
                    try:
                        if os.path.commonpath([rp, r]) == r:
                            ok = True
                            break
                    except ValueError:
                        pass
                if not ok:
                    raise PermissionError("HIVE sandbox refused: " + why)
        finally:
            busy[0] = False

    sys.addaudithook(hook)


_hive_install(__CFG__)
del _hive_install
'''

_MARKER = "HIVE sandbox refused"
_CHUNK = 64 * 1024  # one pipe read
_REAP_S = _JOIN_S = 5.0  # shared bound for termination, reader joins and ActiveProcesses == 0


def _write_guard(workspace: Path) -> Path:
    gdir = Path(tempfile.mkdtemp(prefix="hive-sbx-guard-"))
    try:
        roots = sorted({os.path.realpath(p) for p in (sys.prefix, sys.base_prefix, sys.exec_prefix, str(gdir))})
        cfg = {"workspace": os.path.realpath(str(workspace)), "read_roots": roots}
        (gdir / "sitecustomize.py").write_text(_GUARD_SRC.replace("__CFG__", json.dumps(cfg)), encoding="utf-8")
        return gdir
    except BaseException:
        shutil.rmtree(gdir, ignore_errors=True)
        raise


def _job_empty(job: int, wait_s: float = _REAP_S) -> bool:
    """Poll the job's accounting until ActiveProcesses == 0, for at most wait_s seconds."""
    k = _k32()
    info = _ACCOUNTING()
    deadline = time.monotonic() + wait_s
    while True:
        if k.QueryInformationJobObject(job, JobObjectBasicAccountingInformation, ctypes.byref(info),
                                       ctypes.sizeof(info), None) and info.ActiveProcesses == 0:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.02)


def _reader(stream: Any, sink: str, budget: dict[str, Any]) -> None:
    """Drain one pipe 64 KiB at a time. Bytes are kept only while the budget shared by both streams lasts;
    the first byte past it marks the overflow and terminates the job, the rest is read and dropped."""
    fd = stream.fileno()
    # A single fixed allocation, growing from opposite ends. Even one-byte writes have constant
    # metadata cost. The quota is on raw pipe data, independent of decoded Python strings.
    target = memoryview(budget["raw"])
    if sink == "err":
        target = target[::-1]
    while chunk := os.read(fd, _CHUNK):
        with budget["lock"]:
            left = budget["left"]
            if left:
                start = budget[sink]
                used = min(left, len(chunk))
                target[start:start + used] = memoryview(chunk)[:used]
                budget[sink] += used
                budget["left"] -= used
            if len(chunk) > left and not budget["overflow"]:
                budget["overflow"] = True
                budget["kill"]()
        del chunk


def _start_reader(stream: Any, sink: str, budget: dict[str, Any], errors: list[BaseException]) -> threading.Thread:
    def run() -> None:
        try:
            _reader(stream, sink, budget)
        except BaseException as exc:  # noqa: BLE001 - recorded; a failed reader fails the run
            errors.append(exc)
    t = threading.Thread(target=run, name="hive-sbx-reader", daemon=True)
    t.start()
    return t


def _reap(k: Any, job: int, proc: subprocess.Popen, readers: list[threading.Thread], budget: dict[str, Any]) -> tuple[bool, bool]:
    """Terminate the whole job (descendants holding the pipes included), join the readers, confirm the job
    is empty. Returns (job_empty_confirmed, readers_done)."""
    deadline = time.monotonic() + _REAP_S
    k.TerminateJobObject(job, 1)
    if proc.returncode is None:
        try:
            proc.wait(max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            pass
    for t in readers:
        t.join(max(0.0, deadline - time.monotonic()))
    with budget["lock"]:
        budget["kill"] = lambda: None  # a late reader must never touch the handle once it is closed (and reused)
    return _job_empty(job, max(0.0, deadline - time.monotonic())), not any(t.is_alive() for t in readers)


_FAULTS = (  # applied in order; the last one that applies names the run
    ("guard_refused", "sandbox.guard_refused", "The sandbox guard stopped the program from leaving its workspace."),
    ("overflow", "sandbox.output_overflow", "The program wrote more output than allowed, so every process in it was stopped."),
    ("timed_out", "sandbox.timeout", "The run hit its time limit and every process in it was stopped."),
    ("reader_failed", "sandbox.reader_failed", "The sandbox could not read the program's output, so the run is not trusted."),
    ("reap_failed", "sandbox.reap_failed", "The sandbox could not confirm every process stopped, so the run is not trusted."),
)


def run_sandboxed(argv: list[str], policy: SandboxPolicy, *, cwd: str | Path | None = None) -> SandboxResult:
    """Run argv inside a Job Object with a scrubbed env, confined to policy.workspace. Never raises; the
    result says what happened and why. A parent-side failure is `refused`, rule_id sandbox.internal_error."""
    try:
        return _run_sandboxed(argv, policy, cwd)
    except Exception as exc:  # noqa: BLE001 - the contract is a result, never an exception
        try:
            av = [str(a) for a in argv]
        except Exception:  # noqa: BLE001
            av = []
        return SandboxResult(av, True, "sandbox.internal_error",
                             f"The sandbox failed internally ({type(exc).__name__}), so the run was stopped.")


def _run_sandboxed(argv: list[str], policy: SandboxPolicy, cwd: str | Path | None) -> SandboxResult:
    ws = Path(policy.workspace)
    if not ws.is_dir() or _is_reparse(ws):
        return SandboxResult(list(argv or []), True, "sandbox.bad_workspace", "The workspace folder is missing or is a link.")
    run_cwd = confine_path(cwd if cwd is not None else ws, ws)
    if run_cwd is None or not run_cwd.is_dir():
        return SandboxResult(list(argv), True, "sandbox.cwd_outside", "The working folder is outside the workspace, so the run is refused.")
    bad = _precheck(list(argv), ws)
    if bad:
        return SandboxResult(list(argv), True, bad[0], bad[1])
    exe = shutil.which(argv[0]) or argv[0]
    k = _k32()
    guard = job = proc = None
    readers: list[threading.Thread] = []
    errors: list[BaseException] = []
    raw = bytearray(max(0, int(policy.max_output_bytes)))
    budget: dict[str, Any] = {"lock": threading.Lock(), "raw": raw, "left": len(raw), "out": 0, "err": 0,
                              "overflow": False, "kill": lambda: None}
    reaped = False
    try:
        guard = _write_guard(ws) if _is_python(exe) else None
        job = _create_job(policy.memory_limit_mb, policy.max_processes)
        try:
            proc = subprocess.Popen(
                [exe, *argv[1:]], cwd=str(run_cwd), env=scrubbed_env(policy, guard), shell=False,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=CREATE_SUSPENDED | CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP,
            )
        except OSError as exc:
            return SandboxResult(list(argv), True, "sandbox.spawn_failed", f"The program could not start: {exc.strerror or exc}."[:150])
        handle = int(proc._handle)  # type: ignore[attr-defined]
        if not k.AssignProcessToJobObject(job, handle):
            proc.kill()  # still suspended and outside the job; the finally waits for it
            return SandboxResult(list(argv), True, "sandbox.job_assign_failed", "The run could not be confined, so it was stopped.")
        budget["kill"] = lambda: k.TerminateJobObject(job, 1)
        readers.append(_start_reader(proc.stdout, "out", budget, errors))
        readers.append(_start_reader(proc.stderr, "err", budget, errors))
        ctypes.windll.ntdll.NtResumeProcess(wintypes.HANDLE(handle))
        timed_out = False
        try:
            proc.wait(timeout=policy.timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
        empty, readers_done = _reap(k, job, proc, readers, budget)
        reaped = True
        with budget["lock"]:
            budget["left"] = 0
            stdout = str(memoryview(raw)[:budget["out"]], "utf-8", "replace")
            if budget["err"]:
                raw.reverse()
            stderr = str(memoryview(raw)[:budget["err"]], "utf-8", "replace")
        flags = {"guard_refused": _MARKER in stderr, "overflow": bool(budget["overflow"]), "timed_out": timed_out,
                 "reader_failed": bool(errors) or not readers_done, "reap_failed": not empty}
        res = SandboxResult(list(argv), False, "sandbox.ran", "The command ran inside the sandbox.",
                            returncode=proc.returncode, stdout=stdout, stderr=stderr, timed_out=timed_out,
                            job_enforced=True, pid=proc.pid, output_overflow=flags["overflow"],
                            guard_refused=flags["guard_refused"], job_empty_confirmed=empty)
        for name, rule, why in _FAULTS:
            if flags[name]:
                res.rule_id, res.why_plain = rule, why
        # The guard marker is child-forgeable: it may only make a run fail, never pass.
        if any(flags.values()) and res.returncode in (0, None):
            res.returncode = 1
        return res
    finally:
        if proc is not None and not reaped:
            deadline = time.monotonic() + _REAP_S
            try:
                if job is not None:
                    _reap(k, job, proc, readers, budget)
                if proc.returncode is None:
                    proc.kill()
                    proc.wait(max(0.0, deadline - time.monotonic()))
            except Exception:  # noqa: BLE001 - cleanup continues; KILL_ON_JOB_CLOSE below still ends the tree
                pass
        if proc is not None:
            # ponytail: a reader still alive past its join keeps its pipe open; closing it under a blocked
            # read risks fd reuse. It is a daemon thread and the run already reports sandbox.reader_failed.
            for i, f in enumerate((proc.stdout, proc.stderr)):
                if f is not None and not (i < len(readers) and readers[i].is_alive()):
                    try:
                        f.close()
                    except OSError:
                        pass
        if job is not None:
            k.CloseHandle(job)  # KILL_ON_JOB_CLOSE: nothing outlives the run
        if guard is not None:
            shutil.rmtree(guard, ignore_errors=True)


# ---- pinned tool verification ---------------------------------------------------------------------
def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_toolhive(exe: Path = THV_EXE) -> dict[str, Any]:
    """thv.exe must match its recorded hash; the archive pin is re-checked whenever the zip is on disk."""
    out: dict[str, Any] = {"tool": "toolhive", "version": THV_VERSION, "path": str(exe),
                           "archive_sha256_pinned": THV_ARCHIVE_SHA256, "archive_present": THV_ARCHIVE.exists()}
    out["exe_sha256"] = sha256_file(exe) if exe.exists() else None
    out["exe_ok"] = out["exe_sha256"] == THV_EXE_SHA256
    out["archive_ok"] = sha256_file(THV_ARCHIVE) == THV_ARCHIVE_SHA256 if out["archive_present"] else None
    out["ok"] = out["exe_ok"] and out["archive_ok"] is not False
    return out


def verify_srt(package_dir: Path = SRT_DIR, archive: Path = SRT_ARCHIVE) -> dict[str, Any]:
    """The npm tarball must match its pin, and the extracted srt-win.exe must be byte-identical to it."""
    exe = package_dir / "vendor" / "srt-win" / "x64" / "srt-win.exe"
    out: dict[str, Any] = {"tool": "srt", "version": SRT_VERSION, "path": str(exe), "archive_sha256_pinned": SRT_ARCHIVE_SHA256}
    out["archive_ok"] = archive.exists() and sha256_file(archive) == SRT_ARCHIVE_SHA256
    out["exe_sha256"] = sha256_file(exe) if exe.exists() else None
    member_sha = None
    if out["archive_ok"]:
        with tarfile.open(archive, "r:gz") as tf:
            f = tf.extractfile(SRT_WIN_MEMBER)
            member_sha = hashlib.sha256(f.read()).hexdigest() if f else None
    out["exe_matches_archive"] = member_sha is not None and member_sha == out["exe_sha256"]
    try:
        pkg = json.loads((package_dir / "package.json").read_text(encoding="utf-8"))
        out["package_version_ok"] = pkg.get("version") == SRT_VERSION
    except (OSError, ValueError):
        out["package_version_ok"] = False
    out["ok"] = bool(out["archive_ok"] and out["exe_matches_archive"] and out["package_version_ok"])
    return out


def srt_settings(policy: SandboxPolicy) -> dict[str, Any]:
    """srt --settings document for the same workspace: no domains, no local binding, writes only there."""
    ws = str(Path(policy.workspace).resolve())
    return {
        "network": {"allowedDomains": [], "deniedDomains": [], "allowLocalBinding": False},
        "filesystem": {"denyRead": [str(Path.home() / ".ssh"), str(Path.home() / ".aws")], "allowRead": [ws],
                       "allowWrite": [ws], "denyWrite": [str(Path(ws) / ".env")]},
    }


def write_srt_settings(policy: SandboxPolicy, path: str | Path) -> Path:
    p = Path(path)
    if confine_path(p, policy.workspace) is None:
        raise ValueError("srt settings must be written inside the workspace")
    p.write_text(json.dumps(srt_settings(policy), indent=2), encoding="utf-8")
    return p


def srt_win_status(exe: Path = SRT_WIN_EXE) -> dict[str, Any]:
    """Read-only `srt-win status`: is the WFP egress fence installed (needs one elevated install)?"""
    if not exe.exists():
        return {"installed": False, "reason": "srt-win.exe missing"}
    try:
        cp = subprocess.run([str(exe), "status"], capture_output=True, timeout=30, shell=False, check=False,
                            env={**{k: os.environ[k] for k in _ENV_ALLOW if k in os.environ}, **FORCED_ENV})
        doc = json.loads(cp.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError) as exc:
        return {"installed": False, "reason": f"status unreadable: {exc}"[:200]}
    user = (doc.get("user") or {}).get("user") or {}
    return {"installed": bool(user.get("exists")), "setup_version": (doc.get("user") or {}).get("setup_version"),
            "wfp_state": (doc.get("wfp") or {}).get("state"), "raw": doc}

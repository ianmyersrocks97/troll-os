"""Focus 6 Unified Cross-OS Desktop Launcher (Pantheon/Genesis converged).

Converged launcher matching the Debian 13 Sway/UDS OS UX and Windows host
loopback UX:
  - Windows mode: strictly binds Coordinator to 127.0.0.1 (ephemeral port=0),
    confines child lifecycle in a Win32 Job Object (KILL_ON_JOB_CLOSE) with
    verified terminate/wait/kill fallback (zero orphans), waits bounded time
    for ready_file, and supports headless/managed launch or local Edge/Chrome
    --app=<launchUrl> discovery without touching host Registry, Start Menu,
    Desktop, or C: caches.
  - Debian 13 mode: validates confined POSIX Unix domain socket paths under
    /run/hexgenie/ or a caller-confined runtime directory, builds matching
    hardened systemd + Sway kiosk specifications (RestrictAddressFamilies=AF_UNIX,
    PrivateNetwork=true, User=hexgenie, Mod4+Escape / XF86Stop), and supports
    AF_UNIX HTTP client calls on POSIX.
  - Single-instance locking via atomic <state_dir>/launcher.lock with live-PID
    refusal and dead-PID stale-lock recovery.
  - Hardware Stop parity (atomic <state_dir>/STOP + loopback Bearer POST) and
    clear-stop parity.
  - Live Focus 1-5 Cross-OS parity verification (health, HexGenieOS.html
    SHA-256 & 0 on-disk/unauth <meta name="hg-coordinator"> tags, Harmonia
    state, Focus 3/4/5 routes, and zero AGPL forbidden strings).
  - Deterministic confined .cmd and .desktop shortcut exporters.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import http.client
import json
import math
import os
import posixpath
import re
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

if os.name == "nt":
    from ctypes import wintypes

_HERE = Path(__file__).resolve().parent
_SCAFFOLD_DIR = _HERE.parent
_REPO_ROOT = _SCAFFOLD_DIR.parent
DEFAULT_HTML = _REPO_ROOT / "scaffold" / "interface" / "genesis" / "HexGenieOS.html"
DEFAULT_DEBIAN13_UDS = "/run/hexgenie/coordinator.sock"
DEFAULT_DEBIAN13_RUNTIME_DIR = "/run/hexgenie"
DEFAULT_DEBIAN13_USER = "hexgenie"

VALID_MODES = frozenset({"windows", "debian13"})
_SAFE_POSIX_USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
_SAFE_ENV_VAR_RE = re.compile(r"^[A-Z_][A-Z0-9_]{0,63}$")
_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_TRAVERSAL_RE = re.compile(r"(?:^|[\\/])\.\.(?:[\\/]|$)|%2e%2e|\.\.%2f|\.\.%5c", re.IGNORECASE)
_SHELL_META_RE = re.compile(r'[&|<>^%!;"`\r\n\x00]')
_POSIX_SHELL_UNSAFE_RE = re.compile(r'[\s&|<>^%!;"\'`$()\\*?\[\]{}\r\n\x00]')
_META_COORDINATOR_TAG_RE = re.compile(
    r'<meta\b[^>]*\bname\s*=\s*["\']hg-coordinator["\'][^>]*>',
    re.IGNORECASE,
)
_LIVE_CSP_META = (
    '<meta http-equiv="Content-Security-Policy" '
    "content=\"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "font-src data:; img-src data: blob:; media-src data: blob:; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-src 'none'; object-src 'none'\">"
)
_STATIC_CSP_META = (
    '<meta http-equiv="Content-Security-Policy" '
    "content=\"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "font-src data:; img-src data: blob:; media-src data: blob:; "
    "base-uri 'none'; form-action 'none'; frame-src 'none'; object-src 'none'\">"
)
# Constructed without embedding the forbidden AGPL project literal in source.
_FORBIDDEN_AGPL_TOKEN = "".join(("mel", "low"))
_FORBIDDEN_AGPL_RE = re.compile(rf"\b{re.escape(_FORBIDDEN_AGPL_TOKEN)}\b", re.IGNORECASE)

# Win32 Job Object & process inspection constants
_JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x00000400
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_JOB_OBJECT_EXTENDED_LIMIT_INFO = 9
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
_ERROR_ACCESS_DENIED = 5
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_NO_WINDOW = 0x08000000
_FILE_ATTRIBUTE_REPARSE_POINT = 0x0400


class UnsafeLauncherPathError(ValueError):
    """Raised when a path fails traversal, UNC, ADS, or symlink confinement checks."""


class LauncherConfigError(ValueError):
    """Raised when LauncherConfig violates cross-OS security or binding invariants."""


class LauncherLockError(RuntimeError):
    """Raised when another live launcher instance holds <state_dir>/launcher.lock."""


class LauncherStartupError(RuntimeError):
    """Raised when the Coordinator subprocess fails to start or become ready."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow HTTP redirects off loopback."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # type: ignore[override]
        return None


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_reparse_or_symlink(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if os.path.islink(path):
        return True
    return bool(getattr(st, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT)


def _check_no_ads_colon(raw: str, *, posix_only: bool = False) -> None:
    if posix_only:
        if ":" in raw:
            raise UnsafeLauncherPathError(f"Colon not permitted in POSIX path: {raw!r}")
        return
    # Allow only a Windows drive colon at index 1 (e.g. "D:\\..." or "D:/...")
    rest = raw[2:] if len(raw) >= 2 and raw[0].isalpha() and raw[1] == ":" else raw
    if ":" in rest:
        raise UnsafeLauncherPathError(f"NTFS ADS / extra colon refused in path: {raw!r}")


def validate_confined_path(
    raw: str | Path,
    *,
    base_root: Path | None = None,
    must_exist: bool = False,
) -> Path:
    """Validate a host filesystem path against traversal, UNC, ADS, and symlink escape."""
    raw_str = os.fspath(raw)
    if not isinstance(raw_str, str) or not raw_str.strip():
        raise UnsafeLauncherPathError("Path must be a non-empty string")
    if "\x00" in raw_str or "\r" in raw_str or "\n" in raw_str:
        raise UnsafeLauncherPathError(f"Control characters refused in path: {raw_str!r}")
    if raw_str.startswith("\\\\") or raw_str.startswith("//"):
        raise UnsafeLauncherPathError(f"UNC / device path refused: {raw_str!r}")
    if _TRAVERSAL_RE.search(raw_str):
        raise UnsafeLauncherPathError(f"Path traversal refused: {raw_str!r}")
    _check_no_ads_colon(raw_str, posix_only=(os.name != "nt"))

    if base_root is not None:
        root_resolved = validate_confined_path(base_root)
        candidate = Path(raw_str)
        joined = candidate if candidate.is_absolute() else (root_resolved / candidate)
        # Walk existing segments inside base_root before resolving so symlinks cannot escape.
        try:
            rel_parts = joined.relative_to(root_resolved).parts
        except ValueError:
            # May differ only by casing / short names; verify after checking reparse on target
            if _is_reparse_or_symlink(joined):
                raise UnsafeLauncherPathError(f"Symlink/reparse escape refused: {joined}")
            resolved = joined.resolve()
            if not resolved.is_relative_to(root_resolved):
                raise UnsafeLauncherPathError(f"Path escapes confined root {root_resolved}: {raw_str!r}")
            return resolved

        cur = root_resolved
        for part in rel_parts:
            cur = cur / part
            if _is_reparse_or_symlink(cur):
                raise UnsafeLauncherPathError(f"Symlink/reparse segment refused: {cur}")
        resolved = cur.resolve()
        if not resolved.is_relative_to(root_resolved):
            raise UnsafeLauncherPathError(f"Path escapes confined root {root_resolved}: {raw_str!r}")
        if must_exist and not resolved.exists():
            raise UnsafeLauncherPathError(f"Required path does not exist: {resolved}")
        return resolved

    p = Path(raw_str)
    # Check existing ancestors and target itself for symlinks / NTFS reparse points
    abs_p = Path(os.path.abspath(raw_str))
    check_nodes = [abs_p, *abs_p.parents]
    if os.name != "nt":
        # Skip OS top-level compatibility symlinks like /var -> /private/var on non-Windows
        check_nodes = [n for n in check_nodes if len(n.parts) > 2]
    for node in check_nodes:
        if _is_reparse_or_symlink(node):
            raise UnsafeLauncherPathError(f"Symlink/reparse path component refused: {node}")

    resolved = abs_p.resolve()
    if must_exist and not resolved.exists():
        raise UnsafeLauncherPathError(f"Required path does not exist: {resolved}")
    return resolved


def validate_posix_confined_path(
    raw: str,
    *,
    allowed_prefixes: tuple[str, ...] | None = None,
) -> str:
    """Validate a POSIX path string (usable on both Windows and Linux for Debian 13 parity)."""
    if not isinstance(raw, str) or not raw.strip():
        raise UnsafeLauncherPathError("POSIX path must be a non-empty string")
    if "\x00" in raw or "\r" in raw or "\n" in raw or "\\" in raw:
        raise UnsafeLauncherPathError(f"Invalid characters in POSIX path: {raw!r}")
    if _POSIX_SHELL_UNSAFE_RE.search(raw):
        raise UnsafeLauncherPathError(f"Shell-unsafe character in POSIX path: {raw!r}")
    if ":" in raw:
        raise UnsafeLauncherPathError(f"Colon refused in POSIX path: {raw!r}")
    if not raw.startswith("/") or raw.startswith("//"):
        raise UnsafeLauncherPathError(f"POSIX path must be a single-slash absolute path: {raw!r}")
    if _TRAVERSAL_RE.search(raw):
        raise UnsafeLauncherPathError(f"Path traversal refused in POSIX path: {raw!r}")
    segments = [seg for seg in raw.split("/") if seg]
    if any(seg in (".", "..") for seg in segments):
        raise UnsafeLauncherPathError(f"Dot segment refused in POSIX path: {raw!r}")
    normalized = posixpath.normpath(raw)
    if normalized != raw.rstrip("/") and raw != "/":
        raise UnsafeLauncherPathError(f"Non-canonical POSIX path refused: {raw!r}")

    if allowed_prefixes is not None:
        ok_prefix = False
        for pref in allowed_prefixes:
            p_norm = pref.rstrip("/")
            if not p_norm:
                raise UnsafeLauncherPathError("Confined POSIX prefix must not be root '/'")
            if normalized.startswith(p_norm + "/") and len(normalized) > len(p_norm) + 1:
                ok_prefix = True
                break
        if not ok_prefix:
            raise UnsafeLauncherPathError(
                f"POSIX path {raw!r} must reside under one of {allowed_prefixes!r}"
            )

    if os.name == "posix":
        # Verify no existing component is a symlink on POSIX hosts
        cur = Path("/")
        for seg in segments:
            cur = cur / seg
            if os.path.islink(cur):
                raise UnsafeLauncherPathError(f"Symlink component refused in POSIX path: {cur}")
    return normalized


def validate_loopback_base_url(base_url: str) -> str:
    """Strictly require http://127.0.0.1:<port> with no userinfo, query, or fragment."""
    if not isinstance(base_url, str) or not base_url.strip():
        raise LauncherConfigError("base_url must be a non-empty string")
    parsed = urllib.parse.urlsplit(base_url.strip())
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port is None
        or not (1 <= parsed.port <= 65535)
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise LauncherConfigError(f"Refusing non-loopback or malformed Coordinator URL: {base_url!r}")
    return f"http://127.0.0.1:{parsed.port}"


def validate_loopback_launch_url(launch_url: str, expected_base_url: str) -> str:
    """Strictly require <expected_base_url>/?boot=<token> with no external host."""
    base = validate_loopback_base_url(expected_base_url)
    if not isinstance(launch_url, str) or _SHELL_META_RE.search(launch_url):
        raise LauncherConfigError(f"Malformed launch URL: {launch_url!r}")
    parsed = urllib.parse.urlsplit(launch_url)
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port is None
        or f"http://127.0.0.1:{parsed.port}" != base
        or parsed.path != "/"
        or parsed.fragment
    ):
        raise LauncherConfigError(f"Launch URL does not match loopback Coordinator origin: {launch_url!r}")
    qs = urllib.parse.parse_qs(parsed.query, strict_parsing=True)
    boot_vals = qs.get("boot")
    if list(qs.keys()) != ["boot"] or not boot_vals or not boot_vals[0].strip():
        raise LauncherConfigError(f"Launch URL missing single boot token parameter: {launch_url!r}")
    return launch_url


# ---- Win32 Job Object & PID liveness --------------------------------------------------------------
if os.name == "nt":
    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class _BASIC_LIMIT(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _EXTENDED_LIMIT(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BASIC_LIMIT),
            ("IoInfo", _IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]


def _win32_kernel32() -> Any:
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.SetInformationJobObject.restype = wintypes.BOOL
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k.AssignProcessToJobObject.restype = wintypes.BOOL
    k.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k.TerminateJobObject.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.CloseHandle.restype = wintypes.BOOL
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k.GetExitCodeProcess.restype = wintypes.BOOL
    return k


class _Win32JobObject:
    """Owns child processes under KILL_ON_JOB_CLOSE on Windows."""

    def __init__(self) -> None:
        self._k32 = _win32_kernel32()
        job = self._k32.CreateJobObjectW(None, None)
        if not job:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
        info = _EXTENDED_LIMIT()
        info.BasicLimitInformation.LimitFlags = (
            _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | _JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
        )
        ok = self._k32.SetInformationJobObject(
            job,
            _JOB_OBJECT_EXTENDED_LIMIT_INFO,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not ok:
            err = ctypes.get_last_error()
            self._k32.CloseHandle(job)
            raise OSError(err, "SetInformationJobObject failed")
        self.handle: int | None = int(job)

    def assign_process(self, proc_handle: int) -> bool:
        if not self.handle:
            return False
        return bool(self._k32.AssignProcessToJobObject(self.handle, proc_handle))

    def terminate(self, exit_code: int = 1) -> bool:
        if not self.handle:
            return False
        return bool(self._k32.TerminateJobObject(self.handle, exit_code))

    def close(self) -> None:
        if self.handle:
            h = self.handle
            self.handle = None
            self._k32.CloseHandle(h)


def is_pid_alive(pid: int) -> bool:
    """Return True if process `pid` is currently running."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if os.name == "nt":
        k = _win32_kernel32()
        h = k.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return ctypes.get_last_error() == _ERROR_ACCESS_DENIED
        try:
            code = wintypes.DWORD()
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == _STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


# ---- POSIX Unix-socket HTTP client ----------------------------------------------------------------
class _UnixHTTPConnection(http.client.HTTPConnection):
    """HTTP/1.1 client over a confined AF_UNIX domain socket (POSIX only)."""

    def __init__(self, uds_path: str, timeout: float = 10.0) -> None:
        super().__init__("localhost", timeout=timeout)
        self._uds_path = uds_path

    def connect(self) -> None:
        if os.name != "posix" or not hasattr(socket, "AF_UNIX"):
            raise RuntimeError("Unix domain socket HTTP client requires POSIX AF_UNIX")
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self._uds_path)
        self.sock = sock


# ---- Data Models ----------------------------------------------------------------------------------
@dataclass
class LauncherConfig:
    """Validated Cross-OS Desktop Launcher configuration."""

    state_dir: Path | str
    mode: str = field(default_factory=lambda: "windows" if os.name == "nt" else "debian13")
    host: str = "127.0.0.1"
    port: int = 0
    uds_path: str | None = None
    confined_runtime_dir: str | None = None
    html_path: Path | str = DEFAULT_HTML
    python_executable: Path | str = field(default_factory=lambda: sys.executable)
    no_dbos: bool = False
    open_browser: bool = False
    browser_executable: Path | str | None = None
    ready_timeout_s: float = 30.0
    shutdown_timeout_s: float = 10.0
    http_timeout_s: float = 10.0
    systemd_user: str = DEFAULT_DEBIAN13_USER
    passphrase_env: str | None = None

    def __post_init__(self) -> None:
        if self.mode not in VALID_MODES:
            raise LauncherConfigError(f"Unsupported launcher mode {self.mode!r}; expected one of {sorted(VALID_MODES)}")

        if isinstance(self.port, bool) or not isinstance(self.port, int) or not (0 <= self.port <= 65535):
            raise LauncherConfigError(f"Invalid TCP port {self.port!r}; expected integer 0..65535")

        for field_name, max_val in (
            ("ready_timeout_s", 300.0),
            ("shutdown_timeout_s", 120.0),
            ("http_timeout_s", 120.0),
        ):
            val = getattr(self, field_name)
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or not (0 < float(val) <= max_val):
                raise LauncherConfigError(f"{field_name} must be finite in (0, {max_val}], got {val!r}")
            setattr(self, field_name, float(val))

        if not isinstance(self.systemd_user, str) or not _SAFE_POSIX_USER_RE.fullmatch(self.systemd_user):
            raise LauncherConfigError(f"Invalid systemd_user {self.systemd_user!r}")

        if self.passphrase_env is not None:
            if not isinstance(self.passphrase_env, str) or not _SAFE_ENV_VAR_RE.fullmatch(self.passphrase_env):
                raise LauncherConfigError(f"Invalid passphrase_env {self.passphrase_env!r}")

        if self.mode == "windows":
            # Strictly enforce 127.0.0.1 loopback only (rejects 0.0.0.0, LAN IPs, non-loopback)
            if self.host != "127.0.0.1":
                raise LauncherConfigError(
                    f"Windows loopback mode requires host == '127.0.0.1'; refused {self.host!r}"
                )
            self.state_dir = validate_confined_path(self.state_dir)
            self.html_path = validate_confined_path(self.html_path)
            self.python_executable = validate_confined_path(self.python_executable)
            if self.browser_executable is not None:
                self.browser_executable = validate_confined_path(self.browser_executable)
        else:
            # Debian 13 POSIX Unix-socket parity mode
            allowed_prefixes = [DEFAULT_DEBIAN13_RUNTIME_DIR]
            if self.confined_runtime_dir is not None:
                rt_dir = validate_posix_confined_path(self.confined_runtime_dir)
                self.confined_runtime_dir = rt_dir
                allowed_prefixes.append(rt_dir)
            raw_uds = self.uds_path if self.uds_path is not None else DEFAULT_DEBIAN13_UDS
            self.uds_path = validate_posix_confined_path(raw_uds, allowed_prefixes=tuple(allowed_prefixes))
            # state_dir may be a POSIX runtime path (even when validated on Windows) or a confined host path
            raw_state = os.fspath(self.state_dir)
            if isinstance(raw_state, str) and raw_state.startswith("/"):
                self.state_dir = PurePosixPath(validate_posix_confined_path(raw_state))
            else:
                self.state_dir = validate_confined_path(raw_state)
            raw_html = os.fspath(self.html_path)
            if isinstance(raw_html, str) and raw_html.startswith("/"):
                self.html_path = PurePosixPath(validate_posix_confined_path(raw_html))
            else:
                self.html_path = validate_confined_path(raw_html)
            raw_py = os.fspath(self.python_executable)
            if isinstance(raw_py, str) and raw_py.startswith("/"):
                self.python_executable = PurePosixPath(validate_posix_confined_path(raw_py))
            else:
                self.python_executable = validate_confined_path(raw_py)

    @property
    def coordinator_state_dir(self) -> Path:
        return Path(self.state_dir) / "coordinator"

    @property
    def ready_file_path(self) -> Path:
        return Path(self.state_dir) / "coordinator.ready.json"

    @property
    def lock_file_path(self) -> Path:
        return Path(self.state_dir) / "launcher.lock"

    @property
    def stop_file_path(self) -> Path:
        return Path(self.state_dir) / "STOP"

    @property
    def log_file_path(self) -> Path:
        return Path(self.state_dir) / "coordinator.log"


@dataclass(frozen=True)
class HardwareStopResult:
    """Result of hardware Stop parity trigger (Mod4+Escape / XF86Stop contract)."""

    stop_file_written: bool
    coordinator_stopped: bool
    paused_tasks: list[str]
    status_code: int
    stop_file_path: str = ""
    endpoint_used: str = ""
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CrossOSParityReport:
    """JSON-serializable Focus 1-5 Cross-OS parity verification report."""

    ok: bool
    mode: str
    base_url: str
    health_ok: bool
    health_status: int
    health_payload: dict[str, Any]
    root_status: int
    unauth_root_status: int
    html_disk_sha256: str
    html_served_canonical_sha256: str
    html_sha256_match: bool
    disk_meta_coordinator_count: int
    unauth_meta_coordinator_count: int
    served_runtime_meta_count: int
    html_no_store: bool
    harmonia_state_ok: bool
    harmonia_state_status: int
    harmonia_rotation_ok: bool
    routes: dict[str, dict[str, Any]]
    agpl_forbidden_hits: int
    debian13_spec_valid: bool
    checks: dict[str, bool]
    errors: list[str]
    checked_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, sort_keys=True)


# ---- HTTP & HTML Inspection Helpers ---------------------------------------------------------------
def _http_request_loopback(
    base_url: str,
    method: str,
    path: str,
    *,
    token: str | None = None,
    json_body: dict[str, Any] | None = None,
    accept: str | None = None,
    timeout_s: float = 10.0,
) -> tuple[int, dict[str, str], bytes]:
    """Perform a strict loopback-only, no-proxy, no-redirect HTTP request."""
    clean_base = validate_loopback_base_url(base_url)
    if not path.startswith("/") or ".." in path or "\r" in path or "\n" in path:
        raise ValueError(f"Invalid request path: {path!r}")
    url = f"{clean_base}{path}"
    headers: dict[str, str] = {"Origin": clean_base}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if accept:
        headers["Accept"] = accept
    data: bytes | None = None
    if json_body is not None:
        data = json.dumps(json_body, separators=(",", ":")).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif method.upper() == "POST":
        data = b""

    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    try:
        with _NO_PROXY_OPENER.open(req, timeout=timeout_s) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return int(resp.status), resp_headers, resp.read()
    except urllib.error.HTTPError as exc:
        resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        body = exc.read() if exc.fp is not None else b""
        return int(exc.code), resp_headers, body


def _http_request_uds(
    uds_path: str,
    method: str,
    path: str,
    *,
    token: str | None = None,
    json_body: dict[str, Any] | None = None,
    accept: str | None = None,
    timeout_s: float = 10.0,
) -> tuple[int, dict[str, str], bytes]:
    """Perform an HTTP request over a confined POSIX Unix domain socket."""
    if not path.startswith("/") or ".." in path or "\r" in path or "\n" in path:
        raise ValueError(f"Invalid request path: {path!r}")
    headers: dict[str, str] = {"Host": "localhost"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if accept:
        headers["Accept"] = accept
    body_bytes: bytes | None = None
    if json_body is not None:
        body_bytes = json.dumps(json_body, separators=(",", ":")).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif method.upper() == "POST":
        body_bytes = b""

    conn = _UnixHTTPConnection(uds_path, timeout=timeout_s)
    try:
        conn.request(method.upper(), path, body=body_bytes, headers=headers)
        resp = conn.getresponse()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return int(resp.status), resp_headers, resp.read()
    finally:
        conn.close()


def _count_meta_coordinator_tags(html_text: str) -> int:
    return len(_META_COORDINATOR_TAG_RE.findall(html_text))


def _canonicalize_served_html(served_html: str) -> str:
    """Strip Coordinator's single ephemeral HTTP-response-only CSP/meta injection.

    `scaffold/coordinator/server.py` keeps on-disk HexGenieOS.html completely
    token-free (0 `<meta name="hg-coordinator">` tags) and injects one
    ephemeral `<meta name="hg-coordinator">` tag + `connect-src 'self'` CSP
    into authenticated `GET /` responses (`Cache-Control: no-store, private`).
    Reversing that exact single injection recovers the canonical HTML bytes so
    we can verify byte-for-byte SHA-256 identity against on-disk HexGenieOS.html.
    """
    out = served_html
    csp_pattern = re.compile(
        re.escape(_LIVE_CSP_META) + r'\r?\n<meta\b[^>]*\bname\s*=\s*["\']hg-coordinator["\'][^>]*>',
        re.IGNORECASE,
    )
    out, replaced = csp_pattern.subn(_STATIC_CSP_META, out, count=1)
    if replaced:
        return out
    # Fallback branch matching server.py: raw_html.replace("<title>", f"{meta}\n<title>", 1)
    return re.sub(
        r'<meta\b[^>]*\bname\s*=\s*["\']hg-coordinator["\'][^>]*>\r?\n(?=<title\b)',
        "",
        out,
        count=1,
        flags=re.IGNORECASE,
    )


def _atomic_write_text(path: Path, text: str, *, confined_root: Path) -> None:
    """Atomically write UTF-8 text inside `confined_root` without following symlinks."""
    target = validate_confined_path(path, base_root=confined_root)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_name = f".{target.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp"
    tmp_path = validate_confined_path(target.parent / tmp_name, base_root=confined_root)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(str(tmp_path), flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(str(tmp_path), str(target))
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def discover_local_browser(preferred: Path | str | None = None) -> Path | None:
    """Discover a local Edge or Chrome binary via read-only filesystem checks.

    Never reads/writes Windows Registry, never modifies caches, and never falls
    back to shell commands or remote installers.
    """
    if preferred is not None:
        cand = validate_confined_path(preferred)
        return cand if cand.is_file() else None

    candidates: list[Path] = []
    if os.name == "nt":
        for env_var in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            base = os.environ.get(env_var, "").strip()
            if not base:
                continue
            b = Path(base)
            candidates.extend(
                [
                    b / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                    b / "Google" / "Chrome" / "Application" / "chrome.exe",
                ]
            )
    else:
        candidates.extend(
            [
                Path("/usr/bin/chromium"),
                Path("/usr/bin/chromium-browser"),
                Path("/usr/bin/google-chrome"),
                Path("/usr/bin/microsoft-edge"),
            ]
        )

    for cand in candidates:
        try:
            if not _is_reparse_or_symlink(cand) and cand.is_file():
                return cand.resolve()
        except OSError:
            continue
    return None


def build_browser_command(
    launch_url: str,
    expected_base_url: str,
    *,
    browser_executable: Path | str,
    state_dir: Path | str,
) -> list[str]:
    """Build a confined `--app=<launchUrl>` argv list with profile inside `state_dir`."""
    clean_launch = validate_loopback_launch_url(launch_url, expected_base_url)
    browser_path = validate_confined_path(browser_executable)
    root = validate_confined_path(state_dir)
    profile_dir = validate_confined_path(root / "browser-profile", base_root=root)
    return [
        str(browser_path),
        f"--app={clean_launch}",
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-networking",
    ]


def build_debian13_spec(
    *,
    state_dir: str = "/var/lib/hexgenie/launcher",
    uds_path: str = DEFAULT_DEBIAN13_UDS,
    confined_runtime_dir: str | None = None,
    html_path: str = "/usr/lib/hexgenie/scaffold/interface/genesis/HexGenieOS.html",
    python_executable: str = "/usr/bin/python3",
    systemd_user: str = DEFAULT_DEBIAN13_USER,
    no_dbos: bool = False,
) -> dict[str, Any]:
    """Build matching Debian 13 systemd + Sway kiosk + UDS Coordinator specification."""
    if not isinstance(systemd_user, str) or not _SAFE_POSIX_USER_RE.fullmatch(systemd_user):
        raise LauncherConfigError(f"Invalid systemd_user {systemd_user!r}")
    allowed_prefixes = [DEFAULT_DEBIAN13_RUNTIME_DIR]
    if confined_runtime_dir is not None:
        allowed_prefixes.append(validate_posix_confined_path(confined_runtime_dir))
    clean_uds = validate_posix_confined_path(uds_path, allowed_prefixes=tuple(allowed_prefixes))
    clean_state = validate_posix_confined_path(state_dir)
    clean_html = validate_posix_confined_path(html_path)
    clean_py = validate_posix_confined_path(python_executable)

    coord_state = posixpath.join(clean_state, "coordinator")
    ready_file = posixpath.join(clean_state, "coordinator.ready.json")
    stop_file = posixpath.join(clean_state, "STOP")

    coordinator_argv = [
        clean_py,
        "-B",
        "-m",
        "scaffold.coordinator.server",
        "--state-dir",
        coord_state,
        "--uds",
        clean_uds,
        "--html",
        clean_html,
        "--ready-file",
        ready_file,
    ]
    if no_dbos:
        coordinator_argv.append("--no-dbos")

    stop_argv = [
        clean_py,
        "-B",
        "-m",
        "scaffold.launcher.desktop_launcher",
        "--mode",
        "debian13",
        "--state-dir",
        clean_state,
        "--uds",
        clean_uds,
        "--stop",
    ]

    systemd_unit = "\n".join(
        [
            "[Unit]",
            "Description=HexGenieOS Genesis/Pantheon Local Coordinator (UDS)",
            "After=local-fs.target",
            "",
            "[Service]",
            "Type=simple",
            f"User={systemd_user}",
            f"ExecStart={' '.join(coordinator_argv)}",
            "UMask=0077",
            "NoNewPrivileges=true",
            "PrivateTmp=true",
            "PrivateNetwork=true",
            "RestrictAddressFamilies=AF_UNIX",
            "RestrictSUIDSGID=true",
            "LockPersonality=true",
            "ProtectSystem=strict",
            "ProtectHome=true",
            "KillMode=control-group",
            "Restart=on-failure",
            "RestartSec=2",
            "",
            "[Install]",
            "WantedBy=default.target",
            "",
        ]
    )

    sway_kiosk_config = "\n".join(
        [
            "# HexGenieOS Debian 13 Sway Kiosk + Hardware Stop Contract",
            f"set $hg_stop_cmd {' '.join(stop_argv)}",
            "bindsym Mod4+Escape exec $hg_stop_cmd",
            "bindsym XF86Stop exec $hg_stop_cmd",
            f"# Atomic stop sentinel: {stop_file}",
            f"exec {clean_py} -IB -m scaffold.launcher.desktop_launcher --mode debian13 --state-dir {clean_state} --uds {clean_uds} --html {clean_html}",
            "",
        ]
    )

    return {
        "mode": "debian13",
        "uds_path": clean_uds,
        "state_dir": clean_state,
        "stop_file": stop_file,
        "ready_file": ready_file,
        "systemd_user": systemd_user,
        "coordinator_argv": coordinator_argv,
        "stop_argv": stop_argv,
        "systemd_unit": systemd_unit,
        "sway_kiosk_config": sway_kiosk_config,
    }


# ---- DesktopLauncher ------------------------------------------------------------------------------
class DesktopLauncher:
    """Unified Cross-OS Desktop Launcher managing the HIVE Coordinator lifecycle."""

    def __init__(self, config: LauncherConfig) -> None:
        if not isinstance(config, LauncherConfig):
            raise TypeError("config must be a LauncherConfig instance")
        self.config = config
        self._proc: subprocess.Popen[Any] | None = None
        self._browser_proc: subprocess.Popen[Any] | None = None
        self._job: _Win32JobObject | None = None
        self._job_bound: bool = False
        self._lock_acquired: bool = False
        self._recovered_stale_lock: bool = False
        self._ready_info: dict[str, Any] | None = None
        self._coordinator_pid: int | None = None

    @property
    def ready_info(self) -> dict[str, Any] | None:
        return dict(self._ready_info) if self._ready_info is not None else None

    @property
    def base_url(self) -> str | None:
        return self._ready_info.get("baseUrl") if self._ready_info else None

    @property
    def port(self) -> int | None:
        return self._ready_info.get("port") if self._ready_info else None

    @property
    def token(self) -> str | None:
        return self._ready_info.get("token") if self._ready_info else None

    @property
    def launch_url(self) -> str | None:
        return self._ready_info.get("launchUrl") if self._ready_info else None

    @property
    def coordinator_pid(self) -> int | None:
        return self._coordinator_pid

    @property
    def job_bound(self) -> bool:
        return self._job_bound

    @property
    def recovered_stale_lock(self) -> bool:
        return self._recovered_stale_lock

    @property
    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def build_coordinator_command(self) -> list[str]:
        """Build the strictly confined `shell=False` Coordinator argv."""
        if self.config.mode == "debian13":
            spec = self.build_debian13_spec()
            return list(spec["coordinator_argv"])

        cmd = [
            str(self.config.python_executable),
            "-B",
            "-m",
            "scaffold.coordinator.server",
            "--state-dir",
            str(self.config.coordinator_state_dir),
            "--host",
            self.config.host,
            "--port",
            str(self.config.port),
            "--html",
            str(self.config.html_path),
            "--ready-file",
            str(self.config.ready_file_path),
        ]
        if self.config.no_dbos:
            cmd.append("--no-dbos")
        if self.config.passphrase_env:
            cmd.extend(["--passphrase-env", self.config.passphrase_env])
        return cmd

    def build_debian13_spec(self) -> dict[str, Any]:
        """Return Debian 13 systemd + Sway kiosk + UDS specification."""
        state_str = (
            self.config.state_dir.as_posix()
            if str(self.config.state_dir).startswith("/")
            else "/var/lib/hexgenie/launcher"
        )
        html_str = (
            self.config.html_path.as_posix()
            if str(self.config.html_path).startswith("/")
            else "/usr/lib/hexgenie/scaffold/interface/genesis/HexGenieOS.html"
        )
        py_str = (
            self.config.python_executable.as_posix()
            if str(self.config.python_executable).startswith("/")
            else "/usr/bin/python3"
        )
        return build_debian13_spec(
            state_dir=state_str,
            uds_path=self.config.uds_path or DEFAULT_DEBIAN13_UDS,
            confined_runtime_dir=self.config.confined_runtime_dir,
            html_path=html_str,
            python_executable=py_str,
            systemd_user=self.config.systemd_user,
            no_dbos=self.config.no_dbos,
        )

    def _acquire_lock(self) -> None:
        state_root = validate_confined_path(self.config.state_dir)
        state_root.mkdir(parents=True, exist_ok=True)
        lock_path = validate_confined_path(self.config.lock_file_path, base_root=state_root)

        payload = json.dumps(
            {
                "pid": os.getpid(),
                "started_at": _utc_now_iso(),
                "mode": self.config.mode,
                "state_dir": str(state_root),
            },
            separators=(",", ":"),
        )

        for attempt in range(2):
            if _is_reparse_or_symlink(lock_path):
                raise UnsafeLauncherPathError(f"Lock path is a symlink/reparse point: {lock_path}")
            flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            try:
                fd = os.open(str(lock_path), flags, 0o600)
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as fh:
                        fh.write(payload)
                        fh.flush()
                        os.fsync(fh.fileno())
                except BaseException:
                    try:
                        lock_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    raise
                self._lock_acquired = True
                return
            except FileExistsError:
                if _is_reparse_or_symlink(lock_path):
                    raise UnsafeLauncherPathError(f"Lock path is a symlink/reparse point: {lock_path}")
                existing_pid: int | None = None
                existing_started = ""
                try:
                    raw = json.loads(lock_path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        pid_val = raw.get("pid")
                        if isinstance(pid_val, int) and not isinstance(pid_val, bool):
                            existing_pid = pid_val
                        existing_started = str(raw.get("started_at") or "")
                except (OSError, ValueError, json.JSONDecodeError):
                    existing_pid = None

                if existing_pid is not None and is_pid_alive(existing_pid):
                    raise LauncherLockError(
                        f"Duplicate launcher instance refused for {state_root} "
                        f"(active pid={existing_pid}, started_at={existing_started or 'unknown'})"
                    )

                if attempt == 0:
                    # Stale lock from dead PID (or corrupt leftover) — recover cleanly
                    try:
                        lock_path.unlink()
                    except FileNotFoundError:
                        pass
                    self._recovered_stale_lock = True
                    continue

                raise LauncherLockError(
                    f"Unable to acquire launcher lock {lock_path} after stale-lock recovery attempt"
                )

    def _release_lock(self) -> None:
        if not self._lock_acquired:
            return
        self._lock_acquired = False
        lock_path = self.config.lock_file_path
        try:
            if _is_reparse_or_symlink(lock_path) or not lock_path.exists():
                return
            raw = json.loads(lock_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("pid") == os.getpid():
                lock_path.unlink(missing_ok=True)
        except (OSError, ValueError, json.JSONDecodeError):
            pass

    def _build_child_env(self) -> dict[str, str]:
        env = dict(os.environ)
        # Strip proxy environment variables so Coordinator stays strictly offline/loopback
        for var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            env.pop(var, None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONNOUSERSITE"] = "1"
        existing_pp = env.get("PYTHONPATH", "")
        repo_str = str(_REPO_ROOT)
        env["PYTHONPATH"] = f"{repo_str}{os.pathsep}{existing_pp}" if existing_pp else repo_str
        return env

    def _wait_for_ready_file(self) -> dict[str, Any]:
        ready_path = self.config.ready_file_path
        deadline = time.monotonic() + self.config.ready_timeout_s
        while time.monotonic() < deadline:
            if self._proc is not None:
                rc = self._proc.poll()
                if rc is not None:
                    log_tail = self._read_log_tail()
                    raise LauncherStartupError(
                        f"Coordinator exited prematurely with code {rc} before writing ready_file.\n{log_tail}"
                    )
            if ready_path.is_file() and not _is_reparse_or_symlink(ready_path):
                try:
                    raw = ready_path.read_text(encoding="utf-8")
                    if raw.strip():
                        data = json.loads(raw)
                        if isinstance(data, dict):
                            return self._validate_ready_info(data)
                except (OSError, ValueError, json.JSONDecodeError):
                    pass
            time.sleep(0.05)

        log_tail = self._read_log_tail()
        raise LauncherStartupError(
            f"Timed out after {self.config.ready_timeout_s:.1f}s waiting for {ready_path}.\n{log_tail}"
        )

    def _validate_ready_info(self, data: dict[str, Any]) -> dict[str, Any]:
        token = data.get("token")
        if not isinstance(token, str) or not token.strip():
            raise LauncherStartupError("ready_file missing valid session token")
        if self.config.mode == "windows":
            base_url = validate_loopback_base_url(str(data.get("baseUrl") or ""))
            port = data.get("port")
            if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
                raise LauncherStartupError(f"ready_file invalid port: {port!r}")
            if base_url != f"http://127.0.0.1:{port}":
                raise LauncherStartupError(f"ready_file baseUrl {base_url!r} mismatches port {port}")
            launch_url = validate_loopback_launch_url(str(data.get("launchUrl") or ""), base_url)
            return {
                "baseUrl": base_url,
                "port": port,
                "token": token,
                "launchUrl": launch_url,
            }
        uds = data.get("uds")
        if not isinstance(uds, str) or uds != self.config.uds_path:
            raise LauncherStartupError(f"ready_file uds {uds!r} mismatches configured {self.config.uds_path!r}")
        return {
            "uds": uds,
            "token": token,
            "boot_token": str(data.get("boot_token") or ""),
        }

    def _read_log_tail(self, max_chars: int = 2000) -> str:
        log_path = self.config.log_file_path
        try:
            if log_path.is_file() and not _is_reparse_or_symlink(log_path):
                text = log_path.read_text(encoding="utf-8", errors="replace")
                return text[-max_chars:]
        except OSError:
            pass
        return ""

    def start(self) -> dict[str, Any]:
        """Acquire single-instance lock, spawn Coordinator, and wait for ready_file."""
        if self.is_running and self._ready_info is not None:
            return dict(self._ready_info)

        if self.config.mode == "debian13" and os.name != "posix":
            raise RuntimeError(
                "mode='debian13' live Unix-socket execution requires a POSIX host; "
                "use build_debian13_spec(), build_linux_desktop_entry(), or --dry-run on Windows."
            )

        self._acquire_lock()
        try:
            state_root = validate_confined_path(self.config.state_dir)
            coord_dir = validate_confined_path(self.config.coordinator_state_dir, base_root=state_root)
            coord_dir.mkdir(parents=True, exist_ok=True)
            ready_path = validate_confined_path(self.config.ready_file_path, base_root=state_root)
            if ready_path.exists():
                ready_path.unlink()

            cmd = self.build_coordinator_command()
            env = self._build_child_env()
            log_path = validate_confined_path(self.config.log_file_path, base_root=state_root)

            if os.name == "nt":
                self._job = _Win32JobObject()

            creationflags = (_CREATE_NEW_PROCESS_GROUP | _CREATE_NO_WINDOW) if os.name == "nt" else 0
            with open(log_path, "wb") as log_fh:
                self._proc = subprocess.Popen(
                    cmd,
                    cwd=str(_REPO_ROOT),
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=log_fh,
                    stderr=subprocess.STDOUT,
                    shell=False,
                    creationflags=creationflags,
                    start_new_session=(os.name != "nt"),
                )
            self._coordinator_pid = int(self._proc.pid)

            if self._job is not None and self._proc is not None:
                proc_handle = getattr(self._proc, "_handle", None)
                if proc_handle:
                    self._job_bound = self._job.assign_process(int(proc_handle))

            self._ready_info = self._wait_for_ready_file()

            # Verify on-disk HexGenieOS.html has 0 <meta name="hg-coordinator"> tags (never polluted)
            html_file = Path(self.config.html_path)
            if html_file.is_file():
                disk_text = html_file.read_text(encoding="utf-8")
                if _count_meta_coordinator_tags(disk_text) != 0:
                    raise LauncherStartupError(
                        f"On-disk HTML {html_file} contains forbidden <meta name='hg-coordinator'> tag"
                    )

            if self.config.open_browser and self.config.mode == "windows":
                browser = discover_local_browser(self.config.browser_executable)
                if browser is not None and self.launch_url and self.base_url:
                    b_cmd = build_browser_command(
                        self.launch_url,
                        self.base_url,
                        browser_executable=browser,
                        state_dir=state_root,
                    )
                    self._browser_proc = subprocess.Popen(
                        b_cmd,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        shell=False,
                        creationflags=creationflags,
                    )
                    if self._job is not None:
                        b_handle = getattr(self._browser_proc, "_handle", None)
                        if b_handle:
                            self._job.assign_process(int(b_handle))

            return dict(self._ready_info)
        except BaseException:
            self.stop()
            raise

    def stop(self) -> None:
        """Terminate Coordinator & browser cleanly, guarantee zero orphans, and release lock."""
        coord_pid = self._coordinator_pid
        timeout = self.config.shutdown_timeout_s

        # 1. Stop managed browser child if any
        if self._browser_proc is not None:
            bproc = self._browser_proc
            self._browser_proc = None
            try:
                if bproc.poll() is None:
                    bproc.terminate()
                    try:
                        bproc.wait(timeout=min(2.0, timeout))
                    except subprocess.TimeoutExpired:
                        bproc.kill()
                        bproc.wait(timeout=min(2.0, timeout))
            except OSError:
                pass

        # 2. Stop Coordinator child (graceful terminate -> wait -> job terminate + kill fallback)
        if self._proc is not None:
            proc = self._proc
            self._proc = None
            try:
                if proc.poll() is None:
                    if os.name != "nt":
                        try:
                            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                        except OSError:
                            proc.terminate()
                    else:
                        proc.terminate()
                    try:
                        proc.wait(timeout=min(3.0, timeout))
                    except subprocess.TimeoutExpired:
                        if self._job is not None:
                            self._job.terminate(1)
                        proc.kill()
                        try:
                            proc.wait(timeout=timeout)
                        except subprocess.TimeoutExpired:
                            pass
            except OSError:
                pass

        # 3. Close Win32 Job Object (KILL_ON_JOB_CLOSE guarantees zero orphan descendants)
        if self._job is not None:
            try:
                if coord_pid and is_pid_alive(coord_pid):
                    self._job.terminate(1)
            finally:
                self._job.close()
                self._job = None
                self._job_bound = False

        # 4. Bounded verification that Coordinator PID is dead
        if coord_pid is not None:
            wait_deadline = time.monotonic() + min(3.0, timeout)
            while time.monotonic() < wait_deadline and is_pid_alive(coord_pid):
                time.sleep(0.05)

        # 5. Clean up ephemeral ready_file (contains session token) and release instance lock
        try:
            rf = self.config.ready_file_path
            if rf.exists() and not _is_reparse_or_symlink(rf):
                rf.unlink(missing_ok=True)
        except OSError:
            pass
        self._ready_info = None
        self._release_lock()

    def __enter__(self) -> DesktopLauncher:
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()

    def request_raw(
        self,
        method: str,
        path: str,
        *,
        authenticated: bool = True,
        json_body: dict[str, Any] | None = None,
        accept: str | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        """Send an HTTP request to the managed Coordinator (loopback or POSIX UDS)."""
        if self._ready_info is None:
            raise RuntimeError("Launcher is not started")
        tok = self.token if authenticated else None
        if self.config.mode == "debian13":
            assert self.config.uds_path is not None
            return _http_request_uds(
                self.config.uds_path,
                method,
                path,
                token=tok,
                json_body=json_body,
                accept=accept,
                timeout_s=self.config.http_timeout_s,
            )
        assert self.base_url is not None
        return _http_request_loopback(
            self.base_url,
            method,
            path,
            token=tok,
            json_body=json_body,
            accept=accept,
            timeout_s=self.config.http_timeout_s,
        )

    def request_json(
        self,
        method: str,
        path: str,
        *,
        authenticated: bool = True,
        json_body: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        status, _hdrs, raw = self.request_raw(
            method,
            path,
            authenticated=authenticated,
            json_body=json_body,
            accept="application/json",
        )
        try:
            parsed = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, ValueError, json.JSONDecodeError):
            parsed = {"raw": raw.decode("utf-8", errors="replace")}
        return status, parsed if isinstance(parsed, dict) else {"data": parsed}

    def trigger_hardware_stop(self, *, reason: str = "hardware_stop") -> HardwareStopResult:
        """Execute Debian 13 Sway Mod4+Escape / XF86Stop hardware Stop parity contract.

        1. Atomically writes `<state_dir>/STOP`.
        2. Sends Bearer-authenticated `POST /api/stop` (falling back to
           `/api/harmonia/stop` if 404) over loopback / UDS with no redirects and
           proxies ignored.
        """
        state_root = validate_confined_path(self.config.state_dir)
        state_root.mkdir(parents=True, exist_ok=True)
        stop_path = validate_confined_path(self.config.stop_file_path, base_root=state_root)

        stop_payload = json.dumps(
            {
                "stopped": True,
                "reason": str(reason),
                "ts": _utc_now_iso(),
                "pid": os.getpid(),
                "mode": self.config.mode,
            },
            separators=(",", ":"),
        )
        _atomic_write_text(stop_path, stop_payload + "\n", confined_root=state_root)
        stop_file_written = stop_path.is_file()

        if self._ready_info is None:
            return HardwareStopResult(
                stop_file_written=stop_file_written,
                coordinator_stopped=False,
                paused_tasks=[],
                status_code=0,
                stop_file_path=str(stop_path),
                endpoint_used="",
                detail="Coordinator not running in this launcher; STOP sentinel written.",
            )

        endpoint = "/api/stop"
        status, body = self.request_json("POST", endpoint, authenticated=True)
        if status == 404:
            endpoint = "/api/harmonia/stop"
            status, body = self.request_json("POST", endpoint, authenticated=True)

        paused = body.get("paused_tasks")
        paused_list = [str(x) for x in paused] if isinstance(paused, list) else []
        stopped_ok = status == 200 and bool(body.get("ok", True))
        return HardwareStopResult(
            stop_file_written=stop_file_written,
            coordinator_stopped=stopped_ok,
            paused_tasks=paused_list,
            status_code=status,
            stop_file_path=str(stop_path),
            endpoint_used=endpoint,
            detail=str(body.get("detail") or body.get("override") or ""),
        )

    def clear_stop(self) -> dict[str, Any]:
        """Clear Harmonia stop latch via `POST /api/system/clear-stop` and remove `<state_dir>/STOP`."""
        status = 0
        body: dict[str, Any] = {}
        if self._ready_info is not None:
            status, body = self.request_json("POST", "/api/system/clear-stop", authenticated=True)

        stop_removed = False
        state_root = validate_confined_path(self.config.state_dir)
        stop_path = validate_confined_path(self.config.stop_file_path, base_root=state_root)
        if stop_path.exists() and not _is_reparse_or_symlink(stop_path):
            stop_path.unlink(missing_ok=True)
            stop_removed = not stop_path.exists()
        else:
            stop_removed = not stop_path.exists()

        stop_latched = bool(body.get("stop_latched", False)) if body else False
        return {
            "ok": (status == 200 and not stop_latched and stop_removed) if self._ready_info is not None else stop_removed,
            "status_code": status,
            "stop_latched": stop_latched,
            "stop_file_removed": stop_removed,
            "control_state": body.get("control_state"),
        }

    def run_parity_check(self) -> CrossOSParityReport:
        """Run Focus 1-5 Cross-OS parity verification against this live launcher."""
        return run_parity_check(self)


def trigger_hardware_stop_for_state_dir(
    state_dir: Path | str,
    *,
    reason: str = "cli_hardware_stop",
    timeout_s: float = 10.0,
) -> HardwareStopResult:
    """Trigger hardware Stop parity from an out-of-band CLI call against `<state_dir>`."""
    state_root = validate_confined_path(state_dir)
    state_root.mkdir(parents=True, exist_ok=True)
    stop_path = validate_confined_path(state_root / "STOP", base_root=state_root)
    stop_payload = json.dumps(
        {"stopped": True, "reason": reason, "ts": _utc_now_iso(), "pid": os.getpid()},
        separators=(",", ":"),
    )
    _atomic_write_text(stop_path, stop_payload + "\n", confined_root=state_root)
    stop_file_written = stop_path.is_file()

    ready_path = validate_confined_path(state_root / "coordinator.ready.json", base_root=state_root)
    if not ready_path.is_file() or _is_reparse_or_symlink(ready_path):
        return HardwareStopResult(
            stop_file_written=stop_file_written,
            coordinator_stopped=False,
            paused_tasks=[],
            status_code=0,
            stop_file_path=str(stop_path),
            endpoint_used="",
            detail="No ready_file found; STOP sentinel written.",
        )

    info = json.loads(ready_path.read_text(encoding="utf-8"))
    token = str(info.get("token") or "")
    endpoint = "/api/stop"
    if "uds" in info and os.name == "posix":
        uds = validate_posix_confined_path(str(info["uds"]))
        status, _hdrs, raw = _http_request_uds(uds, "POST", endpoint, token=token, timeout_s=timeout_s)
        if status == 404:
            endpoint = "/api/harmonia/stop"
            status, _hdrs, raw = _http_request_uds(uds, "POST", endpoint, token=token, timeout_s=timeout_s)
    else:
        base_url = validate_loopback_base_url(str(info.get("baseUrl") or ""))
        status, _hdrs, raw = _http_request_loopback(base_url, "POST", endpoint, token=token, timeout_s=timeout_s)
        if status == 404:
            endpoint = "/api/harmonia/stop"
            status, _hdrs, raw = _http_request_loopback(base_url, "POST", endpoint, token=token, timeout_s=timeout_s)

    try:
        body = json.loads(raw.decode("utf-8")) if raw else {}
    except (UnicodeDecodeError, ValueError, json.JSONDecodeError):
        body = {}
    paused = body.get("paused_tasks") if isinstance(body, dict) else []
    paused_list = [str(x) for x in paused] if isinstance(paused, list) else []
    return HardwareStopResult(
        stop_file_written=stop_file_written,
        coordinator_stopped=(status == 200 and bool(body.get("ok", True))),
        paused_tasks=paused_list,
        status_code=status,
        stop_file_path=str(stop_path),
        endpoint_used=endpoint,
        detail=str(body.get("detail") or body.get("override") or ""),
    )


# ---- Cross-OS Parity Check ------------------------------------------------------------------------
def run_parity_check(
    target: DesktopLauncher | str,
    *,
    token: str | None = None,
    html_path: str | Path | None = None,
    mode: str | None = None,
    timeout_s: float = 10.0,
) -> CrossOSParityReport:
    """Verify Focus 1-5 live Coordinator parity, HTML SHA-256, Harmonia state, and zero AGPL hits."""
    errors: list[str] = []
    if isinstance(target, DesktopLauncher):
        if target.ready_info is None:
            raise RuntimeError("DesktopLauncher must be started before run_parity_check()")
        eff_mode = mode or target.config.mode
        eff_base_url = target.base_url or f"unix://{target.config.uds_path}"
        eff_token = target.token or ""
        eff_html = Path(html_path) if html_path is not None else Path(target.config.html_path)
        req_fn = target.request_raw
    else:
        eff_mode = mode or ("windows" if os.name == "nt" else "debian13")
        eff_base_url = validate_loopback_base_url(target)
        if not token:
            raise ValueError("token is required when passing a base_url string to run_parity_check()")
        eff_token = token
        eff_html = validate_confined_path(html_path or DEFAULT_HTML)

        def req_fn(
            method: str,
            path: str,
            *,
            authenticated: bool = True,
            json_body: dict[str, Any] | None = None,
            accept: str | None = None,
        ) -> tuple[int, dict[str, str], bytes]:
            return _http_request_loopback(
                eff_base_url,
                method,
                path,
                token=(eff_token if authenticated else None),
                json_body=json_body,
                accept=accept,
                timeout_s=timeout_s,
            )

    collected_texts: list[str] = []

    # 1. /api/health
    health_status, _hh, health_raw = req_fn("GET", "/api/health", authenticated=True, accept="application/json")
    health_text = health_raw.decode("utf-8", errors="replace")
    collected_texts.append(health_text)
    try:
        health_payload = json.loads(health_text) if health_text else {}
    except ValueError:
        health_payload = {}
    health_ok = health_status == 200 and bool(health_payload.get("ok") is True)
    if not health_ok:
        errors.append(f"/api/health failed: status={health_status}")

    # 2. On-disk HexGenieOS.html SHA-256 & 0 <meta name="hg-coordinator"> tags
    if not eff_html.is_file():
        errors.append(f"HTML file missing: {eff_html}")
        disk_bytes = b""
        disk_text = ""
    else:
        disk_bytes = eff_html.read_bytes()
        disk_text = disk_bytes.decode("utf-8", errors="replace")
    collected_texts.append(disk_text)
    html_disk_sha256 = hashlib.sha256(disk_bytes).hexdigest()
    disk_meta_count = _count_meta_coordinator_tags(disk_text)
    if disk_meta_count != 0:
        errors.append(f"On-disk HexGenieOS.html has {disk_meta_count} <meta name='hg-coordinator'> tags (expected 0)")

    # 3. Unauthenticated GET / must refuse (401) with 0 <meta name="hg-coordinator"> tags and zero token leak
    unauth_status, _uh, unauth_raw = req_fn("GET", "/", authenticated=False, accept="text/html")
    unauth_text = unauth_raw.decode("utf-8", errors="replace")
    collected_texts.append(unauth_text)
    unauth_meta_count = _count_meta_coordinator_tags(unauth_text)
    if unauth_status != 401 or unauth_meta_count != 0 or (eff_token and eff_token in unauth_text):
        errors.append(
            f"Unauthenticated GET / violation: status={unauth_status}, meta_count={unauth_meta_count}"
        )

    # 4. Authenticated GET / serving HexGenieOS.html with canonical SHA-256 parity
    root_status, root_hdrs, root_raw = req_fn("GET", "/", authenticated=True, accept="text/html")
    root_text = root_raw.decode("utf-8", errors="replace")
    collected_texts.append(root_text)
    served_runtime_meta_count = _count_meta_coordinator_tags(root_text)
    canonical_served = _canonicalize_served_html(root_text)
    canonical_meta_count = _count_meta_coordinator_tags(canonical_served)
    html_served_canonical_sha256 = hashlib.sha256(canonical_served.encode("utf-8")).hexdigest()
    html_sha256_match = (
        root_status == 200
        and canonical_meta_count == 0
        and html_served_canonical_sha256 == html_disk_sha256
    )
    html_no_store = "no-store" in root_hdrs.get("cache-control", "").lower()
    if not html_sha256_match:
        errors.append(
            f"Served HTML canonical SHA-256 mismatch (root_status={root_status}, canonical_meta={canonical_meta_count})"
        )
    if not html_no_store:
        errors.append("Served HTML missing Cache-Control: no-store header")

    # Re-verify on-disk HTML was never mutated after GET /
    if eff_html.is_file():
        post_disk_meta = _count_meta_coordinator_tags(eff_html.read_text(encoding="utf-8", errors="replace"))
        if post_disk_meta != 0:
            disk_meta_count = post_disk_meta
            errors.append(f"On-disk HTML mutated after serving: meta_count={post_disk_meta}")

    # 5. Harmonia state (/api/harmonia/state, /api/harmonia/rotation, /api/snapshot)
    hstate_status, _hsh, hstate_raw = req_fn(
        "POST", "/api/harmonia/state", authenticated=True, json_body={}, accept="application/json"
    )
    hstate_text = hstate_raw.decode("utf-8", errors="replace")
    collected_texts.append(hstate_text)
    try:
        hstate_json = json.loads(hstate_text) if hstate_text else {}
    except ValueError:
        hstate_json = {}
    harmonia_state_ok = hstate_status == 200 and isinstance(hstate_json.get("biological_state"), dict)
    if not harmonia_state_ok:
        errors.append(f"POST /api/harmonia/state failed: status={hstate_status}")

    hrot_status, _hrh, hrot_raw = req_fn("GET", "/api/harmonia/rotation", authenticated=True, accept="application/json")
    hrot_text = hrot_raw.decode("utf-8", errors="replace")
    collected_texts.append(hrot_text)
    try:
        hrot_json = json.loads(hrot_text) if hrot_text else {}
    except ValueError:
        hrot_json = {}
    harmonia_rotation_ok = hrot_status == 200 and bool(hrot_json.get("ok") is True)
    if not harmonia_rotation_ok:
        errors.append(f"GET /api/harmonia/rotation failed: status={hrot_status}")

    # 6. Focus 2/3/4/5 route presence checks
    route_probes = [
        ("GET", "/api/snapshot"),
        ("GET", "/api/voice/status"),
        ("GET", "/api/story/timeline"),
        ("GET", "/api/skills/list"),
        ("GET", "/api/factory/catalog"),
    ]
    routes_result: dict[str, dict[str, Any]] = {}
    for method, rpath in route_probes:
        r_status, _rh, r_raw = req_fn(method, rpath, authenticated=True, accept="application/json")
        r_text = r_raw.decode("utf-8", errors="replace")
        collected_texts.append(r_text)
        try:
            r_json = json.loads(r_text) if r_text else {}
        except ValueError:
            r_json = {}
        r_ok = r_status == 200 and bool(r_json.get("ok", True))
        routes_result[rpath] = {"status": r_status, "ok": r_ok}
        if not r_ok:
            errors.append(f"Route {method} {rpath} failed: status={r_status}")

    # 7. Debian 13 spec parity check (ensures cross-OS spec builds cleanly & has zero AGPL strings)
    debian13_spec_valid = False
    try:
        d13 = build_debian13_spec()
        unit_txt = str(d13["systemd_unit"])
        sway_txt = str(d13["sway_kiosk_config"])
        collected_texts.extend([unit_txt, sway_txt])
        debian13_spec_valid = (
            "RestrictAddressFamilies=AF_UNIX" in unit_txt
            and "PrivateNetwork=true" in unit_txt
            and f"User={DEFAULT_DEBIAN13_USER}" in unit_txt
            and "Mod4+Escape" in sway_txt
            and "XF86Stop" in sway_txt
        )
    except Exception as exc:
        errors.append(f"Debian 13 spec validation failed: {exc}")

    # 8. Zero AGPL forbidden strings across all HTML, JSON, and Debian 13 parity outputs
    agpl_hits = sum(len(_FORBIDDEN_AGPL_RE.findall(chunk)) for chunk in collected_texts)
    if agpl_hits != 0:
        errors.append(f"Detected {agpl_hits} forbidden AGPL string reference(s)")

    checks = {
        "health_ok": health_ok,
        "html_sha256_match": html_sha256_match,
        "disk_meta_zero": disk_meta_count == 0,
        "unauth_root_401_meta_zero": unauth_status == 401 and unauth_meta_count == 0,
        "html_no_store": html_no_store,
        "harmonia_state_ok": harmonia_state_ok,
        "harmonia_rotation_ok": harmonia_rotation_ok,
        "focus_routes_ok": all(v["ok"] for v in routes_result.values()),
        "agpl_zero_hits": agpl_hits == 0,
        "debian13_spec_valid": debian13_spec_valid,
    }
    overall_ok = all(checks.values()) and not errors

    return CrossOSParityReport(
        ok=overall_ok,
        mode=eff_mode,
        base_url=eff_base_url,
        health_ok=health_ok,
        health_status=health_status,
        health_payload=health_payload if isinstance(health_payload, dict) else {},
        root_status=root_status,
        unauth_root_status=unauth_status,
        html_disk_sha256=html_disk_sha256,
        html_served_canonical_sha256=html_served_canonical_sha256,
        html_sha256_match=html_sha256_match,
        disk_meta_coordinator_count=disk_meta_count,
        unauth_meta_coordinator_count=unauth_meta_count,
        served_runtime_meta_count=served_runtime_meta_count,
        html_no_store=html_no_store,
        harmonia_state_ok=harmonia_state_ok,
        harmonia_state_status=hstate_status,
        harmonia_rotation_ok=harmonia_rotation_ok,
        routes=routes_result,
        agpl_forbidden_hits=agpl_hits,
        debian13_spec_valid=debian13_spec_valid,
        checks=checks,
        errors=errors,
        checked_at=_utc_now_iso(),
    )


# ---- Deterministic Confined Shortcut Generators ---------------------------------------------------
def _validate_shortcut_filename(filename: str, expected_ext: str) -> str:
    if not isinstance(filename, str) or not _SAFE_FILENAME_RE.fullmatch(filename):
        raise UnsafeLauncherPathError(f"Unsafe shortcut filename: {filename!r}")
    if ".." in filename or "/" in filename or "\\" in filename or ":" in filename:
        raise UnsafeLauncherPathError(f"Traversal/separator refused in filename: {filename!r}")
    if not filename.lower().endswith(expected_ext.lower()):
        raise UnsafeLauncherPathError(f"Shortcut filename {filename!r} must end with {expected_ext!r}")
    return filename


def _validate_cmd_safe_path(raw: str | Path) -> str:
    p = validate_confined_path(raw)
    s = str(p)
    if _SHELL_META_RE.search(s):
        raise UnsafeLauncherPathError(f"Shell metacharacter refused in Windows shortcut path: {s!r}")
    return s


def build_windows_shortcut(
    target_dir: Path | str,
    *,
    state_dir: Path | str | None = None,
    python_executable: Path | str | None = None,
    repo_root: Path | str | None = None,
    html_path: Path | str | None = None,
    no_dbos: bool = False,
    no_browser: bool = False,
    filename: str = "HexGenieOS.cmd",
) -> Path:
    """Write a deterministic, shell-safe `HexGenieOS.cmd` strictly inside `target_dir`.

    Never touches Windows Registry, Start Menu, host Desktop, or C: caches.
    """
    confined_dir = validate_confined_path(target_dir)
    confined_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _validate_shortcut_filename(filename, ".cmd")
    out_path = validate_confined_path(confined_dir / safe_name, base_root=confined_dir)

    py_str = _validate_cmd_safe_path(python_executable or sys.executable)
    repo_str = _validate_cmd_safe_path(repo_root or _REPO_ROOT)
    html_str = _validate_cmd_safe_path(html_path or DEFAULT_HTML)
    state_str = _validate_cmd_safe_path(state_dir or (confined_dir / "state"))

    extra_flags: list[str] = []
    if no_dbos:
        extra_flags.append("--no-dbos")
    if no_browser:
        extra_flags.append("--no-browser")
    else:
        extra_flags.append("--open-browser")
    flags_part = (" " + " ".join(extra_flags)) if extra_flags else ""

    lines = [
        "@echo off",
        "setlocal",
        f'cd /d "{repo_str}"',
        (
            f'"{py_str}" -B -m scaffold.launcher.desktop_launcher '
            f'--mode windows --host 127.0.0.1 --port 0 '
            f'--state-dir "{state_str}" --html "{html_str}"{flags_part}'
        ),
        "if errorlevel 1 exit /b %errorlevel%",
        "",
    ]
    content = "\r\n".join(lines)
    # Atomic confined write
    tmp_name = f".{safe_name}.{os.getpid()}.{secrets.token_hex(4)}.tmp"
    tmp_path = validate_confined_path(confined_dir / tmp_name, base_root=confined_dir)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(str(tmp_path), flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(content.encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(str(tmp_path), str(out_path))
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return out_path


def build_linux_desktop_entry(
    target_dir: Path | str,
    *,
    state_dir: str = "/var/lib/hexgenie/launcher",
    uds_path: str = DEFAULT_DEBIAN13_UDS,
    confined_runtime_dir: str | None = None,
    html_path: str = "/usr/lib/hexgenie/scaffold/interface/genesis/HexGenieOS.html",
    python_executable: str = "/usr/bin/python3",
    no_dbos: bool = False,
    filename: str = "hexgenie-genesis.desktop",
) -> Path:
    """Write a deterministic Debian 13 `hexgenie-genesis.desktop` strictly inside `target_dir`."""
    confined_dir = validate_confined_path(target_dir)
    confined_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _validate_shortcut_filename(filename, ".desktop")
    out_path = validate_confined_path(confined_dir / safe_name, base_root=confined_dir)

    allowed_prefixes = [DEFAULT_DEBIAN13_RUNTIME_DIR]
    if confined_runtime_dir is not None:
        allowed_prefixes.append(validate_posix_confined_path(confined_runtime_dir))
    clean_uds = validate_posix_confined_path(uds_path, allowed_prefixes=tuple(allowed_prefixes))
    clean_state = validate_posix_confined_path(state_dir)
    clean_html = validate_posix_confined_path(html_path)
    clean_py = validate_posix_confined_path(python_executable)

    exec_parts = [
        clean_py,
        "-B",
        "-m",
        "scaffold.launcher.desktop_launcher",
        "--mode",
        "debian13",
        "--state-dir",
        clean_state,
        "--uds",
        clean_uds,
        "--html",
        clean_html,
    ]
    if no_dbos:
        exec_parts.append("--no-dbos")

    content = "\n".join(
        [
            "[Desktop Entry]",
            "Type=Application",
            "Version=1.0",
            "Name=HexGenieOS Genesis",
            "GenericName=Pantheon Genesis Desktop",
            "Comment=Local offline HexGenieOS Genesis and Pantheon converged desktop",
            "Path=/usr/lib/hexgenie",
            f"Exec={' '.join(exec_parts)}",
            "Icon=hexgenie-genesis",
            "Terminal=false",
            "Categories=Utility;Office;",
            "StartupNotify=false",
            "X-HexGenie-Stop-Keys=Mod4+Escape;XF86Stop",
            "",
        ]
    )
    _atomic_write_text(out_path, content, confined_root=confined_dir)
    return out_path


# ---- CLI ------------------------------------------------------------------------------------------
def _build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="python -m scaffold.launcher.desktop_launcher",
        description="Focus 6 Unified Cross-OS Desktop Launcher (Pantheon/Genesis converged).",
    )
    ap.add_argument("--state-dir", default=None, help="Confined launcher state directory")
    ap.add_argument("--mode", choices=sorted(VALID_MODES), default="windows" if os.name == "nt" else "debian13")
    ap.add_argument("--host", default="127.0.0.1", help="Loopback bind host (must be 127.0.0.1 in windows mode)")
    ap.add_argument("--port", type=int, default=0, help="TCP port (default 0 for ephemeral)")
    ap.add_argument("--uds", default=None, help="Confined POSIX Unix socket path (debian13 mode)")
    ap.add_argument("--confined-runtime-dir", default=None, help="Optional caller-confined POSIX runtime dir")
    ap.add_argument("--html", default=str(DEFAULT_HTML), help="Path to HexGenieOS.html")
    ap.add_argument("--no-dbos", action="store_true", help="Disable DBOS runtime in Coordinator")
    ap.add_argument("--no-browser", action="store_true", help="Run headless without opening a local browser")
    ap.add_argument("--open-browser", action="store_true", help="Open local Edge/Chrome --app=<launchUrl>")
    ap.add_argument("--parity-check", action="store_true", help="Boot live Coordinator, run Focus 1-5 parity check, and exit")
    ap.add_argument("--dry-run", action="store_true", help="Validate config and print launch spec without spawning")
    ap.add_argument("--stop", action="store_true", help="Trigger hardware Stop parity (<state_dir>/STOP + Coordinator stop)")
    ap.add_argument("--clear-stop", action="store_true", help="Clear stop latch and remove <state_dir>/STOP")
    ap.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    return ap


def _emit_output(payload: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        for k, v in payload.items():
            print(f"{k}: {v}")


def main(argv: list[str] | None = None) -> int:
    ap = _build_arg_parser()
    args = ap.parse_args(argv)

    default_state = (
        str(_REPO_ROOT / "runtime" / "launcher_state")
        if args.mode == "windows"
        else "/var/lib/hexgenie/launcher"
    )
    state_dir = args.state_dir or default_state

    if args.stop:
        res = trigger_hardware_stop_for_state_dir(state_dir)
        _emit_output(res.to_dict(), as_json=args.as_json)
        return 0 if res.stop_file_written else 1

    if args.clear_stop:
        state_root = validate_confined_path(state_dir)
        stop_path = validate_confined_path(state_root / "STOP", base_root=state_root)
        status = 0
        body: dict[str, Any] = {}
        ready_path = validate_confined_path(state_root / "coordinator.ready.json", base_root=state_root)
        if ready_path.is_file() and not _is_reparse_or_symlink(ready_path):
            info = json.loads(ready_path.read_text(encoding="utf-8"))
            tok = str(info.get("token") or "")
            if "baseUrl" in info:
                status, _h, raw = _http_request_loopback(
                    str(info["baseUrl"]), "POST", "/api/system/clear-stop", token=tok
                )
                body = json.loads(raw.decode("utf-8")) if raw else {}
        if stop_path.exists() and not _is_reparse_or_symlink(stop_path):
            stop_path.unlink(missing_ok=True)
        payload = {"ok": not stop_path.exists(), "status_code": status, "control_state": body.get("control_state")}
        _emit_output(payload, as_json=args.as_json)
        return 0 if payload["ok"] else 1

    open_browser = bool(args.open_browser and not args.no_browser)
    cfg = LauncherConfig(
        state_dir=state_dir,
        mode=args.mode,
        host=args.host,
        port=args.port,
        uds_path=args.uds,
        confined_runtime_dir=args.confined_runtime_dir,
        html_path=args.html,
        no_dbos=bool(args.no_dbos),
        open_browser=open_browser,
    )
    launcher = DesktopLauncher(cfg)

    if args.dry_run:
        html_p = Path(str(cfg.html_path)) if not isinstance(cfg.html_path, PurePosixPath) else Path(cfg.html_path.as_posix())
        disk_sha = hashlib.sha256(html_p.read_bytes()).hexdigest() if html_p.is_file() else ""
        disk_meta = _count_meta_coordinator_tags(html_p.read_text(encoding="utf-8")) if html_p.is_file() else -1
        plan: dict[str, Any] = {
            "ok": True,
            "dry_run": True,
            "mode": cfg.mode,
            "state_dir": str(cfg.state_dir),
            "coordinator_argv": launcher.build_coordinator_command(),
            "html_path": str(cfg.html_path),
            "html_disk_sha256": disk_sha,
            "disk_meta_coordinator_count": disk_meta,
            "open_browser": cfg.open_browser,
            "debian13_spec": launcher.build_debian13_spec(),
        }
        _emit_output(plan, as_json=args.as_json)
        return 0

    if args.parity_check:
        with launcher:
            report = launcher.run_parity_check()
        _emit_output(report.to_dict(), as_json=args.as_json)
        return 0 if report.ok else 1

    # Managed run until KeyboardInterrupt / SIGTERM
    with launcher:
        info = launcher.ready_info or {}
        redacted = {
            "ok": True,
            "mode": cfg.mode,
            "baseUrl": info.get("baseUrl"),
            "port": info.get("port"),
            "uds": info.get("uds"),
            "coordinator_pid": launcher.coordinator_pid,
            "job_bound": launcher.job_bound,
        }
        _emit_output(redacted, as_json=args.as_json)
        try:
            while launcher.is_running:
                time.sleep(0.25)
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Safe Windows Desktop Window Lister & Opt-In Focus Switcher.

Charter invariants:
- `list_windows()` is strictly read-only (`EnumWindows` / `GetWindowTextW` /
  `GetWindowThreadProcessId` / `IsIconic`). Zero screen capture, zero input
  injection, and window titles are never written to logs or disk (P0).
- `focus_window()` NEVER clicks or injects keystrokes; it only restores a
  minimized window (`SW_RESTORE`) and brings it to the foreground
  (`SetForegroundWindow`).
- `focus_window()` is opt-in gated: requires `actor="user"`, `stopped=False`,
  and an explicit window-control grant (`TROLL_OS_ALLOW_WINDOW_CONTROL=1` or
  `<state_dir>/window_control.grant.json` containing `{"allow_focus": true}`).
  Without the grant, it fails closed with `BLOCKED: needs grant (window_control)`.
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

GRANT_ENV_VAR = "TROLL_OS_ALLOW_WINDOW_CONTROL"
GRANT_FILENAME = "window_control.grant.json"


def is_window_control_granted(state_dir: str | Path | None = None) -> bool:
    """Return True only when the owner explicitly opted into window focus switching."""
    env_val = str(os.environ.get(GRANT_ENV_VAR, "")).strip().lower()
    if env_val in ("1", "true", "yes", "on"):
        return True
    candidates: list[Path] = []
    if state_dir:
        candidates.append(Path(state_dir) / GRANT_FILENAME)
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "HexGenieOS" / GRANT_FILENAME)
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("allow_focus") is True:
            return True
    return False


def set_window_control_grant(state_dir: str | Path, allow_focus: bool) -> Path:
    """Explicitly persist or revoke the user's opt-in window focus grant."""
    target = Path(state_dir) / GRANT_FILENAME
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps({"allow_focus": bool(allow_focus)}, indent=2) + "\n",
        encoding="utf-8",
    )
    return target


def _win32_process_name(pid: int) -> str:
    if sys.platform != "win32" or pid <= 0:
        return ""
    kernel32 = ctypes.windll.kernel32
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = ctypes.c_uint32(512)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return Path(buf.value).name
        return ""
    finally:
        kernel32.CloseHandle(handle)


def _win32_list_windows(limit: int = 40) -> list[dict[str, Any]]:
    if sys.platform != "win32":
        return []
    user32 = ctypes.windll.user32
    GWL_EXSTYLE = -20
    WS_EX_TOOLWINDOW = 0x00000080

    results: list[dict[str, Any]] = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _callback(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if ex_style & WS_EX_TOOLWINDOW:
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title:
            return True
        pid = ctypes.c_uint32(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        results.append({
            "hwnd": int(hwnd),
            "title": title,
            "pid": int(pid.value),
            "process": _win32_process_name(int(pid.value)),
            "minimized": bool(user32.IsIconic(hwnd)),
        })
        return len(results) < limit

    user32.EnumWindows(EnumWindowsProc(_callback), 0)
    return results


def _win32_focus_hwnd(hwnd: int) -> bool:
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    SW_RESTORE = 9
    if not user32.IsWindow(hwnd):
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    return bool(user32.SetForegroundWindow(hwnd))


def list_windows(
    *,
    limit: int = 40,
    lister: Callable[[int], list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """List visible top-level desktop windows (read-only metadata)."""
    fn = lister or _win32_list_windows
    return list(fn(max(1, min(100, int(limit)))))


def focus_window(
    target: int | str,
    *,
    actor: str = "user",
    dry_run: bool = True,
    stopped: bool = False,
    grant_enabled: bool | None = None,
    state_dir: str | Path | None = None,
    lister: Callable[[int], list[dict[str, Any]]] | None = None,
    focuser: Callable[[int], bool] | None = None,
) -> dict[str, Any]:
    """Focus an existing desktop window by HWND or case-insensitive title/process match."""
    if actor != "user":
        raise PermissionError(f"M3: only actor='user' may focus a window, got {actor!r}")
    if stopped:
        return {"ok": False, "status": "blocked_stop", "error": "STOP is latched"}
    if not isinstance(dry_run, bool):
        raise ValueError("dry_run must be a boolean")

    windows = list_windows(limit=60, lister=lister)
    matched: dict[str, Any] | None = None
    if isinstance(target, int) or (isinstance(target, str) and target.strip().isdigit()):
        want_hwnd = int(target)
        for win in windows:
            if int(win.get("hwnd", -1)) == want_hwnd:
                matched = win
                break
    else:
        needle = str(target or "").strip().lower()
        if not needle:
            raise ValueError("target must be a non-empty HWND or window title substring")
        for win in windows:
            if needle in str(win.get("title", "")).lower() or needle in str(win.get("process", "")).lower():
                matched = win
                break

    if matched is None:
        return {"ok": False, "status": "not_found", "error": f"No visible window matching {target!r}"}

    allowed = is_window_control_granted(state_dir) if grant_enabled is None else bool(grant_enabled)
    if dry_run:
        return {
            "ok": True,
            "status": "dry_run",
            "focused": False,
            "grant_enabled": allowed,
            "window": matched,
        }
    if not allowed:
        return {
            "ok": False,
            "status": "BLOCKED: needs grant (window_control)",
            "focused": False,
            "grant_enabled": False,
            "window": matched,
            "hint": f"Set {GRANT_ENV_VAR}=1 or create {GRANT_FILENAME} with {{\"allow_focus\": true}} to opt in.",
        }

    fn = focuser or _win32_focus_hwnd
    ok = bool(fn(int(matched["hwnd"])))
    return {
        "ok": ok,
        "status": "focused" if ok else "focus_refused_by_os",
        "focused": ok,
        "grant_enabled": True,
        "window": matched,
    }

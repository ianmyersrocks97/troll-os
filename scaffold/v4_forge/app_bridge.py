"""Declarative Capability Bridge for real installed open-source desktop apps (COMP-06 / A10 / D13).

Charter §12 invariants:
- HANDSFREE_LEVEL = "H1", DATA_CLASS_MAX = "P1".
- Fixed argument lists ONLY (shell=False strictly enforced). No UIA / AT-SPI2 / synthetic input (A10).
- Zero installs, zero downloads. Missing apps report installed=False, status="not installed".
- Files with embedded_script_risk require non-empty disable_scripts_args (otherwise refused).
- M3: "Open in <App>" is a visible user action (actor="user") on a confined workspace file.
- Zero AGPL entries in app_bridge.yaml (D13).
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any, Callable

import yaml

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P1"

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "app_bridge.yaml"
_PROTECTED_MARKERS = ("mom-postiz", "apps/alarm")
_SCRIPT_RISK_EXTS = frozenset({
    ".blend", ".godot", ".tscn", ".tres", ".docm", ".xlsm", ".pptm",
    ".ods", ".odt", ".docx", ".xlsx", ".html", ".htm", ".svg",
})
REVIEWED_DISABLE_SCRIPTS_ARGS: dict[str, tuple[str, ...]] = {
    "blender": ("--factory-startup", "--disable-autoexec", "--offline-mode"),
    "libreoffice": ("--norestore", "--safe-mode"),
    "vscodium": ("--disable-extensions",),
    "vscode": ("--disable-extensions",),
}
_FORBIDDEN_EXECUTABLE_EXTS = frozenset({".cmd", ".bat", ".vbs", ".js", ".jse", ".wsf", ".ps1", ".com"})
_FORBIDDEN_FLAGS = frozenset({"--disable-workspace-trust"})


def load_bridge_config(path: Path = DEFAULT_CONFIG_PATH) -> dict[str, dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("apps"), dict):
        raise ValueError("invalid app_bridge.yaml schema")
    apps: dict[str, dict[str, Any]] = {}
    for app_id, spec in data["apps"].items():
        spdx = str(spec.get("spdx", "")).upper()
        # D13 forbidden licence guard (never bundled).
        if "AGPL" in spdx:
            raise ValueError(f"D13: AGPL app refused in app_bridge.yaml: {app_id}")
        args = [str(a) for a in spec.get("disable_scripts_args", ())]
        if any(a.lower() in _FORBIDDEN_FLAGS for a in args):
            raise ValueError(f"forbidden unsafe flag in app_bridge.yaml for {app_id}")
        for exe in spec.get("executables", ()):
            if Path(str(exe)).suffix.lower() in _FORBIDDEN_EXECUTABLE_EXTS:
                raise ValueError(f"forbidden batch/script executable in app_bridge.yaml for {app_id}: {exe}")
        apps[str(app_id)] = dict(spec)
    return apps


def _is_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & reparse_flag)


def _locate(
    executables: list[str],
    which_fn: Callable[[str], str | None],
    known_windows_paths: list[str] | tuple[str, ...] = (),
) -> str | None:
    forbidden_fallback: str | None = None
    for cand in executables:
        found = which_fn(cand)
        if not found:
            continue
        if Path(found).suffix.lower() in _FORBIDDEN_EXECUTABLE_EXTS:
            if forbidden_fallback is None:
                forbidden_fallback = found
            continue
        return found
    if which_fn is shutil.which and os.name == "nt":
        for raw in known_windows_paths:
            expanded = os.path.expandvars(str(raw).replace("${LOCALAPPDATA}", "%LOCALAPPDATA%"))
            cand_path = Path(expanded)
            if cand_path.suffix.lower() in _FORBIDDEN_EXECUTABLE_EXTS:
                continue
            if cand_path.is_file() and not _is_link(cand_path):
                return str(cand_path)
    return forbidden_fallback


def detect_apps(
    *,
    config_path: Path = DEFAULT_CONFIG_PATH,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> dict[str, dict[str, Any]]:
    """Detect installed desktop apps only; never installs or downloads."""
    apps = load_bridge_config(config_path)
    out: dict[str, dict[str, Any]] = {}
    for app_id, spec in sorted(apps.items()):
        exe = _locate(
            list(spec.get("executables", ())),
            which_fn,
            list(spec.get("known_windows_paths", ())),
        )
        out[app_id] = {
            "app_id": app_id,
            "label": spec.get("label", app_id),
            "spdx": spec.get("spdx"),
            "installed": exe is not None,
            "status": "installed" if exe is not None else "not installed",
            "executable": exe,
            "allowed_extensions": list(spec.get("allowed_extensions", ())),
            "embedded_script_risk": bool(spec.get("embedded_script_risk", False)),
            "has_disable_scripts_args": bool(spec.get("disable_scripts_args")),
            "supports_direct_open": bool(spec.get("supports_direct_open", True)),
            "supports_app_launch": bool(spec.get("supports_app_launch", spec.get("supports_direct_open", True))),
        }
    return out


def prepare_open(
    app_id: str,
    file_path: str | Path,
    workspace_root: str | Path,
    *,
    actor: str = "user",
    apps: dict[str, dict[str, Any]] | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> dict[str, Any]:
    """Validate actor/path/extension/script-safety and return fixed argv (shell=False)."""
    if actor != "user":
        raise PermissionError(f"M3: only actor='user' may open a file in an external app, got {actor!r}")

    registry = apps if apps is not None else load_bridge_config(config_path)
    if app_id not in registry:
        raise KeyError(f"unknown app_id: {app_id!r}")
    spec = registry[app_id]

    root = Path(workspace_root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"workspace_root is not a directory: {root}")
    raw = Path(file_path)
    if ".." in raw.parts:
        raise PermissionError(f"path traversal refused: {file_path}")
    cand = raw if raw.is_absolute() else (root / raw)
    if _is_link(cand):
        raise PermissionError(f"symlink/junction refused: {file_path}")
    probe = cand.parent
    while probe != root and probe != probe.parent:
        if probe.exists() and _is_link(probe):
            raise PermissionError(f"intermediate symlink/junction refused: {file_path}")
        probe = probe.parent
    resolved = cand.resolve(strict=True)
    if not resolved.is_file() or not resolved.is_relative_to(root):
        raise PermissionError(f"file escapes workspace_root or is not regular: {file_path}")
    norm = str(resolved).replace("\\", "/").lower()
    if any(m in norm for m in _PROTECTED_MARKERS):
        raise PermissionError(f"protected path refused: {resolved}")

    if spec.get("supports_direct_open", True) is False:
        raise ValueError(f"{app_id} does not support direct file open")

    ext = resolved.suffix.lower()
    allowed_exts = {e.lower() for e in spec.get("allowed_extensions", ())}
    if ext not in allowed_exts:
        raise ValueError(f"extension {ext!r} is not allowed for {app_id}")

    disable_args = [str(a) for a in spec.get("disable_scripts_args", ())]
    if any(a.lower() in _FORBIDDEN_FLAGS for a in disable_args):
        raise PermissionError(f"refusing unsafe disable_scripts_args for {app_id}")
    risky = bool(spec.get("embedded_script_risk", False)) or (ext in _SCRIPT_RISK_EXTS)
    if risky:
        reviewed = REVIEWED_DISABLE_SCRIPTS_ARGS.get(app_id)
        if reviewed is None or tuple(disable_args) != reviewed:
            raise PermissionError(
                f"refusing risky file {resolved.name}: {app_id} lacks reviewed disable_scripts_args"
            )

    exe = _locate(
        list(spec.get("executables", ())),
        which_fn,
        list(spec.get("known_windows_paths", ())),
    )
    if exe is None:
        return {
            "ok": False,
            "app_id": app_id,
            "installed": False,
            "status": "not installed",
            "argv": None,
            "shell": False,
        }
    if Path(exe).suffix.lower() in _FORBIDDEN_EXECUTABLE_EXTS:
        raise PermissionError(f"refusing batch/script launcher executable: {exe}")

    argv = [exe, *disable_args, str(resolved)]
    return {
        "ok": True,
        "app_id": app_id,
        "installed": True,
        "status": "ready",
        "file_path": str(resolved),
        "argv": argv,
        "shell": False,
        "scripts_disabled": bool(disable_args),
    }


def open_in_app(
    app_id: str,
    file_path: str | Path,
    workspace_root: str | Path,
    *,
    actor: str = "user",
    dry_run: bool = True,
    before_launch: Callable[[], None] | None = None,
    runner: Callable[..., Any] = subprocess.Popen,
    apps: dict[str, dict[str, Any]] | None = None,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> dict[str, Any]:
    """Prepare and optionally launch an installed app with fixed argv and shell=False."""
    if not isinstance(dry_run, bool):
        raise ValueError("dry_run must be a boolean")
    plan = prepare_open(
        app_id, file_path, workspace_root, actor=actor, apps=apps, which_fn=which_fn
    )
    if not plan["ok"] or dry_run:
        return {**plan, "launched": False, "dry_run": dry_run}
    if callable(before_launch):
        before_launch()
    runner(plan["argv"], shell=False)
    return {**plan, "launched": True, "dry_run": False}


def launch_app(
    app_id: str,
    *,
    actor: str = "user",
    dry_run: bool = True,
    before_launch: Callable[[], None] | None = None,
    runner: Callable[..., Any] = subprocess.Popen,
    apps: dict[str, dict[str, Any]] | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> dict[str, Any]:
    """Safely launch an allowlisted desktop app with zero file args and shell=False."""
    if actor != "user":
        raise PermissionError(f"M3: only actor='user' may launch an external app, got {actor!r}")
    if not isinstance(dry_run, bool):
        raise ValueError("dry_run must be a boolean")
    registry = apps if apps is not None else load_bridge_config(config_path)
    if app_id not in registry:
        raise KeyError(f"unknown app_id: {app_id!r}")
    spec = registry[app_id]
    if not bool(spec.get("supports_app_launch", spec.get("supports_direct_open", True))):
        raise ValueError(f"{app_id} does not support standalone app launch")
    exe = _locate(
        list(spec.get("executables", ())),
        which_fn,
        list(spec.get("known_windows_paths", ())),
    )
    if exe is None:
        return {
            "ok": False,
            "app_id": app_id,
            "installed": False,
            "status": "not installed",
            "argv": None,
            "shell": False,
            "launched": False,
            "dry_run": dry_run,
        }
    if Path(exe).suffix.lower() in _FORBIDDEN_EXECUTABLE_EXTS:
        raise PermissionError(f"refusing batch/script launcher executable: {exe}")
    argv = [exe]
    if dry_run:
        return {
            "ok": True,
            "app_id": app_id,
            "installed": True,
            "status": "ready",
            "argv": argv,
            "shell": False,
            "launched": False,
            "dry_run": True,
        }
    if callable(before_launch):
        before_launch()
    runner(argv, shell=False)
    return {
        "ok": True,
        "app_id": app_id,
        "installed": True,
        "status": "launched",
        "argv": argv,
        "shell": False,
        "launched": True,
        "dry_run": False,
    }

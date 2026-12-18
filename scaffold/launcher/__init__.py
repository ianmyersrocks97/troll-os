"""Focus 6 Unified Cross-OS Desktop Launcher (Pantheon/Genesis converged).

Provides a single confined launch model across Windows loopback (127.0.0.1:0)
and Debian 13 Unix-domain-socket (/run/hexgenie/*.sock) environments with
single-instance locking, Win32 Job Object orphan prevention, Harmonia hardware
STOP parity, live Focus 1-5 parity verification, and deterministic confined
shortcut exporters.
"""
from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

__all__ = [
    "LauncherConfig",
    "DesktopLauncher",
    "HardwareStopResult",
    "CrossOSParityReport",
    "build_windows_shortcut",
    "build_linux_desktop_entry",
    "run_parity_check",
    "main",
]

if TYPE_CHECKING:
    from scaffold.launcher.desktop_launcher import (
        CrossOSParityReport,
        DesktopLauncher,
        HardwareStopResult,
        LauncherConfig,
        build_linux_desktop_entry,
        build_windows_shortcut,
        main,
        run_parity_check,
    )


def __getattr__(name: str) -> Any:
    if name in __all__:
        mod = import_module("scaffold.launcher.desktop_launcher")
        return getattr(mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))

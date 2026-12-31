"""Tests for expanded Windows App Bridge (`launch_app`) and Opt-In Windows Switcher."""
from __future__ import annotations

from pathlib import Path

import pytest

from scaffold.v4_forge.app_bridge import detect_apps, launch_app
from scaffold.v4_forge.windows_switcher import (
    focus_window,
    is_window_control_granted,
    list_windows,
    set_window_control_grant,
)


def test_expanded_app_bridge_includes_windows_studio_apps_and_launch_app():
    found = detect_apps(which_fn=lambda name: "C:/Program Files/obs-studio/bin/64bit/obs64.exe" if name == "obs64.exe" else None)
    assert {"obs", "resolve", "obsidian", "unity_hub", "chrome", "edge", "vscode"} <= set(found)
    assert found["obs"]["installed"] is True
    assert found["obs"]["supports_app_launch"] is True

    called = []
    dry = launch_app(
        "obs",
        actor="user",
        dry_run=True,
        runner=lambda argv, *, shell: called.append((argv, shell)),
        which_fn=lambda name: "C:/Program Files/obs-studio/bin/64bit/obs64.exe" if name == "obs64.exe" else None,
    )
    assert dry["ok"] is True and dry["launched"] is False and dry["dry_run"] is True
    assert called == []

    live = launch_app(
        "obs",
        actor="user",
        dry_run=False,
        runner=lambda argv, *, shell: called.append((argv, shell)),
        which_fn=lambda name: "C:/Program Files/obs-studio/bin/64bit/obs64.exe" if name == "obs64.exe" else None,
    )
    assert live["ok"] is True and live["launched"] is True and live["shell"] is False
    assert called == [(["C:/Program Files/obs-studio/bin/64bit/obs64.exe"], False)]

    with pytest.raises(PermissionError, match="M3"):
        launch_app("obs", actor="agent", dry_run=True)

    with pytest.raises(ValueError, match="standalone app launch"):
        launch_app("ffmpeg", actor="user", dry_run=True)


def test_windows_switcher_dry_run_grant_gate_and_stop(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("TROLL_OS_ALLOW_WINDOW_CONTROL", raising=False)
    sample_windows = [
        {"hwnd": 1001, "title": "OBS 31.0 - Profile", "pid": 42, "process": "obs64.exe", "minimized": False},
        {"hwnd": 2002, "title": "T3 Code (Beta)", "pid": 99, "process": "T3 Code (Beta).exe", "minimized": True},
    ]

    listed = list_windows(lister=lambda _n: sample_windows)
    assert len(listed) == 2

    # Dry-run succeeds safely without grant
    dry = focus_window("obs", dry_run=True, state_dir=tmp_path, lister=lambda _n: sample_windows)
    assert dry["ok"] is True and dry["status"] == "dry_run" and dry["window"]["hwnd"] == 1001

    # Live focus blocked without explicit opt-in grant
    blocked = focus_window("obs", dry_run=False, state_dir=tmp_path, lister=lambda _n: sample_windows)
    assert blocked["ok"] is False and "needs grant" in blocked["status"]

    # Persist explicit grant and verify focus works
    set_window_control_grant(tmp_path, True)
    assert is_window_control_granted(tmp_path) is True
    focused_hwnds = []
    ok = focus_window(
        "t3 code",
        dry_run=False,
        state_dir=tmp_path,
        lister=lambda _n: sample_windows,
        focuser=lambda hwnd: focused_hwnds.append(hwnd) or True,
    )
    assert ok["ok"] is True and ok["focused"] is True and focused_hwnds == [2002]

    # STOP always overrides grant
    stopped = focus_window("obs", dry_run=False, stopped=True, grant_enabled=True, lister=lambda _n: sample_windows)
    assert stopped["ok"] is False and stopped["status"] == "blocked_stop"

    # Non-user actor refused
    with pytest.raises(PermissionError, match="M3"):
        focus_window("obs", actor="hive", dry_run=True, lister=lambda _n: sample_windows)

"""Comprehensive live test suite for Focus 6 Unified Cross-OS Desktop Launcher."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import scaffold.launcher as launcher_pkg  # noqa: E402
from scaffold.launcher import (  # noqa: E402
    CrossOSParityReport,
    DesktopLauncher,
    HardwareStopResult,
    LauncherConfig,
    build_linux_desktop_entry,
    build_windows_shortcut,
    main,
    run_parity_check,
)
from scaffold.launcher.desktop_launcher import (  # noqa: E402
    DEFAULT_HTML,
    LauncherConfigError,
    LauncherLockError,
    UnsafeLauncherPathError,
    _FORBIDDEN_AGPL_RE,
    _canonicalize_served_html,
    _count_meta_coordinator_tags,
    build_browser_command,
    is_pid_alive,
)


def test_public_exports() -> None:
    expected = {
        "LauncherConfig",
        "DesktopLauncher",
        "HardwareStopResult",
        "CrossOSParityReport",
        "build_windows_shortcut",
        "build_linux_desktop_entry",
        "run_parity_check",
        "main",
    }
    assert set(launcher_pkg.__all__) == expected
    for name in expected:
        assert hasattr(launcher_pkg, name)


def test_live_coordinator_boot_health_html_and_zero_orphans(tmp_path: Path) -> None:
    state_dir = tmp_path / "launcher_state"
    cfg = LauncherConfig(
        state_dir=state_dir,
        mode="windows",
        host="127.0.0.1",
        port=0,
        no_dbos=True,
        open_browser=False,
        ready_timeout_s=30.0,
    )

    coord_pid: int | None = None
    with DesktopLauncher(cfg) as launcher:
        info = launcher.ready_info
        assert info is not None
        assert launcher.port is not None and 1 <= launcher.port <= 65535
        assert launcher.base_url == f"http://127.0.0.1:{launcher.port}"
        assert launcher.token and len(launcher.token) >= 16
        assert launcher.launch_url is not None
        assert launcher.launch_url.startswith(f"{launcher.base_url}/?boot=")
        assert (state_dir / "coordinator.ready.json").is_file()
        assert (state_dir / "launcher.lock").is_file()

        coord_pid = launcher.coordinator_pid
        assert coord_pid is not None and coord_pid > 0
        assert is_pid_alive(coord_pid) is True
        if os.name == "nt":
            assert launcher.job_bound is True

        # Live /api/health -> 200
        h_status, h_body = launcher.request_json("GET", "/api/health", authenticated=True)
        assert h_status == 200
        assert h_body["ok"] is True
        assert h_body["mode"] == "live"

        # Unauthenticated GET / -> 401, 0 <meta name="hg-coordinator">, zero token leak
        u_status, _u_hdrs, u_raw = launcher.request_raw("GET", "/", authenticated=False, accept="text/html")
        u_text = u_raw.decode("utf-8", errors="replace")
        assert u_status == 401
        assert _count_meta_coordinator_tags(u_text) == 0
        assert launcher.token not in u_text

        # Authenticated GET / -> 200 serving HexGenieOS.html with no-store & canonical SHA-256 parity
        r_status, r_hdrs, r_raw = launcher.request_raw("GET", "/", authenticated=True, accept="text/html")
        assert r_status == 200
        assert "no-store" in r_hdrs.get("cache-control", "").lower()
        canonical_served = _canonicalize_served_html(r_raw.decode("utf-8"))
        assert _count_meta_coordinator_tags(canonical_served) == 0
        disk_bytes = DEFAULT_HTML.read_bytes()
        assert _count_meta_coordinator_tags(disk_bytes.decode("utf-8")) == 0
        assert hashlib.sha256(canonical_served.encode("utf-8")).hexdigest() == hashlib.sha256(disk_bytes).hexdigest()

    # After context exit: Coordinator PID is guaranteed dead (0 orphans) & ephemeral files cleaned
    assert coord_pid is not None
    assert is_pid_alive(coord_pid) is False
    assert not (state_dir / "launcher.lock").exists()
    assert not (state_dir / "coordinator.ready.json").exists()


def test_live_run_parity_check_focus1_to_5(tmp_path: Path) -> None:
    cfg = LauncherConfig(
        state_dir=tmp_path / "parity_state",
        mode="windows",
        host="127.0.0.1",
        port=0,
        no_dbos=True,
        open_browser=False,
    )
    with DesktopLauncher(cfg) as launcher:
        report = run_parity_check(launcher)
        assert isinstance(report, CrossOSParityReport)
        assert report.ok is True, f"Parity errors: {report.errors}"
        assert report.health_ok is True
        assert report.health_status == 200
        assert report.root_status == 200
        assert report.unauth_root_status == 401
        assert report.html_sha256_match is True
        assert report.html_disk_sha256 == report.html_served_canonical_sha256
        assert report.disk_meta_coordinator_count == 0
        assert report.unauth_meta_coordinator_count == 0
        assert report.html_no_store is True
        assert report.harmonia_state_ok is True
        assert report.harmonia_state_status == 200
        assert report.harmonia_rotation_ok is True
        for route in ("/api/snapshot", "/api/voice/status", "/api/story/timeline", "/api/skills/list", "/api/factory/catalog"):
            assert route in report.routes
            assert report.routes[route]["status"] == 200
            assert report.routes[route]["ok"] is True
        assert report.agpl_forbidden_hits == 0
        assert report.debian13_spec_valid is True

        # JSON serialization round-trip
        parsed = json.loads(report.to_json())
        assert parsed["ok"] is True
        assert parsed["html_disk_sha256"] == report.html_disk_sha256

        # Also verify standalone base_url + token invocation form
        assert launcher.base_url is not None and launcher.token is not None
        direct_report = run_parity_check(launcher.base_url, token=launcher.token)
        assert direct_report.ok is True


def test_live_hardware_stop_and_clear_stop_parity(tmp_path: Path) -> None:
    state_dir = tmp_path / "stop_state"
    cfg = LauncherConfig(
        state_dir=state_dir,
        mode="windows",
        host="127.0.0.1",
        port=0,
        no_dbos=True,
        open_browser=False,
    )
    with DesktopLauncher(cfg) as launcher:
        # Confirm not stopped initially
        s0, rot0 = launcher.request_json("GET", "/api/harmonia/rotation")
        assert s0 == 200
        assert rot0["stop_latched"] is False

        # Trigger hardware stop parity
        res = launcher.trigger_hardware_stop(reason="test_mod4_escape")
        assert isinstance(res, HardwareStopResult)
        assert res.stop_file_written is True
        assert res.coordinator_stopped is True
        assert res.status_code == 200
        assert isinstance(res.paused_tasks, list)

        stop_file = state_dir / "STOP"
        assert stop_file.is_file()
        stop_doc = json.loads(stop_file.read_text(encoding="utf-8"))
        assert stop_doc["stopped"] is True
        assert stop_doc["reason"] == "test_mod4_escape"

        # Confirm Coordinator entered Harmonia STOP state
        s1, rot1 = launcher.request_json("GET", "/api/harmonia/rotation")
        assert s1 == 200
        assert rot1["stop_latched"] is True

        # Clear stop latch and remove <state_dir>/STOP
        cleared = launcher.clear_stop()
        assert cleared["ok"] is True
        assert cleared["status_code"] == 200
        assert cleared["stop_latched"] is False
        assert cleared["stop_file_removed"] is True
        assert not stop_file.exists()

        s2, rot2 = launcher.request_json("GET", "/api/harmonia/rotation")
        assert s2 == 200
        assert rot2["stop_latched"] is False


def test_single_instance_lock_refusal_and_stale_lock_recovery(tmp_path: Path) -> None:
    state_dir = tmp_path / "lock_state"
    cfg1 = LauncherConfig(state_dir=state_dir, mode="windows", host="127.0.0.1", port=0, no_dbos=True)
    cfg2 = LauncherConfig(state_dir=state_dir, mode="windows", host="127.0.0.1", port=0, no_dbos=True)

    # 1. Active lock refuses duplicate instance cleanly
    with DesktopLauncher(cfg1) as first:
        second = DesktopLauncher(cfg2)
        with pytest.raises(LauncherLockError, match="Duplicate launcher instance refused"):
            second.start()
        # First launcher remains healthy
        st, body = first.request_json("GET", "/api/health")
        assert st == 200 and body["ok"] is True

    assert not (state_dir / "launcher.lock").exists()

    # 2. Obtain a guaranteed-dead PID by spawning a trivial process and waiting for exit
    dead_proc = subprocess.Popen([sys.executable, "-c", "pass"], shell=False)
    dead_proc.wait(timeout=10)
    dead_pid = dead_proc.pid
    assert is_pid_alive(dead_pid) is False

    # Plant stale lock pointing at the dead PID
    lock_file = state_dir / "launcher.lock"
    lock_file.write_text(
        json.dumps({"pid": dead_pid, "started_at": "2020-01-01T00:00:00+00:00", "mode": "windows"}),
        encoding="utf-8",
    )

    with DesktopLauncher(cfg1) as recovered:
        assert recovered.recovered_stale_lock is True
        st, body = recovered.request_json("GET", "/api/health")
        assert st == 200 and body["ok"] is True
        lock_doc = json.loads(lock_file.read_text(encoding="utf-8"))
        assert lock_doc["pid"] == os.getpid()

    assert not lock_file.exists()


def test_security_non_loopback_traversal_ads_and_external_browser_url_refused(tmp_path: Path) -> None:
    # Non-loopback hosts refused in Windows mode
    for bad_host in ("0.0.0.0", "192.168.1.5", "10.0.0.1", "::", "::1", "localhost", "evil.example"):
        with pytest.raises(LauncherConfigError):
            LauncherConfig(state_dir=tmp_path / "ok", mode="windows", host=bad_host)

    # Invalid mode / invalid port
    with pytest.raises(LauncherConfigError):
        LauncherConfig(state_dir=tmp_path / "ok", mode="macos")
    with pytest.raises(LauncherConfigError):
        LauncherConfig(state_dir=tmp_path / "ok", mode="windows", port=70000)

    # Path traversal, UNC, and NTFS ADS colons refused for state_dir
    for bad_path in (
        str(tmp_path / ".." / "escape"),
        str(tmp_path / "a" / ".." / "b"),
        r"\\evil-server\share\state",
        "//evil-server/share/state",
        f"{tmp_path / 'dir'}:ads",
        "dir:ads",
        str(tmp_path / "bad%2e%2edir"),
    ):
        with pytest.raises(UnsafeLauncherPathError):
            LauncherConfig(state_dir=bad_path, mode="windows")

    # Browser command rejects external URLs and accepts strict loopback launchUrl
    fake_browser = tmp_path / "msedge.exe"
    fake_browser.write_bytes(b"stub")
    for bad_url in (
        "https://evil.example/?boot=abc",
        "http://192.168.1.5:8765/?boot=abc",
        "file:///C:/Windows/win.ini",
        "http://127.0.0.1:8765/notroot?boot=abc",
        "http://127.0.0.1:8765/?boot=abc&extra=1",
    ):
        with pytest.raises(LauncherConfigError):
            build_browser_command(
                bad_url,
                "http://127.0.0.1:8765",
                browser_executable=fake_browser,
                state_dir=tmp_path / "st",
            )

    good_cmd = build_browser_command(
        "http://127.0.0.1:8765/?boot=tok123",
        "http://127.0.0.1:8765",
        browser_executable=fake_browser,
        state_dir=tmp_path / "st",
    )
    assert good_cmd[0] == str(fake_browser.resolve())
    assert good_cmd[1] == "--app=http://127.0.0.1:8765/?boot=tok123"
    assert str((tmp_path / "st" / "browser-profile").resolve()) in good_cmd[2]


def test_debian13_uds_mode_validation_and_spec() -> None:
    cfg = LauncherConfig(
        state_dir="/var/lib/hexgenie/launcher",
        mode="debian13",
        uds_path="/run/hexgenie/coordinator.sock",
        html_path="/usr/lib/hexgenie/scaffold/interface/genesis/HexGenieOS.html",
        python_executable="/usr/bin/python3",
    )
    launcher = DesktopLauncher(cfg)
    spec = launcher.build_debian13_spec()
    assert "--uds" in spec["coordinator_argv"]
    assert "/run/hexgenie/coordinator.sock" in spec["coordinator_argv"]
    assert "RestrictAddressFamilies=AF_UNIX" in spec["systemd_unit"]
    assert "PrivateNetwork=true" in spec["systemd_unit"]
    assert "User=hexgenie" in spec["systemd_unit"]
    assert "Mod4+Escape" in spec["sway_kiosk_config"]
    assert "XF86Stop" in spec["sway_kiosk_config"]
    assert not _FORBIDDEN_AGPL_RE.search(spec["systemd_unit"])
    assert not _FORBIDDEN_AGPL_RE.search(spec["sway_kiosk_config"])

    # Caller-confined runtime dir accepted
    cfg_custom = LauncherConfig(
        state_dir="/var/lib/hexgenie/launcher",
        mode="debian13",
        confined_runtime_dir="/tmp/hexgenie-runtime",
        uds_path="/tmp/hexgenie-runtime/coord.sock",
        html_path="/usr/lib/hexgenie/scaffold/interface/genesis/HexGenieOS.html",
        python_executable="/usr/bin/python3",
    )
    assert cfg_custom.uds_path == "/tmp/hexgenie-runtime/coord.sock"

    # Reject unconfined, traversal, colon, relative, and backslash UDS paths
    for bad_uds in (
        "/tmp/outside.sock",
        "/run/hexgenie/../evil.sock",
        "/run/hexgenie/sock:ads",
        "coordinator.sock",
        r"\run\hexgenie\coordinator.sock",
        "/run/hexgenie/bad;cmd.sock",
    ):
        with pytest.raises(UnsafeLauncherPathError):
            LauncherConfig(
                state_dir="/var/lib/hexgenie/launcher",
                mode="debian13",
                uds_path=bad_uds,
                html_path="/usr/lib/hexgenie/scaffold/interface/genesis/HexGenieOS.html",
                python_executable="/usr/bin/python3",
            )

    # Reject unsafe systemd user
    with pytest.raises(LauncherConfigError):
        LauncherConfig(
            state_dir="/var/lib/hexgenie/launcher",
            mode="debian13",
            systemd_user="hexgenie;id",
            html_path="/usr/lib/hexgenie/scaffold/interface/genesis/HexGenieOS.html",
            python_executable="/usr/bin/python3",
        )


def test_shortcut_generators_confinement_and_traversal_rejection(tmp_path: Path) -> None:
    export_dir = tmp_path / "confined_shortcuts"
    cmd_path = build_windows_shortcut(
        export_dir,
        state_dir=tmp_path / "win_state",
        no_dbos=True,
        no_browser=True,
    )
    assert cmd_path == (export_dir / "HexGenieOS.cmd").resolve()
    assert cmd_path.is_file()
    cmd_text = cmd_path.read_text(encoding="utf-8")
    assert "@echo off" in cmd_text
    assert "--host 127.0.0.1 --port 0" in cmd_text
    assert "scaffold.launcher.desktop_launcher" in cmd_text
    assert "curl" not in cmd_text.lower()
    assert "http://" not in cmd_text.lower()
    assert "https://" not in cmd_text.lower()
    assert not _FORBIDDEN_AGPL_RE.search(cmd_text)

    desk_path = build_linux_desktop_entry(export_dir)
    assert desk_path == (export_dir / "hexgenie-genesis.desktop").resolve()
    assert desk_path.is_file()
    desk_text = desk_path.read_text(encoding="utf-8")
    assert "[Desktop Entry]" in desk_text
    assert "Type=Application" in desk_text
    assert "--mode debian13" in desk_text
    assert "--uds /run/hexgenie/coordinator.sock" in desk_text
    assert "X-HexGenie-Stop-Keys=Mod4+Escape;XF86Stop" in desk_text
    assert "Path=/usr/lib/hexgenie" in desk_text
    assert " -B -m scaffold.launcher.desktop_launcher" in desk_text
    assert " -IB " not in desk_text
    assert "curl" not in desk_text.lower()
    assert not _FORBIDDEN_AGPL_RE.search(desk_text)

    # Traversal, ADS, root prefix '/', bad filename, and shell metacharacter refusals
    with pytest.raises(UnsafeLauncherPathError):
        LauncherConfig(
            state_dir="/var/lib/hexgenie/launcher",
            mode="debian13",
            confined_runtime_dir="/",
            uds_path="/tmp/outside.sock",
            html_path="/usr/lib/hexgenie/scaffold/interface/genesis/HexGenieOS.html",
            python_executable="/usr/bin/python3",
        )
    with pytest.raises(UnsafeLauncherPathError):
        build_windows_shortcut(tmp_path / ".." / "outside")
    with pytest.raises(UnsafeLauncherPathError):
        build_windows_shortcut(f"{export_dir}:ads")
    with pytest.raises(UnsafeLauncherPathError):
        build_windows_shortcut(export_dir, filename="../escape.cmd")
    with pytest.raises(UnsafeLauncherPathError):
        build_windows_shortcut(export_dir, filename="bad.exe")
    with pytest.raises(UnsafeLauncherPathError):
        build_windows_shortcut(export_dir, state_dir=tmp_path / "bad&calc")
    with pytest.raises(UnsafeLauncherPathError):
        build_linux_desktop_entry(export_dir, filename="../escape.desktop")
    with pytest.raises(UnsafeLauncherPathError):
        build_linux_desktop_entry(export_dir, uds_path="/run/hexgenie/../evil.sock")


def test_cli_dry_run_parity_check_and_stop_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    state_dir = tmp_path / "cli_state"

    # 1. --dry-run --json
    rc_dry = main(["--state-dir", str(state_dir), "--dry-run", "--no-browser", "--json"])
    assert rc_dry == 0
    dry_out = json.loads(capsys.readouterr().out)
    assert dry_out["ok"] is True
    assert dry_out["dry_run"] is True
    assert dry_out["disk_meta_coordinator_count"] == 0
    assert "RestrictAddressFamilies=AF_UNIX" in dry_out["debian13_spec"]["systemd_unit"]

    # 2. --parity-check --no-dbos --no-browser --json (live boot + verify + zero-orphan shutdown)
    rc_par = main(["--state-dir", str(state_dir), "--parity-check", "--no-dbos", "--no-browser", "--json"])
    assert rc_par == 0
    par_out = json.loads(capsys.readouterr().out)
    assert par_out["ok"] is True
    assert par_out["html_sha256_match"] is True
    assert par_out["disk_meta_coordinator_count"] == 0
    assert par_out["agpl_forbidden_hits"] == 0
    assert not (state_dir / "launcher.lock").exists()

    # 3. --stop --json (atomic STOP sentinel even when offline)
    rc_stop = main(["--state-dir", str(state_dir), "--stop", "--json"])
    assert rc_stop == 0
    stop_out = json.loads(capsys.readouterr().out)
    assert stop_out["stop_file_written"] is True
    assert (state_dir / "STOP").is_file()


def test_zero_agpl_forbidden_references_in_launcher_sources() -> None:
    for py_file in (_HERE / "__init__.py", _HERE / "desktop_launcher.py", _HERE / "test_desktop_launcher.py"):
        text = py_file.read_text(encoding="utf-8")
        assert not _FORBIDDEN_AGPL_RE.search(text), f"Forbidden AGPL reference found in {py_file.name}"

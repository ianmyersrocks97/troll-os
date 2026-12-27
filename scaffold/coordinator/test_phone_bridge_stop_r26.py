"""Round 26 regressions: fresh rev-0 sup_id minting whenever v4_safe_mode.json is unreadable, even when stop_pending.json is absent."""
from __future__ import annotations

import builtins
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.coordinator.test_phone_bridge import HIVE_TOKEN, USER_HDR, USER_TOKEN, _make_app_and_clients
from scaffold.v4_governance.trust_ladder import generate_host_key, load_host_key


_REPO_ROOT = str(Path(__file__).resolve().parents[2])


def _rebuild_clients(state_dir: Path):
    app = create_app(state_dir, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)
    return app, TestClient(app, raise_server_exceptions=True, client=("127.0.0.1", 50123))


def _load_or_make_user_key(state_dir: Path):
    kp = state_dir / "v4_keys" / "user_ed25519.key"
    kp.parent.mkdir(exist_ok=True)
    return load_host_key(kp) if kp.exists() else generate_host_key(kp)


def _is_pending_write(file, mode) -> bool:
    return (
        not isinstance(file, int)
        and Path(file).name == "stop_pending.json"
        and isinstance(mode, str)
        and any(c in mode for c in ("w", "a", "x", "+"))
    )


def _run_pending_write_denied_g2_crash(state_dir: Path) -> subprocess.CompletedProcess[str]:
    script = (
        "import builtins, os, sys\n"
        "from pathlib import Path\n"
        "from unittest.mock import patch\n"
        "sys.path.insert(0, sys.argv[2])\n"
        "from fastapi.testclient import TestClient\n"
        "from scaffold.coordinator.server import create_app\n"
        "from scaffold.coordinator.test_phone_bridge import HIVE_TOKEN, USER_HDR, USER_TOKEN\n"
        "from scaffold.v4_governance.safe_mode import SafeModeCoordinator\n"
        "sd = Path(sys.argv[1])\n"
        "app = create_app(sd, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)\n"
        "d = TestClient(app, raise_server_exceptions=True, client=('127.0.0.1', 50123))\n"
        "real_replace = os.replace\n"
        "real_open = builtins.open\n"
        "orig_persist = SafeModeCoordinator._persist\n"
        "def deny_replace(src, dst, *a, **kw):\n"
        "    if Path(dst).name == 'stop_pending.json':\n"
        "        raise PermissionError(13, 'stop_pending replace denied')\n"
        "    return real_replace(src, dst, *a, **kw)\n"
        "def deny_open(file, *a, **kw):\n"
        "    eff_mode = a[0] if a else kw.get('mode', 'r')\n"
        "    if not isinstance(file, int) and Path(file).name == 'stop_pending.json' and isinstance(eff_mode, str) and any(c in eff_mode for c in ('w', 'a', 'x', '+')):\n"
        "        raise PermissionError(13, 'stop_pending open write denied')\n"
        "    return real_open(file, *a, **kw)\n"
        "def crash_after_g2(self, state):\n"
        "    res = orig_persist(self, state)\n"
        "    if state.get('generation') == 2:\n"
        "        os._exit(99)\n"
        "    return res\n"
        "with patch('os.replace', deny_replace), patch('builtins.open', deny_open), patch.object(SafeModeCoordinator, '_persist', crash_after_g2):\n"
        "    d.post('/api/stop', headers=USER_HDR)\n"
    )
    return subprocess.run(
        [sys.executable, "-u", "-B", "-c", script, str(state_dir), _REPO_ROOT],
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_r26_global_stop_with_unreadable_sm_and_no_pending_marker_mints_fresh_id_blocking_g2(tmp_path: Path):
    real_read_text = Path.read_text
    real_replace = os.replace
    real_open = builtins.open

    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r26_global_reuse")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    assert not (state_dir / "stop_pending.json").exists()

    health_reads = {"n": 0}

    def _deny_first_health_read(self, *a, **kw):
        if self.name == "stop_health.json":
            health_reads["n"] += 1
            if health_reads["n"] == 1:
                raise PermissionError(13, "first stop_health read denied")
        return real_read_text(self, *a, **kw)

    def _deny_pending_replace(src, dst, *a, **kw):
        if Path(dst).name == "stop_pending.json":
            raise PermissionError(13, "stop_pending replace denied")
        return real_replace(src, dst, *a, **kw)

    def _deny_pending_open(file, *a, **kw):
        eff_mode = a[0] if a else kw.get("mode", "r")
        if _is_pending_write(file, eff_mode):
            raise PermissionError(13, "stop_pending open write denied")
        return real_open(file, *a, **kw)

    with (
        patch.object(Path, "read_text", _deny_first_health_read),
        patch("os.replace", _deny_pending_replace),
        patch("builtins.open", _deny_pending_open),
    ):
        r_fail = desktop.post("/api/stop", headers=USER_HDR)
    assert r_fail.status_code == 503, r_fail.text
    assert not (state_dir / "stop_pending.json").exists()
    sh1 = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
    s1 = sh1.get("sup_id", "")
    assert sh1.get("sup_rev", 0) == 0 and sh1.get("supersede_active_grant") is True and s1, sh1

    proc = _run_pending_write_denied_g2_crash(state_dir)
    assert proc.returncode == 99, (proc.returncode, proc.stdout, proc.stderr)
    assert not (state_dir / "stop_pending.json").exists()
    sm_doc = json.loads((state_dir / "v4_safe_mode.json").read_text(encoding="utf-8"))
    assert sm_doc["generation"] == 2 and s1 in sm_doc.get("acks_sup_ids", []), sm_doc
    sh_post_crash = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
    assert sh_post_crash.get("sup_id") == s1, sh_post_crash

    def _deny_sm(self, *a, **kw):
        if self.name == "v4_safe_mode.json":
            raise PermissionError(13, "sm read denied")
        return real_read_text(self, *a, **kw)

    with patch.object(Path, "read_text", _deny_sm):
        _, d_un = _rebuild_clients(state_dir)
        r_late = d_un.post("/api/stop", headers=USER_HDR)
    assert r_late.status_code == 503, r_late.text
    sh_after = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
    assert sh_after.get("sup_rev", 0) == 0 and sh_after.get("supersede_active_grant") is True, sh_after
    assert sh_after.get("sup_id") and sh_after["sup_id"] != s1, (s1, sh_after)

    uk = _load_or_make_user_key(state_dir)
    g2 = uk.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, d2 = _rebuild_clients(state_dir)
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g2}).status_code == 403
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r26_marker_write_denied_g2_crash_then_sm_unreadable_stop_blocks_g2_all_routes(tmp_path: Path):
    real_read_text = Path.read_text
    routes = (
        ("harmonia", "/api/harmonia/override", {"kind": "stop"}),
        ("voice", "/api/voice/command", {"text": "stop", "from_voice": False}),
        ("barge", "/api/voice/barge-in", {}),
        ("global", "/api/stop", None),
    )

    def _deny_sm(self, *a, **kw):
        if self.name == "v4_safe_mode.json":
            raise PermissionError(13, "sm read denied")
        return real_read_text(self, *a, **kw)

    for name, route, body in routes:
        _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, f"r26_sibling_{name}")
        assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
        sh1 = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
        assert sh1.get("sup_rev") == 2 and sh1.get("supersede_active_grant") is False, (name, sh1)
        assert not (state_dir / "stop_pending.json").exists(), name

        proc = _run_pending_write_denied_g2_crash(state_dir)
        assert proc.returncode == 99, (name, proc.returncode, proc.stdout, proc.stderr)
        assert not (state_dir / "stop_pending.json").exists(), name
        sm_doc = json.loads((state_dir / "v4_safe_mode.json").read_text(encoding="utf-8"))
        assert sm_doc["generation"] == 2, (name, sm_doc)
        sh_stale = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
        assert sh_stale.get("sup_rev") == 2, (name, sh_stale)

        with patch.object(Path, "read_text", _deny_sm):
            _, d_un = _rebuild_clients(state_dir)
            r_late = d_un.post(route, headers=USER_HDR, json=body)
        assert r_late.status_code == 503, (name, r_late.text)
        sh_after = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
        assert sh_after.get("sup_rev", 0) == 0 and sh_after.get("supersede_active_grant") is True, (name, sh_after)
        assert sh_after.get("sup_id"), (name, sh_after)

        uk = _load_or_make_user_key(state_dir)
        g2 = uk.sign_grant({"op": "exit_safe_mode", "generation": 2})
        _, d2 = _rebuild_clients(state_dir)
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g2}).status_code == 403, name
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200, name

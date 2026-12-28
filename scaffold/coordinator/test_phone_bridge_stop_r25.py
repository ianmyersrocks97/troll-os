"""Round 25 regressions: atomic acks_sup_ids in v4_safe_mode.json surviving late stop_pending read/write failures, tightened pending_exists guard on unreadable safe mode, and malformed safe-mode acks_sup_ids rejection."""
from __future__ import annotations

import json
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


def _run_pending_fault_crash(state_dir: Path, fault_kind: str) -> subprocess.CompletedProcess[str]:
    script = (
        "import os, sys\n"
        "from pathlib import Path\n"
        "from unittest.mock import patch\n"
        "sys.path.insert(0, sys.argv[3])\n"
        "from fastapi.testclient import TestClient\n"
        "from scaffold.coordinator.server import create_app\n"
        "from scaffold.coordinator.test_phone_bridge import HIVE_TOKEN, USER_HDR, USER_TOKEN\n"
        "from scaffold.v4_governance.safe_mode import SafeModeCoordinator\n"
        "sd = Path(sys.argv[1])\n"
        "fault_kind = sys.argv[2]\n"
        "app = create_app(sd, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)\n"
        "d = TestClient(app, raise_server_exceptions=True, client=('127.0.0.1', 50123))\n"
        "real_read_text = Path.read_text\n"
        "real_replace = os.replace\n"
        "orig_persist = SafeModeCoordinator._persist\n"
        "pend_reads = {'n': 0}\n"
        "def maybe_deny_read(self, *a, **kw):\n"
        "    if fault_kind == 'deny_second_read' and self.name == 'stop_pending.json':\n"
        "        pend_reads['n'] += 1\n"
        "        if pend_reads['n'] == 2:\n"
        "            raise PermissionError(13, 'second stop_pending read denied')\n"
        "    return real_read_text(self, *a, **kw)\n"
        "def maybe_deny_replace(src, dst, *a, **kw):\n"
        "    if fault_kind == 'deny_replace' and Path(dst).name == 'stop_pending.json':\n"
        "        raise PermissionError(13, 'stop_pending replace denied')\n"
        "    return real_replace(src, dst, *a, **kw)\n"
        "def crash_after_g2(self, state):\n"
        "    res = orig_persist(self, state)\n"
        "    if state.get('generation') == 2:\n"
        "        os._exit(99)\n"
        "    return res\n"
        "with patch.object(Path, 'read_text', maybe_deny_read), patch('os.replace', maybe_deny_replace), patch.object(SafeModeCoordinator, '_persist', crash_after_g2):\n"
        "    d.post('/api/stop', headers=USER_HDR)\n"
    )
    return subprocess.run(
        [sys.executable, "-u", "-B", "-c", script, str(state_dir), fault_kind, _REPO_ROOT],
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_r25_late_pending_read_or_write_failure_before_g2_crash_accepts_g2_and_blocks_g1(tmp_path: Path):
    real_read_text = Path.read_text

    def _deny_health(self, *a, **kw):
        if self.name == "stop_health.json":
            raise PermissionError(13, "health read denied")
        return real_read_text(self, *a, **kw)

    def _deny_sm(self, *a, **kw):
        if self.name == "v4_safe_mode.json":
            raise PermissionError(13, "sm read denied")
        return real_read_text(self, *a, **kw)

    # Variant A: late second stop_pending.json read denial before G2 persist + subprocess exit.
    _, da, _, _, sda = _make_app_and_clients(tmp_path, "r25_deny_second_read")
    assert da.post("/api/stop", headers=USER_HDR).status_code == 200
    uka = _load_or_make_user_key(sda)
    ga1 = uka.sign_grant({"op": "exit_safe_mode", "generation": 1})
    with patch.object(Path, "read_text", _deny_health):
        assert da.post("/api/stop", headers=USER_HDR).status_code == 503
    pa = _run_pending_fault_crash(sda, "deny_second_read")
    assert pa.returncode == 99, (pa.returncode, pa.stdout, pa.stderr)
    ga2 = uka.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, da2 = _rebuild_clients(sda)
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": ga1}).status_code == 403
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": ga2}).status_code == 200

    # Variant B: stop_pending.json os.replace failure before G2 persist + subprocess exit.
    _, db, _, _, sdb = _make_app_and_clients(tmp_path, "r25_deny_replace")
    assert db.post("/api/stop", headers=USER_HDR).status_code == 200
    ukb = _load_or_make_user_key(sdb)
    gb1 = ukb.sign_grant({"op": "exit_safe_mode", "generation": 1})
    with patch.object(Path, "read_text", _deny_health):
        assert db.post("/api/stop", headers=USER_HDR).status_code == 503
    pb = _run_pending_fault_crash(sdb, "deny_replace")
    assert pb.returncode == 99, (pb.returncode, pb.stdout, pb.stderr)
    gb2 = ukb.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, db2 = _rebuild_clients(sdb)
    assert db2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb1}).status_code == 403
    assert db2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb2}).status_code == 200

    # Variant C: subsequent Harmonia STOP with safe-mode read denied after Variant A crash still blocks G2.
    _, dc, _, _, sdc = _make_app_and_clients(tmp_path, "r25_subsequent_ng")
    assert dc.post("/api/stop", headers=USER_HDR).status_code == 200
    ukc = _load_or_make_user_key(sdc)
    with patch.object(Path, "read_text", _deny_health):
        assert dc.post("/api/stop", headers=USER_HDR).status_code == 503
    pc = _run_pending_fault_crash(sdc, "deny_second_read")
    assert pc.returncode == 99, (pc.returncode, pc.stdout, pc.stderr)
    gc2 = ukc.sign_grant({"op": "exit_safe_mode", "generation": 2})
    with patch.object(Path, "read_text", _deny_sm):
        _, d_ng = _rebuild_clients(sdc)
        assert d_ng.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"}).status_code == 503
    _, dc2 = _rebuild_clients(sdc)
    assert dc2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gc2}).status_code == 403
    assert dc2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r25_lingering_harmonia_pending_marker_after_failed_g2_marker_rewrite_blocks_g2_on_later_sm_unreadable_stop(tmp_path: Path):
    real_read_text = Path.read_text
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r25_lingering_harmonia")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200

    def _deny_sm(self, *a, **kw):
        if self.name == "v4_safe_mode.json":
            raise PermissionError(13, "sm read denied")
        return real_read_text(self, *a, **kw)

    with patch.object(Path, "read_text", _deny_sm):
        assert desktop.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"}).status_code == 503
    assert json.loads((state_dir / "stop_pending.json").read_text(encoding="utf-8"))["reason"] == "harmonia_stop"

    proc = _run_pending_fault_crash(state_dir, "deny_second_read")
    assert proc.returncode == 99, (proc.returncode, proc.stdout, proc.stderr)
    assert json.loads((state_dir / "stop_pending.json").read_text(encoding="utf-8"))["reason"] == "harmonia_stop"

    uk = _load_or_make_user_key(state_dir)
    g2 = uk.sign_grant({"op": "exit_safe_mode", "generation": 2})
    with patch.object(Path, "read_text", _deny_sm):
        _, d_ng = _rebuild_clients(state_dir)
        assert d_ng.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"}).status_code == 503

    _, d2 = _rebuild_clients(state_dir)
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g2}).status_code == 403
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r25_malformed_safe_mode_acks_sup_ids_fails_closed(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r25_bad_sm_acks")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    uk = _load_or_make_user_key(state_dir)
    g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})

    sm_path = state_dir / "v4_safe_mode.json"
    sh_path = state_dir / "stop_health.json"
    base_sm = json.loads(sm_path.read_text(encoding="utf-8"))
    bad_vals = (
        "abc",
        [None],
        [""],
        [False],
        ["ZZZZ"],
        ["a" * 65],
        [f"{i:016x}" for i in range(33)],
    )
    for bad in bad_vals:
        sm_path.write_text(json.dumps({**base_sm, "acks_sup_ids": bad}), encoding="utf-8")
        sh_path.write_text(json.dumps({"incomplete": False, "errors": [], "stage_errors": {}, "generation_floor": 1}), encoding="utf-8")
        _, d_bad = _rebuild_clients(state_dir)
        assert d_bad.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403, bad
        assert d_bad.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200, bad

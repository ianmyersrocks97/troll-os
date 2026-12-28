"""Round 24 regressions: atomic entry_token commit proof preventing post-persist grant stranding after transient safe-mode read denial, plus malformed entry_token rejection."""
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


def _run_crash_subprocess(state_dir: Path, mode: str) -> subprocess.CompletedProcess[str]:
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
        "mode = sys.argv[2]\n"
        "app = create_app(sd, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)\n"
        "d = TestClient(app, raise_server_exceptions=True, client=('127.0.0.1', 50123))\n"
        "real_read_text = Path.read_text\n"
        "orig_persist = SafeModeCoordinator._persist\n"
        "sm_reads = {'n': 0}\n"
        "def deny_first(self, *a, **kw):\n"
        "    if self.name == 'v4_safe_mode.json':\n"
        "        sm_reads['n'] += 1\n"
        "        if sm_reads['n'] == 1:\n"
        "            raise PermissionError(13, 'transient sm read denied')\n"
        "    return real_read_text(self, *a, **kw)\n"
        "def crash_persist(self, state):\n"
        "    if state.get('generation') == 2 and mode == 'before_persist':\n"
        "        os._exit(99)\n"
        "    res = orig_persist(self, state)\n"
        "    if state.get('generation') == 2 and mode == 'after_persist':\n"
        "        os._exit(99)\n"
        "    return res\n"
        "with patch.object(Path, 'read_text', deny_first), patch.object(SafeModeCoordinator, '_persist', crash_persist):\n"
        "    d.post('/api/stop', headers=USER_HDR)\n"
    )
    return subprocess.run(
        [sys.executable, "-u", "-B", "-c", script, str(state_dir), mode, _REPO_ROOT],
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_r24_interrupted_fresh_stop_after_transient_sm_read_denial_accepts_g2_and_blocks_g1(tmp_path: Path):
    real_read_text = Path.read_text

    # Variant A: failed global STOP with unreadable safe mode, then retry crashes immediately after gen-2 persist.
    _, da, _, _, sda = _make_app_and_clients(tmp_path, "r24_after_failed_stop")
    assert da.post("/api/stop", headers=USER_HDR).status_code == 200
    uka = _load_or_make_user_key(sda)
    ga1 = uka.sign_grant({"op": "exit_safe_mode", "generation": 1})
    with patch.object(
        Path,
        "read_text",
        lambda self, *a, **kw: (_ for _ in ()).throw(PermissionError(13, "sm denied"))
        if self.name == "v4_safe_mode.json"
        else real_read_text(self, *a, **kw),
    ):
        assert da.post("/api/stop", headers=USER_HDR).status_code == 503
    pa = _run_crash_subprocess(sda, "after_persist")
    assert pa.returncode == 99, (pa.returncode, pa.stdout, pa.stderr)
    ga2 = uka.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, da2 = _rebuild_clients(sda)
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": ga1}).status_code == 403
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": ga2}).status_code == 200

    # Variant B: missing stop_health.json, then retry crashes immediately after gen-2 persist.
    _, db, _, _, sdb = _make_app_and_clients(tmp_path, "r24_missing_health")
    assert db.post("/api/stop", headers=USER_HDR).status_code == 200
    ukb = _load_or_make_user_key(sdb)
    gb1 = ukb.sign_grant({"op": "exit_safe_mode", "generation": 1})
    (sdb / "stop_health.json").unlink()
    pb = _run_crash_subprocess(sdb, "after_persist")
    assert pb.returncode == 99, (pb.returncode, pb.stdout, pb.stderr)
    gb2 = ukb.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, db2 = _rebuild_clients(sdb)
    assert db2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb1}).status_code == 403
    assert db2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb2}).status_code == 200

    # Variant C (negative control): crash BEFORE gen-2 persists leaves mismatched entry_token and blocks G1.
    _, dc, _, _, sdc = _make_app_and_clients(tmp_path, "r24_before_persist")
    assert dc.post("/api/stop", headers=USER_HDR).status_code == 200
    ukc = _load_or_make_user_key(sdc)
    gc1 = ukc.sign_grant({"op": "exit_safe_mode", "generation": 1})
    with patch.object(
        Path,
        "read_text",
        lambda self, *a, **kw: (_ for _ in ()).throw(PermissionError(13, "sm denied"))
        if self.name == "v4_safe_mode.json"
        else real_read_text(self, *a, **kw),
    ):
        assert dc.post("/api/stop", headers=USER_HDR).status_code == 503
    pc = _run_crash_subprocess(sdc, "before_persist")
    assert pc.returncode == 99, (pc.returncode, pc.stdout, pc.stderr)
    assert json.loads((sdc / "v4_safe_mode.json").read_text(encoding="utf-8"))["generation"] == 1
    _, dc2 = _rebuild_clients(sdc)
    assert dc2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gc1}).status_code == 403
    assert dc2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r24_malformed_entry_token_fails_closed(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r24_bad_entry_token")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    uk = _load_or_make_user_key(state_dir)
    g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})

    sm_path = state_dir / "v4_safe_mode.json"
    sp_path = state_dir / "stop_pending.json"
    sh_path = state_dir / "stop_health.json"
    base_sm = json.loads(sm_path.read_text(encoding="utf-8"))

    for bad_val in (123, True, "ZZZZ", "a" * 65, ""):
        sm_path.write_text(json.dumps({**base_sm, "entry_token": bad_val}), encoding="utf-8")
        sh_path.write_text(json.dumps({"incomplete": False, "errors": [], "stage_errors": {}, "generation_floor": 1}), encoding="utf-8")
        if sp_path.exists():
            sp_path.unlink()
        _, d_bad = _rebuild_clients(state_dir)
        assert d_bad.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403, bad_val
        assert d_bad.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200, bad_val

    for bad_val in (123, True, "ZZZZ", "a" * 65):
        sm_path.write_text(json.dumps(base_sm), encoding="utf-8")
        sh_path.write_text(json.dumps({"incomplete": False, "errors": [], "stage_errors": {}, "generation_floor": 1}), encoding="utf-8")
        sp_path.write_text(json.dumps({"pending": True, "reason": "global_stop", "entry_token": bad_val}), encoding="utf-8")
        _, d_bad = _rebuild_clients(state_dir)
        assert d_bad.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403, bad_val
        assert d_bad.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200, bad_val

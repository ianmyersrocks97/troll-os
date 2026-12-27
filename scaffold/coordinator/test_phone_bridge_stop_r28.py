"""Round 28 regressions: preserve newer barge-in metadata during concurrent global STOP completion and persist supersession to stop_health.json on marker write/read failure."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.coordinator.test_phone_bridge import HIVE_TOKEN, USER_HDR, USER_TOKEN, _make_app_and_clients
from scaffold.v4_governance.safe_mode import SafeModeCoordinator
from scaffold.v4_governance.trust_ladder import generate_host_key, load_host_key


_REPO_ROOT = str(Path(__file__).resolve().parents[2])


def _rebuild_clients(state_dir: Path):
    app = create_app(state_dir, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)
    return app, TestClient(app, raise_server_exceptions=True, client=("127.0.0.1", 50123))


def _load_or_make_user_key(state_dir: Path):
    kp = state_dir / "v4_keys" / "user_ed25519.key"
    kp.parent.mkdir(exist_ok=True)
    return load_host_key(kp) if kp.exists() else generate_host_key(kp)


def test_r28_concurrent_barge_in_during_global_stop_preserves_rev0_sup_id_on_crash_and_malformed_body(tmp_path: Path):
    # Variant A: subprocess os._exit(99) after global STOP completes while held barge-in has recorded a rev-0 sup_id.
    _, desktop_a, _, _, sda = _make_app_and_clients(tmp_path, "r28_conc_crash")
    assert desktop_a.post("/api/stop", headers=USER_HDR).status_code == 200

    script_a = (
        "import asyncio, json, os, sys, threading, time\n"
        "from pathlib import Path\n"
        "from unittest.mock import patch\n"
        "import httpx\n"
        "from fastapi.testclient import TestClient\n"
        "sys.path.insert(0, sys.argv[2])\n"
        "from scaffold.coordinator.server import create_app\n"
        "from scaffold.coordinator.test_phone_bridge import HIVE_TOKEN, USER_HDR, USER_TOKEN\n"
        "from scaffold.v4_governance.safe_mode import SafeModeCoordinator\n"
        "sd = Path(sys.argv[1])\n"
        "app = create_app(sd, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)\n"
        "d_stop = TestClient(app, raise_server_exceptions=True, client=('127.0.0.1', 50123))\n"
        "orig_persist = SafeModeCoordinator._persist\n"
        "real_read_text = Path.read_text\n"
        "g2_persisted = threading.Event()\n"
        "barge_marked = threading.Event()\n"
        "deny_sm = {'on': False}\n"
        "stop_box = {}\n"
        "def pause_after_g2(self, state):\n"
        "    res = orig_persist(self, state)\n"
        "    if state.get('generation') == 2 and not g2_persisted.is_set():\n"
        "        g2_persisted.set()\n"
        "        assert barge_marked.wait(timeout=10), 'timed out waiting for barge-in marker'\n"
        "    return res\n"
        "def maybe_deny_sm(self, *a, **kw):\n"
        "    if deny_sm['on'] and self.name == 'v4_safe_mode.json':\n"
        "        raise PermissionError(13, 'sm read denied')\n"
        "    return real_read_text(self, *a, **kw)\n"
        "def stop_worker():\n"
        "    try:\n"
        "        stop_box['resp'] = d_stop.post('/api/stop', headers=USER_HDR)\n"
        "    except BaseException as exc:\n"
        "        stop_box['err'] = exc\n"
        "        barge_marked.set()\n"
        "async def run():\n"
        "    release = asyncio.Event()\n"
        "    async def slow_body():\n"
        "        await release.wait()\n"
        "        yield b'{}'\n"
        "    t = threading.Thread(target=stop_worker, daemon=True)\n"
        "    t.start()\n"
        "    assert g2_persisted.wait(timeout=10), 'timed out waiting for G2 persist'\n"
        "    deny_sm['on'] = True\n"
        "    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1:8765') as ac:\n"
        "        task = asyncio.create_task(\n"
        "            ac.post('/api/voice/barge-in', headers={**USER_HDR, 'Content-Type': 'application/json'}, content=slow_body())\n"
        "        )\n"
        "        sp_path = sd / 'stop_pending.json'\n"
        "        seen = False\n"
        "        for _ in range(200):\n"
        "            if sp_path.exists():\n"
        "                try:\n"
        "                    doc = json.loads(real_read_text(sp_path, encoding='utf-8'))\n"
        "                except Exception:\n"
        "                    doc = {}\n"
        "                if doc.get('reason') == 'barge_in_stop' and doc.get('sup_rev', 0) == 0 and doc.get('supersede_active_grant') is True and doc.get('sup_id'):\n"
        "                    seen = True\n"
        "                    break\n"
        "            await asyncio.sleep(0.01)\n"
        "        assert seen, 'barge-in rev-0 marker not observed'\n"
        "        deny_sm['on'] = False\n"
        "        barge_marked.set()\n"
        "        t.join(timeout=15)\n"
        "        assert not t.is_alive(), 'stop worker hung'\n"
        "        assert 'err' not in stop_box, repr(stop_box.get('err'))\n"
        "        r = stop_box['resp']\n"
        "        assert r.status_code == 200 and r.json()['safe_mode']['generation'] == 2, r.text\n"
        "        os._exit(99)\n"
        "with patch.object(SafeModeCoordinator, '_persist', pause_after_g2), patch.object(Path, 'read_text', maybe_deny_sm):\n"
        "    asyncio.run(run())\n"
    )
    proc = subprocess.run(
        [sys.executable, "-u", "-B", "-c", script_a, str(sda), _REPO_ROOT],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 99, (proc.returncode, proc.stdout, proc.stderr)
    sm_a = json.loads((sda / "v4_safe_mode.json").read_text(encoding="utf-8"))
    sh_a = json.loads((sda / "stop_health.json").read_text(encoding="utf-8"))
    sp_a = json.loads((sda / "stop_pending.json").read_text(encoding="utf-8"))
    assert sh_a.get("sup_rev", 0) == 0 and sh_a.get("supersede_active_grant") is True and sh_a.get("sup_id"), sh_a
    assert sp_a.get("sup_rev", 0) == 0 and sp_a.get("supersede_active_grant") is True and sp_a.get("sup_id"), sp_a
    assert sp_a["sup_id"] not in sm_a.get("acks_sup_ids", []), (sm_a, sp_a)
    uka = _load_or_make_user_key(sda)
    ga2 = uka.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, da2 = _rebuild_clients(sda)
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": ga2}).status_code == 403
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200

    # Variant B: malformed barge-in body (400) instead of process exit preserves rev-0 sup_id after global STOP returns 200.
    app_b, desktop_b, _, _, sdb = _make_app_and_clients(tmp_path, "r28_conc_bad")
    assert desktop_b.post("/api/stop", headers=USER_HDR).status_code == 200
    d_stop_b = TestClient(app_b, raise_server_exceptions=True, client=("127.0.0.1", 50123))
    orig_persist = SafeModeCoordinator._persist
    real_read_text = Path.read_text
    g2_persisted = threading.Event()
    barge_done = threading.Event()
    deny_sm = {"on": False}
    stop_box: dict[str, object] = {}

    def _pause_after_g2(self, state):
        res = orig_persist(self, state)
        if state.get("generation") == 2 and not g2_persisted.is_set():
            g2_persisted.set()
            assert barge_done.wait(timeout=10), "timed out waiting for malformed barge-in"
        return res

    def _maybe_deny_sm(self, *a, **kw):
        if deny_sm["on"] and self.name == "v4_safe_mode.json":
            raise PermissionError(13, "sm read denied")
        return real_read_text(self, *a, **kw)

    def _stop_worker():
        try:
            stop_box["resp"] = d_stop_b.post("/api/stop", headers=USER_HDR)
        except BaseException as exc:
            stop_box["err"] = exc
            barge_done.set()

    with patch.object(SafeModeCoordinator, "_persist", _pause_after_g2), patch.object(Path, "read_text", _maybe_deny_sm):
        t = threading.Thread(target=_stop_worker, daemon=True)
        t.start()
        assert g2_persisted.wait(timeout=10), "timed out waiting for G2 persist"
        deny_sm["on"] = True
        r_bad = desktop_b.post("/api/voice/barge-in", headers={**USER_HDR, "Content-Type": "application/json"}, content=b"{bad")
        assert r_bad.status_code == 400, r_bad.text
        deny_sm["on"] = False
        barge_done.set()
        t.join(timeout=15)
    assert not t.is_alive() and "err" not in stop_box, stop_box
    rb = stop_box["resp"]
    assert rb.status_code == 200 and rb.json()["safe_mode"]["generation"] == 2, rb.text
    sm_b = json.loads((sdb / "v4_safe_mode.json").read_text(encoding="utf-8"))
    sh_b = json.loads((sdb / "stop_health.json").read_text(encoding="utf-8"))
    sp_b = json.loads((sdb / "stop_pending.json").read_text(encoding="utf-8"))
    assert sh_b.get("sup_rev", 0) == 0 and sh_b.get("supersede_active_grant") is True and sh_b.get("sup_id"), sh_b
    assert sp_b.get("sup_rev", 0) == 0 and sp_b.get("supersede_active_grant") is True and sp_b.get("sup_id"), sp_b
    assert sp_b["sup_id"] not in sm_b.get("acks_sup_ids", []), (sm_b, sp_b)
    ukb = _load_or_make_user_key(sdb)
    gb2 = ukb.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, db2 = _rebuild_clients(sdb)
    assert db2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb2}).status_code == 403
    assert db2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r28_post_lock_barge_in_marker_read_denial_and_crash_preserves_supersession_in_health(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r28_post_lock_read_err")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200

    script = (
        "import asyncio, os, sys\n"
        "from pathlib import Path\n"
        "from unittest.mock import patch\n"
        "import httpx\n"
        "sys.path.insert(0, sys.argv[2])\n"
        "from scaffold.coordinator.server import create_app\n"
        "from scaffold.coordinator.test_phone_bridge import HIVE_TOKEN, USER_HDR, USER_TOKEN\n"
        "from scaffold.voice.barge_in import VoiceSessionController\n"
        "sd = Path(sys.argv[1])\n"
        "app = create_app(sd, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)\n"
        "orig_barge = VoiceSessionController.barge_in_stop\n"
        "real_read_text = Path.read_text\n"
        "armed = {'on': False}\n"
        "pend_reads = {'n': 0}\n"
        "def maybe_deny_read(self, *a, **kw):\n"
        "    if armed['on'] and self.name == 'stop_pending.json':\n"
        "        pend_reads['n'] += 1\n"
        "        if pend_reads['n'] == 2:\n"
        "            raise PermissionError(13, 'second stop_pending read denied')\n"
        "    return real_read_text(self, *a, **kw)\n"
        "def maybe_crash(self, *a, **kw):\n"
        "    if armed['on']:\n"
        "        os._exit(99)\n"
        "    return orig_barge(self, *a, **kw)\n"
        "async def run():\n"
        "    release = asyncio.Event()\n"
        "    async def slow_body():\n"
        "        await release.wait()\n"
        "        yield b'{}'\n"
        "    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1:8765') as ac:\n"
        "        task = asyncio.create_task(\n"
        "            ac.post('/api/voice/barge-in', headers={**USER_HDR, 'Content-Type': 'application/json'}, content=slow_body())\n"
        "        )\n"
        "        for _ in range(100):\n"
        "            if (sd / 'stop_pending.json').exists():\n"
        "                break\n"
        "            await asyncio.sleep(0.01)\n"
        "        assert (sd / 'stop_pending.json').exists()\n"
        "        r_stop = await ac.post('/api/stop', headers=USER_HDR)\n"
        "        assert r_stop.status_code == 200 and r_stop.json()['safe_mode']['generation'] == 2, r_stop.text\n"
        "        assert (sd / 'stop_pending.json').exists()\n"
        "        armed['on'] = True\n"
        "        release.set()\n"
        "        await task\n"
        "with patch.object(Path, 'read_text', maybe_deny_read), patch.object(VoiceSessionController, 'barge_in_stop', maybe_crash):\n"
        "    asyncio.run(run())\n"
    )
    proc = subprocess.run(
        [sys.executable, "-u", "-B", "-c", script, str(state_dir), _REPO_ROOT],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 99, (proc.returncode, proc.stdout, proc.stderr)
    sh = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
    assert sh.get("sup_rev") == 5 and sh.get("superseded_generation") == 2 and sh.get("incomplete") is True, sh

    uk = _load_or_make_user_key(state_dir)
    g2 = uk.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, d2 = _rebuild_clients(state_dir)
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g2}).status_code == 403
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r28_harmonia_marker_write_failure_before_crash_persists_supersession_to_health(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r28_harmonia_write_err")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200

    script = (
        "import builtins, os, sys\n"
        "from pathlib import Path\n"
        "from unittest.mock import patch\n"
        "from fastapi.testclient import TestClient\n"
        "sys.path.insert(0, sys.argv[2])\n"
        "from scaffold.coordinator.server import create_app\n"
        "from scaffold.coordinator.test_phone_bridge import HIVE_TOKEN, USER_HDR, USER_TOKEN\n"
        "from scaffold.harmonia.membrane import Membrane\n"
        "sd = Path(sys.argv[1])\n"
        "app = create_app(sd, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)\n"
        "d = TestClient(app, raise_server_exceptions=True, client=('127.0.0.1', 50123))\n"
        "real_replace = os.replace\n"
        "real_open = builtins.open\n"
        "def deny_replace(src, dst, *a, **kw):\n"
        "    if Path(dst).name == 'stop_pending.json':\n"
        "        raise PermissionError(13, 'stop_pending replace denied')\n"
        "    return real_replace(src, dst, *a, **kw)\n"
        "def deny_open(file, *a, **kw):\n"
        "    eff_mode = a[0] if a else kw.get('mode', 'r')\n"
        "    if not isinstance(file, int) and Path(file).name == 'stop_pending.json' and isinstance(eff_mode, str) and any(c in eff_mode for c in ('w', 'a', 'x', '+')):\n"
        "        raise PermissionError(13, 'stop_pending open write denied')\n"
        "    return real_open(file, *a, **kw)\n"
        "def crash_override(self, *a, **kw):\n"
        "    os._exit(99)\n"
        "with patch('os.replace', deny_replace), patch('builtins.open', deny_open), patch.object(Membrane, 'override', crash_override):\n"
        "    d.post('/api/harmonia/override', headers=USER_HDR, json={'kind': 'stop'})\n"
    )
    proc = subprocess.run(
        [sys.executable, "-u", "-B", "-c", script, str(state_dir), _REPO_ROOT],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 99, (proc.returncode, proc.stdout, proc.stderr)
    sh = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
    assert sh.get("sup_rev") == 3 and sh.get("superseded_generation") == 1 and sh.get("incomplete") is True, sh

    uk = _load_or_make_user_key(state_dir)
    g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})
    _, d2 = _rebuild_clients(state_dir)
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r29_combined_g2_unreadable_sm_and_barge_in_health_fallback_preserves_barge_sup_id(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r29_combined_fallback")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200

    script = (
        "import asyncio, json, os, sys, threading\n"
        "from pathlib import Path\n"
        "from unittest.mock import patch\n"
        "import httpx\n"
        "from fastapi.testclient import TestClient\n"
        "sys.path.insert(0, sys.argv[2])\n"
        "from scaffold.coordinator.server import create_app\n"
        "from scaffold.coordinator.test_phone_bridge import HIVE_TOKEN, USER_HDR, USER_TOKEN\n"
        "from scaffold.v4_governance.safe_mode import SafeModeCoordinator\n"
        "sd = Path(sys.argv[1])\n"
        "app = create_app(sd, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)\n"
        "d_stop = TestClient(app, raise_server_exceptions=True, client=('127.0.0.1', 50123))\n"
        "orig_persist = SafeModeCoordinator._persist\n"
        "real_read_text = Path.read_text\n"
        "g2_persisted = threading.Event()\n"
        "barge_marked = threading.Event()\n"
        "sm_phase = {'mode': 'g2_first'}\n"
        "pend_reads = {'armed': False, 'n': 0}\n"
        "stop_box = {}\n"
        "def pause_after_g2(self, state):\n"
        "    res = orig_persist(self, state)\n"
        "    if state.get('generation') == 2 and not g2_persisted.is_set():\n"
        "        g2_persisted.set()\n"
        "        assert barge_marked.wait(timeout=10), 'timed out waiting for barge-in fallback'\n"
        "    return res\n"
        "def maybe_deny_read(self, *a, **kw):\n"
        "    if self.name == 'v4_safe_mode.json':\n"
        "        if sm_phase['mode'] == 'g2_first':\n"
        "            sm_phase['mode'] = 'off'\n"
        "            raise PermissionError(13, 'g2 first sm read denied')\n"
        "        if sm_phase['mode'] == 'barge':\n"
        "            raise PermissionError(13, 'barge sm read denied')\n"
        "    if pend_reads['armed'] and self.name == 'stop_pending.json':\n"
        "        pend_reads['n'] += 1\n"
        "        if pend_reads['n'] == 2:\n"
        "            raise PermissionError(13, 'barge second pending read denied')\n"
        "    return real_read_text(self, *a, **kw)\n"
        "def stop_worker():\n"
        "    try:\n"
        "        stop_box['resp'] = d_stop.post('/api/stop', headers=USER_HDR)\n"
        "    except BaseException as exc:\n"
        "        stop_box['err'] = exc\n"
        "        barge_marked.set()\n"
        "async def run():\n"
        "    release = asyncio.Event()\n"
        "    async def slow_body():\n"
        "        await release.wait()\n"
        "        yield b'{}'\n"
        "    t = threading.Thread(target=stop_worker, daemon=True)\n"
        "    t.start()\n"
        "    assert g2_persisted.wait(timeout=10), 'timed out waiting for G2 persist'\n"
        "    sp_doc = json.loads(real_read_text(sd / 'stop_pending.json', encoding='utf-8'))\n"
        "    s_g2 = sp_doc.get('sup_id', '')\n"
        "    assert sp_doc.get('sup_rev', 0) == 0 and sp_doc.get('supersede_active_grant') is True and s_g2, sp_doc\n"
        "    sm_phase['mode'] = 'barge'\n"
        "    pend_reads['armed'] = True\n"
        "    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1:8765') as ac:\n"
        "        task = asyncio.create_task(\n"
        "            ac.post('/api/voice/barge-in', headers={**USER_HDR, 'Content-Type': 'application/json'}, content=slow_body())\n"
        "        )\n"
        "        sh_path = sd / 'stop_health.json'\n"
        "        seen = False\n"
        "        for _ in range(200):\n"
        "            if sh_path.exists():\n"
        "                try:\n"
        "                    doc = json.loads(real_read_text(sh_path, encoding='utf-8'))\n"
        "                except Exception:\n"
        "                    doc = {}\n"
        "                if doc.get('sup_rev', 0) == 0 and doc.get('supersede_active_grant') is True and doc.get('sup_id') and doc.get('sup_id') != s_g2:\n"
        "                    seen = True\n"
        "                    break\n"
        "            await asyncio.sleep(0.01)\n"
        "        assert seen, 'barge-in fallback rev-0 sup_id not observed in stop_health.json'\n"
        "        sm_phase['mode'] = 'off'\n"
        "        pend_reads['armed'] = False\n"
        "        barge_marked.set()\n"
        "        t.join(timeout=15)\n"
        "        assert not t.is_alive(), 'stop worker hung'\n"
        "        assert 'err' not in stop_box, repr(stop_box.get('err'))\n"
        "        r = stop_box['resp']\n"
        "        assert r.status_code == 200 and r.json()['safe_mode']['generation'] == 2, r.text\n"
        "        os._exit(99)\n"
        "with patch.object(SafeModeCoordinator, '_persist', pause_after_g2), patch.object(Path, 'read_text', maybe_deny_read):\n"
        "    asyncio.run(run())\n"
    )
    proc = subprocess.run(
        [sys.executable, "-u", "-B", "-c", script, str(state_dir), _REPO_ROOT],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 99, (proc.returncode, proc.stdout, proc.stderr)
    sm = json.loads((state_dir / "v4_safe_mode.json").read_text(encoding="utf-8"))
    sh = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
    assert sm["generation"] == 2 and sm.get("acks_sup_ids"), sm
    assert sh.get("sup_rev", 0) == 0 and sh.get("supersede_active_grant") is True and sh.get("sup_id"), sh
    assert sh["sup_id"] not in sm["acks_sup_ids"], (sm, sh)

    uk = _load_or_make_user_key(state_dir)
    g2 = uk.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, d2 = _rebuild_clients(state_dir)
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g2}).status_code == 403
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200

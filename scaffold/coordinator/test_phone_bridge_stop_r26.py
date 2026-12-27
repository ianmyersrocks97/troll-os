"""Round 26 regressions: fresh rev-0 sup_id minting whenever v4_safe_mode.json is unreadable, even when stop_pending.json is absent."""
from __future__ import annotations

import asyncio
import builtins
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import httpx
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
    s_post = sh_post_crash.get("sup_id", "")
    assert s_post and s_post in sm_doc.get("acks_sup_ids", []), (sm_doc, sh_post_crash)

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
    assert sh_after.get("sup_id") and sh_after["sup_id"] != s_post and sh_after["sup_id"] not in sm_doc.get("acks_sup_ids", []), (s_post, sm_doc, sh_after)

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


def test_r26_concurrent_global_stop_during_held_barge_in_keeps_pending_marker_until_barge_in_completes(tmp_path: Path):
    async def _run_case(app, state_dir: Path, payload: bytes, expected_barge_status: int, expect_pending_after: bool):
        release = asyncio.Event()

        async def _slow_body():
            await release.wait()
            yield payload

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8765") as ac:
            task = asyncio.create_task(
                ac.post("/api/voice/barge-in", headers={**USER_HDR, "Content-Type": "application/json"}, content=_slow_body())
            )
            for _ in range(50):
                if (state_dir / "stop_pending.json").exists():
                    break
                await asyncio.sleep(0.01)
            assert (state_dir / "stop_pending.json").exists()

            r_stop = await ac.post("/api/stop", headers=USER_HDR)
            assert r_stop.status_code == 200 and r_stop.json()["safe_mode"]["generation"] == 2, r_stop.text
            assert (state_dir / "stop_pending.json").exists()

            release.set()
            r_bi = await task
            assert r_bi.status_code == expected_barge_status, r_bi.text
            assert (state_dir / "stop_pending.json").exists() is expect_pending_after

    # Variant A: clean held barge-in completion clears stop_pending.json only after barge-in finishes, and blocks G2.
    app_a, desktop_a, _, _, sda = _make_app_and_clients(tmp_path, "r26_concurrent_clean")
    assert desktop_a.post("/api/stop", headers=USER_HDR).status_code == 200
    asyncio.run(_run_case(app_a, sda, b"{}", 200, False))
    uka = _load_or_make_user_key(sda)
    ga2 = uka.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, da2 = _rebuild_clients(sda)
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": ga2}).status_code == 403
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200

    # Variant B: malformed held barge-in leaves stop_pending.json on disk across restart.
    app_b, desktop_b, _, _, sdb = _make_app_and_clients(tmp_path, "r26_concurrent_bad")
    assert desktop_b.post("/api/stop", headers=USER_HDR).status_code == 200
    asyncio.run(_run_case(app_b, sdb, b"{bad", 400, True))
    _, db2 = _rebuild_clients(sdb)
    assert (sdb / "stop_pending.json").exists()
    assert db2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r26_held_barge_in_resuming_after_g2_and_crashing_mid_stop_blocks_g2(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r26_barge_mid_crash")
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
        "armed = {'on': False}\n"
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
        "        for _ in range(50):\n"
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
        "with patch.object(VoiceSessionController, 'barge_in_stop', maybe_crash):\n"
        "    asyncio.run(run())\n"
    )
    proc = subprocess.run(
        [sys.executable, "-u", "-B", "-c", script, str(state_dir), _REPO_ROOT],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 99, (proc.returncode, proc.stdout, proc.stderr)
    pend_path = state_dir / "stop_pending.json"
    assert pend_path.exists()
    sp = json.loads(pend_path.read_text(encoding="utf-8"))
    assert sp.get("reason") == "barge_in_stop", sp
    assert sp.get("sup_rev") == 5 and sp.get("superseded_generation") == 2, sp

    uk = _load_or_make_user_key(state_dir)
    g2 = uk.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, d2 = _rebuild_clients(state_dir)
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g2}).status_code == 403
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200

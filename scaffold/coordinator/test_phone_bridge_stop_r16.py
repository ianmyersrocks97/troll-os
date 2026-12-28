"""Round 16 regressions: held barge-in vs clear-stop, non-global STOP grant supersession, transient health/pending read denials, pending-only drain preservation, and generation ceiling recovery."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.coordinator.test_phone_bridge import (
    HIVE_TOKEN,
    USER_HDR,
    USER_TOKEN,
    _make_app_and_clients,
    _new_device_key,
    _pair_device,
    _sign_headers,
)
from scaffold.v4_governance.safe_mode import MAX_GENERATION, SafeModeCoordinator
from scaffold.v4_governance.trust_ladder import generate_host_key, load_host_key


def _rebuild_clients(state_dir: Path, *, raise_server_exceptions: bool = True):
    app = create_app(state_dir, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)
    return app, TestClient(app, raise_server_exceptions=raise_server_exceptions, client=("127.0.0.1", 50123))


def _load_or_make_user_key(state_dir: Path):
    kp = state_dir / "v4_keys" / "user_ed25519.key"
    kp.parent.mkdir(exist_ok=True)
    return load_host_key(kp) if kp.exists() else generate_host_key(kp)


def _seed_pending_only_drain(tmp_path: Path, name: str):
    real_replace = os.replace
    orig_enter = SafeModeCoordinator.enter_safe_mode

    def _deny_both(src, dst):
        if Path(dst).name in ("v4_safe_mode.json", "stop_health.json"):
            raise PermissionError("denied")
        return real_replace(src, dst)

    def _seed(self, **kw):
        self.register_lease("lease16", on_drain=lambda: 1 / 0)
        return orig_enter(self, **kw)

    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, name)
    with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed), patch("os.replace", _deny_both):
        r = desktop.post("/api/stop", headers=USER_HDR)
    assert r.status_code == 503 and any("lease16" in e for e in r.json()["errors"]), r.text
    assert "lease16" in (state_dir / "stop_pending.json").read_text(encoding="utf-8")
    return state_dir


def test_r16_held_barge_in_blocks_clear_stop_and_keeps_phone_blocked(tmp_path: Path):
    app, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r16_held_barge")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r16b")

    async def _run():
        release = asyncio.Event()
        cmd = json.dumps({"text": "Must stay blocked during barge-in", "idempotency_key": "r16-bi-1"}).encode()

        async def _slow_body():
            await release.wait()
            yield b"{}"

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8765") as ac:
            task = asyncio.create_task(
                ac.post("/api/voice/barge-in", headers={**USER_HDR, "Content-Type": "application/json"}, content=_slow_body())
            )
            for _ in range(50):
                if (state_dir / "stop_pending.json").exists():
                    break
                await asyncio.sleep(0.01)
            assert (state_dir / "stop_pending.json").exists()

            r_clr = await ac.post("/api/system/clear-stop", headers=USER_HDR, json={})
            assert r_clr.status_code == 409 and r_clr.json()["error_code"] == "stop_intervened", r_clr.text

            r_cmd = await ac.post(
                "/api/v4/phone/command",
                content=cmd,
                headers=_sign_headers(signer, "p-r16b", "POST", "/api/v4/phone/command", cmd, nonce="r16-bi1"),
            )
            assert r_cmd.status_code == 409 and r_cmd.json()["error_code"] == "incomplete_stop", r_cmd.text

            release.set()
            r_bi = await task
            assert r_bi.status_code == 200, r_bi.text

            r_clr2 = await ac.post("/api/system/clear-stop", headers=USER_HDR, json={})
            assert r_clr2.status_code == 200, r_clr2.text
            r_cmd2 = await ac.post(
                "/api/v4/phone/command",
                content=cmd,
                headers=_sign_headers(signer, "p-r16b", "POST", "/api/v4/phone/command", cmd, nonce="r16-bi2"),
            )
            assert r_cmd2.status_code == 200, r_cmd2.text

    asyncio.run(_run())


def test_r16_non_global_stops_supersede_active_grant_across_restart(tmp_path: Path):
    cases = [
        ("harmonia", "/api/harmonia/override", {"kind": "stop"}),
        ("voice", "/api/voice/command", {"text": "stop", "from_voice": False}),
        ("barge_in", "/api/voice/barge-in", {}),
    ]
    for label, path, payload in cases:
        _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, f"r16_sup_{label}")
        rs = desktop.post("/api/stop", headers=USER_HDR)
        assert rs.status_code == 200 and rs.json()["safe_mode"]["generation"] == 1, rs.text
        uk = _load_or_make_user_key(state_dir)
        g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})

        rn = desktop.post(path, headers=USER_HDR, json=payload)
        assert rn.status_code == 200, (label, rn.text)

        _, d2 = _rebuild_clients(state_dir)
        r_replay = d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1})
        assert r_replay.status_code == 403, (label, r_replay.text)
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r16_transient_health_read_denial_blocks_consumed_grant_replay(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r16_health_deny")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    uk = _load_or_make_user_key(state_dir)
    g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 200
    (state_dir / "v4_safe_mode.json").unlink()

    real_read_text = Path.read_text

    def _deny_health_read(self, *a, **kw):
        if self.name == "stop_health.json":
            raise PermissionError("health read denied")
        return real_read_text(self, *a, **kw)

    # Part A: transient startup-only read denial -> next STOP live-reads generation_floor: 1 and allocates >= 2.
    with patch.object(Path, "read_text", _deny_health_read):
        _, d2 = _rebuild_clients(state_dir)
    rs = d2.post("/api/stop", headers=USER_HDR)
    assert rs.status_code == 200 and rs.json()["safe_mode"]["generation"] >= 2, rs.text
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403

    # Part B: persistent read denial during STOP fails closed (503) without minting generation 1.
    _, db, _, _, sdb = _make_app_and_clients(tmp_path, "r16_health_deny_persist")
    assert db.post("/api/stop", headers=USER_HDR).status_code == 200
    ukb = _load_or_make_user_key(sdb)
    gb1 = ukb.sign_grant({"op": "exit_safe_mode", "generation": 1})
    assert db.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb1}).status_code == 200
    (sdb / "v4_safe_mode.json").unlink()
    with patch.object(Path, "read_text", _deny_health_read):
        _, db2 = _rebuild_clients(sdb)
        rs_fail = db2.post("/api/stop", headers=USER_HDR)
    assert rs_fail.status_code == 503 and rs_fail.json()["error_code"] == "incomplete_stop", rs_fail.text
    assert not (sdb / "v4_safe_mode.json").exists()
    assert json.loads((sdb / "stop_health.json").read_text(encoding="utf-8"))["generation_floor"] == 1


def test_r16_pending_only_drains_survive_unreadable_stop_and_harmonia_stop(tmp_path: Path):
    real_read_text = Path.read_text

    def _deny_pending_read(self, *a, **kw):
        if self.name == "stop_pending.json":
            raise PermissionError("pending read denied")
        return real_read_text(self, *a, **kw)

    # Part A: unreadable stop_pending.json during global STOP must not be overwritten.
    sa = _seed_pending_only_drain(tmp_path, "r16_pend_global")
    _, da = _rebuild_clients(sa)
    with patch.object(Path, "read_text", _deny_pending_read):
        rs_a = da.post("/api/stop", headers=USER_HDR)
    assert rs_a.status_code == 503, rs_a.text
    assert "lease16" in (sa / "stop_pending.json").read_text(encoding="utf-8")
    rs_a2 = da.post("/api/stop", headers=USER_HDR)
    assert rs_a2.status_code == 503 and any("safe_mode_drain[lease16]:" in e for e in rs_a2.json()["errors"]), rs_a2.text

    # Part B: transient startup denial followed by Harmonia STOP must preserve pending-only drain and marker.
    sb = _seed_pending_only_drain(tmp_path, "r16_pend_harmonia")
    with patch.object(Path, "read_text", _deny_pending_read):
        _, db = _rebuild_clients(sb)
    rh = db.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"})
    assert rh.status_code == 503 and any("safe_mode_drain[lease16]:" in e for e in rh.json()["errors"]), rh.text
    assert (sb / "stop_pending.json").exists()
    _, db2 = _rebuild_clients(sb)
    rs_b = db2.post("/api/stop", headers=USER_HDR)
    assert rs_b.status_code == 503 and any("safe_mode_drain[lease16]:" in e for e in rs_b.json()["errors"]), rs_b.text


def test_r16_transient_pending_denial_during_clear_stop_refuses_stale_superseded_grant(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r16_clear_stale")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    uk = _load_or_make_user_key(state_dir)
    g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})

    real_replace = os.replace

    def _deny_both(src, dst):
        if Path(dst).name in ("v4_safe_mode.json", "stop_health.json"):
            raise PermissionError("denied")
        return real_replace(src, dst)

    with patch("os.replace", _deny_both):
        assert desktop.post("/api/stop", headers=USER_HDR).status_code == 503
    assert json.loads((state_dir / "stop_pending.json").read_text(encoding="utf-8")).get("superseded_generation") == 1
    assert not json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8")).get("superseded_generation")

    _, d2 = _rebuild_clients(state_dir)
    real_read_text = Path.read_text
    calls = {"n": 0}

    def _deny_first_pending(self, *a, **kw):
        if self.name == "stop_pending.json":
            calls["n"] += 1
            if calls["n"] == 1:
                raise PermissionError("transient pending denial")
        return real_read_text(self, *a, **kw)

    with patch.object(Path, "read_text", _deny_first_pending):
        rc = d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1})
    assert rc.status_code == 503 and rc.json()["error_code"] == "incomplete_stop", rc.text
    assert calls["n"] >= 1

    rc2 = d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1})
    assert rc2.status_code == 403, rc2.text
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r16_generation_ceiling_2_pow_60_recovers_across_repeated_cycles(tmp_path: Path):
    for label, ceiling in (("exact_2_60", MAX_GENERATION), ("below_2_60", MAX_GENERATION - 1)):
        _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, f"r16_ceil_{label}")
        (state_dir / "v4_safe_mode.json").write_text(
            json.dumps({
                "active": True,
                "generation": ceiling,
                "night_jobs_paused": True,
                "drain_errors": [],
            }),
            encoding="utf-8",
        )
        _, d2 = _rebuild_clients(state_dir, raise_server_exceptions=False)
        if ceiling == MAX_GENERATION:
            assert d2.get("/api/v4/safe-mode", headers=USER_HDR).status_code == 503
        assert d2.post("/api/stop", headers=USER_HDR).status_code == 503
        rc0 = d2.post("/api/system/clear-stop", headers=USER_HDR, json={})
        assert rc0.status_code == 200, (label, rc0.text)

        rs1 = d2.post("/api/stop", headers=USER_HDR)
        assert rs1.status_code == 200, (label, rs1.text)
        g1 = rs1.json()["safe_mode"]["generation"]
        assert 0 < g1 < MAX_GENERATION, (label, g1)
        rc1 = d2.post("/api/system/clear-stop", headers=USER_HDR, json={})
        assert rc1.status_code == 200, (label, rc1.text)

        rs2 = d2.post("/api/stop", headers=USER_HDR)
        assert rs2.status_code == 200, (label, rs2.text)
        g2 = rs2.json()["safe_mode"]["generation"]
        assert g1 < g2 < MAX_GENERATION, (label, g1, g2)
        rc2 = d2.post("/api/system/clear-stop", headers=USER_HDR, json={})
        assert rc2.status_code == 200, (label, rc2.text)

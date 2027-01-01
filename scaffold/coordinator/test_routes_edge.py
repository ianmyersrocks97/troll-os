"""FastAPI integration tests for Phase 4 Edge/Voice/Wearable/LAN-Drop coordinator routes."""
from __future__ import annotations

import base64
import hashlib
import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from scaffold.coordinator.f17_http import F17Gates
from scaffold.coordinator.routes_edge import build_router
from scaffold.voice.lan_satellite import sign_satellite_frame


def _make_app(tmp_path: Path, *, stopped_box=None, offline_box=None, guest_box=None, actor_box=None, stop_calls=None):
    stopped_box = stopped_box if stopped_box is not None else [False]
    offline_box = offline_box if offline_box is not None else [False]
    guest_box = guest_box if guest_box is not None else [False]
    actor_box = actor_box if actor_box is not None else ["user"]
    stop_calls = stop_calls if stop_calls is not None else []

    gates = F17Gates()

    def _require_user(request, detail):
        from fastapi import HTTPException
        if actor_box[0] != "user":
            raise HTTPException(status_code=403, detail=detail)

    def _trigger_stop():
        stopped_box[0] = True
        stop_calls.append("stopped")
        return {"ok": True, "stop_latched": True}

    app = FastAPI()
    ctx = {
        "check_origin": lambda _req: None,
        "check_token": lambda _req: None,
        "require_user_actor": _require_user,
        "is_guest": lambda: guest_box[0],
        "is_stopped": lambda: stopped_box[0],
        "is_offline": lambda: offline_box[0],
        "trigger_stop": _trigger_stop,
        "f17_gates": gates,
        "active_profile_id": lambda: "owner_adult",
        "state_root": tmp_path,
    }
    app.include_router(build_router(ctx))
    return app, stopped_box, offline_box, guest_box, actor_box, stop_calls


def test_edge_status_auth_and_guest_isolation(tmp_path: Path):
    app, stopped, offline, guest, actor, _ = _make_app(tmp_path)
    client = TestClient(app)

    r = client.get("/api/edge/status")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["stopped"] is False
    assert body["offline_switch"] is False
    assert body["satellite_count"] == 0

    guest[0] = True
    assert client.get("/api/edge/status").status_code == 403
    guest[0] = False

    actor[0] = "hive"
    assert client.get("/api/edge/status").status_code == 403


def test_voice_satellite_pair_audio_and_punctuated_stop_latch(tmp_path: Path):
    app, stopped, offline, _guest, _actor, stop_calls = _make_app(tmp_path)
    client = TestClient(app, client=("192.168.1.40", 51234))

    secret = "sat-secret-1234567890"
    r_pair = client.post(
        "/api/edge/voice/pair",
        json={
            "satellite_id": "living-room-dot",
            "room_label": "Living Room",
            "secret": secret,
            "allowed_peer_ip": "192.168.1.40",
        },
    )
    assert r_pair.status_code == 200
    assert "secret" not in r_pair.text

    # Signed PCM frame works when online
    pcm = b"\x01\x02" * 64
    ts = time.time()
    nonce = "n-001"
    sig = sign_satellite_frame(
        satellite_id="living-room-dot",
        secret=secret,
        timestamp=ts,
        nonce=nonce,
        payload_bytes=pcm,
    )
    r_audio = client.post(
        "/api/edge/voice/audio",
        json={
            "satellite_id": "living-room-dot",
            "timestamp": ts,
            "nonce": nonce,
            "signature": sig,
            "pcm_b64": base64.b64encode(pcm).decode("ascii"),
        },
    )
    assert r_audio.status_code == 200
    assert r_audio.json()["ram_only"] is True
    assert r_audio.json()["pcm_bytes"] == len(pcm)

    # Offline switch pauses LAN satellite with 423
    offline[0] = True
    r_off = client.post(
        "/api/edge/voice/transcript",
        json={"satellite_id": "living-room-dot", "transcript": "open notes"},
    )
    assert r_off.status_code == 423
    offline[0] = False

    # Punctuated STT STOP triggers canonical global STOP latch!
    r_stop = client.post(
        "/api/edge/voice/transcript",
        json={"satellite_id": "living-room-dot", "transcript": "Trollie, stop!"},
    )
    assert r_stop.status_code == 200
    assert r_stop.json()["action"] == "latch_stop"
    assert r_stop.json()["stop_latched"] is True
    assert stopped[0] is True
    assert len(stop_calls) == 1

    # Non-STOP transcript is refused with 423 while STOP is latched
    r_blocked = client.post(
        "/api/edge/voice/transcript",
        json={"satellite_id": "living-room-dot", "transcript": "open notes"},
    )
    assert r_blocked.status_code == 423


def test_wearable_pair_turn_offline_and_voice_stop(tmp_path: Path):
    app, stopped, offline, _guest, _actor, stop_calls = _make_app(tmp_path)
    client = TestClient(app, client=("10.0.0.22", 52222))

    token = "wearable-token-abcdef123456"
    r_pair = client.post(
        "/api/edge/wearable/pair",
        json={
            "device_id": "glasses-1",
            "label": "Smart Glasses",
            "token": token,
            "allowed_peer_ip": "10.0.0.22",
            "camera_enabled": True,
            "mic_enabled": True,
        },
    )
    assert r_pair.status_code == 200
    assert token not in r_pair.text

    # Normal JPEG turn works
    fake_jpg = b"\xff\xd8\xff\xe0" + b"\x00" * 32
    r_turn = client.post(
        "/api/edge/wearable/turn",
        json={
            "device_id": "glasses-1",
            "token": token,
            "transcript": "what is on my desk",
            "image_b64": base64.b64encode(fake_jpg).decode("ascii"),
        },
    )
    assert r_turn.status_code == 200
    assert r_turn.json()["ephemeral_ram_only"] is True

    # Offline switch pauses LAN wearable (423)
    offline[0] = True
    r_off = client.post(
        "/api/edge/wearable/turn",
        json={"device_id": "glasses-1", "token": token, "transcript": "hello"},
    )
    assert r_off.status_code == 423
    offline[0] = False

    # Punctuated voice STOP kills sensors AND latches global STOP
    r_stop = client.post(
        "/api/edge/wearable/turn",
        json={"device_id": "glasses-1", "token": token, "transcript": "STOP!"},
    )
    assert r_stop.status_code == 200
    assert r_stop.json()["action"] == "latch_stop"
    assert r_stop.json()["sensors_killed"] is True
    assert stopped[0] is True
    assert len(stop_calls) == 1

    # Kill-sensors endpoint stays callable even while STOP is latched
    r_kill = client.post("/api/edge/wearable/kill-sensors")
    assert r_kill.status_code == 200
    assert r_kill.json()["ok"] is True


def test_lan_drop_configure_upload_guards_and_secret_scan(tmp_path: Path):
    app, stopped, offline, _guest, _actor, _ = _make_app(tmp_path)
    client = TestClient(app, client=("192.168.1.55", 53333))

    # Unconfigured fails closed (503)
    payload = b"hello safe note\n"
    sha = hashlib.sha256(payload).hexdigest()
    r_unconf = client.post(
        "/api/edge/lan-drop/upload",
        json={
            "token": "drop-token-1234567890",
            "filename": "note.txt",
            "payload_b64": base64.b64encode(payload).decode("ascii"),
            "expected_sha256": sha,
        },
    )
    assert r_unconf.status_code == 503

    # Configure per-profile receiver
    drop_token = "drop-token-1234567890"
    r_cfg = client.post(
        "/api/edge/lan-drop/configure",
        json={"pairing_token": drop_token, "max_bytes": 1024 * 1024},
    )
    assert r_cfg.status_code == 200
    assert drop_token not in r_cfg.text

    # Safe upload succeeds and lands under state_root/profiles/owner_adult/lan_drop_inbox
    r_up = client.post(
        "/api/edge/lan-drop/upload",
        json={
            "token": drop_token,
            "filename": "notes.txt",
            "payload_b64": base64.b64encode(payload).decode("ascii"),
            "expected_sha256": sha,
        },
    )
    assert r_up.status_code == 201
    data = r_up.json()
    assert data["secret_scanned"] is True
    assert data["secret_scan_truncated"] is False
    assert data["secret_warning"] is False
    assert Path(data["staged_path"]).is_file()

    # Forbidden executable refused (415)
    r_exe = client.post(
        "/api/edge/lan-drop/upload",
        json={
            "token": drop_token,
            "filename": "payload.exe",
            "payload_b64": base64.b64encode(payload).decode("ascii"),
            "expected_sha256": sha,
        },
    )
    assert r_exe.status_code == 415

    # Offline switch and STOP both block uploads with 423
    offline[0] = True
    r_off = client.post(
        "/api/edge/lan-drop/upload",
        json={
            "token": drop_token,
            "filename": "notes2.txt",
            "payload_b64": base64.b64encode(payload).decode("ascii"),
            "expected_sha256": sha,
        },
    )
    assert r_off.status_code == 423
    offline[0] = False

    stopped[0] = True
    r_stp = client.post(
        "/api/edge/lan-drop/upload",
        json={
            "token": drop_token,
            "filename": "notes3.txt",
            "payload_b64": base64.b64encode(payload).decode("ascii"),
            "expected_sha256": sha,
        },
    )
    assert r_stp.status_code == 423


def test_live_coordinator_create_app_mounts_edge_routes_with_real_middleware(tmp_path: Path):
    """Verify `/api/edge/*` runs inside the real `server.create_app()` with Origin, Bearer, HIVE-actor, and Cache-Control middleware."""
    from scaffold.coordinator import server as coord_server

    html = tmp_path / "dummy.html"
    html.write_text("<html></html>", encoding="utf-8")
    user_tok = "user-session-token-1234567890"
    hive_tok = "hive-worker-token-1234567890"
    app = coord_server.create_app(
        tmp_path / "coord_state",
        token=user_tok,
        hive_token=hive_tok,
        html_path=html,
        use_dbos=False,
    )
    user_headers = {"X-HG-Token": user_tok, "Origin": "http://127.0.0.1:8765"}
    hive_headers = {"X-HG-Token": hive_tok, "X-HG-Actor": "hive", "Origin": "http://127.0.0.1:8765"}

    with TestClient(app, client=("127.0.0.1", 54321)) as client:
        # Unauthenticated request is rejected by real coordinator middleware
        assert client.get("/api/edge/status").status_code == 401
        # HIVE worker actor is rejected by real require_user_actor
        assert client.get("/api/edge/status", headers=hive_headers).status_code == 403

        # Authenticated adult user gets live status with Cache-Control: no-store
        r_ok = client.get("/api/edge/status", headers=user_headers)
        assert r_ok.status_code == 200
        assert "no-store" in (r_ok.headers.get("cache-control") or "").lower()
        body = r_ok.json()
        assert body["ok"] is True
        assert body["satellite_count"] == 0

        # Pair satellite and verify punctuated voice STOP latches real coordinator STOP!
        r_pair = client.post(
            "/api/edge/voice/pair",
            headers=user_headers,
            json={
                "satellite_id": "office-dot",
                "room_label": "Office",
                "secret": "real-coord-secret-12345",
                "allowed_peer_ip": "127.0.0.1",
            },
        )
        assert r_pair.status_code == 200
        r_stop = client.post(
            "/api/edge/voice/transcript",
            headers=user_headers,
            json={"satellite_id": "office-dot", "transcript": "Stop."},
        )
        assert r_stop.status_code == 200
        assert r_stop.json()["action"] == "latch_stop"
        assert r_stop.json()["stop_latched"] is True

        # Live status now reports stopped=True and kill-sensors stays callable under STOP!
        assert client.get("/api/edge/status", headers=user_headers).json()["stopped"] is True
        r_kill = client.post("/api/edge/wearable/kill-sensors", headers=user_headers)
        assert r_kill.status_code == 200
        assert r_kill.json()["ok"] is True


def test_edge_routes_strict_booleans_pre_mutation_profile_check_and_incomplete_stop_503(tmp_path: Path):
    """P1/P2: string booleans rejected, stale profile never mutates state, incomplete STOP returns 503."""
    gates = F17Gates()
    app = FastAPI()
    ctx = {
        "check_origin": lambda _req: None,
        "check_token": lambda _req: None,
        "require_user_actor": lambda _req, _d: None,
        "is_guest": lambda: False,
        "is_stopped": lambda: False,
        "is_offline": lambda: False,
        "trigger_stop": lambda: {"ok": False, "stop_latched": True, "incomplete": True, "errors": ["drain_timeout"]},
        "f17_gates": gates,
        "active_profile_id": lambda: "owner_adult",
        "state_root": tmp_path,
    }
    app.include_router(build_router(ctx))
    client = TestClient(app, client=("192.168.1.40", 51234))

    # String "false" AND explicit JSON null for camera_enabled are both refused with 400!
    for bad_val in ("false", None):
        r_bad_bool = client.post(
            "/api/edge/wearable/pair",
            json={
                "device_id": "g-bool",
                "label": "Glasses",
                "token": "wearable-token-abcdef123456",
                "allowed_peer_ip": "192.168.1.40",
                "camera_enabled": bad_val,
            },
        )
        assert r_bad_bool.status_code == 400
    assert client.get("/api/edge/status").json()["wearable_count"] == 0

    # Pair satellite and verify incomplete coordinator STOP returns HTTP 503 (never 200!)
    assert client.post(
        "/api/edge/voice/pair",
        json={
            "satellite_id": "hall-dot",
            "room_label": "Hall",
            "secret": "sat-secret-1234567890",
            "allowed_peer_ip": "192.168.1.40",
        },
    ).status_code == 200
    r_inc = client.post(
        "/api/edge/voice/transcript",
        json={"satellite_id": "hall-dot", "transcript": "STOP!"},
    )
    assert r_inc.status_code == 503
    assert r_inc.json()["ok"] is False
    assert r_inc.json()["incomplete"] is True
    assert r_inc.json()["error_code"] == "incomplete_stop"

    # Pair wearable and verify incomplete STOP also returns HTTP 503
    assert client.post(
        "/api/edge/wearable/pair",
        json={
            "device_id": "g-inc",
            "label": "Glasses",
            "token": "wearable-token-abcdef123456",
            "allowed_peer_ip": "192.168.1.40",
            "camera_enabled": False,
            "mic_enabled": False,
        },
    ).status_code == 200
    r_w_inc = client.post(
        "/api/edge/wearable/turn",
        json={"device_id": "g-inc", "token": "wearable-token-abcdef123456", "transcript": "Stop."},
    )
    assert r_w_inc.status_code == 503
    assert r_w_inc.json()["incomplete"] is True

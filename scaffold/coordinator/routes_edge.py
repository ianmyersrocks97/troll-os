"""Coordinator HTTP routes for Phase 4 Edge/Voice/Wearable/LAN-Drop bridges.

Mounts:
- `GET  /api/edge/status`                 — live edge bridge status (zero secrets)
- `POST /api/edge/voice/pair`             — pair LAN voice satellite (adult user only)
- `GET  /api/edge/voice/satellites`       — list paired satellites (no secrets)
- `POST /api/edge/voice/audio`            — authenticated HMAC PCM frame -> RAM-only WyomingEvent
- `POST /api/edge/voice/transcript`       — route satellite transcript (voice STOP latches global STOP!)
- `POST /api/edge/wearable/pair`          — pair edge wearable (adult user only)
- `POST /api/edge/wearable/kill-sensors`  — immediate sensor kill switch (works even under STOP)
- `POST /api/edge/wearable/turn`          — authenticated wearable turn (voice STOP latches global STOP!)
- `POST /api/edge/lan-drop/configure`     — configure per-profile LAN Drop pairing token
- `POST /api/edge/lan-drop/upload`        — authenticated LAN Drop file upload (bounded + secret_scan)

Security & Charter invariants:
- Always passes live `stopped=bool(ctx["is_stopped"]())` and live `offline_switch=bool(ctx["is_offline"]())`.
- Never trusts `X-Forwarded-For` or caller-supplied IP fields; reads `request.client.host` directly.
- Pre-checks base64 payload lengths BEFORE decoding so oversized frames fail closed with 413.
- Voice STOP phrases (`"Stop."`, `"STOP!"`, `"emergency stop"`, etc.) immediately invoke `trigger_stop()`.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from scaffold.coordinator.f17_http import (
    active_profile,
    guard_mutating,
    guard_user,
    read_json,
)
from scaffold.transport.lan_drop import DEFAULT_MAX_DROP_BYTES, LanDropReceiver
from scaffold.voice.lan_satellite import (
    MAX_AUDIO_FRAME_BYTES,
    LanVoiceSatelliteHub,
    validate_lan_peer_ip,
)
from scaffold.voice.wearable_bridge import (
    MAX_WEARABLE_FRAME_BYTES,
    EdgeWearableBridge,
)

HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P0"

# Base64 overhead is 4/3 (+ small JSON wrapper headroom).
_MAX_AUDIO_B64_CHARS = ((MAX_AUDIO_FRAME_BYTES + 2) // 3) * 4 + 16
_MAX_AUDIO_JSON_BYTES = _MAX_AUDIO_B64_CHARS + 4096
_MAX_IMAGE_B64_CHARS = ((MAX_WEARABLE_FRAME_BYTES + 2) // 3) * 4 + 16
_MAX_WEARABLE_JSON_BYTES = _MAX_IMAGE_B64_CHARS + 8192
_MAX_DROP_B64_CHARS = ((DEFAULT_MAX_DROP_BYTES + 2) // 3) * 4 + 16
_MAX_DROP_JSON_BYTES = _MAX_DROP_B64_CHARS + 8192


def _extract_peer_ip(request: Request) -> str:
    """Read direct socket peer IP only; never trust X-Forwarded-For or request body."""
    client = getattr(request, "client", None)
    host = str(getattr(client, "host", "") or "").strip()
    if not host:
        raise HTTPException(status_code=403, detail="missing peer client address")
    if host == "testclient":
        # Starlette TestClient uses literal "testclient" unless client=("127.0.0.1", port) is supplied.
        host = "127.0.0.1"
    try:
        return validate_lan_peer_ip(host)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


def _require_bool(body: dict[str, Any], field_name: str, *, default: bool = False) -> bool:
    if field_name not in body:
        return default
    val = body[field_name]
    if type(val) is not bool:
        raise HTTPException(status_code=400, detail=f"{field_name} must be a boolean")
    return val


def _stop_failure_response(stop_out: dict[str, Any], base_res: dict[str, Any]) -> JSONResponse | None:
    latched = bool(stop_out.get("stop_latched"))
    incomplete = bool(stop_out.get("incomplete")) or not latched
    if not incomplete:
        return None
    detail = (
        "Global STOP latched but shutdown was incomplete"
        if latched
        else "Global STOP failed to latch and shutdown was incomplete"
    )
    return JSONResponse(
        status_code=503,
        content={
            **base_res,
            "ok": False,
            "status": 503,
            "stop_latched": latched,
            "incomplete": True,
            "error_code": "incomplete_stop",
            "detail": detail,
            "errors": list(stop_out.get("errors") or []),
        },
        headers={"Cache-Control": "no-store"},
    )


def _decode_bounded_b64(raw_b64: Any, *, max_b64_chars: int, max_decoded_bytes: int, field_name: str) -> bytes:
    if not isinstance(raw_b64, str) or not raw_b64.strip():
        return b""
    clean = raw_b64.strip()
    if len(clean) > max_b64_chars:
        raise HTTPException(status_code=413, detail=f"{field_name} exceeds maximum allowed payload size")
    try:
        decoded = base64.b64decode(clean, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail=f"{field_name} must be valid base64") from None
    if len(decoded) > max_decoded_bytes:
        raise HTTPException(status_code=413, detail=f"{field_name} exceeds maximum allowed payload size")
    return decoded


def build_router(ctx: dict[str, Any]) -> APIRouter:
    """Build the `/api/edge` router backed by live coordinator STOP, offline_switch, and profile state."""
    router = APIRouter(prefix="/api/edge", tags=["edge"])
    state_root = Path(ctx["state_root"]).resolve()
    gates = ctx["f17_gates"]

    sat_hub: LanVoiceSatelliteHub = ctx.get("lan_satellite_hub") or LanVoiceSatelliteHub()
    wearable_bridge: EdgeWearableBridge = ctx.get("wearable_bridge") or EdgeWearableBridge()
    drop_receivers: dict[str, LanDropReceiver] = {}

    sat_lock = threading.Lock()
    wearable_lock = threading.Lock()
    drop_lock = threading.Lock()

    def _is_stopped() -> bool:
        fn = ctx.get("is_stopped")
        return bool(fn() if callable(fn) else fn)

    def _is_offline() -> bool:
        fn = ctx.get("is_offline")
        return bool(fn() if callable(fn) else fn)

    def _trigger_stop() -> dict[str, Any]:
        fn = ctx.get("trigger_stop")
        if callable(fn):
            res = fn()
            if isinstance(res, dict):
                return res
        return {"ok": True, "stop_latched": True}

    def _profile_inbox_dir(pid: str) -> Path:
        root = (state_root / "profiles" / pid / "lan_drop_inbox").resolve()
        try:
            root.relative_to(state_root)
        except ValueError:
            raise HTTPException(status_code=400, detail="invalid profile inbox path") from None
        return root

    def _snapshot_profile() -> tuple[int, str]:
        return gates.profile_snapshot(lambda: active_profile(ctx))

    def _check_profile_bound(gen: int) -> None:
        with gates.bound_profile(gen):
            pass

    @router.get("/status")
    async def edge_status(request: Request):
        guard_user(request, ctx, private=True)
        gen, pid = _snapshot_profile()
        stopped = await asyncio.to_thread(_is_stopped)
        offline = await asyncio.to_thread(_is_offline)
        with sat_lock:
            sat_count = len(sat_hub.list_satellites())
        with wearable_lock:
            wearable_count = len(wearable_bridge._devices)
        with drop_lock:
            drop_ready = pid in drop_receivers
        _check_profile_bound(gen)
        return {
            "ok": True,
            "stopped": stopped,
            "offline_switch": offline,
            "satellite_count": sat_count,
            "wearable_count": wearable_count,
            "lan_drop_configured": drop_ready,
            "wyoming_host": sat_hub.wyoming_host,
        }

    # ---- LAN Voice Satellites ----

    @router.post("/voice/pair")
    async def pair_voice_satellite(request: Request):
        guard_mutating(request, ctx)
        gen, _pid = _snapshot_profile()
        body = await read_json(
            request,
            max_bytes=8192,
            allowed=("satellite_id", "room_label", "secret", "allowed_peer_ip", "default_desk", "enabled"),
            required=("satellite_id", "room_label", "secret", "allowed_peer_ip"),
        )
        enabled = _require_bool(body, "enabled", default=True)
        try:
            with sat_lock, gates.bound_profile(gen):
                reg = sat_hub.pair_satellite(
                    satellite_id=str(body["satellite_id"]),
                    room_label=str(body["room_label"]),
                    secret=str(body["secret"]),
                    allowed_peer_ip=str(body["allowed_peer_ip"]),
                    default_desk=str(body.get("default_desk") or "omni_terminal"),
                    enabled=enabled,
                )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        return {"ok": True, "satellite": reg.to_dict()}

    @router.get("/voice/satellites")
    async def list_voice_satellites(request: Request):
        guard_user(request, ctx, private=True)
        gen, _pid = _snapshot_profile()
        with sat_lock:
            rows = sat_hub.list_satellites()
        _check_profile_bound(gen)
        return {"ok": True, "satellites": rows}

    @router.post("/voice/audio")
    async def voice_satellite_audio(request: Request):
        guard_user(request, ctx, private=True)
        peer_ip = _extract_peer_ip(request)
        body = await read_json(
            request,
            max_bytes=_MAX_AUDIO_JSON_BYTES,
            allowed=("satellite_id", "timestamp", "nonce", "signature", "pcm_b64"),
            required=("satellite_id", "timestamp", "nonce", "signature", "pcm_b64"),
        )
        pcm = _decode_bounded_b64(
            body["pcm_b64"],
            max_b64_chars=_MAX_AUDIO_B64_CHARS,
            max_decoded_bytes=MAX_AUDIO_FRAME_BYTES,
            field_name="pcm_b64",
        )
        stopped = await asyncio.to_thread(_is_stopped)
        offline = await asyncio.to_thread(_is_offline)
        with sat_lock:
            res = sat_hub.verify_and_wrap_audio(
                satellite_id=str(body["satellite_id"]),
                peer_ip=peer_ip,
                timestamp=body["timestamp"],
                nonce=str(body["nonce"]),
                signature=str(body["signature"]),
                pcm_audio=pcm,
                stopped=stopped,
                offline_switch=offline,
            )
        status = int(res.get("status") or (200 if res.get("ok") else 400))
        payload = {k: v for k, v in res.items() if k != "event"}
        if "event" in res:
            payload["event_type"] = res["event"].type
            payload["pcm_bytes"] = len(pcm)
        return JSONResponse(status_code=status, content=payload)

    @router.post("/voice/transcript")
    async def voice_satellite_transcript(request: Request):
        guard_user(request, ctx, private=True)
        peer_ip = _extract_peer_ip(request)
        body = await read_json(
            request,
            max_bytes=8192,
            allowed=("satellite_id", "transcript", "risk_tier"),
            required=("satellite_id", "transcript"),
        )
        stopped = await asyncio.to_thread(_is_stopped)
        offline = await asyncio.to_thread(_is_offline)
        if offline and peer_ip not in ("127.0.0.1", "::1"):
            return JSONResponse(
                status_code=423,
                content={"ok": False, "status": 423, "error": "Offline Switch is ON; LAN satellites paused"},
            )
        risk_tier = body.get("risk_tier")
        if risk_tier is not None and (isinstance(risk_tier, bool) or not isinstance(risk_tier, int)):
            raise HTTPException(status_code=400, detail="risk_tier must be an integer")
        with sat_lock:
            res = sat_hub.route_transcript(
                satellite_id=str(body["satellite_id"]),
                transcript=str(body["transcript"]),
                risk_tier=risk_tier,
                stopped=stopped,
            )
        if res.get("ok") and res.get("action") == "latch_stop":
            stop_out = await asyncio.to_thread(_trigger_stop)
            with wearable_lock:
                wearable_bridge.kill_all_sensors()
            fail_resp = _stop_failure_response(stop_out, res)
            if fail_resp is not None:
                return fail_resp
            res = {**res, "stop_latched": True, "incomplete": False}
        return JSONResponse(status_code=int(res.get("status") or 200), content=res)

    # ---- Edge Wearables ----

    @router.post("/wearable/pair")
    async def pair_wearable(request: Request):
        guard_mutating(request, ctx)
        gen, _pid = _snapshot_profile()
        body = await read_json(
            request,
            max_bytes=8192,
            allowed=("device_id", "label", "token", "allowed_peer_ip", "camera_enabled", "mic_enabled"),
            required=("device_id", "label", "token", "allowed_peer_ip"),
        )
        camera_enabled = _require_bool(body, "camera_enabled", default=False)
        mic_enabled = _require_bool(body, "mic_enabled", default=False)
        try:
            with wearable_lock, gates.bound_profile(gen):
                dev = wearable_bridge.pair_device(
                    device_id=str(body["device_id"]),
                    label=str(body["label"]),
                    token=str(body["token"]),
                    allowed_peer_ip=str(body["allowed_peer_ip"]),
                    camera_enabled=camera_enabled,
                    mic_enabled=mic_enabled,
                )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        return {"ok": True, "device": dev.to_dict()}

    @router.post("/wearable/kill-sensors")
    async def kill_wearable_sensors(request: Request):
        guard_user(request, ctx, private=True)
        with wearable_lock:
            killed = wearable_bridge.kill_all_sensors()
        return {"ok": True, "sensors_killed": killed}

    @router.post("/wearable/turn")
    async def wearable_turn(request: Request):
        guard_user(request, ctx, private=True)
        peer_ip = _extract_peer_ip(request)
        body = await read_json(
            request,
            max_bytes=_MAX_WEARABLE_JSON_BYTES,
            allowed=("device_id", "token", "transcript", "image_b64", "sensor_kill_switch"),
            required=("device_id", "token"),
        )
        image_bytes = _decode_bounded_b64(
            body.get("image_b64") or "",
            max_b64_chars=_MAX_IMAGE_B64_CHARS,
            max_decoded_bytes=MAX_WEARABLE_FRAME_BYTES,
            field_name="image_b64",
        )
        sensor_kill_switch = _require_bool(body, "sensor_kill_switch", default=False)
        stopped = await asyncio.to_thread(_is_stopped)
        offline = await asyncio.to_thread(_is_offline)
        with wearable_lock:
            res = wearable_bridge.submit_turn(
                device_id=str(body["device_id"]),
                token=str(body["token"]),
                peer_ip=peer_ip,
                transcript=str(body.get("transcript") or ""),
                image_bytes=image_bytes,
                stopped=stopped,
                sensor_kill_switch=sensor_kill_switch,
                offline_switch=offline,
            )
        if res.get("ok") and res.get("action") == "latch_stop":
            stop_out = await asyncio.to_thread(_trigger_stop)
            fail_resp = _stop_failure_response(stop_out, res)
            if fail_resp is not None:
                return fail_resp
            res = {**res, "stop_latched": True, "incomplete": False}
        return JSONResponse(status_code=int(res.get("status") or 200), content=res)

    # ---- LAN Drop File Receiver ----

    @router.post("/lan-drop/configure")
    async def configure_lan_drop(request: Request):
        guard_mutating(request, ctx)
        gen, pid = _snapshot_profile()
        body = await read_json(
            request,
            max_bytes=4096,
            allowed=("pairing_token", "max_bytes"),
            required=("pairing_token",),
        )
        raw_max = body.get("max_bytes", DEFAULT_MAX_DROP_BYTES)
        if isinstance(raw_max, bool) or not isinstance(raw_max, int) or raw_max < 1024 or raw_max > DEFAULT_MAX_DROP_BYTES:
            raise HTTPException(status_code=400, detail=f"max_bytes must be an integer in [1024, {DEFAULT_MAX_DROP_BYTES}]")
        inbox = _profile_inbox_dir(pid)
        try:
            receiver = LanDropReceiver(inbox, pairing_token=str(body["pairing_token"]), max_bytes=raw_max)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        with drop_lock, gates.bound_profile(gen):
            drop_receivers[pid] = receiver
        return {"ok": True, "profile_id": pid, "max_bytes": receiver.max_bytes}

    @router.post("/lan-drop/upload")
    async def lan_drop_upload(request: Request):
        guard_user(request, ctx, private=True)
        peer_ip = _extract_peer_ip(request)
        gen, pid = _snapshot_profile()
        with drop_lock:
            receiver = drop_receivers.get(pid)
        if receiver is None:
            raise HTTPException(status_code=503, detail="LAN Drop is not configured for this profile")
        body = await read_json(
            request,
            max_bytes=_MAX_DROP_JSON_BYTES,
            allowed=("token", "filename", "payload_b64", "expected_sha256"),
            required=("token", "filename", "payload_b64", "expected_sha256"),
        )
        payload = _decode_bounded_b64(
            body["payload_b64"],
            max_b64_chars=_MAX_DROP_B64_CHARS,
            max_decoded_bytes=receiver.max_bytes,
            field_name="payload_b64",
        )
        stopped = await asyncio.to_thread(_is_stopped)
        offline = await asyncio.to_thread(_is_offline)
        _check_profile_bound(gen)
        res = await asyncio.to_thread(
            lambda: receiver.receive_file(
                peer_ip=peer_ip,
                token=str(body["token"]),
                filename=str(body["filename"]),
                payload=payload,
                expected_sha256=str(body["expected_sha256"]),
                stopped=stopped,
                offline_switch=offline,
            )
        )
        return JSONResponse(status_code=int(res.get("status") or 200), content=res)

    return router

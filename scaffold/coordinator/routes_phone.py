"""Paired Single-Genie phone companion HTTP router (`/api/v4/phone/*` + `/phone`).

Security & honesty invariants:
- Default bind remains loopback-only; opt-in private LAN/Tailscale is gated by OD14 `mesh_lan_gate`.
- Pairing start requires loopback user session (`X-HG-Token`); refuses guest mode and STOP latch.
- Pairing completion requires both an allowed peer IP (loopback, or private RFC1918/Tailscale/ULA
  when `lan_enabled=True`), an atomic single-use `pairing_secret`, and a valid Ed25519 signature.
- Subsequent off-PC requests authenticate strictly via Ed25519 `X-HG-Device-*` headers through
  `authorize_lan_mesh_request` (±60s window, nonce replay table, body SHA-256, revocation,
  model-server port blocking, private IP only, ignores `Tailscale-User-*` headers).
- Strict Single-Genie slot managed by `PhoneCompanionStore`. Always reports `hardware_tested: False`.
"""
from __future__ import annotations

import json
import math
import re
import secrets
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from scaffold.coordinator.phone_store import HARDWARE_NOTE_FALLBACK, PhoneCompanionStore

PHONE_ROUTE_PREFIX = "/api/v4/phone/"
PAIR_COMPLETE_PATH = "/api/v4/phone/pair/complete"
_MAX_TEXT_LEN = 480
_IDEMP_RE = re.compile(r"^[A-Za-z0-9._:-]{1,96}$")
_SAFE_SECRET_TTL_MAX_S = 300.0
_STOP_CMD_RE = re.compile(r"^\s*(?:stop|halt|emergency\s+stop)\s*[!.?]*\s*$", re.IGNORECASE)


def _effective_mesh_config(request: Request, ctx: dict[str, Any]) -> tuple[Any, int]:
    from scaffold.v4_runtime.mesh_lan_gate import MODEL_SERVER_PORTS, MeshLanConfig, load_mesh_lan_config
    try:
        cfg = load_mesh_lan_config(default_port=int(ctx.get("listen_port") or 8765))
    except (ValueError, PermissionError):
        cfg = MeshLanConfig(lan_enabled=bool(ctx.get("lan_enabled", False)), bind_host="127.0.0.1", port=8765)
    lan_enabled = bool(ctx.get("lan_enabled", False) or cfg.lan_enabled)
    req_port = request.url.port
    target_port = int(req_port) if req_port is not None else int(ctx.get("listen_port") or cfg.port)
    if target_port in MODEL_SERVER_PORTS:
        raise HTTPException(status_code=403, detail=f"OD14: refusing model-server port {target_port}")
    return MeshLanConfig(lan_enabled=lan_enabled, bind_host=cfg.bind_host, mdns_enabled=False, port=target_port), target_port


def _validate_pair_peer_ip(peer_ip: str, *, lan_enabled: bool) -> None:
    from scaffold.v4_runtime.mesh_lan_gate import validate_mesh_bind_host
    if not peer_ip:
        raise HTTPException(status_code=403, detail="OD14: missing peer IP")
    try:
        validate_mesh_bind_host(peer_ip, lan_enabled=lan_enabled)
    except (PermissionError, ValueError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def _request_path_with_query(request: Request) -> str:
    return f"{request.url.path}?{request.url.query}" if request.url.query else request.url.path


def verify_phone_request(request: Request, ctx: dict[str, Any], body_bytes: bytes) -> dict[str, Any]:
    """Authenticate `/api/v4/phone/*` via user loopback token OR paired Ed25519 signature headers."""
    from scaffold.v4_governance.trust_ladder import BadSignatureError
    from scaffold.v4_runtime.device_mesh import DeviceMeshError, DeviceRevokedError, PairingError, StopLatchedError
    from scaffold.v4_runtime.mesh_lan_gate import authorize_lan_mesh_request
    if request.url.path == PAIR_COMPLETE_PATH:
        request.state.actor = "pair_bootstrap"
        request.state.device_id = None
        return {"mode": "pair_bootstrap"}

    has_device_hdr = bool(request.headers.get("x-hg-device-id") and request.headers.get("x-hg-device-sig"))
    if has_device_hdr:
        cfg, target_port = _effective_mesh_config(request, ctx)
        peer_ip = request.client.host if request.client else ""
        try:
            ts_val = float(request.headers.get("x-hg-device-ts") or "")
        except ValueError as exc:
            raise HTTPException(status_code=401, detail="Invalid X-HG-Device-Ts") from exc
        if not math.isfinite(ts_val):
            raise HTTPException(status_code=401, detail="Invalid X-HG-Device-Ts")
        try:
            auth = authorize_lan_mesh_request(
                ctx["get_device_mesh"](),
                config=cfg,
                peer_ip=peer_ip,
                target_port=target_port,
                method=request.method,
                path=_request_path_with_query(request),
                body_bytes=body_bytes,
                device_id=request.headers.get("x-hg-device-id") or "",
                nonce=request.headers.get("x-hg-device-nonce") or "",
                ts=ts_val,
                signature_hex=request.headers.get("x-hg-device-sig") or "",
                body_sha256=request.headers.get("x-hg-body-sha256"),
                headers=dict(request.headers),
                stop_latched=False,
            )
        except (DeviceRevokedError, PermissionError, StopLatchedError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (PairingError, BadSignatureError) as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        except (ValueError, DeviceMeshError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        request.state.actor = "paired_device"
        request.state.device_id = auth["device_id"]
        return auth

    ctx["check_origin"](request)
    ctx["check_token"](request)
    if getattr(request.state, "actor", "hive") != "user":
        raise HTTPException(status_code=403, detail="M3: HIVE actor cannot use phone companion routes as user")
    if ctx["is_guest"]():
        raise HTTPException(status_code=403, detail="Guest mode cannot access phone companion")
    request.state.device_id = "pc_loopback"
    return {"mode": "loopback_user", "device_id": "pc_loopback"}


def _read_json_obj(raw: bytes) -> dict[str, Any]:
    try:
        body = json.loads(raw.decode("utf-8")) if raw else {}
    except Exception as exc:
        raise HTTPException(status_code=400, detail="invalid JSON body") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="body must be a JSON object")
    return body


def build_router(ctx: dict[str, Any]) -> APIRouter:
    router = APIRouter()
    store = PhoneCompanionStore(Path(ctx["state_root"]) / "phone_companion.sqlite")

    def _paired_count() -> int:
        try:
            snap = ctx["get_device_mesh"]().status()
            return sum(1 for d in (snap.get("devices") or []) if d.get("status") == "paired")
        except Exception:
            return 0

    def _resp(payload: dict[str, Any]) -> JSONResponse:
        return JSONResponse(content=payload, headers={"Cache-Control": "no-store, private"})

    @router.post("/api/v4/phone/pair/start")
    async def phone_pair_start(request: Request):
        if getattr(request.state, "actor", None) != "user":
            raise HTTPException(status_code=403, detail="Pairing must be started from the PC Coordinator user session")
        if ctx["is_guest"]():
            raise HTTPException(status_code=403, detail="Guest mode cannot start device pairing")
        if ctx["is_stopped"]():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before pairing")
        body = _read_json_obj(await request.body())
        device_name = str(body.get("device_name") or "Single-Genie Phone").strip()[:64] or "Single-Genie Phone"
        raw_ttl = body.get("ttl_s", 120.0)
        if isinstance(raw_ttl, bool) or not isinstance(raw_ttl, (int, float)) or not math.isfinite(float(raw_ttl)):
            raise HTTPException(status_code=400, detail="ttl_s must be a finite number")
        ttl_s = max(10.0, min(_SAFE_SECRET_TTL_MAX_S, float(raw_ttl)))
        ch = ctx["get_device_mesh"]().issue_pairing_challenge(
            device_name=device_name, device_role="phone_companion", ttl_s=ttl_s, actor="user", guest_mode=False
        )
        pairing_secret = secrets.token_urlsafe(24)
        store.store_pairing_secret(ch["challenge_id"], pairing_secret, ch["expires_at"])
        bundle = {
            "base_url": str(request.base_url).rstrip("/"),
            "challenge_id": ch["challenge_id"],
            "nonce": ch["nonce"],
            "expires_at": ch["expires_at"],
            "pairing_secret": pairing_secret,
        }
        return _resp({"ok": True, **bundle, "pairing_bundle": bundle, "hardware_tested": False, "hardware_note": HARDWARE_NOTE_FALLBACK})

    @router.post("/api/v4/phone/pair/complete")
    async def phone_pair_complete(request: Request):
        from scaffold.v4_governance.trust_ladder import BadSignatureError
        from scaffold.v4_runtime.device_mesh import DeviceMeshError, PairingError
        if ctx["is_stopped"]():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before completing pairing")
        cfg, _ = _effective_mesh_config(request, ctx)
        _validate_pair_peer_ip(request.client.host if request.client else "", lan_enabled=cfg.lan_enabled)
        body = _read_json_obj(await request.body())
        fields = [str(body.get(k) or "").strip() for k in ("challenge_id", "device_id", "pubkey_hex", "signature_hex", "pairing_secret")]
        if not all(fields):
            raise HTTPException(status_code=400, detail="challenge_id, device_id, pubkey_hex, signature_hex, and pairing_secret are required")
        challenge_id, device_id, pubkey_hex, signature_hex, pairing_secret = fields
        try:
            store.verify_and_consume_secret(challenge_id, pairing_secret)
            dev = ctx["get_device_mesh"]().confirm_pairing(
                challenge_id=challenge_id, device_id=device_id, pubkey_hex=pubkey_hex,
                signature_hex=signature_hex, actor="user", guest_mode=False,
            )
        except (PairingError, BadSignatureError, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, DeviceMeshError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return _resp({"ok": True, "device": dev, "hardware_tested": False, "hardware_note": HARDWARE_NOTE_FALLBACK})

    @router.get("/api/v4/phone/state")
    async def phone_state(request: Request):
        return _resp(store.state_snapshot(
            stop_latched=ctx["is_stopped"](), paired_devices_count=_paired_count(),
            device_id=getattr(request.state, "device_id", None),
        ))

    @router.post("/api/v4/phone/command")
    async def phone_command(request: Request):
        body = _read_json_obj(await request.body())
        text = str(body.get("text") or "").strip()
        if not text or len(text) > _MAX_TEXT_LEN:
            raise HTTPException(status_code=400, detail=f"text must be 1..{_MAX_TEXT_LEN} chars")
        idemp = str(body.get("idempotency_key") or "").strip()
        if not _IDEMP_RE.fullmatch(idemp):
            raise HTTPException(status_code=400, detail="idempotency_key must match [A-Za-z0-9._:-]{1,96}")
        dev_id = getattr(request.state, "device_id", None)
        if _STOP_CMD_RE.match(text):
            stopped = ctx["do_stop"]()
            store.stop_active()
            snap = store.state_snapshot(stop_latched=True, paired_devices_count=_paired_count(), device_id=dev_id)
            return _resp({**snap, "disposition": "stopped", "stop_result": stopped})
        if ctx["is_stopped"]():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before sending commands")
        task, disposition, qpos = store.enqueue_command(
            text=text, idempotency_key=idemp, device_id=dev_id, requires_approval=bool(body.get("requires_approval", False))
        )
        if disposition != "duplicate":
            ctx["publish_event"]({"type": "phone_task", "disposition": disposition, "task_id": task["task_id"], "tool_form": task["tool_form"], "state": task["state"]})
        snap = store.state_snapshot(stop_latched=False, paired_devices_count=_paired_count(), device_id=dev_id)
        return _resp({**snap, "disposition": disposition, "queue_position": qpos, "task": task})

    @router.post("/api/v4/phone/approve")
    async def phone_approve(request: Request):
        body = _read_json_obj(await request.body())
        task_id = str(body.get("task_id") or "").strip()
        decision = str(body.get("decision") or "").strip().lower()
        rev = body.get("revision")
        if not task_id or decision not in ("approve", "reject", "complete") or isinstance(rev, bool) or not isinstance(rev, int) or rev < 1:
            raise HTTPException(status_code=400, detail="task_id, decision ('approve'|'reject'|'complete'), and positive integer revision are required")
        if ctx["is_stopped"]() and decision == "approve":
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before approving")
        try:
            task = store.decide_task(task_id=task_id, decision=decision, revision=rev, summary=str(body.get("result_summary") or ""))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            msg = str(exc)
            raise HTTPException(status_code=409 if "stale revision" in msg or "already terminal" in msg else 400, detail=msg) from exc
        ctx["publish_event"]({"type": "phone_decision", "task_id": task_id, "decision": decision, "state": task["state"]})
        snap = store.state_snapshot(stop_latched=ctx["is_stopped"](), paired_devices_count=_paired_count(), device_id=getattr(request.state, "device_id", None))
        return _resp({**snap, "task": task, "checkpoint": {"job_id": task["task_id"], "effect_id": task["effect_id"], "revision": task["revision"], "state": task["state"], "result_digest": task["result_digest"]}})

    @router.get("/api/v4/phone/checkpoint/{job_id}")
    async def phone_checkpoint(job_id: str):
        task = store.get_task(job_id)
        if task is None:
            raise HTTPException(status_code=404, detail="unknown job_id")
        return _resp({
            "ok": True, "job_id": task["task_id"], "effect_id": task["effect_id"],
            "revision": task["revision"], "state": task["state"], "result_digest": task["result_digest"],
            "hardware_tested": False,
        })

    @router.post("/api/v4/phone/stop")
    async def phone_stop(request: Request):
        stopped = ctx["do_stop"]()
        stopped_count = store.stop_active()
        snap = store.state_snapshot(stop_latched=True, paired_devices_count=_paired_count(), device_id=getattr(request.state, "device_id", None))
        return _resp({**snap, "stopped_tasks_count": stopped_count, "stop_result": stopped})

    @router.get("/phone", response_class=HTMLResponse)
    async def serve_phone_ui(request: Request):
        page = Path(ctx["genesis_dir"]) / "PhoneGenie.local.html"
        return ctx["serve_page"](
            request, page, "/phone", "PhoneGenie.local.html not built",
            "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
            "font-src data:; img-src data: blob:; media-src data: blob:; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-src 'none'; object-src 'none'",
            re.compile(r'<meta http-equiv="Content-Security-Policy" content="[^"]*">'),
        )

    return router

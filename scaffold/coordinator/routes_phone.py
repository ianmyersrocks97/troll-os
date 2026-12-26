"""Paired Single-Genie phone companion HTTP routers (`/api/v4/phone/*` + `/phone`)."""
from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from scaffold.coordinator.phone_auth import (
    PAIR_COMPLETE_PATH,
    PHONE_ROUTE_PREFIX,
    check_command_firewall,
    read_bounded_body,
    sync_coordinator_task_create,
    sync_coordinator_task_update,
    trusted_mesh_and_port,
    validate_pair_peer_ip,
    verify_phone_request,
)
from scaffold.coordinator.phone_store import APPROVAL_HINT_RE, HARDWARE_NOTE_FALLBACK, PhoneCompanionStore

_MAX_TEXT_LEN = 480
_IDEMP_RE = re.compile(r"^[A-Za-z0-9._:-]{1,96}$")
_SAFE_SECRET_TTL_MAX_S = 300.0
_STOP_CMD_RE = re.compile(r"^\s*(?:stop|halt|emergency\s+stop)\s*[!.?]*\s*$", re.IGNORECASE)


def _read_json_obj(raw: bytes) -> dict[str, Any]:
    try:
        body = json.loads(raw.decode("utf-8")) if raw else {}
    except Exception as exc:
        raise HTTPException(status_code=400, detail="invalid JSON body") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="body must be a JSON object")
    return body


def _raw_body(request: Request) -> bytes:
    cached = getattr(request.state, "phone_raw_body", None)
    return cached if isinstance(cached, bytes) else b""


def build_routers(ctx: dict[str, Any]) -> tuple[APIRouter, APIRouter]:
    """Return `(companion_api_router, desktop_only_router)` sharing one encrypted phone store."""
    companion_router = APIRouter()
    desktop_router = APIRouter()
    store = PhoneCompanionStore(
        Path(ctx["state_root"]) / "phone_companion.sqlite",
        get_db_key_hex=ctx.get("get_vault_db_key_hex"),
    )
    last_stop_count = [0]

    def _phone_stop_hook() -> int:
        cnt = store.stop_active()
        last_stop_count[0] = cnt
        return cnt

    reg_hook = ctx.get("register_phone_stop_hook")
    if callable(reg_hook):
        reg_hook(_phone_stop_hook)

    def _paired_count() -> int:
        try:
            snap = ctx["get_device_mesh"]().status()
            return sum(1 for d in (snap.get("devices") or []) if d.get("status") == "paired")
        except Exception:
            return 0

    def _resp(payload: dict[str, Any]) -> JSONResponse:
        return JSONResponse(content=payload, headers={"Cache-Control": "no-store, private"})

    def _run_global_stop() -> tuple[dict[str, Any], int]:
        last_stop_count[0] = 0
        stopped = ctx["do_stop"]()
        if not callable(reg_hook):
            last_stop_count[0] = store.stop_active()
        return stopped, last_stop_count[0]

    @desktop_router.post("/api/v4/phone/pair/start")
    async def phone_pair_start(request: Request):
        if getattr(request.state, "actor", None) != "user":
            raise HTTPException(status_code=403, detail="Pairing must be started from the PC Coordinator user session")
        if ctx["is_guest"]():
            raise HTTPException(status_code=403, detail="Guest mode cannot start device pairing")
        if ctx["is_stopped"]():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before pairing")
        companion = ctx.get("companion_config")
        if companion is None:
            raise HTTPException(
                status_code=503,
                detail="Phone companion HTTPS listener is not configured; start Coordinator with --companion-host",
            )
        body = _read_json_obj(_raw_body(request))
        device_name = str(body.get("device_name") or "Single-Genie Phone").strip()[:64] or "Single-Genie Phone"
        raw_ttl = body.get("ttl_s", 120.0)
        if isinstance(raw_ttl, bool) or not isinstance(raw_ttl, (int, float)) or not math.isfinite(float(raw_ttl)):
            raise HTTPException(status_code=400, detail="ttl_s must be a finite number")
        ttl_s = max(10.0, min(_SAFE_SECRET_TTL_MAX_S, float(raw_ttl)))
        pairing_secret = secrets.token_urlsafe(24)
        secret_hash = hashlib.sha256(pairing_secret.encode("utf-8")).hexdigest()
        try:
            ch = ctx["get_device_mesh"]().issue_pairing_challenge(
                device_name=device_name,
                device_role="phone_companion",
                ttl_s=ttl_s,
                actor="user",
                guest_mode=bool(ctx["is_guest"]()),
                pairing_secret_hash=secret_hash,
            )
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"Pairing storage error: {type(exc).__name__}") from exc
        bundle = {
            "base_url": companion.base_url,
            "cert_sha256": companion.cert_sha256,
            "loopback_only": companion.loopback_only,
            "challenge_id": ch["challenge_id"],
            "nonce": ch["nonce"],
            "expires_at": ch["expires_at"],
            "pairing_secret": pairing_secret,
        }
        return _resp({
            "ok": True,
            **bundle,
            "pairing_bundle": bundle,
            "hardware_tested": False,
            "hardware_note": HARDWARE_NOTE_FALLBACK,
        })

    @companion_router.post("/api/v4/phone/pair/complete")
    async def phone_pair_complete(request: Request):
        from scaffold.v4_governance.trust_ladder import BadSignatureError
        from scaffold.v4_runtime.device_mesh import DeviceMeshError, PairingError

        if ctx["is_guest"]():
            raise HTTPException(status_code=403, detail="Guest mode cannot complete device pairing")
        if ctx["is_stopped"]():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before completing pairing")
        cfg, _ = trusted_mesh_and_port(request, ctx)
        validate_pair_peer_ip(request.client.host if request.client else "", lan_enabled=cfg.lan_enabled)
        body = _read_json_obj(_raw_body(request))
        fields = [str(body.get(k) or "").strip() for k in ("challenge_id", "device_id", "pubkey_hex", "signature_hex", "pairing_secret")]
        if not all(fields):
            raise HTTPException(status_code=400, detail="challenge_id, device_id, pubkey_hex, signature_hex, and pairing_secret are required")
        challenge_id, device_id, pubkey_hex, signature_hex, pairing_secret = fields
        try:
            dev = ctx["get_device_mesh"]().confirm_pairing(
                challenge_id=challenge_id,
                device_id=device_id,
                pubkey_hex=pubkey_hex,
                signature_hex=signature_hex,
                pairing_secret=pairing_secret,
                actor="user",
                guest_mode=bool(ctx["is_guest"]()),
            )
        except (PairingError, BadSignatureError, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, DeviceMeshError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"Pairing storage error: {type(exc).__name__}") from exc
        return _resp({"ok": True, "device": dev, "hardware_tested": False, "hardware_note": HARDWARE_NOTE_FALLBACK})

    @companion_router.get("/api/v4/phone/state")
    async def phone_state(request: Request):
        try:
            return _resp(store.state_snapshot(
                stop_latched=ctx["is_stopped"](),
                paired_devices_count=_paired_count(),
                device_id=getattr(request.state, "device_id", None),
            ))
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"Phone store error: {type(exc).__name__}") from exc

    @companion_router.post("/api/v4/phone/command")
    async def phone_command(request: Request):
        body = _read_json_obj(_raw_body(request))
        text = str(body.get("text") or "").strip()
        if not text or len(text) > _MAX_TEXT_LEN:
            raise HTTPException(status_code=400, detail=f"text must be 1..{_MAX_TEXT_LEN} chars")
        idemp = str(body.get("idempotency_key") or "").strip()
        if not _IDEMP_RE.fullmatch(idemp):
            raise HTTPException(status_code=400, detail="idempotency_key must match [A-Za-z0-9._:-]{1,96}")
        dev_id = getattr(request.state, "device_id", None)
        if _STOP_CMD_RE.match(text):
            stopped, stopped_count = _run_global_stop()
            snap = store.state_snapshot(stop_latched=True, paired_devices_count=_paired_count(), device_id=dev_id)
            return _resp({**snap, "disposition": "stopped", "stopped_tasks_count": stopped_count, "stop_result": stopped})
        if ctx["is_stopped"]():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before sending commands")
        needs_appr = bool(body.get("requires_approval", False) or APPROVAL_HINT_RE.search(text))
        check_command_firewall(ctx, text, needs_appr)
        try:
            task, disposition, qpos = store.enqueue_command(
                text=text, idempotency_key=idemp, device_id=dev_id, requires_approval=bool(body.get("requires_approval", False))
            )
            if disposition != "duplicate":
                coord_tid = sync_coordinator_task_create(ctx, task, dev_id)
                if coord_tid:
                    store.set_coordinator_task_id(task["task_id"], coord_tid)
                    task["coordinator_task_id"] = coord_tid
                ctx["publish_event"]({"type": "phone_task", "disposition": disposition, "task_id": task["task_id"], "tool_form": task["tool_form"], "state": task["state"], "coordinator_task_id": coord_tid})
            snap = store.state_snapshot(stop_latched=False, paired_devices_count=_paired_count(), device_id=dev_id)
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"Phone store error: {type(exc).__name__}") from exc
        return _resp({**snap, "disposition": disposition, "queue_position": qpos, "task": task})

    @companion_router.post("/api/v4/phone/approve")
    async def phone_approve(request: Request):
        body = _read_json_obj(_raw_body(request))
        task_id = str(body.get("task_id") or "").strip()
        decision = str(body.get("decision") or "").strip().lower()
        rev = body.get("revision")
        if not task_id or decision not in ("approve", "reject", "complete") or isinstance(rev, bool) or not isinstance(rev, int) or rev < 1:
            raise HTTPException(status_code=400, detail="task_id, decision ('approve'|'reject'|'complete'), and positive integer revision are required")
        stop_latched = bool(ctx["is_stopped"]())
        try:
            task = store.decide_task(
                task_id=task_id,
                decision=decision,
                revision=rev,
                summary=str(body.get("result_summary") or ""),
                stop_latched=stop_latched,
            )
            sync_coordinator_task_update(ctx, task, decision)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (PermissionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"Phone store error: {type(exc).__name__}") from exc
        ctx["publish_event"]({"type": "phone_decision", "task_id": task_id, "decision": decision, "state": task["state"]})
        snap = store.state_snapshot(stop_latched=stop_latched, paired_devices_count=_paired_count(), device_id=getattr(request.state, "device_id", None))
        return _resp({**snap, "task": task, "checkpoint": {"job_id": task["task_id"], "effect_id": task["effect_id"], "revision": task["revision"], "state": task["state"], "result_digest": task["result_digest"]}})

    @companion_router.post("/api/v4/phone/resume")
    async def phone_resume(request: Request):
        try:
            promoted = store.resume_queue(stop_latched=bool(ctx["is_stopped"]()))
            if promoted is not None:
                ctx["publish_event"]({"type": "phone_resume", "task_id": promoted["task_id"], "state": promoted["state"]})
            snap = store.state_snapshot(stop_latched=bool(ctx["is_stopped"]()), paired_devices_count=_paired_count(), device_id=getattr(request.state, "device_id", None))
        except PermissionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"Phone store error: {type(exc).__name__}") from exc
        return _resp({**snap, "promoted_task": promoted})

    @companion_router.get("/api/v4/phone/checkpoint/{job_id}")
    async def phone_checkpoint(job_id: str):
        try:
            task = store.get_task(job_id)
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"Phone store error: {type(exc).__name__}") from exc
        if task is None:
            raise HTTPException(status_code=404, detail="unknown job_id")
        return _resp({
            "ok": True,
            "job_id": task["task_id"],
            "effect_id": task["effect_id"],
            "revision": task["revision"],
            "state": task["state"],
            "result_digest": task["result_digest"],
            "coordinator_task_id": task["coordinator_task_id"],
            "hardware_tested": False,
        })

    @companion_router.post("/api/v4/phone/stop")
    async def phone_stop(request: Request):
        stopped, stopped_count = _run_global_stop()
        snap = store.state_snapshot(stop_latched=True, paired_devices_count=_paired_count(), device_id=getattr(request.state, "device_id", None))
        return _resp({**snap, "stopped_tasks_count": stopped_count, "stop_result": stopped})

    @desktop_router.get("/phone", response_class=HTMLResponse)
    async def serve_phone_ui(request: Request):
        page = Path(ctx["genesis_dir"]) / "PhoneGenie.local.html"
        return ctx["serve_page"](
            request, page, "/phone", "PhoneGenie.local.html not built",
            "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
            "font-src data:; img-src data: blob:; media-src data: blob:; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-src 'none'; object-src 'none'",
            re.compile(r'<meta http-equiv="Content-Security-Policy" content="[^"]*">'),
        )

    return companion_router, desktop_router


def create_companion_app(companion_router: APIRouter, phone_auth_ctx: dict[str, Any]) -> FastAPI:
    """Build a strictly isolated FastAPI app exposing ONLY `/api/v4/phone/*` device routes."""
    sub = FastAPI(title="HexGenieOS Phone Companion Listener", docs_url=None, redoc_url=None, openapi_url=None)

    @sub.middleware("http")
    async def companion_gate(request: Request, call_next):
        if request.url.path.startswith(PHONE_ROUTE_PREFIX):
            if request.url.path == "/api/v4/phone/pair/start":
                return JSONResponse(status_code=404, content={"detail": "Not Found"}, headers={"Cache-Control": "no-store, private"})
            try:
                raw_body = await read_bounded_body(request)
                verify_phone_request(request, phone_auth_ctx, raw_body, allow_user_token=False)
            except HTTPException as exc:
                return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers={"Cache-Control": "no-store, private"})
        else:
            return JSONResponse(status_code=404, content={"detail": "Not Found"}, headers={"Cache-Control": "no-store, private"})
        resp = await call_next(request)
        resp.headers.setdefault("Cache-Control", "no-store, private")
        return resp

    sub.include_router(companion_router)
    return sub


__all__ = ["PAIR_COMPLETE_PATH", "PHONE_ROUTE_PREFIX", "build_routers", "create_companion_app", "read_bounded_body", "verify_phone_request"]

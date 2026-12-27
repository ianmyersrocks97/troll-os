"""Paired Single-Genie phone companion HTTP routers (`/api/v4/phone/*` + `/phone`)."""
from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

from scaffold.coordinator.phone_auth import (
    PAIR_COMPLETE_PATH,
    PHONE_ROUTE_PREFIX,
    PhoneHttpError,
    confirm_firewall_approval,
    evaluate_command_firewall,
    read_bounded_body,
    reconcile_pending_tasks,
    safe_is_stopped,
    trusted_mesh_and_port,
    validate_pair_peer_ip,
    verify_phone_request,
)
from scaffold.coordinator.phone_store import APPROVAL_HINT_RE, HARDWARE_NOTE_FALLBACK, PhoneCompanionStore, is_db_error
from scaffold.coordinator.task_store import _clean_name

_MAX_TEXT_LEN = 480
_IDEMP_RE = re.compile(r"^[A-Za-z0-9._:-]{1,96}$")
_SAFE_SECRET_TTL_MAX_S = 300.0
_STOP_CMD_RE = re.compile(r"^\s*(?:stop|halt|emergency\s+stop)\s*[!.?]*\s*$", re.IGNORECASE)


def _read_json_obj(raw: bytes) -> dict[str, Any]:
    try:
        body = json.loads(raw.decode("utf-8")) if raw else {}
    except Exception as exc:
        raise PhoneHttpError(400, "invalid JSON body", "invalid_request") from exc
    if not isinstance(body, dict):
        raise PhoneHttpError(400, "body must be a JSON object", "invalid_request")
    return body


def _raw_body(request: Request) -> bytes:
    cached = getattr(request.state, "phone_raw_body", None)
    return cached if isinstance(cached, bytes) else b""


def _err_resp(exc: PhoneHttpError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"ok": False, "detail": exc.detail, "error_code": exc.error_code},
        headers={"Cache-Control": "no-store, private"},
    )


def _pair_err_code(exc: BaseException) -> str:
    return "pairing_expired" if "expired" in str(exc).lower() else "pairing_invalid"


def build_routers(ctx: dict[str, Any]) -> tuple[APIRouter, APIRouter]:
    """Return `(companion_api_router, desktop_only_router)` sharing `ctx['phone_store']`."""
    companion_router = APIRouter()
    desktop_router = APIRouter()
    store: PhoneCompanionStore = ctx.get("phone_store") or PhoneCompanionStore(
        Path(ctx["state_root"]) / "phone_companion.sqlite",
        get_db_key_hex=ctx.get("get_vault_db_key_hex"),
    )

    def _paired_count() -> int:
        try:
            snap = ctx["get_device_mesh"]().status()
            return sum(1 for d in (snap.get("devices") or []) if d.get("status") == "paired")
        except Exception:
            return 0

    def _resp(payload: dict[str, Any], status_code: int = 200) -> JSONResponse:
        return JSONResponse(status_code=status_code, content=payload, headers={"Cache-Control": "no-store, private"})

    def _attach_stop_health(snap: dict[str, Any]) -> dict[str, Any]:
        if "get_stop_health" in ctx:
            sh = ctx["get_stop_health"]() or {}
            if sh.get("incomplete"):
                snap["stop_incomplete"] = True
                snap["stop_errors"] = list(sh.get("errors") or [])
        return snap

    def _is_stop_incomplete() -> bool:
        return bool(("get_stop_health" in ctx) and (ctx["get_stop_health"]() or {}).get("incomplete"))

    def _stop_block_error(stop_latched: bool) -> PhoneHttpError:
        if stop_latched:
            return PhoneHttpError(409, "STOP is latched; clear stop before continuing", "stop_latched")
        return PhoneHttpError(409, "STOP shutdown was incomplete; retry STOP or clear stop on PC first", "incomplete_stop")

    def _run_global_stop(dev_id: str | None) -> JSONResponse:
        stopped = ctx["do_stop"]()
        ps = stopped.get("phone_stop") or {}
        if stopped.get("incomplete") or ps.get("incomplete"):
            errs = list(stopped.get("errors") or ps.get("errors") or [])
            latched = bool(stopped.get("stop_latched"))
            detail = "Global STOP latched but shutdown was incomplete" if latched else "Global STOP failed to latch and shutdown was incomplete"
            return _resp({
                "ok": False,
                "stop_latched": latched,
                "error_code": "incomplete_stop",
                "detail": detail,
                "errors": errs,
                "stop_result": stopped,
            }, status_code=503)
        try:
            snap = store.state_snapshot(stop_latched=True, paired_devices_count=_paired_count(), device_id=dev_id)
        except BaseException as exc:
            if is_db_error(exc):
                raise PhoneHttpError(503, f"Phone store error: {type(exc).__name__}", "storage_unavailable") from exc
            raise
        return _resp({
            **snap,
            "disposition": "stopped",
            "stopped_tasks_count": int(ps.get("stopped_tasks_count", 0)),
            "stop_result": stopped,
        })

    @desktop_router.post("/api/v4/phone/pair/start")
    async def phone_pair_start(request: Request):
        if getattr(request.state, "actor", None) != "user":
            raise PhoneHttpError(403, "Pairing must be started from the PC Coordinator user session", "device_role_forbidden")
        if ctx["is_guest"]():
            raise PhoneHttpError(403, "Guest mode cannot start device pairing", "guest_mode")
        stop_latched = safe_is_stopped(ctx)
        if stop_latched or _is_stop_incomplete():
            raise _stop_block_error(stop_latched)
        companion = ctx.get("companion_config")
        if companion is None:
            raise PhoneHttpError(
                503,
                "Phone companion HTTPS listener is not configured; start Coordinator with --companion-host",
                "companion_unconfigured",
            )
        body = _read_json_obj(_raw_body(request))
        device_name = str(body.get("device_name") or "Single-Genie Phone").strip()[:64] or "Single-Genie Phone"
        raw_ttl = body.get("ttl_s", 120.0)
        if isinstance(raw_ttl, bool) or not isinstance(raw_ttl, (int, float)) or not math.isfinite(float(raw_ttl)):
            raise PhoneHttpError(400, "ttl_s must be a finite number", "invalid_request")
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
        except BaseException as exc:
            if is_db_error(exc):
                raise PhoneHttpError(503, f"Pairing storage error: {type(exc).__name__}", "storage_unavailable") from exc
            raise
        bundle = {
            "base_url": companion.base_url,
            "cert_sha256": companion.cert_sha256,
            "loopback_only": companion.loopback_only,
            "challenge_id": ch["challenge_id"],
            "nonce": ch["nonce"],
            "expires_at": ch["expires_at"],
            "pairing_secret": pairing_secret,
        }
        return _resp({"ok": True, **bundle, "pairing_bundle": bundle, "hardware_tested": False, "hardware_note": HARDWARE_NOTE_FALLBACK})

    @companion_router.post("/api/v4/phone/pair/complete")
    async def phone_pair_complete(request: Request):
        from scaffold.v4_governance.trust_ladder import BadSignatureError
        from scaffold.v4_runtime.device_mesh import DeviceMeshError, PairingError

        if ctx["is_guest"]():
            raise PhoneHttpError(403, "Guest mode cannot complete device pairing", "guest_mode")
        stop_latched = safe_is_stopped(ctx)
        if stop_latched or _is_stop_incomplete():
            raise _stop_block_error(stop_latched)
        cfg, _ = trusted_mesh_and_port(request, ctx)
        validate_pair_peer_ip(request.client.host if request.client else "", lan_enabled=cfg.lan_enabled)
        body = _read_json_obj(_raw_body(request))
        fields = [str(body.get(k) or "").strip() for k in ("challenge_id", "device_id", "pubkey_hex", "signature_hex", "pairing_secret")]
        if not all(fields):
            raise PhoneHttpError(400, "challenge_id, device_id, pubkey_hex, signature_hex, and pairing_secret are required", "invalid_request")
        challenge_id, device_id, pubkey_hex, signature_hex, pairing_secret = fields
        try:
            dev = ctx["get_device_mesh"]().confirm_pairing(
                challenge_id=challenge_id,
                device_id=device_id,
                pubkey_hex=pubkey_hex,
                signature_hex=signature_hex,
                pairing_secret=pairing_secret,
                require_pairing_secret=True,
                required_device_role="phone_companion",
                actor="user",
                guest_mode=bool(ctx["is_guest"]()),
            )
        except (PairingError, BadSignatureError, PermissionError) as exc:
            raise PhoneHttpError(403, str(exc), _pair_err_code(exc)) from exc
        except (ValueError, DeviceMeshError) as exc:
            raise PhoneHttpError(400, str(exc), "invalid_request") from exc
        except BaseException as exc:
            if is_db_error(exc):
                raise PhoneHttpError(503, f"Pairing storage error: {type(exc).__name__}", "storage_unavailable") from exc
            raise
        return _resp({"ok": True, "device": dev, "hardware_tested": False, "hardware_note": HARDWARE_NOTE_FALLBACK})

    @companion_router.get("/api/v4/phone/state")
    async def phone_state(request: Request):
        try:
            stop_latched = safe_is_stopped(ctx)
            reconcile_pending_tasks(ctx, store)
            snap = store.state_snapshot(
                stop_latched=stop_latched,
                paired_devices_count=_paired_count(),
                device_id=getattr(request.state, "device_id", None),
            )
            return _resp(_attach_stop_health(snap))
        except PhoneHttpError:
            raise
        except BaseException as exc:
            if is_db_error(exc):
                raise PhoneHttpError(503, f"Phone store error: {type(exc).__name__}", "storage_unavailable") from exc
            raise

    @companion_router.post("/api/v4/phone/command")
    async def phone_command(request: Request):
        body = _read_json_obj(_raw_body(request))
        text = str(body.get("text") or "").strip()
        if not text or len(text) > _MAX_TEXT_LEN or not _clean_name(text, 80):
            raise PhoneHttpError(400, f"text must contain 1..{_MAX_TEXT_LEN} printable characters", "invalid_request")
        idemp = str(body.get("idempotency_key") or "").strip()
        if not _IDEMP_RE.fullmatch(idemp):
            raise PhoneHttpError(400, "idempotency_key must match [A-Za-z0-9._:-]{1,96}", "invalid_request")
        dev_id = getattr(request.state, "device_id", None)
        if _STOP_CMD_RE.match(text):
            return _run_global_stop(dev_id)
        stop_latched = safe_is_stopped(ctx)
        if stop_latched or _is_stop_incomplete():
            raise _stop_block_error(stop_latched)
        needs_appr = bool(body.get("requires_approval", False) or APPROVAL_HINT_RE.search(text))
        try:
            dup = store.get_by_idempotency_key(idemp)
            if dup is not None:
                reconcile_pending_tasks(ctx, store)
                refreshed = store.get_by_idempotency_key(idemp)
                task, qpos = refreshed if refreshed is not None else (store.get_task(dup[0]["task_id"]) or dup[0], 0)
                snap = _attach_stop_health(store.state_snapshot(stop_latched=False, paired_devices_count=_paired_count(), device_id=dev_id))
                return _resp({**snap, "disposition": "duplicate", "queue_position": qpos, "task": task, "firewall_verdict": "ESCALATE" if task.get("firewall_proposal_id") else "ALLOW"})
            reconcile_pending_tasks(ctx, store)
            fw_info = evaluate_command_firewall(ctx, text, needs_appr, idempotency_key=idemp)
            effective_needs_appr = bool(needs_appr or fw_info["verdict"] == "ESCALATE")
            task, disposition, qpos = store.enqueue_command(
                text=text,
                idempotency_key=idemp,
                device_id=dev_id,
                requires_approval=effective_needs_appr,
                firewall_proposal_id=fw_info["proposal_id"],
            )
            reconcile_pending_tasks(ctx, store)
            refreshed = store.get_by_idempotency_key(idemp)
            task, qpos = refreshed if refreshed is not None else (store.get_task(task["task_id"]) or task, 0)
            if disposition != "duplicate":
                ctx["publish_event"]({"type": "phone_task", "disposition": disposition, "task_id": task["task_id"], "tool_form": task["tool_form"], "state": task["state"], "coordinator_task_id": task.get("coordinator_task_id")})
            snap = _attach_stop_health(store.state_snapshot(stop_latched=False, paired_devices_count=_paired_count(), device_id=dev_id))
        except PhoneHttpError:
            raise
        except BaseException as exc:
            if is_db_error(exc):
                raise PhoneHttpError(503, f"Phone store error: {type(exc).__name__}", "storage_unavailable") from exc
            raise
        return _resp({**snap, "disposition": disposition, "queue_position": qpos, "task": task, "firewall_verdict": fw_info["verdict"]})

    @companion_router.post("/api/v4/phone/approve")
    async def phone_approve(request: Request):
        body = _read_json_obj(_raw_body(request))
        task_id = str(body.get("task_id") or "").strip()
        decision = str(body.get("decision") or "").strip().lower()
        rev = body.get("revision")
        if not task_id or decision not in ("approve", "reject", "complete") or isinstance(rev, bool) or not isinstance(rev, int) or rev < 1:
            raise PhoneHttpError(400, "task_id, decision ('approve'|'reject'|'complete'), and positive integer revision are required", "invalid_request")
        stop_latched = safe_is_stopped(ctx)
        stop_inc = _is_stop_incomplete()
        stop_blocked = bool(stop_latched or stop_inc)
        dev_id = getattr(request.state, "device_id", None)
        try:
            current = store.get_task(task_id)
            if current is None:
                raise PhoneHttpError(404, f"unknown task_id: {task_id}", "not_found")
            if current.get("sync_failed"):
                raise PhoneHttpError(409, "task is quarantined due to invalid data", "invalid_transition")
            prom_id = current.get("promoted_task_id")
            prom_pending = bool(prom_id and (pt := store.get_task(str(prom_id))) and pt.get("sync_pending"))
            if current["revision"] == rev + 1 and current.get("last_decision") == decision and (current.get("sync_pending") or prom_pending):
                reconcile_pending_tasks(ctx, store)
                task = store.get_task(task_id) or current
                promoted = store.get_task(str(prom_id)) if prom_id else None
                snap = _attach_stop_health(store.state_snapshot(stop_latched=stop_latched, paired_devices_count=_paired_count(), device_id=dev_id))
            else:
                reconcile_pending_tasks(ctx, store)
                current = store.get_task(task_id)
                if current is None:
                    raise PhoneHttpError(404, f"unknown task_id: {task_id}", "not_found")
                if current.get("sync_failed"):
                    raise PhoneHttpError(409, "task is quarantined due to invalid data", "invalid_transition")
                if stop_blocked and decision in ("approve", "complete"):
                    raise _stop_block_error(stop_latched)
                if current["revision"] != rev:
                    raise PhoneHttpError(409, f"stale revision: expected {current['revision']}, got {rev}", "stale_revision")
                if decision == "approve" and current["state"] == "waiting_approval" and current.get("firewall_proposal_id"):
                    confirm_firewall_approval(ctx, str(current["firewall_proposal_id"]))
                task, promoted = store.decide_task(
                    task_id=task_id,
                    decision=decision,
                    revision=rev,
                    summary=str(body.get("result_summary") or ""),
                    stop_latched=stop_blocked,
                )
                reconcile_pending_tasks(ctx, store)
                task = store.get_task(task_id) or task
                if promoted is not None:
                    promoted = store.get_task(promoted["task_id"]) or promoted
                snap = _attach_stop_health(store.state_snapshot(stop_latched=stop_latched, paired_devices_count=_paired_count(), device_id=dev_id))
        except PhoneHttpError:
            raise
        except KeyError as exc:
            raise PhoneHttpError(404, str(exc), "not_found") from exc
        except (PermissionError, ValueError) as exc:
            if not stop_latched and stop_inc and isinstance(exc, PermissionError):
                raise _stop_block_error(False) from exc
            raise PhoneHttpError(409, str(exc), "stop_latched" if stop_latched else ("incomplete_stop" if stop_inc else "invalid_transition")) from exc
        except BaseException as exc:
            if is_db_error(exc):
                raise PhoneHttpError(503, f"Phone store error: {type(exc).__name__}", "storage_unavailable") from exc
            raise
        ctx["publish_event"]({"type": "phone_decision", "task_id": task_id, "decision": decision, "state": task["state"]})
        return _resp({**snap, "task": task, "promoted_task": promoted, "checkpoint": {"job_id": task["task_id"], "effect_id": task["effect_id"], "revision": task["revision"], "state": task["state"], "result_digest": task["result_digest"]}})

    @companion_router.post("/api/v4/phone/resume")
    async def phone_resume(request: Request):
        dev_id = getattr(request.state, "device_id", None)
        stop_latched = safe_is_stopped(ctx)
        stop_inc = _is_stop_incomplete()
        if stop_latched or stop_inc:
            raise _stop_block_error(stop_latched)
        try:
            reconcile_pending_tasks(ctx, store)
            promoted = store.resume_queue(stop_latched=False)
            if promoted is not None:
                reconcile_pending_tasks(ctx, store)
                promoted = store.get_task(promoted["task_id"]) or promoted
                ctx["publish_event"]({"type": "phone_resume", "task_id": promoted["task_id"], "state": promoted["state"]})
            snap = store.state_snapshot(stop_latched=stop_latched, paired_devices_count=_paired_count(), device_id=dev_id)
        except PhoneHttpError:
            raise
        except PermissionError as exc:
            raise PhoneHttpError(409, str(exc), "stop_latched" if stop_latched else "incomplete_stop") from exc
        except BaseException as exc:
            if is_db_error(exc):
                raise PhoneHttpError(503, f"Phone store error: {type(exc).__name__}", "storage_unavailable") from exc
            raise
        return _resp({**_attach_stop_health(snap), "promoted_task": promoted})

    @companion_router.get("/api/v4/phone/checkpoint/{job_id}")
    async def phone_checkpoint(job_id: str):
        try:
            task = store.get_task(job_id)
        except BaseException as exc:
            if is_db_error(exc):
                raise PhoneHttpError(503, f"Phone store error: {type(exc).__name__}", "storage_unavailable") from exc
            raise
        if task is None:
            raise PhoneHttpError(404, "unknown job_id", "not_found")
        return _resp({
            "ok": True, "job_id": task["task_id"], "effect_id": task["effect_id"],
            "revision": task["revision"], "state": task["state"], "result_digest": task["result_digest"],
            "coordinator_task_id": task["coordinator_task_id"], "hardware_tested": False,
        })

    @companion_router.post("/api/v4/phone/stop")
    async def phone_stop(request: Request):
        return _run_global_stop(getattr(request.state, "device_id", None))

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
    sub.add_exception_handler(PhoneHttpError, lambda _req, exc: _err_resp(exc))

    @sub.middleware("http")
    async def companion_gate(request: Request, call_next):
        if request.url.path.startswith(PHONE_ROUTE_PREFIX):
            if request.url.path == "/api/v4/phone/pair/start":
                return JSONResponse(status_code=404, content={"detail": "Not Found"}, headers={"Cache-Control": "no-store, private"})
            try:
                raw_body = await read_bounded_body(request)
                verify_phone_request(request, phone_auth_ctx, raw_body, allow_user_token=False)
            except PhoneHttpError as exc:
                return _err_resp(exc)
        else:
            return JSONResponse(status_code=404, content={"detail": "Not Found"}, headers={"Cache-Control": "no-store, private"})
        resp = await call_next(request)
        resp.headers.setdefault("Cache-Control", "no-store, private")
        return resp

    sub.include_router(companion_router)
    return sub


__all__ = ["PAIR_COMPLETE_PATH", "PHONE_ROUTE_PREFIX", "PhoneHttpError", "build_routers", "create_companion_app", "read_bounded_body", "verify_phone_request"]

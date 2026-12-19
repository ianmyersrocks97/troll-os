"""Focus 15 Wave 1 — Lane 3 Coordinator Router: Generative Image/Video & Bridge Spec.

Mounts under prefix="/api/f15/mediagen" via build_router(ctx).
Security gates matching routes_f13_files.py:
- Status & bridge spec probes (GET /status, GET /bridge-spec): Origin + Token auth.
- Owner consent listing (GET /consents): Origin + Token + Guest seal (403) + Charter M3 (403).
- Mutating operations (POST /consent/register, /consent/revoke, /generate):
  Origin + Token + STOP latch (423) + Guest seal (403) + Charter M3 (403).
- ConsentRequiredError / GuestLicenseRefusedError / PermissionError -> 403.
- ComfyUIOfflineError -> 503.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from scaffold.adapters_factory.f15_mediagen import (
    A67ConsentStore,
    ConsentRequiredError,
    GuestLicenseRefusedError,
    MediaGenError,
    MediaGenRouter,
    mediagen_bridge_spec,
    mediagen_status,
)
from scaffold.adapters_factory.media_3d import ComfyUIOfflineError, UnsafeMediaPathError


def _resolve_callable_or_val(val: Any, default: Any = None) -> Any:
    if val is None:
        return default
    return val() if callable(val) else val


async def _read_json_body(request: Request, *, allow_empty: bool = False) -> dict[str, Any]:
    raw = await request.body()
    if not raw or not raw.strip():
        if allow_empty:
            return {}
        raise HTTPException(status_code=400, detail="JSON request body required")
    try:
        parsed = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"invalid JSON body: {exc}") from exc
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=400, detail="JSON body must be an object")
    return parsed


def _map_mediagen_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, (ConsentRequiredError, GuestLicenseRefusedError, PermissionError)):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, ComfyUIOfflineError):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, (MediaGenError, UnsafeMediaPathError, ValueError, TypeError, OSError)):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail=f"mediagen error: {type(exc).__name__}")


def build_router(ctx: dict[str, Any]) -> APIRouter:
    """Build the Focus 15 MediaGen APIRouter (prefix=/api/f15/mediagen)."""
    router = APIRouter(prefix="/api/f15/mediagen", tags=["f15-mediagen"])

    check_origin = ctx["check_origin"]
    check_token = ctx["check_token"]
    require_user_actor = ctx["require_user_actor"]
    is_guest = ctx["is_guest"]
    is_stopped = ctx["is_stopped"]

    def _workspace_root() -> Path:
        root_val = _resolve_callable_or_val(ctx.get("workspace_root"))
        if root_val is None:
            raise HTTPException(status_code=500, detail="workspace_root not configured")
        return Path(root_val)

    def _consent_store() -> A67ConsentStore:
        injected = _resolve_callable_or_val(ctx.get("mediagen_consent_store"))
        if injected is not None:
            return injected
        state_dir = _resolve_callable_or_val(ctx.get("state_dir"))
        if state_dir is None:
            raise HTTPException(status_code=500, detail="state_dir not configured")
        return A67ConsentStore(state_dir)

    def _offline_switch() -> bool:
        return bool(_resolve_callable_or_val(ctx.get("offline_switch"), default=True))

    def _auth(request: Request) -> None:
        check_origin(request)
        check_token(request)

    def _guard_user_read(request: Request, detail: str) -> None:
        _auth(request)
        if bool(_resolve_callable_or_val(is_guest, default=False)):
            raise HTTPException(
                status_code=403,
                detail="Guest mode active: owner media consent reads are refused",
            )
        require_user_actor(request, detail)

    def _guard_mutating(request: Request, detail: str) -> None:
        _auth(request)
        if bool(_resolve_callable_or_val(is_stopped, default=False)):
            raise HTTPException(
                status_code=423,
                detail="STOP latched: mutating mediagen operations are halted",
            )
        if bool(_resolve_callable_or_val(is_guest, default=False)):
            raise HTTPException(
                status_code=403,
                detail="Guest mode active: mutating mediagen operations are refused",
            )
        require_user_actor(request, detail)

    @router.get("/status")
    async def f15_mediagen_status(request: Request) -> dict[str, Any]:
        _auth(request)
        root_val = _resolve_callable_or_val(ctx.get("workspace_root"))
        state_dir = _resolve_callable_or_val(ctx.get("state_dir"))
        offline = _offline_switch()
        comfy_conn = _resolve_callable_or_val(ctx.get("comfy_connector"))
        wan_conn = _resolve_callable_or_val(ctx.get("wan2gp_connector"))
        plat = _resolve_callable_or_val(ctx.get("platform_name"))
        try:
            status = await asyncio.to_thread(
                mediagen_status,
                Path(root_val) if root_val is not None else None,
                comfy_connector=comfy_conn,
                wan2gp_connector=wan_conn,
                offline_switch=offline,
                platform_name=plat,
            )
        except Exception as exc:
            raise _map_mediagen_error(exc) from exc
        status["state_dir"] = str(state_dir) if state_dir is not None else None
        status["guest_active"] = bool(_resolve_callable_or_val(is_guest, default=False))
        status["stop_latched"] = bool(_resolve_callable_or_val(is_stopped, default=False))
        return status

    @router.get("/bridge-spec")
    async def f15_mediagen_bridge_spec(request: Request) -> dict[str, Any]:
        _auth(request)
        return mediagen_bridge_spec()

    @router.post("/consent/register")
    async def f15_mediagen_consent_register(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may register A6.7 likeness consent")
        body = await _read_json_body(request)
        try:
            def _do_register() -> dict[str, Any]:
                store = _consent_store()
                return store.register_consent(
                    body.get("subject_id"),
                    body.get("consent_sha256"),
                    body.get("signer_label"),
                    body.get("scope"),
                    expires_at=body.get("expires_at"),
                )

            record = await asyncio.to_thread(_do_register)
            return {"ok": True, "consent": record}
        except Exception as exc:
            raise _map_mediagen_error(exc) from exc

    @router.post("/consent/revoke")
    async def f15_mediagen_consent_revoke(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may revoke A6.7 likeness consent")
        body = await _read_json_body(request)
        try:
            def _do_revoke() -> dict[str, Any]:
                store = _consent_store()
                return store.revoke_consent(
                    body.get("subject_id"),
                    body.get("consent_sha256"),
                )

            record = await asyncio.to_thread(_do_revoke)
            return {"ok": True, "consent": record}
        except Exception as exc:
            raise _map_mediagen_error(exc) from exc

    @router.get("/consents")
    async def f15_mediagen_list_consents(request: Request) -> dict[str, Any]:
        _guard_user_read(request, "M3: only user may list A6.7 likeness consents")
        try:
            consents = await asyncio.to_thread(lambda: _consent_store().list_consents())
            return {"ok": True, "consents": consents, "count": len(consents)}
        except Exception as exc:
            raise _map_mediagen_error(exc) from exc

    @router.post("/generate")
    async def f15_mediagen_generate(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may invoke media generation")
        body = await _read_json_body(request)
        try:
            allow_fallback = body.get("allow_fallback", True)
            if not isinstance(allow_fallback, bool):
                raise MediaGenError("allow_fallback must be a bool")
            ws_root = _workspace_root()
            comfy_conn = _resolve_callable_or_val(ctx.get("comfy_connector"))
            wan_conn = _resolve_callable_or_val(ctx.get("wan2gp_connector"))
            offline = _offline_switch()
            plat = _resolve_callable_or_val(ctx.get("platform_name"))
            gpu_fn = ctx.get("gpu_session_fn")

            req_payload: dict[str, Any] = {
                "prompt": body.get("prompt"),
                "backend": body.get("backend", "auto"),
                "output_dir": body.get("output_dir") or "mediagen_out",
                "subject_id": body.get("subject_id"),
                "consent_sha256": body.get("consent_sha256"),
                "consent_scope": body.get("consent_scope"),
            }
            if "contains_person_or_voice" in body:
                req_payload["contains_person_or_voice"] = body["contains_person_or_voice"]
            if "workflow_graph" in body and body["workflow_graph"] is not None:
                req_payload["workflow_graph"] = body["workflow_graph"]
            for opt_key in ("layout", "variations", "seed", "size", "media_type", "model_family"):
                if opt_key in body:
                    req_payload[opt_key] = body[opt_key]

            def _do_generate() -> dict[str, Any]:
                mg_router = MediaGenRouter(
                    consent_store=_consent_store(),
                    comfy_connector=comfy_conn,
                    wan2gp_connector=wan_conn,
                    offline_switch=offline,
                    platform_name=plat,
                )
                return mg_router.generate(
                    req_payload,
                    ws_root,
                    allow_fallback=allow_fallback,
                    gpu_session_fn=gpu_fn,
                )

            return await asyncio.to_thread(_do_generate)
        except Exception as exc:
            raise _map_mediagen_error(exc) from exc

    return router


__all__ = ["build_router"]

"""Focus 15 Wave 1 — Lane 2 Coordinator Router: Interactive Video NLE.

Mounts under prefix="/api/f15/video" via build_router(ctx).
Security guards match routes_f13_files.py:
- GET /status: Origin + Token auth.
- POST /edl/validate: Origin + Token + Guest seal (403) + Charter M3 user-actor (403).
- POST /edl/render, POST /proxy: Origin + Token + STOP latch (423) + Guest seal (403) + M3 (403).
- GET/POST/PUT/DELETE/PATCH /broadcast: Origin + Token auth, then ALWAYS returns HTTP 403 BLOCKED: needs grant.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from scaffold.adapters_factory.f15_video_nle import (
    BroadcastBlockedError,
    GuestCopyleftRefusedError,
    VideoNleError,
    refuse_broadcast,
    render_edl,
    render_proxy,
    validate_edl,
    video_nle_status,
)
from scaffold.adapters_factory.media_3d import UnsafeMediaPathError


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


def _map_video_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, (BroadcastBlockedError, GuestCopyleftRefusedError, PermissionError)):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, FileExistsError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, (VideoNleError, UnsafeMediaPathError, ValueError, TypeError, OSError)):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail=f"video nle error: {type(exc).__name__}")


def build_router(ctx: dict[str, Any]) -> APIRouter:
    """Build the Focus 15 Interactive Video NLE APIRouter (prefix=/api/f15/video)."""
    router = APIRouter(prefix="/api/f15/video", tags=["f15-video"])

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

    def _auth(request: Request) -> None:
        check_origin(request)
        check_token(request)

    def _guard_user_read(request: Request, detail: str) -> None:
        _auth(request)
        if bool(_resolve_callable_or_val(is_guest, default=False)):
            raise HTTPException(
                status_code=403,
                detail="Guest mode active: owner video NLE operations are refused",
            )
        require_user_actor(request, detail)

    def _guard_mutating(request: Request, detail: str) -> None:
        _auth(request)
        if bool(_resolve_callable_or_val(is_stopped, default=False)):
            raise HTTPException(
                status_code=423,
                detail="STOP latched: mutating video render operations are halted",
            )
        if bool(_resolve_callable_or_val(is_guest, default=False)):
            raise HTTPException(
                status_code=403,
                detail="Guest mode active: mutating video render operations are refused",
            )
        require_user_actor(request, detail)

    @router.get("/status")
    def f15_video_status(request: Request) -> dict[str, Any]:
        _auth(request)
        root_val = _resolve_callable_or_val(ctx.get("workspace_root"))
        return video_nle_status(Path(root_val) if root_val is not None else None)

    @router.post("/edl/validate")
    async def f15_video_edl_validate(request: Request) -> dict[str, Any]:
        _guard_user_read(request, "M3: only user may validate video EDLs")
        body = await _read_json_body(request)
        edl = body.get("edl")
        if not isinstance(edl, dict):
            raise HTTPException(status_code=400, detail="edl dict is required")
        check_files_exist = body.get("check_files_exist", True)
        if not isinstance(check_files_exist, bool):
            raise HTTPException(status_code=400, detail="check_files_exist must be a boolean")
        ws_root = _workspace_root()
        try:
            return await asyncio.to_thread(
                validate_edl,
                edl,
                ws_root,
                check_files_exist=check_files_exist,
            )
        except Exception as exc:
            raise _map_video_error(exc) from exc

    @router.post("/edl/render")
    async def f15_video_edl_render(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may render video EDLs")
        body = await _read_json_body(request)
        edl = body.get("edl")
        if not isinstance(edl, dict):
            raise HTTPException(status_code=400, detail="edl dict is required")
        overwrite = body.get("overwrite", False)
        proxy = body.get("proxy", False)
        if not isinstance(overwrite, bool) or not isinstance(proxy, bool):
            raise HTTPException(status_code=400, detail="overwrite and proxy must be booleans")
        ws_root = _workspace_root()
        try:
            return await asyncio.to_thread(
                render_edl,
                edl,
                body.get("dst_path"),
                ws_root,
                overwrite=overwrite,
                proxy=proxy,
            )
        except Exception as exc:
            raise _map_video_error(exc) from exc

    @router.post("/proxy")
    async def f15_video_proxy(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may render video proxies")
        body = await _read_json_body(request)
        overwrite = body.get("overwrite", False)
        if not isinstance(overwrite, bool):
            raise HTTPException(status_code=400, detail="overwrite must be a boolean")
        ws_root = _workspace_root()
        try:
            return await asyncio.to_thread(
                render_proxy,
                body.get("src_path"),
                body.get("dst_path"),
                ws_root,
                max_width=body.get("max_width", 640),
                max_height=body.get("max_height", 360),
                overwrite=overwrite,
            )
        except Exception as exc:
            raise _map_video_error(exc) from exc

    @router.api_route("/broadcast", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
    async def f15_video_broadcast(request: Request) -> JSONResponse:
        _auth(request)
        action = "broadcast"
        target: str | None = None
        try:
            raw = await request.body()
            if raw and raw.strip():
                parsed = await request.json()
                if isinstance(parsed, dict):
                    if isinstance(parsed.get("action"), str) and parsed["action"].strip():
                        action = parsed["action"].strip()
                    if isinstance(parsed.get("target"), str) and parsed["target"].strip():
                        target = parsed["target"].strip()
        except Exception:
            pass
        try:
            refuse_broadcast(action=action, target=target)
        except BroadcastBlockedError as exc:
            return JSONResponse(
                status_code=403,
                content={
                    "ok": False,
                    "status": "BLOCKED",
                    "reason": str(exc),
                    "detail": str(exc),
                    "action": action,
                    "target": target,
                    "hive_range": "HIVE-341-360",
                },
            )
        return JSONResponse(
            status_code=403,
            content={
                "ok": False,
                "status": "BLOCKED",
                "reason": "BLOCKED: needs grant: live broadcast / external publishing forbidden by AGENTS.md",
            },
        )

    return router


__all__ = ["build_router"]

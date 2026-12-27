"""Focus 15 Wave 1 — Lane 1 Coordinator Router: Photo Studio v2.

Mounts under prefix="/api/f15/photo" via build_router(ctx):
- Reads (GET /status, POST /inspect): Origin + Token auth.
- Mutations (POST /pipeline, POST /remove-bg): Origin + Token + STOP latch (423)
  + Guest seal (403) + Charter M3 user-actor only (403).
- Heavy Pillow / rembg operations execute in worker threads via asyncio.to_thread
  so the FastAPI event loop (including /api/stop) is never blocked.
- rembg weights directory (u2net_home) is strictly server-configured from
  ctx["rembg_models_dir"] or (state_dir / "rembg_models"); caller-supplied
  u2net_home overrides are rejected with HTTP 403.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from scaffold.adapters_factory.f15_photo_v2 import (
    DisallowedModelError,
    PhotoV2Error,
    ProtectedPhotoError,
    apply_photo_pipeline,
    inspect_photo,
    photo_v2_status,
    remove_background,
)
from scaffold.adapters_factory.media_paths import UnsafeMediaPathError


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


def _map_photo_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, (DisallowedModelError, ProtectedPhotoError, PermissionError)):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, FileExistsError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, (PhotoV2Error, UnsafeMediaPathError, ValueError, TypeError, OSError)):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail=f"photo v2 error: {type(exc).__name__}")


def build_router(ctx: dict[str, Any]) -> APIRouter:
    """Build the Focus 15 Photo Studio v2 APIRouter (prefix=/api/f15/photo)."""
    router = APIRouter(prefix="/api/f15/photo", tags=["f15-photo"])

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

    def _rembg_models_dir() -> Path | None:
        configured = _resolve_callable_or_val(ctx.get("rembg_models_dir"))
        if configured is not None and str(configured).strip():
            return Path(configured)
        state_dir = _resolve_callable_or_val(ctx.get("state_dir"))
        if state_dir is not None and str(state_dir).strip():
            return Path(state_dir) / "rembg_models"
        return None

    def _auth(request: Request) -> None:
        check_origin(request)
        check_token(request)

    def _guard_mutating(request: Request, detail: str) -> None:
        _auth(request)
        if bool(_resolve_callable_or_val(is_stopped, default=False)):
            raise HTTPException(
                status_code=423,
                detail="STOP latched: mutating photo operations are halted",
            )
        if bool(_resolve_callable_or_val(is_guest, default=False)):
            raise HTTPException(
                status_code=403,
                detail="Guest mode active: mutating photo operations are refused",
            )
        require_user_actor(request, detail)

    @router.get("/status")
    def f15_photo_status(request: Request) -> dict[str, Any]:
        _auth(request)
        try:
            root_val = _resolve_callable_or_val(ctx.get("workspace_root"))
            return photo_v2_status(Path(root_val) if root_val is not None else None)
        except Exception as exc:
            raise _map_photo_error(exc) from exc

    @router.post("/inspect")
    async def f15_photo_inspect(request: Request) -> dict[str, Any]:
        _auth(request)
        body = await _read_json_body(request)
        try:
            workspace_root = _workspace_root()
            return await asyncio.to_thread(
                inspect_photo,
                body.get("path"),
                workspace_root,
            )
        except Exception as exc:
            raise _map_photo_error(exc) from exc

    @router.post("/pipeline")
    async def f15_photo_pipeline(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may apply photo pipeline")
        body = await _read_json_body(request)
        try:
            workspace_root = _workspace_root()
            return await asyncio.to_thread(
                apply_photo_pipeline,
                body.get("src_path"),
                body.get("dst_path"),
                body.get("ops"),
                workspace_root,
                strip_exif=body.get("strip_exif", True),
                overwrite=body.get("overwrite", False),
            )
        except Exception as exc:
            raise _map_photo_error(exc) from exc

    @router.post("/remove-bg")
    async def f15_photo_remove_bg(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may remove photo background")
        body = await _read_json_body(request)
        if "u2net_home" in body:
            raise HTTPException(
                status_code=403,
                detail="u2net_home is server-configured and cannot be overridden by caller",
            )
        try:
            model = body["model"] if "model" in body and body["model"] is not None else "u2net"
            workspace_root = _workspace_root()
            models_dir = _rembg_models_dir()
            return await asyncio.to_thread(
                remove_background,
                body.get("src_path"),
                body.get("dst_path"),
                workspace_root,
                model=model,
                u2net_home=models_dir,
                pinned_sha256=body.get("pinned_sha256"),
            )
        except Exception as exc:
            raise _map_photo_error(exc) from exc

    return router


__all__ = ["build_router"]

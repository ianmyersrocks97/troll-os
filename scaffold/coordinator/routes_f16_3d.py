"""Focus 16 Wave 1 — Lane 3 Coordinator Router: Local 3D Pipeline.

Mounts under prefix="/api/f16/3d" via build_router(ctx):
- Reads (GET /status, POST /validate-mesh): Origin + Token auth.
- Mutations (POST /lod, POST /rig-plan, POST /triposr/reconstruct, POST /4danyone/run):
  Origin + Token + STOP latch (423) + Guest seal (403) + Charter M3 user-actor only (403).
- Blocking mesh / LOD / connector operations run via asyncio.to_thread.
- TripoSR models_dir is strictly server-configured from ctx["triposr_models_dir"] or
  (state_dir / "triposr_models"); caller overrides are rejected with HTTP 403.
- 4DAnyone /run always ignores caller weights_license_cleared and fails closed with HTTP 403.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from scaffold.adapters_factory.f15_photo_v2 import ProtectedPhotoError
from scaffold.adapters_factory.f16_3d_pipeline import (
    FourDAnyoneConnector,
    OfflineWeightsMissingError,
    Pipeline3DError,
    TripoSRConnector,
    WeightsLicenseGateError,
    build_rig_plan,
    generate_lod_chain,
    pipeline3d_status,
    validate_mesh_watertight,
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


def _map_3d_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, (WeightsLicenseGateError, ProtectedPhotoError, PermissionError)):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, (OfflineWeightsMissingError, FileNotFoundError)):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, FileExistsError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, (Pipeline3DError, UnsafeMediaPathError, ValueError, TypeError, OSError)):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail=f"f16 3d error: {type(exc).__name__}")


def build_router(ctx: dict[str, Any]) -> APIRouter:
    """Build the Focus 16 Local 3D Pipeline APIRouter (prefix=/api/f16/3d)."""
    router = APIRouter(prefix="/api/f16/3d", tags=["f16-3d"])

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

    def _triposr_models_dir() -> Path | None:
        configured = _resolve_callable_or_val(ctx.get("triposr_models_dir"))
        if configured is not None and str(configured).strip():
            return Path(configured)
        state_dir = _resolve_callable_or_val(ctx.get("state_dir"))
        if state_dir is not None and str(state_dir).strip():
            return Path(state_dir) / "triposr_models"
        return None

    def _auth(request: Request) -> None:
        check_origin(request)
        check_token(request)

    def _guard_mutating(request: Request, detail: str) -> None:
        _auth(request)
        if bool(_resolve_callable_or_val(is_stopped, default=False)):
            raise HTTPException(
                status_code=423,
                detail="STOP latched: mutating 3D pipeline operations are halted",
            )
        if bool(_resolve_callable_or_val(is_guest, default=False)):
            raise HTTPException(
                status_code=403,
                detail="Guest mode active: mutating 3D pipeline operations are refused",
            )
        require_user_actor(request, detail)

    @router.get("/status")
    def f16_3d_status(request: Request) -> dict[str, Any]:
        _auth(request)
        try:
            root_val = _resolve_callable_or_val(ctx.get("workspace_root"))
            return pipeline3d_status(Path(root_val) if root_val is not None else None)
        except Exception as exc:
            raise _map_3d_error(exc) from exc

    @router.post("/validate-mesh")
    async def f16_3d_validate_mesh(request: Request) -> dict[str, Any]:
        _auth(request)
        body = await _read_json_body(request)
        try:
            workspace_root = _workspace_root()
            return await asyncio.to_thread(
                validate_mesh_watertight,
                body.get("path"),
                workspace_root,
            )
        except Exception as exc:
            raise _map_3d_error(exc) from exc

    @router.post("/lod")
    async def f16_3d_lod(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may generate 3D LOD chains")
        body = await _read_json_body(request)
        try:
            workspace_root = _workspace_root()
            return await asyncio.to_thread(
                generate_lod_chain,
                body.get("src_path"),
                body.get("dst_dir"),
                workspace_root,
                ratios=body.get("ratios"),
                export_ext=body.get("export_ext", ".stl"),
                use_blender=body.get("use_blender", False),
            )
        except Exception as exc:
            raise _map_3d_error(exc) from exc

    @router.post("/rig-plan")
    async def f16_3d_rig_plan(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may build 3D rig plans")
        body = await _read_json_body(request)
        try:
            workspace_root = _workspace_root()
            return await asyncio.to_thread(
                build_rig_plan,
                body.get("mesh_path"),
                body.get("rig_preset"),
                workspace_root,
            )
        except Exception as exc:
            raise _map_3d_error(exc) from exc

    @router.post("/triposr/reconstruct")
    async def f16_3d_triposr_reconstruct(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may run TripoSR reconstruction")
        body = await _read_json_body(request)
        if "models_dir" in body:
            raise HTTPException(
                status_code=403,
                detail="models_dir is server-configured and cannot be overridden by caller",
            )
        try:
            workspace_root = _workspace_root()
            models_dir = _triposr_models_dir()
            connector = TripoSRConnector()
            return await asyncio.to_thread(
                connector.reconstruct,
                body.get("image_path"),
                body.get("output_dir"),
                workspace_root,
                models_dir=models_dir,
                expected_sha256=body.get("expected_sha256"),
            )
        except Exception as exc:
            raise _map_3d_error(exc) from exc

    @router.post("/4danyone/run")
    async def f16_3d_4danyone_run(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may invoke 4DAnyone")
        body = await _read_json_body(request, allow_empty=True)
        try:
            workspace_root = _workspace_root()
            connector = FourDAnyoneConnector()
            # Always ignore caller-supplied weights_license_cleared; server gate stays closed.
            return await asyncio.to_thread(
                connector.run,
                body.get("video_path"),
                body.get("output_dir"),
                workspace_root,
                weights_license_cleared=False,
            )
        except Exception as exc:
            raise _map_3d_error(exc) from exc

    return router


__all__ = ["build_router"]

"""Focus 16 Wave 1 — Lane 2 Coordinator Router: Game Forge.

Mounts under prefix="/api/f16/game" via build_router(ctx):
- Reads (GET /status, POST /validate): Origin + Token auth.
- Mutations (POST /export/html, POST /export/engine, POST /playtest):
  Origin + Token + STOP latch (423) + Guest seal (403) + Charter M3
  user-actor only (403).
- All blocking filesystem / inspection / export / playtest calls execute in
  worker threads via asyncio.to_thread so the FastAPI event loop (including
  /api/stop) is never blocked.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from scaffold.game_forge.engine_exporters import export_engine_project
from scaffold.game_forge.html_exporter import export_html_game
from scaffold.game_forge.opengame_adapter import OpenGameAdapter
from scaffold.game_forge.playtest_harness import DEFAULT_MAX_TICKS, run_playtest
from scaffold.game_forge.project_schema import (
    CalmDesignError,
    GameForgeError,
    ProtectedGamePathError,
    UnsafeGamePathError,
    VALID_EXPORTERS,
    VALID_GENRES,
    default_sample_project,
    validate_game_project,
)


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


def _resolve_project(
    body: dict[str, Any],
    *,
    require_explicit_or_sample: bool = False,
) -> dict[str, Any]:
    project = body.get("project")
    if project is not None:
        return project
    if require_explicit_or_sample:
        sample = body.get("sample")
        if sample is not None and not isinstance(sample, bool):
            raise ValueError("sample must be a boolean")
        if sample is not True:
            raise HTTPException(status_code=400, detail="project object is required")
    proj = dict(default_sample_project(body.get("genre", "platformer")))
    title = body.get("title")
    if title is not None:
        if not isinstance(title, str):
            raise GameForgeError("title must be a string")
        if title.strip() != "":
            proj["title"] = title
    return proj


def _map_game_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, (CalmDesignError, ProtectedGamePathError, PermissionError)):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, FileExistsError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, (GameForgeError, UnsafeGamePathError, ValueError, TypeError, OSError)):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail=f"game forge error: {type(exc).__name__}")


def build_router(ctx: dict[str, Any]) -> APIRouter:
    """Build the Focus 16 Game Forge APIRouter (prefix=/api/f16/game)."""
    router = APIRouter(prefix="/api/f16/game", tags=["f16-game"])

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

    def _guard_mutating(request: Request, detail: str) -> None:
        _auth(request)
        if bool(_resolve_callable_or_val(is_stopped, default=False)):
            raise HTTPException(
                status_code=423,
                detail="STOP latched: mutating game forge operations are halted",
            )
        if bool(_resolve_callable_or_val(is_guest, default=False)):
            raise HTTPException(
                status_code=403,
                detail="Guest mode active: mutating game forge operations are refused",
            )
        require_user_actor(request, detail)

    @router.get("/status")
    async def f16_game_status(request: Request) -> dict[str, Any]:
        _auth(request)
        try:
            root_val = _resolve_callable_or_val(ctx.get("workspace_root"))
            opengame = await asyncio.to_thread(lambda: OpenGameAdapter().inspect_installation())
            return {
                "ok": True,
                "tool": "f16_game",
                "genres": list(VALID_GENRES),
                "exporters": list(VALID_EXPORTERS),
                "opengame": opengame,
                "playtest_ready": True,
                "workspace_root": str(root_val) if root_val is not None else None,
                "guest_active": bool(_resolve_callable_or_val(is_guest, default=False)),
                "stop_latched": bool(_resolve_callable_or_val(is_stopped, default=False)),
                "charter_section": "HIVE-361..400",
                "handsfree_level": "H0",
                "data_class_max": "P1",
                "paid_usd": 0.0,
            }
        except Exception as exc:
            raise _map_game_error(exc) from exc

    @router.post("/validate")
    async def f16_game_validate(request: Request) -> dict[str, Any]:
        _auth(request)
        body = await _read_json_body(request)
        try:
            project = _resolve_project(body, require_explicit_or_sample=True)
            validated = await asyncio.to_thread(validate_game_project, project)
            return {"ok": True, "project": validated}
        except Exception as exc:
            raise _map_game_error(exc) from exc

    @router.post("/export/html")
    async def f16_game_export_html(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may export HTML games")
        body = await _read_json_body(request, allow_empty=True)
        try:
            ws = _workspace_root()
            project = _resolve_project(body)
            output_dir = body["output_dir"] if body.get("output_dir") is not None else "game_html"
            filename = body["filename"] if body.get("filename") is not None else "index.html"
            return await asyncio.to_thread(
                export_html_game,
                project,
                output_dir,
                ws,
                filename=filename,
            )
        except Exception as exc:
            raise _map_game_error(exc) from exc

    @router.post("/export/engine")
    async def f16_game_export_engine(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may export engine projects")
        body = await _read_json_body(request)
        try:
            ws = _workspace_root()
            project = _resolve_project(body)
            output_dir = (
                body["output_dir"] if body.get("output_dir") is not None else "game_engine"
            )
            return await asyncio.to_thread(
                export_engine_project,
                project,
                body.get("engine"),
                output_dir,
                ws,
            )
        except Exception as exc:
            raise _map_game_error(exc) from exc

    @router.post("/playtest")
    async def f16_game_playtest(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may run automated playtests")
        body = await _read_json_body(request, allow_empty=True)
        try:
            project = _resolve_project(body)
            seed = body["seed"] if "seed" in body and body["seed"] is not None else 42
            seeds = body.get("seeds")
            max_ticks = (
                body["max_ticks"]
                if "max_ticks" in body and body["max_ticks"] is not None
                else DEFAULT_MAX_TICKS
            )
            level_index = (
                body["level_index"]
                if "level_index" in body and body["level_index"] is not None
                else 0
            )
            return await asyncio.to_thread(
                run_playtest,
                project,
                seed=seed,
                seeds=seeds,
                max_ticks=max_ticks,
                level_index=level_index,
            )
        except Exception as exc:
            raise _map_game_error(exc) from exc

    return router


__all__ = ["build_router"]

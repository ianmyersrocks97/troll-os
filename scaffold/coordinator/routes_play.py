"""Personal progress routes. Only the signed-in person reads or writes their own; HIVE and guests get nothing.

The person is fixed before the body is read (F17Gates). If the profile changes before the answer is ready: 409, nothing saved.
A save also names the person the page was showing (`profile`, from GET), so an old page cannot write into somebody else's.
"""
from __future__ import annotations

import asyncio
import sqlite3
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.routing import APIRoute

from scaffold.coordinator.f17_http import guard_mutating, guard_user, read_json
from scaffold.play.engine import NEEDS, PlayStore

_RUN = ("run_id", "game", "level", "tried", "correct")
_NO_STORE = {"Cache-Control": "no-store"}


class _NoStoreRoute(APIRoute):
    """Ensure every /api/play response — including 4xx/5xx HTTPExceptions — carries Cache-Control: no-store."""

    def get_route_handler(self):
        orig = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                resp = await orig(request)
            except HTTPException as exc:
                merged = {**(exc.headers or {}), **_NO_STORE}
                raise HTTPException(status_code=exc.status_code, detail=exc.detail, headers=merged) from exc
            resp.headers.setdefault("Cache-Control", "no-store")
            return resp

        return handler


def build_router(ctx: dict[str, Any]) -> APIRouter:
    router = APIRouter(prefix="/api/play", tags=["play"], route_class=_NoStoreRoute)
    gates, lock, made = ctx["f17_gates"], threading.Lock(), {}

    def store() -> PlayStore:
        with lock:
            if "store" not in made:
                made["store"] = PlayStore(Path(ctx["state_root"]) / "play.sqlite")
            return made["store"]

    def person() -> tuple[int, str]:
        return gates.profile_snapshot(ctx["active_profile_id"])

    def same(who: tuple[int, str], body: dict[str, Any]) -> dict[str, Any]:
        if body.pop("profile") != who[1]:
            raise HTTPException(status_code=409, detail="somebody else is signed in now")
        return body

    async def run(who: tuple[int, str], method: str, *args: Any, writes: bool = False, **kw: Any) -> Any:
        def work() -> Any:
            if writes and ctx["is_stopped"]():  # again: STOP may have come while the body was arriving
                raise HTTPException(status_code=423, detail="STOP is latched")
            return getattr(store(), method)(who[1], *args, guard=gates.bound_profile(who[0]), **kw)
        try:
            return await asyncio.to_thread(work)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail=f"progress store: {type(exc).__name__}") from None

    @router.get("")
    async def play(request: Request, response: Response):
        guard_user(request, ctx, private=True)
        response.headers["Cache-Control"] = "no-store"
        who = person()
        return {**await run(who, "progress"), "profile": who[1], "needs": list(NEEDS)}

    @router.get("/for/{work}")
    async def play_for(request: Request, work: str):
        guard_user(request, ctx, private=True)
        return {"games": await run(person(), "choose", work=work)}

    @router.post("/run")
    async def play_run(request: Request):
        guard_mutating(request, ctx)
        who = person()
        body = await read_json(request, max_bytes=4096, allowed=(*_RUN, "profile", "seconds"), required=(*_RUN, "profile"))
        return await run(who, "record", writes=True, **same(who, body))

    @router.post("/work-piece")
    async def play_work_piece(request: Request):
        guard_mutating(request, ctx)
        who = person()
        body = await read_json(
            request,
            max_bytes=4096,
            allowed=("artifact_id", "piece_kind", "work_kind", "profile"),
            required=("artifact_id", "piece_kind", "profile"),
        )
        return await run(who, "record_finished_work", writes=True, **same(who, body))

    @router.post("/focus-session")
    async def play_focus_session(request: Request, response: Response):
        guard_mutating(request, ctx)
        response.headers["Cache-Control"] = "no-store"
        who = person()
        body = await read_json(
            request,
            max_bytes=4096,
            allowed=("session_id", "session_date", "elapsed_seconds", "label", "profile"),
            required=("session_id", "session_date", "elapsed_seconds", "profile"),
        )
        return await run(who, "record_focus_session", writes=True, **same(who, body))

    @router.put("/avoid")
    async def play_avoid(request: Request):
        guard_mutating(request, ctx)
        who = person()
        body = await read_json(request, max_bytes=4096, allowed=("avoid", "profile"), required=("avoid", "profile"))
        return {"avoid": await run(who, "set_avoid", same(who, body)["avoid"], writes=True)}

    @router.delete("")
    async def play_forget(request: Request):
        guard_mutating(request, ctx)
        await run(person(), "forget", writes=True)
        return {"ok": True}

    return router

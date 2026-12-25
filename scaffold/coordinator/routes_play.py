"""Personal progress routes. Only the signed-in person reads or writes their own; HIVE and guests get nothing."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from scaffold.play.engine import NEEDS, PlayStore

_RUN = {"run_id", "game", "level", "tried", "correct"}


def build_router(ctx: dict[str, Any]) -> APIRouter:
    router = APIRouter(prefix="/api/play", tags=["play"])
    lock, made = threading.Lock(), {}

    def store() -> PlayStore:
        with lock:
            if "store" not in made:
                made["store"] = PlayStore(Path(ctx["state_root"]) / "play.sqlite")
            return made["store"]

    def person(request: Request, *, writes: bool = False) -> str:
        ctx["require_user_actor"](request, "Personal progress belongs to the user")
        if ctx["is_guest"]():
            raise HTTPException(status_code=403, detail="Guest session keeps no progress")
        if writes and ctx["is_stopped"]():
            raise HTTPException(status_code=423, detail="STOP is latched")
        return ctx["active_profile_id"]()

    def answer(call, *args, **kw):
        try:
            return call(*args, **kw)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("")
    def play(request: Request):
        who = person(request)
        return {**store().progress(who), "needs": list(NEEDS), "games": store().choose(who)}

    @router.get("/for/{work}")
    def play_for(request: Request, work: str):
        return {"games": store().choose(person(request), work=work)}

    @router.post("/run")
    async def play_run(request: Request):
        who, body = person(request, writes=True), await ctx["read_json"](request, max_bytes=4096)
        if not _RUN <= set(body) <= _RUN | {"seconds"}:
            raise HTTPException(status_code=400, detail="body must be run_id, game, level, tried, correct and maybe seconds")
        return answer(store().record, who, **body)

    @router.put("/avoid")
    async def play_avoid(request: Request):
        who, body = person(request, writes=True), await ctx["read_json"](request, max_bytes=4096)
        if set(body) != {"avoid"}:
            raise HTTPException(status_code=400, detail="body must be exactly {avoid}")
        return {"avoid": answer(store().set_avoid, who, body["avoid"])}

    @router.delete("")
    def play_forget(request: Request):
        store().forget(person(request, writes=True))
        return {"ok": True}

    return router

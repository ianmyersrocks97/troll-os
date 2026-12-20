"""Focus 17 Lane 2: avatar routes (prefix /api/f17/avatar). Stateless: nothing to clear on a profile switch or guest entry."""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from scaffold.coordinator.f17_http import guard_auth, guard_user, read_json
from scaffold.harmonia_channels.avatar_puppet import avatar_status, lipsync_timeline

MAX_LIPSYNC_BODY = 16 * 1024


def build_router(ctx: dict[str, Any]) -> APIRouter:
    router = APIRouter(prefix="/api/f17/avatar", tags=["f17-avatar"])

    @router.get("/status")
    def f17_avatar_status(request: Request) -> dict[str, Any]:
        guard_auth(request, ctx)
        return avatar_status()

    @router.post("/lipsync")
    async def f17_avatar_lipsync(request: Request) -> dict[str, Any]:
        guard_user(request, ctx, private=False)
        body = await read_json(request, max_bytes=MAX_LIPSYNC_BODY, allowed=("text", "rate_cps"), required=("text",))
        kwargs = {"rate_cps": body["rate_cps"]} if "rate_cps" in body else {}
        try:
            return await asyncio.to_thread(lipsync_timeline, body["text"], **kwargs)
        except ValueError as exc:  # fixed messages that never echo input
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return router


__all__ = ["build_router"]

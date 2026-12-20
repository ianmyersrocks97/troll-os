"""Local-only profession drafts. No request has a persistence or side-effect path."""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from . import profession_studios as studios
from .f17_http import guard_mutating, guard_user, read_json

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"
MAX_BODY = 64 * 1024


def build_router(ctx: dict[str, Any]) -> APIRouter:
    gates = ctx["f17_gates"]
    require_user = ctx["require_user_actor"]
    ctx = {**ctx, "require_user_actor": lambda request, _: require_user(
        request, "M3: HIVE cannot use this Focus 18 route")}
    router = APIRouter(prefix="/api/f18/professions")
    headers = {"Cache-Control": "no-store"}

    @router.get("")
    def professions(request: Request):
        guard_user(request, ctx, private=True)
        return JSONResponse(studios.catalog(), headers=headers)

    @router.post("/run")
    async def preview(request: Request):
        guard_mutating(request, ctx)
        # Capture before consuming even the first byte. Stops, including a cleared stop, and privacy
        # resets advance this generation. No sensor is opened and no camera permission is required.
        token = gates.motion_ticket()
        generation, _ = gates.profile_snapshot(ctx["active_profile_id"])
        data = await read_json(request, max_bytes=MAX_BODY, any_keys=True, max_depth=5)
        try:
            result = await asyncio.to_thread(studios.run, data)
        except studios.InvalidDraft as exc:
            raise HTTPException(400, detail=str(exc), headers=headers) from None
        except (ImportError, OSError, RuntimeError, ValueError):
            # Neither vendor exceptions nor paths or field contents belong in a response or an event.
            raise HTTPException(503, detail="This local studio could not check the draft.", headers=headers) from None
        with gates.bound_profile(generation):
            if not gates.motion_current(token):
                raise HTTPException(409, detail="Studio session ended.", headers=headers)
            return JSONResponse(result, headers=headers)

    return router

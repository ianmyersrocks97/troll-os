"""Local P0 Circles. Only active user profiles can read or change the group graph."""
from __future__ import annotations

import asyncio
import sqlite3

from fastapi import APIRouter, HTTPException, Request

from scaffold.coordinator import circles
from scaffold.coordinator.f17_http import guard_mutating, guard_user, read_json
from scaffold.coordinator.routes_play import _NoStoreRoute

_FIELDS = {"action", "profile", "profile_generation"}.union(*circles.COMMANDS.values())


def build_router(ctx):
    router = APIRouter(prefix="/api/circles", tags=["circles"], route_class=_NoStoreRoute)
    gates = ctx["f17_gates"]

    def snapshot():
        return gates.profile_snapshot(ctx["active_profile_id"])

    def transact(who, body=None, stop_epoch=None):
        tasks = ctx["open_tasks"]()
        db = tasks.store.db
        try:
            tasks.for_intents(who[1])
            db.execute("BEGIN IMMEDIATE" if body is not None else "BEGIN")
            if body is None:
                result = circles.view(tasks, who[1])
            else:
                result = circles.change(tasks, who[1], body)
                if ctx["is_stopped"]():
                    raise HTTPException(423, "STOP is latched.")
            commit_guard = (gates.bound_profile(who[0]) if body is None
                            else gates.bound_action(who[0], stop_epoch))
            with commit_guard:
                db.commit()
                return {"ok": True, "data_class": "P0", "profile": who[1],
                        "profile_generation": who[0], **result}
        except PermissionError as error:
            raise HTTPException(403, str(error)) from None
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        except (sqlite3.Error, KeyError, TypeError):
            raise HTTPException(503, "The local circle library is unavailable. Nothing changed.") from None
        finally:
            if db.in_transaction:
                db.rollback()
            tasks.close()

    @router.get("")
    async def read(request: Request):
        guard_user(request, ctx, private=True)
        who = snapshot()
        result = await asyncio.to_thread(transact, who)
        with gates.bound_profile(who[0]):
            return result

    @router.post("")
    async def change(request: Request):
        guard_mutating(request, ctx)
        (profile_epoch, stop_epoch), profile = gates.action_snapshot(ctx["active_profile_id"])
        body = await read_json(request, max_bytes=2048, max_depth=3, allowed=_FIELDS, required=("profile", "action"))
        generation = body.pop("profile_generation", profile_epoch)
        if type(generation) is not int:
            raise HTTPException(400, "Use the integer profile generation returned by Circles.")
        if body.pop("profile") != profile or generation != profile_epoch:
            raise HTTPException(409, "The active profile changed. Reopen Circles.")
        return await asyncio.to_thread(transact, (profile_epoch, profile), body, stop_epoch)

    return router

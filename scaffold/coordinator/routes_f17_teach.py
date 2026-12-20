"""Focus 17 Lane 3 router: Teaching Studio under /api/f17/teach (contract focus17-contract.json, Rev 3).

build_router(ctx) needs check_origin, check_token, require_user_actor, is_guest, is_stopped, active_profile_id,
f17_gates and f17_teach_db; `today` (a callable) is optional and a date is never read from the request.
Blocking work runs in asyncio.to_thread. Private routes take the profile snapshot before their first await.
Student code is never run: there is no run route.
"""
from __future__ import annotations

import asyncio
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request

from scaffold.coordinator.f17_http import guard_auth, guard_mutating, guard_user, read_json
from scaffold.game_forge.project_schema import CalmDesignError
from scaffold.learning import teach_studio as ts
from scaffold.learning.teach_studio import TeachStore

BUSY = "teach store busy"
_NOT_FOUND = ("course not found", "lesson not found", "card not found", "no cards in this deck")
_REQUIRED_CTX = ("check_origin", "check_token", "require_user_actor", "is_guest", "is_stopped",
                 "active_profile_id", "f17_gates", "f17_teach_db")


async def _run(fn: Callable[..., Any], *args: Any) -> Any:
    """Run blocking work in a thread and map its errors to the contract statuses. No detail echoes input."""
    try:
        return await asyncio.to_thread(fn, *args)
    except CalmDesignError:
        raise HTTPException(status_code=400, detail=ts.CALM) from None
    except KeyError as exc:
        detail = exc.args[0] if exc.args and exc.args[0] in _NOT_FOUND else "not found"
        raise HTTPException(status_code=404, detail=detail) from None
    except sqlite3.OperationalError as exc:
        msg = str(exc).lower()
        if "locked" in msg or "busy" in msg:
            raise HTTPException(status_code=503, detail=BUSY) from None
        raise
    except ValueError as exc:  # CourseError included; every message raised here is fixed text
        raise HTTPException(status_code=400, detail=f"{type(exc).__name__}: {exc}"[:300]) from None


def build_router(ctx: dict[str, Any]) -> APIRouter:
    missing = [k for k in _REQUIRED_CTX if k not in ctx]
    if missing:
        raise KeyError("routes_f17_teach ctx is missing: " + ", ".join(missing))
    gates = ctx["f17_gates"]
    store = TeachStore(Path(ctx["f17_teach_db"]), today=ctx.get("today") or date.today)
    router = APIRouter(prefix="/api/f17/teach", tags=["f17-teach"])

    def snapshot() -> tuple[int, str]:
        return gates.profile_snapshot(ctx["active_profile_id"])

    @router.get("/status")
    async def status(request: Request) -> dict[str, Any]:
        guard_auth(request, ctx)
        return {"ok": True, "tool": "f17_teach", "courses": ts.list_courses(), "code_sandbox": ts.sandbox_status(),
                "srs_ready": True, "anki_export_formats": ["tsv"], "plotter": "canvas", "x51_calm": True,
                "paid_usd": 0.0, "handsfree_level": "H3", "data_class_max": "P0"}

    @router.get("/courses/{course_id}")
    async def course(course_id: str, request: Request) -> dict[str, Any]:
        guard_user(request, ctx, private=False)
        return {"ok": True, "course": await _run(ts.get_course, course_id)}

    @router.post("/courses/validate")
    async def validate(request: Request) -> dict[str, Any]:
        guard_user(request, ctx, private=False)
        body = await read_json(request, max_bytes=262144, allowed={"course"}, required={"course"})
        c = await _run(ts.validate_course, body["course"])
        return {"ok": True, "course_id": c["id"], "lesson_count": len(c["lessons"]),
                "step_count": sum(len(lesson["steps"]) for lesson in c["lessons"])}

    @router.get("/exercises")
    async def exercises(request: Request) -> dict[str, Any]:
        guard_user(request, ctx, private=False)
        return {"ok": True, "exercises": ts.list_exercises()}

    @router.post("/plot")
    async def plot(request: Request) -> dict[str, Any]:
        guard_user(request, ctx, private=False)
        body = await read_json(request, max_bytes=4096, allowed={"expr", "x_min", "x_max", "n"}, required={"expr"})
        return await _run(ts.plot_samples, body["expr"], body.get("x_min", -10), body.get("x_max", 10),
                          body.get("n", 201))

    @router.post("/cards/add")
    async def cards_add(request: Request) -> dict[str, Any]:
        guard_mutating(request, ctx)
        gen, pid = snapshot()
        body = await read_json(request, max_bytes=8192, allowed={"deck", "front", "back", "tags"},
                               required=("deck", "front", "back"))
        return await _run(store.add_card, pid, gen, gates, body["deck"], body["front"], body["back"],
                          body.get("tags", []))

    @router.post("/cards/review")
    async def cards_review(request: Request) -> dict[str, Any]:
        guard_mutating(request, ctx)
        gen, pid = snapshot()
        body = await read_json(request, max_bytes=4096, allowed={"card_id", "grade"}, required=("card_id", "grade"))
        return await _run(store.review, pid, gen, gates, body["card_id"], body["grade"])

    @router.get("/cards/due")
    async def cards_due(request: Request) -> dict[str, Any]:
        guard_user(request, ctx, private=True)
        gen, pid = snapshot()
        q = request.query_params
        decks = q.getlist("deck")
        if set(q.keys()) != {"deck"} or len(decks) != 1:  # spoof keys (today, profile_id, ...) are refused
            raise HTTPException(status_code=400, detail="exactly one query parameter is allowed: deck")
        try:
            deck = ts.deck_name(decks[0])
        except CalmDesignError:
            raise HTTPException(status_code=400, detail=ts.CALM) from None
        except ValueError:
            raise HTTPException(status_code=400, detail=ts.E_DECK) from None
        return {"ok": True, "deck": deck, "cards": await _run(store.due, pid, gen, gates, deck)}

    @router.post("/cards/export")
    async def cards_export(request: Request) -> dict[str, Any]:
        guard_user(request, ctx, private=True)
        gen, pid = snapshot()
        body = await read_json(request, max_bytes=4096, allowed={"deck"}, required={"deck"})
        return await _run(store.export_anki_text, pid, gen, gates, body["deck"])

    @router.post("/lesson/package")
    async def lesson_package(request: Request) -> dict[str, Any]:
        guard_user(request, ctx, private=False)
        body = await read_json(request, max_bytes=4096, allowed={"course_id", "lesson_id"},
                               required=("course_id", "lesson_id"))
        if type(body["course_id"]) is not str or type(body["lesson_id"]) is not str:
            raise HTTPException(status_code=400, detail="course_id and lesson_id must be strings")
        return await _run(ts.package_lesson, body["course_id"], body["lesson_id"])

    return router

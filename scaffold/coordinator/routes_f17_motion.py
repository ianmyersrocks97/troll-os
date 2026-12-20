"""Focus 17 Lane 1 router: the motion gate in front of gesture detection and rep counting (prefix /api/f17/motion).

Charter enforcement (§12): 3A landmarks only (no pixels, nothing kept: frames live in RAM for one request), 3B no
network and no model, M3 user actor only for analysis, M4 the STOP latch answers 423 before anything else. Every
transient fact is owned by `f17_http.F17Gates`; this module keeps none. It never calls Membrane, approvals or overrides.

Order for a POST (the generation ticket is taken before the first await, GPT r3 I17, so a close that lands while the
body or the sensor is still being read voids the request even if the camera is switched on again meanwhile):
guard_mutating (401 / 423 / 403) -> motion_ticket -> read_json (400 / 413) -> parse (400) -> admit_motion (409)
-> analysis in a worker thread -> publish_motion (409 if a close won) -> response.
"""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from scaffold.coordinator.f17_http import (
    GateClosed, MOTION_CLOSED_DETAIL, guard_auth, guard_mutating, read_json,
)
from scaffold.harmonia_channels.motion_session import (
    CameraKilledError, check_aspect, check_mode, count_reps, detect_gestures, motion_status, parse_hand_frames,
    parse_pose_frames,
)

MAX_DETECT_BYTES = 1048576
MAX_REPS_BYTES = 2097152
REQUIRED_CTX = ("check_origin", "check_token", "require_user_actor", "is_guest", "is_stopped", "get_sensors", "f17_gates")


def build_router(ctx: dict[str, Any]) -> APIRouter:
    for key in REQUIRED_CTX:
        ctx[key]  # noqa: B018 - a missing key must raise KeyError at build time
    gates = ctx["f17_gates"]
    router = APIRouter(prefix="/api/f17/motion")

    def camera_on() -> Any:
        return ctx["get_sensors"]().status()["sensors"]["camera"]["enabled"]

    async def run(request: Request, *, max_bytes: int, allowed: tuple[str, ...], required: tuple[str, ...], check: Any, analyse: Any) -> dict[str, Any]:
        guard_mutating(request, ctx)
        ticket = gates.motion_ticket()  # before the first await
        body = await read_json(request, max_bytes=max_bytes, allowed=allowed, required=required)
        try:
            args = check(body)
        except ValueError as exc:  # messages never carry a frame value
            raise HTTPException(status_code=400, detail=str(exc)) from None
        gen = await asyncio.to_thread(gates.admit_motion, camera_on, ticket=ticket)

        def work() -> dict[str, Any]:
            result = analyse(args, lambda: gates.motion_current(gen))
            with gates.publish_motion(gen):
                return result

        try:
            return await asyncio.to_thread(work)
        except CameraKilledError:
            raise GateClosed(MOTION_CLOSED_DETAIL) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    def check_detect(body: dict[str, Any]) -> tuple[Any, float]:
        parse_hand_frames(body["frames"])
        return body["frames"], check_aspect(body.get("aspect", 1.0))

    def check_reps(body: dict[str, Any]) -> tuple[str, Any]:
        mode = check_mode(body["mode"])
        parse_pose_frames(body["frames"])
        return mode, body["frames"]

    @router.get("/status")
    async def status(request: Request) -> dict[str, Any]:
        guard_auth(request, ctx)
        return motion_status(gates.public_state()["analysis_open"])

    @router.post("/gestures/detect")
    async def gestures_detect(request: Request) -> dict[str, Any]:
        return await run(request, max_bytes=MAX_DETECT_BYTES, allowed=("frames", "aspect"), required=("frames",), check=check_detect,
                         analyse=lambda a, current: detect_gestures(a[0], aspect=a[1], still_current=current))

    @router.post("/reps/count")
    async def reps_count(request: Request) -> dict[str, Any]:
        return await run(request, max_bytes=MAX_REPS_BYTES, allowed=("mode", "frames"), required=("mode", "frames"), check=check_reps,
                         analyse=lambda a, current: count_reps(a[0], a[1], still_current=current))

    return router

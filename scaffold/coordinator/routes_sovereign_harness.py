"""Sovereign harness status route (read-only): GET /api/sovereign-harness/status.

Origin + token auth like every other read route. The work runs in a worker thread (asyncio.to_thread) so
/api/stop is never blocked. The payload comes from scaffold/v4_runtime/harness_status.py: the loopback
harness gateway health (127.0.0.1:8787), the last audit findings from its telemetry and the last
frozen-snapshot verifier receipt. No model call, no remote call, paid_usd 0.
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable

from fastapi import APIRouter, Request


def build_router(ctx: dict[str, Any]) -> APIRouter:
    router = APIRouter(prefix="/api/sovereign-harness", tags=["sovereign-harness"])
    check_origin = ctx["check_origin"]
    check_token = ctx["check_token"]
    status_fn: Callable[[], dict[str, Any]] | None = ctx.get("sovereign_harness_status")

    @router.get("/status")
    async def sovereign_harness_status(request: Request) -> dict[str, Any]:
        check_origin(request)
        check_token(request)
        fn = status_fn
        if fn is None:
            from scaffold.v4_runtime.harness_status import harness_status as fn
        try:
            return await asyncio.to_thread(fn)
        except Exception as exc:  # noqa: BLE001 - report, never 500 the panel
            return {"schema": "hive.sovereign_harness.status/v1", "source": "live", "paid_usd": 0.0,
                    "error": f"{type(exc).__name__}"[:120],
                    "gateway": {"status": "error"}, "audit": {"status": "NOT_RUN"},
                    "verifier": {"status": "NOT_RUN"}}

    return router

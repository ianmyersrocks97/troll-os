"""Gated local P0 ops routes (finance CSV/envelopes/reconcile + contacts + private workout log).

Follows routes_play.py / F17Gates security discipline:
- User actor only; HIVE and guest sessions get 403.
- STOP latch returns 423 on mutations (play/ops/F17 route family convention).
- Every response sets Cache-Control: no-store and data_class: P0.
- Mutations require profile matching the active profile captured before reading the body (409 on mismatch).
- Lazy imports preserve scaffold.coordinator.server strict lazy-import invariant.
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

_NO_STORE = {"Cache-Control": "no-store"}


class _NoStoreRoute(APIRoute):
    """Ensure every response — including 4xx/5xx HTTPExceptions — carries Cache-Control: no-store."""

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
_EXTERNAL_HOLD = (
    {"app": "Actual Budget", "licence": "MIT", "pin": "PINNED_NOT_PULLED (v26.12.0-alpine)", "port": "127.0.0.1:18610", "legal": "HOLD (D13)"},
    {"app": "wger", "licence": "Network copyleft (D13 counsel hold)", "pin": "PINNED_NOT_PULLED (2.7.0)", "port": "127.0.0.1:18650", "legal": "HOLD (D13)"},
    {"app": "Bigcapital", "licence": "Network copyleft (D13 counsel hold)", "pin": "KEEP_EXTERNAL (HIVE-488)", "port": "127.0.0.1:8085", "legal": "HOLD (D13)"},
    {"app": "Firefly III", "licence": "Network copyleft (D13 counsel hold)", "pin": "REJECTED_DUPLICATE", "legal": "HOLD (D13)"},
    {"app": "Dolibarr", "licence": "GPL-3.0", "pin": "HOLD_UNTIL_NEEDED", "legal": "HOLD (D13)"},
    {"app": "ERPNext", "licence": "GPL-3.0", "pin": "HOLD_UNTIL_NEEDED", "legal": "HOLD (D13)"},
    {"app": "Twenty CRM", "licence": "Mixed network copyleft + Enterprise + MIT (D13 counsel hold)", "pin": "HOLD_UNTIL_NEEDED", "legal": "HOLD (D13)"},
)


def build_router(ctx: dict[str, Any]) -> APIRouter:
    router = APIRouter(prefix="/api/ops", tags=["ops"], route_class=_NoStoreRoute)
    gates, lock, made = ctx["f17_gates"], threading.Lock(), {}

    def finance_store():
        with lock:
            if "finance" not in made:
                from scaffold.adapters_factory.ops_finance import LocalFinanceStore

                made["finance"] = LocalFinanceStore(Path(ctx["state_root"]) / "ops_finance.sqlite")
            return made["finance"]

    def personal_store():
        with lock:
            if "personal" not in made:
                from scaffold.adapters_factory.ops_contacts import LocalPersonalOpsStore

                made["personal"] = LocalPersonalOpsStore(Path(ctx["state_root"]) / "ops_personal.sqlite")
            return made["personal"]

    def person() -> tuple[int, str]:
        return gates.profile_snapshot(ctx["active_profile_id"])

    def same(who: tuple[int, str], body: dict[str, Any]) -> dict[str, Any]:
        if body.pop("profile") != who[1]:
            raise HTTPException(status_code=409, detail="active profile does not match request profile")
        return body

    async def run(store_fn, who: tuple[int, str], method: str, *args: Any, writes: bool = False, **kw: Any) -> Any:
        def work() -> Any:
            if writes and ctx["is_stopped"]():
                raise HTTPException(status_code=423, detail="STOP is latched")
            return getattr(store_fn(), method)(who[1], *args, guard=gates.bound_profile(who[0]), **kw)

        try:
            return await asyncio.to_thread(work)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail=f"ops store error: {type(exc).__name__}") from None

    @router.get("/status")
    async def ops_status(request: Request, response: Response, month: str | None = None):
        guard_user(request, ctx, private=True)
        response.headers.update(_NO_STORE)
        who = person()
        envelopes = await run(finance_store, who, "envelope_summary", month=month)
        resolved_month = (
            month.strip()
            if isinstance(month, str) and month.strip()
            else (envelopes[0]["month"] if envelopes else await asyncio.to_thread(lambda: finance_store().current_month()))
        )
        counts = await run(personal_store, who, "summary_counts")
        return {
            "ok": True,
            "data_class": "P0",
            "profile": who[1],
            "month": resolved_month,
            "network_allowed": False,
            "posting_allowed": False,
            "historical_scores_untouched": True,
            "envelopes": envelopes,
            "counts": counts,
            "external_apps": list(_EXTERNAL_HOLD),
        }

    # ---- Finance (P0 local) ----------------------------------------------------------------
    @router.get("/finance/export")
    async def finance_export(request: Request, response: Response):
        guard_user(request, ctx, private=True)
        response.headers.update(_NO_STORE)
        who = person()
        data = await run(finance_store, who, "export_profile")
        return {"ok": True, "profile": who[1], **data}

    @router.post("/finance/envelopes")
    async def finance_envelope(request: Request, response: Response):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        who = person()
        body = await read_json(
            request,
            max_bytes=4096,
            allowed=("profile", "envelope_id", "name", "monthly_cap_cents"),
            required=("profile", "envelope_id", "name", "monthly_cap_cents"),
        )
        res = await run(finance_store, who, "upsert_envelope", writes=True, **same(who, body))
        return {"ok": True, **res}

    @router.post("/finance/import-csv")
    async def finance_import_csv(request: Request, response: Response):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        who = person()
        body = await read_json(
            request,
            max_bytes=600_000,
            allowed=("profile", "csv_text", "account_name"),
            required=("profile", "csv_text"),
        )
        clean = same(who, body)
        csv_text = clean.pop("csv_text")
        res = await run(finance_store, who, "import_csv", csv_text, writes=True, **clean)
        return {"ok": True, **res}

    @router.post("/finance/reconcile")
    async def finance_reconcile(request: Request, response: Response):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        who = person()
        body = await read_json(
            request,
            max_bytes=4096,
            allowed=("profile", "account_name", "opening_cents", "closing_cents", "date_from", "date_to"),
            required=("profile", "account_name", "opening_cents", "closing_cents"),
        )
        res = await run(finance_store, who, "reconcile", writes=True, **same(who, body))
        return {"ok": True, **res}

    @router.delete("/finance")
    async def finance_forget(request: Request, response: Response):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        who = person()
        await run(finance_store, who, "forget_profile", writes=True)
        return {"ok": True, "data_class": "P0"}

    # ---- Contacts (P0 local) ---------------------------------------------------------------
    @router.get("/contacts")
    async def contacts_list(request: Request, response: Response, q: str | None = None, due_before: str | None = None, limit: int = 200):
        guard_user(request, ctx, private=True)
        response.headers.update(_NO_STORE)
        who = person()
        items = await run(personal_store, who, "list_contacts", q=q, due_before=due_before, limit=limit)
        return {"ok": True, "data_class": "P0", "profile": who[1], "contacts": items}

    @router.post("/contacts")
    async def contacts_upsert(request: Request, response: Response):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        who = person()
        body = await read_json(
            request,
            max_bytes=8192,
            allowed=("profile", "contact_id", "display_name", "email", "phone", "org", "notes", "follow_up_date"),
            required=("profile", "contact_id", "display_name"),
        )
        res = await run(personal_store, who, "upsert_contact", writes=True, **same(who, body))
        return {"ok": True, **res}

    @router.delete("/contacts/{contact_id}")
    async def contacts_delete(request: Request, response: Response, contact_id: str):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        who = person()
        deleted = await run(personal_store, who, "delete_contact", contact_id, writes=True)
        return {"ok": True, "data_class": "P0", "deleted": deleted}

    # ---- Private Workout Log (P0 local) ----------------------------------------------------
    @router.get("/workouts")
    async def workouts_list(request: Request, response: Response, limit: int = 200):
        guard_user(request, ctx, private=True)
        response.headers.update(_NO_STORE)
        who = person()
        items = await run(personal_store, who, "list_workouts", limit=limit)
        return {"ok": True, "data_class": "P0", "profile": who[1], "historical_scores_untouched": True, "workouts": items}

    @router.post("/workouts")
    async def workouts_log(request: Request, response: Response):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        who = person()
        body = await read_json(
            request,
            max_bytes=4096,
            allowed=("profile", "entry_id", "logged_date", "movement", "reps", "sets", "duration_s", "notes"),
            required=("profile", "entry_id", "logged_date", "movement"),
        )
        res = await run(personal_store, who, "log_workout", writes=True, **same(who, body))
        return {"ok": True, **res}

    @router.delete("/workouts/{entry_id}")
    async def workouts_delete(request: Request, response: Response, entry_id: str):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        who = person()
        deleted = await run(personal_store, who, "delete_workout", entry_id, writes=True)
        return {"ok": True, "data_class": "P0", "deleted": deleted}

    @router.get("/personal/export")
    async def personal_export(request: Request, response: Response):
        guard_user(request, ctx, private=True)
        response.headers.update(_NO_STORE)
        who = person()
        data = await run(personal_store, who, "export_profile")
        return {"ok": True, "profile": who[1], **data}

    @router.delete("/personal")
    async def personal_forget(request: Request, response: Response):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        who = person()
        await run(personal_store, who, "forget_profile", writes=True)
        return {"ok": True, "data_class": "P0"}

    return router

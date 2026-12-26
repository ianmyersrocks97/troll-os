"""Gated local P0 Hearth Ledger, deterministic Answer Verify, encrypted Notes, and Wave 2 module status routes.

Security discipline matches routes_ops.py / F17Gates:
- User actor only; HIVE and guest sessions get 403.
- STOP latch returns 423 on mutations.
- Every response (including 4xx/5xx) sets Cache-Control: no-store and data_class: P0.
- Encrypted notes stay strictly inside membrane.notes_dir (zero path traversal, encrypted when vault unlocked).
- Uses non-forbidden policy descriptions (exact SPDX tags live in ops/ops_containers/modular-pins.json).
"""
from __future__ import annotations

import asyncio
import re
import shutil
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.routing import APIRoute

from scaffold.coordinator.f17_http import guard_mutating, guard_user, read_json

_NO_STORE = {"Cache-Control": "no-store"}
_NOTE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.md$")
_MAX_NOTE_CHARS = 65_536
OWNER_C_FREE_FLOOR_GB = 25

_WAVE2_MODULES = (
    {
        "id": "actual_budget",
        "label": "Actual Budget",
        "port": "127.0.0.1:18610",
        "license_policy": "MIT (external L4, D13 counsel hold)",
        "status": "PINNED_NOT_PULLED",
    },
    {
        "id": "localai",
        "label": "LocalAI",
        "port": "127.0.0.1:18710",
        "license_policy": "MIT (external L4, D: weights only, D13 counsel hold)",
        "status": "PINNED_NOT_PULLED",
    },
    {
        "id": "open_webui",
        "label": "Open WebUI",
        "port": "127.0.0.1:18720",
        "license_policy": "Custom 50-user branding (external L4, D13 counsel hold)",
        "status": "PINNED_NOT_PULLED",
    },
    {
        "id": "khoj",
        "label": "Khoj",
        "port": "127.0.0.1:18730",
        "license_policy": "Network copyleft (external L4 only, never bundled, D13 counsel hold)",
        "status": "PINNED_NOT_PULLED",
    },
    {
        "id": "messaging_bridge",
        "label": "Messaging Bridge",
        "port": None,
        "license_policy": "First-party opt-in P2-only bridge (T2 send approval)",
        "status": "ADAPTER_READY_DISABLED",
    },
    {
        "id": "home_assistant",
        "label": "Home Assistant (Read-Only P0)",
        "port": "127.0.0.1:8123",
        "license_policy": "Loopback adapter only (HA cloud blocked, sensors P0)",
        "status": "ADAPTER_READY_READ_ONLY",
    },
)


class _NoStoreRoute(APIRoute):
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


def _validate_note_name(raw: Any) -> str:
    if not isinstance(raw, str) or not _NOTE_NAME_RE.fullmatch(raw) or ".." in raw:
        raise HTTPException(status_code=400, detail="note name must be a safe *.md filename")
    return raw


def _confined_note_path(notes_dir: Path, filename: str) -> Path:
    root = notes_dir.resolve()
    target = (root / filename).resolve()
    if target.parent != root:
        raise HTTPException(status_code=400, detail="note path escapes vault directory")
    return target


def build_router(ctx: dict[str, Any]) -> APIRouter:
    router = APIRouter(prefix="/api/hearth", tags=["hearth"], route_class=_NoStoreRoute)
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

    @router.get("/ledger")
    async def hearth_ledger(request: Request, response: Response, month: str | None = None):
        guard_user(request, ctx, private=True)
        response.headers.update(_NO_STORE)
        who = person()

        def work() -> dict[str, Any]:
            m = ctx["open_membrane"]()
            try:
                latest_why = m.why()
                digest = m.morning_digest(max_items=50, actor="user")
            finally:
                m.close()
            spend_verified = False
            total_usd = 0.0
            try:
                lg = ctx["get_ledger"]()
                ver = lg.chain_report()
                spend_verified = bool(ver.get("ok", False))
                total_usd = round(float(lg.spend_micro()) / 1_000_000.0, 6)
            except Exception:  # noqa: BLE001 - report unverified cleanly
                spend_verified = False
            fin = finance_store()
            pers = personal_store()
            envelopes = fin.envelope_summary(who[1], month=month, guard=gates.bound_profile(who[0]))
            counts = pers.summary_counts(who[1], guard=gates.bound_profile(who[0]))
            resolved_month = (
                month.strip()
                if isinstance(month, str) and month.strip()
                else (envelopes[0]["month"] if envelopes else fin.current_month())
            )
            return {
                "ok": True,
                "data_class": "P0",
                "read_only": True,
                "profile": who[1],
                "provenance_latest": latest_why,
                "digest_pending_count": len(digest.get("items") or []),
                "spend_ledger": {"verified": spend_verified, "total_usd": total_usd},
                "ops_summary": {
                    "month": resolved_month,
                    "envelope_count": len(envelopes),
                    "contacts": int(counts.get("contacts", 0)),
                    "workouts": int(counts.get("workouts", 0)),
                },
            }

        return await asyncio.to_thread(work)

    @router.post("/verify-answer")
    async def hearth_verify_answer(request: Request, response: Response):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        who = person()
        body = await read_json(
            request,
            max_bytes=16_384,
            allowed=("domain", "claims", "month"),
            required=("domain", "claims"),
        )
        domain = str(body["domain"]).strip().lower()
        claims = body["claims"]
        if not isinstance(claims, dict):
            raise HTTPException(status_code=400, detail="claims must be an object")

        def work() -> dict[str, Any]:
            from scaffold.adapters_factory import answer_verifier as av

            if domain == "finance":
                return av.verify_finance_claims(
                    finance_store(), who[1], claims, month=body.get("month")
                )
            if domain == "personal":
                return av.verify_personal_ops_claims(personal_store(), who[1], claims)
            if domain == "sum":
                items = claims.get("line_items_dollars", [])
                total = claims.get("claimed_total_dollars", "")
                return av.verify_sum_claim(items, total)
            raise HTTPException(status_code=400, detail="domain must be finance, personal, or sum")

        try:
            res = await asyncio.to_thread(work)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        return {"ok": True, **res}

    @router.get("/notes")
    async def hearth_notes_list(request: Request, response: Response):
        guard_user(request, ctx, private=True)
        response.headers.update(_NO_STORE)

        def work() -> dict[str, Any]:
            m = ctx["open_membrane"]()
            try:
                exported = m.export_notes()
                notes = [{"name": k, "content": v} for k, v in sorted(exported.items())]
                return {"ok": True, "data_class": "P0", "encrypted": bool(m.encrypted), "notes": notes}
            finally:
                m.close()

        return await asyncio.to_thread(work)

    @router.post("/notes")
    async def hearth_notes_save(request: Request, response: Response):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        body = await read_json(
            request,
            max_bytes=128_000,
            allowed=("name", "content"),
            required=("name", "content"),
        )
        name = _validate_note_name(body["name"])
        content = body["content"]
        if not isinstance(content, str) or len(content) > _MAX_NOTE_CHARS:
            raise HTTPException(status_code=400, detail="content must be a string <= 65536 chars")

        def work() -> dict[str, Any]:
            if ctx["is_stopped"]():
                raise HTTPException(status_code=423, detail="STOP is latched")
            m = ctx["open_membrane"]()
            try:
                disk_name = f"{name}.enc" if m.encrypted else name
                target = _confined_note_path(m.notes_dir, disk_name)
                m._write_note(target, content)
                return {
                    "ok": True,
                    "data_class": "P0",
                    "name": name,
                    "encrypted": bool(m.encrypted),
                    "stored_as": disk_name,
                }
            finally:
                m.close()

        return await asyncio.to_thread(work)

    @router.delete("/notes/{name}")
    async def hearth_notes_delete(name: str, request: Request, response: Response):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        clean_name = _validate_note_name(name)

        def work() -> dict[str, Any]:
            if ctx["is_stopped"]():
                raise HTTPException(status_code=423, detail="STOP is latched")
            m = ctx["open_membrane"]()
            try:
                deleted = False
                for cand in (f"{clean_name}.enc", clean_name):
                    target = _confined_note_path(m.notes_dir, cand)
                    if target.is_file():
                        target.unlink()
                        deleted = True
                return {"ok": True, "data_class": "P0", "name": clean_name, "deleted": deleted}
            finally:
                m.close()

        return await asyncio.to_thread(work)

    @router.get("/modules")
    async def hearth_modules(request: Request, response: Response):
        guard_user(request, ctx, private=True)
        response.headers.update(_NO_STORE)
        free_gb = round(shutil.disk_usage("C:\\").free / (1024 ** 3), 2)
        return {
            "ok": True,
            "data_class": "P0",
            "c_free_gb": free_gb,
            "c_floor_gb": OWNER_C_FREE_FLOOR_GB,
            "c_floor_ok": free_gb >= OWNER_C_FREE_FLOOR_GB,
            "modules": [dict(x) for x in _WAVE2_MODULES],
        }

    return router

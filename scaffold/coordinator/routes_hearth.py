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
import json
import re
import shutil
import sqlite3
import sys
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
_ALLOWED_MODULE_STATUSES = frozenset({
    "PINNED_NOT_PULLED",
    "PULLED",
    "RUNNING",
    "STOPPED",
    "DEGRADED",
    "ADAPTER_READY_DISABLED",
    "ADAPTER_READY_READ_ONLY",
    "BLOCKED",
})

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


def _profile_note_prefix(profile_id: str) -> str:
    return f"hearth-{profile_id}-"


def _load_module_receipt_statuses(receipt_path: Path) -> dict[str, str]:
    if not receipt_path.is_file():
        return {}
    try:
        data = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("modules"), dict):
        return {}
    out: dict[str, str] = {}
    for mod_id, entry in data["modules"].items():
        if isinstance(mod_id, str) and isinstance(entry, dict):
            st = entry.get("status")
            if isinstance(st, str) and st in _ALLOWED_MODULE_STATUSES:
                out[mod_id] = st
    return out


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
                batched = m.list_proposals_bounded("batched", limit=1)
            finally:
                m.close()
            spend_verified = False
            total_usd: float | None = None
            try:
                lg = ctx["get_ledger"]()
                ver = lg.chain_report()
                spend_verified = bool(ver.get("ok", False))
                total_usd = round(float(lg.spend_micro()) / 1_000_000.0, 6)
            except Exception:  # noqa: BLE001 - report unverified cleanly
                spend_verified = False
                total_usd = None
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
                "digest_pending_count": int(batched["total"]),
                "spend_ledger": {"verified": spend_verified, "total_usd": total_usd},
                "ops_summary": {
                    "month": resolved_month,
                    "envelope_count": len(envelopes),
                    "contacts": int(counts.get("contacts", 0)),
                    "workouts": int(counts.get("workouts", 0)),
                },
            }

        try:
            return await asyncio.to_thread(work)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail=f"hearth store error: {type(exc).__name__}") from None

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
                unknown = sorted(set(claims) - {"line_items_dollars", "claimed_total_dollars"})
                if unknown:
                    raise ValueError(f"unknown keys in sum claims: {unknown}")
                if "line_items_dollars" not in claims or "claimed_total_dollars" not in claims:
                    raise ValueError("sum claims require line_items_dollars and claimed_total_dollars")
                return av.verify_sum_claim(claims["line_items_dollars"], claims["claimed_total_dollars"])
            raise HTTPException(status_code=400, detail="domain must be finance, personal, or sum")

        try:
            res = await asyncio.to_thread(work)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail=f"hearth store error: {type(exc).__name__}") from None
        return {"ok": True, **res}

    @router.get("/notes")
    async def hearth_notes_list(request: Request, response: Response):
        guard_user(request, ctx, private=True)
        response.headers.update(_NO_STORE)
        who = person()
        prefix = _profile_note_prefix(who[1])

        def work() -> dict[str, Any]:
            m = ctx["open_membrane"]()
            try:
                with gates.bound_profile(who[0]):
                    exported = m.export_notes()
                    notes = [
                        {"name": k[len(prefix):], "content": v}
                        for k, v in sorted(exported.items())
                        if k.startswith(prefix)
                    ]
                    return {
                        "ok": True,
                        "data_class": "P0",
                        "profile": who[1],
                        "encrypted": bool(m.encrypted),
                        "notes": notes,
                    }
            finally:
                m.close()

        try:
            return await asyncio.to_thread(work)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail=f"hearth store error: {type(exc).__name__}") from None

    @router.post("/notes")
    async def hearth_notes_save(request: Request, response: Response):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        who = person()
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
        prefix = _profile_note_prefix(who[1])

        def work() -> dict[str, Any]:
            if ctx["is_stopped"]():
                raise HTTPException(status_code=423, detail="STOP is latched")
            m = ctx["open_membrane"]()
            try:
                if not m.encrypted:
                    raise HTTPException(
                        status_code=409,
                        detail="unlock vault first: private notes require an unlocked encrypted vault",
                    )
                with gates.bound_profile(who[0]):
                    scoped = f"{prefix}{name}"
                    disk_name = f"{scoped}.enc"
                    target = _confined_note_path(m.notes_dir, disk_name)
                    m._write_note(target, content)
                    plain_twin = _confined_note_path(m.notes_dir, scoped)
                    if plain_twin.is_file():
                        plain_twin.unlink(missing_ok=True)
                    return {
                        "ok": True,
                        "data_class": "P0",
                        "profile": who[1],
                        "name": name,
                        "encrypted": True,
                        "stored_as": disk_name,
                    }
            finally:
                m.close()

        try:
            return await asyncio.to_thread(work)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail=f"hearth store error: {type(exc).__name__}") from None

    @router.delete("/notes/{name}")
    async def hearth_notes_delete(name: str, request: Request, response: Response):
        guard_mutating(request, ctx)
        response.headers.update(_NO_STORE)
        who = person()
        clean_name = _validate_note_name(name)
        prefix = _profile_note_prefix(who[1])

        def work() -> dict[str, Any]:
            if ctx["is_stopped"]():
                raise HTTPException(status_code=423, detail="STOP is latched")
            m = ctx["open_membrane"]()
            try:
                with gates.bound_profile(who[0]):
                    scoped = f"{prefix}{clean_name}"
                    deleted = False
                    for cand in (f"{scoped}.enc", scoped):
                        target = _confined_note_path(m.notes_dir, cand)
                        if target.is_file():
                            target.unlink()
                            deleted = True
                    return {
                        "ok": True,
                        "data_class": "P0",
                        "profile": who[1],
                        "name": clean_name,
                        "deleted": deleted,
                    }
            finally:
                m.close()

        try:
            return await asyncio.to_thread(work)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail=f"hearth store error: {type(exc).__name__}") from None

    @router.get("/modules")
    async def hearth_modules(request: Request, response: Response):
        guard_user(request, ctx, private=True)
        response.headers.update(_NO_STORE)
        reader = ctx.get("c_free_gb_reader")
        if callable(reader):
            raw_free = reader()
            free_gb = round(float(raw_free), 2) if raw_free is not None else None
        elif sys.platform == "win32":
            free_gb = round(shutil.disk_usage("C:\\").free / (1024 ** 3), 2)
        else:
            free_gb = None
        receipt_path = (
            Path(ctx["wave2_receipt_path"])
            if ctx.get("wave2_receipt_path")
            else (Path(ctx["state_root"]) / "wave2_modules_receipt.json")
        )
        overrides = _load_module_receipt_statuses(receipt_path)
        modules = []
        for entry in _WAVE2_MODULES:
            copy = dict(entry)
            if copy["id"] in overrides:
                copy["status"] = overrides[copy["id"]]
            modules.append(copy)
        return {
            "ok": True,
            "data_class": "P0",
            "c_free_gb": free_gb,
            "c_floor_gb": OWNER_C_FREE_FLOOR_GB,
            "c_floor_ok": (free_gb >= OWNER_C_FREE_FLOOR_GB) if free_gb is not None else None,
            "modules": modules,
        }

    return router

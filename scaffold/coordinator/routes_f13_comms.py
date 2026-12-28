"""Focus 13 Wave 1 — Lane 3: Coordinator APIRouter for Encrypted Mail, Contacts & Calendar Desk.

Mounts under /api/f13/comms via build_router(ctx).
Strictly lazy imports of scaffold.stage6 / scaffold.workspace so importing this router never
pulls heavy or stage6 modules into coordinator startup until endpoints are called.

Security invariants enforced on every endpoint:
- check_origin + check_token + Charter M3 require_user_actor (HIVE actor refused with 403)
- Guest Mode fail-closed: 403 on all writes, vault unlock, and private P0 reads
- STOP latch: 423 on all mutations
- Outbound send proposals ALWAYS route through Harmonia T2 Proposal (risk_tier=2, effect_kind='outbound')
  and are blocked (403) whenever offline_switch is ON or per-profile accounts_enabled is False
- Meeting minutes strictly require consent_recorded=True (403 otherwise)
- Zero raw network/SMTP/IMAP sockets inside Coordinator (AppArmor denies inet/inet6)
"""
from __future__ import annotations

import asyncio
import inspect
import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request


def _eval_flag(val: Any) -> bool:
    if callable(val):
        return bool(val())
    return bool(val)


def _resolve_accounts_enabled(ctx: dict[str, Any], profile_id: str) -> bool:
    """Resolve per-profile accounts_enabled setting via ctx['get_profile_setting'], defaulting False."""
    from scaffold.stage6.side_tasks_and_drafts import get_accounts_enabled

    getter = ctx.get("get_profile_setting")
    if getter is None:
        return False
    if isinstance(getter, dict):
        return get_accounts_enabled(getter)
    if not callable(getter):
        return False

    raw: Any = False
    try:
        sig = inspect.signature(getter)
        params = [
            p
            for p in sig.parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
        has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        param_names = [p.name for p in params]
        if has_varargs or len(params) >= 3:
            raw = getter("accounts_enabled", False, profile_id)
        elif has_varkw:
            raw = getter("accounts_enabled", False, profile_id=profile_id)
        elif len(params) == 2:
            if param_names[0] == "profile_id":
                raw = getter(profile_id, "accounts_enabled")
            else:
                raw = getter("accounts_enabled", False)
        elif len(params) == 1:
            raw = getter("accounts_enabled")
        else:
            raw = getter()
    except TypeError:
        for call_args in (
            ("accounts_enabled", False, profile_id),
            ("accounts_enabled", False),
            ("accounts_enabled",),
        ):
            try:
                raw = getter(*call_args)
                break
            except TypeError:
                continue
            except Exception:
                return False
        else:
            return False
    except Exception:
        return False

    if isinstance(raw, bool):
        return raw
    if isinstance(raw, dict):
        return get_accounts_enabled(raw)
    return False


async def _read_json_dict(request: Request, *, max_bytes: int = 256 * 1024) -> dict[str, Any]:
    raw = await request.body()
    if len(raw) > max_bytes:
        raise HTTPException(status_code=413, detail=f"request body exceeds {max_bytes} bytes")
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail="invalid JSON body") from exc
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=400, detail="JSON body must be an object")
    return parsed


def _reject_extra_keys(body: dict[str, Any], allowed: set[str]) -> None:
    extra = sorted(k for k in body.keys() if k not in allowed)
    if extra:
        raise HTTPException(status_code=400, detail=f"unsupported fields: {extra}")


def build_router(ctx: dict[str, Any]) -> APIRouter:
    """Build the /api/f13/comms FastAPI APIRouter wired to coordinator context ctx."""
    router = APIRouter(prefix="/api/f13/comms", tags=["f13-comms"])

    state_dir = Path(ctx["state_dir"])
    check_origin = ctx["check_origin"]
    check_token = ctx["check_token"]
    require_user_actor = ctx["require_user_actor"]
    is_guest = ctx.get("is_guest", False)
    is_stopped = ctx.get("is_stopped", False)
    submit_proposal = ctx["submit_proposal"]
    offline_switch = ctx.get("offline_switch", False)
    active_profile_fn = ctx.get("active_profile_id")
    # Optional test-only KDF / idle-timeout overrides passed via ctx (never accepted from untrusted HTTP input)
    ctx_kdf_iterations = ctx.get("kdf_iterations")
    ctx_idle_timeout_s = ctx.get("vault_idle_timeout_s")
    ctx_vault_clock = ctx.get("vault_clock")

    vaults_lock = threading.RLock()
    vaults: dict[str, Any] = {}

    def lock_all_vaults(reason: str = "manual") -> dict[str, Any]:
        locked_profiles: list[str] = []
        failed_profiles: dict[str, str] = {}
        with vaults_lock:
            for pid, v in list(vaults.items()):
                try:
                    v.lock()
                    locked_profiles.append(pid)
                    vaults.pop(pid, None)
                except Exception as exc:
                    failed_profiles[str(pid)] = f"{type(exc).__name__}: {exc}"
        return {
            "ok": not failed_profiles,
            "reason": str(reason),
            "locked_profiles": locked_profiles,
            "failed_profiles": failed_profiles,
            "errors": [f"{pid}: {err}" for pid, err in failed_profiles.items()],
        }

    register_vault_locker = ctx.get("register_vault_locker")
    if callable(register_vault_locker):
        register_vault_locker(lock_all_vaults)

    def _guard_base(request: Request, detail: str) -> None:
        check_origin(request)
        check_token(request)
        require_user_actor(request, detail)

    def _guard_guest_forbidden(detail: str) -> None:
        if _eval_flag(is_guest):
            raise HTTPException(status_code=403, detail=detail)

    def _guard_stop_mutation(detail: str) -> None:
        if _eval_flag(is_stopped):
            raise HTTPException(status_code=423, detail=detail)

    def _resolve_active_profile(profile_id: str | None = None) -> str:
        active = "default"
        if active_profile_fn is not None:
            active_raw = active_profile_fn() if callable(active_profile_fn) else active_profile_fn
            active = str(active_raw or "default").strip() or "default"
        if profile_id is None or not str(profile_id).strip():
            return active
        pid = str(profile_id).strip()
        if active_profile_fn is not None and pid != active:
            raise HTTPException(status_code=403, detail="profile_id must match active profile")
        return pid

    def _get_vault(profile_id: str | None = None):
        from scaffold.stage6.comms_vault import CommsVault

        pid = _resolve_active_profile(profile_id)
        with vaults_lock:
            if pid not in vaults:
                kwargs: dict[str, Any] = {}
                if ctx_idle_timeout_s is not None:
                    kwargs["idle_timeout_s"] = float(ctx_idle_timeout_s)
                if callable(ctx_vault_clock):
                    kwargs["clock"] = ctx_vault_clock
                vaults[pid] = CommsVault(state_dir / "f13_comms", profile_id=pid, **kwargs)
            return vaults[pid]

    def _require_unlocked_vault(profile_id: str | None = None):
        v = _get_vault(profile_id)
        if not v.is_unlocked:
            raise HTTPException(status_code=423, detail="CommsVault is locked; unlock required")
        return v

    # ---- Status & Vault Lifecycle ----------------------------------------------------------

    @router.get("/status")
    def comms_status(request: Request, profile_id: str | None = Query(None)):
        _guard_base(request, "M3: HIVE cannot query P0 comms vault status")
        guest = _eval_flag(is_guest)
        stopped = _eval_flag(is_stopped)
        offline = _eval_flag(offline_switch)
        if guest:
            from scaffold.stage6.comms_vault import (
                DATA_CLASS_MAX,
                MAIL_OFFLINE_DEFAULT,
                get_outbound_bridge_spec,
            )

            return {
                "ok": True,
                "profile_id": "guest",
                "guest_mode": True,
                "stopped": stopped,
                "offline_switch": offline,
                "vault_exists": False,
                "unlocked": False,
                "data_class": DATA_CLASS_MAX,
                "mail_offline_default": MAIL_OFFLINE_DEFAULT,
                "accounts_enabled": False,
                "fts_on_disk": False,
                "bridge_contract": get_outbound_bridge_spec(),
            }
        pid = _resolve_active_profile(profile_id)
        accounts_enabled = _resolve_accounts_enabled(ctx, pid)
        try:
            v = _get_vault(pid)
            st = v.status(profile_settings={"accounts_enabled": accounts_enabled})
            st["guest_mode"] = False
            st["stopped"] = stopped
            st["offline_switch"] = offline
            return st
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"comms vault error: {type(exc).__name__}") from exc

    @router.post("/vault/unlock")
    async def comms_vault_unlock(request: Request):
        _guard_base(request, "M3: HIVE cannot unlock user P0 comms vault")
        _guard_guest_forbidden("Guest mode cannot unlock or initialize household P0 comms vault")
        _guard_stop_mutation("STOP is latched; cannot unlock comms vault")
        body = await _read_json_dict(request, max_bytes=16_384)
        _reject_extra_keys(body, {"profile_id", "passphrase", "recovery_code"})
        profile_id = _resolve_active_profile(body.get("profile_id"))
        passphrase = body.get("passphrase")
        recovery_code = body.get("recovery_code")
        if passphrase is not None and not isinstance(passphrase, str):
            raise HTTPException(status_code=400, detail="passphrase must be a string")
        if recovery_code is not None and not isinstance(recovery_code, str):
            raise HTTPException(status_code=400, detail="recovery_code must be a string")
        try:
            v = _get_vault(profile_id)
            return await asyncio.to_thread(
                v.unlock,
                passphrase=passphrase,
                recovery_code=recovery_code,
                kdf_iterations=ctx_kdf_iterations,
            )
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"comms vault error: {type(exc).__name__}") from exc

    @router.post("/vault/lock")
    async def comms_vault_lock(request: Request):
        _guard_base(request, "M3: HIVE cannot lock user P0 comms vault")
        _guard_guest_forbidden("Guest mode cannot access household comms vault")
        body = await _read_json_dict(request, max_bytes=4096)
        _reject_extra_keys(body, {"profile_id"})
        profile_id = _resolve_active_profile(body.get("profile_id"))
        try:
            v = _get_vault(profile_id)
            return v.lock()
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---- Mail Endpoints --------------------------------------------------------------------

    @router.post("/mail/ingest")
    async def comms_mail_ingest(request: Request):
        _guard_base(request, "M3: HIVE cannot ingest mail into P0 comms vault")
        _guard_guest_forbidden("Guest mode cannot ingest mail into household vault")
        _guard_stop_mutation("STOP is latched; mail ingestion refused")
        body = await _read_json_dict(request, max_bytes=1024 * 1024)
        _reject_extra_keys(body, {"profile_id", "messages"})
        profile_id = _resolve_active_profile(body.get("profile_id"))
        messages = body.get("messages")
        if not isinstance(messages, list):
            raise HTTPException(status_code=400, detail="messages list is required")
        try:
            v = _require_unlocked_vault(profile_id)
            accounts_enabled = _resolve_accounts_enabled(ctx, profile_id)
            return v.ingest_mail(messages, profile_settings={"accounts_enabled": accounts_enabled})
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"comms vault error: {type(exc).__name__}") from exc

    @router.post("/mail/search")
    async def comms_mail_search(request: Request):
        _guard_base(request, "M3: HIVE cannot search encrypted P0 mail")
        _guard_guest_forbidden("Guest mode cannot search household encrypted mail")
        body = await _read_json_dict(request, max_bytes=16_384)
        _reject_extra_keys(body, {"profile_id", "query", "limit"})
        profile_id = _resolve_active_profile(body.get("profile_id"))
        query = body.get("query", "")
        limit = body.get("limit", 50)
        if not isinstance(query, str):
            raise HTTPException(status_code=400, detail="query must be a string")
        if isinstance(limit, bool) or not isinstance(limit, int) or not (1 <= limit <= 500):
            raise HTTPException(status_code=400, detail="limit must be an integer between 1 and 500")
        try:
            v = _require_unlocked_vault(profile_id)
            return v.search_mail(query, limit=limit)
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/mail/draft")
    async def comms_mail_draft(request: Request):
        _guard_base(request, "M3: HIVE cannot create encrypted mail drafts")
        _guard_guest_forbidden("Guest mode cannot write mail drafts")
        _guard_stop_mutation("STOP is latched; draft creation refused")
        body = await _read_json_dict(request, max_bytes=256 * 1024)
        _reject_extra_keys(body, {"profile_id", "to", "subject", "body", "thread_id", "in_reply_to", "draft_id"})
        profile_id = _resolve_active_profile(body.get("profile_id"))
        to = body.get("to")
        subject = body.get("subject", "")
        mail_body = body.get("body", "")
        if not isinstance(to, str) or not to.strip():
            raise HTTPException(status_code=400, detail="to recipient is required")
        if not isinstance(subject, str) or not isinstance(mail_body, str):
            raise HTTPException(status_code=400, detail="subject and body must be strings")
        try:
            v = _require_unlocked_vault(profile_id)
            accounts_enabled = _resolve_accounts_enabled(ctx, profile_id)
            draft = v.create_draft(
                to=to,
                subject=subject,
                body=mail_body,
                thread_id=body.get("thread_id"),
                in_reply_to=body.get("in_reply_to"),
                draft_id=body.get("draft_id"),
                profile_settings={"accounts_enabled": accounts_enabled},
            )
            return {"ok": True, "draft": draft}
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/mail/sanitize")
    async def comms_mail_sanitize(request: Request):
        _guard_base(request, "M3: HIVE cannot invoke mail HTML sanitizer directly")
        _guard_guest_forbidden("Guest mode cannot invoke mail sanitizer endpoint")
        body = await _read_json_dict(request, max_bytes=512 * 1024)
        _reject_extra_keys(body, {"raw_html", "html"})
        raw_html = body.get("raw_html") if "raw_html" in body else body.get("html")
        if not isinstance(raw_html, str):
            raise HTTPException(status_code=400, detail="raw_html string is required")
        from scaffold.stage6.comms_vault import sanitize_mail_html

        try:
            res = sanitize_mail_html(raw_html)
            return {"ok": True, **res}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/mail/send-propose")
    async def comms_mail_send_propose(request: Request):
        _guard_base(request, "M3: HIVE cannot propose outbound mail sends directly")
        _guard_guest_forbidden("Guest mode cannot propose outbound mail")
        _guard_stop_mutation("STOP is latched; outbound mail proposals refused")
        body = await _read_json_dict(request, max_bytes=256 * 1024)
        _reject_extra_keys(body, {"profile_id", "draft_id", "to", "subject", "body"})
        profile_id = _resolve_active_profile(body.get("profile_id"))

        if _eval_flag(offline_switch):
            raise HTTPException(
                status_code=403,
                detail="Offline Switch is ON; outbound mail send proposals are blocked",
            )
        accounts_enabled = _resolve_accounts_enabled(ctx, profile_id)
        if not accounts_enabled:
            raise HTTPException(
                status_code=403,
                detail="accounts_enabled is False for this profile; outbound mail is disabled",
            )

        from scaffold.stage6.comms_vault import (
            build_deterministic_message_id,
            build_outbound_mail_proposal,
            get_outbound_bridge_spec,
        )

        try:
            v = _require_unlocked_vault(profile_id)
            draft_id = body.get("draft_id")
            if isinstance(draft_id, str) and draft_id.strip():
                draft = v.get_draft(draft_id.strip())
                if draft is None:
                    raise HTTPException(status_code=404, detail=f"draft {draft_id!r} not found")
                to = str(body.get("to") or draft["to"])
                subject = str(body.get("subject") if "subject" in body else draft["subject"])
                mail_body = str(body.get("body") if "body" in body else draft["body"])
                eff_draft_id = draft["draft_id"]
            else:
                to = body.get("to")
                subject = body.get("subject", "")
                mail_body = body.get("body", "")
                if not isinstance(to, str) or not to.strip():
                    raise HTTPException(status_code=400, detail="to or draft_id is required")
                if not isinstance(subject, str) or not isinstance(mail_body, str):
                    raise HTTPException(status_code=400, detail="subject and body must be strings")
                draft = v.create_draft(
                    to=to,
                    subject=subject,
                    body=mail_body,
                    profile_settings={"accounts_enabled": True},
                )
                eff_draft_id = draft["draft_id"]

            message_id = build_deterministic_message_id(
                v.profile_id, eff_draft_id, to, subject, mail_body
            )
            proposal = build_outbound_mail_proposal(
                profile_id=v.profile_id,
                draft_id=eff_draft_id,
                to=to,
                subject=subject,
                body=mail_body,
                message_id=message_id,
            )
            v.outbox_ledger.record_prepared(
                "mail",
                message_id,
                {
                    "draft_id": eff_draft_id,
                    "to": to,
                    "subject": subject,
                    "proposal_id": proposal["id"],
                },
            )
            submitted = submit_proposal(proposal)
            if inspect.isawaitable(submitted):
                submitted = await submitted
            return {
                "ok": True,
                "proposal_submitted": True,
                "risk_tier": 2,
                "data_class": "P0",
                "effect_kind": "outbound",
                "draft_id": eff_draft_id,
                "message_id": message_id,
                "preview_plain": proposal["payload"]["preview_plain"],
                "read_back_preview": proposal["payload"]["preview_plain"],
                "proposal": proposal,
                "harmonia_result": submitted,
                "bridge_contract": get_outbound_bridge_spec(),
            }
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---- Contacts Endpoints ----------------------------------------------------------------

    @router.get("/contacts")
    def comms_contacts_list(
        request: Request,
        profile_id: str | None = Query(None),
        q: str = Query(""),
    ):
        _guard_base(request, "M3: HIVE cannot read encrypted P0 contacts")
        _guard_guest_forbidden("Guest mode cannot read household contacts")
        try:
            v = _require_unlocked_vault(profile_id)
            contacts = v.list_contacts(query=q)
            return {"ok": True, "count": len(contacts), "contacts": contacts}
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/contacts")
    async def comms_contacts_create(request: Request):
        _guard_base(request, "M3: HIVE cannot create encrypted P0 contacts")
        _guard_guest_forbidden("Guest mode cannot create household contacts")
        _guard_stop_mutation("STOP is latched; contact creation refused")
        body = await _read_json_dict(request, max_bytes=32_768)
        _reject_extra_keys(body, {"profile_id", "name", "emails", "phones", "notes", "org", "tags", "contact_id"})
        profile_id = _resolve_active_profile(body.get("profile_id"))
        name = body.get("name")
        if not isinstance(name, str) or not name.strip():
            raise HTTPException(status_code=400, detail="contact name is required")
        for list_field in ("emails", "phones", "tags"):
            val = body.get(list_field)
            if val is not None and not isinstance(val, list):
                raise HTTPException(status_code=400, detail=f"{list_field} must be a list")
        try:
            v = _require_unlocked_vault(profile_id)
            contact = v.add_contact(
                name=name,
                emails=body.get("emails"),
                phones=body.get("phones"),
                notes=str(body.get("notes") or ""),
                org=str(body.get("org") or ""),
                tags=body.get("tags"),
                contact_id=body.get("contact_id"),
            )
            return {"ok": True, "contact": contact}
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.delete("/contacts/{contact_id}")
    def comms_contacts_delete(
        request: Request,
        contact_id: str,
        profile_id: str | None = Query(None),
    ):
        _guard_base(request, "M3: HIVE cannot delete encrypted P0 contacts")
        _guard_guest_forbidden("Guest mode cannot delete household contacts")
        _guard_stop_mutation("STOP is latched; contact deletion refused")
        try:
            v = _require_unlocked_vault(profile_id)
            deleted = v.delete_contact(contact_id)
            if not deleted:
                raise HTTPException(status_code=404, detail=f"contact {contact_id!r} not found")
            return {"ok": True, "deleted": True, "contact_id": contact_id}
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---- Calendar Endpoints ----------------------------------------------------------------

    @router.get("/calendar/events")
    def comms_calendar_list(
        request: Request,
        profile_id: str | None = Query(None),
        q: str = Query(""),
    ):
        _guard_base(request, "M3: HIVE cannot read encrypted P0 calendar events")
        _guard_guest_forbidden("Guest mode cannot read household calendar events")
        try:
            v = _require_unlocked_vault(profile_id)
            events = v.list_events(query=q)
            return {"ok": True, "count": len(events), "events": events}
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/calendar/events")
    async def comms_calendar_create(request: Request):
        _guard_base(request, "M3: HIVE cannot create encrypted P0 calendar events")
        _guard_guest_forbidden("Guest mode cannot create household calendar events")
        _guard_stop_mutation("STOP is latched; calendar event creation refused")
        body = await _read_json_dict(request, max_bytes=32_768)
        _reject_extra_keys(
            body,
            {"profile_id", "summary", "start", "end", "description", "location", "attendees", "uid", "event_id"},
        )
        profile_id = _resolve_active_profile(body.get("profile_id"))
        summary = body.get("summary")
        start = body.get("start")
        if not isinstance(summary, str) or not summary.strip():
            raise HTTPException(status_code=400, detail="summary is required")
        if not isinstance(start, str) or not start.strip():
            raise HTTPException(status_code=400, detail="start ISO datetime string is required")
        if body.get("attendees") is not None and not isinstance(body["attendees"], list):
            raise HTTPException(status_code=400, detail="attendees must be a list")
        try:
            v = _require_unlocked_vault(profile_id)
            ev = v.add_event(
                summary=summary,
                start=start,
                end=body.get("end"),
                description=str(body.get("description") or ""),
                location=str(body.get("location") or ""),
                attendees=body.get("attendees"),
                uid=body.get("uid"),
                event_id=body.get("event_id"),
            )
            return {"ok": True, "event": ev}
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/calendar/import-ics")
    async def comms_calendar_import_ics(request: Request):
        _guard_base(request, "M3: HIVE cannot import calendar .ics files into P0 vault")
        _guard_guest_forbidden("Guest mode cannot import household calendar data")
        _guard_stop_mutation("STOP is latched; calendar import refused")
        body = await _read_json_dict(request, max_bytes=1024 * 1024)
        _reject_extra_keys(body, {"profile_id", "ics"})
        profile_id = _resolve_active_profile(body.get("profile_id"))
        ics_text = body.get("ics")
        if not isinstance(ics_text, str) or not ics_text.strip():
            raise HTTPException(status_code=400, detail="ics text is required")
        try:
            v = _require_unlocked_vault(profile_id)
            return v.import_ics(ics_text)
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/calendar/export-ics")
    def comms_calendar_export_ics(
        request: Request,
        profile_id: str | None = Query(None),
    ):
        _guard_base(request, "M3: HIVE cannot export encrypted P0 calendar events")
        _guard_guest_forbidden("Guest mode cannot export household calendar events")
        try:
            v = _require_unlocked_vault(profile_id)
            ics_text = v.export_ics()
            return {
                "ok": True,
                "content_type": "text/calendar",
                "ics": ics_text,
            }
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---- Meetings Endpoints (Agenda & Consented Minutes) -----------------------------------

    @router.post("/meetings/agenda")
    async def comms_meetings_agenda(request: Request):
        _guard_base(request, "M3: HIVE cannot generate P0 meeting agendas directly")
        _guard_guest_forbidden("Guest mode cannot create meeting agendas")
        _guard_stop_mutation("STOP is latched; meeting agenda creation refused")
        body = await _read_json_dict(request, max_bytes=65_536)
        _reject_extra_keys(body, {"profile_id", "title", "event_id", "thread_ids", "attendees", "notes"})
        profile_id = _resolve_active_profile(body.get("profile_id"))
        title = body.get("title")
        if not isinstance(title, str) or not title.strip():
            raise HTTPException(status_code=400, detail="title is required")
        if body.get("thread_ids") is not None and not isinstance(body["thread_ids"], list):
            raise HTTPException(status_code=400, detail="thread_ids must be a list")
        if body.get("attendees") is not None and not isinstance(body["attendees"], list):
            raise HTTPException(status_code=400, detail="attendees must be a list")

        from scaffold.stage6.comms_vault import generate_meeting_agenda

        try:
            v = _require_unlocked_vault(profile_id)
            agenda = generate_meeting_agenda(
                title=title,
                event_id=body.get("event_id"),
                thread_ids=body.get("thread_ids"),
                attendees=body.get("attendees"),
                notes=str(body.get("notes") or ""),
                vault=v,
            )
            return {"ok": True, "agenda": agenda}
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/meetings/minutes")
    async def comms_meetings_minutes(request: Request):
        _guard_base(request, "M3: HIVE cannot record or transcribe P0 meeting minutes directly")
        _guard_guest_forbidden("Guest mode cannot record meeting minutes")
        _guard_stop_mutation("STOP is latched; meeting minutes recording refused")
        body = await _read_json_dict(request, max_bytes=256 * 1024)
        _reject_extra_keys(
            body,
            {
                "profile_id",
                "title",
                "transcript_or_notes",
                "transcript",
                "notes",
                "attendees",
                "consent_recorded",
                "consent_participants",
            },
        )
        profile_id = _resolve_active_profile(body.get("profile_id"))
        consent_recorded = body.get("consent_recorded", False)
        if consent_recorded is not True:
            raise HTTPException(
                status_code=403,
                detail="Explicit consent_recorded=True is required before recording or transcribing meeting minutes",
            )
        title = body.get("title")
        transcript = (
            body.get("transcript_or_notes")
            if "transcript_or_notes" in body
            else (body.get("transcript") if "transcript" in body else body.get("notes"))
        )
        if not isinstance(title, str) or not title.strip():
            raise HTTPException(status_code=400, detail="title is required")
        if not isinstance(transcript, str) or not transcript.strip():
            raise HTTPException(status_code=400, detail="transcript_or_notes is required")
        if body.get("attendees") is not None and not isinstance(body["attendees"], list):
            raise HTTPException(status_code=400, detail="attendees must be a list")
        if body.get("consent_participants") is not None and not isinstance(body["consent_participants"], list):
            raise HTTPException(status_code=400, detail="consent_participants must be a list")

        from scaffold.stage6.comms_vault import generate_meeting_minutes

        try:
            v = _require_unlocked_vault(profile_id)
            minutes = generate_meeting_minutes(
                title=title,
                transcript_or_notes=transcript,
                attendees=body.get("attendees"),
                consent_recorded=True,
                consent_participants=body.get("consent_participants"),
                vault=v,
            )
            return {"ok": True, "minutes": minutes}
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return router


__all__ = ["build_router"]

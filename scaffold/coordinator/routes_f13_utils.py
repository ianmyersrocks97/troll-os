"""Focus 13 Wave 1 — Lane 4 FastAPI Router: /api/f13/utils.

Exposes deterministic offline utilities (reusing utility_suite.py per B1),
FocusChronometer (B7 isolated state file), RAM-only TTL EphemeralClipboardHistory,
user-supplied offline currency conversion, pure-Python strict-CSP QR SVG generation,
and parked Wayland keyboard macro status.
"""
from __future__ import annotations

import asyncio
from decimal import DecimalException
import inspect
import math
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from scaffold.adapters_factory.f13_utils_ext import (
    EphemeralClipboardHistory,
    FocusChronometer,
    calculate_date_duration,
    compute_loan_amortization,
    convert_currency_offline,
    convert_number_base,
    convert_text_encoding,
    convert_timezone,
    convert_units,
    evaluate_expression,
    generate_qr_svg,
    generate_secret,
    macros_status,
    safe_evaluate_expression,
)


def _eval_flag(val: Any) -> bool:
    if callable(val):
        return bool(val())
    return bool(val)


async def _read_json_body(request: Request) -> dict[str, Any]:
    raw = await request.body()
    if not raw or not raw.strip():
        return {}
    try:
        data = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"invalid JSON body: {exc}") from exc
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="request body must be a JSON object")
    return data


def build_router(ctx: dict[str, Any]) -> APIRouter:
    """Build the `/api/f13/utils` APIRouter bound to coordinator context `ctx`."""
    router = APIRouter(prefix="/api/f13/utils", tags=["f13-utils"])

    state_dir_raw = ctx.get("state_dir")
    state_dir = Path(state_dir_raw).resolve() if state_dir_raw is not None else None
    check_origin = ctx.get("check_origin")
    check_token = ctx.get("check_token")
    require_user_actor = ctx.get("require_user_actor")
    is_guest_ref = ctx.get("is_guest", False)
    is_stopped_ref = ctx.get("is_stopped", False)
    offline_switch_ref = ctx.get("offline_switch", False)
    get_profile_setting = ctx.get("get_profile_setting")

    # Detect whether require_user_actor accepts (request, detail) or (request,)
    _req_actor_takes_detail = True
    if callable(require_user_actor):
        try:
            params = list(inspect.signature(require_user_actor).parameters.values())
            positional = [
                p
                for p in params
                if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
            ]
            has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
            _req_actor_takes_detail = has_varargs or len(positional) >= 2
        except (TypeError, ValueError):
            _req_actor_takes_detail = True

    chronometer = FocusChronometer(state_dir=state_dir)
    clipboard = EphemeralClipboardHistory(enabled=False)

    def _guard_read(request: Request) -> None:
        if callable(check_origin):
            check_origin(request)
        if callable(check_token):
            check_token(request)

    def _guard_user_actor(request: Request, detail: str) -> None:
        if callable(require_user_actor):
            if _req_actor_takes_detail:
                require_user_actor(request, detail)
            else:
                require_user_actor(request)
        else:
            if getattr(request.state, "actor", "user") != "user":
                raise HTTPException(status_code=403, detail=detail)

    def _guard_mutation(request: Request, detail: str) -> None:
        _guard_read(request)
        if _eval_flag(is_stopped_ref):
            raise HTTPException(status_code=423, detail="STOP latched: mutations are locked")
        _guard_user_actor(request, detail)
        if _eval_flag(is_guest_ref):
            raise HTTPException(status_code=403, detail="Guest mode cannot perform persistent or stateful writes")

    # ---- GET /status ------------------------------------------------------------------

    @router.get("/status")
    async def get_status(request: Request) -> dict[str, Any]:
        _guard_read(request)
        offline_active = _eval_flag(offline_switch_ref)
        profile_tz = None
        if callable(get_profile_setting):
            try:
                profile_tz = get_profile_setting("timezone")
            except Exception:
                profile_tz = None
        return {
            "ok": True,
            "lane": "f13-utils",
            "offline_only": True,
            "offline_switch": offline_active,
            "guest_mode": _eval_flag(is_guest_ref),
            "stopped": _eval_flag(is_stopped_ref),
            "profile_timezone": profile_tz,
            "chronometer_count": chronometer.snapshot()["count"],
            "clipboard_enabled": clipboard.enabled,
            "clipboard_ram_only": True,
            "macros": macros_status(),
        }

    # ---- Read-only Utility Suite Endpoints (Allowed in Guest Mode) --------------------

    @router.post("/calc")
    async def post_calc(request: Request) -> dict[str, Any]:
        _guard_read(request)
        _guard_user_actor(request, "M3: Calculator endpoint requires user actor")
        body = await _read_json_body(request)
        try:
            if body.get("mode") == "loan" or "principal" in body:
                raw_principal = body["principal"]
                raw_rate = body.get("annual_rate_pct", 0.0)
                raw_term = body["term_months"]
                if isinstance(raw_principal, bool) or isinstance(raw_rate, bool) or isinstance(raw_term, bool):
                    raise ValueError("loan parameters must be numeric")
                principal_f = float(raw_principal)
                rate_f = float(raw_rate)
                term_i = int(raw_term)
                if not (math.isfinite(principal_f) and math.isfinite(rate_f)):
                    raise ValueError("loan principal and rate must be finite")
                if term_i < 1 or term_i > 1200:
                    raise ValueError("term_months must be between 1 and 1200")
                result = compute_loan_amortization(
                    principal=principal_f,
                    annual_rate_pct=rate_f,
                    term_months=term_i,
                )
                return {"ok": True, "mode": "loan", "result": result}
            expr = body.get("expression")
            if not isinstance(expr, str) or not expr.strip():
                raise ValueError("expression must be a non-empty string")
            raw_prec = body.get("precision", 12)
            if isinstance(raw_prec, bool) or not isinstance(raw_prec, int):
                raise ValueError("precision must be an integer in 1..50")
            precision = int(raw_prec)
            if precision < 1 or precision > 50:
                raise ValueError("precision must be in 1..50")
            result = await asyncio.to_thread(safe_evaluate_expression, expr, precision=precision)
            return {"ok": True, "mode": "expression", "result": result}
        except TimeoutError as exc:
            raise HTTPException(status_code=408, detail=str(exc)) from exc
        except (RuntimeError, OSError):
            raise HTTPException(status_code=503, detail="Calculator is unavailable.") from None
        except (KeyError, ValueError, TypeError, ZeroDivisionError, OverflowError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/units")
    async def post_units(request: Request) -> dict[str, Any]:
        _guard_read(request)
        body = await _read_json_body(request)
        try:
            if "value" not in body or "from_unit" not in body or "to_unit" not in body:
                raise ValueError("value, from_unit, and to_unit are required")
            result = convert_units(body["value"], body["from_unit"], body["to_unit"])
            return {"ok": True, "result": result}
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/timezone")
    async def post_timezone(request: Request) -> dict[str, Any]:
        _guard_read(request)
        body = await _read_json_body(request)
        try:
            ts = body.get("iso_timestamp") or body.get("timestamp")
            tz = body.get("target_tz")
            if not ts or not tz:
                raise ValueError("iso_timestamp and target_tz are required")
            result = convert_timezone(str(ts), str(tz))
            return {"ok": True, "result": result}
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/date-diff")
    async def post_date_diff(request: Request) -> dict[str, Any]:
        _guard_read(request)
        body = await _read_json_body(request)
        try:
            start_iso = body.get("start_iso")
            end_iso = body.get("end_iso")
            if not start_iso or not end_iso:
                raise ValueError("start_iso and end_iso are required")
            result = calculate_date_duration(str(start_iso), str(end_iso))
            return {"ok": True, "result": result}
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/secret")
    async def post_secret(request: Request) -> dict[str, Any]:
        _guard_read(request)
        body = await _read_json_body(request)
        try:
            length = int(body.get("length", 24))
            mode = str(body.get("mode", "alphanumeric"))
            include_symbols = bool(body.get("include_symbols", False))
            result = generate_secret(length, mode=mode, include_symbols=include_symbols)
            return {"ok": True, "result": result}
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/encoding")
    async def post_encoding(request: Request) -> dict[str, Any]:
        _guard_read(request)
        body = await _read_json_body(request)
        try:
            if "from_base" in body or "to_base" in body:
                if "value" not in body or "from_base" not in body or "to_base" not in body:
                    raise ValueError("value, from_base, and to_base are required for base conversion")
                result = convert_number_base(body["value"], int(body["from_base"]), int(body["to_base"]))
                return {"ok": True, "mode": "number_base", "result": result}
            if "data" not in body:
                raise ValueError("data is required")
            result = convert_text_encoding(
                str(body["data"]),
                source_format=str(body.get("source_format", "utf-8")),
                target_format=str(body.get("target_format", "base64")),
            )
            return {"ok": True, "mode": "text_encoding", "result": result}
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/currency")
    async def post_currency(request: Request) -> dict[str, Any]:
        _guard_read(request)
        body = await _read_json_body(request)
        try:
            for key in ("amount", "from_currency", "to_currency", "user_rates"):
                if key not in body:
                    raise ValueError(f"{key} is required")
            result = convert_currency_offline(
                body["amount"],
                body["from_currency"],
                body["to_currency"],
                body["user_rates"],
            )
            return {"ok": True, "result": result}
        except (ValueError, TypeError, DecimalException, OverflowError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/qr")
    async def post_qr(request: Request) -> dict[str, Any]:
        _guard_read(request)
        body = await _read_json_body(request)
        try:
            payload = body.get("payload")
            if payload is None:
                raise ValueError("payload is required")
            ecc = str(body.get("ecc", "M"))
            scale = int(body.get("scale", 8))
            border = int(body.get("border", 4))
            result = generate_qr_svg(str(payload), ecc=ecc, scale=scale, border=border)
            return {"ok": True, "result": result}
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---- Focus Chronometer (B7 Isolated) ----------------------------------------------

    @router.get("/chronometer")
    async def get_chronometer(request: Request, timer_id: str | None = None) -> dict[str, Any]:
        _guard_read(request)
        try:
            snap = chronometer.snapshot(timer_id=timer_id)
            return {"ok": True, "chronometer": snap}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/chronometer/{action}")
    async def post_chronometer_action(request: Request, action: str) -> dict[str, Any]:
        _guard_mutation(request, "M3: Chronometer mutations require user actor")
        body = await _read_json_body(request)
        act = str(action or "").strip().lower()
        try:
            if act == "create":
                timer = chronometer.create_timer(
                    name=str(body.get("name", "Focus Session")),
                    kind=body.get("kind"),
                    duration_seconds=body.get("duration_seconds"),
                    timer_id=body.get("timer_id"),
                )
            elif act == "start":
                timer = chronometer.start(str(body.get("timer_id", "")))
            elif act == "pause":
                timer = chronometer.pause(str(body.get("timer_id", "")))
            elif act == "resume":
                timer = chronometer.resume(str(body.get("timer_id", "")))
            elif act == "lap":
                timer = chronometer.lap(
                    str(body.get("timer_id", "")),
                    label=str(body.get("label", "")),
                )
            elif act == "reset":
                timer = chronometer.reset(str(body.get("timer_id", "")))
            else:
                raise HTTPException(status_code=400, detail=f"unsupported chronometer action: {action!r}")
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "action": act, "timer": timer, "chronometer": chronometer.snapshot()}

    # ---- RAM-Only TTL Clipboard History (Claude Audit §2) -----------------------------

    @router.get("/clipboard")
    async def get_clipboard(request: Request) -> dict[str, Any]:
        _guard_read(request)
        _guard_user_actor(request, "M3: Reading clipboard history requires user actor")
        if _eval_flag(is_guest_ref):
            raise HTTPException(status_code=403, detail="Guest mode cannot inspect owner clipboard history")
        return {"ok": True, "clipboard": clipboard.status()}

    @router.post("/clipboard/toggle")
    async def post_clipboard_toggle(request: Request) -> dict[str, Any]:
        _guard_mutation(request, "M3: Toggling clipboard history requires user actor")
        body = await _read_json_body(request)
        if "enabled" not in body:
            raise HTTPException(status_code=400, detail="enabled must be a boolean")
        raw_enabled = body["enabled"]
        if not isinstance(raw_enabled, bool):
            raise HTTPException(status_code=400, detail="enabled must be a boolean")
        raw_ttl = body.get("ttl_seconds")
        raw_max = body.get("max_entries")
        if raw_ttl is not None and isinstance(raw_ttl, bool):
            raise HTTPException(status_code=400, detail="ttl_seconds must be an integer")
        if raw_max is not None and isinstance(raw_max, bool):
            raise HTTPException(status_code=400, detail="max_entries must be an integer")
        try:
            st = clipboard.toggle(
                raw_enabled,
                ttl_seconds=raw_ttl,
                max_entries=raw_max,
            )
            return {"ok": True, "clipboard": st}
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/clipboard/push")
    async def post_clipboard_push(request: Request) -> dict[str, Any]:
        _guard_mutation(request, "M3: Pushing clipboard entry requires user actor")
        body = await _read_json_body(request)
        if "text" not in body:
            raise HTTPException(status_code=400, detail="text is required")
        try:
            res = clipboard.push(
                str(body["text"]),
                mime_type=str(body.get("mime_type", "text/plain")),
                metadata=body.get("metadata") if isinstance(body.get("metadata"), dict) else None,
                hints=body.get("hints") if isinstance(body.get("hints"), list) else None,
            )
            return {"ok": True, "result": res, "clipboard": clipboard.status()}
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/clipboard/clear")
    async def post_clipboard_clear(request: Request) -> dict[str, Any]:
        _guard_mutation(request, "M3: Clearing clipboard history requires user actor")
        res = clipboard.clear()
        return {"ok": True, "result": res, "clipboard": clipboard.status()}

    # ---- Parked Wayland Keyboard Macros -----------------------------------------------

    @router.get("/macros/status")
    async def get_macros_status(request: Request) -> dict[str, Any]:
        _guard_read(request)
        return {"ok": True, **macros_status()}

    return router

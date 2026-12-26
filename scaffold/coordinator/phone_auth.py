"""Authentication, machine error codes, Harmonia firewall binding, and TaskStore reconciliation for `/api/v4/phone/*`."""
from __future__ import annotations

import hashlib
import ipaddress
import json
import math
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Request

from scaffold.coordinator.phone_store import PhoneStorageError, is_db_error

PHONE_ROUTE_PREFIX = "/api/v4/phone/"
PAIR_COMPLETE_PATH = "/api/v4/phone/pair/complete"
MAX_PHONE_BODY_BYTES = 65536


class PhoneHttpError(HTTPException):
    """HTTPException carrying a stable machine-readable `error_code` for clients."""

    def __init__(self, status_code: int, detail: str, error_code: str) -> None:
        super().__init__(status_code=status_code, detail=detail)
        self.error_code = error_code


class InvalidPhoneTaskError(ValueError):
    """Raised only when a phone_tasks row itself contains invalid canonical task data."""


def _proposal_matches(prev: dict[str, Any], cand_id: str, text: str, idempotency_key: str | None) -> bool:
    pay = prev.get("payload") or {}
    if pay.get("tool_id") != "phone.command":
        return False
    if cand_id.startswith("phone-fw-"):
        return pay.get("say") == text and (idempotency_key is None or pay.get("idempotency_key") == idempotency_key)
    return pay.get("say") == f"Record phone companion task: {text}"


def _is_loopback_peer(peer_ip: str) -> bool:
    if not peer_ip:
        return False
    try:
        addr = ipaddress.ip_address(peer_ip)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped.is_loopback
    return addr.is_loopback


async def read_bounded_body(request: Request, max_bytes: int = MAX_PHONE_BODY_BYTES) -> bytes:
    """Stream request body up to `max_bytes`, failing closed with HTTP 413 before full buffering."""
    cl_raw = request.headers.get("content-length")
    if cl_raw is not None:
        try:
            cl = int(cl_raw.strip())
        except ValueError as exc:
            raise PhoneHttpError(400, "Invalid Content-Length header", "invalid_request") from exc
        if cl < 0:
            raise PhoneHttpError(400, "Invalid Content-Length header", "invalid_request")
        if cl > max_bytes:
            raise PhoneHttpError(413, f"Phone request body exceeds {max_bytes} byte limit", "body_too_large")
    buf = bytearray()
    async for chunk in request.stream():
        if not chunk:
            continue
        buf.extend(chunk)
        if len(buf) > max_bytes:
            raise PhoneHttpError(413, f"Phone request body exceeds {max_bytes} byte limit", "body_too_large")
    raw = bytes(buf)
    request.state.phone_raw_body = raw
    return raw


def trusted_mesh_and_port(request: Request, ctx: dict[str, Any]) -> tuple[Any, int]:
    from scaffold.v4_runtime.mesh_lan_gate import MODEL_SERVER_PORTS

    cfg = ctx.get("mesh_config")
    if cfg is None:
        raise PhoneHttpError(503, "Phone mesh policy not initialized", "storage_unavailable")
    bound_port = int(ctx.get("bound_port") or cfg.port)
    server = request.scope.get("server")
    if isinstance(server, (tuple, list)) and len(server) >= 2 and server[1] is not None:
        if str(server[0] or "") != "testserver" and int(server[1]) != bound_port:
            raise PhoneHttpError(403, "OD14: listener port mismatch", "policy_forbidden")
    if bound_port in MODEL_SERVER_PORTS:
        raise PhoneHttpError(403, f"OD14: refusing model-server port {bound_port}", "policy_forbidden")
    return cfg, bound_port


def validate_pair_peer_ip(peer_ip: str, *, lan_enabled: bool) -> None:
    from scaffold.v4_runtime.mesh_lan_gate import validate_mesh_bind_host

    if not peer_ip:
        raise PhoneHttpError(403, "OD14: missing peer IP", "policy_forbidden")
    try:
        validate_mesh_bind_host(peer_ip, lan_enabled=lan_enabled)
    except (PermissionError, ValueError) as exc:
        raise PhoneHttpError(403, str(exc), "policy_forbidden") from exc


def _request_path_with_query(request: Request) -> str:
    return f"{request.url.path}?{request.url.query}" if request.url.query else request.url.path


def safe_is_stopped(ctx: dict[str, Any]) -> bool:
    """Read coordinator STOP latch, normalizing database errors to HTTP 503 storage_unavailable."""
    try:
        return bool(ctx["is_stopped"]())
    except PhoneHttpError:
        raise
    except BaseException as exc:
        if is_db_error(exc):
            raise PhoneHttpError(503, f"STOP latch storage error: {type(exc).__name__}", "storage_unavailable") from exc
        raise


def verify_phone_request(
    request: Request,
    ctx: dict[str, Any],
    body_bytes: bytes,
    *,
    allow_user_token: bool = True,
) -> dict[str, Any]:
    """Authenticate `/api/v4/phone/*` via paired Ed25519 signature OR loopback-only user token."""
    from scaffold.v4_governance.trust_ladder import BadSignatureError
    from scaffold.v4_runtime.device_mesh import DeviceMeshError, DeviceRevokedError, PairingError, StopLatchedError
    from scaffold.v4_runtime.mesh_lan_gate import authorize_lan_mesh_request

    if request.url.path == PAIR_COMPLETE_PATH:
        if ctx["is_guest"]():
            raise PhoneHttpError(403, "Guest mode cannot complete device pairing", "guest_mode")
        request.state.actor = "pair_bootstrap"
        request.state.device_id = None
        return {"mode": "pair_bootstrap"}

    peer_ip = request.client.host if request.client else ""
    has_device_hdr = bool(request.headers.get("x-hg-device-id") and request.headers.get("x-hg-device-sig"))
    if has_device_hdr:
        if ctx["is_guest"]():
            raise PhoneHttpError(403, "Guest mode cannot access phone companion", "guest_mode")
        cfg, target_port = trusted_mesh_and_port(request, ctx)
        try:
            ts_val = float(request.headers.get("x-hg-device-ts") or "")
        except ValueError as exc:
            raise PhoneHttpError(401, "Invalid X-HG-Device-Ts", "auth_invalid") from exc
        if not math.isfinite(ts_val):
            raise PhoneHttpError(401, "Invalid X-HG-Device-Ts", "auth_invalid")
        try:
            auth = authorize_lan_mesh_request(
                ctx["get_device_mesh"](),
                config=cfg,
                peer_ip=peer_ip,
                target_port=target_port,
                method=request.method,
                path=_request_path_with_query(request),
                body_bytes=body_bytes,
                device_id=request.headers.get("x-hg-device-id") or "",
                nonce=request.headers.get("x-hg-device-nonce") or "",
                ts=ts_val,
                signature_hex=request.headers.get("x-hg-device-sig") or "",
                body_sha256=request.headers.get("x-hg-body-sha256"),
                headers=dict(request.headers),
                stop_latched=False,
            )
        except DeviceRevokedError as exc:
            raise PhoneHttpError(403, str(exc), "device_revoked") from exc
        except (PermissionError, StopLatchedError) as exc:
            raise PhoneHttpError(403, str(exc), "policy_forbidden") from exc
        except (PairingError, BadSignatureError) as exc:
            raise PhoneHttpError(401, str(exc), "auth_invalid") from exc
        except (ValueError, DeviceMeshError) as exc:
            raise PhoneHttpError(400, str(exc), "invalid_request") from exc
        except BaseException as exc:
            if is_db_error(exc):
                raise PhoneHttpError(503, f"Device mesh storage error: {type(exc).__name__}", "storage_unavailable") from exc
            raise
        if auth.get("device_role") != "phone_companion":
            raise PhoneHttpError(403, "Device role is not permitted on phone companion routes", "device_role_forbidden")
        request.state.actor = "paired_device"
        request.state.device_id = auth["device_id"]
        request.state.device_role = auth["device_role"]
        return auth

    if not allow_user_token:
        raise PhoneHttpError(401, "Paired Ed25519 device authentication required on companion listener", "auth_invalid")
    if not _is_loopback_peer(peer_ip):
        raise PhoneHttpError(403, "Desktop token is restricted to loopback peers", "policy_forbidden")
    try:
        ctx["check_origin"](request)
    except HTTPException as exc:
        raise PhoneHttpError(exc.status_code, str(exc.detail), "origin_forbidden") from exc
    try:
        ctx["check_token"](request)
    except HTTPException as exc:
        raise PhoneHttpError(exc.status_code, str(exc.detail), "auth_invalid" if exc.status_code == 401 else "device_role_forbidden") from exc
    if getattr(request.state, "actor", "hive") != "user":
        raise PhoneHttpError(403, "M3: HIVE actor cannot use phone companion routes as user", "device_role_forbidden")
    if ctx["is_guest"]():
        raise PhoneHttpError(403, "Guest mode cannot access phone companion", "guest_mode")
    request.state.device_id = "pc_loopback"
    return {"mode": "loopback_user", "device_id": "pc_loopback"}


def evaluate_command_firewall(
    ctx: dict[str, Any],
    text: str,
    needs_appr: bool,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Evaluate FULL command text through Harmonia EffectFirewall; guarantee awaiting_confirm on ESCALATE."""
    open_membrane = ctx.get("open_membrane")
    firewall_check = ctx.get("firewall_check")
    if open_membrane is None or firewall_check is None:
        return {"verdict": "ALLOW", "rule_id": "none", "proposal_id": None}
    m = open_membrane()
    try:
        meta: dict[str, Any] = {"command_text": text}
        if idempotency_key:
            canon = json.dumps(["phone_cmd_v1", idempotency_key, text], separators=(",", ":"), ensure_ascii=False)
            det_ap_id = f"ap-ph-{hashlib.sha256(canon.encode('utf-8')).hexdigest()[:32]}"
            meta["proposal_id"] = det_ap_id
            meta["idempotency_key"] = idempotency_key
            for cand_id in (f"phone-fw-{det_ap_id}", f"fw-{det_ap_id}"):
                prev = m.get_proposal(cand_id)
                if prev is None or not _proposal_matches(prev, cand_id, text, idempotency_key):
                    continue
                if prev.get("decision") == "awaiting_confirm":
                    return {"verdict": "ESCALATE", "rule_id": "firewall.reused", "proposal_id": cand_id}
                if prev.get("decision") in ("batched", "dropped"):
                    raise PhoneHttpError(409, f"Harmonia Membrane deferred interactive approval ({prev.get('decision')}); adjust focus or rotation before approving", "approval_deferred")
        try:
            dec = firewall_check(
                m, actor="user", tool_id="phone.command", effect_kind="local_write",
                targets=[str(Path(ctx["state_root"]) / "phone_companion.sqlite")],
                risk_tier=2 if needs_appr else 1, data_class="P1",
                preview_plain=f"Record phone companion task: {text}", metadata=meta,
            )
        except HTTPException as exc:
            raise PhoneHttpError(exc.status_code, str(exc.detail), "firewall_blocked") from exc
        except ValueError as exc:
            raise PhoneHttpError(403, str(exc), "firewall_blocked") from exc
        except BaseException as exc:
            if is_db_error(exc): raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise
        bound_id: str | None = None
        if dec.verdict == "ESCALATE":
            cand = f"fw-{dec.proposal_id}"
            existing = m.get_proposal(cand)
            if existing is not None and _proposal_matches(existing, cand, text, idempotency_key) and existing.get("decision") == "awaiting_confirm":
                bound_id = cand
            elif existing is not None and _proposal_matches(existing, cand, text, idempotency_key) and existing.get("decision") in ("batched", "dropped"):
                raise PhoneHttpError(409, f"Harmonia Membrane deferred interactive approval ({existing.get('decision')}); adjust focus or rotation before approving", "approval_deferred")
            else:
                bound_id = f"phone-fw-{dec.proposal_id}"
                try:
                    submitted = m.submit({
                        "id": bound_id, "source": "harmonia", "kind": "ask_approval", "interruption_class": "critical",
                        "risk_tier": 2, "data_class": "P1",
                        "payload": {"say": text, "idempotency_key": idempotency_key, "action_proposal_id": dec.proposal_id, "tool_id": "phone.command", "rule_id": dec.rule_id},
                        "provenance": {"rule_id": dec.rule_id, "why_plain": dec.why_plain, "signals": [{"effect_kind": "local_write"}]},
                        "overrides": ["not_now", "undo"],
                    }, actor="harmonia")
                except ValueError as exc:
                    raise PhoneHttpError(403, str(exc), "firewall_blocked") from exc
                except BaseException as exc:
                    if is_db_error(exc): raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
                    raise
                if submitted.get("decision") != "awaiting_confirm":
                    raise PhoneHttpError(409, f"Harmonia Membrane deferred interactive approval ({submitted.get('decision')})", "approval_deferred")
        return {"verdict": dec.verdict, "rule_id": dec.rule_id, "proposal_id": bound_id}
    finally:
        m.close()


def confirm_firewall_approval(ctx: dict[str, Any], proposal_id: str) -> None:
    """Phase 1: transition awaiting_confirm -> delivered (accepts already-delivered for idempotent retry)."""
    open_membrane = ctx.get("open_membrane")
    if open_membrane is None:
        return
    m = open_membrane()
    try:
        existing = m.get_proposal(proposal_id)
        if existing is None:
            raise PhoneHttpError(409, "Matching Harmonia approval proposal is missing", "approval_mismatch")
        decision = existing.get("decision")
        if decision == "awaiting_confirm":
            m.confirm_proposal(proposal_id, actor="user", read_back_confirmed=True)
        elif decision == "delivered":
            return
        else:
            raise PhoneHttpError(409, f"Harmonia approval proposal is {decision!r}, not awaiting confirmation", "approval_mismatch")
    except PhoneHttpError:
        raise
    except (KeyError, PermissionError, ValueError) as exc:
        raise PhoneHttpError(409, str(exc), "approval_mismatch") from exc
    except BaseException as exc:
        if is_db_error(exc):
            raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
        raise
    finally:
        m.close()


def consume_firewall_approval_if_delivered(ctx: dict[str, Any], proposal_id: str) -> None:
    """Phase 3: consume a confirmed ('delivered') proposal after phone state has durably committed."""
    open_membrane = ctx.get("open_membrane")
    if open_membrane is None:
        return
    m = open_membrane()
    try:
        existing = m.get_proposal(proposal_id)
        if existing is not None and existing.get("decision") == "delivered":
            m.consume_proposal(proposal_id, actor="user")
    except BaseException as exc:
        if is_db_error(exc):
            raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
        raise
    finally:
        m.close()


def close_firewall_approval_on_terminal(ctx: dict[str, Any], proposal_id: str, reason: str) -> None:
    """Close awaiting_confirm or delivered Membrane proposals when their bound phone task terminates (reject/stop)."""
    open_membrane = ctx.get("open_membrane")
    if open_membrane is None:
        return
    from scaffold.harmonia.schema import local_now_iso

    m = open_membrane()
    try:
        existing = m.get_proposal(proposal_id)
        if existing is None or existing.get("decision") not in ("awaiting_confirm", "delivered"):
            return
        now = local_now_iso()
        with m.conn:
            cur = m.conn.execute(
                "UPDATE proposal SET decision = 'dropped', decided_ts = ? WHERE id = ? AND decision IN ('awaiting_confirm', 'delivered')",
                (now, proposal_id),
            )
            if cur.rowcount == 1:
                m.conn.execute(
                    "INSERT INTO provenance_log (ts, proposal_id, action, why_plain, rule_id, signals_json) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        now,
                        proposal_id,
                        f"proposal:{reason}",
                        f"Phone approval closed because task was {reason}.",
                        "harmonia.phone_cleanup",
                        json.dumps({"actor": "user", "reason": reason, "prev_decision": existing["decision"]}),
                    ),
                )
    except BaseException as exc:
        if is_db_error(exc):
            raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
        raise
    finally:
        m.close()


def reconcile_pending_tasks(ctx: dict[str, Any], store: Any, *, collect_errors: bool = False) -> list[str]:
    """Reconcile all sync_pending=1 phone_tasks rows into Membrane and canonical TaskStore."""
    errors: list[str] = []
    for row in store.list_unsynced_tasks():
        try:
            pid = row.get("firewall_proposal_id")
            if pid:
                if row["state"] in ("active", "completed"):
                    consume_firewall_approval_if_delivered(ctx, str(pid))
                elif row["state"] in ("rejected", "stopped"):
                    close_firewall_approval_on_terminal(ctx, str(pid), row["state"])
            last_dec = row.get("last_decision")
            event_kind = "phone_stopped" if row["state"] == "stopped" else ("phone_decision" if last_dec else "phone_task_sync")
            detail = {"state": row["state"], "revision": row["revision"], **({"decision": last_dec} if last_dec else {})}
            reconcile_coordinator_task(ctx, store, row, row.get("device_id"), event_kind=event_kind, detail=detail)
            store.mark_synced(row["task_id"], row["revision"])
        except InvalidPhoneTaskError as exc:
            store.mark_sync_failed(row["task_id"], row["revision"], str(exc))
            continue
        except Exception as exc:
            if collect_errors:
                errors.append(f"{type(exc).__name__}: {exc}")
                continue
            if is_db_error(exc):
                raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise
    return errors


def reconcile_coordinator_task(
    ctx: dict[str, Any],
    store: Any,
    task: dict[str, Any],
    device_id: str | None,
    *,
    event_kind: str = "phone_sync",
    detail: dict[str, Any] | None = None,
) -> str | None:
    """Idempotently create or update the canonical TaskStore record matching a phone_tasks row."""
    open_tasks = ctx.get("open_tasks")
    if open_tasks is None:
        return None
    ts = open_tasks()
    try:
        coord_tid = task.get("coordinator_task_id")
        rec = ts.store.get(f"task/{coord_tid}") if coord_tid else None
        if rec is None:
            for existing_id in ts._task_ids():
                cand = ts.store.get(f"task/{existing_id}")
                if cand and (cand.get("summary") or {}).get("phone_task_id") == task["task_id"]:
                    rec = cand
                    coord_tid = str(cand["id"])
                    store.set_coordinator_task_id(task["task_id"], coord_tid)
                    task["coordinator_task_id"] = coord_tid
                    break
        if rec is None:
            from scaffold.coordinator.task_store import _clean_name
            if not _clean_name(task.get("text"), 80):
                raise InvalidPhoneTaskError("phone task text has no printable canonical goal")
            init_dec = detail.get("decision") if detail and "decision" in detail else task.get("last_decision")
            needs_event = task["revision"] > 1 or task["state"] in ("completed", "rejected", "stopped") or init_dec is not None
            base_summary = {
                "source": "phone_companion", "phone_task_id": task["task_id"], "tool_form": task["tool_form"],
                "state": "recorded" if needs_event else task["state"],
                "revision": 0 if needs_event else task["revision"],
                "device_id": device_id,
                "result_digest": None if needs_event else task.get("result_digest"),
                "result_summary": None if needs_event else task.get("result_summary"),
                "progress": None if needs_event else task["progress"],
                "firewall_proposal_id": task.get("firewall_proposal_id"),
            }
            rec = ts.record_operation_task(kind="v4_route", goal=task["text"], role_id="plan", summary=base_summary)
            coord_tid = str(rec["id"])
            store.set_coordinator_task_id(task["task_id"], coord_tid)
            task["coordinator_task_id"] = coord_tid
            if not needs_event:
                return coord_tid

        summary = dict(rec.get("summary") or {})
        dec_val = detail.get("decision") if detail and "decision" in detail else summary.get("decision")
        prev = (summary.get("state"), summary.get("revision"), summary.get("result_digest"), summary.get("result_summary"), summary.get("progress"), summary.get("decision"))
        curr = (task["state"], task["revision"], task.get("result_digest"), task.get("result_summary"), task.get("progress"), dec_val)
        if prev != curr:
            summary.update({
                "state": task["state"],
                "revision": task["revision"],
                "result_digest": task.get("result_digest"),
                "result_summary": task.get("result_summary"),
                "progress": task.get("progress"),
                "firewall_proposal_id": task.get("firewall_proposal_id"),
            })
            if detail and "decision" in detail:
                summary["decision"] = detail["decision"]
            rec["summary"] = summary
            ts._append_event(rec, event_kind, detail or {"state": task["state"], "revision": task["revision"]})
            ts._save_task(rec)
        return coord_tid
    except BaseException as exc:
        if is_db_error(exc):
            raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
        raise
    finally:
        ts.close()

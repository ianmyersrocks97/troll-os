"""Authentication, bounded body streaming, and TaskStore sync helpers for `/api/v4/phone/*`."""
from __future__ import annotations

import ipaddress
import math
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Request

PHONE_ROUTE_PREFIX = "/api/v4/phone/"
PAIR_COMPLETE_PATH = "/api/v4/phone/pair/complete"
MAX_PHONE_BODY_BYTES = 65536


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
            raise HTTPException(status_code=400, detail="Invalid Content-Length header") from exc
        if cl < 0:
            raise HTTPException(status_code=400, detail="Invalid Content-Length header")
        if cl > max_bytes:
            raise HTTPException(status_code=413, detail=f"Phone request body exceeds {max_bytes} byte limit")
    buf = bytearray()
    async for chunk in request.stream():
        if not chunk:
            continue
        buf.extend(chunk)
        if len(buf) > max_bytes:
            raise HTTPException(status_code=413, detail=f"Phone request body exceeds {max_bytes} byte limit")
    raw = bytes(buf)
    request.state.phone_raw_body = raw
    return raw


def trusted_mesh_and_port(request: Request, ctx: dict[str, Any]) -> tuple[Any, int]:
    from scaffold.v4_runtime.mesh_lan_gate import MODEL_SERVER_PORTS

    cfg = ctx.get("mesh_config")
    if cfg is None:
        raise HTTPException(status_code=503, detail="Phone mesh policy not initialized")
    bound_port = int(ctx.get("bound_port") or cfg.port)
    server = request.scope.get("server")
    if isinstance(server, (tuple, list)) and len(server) >= 2 and server[1] is not None:
        scope_host = str(server[0] or "")
        if scope_host != "testserver":
            if int(server[1]) != bound_port:
                raise HTTPException(status_code=403, detail="OD14: listener port mismatch")
    if bound_port in MODEL_SERVER_PORTS:
        raise HTTPException(status_code=403, detail=f"OD14: refusing model-server port {bound_port}")
    return cfg, bound_port


def validate_pair_peer_ip(peer_ip: str, *, lan_enabled: bool) -> None:
    from scaffold.v4_runtime.mesh_lan_gate import validate_mesh_bind_host

    if not peer_ip:
        raise HTTPException(status_code=403, detail="OD14: missing peer IP")
    try:
        validate_mesh_bind_host(peer_ip, lan_enabled=lan_enabled)
    except (PermissionError, ValueError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def _request_path_with_query(request: Request) -> str:
    return f"{request.url.path}?{request.url.query}" if request.url.query else request.url.path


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
            raise HTTPException(status_code=403, detail="Guest mode cannot complete device pairing")
        request.state.actor = "pair_bootstrap"
        request.state.device_id = None
        return {"mode": "pair_bootstrap"}

    peer_ip = request.client.host if request.client else ""
    has_device_hdr = bool(request.headers.get("x-hg-device-id") and request.headers.get("x-hg-device-sig"))
    if has_device_hdr:
        if ctx["is_guest"]():
            raise HTTPException(status_code=403, detail="Guest mode cannot access phone companion")
        cfg, target_port = trusted_mesh_and_port(request, ctx)
        try:
            ts_val = float(request.headers.get("x-hg-device-ts") or "")
        except ValueError as exc:
            raise HTTPException(status_code=401, detail="Invalid X-HG-Device-Ts") from exc
        if not math.isfinite(ts_val):
            raise HTTPException(status_code=401, detail="Invalid X-HG-Device-Ts")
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
        except (DeviceRevokedError, PermissionError, StopLatchedError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (PairingError, BadSignatureError) as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        except (ValueError, DeviceMeshError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"Device mesh storage error: {type(exc).__name__}") from exc
        if auth.get("device_role") != "phone_companion":
            raise HTTPException(status_code=403, detail="Device role is not permitted on phone companion routes")
        request.state.actor = "paired_device"
        request.state.device_id = auth["device_id"]
        request.state.device_role = auth["device_role"]
        return auth

    if not allow_user_token:
        raise HTTPException(status_code=401, detail="Paired Ed25519 device authentication required on companion listener")
    if not _is_loopback_peer(peer_ip):
        raise HTTPException(status_code=403, detail="Desktop token is restricted to loopback peers")
    ctx["check_origin"](request)
    ctx["check_token"](request)
    if getattr(request.state, "actor", "hive") != "user":
        raise HTTPException(status_code=403, detail="M3: HIVE actor cannot use phone companion routes as user")
    if ctx["is_guest"]():
        raise HTTPException(status_code=403, detail="Guest mode cannot access phone companion")
    request.state.device_id = "pc_loopback"
    return {"mode": "loopback_user", "device_id": "pc_loopback"}


def sync_coordinator_task_create(ctx: dict[str, Any], task: dict[str, Any], device_id: str | None) -> str | None:
    open_tasks = ctx.get("open_tasks")
    if open_tasks is None:
        return None
    ts = open_tasks()
    try:
        rec = ts.record_operation_task(
            kind="v4_route",
            goal=task["text"],
            role_id="plan",
            summary={
                "source": "phone_companion",
                "phone_task_id": task["task_id"],
                "tool_form": task["tool_form"],
                "state": task["state"],
                "device_id": device_id,
                "progress": task["progress"],
            },
        )
        return str(rec["id"])
    finally:
        ts.close()


def sync_coordinator_task_update(ctx: dict[str, Any], task: dict[str, Any], decision: str) -> None:
    coord_tid = task.get("coordinator_task_id")
    open_tasks = ctx.get("open_tasks")
    if not coord_tid or open_tasks is None:
        return
    ts = open_tasks()
    try:
        rec = ts.store.get(f"task/{coord_tid}")
        if not rec:
            return
        summary = dict(rec.get("summary") or {})
        summary.update({
            "state": task["state"],
            "decision": decision,
            "revision": task["revision"],
            "result_digest": task["result_digest"],
            "result_summary": task["result_summary"],
            "progress": task["progress"],
        })
        rec["summary"] = summary
        ts._append_event(rec, "phone_decision", {"decision": decision, "state": task["state"], "revision": task["revision"]})
        ts.store.set(f"task/{coord_tid}", rec)
    finally:
        ts.close()


def check_command_firewall(ctx: dict[str, Any], text: str, needs_appr: bool) -> None:
    open_membrane = ctx.get("open_membrane")
    firewall_check = ctx.get("firewall_check")
    if open_membrane is None or firewall_check is None:
        return
    m = open_membrane()
    try:
        firewall_check(
            m,
            actor="user",
            tool_id="phone.command",
            effect_kind="local_write",
            targets=[str(Path(ctx["state_root"]) / "phone_companion.sqlite")],
            risk_tier=2 if needs_appr else 1,
            data_class="P1",
            preview_plain=f"Record phone companion task: {text[:80]}",
        )
    finally:
        m.close()

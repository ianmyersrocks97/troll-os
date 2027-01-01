"""Trollie Home PC Bridge Server (FastAPI + Authenticated WS Stream + Pipecat WebRTC Signaling).

Security & Troll OS safety guarantees:
- Fail-closed auth: refuses to start without a non-empty `bearer_token` (or `TROLLIE_BRIDGE_TOKEN`).
- Origin verification on HTTP & WebSocket requests (allows local/Capacitor/no-Origin native clients only).
- Single-use 30s WebSocket tickets (`POST /api/v4/phone/stream-ticket`) so bearer tokens NEVER appear in URLs/logs.
- Phone `/resume` returns 409 `stop_latched` while STOP is latched (matching Troll OS: only PC clears STOP).
- PC-local loopback-only `POST /api/v4/phone/pc/clear-stop` + CLI `python server.py clear-stop` to clear STOP.
- Real pluggable executors via `TROLLIE_EXECUTOR=llm|coordinator` (refuses `/dispatch` with 503 if unconfigured).
- No database created on module import (use `uvicorn server:app_factory --factory --host 127.0.0.1 --port 8843`).
"""
from __future__ import annotations

import argparse
from contextlib import asynccontextmanager
import hmac
import os
from pathlib import Path
import secrets
import time
from typing import Any, AsyncIterator
import uuid

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from executors import resolve_executor_from_env
from job_manager import DurableJobManager, ExecutorUnavailableError, JobExecutor, PushConfig
from pipecat_pipeline import create_webrtc_answer, pipecat_capabilities
from sync_daemon import MdnsAdvertiser, SovereignSyncStore

ALLOWED_ORIGINS = frozenset({
    "http://localhost:5178",
    "http://127.0.0.1:5178",
    "https://localhost",
    "capacitor://localhost",
})
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})
_WS_TICKET_TTL_S = 30.0


class DispatchRequest(BaseModel):
    text: str = Field(min_length=1, max_length=480)
    idempotency_key: str = Field(min_length=1, max_length=96)
    tool_form: str | None = None
    requires_approval: bool = False


class ApproveRequest(BaseModel):
    task_id: str
    decision: str
    revision: int = Field(ge=1)
    result_summary: str = ""


class WebRTCOffer(BaseModel):
    sdp: str
    type: str = "offer"


def create_app(
    db_path: Path | None = None,
    *,
    bearer_token: str | None = None,
    ntfy_url: str | None = None,
    executor: JobExecutor | None = None,
) -> FastAPI:
    token = (bearer_token if bearer_token is not None else os.environ.get("TROLLIE_BRIDGE_TOKEN", "")).strip()
    if not token:
        raise ValueError(
            "TROLLIE_BRIDGE_TOKEN (or explicit bearer_token) is required; refusing to start an unauthenticated bridge."
        )

    clients: set[WebSocket] = set()
    ws_tickets: dict[str, float] = {}

    async def broadcast(event: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(clients):
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            clients.discard(ws)

    store_path = db_path or Path(os.environ.get("TROLLIE_BRIDGE_DB", "trollie_bridge.sqlite"))
    push_cfg = PushConfig(
        ntfy_url=ntfy_url or os.environ.get("TROLLIE_NTFY_URL"),
        bearer_token=os.environ.get("TROLLIE_NTFY_TOKEN"),
    )
    jobs = DurableJobManager(store_path, executor=executor, push_config=push_cfg, on_event=broadcast)
    sync_store = SovereignSyncStore(store_path)
    mdns = MdnsAdvertiser(port=int(os.environ.get("TROLLIE_BRIDGE_PORT", "8843")))

    async def dispatch_pending_offloads() -> int:
        """Drain any stranded sync_offload_queue rows into DurableJobManager once an executor is ready."""
        if not jobs.has_executor or jobs.stop_latched:
            return 0
        dispatched = 0
        for item in sync_store.list_queued_offloads():
            tool_form = "anvil" if item["task_kind"] == "video_gen" else ("bench" if item["task_kind"] == "code_audit" else "lens")
            try:
                j, disp = jobs.enqueue(
                    text=item["prompt"],
                    idempotency_key=f"offload-{item['idempotency_key']}",
                    device_id=item.get("device_id") or "sync-offload",
                    tool_form_override=tool_form,
                )
                sync_store.mark_offload_dispatched(item["idempotency_key"], j["task_id"])
                if disp == "active":
                    jobs.start_background_job(j["task_id"])
                await broadcast({"type": "job_updated", "job": j})
                dispatched += 1
            except Exception:
                pass
        return dispatched

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        jobs.start_pending_active_jobs()
        jobs.start_pending_reject_retries()
        await dispatch_pending_offloads()
        if os.environ.get("TROLLIE_DISABLE_MDNS") != "1":
            await mdns.start_async()
        try:
            yield
        finally:
            await mdns.stop_async()

    app = FastAPI(
        title="Trollie Home PC Bridge",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.jobs = jobs
    app.state.sync = sync_store
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(ALLOWED_ORIGINS),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-HG-Device-Id",
            "X-HG-Device-Nonce",
            "X-HG-Device-Ts",
            "X-HG-Body-Sha256",
            "X-HG-PC-Local",
        ],
    )

    def _check_origin(origin: str | None) -> None:
        if origin and origin not in ALLOWED_ORIGINS:
            raise HTTPException(status_code=403, detail="Origin refused")

    def check_auth(request: Request) -> str:
        _check_origin(request.headers.get("origin"))
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:], token):
            raise HTTPException(status_code=401, detail="Unauthorized bridge token")
        return request.headers.get("X-HG-Device-Id", "trollie-phone")

    def _prune_tickets(now: float) -> None:
        for k in [k for k, exp in ws_tickets.items() if exp <= now]:
            ws_tickets.pop(k, None)

    @app.get("/api/v4/phone/health")
    async def health(request: Request) -> dict[str, Any]:
        _check_origin(request.headers.get("origin"))
        return {
            "ok": True,
            "service": "trollie-pc-bridge",
            "stop_latched": jobs.stop_latched,
            "executor_configured": jobs.has_executor,
            "voice_capabilities": pipecat_capabilities(),
            "push_enabled": bool(push_cfg.ntfy_url),
        }

    @app.post("/api/v4/phone/stream-ticket")
    async def issue_stream_ticket(request: Request) -> dict[str, Any]:
        check_auth(request)
        now = time.monotonic()
        _prune_tickets(now)
        ticket = secrets.token_urlsafe(24)
        ws_tickets[ticket] = now + _WS_TICKET_TTL_S
        return {"ok": True, "ticket": ticket, "expires_in_s": int(_WS_TICKET_TTL_S)}

    @app.get("/api/v4/phone/state")
    async def get_state(request: Request) -> dict[str, Any]:
        dev = check_auth(request)
        return jobs.state_snapshot(device_id=dev)

    @app.post("/api/v4/phone/command")
    @app.post("/api/v4/phone/dispatch")
    async def dispatch_job(body: DispatchRequest, request: Request) -> dict[str, Any]:
        dev = check_auth(request)
        try:
            job, disposition = jobs.enqueue(
                text=body.text.strip(),
                idempotency_key=body.idempotency_key.strip(),
                device_id=dev,
                tool_form_override=body.tool_form,
                requires_approval=body.requires_approval,
            )
        except ExecutorUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        if disposition == "active":
            jobs.start_background_job(job["task_id"])
        if disposition != "duplicate":
            await broadcast({"type": "job_updated", "job": job})
        return {**jobs.state_snapshot(device_id=dev), "disposition": disposition, "task": job}

    @app.post("/api/v4/phone/approve")
    async def approve_job(body: ApproveRequest, request: Request) -> dict[str, Any]:
        dev = check_auth(request)
        try:
            task, promoted = jobs.decide(
                task_id=body.task_id,
                decision=body.decision,
                revision=body.revision,
                summary=body.result_summary,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (PermissionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        reject_confirmed = True
        if task["state"] == "active":
            jobs.start_background_job(task["task_id"])
        elif task["state"] == "rejected":
            # N4: Forward per-job rejection to downstream coordinator and surface honest reject_incomplete flag!
            reject_confirmed = await jobs.forward_rejection_to_executor(task["task_id"])
        await broadcast({
            "type": "job_completed" if task["state"] == "completed" else "job_updated",
            "job": task,
            **({"reject_incomplete": True} if not reject_confirmed else {}),
        })

        if promoted is not None:
            if promoted["state"] == "active":
                jobs.start_background_job(promoted["task_id"])
            await broadcast({"type": "job_updated", "job": promoted})

        return {
            **jobs.state_snapshot(device_id=dev),
            "task": task,
            "promoted_task": promoted,
            "reject_incomplete": not reject_confirmed,
            "checkpoint": {
                "job_id": task["task_id"],
                "effect_id": task["effect_id"],
                "revision": task["revision"],
                "state": task["state"],
                "result_digest": task["result_digest"],
            },
        }

    @app.post("/api/v4/phone/stop")
    async def stop_all(request: Request) -> dict[str, Any]:
        dev = check_auth(request)
        count, confirmed = await jobs.trigger_stop_async()
        await broadcast({"type": "stop_state", "stop_latched": True, "stop_incomplete": not confirmed})
        return {
            **jobs.state_snapshot(device_id=dev),
            "stopped_tasks_count": count,
            "stop_incomplete": not confirmed,
            "disposition": "stopped" if confirmed else "stop_incomplete",
        }

    @app.post("/api/v4/phone/pc/clear-stop")
    async def pc_clear_stop(request: Request) -> dict[str, Any]:
        """PC-local loopback-only route to clear STOP latch (never usable by remote phone)."""
        check_auth(request)
        client_host = request.client.host if request.client else ""
        if client_host not in _LOOPBACK_HOSTS or request.headers.get("X-HG-PC-Local") != "1":
            raise HTTPException(status_code=403, detail="STOP can only be cleared from a local PC session")
        try:
            await jobs.pc_clear_stop_async()
        except PermissionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        await broadcast({"type": "stop_state", "stop_latched": False, "stop_incomplete": False})
        return jobs.state_snapshot(device_id="pc-local")

    @app.post("/api/v4/phone/resume")
    async def resume(request: Request) -> dict[str, Any]:
        dev = check_auth(request)
        try:
            promoted = jobs.resume_queue()
        except PermissionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if promoted:
            await broadcast({"type": "job_updated", "job": promoted})
        return {**jobs.state_snapshot(device_id=dev), "promoted_task": promoted}

    @app.get("/api/v4/phone/checkpoint/{job_id}")
    async def checkpoint(job_id: str, request: Request) -> dict[str, Any]:
        check_auth(request)
        task = jobs.get_job(job_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Unknown job_id")
        return {
            "ok": True,
            "job_id": task["task_id"],
            "effect_id": task["effect_id"],
            "revision": task["revision"],
            "state": task["state"],
            "result_digest": task["result_digest"],
        }

    @app.post("/api/v4/phone/webrtc/offer")
    async def webrtc_offer(offer: WebRTCOffer, request: Request) -> dict[str, Any]:
        dev = check_auth(request)

        async def _dispatch(text: str, tool_form: str | None, needs_appr: bool) -> dict[str, Any]:
            job, disp = jobs.enqueue(
                text=text,
                idempotency_key=f"voice-{uuid.uuid4()}",
                device_id=dev,
                tool_form_override=tool_form,
                requires_approval=needs_appr,
            )
            if disp == "active":
                jobs.start_background_job(job["task_id"])
            await broadcast({"type": "job_updated", "job": job})
            return job

        async def _on_stop() -> None:
            _cnt, confirmed = await jobs.trigger_stop_async()
            await broadcast({"type": "stop_state", "stop_latched": True, "stop_incomplete": not confirmed})

        def _has_pending_approval() -> bool:
            active = jobs.state_snapshot(device_id=dev).get("active_task")
            return bool(active and active.get("state") == "waiting_approval")

        def _get_pending_approval_since() -> float | None:
            active = jobs.state_snapshot(device_id=dev).get("active_task")
            if active and active.get("state") == "waiting_approval":
                ts = active.get("updated_at")
                return float(ts) if ts is not None else None
            return None

        async def _approve_pending(decision: str) -> dict[str, Any] | None:
            active = jobs.state_snapshot(device_id=dev).get("active_task")
            if not active or active.get("state") != "waiting_approval":
                return None
            task, promoted = jobs.decide(
                task_id=active["task_id"],
                decision=decision,
                revision=int(active["revision"]),
            )
            reject_confirmed = True
            if task["state"] == "active":
                jobs.start_background_job(task["task_id"])
            elif task["state"] == "rejected":
                reject_confirmed = await jobs.forward_rejection_to_executor(task["task_id"])
            await broadcast({
                "type": "job_updated",
                "job": task,
                **({"reject_incomplete": True} if not reject_confirmed else {}),
            })
            if promoted is not None:
                if promoted["state"] == "active":
                    jobs.start_background_job(promoted["task_id"])
                await broadcast({"type": "job_updated", "job": promoted})
            return task

        try:
            return await create_webrtc_answer(
                offer.sdp,
                offer.type,
                on_dispatch_job=_dispatch,
                on_visual_event=broadcast,
                on_stop=_on_stop,
                on_approve_pending=_approve_pending,
                has_pending_approval=_has_pending_approval,
                get_pending_approval_since=_get_pending_approval_since,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/v4/sync/catalog")
    async def sync_catalog(request: Request) -> dict[str, Any]:
        check_auth(request)
        return sync_store.catalog()

    @app.get("/api/v4/sync/cartridges/{cartridge_id}")
    async def sync_get_cartridge(cartridge_id: str, request: Request) -> dict[str, Any]:
        check_auth(request)
        item = sync_store.get_cartridge(cartridge_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Unknown cartridge_id")
        return item

    @app.post("/api/v4/sync/cartridges")
    async def sync_register_cartridge(request: Request) -> dict[str, Any]:
        check_auth(request)
        client_host = request.client.host if request.client else ""
        if client_host not in _LOOPBACK_HOSTS or request.headers.get("X-HG-PC-Local") != "1":
            raise HTTPException(status_code=403, detail="Cartridges can only be published from local PC Cartridge Studio")
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Invalid JSON body") from exc
        try:
            saved = sync_store.register_cartridge(body)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        await broadcast({"type": "cartridge_updated", "cartridge_id": saved["id"], "version": saved["version"]})
        return {"ok": True, "cartridge": saved}

    @app.post("/api/v4/sync/upstream")
    async def sync_upstream(request: Request) -> dict[str, Any]:
        dev = check_auth(request)
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Invalid JSON body") from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=422, detail="Upstream sync payload must be a JSON object")
        offloads = body.get("offload_queue")
        if isinstance(offloads, list) and len(offloads) > 0 and jobs.stop_latched:
            raise HTTPException(status_code=409, detail="STOP is latched; refusing new offload_queue jobs")
        try:
            summary, new_offloads = sync_store.ingest_upstream(dev, body)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        # R4-9 & R5 Medium: Bridge both newly ingested AND any previously stranded offload_queue jobs
        dispatched_count = await dispatch_pending_offloads()
        return {**summary, "dispatched_offload_jobs": dispatched_count}

    @app.websocket("/api/v4/phone/stream")
    async def stream(ws: WebSocket) -> None:
        origin = ws.headers.get("origin")
        if origin and origin not in ALLOWED_ORIGINS:
            await ws.close(code=4403)
            return

        ticket = ws.query_params.get("ticket", "")
        now = time.monotonic()
        _prune_tickets(now)
        exp = ws_tickets.pop(ticket, None)
        if exp is None or exp <= now:
            await ws.close(code=4401)
            return

        await ws.accept()
        clients.add(ws)
        try:
            await ws.send_json({"type": "hello", **jobs.state_snapshot()})
            while True:
                msg = await ws.receive_json()
                if msg.get("type") == "ping":
                    await ws.send_json({"type": "pong"})
        except WebSocketDisconnect:
            pass
        finally:
            clients.discard(ws)

    return app


def app_factory() -> FastAPI:
    return create_app(executor=resolve_executor_from_env())


def main() -> None:
    import sys

    parser = argparse.ArgumentParser(description="Trollie Home PC Bridge CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    cs = sub.add_parser("clear-stop", help="Clear a latched STOP on this Home PC")
    cs.add_argument("--db", default=os.environ.get("TROLLIE_BRIDGE_DB", "trollie_bridge.sqlite"))
    cs.add_argument("--port", type=int, default=int(os.environ.get("TROLLIE_BRIDGE_PORT", "8843")))
    cs.add_argument("--force", action="store_true", help="Force clear even if downstream coordinator STOP was unconfirmed")
    args = parser.parse_args()
    if args.cmd == "clear-stop":
        mgr = DurableJobManager(Path(args.db), recover_on_startup=False)
        try:
            mgr.pc_clear_stop(force=bool(args.force))
        except PermissionError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            sys.exit(2)
        # Best-effort notify live local bridge server so connected phones receive stop_state=false immediately
        tok = os.environ.get("TROLLIE_BRIDGE_TOKEN", "").strip()
        if tok:
            import urllib.request

            req = urllib.request.Request(
                f"http://127.0.0.1:{args.port}/api/v4/phone/pc/clear-stop",
                data=b"{}",
                method="POST",
                headers={
                    "Authorization": f"Bearer {tok}",
                    "X-HG-PC-Local": "1",
                    "Content-Type": "application/json",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=2.0):
                    pass
            except Exception:
                pass
        print("STOP cleared on Home PC.")


if __name__ == "__main__":
    main()

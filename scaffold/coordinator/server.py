"""Thin local loopback / Unix-socket FastAPI HIVE Coordinator (replaces browser mock R5).

Enforces Charter M1-M5, M7, 1A, 2B, 3A, 3B, 4B, 5A, 5B and §5.1-5.3:
  - Binds ONLY to loopback 127.0.0.1 (Windows/TCP) or Unix domain socket (POSIX).
  - Enforces per-session bearer/header token (`X-HG-Token`) on all `/api/*` routes.
  - Enforces strict Origin validation against the coordinator's own loopback origin.
  - Serves `HexGenieOS.html` with injected `<meta name="hg-coordinator">` in HTTP response only.
  - Streams ONLY Harmonia Membrane-screened events over SSE `/api/events`.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import hmac
import html as html_lib
import json
import os
import re
import secrets
import sys
import urllib.parse
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse

_HERE = Path(__file__).resolve().parent
_SCAFFOLD = _HERE.parent
_REPO_ROOT = _SCAFFOLD.parent
for _p in (str(_REPO_ROOT), str(_SCAFFOLD)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from scaffold import hive_root  # noqa: E402

if str(hive_root.HIVE_SRC) not in sys.path:
    sys.path.insert(0, str(hive_root.HIVE_SRC))

from hive.memory_store import MemoryStore  # noqa: E402
from hive.storage import Fenced  # noqa: E402
from pydantic import ValidationError  # noqa: E402
from scaffold.coordinator import photo_workflow  # noqa: E402
from scaffold.coordinator.role_registry import PRESENTERS, RoleRegistry  # noqa: E402
from scaffold.coordinator.task_store import MODES, TaskStore  # noqa: E402
from scaffold.docs_pipeline import (  # noqa: E402
    ComparisonWorkspace,
    UnsafePathError,
    build_deck,
    compare_documents,
    ingest_document,
    profile_table,
    query_table,
    scenario_transform,
    validate_path,
)
from scaffold.harmonia.contracts import ActionProposal  # noqa: E402
from scaffold.harmonia.egress import VALID_DATA_CLASSES  # noqa: E402
from scaffold.harmonia.export import graceful_exit_export  # noqa: E402
from scaffold.harmonia.firewall import EffectFirewall  # noqa: E402
from scaffold.harmonia.membrane import Membrane  # noqa: E402

HANDSFREE_LEVEL = "H0"  # Focus 2/3 loopback/UDS coordinator; H2 voice enters in Focus 4

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_HTML = _REPO_ROOT / "scaffold" / "interface" / "genesis" / "HexGenieOS.html"
_SAFE_WS_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def validate_bind_host(host: str) -> str:
    """Refuse non-loopback TCP host bindings (Focus 2 / M2)."""
    if host not in LOOPBACK_HOSTS:
        raise PermissionError(f"Coordinator refuses non-loopback bind host {host!r}")
    return host


class EventHub:
    """Thread-safe SSE subscriber hub."""

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.queues: set[asyncio.Queue[str]] = set()

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def publish(self, event: dict[str, Any]) -> None:
        data = json.dumps(event, separators=(",", ":"), ensure_ascii=False)
        for q in list(self.queues):
            try:
                q.put_nowait(data)
            except asyncio.QueueFull:
                pass

    def publish_threadsafe(self, event: dict[str, Any]) -> None:
        if self.loop is not None and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.publish, event)
        else:
            self.publish(event)


def create_app(
    state_dir: str | Path,
    *,
    token: str | None = None,
    hive_token: str | None = None,
    boot_token: str | None = None,
    html_path: str | Path = DEFAULT_HTML,
    allowed_origins: set[str] | None = None,
    use_dbos: bool = True,
    ready_file: str | Path | None = None,
    ready_info: dict[str, Any] | None = None,
    passphrase: str | None = None,
    recovery_code: str | None = None,
) -> FastAPI:
    state_root = Path(state_dir).resolve()
    state_root.mkdir(parents=True, exist_ok=True)
    docs_root = state_root / "docs_workspace"
    session_token = token or secrets.token_urlsafe(32)
    worker_token = hive_token or secrets.token_urlsafe(32)
    launch_secret = boot_token or secrets.token_urlsafe(32)
    ui_cookie = secrets.token_urlsafe(32)
    boot_state = {"consumed": False}
    if hmac.compare_digest(worker_token, session_token):
        raise ValueError("hive_token must differ from user session token")
    html_file = Path(html_path)
    hub = EventHub()
    dynamic_origins: set[str] = set(allowed_origins or set())

    def open_tasks() -> TaskStore:
        return TaskStore(state_root, passphrase=passphrase, recovery_code=recovery_code)

    def open_membrane() -> Membrane:
        return Membrane(
            state_root / "harmonia.sqlite",
            state_root / "notes",
            passphrase=passphrase,
            recovery_code=recovery_code,
        )

    hive_recovery_code: str | None = None
    if passphrase is not None or recovery_code is not None:
        _init_m = open_membrane()
        try:
            pass
        finally:
            _init_m.close()
        _init_ts = open_tasks()
        try:
            hive_recovery_code = _init_ts.store.recovery_code
        finally:
            _init_ts.close()

    def _safe_doc_filename(name: str | None, default: str = "doc.md") -> str:
        raw = Path(str(name or default)).name
        cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", raw).strip(".")
        if not cleaned or ".." in cleaned:
            return default
        return cleaned[:120]

    def _validate_ws_id(ws_id: str) -> str:
        if not isinstance(ws_id, str) or not _SAFE_WS_RE.fullmatch(ws_id):
            raise HTTPException(status_code=400, detail="invalid workspace_id")
        return ws_id

    def _resolve_doc_target(raw_path: str) -> Path:
        try:
            return validate_path(raw_path, workspace_root=state_root)
        except UnsafePathError as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    def _firewall_check(
        m: Membrane,
        *,
        actor: str,
        tool_id: str,
        effect_kind: str,
        targets: list[str],
        risk_tier: int,
        data_class: str,
        preview_plain: str,
        metadata: dict[str, Any] | None = None,
        reversible: bool = True,
    ):
        prop = ActionProposal(
            id=f"ap-{secrets.token_hex(8)}",
            task_id=str((metadata or {}).get("task_id") or "coordinator"),
            source=actor,
            tool_id=tool_id,
            effect_kind=effect_kind,  # type: ignore[arg-type]
            targets=targets,
            risk_tier=risk_tier,
            data_class=data_class,  # type: ignore[arg-type]
            preview_plain=preview_plain,
            reversible=reversible,
            metadata=dict(metadata or {}),
        )
        ctrl = m.control_state()
        pre_dec = EffectFirewall(allowed_roots=(str(state_root),)).evaluate(prop, ctrl)
        if actor != "user" or pre_dec.verdict != "ALLOW":
            dec = EffectFirewall(membrane=m, allowed_roots=(str(state_root),)).evaluate(prop)
        else:
            dec = pre_dec
        if dec.verdict == "BLOCK":
            raise HTTPException(status_code=403, detail=f"{dec.rule_id}: {dec.why_plain}")
        return dec

    def _check_origin(request: Request) -> None:
        origin = request.headers.get("origin")
        if not origin:
            return
        parsed = urllib.parse.urlparse(origin)
        if parsed.scheme != "http" or parsed.hostname not in LOOPBACK_HOSTS:
            raise HTTPException(status_code=403, detail="Origin refused")
        if dynamic_origins and origin not in dynamic_origins:
            raise HTTPException(status_code=403, detail="Origin refused")

    def _check_token(request: Request) -> None:
        supplied = request.headers.get("x-hg-token")
        if not supplied:
            auth = request.headers.get("authorization", "")
            if auth.lower().startswith("bearer "):
                supplied = auth[7:].strip()
        if not supplied:
            raise HTTPException(status_code=401, detail="Invalid or missing coordinator token")
        if hmac.compare_digest(supplied, session_token):
            hdr_actor = (request.headers.get("x-hg-actor") or "").strip().lower()
            if hdr_actor == "hive" or hdr_actor.startswith("hive:"):
                raise HTTPException(status_code=403, detail="M3: HIVE actor cannot use user session token")
            request.state.actor = "user"
            return
        if hmac.compare_digest(supplied, worker_token):
            request.state.actor = "hive"
            return
        raise HTTPException(status_code=401, detail="Invalid or missing coordinator token")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        hub.attach_loop(asyncio.get_running_loop())
        photo_workflow.set_event_hook(hub.publish_threadsafe)
        if use_dbos and photo_workflow.HAS_DBOS:
            photo_workflow.init_dbos(state_root)
            # Recover any unfinished DBOS workflows without duplicating completed items.
            await asyncio.to_thread(photo_workflow.resume_unfinished_workflows, state_root)
        if ready_info is not None:
            if ready_file:
                rf = Path(ready_file)
                rf.write_text(json.dumps(ready_info), encoding="utf-8")
                if os.name == "posix":
                    os.chmod(rf, 0o600)
            redacted_ready = {
                k: v for k, v in ready_info.items() if k not in ("token", "boot_token", "launchUrl")
            }
            print("COORDINATOR_READY " + json.dumps(redacted_ready), flush=True)
        try:
            yield
        finally:
            photo_workflow.set_event_hook(None)
            if use_dbos and photo_workflow.HAS_DBOS:
                photo_workflow.shutdown_dbos()

    app = FastAPI(title="HexGenieOS HIVE Coordinator", lifespan=lifespan)
    app.state.token = session_token
    app.state.hive_token = worker_token
    app.state.boot_token = launch_secret
    app.state.state_dir = state_root
    app.state.hub = hub
    app.state.allowed_origins = dynamic_origins
    app.state.encrypted = passphrase is not None or recovery_code is not None
    app.state.recovery_code = hive_recovery_code

    @app.middleware("http")
    async def security_gate(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            try:
                _check_origin(request)
                _check_token(request)
            except HTTPException as exc:
                return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        return await call_next(request)

    def _has_valid_user_session(request: Request) -> bool:
        cookie_val = request.cookies.get("hg_ui") or ""
        if cookie_val and hmac.compare_digest(cookie_val, ui_cookie):
            return True
        supplied = request.headers.get("x-hg-token") or ""
        if not supplied:
            auth = request.headers.get("authorization", "")
            if auth.lower().startswith("bearer "):
                supplied = auth[7:].strip()
        if supplied and hmac.compare_digest(supplied, session_token):
            hdr_actor = (request.headers.get("x-hg-actor") or "").strip().lower()
            return not (hdr_actor == "hive" or hdr_actor.startswith("hive:"))
        return False

    @app.get("/", response_class=HTMLResponse)
    async def serve_genesis_ui(request: Request):
        _check_origin(request)
        accept = (request.headers.get("accept") or "").lower()
        if accept and "text/html" not in accept and "*/*" not in accept:
            raise HTTPException(status_code=406, detail="HTML navigation only")
        supplied_boot = request.query_params.get("boot")
        if supplied_boot is not None:
            if boot_state["consumed"] or not hmac.compare_digest(supplied_boot, launch_secret):
                raise HTTPException(status_code=401, detail="Invalid or consumed launch token")
            boot_state["consumed"] = True
            resp = RedirectResponse(
                url="/",
                status_code=303,
                headers={"Cache-Control": "no-store, private", "Referrer-Policy": "no-referrer"},
            )
            resp.set_cookie("hg_ui", ui_cookie, httponly=True, samesite="strict", path="/")
            return resp
        if not _has_valid_user_session(request):
            raise HTTPException(
                status_code=401,
                detail="Coordinator UI requires authenticated user session or single-use launch token",
            )
        if not html_file.is_file():
            raise HTTPException(status_code=404, detail="HexGenieOS.html not built")
        raw_html = html_file.read_text(encoding="utf-8")
        base_url = str(request.base_url).rstrip("/")
        parsed_base = urllib.parse.urlparse(base_url)
        if parsed_base.scheme == "http" and parsed_base.hostname in LOOPBACK_HOSTS:
            dynamic_origins.add(base_url)
        cfg = json.dumps({"baseUrl": base_url, "token": session_token}, separators=(",", ":"))
        meta = f'<meta name="hg-coordinator" content="{html_lib.escape(cfg, quote=True)}">'
        live_csp = (
            "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
            "font-src data:; img-src data: blob:; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-src 'none'; object-src 'none'"
        )
        old_meta = (
            '<meta http-equiv="Content-Security-Policy" '
            "content=\"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
            "font-src data:; img-src data:; base-uri 'none'; form-action 'none'; frame-src 'none'; object-src 'none'\">"
        )
        if old_meta in raw_html:
            served = raw_html.replace(old_meta, f'<meta http-equiv="Content-Security-Policy" content="{live_csp}">\n{meta}', 1)
        else:
            served = raw_html.replace("<title>", f"{meta}\n<title>", 1)
        return HTMLResponse(
            content=served,
            headers={
                "Content-Security-Policy": live_csp,
                "Cache-Control": "no-store, private",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
            },
        )

    @app.get("/api/health")
    def health():
        return {"ok": True, "mode": "live", "dbos": photo_workflow.HAS_DBOS and use_dbos, "handsfree_level": HANDSFREE_LEVEL}

    @app.get("/api/snapshot")
    def snapshot():
        ts = open_tasks()
        m = open_membrane()
        try:
            return {
                "ok": True,
                "tasks": ts.list_tasks(),
                "tiles": ts.list_tiles(),
                "roles": ts.roles.list_roles(),
                "presenter": ts.roles.get_presenter(),
                "presenters": list(PRESENTERS),
                "modes": list(MODES),
                "biological_state": m.biological_state(),
                "control_state": m.control_state(),
                "rank": m.rank()["rank"],
                "active_intent": m.active_intent(),
                "why": m.why(),
                "forge_job": ts.store.get("poseidon/latest"),
            }
        finally:
            ts.close()
            m.close()

    @app.get("/api/events")
    async def sse_events(request: Request):
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=128)
        hub.queues.add(q)

        async def gen():
            try:
                yield f"data: {json.dumps({'type': 'ready'})}\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        msg = await asyncio.wait_for(q.get(), timeout=15.0)
                        yield f"data: {msg}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                hub.queues.discard(q)

        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    @app.get("/api/tasks")
    def list_tasks():
        ts = open_tasks()
        try:
            return {"tasks": ts.list_tasks()}
        finally:
            ts.close()

    @app.post("/api/tasks")
    async def create_task(request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        m = open_membrane()
        try:
            dec = _firewall_check(
                m,
                actor=actor,
                tool_id="tasks.create",
                effect_kind="local_write",
                targets=[str(state_root / "tasks" / "new")],
                risk_tier=1,
                data_class="P0",
                preview_plain="Create a local task record.",
            )
            if dec.verdict == "ESCALATE":
                return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
        finally:
            m.close()
        ts = open_tasks()
        try:
            rec = ts.create_task(
                goal=body.get("goal", "Resize photos"),
                mode=body.get("mode", "show"),
                role_id=body.get("role_id", "image"),
                params=body.get("params"),
                kind=body.get("kind", "photo"),
                tile_id=body.get("tile_id"),
            )
            hub.publish({"type": "task", "task": rec})
            return {"task": rec}
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            ts.close()

    @app.get("/api/tasks/{task_id}")
    def get_task(task_id: str):
        ts = open_tasks()
        try:
            return {"task": ts.get_task(task_id)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            ts.close()

    @app.patch("/api/tasks/{task_id}")
    async def patch_task(task_id: str, request: Request):
        body = await request.json()
        ts = open_tasks()
        try:
            rec = ts.update_task(
                task_id,
                mode=body.get("mode"),
                params=body.get("params"),
                role_id=body.get("role_id"),
                goal=body.get("goal"),
                expected_rev=body.get("expected_rev"),
            )
            hub.publish({"type": "task", "task": rec})
            return {"task": rec}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except Fenced as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            ts.close()

    @app.post("/api/tasks/{task_id}/files")
    async def add_task_file(task_id: str, request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        name = body.get("name", "photo.png")
        b64 = body.get("data_b64")
        if not isinstance(b64, str):
            raise HTTPException(status_code=400, detail="data_b64 string required")
        try:
            raw = base64.b64decode(b64, validate=True)
        except Exception:
            raise HTTPException(status_code=400, detail="invalid base64 payload")
        m = open_membrane()
        try:
            dec = _firewall_check(
                m,
                actor=actor,
                tool_id="tasks.add_file",
                effect_kind="local_write",
                targets=[str(state_root / "tasks" / task_id / _safe_doc_filename(name, "photo.png"))],
                risk_tier=1,
                data_class="P0",
                preview_plain="Attach a user file to a local task.",
                metadata={"task_id": task_id},
            )
            if dec.verdict == "ESCALATE":
                return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
        finally:
            m.close()
        ts = open_tasks()
        try:
            rec = ts.add_input_bytes(task_id, name, raw)
            hub.publish({"type": "task", "task": rec})
            return {"task": rec}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            ts.close()

    @app.post("/api/tasks/{task_id}/batch/start")
    async def start_batch(task_id: str, request: Request):
        actor = getattr(request.state, "actor", "hive")
        m = open_membrane()
        try:
            dec = _firewall_check(
                m,
                actor=actor,
                tool_id="tasks.start_batch",
                effect_kind="local_write",
                targets=[str(state_root / "tasks" / task_id / "batch")],
                risk_tier=1,
                data_class="P1",
                preview_plain="Start a durable local photo batch.",
                metadata={"task_id": task_id},
            )
            if dec.verdict == "ESCALATE":
                return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
        finally:
            m.close()
        try:
            if use_dbos and photo_workflow.HAS_DBOS:
                wf_id = await asyncio.to_thread(photo_workflow.start_batch_async, state_root, task_id)
                ts = open_tasks()
                try:
                    return {"workflow_id": wf_id, "task": ts.get_task(task_id)}
                finally:
                    ts.close()
            else:
                ts = open_tasks()
                try:
                    rec = ts.prepare_batch_run(task_id)
                    wf_id = rec["run"]["workflow_id"]
                finally:
                    ts.close()
                await asyncio.to_thread(photo_workflow.run_batch_sync, str(state_root), task_id)
                ts = open_tasks()
                try:
                    return {"workflow_id": wf_id, "task": ts.get_task(task_id)}
                finally:
                    ts.close()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/tasks/{task_id}/batch/pause")
    def pause_batch(task_id: str, request: Request):
        if getattr(request.state, "actor", "hive") != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot pause user tasks")
        ts = open_tasks()
        try:
            rec = ts.pause_batch(task_id)
            hub.publish({"type": "task", "task": rec})
            return {"task": rec}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        finally:
            ts.close()

    @app.post("/api/tasks/{task_id}/batch/resume")
    async def resume_batch(task_id: str, request: Request):
        if getattr(request.state, "actor", "hive") != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot resume user tasks")
        return await start_batch(task_id, request)

    @app.post("/api/tasks/{task_id}/revoke")
    def revoke_task(task_id: str, request: Request):
        if getattr(request.state, "actor", "hive") != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot revoke user tasks")
        ts = open_tasks()
        try:
            rec = ts.revoke_task(task_id)
            hub.publish({"type": "task", "task": rec})
            return {"task": rec}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        finally:
            ts.close()

    @app.get("/api/tasks/{task_id}/outputs/{item_id}")
    def download_output(task_id: str, item_id: str):
        ts = open_tasks()
        try:
            rec = ts.get_task(task_id)
            out = next((o for o in rec.get("outputs", []) if o["id"] == item_id or o["inputId"] == item_id), None)
            if not out:
                raise HTTPException(status_code=404, detail="output not found")
            data = ts.read_blob_bytes(out["artifact_ref"])
            return Response(
                content=data,
                media_type=out["type"],
                headers={"Content-Disposition": f'attachment; filename="{out["name"]}"', "Cache-Control": "no-store"},
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        finally:
            ts.close()

    @app.post("/api/tasks/{task_id}/tile")
    async def save_task_as_tile(task_id: str, request: Request):
        body = await request.json()
        ts = open_tasks()
        try:
            tile = ts.create_tile_from_task(task_id, body.get("name", "Photo tool"), body.get("editable"))
            hub.publish({"type": "tile", "tile": tile})
            return {"tile": tile}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            ts.close()

    @app.get("/api/tiles")
    def list_tiles():
        ts = open_tasks()
        try:
            return {"tiles": ts.list_tiles()}
        finally:
            ts.close()

    @app.post("/api/tiles/{tile_id}/run")
    async def run_tile_on_files(tile_id: str, request: Request):
        body = await request.json()
        files = body.get("files") or []
        if not isinstance(files, list) or not files:
            raise HTTPException(status_code=400, detail="files list required")
        ts = open_tasks()
        try:
            tile = ts.get_tile(tile_id)
            rec = ts.create_task(
                goal=body.get("goal") or f"Tile: {tile['name']}",
                mode="reuse",
                role_id=tile.get("role_id", "craft"),
                params=tile["params"],
                kind="batch",
                tile_id=tile_id,
            )
            for f in files:
                raw = base64.b64decode(f["data_b64"], validate=True)
                rec = ts.add_input_bytes(rec["id"], f.get("name", "photo.png"), raw)
            tid = rec["id"]
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            ts.close()

        return await start_batch(tid, request)

    @app.get("/api/roles")
    def list_roles(pack: str | None = None):
        ts = open_tasks()
        try:
            if pack is not None and pack not in ("forge", "guild", "custom", "all"):
                raise HTTPException(status_code=400, detail=f"unknown role pack {pack!r}")
            filter_pack = None if pack in (None, "all") else pack
            return {"roles": ts.roles.list_roles(filter_pack), "presenter": ts.roles.get_presenter(), "presenters": list(PRESENTERS)}
        finally:
            ts.close()

    @app.post("/api/roles/pack")
    async def load_role_pack(request: Request):
        actor = getattr(request.state, "actor", "hive")
        if actor != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot alter Pantheon role packs")
        body = await request.json()
        pack = body.get("pack", "guild")
        ts = open_tasks()
        try:
            loaded = ts.roles.load_pack(pack)
            roles = ts.roles.list_roles()
            hub.publish({"type": "roles", "roles": roles})
            return {"ok": True, "pack": pack, "loaded": loaded, "roles": roles}
        except (PermissionError, ValueError) as exc:
            status = 403 if isinstance(exc, PermissionError) else 400
            raise HTTPException(status_code=status, detail=str(exc))
        finally:
            ts.close()

    @app.post("/api/roles")
    async def register_role(request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        ts = open_tasks()
        try:
            role = ts.roles.register_role(body, actor=actor)
            hub.publish({"type": "roles", "roles": ts.roles.list_roles()})
            return {"role": role, "roles": ts.roles.list_roles()}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            ts.close()

    @app.put("/api/presenter")
    async def set_presenter(request: Request):
        actor = getattr(request.state, "actor", "hive")
        if actor != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot alter presenter")
        body = await request.json()
        ts = open_tasks()
        try:
            pres = ts.roles.set_presenter(body.get("presenter", ""))
            hub.publish({"type": "presenter", "presenter": pres})
            return {"presenter": pres}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            ts.close()

    @app.get("/api/forge/snapshot")
    def forge_snapshot():
        """Validate and return the live HIVE Store Poseidon/Forge snapshot matching grid05a/forge.mjs."""
        ts = open_tasks()
        try:
            job = ts.store.get("poseidon/latest")
            if not job:
                return {"snapshot": None}
            row = dict(ts.store.get(f"forge/{job}"))
            seq = row.pop("event_cursor", None)
            state_map = {
                "QUEUED": "queued",
                "RUNNING": "running",
                "HELD": "paused",
                "WITHDRAWN": "cancelled",
                "ACCEPTED": "done",
                "FAILED": "failed",
            }
            st = state_map.get(row.get("state"))
            snap = {
                "source": "forge",
                "run": job,
                "task": "HIVE-242",
                "attempt": row.get("generation"),
                "seq": seq,
                "state": st,
                "truth": "live",
                "kind": "render" if st == "running" else "verify",
                "progress": {"done": row.get("cursor", 0), "total": len(row.get("inputs", []))},
            }
            return {"snapshot": snap}
        finally:
            ts.close()

    # ---- Harmonia Membrane routes (M1-M7, 1A, 2B, 5A, 5B) ----

    @app.post("/api/harmonia/proposals")
    async def submit_proposal(request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        m = open_membrane()
        try:
            res = m.submit(body, actor=actor)
            hub.publish({"type": "proposal", "decision": res["decision"], "provenance_id": res["provenance_id"], "proposal": res["proposal"]})
            return res
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            m.close()

    @app.get("/api/harmonia/why")
    def harmonia_why(request: Request, provenance_id: int | None = None):
        if getattr(request.state, "actor", "hive") != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot query user provenance log")
        m = open_membrane()
        try:
            return {"why": m.why(provenance_id)}
        finally:
            m.close()

    @app.post("/api/harmonia/override")
    async def harmonia_override(request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        m = open_membrane()
        try:
            res = m.override(body.get("kind", ""), body.get("provenance_id"), rule_id=body.get("rule_id"), actor=actor)
            if body.get("kind") == "stop":
                # M4: Stop halts active running batches immediately as well.
                ts = open_tasks()
                try:
                    for t in ts.list_tasks():
                        if (t.get("run") or {}).get("state") == "running":
                            ts.pause_batch(t["id"])
                finally:
                    ts.close()
            hub.publish({"type": "override", "result": res})
            return res
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            m.close()

    @app.post("/api/harmonia/state")
    async def harmonia_set_state(request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        m = open_membrane()
        try:
            bio = m.set_biological_state(
                mode=body.get("mode"),
                solar_phase=body.get("solar_phase"),
                cycle_minute=body.get("cycle_minute"),
                fatigue_score=body.get("fatigue_score"),
                stress_score=body.get("stress_score"),
                manual_lock=body.get("manual_lock"),
                actor=actor,
            )
            hub.publish({"type": "biological_state", "biological_state": bio})
            return {"biological_state": bio}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            m.close()

    @app.post("/api/harmonia/flush")
    def harmonia_flush(request: Request):
        actor = getattr(request.state, "actor", "hive")
        m = open_membrane()
        try:
            res = m.flush_transition(actor=actor)
            hub.publish({"type": "flush", "result": res})
            return res
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        finally:
            m.close()

    @app.post("/api/harmonia/intent")
    async def harmonia_intent(request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        m = open_membrane()
        try:
            anchor = m.start_intent(body.get("intent", ""), body.get("done_when", ""), actor=actor)
            hub.publish({"type": "intent", "intent": anchor})
            return {"intent": anchor}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            m.close()

    @app.post("/api/harmonia/intent/close")
    async def harmonia_intent_close(request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        m = open_membrane()
        try:
            rec = m.close_intent(int(body["id"]), body.get("outcome", "done"), actor=actor)
            hub.publish({"type": "intent", "intent": None, "closed": rec})
            return {"intent": rec}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except (KeyError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            m.close()

    @app.post("/api/stop")
    async def immediate_stop(request: Request):
        """M4: Immediate user stop without any model in the path."""
        actor = getattr(request.state, "actor", "hive")
        if actor != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot invoke user stop endpoint")
        return _do_stop(open_membrane, open_tasks, hub)

    # ---- Focus 3 / HV4 Firewall, Memory, Docs/Spreadsheets/Deck & System routes ----

    @app.post("/api/firewall/evaluate")
    async def firewall_evaluate(request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        try:
            prop = ActionProposal.model_validate(body)
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if actor != "user" and prop.source != "hive":
            raise HTTPException(status_code=403, detail="M3: HIVE caller may only submit source='hive'")
        m = open_membrane()
        try:
            dec = EffectFirewall(membrane=m, allowed_roots=(str(state_root),)).evaluate(prop)
            if dec.verdict == "ESCALATE":
                hub.publish({"type": "proposal", "decision": "awaiting_confirm", "proposal": prop.model_dump()})
            return {"ok": True, "decision": dec.model_dump()}
        finally:
            m.close()

    @app.post("/api/memory/remember")
    async def memory_remember(request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        key = body.get("key")
        if not isinstance(key, str) or not key.strip():
            raise HTTPException(status_code=400, detail="memory key must be a non-empty string")
        if "value" in body:
            value = body["value"]
        elif "content" in body:
            value = body["content"]
        else:
            raise HTTPException(status_code=400, detail="memory value or content is required")
        data_class = body.get("data_class") or "P0"
        if data_class not in VALID_DATA_CLASSES:
            raise HTTPException(status_code=400, detail=f"invalid data_class {data_class!r}")
        project_id = body.get("project_id") or "default"
        scope = body.get("scope") or "user"
        ttl_seconds = body.get("ttl_seconds")
        reason = body.get("reason") or "remember"
        source = actor if actor != "user" else (body.get("source") or "user")
        m = open_membrane()
        try:
            dec = _firewall_check(
                m,
                actor=actor,
                tool_id="memory.remember",
                effect_kind="local_write",
                targets=[str(state_root / "hive.sqlite3")],
                risk_tier=1,
                data_class=data_class,
                preview_plain=f"Remember local memory item in project {str(project_id)[:32]}.",
            )
            if dec.verdict == "ESCALATE":
                return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
        finally:
            m.close()
        ts = open_tasks()
        try:
            ms = MemoryStore(ts.store)
            res = ms.remember(
                key=key.strip(),
                value=value,
                project_id=project_id,
                scope=scope,
                data_class=data_class,
                source=source,
                ttl_seconds=ttl_seconds,
                reason=reason,
            )
            return {"ok": True, **res}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            ts.close()

    @app.get("/api/memory/search")
    def memory_search(q: str = "", project_id: str = "default", scope: str | None = None, limit: int = 10):
        allowed_scopes = [s.strip() for s in scope.split(",") if s.strip()] if scope else ["user"]
        capped = max(0, min(int(limit), 100))
        ts = open_tasks()
        try:
            ms = MemoryStore(ts.store)
            hits = ms.semantic_search(q, project_id=project_id, allowed_scopes=allowed_scopes, limit=capped)
            for h in hits:
                v = h.get("value")
                h["text"] = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
            return {"ok": True, "hits": hits}
        finally:
            ts.close()

    @app.post("/api/memory/forget")
    async def memory_forget(request: Request):
        actor = getattr(request.state, "actor", "hive")
        if actor != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot forget user memories")
        body = await request.json()
        key = body.get("key")
        if not isinstance(key, str) or not key.strip():
            raise HTTPException(status_code=400, detail="memory key must be a non-empty string")
        project_id = body.get("project_id") or "default"
        reason = body.get("reason") or "user_forget"
        scope = body.get("scope") or "user"
        m = open_membrane()
        try:
            dec = _firewall_check(
                m,
                actor=actor,
                tool_id="memory.forget",
                effect_kind="local_write",
                targets=[str(state_root / "hive.sqlite3")],
                risk_tier=1,
                data_class="P0",
                preview_plain="Forget a user memory permanently.",
            )
            if dec.verdict == "ESCALATE":
                return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
        finally:
            m.close()
        ts = open_tasks()
        try:
            ms = MemoryStore(ts.store)
            res = ms.forget(key.strip(), project_id=project_id, reason=reason)
            post_hits = ms.semantic_search(key.strip(), project_id=project_id, allowed_scopes=[scope])
            return {"ok": True, **res, "hits": len(post_hits)}
        finally:
            ts.close()

    @app.post("/api/memory/rollback")
    async def memory_rollback(request: Request):
        actor = getattr(request.state, "actor", "hive")
        if actor != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot rollback memory commits")
        body = await request.json()
        commit_id = body.get("commit_id")
        if not isinstance(commit_id, str) or not commit_id.strip():
            raise HTTPException(status_code=400, detail="commit_id is required")
        reason = body.get("reason") or "rollback"
        m = open_membrane()
        try:
            dec = _firewall_check(
                m,
                actor=actor,
                tool_id="memory.rollback",
                effect_kind="local_write",
                targets=[str(state_root / "hive.sqlite3")],
                risk_tier=1,
                data_class="P0",
                preview_plain="Roll back memory store to a prior commit.",
            )
            if dec.verdict == "ESCALATE":
                return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
        finally:
            m.close()
        ts = open_tasks()
        try:
            ms = MemoryStore(ts.store)
            res = ms.rollback(commit_id.strip(), reason=reason)
            return {"ok": True, **res}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"unknown commit_id {exc}")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            ts.close()

    @app.post("/api/memory/janitor")
    async def memory_janitor(request: Request):
        actor = getattr(request.state, "actor", "hive")
        if actor != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot run memory janitor")
        raw_body = await request.body()
        body = json.loads(raw_body) if raw_body else {}
        m = open_membrane()
        try:
            dec = _firewall_check(
                m,
                actor=actor,
                tool_id="memory.janitor",
                effect_kind="local_write",
                targets=[str(state_root / "hive.sqlite3")],
                risk_tier=1,
                data_class="P0",
                preview_plain="Purge expired memory entries.",
            )
            if dec.verdict == "ESCALATE":
                return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
        finally:
            m.close()
        ts = open_tasks()
        try:
            ms = MemoryStore(ts.store)
            res = ms.purge_expired(now=body.get("now"))
            return {"ok": True, **res}
        finally:
            ts.close()

    @app.post("/api/docs/ingest")
    async def docs_ingest(request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        if "path" in body and body["path"]:
            target = _resolve_doc_target(str(body["path"]))
        elif "text" in body:
            safe_name = _safe_doc_filename(body.get("name"), "input.md")
            up_dir = docs_root / "uploads"
            m = open_membrane()
            try:
                dec = _firewall_check(
                    m,
                    actor=actor,
                    tool_id="docs.ingest",
                    effect_kind="local_write",
                    targets=[str(up_dir / safe_name)],
                    risk_tier=1,
                    data_class="P1",
                    preview_plain=f"Ingest user text {safe_name} locally.",
                )
                if dec.verdict == "ESCALATE":
                    return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
            finally:
                m.close()
            up_dir.mkdir(parents=True, exist_ok=True)
            target = up_dir / f"{secrets.token_hex(6)}-{safe_name}"
            target.write_text(str(body["text"]), encoding="utf-8")
        else:
            raise HTTPException(status_code=400, detail="path or text required")
        try:
            doc = ingest_document(target, workspace_root=state_root)
            return {"ok": True, "document": doc}
        except UnsafePathError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/docs/compare")
    async def docs_compare(request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        title = str(body.get("title") or "Document Comparison")
        ws_id = f"ws-{secrets.token_hex(6)}"
        if body.get("path_a") and body.get("path_b"):
            src_a = _resolve_doc_target(str(body["path_a"]))
            src_b = _resolve_doc_target(str(body["path_b"]))
        elif "before" in body and "after" in body:
            ws_dir = docs_root / ws_id
            m = open_membrane()
            try:
                dec = _firewall_check(
                    m,
                    actor=actor,
                    tool_id="docs.compare",
                    effect_kind="local_write",
                    targets=[str(ws_dir / "before.md"), str(ws_dir / "after.md")],
                    risk_tier=1,
                    data_class="P1",
                    preview_plain="Save pasted comparison documents inside local workspace.",
                )
                if dec.verdict == "ESCALATE":
                    return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
            finally:
                m.close()
            ws_dir.mkdir(parents=True, exist_ok=True)
            src_a = ws_dir / "before.md"
            src_b = ws_dir / "after.md"
            src_a.write_text(str(body["before"]), encoding="utf-8")
            src_b.write_text(str(body["after"]), encoding="utf-8")
        else:
            raise HTTPException(status_code=400, detail="path_a/path_b or before/after required")

        try:
            cmp = compare_documents(src_a, src_b, workspace_root=state_root)
        except UnsafePathError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        rev = 0
        out_ws_id: str | None = None
        if cmp["claims"]:
            docs_root.mkdir(parents=True, exist_ok=True)
            ws = ComparisonWorkspace(docs_root / f"{ws_id}.sqlite")
            try:
                rev = ws.init_from_comparison(cmp, title=title)
            finally:
                ws.close()
            (docs_root / "latest.txt").write_text(ws_id, encoding="utf-8")
            out_ws_id = ws_id

        return {
            "ok": True,
            "workspace_id": out_ws_id,
            "revision": rev,
            "comparison": cmp,
            "claims": cmp["claims"],
        }

    @app.post("/api/docs/edit")
    async def docs_edit(request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        ws_id = _validate_ws_id(str(body.get("workspace_id") or ""))
        db_path = docs_root / f"{ws_id}.sqlite"
        if not db_path.is_file():
            raise HTTPException(status_code=404, detail="workspace not found")
        action = str(body.get("action") or "")
        m = open_membrane()
        try:
            dec = _firewall_check(
                m,
                actor=actor,
                tool_id="docs.edit",
                effect_kind="local_write",
                targets=[str(db_path)],
                risk_tier=1,
                data_class="P1",
                preview_plain=f"Update local document workspace ({action[:24]}).",
            )
            if dec.verdict == "ESCALATE":
                return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
        finally:
            m.close()
        ws = ComparisonWorkspace(db_path)
        try:
            cur_rev, _ = ws.current_state()
            target_rev = int(body["rev"]) if "rev" in body and body["rev"] is not None else cur_rev
            if action == "correct_date":
                new_rev = ws.correct_date(target_rev, str(body["claim_id"]), str(body["new_date"]), note=body.get("note"))
            elif action == "correct_fact":
                new_rev = ws.correct_fact(target_rev, str(body["claim_id"]), str(body["new_fact"]), note=body.get("note"))
            elif action == "edit_checklist":
                new_rev = ws.edit_checklist(target_rev, str(body["claim_id"]), str(body["task_text"]))
            elif action == "select_claims":
                new_rev = ws.select_claims(target_rev, list(body["selected_ids"]))
            elif action == "undo":
                new_rev = ws.undo(target_rev)
            else:
                raise HTTPException(status_code=400, detail=f"unsupported docs edit action {action!r}")
            _, state = ws.current_state()
            return {"ok": True, "workspace_id": ws_id, "revision": new_rev, "state": state}
        except KeyError as exc:
            raise HTTPException(status_code=400, detail=f"missing field {exc}")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            ws.close()

    @app.post("/api/docs/checklist")
    async def docs_checklist(request: Request):
        body = await request.json()
        ws_id = body.get("workspace_id")
        if ws_id:
            ws_id = _validate_ws_id(str(ws_id))
            db_path = docs_root / f"{ws_id}.sqlite"
            if not db_path.is_file():
                raise HTTPException(status_code=404, detail="workspace not found")
            ws = ComparisonWorkspace(db_path)
            try:
                rev, state = ws.current_state()
                return {"ok": True, "workspace_id": ws_id, "revision": rev, "items": state["items"]}
            finally:
                ws.close()
        raw_text = str(body.get("text") or "")
        text_sha = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
        items = []
        offset = 0
        for line_no, raw_line in enumerate(raw_text.splitlines(keepends=True), start=1):
            clean = raw_line.rstrip("\r\n").strip()
            line_bytes = len(raw_line.encode("utf-8"))
            if clean:
                items.append({
                    "id": f"CHK{len(items) + 1}",
                    "kind": "Checklist item",
                    "quote": clean,
                    "fact": clean,
                    "task": clean,
                    "manual": False,
                    "conflict": False,
                    "citations": [{
                        "side": "input",
                        "file": "inline.txt",
                        "line": line_no,
                        "offset": offset,
                        "length": len(clean.encode("utf-8")),
                        "sha256": text_sha,
                        "quote": clean,
                    }],
                })
            offset += line_bytes
        return {"ok": True, "items": items}

    @app.post("/api/docs/deck")
    async def docs_deck(request: Request):
        raw_body = await request.body()
        body = json.loads(raw_body) if raw_body else {}
        title = body.get("title")
        ws_id = body.get("workspace_id")
        source: Any = None
        if ws_id:
            ws_id = _validate_ws_id(str(ws_id))
            db_path = docs_root / f"{ws_id}.sqlite"
            if not db_path.is_file():
                raise HTTPException(status_code=404, detail="workspace not found")
            ws = ComparisonWorkspace(db_path)
            try:
                _, source = ws.current_state()
            finally:
                ws.close()
        elif isinstance(body.get("comparison"), dict):
            source = body["comparison"]
        elif isinstance(body.get("items"), list):
            source = body["items"]
        elif (docs_root / "latest.txt").is_file():
            latest = (docs_root / "latest.txt").read_text(encoding="utf-8").strip()
            if latest and _SAFE_WS_RE.fullmatch(latest) and (docs_root / f"{latest}.sqlite").is_file():
                ws = ComparisonWorkspace(docs_root / f"{latest}.sqlite")
                try:
                    _, source = ws.current_state()
                finally:
                    ws.close()
        if source is None:
            source = []
        deck = build_deck(source, title=title)
        return {"ok": True, **deck}

    @app.post("/api/docs/analyze")
    async def docs_analyze(request: Request):
        actor = getattr(request.state, "actor", "hive")
        body = await request.json()
        if body.get("path"):
            target = _resolve_doc_target(str(body["path"]))
        elif "csv_text" in body:
            safe_name = _safe_doc_filename(body.get("name"), "table.csv")
            if not safe_name.lower().endswith((".csv", ".tsv")):
                safe_name = f"{safe_name}.csv"
            tbl_dir = docs_root / "tables"
            m = open_membrane()
            try:
                dec = _firewall_check(
                    m,
                    actor=actor,
                    tool_id="docs.analyze",
                    effect_kind="local_write",
                    targets=[str(tbl_dir / safe_name)],
                    risk_tier=1,
                    data_class="P1",
                    preview_plain=f"Write local CSV table {safe_name} for offline DuckDB query.",
                )
                if dec.verdict == "ESCALATE":
                    return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
            finally:
                m.close()
            tbl_dir.mkdir(parents=True, exist_ok=True)
            target = tbl_dir / f"{secrets.token_hex(6)}-{safe_name}"
            target.write_text(str(body["csv_text"]), encoding="utf-8")
        else:
            raise HTTPException(status_code=400, detail="path or csv_text required")

        mode = str(body.get("mode") or "profile")
        sheet = body.get("sheet", 0)
        try:
            if mode == "profile":
                res = profile_table(target, workspace_root=state_root, sheet=sheet)
            elif mode == "query":
                res = query_table(
                    target,
                    str(body.get("sql") or ""),
                    table_name=str(body.get("table_name") or "data"),
                    workspace_root=state_root,
                    sheet=sheet,
                )
            elif mode == "scenario":
                res = scenario_transform(
                    target,
                    filters=body.get("filters"),
                    multipliers=body.get("multipliers"),
                    add_columns=body.get("add_columns"),
                    workspace_root=state_root,
                    sheet=sheet,
                )
            else:
                raise HTTPException(status_code=400, detail=f"unsupported analyze mode {mode!r}")
            return {"ok": True, "result": res}
        except UnsafePathError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except HTTPException:
            raise
        except (ValueError, KeyError, IndexError, FileNotFoundError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            if exc.__class__.__module__.startswith("duckdb"):
                raise HTTPException(status_code=400, detail=str(exc))
            raise

    @app.post("/api/system/offline-switch")
    async def system_offline_switch(request: Request):
        actor = getattr(request.state, "actor", "hive")
        if actor != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot toggle Offline Switch")
        body = await request.json()
        m = open_membrane()
        try:
            cs = m.set_offline_switch(bool(body.get("enabled")), actor="user")
            hub.publish({"type": "override", "kind": "offline_switch", "control_state": cs})
            return {"ok": True, "offline_switch": cs["offline_switch"], "control_state": cs}
        finally:
            m.close()

    @app.post("/api/system/graceful-exit")
    async def system_graceful_exit(request: Request):
        actor = getattr(request.state, "actor", "hive")
        if actor != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot perform Graceful Exit export")
        body = await request.json()
        confirm_t2 = bool(body.get("confirm_t2"))
        readback_phrase = str(body.get("readback_phrase") or "")
        m = open_membrane()
        ts = open_tasks()
        try:
            export_dir = state_root / "exports" / f"exit-{secrets.token_hex(6)}"
            res = graceful_exit_export(
                export_dir,
                membrane=m,
                confirm_t2=confirm_t2,
                readback_phrase=readback_phrase,
                hive_store=ts.store,
            )
            hub.publish({"type": "export", "result": {"exported_ts": res["exported_ts"], "files": res["files"]}})
            return {"ok": True, **res}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        finally:
            ts.close()
            m.close()

    @app.get("/api/rank")
    def get_rank():
        m = open_membrane()
        try:
            return m.rank()
        finally:
            m.close()

    @app.post("/api/system/clear-stop")
    def system_clear_stop(request: Request):
        actor = getattr(request.state, "actor", "hive")
        if actor != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot clear user stop latch")
        m = open_membrane()
        try:
            cs = m.clear_stop(actor="user")
            hub.publish({"type": "override", "kind": "clear_stop", "control_state": cs})
            return {"ok": True, "stop_latched": cs["stop_latched"], "control_state": cs}
        finally:
            m.close()

    return app


def _do_stop(open_membrane, open_tasks, hub: EventHub) -> dict[str, Any]:
    m = open_membrane()
    try:
        res = m.override("stop", actor="user")
    finally:
        m.close()
    ts = open_tasks()
    paused = []
    try:
        for t in ts.list_tasks():
            if (t.get("run") or {}).get("state") == "running":
                ts.pause_batch(t["id"])
                paused.append(t["id"])
    finally:
        ts.close()
    out = {**res, "paused_tasks": paused}
    hub.publish({"type": "stop", "result": out})
    return out


def main(argv: list[str] | None = None) -> int:
    import socket
    import uvicorn

    ap = argparse.ArgumentParser(prog="python -B -m scaffold.coordinator.server")
    ap.add_argument("--state-dir", required=True)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--uds", default=None, help="Unix domain socket path (POSIX)")
    ap.add_argument("--html", default=str(DEFAULT_HTML))
    ap.add_argument("--token", default=None)
    ap.add_argument("--ready-file", default=None, help="Optional JSON path written with {baseUrl, token}")
    ap.add_argument("--no-dbos", action="store_true")
    ap.add_argument("--passphrase-env", default=None, help="Optional env var holding SQLCipher vault passphrase")
    args = ap.parse_args(argv)

    vault_pass = os.environ.get(args.passphrase_env) if args.passphrase_env else None
    token = args.token or secrets.token_urlsafe(32)
    boot_token = secrets.token_urlsafe(32)
    if args.uds:
        info = {"uds": args.uds, "token": token, "boot_token": boot_token}
        app = create_app(
            args.state_dir,
            token=token,
            boot_token=boot_token,
            html_path=args.html,
            use_dbos=not args.no_dbos,
            ready_file=args.ready_file,
            ready_info=info,
            passphrase=vault_pass,
        )
        uvicorn.run(app, uds=args.uds, log_level="warning")
        return 0

    host = validate_bind_host(args.host)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, args.port))
    sock.listen(128)
    bound_port = sock.getsockname()[1]
    base_url = f"http://{host}:{bound_port}"
    localhost_url = f"http://localhost:{bound_port}"
    info = {"baseUrl": base_url, "port": bound_port, "token": token, "launchUrl": f"{base_url}/?boot={boot_token}"}
    app = create_app(
        args.state_dir,
        token=token,
        boot_token=boot_token,
        html_path=args.html,
        allowed_origins={base_url, localhost_url},
        use_dbos=not args.no_dbos,
        ready_file=args.ready_file,
        ready_info=info,
        passphrase=vault_pass,
    )
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=bound_port, log_level="warning"))
    server.run(sockets=[sock])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

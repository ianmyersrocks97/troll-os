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
import hmac
import html as html_lib
import json
import os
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

from scaffold.coordinator import photo_workflow  # noqa: E402
from scaffold.coordinator.role_registry import PRESENTERS, RoleRegistry  # noqa: E402
from scaffold.coordinator.task_store import MODES, TaskStore  # noqa: E402
from scaffold.harmonia.membrane import Membrane  # noqa: E402

try:
    from hive.storage import Fenced  # type: ignore  # noqa: E402
except Exception:  # pragma: no cover
    Fenced = PermissionError  # type: ignore

HANDSFREE_LEVEL = "H0"  # Focus 2 loopback/UDS coordinator; H2 voice enters in Focus 4

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_HTML = _REPO_ROOT / "scaffold" / "interface" / "genesis" / "HexGenieOS.html"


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
) -> FastAPI:
    state_root = Path(state_dir).resolve()
    state_root.mkdir(parents=True, exist_ok=True)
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
        return TaskStore(state_root)

    def open_membrane() -> Membrane:
        return Membrane(state_root / "harmonia.sqlite", state_root / "notes")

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
        body = await request.json()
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
        body = await request.json()
        name = body.get("name", "photo.png")
        b64 = body.get("data_b64")
        if not isinstance(b64, str):
            raise HTTPException(status_code=400, detail="data_b64 string required")
        try:
            raw = base64.b64decode(b64, validate=True)
        except Exception:
            raise HTTPException(status_code=400, detail="invalid base64 payload")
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
    async def start_batch(task_id: str):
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
        return await start_batch(task_id)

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

        return await start_batch(tid)

    @app.get("/api/roles")
    def list_roles():
        ts = open_tasks()
        try:
            return {"roles": ts.roles.list_roles(), "presenter": ts.roles.get_presenter(), "presenters": list(PRESENTERS)}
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
    args = ap.parse_args(argv)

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
    )
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=bound_port, log_level="warning"))
    server.run(sockets=[sock])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

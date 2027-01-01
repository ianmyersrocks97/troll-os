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
import binascii
import contextlib
import hashlib
import hmac
import importlib
import html as html_lib
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid
from contextlib import ExitStack, asynccontextmanager, closing
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import cache
from pathlib import Path
from types import SimpleNamespace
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
from scaffold.coordinator.role_registry import PACKS, PRESENTERS, RoleRegistry  # noqa: E402
from scaffold.coordinator.task_store import MODES, TaskStore  # noqa: E402
from scaffold.coordinator.intent_jobs import cancel_active as _cancel_creator_jobs  # noqa: E402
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
from scaffold.audio_pipeline import (  # noqa: E402
    ReversibleEditList,
    SUPPORTED_AUDIO_EXTS,
    UnsafeAudioPathError,
    analyze_hum,
    inspect_track,
    process_narration,
    validate_audio_path,
)
from scaffold.harmonia.contracts import ActionProposal  # noqa: E402
from scaffold.harmonia.egress import VALID_DATA_CLASSES  # noqa: E402
from scaffold.harmonia.export import graceful_exit_export  # noqa: E402
from scaffold.harmonia.firewall import EffectFirewall  # noqa: E402
from scaffold.harmonia.membrane import Membrane  # noqa: E402
from scaffold.harmonia.state_engine import (  # noqa: E402
    RECORDED_DAY_REPLAY_FIXTURE,
    ActivityWatchAdapter,
    StateEngineConfig,
    compute_solar_phase,
    evaluate_tick,
    replay_activity_day,
    rotation_for_state,
)
from scaffold.harmonia.wind_down import (  # noqa: E402
    defer_wind_down,
    read_latest_snapshot,
    run_wind_down,
)
from scaffold.voice.barge_in import VoiceSessionController  # noqa: E402
from scaffold.voice import grammar as _voice_grammar  # noqa: E402
from scaffold.voice.tts import LocalOfflineTTS, truncate_to_speech_budget  # noqa: E402
from scaffold.sandbox import (  # noqa: E402
    confine_path as sandbox_confine_path,
    gate_action,
    srt_win_status,
    verify_toolhive,
)
from scaffold.harmonia.registry import (  # noqa: E402
    check_coach_lane,
    default_coach_archetypes,
)
from scaffold.harmonia.laya_gate import LayaGate, validate_laya_base  # noqa: E402
from scaffold.harmonia.maintenance_scheduler import MaintenanceScheduler  # noqa: E402
from scaffold.learning import TUTOR_KINDS  # noqa: E402
from scaffold.harmonia_channels.ambient import AmbientController  # noqa: E402
from scaffold.harmonia_channels.gestures_and_audit import run_handsfree_14_loop_audit  # noqa: E402
from scaffold.adapters_factory.code_and_skills import load_anthropic_skills  # noqa: E402
from scaffold.adapters_factory.story_and_handoff import build_storyboard  # noqa: E402
from scaffold.adapters_factory.catalog_registry import (  # noqa: E402
    search_verified_catalog,
    verify_catalog_bindings,
)

HANDSFREE_LEVEL = "H3"  # Focus 4 voice loop, Harmonia state/wind-down, and audio studio wired over H1 spine
_MAX_VOICE_WAV_BYTES = 16 * 1024 * 1024
_MAX_AUDIO_UPLOAD_BYTES = 32 * 1024 * 1024
_MAX_AUDIO_UPLOAD_JSON = 4 * ((_MAX_AUDIO_UPLOAD_BYTES + 2) // 3) + 8192
_MAX_AUDIO_EDIT_JSON = 256 * 1024
_MAX_AUDIO_CONTROL_JSON = 16 * 1024

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_HTML = _REPO_ROOT / "scaffold" / "interface" / "genesis" / "HexGenieOS.html"
_SAFE_WS_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def validate_bind_host(host: str) -> str:
    """Refuse non-loopback TCP host bindings (Focus 2 / M2)."""
    if host not in LOOPBACK_HOSTS:
        raise PermissionError(f"Coordinator refuses non-loopback bind host {host!r}")
    return host


def validate_coordinator_bind_host(host: str, *, allow_lan: bool = False) -> str:
    """Default strictly to loopback; opt-in OD14 private LAN/Tailscale only when allow_lan=True."""
    if not allow_lan:
        return validate_bind_host(host)
    from scaffold.v4_runtime.mesh_lan_gate import validate_mesh_bind_host
    return validate_mesh_bind_host(host, lan_enabled=True)


class EventHub:
    """Thread-safe SSE subscriber hub."""

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.queues: set[asyncio.Queue[str]] = set()
        self.listeners: list[Any] = []

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def publish(self, event: dict[str, Any]) -> None:
        data = json.dumps(event, separators=(",", ":"), ensure_ascii=False)
        for q in list(self.queues):
            try:
                q.put_nowait(data)
            except asyncio.QueueFull:
                pass
        for listener in list(self.listeners):
            try:
                listener(event)
            except Exception:  # noqa: BLE001 - optional tees must never break /api/events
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
    companion_config: Any = None,
) -> FastAPI:
    state_root = Path(state_dir).resolve()
    state_root.mkdir(parents=True, exist_ok=True)
    docs_root = state_root / "docs_workspace"
    from scaffold.coordinator.audio_sessions import AudioSessions
    audio_sessions = AudioSessions(state_root)
    state_cfg = StateEngineConfig()
    tts_engine = LocalOfflineTTS()
    speech_slot = threading.Lock()
    factory_root = (state_root / "factory_workspace").resolve()
    factory_root.mkdir(parents=True, exist_ok=True)
    ambient_dir = (state_root / "ambient_workspace").resolve()
    ambient_dir.mkdir(parents=True, exist_ok=True)

    @cache
    def learning_signer():
        from scaffold.learning.recursive_loop import Signer

        return Signer(seed=hashlib.sha256(f"focus5-signer:{state_root}".encode("utf-8")).digest())

    # Self-tuning (Stage 3): one quiet loop over the fixed list in scaffold/learning/self_tune.py.
    from scaffold.coordinator import routes_self_tune
    from scaffold.learning import self_tune

    try:   # Troll OS without its graphics driver (real_os/overlay/usr/libexec/hexgenie/troll-graphics.py)
        basic_screen = "troll.graphics=basic" in Path("/proc/cmdline").read_text().split()
    except OSError:
        basic_screen = False

    def _tuning_wait() -> str | None:
        # A STOP still being written, or cut off by a crash, counts before its latch does.
        if (_stop_pending_state["active"] or _stop_pending_state["in_flight_stops"] or _stop_pending_path.exists()
                or _is_stop_latched()):
            return "Stop is on"
        if _is_guest_active():
            return "a guest is using Troll OS"
        if basic_screen:
            return "Troll OS is on its basic or safe screen"
        return self_tune.why_wait(voice_ctrl.state)

    tuner = self_tune.SelfTuner(state_root / "self_tune", learning_signer,
                                stop_gen=lambda: _f17_gates.stop_gen, busy=_tuning_wait)

    def _watch_router() -> None:
        if _lazy["router"] is not None and (state_root / "v4_episodes.sqlite").is_file():
            routes_self_tune.attach_watcher(tuner, _lazy["router"], _get_v4_episodes(), _get_v4_keys())

    upkeep = routes_self_tune.hourly_work(tuner, _tuning_wait, _watch_router, lambda: _maintenance_tick(1))

    def _quiet_beat(beat):
        upkeep(beat)
        hive_workers.beat()  # the clock also beats while tuning is paused
        if beat > 1 and tuner._file and not tuner.paused:  # skip startup, only the process holding the tuning lease
            hive_workers.tick()

    tuning = routes_self_tune.Background(tuner, _quiet_beat)

    async def _load_feature(name: str, ticket: int):
        # Only literal local modules from the handlers below. Keep cold imports off
        # the event loop so Stop can run, then reject any superseded request.
        feature = await asyncio.to_thread(importlib.import_module, name)
        if not _f17_gates.motion_current(ticket):
            raise HTTPException(status_code=409, detail="Session changed during feature setup")
        if _is_stop_latched():
            raise HTTPException(status_code=423, detail="STOP is latched")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest session")
        return feature

    coach_archetypes = default_coach_archetypes()
    maint_clock = {"t": 0.0}
    focus5_state: dict[str, Any] = {
        "catalog_cache": None,
        "toolhive_cache": None,
        "srt_win_cache": None,
        "tutor_seed": 1,
        "maint_scheduler": None,
    }

    def _handle_voice_wind_down(m_match, ctrl, membrane):
        if membrane is None:
            return {"routed": "wind_down", "handled_by": None}
        return run_wind_down(membrane, actor="user")

    def _handle_voice_digest(m_match, ctrl, membrane):
        if membrane is None:
            return {"routed": "digest", "handled_by": None}
        return membrane.morning_digest(actor="user")

    def _handle_voice_later(m_match, ctrl, membrane):
        if membrane is None:
            return {"routed": "later", "handled_by": None}
        return membrane.override("later", actor="user")

    def _handle_voice_intent_readback(m_match, ctrl, membrane):
        if membrane is None:
            return {"intent": None, "speak": True}
        return membrane.readback_intent()

    def _handle_voice_go_quiet(m_match, ctrl, membrane):
        ctrl.speech_enabled = False
        ctrl.barge_in_stop()
        if membrane is not None:
            membrane.set_quiet_mode(True, actor="user")
        return {"speech_enabled": False, "quiet_mode": True}

    def _handle_voice_speak_again(m_match, ctrl, membrane):
        ctrl.speech_enabled = True
        if membrane is not None:
            membrane.set_quiet_mode(False, actor="user")
        return {"speech_enabled": True, "quiet_mode": False}

    def _handle_voice_tuning(m_match, ctrl, membrane):
        return {"spoken_summary": tuner.command(m_match.command), "speak": True, "model_calls": 0}

    def _handle_voice_show_me_how(m_match, ctrl, membrane):
        return {
            "steps": [
                "1. Pick a task or file in Photo tool, Notes & Docs, or Audio studio.",
                "2. Switch between Do it, Show me, Teach me, or Make this reusable.",
                "3. Say Stop, Why, Not now, or Undo anytime.",
            ],
            "handsfree_level": HANDSFREE_LEVEL,
            "model_calls": 0,
        }

    voice_ctrl = VoiceSessionController(
        command_handlers={
            "wind_down": _handle_voice_wind_down,
            "digest": _handle_voice_digest,
            "later": _handle_voice_later,
            "intent_readback": _handle_voice_intent_readback,
            "go_quiet": _handle_voice_go_quiet,
            "speak_again": _handle_voice_speak_again,
            "show_me_how": _handle_voice_show_me_how,
            **dict.fromkeys(("tuning_undo", "tuning_pause", "tuning_resume", "tuning_status",
                             "answer_wrong", "answer_right"), _handle_voice_tuning),
        }
    )

    def _require_user_actor(request: Request, detail: str) -> None:
        if getattr(request.state, "actor", "hive") != "user":
            raise HTTPException(status_code=403, detail=detail)

    def _sync_voice_selection(body: dict[str, Any]) -> dict[str, Any] | None:
        if "active_selection" in body and body["active_selection"] is not None:
            sel = body["active_selection"]
            if not isinstance(sel, dict):
                sel = {"label": str(sel)}
            return voice_ctrl.set_selection(sel)
        return None

    def _offline_free_text_reply(text: str, selection: dict[str, Any]) -> dict[str, Any]:
        sel_hint = f" (selection: {selection.get('label')})" if selection.get("label") else ""
        return {
            "reply": f"Offline voice loop heard: {' '.join(text.split())[:160]}{sel_hint}.",
            "model_calls": 0,
        }

    def _safe_audio_filename(name: str | None, default: str = "upload.wav") -> str:
        raw = Path(str(name or default)).name
        cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", raw).strip(".")
        if not cleaned or ".." in cleaned:
            cleaned = default
        suffix = Path(cleaned).suffix.lower()
        if suffix not in SUPPORTED_AUDIO_EXTS:
            suffix = ".wav"
        return (Path(cleaned).stem or "upload")[:120 - len(suffix)] + suffix

    def _translate_audio_ops(raw_ops: Any) -> list[dict[str, Any]]:
        if not isinstance(raw_ops, list):
            raise HTTPException(status_code=400, detail="ops must be a list")
        out: list[dict[str, Any]] = []
        for item in raw_ops:
            if not isinstance(item, dict):
                raise HTTPException(status_code=400, detail="each op must be an object")
            kind = str(item.get("op") or item.get("kind") or "")
            if kind in ("trim", "add_trim"):
                start_s = float(item["start_s"] if "start_s" in item else item.get("start", 0.0))
                end_s = float(item["end_s"] if "end_s" in item else item.get("end", 0.0))
                out.append({"op": "trim", "start_s": start_s, "end_s": end_s})
                if "gain" in item and item["gain"] is not None:
                    gain_lin = float(item["gain"])
                    if gain_lin <= 0 or not math.isfinite(gain_lin):
                        raise HTTPException(status_code=400, detail="gain must be positive and finite")
                    if abs(gain_lin - 1.0) > 1e-6:
                        out.append({"op": "gain_db", "db": round(20.0 * math.log10(gain_lin), 4)})
            elif kind in ("gain_db", "fade", "loop", "speed", "mix"):
                norm = dict(item)
                norm["op"] = kind
                out.append(norm)
            else:
                raise HTTPException(status_code=400, detail=f"unsupported audio op {kind!r}")
        return out

    def _append_audio_edits(edl, raw_ops):
        if not isinstance(raw_ops, list):
            raise HTTPException(400, "ops must be a list")
        for item in raw_ops:
            try:
                edl.add_group(_translate_audio_ops([item]))
            except (TypeError, OverflowError, ValueError) as exc:
                raise HTTPException(400, "Invalid audio edit.") from exc

    def _current_solar() -> dict[str, Any]:
        return compute_solar_phase(datetime.now(timezone.utc).astimezone(), state_cfg.lat, state_cfg.lon)
    session_token = token or secrets.token_urlsafe(32)
    worker_token = hive_token or secrets.token_urlsafe(32)
    launch_secret = boot_token or secrets.token_urlsafe(32)
    ui_cookie = secrets.token_urlsafe(32)
    boot_state = {"consumed": False}
    if hmac.compare_digest(worker_token, session_token):
        raise ValueError("hive_token must differ from user session token")
    html_file = Path(html_path)
    hub = EventHub()
    _core_id = secrets.token_hex(8)
    dynamic_origins: set[str] = set(allowed_origins or set())

    def open_tasks() -> TaskStore:
        return TaskStore(state_root, passphrase=passphrase, recovery_code=recovery_code)

    def _readable_tasks(request: Request) -> TaskStore:
        tasks = open_tasks()
        try:
            if getattr(request.state, "actor", "hive") == "user" and not _is_guest_active():
                gen, pid = _f17_gates.profile_snapshot(_f17_active_profile_id)
                if pid != "__guest__":
                    request.state.task_profile_gen = gen
                    tasks.for_intents(pid)
            return tasks
        except BaseException:
            tasks.close()
            raise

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
            id=str((metadata or {}).get("proposal_id") or f"ap-{secrets.token_hex(8)}"),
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

    from scaffold.coordinator import host_policy
    hosted = host_policy.Mirror(open_membrane, hub.publish_threadsafe)
    _ruflo_runs: dict[str, tuple[dict, threading.Event, threading.Thread]] = {}
    _ruflo_lock = threading.Lock()

    def _restore_voice_lock():
        if (state_root / "harmonia.sqlite").is_file():
            with closing(open_membrane()) as m:
                voice_ctrl.set_manual_lock(bool(m.control_state()["manual_lock"]))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        hub.attach_loop(asyncio.get_running_loop())
        photo_workflow.set_event_hook(hub.publish_threadsafe)
        # Focus 17 (r3 I18): initialise the profile manager before serving, so the first private F17 write is
        # bound to the real profile id and never to the "default" fallback.
        await asyncio.to_thread(_get_stage6_profiles)
        await asyncio.to_thread(_restore_voice_lock)
        if host_policy.required():
            await asyncio.to_thread(hosted.restore)
        mark = _native_stop.marker_for(state_root)
        if mark is not None and (_hardware_stop() or _stop_left.exists()):
            # Troll OS ends this program at every STOP. The one that begins under the mark puts everything in order that the old one
            # had under way (runs, approvals, safe mode), before it takes up or answers anything. The mark itself fences all work.
            # It tells nobody: this STOP is known, and a core that keeps dying must not press it again and again.
            # With STOP.left alone it stays that way until the clear, also over a crash.
            nonlocal _taking_over
            done, _taking_over = {}, True
            try:
                done = await asyncio.to_thread(_execute_global_stop, new=False)
            except Exception as exc:  # noqa: BLE001
                logging.getLogger(__name__).error("STOP was not put in order at the start: %s", type(exc).__name__)
            finally:
                _taking_over = False
            if done.get("stop_latched"):
                with contextlib.suppress(OSError), _native_stop._guard(mark, 1.0):      # it can be cleared without this program right now
                    if os.path.lexists(mark):
                        _stop_left_is_over()
            if not done.get("stop_latched") and not _hardware_stop():
                raise RuntimeError("STOP could not be taken over")       # nothing would fence the old work
        if use_dbos and photo_workflow.HAS_DBOS:
            photo_workflow.init_dbos(state_root)
            # Recover any unfinished DBOS workflows without duplicating completed items.
            await asyncio.to_thread(photo_workflow.resume_unfinished_workflows, state_root)
        # Keep idle handles to the two guest WALs. Short-lived writers still
        # commit at full durability but no longer checkpoint and remove the WAL
        # after each STOP, job transition or file publication. No transaction,
        # app state or handle is shared with a worker thread.
        from scaffold.gateway.local_llm_fallback import register_gpu_lease_hook
        from scaffold.coordinator.desk_live_feed import set_live_registry
        _unregister_gpu_lease = register_gpu_lease_hook(hub.publish_threadsafe)
        set_live_registry(app.state.live_desks)
        with ExitStack() as guest_wals:
            try:
                if host_policy.required():
                    guest_wals.enter_context(closing(open_membrane()))
                    guest_wals.enter_context(closing(open_tasks()))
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
                tuning.start()
                yield
            finally:
                set_live_registry(None)
                _unregister_gpu_lease()
                _f17_gates.close_motion("shutdown")  # F17 B17: first, never raises, no I/O
                await asyncio.to_thread(app.state.intent_jobs.shutdown)
                await asyncio.to_thread(tuning.stop)
                for _, cancel, _thread in list(_ruflo_runs.values()):  # end any swarm before the coordinator exits
                    cancel.set()
                for _, _cancel, thread in list(_ruflo_runs.values()):
                    await asyncio.to_thread(thread.join, 20)
                # Startup now opens the profile DB eagerly (F17 r3 I18); close it so the state dir can be removed.
                with _stage6_lock:
                    _pm, _lazy["profiles"] = _lazy["profiles"], None
                if _pm is not None:
                    _pm.close()
                photo_workflow.set_event_hook(None)
                if use_dbos and photo_workflow.HAS_DBOS:
                    photo_workflow.shutdown_dbos()

    app = FastAPI(title="Troll OS HIVE Coordinator", lifespan=lifespan)
    app.state.token = session_token
    app.state.hive_token = worker_token
    app.state.boot_token = launch_secret
    app.state.state_dir = state_root
    app.state.hub = hub
    app.state.allowed_origins = dynamic_origins
    app.state.encrypted = passphrase is not None or recovery_code is not None
    app.state.recovery_code = hive_recovery_code

    phone_auth_ctx: dict[str, Any] = {}
    _phone_stop_hooks: list[Any] = []
    _stop_health_lock = threading.Lock()
    _stop_transition_lock = threading.RLock()
    _MAX_SM_GEN = 1 << 60
    _SM_GEN_RESET_THRESHOLD = _MAX_SM_GEN - (1 << 20)
    _MAX_SUP_REV = _MAX_SM_GEN * 2
    _MAX_JSON_INT = 1 << 62
    _stop_health_path = state_root / "stop_health.json"
    from scaffold.coordinator import native_stop as _native_stop
    _stop_mark = _native_stop.marker_for(state_root)
    _stop_pending_path = _stop_public_path = state_root / "stop_pending.json"
    # STOP.left: the owner cleared STOP for the PC without this program (troll-stop.py), so only this program is still stopped, until
    # that is cleared too. What it notes meanwhile has another name, because stop_pending.json means STOP to everything outside.
    _stop_left, _stop_left_path = _stop_mark and _stop_mark.with_name("STOP.left"), state_root / "stop_left.json"
    _taking_over = False
    if _stop_left and os.path.lexists(_stop_left) and not (
            os.path.lexists(_stop_mark) or os.path.lexists(_stop_public_path) or _native_stop.in_memory()):
        _stop_pending_path = _stop_left_path
    try:
        _initial_pending_exists = _stop_pending_path.exists()
    except OSError:
        _initial_pending_exists = True
    _stop_pending_state: dict[str, Any] = {
        "active": _initial_pending_exists,
        "gen": 0,
        "stop_epoch": 0,
        "in_flight_stops": 0,
        "reason": None,
    }
    _native_stop.settle(_stop_mark, _stop_pending_path is _stop_public_path and _initial_pending_exists
                        or _stop_mark is not None and (_native_stop.in_memory() or _native_stop.clearing() and not os.path.lexists(_stop_left)))

    def _stop_left_is_over() -> None:
        """It was cleared, or a new STOP for the whole PC takes its place. OSError: the drive refused, so the next start is stopped again."""
        nonlocal _stop_pending_path
        if _stop_left and (os.path.lexists(_stop_left) or os.path.lexists(_stop_left_path)):
            try:
                _stop_left_path.unlink(missing_ok=True)
                _stop_left.unlink(missing_ok=True)
            except PermissionError as exc:       # the drive's no, not the person's: 503, not 403
                raise OSError("the sign of the clear could not be removed") from exc
            try:
                _native_stop.sync(_stop_left.parent)
            except OSError:
                _native_stop.restore(_stop_left)
                raise
        _stop_pending_path = _stop_public_path

    @contextlib.contextmanager
    def _noted_at(reason: str):
        """The name for a note, chosen when it gets it, with the lock of whoever clears STOP without this program (troll-stop.py). While only
        this program is stopped, a takeover and a clear are its own business."""
        nonlocal _stop_pending_path
        if not _stop_left or not (_taking_over or reason == "clearing_stop"):
            yield _stop_pending_path
            return
        with _native_stop._guard(_stop_mark, 1.0):
            if os.path.lexists(_stop_left) and not os.path.lexists(_stop_mark):
                _stop_pending_path = _stop_left_path
            yield _stop_pending_path

    def _reject_non_finite_json(val: str) -> Any:
        raise ValueError(f"non-finite JSON constant: {val}")

    def _assert_valid_json_tree_srv(root: Any) -> None:
        stack: list[Any] = [root]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                for k, v in node.items():
                    if not isinstance(k, str) or any(0xD800 <= ord(ch) <= 0xDFFF for ch in k):
                        raise ValueError("invalid or lone-surrogate JSON key")
                    stack.append(v)
            elif isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, float):
                import math as _math
                if not _math.isfinite(node):
                    raise ValueError(f"non-finite float in JSON: {node!r}")
            elif isinstance(node, int) and not isinstance(node, bool):
                if abs(node) > _MAX_JSON_INT:
                    raise ValueError(f"out-of-range integer in JSON: {node!r}")
            elif isinstance(node, str):
                if any(0xD800 <= ord(ch) <= 0xDFFF for ch in node):
                    raise ValueError("lone surrogate in JSON string")

    def _normalize_drain_items(items: Any) -> list[dict[str, str]]:
        if not isinstance(items, list):
            return []
        out: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for item in items:
            if isinstance(item, dict):
                d = {"lease_id": str(item.get("lease_id") or "unknown"), "error": str(item.get("error", item))}
            else:
                d = {"lease_id": "unknown", "error": str(item)}
            key = (d["lease_id"], d["error"])
            if key not in seen:
                seen.add(key)
                out.append(d)
        return out

    def _validate_drain_list(val: Any) -> bool:
        return isinstance(val, list) and all(
            isinstance(x, dict)
            and isinstance(x.get("lease_id"), str)
            and bool(x["lease_id"])
            and isinstance(x.get("error"), str)
            for x in val
        )

    def _reconcile_drains_by_rev(
        sources: list[tuple[int, list[dict[str, str]]]],
        *,
        unstamped_drains: list[dict[str, str]] | None = None,
    ) -> tuple[int, list[dict[str, str]]]:
        if not sources:
            return 0, _normalize_drain_items(list(unstamped_drains or []))
        max_rev = max(r for r, _ in sources)
        merged = _normalize_drain_items([
            *(d for r, ds in sources if r == max_rev for d in ds),
            *list(unstamped_drains or []),
        ])
        return max_rev, merged

    def _reconcile_sup_by_rev(sources: list[tuple[int, bool]]) -> tuple[int, bool]:
        active = [(sr, unk) for sr, unk in sources if sr > 0 or unk]
        if not active:
            return 0, False
        if any(sr == 0 and unk for sr, unk in active):
            return 0, True
        max_sr = max(sr for sr, _ in active)
        return max_sr, any(unk for sr, unk in active if sr == max_sr)

    def _validate_sup_id(val: Any) -> bool:
        return isinstance(val, str) and 1 <= len(val) <= 64 and all(c in "0123456789abcdef" for c in val)

    def _validate_sup_id_or_empty(val: Any) -> bool:
        return isinstance(val, str) and len(val) <= 64 and all(c in "0123456789abcdef" for c in val)

    def _validate_sup_id_list(val: Any) -> bool:
        return isinstance(val, list) and len(val) <= 32 and all(_validate_sup_id(x) for x in val)

    def _dedupe_sup_ids(*seqs: Any) -> list[str]:
        out: list[str] = []
        for seq in seqs:
            if not seq:
                continue
            for item in seq:
                if _validate_sup_id(item):
                    if item in out:
                        out.remove(item)
                    out.append(item)
        return out[-32:]

    def _reconcile_sup_state(
        entries: list[tuple[int, bool, str]],
        acked_ids: set[str],
    ) -> tuple[int, bool, str]:
        filtered = [
            (sr, unk, sid)
            for sr, unk, sid in entries
            if not (sr == 0 and unk and sid and sid in acked_ids)
        ]
        active = [(sr, unk, sid) for sr, unk, sid in filtered if sr > 0 or unk]
        if not active:
            return 0, False, ""
        rev0_unk = [(sr, unk, sid) for sr, unk, sid in active if sr == 0 and unk]
        if rev0_unk:
            keep_id = "" if any(not sid for _, _, sid in rev0_unk) else rev0_unk[-1][2]
            return 0, True, keep_id
        max_sr = max(sr for sr, _, _ in active)
        return max_sr, any(unk for sr, unk, _ in active if sr == max_sr), ""

    def _validate_persisted_safe_mode_schema(sm_raw: Any) -> tuple[bool, list[str], list[str]]:
        import math as _math
        if not isinstance(sm_raw, dict):
            return False, ["safe_mode: v4_safe_mode.json is not an object"], []
        schema_errs: list[str] = []
        drain_msgs: list[str] = []
        required = ("active", "generation", "night_jobs_paused", "drain_errors")
        missing = [k for k in required if k not in sm_raw]
        if missing:
            schema_errs.append(f"safe_mode: missing required keys ({sorted(missing)})")
        active_val = sm_raw.get("active")
        if type(active_val) is not bool:
            schema_errs.append(f"safe_mode: invalid active flag ({active_val!r})")
        njp = sm_raw.get("night_jobs_paused")
        if "night_jobs_paused" in sm_raw and type(njp) is not bool:
            schema_errs.append(f"safe_mode: invalid night_jobs_paused ({njp!r})")
        elif active_val is True and njp is not True:
            schema_errs.append("safe_mode: night jobs not paused")
        elif active_val is False and njp is True:
            schema_errs.append("safe_mode: night jobs paused while inactive")
        if "generation" in sm_raw:
            gen = sm_raw["generation"]
            if type(gen) is not int or gen < 0 or gen >= _MAX_SM_GEN:
                schema_errs.append(f"safe_mode: invalid generation ({gen!r})")
            elif active_val is True and gen < 1:
                schema_errs.append(f"safe_mode: active state requires generation >= 1 ({gen!r})")
        if "reconciled_writes" in sm_raw:
            rw = sm_raw["reconciled_writes"]
            if type(rw) is not int or rw < 0:
                schema_errs.append(f"safe_mode: invalid reconciled_writes ({rw!r})")
        if "drained_leases" in sm_raw:
            dl = sm_raw["drained_leases"]
            if not isinstance(dl, list) or not all(isinstance(x, str) and bool(x) for x in dl):
                schema_errs.append("safe_mode: invalid drained_leases")
        for ts_key in ("entered_utc", "cleared_utc"):
            if ts_key in sm_raw:
                tv = sm_raw[ts_key]
                if tv is not None:
                    if isinstance(tv, bool) or not isinstance(tv, (int, float)):
                        schema_errs.append(f"safe_mode: invalid {ts_key} ({tv!r})")
                    elif isinstance(tv, float) and not _math.isfinite(tv):
                        schema_errs.append(f"safe_mode: invalid {ts_key} ({tv!r})")
                    elif isinstance(tv, int) and abs(tv) > 10**18:
                        schema_errs.append(f"safe_mode: invalid {ts_key} out of range")
        for s_key in ("reason", "cleared_by"):
            if s_key in sm_raw and sm_raw[s_key] is not None and not isinstance(sm_raw[s_key], str):
                schema_errs.append(f"safe_mode: invalid {s_key}")
        if "entry_token" in sm_raw and sm_raw["entry_token"] is not None and not _validate_sup_id(sm_raw["entry_token"]):
            schema_errs.append("safe_mode: invalid entry_token")
        if "acks_sup_ids" in sm_raw and not _validate_sup_id_list(sm_raw["acks_sup_ids"]):
            schema_errs.append("safe_mode: invalid acks_sup_ids")
        if active_val is True or "drain_errors" in sm_raw:
            d_errs = sm_raw.get("drain_errors")
            if not _validate_drain_list(d_errs):
                schema_errs.append(f"safe_mode_drain: invalid drain_errors ({d_errs!r})")
            else:
                if active_val is False and len(d_errs) > 0:
                    schema_errs.append("safe_mode: non-empty drain_errors while inactive")
                for de in d_errs:
                    drain_msgs.append(f"safe_mode_drain[{de['lease_id']}]: {de['error']}")
        if sm_raw.get("error"):
            schema_errs.append(f"safe_mode: {sm_raw['error']}")
        if "errors" in sm_raw and sm_raw["errors"] is not None:
            se_val = sm_raw["errors"]
            if not isinstance(se_val, list):
                schema_errs.append(f"safe_mode: {se_val}")
            else:
                for se in se_val:
                    schema_errs.append(f"safe_mode: {se}")
        return (active_val is True), schema_errs, drain_msgs

    def _is_membrane_latched_safe() -> bool:
        try:
            m_chk = open_membrane()
            try:
                return bool(m_chk.control_state().get("stop_latched"))
            finally:
                try:
                    m_chk.close()
                except Exception:
                    pass
        except Exception:
            return False

    def _current_stop_epoch() -> int:
        with _stop_health_lock:
            return int(_stop_pending_state["stop_epoch"])

    def _in_flight_stops() -> int:
        with _stop_health_lock:
            return int(_stop_pending_state["in_flight_stops"])

    def _read_sm_meta_safe() -> dict[str, Any]:
        sm_obj = _lazy.get("safe_mode")
        raw_mem = int(getattr(sm_obj, "_max_generation", 0) or 0) if sm_obj is not None else 0
        in_mem_gen = raw_mem if 0 <= raw_mem < _MAX_SM_GEN else 0
        sm_path = state_root / "v4_safe_mode.json"
        base = {"exists": False, "generation": in_mem_gen, "err": None, "is_os_err": False, "active_drain_snapshot": False, "drain_rev": 0, "drains": [], "unstamped_drains": [], "entry_token": "", "acks_sup_ids": []}
        try:
            sm_exists = sm_path.exists()
        except OSError as exc:
            return {**base, "exists": True, "err": f"safe_mode: stat failed: {type(exc).__name__}: {exc}", "is_os_err": True}
        if not sm_exists:
            return base
        try:
            raw_text = sm_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return base
        except UnicodeDecodeError as exc:
            return {**base, "exists": True, "err": f"safe_mode: read failed: {type(exc).__name__}: {exc}", "is_os_err": False}
        except OSError as exc:
            return {**base, "exists": True, "err": f"safe_mode: read failed: {type(exc).__name__}: {exc}", "is_os_err": True}
        try:
            sm_raw = json.loads(raw_text, parse_constant=_reject_non_finite_json)
            _assert_valid_json_tree_srv(sm_raw)
            sm_active, schema_errs, _ = _validate_persisted_safe_mode_schema(sm_raw)
            if schema_errs:
                unstamped_sm = (
                    _normalize_drain_items(sm_raw["drain_errors"])
                    if (isinstance(sm_raw, dict) and _validate_drain_list(sm_raw.get("drain_errors")) and sm_raw.get("drain_errors"))
                    else []
                )
                return {**base, "exists": True, "generation": in_mem_gen, "err": schema_errs[0], "is_os_err": False, "unstamped_drains": unstamped_sm}
            g = int(sm_raw["generation"])
            active_snap = bool(sm_active)
            sm_drains = _normalize_drain_items(sm_raw["drain_errors"]) if active_snap else []
            return {
                **base,
                "exists": True,
                "generation": max(in_mem_gen, g),
                "active_drain_snapshot": active_snap,
                "drain_rev": g if active_snap else 0,
                "drains": sm_drains,
                "entry_token": str(sm_raw.get("entry_token") or "") if active_snap else "",
                "acks_sup_ids": list(sm_raw.get("acks_sup_ids") or []) if active_snap else [],
            }
        except Exception as exc:
            return {**base, "exists": True, "err": f"safe_mode: read failed: {type(exc).__name__}: {exc}", "is_os_err": False}

    def _read_pending_meta_locked() -> dict[str, Any]:
        empty = {
            "exists": False,
            "reason": "",
            "drains": [],
            "drain_rev": 0,
            "sup_rev": 0,
            "sup_id": "",
            "acks_sup_ids": [],
            "generation_floor": 0,
            "superseded_generation": 0,
            "supersede_active_grant": False,
            "entering_generation_min": 0,
            "entry_token": "",
            "err": None,
            "is_os_err": False,
        }
        try:
            exists = _stop_pending_path.exists()
        except OSError as exc:
            return {**empty, "exists": True, "err": f"stop_pending: stat failed: {type(exc).__name__}: {exc}", "is_os_err": True}
        if not exists:
            return empty
        try:
            raw_text = _stop_pending_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return empty
        except UnicodeDecodeError as exc:
            return {**empty, "exists": True, "err": f"stop_pending: read failed: {type(exc).__name__}: {exc}", "is_os_err": False}
        except OSError as exc:
            return {**empty, "exists": True, "err": f"stop_pending: read failed: {type(exc).__name__}: {exc}", "is_os_err": True}
        try:
            pend_raw = json.loads(raw_text, parse_constant=_reject_non_finite_json)
            _assert_valid_json_tree_srv(pend_raw)
            if not isinstance(pend_raw, dict):
                return {**empty, "exists": True, "err": "stop_pending: not a JSON object", "is_os_err": False}
            if "pending" not in pend_raw or type(pend_raw["pending"]) is not bool or pend_raw["pending"] is not True:
                return {**empty, "exists": True, "err": "stop_pending: missing or invalid pending flag", "is_os_err": False}
            if "reason" not in pend_raw or not isinstance(pend_raw["reason"], str) or not pend_raw["reason"].strip():
                return {**empty, "exists": True, "err": "stop_pending: missing or invalid reason", "is_os_err": False}
            drains: list[dict[str, str]] = []
            if "unresolved_drains" in pend_raw:
                ud = pend_raw["unresolved_drains"]
                if not _validate_drain_list(ud):
                    return {**empty, "exists": True, "err": "stop_pending: invalid unresolved_drains", "is_os_err": False}
                drains = _normalize_drain_items(ud)
            drain_rev = 0
            if "drain_rev" in pend_raw:
                dr = pend_raw["drain_rev"]
                if type(dr) is not int or dr < 0 or dr >= _MAX_SM_GEN:
                    return {**empty, "exists": True, "err": "stop_pending: invalid drain_rev", "is_os_err": False}
                drain_rev = dr
            sup_rev = 0
            if "sup_rev" in pend_raw:
                sr = pend_raw["sup_rev"]
                if type(sr) is not int or sr < 0 or sr >= _MAX_SUP_REV:
                    return {**empty, "exists": True, "err": "stop_pending: invalid sup_rev", "is_os_err": False}
                sup_rev = sr
            gen_floor = 0
            if "generation_floor" in pend_raw:
                gf = pend_raw["generation_floor"]
                if type(gf) is not int or gf < 0 or gf >= _MAX_SM_GEN:
                    return {**empty, "exists": True, "err": "stop_pending: invalid generation_floor", "is_os_err": False}
                gen_floor = gf
            sup_gen = 0
            if "superseded_generation" in pend_raw:
                sg = pend_raw["superseded_generation"]
                if type(sg) is not int or sg < 0 or sg >= _MAX_SM_GEN:
                    return {**empty, "exists": True, "err": "stop_pending: invalid superseded_generation", "is_os_err": False}
                sup_gen = sg
            sup_unk = False
            if "supersede_active_grant" in pend_raw:
                if type(pend_raw["supersede_active_grant"]) is not bool:
                    return {**empty, "exists": True, "err": "stop_pending: invalid supersede_active_grant", "is_os_err": False}
                sup_unk = pend_raw["supersede_active_grant"]
            entering_gen_min = 0
            if "entering_generation_min" in pend_raw:
                egm = pend_raw["entering_generation_min"]
                if type(egm) is not int or egm < 0 or egm >= _MAX_SM_GEN:
                    return {**empty, "exists": True, "err": "stop_pending: invalid entering_generation_min", "is_os_err": False}
                entering_gen_min = egm
            sup_id = ""
            if "sup_id" in pend_raw:
                if not _validate_sup_id_or_empty(pend_raw["sup_id"]):
                    return {**empty, "exists": True, "err": "stop_pending: invalid sup_id", "is_os_err": False}
                sup_id = pend_raw["sup_id"]
            acks_sup_ids: list[str] = []
            if "acks_sup_ids" in pend_raw:
                if not _validate_sup_id_list(pend_raw["acks_sup_ids"]):
                    return {**empty, "exists": True, "err": "stop_pending: invalid acks_sup_ids", "is_os_err": False}
                acks_sup_ids = list(pend_raw["acks_sup_ids"])
            entry_token = ""
            if "entry_token" in pend_raw:
                if not _validate_sup_id_or_empty(pend_raw["entry_token"]):
                    return {**empty, "exists": True, "err": "stop_pending: invalid entry_token", "is_os_err": False}
                entry_token = pend_raw["entry_token"]
            return {
                "exists": True,
                "reason": pend_raw["reason"],
                "drains": drains,
                "drain_rev": drain_rev,
                "sup_rev": sup_rev,
                "sup_id": sup_id,
                "acks_sup_ids": acks_sup_ids,
                "generation_floor": gen_floor,
                "superseded_generation": sup_gen,
                "supersede_active_grant": sup_unk,
                "entering_generation_min": entering_gen_min,
                "entry_token": entry_token,
                "err": None,
                "is_os_err": False,
            }
        except Exception as exc:
            return {**empty, "exists": True, "err": f"stop_pending: read failed: {type(exc).__name__}: {exc}", "is_os_err": False}

    def _read_health_meta_locked() -> dict[str, Any]:
        empty = {
            "exists": False,
            "drains": [],
            "drain_rev": 0,
            "sup_rev": 0,
            "sup_id": "",
            "acks_sup_ids": [],
            "generation_floor": 0,
            "superseded_generation": 0,
            "supersede_active_grant": False,
            "err": None,
            "is_os_err": False,
        }
        try:
            exists = _stop_health_path.exists()
        except OSError as exc:
            return {**empty, "exists": True, "err": f"stop_health: stat failed: {type(exc).__name__}: {exc}", "is_os_err": True}
        if not exists:
            return empty
        try:
            raw_text = _stop_health_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return empty
        except UnicodeDecodeError as exc:
            return {**empty, "exists": True, "err": f"stop_health: read failed: {type(exc).__name__}: {exc}", "is_os_err": False}
        except OSError as exc:
            return {**empty, "exists": True, "err": f"stop_health: read failed: {type(exc).__name__}: {exc}", "is_os_err": True}
        try:
            raw = json.loads(raw_text, parse_constant=_reject_non_finite_json)
            _assert_valid_json_tree_srv(raw)
            if not isinstance(raw, dict):
                return {**empty, "exists": True, "err": "stop_health: not a JSON object", "is_os_err": False}
            missing = [k for k in ("incomplete", "errors", "stage_errors") if k not in raw]
            if missing:
                return {**empty, "exists": True, "err": f"stop_health: missing required keys {sorted(missing)}", "is_os_err": False}
            if type(raw["incomplete"]) is not bool:
                return {**empty, "exists": True, "err": "stop_health: incomplete must be a bool", "is_os_err": False}
            if not isinstance(raw["stage_errors"], dict):
                return {**empty, "exists": True, "err": "stop_health: stage_errors must be an object", "is_os_err": False}
            if not isinstance(raw["errors"], list):
                return {**empty, "exists": True, "err": "stop_health: errors must be a list", "is_os_err": False}
            drains: list[dict[str, str]] = []
            if "unresolved_drains" in raw:
                ud = raw["unresolved_drains"]
                if not _validate_drain_list(ud):
                    return {**empty, "exists": True, "err": "stop_health: invalid unresolved_drains", "is_os_err": False}
                drains = _normalize_drain_items(ud)
            drain_rev = 0
            if "drain_rev" in raw:
                dr = raw["drain_rev"]
                if type(dr) is not int or dr < 0 or dr >= _MAX_SM_GEN:
                    return {**empty, "exists": True, "err": "stop_health: invalid drain_rev", "is_os_err": False}
                drain_rev = dr
            sup_rev = 0
            if "sup_rev" in raw:
                sr = raw["sup_rev"]
                if type(sr) is not int or sr < 0 or sr >= _MAX_SUP_REV:
                    return {**empty, "exists": True, "err": "stop_health: invalid sup_rev", "is_os_err": False}
                sup_rev = sr
            gen_floor = 0
            if "generation_floor" in raw:
                gf = raw["generation_floor"]
                if type(gf) is not int or gf < 0 or gf >= _MAX_SM_GEN:
                    return {**empty, "exists": True, "err": "stop_health: invalid generation_floor", "is_os_err": False}
                gen_floor = gf
            sup_gen = 0
            if "superseded_generation" in raw:
                sg = raw["superseded_generation"]
                if type(sg) is not int or sg < 0 or sg >= _MAX_SM_GEN:
                    return {**empty, "exists": True, "err": "stop_health: invalid superseded_generation", "is_os_err": False}
                sup_gen = sg
            sup_unk = False
            if "supersede_active_grant" in raw:
                if type(raw["supersede_active_grant"]) is not bool:
                    return {**empty, "exists": True, "err": "stop_health: invalid supersede_active_grant", "is_os_err": False}
                sup_unk = raw["supersede_active_grant"]
            sup_id = ""
            if "sup_id" in raw:
                if not _validate_sup_id_or_empty(raw["sup_id"]):
                    return {**empty, "exists": True, "err": "stop_health: invalid sup_id", "is_os_err": False}
                sup_id = raw["sup_id"]
            acks_sup_ids: list[str] = []
            if "acks_sup_ids" in raw:
                if not _validate_sup_id_list(raw["acks_sup_ids"]):
                    return {**empty, "exists": True, "err": "stop_health: invalid acks_sup_ids", "is_os_err": False}
                acks_sup_ids = list(raw["acks_sup_ids"])
            return {
                "exists": True,
                "drains": drains,
                "drain_rev": drain_rev,
                "sup_rev": sup_rev,
                "sup_id": sup_id,
                "acks_sup_ids": acks_sup_ids,
                "generation_floor": gen_floor,
                "superseded_generation": sup_gen,
                "supersede_active_grant": sup_unk,
                "err": None,
                "is_os_err": False,
            }
        except Exception as exc:
            return {**empty, "exists": True, "err": f"stop_health: read failed: {type(exc).__name__}: {exc}", "is_os_err": False}

    def _read_durable_stop_meta_locked(*, include_sm: bool = False, extra_acked_sup_ids: list[str] | None = None) -> dict[str, Any]:
        pm = _read_pending_meta_locked()
        hm = _read_health_meta_locked()
        smm = _read_sm_meta_safe() if include_sm else {"exists": False, "generation": 0, "err": None, "is_os_err": False, "active_drain_snapshot": False, "drain_rev": 0, "drains": [], "unstamped_drains": [], "entry_token": "", "acks_sup_ids": []}
        drain_sources: list[tuple[int, list[dict[str, str]]]] = []
        mem_rev = int(_stop_health.get("drain_rev") or 0)
        mem_drains = _normalize_drain_items(_stop_health.get("unresolved_drains"))
        if mem_rev > 0 or mem_drains:
            drain_sources.append((mem_rev, mem_drains))
        if hm["exists"] and not hm["err"] and (hm["drain_rev"] > 0 or hm["drains"]):
            drain_sources.append((hm["drain_rev"], hm["drains"]))
        if pm["exists"] and not pm["err"] and pm["drain_rev"] > 0:
            drain_sources.append((pm["drain_rev"], pm["drains"]))
        if include_sm and smm.get("active_drain_snapshot"):
            drain_sources.append((int(smm["drain_rev"]), list(smm["drains"])))
        unstamped_drains: list[dict[str, str]] = []
        if pm["exists"] and not pm["err"] and pm["drain_rev"] == 0 and pm["drains"]:
            unstamped_drains.extend(pm["drains"])
        if include_sm and smm.get("unstamped_drains"):
            unstamped_drains.extend(smm["unstamped_drains"])
        cur_drain_rev, reconciled_drains = _reconcile_drains_by_rev(
            drain_sources,
            unstamped_drains=(unstamped_drains or None),
        )
        sup_entries: list[tuple[int, bool, str]] = []
        if hm["exists"] and not hm["err"]:
            sup_entries.append((int(hm["sup_rev"]), bool(hm["supersede_active_grant"]), str(hm["sup_id"])))
        if pm["exists"] and not pm["err"]:
            sup_entries.append((int(pm["sup_rev"]), bool(pm["supersede_active_grant"]), str(pm["sup_id"])))
        sup_entries.append(
            (int(_stop_health.get("sup_rev") or 0), bool(_stop_health.get("supersede_active_grant")), str(_stop_health.get("sup_id") or ""))
        )
        raw_sup_ids = _dedupe_sup_ids([sid for _, _, sid in sup_entries if sid])
        acked_seq: list[str] = []
        if int(_stop_health.get("sup_rev") or 0) > 0 and not _stop_health.get("supersede_active_grant"):
            acked_seq.extend(_stop_health.get("acks_sup_ids") or [])
        if hm["exists"] and not hm["err"] and int(hm["sup_rev"]) > 0 and not hm["supersede_active_grant"]:
            acked_seq.extend(hm["acks_sup_ids"])
        if pm["exists"] and not pm["err"] and int(pm["sup_rev"]) > 0 and not pm["supersede_active_grant"]:
            acked_seq.extend(pm["acks_sup_ids"])
        if include_sm and smm.get("active_drain_snapshot"):
            sm_g = int(smm["drain_rev"])
            sm_et = str(smm.get("entry_token") or "")
            pm_et = str(pm.get("entry_token") or "")
            entry_matched = (
                (bool(sm_et) and sm_et == pm_et)
                or (int(pm["entering_generation_min"]) > 0 and sm_g >= int(pm["entering_generation_min"]))
            )
            if not hm["err"] and not pm["err"] and smm.get("acks_sup_ids"):
                acked_seq.extend(smm["acks_sup_ids"])
            if (
                pm["exists"]
                and not pm["err"]
                and pm["reason"] == "global_stop"
                and entry_matched
                and not hm["err"]
            ):
                acked_seq.extend(pm["acks_sup_ids"])
            sup_entries.append((2 * sm_g, False, ""))
        if extra_acked_sup_ids:
            acked_seq.extend(extra_acked_sup_ids)
        acked_ids_list = _dedupe_sup_ids(acked_seq)
        cur_sup_rev, cur_sup_unk, cur_sup_id = _reconcile_sup_state(sup_entries, set(acked_ids_list))
        sm_floor = int(smm["drain_rev"]) if (include_sm and smm.get("active_drain_snapshot")) else 0
        cur_floor = max(int(_stop_health.get("generation_floor") or 0), hm["generation_floor"], pm["generation_floor"], sm_floor)
        cur_sup = max(int(_stop_health.get("superseded_generation") or 0), hm["superseded_generation"], pm["superseded_generation"], max(0, sm_floor - 1))
        _stop_health["generation_floor"] = cur_floor
        _stop_health["superseded_generation"] = cur_sup
        _stop_health["sup_rev"] = cur_sup_rev
        _stop_health["supersede_active_grant"] = cur_sup_unk
        _stop_health["sup_id"] = cur_sup_id
        _stop_health["acks_sup_ids"] = [] if cur_sup_unk else acked_ids_list
        if drain_sources or unstamped_drains:
            _stop_health["drain_rev"] = cur_drain_rev
            _stop_health["unresolved_drains"] = reconciled_drains
        errs = [e for e in (pm["err"], hm["err"]) if e]
        return {
            "drains": reconciled_drains,
            "drain_rev": cur_drain_rev,
            "sup_rev": cur_sup_rev,
            "sup_id": cur_sup_id,
            "sup_entries": list(sup_entries),
            "active_sup_ids": raw_sup_ids,
            "acked_sup_ids": acked_ids_list,
            "generation_floor": cur_floor,
            "superseded_generation": cur_sup,
            "supersede_active_grant": cur_sup_unk,
            "pending_err": pm["err"],
            "pending_is_os": bool(pm["is_os_err"]),
            "pending_exists": bool(pm["exists"]),
            "pending_reason": pm["reason"],
            "pending_entering_gen_min": int(pm["entering_generation_min"]),
            "health_err": hm["err"],
            "health_is_os": bool(hm["is_os_err"]),
            "health_exists": bool(hm["exists"]),
            "errs": errs,
            "has_os_err": bool(pm["is_os_err"] or hm["is_os_err"]),
            "sm_gen": int(smm["generation"]),
            "sm_err": smm["err"],
            "sm_is_os": bool(smm["is_os_err"]),
        }

    def _begin_non_global_stop_meta() -> tuple[int, bool, int, str, list[str]]:
        with _stop_health_lock:
            meta = _read_durable_stop_meta_locked(include_sm=True)
            sup_gen = max(meta["superseded_generation"], meta["generation_floor"], meta["sm_gen"])
            read_errs = [*meta["errs"], *([meta["sm_err"]] if meta["sm_err"] else [])]
            sup_unk = bool(meta["supersede_active_grant"] or read_errs)
            if (
                meta["errs"]
                or meta["sm_err"]
                or (meta["supersede_active_grant"] and int(meta["sup_rev"]) == 0)
            ):
                out_sup_rev = 0
                out_sup_id = secrets.token_hex(8)
            else:
                out_sup_rev = max(int(meta["sup_rev"]), 2 * sup_gen + 1)
                out_sup_id = ""
            return sup_gen, sup_unk, out_sup_rev, out_sup_id, read_errs

    def _write_stop_pending_locked(
        reason: str,
        unresolved_drains: list[dict[str, Any]] | None = None,
        generation_floor: int | None = None,
        superseded_generation: int | None = None,
        supersede_active_grant: bool = False,
        clear_supersede_active_grant: bool = False,
        drain_rev: int | None = None,
        sup_rev: int | None = None,
        reset_floors: bool = False,
        replace_drains: bool = False,
        entering_generation_min: int | None = None,
        sup_id: str = "",
        acks_sup_ids: list[str] | None = None,
        entry_token: str = "",
    ) -> str | None:
        pm = _read_pending_meta_locked()
        if pm["err"] is not None:
            return pm["err"]
        hm = _read_health_meta_locked()
        doc: dict[str, Any] = {"pending": True, "reason": str(reason)}
        if replace_drains:
            out_drain_rev = int(drain_rev or 0)
            norm_drains = _normalize_drain_items(list(unresolved_drains or []))
        else:
            sources: list[tuple[int, list[dict[str, str]]]] = []
            mem_rev = int(_stop_health.get("drain_rev") or 0)
            mem_drains = _normalize_drain_items(_stop_health.get("unresolved_drains"))
            if mem_rev > 0 or mem_drains:
                sources.append((mem_rev, mem_drains))
            if hm["exists"] and not hm["err"] and (hm["drain_rev"] > 0 or hm["drains"]):
                sources.append((hm["drain_rev"], hm["drains"]))
            if pm["exists"] and not pm["err"] and pm["drain_rev"] > 0:
                sources.append((pm["drain_rev"], pm["drains"]))
            unstamped_pm = list(pm["drains"]) if (pm["exists"] and not pm["err"] and pm["drain_rev"] == 0 and pm["drains"]) else None
            if drain_rev is not None or unresolved_drains is not None:
                sources.append((
                    int(drain_rev if drain_rev is not None else mem_rev),
                    _normalize_drain_items(list(unresolved_drains or [])),
                ))
            out_drain_rev, norm_drains = _reconcile_drains_by_rev(sources, unstamped_drains=unstamped_pm)
        if reset_floors:
            merged_floor = int(generation_floor or 0)
            merged_sup = int(superseded_generation or 0)
            merged_sup_rev = int(sup_rev or 0)
            merged_sup_unk = bool(supersede_active_grant)
            merged_sup_id = sup_id if (merged_sup_rev == 0 and merged_sup_unk) else ""
            out_acks: list[str] = []
        else:
            merged_floor = max(int(_stop_health.get("generation_floor") or 0), hm["generation_floor"], pm["generation_floor"], int(generation_floor or 0))
            merged_sup = max(int(_stop_health.get("superseded_generation") or 0), hm["superseded_generation"], pm["superseded_generation"], int(superseded_generation or 0))
            if clear_supersede_active_grant and not supersede_active_grant:
                merged_sup_rev = max(int(_stop_health.get("sup_rev") or 0), hm["sup_rev"], pm["sup_rev"], int(sup_rev or 0))
                merged_sup_unk = False
                merged_sup_id = ""
                out_acks = _dedupe_sup_ids(acks_sup_ids)
            else:
                sup_entries: list[tuple[int, bool, str]] = []
                if hm["exists"] and not hm["err"]:
                    sup_entries.append((int(hm["sup_rev"]), bool(hm["supersede_active_grant"]), str(hm["sup_id"])))
                if pm["exists"] and not pm["err"]:
                    sup_entries.append((int(pm["sup_rev"]), bool(pm["supersede_active_grant"]), str(pm["sup_id"])))
                sup_entries.append(
                    (int(_stop_health.get("sup_rev") or 0), bool(_stop_health.get("supersede_active_grant")), str(_stop_health.get("sup_id") or ""))
                )
                if sup_rev is not None or supersede_active_grant:
                    sup_entries.append((int(sup_rev or 0), bool(supersede_active_grant), sup_id))
                acked_seq: list[str] = []
                if int(_stop_health.get("sup_rev") or 0) > 0 and not _stop_health.get("supersede_active_grant"):
                    acked_seq.extend(_stop_health.get("acks_sup_ids") or [])
                if hm["exists"] and not hm["err"] and int(hm["sup_rev"]) > 0 and not hm["supersede_active_grant"]:
                    acked_seq.extend(hm["acks_sup_ids"])
                if pm["exists"] and not pm["err"] and int(pm["sup_rev"]) > 0 and not pm["supersede_active_grant"]:
                    acked_seq.extend(pm["acks_sup_ids"])
                acked_list = _dedupe_sup_ids(acked_seq)
                merged_sup_rev, merged_sup_unk, merged_sup_id = _reconcile_sup_state(sup_entries, set(acked_list))
                if (entering_generation_min is not None and int(entering_generation_min) > 0) or bool(entry_token):
                    out_acks = _dedupe_sup_ids(acks_sup_ids)
                elif merged_sup_rev > 0 and not merged_sup_unk:
                    out_acks = _dedupe_sup_ids(acked_list, acks_sup_ids)
                else:
                    out_acks = []
        if out_drain_rev > 0:
            doc["drain_rev"] = out_drain_rev
        if norm_drains:
            doc["unresolved_drains"] = norm_drains
        if merged_floor > 0:
            doc["generation_floor"] = merged_floor
        if merged_sup > 0:
            doc["superseded_generation"] = merged_sup
        if merged_sup_rev > 0:
            doc["sup_rev"] = merged_sup_rev
        if merged_sup_unk:
            doc["supersede_active_grant"] = True
        if merged_sup_rev == 0 and merged_sup_unk and merged_sup_id:
            doc["sup_id"] = merged_sup_id
        if out_acks:
            doc["acks_sup_ids"] = out_acks
        if entering_generation_min is not None and int(entering_generation_min) > 0:
            doc["entering_generation_min"] = int(entering_generation_min)
        if entry_token and _validate_sup_id(entry_token):
            doc["entry_token"] = entry_token
        payload = json.dumps(doc, allow_nan=False, ensure_ascii=True)
        last_exc: Exception | None = None
        try:
            _stop_pending_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix="stop_pending.", suffix=".tmp", dir=str(_stop_pending_path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(payload)
                    fh.flush()
                    os.fsync(fh.fileno())
                with _noted_at(reason) as path:
                    os.replace(tmp, path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            return None
        except Exception as exc:
            last_exc = exc
        try:
            _stop_pending_path.parent.mkdir(parents=True, exist_ok=True)
            with _noted_at(reason) as path, open(path, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            return None
        except Exception as exc2:
            err = exc2 or last_exc
            return f"stop_pending: {type(err).__name__}: {err}"

    def _mark_stop_pending(
        reason: str,
        *,
        unresolved_drains: list[dict[str, Any]] | None = None,
        drain_rev: int | None = None,
        sup_rev: int | None = None,
        generation_floor: int | None = None,
        superseded_generation: int | None = None,
        supersede_active_grant: bool = False,
        clear_supersede_active_grant: bool = False,
        reset_floors: bool = False,
        replace_drains: bool = False,
        entering_generation_min: int | None = None,
        sup_id: str = "",
        acks_sup_ids: list[str] | None = None,
        entry_token: str = "",
        is_stop: bool = True,
    ) -> tuple[int, str | None]:
        nonlocal _stop_pending_path
        with _stop_health_lock:
            anew = is_stop and not _taking_over and _stop_pending_path is not _stop_public_path
            if anew:                # a new STOP is for the whole PC again, and it carries on what was noted
                try:
                    os.replace(_stop_pending_path, _stop_public_path)
                except OSError:
                    pass
                _stop_pending_path = _stop_public_path
            _stop_pending_state["active"] = True
            _stop_pending_state["gen"] = int(_stop_pending_state["gen"]) + 1
            if is_stop:
                _stop_pending_state["stop_epoch"] = int(_stop_pending_state["stop_epoch"]) + 1
            _stop_pending_state["reason"] = str(reason)
            if drain_rev is not None:
                _stop_health["drain_rev"] = int(drain_rev) if reset_floors else max(int(_stop_health.get("drain_rev") or 0), int(drain_rev))
            if reset_floors:
                if generation_floor is not None:
                    _stop_health["generation_floor"] = int(generation_floor)
                if superseded_generation is not None:
                    _stop_health["superseded_generation"] = int(superseded_generation)
                _stop_health["sup_rev"] = int(sup_rev or 0)
                _stop_health["supersede_active_grant"] = bool(supersede_active_grant)
                _stop_health["sup_id"] = sup_id if (int(sup_rev or 0) == 0 and supersede_active_grant) else ""
                _stop_health["acks_sup_ids"] = []
            else:
                if generation_floor is not None:
                    _stop_health["generation_floor"] = max(int(_stop_health.get("generation_floor") or 0), int(generation_floor))
                if superseded_generation is not None:
                    _stop_health["superseded_generation"] = max(int(_stop_health.get("superseded_generation") or 0), int(superseded_generation))
                if clear_supersede_active_grant and not supersede_active_grant:
                    _stop_health["sup_rev"] = max(int(_stop_health.get("sup_rev") or 0), int(sup_rev or 0))
                    _stop_health["supersede_active_grant"] = False
                    _stop_health["sup_id"] = ""
                    _stop_health["acks_sup_ids"] = _dedupe_sup_ids(acks_sup_ids)
                elif sup_rev is not None or supersede_active_grant:
                    acked_list = _dedupe_sup_ids(_stop_health.get("acks_sup_ids")) if (int(_stop_health.get("sup_rev") or 0) > 0 and not _stop_health.get("supersede_active_grant")) else []
                    next_sr, next_unk, next_sid = _reconcile_sup_state([
                        (int(_stop_health.get("sup_rev") or 0), bool(_stop_health.get("supersede_active_grant")), str(_stop_health.get("sup_id") or "")),
                        (int(sup_rev or 0), bool(supersede_active_grant), sup_id),
                    ], set(acked_list))
                    _stop_health["sup_rev"] = next_sr
                    _stop_health["supersede_active_grant"] = next_unk
                    _stop_health["sup_id"] = next_sid
                    if next_unk:
                        _stop_health["acks_sup_ids"] = []
                    elif next_sr > 0 and acks_sup_ids and not (entering_generation_min is not None and int(entering_generation_min) > 0) and not bool(entry_token):
                        _stop_health["acks_sup_ids"] = _dedupe_sup_ids(acked_list, acks_sup_ids)
            gen = int(_stop_pending_state["gen"])
            marker_err = _write_stop_pending_locked(
                reason,
                unresolved_drains=unresolved_drains,
                generation_floor=generation_floor,
                superseded_generation=superseded_generation,
                supersede_active_grant=supersede_active_grant,
                clear_supersede_active_grant=clear_supersede_active_grant,
                drain_rev=drain_rev,
                sup_rev=sup_rev,
                reset_floors=reset_floors,
                replace_drains=replace_drains,
                entering_generation_min=entering_generation_min,
                sup_id=sup_id,
                acks_sup_ids=acks_sup_ids,
                entry_token=entry_token,
            )
            if anew and not marker_err:
                with contextlib.suppress(OSError):
                    _stop_left_is_over()
            if marker_err and is_stop:
                hm = _read_health_meta_locked()
                if hm["err"] is None:
                    if hm["exists"]:
                        _stop_health["generation_floor"] = max(int(_stop_health.get("generation_floor") or 0), hm["generation_floor"])
                        _stop_health["superseded_generation"] = max(int(_stop_health.get("superseded_generation") or 0), hm["superseded_generation"])
                        d_sources: list[tuple[int, list[dict[str, str]]]] = []
                        mem_rev = int(_stop_health.get("drain_rev") or 0)
                        mem_drains = _normalize_drain_items(_stop_health.get("unresolved_drains"))
                        if mem_rev > 0 or mem_drains:
                            d_sources.append((mem_rev, mem_drains))
                        if hm["drain_rev"] > 0 or hm["drains"]:
                            d_sources.append((hm["drain_rev"], hm["drains"]))
                        if d_sources:
                            d_rev, d_items = _reconcile_drains_by_rev(d_sources)
                            _stop_health["drain_rev"] = d_rev
                            _stop_health["unresolved_drains"] = d_items
                        hm_acked = hm["acks_sup_ids"] if (int(hm["sup_rev"]) > 0 and not hm["supersede_active_grant"]) else []
                        mem_acked = list(_stop_health.get("acks_sup_ids") or []) if (int(_stop_health.get("sup_rev") or 0) > 0 and not _stop_health.get("supersede_active_grant")) else []
                        acked_ids = _dedupe_sup_ids(hm_acked, mem_acked)
                        next_sr, next_unk, next_sid = _reconcile_sup_state([
                            (int(hm["sup_rev"]), bool(hm["supersede_active_grant"]), str(hm["sup_id"])),
                            (int(_stop_health.get("sup_rev") or 0), bool(_stop_health.get("supersede_active_grant")), str(_stop_health.get("sup_id") or "")),
                        ], set(acked_ids))
                        _stop_health["sup_rev"] = next_sr
                        _stop_health["supersede_active_grant"] = next_unk
                        _stop_health["sup_id"] = next_sid
                        _stop_health["acks_sup_ids"] = [] if next_unk else acked_ids
                    cur = {k: list(v) for k, v in (_stop_health.get("stage_errors") or {}).items()}
                    cur["stop_health"] = list(dict.fromkeys([*(cur.get("stop_health") or []), marker_err]))
                    _stop_health["stage_errors"] = cur
                    _stop_health["errors"] = [e for k in sorted(cur) for e in cur[k]]
                    _stop_health["incomplete"] = True
                    try:
                        _persist_stop_health_locked()
                    except Exception:
                        pass
            return gen, marker_err

    def _clear_stop_pending_locked(*, pending_gen: int | None = None) -> None:
        if pending_gen is not None and pending_gen != int(_stop_pending_state["gen"]):
            return
        try:
            _stop_pending_path.unlink()
        except FileNotFoundError:
            pass
        _stop_pending_state["active"] = False
        _stop_pending_state["reason"] = None

    def _validate_persisted_safe_mode(sm_raw: Any) -> tuple[bool, list[str]]:
        is_active, schema_errs, drain_msgs = _validate_persisted_safe_mode_schema(sm_raw)
        return is_active, [*schema_errs, *drain_msgs]

    def _load_stop_health() -> dict[str, Any]:
        stage_map: dict[str, list[str]] = {}
        hm_stage_map: dict[str, list[str]] = {}
        hm_valid = False
        hm_drain_rev = 0
        hm_sup_rev = 0
        hm_sup_unk = False
        hm_sup_id = ""
        hm_acks_sup_ids: list[str] = []
        hm_drains: list[dict[str, str]] = []
        sm_valid_snap = False
        sm_drain_rev = 0
        sm_entry_token = ""
        sm_acks_sup_ids: list[str] = []
        sm_drains: list[dict[str, str]] = []
        sm_valid_drain_msgs: list[str] = []
        drain_sources: list[tuple[int, list[dict[str, str]]]] = []
        unstamped_sm: list[dict[str, str]] = []
        gen_floor = 0
        sup_gen = 0
        try:
            sh_exists = _stop_health_path.exists()
        except OSError as exc:
            stage_map["stop_health"] = [f"stop_health: stat failed: {type(exc).__name__}: {exc}"]
            sh_exists = False
        if sh_exists:
            try:
                raw = json.loads(_stop_health_path.read_text(encoding="utf-8"), parse_constant=_reject_non_finite_json)
                if not isinstance(raw, dict):
                    raise ValueError("stop_health.json is not an object")
                _assert_valid_json_tree_srv(raw)
                missing = [k for k in ("incomplete", "errors", "stage_errors") if k not in raw]
                if missing:
                    raise ValueError(f"invalid stop_health.json schema: missing required keys {sorted(missing)}")
                if type(raw["incomplete"]) is not bool:
                    raise ValueError("invalid stop_health.json schema: incomplete must be a bool")
                stage_raw = raw["stage_errors"]
                if not isinstance(stage_raw, dict):
                    raise ValueError("invalid stop_health.json schema: stage_errors must be an object")
                errs_raw = raw["errors"]
                if not isinstance(errs_raw, list):
                    raise ValueError("invalid stop_health.json schema: errors must be a list")
                if "unresolved_drains" in raw and not _validate_drain_list(raw["unresolved_drains"]):
                    raise ValueError("invalid stop_health.json schema: invalid unresolved_drains")
                if "drain_rev" in raw:
                    dr_h = raw["drain_rev"]
                    if type(dr_h) is not int or dr_h < 0 or dr_h >= _MAX_SM_GEN:
                        raise ValueError("invalid stop_health.json schema: invalid drain_rev")
                    hm_drain_rev = dr_h
                if "sup_rev" in raw:
                    sr_h = raw["sup_rev"]
                    if type(sr_h) is not int or sr_h < 0 or sr_h >= _MAX_SUP_REV:
                        raise ValueError("invalid stop_health.json schema: invalid sup_rev")
                    hm_sup_rev = sr_h
                if "generation_floor" in raw:
                    gf = raw["generation_floor"]
                    if type(gf) is not int or gf < 0 or gf >= _MAX_SM_GEN:
                        raise ValueError("invalid stop_health.json schema: invalid generation_floor")
                    gen_floor = max(gen_floor, gf)
                if "superseded_generation" in raw:
                    sg_h = raw["superseded_generation"]
                    if type(sg_h) is not int or sg_h < 0 or sg_h >= _MAX_SM_GEN:
                        raise ValueError("invalid stop_health.json schema: invalid superseded_generation")
                    sup_gen = max(sup_gen, sg_h)
                if "supersede_active_grant" in raw:
                    if type(raw["supersede_active_grant"]) is not bool:
                        raise ValueError("invalid stop_health.json schema: invalid supersede_active_grant")
                    hm_sup_unk = raw["supersede_active_grant"]
                if "sup_id" in raw:
                    if not _validate_sup_id_or_empty(raw["sup_id"]):
                        raise ValueError("invalid stop_health.json schema: invalid sup_id")
                    hm_sup_id = raw["sup_id"]
                if "acks_sup_ids" in raw:
                    if not _validate_sup_id_list(raw["acks_sup_ids"]):
                        raise ValueError("invalid stop_health.json schema: invalid acks_sup_ids")
                    hm_acks_sup_ids = list(raw["acks_sup_ids"])
                for k, v in stage_raw.items():
                    vals = [str(e) for e in v] if isinstance(v, list) else ([str(v)] if v else [])
                    if vals:
                        hm_stage_map[str(k)] = vals
                hm_drains = _normalize_drain_items(list(raw.get("unresolved_drains") or []))
                if not hm_stage_map and (raw.get("incomplete") is True or len(errs_raw) > 0):
                    hm_stage_map["stop_health"] = (
                        [str(e) for e in errs_raw]
                        if errs_raw
                        else ["stop_health: incomplete STOP"]
                    )
                hm_valid = True
            except Exception as exc:
                msg = f"stop_health: corrupt stop_health.json: {type(exc).__name__}: {exc}"
                stage_map["stop_health"] = [msg]
        sm_path = state_root / "v4_safe_mode.json"
        try:
            sm_exists = sm_path.exists()
        except OSError as exc:
            stage_map.setdefault("safe_mode", [f"safe_mode: stat failed: {type(exc).__name__}: {exc}"])
            sm_exists = False
        if sm_exists:
            try:
                sm_raw = json.loads(sm_path.read_text(encoding="utf-8"), parse_constant=_reject_non_finite_json)
                _assert_valid_json_tree_srv(sm_raw)
                sm_active, sm_schema_errs, sm_drain_msgs = _validate_persisted_safe_mode_schema(sm_raw)
                if sm_schema_errs:
                    existing = list(stage_map.get("safe_mode") or [])
                    stage_map["safe_mode"] = list(dict.fromkeys([*existing, *sm_schema_errs]))
                if isinstance(sm_raw, dict):
                    sg = sm_raw.get("generation")
                    if type(sg) is int and 0 <= sg < _MAX_SM_GEN:
                        gen_floor = max(gen_floor, sg)
                if sm_active and not sm_schema_errs:
                    sm_valid_snap = True
                    sm_drain_rev = int(sm_raw["generation"])
                    sm_entry_token = str(sm_raw.get("entry_token") or "")
                    sm_acks_sup_ids = list(sm_raw.get("acks_sup_ids") or [])
                    sm_drains = _normalize_drain_items(sm_raw["drain_errors"])
                    sm_valid_drain_msgs = list(sm_drain_msgs)
                elif isinstance(sm_raw, dict) and _validate_drain_list(sm_raw.get("drain_errors")) and sm_raw.get("drain_errors"):
                    if sm_drain_msgs:
                        existing = list(stage_map.get("safe_mode") or [])
                        stage_map["safe_mode"] = list(dict.fromkeys([*existing, *sm_drain_msgs]))
                    unstamped_sm.extend(_normalize_drain_items(sm_raw["drain_errors"]))
                if sm_active and not _is_membrane_latched_safe():
                    mem_existing = list(stage_map.get("membrane") or [])
                    stage_map["membrane"] = list(dict.fromkeys([
                        *mem_existing,
                        "membrane: safe mode active without confirmed stop latch",
                    ]))
            except Exception as exc:
                stage_map.setdefault("safe_mode", [f"safe_mode: corrupt v4_safe_mode.json: {type(exc).__name__}: {exc}"])
        pm = _read_pending_meta_locked()
        if hm_valid and (hm_drain_rev > 0 or hm_drains):
            drain_sources.append((hm_drain_rev, hm_drains))
        if sm_valid_snap:
            drain_sources.append((sm_drain_rev, sm_drains))
        if pm["exists"] and not pm["err"] and pm["drain_rev"] > 0:
            drain_sources.append((pm["drain_rev"], pm["drains"]))
        unstamped_all = [
            *(list(pm["drains"]) if (pm["exists"] and not pm["err"] and pm["drain_rev"] == 0 and pm["drains"]) else []),
            *unstamped_sm,
        ]
        drain_rev, unresolved_drains = _reconcile_drains_by_rev(
            drain_sources,
            unstamped_drains=(unstamped_all or None),
        )
        sup_entries: list[tuple[int, bool, str]] = []
        acked_seq: list[str] = []
        if hm_valid:
            sup_entries.append((hm_sup_rev, hm_sup_unk, hm_sup_id))
            if hm_sup_rev > 0 and not hm_sup_unk:
                acked_seq.extend(hm_acks_sup_ids)
        if pm["exists"] and not pm["err"]:
            sup_entries.append((int(pm["sup_rev"]), bool(pm["supersede_active_grant"]), str(pm["sup_id"])))
            if int(pm["sup_rev"]) > 0 and not pm["supersede_active_grant"]:
                acked_seq.extend(pm["acks_sup_ids"])
        if sm_valid_snap:
            gen_floor = max(gen_floor, sm_drain_rev)
            sup_gen = max(sup_gen, max(0, sm_drain_rev - 1))
            pm_et = str(pm.get("entry_token") or "")
            entry_matched = (
                (bool(sm_entry_token) and sm_entry_token == pm_et)
                or (int(pm["entering_generation_min"]) > 0 and sm_drain_rev >= int(pm["entering_generation_min"]))
            )
            if "stop_health" not in stage_map and not pm["err"] and sm_acks_sup_ids:
                acked_seq.extend(sm_acks_sup_ids)
            if (
                pm["exists"]
                and not pm["err"]
                and pm["reason"] == "global_stop"
                and entry_matched
                and "stop_health" not in stage_map
            ):
                acked_seq.extend(pm["acks_sup_ids"])
            sup_entries.append((2 * sm_drain_rev, False, ""))
        acked_ids_list = _dedupe_sup_ids(acked_seq)
        sup_rev, sup_unk, sup_id = _reconcile_sup_state(sup_entries, set(acked_ids_list))
        for k, vals in hm_stage_map.items():
            if k == "safe_mode" and hm_valid and hm_drain_rev < drain_rev:
                vals = [v for v in vals if not v.startswith("safe_mode_drain[")]
            if vals:
                stage_map[k] = list(dict.fromkeys([*(stage_map.get(k) or []), *vals]))
        if sm_valid_snap and sm_drain_rev >= drain_rev and sm_valid_drain_msgs:
            stage_map["safe_mode"] = list(dict.fromkeys([*(stage_map.get("safe_mode") or []), *sm_valid_drain_msgs]))
        if pm["exists"]:
            if pm["err"]:
                stage_map["stop_health"] = list(dict.fromkeys([
                    *(stage_map.get("stop_health") or []),
                    pm["err"],
                ]))
            else:
                gen_floor = max(gen_floor, pm["generation_floor"])
                sup_gen = max(sup_gen, pm["superseded_generation"])
            if not _is_membrane_latched_safe():
                mem_existing = list(stage_map.get("membrane") or [])
                stage_map["membrane"] = list(dict.fromkeys([
                    *mem_existing,
                    "membrane: outstanding STOP marker present with unconfirmed stop latch",
                ]))
            elif not stage_map:
                stage_map["stop_health"] = ["stop_health: outstanding STOP did not complete cleanly"]
        if unresolved_drains:
            d_msgs = [f"safe_mode_drain[{d['lease_id']}]: {d['error']}" for d in unresolved_drains]
            stage_map["safe_mode"] = list(dict.fromkeys([*(stage_map.get("safe_mode") or []), *d_msgs]))
        flat = [e for k in sorted(stage_map) for e in stage_map[k]]
        return {
            "incomplete": bool(flat),
            "errors": flat,
            "stage_errors": stage_map,
            "unresolved_drains": unresolved_drains,
            "drain_rev": drain_rev,
            "sup_rev": sup_rev,
            "sup_id": sup_id,
            "acks_sup_ids": [] if sup_unk else acked_ids_list,
            "generation_floor": gen_floor,
            "superseded_generation": sup_gen,
            "supersede_active_grant": sup_unk,
        }

    _stop_health: dict[str, Any] = _load_stop_health()

    def _get_stop_health() -> dict[str, Any]:
        with _stop_health_lock:
            incomplete = bool(_stop_health.get("incomplete"))
            errors = list(_stop_health.get("errors") or [])
            stage_errors = {k: list(v) for k, v in (_stop_health.get("stage_errors") or {}).items()}
            try:
                pending_live = bool(_stop_pending_state["active"]) or int(_stop_pending_state["in_flight_stops"]) > 0 or _stop_pending_path.exists()
            except OSError:
                pending_live = True
            if pending_live:
                incomplete = True
                if not errors:
                    errors = ["stop_health: STOP in progress or pending completion"]
            return {"incomplete": incomplete, "errors": errors, "stage_errors": stage_errors}

    def _persist_stop_health_locked() -> None:
        _stop_health_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix="stop_health.", suffix=".tmp", dir=str(_stop_health_path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(_stop_health, fh, indent=2, allow_nan=False, ensure_ascii=True)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, _stop_health_path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def _merge_stop_health(
        *,
        executed_stages: set[str],
        stage_errors: dict[str, list[str]],
        stop_latched: bool | None = None,
        pending_gen: int | None = None,
        unresolved_drains: list[dict[str, Any]] | None = None,
        drain_rev: int | None = None,
        sup_rev: int | None = None,
        generation_floor: int | None = None,
        superseded_generation: int | None = None,
        supersede_active_grant: bool = False,
        clear_supersede_active_grant: bool = False,
        reset_floors: bool = False,
        unresolved_drains_authoritative: bool = False,
        sup_id: str = "",
        acks_sup_ids: list[str] | None = None,
    ) -> tuple[bool, list[str]]:
        with _stop_health_lock:
            merge_extra_acks = (
                list(acks_sup_ids)
                if (clear_supersede_active_grant and not supersede_active_grant and acks_sup_ids)
                else None
            )
            meta = _read_durable_stop_meta_locked(extra_acked_sup_ids=merge_extra_acks)
            cur: dict[str, list[str]] = {k: list(v) for k, v in (_stop_health.get("stage_errors") or {}).items()}
            for st in executed_stages:
                errs = [str(e) for e in (stage_errors.get(st) or [])]
                if errs:
                    cur[st] = errs
                else:
                    cur.pop(st, None)
            if reset_floors:
                if generation_floor is not None:
                    _stop_health["generation_floor"] = int(generation_floor)
                if superseded_generation is not None:
                    _stop_health["superseded_generation"] = int(superseded_generation)
            else:
                if generation_floor is not None:
                    _stop_health["generation_floor"] = max(int(_stop_health.get("generation_floor") or 0), meta["generation_floor"], int(generation_floor))
                if superseded_generation is not None:
                    _stop_health["superseded_generation"] = max(int(_stop_health.get("superseded_generation") or 0), meta["superseded_generation"], int(superseded_generation))
            newer_pending = pending_gen is not None and pending_gen != int(_stop_pending_state["gen"])
            auth_clear_sup = bool(clear_supersede_active_grant and not supersede_active_grant and not newer_pending)
            if reset_floors:
                _stop_health["sup_rev"] = int(sup_rev or 0)
                _stop_health["supersede_active_grant"] = bool(supersede_active_grant)
                _stop_health["sup_id"] = sup_id if (int(sup_rev or 0) == 0 and supersede_active_grant) else ""
                _stop_health["acks_sup_ids"] = []
            elif auth_clear_sup:
                _stop_health["sup_rev"] = max(int(_stop_health.get("sup_rev") or 0), int(meta["sup_rev"]), int(sup_rev or 0))
                _stop_health["supersede_active_grant"] = False
                _stop_health["sup_id"] = ""
                _stop_health["acks_sup_ids"] = _dedupe_sup_ids(acks_sup_ids)
            else:
                sup_entries: list[tuple[int, bool, str]] = list(meta["sup_entries"])
                if sup_rev is not None or supersede_active_grant:
                    sup_entries.append((int(sup_rev or 0), bool(supersede_active_grant), sup_id))
                acked_ids_eff = (
                    _dedupe_sup_ids(meta["acked_sup_ids"], acks_sup_ids)
                    if (clear_supersede_active_grant and not supersede_active_grant)
                    else meta["acked_sup_ids"]
                )
                next_sr, next_unk, next_sid = _reconcile_sup_state(sup_entries, set(acked_ids_eff))
                _stop_health["sup_rev"] = next_sr
                _stop_health["supersede_active_grant"] = next_unk
                _stop_health["sup_id"] = next_sid
                if next_unk:
                    _stop_health["acks_sup_ids"] = []
                elif next_sr > 0:
                    _stop_health["acks_sup_ids"] = _dedupe_sup_ids(acked_ids_eff, _stop_health.get("acks_sup_ids"), acks_sup_ids)
            if "safe_mode" not in executed_stages:
                sources: list[tuple[int, list[dict[str, str]]]] = []
                if meta["drain_rev"] > 0 or meta["drains"]:
                    sources.append((int(meta["drain_rev"]), list(meta["drains"])))
                if unresolved_drains is not None or drain_rev is not None:
                    sources.append((
                        int(drain_rev if drain_rev is not None else meta["drain_rev"]),
                        _normalize_drain_items(list(unresolved_drains or [])),
                    ))
                next_rev, merged_drains = _reconcile_drains_by_rev(sources)
                _stop_health["drain_rev"] = next_rev
                _stop_health["unresolved_drains"] = merged_drains
                if merged_drains:
                    d_msgs = [f"safe_mode_drain[{d['lease_id']}]: {d['error']}" for d in merged_drains]
                    cur["safe_mode"] = list(dict.fromkeys([*(cur.get("safe_mode") or []), *d_msgs]))
            else:
                if unresolved_drains is not None and unresolved_drains_authoritative and not meta["errs"] and not newer_pending:
                    _stop_health["unresolved_drains"] = _normalize_drain_items(unresolved_drains)
                    _stop_health["drain_rev"] = int(drain_rev or 0) if reset_floors else max(int(_stop_health.get("drain_rev") or 0), int(meta["drain_rev"]), int(drain_rev or 0))
                else:
                    sources = []
                    if meta["drain_rev"] > 0 or meta["drains"]:
                        sources.append((int(meta["drain_rev"]), list(meta["drains"])))
                    if unresolved_drains is not None or drain_rev is not None:
                        sources.append((
                            int(drain_rev if drain_rev is not None else meta["drain_rev"]),
                            _normalize_drain_items(list(unresolved_drains or [])),
                        ))
                    next_rev, merged_drains = _reconcile_drains_by_rev(sources)
                    _stop_health["drain_rev"] = next_rev
                    _stop_health["unresolved_drains"] = merged_drains
            if meta["pending_err"]:
                cur["stop_health"] = list(dict.fromkeys([*(cur.get("stop_health") or []), meta["pending_err"]]))
            if meta["health_err"]:
                cur["stop_health"] = list(dict.fromkeys([*(cur.get("stop_health") or []), meta["health_err"]]))
            flat = [e for k in sorted(cur) for e in cur[k]]
            _stop_health["stage_errors"] = cur
            _stop_health["errors"] = flat
            _stop_health["incomplete"] = bool(flat)
            if meta["health_err"]:
                _stop_health["incomplete"] = True
                if (
                    _stop_health.get("unresolved_drains")
                    or int(_stop_health.get("drain_rev") or 0) > 0
                    or int(_stop_health.get("sup_rev") or 0) > 0
                    or int(_stop_health.get("generation_floor") or 0) > 0
                    or int(_stop_health.get("superseded_generation") or 0) > 0
                    or _stop_health.get("supersede_active_grant")
                ):
                    _write_stop_pending_locked(
                        "stop_health_unreadable",
                        unresolved_drains=_stop_health.get("unresolved_drains"),
                        generation_floor=int(_stop_health.get("generation_floor") or 0),
                        superseded_generation=int(_stop_health.get("superseded_generation") or 0),
                        supersede_active_grant=bool(_stop_health.get("supersede_active_grant")),
                        clear_supersede_active_grant=auth_clear_sup,
                        drain_rev=int(_stop_health.get("drain_rev") or 0),
                        sup_rev=int(_stop_health.get("sup_rev") or 0),
                        reset_floors=reset_floors,
                        sup_id=str(_stop_health.get("sup_id") or ""),
                        acks_sup_ids=(list(_stop_health.get("acks_sup_ids") or []) if (not _stop_health.get("supersede_active_grant") and int(_stop_health.get("sup_rev") or 0) > 0) else None),
                    )
                return True, list(_stop_health["errors"])
            try:
                _persist_stop_health_locked()
                if (
                    not _stop_health["incomplete"]
                    and (stop_latched is None or stop_latched is True)
                    and not newer_pending
                    and int(_stop_pending_state["in_flight_stops"]) <= 1
                ):
                    _clear_stop_pending_locked(pending_gen=pending_gen)
                elif (
                    unresolved_drains_authoritative
                    and not meta["errs"]
                    and not newer_pending
                    and (bool(_stop_pending_state["active"]) or meta["pending_exists"])
                ):
                    sync_err = _write_stop_pending_locked(
                        str(_stop_pending_state.get("reason") or "stop_incomplete"),
                        unresolved_drains=_stop_health.get("unresolved_drains"),
                        generation_floor=int(_stop_health.get("generation_floor") or 0),
                        superseded_generation=int(_stop_health.get("superseded_generation") or 0),
                        supersede_active_grant=bool(_stop_health.get("supersede_active_grant")),
                        clear_supersede_active_grant=auth_clear_sup,
                        drain_rev=int(_stop_health.get("drain_rev") or 0),
                        sup_rev=int(_stop_health.get("sup_rev") or 0),
                        reset_floors=reset_floors,
                        replace_drains=True,
                        sup_id=str(_stop_health.get("sup_id") or ""),
                        acks_sup_ids=(list(_stop_health.get("acks_sup_ids") or []) if (not _stop_health.get("supersede_active_grant") and int(_stop_health.get("sup_rev") or 0) > 0) else None),
                    )
                    if sync_err:
                        cur["stop_health"] = list(dict.fromkeys([*cur.get("stop_health", []), sync_err]))
                        flat = [e for k in sorted(cur) for e in cur[k]]
                        _stop_health["stage_errors"] = cur
                        _stop_health["errors"] = flat
                        _stop_health["incomplete"] = True
            except Exception as exc:
                msg = f"stop_health: persist failed: {type(exc).__name__}: {exc}"
                cur["stop_health"] = [*cur.get("stop_health", []), msg]
                flat = [e for k in sorted(cur) for e in cur[k]]
                _stop_health["stage_errors"] = cur
                _stop_health["errors"] = flat
                _stop_health["incomplete"] = True
                if (
                    _stop_health.get("unresolved_drains")
                    or int(_stop_health.get("drain_rev") or 0) > 0
                    or int(_stop_health.get("sup_rev") or 0) > 0
                    or int(_stop_health.get("generation_floor") or 0) > 0
                    or int(_stop_health.get("superseded_generation") or 0) > 0
                    or _stop_health.get("supersede_active_grant")
                ):
                    _write_stop_pending_locked(
                        "persist_failed",
                        unresolved_drains=_stop_health.get("unresolved_drains"),
                        generation_floor=int(_stop_health.get("generation_floor") or 0),
                        superseded_generation=int(_stop_health.get("superseded_generation") or 0),
                        supersede_active_grant=bool(_stop_health.get("supersede_active_grant")),
                        clear_supersede_active_grant=auth_clear_sup,
                        drain_rev=int(_stop_health.get("drain_rev") or 0),
                        sup_rev=int(_stop_health.get("sup_rev") or 0),
                        reset_floors=reset_floors,
                        replace_drains=(unresolved_drains_authoritative and not meta["errs"] and not newer_pending),
                        sup_id=str(_stop_health.get("sup_id") or ""),
                        acks_sup_ids=(list(_stop_health.get("acks_sup_ids") or []) if (not _stop_health.get("supersede_active_grant") and int(_stop_health.get("sup_rev") or 0) > 0) else None),
                    )
            return bool(_stop_health["incomplete"]), list(_stop_health["errors"])

    def _persist_clean_stop_health_keep_pending(
        *,
        generation_floor: int | None = None,
        superseded_generation: int | None = None,
        reset_floors: bool = False,
    ) -> list[str]:
        with _stop_health_lock:
            prev_drains = _normalize_drain_items(_stop_health.get("unresolved_drains"))
            prev_drain_rev = int(_stop_health.get("drain_rev") or 0)
            prev_sup_rev = int(_stop_health.get("sup_rev") or 0)
            prev_floor = int(_stop_health.get("generation_floor") or 0)
            prev_sup = int(_stop_health.get("superseded_generation") or 0)
            prev_sup_unk = bool(_stop_health.get("supersede_active_grant"))
            prev_sup_id = str(_stop_health.get("sup_id") or "")
            prev_acks_sup_ids = list(_stop_health.get("acks_sup_ids") or [])
            if reset_floors:
                gen_floor = int(generation_floor or 0)
                sup_gen = int(superseded_generation or 0)
            else:
                gen_floor = max(prev_floor, int(generation_floor or 0))
                sup_gen = max(prev_sup, int(superseded_generation or 0))
            _stop_health["stage_errors"] = {}
            _stop_health["errors"] = []
            _stop_health["incomplete"] = False
            _stop_health["unresolved_drains"] = []
            _stop_health["drain_rev"] = 0 if reset_floors else prev_drain_rev
            _stop_health["sup_rev"] = 0 if reset_floors else max(prev_sup_rev, 2 * gen_floor)
            _stop_health["generation_floor"] = gen_floor
            _stop_health["superseded_generation"] = sup_gen
            _stop_health["supersede_active_grant"] = False
            _stop_health["sup_id"] = ""
            _stop_health["acks_sup_ids"] = []
            try:
                _persist_stop_health_locked()
                return []
            except Exception as exc:
                msg = f"stop_health: clear persist failed: {type(exc).__name__}: {exc}"
                fallback_floor = gen_floor if reset_floors else max(prev_floor, gen_floor)
                fallback_sup = sup_gen if reset_floors else max(prev_sup, sup_gen)
                fallback_drain_rev = 0 if reset_floors else prev_drain_rev
                fallback_sup_rev = 0 if reset_floors else prev_sup_rev
                _stop_health["stage_errors"] = {"stop_health": [msg]}
                _stop_health["errors"] = [msg]
                _stop_health["incomplete"] = True
                _stop_health["unresolved_drains"] = prev_drains
                _stop_health["drain_rev"] = fallback_drain_rev
                _stop_health["sup_rev"] = fallback_sup_rev
                _stop_health["generation_floor"] = fallback_floor
                _stop_health["superseded_generation"] = fallback_sup
                _stop_health["supersede_active_grant"] = prev_sup_unk
                _stop_health["sup_id"] = prev_sup_id
                _stop_health["acks_sup_ids"] = prev_acks_sup_ids
                _write_stop_pending_locked(
                    "clear_stop_failed",
                    unresolved_drains=prev_drains,
                    generation_floor=fallback_floor,
                    superseded_generation=fallback_sup,
                    supersede_active_grant=prev_sup_unk,
                    drain_rev=fallback_drain_rev,
                    sup_rev=fallback_sup_rev,
                    reset_floors=reset_floors,
                    sup_id=prev_sup_id,
                    acks_sup_ids=(prev_acks_sup_ids if (fallback_sup_rev > 0 and not prev_sup_unk) else None),
                )
                return [msg]

    def _finalize_clear_stop_pending(expected_gen: int, expected_stop_epoch: int) -> list[str]:
        with _stop_health_lock:
            if (
                int(_stop_pending_state["in_flight_stops"]) > 0
                or expected_stop_epoch != int(_stop_pending_state["stop_epoch"])
                or expected_gen != int(_stop_pending_state["gen"])
            ):
                msg = "stop_health: concurrent STOP intervened during clear-stop"
                cur = {k: list(v) for k, v in (_stop_health.get("stage_errors") or {}).items()}
                cur["stop_health"] = list(dict.fromkeys([*cur.get("stop_health", []), msg]))
                _stop_health["stage_errors"] = cur
                _stop_health["errors"] = [e for k in sorted(cur) for e in cur[k]]
                _stop_health["incomplete"] = True
                return [msg]
            try:
                _clear_stop_pending_locked(pending_gen=expected_gen)
                return []
            except OSError as exc:
                msg = f"stop_pending: clear unlink failed: {type(exc).__name__}: {exc}"
                pm = _read_pending_meta_locked()
                unstamped_pm = list(pm["drains"]) if (pm["drain_rev"] == 0 and pm["drains"]) else None
                drain_sources = [
                    (int(_stop_health.get("drain_rev") or 0), _normalize_drain_items(_stop_health.get("unresolved_drains"))),
                ]
                if pm["drain_rev"] > 0:
                    drain_sources.append((int(pm["drain_rev"]), list(pm["drains"])))
                next_rev, merged_drains = _reconcile_drains_by_rev(drain_sources, unstamped_drains=unstamped_pm)
                acked_seq: list[str] = []
                if int(_stop_health.get("sup_rev") or 0) > 0 and not _stop_health.get("supersede_active_grant"):
                    acked_seq.extend(_stop_health.get("acks_sup_ids") or [])
                if pm["exists"] and not pm["err"] and int(pm["sup_rev"]) > 0 and not pm["supersede_active_grant"]:
                    acked_seq.extend(pm["acks_sup_ids"])
                acked_ids_list = _dedupe_sup_ids(acked_seq)
                next_sr, next_unk, next_sid = _reconcile_sup_state([
                    (int(_stop_health.get("sup_rev") or 0), bool(_stop_health.get("supersede_active_grant")), str(_stop_health.get("sup_id") or "")),
                    (int(pm["sup_rev"]), bool(pm["supersede_active_grant"]), str(pm["sup_id"])),
                ], set(acked_ids_list))
                _stop_health["drain_rev"] = next_rev
                _stop_health["unresolved_drains"] = merged_drains
                _stop_health["generation_floor"] = max(int(_stop_health.get("generation_floor") or 0), pm["generation_floor"])
                _stop_health["superseded_generation"] = max(int(_stop_health.get("superseded_generation") or 0), pm["superseded_generation"])
                _stop_health["sup_rev"] = next_sr
                _stop_health["supersede_active_grant"] = next_unk
                _stop_health["sup_id"] = next_sid
                _stop_health["acks_sup_ids"] = [] if next_unk else acked_ids_list
                cur = {k: list(v) for k, v in (_stop_health.get("stage_errors") or {}).items()}
                cur["stop_health"] = list(dict.fromkeys([*cur.get("stop_health", []), msg]))
                _stop_health["stage_errors"] = cur
                _stop_health["errors"] = [e for k in sorted(cur) for e in cur[k]]
                _stop_health["incomplete"] = True
                return [msg]

    @app.middleware("http")
    async def security_gate(request: Request, call_next):
        p = request.url.path
        private_tasks = (p in ("/api/health", "/api/snapshot", "/api/tasks")
                         or p.startswith(("/api/tasks/", "/api/comp/intent/")))
        is_private_nostore = (p in ("/api/ops", "/api/play", "/api/circles", "/api/arena/chant", "/api/stop",
                                    "/api/harmonia/rotation", "/api/harmonia/override", "/api/harmonia/wind-down",
                                    "/api/system/graceful-exit", "/api/harmonia/intent",
                                    "/api/harmonia/intent/close", "/api/harmonia/intent/readback")
                              or p.startswith(("/api/ops/", "/api/play/", "/api/circles/", "/api/audio/", "/api/voice/", "/api/v4/phone/", "/api/edge/")))
        if p.startswith("/api/v4/phone/"):
            try:
                from scaffold.coordinator.routes_phone import PhoneHttpError, read_bounded_body, verify_phone_request
                raw_body = await read_bounded_body(request)
                verify_phone_request(request, phone_auth_ctx, raw_body)
            except PhoneHttpError as exc:
                return JSONResponse(status_code=exc.status_code, content={"ok": False, "detail": exc.detail, "error_code": exc.error_code}, headers={"Cache-Control": "no-store, private"})
            except HTTPException as exc:
                ec = "auth_invalid" if exc.status_code == 401 else "policy_forbidden" if exc.status_code == 403 else "invalid_request" if exc.status_code == 400 else "http_error"
                return JSONResponse(status_code=exc.status_code, content={"ok": False, "detail": exc.detail, "error_code": ec}, headers={"Cache-Control": "no-store, private"})
        elif p.startswith("/api/"):
            try:
                _check_origin(request)
                _check_token(request)
                # The compositor writes the marker before notifying this process. Treat it
                # as an independent Stop even when the socket notification failed.
                if (_hardware_stop() and request.method not in ("GET", "HEAD", "OPTIONS")
                        and p not in ("/api/stop", "/api/voice/barge-in", "/api/v4/sensors/kill",
                                      "/api/edge/voice/transcript", "/api/edge/wearable/kill-sensors", "/api/edge/wearable/turn",
                                      "/api/system/clear-stop", "/api/profiles/switch", "/api/profiles/guest/exit",
                                      "/api/self-tune/hive/disable", "/api/self-tune/hive/clear")
                        and not re.fullmatch(r"/api/comp/intent/jobs/genie-[0-9a-f]{32}/cancel", p)):
                    raise HTTPException(423, "STOP is on. Clear STOP first.")
                if p == "/api/tasks" and request.method == "POST" and await asyncio.to_thread(_comp_is_stopped):
                    raise HTTPException(423, "STOP is on. Clear STOP first.")
            except HTTPException as exc:
                hdrs = ({"Cache-Control": "no-store, private"} if private_tasks else
                        {"Cache-Control": "no-store"} if is_private_nostore else None)
                return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=hdrs)
        resp = await call_next(request)
        action_ticket = getattr(request.state, "audio_ticket", None) or getattr(request.state, "anchor_ticket", None)
        if action_ticket is not None and resp.status_code < 400:
            try:
                if _hardware_stop():
                    raise HTTPException(423, "Hardware STOP is latched.")
                with _f17_gates.bound_action(*action_ticket):
                    pass
            except HTTPException as exc:
                resp = JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        gen = getattr(request.state, "task_profile_gen" if private_tasks else "voice_profile_gen", None)
        if gen is not None:
            try:
                with _f17_gates.bound_profile(gen):
                    pass  # Check after the threadpool handler serialized its entire response.
            except HTTPException as exc:
                resp = JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        if private_tasks:
            resp.headers["Cache-Control"] = "no-store, private"
        if is_private_nostore:
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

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

    def _serve_page(request: Request, page: Path, path: str, not_built: str, live_csp: str, old_meta: re.Pattern):
        """One gate for every UI page: origin, boot token or session, then the coordinator meta and live CSP."""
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
                url=path,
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
        if not page.is_file():
            raise HTTPException(status_code=404, detail=not_built)
        raw_html = page.read_text(encoding="utf-8")
        base_url = str(request.base_url).rstrip("/")
        parsed_base = urllib.parse.urlparse(base_url)
        if parsed_base.scheme == "http" and parsed_base.hostname in LOOPBACK_HOSTS:
            dynamic_origins.add(base_url)
        cfg = json.dumps({"baseUrl": base_url, "token": session_token}, separators=(",", ":"))
        meta = f'<meta name="hg-coordinator" content="{html_lib.escape(cfg, quote=True)}">'
        served, replaced = old_meta.subn(
            lambda _: f'<meta http-equiv="Content-Security-Policy" content="{live_csp}">\n{meta}', raw_html, count=1)
        if not replaced:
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

    @app.get("/", response_class=HTMLResponse)
    async def serve_genesis_ui(request: Request):
        return _serve_page(
            request, html_file, "/", "HexGenieOS.html not built",
            "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
            "font-src data:; img-src data: blob:; media-src data: blob:; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-src 'none'; object-src 'none'",
            re.compile(re.escape(
                '<meta http-equiv="Content-Security-Policy" '
                "content=\"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                "font-src data:; img-src data: blob:; media-src data: blob:; base-uri 'none'; form-action 'none'; frame-src 'none'; object-src 'none'\">"
            )),
        )

    @app.get("/arena", response_class=HTMLResponse)
    async def serve_arena_ui(request: Request):
        # Arena.local.html sits beside the main page. Its own CSP meta is replaced whole, because a
        # browser would otherwise enforce the offline meta as well and block the coordinator.
        return _serve_page(
            request, html_file.with_name("Arena.local.html"), "/arena", "Arena.local.html not built",
            "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline' 'wasm-unsafe-eval' blob:; "
            "worker-src blob:; connect-src 'self' blob: data:; font-src data:; img-src data: blob:; "
            "media-src data: blob: mediastream:; base-uri 'none'; form-action 'none'; frame-src 'none'; "
            "object-src 'none'",
            re.compile(r'<meta http-equiv="Content-Security-Policy" content="[^"]*">'),
        )

    def _read_telemetry_session() -> dict[str, Any] | None:
        try:
            from scaffold.v4_runtime.mesh_lan_gate import MODEL_SERVER_PORTS
            from services.telemetry_daemon import default_state as _td_state, read_session_descriptor as _td_read
            sp = getattr(app.state, "telemetry_state_path", None) or _td_state()
            td_desc = _td_read(Path(sp))
            if td_desc is None:
                return None
            port = td_desc.get("port")
            if isinstance(port, bool) or not isinstance(port, int) or not (1024 <= port <= 65535) or port in MODEL_SERVER_PORTS:
                return None
            return td_desc
        except Exception:  # noqa: BLE001 - telemetry daemon is optional for /world
            return None

    @app.get("/world", response_class=HTMLResponse)
    async def serve_world_ui(request: Request):
        # The World Tree. Besides this server it may reach the telemetry service (never in guest mode), and nothing else.
        td_desc = None if _is_guest_active() else _read_telemetry_session()
        ws_sources = ["ws://127.0.0.1:8765", "ws://127.0.0.1:8766"]
        if td_desc is not None:
            ws_custom = f"ws://127.0.0.1:{td_desc['port']}"
            if ws_custom not in ws_sources:
                ws_sources.append(ws_custom)
        live_csp = (
            "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline' 'wasm-unsafe-eval' blob:; "
            f"worker-src blob:; connect-src 'self' {' '.join(ws_sources)} blob: data:; font-src data:; "
            "img-src data: blob:; media-src blob: mediastream:; base-uri 'none'; form-action 'none'; frame-src 'none'; "
            "object-src 'none'"
        )
        resp = _serve_page(
            request, Path(__file__).resolve().parents[2] / "client" / "WorldTree.local.html", "/world", "WorldTree.local.html not built",
            live_csp,
            re.compile(r'<meta http-equiv="Content-Security-Policy" content="[^"]*">'),
        )
        if isinstance(resp, HTMLResponse) and td_desc is not None:
            td_json = json.dumps(td_desc, separators=(",", ":"))
            td_meta = f'<meta name="hg-telemetry" content="{html_lib.escape(td_json, quote=True)}">'
            raw = resp.body.decode("utf-8")
            patched = raw.replace("<title>", f"{td_meta}\n<title>", 1)
            if patched != raw:
                hdrs = {k: v for k, v in resp.headers.items() if k.lower() != "content-length"}
                return HTMLResponse(content=patched, headers=hdrs)
        return resp

    @app.get("/world-lite", response_class=HTMLResponse)
    async def serve_world_lite_ui(request: Request):
        # Stripped-down zero-WebGL CPU-only 2.5D / 2D World Tree.
        live_csp = (
            "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
            "connect-src 'self'; font-src data:; img-src data: blob:; "
            "base-uri 'none'; form-action 'none'; frame-src 'none'; object-src 'none'"
        )
        return _serve_page(
            request, Path(__file__).resolve().parents[2] / "client" / "WorldTree.lite.html", "/world-lite", "WorldTree.lite.html not built",
            live_csp,
            re.compile(r'<meta http-equiv="Content-Security-Policy" content="[^"]*">'),
        )

    @app.get("/api/world/telemetry-session")
    def world_telemetry_session(request: Request):
        _require_user_actor(request, "M3: HIVE cannot read local telemetry session token as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot access local telemetry session")
        return JSONResponse(
            content={"ok": True, "session": _read_telemetry_session()},
            headers={"Cache-Control": "no-store, private"},
        )

    @app.get("/api/health")
    def health(request: Request):
        from scaffold.voice.local_speech import readiness
        from scaffold.voice.tts import output_readiness

        hardware = _hardware_stop()
        ticket, session = _profile_ticket(), voice_ctrl.generation
        # WebKit can display status but cannot capture audio or review STOP.
        # The native GTK client has its own UDS connection. Let the renderer
        # request less information, never microphone or recovery credentials.
        renderer = request.headers.get("X-HG-Read-Only-Kiosk") == "1"
        user = not renderer and getattr(request.state, "actor", None) == "user" and not _is_guest_active()
        recovery = {}
        stop_request = request.headers.get("X-HG-Stop-Status")
        if user and stop_request in ("1", "epoch"):
            # The native dialog derives its own marker witness. No marker content, profile
            # name, credential or release authorization is passed to the page.
            profile_gen, stop_gen = _f17_gates.profile_gen, _f17_gates.stop_gen
            m = open_membrane()
            try:
                state = m.control_state()
            finally:
                m.close()
            with _f17_gates.bound_action(profile_gen, stop_gen):
                recovery["native_stop"] = {"profile_generation": profile_gen, "stop_generation": stop_gen,
                                           "control_generation": state["generation"], "hardware": hardware,
                                           # A STOP that is not finished is a STOP, whatever the ledger says already.
                                           "latched": state["stop_latched"] or _stop_pending_path.exists()}
            if stop_request == "epoch":
                # An open native dialog only needs revocation state. Do not
                # inspect speech packages or issue microphone generations here.
                return {"ok": True, **recovery}
        # The voice inventory checkpoints each directory, file and hash chunk.
        # Check the live epochs every time, but avoid a filesystem round-trip
        # per entry. Only this read-only probe coalesces marker reads. Always
        # sample the marker at the start and end, even for very short probes.
        from time import monotonic

        poll_after = 0.0

        def superseded(*, final=False):
            nonlocal poll_after
            if ticket != (_f17_gates.profile_gen, _f17_gates.stop_gen) or session != voice_ctrl.generation:
                return True
            now = monotonic()
            if final or now >= poll_after:
                poll_after = now + 0.005
                return _hardware_stop()
            return False

        reason = "Use Super+Space for voice controls." if renderer else "Speech is disabled in this session."
        disabled = {"ready": False, "engine": None, "reason": reason}
        speech = output = disabled
        if user and not hardware and voice_ctrl.state != "mic_off" and not voice_ctrl.manual_locked:
            stopped = recovery["native_stop"]["latched"] if recovery else _comp_is_stopped()
            if not stopped:
                try:
                    speech = readiness(cancelled=superseded)
                    output = output_readiness(cancelled=superseded)
                    if superseded(final=True):
                        raise InterruptedError()
                    # A manual native shortcut is an in-memory comparison, never dictation.
                    speech["shortcut_generation"] = f"{ticket[0]}.{session}.{ticket[1]}"
                    if speech["ready"]:
                        speech["generation"] = speech["shortcut_generation"]
                except InterruptedError:
                    speech = output = disabled
        return {
            "ok": True,
            "mode": "live",
            "dbos": photo_workflow.HAS_DBOS and use_dbos,
            "handsfree_level": HANDSFREE_LEVEL,
            "voice_ready": speech["ready"],
            "speech_input": speech,
            "speech_output": output,
            "audio_ready": True,
            **recovery,
        }

    @app.get("/api/snapshot")
    def snapshot(request: Request):
        ts = _readable_tasks(request)
        m = open_membrane()
        try:
            gen = getattr(request.state, "task_profile_gen", None)
            if gen is not None:
                _bind_anchor(m, (gen, None), write=False)
                with _f17_gates.bound_profile(gen):
                    stop_gen_before = _f17_gates.stop_gen
                    in_flight_before = _in_flight_stops() > 0 or _hardware_stop()
            else:
                stop_gen_before = _f17_gates.stop_gen
                in_flight_before = _in_flight_stops() > 0 or _hardware_stop()
            cs = dict(m.control_state())
            in_flight_after = _in_flight_stops() > 0 or _hardware_stop()
            stop_gen_after = _f17_gates.stop_gen
            if in_flight_before or in_flight_after:
                cs["stop_latched"] = True
                stop_generation = stop_gen_after
            elif stop_gen_after != stop_gen_before:
                cs = dict(m.control_state())
                if _in_flight_stops() > 0 or _hardware_stop():
                    cs["stop_latched"] = True
                stop_generation = _f17_gates.stop_gen
            else:
                stop_generation = stop_gen_before
            return {
                "ok": True,
                "core_id": _core_id,
                "profile_generation": gen,
                "stop_generation": stop_generation,
                "tasks": ts.list_tasks(),
                "tiles": ts.list_tiles(),
                "roles": ts.roles.list_roles(),
                "presenter": ts.roles.get_presenter(),
                "presenters": list(PRESENTERS),
                "modes": list(MODES),
                "biological_state": m.biological_state(),
                "control_state": cs,
                "rank": m.rank()["rank"],
                "active_intent": m.active_intent() if gen is not None else None,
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
                from scaffold.gateway.local_llm_fallback import is_gpu_lease_active
                yield f"data: {json.dumps({'type': 'ready', 'core_id': _core_id, 'gpu_lease_active': is_gpu_lease_active()})}\n\n"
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
    def list_tasks(request: Request):
        ts = _readable_tasks(request)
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
    def get_task(task_id: str, request: Request):
        ts = _readable_tasks(request)
        try:
            return {"task": ts.get_task(task_id)}
        except KeyError:
            raise HTTPException(status_code=404, detail="Task not found.") from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            ts.close()

    from contextlib import contextmanager
    from scaffold.coordinator.f17_http import guard_mutating as _guard_photo, read_json as _photo_json

    def _photo_ticket(request: Request):
        _guard_photo(request, f17_ctx)
        return _f17_gates.action_snapshot(_f17_active_profile_id)[0]

    @contextmanager
    def _photo_store(request: Request, ticket, task_id: str, *actions: str):
        """Check all effects before staging files. Leave the action lock free for STOP during I/O."""
        _guard_photo(request, f17_ctx)
        m = open_membrane()
        try:
            for action in actions:
                dec = _firewall_check(
                    m, actor=request.state.actor, tool_id=action, effect_kind="local_write",
                    targets=[str(state_root / "tasks" / task_id / action), str(state_root / "artifacts")],
                    risk_tier=1, data_class="P0", preview_plain="Save a private photo edit or run a local tile.",
                    metadata={"task_id": task_id},
                )
                if dec.verdict != "ALLOW":
                    raise HTTPException(status_code=403, detail="The complete photo action needs approval.")
        finally:
            m.close()
        with _f17_gates.bound_action(*ticket):
            pass
        ts = open_tasks()
        try:
            yield ts
        finally:
            ts.close()

    def _editable_photo(ts, task_id: str):
        rec = ts.get_task(task_id)
        if rec.get("kind") not in ("photo", "batch") or ts.is_revoked(rec):
            raise HTTPException(status_code=403, detail="Choose an authorized photo task.")

    @app.patch("/api/tasks/{task_id}")
    async def patch_task(task_id: str, request: Request):
        ticket = _photo_ticket(request)
        body = await _photo_json(request, max_bytes=16_384, allowed=("mode", "params", "role_id", "goal", "expected_rev"))
        def patch_photo():
            with _photo_store(request, ticket, task_id, "tasks.patch") as ts, _f17_gates.bound_action(*ticket):
                _editable_photo(ts, task_id)
                rec = ts.update_task(
                    task_id,
                    mode=body.get("mode"),
                    params=body.get("params"),
                    role_id=body.get("role_id"),
                    goal=body.get("goal"),
                    expected_rev=body.get("expected_rev"),
                )
                return rec

        try:
            rec = await asyncio.to_thread(patch_photo)
            hub.publish({"type": "task", "task": rec})
            return {"task": rec}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except Fenced as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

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
        if task_id.startswith("genie-"):
            gen, pid = _f17_gates.profile_snapshot(_f17_active_profile_id)
            if pid == "__guest__":
                raise HTTPException(403, "Guest sessions cannot cancel private jobs.")
            request.state.task_profile_gen = gen
            return {"task": app.state.intent_jobs.cancel(pid, task_id, gen, _f17_gates)}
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
        ticket = _photo_ticket(request)
        body = await _photo_json(request, max_bytes=16_384, allowed=("name", "editable", "expected_params"))
        def save_tile():
            with _photo_store(request, ticket, task_id, "tasks.save_tile") as ts, _f17_gates.bound_action(*ticket):
                _editable_photo(ts, task_id)
                tile = ts.create_tile_from_task(
                    task_id, body.get("name", "Photo tool"), body.get("editable"),
                    expected_params=body.get("expected_params"),
                )
                return tile

        try:
            tile = await asyncio.to_thread(save_tile)
            hub.publish({"type": "tile", "tile": tile})
            return {"tile": tile}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except Fenced as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/tiles")
    def list_tiles():
        ts = open_tasks()
        try:
            return {"tiles": ts.list_tiles()}
        finally:
            ts.close()

    @app.post("/api/tiles/{tile_id}/run")
    async def run_tile_on_files(tile_id: str, request: Request):
        from scaffold.coordinator.pillow_worker import MAX_INPUT_BYTES, validate_still

        ticket = _photo_ticket(request)
        body = await _photo_json(request, max_bytes=801 << 20, allowed=("files", "params", "goal"), required=("files",))
        files = body["files"]
        if not isinstance(files, list) or not 1 <= len(files) <= 200:
            raise HTTPException(status_code=400, detail="Supply 1–200 photos")
        durable = use_dbos and photo_workflow.HAS_DBOS

        def preflight_and_start():
            with _photo_store(request, ticket, tile_id, "tasks.start_batch") as ts:
                tile = ts.get_tile(tile_id)
                params = ts.tile_run_params(tile, body.get("params", {}))
            # No action lock during decode. Reject even a damaged last file before storing the first.
            decoded = []
            total = 0
            for f in files:
                if (not isinstance(f, dict) or not isinstance(f.get("data_b64"), str)
                        or not isinstance(f.get("name", "photo.png"), str) or set(f) - {"name", "data_b64"}):
                    raise ValueError("Each photo requires a data_b64 string")
                if len(f["data_b64"]) > 4 * ((MAX_INPUT_BYTES + 2) // 3):
                    raise ValueError("Input file exceeds 16 MiB limit")
                raw = base64.b64decode(f["data_b64"], validate=True)
                total += len(raw)
                if total > 600 * 1024 * 1024:
                    raise ValueError("Photo batch exceeds 600 MiB limit")
                validate_still(raw, params)
                decoded.append((f.get("name", "photo.png"), raw))
            def commit_guard():
                _guard_photo(request, f17_ctx)
                return _f17_gates.bound_action(*ticket)

            with _photo_store(request, ticket, tile_id, "tasks.create", "tasks.add_file", "tasks.start_batch") as ts:
                rec = ts.prepare_tile_batch(tile, params, decoded, body.get("goal") or f"Tile: {tile['name']}",
                                            commit_guard=commit_guard)
                if durable:
                    photo_workflow.launch_prepared_batch(state_root, rec)
                return rec

        try:
            prepared = await asyncio.to_thread(preflight_and_start)
            if not durable:
                await asyncio.to_thread(photo_workflow.run_batch_sync, str(state_root), prepared["id"])
            ts = open_tasks()
            try:
                with _f17_gates.bound_action(*ticket):
                    return {"workflow_id": prepared["run"]["workflow_id"], "task": ts.get_task(prepared["id"])}
            finally:
                ts.close()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except Fenced as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/roles")
    def list_roles(pack: str | None = None):
        ts = open_tasks()
        try:
            if pack is not None and pack not in (*PACKS, "custom", "all"):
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
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="Expected a role pack object")
        pack = body.get("pack", "guild")
        if pack == "professions":
            if _is_stop_latched():
                raise HTTPException(status_code=423, detail="STOP is latched")
            if _is_guest_active():
                raise HTTPException(status_code=403, detail="Guest session")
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

    @app.post("/api/harmonia/proposals/{proposal_id}/confirm")
    async def confirm_harmonia_proposal(proposal_id: str, request: Request):
        _require_user_actor(request, "M3: HIVE cannot confirm awaiting proposals")
        body = await _read_json_dict(request, max_bytes=16_384)
        read_back = body.get("read_back_confirmed") is True
        m = open_membrane()
        try:
            res = m.confirm_proposal(proposal_id, actor="user", read_back_confirmed=read_back)
            hub.publish({"type": "proposal_confirmed", "id": proposal_id, "decision": res["decision"]})
            return {"ok": True, **res}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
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

    def _check_private_control(request, ticket):
        _require_user_actor(request, "Only a local user can change private controls.")
        with _f17_gates.bound_action(*ticket):
            if _is_guest_active():
                raise HTTPException(403, "Guest sessions cannot change private controls.")
            request.state.voice_profile_gen = ticket[0]

    def _bind_anchor(m, ticket, *, write):
        """Scope only the intent and wind-down data. STOP remains system-wide."""
        def current():
            if _hardware_stop():
                raise HTTPException(423, "Hardware STOP is latched.")
            with _f17_gates.bound_action(*ticket):
                pass

        if write:
            if _comp_is_stopped():
                raise HTTPException(423, "STOP is latched.")
            current()
        generation, profile = _f17_gates.profile_snapshot(_f17_active_profile_id)
        if generation != ticket[0]:
            raise HTTPException(409, "The active profile changed.")
        m.for_intents(profile, current if write else None)

    def _session_request(request):
        _require_user_actor(request, "Only a local user can access session notes.")
        return _voice_ticket(request)

    def _check_session_review(body, ticket):
        # Bind a displayed confirmation to the session in which it was prepared.
        # Older callers still have the mandatory request and commit guards.
        for key, expected, code in zip(("profile_generation", "stop_generation"), ticket, (409, 423)):
            if key in body and (type(body[key]) is not int or body[key] != expected):
                raise HTTPException(code, "The session changed. Review your request again.")

    async def _change_anchor(request, ticket, operation):
        request.state.anchor_ticket = ticket

        def apply():
            with closing(open_membrane()) as m:
                _bind_anchor(m, ticket, write=True)
                return operation(m)

        result = await asyncio.to_thread(apply)
        hub.publish({"type": "intent"})  # Subscribers fetch their own scoped snapshot.
        return result

    @app.post("/api/harmonia/override")
    async def harmonia_override(request: Request):
        actor = getattr(request.state, "actor", "hive")
        ticket = _profile_ticket()
        body = await request.json()
        kind = body.get("kind") if isinstance(body, dict) else None
        if kind in ("manual_mode", "auto_mode", "go_quiet", "speak_again", "wind_down"):
            _check_private_control(request, ticket)
        if kind == "wind_down":
            return await _change_anchor(request, ticket, lambda m: m.override("wind_down", actor=actor))
        is_stop = isinstance(body, dict) and body.get("kind") == "stop"
        if is_stop:
            if actor != "user":
                raise HTTPException(status_code=403, detail="M3: HIVE cannot invoke user stop override")
            _native_stop.begin(_native_stop.marker_for(state_root))  # first: no lock, no drive
            with _stop_health_lock:
                _stop_pending_state["in_flight_stops"] = int(_stop_pending_state["in_flight_stops"]) + 1
            _stop_dec = False
            try:
                with _stop_transition_lock:
                    _f17_gates.close_motion("harmonia_stop")  # F17 B17: before override, which can raise
                    this_stop_gen = _f17_gates.stop_gen
                    sup_gen, sup_unk, sup_rev, sup_id, meta_errs = _begin_non_global_stop_meta()
                    pending_gen, marker_err = _mark_stop_pending(
                        "harmonia_stop",
                        generation_floor=sup_gen,
                        superseded_generation=sup_gen,
                        sup_rev=sup_rev,
                        supersede_active_grant=sup_unk,
                        sup_id=sup_id,
                        is_stop=True,
                    )
                    stage_errors: list[str] = []
                    res: dict[str, Any] = {"ok": False, "override": "stop", "stopped": False}
                    try:
                        voice_ctrl.barge_in_stop()
                    except Exception as exc:
                        stage_errors.append(f"voice_stop: {type(exc).__name__}: {exc}")
                    try:
                        m = open_membrane()
                        try:
                            res = m.override(body.get("kind", ""), body.get("provenance_id"), rule_id=body.get("rule_id"), actor=actor)
                        finally:
                            try:
                                m.close()
                            except Exception as close_exc:
                                stage_errors.append(f"membrane_close: {type(close_exc).__name__}: {close_exc}")
                    except Exception as exc:
                        stage_errors.append(f"membrane_stop: {type(exc).__name__}: {exc}")
                    latched = bool(res.get("stop_latched")) or _is_membrane_latched_safe()
                    if not latched:
                        stage_errors.append("membrane: stop latch not confirmed")
                    # M4: Stop halts active running batches immediately; never skip shutdown stages on any membrane failure.
                    stages = _complete_stop_stages("harmonia_stop", pause_tasks=True)
                    sh_errs = list(dict.fromkeys([*meta_errs, *([marker_err] if marker_err else [])]))
                    s_map = {
                        "membrane": stage_errors,
                        "stop_health": sh_errs,
                        **stages["stage_errors_map"],
                    }
                    incomplete, all_errors = _merge_stop_health(
                        executed_stages={"membrane", "pause_tasks", "sensors", "vault_lock", "phone_stop", "stop_health"},
                        stage_errors=s_map,
                        stop_latched=latched,
                        pending_gen=pending_gen,
                        sup_rev=sup_rev,
                        generation_floor=sup_gen,
                        superseded_generation=sup_gen,
                        supersede_active_grant=sup_unk,
                        sup_id=sup_id,
                    )
                    with _stop_health_lock:
                        _stop_pending_state["stop_epoch"] = int(_stop_pending_state["stop_epoch"]) + 1
                        _stop_pending_state["in_flight_stops"] = max(0, int(_stop_pending_state["in_flight_stops"]) - 1)
                        _stop_dec = True
            finally:
                if not _stop_dec:
                    with _stop_health_lock:
                        _stop_pending_state["stop_epoch"] = int(_stop_pending_state["stop_epoch"]) + 1
                        _stop_pending_state["in_flight_stops"] = max(0, int(_stop_pending_state["in_flight_stops"]) - 1)
            res = {
                **res,
                "ok": not incomplete,
                "core_id": _core_id,
                "incomplete": incomplete,
                "errors": all_errors,
                "stop_generation": this_stop_gen,
                "paused_tasks": stages["paused_tasks"],
                "sensors": stages["sensors"],
                "phone_stop": {**stages["phone_stop"], "incomplete": incomplete, "errors": all_errors},
            }
            _publish_stop(incomplete, stop_generation=this_stop_gen)
            # Events reach every page: no task names. A guest never sees the private person's tasks either.
            hub.publish({"type": "override", "core_id": _core_id, "stop_generation": this_stop_gen, "result": {k: v for k, v in res.items() if k not in ("paused_tasks", "errors", "phone_stop")}})
            if _is_guest_active():
                res = _guest_stop(incomplete, stop_generation=this_stop_gen)
            if incomplete:
                return JSONResponse(
                    status_code=503,
                    content={**res, "error_code": "incomplete_stop", "detail": "Harmonia STOP shutdown was incomplete"},
                    headers={"Cache-Control": "no-store"},
                )
            return res
        if kind == "go_quiet":
            voice_ctrl.speech_enabled = False
            voice_ctrl.barge_in_stop()
        m = open_membrane()
        try:
            res = m.override(body.get("kind", ""), body.get("provenance_id"), rule_id=body.get("rule_id"), actor=actor)
            if body.get("kind") in ("manual_mode", "auto_mode"):
                voice_ctrl.set_manual_lock(bool(res["manual_lock"]))
            if kind == "speak_again":
                voice_ctrl.speech_enabled = True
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
        ticket = _profile_ticket()
        body = await request.json()
        if isinstance(body, dict) and body.get("manual_lock") is not None:
            _check_private_control(request, ticket)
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
            if body.get("manual_lock") is not None:
                voice_ctrl.set_manual_lock(bool(bio["manual_lock"]))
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
        ticket = _session_request(request)
        body = await _read_json_dict(request, max_bytes=16_384)
        _check_session_review(body, ticket)
        if not all(isinstance(body.get(k, ""), str) for k in ("intent", "done_when")):
            raise HTTPException(400, "Use text for the intent and completion condition.")
        try:
            anchor = await _change_anchor(request, ticket, lambda m: m.start_intent(
                body.get("intent", ""), body.get("done_when", ""), actor="user"))
            return {"intent": anchor}
        except (PermissionError, ValueError) as exc:
            raise HTTPException(400, "The session intent could not be saved.") from exc

    @app.post("/api/harmonia/intent/close")
    async def harmonia_intent_close(request: Request):
        ticket = _session_request(request)
        body = await _read_json_dict(request, max_bytes=16_384)
        _check_session_review(body, ticket)
        if (type(body.get("id")) is not int or not 0 < body["id"] < 2**63
                or not isinstance(body.get("outcome", "done"), str)):
            raise HTTPException(400, "Use a valid session identifier and outcome.")
        try:
            rec = await _change_anchor(request, ticket, lambda m: m.close_intent(
                body["id"], body.get("outcome", "done"), actor="user"))
            return {"intent": rec}
        except KeyError as exc:
            raise HTTPException(404, "Unknown session intent.") from exc
        except (PermissionError, ValueError) as exc:
            raise HTTPException(400, "The session intent could not be closed.") from exc

    def _run_phone_stop_hooks() -> dict[str, Any]:
        stopped_total = 0
        errors: list[str] = []
        for _hook in list(_phone_stop_hooks):
            try:
                out = _hook()
                if isinstance(out, dict):
                    stopped_total += int(out.get("stopped", 0) or 0)
                    errors.extend(str(e) for e in (out.get("errors") or []))
                else:
                    stopped_total += int(out or 0)
            except Exception as exc:
                errors.append(f"{type(exc).__name__}: {exc}")
        return {"stopped_tasks_count": stopped_total, "incomplete": bool(errors), "errors": errors}

    def _publish_stop(incomplete: bool, *, stop_generation: int | None = None) -> None:
        """Every open page hears that STOP happened, never which private tasks it paused."""
        try:
            sg = _f17_gates.stop_gen if stop_generation is None else stop_generation
            hub.publish({"type": "stop", "core_id": _core_id, "stop_generation": sg, "result": {"ok": not incomplete, "stopped": True, "override": "stop"}})
        except Exception:
            pass

    def _guest_stop(incomplete: bool, *, stop_generation: int | None = None):
        """A guest may stop everything, but learns nothing about the private person's work."""
        sg = _f17_gates.stop_gen if stop_generation is None else stop_generation
        out = {"ok": not incomplete, "stopped": True, "override": "stop", "model_calls": 0, "core_id": _core_id, "stop_generation": sg}
        if not incomplete:
            return out
        return JSONResponse(status_code=503, content={**out, "incomplete": True, "error_code": "incomplete_stop",
                                                      "detail": "STOP shutdown was incomplete"},
                            headers={"Cache-Control": "no-store"})

    from scaffold.local_models.desk import from_environment as _local_models
    local_models = _local_models()   # Troll OS on a real PC: its own model service. None elsewhere: LM Studio, as before

    def _release_local_models(start_stop_epoch: int) -> None:
        """STOP was cleared, so the model service may work again. If that fails it stays off, which is safe."""
        if local_models and _current_stop_epoch() == start_stop_epoch:
            try:
                local_models.clear()
                if _in_flight_stops() > 0 or _current_stop_epoch() != start_stop_epoch:   # a newer STOP met this on the way
                    local_models.stop()
            except Exception as exc:  # noqa: BLE001
                logging.getLogger(__name__).warning("model service still stopped: %s", type(exc).__name__)

    def _complete_stop_stages(reason: str, *, pause_tasks: bool = True, still_working: bool = False, new: bool = True) -> dict[str, Any]:
        # Every STOP comes through here: what runs outside this process ends too. A STOP it did not confirm is incomplete.
        unconfirmed = _native_stop.tell_system(_native_stop.marker_for(state_root)) if new else None
        pause_errs: list[str] = [unconfirmed] if unconfirmed else []
        if local_models:   # first: an answer ends at once and the graphics card is free
            try:
                local_models.stop()
            except Exception as exc:
                pause_errs.append(f"local_models: {type(exc).__name__}: {exc}")
        sensor_errs: list[str] = []
        vault_errs: list[str] = []
        paused: list[str] = []
        if pause_tasks:
            try:
                ts = open_tasks()
                try:
                    try:
                        _cancel_creator_jobs(ts)
                    except Exception as exc:
                        pause_errs.append(f"cancel_creator_jobs: {type(exc).__name__}: {exc}")
                    for t in ts.list_tasks():
                        if (t.get("run") or {}).get("state") == "running":
                            tid = str(t.get("id") or "")
                            try:
                                ts.pause_batch(tid)
                                paused.append(tid)
                            except Exception as exc:
                                pause_errs.append(f"pause_task[{tid}]: {type(exc).__name__}: {exc}")
                finally:
                    try:
                        ts.close()
                    except Exception as close_exc:
                        pause_errs.append(f"tasks_close: {type(close_exc).__name__}: {close_exc}")
            except Exception as exc:
                pause_errs.append(f"pause_tasks: {type(exc).__name__}: {exc}")
        sensor_res = _kill_sensors_safe(reason)
        if not isinstance(sensor_res, dict) or sensor_res.get("killed") is not True or sensor_res.get("error"):
            err_msg = sensor_res.get("error") if isinstance(sensor_res, dict) else "invalid sensor response"
            sensor_errs.append(f"sensors: {err_msg or 'sensor kill failed'}")
        vault_errs.extend(_lock_f13_vaults_safe(reason))
        phone_stop_res = _run_phone_stop_hooks()
        phone_errs = [str(e) for e in (phone_stop_res.get("errors") or [])]
        stage_map = {
            "pause_tasks": pause_errs,
            "sensors": sensor_errs,
            "vault_lock": vault_errs,
            "phone_stop": phone_errs,
        }
        all_errors = [*pause_errs, *sensor_errs, *vault_errs, *phone_errs]
        incomplete = bool(all_errors)
        if new:
            mark = _native_stop.marker_for(state_root)
            _native_stop.finish(mark, confirmed=not unconfirmed,
                                ended=not still_working and all_errors == ([unconfirmed] if unconfirmed else []))
            _record_own_stop_marker(mark)
        return {
            "paused_tasks": paused,
            "sensors": sensor_res,
            "phone_stop": {**phone_stop_res, "incomplete": incomplete, "errors": all_errors},
            "stage_errors_map": stage_map,
            "incomplete": incomplete,
            "errors": all_errors,
        }

    def _execute_global_stop(new: bool = True) -> dict[str, Any]:
        if new:
            _native_stop.begin(_native_stop.marker_for(state_root))  # first: no lock, no drive
        with _stop_health_lock:
            _stop_pending_state["in_flight_stops"] = int(_stop_pending_state["in_flight_stops"]) + 1
        _stop_dec = False
        try:
            with _stop_transition_lock:
                _f17_gates.close_motion("global_stop")  # F17 B17: before _do_stop, which can raise
                this_stop_gen = _f17_gates.stop_gen
                with _stop_health_lock:
                    meta = _read_durable_stop_meta_locked(include_sm=True)
                carried_drains = list(meta["drains"])
                floor_unknown = bool(meta["pending_err"] or meta["health_err"])
                superseded_gen = max(meta["superseded_generation"], meta["generation_floor"], meta["sm_gen"])
                sup_unk = bool(meta["supersede_active_grant"] or floor_unknown or meta["sm_err"])
                observed_sup_ids = _dedupe_sup_ids(meta["active_sup_ids"]) if not floor_unknown else []
                sm_gen_unknown = bool(meta["sm_err"])
                if floor_unknown or sm_gen_unknown or (meta["supersede_active_grant"] and int(meta["sup_rev"]) == 0):
                    pre_sup_rev = 0
                elif sup_unk:
                    pre_sup_rev = max(int(meta["sup_rev"]), 2 * superseded_gen + 1)
                else:
                    pre_sup_rev = int(meta["sup_rev"])
                pre_sup_id = secrets.token_hex(8) if (pre_sup_rev == 0 and sup_unk) else ""
                entry_token = secrets.token_hex(8) if not floor_unknown else ""
                pre_acks = _dedupe_sup_ids(observed_sup_ids, [pre_sup_id] if pre_sup_id else []) if not floor_unknown else None
                pending_gen, marker_err = _mark_stop_pending(
                    "global_stop",
                    unresolved_drains=carried_drains,
                    drain_rev=int(meta["drain_rev"]),
                    sup_rev=pre_sup_rev,
                    generation_floor=superseded_gen,
                    superseded_generation=superseded_gen,
                    supersede_active_grant=sup_unk,
                    entering_generation_min=(
                        superseded_gen + 1
                        if (not floor_unknown and not meta["sm_err"] and superseded_gen + 1 < _MAX_SM_GEN)
                        else None
                    ),
                    sup_id=pre_sup_id,
                    acks_sup_ids=pre_acks,
                    entry_token=entry_token,
                    is_stop=True,
                )
                next_unresolved: list[dict[str, str]] = list(carried_drains)
                mem_errs: list[str] = []
                pause_errs: list[str] = []
                sm_errs: list[str] = []
                res: dict[str, Any] = {"ok": False, "override": "stop", "stopped": False}
                sm_res: dict[str, Any] | None = None
                do_stop_failed = False
                try:
                    res = _do_stop(open_membrane, open_tasks, hub, voice_ctrl=voice_ctrl, stop_generation=this_stop_gen, core_id=_core_id)
                    mem_errs.extend(str(e) for e in (res.get("membrane_errors") or []))
                    pause_errs.extend(str(e) for e in (res.get("pause_errors") or []))
                except Exception as exc:
                    do_stop_failed = True
                    mem_errs.append(f"do_stop: {type(exc).__name__}: {exc}")
                    try:
                        m_fb = open_membrane()
                        try:
                            res = {**res, **m_fb.override("stop", actor="user")}
                        finally:
                            try:
                                m_fb.close()
                            except Exception as close_exc:
                                mem_errs.append(f"membrane_close: {type(close_exc).__name__}: {close_exc}")
                    except Exception as fb_exc:
                        mem_errs.append(f"latch_stop: {type(fb_exc).__name__}: {fb_exc}")
                if not res.get("stop_latched"):
                    try:
                        m_chk = open_membrane()
                        try:
                            if m_chk.control_state().get("stop_latched"):
                                res["stop_latched"] = True
                        finally:
                            try:
                                m_chk.close()
                            except Exception:
                                pass
                    except Exception:
                        pass
                if not res.get("stop_latched"):
                    mem_errs.append("membrane: stop latch not confirmed")
                if floor_unknown:
                    sm_errs.append("safe_mode: cannot determine generation floor while stop_health/stop_pending is unreadable")
                else:
                    sm = _get_v4_safe_mode()
                    try:
                        sm_res = sm.enter_safe_mode(
                            reason="user_stop",
                            actor="user",
                            carry_unresolved=carried_drains,
                            min_generation=superseded_gen,
                            drain_rev_floor=int(meta["drain_rev"]),
                            entry_token=(entry_token or None),
                            acks_sup_ids=(pre_acks or None),
                        )
                        if not isinstance(sm_res, dict):
                            sm_errs.append("safe_mode: invalid safe_mode response")
                        else:
                            if sm_res.get("active") is not True:
                                sm_errs.append("safe_mode: safe mode did not activate")
                            if sm_res.get("night_jobs_paused") is not True:
                                sm_errs.append("safe_mode: night jobs not paused")
                            drain_errs = sm_res.get("drain_errors")
                            if not _validate_drain_list(drain_errs):
                                sm_errs.append(f"safe_mode_drain: invalid drain_errors ({drain_errs!r})")
                            else:
                                next_unresolved = _normalize_drain_items(drain_errs)
                                for de in drain_errs:
                                    sm_errs.append(f"safe_mode_drain[{de['lease_id']}]: {de['error']}")
                            if sm_res.get("error"):
                                sm_errs.append(f"safe_mode: {sm_res['error']}")
                            if "errors" in sm_res and sm_res["errors"] is not None:
                                se_val = sm_res["errors"]
                                if not isinstance(se_val, list):
                                    sm_errs.append(f"safe_mode: {se_val}")
                                else:
                                    for se in se_val:
                                        sm_errs.append(f"safe_mode: {se}")
                    except Exception as exc:
                        sm_errs.append(f"safe_mode: {type(exc).__name__}: {exc}")
                        try:
                            unpersisted = sm.unresolved_drain_errors()
                        except Exception:
                            unpersisted = []
                        next_unresolved = _normalize_drain_items([*carried_drains, *unpersisted])
                        for de in next_unresolved:
                            sm_errs.append(f"safe_mode_drain[{de['lease_id']}]: {de['error']}")
                stages = _complete_stop_stages("global_stop", pause_tasks=do_stop_failed, still_working=bool(pause_errs), new=new)
                sh_errs = list(dict.fromkeys([*meta["errs"], *([marker_err] if marker_err else [])]))
                s_map = {
                    "membrane": mem_errs,
                    "pause_tasks": [*pause_errs, *stages["stage_errors_map"]["pause_tasks"]],
                    "safe_mode": sm_errs,
                    "sensors": stages["stage_errors_map"]["sensors"],
                    "vault_lock": stages["stage_errors_map"]["vault_lock"],
                    "phone_stop": stages["stage_errors_map"]["phone_stop"],
                    "stop_health": sh_errs,
                }
                latched = bool(res.get("stop_latched"))
                drains_authoritative = (
                    isinstance(sm_res, dict)
                    and _validate_drain_list(sm_res.get("drain_errors"))
                    and not floor_unknown
                    and not meta["errs"]
                )
                sm_entered_fresh = (
                    drains_authoritative
                    and sm_res.get("active") is True
                    and sm_res.get("night_jobs_paused") is True
                    and not sm_res.get("error")
                    and type(sm_res.get("generation")) is int
                    and int(sm_res["generation"]) > superseded_gen
                )
                if sm_entered_fresh:
                    new_gen = int(sm_res["generation"])
                    out_sup = max(superseded_gen, new_gen - 1)
                    new_floor = max(out_sup, new_gen)
                    post_sup_rev = max(int(meta["sup_rev"]), 2 * new_gen)
                else:
                    out_sup = superseded_gen
                    new_floor = max(superseded_gen, int(sm_res.get("generation") or 0)) if isinstance(sm_res, dict) and type(sm_res.get("generation")) is int else superseded_gen
                    post_sup_rev = pre_sup_rev
                if drains_authoritative and type(sm_res.get("generation")) is int and int(sm_res["generation"]) > 0:
                    next_drain_rev = int(sm_res["generation"])
                else:
                    next_drain_rev = int(meta["drain_rev"])
                incomplete, all_errors = _merge_stop_health(
                    executed_stages={"membrane", "pause_tasks", "safe_mode", "sensors", "vault_lock", "phone_stop", "stop_health"},
                    stage_errors=s_map,
                    stop_latched=latched,
                    pending_gen=pending_gen,
                    unresolved_drains=next_unresolved,
                    drain_rev=next_drain_rev,
                    sup_rev=post_sup_rev,
                    unresolved_drains_authoritative=drains_authoritative,
                    generation_floor=new_floor,
                    superseded_generation=out_sup,
                    supersede_active_grant=(sup_unk and not sm_entered_fresh),
                    clear_supersede_active_grant=sm_entered_fresh,
                    sup_id=("" if sm_entered_fresh else pre_sup_id),
                    acks_sup_ids=(_dedupe_sup_ids(observed_sup_ids, [pre_sup_id] if pre_sup_id else []) if sm_entered_fresh else None),
                )
                with _stop_health_lock:
                    _stop_pending_state["stop_epoch"] = int(_stop_pending_state["stop_epoch"]) + 1
                    _stop_pending_state["in_flight_stops"] = max(0, int(_stop_pending_state["in_flight_stops"]) - 1)
                    _stop_dec = True
                merged_paused = list(dict.fromkeys([*(res.get("paused_tasks") or []), *stages["paused_tasks"]]))
                return {
                    **res,
                    "ok": not incomplete,
                    "core_id": _core_id,
                    "stop_latched": latched,
                    "stop_generation": this_stop_gen,
                    "incomplete": incomplete,
                    "errors": all_errors,
                    "paused_tasks": merged_paused,
                    "safe_mode": sm_res,
                    "sensors": stages["sensors"],
                    "phone_stop": {**stages["phone_stop"], "incomplete": incomplete, "errors": all_errors},
                }
        finally:
            if not _stop_dec:
                with _stop_health_lock:
                    _stop_pending_state["stop_epoch"] = int(_stop_pending_state["stop_epoch"]) + 1
                    _stop_pending_state["in_flight_stops"] = max(0, int(_stop_pending_state["in_flight_stops"]) - 1)

    @app.post("/api/stop")
    async def immediate_stop(request: Request):
        """M4: Immediate user stop without any model in the path."""
        actor = getattr(request.state, "actor", "hive")
        if actor != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot invoke user stop endpoint")
        request.state.voice_profile_gen = _f17_gates.profile_gen
        out = _execute_global_stop()
        if _is_guest_active():
            return _guest_stop(bool(out.get("incomplete")), stop_generation=out.get("stop_generation"))
        if out.get("incomplete"):
            latched = bool(out.get("stop_latched"))
            detail = "Global STOP latched but shutdown was incomplete" if latched else "Global STOP failed to latch and shutdown was incomplete"
            return JSONResponse(
                status_code=503,
                content={**out, "stop_latched": latched, "error_code": "incomplete_stop", "detail": detail},
                headers={"Cache-Control": "no-store"},
            )
        return out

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
            inv = _get_v4_provenance_deps().invalidate_for_forgotten(key.strip(), project_id=project_id, reason=reason)
            return {"ok": True, **res, "hits": len(post_hits), "invalidated_derived": inv}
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
            # Non-blocking V4 B1 episode logging for real document edits.
            try:
                ep_logger = _get_v4_episodes()
                ep_logger.log(
                    task_id=f"docs:{ws_id}",
                    capability_id=f"docs.{action}",
                    outcome="edit" if action != "undo" else "undo",
                    edit_diff=json.dumps({"claim_id": body.get("claim_id"), "action": action})[:512],
                )
            except Exception:  # noqa: BLE001 - never block user doc edits on optional telemetry
                pass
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
        from scaffold.coordinator.f17_http import guard_user, read_json
        guard_user(request, f17_ctx, private=True)
        ticket = hosted.ticket()
        motion = _f17_gates.motion_ticket()
        generation, _ = _f17_gates.profile_snapshot(_f17_active_profile_id)
        body = await read_json(request, max_bytes=512, allowed=("enabled",), required=("enabled",))
        if type(body["enabled"]) is not bool:
            raise HTTPException(400, detail="enabled must be a boolean")

        def validate():
            if body["enabled"]:
                with _f17_gates.bound_profile(generation):
                    return
            # Profile changes and Stop both advance the motion generation. This check
            # also runs inside the SQLite transaction. Do not take the profile lock there.
            if not _f17_gates.motion_current(motion):
                raise HTTPException(409, detail="The session changed.")

        cs = await asyncio.to_thread(hosted.change, body["enabled"], ticket, validate)
        return {"ok": True, "offline_switch": cs["offline_switch"], "control_state": cs}

    @app.post("/api/system/graceful-exit")
    async def system_graceful_exit(request: Request):
        ticket = _session_request(request)
        request.state.anchor_ticket = ticket
        body = await _read_json_dict(request, max_bytes=16_384)
        confirm_t2 = body.get("confirm_t2") is True
        readback_phrase = body.get("readback_phrase")
        if not confirm_t2 or not isinstance(readback_phrase, str) or readback_phrase.strip().lower() != "export my data":
            raise HTTPException(403, "Confirm the export of all local profiles and notes with the exact phrase.")
        _check_session_review(body, ticket)
        if await asyncio.to_thread(_comp_is_stopped):
            raise HTTPException(423, "STOP is latched.")
        # This is a whole-vault plaintext backup. A local profile is not identity authentication.
        profile = _get_stage6_profiles().active_profile() or {}
        with _f17_gates.bound_action(*ticket):
            if _is_guest_active() or profile.get("kind") != "adult":
                raise HTTPException(403, "Only an active adult profile can export the entire vault.")
        m = open_membrane()
        ts = open_tasks()
        try:
            export_dir = state_root / "exports" / f"exit-{secrets.token_hex(6)}"
            opt_kw: dict[str, Any] = {}
            for kw_name, p in (
                ("v4_episodes_db", state_root / "v4_episodes.sqlite"),
                ("v4_trust_db", state_root / "v4_trust.sqlite"),
                ("v4_ledger_db", state_root / "v4_usage_ledger.sqlite"),
                ("stage6_profiles_dir", state_root / "stage6_profiles"),
                ("stage6_covers_dir", state_root / "stage6_covers"),
                ("stage6_planning_dir", state_root / "stage6_planning"),
                ("config_dir", Path(__file__).resolve().parents[1] / "config"),
            ):
                if p.exists():
                    opt_kw[kw_name] = p
            res = graceful_exit_export(
                export_dir,
                membrane=m,
                confirm_t2=confirm_t2,
                readback_phrase=readback_phrase,
                hive_store=ts.store,
                profiles_passphrase=passphrase,
                **opt_kw,
            )
            hub.publish({"type": "export", "result": {"exported_ts": res["exported_ts"]}})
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

    def _stop_review(approval):
        epochs = ("profile_generation", "stop_generation", "control_generation")
        if (not isinstance(approval, dict)
                or set(approval) != {*epochs, "input_modality", "hardware_stamp"}
                or any(type(approval[k]) is not int or approval[k] < 0 for k in epochs)
                or approval["input_modality"] not in ("keyboard", "pointer")
                or (approval["hardware_stamp"] is not None and
                    (not isinstance(approval["hardware_stamp"], str) or len(approval["hardware_stamp"]) > 128))):
            raise HTTPException(400, "Invalid native Stop review.")
        return approval["profile_generation"], approval["stop_generation"]

    @app.post("/api/system/clear-stop")
    async def system_clear_stop(request: Request):
        actor = getattr(request.state, "actor", "hive")
        if actor != "user":
            raise HTTPException(status_code=403, detail="M3: HIVE cannot clear user stop latch")
        if _in_flight_stops() > 0:
            return JSONResponse(
                status_code=409,
                content={"ok": False, "error_code": "stop_intervened", "detail": "A STOP request is currently in progress; clear refused"},
                headers={"Cache-Control": "no-store"},
            )
        start_stop_epoch = _current_stop_epoch()
        start_stop_gen = _f17_gates.stop_gen
        from scaffold.coordinator.f17_http import read_json
        body = await read_json(request, allow_empty=True, any_keys=True, max_bytes=65_536)
        pm = _get_stage6_profiles()
        with _stage6_lock:
            if pm.guest_active or (pm.active_profile() or {}).get("kind") != "adult":
                raise HTTPException(403, "An active adult user profile is required.")
        if (_hardware_stop() or os.environ.get("HEXGENIE_STOP_SERVICE")) and "native_review" not in body:
            raise HTTPException(423, "Review hardware STOP in the native dialog.")
        if "native_review" in body:
            from scaffold.coordinator import native_stop

            approval = body["native_review"]
            epoch = _stop_review(approval)
            if set(body) != {"native_review"}:
                raise HTTPException(400, "Invalid native Stop review.")

            def check_epoch():
                with _f17_gates.bound_action(*epoch):
                    pass

            check_epoch()

            def exit_reviewed(*, actor):
                # Native review replaces only the approval. The durable STOP record is cleared by
                # the same steps as below. The lock is never held for the marker or the latch, so
                # a newer STOP still gets in first, and any error here latches STOP again.
                with _stop_transition_lock:
                    if _in_flight_stops() > 0 or _current_stop_epoch() != start_stop_epoch:
                        raise native_stop.StaleStop()
                    with _stop_health_lock:
                        meta = _read_durable_stop_meta_locked(include_sm=True)
                    if meta["has_os_err"] or meta["sm_is_os"]:
                        raise OSError("durable STOP state is unreadable")
                    corrupt = bool(meta["pending_err"] or meta["health_err"])
                    unk = bool(meta["supersede_active_grant"]) or corrupt
                    rev = 0 if corrupt else int(meta["sup_rev"])
                    floor, sup = int(meta["generation_floor"]), int(meta["superseded_generation"])
                    if meta["pending_err"]:
                        with _stop_health_lock:
                            _stop_pending_state["active"] = True
                            _stop_pending_state["gen"] = int(_stop_pending_state["gen"]) + 1
                            _stop_pending_state["reason"] = "clearing_stop"
                            clear_gen, err = int(_stop_pending_state["gen"]), None
                    else:
                        clear_gen, err = _mark_stop_pending(
                            "clearing_stop", unresolved_drains=list(meta["drains"]), drain_rev=int(meta["drain_rev"]),
                            sup_rev=rev, generation_floor=floor, superseded_generation=sup,
                            supersede_active_grant=unk,
                            sup_id=(meta["sup_id"] or secrets.token_hex(8)) if (rev == 0 and unk) else "",
                            acks_sup_ids=list(meta["acked_sup_ids"]) if (rev > 0 and not unk) else None,
                            is_stop=False,
                        )
                    if err:
                        raise OSError(err)
                    sm = _get_v4_safe_mode()
                    try:
                        out = sm.exit_safe_mode(
                            actor=actor, recover_corrupt=True, min_generation=floor, superseded_generation=sup,
                            clear_retries=False, force_recover_generation=corrupt,
                        )
                    except (ValueError, OverflowError, RecursionError) as exc:
                        raise OSError("safe mode could not be cleared") from exc
                    reset = bool(out.get("generation_exhausted_reset")) or floor >= _SM_GEN_RESET_THRESHOLD
                    new_floor = int(out.get("generation") or 0) if reset else max(floor, int(out.get("generation") or 0))
                    new_sup = new_floor if reset else max(sup, new_floor)
                    errs = _persist_clean_stop_health_keep_pending(
                        generation_floor=new_floor, superseded_generation=new_sup, reset_floors=reset)
                    if errs:
                        raise OSError(errs[0])
                    if reset and not meta["pending_err"]:
                        with _stop_health_lock:
                            _write_stop_pending_locked(
                                "clearing_stop", unresolved_drains=list(meta["drains"]), generation_floor=new_floor,
                                superseded_generation=new_sup, drain_rev=0, sup_rev=0, reset_floors=True,
                                replace_drains=True,
                            )
                    errs = _finalize_clear_stop_pending(clear_gen, start_stop_epoch)
                    if errs:
                        raise OSError(errs[0])
                    sm.clear_retry_drains()
                    return out

            def release_native_stop():
                # Opening databases, taking the marker lock and retiring the review all
                # happen off the event loop. No I/O runs under check_epoch's gate.
                check_epoch()
                latch = open_membrane()
                try:
                    return native_stop.release(native_stop.marker_for(state_root), approval, latch,
                                               SimpleNamespace(exit_safe_mode=exit_reviewed,
                                                               enter_safe_mode=_get_v4_safe_mode().enter_safe_mode),
                                               check_epoch, _stop_left_is_over)
                finally:
                    latch.close()

            try:
                cs, sm_res = await asyncio.to_thread(release_native_stop)
                check_epoch()
            except native_stop.StaleStop:
                raise HTTPException(409, "Stop changed. Review it again.") from None
            except PermissionError:
                raise HTTPException(403, "Only the user can release Stop.") from None
            except OSError:
                raise HTTPException(503, "The clear is not complete. Stop remains active.") from None
            await asyncio.to_thread(_release_local_models, start_stop_epoch)
            hub.publish({"type": "override", "kind": "clear_stop", "core_id": _core_id, "stop_generation": start_stop_gen, "control_state": cs})
            return {"ok": True, "core_id": _core_id, "stop_latched": cs["stop_latched"], "stop_generation": start_stop_gen, "control_state": cs, "safe_mode": sm_res}
        raw_grant = body.get("grant_envelope")
        if raw_grant is not None and not isinstance(raw_grant, dict):
            raise HTTPException(status_code=400, detail="grant_envelope must be an object")
        if _in_flight_stops() > 0 or _current_stop_epoch() != start_stop_epoch:
            return JSONResponse(
                status_code=409,
                content={"ok": False, "error_code": "stop_intervened", "detail": "A newer STOP arrived while clear-stop was in progress"},
                headers={"Cache-Control": "no-store"},
            )
        from scaffold.v4_governance.safe_mode import SafeModeAuthorizationError
        from scaffold.v4_governance.trust_ladder import StoreWriteRejected
        with _stop_transition_lock:
            if _in_flight_stops() > 0 or _current_stop_epoch() != start_stop_epoch or _f17_gates.stop_gen != start_stop_gen:
                return JSONResponse(
                    status_code=409,
                    content={"ok": False, "error_code": "stop_intervened", "detail": "A newer STOP arrived while clear-stop was in progress"},
                    headers={"Cache-Control": "no-store"},
                )
            with _stop_health_lock:
                meta = _read_durable_stop_meta_locked(include_sm=True)
            if meta["has_os_err"] or meta["sm_is_os"]:
                os_errs = [*meta["errs"], *([meta["sm_err"]] if meta["sm_is_os"] and meta["sm_err"] else [])]
                return JSONResponse(
                    status_code=503,
                    content={
                        "ok": False,
                        "error_code": "incomplete_stop",
                        "detail": "Failed to read durable STOP state",
                        "errors": os_errs,
                    },
                    headers={"Cache-Control": "no-store"},
                )
            corrupt_meta = bool(meta["pending_err"] or meta["health_err"])
            prev_sup_unk = bool(meta["supersede_active_grant"])
            prev_sup_rev = int(meta["sup_rev"])
            eff_sup_rev = 0 if corrupt_meta else prev_sup_rev
            effective_sup_unk = prev_sup_unk or corrupt_meta
            eff_sup_id = (meta["sup_id"] or secrets.token_hex(8)) if (eff_sup_rev == 0 and effective_sup_unk) else ""
            eff_acks_sup_ids = list(meta["acked_sup_ids"]) if (eff_sup_rev > 0 and not effective_sup_unk) else None
            if raw_grant is not None and (corrupt_meta or prev_sup_unk):
                raise HTTPException(status_code=403, detail="Cannot verify generation-bound grant against corrupt or superseded STOP metadata")
            prev_unresolved = list(meta["drains"])
            prev_drain_rev = int(meta["drain_rev"])
            min_gen = int(meta["generation_floor"])
            sup_gen = int(meta["superseded_generation"])
            sm = _get_v4_safe_mode()
            try:
                verifier = _get_v4_keys()["user_verifier"] if raw_grant is not None else None
                sm.verify_exit_authorization(
                    actor="user",
                    grant_envelope=raw_grant,
                    user_verifier=verifier,
                    recover_corrupt=True,
                    min_generation=min_gen,
                    superseded_generation=sup_gen,
                )
            except (SafeModeAuthorizationError, StoreWriteRejected) as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
            except (OSError, ValueError, OverflowError, json.JSONDecodeError, RecursionError) as exc:
                return JSONResponse(
                    status_code=503,
                    content={
                        "ok": False,
                        "error_code": "incomplete_stop",
                        "detail": "Failed to verify safe mode state",
                        "errors": [f"safe_mode: clear verify failed: {type(exc).__name__}: {exc}"],
                    },
                    headers={"Cache-Control": "no-store"},
                )
            if meta["pending_err"]:
                with _stop_health_lock:
                    _stop_pending_state["active"] = True
                    _stop_pending_state["gen"] = int(_stop_pending_state["gen"]) + 1
                    _stop_pending_state["reason"] = "clearing_stop"
                    clear_gen = int(_stop_pending_state["gen"])
                    mark_err = None
            else:
                clear_gen, mark_err = _mark_stop_pending(
                    "clearing_stop",
                    unresolved_drains=prev_unresolved,
                    drain_rev=prev_drain_rev,
                    sup_rev=eff_sup_rev,
                    generation_floor=min_gen,
                    superseded_generation=sup_gen,
                    supersede_active_grant=effective_sup_unk,
                    sup_id=eff_sup_id,
                    acks_sup_ids=eff_acks_sup_ids,
                    is_stop=False,
                )
            if mark_err:
                return JSONResponse(
                    status_code=503,
                    content={
                        "ok": False,
                        "error_code": "incomplete_stop",
                        "detail": "Failed to mark STOP clear in progress",
                        "errors": [mark_err],
                    },
                    headers={"Cache-Control": "no-store"},
                )
            try:
                sm_res = sm.exit_safe_mode(
                    actor="user",
                    grant_envelope=raw_grant,
                    user_verifier=verifier,
                    recover_corrupt=True,
                    min_generation=min_gen,
                    superseded_generation=sup_gen,
                    clear_retries=False,
                    force_recover_generation=(corrupt_meta and raw_grant is None),
                )
            except (SafeModeAuthorizationError, StoreWriteRejected) as exc:
                _merge_stop_health(
                    executed_stages={"safe_mode"},
                    stage_errors={"safe_mode": [str(exc)]},
                    stop_latched=False,
                    unresolved_drains=prev_unresolved,
                    drain_rev=prev_drain_rev,
                    sup_rev=eff_sup_rev,
                    generation_floor=min_gen,
                    superseded_generation=sup_gen,
                    supersede_active_grant=effective_sup_unk,
                    sup_id=eff_sup_id,
                    acks_sup_ids=eff_acks_sup_ids,
                )
                raise HTTPException(status_code=403, detail=str(exc)) from exc
            except (OSError, ValueError, OverflowError, json.JSONDecodeError, RecursionError) as exc:
                err_msg = f"safe_mode: clear failed: {type(exc).__name__}: {exc}"
                _merge_stop_health(
                    executed_stages={"safe_mode"},
                    stage_errors={"safe_mode": [err_msg]},
                    stop_latched=False,
                    unresolved_drains=prev_unresolved,
                    drain_rev=prev_drain_rev,
                    sup_rev=eff_sup_rev,
                    generation_floor=min_gen,
                    superseded_generation=sup_gen,
                    supersede_active_grant=effective_sup_unk,
                    sup_id=eff_sup_id,
                    acks_sup_ids=eff_acks_sup_ids,
                )
                if not meta["pending_err"]:
                    _mark_stop_pending(
                        "clear_stop_failed",
                        unresolved_drains=prev_unresolved,
                        drain_rev=prev_drain_rev,
                        sup_rev=eff_sup_rev,
                        generation_floor=min_gen,
                        superseded_generation=sup_gen,
                        supersede_active_grant=effective_sup_unk,
                        sup_id=eff_sup_id,
                        acks_sup_ids=eff_acks_sup_ids,
                        is_stop=False,
                    )
                return JSONResponse(
                    status_code=503,
                    content={
                        "ok": False,
                        "error_code": "incomplete_stop",
                        "detail": "Failed to clear safe mode state",
                        "errors": [err_msg],
                    },
                    headers={"Cache-Control": "no-store"},
                )
            reset_floors = bool(sm_res.get("generation_exhausted_reset")) or (min_gen >= _SM_GEN_RESET_THRESHOLD)
            if reset_floors:
                new_floor = int(sm_res.get("generation") or 0)
                new_sup = new_floor
            else:
                new_floor = max(min_gen, int(sm_res.get("generation") or 0))
                new_sup = max(sup_gen, new_floor)
            floor_errs = _persist_clean_stop_health_keep_pending(
                generation_floor=new_floor,
                superseded_generation=new_sup,
                reset_floors=reset_floors,
            )
            if floor_errs:
                return JSONResponse(
                    status_code=503,
                    content={
                        "ok": False,
                        "error_code": "incomplete_stop",
                        "detail": "Failed to persist cleared generation floor",
                        "errors": floor_errs,
                    },
                    headers={"Cache-Control": "no-store"},
                )
            if reset_floors and not meta["pending_err"]:
                with _stop_health_lock:
                    _write_stop_pending_locked(
                        "clearing_stop",
                        unresolved_drains=prev_unresolved,
                        generation_floor=new_floor,
                        superseded_generation=new_sup,
                        drain_rev=0,
                        sup_rev=0,
                        reset_floors=True,
                        replace_drains=True,
                    )
            try:
                m = open_membrane()
                try:
                    cs = m.clear_stop(actor="user")
                finally:
                    m.close()
            except Exception as exc:
                err_msg = f"membrane: clear failed: {type(exc).__name__}: {exc}"
                _merge_stop_health(
                    executed_stages={"membrane"},
                    stage_errors={"membrane": [err_msg]},
                    stop_latched=False,
                    unresolved_drains=prev_unresolved,
                    drain_rev=(0 if reset_floors else prev_drain_rev),
                    sup_rev=(0 if reset_floors else prev_sup_rev),
                    generation_floor=new_floor,
                    superseded_generation=new_sup,
                    reset_floors=reset_floors,
                    sup_id=(eff_sup_id if (not reset_floors and prev_sup_rev == 0 and prev_sup_unk) else ""),
                    acks_sup_ids=(eff_acks_sup_ids if not reset_floors else None),
                )
                if not meta["pending_err"]:
                    _mark_stop_pending(
                        "clear_stop_failed",
                        unresolved_drains=prev_unresolved,
                        drain_rev=(0 if reset_floors else prev_drain_rev),
                        sup_rev=(0 if reset_floors else prev_sup_rev),
                        generation_floor=new_floor,
                        superseded_generation=new_sup,
                        reset_floors=reset_floors,
                        sup_id=(eff_sup_id if (not reset_floors and prev_sup_rev == 0 and prev_sup_unk) else ""),
                        acks_sup_ids=(eff_acks_sup_ids if not reset_floors else None),
                        is_stop=False,
                    )
                return JSONResponse(
                    status_code=503,
                    content={
                        "ok": False,
                        "error_code": "incomplete_stop",
                        "detail": "Failed to clear membrane STOP latch",
                        "errors": [err_msg],
                    },
                    headers={"Cache-Control": "no-store"},
                )
            fin_errs = _finalize_clear_stop_pending(clear_gen, start_stop_epoch)
            if fin_errs:
                return JSONResponse(
                    status_code=503,
                    content={
                        "ok": False,
                        "error_code": "incomplete_stop",
                        "detail": "Failed to finalize STOP clear",
                        "errors": fin_errs,
                    },
                    headers={"Cache-Control": "no-store"},
                )
            sm.clear_retry_drains()
            await asyncio.to_thread(_release_local_models, start_stop_epoch)
            hub.publish({"type": "override", "kind": "clear_stop", "core_id": _core_id, "stop_generation": start_stop_gen, "control_state": cs})
            return {"ok": True, "core_id": _core_id, "stop_latched": cs["stop_latched"], "stop_generation": start_stop_gen, "control_state": cs, "safe_mode": sm_res}

    # ---- Focus 4 Voice Loop, Harmonia State/Wind-Down, and Audio Studio routes ----

    async def _read_json_dict(
        request: Request,
        *,
        allow_empty: bool = False,
        max_bytes: int | None = None,
    ) -> dict[str, Any]:
        raw = await request.body()
        if max_bytes is not None and len(raw) > max_bytes:
            raise HTTPException(status_code=413, detail=f"JSON body exceeds {max_bytes} bytes")
        if not raw or not raw.strip():
            if allow_empty:
                return {}
            raise HTTPException(status_code=400, detail="JSON body is required")
        try:
            data = json.loads(raw)
        except (ValueError, json.JSONDecodeError, RecursionError) as exc:
            raise HTTPException(status_code=400, detail="invalid or excessively nested JSON body") from exc
        if not isinstance(data, dict):
            raise HTTPException(status_code=400, detail="JSON body must be an object")
        return data

    def _voice_ticket(request: Request):
        """Capture the private speaker before any await, including reading a request body."""
        _get_stage6_profiles()
        ticket = _profile_ticket()
        with _f17_gates.bound_profile(ticket[0]):
            if _is_guest_active():
                raise HTTPException(403, "Choose a local profile to use voice.")
            request.state.voice_profile_gen = ticket[0]
        return ticket

    async def _recognize_connected(request: Request, recognize, disconnected: threading.Event):
        """One reader after the full body. Revocation reaches the recognizer's process lease."""
        async def watch_connection():
            try:
                while (await request.receive())["type"] != "http.disconnect":
                    await asyncio.sleep(0)
            except asyncio.CancelledError:
                raise
            except Exception:
                # An unreadable transport is not evidence of a live caller.
                pass
            disconnected.set()

        watch = asyncio.create_task(watch_connection())
        try:
            # A cancelled asyncio.to_thread future does not stop its worker thread.
            result = await asyncio.to_thread(recognize)
            if disconnected.is_set():
                raise HTTPException(409, "The speech request ended.")
            return result
        except asyncio.CancelledError:
            disconnected.set()
            raise
        finally:
            watch.cancel()
            await asyncio.gather(watch, return_exceptions=True)

    @app.get("/api/voice/status")
    def voice_status(request: Request):
        _require_user_actor(request, "M3: HIVE cannot read private voice session status")
        _voice_ticket(request)
        m = open_membrane()
        try:
            cs = m.control_state()
            bio = m.biological_state()
            solar = _current_solar()
            quiet = m.is_quiet_mode()
            return {
                "ok": True,
                "voice_state": voice_ctrl.state,
                "state": voice_ctrl.state,
                "rotation": cs["rotation"],
                "harmonia_rotation": cs["rotation"],
                "mode": bio.get("mode", "light_work"),
                "solar": solar["solar_phase"],
                "solar_phase": solar["solar_phase"],
                "solar_detail": solar,
                "mic_enabled": voice_ctrl.state != "mic_off",
                "mic_off": voice_ctrl.state == "mic_off",
                "quiet_mode": quiet,
                "speech_enabled": not quiet,
                "generation": voice_ctrl.generation,
                "active_selection": dict(voice_ctrl.active_selection),
                "handsfree_level": HANDSFREE_LEVEL,
                "hive_background_allowed": m.hive_background_allowed(),
            }
        finally:
            m.close()

    def _voice_transcript(text: str, body: dict[str, Any], m: Any = None, *, from_voice: bool, meta: dict[str, Any] | None = None,
                          ticket=None) -> dict[str, Any]:
        # Both recognition paths invalidate outstanding analysis before opening Membrane or dispatching.
        match = _voice_grammar.match_closed_grammar(text)
        ignored_mic = from_voice and voice_ctrl.state == "mic_off"
        stopping = match is not None and match.command == "stop" and not ignored_mic
        if stopping:
            _native_stop.begin(_native_stop.marker_for(state_root))  # first: no lock, no drive
            with _stop_health_lock:
                _stop_pending_state["in_flight_stops"] = int(_stop_pending_state["in_flight_stops"]) + 1
            _stop_dec = False
            try:
                with _stop_transition_lock:
                    _f17_gates.close_motion("voice_stop")
                    this_stop_gen = _f17_gates.stop_gen
                    sup_gen, sup_unk, sup_rev, sup_id, meta_errs = _begin_non_global_stop_meta()
                    pending_gen, marker_err = _mark_stop_pending(
                        "voice_stop",
                        generation_floor=sup_gen,
                        superseded_generation=sup_gen,
                        sup_rev=sup_rev,
                        supersede_active_grant=sup_unk,
                        sup_id=sup_id,
                        is_stop=True,
                    )
                    stage_errors: list[str] = []
                    latched = False
                    res: dict[str, Any] = {
                        "route": "closed_grammar",
                        "command": "stop",
                        "stopped": False,
                        "state": voice_ctrl.state,
                        "generation": voice_ctrl.generation,
                        "active_selection": dict(voice_ctrl.active_selection),
                    }
                    owned_m = None
                    try:
                        mem = m
                        if mem is None:
                            owned_m = open_membrane()
                            mem = owned_m
                        from scaffold.gateway.vram_swap import enter_voice_priority
                        with enter_voice_priority():
                            res = voice_ctrl.process_transcript(
                                text, from_voice=from_voice, active_selection=_sync_voice_selection(body),
                                membrane=mem, free_text_handler=_offline_free_text_reply,
                            )
                        cs_after = mem.control_state()
                        latched = bool(cs_after.get("stop_latched"))
                        if meta is not None:
                            meta["rotation"] = cs_after["rotation"]
                    except Exception as exc:
                        stage_errors.append(f"voice_stop: {type(exc).__name__}: {exc}")
                        try:
                            voice_ctrl.barge_in_stop(membrane=None)
                        except Exception:
                            pass
                    finally:
                        if owned_m is not None:
                            try:
                                owned_m.close()
                            except Exception as close_exc:
                                stage_errors.append(f"membrane_close: {type(close_exc).__name__}: {close_exc}")
                    if not latched and not stage_errors:
                        stage_errors.append("membrane: stop latch not confirmed")
                    stages = _complete_stop_stages("voice_stop", pause_tasks=True)
                    sh_errs = list(dict.fromkeys([*meta_errs, *([marker_err] if marker_err else [])]))
                    s_map = {
                        "membrane": stage_errors,
                        "stop_health": sh_errs,
                        **stages["stage_errors_map"],
                    }
                    incomplete, all_errors = _merge_stop_health(
                        executed_stages={"membrane", "pause_tasks", "sensors", "vault_lock", "phone_stop", "stop_health"},
                        stage_errors=s_map,
                        stop_latched=latched,
                        pending_gen=pending_gen,
                        sup_rev=sup_rev,
                        generation_floor=sup_gen,
                        superseded_generation=sup_gen,
                        supersede_active_grant=sup_unk,
                        sup_id=sup_id,
                    )
                    with _stop_health_lock:
                        _stop_pending_state["stop_epoch"] = int(_stop_pending_state["stop_epoch"]) + 1
                        _stop_pending_state["in_flight_stops"] = max(0, int(_stop_pending_state["in_flight_stops"]) - 1)
                        _stop_dec = True
                    res["sensors"] = stages["sensors"]
                    res["paused_tasks"] = stages["paused_tasks"]
                    res["phone_stop"] = {**stages["phone_stop"], "incomplete": incomplete, "errors": all_errors}
                    res["incomplete"] = incomplete
                    res["errors"] = all_errors
                    res["ok"] = not incomplete
                    res["core_id"] = _core_id
                    res["stop_generation"] = this_stop_gen
                    return res
            finally:
                if not _stop_dec:
                    with _stop_health_lock:
                        _stop_pending_state["stop_epoch"] = int(_stop_pending_state["stop_epoch"]) + 1
                        _stop_pending_state["in_flight_stops"] = max(0, int(_stop_pending_state["in_flight_stops"]) - 1)
        owned_m = None
        try:
            mem = m
            if mem is None:
                owned_m = open_membrane()
                mem = owned_m
            if match is not None and match.command in ("intent_set", "intent_readback", "wind_down"):
                if ticket is None:
                    raise HTTPException(403, "A local session is required.")
                _bind_anchor(mem, ticket, write=match.command != "intent_readback")
            from scaffold.gateway.vram_swap import enter_voice_priority
            with enter_voice_priority():
                res = voice_ctrl.process_transcript(
                    text, from_voice=from_voice, active_selection=_sync_voice_selection(body),
                    membrane=mem, free_text_handler=_offline_free_text_reply,
                )
            if meta is not None:
                meta["rotation"] = mem.control_state()["rotation"]
        finally:
            if owned_m is not None:
                owned_m.close()
        if res.get("command") in ("intent_set", "wind_down"):
            hub.publish({"type": "intent"})
        if res.get("command") == "stop" and res.get("route") != "ignored":
            _native_stop.begin(_native_stop.marker_for(state_root))  # first: no lock, no drive
            with _stop_health_lock:
                _stop_pending_state["in_flight_stops"] = int(_stop_pending_state["in_flight_stops"]) + 1
            _stop_dec = False
            try:
                with _stop_transition_lock:
                    _f17_gates.close_motion("voice_stop")
                    this_stop_gen = _f17_gates.stop_gen
                    sup_gen, sup_unk, sup_rev, sup_id, meta_errs = _begin_non_global_stop_meta()
                    pending_gen, marker_err = _mark_stop_pending(
                        "voice_stop",
                        generation_floor=sup_gen,
                        superseded_generation=sup_gen,
                        sup_rev=sup_rev,
                        supersede_active_grant=sup_unk,
                        sup_id=sup_id,
                        is_stop=True,
                    )
                    latched = _is_membrane_latched_safe()
                    stages = _complete_stop_stages("voice_stop", pause_tasks=True)
                    sh_errs = list(dict.fromkeys([*meta_errs, *([marker_err] if marker_err else [])]))
                    s_map = {
                        "membrane": [] if latched else ["membrane: stop latch not confirmed"],
                        "stop_health": sh_errs,
                        **stages["stage_errors_map"],
                    }
                    incomplete, all_errors = _merge_stop_health(
                        executed_stages={"membrane", "pause_tasks", "sensors", "vault_lock", "phone_stop", "stop_health"},
                        stage_errors=s_map,
                        stop_latched=latched,
                        pending_gen=pending_gen,
                        sup_rev=sup_rev,
                        generation_floor=sup_gen,
                        superseded_generation=sup_gen,
                        supersede_active_grant=sup_unk,
                        sup_id=sup_id,
                    )
                    with _stop_health_lock:
                        _stop_pending_state["stop_epoch"] = int(_stop_pending_state["stop_epoch"]) + 1
                        _stop_pending_state["in_flight_stops"] = max(0, int(_stop_pending_state["in_flight_stops"]) - 1)
                        _stop_dec = True
                    res["sensors"] = stages["sensors"]
                    res["paused_tasks"] = stages["paused_tasks"]
                    res["phone_stop"] = {**stages["phone_stop"], "incomplete": incomplete, "errors": all_errors}
                    res["incomplete"] = incomplete
                    res["errors"] = all_errors
                    res["ok"] = not incomplete
                    res["core_id"] = _core_id
                    res["stop_generation"] = this_stop_gen
            finally:
                if not _stop_dec:
                    with _stop_health_lock:
                        _stop_pending_state["stop_epoch"] = int(_stop_pending_state["stop_epoch"]) + 1
                        _stop_pending_state["in_flight_stops"] = max(0, int(_stop_pending_state["in_flight_stops"]) - 1)
        return res

    @app.post("/api/voice/command")
    async def voice_command(request: Request):
        _require_user_actor(request, "M3: HIVE cannot invoke user voice command endpoint")
        ticket = _voice_ticket(request)
        body = await _read_json_dict(request, max_bytes=_MAX_AUDIO_CONTROL_JSON)
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise HTTPException(status_code=400, detail="voice command text is required")
        with _f17_gates.bound_action(*ticket):
            pass
        meta: dict[str, Any] = {}
        try:
            res = _voice_transcript(text, body, from_voice=bool(body.get("from_voice", True)), meta=meta,
                                    ticket=ticket)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        spoken_summary = None
        hr = res.get("result")
        if isinstance(hr, dict):
            spoken_summary = hr.get("spoken_summary")
            if res.get("command") == "digest" and not spoken_summary:
                spoken_summary = f"Digest: {hr.get('count', 0)} item(s)."
        elif res.get("reply"):
            spoken_summary = str(res["reply"])
        elif res.get("why") and isinstance(res["why"], dict):
            spoken_summary = res["why"].get("why_plain")
        if res.get("command") == "why" and _lazy["router"] is not None and _lazy["router"].why_log:
            router_why = _lazy["router"].last_why_spoken()
            res["router_why"] = router_why
            spoken_summary = router_why if not spoken_summary else f"{router_why} {spoken_summary}"
        rotation = meta.get("rotation")
        try:
            voice_ev: dict[str, Any] = {
                "type": "voice",
                "payload": {
                    "state": voice_ctrl.state,
                    "rotation": rotation,
                    "command": res.get("command"),
                },
            }
            if res.get("command") == "stop" and res.get("route") != "ignored":
                voice_ev["core_id"] = res.get("core_id", _core_id)
                voice_ev["stop_generation"] = res.get("stop_generation", _f17_gates.stop_gen)
            hub.publish(voice_ev)
        except Exception:
            pass
        incomplete = bool(res.get("incomplete"))
        payload_out = {**res, "ok": not incomplete, "rotation": rotation, "spoken_summary": spoken_summary}
        if incomplete:
            return JSONResponse(status_code=503, content={**payload_out, "error_code": "incomplete_stop", "detail": "Voice STOP shutdown was incomplete"}, headers={"Cache-Control": "no-store"})
        return payload_out

    @app.post("/api/voice/utterance")
    async def voice_utterance(request: Request):
        """Charter 3A/M2: decode P0 voice audio strictly in memory; zero audio files written."""
        _require_user_actor(request, "M3: HIVE cannot submit voice audio")
        profile_gen, stop_gen = _voice_ticket(request)
        voice_gen = voice_ctrl.generation
        body = await _read_json_dict(request, max_bytes=4 * ((_MAX_VOICE_WAV_BYTES + 2) // 3) + 8192)
        mode = body.get("mode", "command")
        if mode not in ("command", "draft"):
            raise HTTPException(status_code=400, detail="Unknown speech input mode.")
        if "guide" in body and (mode != "draft" or body["guide"] != "creator"
                                or not isinstance(body.get("generation"), str)):
            raise HTTPException(status_code=400, detail="Choose a current guided draft session.")
        raw_b64 = body.get("audio_b64")
        if not isinstance(raw_b64, str) or not raw_b64.strip():
            raise HTTPException(status_code=400, detail="audio_b64 is required")
        try:
            wav_bytes = base64.b64decode(raw_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(status_code=400, detail="invalid base64 audio_b64") from exc
        if len(wav_bytes) > _MAX_VOICE_WAV_BYTES:
            raise HTTPException(status_code=413, detail="audio payload exceeds 16 MiB cap")
        sample_rate = body.get("sample_rate", 16000)
        if type(sample_rate) is not int or not 8000 <= sample_rate <= 48000:
            raise HTTPException(status_code=400, detail="Use a sample rate between 8000 and 48000 Hz.")
        from scaffold.voice import local_speech

        def check_capture():
            if _comp_is_stopped():
                raise HTTPException(status_code=423, detail="STOP is latched")
            with _f17_gates.bound_action(profile_gen, stop_gen):
                if _is_guest_active() or voice_ctrl.state == "mic_off" or voice_ctrl.manual_locked:
                    raise HTTPException(status_code=403, detail="Speech input is disabled in this session.")
                if (voice_ctrl.generation != voice_gen or
                        ("generation" in body and body["generation"] != f"{profile_gen}.{voice_gen}.{stop_gen}")):
                    raise HTTPException(status_code=409, detail="The speech session changed. Try again.")

        disconnected = threading.Event()

        def superseded():
            return (disconnected.is_set() or voice_ctrl.state == "mic_off"
                    or voice_ctrl.manual_locked
                    or (profile_gen, stop_gen) != (_f17_gates.profile_gen, _f17_gates.stop_gen)
                    or voice_ctrl.generation != voice_gen or _hardware_stop())

        def recognize():
            with local_speech._cancel_scope(superseded):
                if mode == "draft":
                    if "guide" in body:
                        return local_speech.transcribe_bytes(wav_bytes, sample_rate, guided=True)
                    return local_speech.transcribe_bytes(wav_bytes, sample_rate, request_draft=True)
                if local_speech.readiness()["engine"] in (local_speech._LINUX, local_speech._WHISPER, local_speech.private_dictation.ENGINE):
                    raise local_speech.SpeechUnavailable("Use an editable draft for Debian speech input.")
                return voice_ctrl.process_audio_wav(
                    wav_bytes, stt=local_speech, sample_rate=sample_rate, on_transcript=lambda text: {},
                )

        if mode == "draft":
            # Never send dictation through command dispatch, events, selection or task history.
            if set(body) - {"mode", "audio_b64", "sample_rate", "generation", "guide"}:
                raise HTTPException(status_code=400, detail="Unsupported speech draft fields.")
        check_capture()
        try:
            # Recognition can block on a CPU decoder. Do not hold a DB handle or dispatch
            # commands until the original profile, mic and STOP generations are rechecked.
            decoded = await _recognize_connected(request, recognize, disconnected)
        except InterruptedError:
            check_capture()
            raise HTTPException(status_code=409, detail="The speech session changed.") from None
        except local_speech.SpeechUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        if mode == "draft":
            check_capture()
            with _f17_gates.bound_action(profile_gen, stop_gen):
                request.state.audio_ticket = profile_gen, stop_gen
                return JSONResponse({"ok": True, **decoded}, headers={"Cache-Control": "no-store, private"})
        meta: dict[str, Any] = {}
        try:
            check_capture()
            res = decoded
            if "stt" in decoded:
                res = {**_voice_transcript(decoded["stt"]["text"], body, from_voice=True, meta=meta,
                                           ticket=(profile_gen, stop_gen)), **decoded}
            if "rotation" not in meta and not res.get("incomplete"):
                m = open_membrane()
                try:
                    meta["rotation"] = m.control_state()["rotation"]
                finally:
                    m.close()
            rotation = meta.get("rotation")
            try:
                hub.publish({"type": "voice", "payload": {"state": voice_ctrl.state, "rotation": rotation,
                                                           "command": res.get("command")}})
            except Exception:
                pass
            incomplete = bool(res.get("incomplete"))
            payload_out = {**res, "ok": not incomplete, "persisted_audio": False, "rotation": rotation}
            if incomplete:
                return JSONResponse(status_code=503, content={**payload_out, "error_code": "incomplete_stop", "detail": "Voice utterance STOP shutdown was incomplete"}, headers={"Cache-Control": "no-store, private"})
            return JSONResponse(payload_out, headers={"Cache-Control": "no-store, private"})
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/voice/speak")
    async def voice_speak(request: Request):
        from scaffold.voice import local_speech
        from scaffold.voice.tts import pcm_to_wav

        _require_user_actor(request, "M3: HIVE cannot speak directly to user")
        ticket = _profile_ticket()
        if _is_guest_active():
            raise HTTPException(403, "Choose a local profile for spoken replies.")
        body = await _read_json_dict(request)
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise HTTPException(400, "text is required")
        count = body.get("max_sentences", 2)
        if type(count) is not int:
            raise HTTPException(400, "Use a whole number of sentences.")
        budget = truncate_to_speech_budget(text, max_sentences=max(1, min(10, count)))
        silent = {"ok": True, "spoken_audio": False, "persisted_audio": False}

        def control():
            with closing(open_membrane()) as m:
                return m.control_state()["stop_latched"], m.is_quiet_mode()

        latched, quiet = await asyncio.to_thread(control)
        hardware = _hardware_stop()
        with _f17_gates.bound_action(*ticket):
            if quiet or latched or hardware:
                return {**silent, **budget, "skipped": "stop_latched" if latched or hardware else "quiet_mode"}
            if not speech_slot.acquire(blocking=False):
                raise HTTPException(409, "Wait for the current spoken reply or stop it.")
        gen = None
        keep = False
        try:
            voice_ctrl.speech_enabled = True
            gen = voice_ctrl.begin_speech(budget["spoken"])
            if gen is None:
                return {**silent, **budget, "skipped": "mic_off_or_quiet"}
            cancel_ev = voice_ctrl.cancel_event

            def superseded():
                return (cancel_ev.is_set() or voice_ctrl.generation != gen or _hardware_stop()
                        or ticket != (_f17_gates.profile_gen, _f17_gates.stop_gen))

            def render():
                with local_speech._cancel_scope(superseded):
                    return tts_engine.synthesize_sentences(budget["spoken"], cancel_event=cancel_ev)

            try:
                chunks = await asyncio.to_thread(render)
            except InterruptedError:
                chunks = []
            except local_speech.SpeechUnavailable:
                return {**silent, **budget, "skipped": "voice_unavailable", "engine": None}
            except ValueError as exc:
                raise HTTPException(400, "Use a short plain-text reply.") from exc
            if superseded() or not chunks:
                return {**silent, "cancelled": True, "generation": gen, "sentence_chunks": len(chunks)}
            pcm = b"".join(chunk[2] for chunk in chunks)
            if not pcm or tts_engine.last_engine not in ("sapi5", "espeak-ng"):
                return {**silent, **budget, "skipped": "voice_unavailable", "engine": None}
            request.state.audio_ticket = ticket
            keep = body.get("keep_speaking") is True
            return {"ok": True, **budget, "spoken_audio": True, "cancelled": False,
                    "engine": tts_engine.last_engine, "audio_b64": base64.b64encode(pcm_to_wav(pcm)).decode("ascii"),
                    "generation": gen, "persisted_audio": False, "sentence_chunks": len(chunks),
                    "ttfa_ms": chunks[0][3]}
        except asyncio.CancelledError:
            if gen is not None:
                voice_ctrl.cancel_event.set()
            raise
        finally:
            if gen is not None:
                if not keep:
                    voice_ctrl.end_speech(gen)
                hub.publish({"type": "voice", "payload": {"state": voice_ctrl.state}})
            speech_slot.release()

    @app.post("/api/voice/barge-in")
    async def voice_barge_in(request: Request):
        """Charter M4: Immediate barge-in halt with zero model calls; preserves active_selection."""
        _require_user_actor(request, "M3: HIVE cannot invoke voice barge-in")
        origin = _f17_gates.profile_gen
        guest = _is_guest_active()
        from scaffold.coordinator.f17_http import read_json
        _native_stop.begin(_native_stop.marker_for(state_root))  # first: no lock, no drive
        with _stop_health_lock:
            _stop_pending_state["in_flight_stops"] = int(_stop_pending_state["in_flight_stops"]) + 1
        _stop_dec = False
        try:
            _f17_gates.close_motion("barge_in_stop")  # F17 B17: before the body read and the Membrane
            this_stop_gen = _f17_gates.stop_gen
            sup_gen, sup_unk, sup_rev, sup_id, pre_meta_errs = _begin_non_global_stop_meta()
            pending_gen, marker_err = _mark_stop_pending(
                "barge_in_stop",
                generation_floor=sup_gen,
                superseded_generation=sup_gen,
                sup_rev=sup_rev,
                supersede_active_grant=sup_unk,
                sup_id=sup_id,
                is_stop=True,
            )
            body = await read_json(request, allow_empty=True, any_keys=True, max_bytes=_MAX_AUDIO_CONTROL_JSON)
            # STOP never needs a selection. A guest may interrupt, but cannot replace
            # or retrieve the private user's previous selection through this route.
            guest = guest or origin != _f17_gates.profile_gen or _is_guest_active()
            with _stop_transition_lock:
                sup_gen2, sup_unk2, sup_rev2, sup_id2, post_meta_errs = _begin_non_global_stop_meta()
                sup_gen = max(sup_gen, sup_gen2)
                sup_unk = sup_unk or sup_unk2
                if sup_unk and (sup_rev == 0 or sup_rev2 == 0):
                    sup_rev = 0
                    sup_id = sup_id2 or secrets.token_hex(8)
                else:
                    sup_rev = max(sup_rev, sup_rev2)
                    sup_id = ""
                pending_gen, marker_err2 = _mark_stop_pending(
                    "barge_in_stop",
                    generation_floor=sup_gen,
                    superseded_generation=sup_gen,
                    sup_rev=sup_rev,
                    supersede_active_grant=sup_unk,
                    sup_id=sup_id,
                    is_stop=True,
                )
                if not guest:
                    request.state.voice_profile_gen = origin
                    _sync_voice_selection(body)
                stage_errors: list[str] = []
                latched = False
                res: dict[str, Any] = {"stopped": False, "state": voice_ctrl.state, "active_selection": voice_ctrl.active_selection}
                try:
                    m = open_membrane()
                    try:
                        res = voice_ctrl.barge_in_stop(membrane=m)
                        latched = bool(m.control_state().get("stop_latched"))
                    finally:
                        try:
                            m.close()
                        except Exception as close_exc:
                            stage_errors.append(f"membrane_close: {type(close_exc).__name__}: {close_exc}")
                except Exception as exc:
                    stage_errors.append(f"barge_in: {type(exc).__name__}: {exc}")
                    try:
                        voice_ctrl.barge_in_stop(membrane=None)
                    except Exception:
                        pass
                if not latched and not stage_errors:
                    stage_errors.append("membrane: stop latch not confirmed")
                stages = _complete_stop_stages("barge_in_stop", pause_tasks=True)
                sh_errs = list(dict.fromkeys([
                    *pre_meta_errs,
                    *post_meta_errs,
                    *([marker_err] if marker_err else []),
                    *([marker_err2] if marker_err2 else []),
                ]))
                s_map = {
                    "membrane": stage_errors,
                    "stop_health": sh_errs,
                    **stages["stage_errors_map"],
                }
                incomplete, all_errors = _merge_stop_health(
                    executed_stages={"membrane", "pause_tasks", "sensors", "vault_lock", "phone_stop", "stop_health"},
                    stage_errors=s_map,
                    stop_latched=latched,
                    pending_gen=pending_gen,
                    sup_rev=sup_rev,
                    generation_floor=sup_gen,
                    superseded_generation=sup_gen,
                    supersede_active_grant=sup_unk,
                    sup_id=sup_id,
                )
                with _stop_health_lock:
                    _stop_pending_state["stop_epoch"] = int(_stop_pending_state["stop_epoch"]) + 1
                    _stop_pending_state["in_flight_stops"] = max(0, int(_stop_pending_state["in_flight_stops"]) - 1)
                    _stop_dec = True
                out = {
                    **res,
                    "ok": not incomplete,
                    "core_id": _core_id,
                    "stop_generation": this_stop_gen,
                    "paused_tasks": stages["paused_tasks"],
                    "sensors": stages["sensors"],
                    "phone_stop": {**stages["phone_stop"], "incomplete": incomplete, "errors": all_errors},
                    "incomplete": incomplete,
                    "errors": all_errors,
                }
                _publish_stop(incomplete, stop_generation=this_stop_gen)
                hub.publish({"type": "voice", "payload": {"state": voice_ctrl.state}})
                if guest:
                    return _guest_stop(incomplete, stop_generation=this_stop_gen)
                if incomplete:
                    return JSONResponse(
                        status_code=503,
                        content={**out, "error_code": "incomplete_stop", "detail": "Voice barge-in STOP shutdown was incomplete"},
                        headers={"Cache-Control": "no-store"},
                    )
                return out
        finally:
            if not _stop_dec:
                with _stop_health_lock:
                    _stop_pending_state["stop_epoch"] = int(_stop_pending_state["stop_epoch"]) + 1
                    _stop_pending_state["in_flight_stops"] = max(0, int(_stop_pending_state["in_flight_stops"]) - 1)

    @app.post("/api/voice/mic")
    async def voice_mic_toggle(request: Request):
        _require_user_actor(request, "M3: HIVE cannot toggle user microphone")
        ticket = _voice_ticket(request)
        body = await _read_json_dict(request, max_bytes=_MAX_AUDIO_CONTROL_JSON)
        with _f17_gates.bound_action(*ticket):
            pass
        enabled = bool(body.get("enabled"))
        if not enabled:
            voice_ctrl.barge_in_stop()
            voice_ctrl._set_state("mic_off")
        elif voice_ctrl.state == "mic_off":
            voice_ctrl._set_state("manual_lock" if voice_ctrl.manual_locked else "idle")
        hub.publish({"type": "voice", "payload": {"state": voice_ctrl.state, "mic_enabled": enabled}})
        return {"ok": True, "mic_enabled": enabled, "mic_off": voice_ctrl.state == "mic_off", "state": voice_ctrl.state}

    @app.post("/api/voice/quiet")
    async def voice_quiet_toggle(request: Request):
        _require_user_actor(request, "M3: HIVE cannot toggle quiet mode")
        ticket = _voice_ticket(request)
        body = await _read_json_dict(request, max_bytes=_MAX_AUDIO_CONTROL_JSON)
        with _f17_gates.bound_action(*ticket):
            pass
        enabled = bool(body.get("enabled"))
        voice_ctrl.speech_enabled = not enabled
        if enabled:
            voice_ctrl.barge_in_stop()
        m = open_membrane()
        try:
            quiet = m.set_quiet_mode(enabled, actor="user")
            hub.publish({"type": "override", "kind": "quiet_mode", "quiet_mode": quiet})
            return {"ok": True, "quiet_mode": quiet, "speech_enabled": voice_ctrl.speech_enabled}
        finally:
            m.close()

    @app.get("/api/harmonia/rotation")
    def harmonia_rotation(request: Request):
        _session_request(request)
        m = open_membrane()
        try:
            cs = m.control_state()
            bio = m.biological_state()
            solar = _current_solar()
            return {
                "ok": True,
                "rotation": cs["rotation"],
                "mode": bio.get("mode", "light_work"),
                "manual_lock": cs["manual_lock"],
                "stop_latched": cs["stop_latched"],
                "solar_phase": solar["solar_phase"],
                "solar": solar,
                "quiet_mode": m.is_quiet_mode(),
                "hive_background_allowed": m.hive_background_allowed(),
            }
        finally:
            m.close()

    @app.post("/api/harmonia/state/evaluate")
    async def harmonia_state_evaluate(request: Request):
        _require_user_actor(request, "M3: HIVE cannot evaluate or rewrite biological state directly")
        body = await _read_json_dict(request, allow_empty=True)
        m = open_membrane()
        try:
            if body.get("replay_day"):
                events = body.get("events") if isinstance(body.get("events"), dict) else RECORDED_DAY_REPLAY_FIXTURE
                res = replay_activity_day(m, events, state_cfg)
            else:
                signals = body.get("signals")
                if signals is None:
                    signals = ActivityWatchAdapter().snapshot()
                res = evaluate_tick(m, signals, state_cfg, actor="harmonia")
            bio = m.biological_state()
            hub.publish({"type": "biological_state", "biological_state": bio, "rotation": m.control_state()["rotation"]})
            return {"ok": True, **res}
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            m.close()

    @app.get("/api/harmonia/digest")
    def harmonia_digest(request: Request, max_items: int = 50):
        _require_user_actor(request, "M3: HIVE cannot drain user morning digest")
        m = open_membrane()
        try:
            res = m.morning_digest(max_items=max(1, min(200, int(max_items))), actor="user")
            enriched: list[dict[str, Any]] = []
            for item in res["items"]:
                payload = item.get("payload") or {}
                enriched.append({
                    **item,
                    "heading": item.get("kind") or "digest_item",
                    "body": str(payload.get("say") or payload.get("why_plain") or item.get("id") or ""),
                })
            return {"ok": True, **{**res, "items": enriched}}
        finally:
            m.close()

    @app.post("/api/harmonia/wind-down")
    async def harmonia_wind_down(request: Request):
        ticket = _session_request(request)
        body = await _read_json_dict(request, allow_empty=True, max_bytes=65_536)
        try:
            if body.get("defer"):
                res = await _change_anchor(request, ticket, lambda m: defer_wind_down(m, actor="user", config=state_cfg))
                hub.publish({"type": "override", "kind": "not_now", "result": res})
                return res
            res = await _change_anchor(request, ticket, lambda m: run_wind_down(
                m,
                active_tasks=body.get("active_tasks"),
                modified_files=body.get("modified_files"),
                next_step=str(body.get("next_step") or ""),
                outcome=str(body.get("outcome") or "paused"),
                actor="user",
            ))
            hub.publish({"type": "wind_down", "payload": {"rotation": res["rotation"]}})
            hub.publish({"type": "voice", "payload": {"rotation": res["rotation"]}})
            return res
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/harmonia/intent/readback")
    def harmonia_intent_readback(request: Request):
        ticket = _session_request(request)
        m = open_membrane()
        try:
            _bind_anchor(m, ticket, write=False)
            return {"ok": True, **m.readback_intent()}
        finally:
            m.close()

    def _audio_session(request):
        # Bind before reading a single request byte, including on slow uploads.
        session = audio_sessions.begin(_f17_gates, _f17_active_profile_id, _comp_is_stopped,
                                       _hardware_stop, open_tasks)
        request.state.audio_ticket = session.ticket
        return session

    @app.get("/api/audio/results/{task_id}")
    def audio_result(task_id: str, request: Request):
        _require_user_actor(request, "Only a user can read private audio.")
        return _audio_session(request).read_result(task_id)

    @app.get("/api/audio/status")
    def audio_status(request: Request):
        """Only non-secret state for warning the user before a local file is read."""
        _require_user_actor(request, "Only a user can open the audio workspace.")
        pm = _get_stage6_profiles()
        ticket = _profile_ticket()
        stopped = _comp_is_stopped()
        with _f17_gates.bound_action(*ticket):
            guest = bool(pm.guest_active)
            return {"ok": True, "profile_generation": ticket[0], "stop_generation": ticket[1],
                    "guest_active": guest, "stopped": stopped,
                    "can_mutate": not guest and not stopped and bool(pm.active_profile())}

    @app.post("/api/audio/upload")
    async def audio_upload(request: Request):
        _require_user_actor(request, "M3: HIVE cannot upload raw P0 audio directly")
        session = _audio_session(request)
        from scaffold.coordinator.f17_http import read_json
        body = await read_json(request, any_keys=True, max_bytes=_MAX_AUDIO_UPLOAD_JSON)
        return await session.run(_audio_upload, body, hub)

    def _audio_upload(session, body):
        audio_root, audio_state = session.root, session.state
        safe_name = _safe_audio_filename(body.get("name"), "upload.wav")
        raw_b64 = body.get("data_b64")
        if not isinstance(raw_b64, str) or not raw_b64.strip():
            raise HTTPException(status_code=400, detail="data_b64 is required")
        try:
            raw_bytes = base64.b64decode(raw_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(status_code=400, detail="invalid base64 data_b64") from exc
        if len(raw_bytes) > _MAX_AUDIO_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="audio upload exceeds 32 MiB cap")
        upload_dir = session.directory("uploads")
        from scaffold.audio_pipeline.library import private_audio_path
        try:
            dest = private_audio_path(upload_dir / f"{secrets.token_hex(12)}-{safe_name}")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        m = open_membrane()
        try:
            dec = _firewall_check(
                m,
                actor="user",
                tool_id="audio.upload",
                effect_kind="local_write",
                targets=[str(dest)],
                risk_tier=1,
                data_class="P0",
                preview_plain=f"Store user audio file {safe_name} in local audio workspace.",
            )
            if dec.verdict == "ESCALATE":
                return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
        finally:
            m.close()
        with session.output(dest).open("xb") as stream:
            stream.write(raw_bytes)
        try:
            track_info = inspect_track(dest, audio_root)
            audio_state["queue"].add(str(dest), workspace_root=audio_root)
        except (UnsafeAudioPathError, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        audio_state["latest_track"] = str(dest)
        audio_state["track_id"] = secrets.token_hex(16)
        # Keep named edit histories available to their owner. A fresh upload
        # must never apply the default edit list from an earlier recording.
        audio_state["edls"].pop("default", None)
        return {
            "ok": True,
            "track_id": audio_state["track_id"],
            "path": str(dest),
            "relative_path": dest.relative_to(audio_root).as_posix(),
            "track": track_info,
            "queue": audio_state["queue"].to_dict(),
        }

    @app.post("/api/audio/edl")
    async def audio_edl(request: Request):
        _require_user_actor(request, "M3: HIVE cannot run user audio edits directly")
        session = _audio_session(request)
        feature_ticket = _f17_gates.motion_ticket()
        from scaffold.coordinator.f17_http import read_json
        body = await read_json(request, any_keys=True, max_bytes=_MAX_AUDIO_EDIT_JSON)
        if str(body.get("action") or body.get("op") or "").strip().lower() == "render":
            await _load_feature("scipy.signal", feature_ticket)
        return await session.run(_audio_edl, body, hub)

    def _audio_edl(session, body):
        audio_root, audio_state = session.root, session.state
        action = str(body.get("action") or "").strip().lower()
        shorthand_op = str(body.get("op") or "").strip().lower()
        if not action:
            if shorthand_op in ("undo", "redo", "render"):
                action = shorthand_op
            elif shorthand_op:
                action = "add_op"
            else:
                action = "create"

        edl_id = str(body.get("edl_id") or "default")
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", edl_id):
            raise HTTPException(status_code=400, detail="invalid edl_id")

        src_raw = body.get("source_path") or body.get("path") or audio_state.get("latest_track")
        try:
            if edl_id in audio_state["edls"] and not body.get("source_path") and not body.get("path") and action != "create":
                edl = audio_state["edls"][edl_id]
                if "track_id" in body and str(edl.source_path) != audio_state["latest_track"]:
                    raise HTTPException(409, "This edit list belongs to another recording.")
            else:
                if not src_raw:
                    raise HTTPException(status_code=400, detail="no audio track loaded; upload audio first")
                src_resolved = validate_audio_path(str(src_raw), audio_root, must_exist=True)
                edl = ReversibleEditList(src_resolved, audio_root)
                if edl_id not in audio_state["edls"] and len(audio_state["edls"]) >= 64:
                    audio_state["edls"].pop(next(iter(audio_state["edls"])))
                audio_state["edls"][edl_id] = edl

            if action == "create":
                _append_audio_edits(edl, body.get("ops", []))
                return {"ok": True, "edl_id": edl_id, "ops": edl.preview_ops(), "edl": edl.to_dict()}

            if action == "add_op":
                raw_op = body.get("edit") or body
                _append_audio_edits(edl, [raw_op])
                return {"ok": True, "edl_id": edl_id, "ops": edl.preview_ops(), "edl": edl.to_dict()}

            if action == "undo":
                undone = edl.undo()
                return {"ok": True, "edl_id": edl_id, "undone": undone, "ops": edl.preview_ops()}

            if action == "redo":
                redone = edl.redo()
                return {"ok": True, "edl_id": edl_id, "redone": redone, "ops": edl.preview_ops()}

            if action == "render":
                if "ops" in body:
                    render_edl = ReversibleEditList(edl.source_path, audio_root)
                    _append_audio_edits(render_edl, body["ops"])
                else:
                    render_edl = edl
                fmt = str(body.get("format") or "wav").strip().lower().lstrip(".")
                if fmt not in ("wav", "flac", "mp3", "ogg"):
                    raise HTTPException(status_code=400, detail=f"unsupported audio export format {fmt!r}")
                render_dir = session.directory("renders")
                if body.get("output_path"):
                    out_target = validate_audio_path(str(body["output_path"]), render_dir, must_exist=False)
                    if out_target.exists():
                        raise HTTPException(status_code=409, detail="refusing to overwrite existing audio file")
                    if out_target.suffix.lower() not in (".wav", ".flac", ".mp3", ".ogg"):
                        raise HTTPException(status_code=400, detail=f"unsupported audio export format {out_target.suffix!r}")
                    if "format" in body and body.get("format") is not None and out_target.suffix.lower() != f".{fmt}":
                        raise HTTPException(
                            status_code=400,
                            detail=f"output_path extension {out_target.suffix!r} does not match format {fmt!r}",
                        )
                else:
                    out_target = render_dir / f"edit-{secrets.token_hex(12)}.{fmt}"
                m = open_membrane()
                try:
                    dec = _firewall_check(
                        m,
                        actor="user",
                        tool_id="audio.edl.render",
                        effect_kind="local_write",
                        targets=[str(out_target)],
                        risk_tier=1,
                        data_class="P0",
                        preview_plain=f"Render reversible audio edit list to {out_target.name}.",
                    )
                    if dec.verdict == "ESCALATE":
                        return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
                finally:
                    m.close()
                res = render_edl.render(session.output(out_target), audio_root, cancelled=session.cancelled)
                session.receipt("edl", "Audio export", {
                    "output_path": res["output_path"], "sha256": res["sha256"],
                    "source_sha256": res["source_sha256"], "ops": res["ops_applied"],
                })
                return {
                    "ok": True,
                    "edl_id": edl_id,
                    "ops": render_edl.preview_ops(),
                    "render": res,
                    "download": Path(res["output_path"]).name,
                }
            raise HTTPException(status_code=400, detail=f"unsupported audio edl action {action!r}")
        except (UnsafeAudioPathError, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except HTTPException:
            raise
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/audio/hum")
    async def audio_hum(request: Request):
        _require_user_actor(request, "M3: HIVE cannot run hum analysis on P0 audio")
        session = _audio_session(request)
        from scaffold.coordinator.f17_http import read_json
        body = await read_json(request, allow_empty=True, any_keys=True, max_bytes=_MAX_AUDIO_CONTROL_JSON)
        return await session.run(_audio_hum, body, hub)

    def _audio_hum(session, body):
        audio_root, audio_state = session.root, session.state
        src_raw = body.get("path") or audio_state.get("latest_track")
        if not src_raw:
            raise HTTPException(status_code=400, detail="no audio track loaded; upload audio first")
        try:
            src_resolved = validate_audio_path(str(src_raw), audio_root, must_exist=True)
            synth_loop = None
            if body.get("synth_loop", True):
                synth_dir = session.directory("hum_loops")
                synth_loop = session.output(synth_dir / f"loop-{secrets.token_hex(12)}.wav")
            res = analyze_hum(src_resolved, audio_root, synth_loop_path=synth_loop)
            notes = [{**n, "note": n["note_name"]} for n in res["notes"]]
            return {"ok": True, **{**res, "notes": notes}}
        except (UnsafeAudioPathError, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/audio/narration")
    async def audio_narration(request: Request):
        _require_user_actor(request, "M3: HIVE cannot run narration cleanup on P0 audio")
        session = _audio_session(request)
        from scaffold.coordinator.f17_http import read_json
        body = await read_json(request, allow_empty=True, any_keys=True, max_bytes=_MAX_AUDIO_CONTROL_JSON)
        return await session.run(_audio_narration, body, hub)

    def _audio_narration(session, body):
        from scaffold.voice.local_speech import SpeechUnavailable
        audio_root, audio_state = session.root, session.state
        src_raw = body.get("path") or audio_state.get("latest_track")
        if not src_raw:
            raise HTTPException(status_code=400, detail="no audio track loaded; upload audio first")
        clean = bool(body.get("clean", True))
        level = bool(body.get("level", True))
        caption = bool(body.get("caption", True))
        export_format = str(body.get("export_format") or "wav")
        try:
            src_resolved = validate_audio_path(str(src_raw), audio_root, must_exist=True)
            # A case-insensitive 64-bit tag leaves three more Win32 path units for caption sidecars.
            tag = base64.b32encode(secrets.token_bytes(8)).decode("ascii").rstrip("=").lower()
            out_dir = session.directory("narration") / tag
            m = open_membrane()
            try:
                dec = _firewall_check(
                    m,
                    actor="user",
                    tool_id="audio.narration",
                    effect_kind="local_write",
                    targets=[str(out_dir)],
                    risk_tier=1,
                    data_class="P0",
                    preview_plain=f"Clean, level, and caption {src_resolved.name} locally.",
                )
                if dec.verdict == "ESCALATE":
                    return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
            finally:
                m.close()
            res = process_narration(
                src_resolved,
                audio_root,
                out_dir=session.output(out_dir, directory=True),
                clean=clean,
                level=level,
                caption=caption,
                export_format=export_format,
                cancelled=session.cancelled,
            )
            srt_text = Path(res["srt_path"]).read_text(encoding="utf-8") if res.get("srt_path") else ""
            vtt_text = Path(res["vtt_path"]).read_text(encoding="utf-8") if res.get("vtt_path") else ""
            session.receipt("narration", "Narration export", {
                "output_audio_path": res["output_audio_path"], "output_sha256": res["output_sha256"],
                "source_sha256": res["source_sha256"], "export_format": export_format,
                "srt_path": res["srt_path"], "vtt_path": res["vtt_path"],
            })
            return {
                "ok": True,
                **res,
                "cleaned": clean,
                "level": "EBU R128" if level else "raw",
                "level_applied": bool(level),
                "captions": res["segments"],
                "srt": srt_text,
                "vtt": vtt_text,
            }
        except SpeechUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        except (UnsafeAudioPathError, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # ---- Focus 5 Sandbox, Learning, Tutor, Storyboard, Factory & Channels routes ----


    @app.get("/api/story/timeline")
    def story_timeline(request: Request):
        _require_user_actor(request, "M3: HIVE cannot query user storyboard timeline")
        ts = open_tasks()
        m = open_membrane()
        try:
            prov_rows = [
                dict(r)
                for r in m.conn.execute(
                    "SELECT id, ts, proposal_id, action, why_plain, rule_id, signals_json, override, override_ts "
                    "FROM ("
                    "SELECT id, ts, proposal_id, action, why_plain, rule_id, signals_json, override, override_ts "
                    "FROM provenance_log ORDER BY id DESC LIMIT 200"
                    ") ORDER BY id ASC"
                ).fetchall()
            ]
            sb = build_storyboard(task_records=ts.list_tasks(), provenance_rows=prov_rows)
            return {"ok": True, **sb, "end_marker": "End of timeline."}
        finally:
            ts.close()
            m.close()

    @app.post("/api/learning/optimize")
    async def learning_optimize(request: Request):
        _require_user_actor(request, "M3: HIVE cannot trigger recursive learning directly")
        feature_ticket = _f17_gates.motion_ticket()
        body = await _read_json_dict(request, allow_empty=True)
        learning = await _load_feature("scaffold.learning.recursive_loop", feature_ticket)
        raw_corrs = body.get("corrections")
        corrs = []
        if raw_corrs is not None:
            if not isinstance(raw_corrs, list) or not raw_corrs:
                raise HTTPException(status_code=400, detail="corrections must be a non-empty list")
            for idx, item in enumerate(raw_corrs):
                if not isinstance(item, dict):
                    raise HTTPException(status_code=400, detail=f"corrections[{idx}] must be an object")
                dom = str(item.get("domain") or "").strip()
                inp = str(item.get("input") or "")
                exp = str(item.get("expected") or "")
                if not dom or not inp or not exp:
                    raise HTTPException(status_code=400, detail=f"corrections[{idx}] requires non-empty domain, input, expected")
                try:
                    corrs.append(learning.Correction(dom, inp, exp))
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
        else:
            def usable():
                """Real corrections only, and only kinds with enough of them for a sealed test."""
                with closing(open_tasks()) as ts:
                    found = routes_self_tune.saved_corrections(ts)
                by_domain: dict[str, list] = {}
                for row in found:
                    with contextlib.suppress(ValueError):
                        by_domain.setdefault(row[0], []).append(learning.Correction(*row))
                return len(found), [c for cs in by_domain.values() if len({c.input for c in cs}) >= 6 for c in cs]

            have, corrs = await asyncio.to_thread(usable)
            if not corrs:
                return {"ok": True, "domain": None, "decisions": {}, "message": (
                    "You have not corrected anything yet, so there is nothing to learn. Nothing was changed." if not have else
                    f"I found {have} of your corrections. I need 6 different ones of the same kind. Nothing was changed.")}

        try:
            seed = int(body.get("seed", 0))
            n_trials = max(10, min(60, int(body.get("n_trials", 40))))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="invalid seed or n_trials") from exc

        ts = open_tasks()
        m = open_membrane()
        try:
            learner = learning.RecursiveLearner(ts.store, learning_signer(), seed=seed, n_trials=n_trials)
            decisions = learner.learn(corrs)
            first_domain = next(iter(decisions))
            kept = [dom for dom, dec in decisions.items() if dec.status == "promoted"]
            if kept:
                ts.store.set("learning/undo", [*(ts.store.get("learning/undo") or []), *kept][-50:])
            rank_val = m.rank()["rank"]
            return {
                "ok": True,
                "domain": first_domain,
                "rank": rank_val,
                "decisions": {
                    dom: {
                        "domain": dec.domain,
                        "status": dec.status,
                        "reason": dec.reason,
                        "active_genome": dec.active_genome,
                        "candidate_genome": dec.candidate_genome,
                        "candidate_holdout_score": dec.candidate_holdout_score,
                        "incumbent_holdout_score": dec.incumbent_holdout_score,
                        "dev_score": dec.dev_score,
                        "holdout_seal": dec.holdout_seal,
                    }
                    for dom, dec in decisions.items()
                },
                "incumbent": learner.incumbent(first_domain),
                "chain_valid": len(learner.verify_chain(first_domain)) == 0,
            }
        except (ValueError, PermissionError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            ts.close()
            m.close()

    @app.post("/api/learning/rollback")
    async def learning_rollback(request: Request):
        _require_user_actor(request, "M3: HIVE cannot roll back learned recipes directly")
        feature_ticket = _f17_gates.motion_ticket()
        body = await _read_json_dict(request, allow_empty=True)
        learning = await _load_feature("scaffold.learning.recursive_loop", feature_ticket)
        ts = open_tasks()
        try:
            learned = ts.store.get("learning/undo") or []   # what was kept, oldest first
            domain = str(body.get("domain") or (learned[-1] if learned else "")).strip()
            learner = learning.RecursiveLearner(ts.store, learning_signer())
            back = learner.step_back(domain, "owner") if domain else None
            if back is None:
                return {"ok": True, "domain": domain or None, "rolled_back": False,
                        "message": "Nothing has been learned yet, so there is nothing to undo."}
            if domain in learned:
                del learned[len(learned) - 1 - learned[::-1].index(domain)]
                ts.store.set("learning/undo", learned)
            return {"ok": True, "domain": domain, "rolled_back": True, "incumbent": back,
                    "chain_valid": len(learner.verify_chain(domain)) == 0,
                    "message": f"Undone. I no longer use the last thing I learned about: {domain.replace('_', ' ')}."}
        except HTTPException:
            raise
        except (ValueError, PermissionError, KeyError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            ts.close()

    @app.post("/api/sandbox/check")
    async def sandbox_check(request: Request):
        _require_user_actor(request, "M3: HIVE cannot query sandbox policy probe directly")
        body = await _read_json_dict(request, allow_empty=True)
        target = str(body.get("target") or "").strip()
        effect_kind = str(body.get("effect_kind") or "read").strip()
        data_class = str(body.get("data_class") or "P1").strip()
        if effect_kind not in ("read", "local_write", "outbound", "money"):
            raise HTTPException(status_code=400, detail=f"invalid effect_kind {effect_kind!r}")
        if data_class not in VALID_DATA_CLASSES:
            raise HTTPException(status_code=400, detail=f"invalid data_class {data_class!r}")
        raw_rt = body.get("risk_tier", 0)
        if isinstance(raw_rt, bool):
            raise HTTPException(status_code=400, detail="risk_tier must be an integer in [0, 3]")
        try:
            risk_tier = int(raw_rt)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="risk_tier must be an integer in [0, 3]") from exc
        if not 0 <= risk_tier <= 3:
            raise HTTPException(status_code=400, detail="risk_tier must be in [0, 3]")

        try:
            prop = ActionProposal(
                id=f"ap-{secrets.token_hex(8)}",
                task_id="sandbox.check",
                source="user",
                tool_id="sandbox.check",
                effect_kind=effect_kind,  # type: ignore[arg-type]
                targets=[target] if target else [],
                risk_tier=risk_tier,
                data_class=data_class,  # type: ignore[arg-type]
                preview_plain=f"Sandbox check for {target or effect_kind}",
                reversible=True,
            )
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        m = open_membrane()
        try:
            fw = EffectFirewall(membrane=m, allowed_roots=(str(state_root),))
            fw_dec, cedar_dec = gate_action(prop, fw, m.control_state(), workspace_roots=(state_root,))
        finally:
            m.close()

        confined = (sandbox_confine_path(target, state_root) is not None) if target else True
        if focus5_state["toolhive_cache"] is None:
            focus5_state["toolhive_cache"] = verify_toolhive()
        if focus5_state["srt_win_cache"] is None:
            focus5_state["srt_win_cache"] = srt_win_status()
        allowed = bool(cedar_dec.allowed and fw_dec.verdict == "ALLOW")
        ok = bool(allowed and (confined or effect_kind == "outbound"))
        return {
            "ok": ok,
            "allowed": allowed,
            "confined": confined,
            "firewall": fw_dec.model_dump(),
            "cedar": {
                "allowed": cedar_dec.allowed,
                "explicit_forbid": cedar_dec.explicit_forbid,
                "policy_ids": cedar_dec.policy_ids,
                "why_plain": cedar_dec.why_plain,
            },
            "why_plain": cedar_dec.why_plain,
            "toolhive": focus5_state["toolhive_cache"],
            "srt_win": focus5_state["srt_win_cache"],
        }

    @app.get("/api/skills/list")
    def skills_list(request: Request):
        _require_user_actor(request, "M3: HIVE cannot enumerate user skill packs directly")
        res = load_anthropic_skills()
        skills = [
            {
                "name": s["name"],
                "description": s.get("description", ""),
                "sha256": s["sha256"],
                "label": f"{s['sidecar']['capability_id']} · {s['sha256'][:8]}",
            }
            for s in res["skills"]
        ]
        return {"ok": True, "count": res["count"], "skills": skills, "end_marker": "End of skills."}

    @app.get("/api/factory/catalog")
    def factory_catalog(request: Request, q: str = "", limit: int = 50, offset: int = 0):
        _require_user_actor(request, "M3: HIVE cannot query factory catalog directly")
        if focus5_state["catalog_cache"] is None:
            summary_full = verify_catalog_bindings()
            focus5_state["catalog_cache"] = {
                "verified_count": summary_full["verified_count"],
                "operation_count": summary_full["operation_count"],
                "blocked_count": summary_full["blocked_count"],
                "verification": summary_full["verification"],
                "total_catalog_rows": summary_full["total_catalog_rows"],
                "coverage_pct": summary_full["coverage_pct"],
                "gate_passed": summary_full["gate_passed"],
            }
        summary = focus5_state["catalog_cache"]
        capped = max(1, min(200, int(limit)))
        matches = search_verified_catalog(q)
        start = max(0, offset)
        items = matches[start:start + capped]
        from .creator_catalog import creator_engines
        from .tool_requests import REQUESTS
        for item in items:
            guide = REQUESTS.get(item["id"])
            if guide and item.get("availability") != "blocked":
                item["prompt"], item["attachments"] = guide
        return {
            "creator_engines": creator_engines() if not q and start == 0 else [],
            "ok": True,
            "count": summary["verified_count"],
            "operation_count": summary["operation_count"],
            "blocked_count": summary["blocked_count"],
            "verification": summary["verification"],
            "matching": len(matches),
            "total": summary["total_catalog_rows"],
            "coverage_pct": summary["coverage_pct"],
            "gate_passed": summary["gate_passed"],
            "items": items,
        }

    @app.post("/api/tutor/lesson")
    async def tutor_lesson(request: Request):
        _require_user_actor(request, "M3: HIVE cannot start user tutor sessions directly")
        feature_ticket = _f17_gates.motion_ticket()
        body = await _read_json_dict(request, allow_empty=True)
        topic = str(body.get("topic") or "linear").strip().lower()
        tutor = await _load_feature("scaffold.learning.tutor_engine", feature_ticket)
        if topic in TUTOR_KINDS:
            kind = topic
        elif "quad" in topic:
            kind = "quadratic"
        elif "deriv" in topic or "calc" in topic:
            kind = "derivative"
        elif "integ" in topic:
            kind = "integral"
        elif "expand" in topic or "alg" in topic:
            kind = "expand"
        else:
            kind = "linear"

        m = open_membrane()
        try:
            session = tutor.TutorSession(m, seed=focus5_state["tutor_seed"])
            focus5_state["tutor_seed"] += 1
            prob = session.start_problem(kind)
            steps = session.show_me_how(prob["problem_id"]) if body.get("show_me_how", True) else None
            verif = session.submit_answer(prob["problem_id"], str(body["answer"])) if body.get("answer") is not None else None
            pub_view = session.ledger.public_view(session.habit_id)
            return {
                "ok": True,
                "topic": topic or kind,
                "kind": kind,
                "problem": prob,
                "walkthrough": steps,
                "verification": verif,
                "rank": m.rank()["rank"],
                "scaffolding": pub_view,
            }
        finally:
            m.close()

    @app.post("/api/factory/mesh")
    async def factory_mesh(request: Request):
        _require_user_actor(request, "M3: HIVE cannot write factory mesh artifacts directly")
        if legacy_media is None:
            raise HTTPException(status_code=503, detail=legacy_unavailable)
        body = await _read_json_dict(request, allow_empty=True)
        kind = str(body.get("kind") or "box").strip().lower()
        if kind not in ("box", "cube", "cylinder", "sphere", "icosphere", "cone", "capsule"):
            raise HTTPException(status_code=400, detail=f"unsupported mesh kind {kind!r}")
        fmt = str(body.get("format") or "stl").strip().lower().lstrip(".")
        if fmt not in ("stl", "obj", "glb"):
            raise HTTPException(status_code=400, detail=f"unsupported mesh format {fmt!r}")
        params = body.get("params")
        if params is not None and not isinstance(params, dict):
            raise HTTPException(status_code=400, detail="params must be an object")

        out_path = (factory_root / f"mesh-{kind}-{secrets.token_hex(4)}.{fmt}").resolve()
        m = open_membrane()
        try:
            dec = _firewall_check(
                m,
                actor="user",
                tool_id="factory.mesh",
                effect_kind="local_write",
                targets=[str(out_path)],
                risk_tier=1,
                data_class="P1",
                preview_plain=f"Build parametric {kind} CAD mesh inside factory workspace.",
            )
            if dec.verdict == "ESCALATE":
                return JSONResponse(status_code=202, content={"ok": False, "escalated": True, "decision": dec.model_dump()})
        finally:
            m.close()
        try:
            mesh = legacy_media.cad_create_solid(kind, params)
            info = legacy_media.cad_inspect_mesh(mesh)
            exp = legacy_media.cad_export_mesh(mesh, out_path, factory_root)
            return {"ok": True, "kind": kind, "mesh": info, "export": exp}
        except legacy_media.UnsafeMediaPathError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/harmonia/coach/check")
    async def harmonia_coach_check(request: Request):
        _require_user_actor(request, "M3: HIVE cannot query coach lane boundary directly")
        body = await _read_json_dict(request)
        lane = str(body.get("lane") or "learning").strip().lower()
        if lane not in coach_archetypes:
            raise HTTPException(status_code=400, detail=f"unknown coach lane {lane!r}")
        prompt = str(body.get("prompt") or "").strip()
        if not prompt:
            raise HTTPException(status_code=400, detail="prompt is required")
        data_class = str(body.get("data_class") or "P1").strip()
        if data_class not in VALID_DATA_CLASSES:
            raise HTTPException(status_code=400, detail=f"invalid data_class {data_class!r}")
        raw_coach_rt = body.get("risk_tier", 0)
        if isinstance(raw_coach_rt, bool):
            raise HTTPException(status_code=400, detail="risk_tier must be an integer")
        try:
            risk_tier = int(raw_coach_rt)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="risk_tier must be an integer") from exc

        m = open_membrane()
        try:
            res = check_coach_lane(coach_archetypes[lane], prompt, data_class=data_class, risk_tier=risk_tier, membrane=m)
            return {"ok": bool(res.get("allowed", False)), "allowed": bool(res.get("allowed", False)), "lane": lane, "result": res}
        finally:
            m.close()

    @app.post("/api/harmonia/ambient")
    async def harmonia_ambient(request: Request):
        _require_user_actor(request, "M3: HIVE cannot mutate ambient controls directly")
        body = await _read_json_dict(request)
        action = str(body.get("action") or "").strip().lower()
        m = open_membrane()
        try:
            ctrl = AmbientController(m, ambient_dir, apply_os=False)
            if action == "dim":
                res = ctrl.set(actor="user", reason="ui_dim", night_light_k=2700, brightness_pct=45)
            elif action == "undo":
                res = ctrl.undo(actor="user")
            elif action == "set":
                changes = body.get("changes")
                if not isinstance(changes, dict) or not changes:
                    raise HTTPException(status_code=400, detail="changes object is required")
                res = ctrl.set(actor="user", reason="ui_set", **changes)
            else:
                raise HTTPException(status_code=400, detail=f"unsupported ambient action {action!r}")
            return {"ok": True, "action": action, "apply_os": ctrl.apply_os, "state": ctrl.state(), "result": res}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            m.close()

    @app.post("/api/harmonia/audit")
    async def harmonia_audit(request: Request):
        _require_user_actor(request, "M3: HIVE cannot trigger hands-free audit directly")
        await _read_json_dict(request, allow_empty=True)
        audit = run_handsfree_14_loop_audit(workdir=state_root / "audit_runs")
        passed = int(audit["passed"])
        total = int(audit["total"])
        return {
            "ok": passed == total,
            "total": total,
            "passed": passed,
            "handsfree_level": audit["handsfree_level"],
            "severity": "pass" if passed == total else "warn",
            "audit": audit,
        }

    @app.post("/api/harmonia/maintenance/tick")
    async def harmonia_maintenance_tick(request: Request):
        _require_user_actor(request, "M3: HIVE cannot run maintenance scheduler directly")
        body = await _read_json_dict(request, allow_empty=True)
        next_t = step = None
        if body.get("now") is not None:
            try:
                next_t = float(body["now"])
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="now must be a number") from exc
            if not math.isfinite(next_t) or next_t < maint_clock["t"]:
                raise HTTPException(status_code=400, detail="now must be a finite non-decreasing timestamp")
        else:
            try:
                step = float(body.get("advance_ticks", 2))
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="advance_ticks must be numeric") from exc
            if not math.isfinite(step) or step < 1 or step > 1000:
                raise HTTPException(status_code=400, detail="advance_ticks must be in [1, 1000]")
        return await asyncio.to_thread(_maintenance_tick, step, next_t)

    maint_lock = threading.Lock()

    def _maintenance_tick(step: float | None, now: float | None = None) -> dict[str, Any]:
        """One beat of the maintenance clock, from the route above or from the quiet background loop."""
        with maint_lock, closing(open_membrane()) as m:
            maint_clock["t"] = max(maint_clock["t"], now) if step is None else maint_clock["t"] + step
            sched = focus5_state["maint_scheduler"]
            if sched is None:
                maint_clock_init = maint_clock["t"]
                maint_clock["t"] = 0.0
                sched = MaintenanceScheduler(m, tick_seconds=1.0, clock=lambda: maint_clock["t"])
                focus5_state["maint_scheduler"] = sched
                maint_clock["t"] = maint_clock_init
            sched.membrane = m
            try:
                ran = sched.tick()
            finally:
                sched.membrane = None
            return {"ok": True, "tick": sched.last_tick, "events": ran}

    @app.post("/api/harmonia/laya/advise")
    async def harmonia_laya_advise(request: Request):
        _require_user_actor(request, "M3: HIVE cannot invoke Laya advisory gate directly")
        body = await _read_json_dict(request)
        raw_prop = body.get("proposal") if isinstance(body.get("proposal"), dict) else body
        try:
            prop_payload = dict(raw_prop)
            prop_payload.setdefault("id", f"ap-{secrets.token_hex(8)}")
            prop_payload.setdefault("task_id", "laya.advise")
            prop_payload.setdefault("source", "user")
            prop_payload.setdefault("reversible", True)
            prop = ActionProposal.model_validate(prop_payload)
            base_url = validate_laya_base(str(body.get("base") or "http://127.0.0.1:8791"))
        except (ValidationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        m = open_membrane()
        try:
            fw_dec = EffectFirewall(membrane=m, allowed_roots=(str(state_root),)).evaluate(prop)
            gate = LayaGate(m, base=base_url)
            dec = gate.advise(prop, fw_dec)
            return {"ok": True, "firewall": fw_dec.model_dump(), "decision": dec.model_dump()}
        finally:
            m.close()

    # =========================================================================
    # Stage 6 (Multi-Profile, Declarative Covers M61, Planning) & V4 Integration
    # ALL imports below are strictly lazy so importing server.py pulls in ZERO
    # scaffold.v4_* or scaffold.stage6 modules at import time.
    # =========================================================================
    from collections import deque as _deque

    _AGUI_RING: _deque[dict[str, Any]] = _deque(maxlen=64)
    _v4_actor_var: ContextVar[str] = ContextVar("_v4_actor", default="hive")
    _stage6_lock = threading.RLock()
    from scaffold.coordinator.f17_http import F17Gates
    _f17_gates = F17Gates(lock=_stage6_lock)  # Focus 17: the only instance (FOCUS17-PLAN.md section 3.1)
    _forge_lock = threading.RLock()
    _lazy: dict[str, Any] = {
        "agui_gw": None,
        "profiles": None,
        "covers": None,
        "meals": None,
        "mom": None,
        "daily": None,
        "projects": None,
        "forge": None,
        "app_servers": {},
        "episodes": None,
        "trust": None,
        "ledger": None,
        "router": None,
        "keys": None,
        "guest_session_id": None,
        "retention": None,
        "safe_mode": None,
        "provenance_deps": None,
        "calibration": None,
        "needs_you": None,
        "sensors": None,
        "onboarding": None,
        "capability_smoke": None,
        "reforge": None,
        "recipe_graph": None,
        "slot_labels": None,
        "device_mesh": None,
        "windows_ops": None,
        "w12_smoke": None,
        "adapter_foundry": None,
        "compounding": None,
        "sidetasks": None,
    }

    def _on_hub_event_for_agui(ev: dict[str, Any]) -> None:
        gw = _lazy["agui_gw"]
        if gw is None:
            _AGUI_RING.append(dict(ev))
            return
        src = str(ev.get("type") or "custom")
        gw.emit(src, payload=dict(ev))

    hub.listeners.append(_on_hub_event_for_agui)

    def _get_agui_gw():
        with _forge_lock:
            if _lazy["agui_gw"] is None:
                from scaffold.v4_runtime.agui_gateway import AgUiGateway
                gw = AgUiGateway()
                while _AGUI_RING:
                    raw_ev = _AGUI_RING.popleft()
                    gw.emit(str(raw_ev.get("type") or "custom"), payload=dict(raw_ev))
                _lazy["agui_gw"] = gw
            return _lazy["agui_gw"]

    def _get_v4_keys():
        with _forge_lock:
            if _lazy["keys"] is None:
                from scaffold.v4_governance.trust_ladder import (
                    Ed25519Verifier,
                    _check_key_path,
                    generate_host_key,
                    load_host_key,
                )
                keys_dir = (state_root / "v4_keys").resolve()
                keys_dir.mkdir(parents=True, exist_ok=True)
                store_key_path = keys_dir / "store_ed25519.key"
                user_key_path = keys_dir / "user_ed25519.key"
                ep_key_path = keys_dir / "episode_ed25519.key"
                forbidden = (state_root / "v4_workspace", state_root / "v4_scratch")
                ext_pub_env = os.environ.get("HIVE_USER_GRANT_PUBKEY_PATH", "").strip()
                for kp in ((store_key_path, ep_key_path) if ext_pub_env else (store_key_path, user_key_path, ep_key_path)):
                    if not kp.exists():
                        generate_host_key(kp, forbidden_roots=forbidden)
                store_signer = load_host_key(store_key_path, forbidden_roots=forbidden)
                ep_signer = load_host_key(ep_key_path, forbidden_roots=forbidden)
                if ext_pub_env:
                    from cryptography.hazmat.primitives import serialization
                    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
                    pub_path = _check_key_path(Path(ext_pub_env), forbidden)
                    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
                    fd = os.open(str(pub_path), flags)
                    with os.fdopen(fd, "rb") as fh:
                        raw_pub = fh.read()
                    pub = serialization.load_pem_public_key(raw_pub)
                    if not isinstance(pub, Ed25519PublicKey):
                        raise ValueError("HIVE_USER_GRANT_PUBKEY_PATH must be an Ed25519 PEM public key")
                    user_verifier = Ed25519Verifier(pub)
                    if user_verifier.public_bytes == store_signer.verifier.public_bytes:
                        raise ValueError("external user grant public key must differ from store key")
                    user_signer = None
                    custody = "external_pubkey"
                else:
                    user_signer = load_host_key(user_key_path, forbidden_roots=forbidden)
                    user_verifier = user_signer.verifier
                    custody = "host_local_file"
                _lazy["keys"] = {
                    "store_signer": store_signer,
                    "store_verifier": store_signer.verifier,
                    "user_signer": user_signer,
                    "user_verifier": user_verifier,
                    "user_key_custody": custody,
                    "episode_signer": ep_signer,
                    "episode_verifier": ep_signer.verifier,
                }
            return _lazy["keys"]

    def _get_v4_episodes():
        with _forge_lock:
            if _lazy["episodes"] is None:
                from scaffold.v4_governance.episodes_and_reports import EpisodeLogger
                ep_db = state_root / "v4_episodes.sqlite"
                _lazy["episodes"] = EpisodeLogger(
                    ep_db,
                    _get_v4_keys()["episode_signer"],
                )
            return _lazy["episodes"]

    def _get_v4_trust():
        with _forge_lock:
            if _lazy["trust"] is None:
                from scaffold.v4_governance.trust_ladder import TrustRegistry
                ks = _get_v4_keys()
                _lazy["trust"] = TrustRegistry(
                    state_root / "v4_trust.sqlite",
                    store_verifier=ks["store_verifier"],
                    user_verifier=ks["user_verifier"],
                )
            return _lazy["trust"]

    def _get_v4_ledger():
        with _forge_lock:
            if _lazy["ledger"] is None:
                from scaffold.v4_governance.sqlite_ledger import SqliteUsageLedger
                _lazy["ledger"] = SqliteUsageLedger(
                    state_root / "v4_usage_ledger.sqlite",
                    budget_usd=0.0,
                )
            return _lazy["ledger"]

    def _get_v4_retention():
        with _forge_lock:
            if _lazy["retention"] is None:
                from scaffold.v4_governance.retention import RetentionStore
                _lazy["retention"] = RetentionStore(state_root / "v4_retention.sqlite")
            return _lazy["retention"]

    def _get_v4_safe_mode():
        with _forge_lock:
            if _lazy["safe_mode"] is None:
                from scaffold.v4_governance.safe_mode import SafeModeCoordinator
                _lazy["safe_mode"] = SafeModeCoordinator(state_root / "v4_safe_mode.json")
            return _lazy["safe_mode"]

    def _get_v4_provenance_deps():
        with _forge_lock:
            if _lazy["provenance_deps"] is None:
                from scaffold.v4_governance.provenance_invalidation import ProvenanceInvalidationStore
                _lazy["provenance_deps"] = ProvenanceInvalidationStore(state_root / "v4_provenance_deps.sqlite")
            return _lazy["provenance_deps"]

    def _get_v4_calibration():
        with _forge_lock:
            if _lazy["calibration"] is None:
                from scaffold.v4_governance.verifier_calibration import VerifierCalibrationStore
                _lazy["calibration"] = VerifierCalibrationStore(state_root / "v4_calibration.sqlite")
            return _lazy["calibration"]

    def _get_v4_needs_you():
        with _forge_lock:
            if _lazy["needs_you"] is None:
                from scaffold.v4_governance.needs_you_and_sensors import NeedsYouQueue
                _lazy["needs_you"] = NeedsYouQueue(state_root / "v4_needs_you.sqlite")
            return _lazy["needs_you"]

    def _get_v4_sensors():
        with _forge_lock:
            if _lazy["sensors"] is None:
                from scaffold.v4_governance.needs_you_and_sensors import SensorContract
                _lazy["sensors"] = SensorContract(state_root / "v4_sensors.json")
            return _lazy["sensors"]

    def _kill_sensors_safe(reason: str) -> dict[str, Any]:
        try:
            # F17: disable_camera closes the motion gate first (no I/O), then writes the store under store_lock.
            return _f17_gates.disable_camera(reason, lambda: _get_v4_sensors().kill_switch(actor="user", reason=reason))
        except Exception as exc:  # noqa: BLE001 - stop paths must never fail on sensor store I/O
            return {"killed": False, "error": f"{type(exc).__name__}: {exc}"}

    def _get_stage6_onboarding():
        with _stage6_lock:
            if _lazy["onboarding"] is None:
                from scaffold.stage6.onboarding import OnboardingStore
                _lazy["onboarding"] = OnboardingStore(state_root / "stage6_onboarding.sqlite")
            return _lazy["onboarding"]

    def _get_v4_capability_smoke():
        with _forge_lock:
            if _lazy["capability_smoke"] is None:
                from scaffold.v4_governance.capability_smoke import CapabilitySmokeStore
                _lazy["capability_smoke"] = CapabilitySmokeStore(state_root / "v4_capability_smoke.sqlite")
            return _lazy["capability_smoke"]

    def _get_v4_reforge():
        with _forge_lock:
            if _lazy["reforge"] is None:
                from scaffold.v4_governance.reforge_gate import ReforgeGate
                ks = _get_v4_keys()
                ws = (state_root / "v4_reforge_workspace").resolve()
                ws.mkdir(parents=True, exist_ok=True)
                _lazy["reforge"] = ReforgeGate(
                    state_root / "v4_reforge.sqlite",
                    user_verifier=ks["user_verifier"],
                    store_verifier=ks["store_verifier"],
                    allowed_workspace_roots=(ws,),
                )
            return _lazy["reforge"]

    def _get_v4_recipe_graph():
        with _forge_lock:
            if _lazy["recipe_graph"] is None:
                from scaffold.learning.recipe_graph import RecipeGraphRegistry
                _lazy["recipe_graph"] = RecipeGraphRegistry(state_root / "v4_recipe_graph.sqlite")
            return _lazy["recipe_graph"]

    def _get_stage6_slot_labels():
        with _stage6_lock:
            if _lazy["slot_labels"] is None:
                from scaffold.stage6.pack_and_slots import SlotLabelStore
                _lazy["slot_labels"] = SlotLabelStore(state_root / "stage6_slot_labels.sqlite")
            return _lazy["slot_labels"]

    def _get_v4_device_mesh():
        with _forge_lock:
            if _lazy["device_mesh"] is None:
                from scaffold.v4_runtime.device_mesh import DeviceMeshStore
                _lazy["device_mesh"] = DeviceMeshStore(state_root / "v4_device_mesh.sqlite")
            return _lazy["device_mesh"]

    def _get_v4_windows_ops():
        with _forge_lock:
            if _lazy["windows_ops"] is None:
                from scaffold.v4_governance.windows_ops import PortableInstallManager
                _lazy["windows_ops"] = PortableInstallManager()
            return _lazy["windows_ops"]

    def _get_v4_w12_smoke():
        with _forge_lock:
            if _lazy["w12_smoke"] is None:
                from scaffold.v4_governance.capability_smoke_w12 import W12CoverageSmokeStore
                _lazy["w12_smoke"] = W12CoverageSmokeStore(state_root / "v4_capability_smoke_w12.sqlite")
            return _lazy["w12_smoke"]

    def _load_w12_publish_inputs():
        if _is_guest_active():
            return None, None
        smoke_db = state_root / "v4_capability_smoke_w12.sqlite"
        tip_anchor = state_root / "v4_capability_smoke_w12.sqlite.tip_anchor"
        with _forge_lock:
            smoke_exists = smoke_db.exists()
            anchor_exists = tip_anchor.exists()
            if smoke_exists and smoke_db.stat().st_size == 0:
                raise HTTPException(status_code=503, detail="W12 coverage store is empty/corrupt")
            if _lazy["w12_smoke"] is None and not smoke_exists and not anchor_exists:
                return None, None
            store = _get_v4_w12_smoke()
            return store.to_flat_projection_overrides(), store.evidence_index()

    def _get_v4_adapter_foundry():
        with _forge_lock:
            if _lazy["adapter_foundry"] is None:
                from scaffold.gateway.adapter_foundry import AdapterFoundryRegistry
                ks = _get_v4_keys()
                _lazy["adapter_foundry"] = AdapterFoundryRegistry(
                    state_root / "v4_adapter_foundry.sqlite",
                    user_verifier=ks["user_verifier"],
                    store_verifier=ks["store_verifier"],
                )
            return _lazy["adapter_foundry"]

    def _get_v4_compounding():
        with _forge_lock:
            if _lazy["compounding"] is None:
                from scaffold.learning.compounding_harness import CompoundingHarnessStore
                _lazy["compounding"] = CompoundingHarnessStore(state_root / "v4_compounding.sqlite")
            return _lazy["compounding"]

    def _get_stage6_sidetasks():
        with _stage6_lock:
            if _lazy["sidetasks"] is None:
                from scaffold.stage6.side_tasks_and_drafts import SideTaskAndDraftStore
                _lazy["sidetasks"] = SideTaskAndDraftStore(state_root / "stage6_sidetasks.sqlite")
            return _lazy["sidetasks"]

    _seen_hardware_stop = None

    def _record_own_stop_marker(path: Path | None) -> None:
        nonlocal _seen_hardware_stop
        if path is None or _native_stop.clearing():
            return
        try:
            current = "in memory" if _native_stop.in_memory() else _native_stop.stamp(path)
        except (OSError, _native_stop.StaleStop):
            return
        if current is not None:
            with _stage6_lock:
                _seen_hardware_stop = current

    def _hardware_stop() -> bool:
        """Fence work once per marker, including a marker left across a restart."""
        nonlocal _seen_hardware_stop
        from scaffold.coordinator import native_stop

        path = native_stop.marker_for(state_root)
        if path is None:
            return False
        try:
            # The marks in memory first: the drive may hang.
            current = "in memory" if native_stop.in_memory() else native_stop.stamp(path)
        except (OSError, native_stop.StaleStop):
            current = "unverified"  # Unreadable, replaced or invalid files cannot authorize a release.
        # Asked after the marks. The marks that a clear takes away one by one are no new STOP: that would call off the clear itself.
        if native_stop.clearing():
            return True
        with _stage6_lock:
            if current is not None and current != _seen_hardware_stop:
                _f17_gates.close_motion("global_stop", bump_stop=_in_flight_stops() == 0)
            _seen_hardware_stop = current
        return current is not None

    def _is_stop_latched() -> bool:
        if _hardware_stop():
            return True
        mm = open_membrane()
        try:
            latched = bool(mm.control_state().get("stop_latched")) or _hardware_stop()
        except Exception:
            mm.close()
            raise
        try:
            mm.close()
        except Exception as exc:  # noqa: BLE001 - the answer is already read; a close error must not block a spoken STOP
            logging.getLogger(__name__).warning("membrane close after STOP check failed: %s", type(exc).__name__)
        return latched

    def _is_guest_active() -> bool:
        with _stage6_lock:
            return bool(_lazy["profiles"] is not None and _lazy["profiles"].guest_active)

    def _record_stage6_task(goal: str, summary: dict[str, Any]) -> None:
        with _stage6_lock:
            if _lazy["profiles"] is not None and _lazy["profiles"].guest_active:
                return
            ts = open_tasks()
            try:
                ts.record_operation_task(kind="stage6", goal=goal, role_id="plan", summary=summary)
            finally:
                ts.close()

    def _get_stage6_profiles():
        with _stage6_lock:
            if _lazy["profiles"] is None:
                from scaffold.stage6.profiles import ProfileManager
                pdir = (state_root / "stage6_profiles").resolve()
                pdir.mkdir(parents=True, exist_ok=True)
                first_setup = not (pdir / "profiles.sqlite").exists()
                pm = ProfileManager(pdir, passphrase=passphrase)
                if not pm.guest_active and not pm.list_profiles():
                    from scaffold.stage6.comms_vault import comms_vault_path
                    legacy = comms_vault_path(state_root / "f13_comms" / "comms_vault_default.sqlite")
                    pid = pm.create_profile("Default", kind="adult", prefs={"reading_level": "standard"},
                                            boundaries={"data_class_max": "P1"}, actor="user",
                                            bootstrap_legacy_comms=first_setup and legacy.is_file())
                    _f17_gates.profile_changing("profile_init")  # F17 r3 I18
                    pm.switch_active(pid, actor="user")
                _lazy["profiles"] = pm
            return _lazy["profiles"]

    def _get_stage6_covers():
        with _stage6_lock:
            if _lazy["covers"] is None:
                from scaffold.stage6.covers import CoverStore
                cdir = (state_root / "stage6_covers").resolve()
                cdir.mkdir(parents=True, exist_ok=True)
                _lazy["covers"] = CoverStore(cdir)
            return _lazy["covers"]

    def _get_stage6_planning():
        with _stage6_lock:
            if _lazy["meals"] is None:
                from scaffold.stage6.planning import DailyPlanner, MealPlanner, MomResourceCatalog, ProjectPlanner
                pdir = (state_root / "stage6_planning").resolve()
                pdir.mkdir(parents=True, exist_ok=True)
                _lazy["meals"] = MealPlanner(pdir)
                _lazy["mom"] = MomResourceCatalog()
                _lazy["daily"] = DailyPlanner()
                _lazy["projects"] = ProjectPlanner(pdir)
            return _lazy["meals"], _lazy["mom"], _lazy["daily"], _lazy["projects"]

    def _assert_not_guest_planning() -> None:
        with _stage6_lock:
            if _lazy["profiles"] is not None and _lazy["profiles"].guest_active:
                raise HTTPException(
                    status_code=403,
                    detail="guest session active: household planning records are sealed",
                )

    def _active_profile_boundaries() -> dict[str, Any]:
        with _stage6_lock:
            if _lazy["profiles"] is None and (state_root / "stage6_profiles" / "profiles.sqlite").exists():
                _get_stage6_profiles()
            if _lazy["profiles"] is not None:
                if _lazy["profiles"].guest_active:
                    return {"data_class_max": "P0", "allow_remote": False}
                active = _lazy["profiles"].active_profile() or {}
                return dict(active.get("boundaries") or {"data_class_max": "P1"})
            return {"data_class_max": "P1"}

    def _hive_interactive(job=None):
        """hive.gpu_swap.interactive with the Basalt lane state this machine reports. Raises without that HIVE."""
        from hive import gpu_swap

        from scaffold.gateway import big_model

        tool, lane, _ = big_model.declaration()
        state = "off"
        if big_model._state_path(tool).exists():
            state = "ready" if big_model._live_problem(big_model._health(lane), lane) is None else "loading"
        media, member = (big_model._state_path(tool).with_name(f"hexgenie-{n}-lane.json") for n in ("media", "lms"))
        # The card is taken: no request may make LM Studio load a model beside it. A member HIVE started itself is in HIVE's own state.
        try:
            by_hand = member.exists() and not json.loads(member.read_text(encoding="utf-8")).get("owner")
        except (OSError, ValueError, AttributeError):  # unreadable: assume it is held
            by_hand = True
        if media.exists() or by_hand:
            state = "loading"
        return gpu_swap.interactive(state, job=job)

    @contextlib.contextmanager
    def _v4_local_choice():
        """The hive picks the local model; a request uses what is running now and falls back to live llama-swap (:8080)."""
        from scaffold.gateway.local_llm_fallback import loopback_port_open, probe_llama_swap, resolve_live_choice
        cm = None
        picked_choice = None
        try:
            # Fast path (<5ms): when LM Studio (:1234) is offline and no Basalt/media lane holds the GPU,
            # use live llama-swap (:8080) immediately instead of waiting on Windows :1234 TCP timeout.
            if not loopback_port_open("http://127.0.0.1:1234/v1"):
                from scaffold.gateway import big_model
                tool, _, _ = big_model.declaration()
                base_p = big_model._state_path(tool)
                lanes_busy = any(base_p.with_name(n).exists() for n in (base_p.name, "hexgenie-media-lane.json", "hexgenie-lms-lane.json"))
                if not lanes_busy:
                    swap = probe_llama_swap()
                    if swap is not None:
                        picked_choice = resolve_live_choice(None)
            if picked_choice is None:
                from scaffold.v4_runtime.router import LOCAL_JOB
                cm = _hive_interactive(job=LOCAL_JOB.get())
                picked = cm.__enter__()
                picked_choice = resolve_live_choice(picked)
        except Exception as exc:  # noqa: BLE001 - an older or broken HIVE checkout must not take the router down
            logging.getLogger(__name__).warning("hive model choice unavailable: %s: %s", type(exc).__name__, exc)
            if cm is not None:
                cm.__exit__(*sys.exc_info())
                cm = None
            router = _lazy["router"]
            picked_choice = resolve_live_choice({"endpoint": router.endpoint, "model": router.model,
                                                 "reason": "hive_choice_unavailable", "preferred": None})
        if cm is None:
            yield picked_choice
            return
        try:
            yield picked_choice
        except BaseException:
            if not cm.__exit__(*sys.exc_info()):
                raise
        else:
            cm.__exit__(None, None, None)

    def _get_v4_router():
        with _forge_lock:
            if _lazy["router"] is None:
                from scaffold.v4_runtime.router import DirectRouter
                _lazy["router"] = DirectRouter(
                    ledger=_get_v4_ledger(),
                    profile_boundaries=_active_profile_boundaries(),
                    resolve_local=local_models.choice if local_models else _v4_local_choice,
                    **({"transport": local_models.transport(), "timeout_s": 600.0} if local_models else {}),
                    respect_voice_priority=True,
                    confidence_threshold=lambda: tuner.value(self_tune.CUTOFF),
                    on_why=tuner.note_answer,
                    skills={
                        "echo_status": lambda txt: (
                            {"status": "ready", "mode": "zero-model"}
                            if str(txt).strip().lower() in ("status", "health")
                            else None
                        )
                    },
                )
                _lazy["router"].explain = local_models.explain if local_models else None
            return _lazy["router"]

    _PANTRY_ALIASES: dict[str, tuple[str, float]] = {
        "rice": ("rice_g", 500.0),
        "beans": ("beans_g", 500.0),
        "lentils": ("lentils_g", 500.0),
        "pasta": ("pasta_g", 500.0),
        "chickpeas": ("chickpeas_g", 500.0),
        "noodles": ("noodles_g", 500.0),
        "tofu": ("tofu_g", 400.0),
        "chicken": ("chicken_g", 500.0),
        "salmon": ("salmon_g", 400.0),
        "cheese": ("cheese_g", 200.0),
        "peas": ("peas_g", 300.0),
        "peanut butter": ("peanut_butter_g", 200.0),
        "tomato": ("tomato_can", 4.0),
        "tomatoes": ("tomato_can", 4.0),
        "carrot": ("carrot", 4.0),
        "carrots": ("carrot", 4.0),
        "onion": ("onion", 4.0),
        "onions": ("onion", 4.0),
        "potato": ("potato", 4.0),
        "potatoes": ("potato", 4.0),
        "egg": ("egg", 6.0),
        "eggs": ("egg", 6.0),
        "tortilla": ("tortilla", 8.0),
        "tortillas": ("tortilla", 8.0),
        "broccoli": ("broccoli", 2.0),
    }

    def _x51_check_cover_payload(payload: Any) -> None:
        from scaffold.v4_forge.a2ui_covers import scan as x51_scan
        x51_scan(payload)

    def _clamp_stage6_data_class(changes: dict[str, Any] | None) -> None:
        if not isinstance(changes, dict):
            return
        if "data_class_max" in changes and changes["data_class_max"] not in ("P0", "P1", "P2"):
            raise HTTPException(status_code=400, detail="data_class_max must be P0, P1, or P2 (Harmonia egress bound)")

    def _get_v4_forge():
        with _forge_lock:
            if _lazy["forge"] is None:
                from scaffold.gateway.vram_swap import sample_vram_mib
                from scaffold.v4_forge.apps_forge import AppForge
                from scaffold.v4_forge.execution_engine import (
                    BackendUnavailable,
                    ExecutionEngine,
                    host_backend,
                )
                from scaffold.v4_forge.tools_registry import ToolRegistry

                v4_ws = (state_root / "v4_workspace").resolve()
                v4_scratch = (state_root / "v4_scratch").resolve()
                v4_ws.mkdir(parents=True, exist_ok=True)
                v4_scratch.mkdir(parents=True, exist_ok=True)

                def _is_stopped() -> bool:
                    if _hardware_stop():
                        return True
                    mm = open_membrane()
                    try:
                        latched = bool(mm.control_state()["stop_latched"])
                        if latched:
                            mm._log_action(
                                "v4_gate:stop_latched:BLOCK",
                                "Refused V4 tool call because STOP is latched.",
                                "M4.stop_latched",
                                [{"stop_latched": True}],
                            )
                        return latched
                    finally:
                        mm.close()

                def _cedar_policy_gate(action: str, ctx: dict[str, Any]) -> tuple[bool, str]:
                    actor = str(_v4_actor_var.get() or "hive")
                    cap_id = str(ctx.get("tool_id") or action)
                    rev = _get_v4_trust().check_revocation(
                        store_scope="default",
                        capability_id=cap_id,
                        artifact_digest=ctx.get("artifact_digest"),
                        admission_id=ctx.get("admission_id"),
                    )
                    if rev.get("revoked"):
                        mm_rev = open_membrane()
                        try:
                            mm_rev._log_action(
                                f"v4_gate:{action}:BLOCK",
                                f"Revoked capability ({rev['matched_by']}: {rev['reason']})",
                                "v4.revocation",
                                [{"tool_id": cap_id, "actor": actor, "matched_by": rev["matched_by"], "reason": rev["reason"]}],
                            )
                        finally:
                            mm_rev.close()
                        return False, f"revoked ({rev['matched_by']}: {rev['reason']})"
                    raw_targets = [str(t) for t in (ctx.get("targets") or [str(v4_ws / ".tool-run")])]
                    targets: list[str] = []
                    for t in raw_targets:
                        norm_t = t.replace("\\", "/")
                        is_win_drive = len(norm_t) >= 2 and norm_t[1] == ":" and norm_t[0].isalpha()
                        body_t = norm_t[2:] if is_win_drive else norm_t
                        has_traversal = ".." in norm_t.split("/")
                        is_drive_rel = is_win_drive and (len(norm_t) == 2 or norm_t[2] != "/")
                        if (
                            "://" in t
                            or t.startswith("-")
                            or "\x00" in t
                            or ":" in body_t
                            or has_traversal
                            or is_drive_rel
                        ):
                            targets.append(t)
                        else:
                            tp = Path(t)
                            targets.append(str((tp if tp.is_absolute() else (v4_ws / tp)).resolve()))
                    dc = str(ctx.get("data_class_max") or "P0")
                    if dc not in ("P0", "P1", "P2"):
                        dc = "P0"
                    risk = int(ctx.get("risk_tier", 1))
                    prop = ActionProposal(
                        id=f"v4-{secrets.token_hex(8)}",
                        task_id=f"v4.{ctx.get('app_id') or 'forge'}",
                        source=actor,
                        tool_id=str(ctx.get("tool_id") or action),
                        effect_kind="local_write" if risk >= 1 else "read",
                        targets=targets,
                        risk_tier=max(0, min(3, risk)),
                        data_class=dc,  # type: ignore[arg-type]
                        preview_plain=f"V4 tool gate for {action} ({ctx.get('tool_id') or 'config'})",
                        reversible=bool(ctx.get("reversible", True)),
                    )
                    mm = open_membrane()
                    try:
                        ws_roots = (v4_ws, v4_scratch) if action.startswith("scratch.") else (v4_ws,)
                        fw = EffectFirewall(membrane=mm, allowed_roots=tuple(str(r) for r in ws_roots))
                        dec, cd = gate_action(prop, fw, workspace_roots=ws_roots)
                        mm._log_action(
                            f"v4_gate:{action}:{dec.verdict}",
                            cd.why_plain if not cd.allowed else dec.why_plain,
                            dec.rule_id,
                            [{"proposal_id": prop.id, "tool_id": prop.tool_id, "actor": actor, "verdict": dec.verdict, "cedar_allowed": cd.allowed}],
                        )
                        if dec.verdict == "ALLOW" and cd.allowed and risk <= 1:
                            return True, dec.why_plain
                        if risk >= 2:
                            return False, f"risk_tier {risk} requires explicit confirmation ({dec.rule_id})"
                        return False, f"{dec.verdict}: {cd.why_plain if not cd.allowed else dec.why_plain}"
                    finally:
                        mm.close()

                def _vram_probe_free() -> int | None:
                    try:
                        sample = sample_vram_mib()
                        free = sample.get("free_mib")
                        return int(free) if type(free) is int else None
                    except Exception:  # noqa: BLE001
                        return None

                def _disabled_backend(name: str):
                    def _raise(*_args: Any, **_kwargs: Any) -> Any:
                        raise BackendUnavailable(f"{name} backend is disabled in Focus 8 (deferred pending verified GCPU/Docker wave)")
                    return _raise

                store_pub = _get_v4_keys()["store_verifier"]._pub
                reg = ToolRegistry(policy_gate=_cedar_policy_gate, is_stopped=_is_stopped, public_key=store_pub)
                eng = ExecutionEngine(
                    reg,
                    backends={
                        "host": host_backend,
                        "docker": _disabled_backend("docker"),
                        "gcpu": _disabled_backend("gcpu"),
                    },
                    vram_probe=_vram_probe_free,
                    scratch_dir=v4_scratch,
                    cwd=v4_ws,
                    public_key=store_pub,
                    policy_gate=_cedar_policy_gate,
                    is_stopped=_is_stopped,
                )
                _lazy["forge"] = AppForge(
                    reg,
                    eng,
                    public_key=store_pub,
                    policy_gate=_cedar_policy_gate,
                    is_stopped=_is_stopped,
                )
            return _lazy["forge"]

    # --- AG-UI 1.0 routes (seam C1; /api/events untouched) ---
    @app.get("/api/agui/snapshot")
    def agui_snapshot():
        gw = _get_agui_gw()
        return gw.state_snapshot()

    @app.get("/api/agui/events")
    async def agui_events(request: Request, last_seq: int | None = None):
        from scaffold.v4_runtime.agui_gateway import format_sse
        gw = _get_agui_gw()
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=128)
        loop = asyncio.get_running_loop()

        def _on_ev(env: dict[str, Any]) -> None:
            def _push() -> None:
                try:
                    q.put_nowait(env)
                except asyncio.QueueFull:
                    pass
            if not loop.is_closed():
                loop.call_soon_threadsafe(_push)

        unsub = gw.subscribe(_on_ev)

        async def _gen():
            try:
                for env in gw.resync(last_seq):
                    yield format_sse(env)
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        env = await asyncio.wait_for(q.get(), timeout=15.0)
                        yield format_sse(env)
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                unsub()

        return StreamingResponse(_gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    # --- Stage 6 Profiles & Privacy routes ---
    @app.get("/api/profiles")
    def profiles_list():
        pm = _get_stage6_profiles()
        with _stage6_lock:
            if pm.guest_active:
                return {"ok": True, "profiles": [], "active_profile": None, "guest_active": True,
                        "guest_session_id": _lazy["guest_session_id"], "profile_generation": _f17_gates.profile_gen}
            active = pm.active_profile()
            enriched = [pm.get_profile(row["id"]) for row in pm.list_profiles()]
            return {"ok": True, "profiles": enriched, "active_profile": active, "guest_active": False,
                    "guest_session_id": None, "profile_generation": _f17_gates.profile_gen}

    def _profile_ticket():
        # Always capture both generations before reading a request. The optional
        # UI generation is an additional precondition, never a safety opt-in.
        with _stage6_lock:
            return _f17_gates.profile_gen, _f17_gates.stop_gen

    async def _profile_write_gate():
        if await asyncio.to_thread(_comp_is_stopped):
            raise HTTPException(423, "STOP is on, so profiles stay as they are. Clear STOP first.")

    def _check_profile_review(pm, body, ticket):
        # Native profile actions bind the displayed review to one session, including switch-away-and-back.
        # The caller holds _stage6_lock for the precondition and the mutation.
        with _f17_gates.bound_action(*ticket):
            pass
        if "profile_generation" in body:
            expected = body["profile_generation"]
            if pm.guest_active:
                raise HTTPException(403, "Exit guest mode first.")
            if type(expected) is not int or expected != _f17_gates.profile_gen:
                raise HTTPException(409, "The active profile changed. Reopen Trollie.")

    @app.post("/api/profiles")
    async def profiles_create(request: Request):
        _require_user_actor(request, "M3: HIVE cannot create profiles")
        pm = _get_stage6_profiles()
        ticket = _profile_ticket()
        body = await _read_json_dict(request, max_bytes=262_144)
        await _profile_write_gate()
        _clamp_stage6_data_class(body.get("prefs"))
        _clamp_stage6_data_class(body.get("boundaries"))
        try:
            with _stage6_lock:
                _check_profile_review(pm, body, ticket)
                pid = pm.create_profile(
                    str(body.get("name") or ""),
                    kind=str(body.get("kind") or "adult"),
                    prefs=body.get("prefs"),
                    boundaries=body.get("boundaries"),
                    actor="user",
                )
                prof = pm.get_profile(pid)
            _record_stage6_task(f"Create profile: {prof.get('name', pid)[:40]}", {"action": "profile_create", "profile_id": pid})
            return {"ok": True, "profile": prof}
        except (PermissionError, ValueError) as exc:
            raise HTTPException(status_code=400 if isinstance(exc, ValueError) else 403, detail=str(exc)) from exc

    def _recovery_epoch(body):
        from scaffold.coordinator import native_stop

        if set(body) != {"profile_id", "native_recovery"} or not isinstance(body["profile_id"], str):
            raise HTTPException(400, "Invalid native recovery switch.")
        review = body["native_recovery"]
        epoch = _stop_review(review)
        _hardware_stop()
        with _f17_gates.bound_action(*epoch):
            pass
        latch = open_membrane()
        try:
            state = latch.control_state()
        finally:
            latch.close()
        try:
            witness = native_stop.stamp(native_stop.marker_for(state_root))
        except (native_stop.StaleStop, OSError):
            raise HTTPException(423, "The Stop marker cannot be verified.") from None
        if (state["generation"] != review["control_generation"] or witness != review["hardware_stamp"]
                or not state["stop_latched"] and witness is None):
            raise HTTPException(409, "Stop changed. Reopen Trollie.")
        _hardware_stop()
        return epoch

    @app.post("/api/profiles/switch")
    async def profiles_switch(request: Request):
        _require_user_actor(request, "M3: HIVE cannot switch active profile")
        pm = _get_stage6_profiles()
        ticket = _profile_ticket()
        body = await _read_json_dict(request, max_bytes=262_144)
        recovery = None
        if "native_recovery" in body:
            if _is_guest_active():
                raise HTTPException(403, "Exit guest mode first.")
            recovery = await asyncio.to_thread(_recovery_epoch, body)
        else:
            await _profile_write_gate()
        try:
            pid = str(body.get("profile_id") or "")
            with _stage6_lock:
                if recovery is not None:
                    # This path cannot create a profile or clear either latch. An adult must
                    # reopen Genie and complete a separate review after the switch.
                    with _f17_gates.bound_action(*recovery):
                        if (pm.guest_active or (pm.active_profile() or {}).get("kind") != "child"
                                or pm.get_profile(pid).get("kind") != "adult"):
                            raise HTTPException(403, "Recovery requires an existing adult profile.")
                else:
                    _check_profile_review(pm, body, ticket)
                _f17_gates.profile_changing("profile_switch")  # F17 B14
                pm.switch_active(pid, actor="user")
                voice_ctrl.revoke_session(clear_private=True)
                _lock_f13_vaults_safe("profile_switch")
                switched = {"ok": True, "active_profile": pm.active_profile(), "guest_active": False}
            if getattr(app.state, "live_desks", None) is not None:
                app.state.live_desks.clear()
            hub.publish({"type": "profile_changed"})
            return switched
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"profile not found: {exc}") from exc
        except (PermissionError, ValueError) as exc:
            raise HTTPException(status_code=403 if isinstance(exc, PermissionError) else 400, detail=str(exc)) from exc

    @app.post("/api/profiles/preferences")
    async def profiles_update_preferences(request: Request):
        _require_user_actor(request, "M3: HIVE cannot edit user preferences")
        pm = _get_stage6_profiles()
        ticket = _profile_ticket()
        body = await _read_json_dict(request, max_bytes=262_144)
        await _profile_write_gate()
        _clamp_stage6_data_class(body.get("prefs"))
        _clamp_stage6_data_class(body.get("boundaries"))
        try:
            with _stage6_lock:
                _check_profile_review(pm, body, ticket)
                if pm.guest_active:
                    if body.get("prefs"):
                        pm.guest_update_preferences(body["prefs"])
                    return {"ok": True, "guest_active": True, "profile": pm.active_context()}
                pid = str(body.get("profile_id") or (pm.active_profile() or {}).get("id") or "")
                if not pid:
                    raise HTTPException(status_code=400, detail="profile_id required")
                boundaries_payload = body.get("boundaries")
                if boundaries_payload is None:
                    raw_rules = body.get("boundary_rules")
                    raw_single = body.get("rule") or body.get("boundary_rule")
                    if isinstance(raw_rules, list):
                        boundaries_payload = {"notes": [str(r).strip() for r in raw_rules if str(r).strip()]}
                    elif isinstance(raw_single, str) and raw_single.strip():
                        existing_notes = list((pm.get_profile(pid).get("boundaries") or {}).get("notes") or [])
                        note = raw_single.strip()
                        if note not in existing_notes:
                            existing_notes.append(note)
                        boundaries_payload = {"notes": existing_notes}
                if boundaries_payload is not None:
                    _clamp_stage6_data_class(boundaries_payload)
                if body.get("prefs"):
                    pm.update_preferences(pid, body["prefs"], actor="user")
                if boundaries_payload:
                    pm.update_boundaries(pid, boundaries_payload, actor="user")
                return {"ok": True, "profile": pm.get_profile(pid), "guest_active": False}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"profile not found: {exc}") from exc
        except (PermissionError, ValueError) as exc:
            raise HTTPException(status_code=403 if isinstance(exc, PermissionError) else 400, detail=str(exc)) from exc

    @app.post("/api/profiles/guest/enter")
    async def profiles_guest_enter(request: Request):
        _require_user_actor(request, "M3: HIVE cannot enter guest sandbox")
        pm = _get_stage6_profiles()
        ticket = _profile_ticket()
        await _profile_write_gate()
        sid = f"guest-{secrets.token_hex(6)}"
        with _stage6_lock:
            _check_profile_review(pm, {}, ticket)
            if pm.guest_active:
                raise HTTPException(409, "A guest session is already active.")
            _f17_gates.profile_changing("guest_enter")  # F17 B14
            pm.enter_guest(actor="user")
            voice_ctrl.revoke_session()
            _lazy["guest_session_id"] = sid
            _lock_f13_vaults_safe("guest_enter")
        if getattr(app.state, "live_desks", None) is not None:
            app.state.live_desks.clear()
        hub.publish({"type": "profile_changed"})
        return {"ok": True, "guest_active": True, "session_id": sid}

    @app.post("/api/profiles/guest/exit")
    async def profiles_guest_exit(request: Request):
        _require_user_actor(request, "M3: HIVE cannot exit guest sandbox")
        pm = _get_stage6_profiles()
        with _stage6_lock:
            if not pm.guest_active:
                raise HTTPException(409, "No guest session is active.")
            _f17_gates.profile_changing("guest_exit")  # F17 B14
            pm.exit_guest(actor="user")
            voice_ctrl.revoke_session()
            _lazy["guest_session_id"] = None
            switched = {"ok": True, "guest_active": False, "active_profile": pm.active_profile()}
        if getattr(app.state, "live_desks", None) is not None:
            app.state.live_desks.clear()
        hub.publish({"type": "profile_changed"})
        return switched

    # --- Stage 6 Declarative Covers (M61) + X51 anti-FOMO enforcement ---
    @app.get("/api/covers")
    def covers_list():
        cs = _get_stage6_covers()
        with _stage6_lock:
            return {"ok": True, "covers": [cs.get(cid) for cid in cs.list_covers()]}

    @app.post("/api/covers/import")
    async def covers_import(request: Request):
        _require_user_actor(request, "M3: HIVE cannot import covers")
        body = await _read_json_dict(request, max_bytes=262_144)
        spec = body.get("cover") if isinstance(body.get("cover"), dict) else body
        cs = _get_stage6_covers()
        try:
            _x51_check_cover_payload(spec)
            with _stage6_lock:
                cid = cs.import_cover(spec, actor="user")
                cov = cs.get(cid)
            _record_stage6_task(f"Import cover: {cid[:40]}", {"action": "cover_import", "cover_id": cid})
            return {"ok": True, "cover_id": cid, "cover": cov}
        except (PermissionError, ValueError) as exc:
            raise HTTPException(status_code=400 if isinstance(exc, ValueError) else 403, detail=str(exc)) from exc

    @app.post("/api/covers/apply")
    async def covers_apply(request: Request):
        _require_user_actor(request, "M3: HIVE cannot apply covers")
        body = await _read_json_dict(request, max_bytes=262_144)
        cs = _get_stage6_covers()
        pm = _get_stage6_profiles()
        try:
            with _stage6_lock:
                pid = "guest" if pm.guest_active else str(body.get("profile_id") or (pm.active_profile() or {}).get("id") or "default")
                cov = cs.apply_cover(pid, str(body.get("cover_id") or ""), actor="user")
                return {"ok": True, "profile_id": pid, "cover": cov}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"cover not found: {exc}") from exc
        except (PermissionError, ValueError) as exc:
            raise HTTPException(status_code=400 if isinstance(exc, ValueError) else 403, detail=str(exc)) from exc

    @app.post("/api/covers/remix")
    async def covers_remix(request: Request):
        _require_user_actor(request, "M3: HIVE cannot remix covers")
        body = await _read_json_dict(request, max_bytes=262_144)
        cs = _get_stage6_covers()
        try:
            base_id = str(body.get("base_id") or "")
            name = str(body.get("name") or "")
            author = str(body.get("author") or "owner")
            overrides = body.get("overrides") or {}
            _x51_check_cover_payload({"base_id": base_id, "name": name, "author": author, "overrides": overrides})
            with _stage6_lock:
                cid = cs.remix_cover(
                    base_id,
                    name,
                    author,
                    overrides=overrides,
                    actor="user",
                )
                cov = cs.get(cid)
            _record_stage6_task(f"Remix cover: {cid[:40]}", {"action": "cover_remix", "cover_id": cid, "base_id": base_id})
            return {"ok": True, "cover_id": cid, "cover": cov}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"base cover not found: {exc}") from exc
        except (PermissionError, ValueError) as exc:
            raise HTTPException(status_code=400 if isinstance(exc, ValueError) else 403, detail=str(exc)) from exc

    @app.post("/api/covers/export")
    async def covers_export(request: Request):
        _require_user_actor(request, "M3: HIVE cannot export covers")
        body = await _read_json_dict(request, max_bytes=262_144)
        cs = _get_stage6_covers()
        try:
            cid = str(body.get("cover_id") or "")
            with _stage6_lock:
                exported = cs.export_cover(cid, forbidden_values=(str(state_root),))
                cov = cs.get(cid)
                return {"ok": True, "clean": True, "leaks": [], "cover_json": exported, "attribution": cov.get("attribution")}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"cover not found: {exc}") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # --- Stage 6 Planning routes ---
    @app.post("/api/planning/meals")
    async def planning_meals(request: Request):
        _require_user_actor(request, "M3: HIVE cannot mutate planning state")
        _assert_not_guest_planning()
        body = await _read_json_dict(request, allow_empty=True, max_bytes=262_144)
        meals, _, _, _ = _get_stage6_planning()
        try:
            raw_pantry = body.get("pantry")
            if isinstance(raw_pantry, list):
                if len(raw_pantry) > 200:
                    raise HTTPException(status_code=400, detail="pantry list exceeds 200 items")
                pantry_map: dict[str, float] = {}
                for item in raw_pantry:
                    key = str(item).strip().lower()
                    if not key:
                        continue
                    if key in _PANTRY_ALIASES:
                        canon, qty = _PANTRY_ALIASES[key]
                        pantry_map[canon] = pantry_map.get(canon, 0.0) + qty
                    elif key.endswith("_g"):
                        pantry_map[key] = pantry_map.get(key, 0.0) + 500.0
                    else:
                        pantry_map[key] = pantry_map.get(key, 0.0) + 2.0
            elif isinstance(raw_pantry, dict):
                if len(raw_pantry) > 200:
                    raise HTTPException(status_code=400, detail="pantry map exceeds 200 items")
                pantry_map = raw_pantry
            else:
                pantry_map = {}
            with _stage6_lock:
                plan = meals.plan_week(
                    household_size=int(body.get("household_size") or 2),
                    budget_usd=float(body.get("budget_usd") or 120.0),
                    max_prep_min=int(body.get("max_prep_min") or 60),
                    pantry=pantry_map,
                    dietary_exclusions=tuple(body.get("dietary_exclusions") or ()),
                )
            _record_stage6_task("Create meal plan", {"action": "planning_meals", "plan_id": plan.get("plan_id")})
            return {"ok": True, **plan}
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/planning/meals/swap")
    async def planning_meals_swap(request: Request):
        _require_user_actor(request, "M3: HIVE cannot mutate planning state")
        _assert_not_guest_planning()
        body = await _read_json_dict(request, max_bytes=262_144)
        meals, _, _, _ = _get_stage6_planning()
        try:
            from scaffold.stage6.planning import _recipe_ok
            day = str(body.get("day") or body.get("slot") or "mon").strip().lower()
            with _stage6_lock:
                plan_id = str(body.get("plan_id") or "")
                if not plan_id and meals._plans:
                    plan_id = list(meals._plans.keys())[-1]
                new_recipe_id = str(body.get("new_recipe_id") or body.get("recipe_id") or "")
                if not new_recipe_id:
                    cur_plan = meals.get_plan(plan_id)
                    cur_recipe = cur_plan["days"].get(day)
                    for cand in sorted(meals.catalog().keys()):
                        if cand != cur_recipe and _recipe_ok(cand, cur_plan["dietary_exclusions"], cur_plan["max_prep_min"]):
                            new_recipe_id = cand
                            break
                    if not new_recipe_id:
                        raise ValueError("no valid replacement recipe found")
                plan = meals.swap_meal(plan_id, day, new_recipe_id)
            _record_stage6_task("Swap meal in plan", {"action": "planning_meals_swap", "plan_id": plan.get("plan_id")})
            return {"ok": True, **plan}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/planning/mom-catalog")
    def planning_mom_catalog(query: str = "", category: str | None = None):
        _, mom, _, _ = _get_stage6_planning()
        res = mom.browse(query=query, category=category)
        return {"ok": True, "catalog_attached": mom.attached, **res}

    @app.post("/api/planning/daily")
    async def planning_daily(request: Request):
        _require_user_actor(request, "M3: HIVE cannot mutate planning state")
        _assert_not_guest_planning()
        body = await _read_json_dict(request, allow_empty=True, max_bytes=1_500_000)
        _, _, daily, _ = _get_stage6_planning()
        try:
            events = body.get("events") or []
            if not isinstance(events, list) or len(events) > 5000:
                raise HTTPException(status_code=400, detail="events must be a list of at most 5000 items")
            if isinstance(body.get("ics"), str) and body["ics"].strip():
                events = daily.parse_ics(body["ics"])
                if len(events) > 5000:
                    raise HTTPException(status_code=400, detail="events must be a list of at most 5000 items")
            raw_rem = body.get("reminders") if body.get("reminders") is not None else (body.get("tasks") or ())
            if not isinstance(raw_rem, (list, tuple)) or len(raw_rem) > 200:
                raise HTTPException(status_code=400, detail="reminders/tasks must be a list of at most 200 items")
            reminders: list[dict[str, Any]] = []
            for item in raw_rem:
                if isinstance(item, str) and item.strip():
                    reminders.append({"title": item.strip(), "minutes": 20, "effort": "low"})
                elif isinstance(item, dict) and item.get("title"):
                    reminders.append(item)
            day_val = body.get("day")
            if isinstance(day_val, str) and day_val.strip():
                day_val = datetime.fromisoformat(day_val.strip()).date()
            plan = daily.build_daily_plan(
                events=events,
                reminders=tuple(reminders),
                energy_level=str(body.get("energy_level") or body.get("energy") or "medium"),
                boundaries=body.get("boundaries"),
                day=day_val,
            )
            raw_blocks = plan.get("blocks", []) if isinstance(plan, dict) else []
            ics_events = [
                {"summary": b["title"], "start": b["start"], "end": b["end"]}
                for b in raw_blocks
                if b.get("kind") != "quiet"
            ]
            ics_out = daily.export_ics(ics_events) if ics_events else daily.export_ics([])
            ser_blocks = [
                {
                    **b,
                    "start": b["start"].isoformat() if hasattr(b.get("start"), "isoformat") else b.get("start"),
                    "end": b["end"].isoformat() if hasattr(b.get("end"), "isoformat") else b.get("end"),
                }
                for b in raw_blocks
            ]
            _record_stage6_task("Build daily plan", {"action": "planning_daily", "blocks": len(ser_blocks)})
            return {"ok": True, **plan, "blocks": ser_blocks, "ics": ics_out}
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    def _project_snapshot(projects: Any, proj_id: str) -> dict[str, Any]:
        ms_rows = projects._db.execute(
            "SELECT id, name FROM milestones WHERE project_id=? ORDER BY rowid", (proj_id,)
        ).fetchall()
        milestones_out = [{"id": r[0], "name": r[1]} for r in ms_rows]
        t_rows = projects._db.execute(
            "SELECT id, milestone_id, title, status, deliverables FROM tasks WHERE project_id=? ORDER BY seq",
            (proj_id,),
        ).fetchall()
        deps_map = projects._deps(proj_id)
        tasks_out = [
            {
                "id": r[0],
                "milestone_id": r[1],
                "title": r[2],
                "status": r[3],
                "deliverables": json.loads(r[4]),
                "depends_on": sorted(deps_map.get(r[0], ())),
            }
            for r in t_rows
        ]
        return {
            "milestones": milestones_out,
            "tasks": tasks_out,
            "next_actions": projects.next_actions(proj_id),
        }

    @app.post("/api/planning/project")
    async def planning_project(request: Request):
        _require_user_actor(request, "M3: HIVE cannot mutate planning state")
        _assert_not_guest_planning()
        body = await _read_json_dict(request, allow_empty=True, max_bytes=262_144)
        _, _, _, projects = _get_stage6_planning()
        try:
            goal = str(body.get("goal") or "New project").strip() or "New project"
            tasks = body.get("tasks") or [{"title": f"Define scope for {goal[:40]}"}, {"title": "Execute core deliverable"}]
            with _stage6_lock:
                proj_id = projects.create_project(goal)
                prev_id = None
                for item in tasks[:20]:
                    title = str(item.get("title") if isinstance(item, dict) else item).strip()
                    if not title:
                        continue
                    deps = tuple(item.get("depends_on") or ()) if isinstance(item, dict) else ((prev_id,) if prev_id else ())
                    tid = projects.add_task(proj_id, title, depends_on=deps)
                    prev_id = tid
                snap = _project_snapshot(projects, proj_id)
            _record_stage6_task(f"Create project: {goal[:40]}", {"action": "planning_project", "project_id": proj_id})
            return {"ok": True, "project_id": proj_id, "goal": goal, **snap}
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/planning/project/{project_id}/milestone")
    async def planning_project_milestone(project_id: str, request: Request):
        _require_user_actor(request, "M3: HIVE cannot mutate planning state")
        _assert_not_guest_planning()
        body = await _read_json_dict(request, max_bytes=262_144)
        name = str(body.get("name") or "").strip()
        if not name:
            raise HTTPException(status_code=400, detail="milestone name is required")
        _, _, _, projects = _get_stage6_planning()
        try:
            with _stage6_lock:
                mid = projects.add_milestone(project_id, name)
                snap = _project_snapshot(projects, project_id)
            return {"ok": True, "project_id": project_id, "milestone_id": mid, "name": name, "milestone": {"id": mid, "name": name}, **snap}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"project not found: {exc}") from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/planning/project/{project_id}/task")
    async def planning_project_task(project_id: str, request: Request):
        _require_user_actor(request, "M3: HIVE cannot mutate planning state")
        _assert_not_guest_planning()
        body = await _read_json_dict(request, max_bytes=262_144)
        title = str(body.get("title") or "").strip()
        if not title:
            raise HTTPException(status_code=400, detail="task title is required")
        milestone_id = body.get("milestone_id")
        if isinstance(milestone_id, str):
            milestone_id = milestone_id.strip() or None
        depends_on = list(body.get("depends_on") or ())
        deliverables = list(body.get("deliverables") or ())
        _, _, _, projects = _get_stage6_planning()
        try:
            with _stage6_lock:
                tid = projects.add_task(
                    project_id,
                    title,
                    milestone_id=milestone_id,
                    depends_on=tuple(depends_on),
                    deliverables=tuple(deliverables),
                )
                snap = _project_snapshot(projects, project_id)
            return {
                "ok": True,
                "project_id": project_id,
                "task_id": tid,
                "title": title,
                "milestone_id": milestone_id,
                "depends_on": depends_on,
                "deliverables": deliverables,
                **snap,
            }
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"not found: {exc}") from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/planning/project/{project_id}/task/{task_id}/status")
    async def planning_project_task_status(project_id: str, task_id: str, request: Request):
        _require_user_actor(request, "M3: HIVE cannot mutate planning state")
        _assert_not_guest_planning()
        body = await _read_json_dict(request, max_bytes=262_144)
        status = str(body.get("status") or "").strip()
        _, _, _, projects = _get_stage6_planning()
        try:
            with _stage6_lock:
                t = projects._task(task_id)
                if t["project_id"] != project_id:
                    raise KeyError(task_id)
                projects.set_status(task_id, status)
                snap = _project_snapshot(projects, project_id)
            return {"ok": True, "project_id": project_id, "task_id": task_id, "status": status, **snap}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"task not found: {exc}") from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/planning/project/{project_id}/zoom/{task_id}")
    def planning_project_zoom(project_id: str, task_id: str):
        _assert_not_guest_planning()
        _, _, _, projects = _get_stage6_planning()
        try:
            with _stage6_lock:
                zoom = projects.zoom_deliverable(project_id, task_id)
            return {"ok": True, **zoom}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"task not found: {exc}") from exc

    # --- V4 App Forge + Cedar/Membrane-gated Tool Execution (seams A1/A8/A9) ---
    @app.get("/api/apps")
    def apps_list():
        forge = _get_v4_forge()
        apps_out = [
            {
                "id": aid,
                "description": app_cfg.description,
                "tools": list(app_cfg.tools),
                "transport": app_cfg.transport.model_dump(),
                "a2ui_catalogs": list(app_cfg.a2ui_catalogs),
            }
            for aid, app_cfg in forge.apps.items()
        ]
        return {"ok": True, "apps": apps_out, "active": forge.active.app_id if forge.active else None}

    @app.post("/api/apps/{app_id}/activate")
    async def apps_activate(app_id: str, request: Request):
        _require_user_actor(request, "M3: HIVE cannot switch active app slice")
        forge = _get_v4_forge()
        try:
            with _forge_lock:
                srv = forge.activate(app_id)
            return {"ok": True, "app_id": app_id, "tools": await srv.list_tools()}
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/apps/{app_id}/call")
    async def apps_call(app_id: str, request: Request):
        body = await _read_json_dict(request, max_bytes=262_144)
        tool_id = str(body.get("tool_id") or "")
        args = body.get("args") if isinstance(body.get("args"), dict) else {}
        forge = _get_v4_forge()
        app_cfg = forge.apps.get(app_id)
        if app_cfg is None:
            raise HTTPException(status_code=404, detail=f"there is no app called '{app_id}'")
        with _forge_lock:
            cache_key = (app_id, forge.revision)
            stale_keys = [k for k in _lazy["app_servers"] if k[1] != forge.revision]
            for k in stale_keys:
                del _lazy["app_servers"][k]
            srv = _lazy["app_servers"].get(cache_key)
            if srv is None:
                from scaffold.v4_forge.apps_forge import ScopedToolServer
                srv = ScopedToolServer(
                    app_id,
                    app_cfg,
                    forge.engine,
                    policy_gate=forge.policy_gate,
                    is_stopped=forge.is_stopped,
                )
                _lazy["app_servers"][cache_key] = srv
        actor = str(getattr(request.state, "actor", "hive") or "hive")
        tok = _v4_actor_var.set(actor)
        try:
            if app_id == "pantheon_arena":  # its tools call this server back, so they must not hold its loop
                res = await asyncio.to_thread(lambda: asyncio.run(srv.call(tool_id, args)))
            else:
                res = await srv.call(tool_id, args)
        finally:
            _v4_actor_var.reset(tok)
        if not res.get("ok"):
            return JSONResponse(status_code=403, content=res)
        return res

    # --- V4 Episodes (B1/B16/B18) & Trust Ladder (B5/B19) ---
    @app.post("/api/v4/episodes/record")
    async def v4_episodes_record(request: Request):
        _require_user_actor(request, "M3: HIVE cannot forge user-origin episodes")
        body = await _read_json_dict(request, max_bytes=262_144)
        ep = _get_v4_episodes()
        try:
            eid = ep.log(
                task_id=str(body.get("task_id") or ""),
                capability_id=str(body.get("capability_id") or ""),
                outcome=str(body.get("outcome") or ""),
                edit_diff=body.get("edit_diff"),
            )
            return {"ok": True, "episode_id": eid}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v4/episodes/report")
    def v4_episodes_report(since_utc: float | None = None, until_utc: float | None = None):
        import time as _time
        from scaffold.v4_governance.episodes_and_reports import GateReporter, WeeklyReportBuilder
        ep = _get_v4_episodes()
        now = _time.time()
        lo = (now - 7 * 86400) if since_utc is None else since_utc
        gate = GateReporter(ep.path).measures(since_utc=since_utc, until_utc=until_utc)
        weekly = WeeklyReportBuilder(ep.path).build(since_utc=lo, until_utc=until_utc)
        return {"ok": True, "b16_gate": gate, "b18_weekly": weekly}

    @app.get("/api/v4/trust")
    def v4_trust_get(store_scope: str = "default", capability_id: str = ""):
        tr = _get_v4_trust()
        if not capability_id:
            return {"ok": True, "store_scope": store_scope, "levels": []}
        return {"ok": True, "store_scope": store_scope, "capability_id": capability_id, "level": tr.level(store_scope, capability_id)}

    @app.post("/api/v4/trust/outcome")
    async def v4_trust_outcome(request: Request):
        _require_user_actor(request, "M3: HIVE cannot self-report trust outcomes")
        body = await _read_json_dict(request, max_bytes=262_144)
        tr = _get_v4_trust()
        store_scope = str(body.get("store_scope") or "default")
        capability_id = str(body.get("capability_id") or "")
        outcome = str(body.get("outcome") or "")
        try:
            new_level = tr.record_outcome(store_scope, capability_id, outcome)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        m = open_membrane()
        try:
            m._log_action(
                f"v4_trust:outcome:{outcome}",
                f"Trust ladder for {capability_id} is now {new_level}.",
                "v4.trust_ladder",
                [{"store_scope": store_scope, "capability_id": capability_id, "outcome": outcome, "level": new_level}],
            )
        finally:
            m.close()
        return {"ok": True, "store_scope": store_scope, "capability_id": capability_id, "level": new_level}

    # --- D1 SQLite Usage Ledger, Revocations, D10 User Grants & 3.1 Direct Router ---
    @app.get("/api/v4/ledger/verify")
    def v4_ledger_verify():
        from scaffold.v4_governance.sqlite_ledger import LedgerUnavailableError
        try:
            led = _get_v4_ledger()
            rep = led.chain_report()
            return {"ok": bool(rep.get("ok")), **rep, "budget_usd": 0.0, "spend_micro": led.spend_micro()}
        except LedgerUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/v4/ledger/reserve")
    async def v4_ledger_reserve(request: Request):
        _require_user_actor(request, "M3: HIVE cannot reserve spend directly")
        body = await _read_json_dict(request, max_bytes=65_536)
        from scaffold.v4_governance.sqlite_ledger import (
            BudgetExceededError,
            LedgerUnavailableError,
            ReservationStateError,
        )
        try:
            led = _get_v4_ledger()
            res = led.reserve(
                idempotency_key=str(body.get("idempotency_key") or ""),
                max_cost_usd=float(body.get("max_cost_usd", 0.0)),
                purpose=str(body.get("purpose") or ""),
                ttl_s=float(body.get("ttl_s", 300.0)),
            )
            return {"ok": True, "reservation": res}
        except BudgetExceededError as exc:
            raise HTTPException(status_code=402, detail=str(exc)) from exc
        except LedgerUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except (TypeError, ValueError, ReservationStateError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/ledger/settle")
    async def v4_ledger_settle(request: Request):
        _require_user_actor(request, "M3: HIVE cannot settle spend directly")
        body = await _read_json_dict(request, max_bytes=65_536)
        from scaffold.v4_governance.sqlite_ledger import (
            BudgetExceededError,
            LedgerUnavailableError,
            ReservationStateError,
        )
        try:
            led = _get_v4_ledger()
            res = led.settle(
                idempotency_key=str(body.get("idempotency_key") or ""),
                actual_cost_usd=float(body.get("actual_cost_usd", 0.0)),
            )
            return {"ok": True, "reservation": res}
        except BudgetExceededError as exc:
            raise HTTPException(status_code=402, detail=str(exc)) from exc
        except LedgerUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (TypeError, ValueError, ReservationStateError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/ledger/release")
    async def v4_ledger_release(request: Request):
        _require_user_actor(request, "M3: HIVE cannot release spend reservations directly")
        body = await _read_json_dict(request, max_bytes=65_536)
        from scaffold.v4_governance.sqlite_ledger import (
            LedgerUnavailableError,
            ReservationStateError,
        )
        try:
            led = _get_v4_ledger()
            res = led.release(idempotency_key=str(body.get("idempotency_key") or ""))
            return {"ok": True, "reservation": res}
        except LedgerUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (TypeError, ValueError, ReservationStateError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v4/revocations/check")
    def v4_revocations_check(
        store_scope: str = "default",
        capability_id: str | None = None,
        artifact_digest: str | None = None,
        admission_id: str | None = None,
    ):
        tr = _get_v4_trust()
        res = tr.check_revocation(
            store_scope=store_scope,
            capability_id=capability_id,
            artifact_digest=artifact_digest,
            admission_id=admission_id,
        )
        return {"ok": True, **res}

    @app.post("/api/v4/revocations")
    async def v4_revocations_apply(request: Request):
        _require_user_actor(request, "M3: HIVE cannot modify revocations")
        body = await _read_json_dict(request, max_bytes=65_536)
        from scaffold.v4_governance.trust_ladder import (
            BadSignatureError,
            StaleWriteError,
            StoreWriteRejected,
            UnsignedWriteError,
        )
        tr = _get_v4_trust()
        if isinstance(body.get("envelope"), dict):
            env = body["envelope"]
        else:
            op = str(body.get("op") or "").strip()
            if op not in ("revoke", "unrevoke"):
                raise HTTPException(status_code=400, detail="op must be revoke or unrevoke")
            payload = {
                "op": op,
                "store_scope": str(body.get("store_scope") or "default"),
                "capability_id": body.get("capability_id") or "*",
                "artifact_digest": body.get("artifact_digest") or "*",
                "admission_id": body.get("admission_id") or "*",
                "reason": str(body.get("reason") or ""),
            }
            env = _get_v4_keys()["store_signer"].sign_write(payload)
        try:
            res = tr.apply_signed(env)
        except StaleWriteError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (StoreWriteRejected, BadSignatureError, UnsignedWriteError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        m = open_membrane()
        try:
            m._log_action(
                f"v4_revocation:{res['state']}",
                f"Signed revocation state={res['state']} key={res['key']}",
                "v4.revocation",
                [{"state": res["state"], "key": list(res["key"]), "replayed": res["replayed"]}],
            )
        finally:
            m.close()
        return {"ok": True, "state": res["state"], "key": list(res["key"]), "replayed": res["replayed"]}

    @app.post("/api/v4/trust/propose")
    async def v4_trust_propose(request: Request):
        # B19/D10: HIVE may propose promotions (leaves level unchanged); only user actor + Ed25519 grant_envelope may promote.
        body = await _read_json_dict(request, max_bytes=65_536)
        tr = _get_v4_trust()
        store_scope = str(body.get("store_scope") or "default")
        capability_id = str(body.get("capability_id") or "").strip()
        if not capability_id:
            raise HTTPException(status_code=400, detail="capability_id is required")
        try:
            prop = tr.propose_promotion(store_scope, capability_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        m = open_membrane()
        try:
            m._log_action(
                "v4_trust:propose_promotion",
                f"Proposed promotion for {capability_id} from {prop['from_level']} to {prop['to_level']} (user grant required).",
                "v4.trust_ladder.b19",
                [prop],
            )
        finally:
            m.close()
        return {"ok": True, **prop}

    @app.post("/api/v4/trust/grant")
    async def v4_trust_grant(request: Request):
        _require_user_actor(request, "M3: HIVE cannot self-grant trust promotions")
        body = await _read_json_dict(request, max_bytes=65_536)
        from scaffold.v4_governance.trust_ladder import (
            BadSignatureError,
            StoreWriteRejected,
            UnsignedWriteError,
        )
        grant_env = body.get("grant_envelope")
        if not isinstance(grant_env, dict):
            raise HTTPException(status_code=403, detail="D10/B19: explicit Ed25519 user-signed grant_envelope is required")
        try:
            proposal_id = int(body.get("proposal_id"))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="proposal_id must be an integer") from exc
        tr = _get_v4_trust()
        try:
            res = tr.grant_promotion(proposal_id, grant_env)
        except (StoreWriteRejected, BadSignatureError, UnsignedWriteError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        m = open_membrane()
        try:
            m._log_action(
                "v4_trust:grant_promotion",
                f"User-granted promotion for {res['capability_id']} to {res['level']}.",
                "v4.trust_ladder.d10",
                [{"proposal_id": proposal_id, **res, "custody": _get_v4_keys()["user_key_custody"]}],
            )
        finally:
            m.close()
        return {"ok": True, "proposal_id": proposal_id, **res, "user_key_custody": _get_v4_keys()["user_key_custody"]}

    @app.post("/api/v4/route")
    async def v4_route(request: Request):
        _require_user_actor(request, "M3: HIVE cannot invoke user routing endpoint")
        body = await _read_json_dict(request, max_bytes=131_072)
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise HTTPException(status_code=400, detail="text is required")
        raw_excerpts = body.get("excerpts")
        excerpts: list[str] | None = None
        if raw_excerpts is not None:
            if not isinstance(raw_excerpts, list) or len(raw_excerpts) > 32 or any(
                not isinstance(x, str) or len(x) > 8192 for x in raw_excerpts
            ):
                raise HTTPException(
                    status_code=400,
                    detail="excerpts must be a list of up to 32 strings (max 8192 chars each)",
                )
            excerpts = raw_excerpts
        hosted_approved = bool(body.get("hosted_approved", False))
        if excerpts and hosted_approved:
            raise HTTPException(
                status_code=403,
                detail="Untagged local excerpts cannot be sent to a hosted model",
            )
        router = _get_v4_router()
        try:
            res = router.route(
                text,
                payload_class=body.get("payload_class"),
                confidence=float(body.get("confidence", 1.0)),
                hosted_approved=hosted_approved,
                action_id=body.get("action_id"),
                profile_boundaries=_active_profile_boundaries(),
                voice_request=bool(body.get("voice_request", False)),
                excerpts=excerpts,
            )
            return {"ok": True, **res}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    def _v4_roster():
        """Read-only status of the local model team; None when this HIVE has no roster."""
        try:
            from hive import roster

            return roster.status()
        except Exception as exc:  # noqa: BLE001 - status must never take the why panel down
            logging.getLogger(__name__).warning("hive roster unavailable: %s: %s", type(exc).__name__, exc)
            return None

    @app.get("/api/v4/route/why")
    def v4_route_why(request: Request):
        _require_user_actor(request, "M3: HIVE cannot read user route why/override history")
        router = _get_v4_router()
        return {
            "ok": True,
            "why_spoken": router.last_why_spoken(),
            "last_entry": (router.why_log[-1] if router.why_log else None),
            "count": len(router.why_log),
            "roster": _v4_roster(),
        }

    # --- Focus 9 Phase 4/5 governance, learning, skills, retention & fit-trial routes ---
    @app.get("/api/v4/router/shadow")
    def v4_router_shadow(request: Request):
        _require_user_actor(request, "M3: HIVE cannot read user router shadow/overrides")
        router = _get_v4_router()
        art = getattr(router, "shadow_artifact", None)
        latest = router.shadow_log[-1] if router.shadow_log else None
        return {
            "ok": True,
            "version": getattr(art, "version", None),
            "provenance": getattr(art, "provenance", None),
            "shadow_log": list(router.shadow_log[-50:]),
            "latest": latest,
            "user_overrides": router.list_user_overrides(),
        }

    @app.post("/api/v4/router/override")
    async def v4_router_override(request: Request):
        _require_user_actor(request, "M3: HIVE cannot set user routing overrides")
        body = await _read_json_dict(request, max_bytes=32_768)
        key = str(body.get("key") or "").strip()
        mode = str(body.get("mode") or "").strip()
        if not key or not mode:
            raise HTTPException(status_code=400, detail="key and mode are required")
        router = _get_v4_router()
        try:
            res = router.set_user_override(
                key,
                mode,
                reason=str(body.get("reason") or "user_override"),
                actor="user",
            )
            ep_id = None
            try:
                ep_id = _get_v4_episodes().log(
                    task_id=f"router-override:{key[:64]}",
                    capability_id="v4.router.override",
                    outcome="edit",
                    edit_diff=json.dumps({"key": key, "mode": mode}, sort_keys=True),
                )
            except Exception:  # noqa: BLE001 - episode logging must never break routing override
                ep_id = None
            out = {"ok": True, **res, "user_overrides": router.list_user_overrides()}
            if ep_id is not None:
                out["episode_id"] = ep_id
            return out
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/router/override/undo")
    async def v4_router_override_undo(request: Request):
        _require_user_actor(request, "M3: HIVE cannot undo user routing overrides")
        router = _get_v4_router()
        try:
            res = router.undo_user_override(actor="user")
            ep_id = None
            if res.get("undone"):
                try:
                    undone_key = str(res.get("key") or "")
                    ep_id = _get_v4_episodes().log(
                        task_id=f"router-override-undo:{undone_key[:64]}",
                        capability_id="v4.router.override",
                        outcome="undo",
                        edit_diff=json.dumps(
                            {
                                "key": res.get("key"),
                                "removed_mode": res.get("removed_mode"),
                                "restored_mode": res.get("restored_mode"),
                            },
                            sort_keys=True,
                        ),
                    )
                except Exception:  # noqa: BLE001 - episode logging must never break undo
                    ep_id = None
            out = {"ok": True, **res, "user_overrides": router.list_user_overrides()}
            if ep_id is not None:
                out["episode_id"] = ep_id
            return out
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/api/v4/router/evaluate")
    async def v4_router_evaluate(request: Request):
        _require_user_actor(request, "M3: HIVE cannot evaluate/promote learned router")
        body = await _read_json_dict(request, max_bytes=524_288)
        from scaffold.learning.learned_router import (
            evaluate_promotion_gate,
            train_and_evaluate_logo,
        )
        from scaffold.learning.router_dataset import (
            DatasetValidationError,
            RoutingExample,
            build_calibration_fixture,
        )
        allow_cal = bool(body.get("allow_calibration_fixture", False))
        raw_examples = body.get("examples")
        raw_eval = body.get("eval_examples")
        try:
            if isinstance(raw_examples, list):
                examples = [RoutingExample.from_dict(x) for x in raw_examples]
            else:
                examples = build_calibration_fixture(seed=int(body.get("seed", 42)))
            if isinstance(raw_eval, list) and raw_eval:
                train_examples = examples
                frozen_eval = [RoutingExample.from_dict(x) for x in raw_eval]
            else:
                groups = sorted({ex.source_group for ex in examples})
                if len(groups) >= 6:
                    holdout_group = groups[-1]
                    train_examples = [ex for ex in examples if ex.source_group != holdout_group]
                    frozen_eval = [ex for ex in examples if ex.source_group == holdout_group]
                else:
                    raise ValueError("separate eval_examples required when fewer than 6 source_groups")
            artifact, logo = train_and_evaluate_logo(
                train_examples,
                model_kind=str(body.get("model_kind") or "logistic_regression"),
                version=str(body.get("version") or "v1"),
                require_real_user_provenance=not allow_cal,
                force_pure_python=bool(body.get("force_pure_python", False)),
            )
            # Compute deterministic baseline (exact_category -> zero_model, else decline) on frozen_eval.
            base_correct = sum(
                1 for ex in frozen_eval
                if ("zero_model" if ex.exact_category else "decline") == ex.label
            )
            base_acc = base_correct / len(frozen_eval)
            base_wrong_apply = sum(
                1 for ex in frozen_eval
                if ex.label == "decline" and ex.exact_category
            ) / max(1, sum(1 for ex in frozen_eval if ex.label == "decline"))
            gate = evaluate_promotion_gate(
                artifact,
                frozen_eval,
                baseline_wrong_apply_rate=float(body.get("baseline_wrong_apply_rate", base_wrong_apply)),
                baseline_accuracy=float(body.get("baseline_accuracy", base_acc)),
                user_grant_envelope=body.get("grant_envelope") if isinstance(body.get("grant_envelope"), dict) else None,
                user_verifier=_get_v4_keys()["user_verifier"],
                allow_calibration_fixture=allow_cal,
            )
            return {
                "ok": True,
                "artifact_sha256": artifact.artifact_sha256,
                "provenance": artifact.provenance,
                "train_count": len(train_examples),
                "eval_count": len(frozen_eval),
                "baseline_accuracy": base_acc,
                "baseline_wrong_apply_rate": base_wrong_apply,
                "logo_metrics": logo,
                "gate": gate,
            }
        except DatasetValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/skills/scan")
    async def v4_skills_scan(request: Request):
        _require_user_actor(request, "M3: HIVE cannot scan arbitrary skill folders")
        body = await _read_json_dict(request, max_bytes=65_536)
        raw_dir = str(body.get("skill_dir") or "").strip()
        if not raw_dir:
            raise HTTPException(status_code=400, detail="skill_dir is required")
        sr = state_root.resolve()
        target = (sr / raw_dir).resolve() if not Path(raw_dir).is_absolute() else Path(raw_dir).resolve()
        try:
            target.relative_to(sr)
        except ValueError as exc:
            raise HTTPException(status_code=403, detail="skill_dir must reside inside state_root") from exc
        from scaffold.v4_forge.skill_interop import AgentShieldScanner
        rep = AgentShieldScanner(require_hive_metadata=bool(body.get("require_hive_metadata", True))).scan(target)
        return {"ok": True, "report": rep.to_dict()}

    @app.post("/api/v4/skills/crystallize")
    async def v4_skills_crystallize(request: Request):
        _require_user_actor(request, "M3: HIVE cannot crystallize skills without user actor")
        body = await _read_json_dict(request, max_bytes=131_072)
        from scaffold.v4_forge.skill_interop import export_promoted_skill
        harness_root = (state_root / "v4_skills").resolve()
        harness_root.mkdir(parents=True, exist_ok=True)
        try:
            res = export_promoted_skill(
                harness_root,
                skill_id=str(body.get("skill_id") or "").strip(),
                name=str(body.get("name") or "").strip(),
                version=str(body.get("version") or "0.1.0").strip(),
                description=str(body.get("description") or "").strip(),
                how_it_works_steps=list(body.get("how_it_works_steps") or ()),
                capability_spec=dict(body.get("capability_spec") or {}),
                harness_name=str(body.get("harness_name") or "hive").strip(),
            )
            return {"ok": True, **res}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v4/retention")
    def v4_retention_list(request: Request, state: str | None = None):
        _require_user_actor(request, "M3: HIVE cannot list user retention items")
        try:
            items = _get_v4_retention().list_items(state=state or None)
            return {"ok": True, "items": items}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/retention/hold")
    async def v4_retention_hold(request: Request):
        _require_user_actor(request, "M3: HIVE cannot place items in retention hold")
        body = await _read_json_dict(request, max_bytes=65_536)
        item_id = str(body.get("item_id") or "").strip()
        if not item_id:
            raise HTTPException(status_code=400, detail="item_id is required")
        try:
            hold_days = int(body.get("hold_days", 30))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="hold_days must be an integer >= 30") from exc
        if hold_days < 30:
            raise HTTPException(status_code=400, detail="DEC-28: hold_days must be >= 30")
        try:
            # Always use server wall clock (now_utc=None) so HTTP callers cannot collapse the 30-day wait.
            rec = _get_v4_retention().hold_item(
                item_id,
                str(body.get("kind") or "note"),
                str(body.get("payload_ref") or item_id),
                str(body.get("reason") or "user_hold"),
                actor="user",
                hold_days=hold_days,
                now_utc=None,
            )
            return {"ok": True, "item": rec}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/retention/restore")
    async def v4_retention_restore(request: Request):
        _require_user_actor(request, "M3: HIVE cannot restore held items")
        body = await _read_json_dict(request, max_bytes=32_768)
        item_id = str(body.get("item_id") or "").strip()
        if not item_id:
            raise HTTPException(status_code=400, detail="item_id is required")
        try:
            rec = _get_v4_retention().restore_item(item_id, actor="user", now_utc=None)
            return {"ok": True, "item": rec}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/retention/advance")
    async def v4_retention_advance(request: Request):
        _require_user_actor(request, "M3: HIVE cannot advance retention queue")
        await _read_json_dict(request, allow_empty=True, max_bytes=16_384)
        res = _get_v4_retention().advance_holding(now_utc=None)
        return {"ok": True, **res}

    @app.post("/api/v4/retention/oblivion")
    async def v4_retention_oblivion(request: Request):
        _require_user_actor(request, "M3: HIVE cannot confirm oblivion")
        body = await _read_json_dict(request, max_bytes=32_768)
        item_id = str(body.get("item_id") or "").strip()
        confirm_phrase = str(body.get("confirm_phrase") or "")
        if not item_id:
            raise HTTPException(status_code=400, detail="item_id is required")
        try:
            rec = _get_v4_retention().confirm_oblivion(
                item_id,
                actor="user",
                confirm_phrase=confirm_phrase,
                now_utc=None,
            )
            return {"ok": True, "item": rec}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v4/safe-mode")
    def v4_safe_mode_status():
        try:
            return {"ok": True, **_get_v4_safe_mode().status()}
        except (OSError, ValueError, OverflowError, json.JSONDecodeError, RecursionError) as exc:
            return JSONResponse(
                status_code=503,
                content={
                    "ok": False,
                    "active": True,
                    "corrupt": True,
                    "error_code": "safe_mode_corrupt",
                    "detail": f"Safe-mode state unavailable: {type(exc).__name__}: {exc}",
                },
                headers={"Cache-Control": "no-store"},
            )

    @app.post("/api/v4/provenance/register")
    async def v4_provenance_register(request: Request):
        _require_user_actor(request, "M3: HIVE cannot register provenance derivations")
        body = await _read_json_dict(request, max_bytes=65_536)
        source_key = str(body.get("source_key") or "").strip()
        derived_id = str(body.get("derived_id") or "").strip()
        derived_kind = str(body.get("derived_kind") or "summary").strip()
        if not source_key or not derived_id:
            raise HTTPException(status_code=400, detail="source_key and derived_id are required")
        try:
            rec = _get_v4_provenance_deps().register_derivation(
                source_key,
                str(body.get("project_id") or "default"),
                derived_id,
                derived_kind,
            )
            return {"ok": True, **rec}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v4/provenance/stale")
    def v4_provenance_stale(request: Request):
        _require_user_actor(request, "M3: HIVE cannot read user provenance stale list")
        return {"ok": True, "stale": _get_v4_provenance_deps().list_stale()}

    @app.get("/api/v4/models/seats")
    def v4_models_seats():
        from scaffold.v4_governance.vram_broker import (
            WATERMARK_MIB,
            load_fit_table,
            model_seat_summary,
            sample_device_vram,
        )
        try:
            summary = model_seat_summary(load_fit_table())
        except (OSError, ValueError, RecursionError):
            raise HTTPException(503, detail="Model results are unavailable.") from None
        return {
            "ok": True,
            **summary,
            "vram": sample_device_vram(),
            "watermark_mib": WATERMARK_MIB,
        }

    @app.post("/api/v4/composition/run")
    async def v4_composition_run(request: Request):
        _require_user_actor(request, "M3: HIVE cannot invoke composition runner")
        body = await _read_json_dict(request, max_bytes=131_072)
        spec = body.get("spec") if isinstance(body.get("spec"), dict) else body
        from scaffold.v4_runtime.composition_runner import run_composition
        # Safe built-in deterministic executors only; no arbitrary code execution.
        def _det_verify(payload: Any) -> dict[str, Any]:
            ok = isinstance(payload, dict) and "expected" in payload and payload.get("actual") == payload.get("expected")
            return {"output": payload, "verified": bool(ok), "marker": "VER" if ok else "OBS"}

        executors = {
            "det_echo": lambda payload: {"output": payload, "marker": "OBS"},
            "det_verify": _det_verify,
            "det_dream": lambda payload: {"output": payload, "marker": "DRM"},
            "det_hyp": lambda payload: {"output": payload, "marker": "HYP"},
        }
        try:
            res = run_composition(spec, executors)
            return {"ok": True, **res}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/ruflo/check")
    async def v4_ruflo_check(request: Request):
        _require_user_actor(request, "M3: HIVE cannot invoke ruflo check")
        body = await _read_json_dict(request, max_bytes=65_536)
        from scaffold.v4_forge import ruflo_adapter as ruflo
        staging = (state_root / "v4_ruflo_staging").resolve()
        staging.mkdir(parents=True, exist_ok=True)
        # Allowlist comes strictly from config (apps.yaml via app_id), never from the caller body.
        app_id = body.get("app_id")
        tool_name = str(body.get("tool") or "")
        raw_mem = body.get("memory_db_path")
        if raw_mem is not None and not isinstance(raw_mem, str):
            raise HTTPException(status_code=400, detail="memory_db_path must be a string")
        try:
            if isinstance(app_id, str) and app_id.strip():
                adapter = ruflo.RufloAdapter(
                    staging,
                    apps_yaml_path=_REPO_ROOT / "scaffold" / "config" / "apps.yaml",
                    app_id=app_id.strip(),
                    install_dir=ruflo.DEFAULT_INSTALL_DIR,
                )
            else:
                adapter = ruflo.RufloAdapter(staging, allowed_tools=frozenset({"status"}), install_dir=ruflo.DEFAULT_INSTALL_DIR)
            call_res = adapter.check(tool_name, memory_db_path=raw_mem)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        # Server computes the real firewall verdict; caller-supplied verdict is never trusted.
        fw_effect = "read" if tool_name == "status" else "local_write"
        fw_risk = 0 if tool_name == "status" else 1
        m = open_membrane()
        try:
            fw_dec = _firewall_check(
                m,
                actor="user",
                tool_id=f"ruflo.{tool_name}",
                effect_kind=fw_effect,
                targets=[call_res["memory_db"]],
                risk_tier=fw_risk,
                data_class="P0",
                preview_plain=f"Dry-run check for ruflo tool {tool_name[:32]}.",
            )
            server_verdict = fw_dec.verdict
        finally:
            m.close()
        try:
            jev_transport = ruflo.make_laya_transport(timeout_s=0.5)
        except Exception:  # noqa: BLE001 - invalid env URL degrades safely to abstain
            jev_transport = None
        advisor = ruflo.JevAdvisor(timeout_s=0.5, transport_fn=jev_transport)
        advice = advisor.advise({"tool": tool_name, "effect_kind": fw_effect, "risk_tier": fw_risk})
        verdict = ruflo.JevAdvisor.apply_advisory(server_verdict, advice)
        return {
            "ok": True,
            "ruflo": call_res,
            "firewall_verdict": server_verdict,
            "jev_advice": advice,
            "effective_verdict": verdict,
        }

    @app.post("/api/v4/ruflo/run")
    async def v4_ruflo_run(request: Request):
        """Start one bounded swarm (lead + 1-3 workers, local gpt-oss, text only). User-started, one at a time."""
        _require_user_actor(request, "M3: HIVE cannot invoke a ruflo swarm")
        if _active_profile_boundaries().get("data_class_max") == "P0":
            raise HTTPException(status_code=403, detail="guest session active: swarm runs are sealed")
        body = await _read_json_dict(request, max_bytes=65_536)
        from scaffold.v4_forge import ruflo_adapter as ruflo

        goal, roles, wall_s = body.get("goal"), body.get("roles"), body.get("wall_s", ruflo.DEFAULT_WALL_S)
        try:
            ruflo.validate_swarm_request(goal, roles)
            if isinstance(wall_s, bool) or not isinstance(wall_s, (int, float)) or not 1 <= wall_s <= ruflo.MAX_WALL_S:
                raise ValueError(f"wall_s must be 1-{int(ruflo.MAX_WALL_S)}")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        run_id = f"swarm-{uuid.uuid4().hex[:12]}"
        staging = (state_root / "v4_ruflo_staging" / run_id).resolve()
        try:
            adapter = ruflo.RufloAdapter(staging, allowed_tools=ruflo.SWARM_TOOLS, install_dir=ruflo.DEFAULT_INSTALL_DIR)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        m = open_membrane()
        try:
            server_verdict = _firewall_check(
                m,
                actor="user",
                tool_id="ruflo.swarm_run",
                effect_kind="local_write",
                targets=[str(adapter.validate_memory_path(ruflo.SWARM_DB_NAME))],
                risk_tier=1,
                data_class="P1",
                preview_plain=f"Run a local ruflo swarm of {len(roles) + 1} text-only agents.",
            ).verdict
        finally:
            m.close()
        try:
            jev_transport = ruflo.make_laya_transport(timeout_s=0.5)
        except Exception:  # noqa: BLE001 - invalid env URL degrades safely to abstain
            jev_transport = None
        advisor = ruflo.JevAdvisor(timeout_s=0.5, transport_fn=jev_transport)
        verdict = advisor.apply_advisory(
            server_verdict,
            advisor.advise({"tool": "swarm_run", "effect_kind": "local_write", "risk_tier": 1}),
        )
        if verdict != "ALLOW":
            raise HTTPException(status_code=403, detail=f"ruflo swarm not allowed: firewall verdict {verdict}")

        def gpu_guard():
            try:
                return _hive_interactive()
            except Exception as exc:  # noqa: BLE001 - no guard, no model call
                logging.getLogger(__name__).warning("ruflo gpu guard unavailable: %s: %s", type(exc).__name__, exc)
                return contextlib.nullcontext({"model": None, "reason": "hive_gpu_guard_unavailable"})

        record: dict[str, Any] = {"state": "running"}
        cancel = threading.Event()

        def work() -> None:
            try:
                adapter.run_swarm(goal, roles, gpu_guard=gpu_guard, cancel=cancel, wall_s=wall_s, record=record)
            except Exception as exc:  # noqa: BLE001 - a run must never stay "running" forever
                logging.getLogger(__name__).warning("ruflo run failed", exc_info=True)
                record.update(state="failed", reason=f"ruflo_internal_error: {type(exc).__name__}")
            (adapter.staging_dir / "result.json").write_text(json.dumps(record, indent=1), encoding="utf-8")

        with _ruflo_lock:
            if any(t.is_alive() for _, _, t in _ruflo_runs.values()):
                raise HTTPException(status_code=409, detail="a ruflo swarm is already running")
            thread = threading.Thread(target=work, name=run_id, daemon=True)
            _ruflo_runs[run_id] = (record, cancel, thread)
            thread.start()
        return {"ok": True, "run_id": run_id, "firewall_verdict": server_verdict, "effective_verdict": verdict}

    def _ruflo_run_or_404(run_id: str):
        run = _ruflo_runs.get(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="unknown ruflo run")
        return run

    @app.get("/api/v4/ruflo/runs/{run_id}")
    def v4_ruflo_status(run_id: str, request: Request):
        _require_user_actor(request, "M3: HIVE cannot read ruflo swarm runs")
        record = _ruflo_run_or_404(run_id)[0]
        return {"ok": True, "run_id": run_id, "run": dict(record, calls=[dict(c) for c in list(record.get("calls") or [])])}

    @app.post("/api/v4/ruflo/runs/{run_id}/cancel")
    def v4_ruflo_cancel(run_id: str, request: Request):
        _require_user_actor(request, "M3: HIVE cannot cancel ruflo swarm runs")
        _ruflo_run_or_404(run_id)[1].set()
        return {"ok": True, "run_id": run_id, "cancel_requested": True}

    # --- Focus 10 Pantheon Projection, Calibration, Trial Comparator, Onboarding, Needs-You & Sensors ---
    @app.get("/api/v4/projection")
    def v4_projection():
        from scaffold.v4_governance.pantheon_projection import (
            build_current_projection,
            validate_projection,
        )
        proj = build_current_projection(source_head=None)
        val = validate_projection(proj)
        return {"ok": bool(val.get("ok")), "projection": proj, "validation": val}

    @app.get("/api/v4/calibration")
    def v4_calibration():
        store = _get_v4_calibration()
        rows = [{**v, **store.calibration_report(v["verifier_id"])} for v in store.list_verifiers()]
        return {"ok": True, "verifiers": rows}

    @app.post("/api/v4/calibration/record")
    async def v4_calibration_record(request: Request):
        _require_user_actor(request, "M3: HIVE cannot record verifier adjudications")
        body = await _read_json_dict(request, max_bytes=65_536)
        verifier_id = body.get("verifier_id")
        if not isinstance(verifier_id, str) or not verifier_id.strip():
            raise HTTPException(status_code=400, detail="verifier_id must be a non-empty string")
        verifier_id = verifier_id.strip()
        has_kind = "kind" in body and body.get("kind") is not None
        has_fam = "model_family" in body and body.get("model_family") is not None
        has_case = "case_id" in body and body.get("case_id") is not None
        if has_kind != has_fam:
            raise HTTPException(status_code=400, detail="kind and model_family must be provided together")
        if not has_kind and not has_case:
            raise HTTPException(status_code=400, detail="provide registration (kind, model_family) or adjudication (case_id)")
        store = _get_v4_calibration()
        try:
            if has_kind:
                kind = body.get("kind")
                model_family = body.get("model_family")
                exact = body.get("exact", True)
                if not isinstance(kind, str) or not kind.strip():
                    raise HTTPException(status_code=400, detail="kind must be a non-empty string")
                if not isinstance(model_family, str) or not model_family.strip():
                    raise HTTPException(status_code=400, detail="model_family must be a non-empty string")
                if not isinstance(exact, bool):
                    raise HTTPException(status_code=400, detail="exact must be a boolean")
                store.register_verifier(verifier_id, kind=kind.strip(), model_family=model_family.strip(), exact=exact)
            adj = None
            if has_case:
                case_id = body.get("case_id")
                builder_family = body.get("builder_family")
                verifier_verdict = body.get("verifier_verdict")
                ground_truth = body.get("ground_truth")
                if not isinstance(case_id, str) or not case_id.strip():
                    raise HTTPException(status_code=400, detail="case_id must be a non-empty string")
                if not isinstance(builder_family, str) or not builder_family.strip():
                    raise HTTPException(status_code=400, detail="builder_family must be a non-empty string")
                if not isinstance(verifier_verdict, bool) or not isinstance(ground_truth, bool):
                    raise HTTPException(status_code=400, detail="verifier_verdict and ground_truth must be booleans")
                adj = store.record_adjudication(
                    verifier_id,
                    case_id=case_id.strip(),
                    builder_family=builder_family.strip(),
                    verifier_verdict=verifier_verdict,
                    ground_truth=ground_truth,
                )
            report = store.calibration_report(verifier_id)
            return {"ok": True, "verifier_id": verifier_id, "adjudication": adj, "report": report}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/trials/compare")
    async def v4_trials_compare(request: Request):
        _require_user_actor(request, "M3: HIVE cannot run trial comparisons")
        body = await _read_json_dict(request, max_bytes=262_144)
        from scaffold.learning.trial_comparator import (
            compare_against_null_arm,
            compare_topologies,
            enforce_mode_activity,
        )
        mode = body.get("mode")
        try:
            if mode == "null_arm":
                min_cases = body.get("min_cases", 1)
                require_zero_reg = body.get("require_zero_regressions", True)
                if isinstance(min_cases, bool) or not isinstance(min_cases, int):
                    raise HTTPException(status_code=400, detail="min_cases must be an integer")
                if not isinstance(require_zero_reg, bool):
                    raise HTTPException(status_code=400, detail="require_zero_regressions must be a boolean")
                res = compare_against_null_arm(
                    body.get("candidate_runs"),
                    body.get("null_arm_runs"),
                    min_cases=min_cases,
                    require_zero_regressions=require_zero_reg,
                )
            elif mode == "topologies":
                topo_runs = body.get("topology_runs")
                if not isinstance(topo_runs, dict):
                    raise HTTPException(status_code=400, detail="topology_runs must be an object")
                res = compare_topologies(topo_runs)
            elif mode == "mode_activity":
                output_markers = body.get("output_markers", [])
                verified = body.get("verified", False)
                if not isinstance(output_markers, list):
                    raise HTTPException(status_code=400, detail="output_markers must be a list")
                if not isinstance(verified, bool):
                    raise HTTPException(status_code=400, detail="verified must be a boolean")
                res = enforce_mode_activity(
                    body.get("activity"),
                    output_markers=output_markers,
                    verified=verified,
                    target_binding=body.get("target_binding", "duty"),
                )
            else:
                raise HTTPException(status_code=400, detail="mode must be null_arm, topologies, or mode_activity")
            return {**(res if isinstance(res, dict) else {}), "ok": True, "mode": mode, "result": res}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (TypeError, ValueError, KeyError, OverflowError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v4/onboarding")
    def v4_onboarding_status(request: Request, pack: str | None = None):
        _require_user_actor(request, "M3: HIVE cannot read user onboarding preferences")
        ob = _get_stage6_onboarding()
        try:
            snap = ob.status()
            if pack is not None:
                snap["acts"] = ob.list_acts(pack=pack)
                snap["pack_preview"] = pack
            return {"ok": True, **snap}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/onboarding/complete")
    async def v4_onboarding_complete(request: Request):
        _require_user_actor(request, "M3: HIVE cannot mutate user onboarding")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="guest_mode_onboarding_refused")
        body = await _read_json_dict(request, max_bytes=65_536)
        act_id = body.get("act_id")
        if not isinstance(act_id, str) or not act_id.strip():
            raise HTTPException(status_code=400, detail="act_id must be a non-empty string")
        preferences = body.get("preferences")
        if preferences is not None and not isinstance(preferences, dict):
            raise HTTPException(status_code=400, detail="preferences must be an object or null")
        try:
            res = _get_stage6_onboarding().complete_act(
                act_id.strip(),
                preferences=preferences,
                actor="user",
                guest_active=_is_guest_active(),
            )
            return {"ok": True, **res}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/onboarding/pack")
    async def v4_onboarding_pack(request: Request):
        _require_user_actor(request, "M3: HIVE cannot change user theme pack")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="guest_mode_onboarding_refused")
        body = await _read_json_dict(request, max_bytes=16_384)
        pack = body.get("pack")
        if not isinstance(pack, str):
            raise HTTPException(status_code=400, detail="pack must be a string")
        try:
            res = _get_stage6_onboarding().set_pack(pack, actor="user")
            return {"ok": True, **res}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/onboarding/edition")
    async def v4_onboarding_edition(request: Request):
        _require_user_actor(request, "M3: HIVE cannot change user edition")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="guest_mode_onboarding_refused")
        body = await _read_json_dict(request, max_bytes=16_384)
        edition = body.get("edition")
        if not isinstance(edition, str):
            raise HTTPException(status_code=400, detail="edition must be a string")
        try:
            res = _get_stage6_onboarding().set_edition(edition, actor="user")
            return {"ok": True, **res}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v4/needs-you/digest")
    def v4_needs_you_digest(request: Request):
        _require_user_actor(request, "M3: HIVE cannot read user needs-you digest")
        q = _get_v4_needs_you()
        digest = q.return_digest(limit=3)
        return {"ok": True, **digest, "quiet_hours": q.get_quiet_hours()}

    @app.post("/api/v4/needs-you/enqueue")
    async def v4_needs_you_enqueue(request: Request):
        body = await _read_json_dict(request, max_bytes=65_536)
        item_id = body.get("item_id")
        mission_id = body.get("mission_id")
        question = body.get("question")
        default_action = body.get("default_action", "defer")
        expires_in_s = body.get("expires_in_s", 86400.0)
        urgent = body.get("urgent", False)
        for fname, val in (("item_id", item_id), ("mission_id", mission_id), ("question", question)):
            if not isinstance(val, str) or not val.strip():
                raise HTTPException(status_code=400, detail=f"{fname} must be a non-empty string")
        if not isinstance(default_action, str):
            raise HTTPException(status_code=400, detail="default_action must be a string")
        if isinstance(expires_in_s, bool) or not isinstance(expires_in_s, (int, float)):
            raise HTTPException(status_code=400, detail="expires_in_s must be a finite positive number")
        try:
            expires_f = float(expires_in_s)
        except (TypeError, ValueError, OverflowError) as exc:
            raise HTTPException(status_code=400, detail="expires_in_s must be a finite positive number") from exc
        if not math.isfinite(expires_f) or expires_f <= 0:
            raise HTTPException(status_code=400, detail="expires_in_s must be a finite positive number")
        if not isinstance(urgent, bool):
            raise HTTPException(status_code=400, detail="urgent must be a boolean")
        try:
            item = _get_v4_needs_you().enqueue(
                item_id.strip(),
                mission_id=mission_id.strip(),
                question=question.strip(),
                default_action=default_action,
                expires_in_s=expires_f,
                urgent=urgent,
            )
            return {"ok": True, "item": item}
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/needs-you/resolve")
    async def v4_needs_you_resolve(request: Request):
        _require_user_actor(request, "M3: HIVE cannot resolve user needs-you items")
        body = await _read_json_dict(request, max_bytes=32_768)
        item_id = body.get("item_id")
        decision = body.get("decision")
        if not isinstance(item_id, str) or not item_id.strip():
            raise HTTPException(status_code=400, detail="item_id must be a non-empty string")
        if not isinstance(decision, str) or not decision.strip():
            raise HTTPException(status_code=400, detail="decision must be a non-empty string")
        q = _get_v4_needs_you()
        try:
            item = q.resolve(item_id.strip(), decision=decision.strip(), actor="user")
            return {"ok": True, "item": item, "digest": q.return_digest(limit=3)}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v4/needs-you/quiet-hours")
    async def v4_needs_you_quiet_hours(request: Request):
        _require_user_actor(request, "M3: HIVE cannot alter user quiet hours")
        body = await _read_json_dict(request, max_bytes=16_384)
        start_hour = body.get("start_hour")
        end_hour = body.get("end_hour")
        for fname, val in (("start_hour", start_hour), ("end_hour", end_hour)):
            if isinstance(val, bool) or not isinstance(val, int) or not 0 <= val <= 23:
                raise HTTPException(status_code=400, detail=f"{fname} must be an integer between 0 and 23")
        try:
            qh = _get_v4_needs_you().set_quiet_hours(start_hour, end_hour, actor="user")
            return {"ok": True, **qh, "quiet_hours": qh}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v4/sensors")
    def v4_sensors_status(request: Request):
        _require_user_actor(request, "M3: HIVE cannot inspect user sensor status")
        s = _get_v4_sensors()
        try:
            return {"ok": True, **s.status(), "audit": s.audit()}
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=503,
                detail="sensor state file corrupt or unreadable; invoke /api/v4/sensors/kill to reset all sensors off",
            ) from exc

    @app.post("/api/v4/sensors/toggle")
    async def v4_sensors_toggle(request: Request):
        _require_user_actor(request, "M3: HIVE cannot toggle user sensors")
        tok = _f17_gates.enable_begin()  # F17 r3 I17: before the body await, so a kill meanwhile voids this toggle
        body = await _read_json_dict(request, max_bytes=16_384)
        kind = body.get("kind")
        enabled = body.get("enabled")
        retention_window_s = body.get("retention_window_s", 0)
        if not isinstance(kind, str) or not kind.strip():
            raise HTTPException(status_code=400, detail="kind must be a non-empty string")
        if not isinstance(enabled, bool):
            raise HTTPException(status_code=400, detail="enabled must be a boolean")
        kind = kind.strip()
        revoke = kind in ("camera", "hand_pose") and not enabled
        if revoke:
            # Even an invalid optional setting or a cancelled worker must close analysis immediately.
            _f17_gates.close_motion(f"{kind}_off")
        if isinstance(retention_window_s, bool) or not isinstance(retention_window_s, int):
            raise HTTPException(status_code=400, detail="retention_window_s must be an integer")
        s = _get_v4_sensors()
        snaps: list[Any] = []

        def _write_on() -> None:
            snaps.append(s.set_sensor(kind, enabled=enabled, retention_window_s=retention_window_s, actor="user"))

        def _apply() -> None:
            # F17 r3 I17: every camera store write goes through F17Gates (serialised on store_lock, never under
            # _stage6_lock). Runs in a worker thread so a kill can land while the write is in progress.
            if kind == "camera" and enabled is True:
                opened = _f17_gates.enable_camera(
                    tok,
                    write_on=_write_on,
                    write_off=lambda: s.set_sensor("camera", enabled=False, retention_window_s=0, actor="user"),
                )
                if opened is False:
                    raise HTTPException(status_code=409, detail="a stop happened while the camera was being enabled; enable it again")
            elif revoke:
                _f17_gates.disable_camera(f"{kind}_off", _write_on)
            else:
                _f17_gates.set_other_sensor(tok, enabled, _write_on)

        try:
            if revoke:
                await asyncio.shield(asyncio.to_thread(_apply))
            else:
                await asyncio.to_thread(_apply)
            return {"ok": True, **snaps[0], "audit": s.audit()}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            msg = str(exc)
            if "corrupt sensor state" in msg or isinstance(exc, (json.JSONDecodeError, UnicodeDecodeError)):
                raise HTTPException(
                    status_code=503,
                    detail="sensor state file corrupt or unreadable; invoke /api/v4/sensors/kill to reset all sensors off",
                ) from exc
            raise HTTPException(status_code=400, detail=msg) from exc
        except KeyError as exc:
            raise HTTPException(
                status_code=503,
                detail="sensor state file corrupt or unreadable; invoke /api/v4/sensors/kill to reset all sensors off",
            ) from exc
        except TypeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(
                status_code=503,
                detail="sensor state file corrupt or unreadable; invoke /api/v4/sensors/kill to reset all sensors off",
            ) from exc

    @app.post("/api/v4/sensors/kill")
    async def v4_sensors_kill(request: Request):
        _require_user_actor(request, "M3: HIVE cannot invoke user sensor kill switch")
        _f17_gates.close_motion("sensor_kill")  # F17 B13: before reading the body, so even a malformed kill closes
        body = await _read_json_dict(request, allow_empty=True, max_bytes=16_384)
        raw_reason = body.get("reason")
        if raw_reason is not None and not isinstance(raw_reason, str):
            raise HTTPException(status_code=400, detail="reason must be a string or null")
        reason = (raw_reason.strip()[:200] if isinstance(raw_reason, str) else "") or "user_kill_switch"
        s = _get_v4_sensors()
        try:
            res = await asyncio.shield(asyncio.to_thread(
                _f17_gates.disable_camera, reason, lambda: s.kill_switch(actor="user", reason=reason)))
            return {"ok": True, **res, "audit": s.audit()}
        except OSError as exc:
            raise HTTPException(status_code=503, detail=f"sensor kill switch I/O error: {type(exc).__name__}") from exc

    # --- Focus 11: W09c Capability Smoke, U07 Schedule Gate, U04 Recipe Graph, W15 Reforge, W07a Slots/World, W14 Device Mesh, W07b Windows Ops ---
    @app.get("/api/v4/coverage/smoke")
    async def v4_coverage_smoke_status():
        try:
            return _get_v4_capability_smoke().latest_status()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"capability smoke store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/coverage/smoke/run")
    async def v4_coverage_smoke_run(request: Request):
        _require_user_actor(request, "M3: HIVE cannot trigger capability smoke runs")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot run capability smoke writes")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before running capability smoke")
        body = await _read_json_dict(request, allow_empty=True, max_bytes=16_384)
        extra_keys = {k for k in body.keys() if k != "capabilities"}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        caps = body.get("capabilities")
        if caps is not None:
            if not isinstance(caps, list) or not all(isinstance(c, str) for c in caps):
                raise HTTPException(status_code=400, detail="capabilities must be a list of strings or null")
        from scaffold.v4_governance.capability_smoke import TamperDetectedError
        try:
            store = _get_v4_capability_smoke()
            run_res = store.run_smoke(capabilities=caps)
            overrides = store.to_projection_overrides()
            latest = store.latest_status()
            return {
                "ok": True,
                "results": run_res.get("results", run_res),
                "capabilities": latest["capabilities"],
                "summary": latest["summary"],
                "model_calls": 0,
                "projection_overrides": overrides,
            }
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError, TamperDetectedError) as exc:
            raise HTTPException(status_code=503, detail=f"capability smoke store error: {type(exc).__name__}") from exc

    @app.get("/api/v4/schedule/gate")
    async def v4_schedule_gate():
        from scaffold.v4_governance.schedule_gate import evaluate_schedule_gate
        return evaluate_schedule_gate()

    @app.get("/api/v4/recipes/graph")
    async def v4_recipes_graph_list(request: Request):
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot inspect owner recipe graphs")
        try:
            return _get_v4_recipe_graph().list_recipes()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"recipe graph store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/recipes/register")
    async def v4_recipes_register(request: Request):
        _require_user_actor(request, "M3: HIVE cannot register recipe graphs directly")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot write recipe graphs")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before mutating recipe graphs")
        body = await _read_json_dict(request, max_bytes=131_072)
        allowed = {"recipe_id", "template_id", "nodes", "edges", "initial_state", "policy_epoch", "hardware_regime"}
        extra_keys = {k for k in body.keys() if k not in allowed}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {[ascii(k) for k in sorted(extra_keys)]}")
        from scaffold.learning.recipe_graph import (
            ComponentNode,
            CyclicGraphError,
            LockedPositionViolation,
            RecipeGraph,
            RecipeGraphError,
            StaleRecipeError,
        )
        recipe_id = body.get("recipe_id")
        template_id = body.get("template_id")
        raw_nodes = body.get("nodes")
        raw_edges = body.get("edges", [])
        initial_state = body.get("initial_state", "UNKNOWN")
        policy_epoch = body.get("policy_epoch", "v4")
        hardware_regime = body.get("hardware_regime", "rtx5070ti-16gb")
        if not isinstance(recipe_id, str) or not isinstance(template_id, str) or not isinstance(raw_nodes, list):
            raise HTTPException(status_code=400, detail="recipe_id, template_id, and nodes list are required")
        if not isinstance(raw_edges, list) or not isinstance(initial_state, str):
            raise HTTPException(status_code=400, detail="edges must be a list and initial_state a string")
        if not isinstance(policy_epoch, str) or not isinstance(hardware_regime, str):
            raise HTTPException(status_code=400, detail="policy_epoch and hardware_regime must be strings")
        try:
            nodes = []
            for item in raw_nodes:
                if not isinstance(item, dict):
                    raise ValueError("each node must be an object")
                nodes.append(
                    ComponentNode(
                        node_id=item.get("node_id"),
                        kind=item.get("kind"),
                        version=item.get("version"),
                        digest_sha256=item.get("digest_sha256"),
                        seat_id=item.get("seat_id"),
                        lock=item.get("lock", "open"),
                        metadata=item.get("metadata"),
                    )
                )
            edges = []
            for edge in raw_edges:
                if not isinstance(edge, (list, tuple)) or len(edge) != 2 or not all(isinstance(x, str) for x in edge):
                    raise ValueError("each edge must be a 2-element string pair")
                edges.append((edge[0], edge[1]))
            graph = RecipeGraph(
                recipe_id=recipe_id,
                template_id=template_id,
                nodes=nodes,
                edges=edges,
                policy_epoch=policy_epoch,
                hardware_regime=hardware_regime,
            )
            rec = _get_v4_recipe_graph().register_recipe(graph, initial_state=initial_state)
            return {"ok": True, "recipe": rec}
        except (LockedPositionViolation, CyclicGraphError, StaleRecipeError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (RecipeGraphError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"recipe graph store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/recipes/invalidate")
    async def v4_recipes_invalidate(request: Request):
        _require_user_actor(request, "M3: HIVE cannot trigger recipe invalidation directly")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot invalidate recipe graphs")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before invalidating recipe graphs")
        body = await _read_json_dict(request, max_bytes=32_768)
        extra_keys = {k for k in body.keys() if k not in ("node_id", "new_digest_sha256", "new_version", "reason")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        from scaffold.learning.recipe_graph import RecipeGraphError
        node_id = body.get("node_id")
        new_digest = body.get("new_digest_sha256")
        new_version = body.get("new_version")
        reason = body.get("reason", "component_digest_changed")
        if not isinstance(node_id, str) or not isinstance(new_digest, str) or not isinstance(reason, str):
            raise HTTPException(status_code=400, detail="node_id, new_digest_sha256, and reason strings are required")
        if new_version is not None and not isinstance(new_version, str):
            raise HTTPException(status_code=400, detail="new_version must be a string or null")
        try:
            return _get_v4_recipe_graph().record_component_update(
                node_id=node_id,
                new_digest_sha256=new_digest,
                new_version=new_version,
                reason=reason,
            )
        except (RecipeGraphError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"recipe graph store error: {type(exc).__name__}") from exc

    @app.get("/api/v4/reforge/proposals")
    async def v4_reforge_proposals(request: Request):
        _require_user_actor(request, "M3: HIVE cannot read Reforge proposals as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot inspect owner Reforge proposals")
        try:
            gate = _get_v4_reforge()
            return {
                "ok": True,
                "proposals": gate.list_proposals(),
                "forbidden_zones": gate.forbidden_zones(),
            }
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"reforge store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/reforge/propose")
    async def v4_reforge_propose(request: Request):
        _require_user_actor(request, "M3: HIVE cannot submit Reforge proposals as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot submit Reforge proposals")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before proposing Reforge")
        body = await _read_json_dict(request, max_bytes=262_144)
        allowed = {"adaptation_class", "title", "rationale", "target_paths", "diff_text", "file_updates"}
        extra_keys = {k for k in body.keys() if k not in allowed}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {[ascii(k) for k in sorted(extra_keys)]}")
        from scaffold.v4_governance.reforge_gate import ReforgeRefused
        adaptation_class = body.get("adaptation_class")
        title = body.get("title")
        rationale = body.get("rationale")
        target_paths = body.get("target_paths")
        diff_text = body.get("diff_text")
        file_updates = body.get("file_updates")
        if not isinstance(adaptation_class, str) or not isinstance(title, str) or not isinstance(rationale, str):
            raise HTTPException(status_code=400, detail="adaptation_class, title, and rationale strings are required")
        if not isinstance(target_paths, list) or not all(isinstance(p, str) for p in target_paths):
            raise HTTPException(status_code=400, detail="target_paths must be a list of strings")
        if diff_text is not None and not isinstance(diff_text, str):
            raise HTTPException(status_code=400, detail="diff_text must be a string or null")
        if file_updates is not None and (
            not isinstance(file_updates, dict)
            or not all(isinstance(k, str) and isinstance(v, str) for k, v in file_updates.items())
        ):
            raise HTTPException(status_code=400, detail="file_updates must be a string-to-string map or null")
        ws = (state_root / "v4_reforge_workspace").resolve()
        ws.mkdir(parents=True, exist_ok=True)
        try:
            res = _get_v4_reforge().propose(
                workspace_root=ws,
                adaptation_class=adaptation_class,
                title=title,
                rationale=rationale,
                target_paths=target_paths,
                diff_text=diff_text,
                file_updates=file_updates,
                actor="user",
                stop_latched=False,
                guest_mode=False,
            )
            if res.get("status") == "rejected":
                reasons = res.get("reasons") or ["proposal rejected by ReforgeGate"]
                raise HTTPException(status_code=403, detail="; ".join(str(r) for r in reasons))
            return {"ok": True, "proposal": res, "dry_run": res.get("dry_run", res)}
        except ReforgeRefused as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"reforge store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/reforge/apply")
    async def v4_reforge_apply(request: Request):
        _require_user_actor(request, "M3: HIVE cannot apply Reforge proposals as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot apply Reforge proposals")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before applying Reforge")
        body = await _read_json_dict(request, max_bytes=65_536)
        extra_keys = {k for k in body.keys() if k not in ("proposal_id", "grant")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        from scaffold.v4_governance.reforge_gate import ReforgeGrantError, ReforgeRefused
        proposal_id = body.get("proposal_id")
        grant = body.get("grant")
        if not isinstance(proposal_id, str) or not proposal_id.strip():
            raise HTTPException(status_code=400, detail="proposal_id string is required")
        if not isinstance(grant, dict):
            raise HTTPException(status_code=403, detail="R3 user-signed Ed25519 grant dict is required")
        try:
            res = _get_v4_reforge().apply(
                proposal_id=proposal_id.strip(),
                grant=grant,
                actor="user",
                stop_latched=False,
                guest_mode=False,
            )
            return {"ok": True, "applied": res}
        except (ReforgeGrantError, ReforgeRefused) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"reforge store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/reforge/rollback")
    async def v4_reforge_rollback(request: Request):
        # Intentionally permitted even while STOP is latched: 1-step rollback is a user recovery action.
        _require_user_actor(request, "M3: HIVE cannot roll back Reforge proposals as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot roll back Reforge proposals")
        body = await _read_json_dict(request, max_bytes=16_384)
        extra_keys = {k for k in body.keys() if k not in ("proposal_id", "force")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        from scaffold.v4_governance.reforge_gate import ReforgeRefused
        proposal_id = body.get("proposal_id")
        force = body.get("force", False)
        if not isinstance(proposal_id, str) or not proposal_id.strip():
            raise HTTPException(status_code=400, detail="proposal_id string is required")
        if not isinstance(force, bool):
            raise HTTPException(status_code=400, detail="force must be a boolean")
        try:
            res = _get_v4_reforge().rollback(
                proposal_id=proposal_id.strip(),
                actor="user",
                guest_mode=False,
                force=force,
            )
            return {"ok": True, "rolled_back": res}
        except ReforgeRefused as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"reforge store error: {type(exc).__name__}") from exc

    @app.get("/api/v4/slots/world")
    async def v4_slots_world(pack: str | None = None, edition: str | None = None):
        from scaffold.stage6.pack_and_slots import (
            build_menus_from_slots,
            build_world_map,
            load_slots_and_packs,
        )
        try:
            catalog = load_slots_and_packs()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"slots catalog unavailable: {type(exc).__name__}") from exc
        available_packs = sorted((catalog.get("theme_packs") or {}).keys())
        available_editions = tuple((catalog.get("editions_by_id") or {}).keys()) or (
            "edition.butler",
            "edition.genie",
            "edition.pantheon",
        )
        active_pack = pack
        if not active_pack:
            if _lazy["onboarding"] is not None:
                try:
                    active_pack = _lazy["onboarding"].get_state().get("active_pack") or "plain"
                except Exception:
                    active_pack = "plain"
            else:
                active_pack = "plain"
        active_edition = edition or "edition.butler"
        if active_pack not in available_packs:
            raise HTTPException(status_code=400, detail=f"unknown pack {active_pack!r}")
        if active_edition not in available_editions:
            raise HTTPException(status_code=400, detail=f"unknown edition {active_edition!r}")
        try:
            custom_labels = {} if _is_guest_active() else _get_stage6_slot_labels().get_labels()
            menus = build_menus_from_slots(
                pack=active_pack,
                edition=active_edition,
                custom_labels=custom_labels,
                catalog=catalog,
            )
            world_map = build_world_map(
                pack=active_pack,
                custom_labels=custom_labels,
                catalog=catalog,
            )
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"slot label store error: {type(exc).__name__}") from exc
        return {
            "ok": True,
            "pack": active_pack,
            "edition": active_edition,
            "packs": available_packs,
            "menus": menus,
            "world_map": world_map,
            "custom_labels": custom_labels,
        }

    @app.post("/api/v4/slots/label")
    async def v4_slots_label_set(request: Request):
        _require_user_actor(request, "M3: HIVE cannot edit cosmetic slot labels")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot persist slot labels")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before editing slot labels")
        body = await _read_json_dict(request, max_bytes=16_384)
        slot_id = body.get("slot_id")
        label = body.get("label")
        if not isinstance(slot_id, str) or not isinstance(label, str):
            raise HTTPException(status_code=400, detail="slot_id and label strings are required")
        extra_keys = {k for k in body.keys() if k not in ("slot_id", "label")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"cosmetic label only; unsupported fields: {sorted(extra_keys)}")
        try:
            store = _get_stage6_slot_labels()
            res = store.set_label(slot_id, label, actor="user", guest_mode=False)
            return {
                "ok": True,
                "slot_id": res["slot_id"],
                "label": res["label"],
                "custom_labels": store.get_labels(),
            }
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"slot label store error: {type(exc).__name__}") from exc

    @app.get("/api/v4/mesh/status")
    async def v4_mesh_status(request: Request):
        _require_user_actor(request, "M3: HIVE cannot inspect device mesh state as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot inspect owner device mesh")
        from scaffold.v4_runtime.device_mesh import collect_local_host_report
        from scaffold.v4_runtime.mesh_lan_gate import MeshLanConfig, load_mesh_lan_config, policy_snapshot
        try:
            local_report = collect_local_host_report()
        except (OSError, RuntimeError, ValueError, TypeError):
            local_report = None
        lan_policy_error: str | None = None
        try:
            lan_cfg = load_mesh_lan_config()
            lan_policy = policy_snapshot(lan_cfg)
        except (ValueError, PermissionError) as exc:
            lan_policy = policy_snapshot(MeshLanConfig())
            lan_policy_error = str(exc)
        try:
            res = _get_v4_device_mesh().status(local_report=local_report)
            res["lan_policy"] = lan_policy
            if lan_policy_error is not None:
                res["lan_policy_error"] = lan_policy_error
            return res
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"device mesh store error: {type(exc).__name__}") from exc

    @app.get("/api/v4/mesh/lan-policy")
    async def v4_mesh_lan_policy(request: Request):
        _require_user_actor(request, "M3: HIVE cannot inspect LAN mesh policy as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot inspect LAN mesh policy")
        from scaffold.v4_runtime.mesh_lan_gate import MeshLanConfig, load_mesh_lan_config, policy_snapshot
        try:
            return {"ok": True, **policy_snapshot(load_mesh_lan_config())}
        except (ValueError, PermissionError) as exc:
            return {"ok": False, "error": str(exc), **policy_snapshot(MeshLanConfig())}

    @app.post("/api/v4/mesh/report")
    async def v4_mesh_submit_report(request: Request):
        # HIVE actor is allowed to relay here because submit_node_report requires a paired
        # device's Ed25519 signature over DOMAIN_NODE_REPORT; ttl_s is capped to DEFAULT_REPORT_TTL_S
        # so an untrusted forwarder cannot extend an unsigned TTL beyond 120 s.
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot submit device presence reports")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before accepting node reports")
        body = await _read_json_dict(request, max_bytes=16_384)
        extra_keys = {k for k in body.keys() if k not in ("envelope", "ttl_s")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        envelope = body.get("envelope")
        if not isinstance(envelope, dict):
            raise HTTPException(status_code=400, detail="envelope must be an object")
        from scaffold.v4_governance.trust_ladder import BadSignatureError
        from scaffold.v4_runtime.device_mesh import (
            DEFAULT_REPORT_TTL_S,
            DeviceMeshError,
            DeviceRevokedError,
            PairingError,
            StopLatchedError,
        )
        ttl_raw = body.get("ttl_s", DEFAULT_REPORT_TTL_S)
        if isinstance(ttl_raw, bool) or not isinstance(ttl_raw, (int, float)):
            raise HTTPException(status_code=400, detail="ttl_s must be a finite number")
        try:
            ttl_val = float(ttl_raw)
        except OverflowError as exc:
            raise HTTPException(status_code=400, detail="ttl_s overflows float") from exc
        if not math.isfinite(ttl_val) or ttl_val < 1.0 or ttl_val > DEFAULT_REPORT_TTL_S:
            raise HTTPException(
                status_code=400,
                detail=f"ttl_s must be a finite number in [1.0, {DEFAULT_REPORT_TTL_S}]",
            )
        try:
            return _get_v4_device_mesh().submit_node_report(envelope, ttl_s=ttl_val)
        except (DeviceRevokedError, PairingError, BadSignatureError, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except StopLatchedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (DeviceMeshError, ValueError, TypeError, OverflowError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"device mesh store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/mesh/workers/register")
    async def v4_mesh_register_worker(request: Request):
        _require_user_actor(request, "M3: HIVE cannot register mesh workers as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot register mesh workers")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before registering workers")
        body = await _read_json_dict(request, max_bytes=16_384)
        extra_keys = {k for k in body.keys() if k not in ("worker_id", "capabilities", "device_id")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {[ascii(k) for k in sorted(extra_keys)]}")
        worker_id = body.get("worker_id")
        capabilities = body.get("capabilities")
        device_id = body.get("device_id")
        if not isinstance(worker_id, str) or not worker_id.strip():
            raise HTTPException(status_code=400, detail="worker_id must be a non-empty string")
        if not isinstance(capabilities, list) or not capabilities or any(not isinstance(c, str) or not c.strip() for c in capabilities):
            raise HTTPException(status_code=400, detail="capabilities must be a non-empty list of non-empty strings")
        if device_id is not None and (not isinstance(device_id, str) or not device_id.strip()):
            raise HTTPException(status_code=400, detail="device_id must be null or a non-empty string")
        from scaffold.v4_runtime.device_mesh import DeviceMeshError, DeviceRevokedError, PairingError
        try:
            return _get_v4_device_mesh().register_worker(
                worker_id, capabilities, device_id=device_id
            )
        except (DeviceRevokedError, PairingError, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (DeviceMeshError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"device mesh store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/mesh/jobs/dispatch")
    async def v4_mesh_dispatch_job(request: Request):
        _require_user_actor(request, "M3: HIVE cannot dispatch mesh jobs as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot dispatch mesh jobs")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before dispatching mesh jobs")
        body = await _read_json_dict(request, max_bytes=16_384)
        allowed = {
            "job_id", "payload_digest", "required_capability", "lease_ttl_s",
            "require_fresh_report", "data_class", "allow_p1_offload",
        }
        extra_keys = {k for k in body.keys() if k not in allowed}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {[ascii(k) for k in sorted(extra_keys)]}")
        job_id = body.get("job_id")
        payload_digest = body.get("payload_digest")
        required_capability = body.get("required_capability")
        lease_ttl_raw = body.get("lease_ttl_s", 30.0)
        require_fresh = body.get("require_fresh_report", True)
        raw_data_class = body.get("data_class")
        allow_p1 = body.get("allow_p1_offload", False)
        if not all(isinstance(v, str) and v.strip() for v in (job_id, payload_digest, required_capability)):
            raise HTTPException(status_code=400, detail="job_id, payload_digest, and required_capability are required strings")
        if raw_data_class is not None:
            if not isinstance(raw_data_class, str):
                raise HTTPException(status_code=400, detail="data_class must be a string")
            try:
                raw_data_class.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise HTTPException(status_code=400, detail="data_class contains invalid UTF-8") from exc
        if type(allow_p1) is not bool:
            raise HTTPException(status_code=400, detail="allow_p1_offload must be a boolean")
        if isinstance(lease_ttl_raw, bool) or not isinstance(lease_ttl_raw, (int, float)):
            raise HTTPException(status_code=400, detail="lease_ttl_s must be a finite positive number")
        try:
            lease_ttl_val = float(lease_ttl_raw)
        except OverflowError as exc:
            raise HTTPException(status_code=400, detail="lease_ttl_s overflows float") from exc
        if not math.isfinite(lease_ttl_val) or lease_ttl_val <= 0.0:
            raise HTTPException(status_code=400, detail="lease_ttl_s must be a finite positive number")
        if type(require_fresh) is not bool:
            raise HTTPException(status_code=400, detail="require_fresh_report must be a boolean")
        from scaffold.v4_runtime.device_mesh import (
            DataClassPolicyError, DeviceMeshError, DeviceRevokedError, StopLatchedError,
        )
        try:
            return _get_v4_device_mesh().dispatch_job(
                job_id,
                payload_digest,
                required_capability,
                lease_ttl_s=lease_ttl_val,
                require_fresh_report=require_fresh,
                stop_latched=False,
                data_class=raw_data_class,
                allow_p1_offload=allow_p1,
            )
        except StopLatchedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (DataClassPolicyError, DeviceRevokedError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (DeviceMeshError, ValueError, TypeError, OverflowError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"device mesh store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/mesh/jobs/failover")
    async def v4_mesh_failover_jobs(request: Request):
        _require_user_actor(request, "M3: HIVE cannot trigger mesh job failover as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot trigger mesh job failover")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before failing over mesh jobs")
        body = await _read_json_dict(request, allow_empty=True, max_bytes=4096)
        extra_keys = {k for k in body.keys() if k not in ("require_fresh_report",)}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        require_fresh = body.get("require_fresh_report", True)
        if type(require_fresh) is not bool:
            raise HTTPException(status_code=400, detail="require_fresh_report must be a boolean")
        from scaffold.v4_runtime.device_mesh import DeviceMeshError, StopLatchedError
        try:
            return _get_v4_device_mesh().failover_expired_leases(
                require_fresh_report=require_fresh,
                stop_latched=False,
            )
        except StopLatchedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (DeviceMeshError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"device mesh store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/mesh/jobs/heartbeat")
    async def v4_mesh_heartbeat_job(request: Request):
        # Allowed for user token or HIVE worker token: DeviceMeshStore.heartbeat verifies
        # constant-time lease_token ownership on an active unexpired lease of a healthy paired worker.
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot send mesh job heartbeats")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before heartbeating mesh jobs")
        body = await _read_json_dict(request, max_bytes=16_384)
        extra_keys = {k for k in body.keys() if k not in ("job_id", "worker_id", "lease_token", "extend_s")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {[ascii(k) for k in sorted(extra_keys)]}")
        job_id = body.get("job_id")
        worker_id = body.get("worker_id")
        lease_token = body.get("lease_token")
        extend_raw = body.get("extend_s", 30.0)
        if not all(isinstance(v, str) and v.strip() for v in (job_id, worker_id, lease_token)):
            raise HTTPException(status_code=400, detail="job_id, worker_id, and lease_token are required strings")
        if isinstance(extend_raw, bool) or not isinstance(extend_raw, (int, float)):
            raise HTTPException(status_code=400, detail="extend_s must be a finite positive number")
        try:
            extend_val = float(extend_raw)
        except OverflowError as exc:
            raise HTTPException(status_code=400, detail="extend_s overflows float") from exc
        if not math.isfinite(extend_val) or extend_val < 0.1 or extend_val > 3600.0:
            raise HTTPException(status_code=400, detail="extend_s must be a finite number in [0.1, 3600.0]")
        from scaffold.v4_runtime.device_mesh import DeviceMeshError, DeviceRevokedError, StaleLeaseError
        try:
            return _get_v4_device_mesh().heartbeat(job_id, worker_id, lease_token, extend_s=extend_val)
        except (StaleLeaseError, DeviceRevokedError, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (DeviceMeshError, ValueError, TypeError, OverflowError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"device mesh store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/mesh/jobs/complete")
    async def v4_mesh_complete_job(request: Request):
        # Allowed for user token or HIVE worker token: DeviceMeshStore.complete_job enforces
        # constant-time lease_token match on the active unexpired lease owner.
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot complete mesh jobs")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before completing mesh jobs")
        body = await _read_json_dict(request, max_bytes=16_384)
        extra_keys = {k for k in body.keys() if k not in ("job_id", "worker_id", "lease_token", "result_digest")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {[ascii(k) for k in sorted(extra_keys)]}")
        job_id = body.get("job_id")
        worker_id = body.get("worker_id")
        lease_token = body.get("lease_token")
        result_digest = body.get("result_digest")
        if not all(isinstance(v, str) and v.strip() for v in (job_id, worker_id, lease_token, result_digest)):
            raise HTTPException(
                status_code=400,
                detail="job_id, worker_id, lease_token, and result_digest are required strings",
            )
        from scaffold.v4_runtime.device_mesh import DeviceMeshError, DeviceRevokedError, StaleLeaseError
        try:
            return _get_v4_device_mesh().complete_job(job_id, worker_id, lease_token, result_digest)
        except (StaleLeaseError, DeviceRevokedError, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (DeviceMeshError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"device mesh store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/mesh/offload/advise")
    async def v4_mesh_offload_advise(request: Request):
        _require_user_actor(request, "M3: HIVE cannot query offload advice as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot query mesh offload advice")
        body = await _read_json_dict(request, max_bytes=16_384)
        allowed = {
            "data_class", "bytes_up", "bytes_down", "required_capability",
            "queue_local_s", "load_local_s", "run_local_s", "margin_s",
            "allow_p1_offload", "worker_estimates",
        }
        extra_keys = {k for k in body.keys() if k not in allowed}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {[ascii(k) for k in sorted(extra_keys)]}")

        def _req_nonneg_float(raw: Any, name: str, *, allow_none: bool = False) -> float | None:
            if raw is None and allow_none:
                return None
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise HTTPException(status_code=400, detail=f"{name} must be a finite non-negative number")
            try:
                fval = float(raw)
            except OverflowError as exc:
                raise HTTPException(status_code=400, detail=f"{name} overflows float") from exc
            if not math.isfinite(fval) or fval < 0.0:
                raise HTTPException(status_code=400, detail=f"{name} must be a finite non-negative number")
            return fval

        data_class = body.get("data_class")
        if not isinstance(data_class, str) or not data_class.strip():
            raise HTTPException(status_code=400, detail="data_class must be a non-empty string")
        try:
            data_class.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise HTTPException(status_code=400, detail="data_class contains invalid UTF-8") from exc
        bytes_up = body.get("bytes_up")
        bytes_down = body.get("bytes_down")
        if type(bytes_up) is not int or bytes_up < 0 or type(bytes_down) is not int or bytes_down < 0:
            raise HTTPException(status_code=400, detail="bytes_up and bytes_down must be non-negative integers")
        req_cap = body.get("required_capability")
        if req_cap is not None and (not isinstance(req_cap, str) or not req_cap.strip()):
            raise HTTPException(status_code=400, detail="required_capability must be null or a non-empty string")
        if req_cap is not None:
            try:
                req_cap.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise HTTPException(status_code=400, detail="required_capability contains invalid UTF-8") from exc
        allow_p1 = body.get("allow_p1_offload", False)
        if type(allow_p1) is not bool:
            raise HTTPException(status_code=400, detail="allow_p1_offload must be a boolean")
        q_loc = _req_nonneg_float(body.get("queue_local_s"), "queue_local_s", allow_none=True)
        l_loc = _req_nonneg_float(body.get("load_local_s"), "load_local_s", allow_none=True)
        r_loc = _req_nonneg_float(body.get("run_local_s"), "run_local_s", allow_none=True)
        margin_s = _req_nonneg_float(body.get("margin_s", 0.05), "margin_s")

        raw_ests = body.get("worker_estimates", {})
        if not isinstance(raw_ests, dict):
            raise HTTPException(status_code=400, detail="worker_estimates must be an object")
        est_allowed = {"setup_s", "queue_remote_s", "load_remote_s", "run_remote_s", "bits_per_s", "rtt_s"}
        clean_ests: dict[str, dict[str, float | None]] = {}
        for wid, est in raw_ests.items():
            if not isinstance(wid, str) or not wid.strip() or not isinstance(est, dict):
                raise HTTPException(status_code=400, detail="worker_estimates must map worker_id strings to objects")
            try:
                wid.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise HTTPException(status_code=400, detail="worker_estimates key contains invalid UTF-8") from exc
            ek_extra = {k for k in est.keys() if k not in est_allowed}
            if ek_extra:
                raise HTTPException(status_code=400, detail=f"unsupported worker_estimates fields: {[ascii(k) for k in sorted(ek_extra)]}")
            clean_ests[wid] = {k: _req_nonneg_float(v, f"worker_estimates.{ascii(wid)}.{k}", allow_none=True) for k, v in est.items()}

        from scaffold.v4_runtime.node_capability import HARDWARE_NOTE, HARDWARE_TESTED, choose_preferred_worker
        try:
            candidates = _get_v4_device_mesh().list_offload_candidates(required_capability=req_cap)
            merged_candidates = []
            for cand in candidates:
                est = clean_ests.get(cand["worker_id"], {})
                merged_candidates.append(
                    {
                        **cand,
                        "bits_per_s": est.get("bits_per_s") if est.get("bits_per_s") is not None else cand.get("bits_per_s"),
                        "rtt_s": est.get("rtt_s") if est.get("rtt_s") is not None else cand.get("rtt_s"),
                        "setup_s": est.get("setup_s", 0.0),
                        "queue_remote_s": est.get("queue_remote_s", 0.0),
                        "load_remote_s": est.get("load_remote_s", 0.0),
                        "run_remote_s": est.get("run_remote_s"),
                    }
                )
            decision = choose_preferred_worker(
                merged_candidates,
                data_class=data_class.strip(),
                bytes_up=bytes_up,
                bytes_down=bytes_down,
                queue_local_s=q_loc,
                load_local_s=l_loc,
                run_local_s=r_loc,
                margin_s=margin_s if margin_s is not None else 0.05,
                allow_p1_offload=allow_p1,
            )
            return {
                "ok": True,
                "authority": "coordinator_advisory",
                "data_class": data_class.strip(),
                "hardware_tested": HARDWARE_TESTED,
                "hardware_note": HARDWARE_NOTE,
                **decision,
            }
        except (ValueError, TypeError, OverflowError) as exc:
            safe_detail = str(exc).encode("utf-8", errors="backslashreplace").decode("utf-8")
            raise HTTPException(status_code=400, detail=safe_detail) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"device mesh store error: {type(exc).__name__}") from exc

    @app.get("/api/v4/mesh/companion-preview")
    async def v4_mesh_companion_preview(request: Request):
        _require_user_actor(request, "M3: HIVE cannot read companion preview as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot access companion preview")
        form = (request.query_params.get("form") or "watch").strip().lower()
        if form not in ("watch", "phone"):
            raise HTTPException(status_code=400, detail="form must be 'watch' or 'phone'")
        batt_raw = request.query_params.get("battery_pct")
        battery_pct: float | None = None
        if batt_raw is not None and batt_raw != "":
            try:
                battery_pct = float(batt_raw)
            except (ValueError, OverflowError) as exc:
                raise HTTPException(status_code=400, detail="battery_pct must be a finite number in [0, 100]") from exc
            if not math.isfinite(battery_pct) or battery_pct < 0.0 or battery_pct > 100.0:
                raise HTTPException(status_code=400, detail="battery_pct must be a finite number in [0, 100]")
        from scaffold.v4_runtime.device_mesh import collect_local_host_report
        from scaffold.v4_runtime.mesh_lan_gate import MeshLanConfig, load_mesh_lan_config
        from scaffold.v4_runtime.node_capability import LOW_BATTERY_PCT
        try:
            local_report = collect_local_host_report()
        except (OSError, RuntimeError, ValueError, TypeError):
            local_report = None
        try:
            lan_enabled = load_mesh_lan_config().lan_enabled
        except (ValueError, PermissionError):
            lan_enabled = MeshLanConfig().lan_enabled
        try:
            snap = _get_v4_device_mesh().status(local_report=local_report)
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"device mesh store error: {type(exc).__name__}") from exc
        devices = snap.get("devices") or []
        leases = snap.get("leases") or []
        paired_count = sum(1 for d in devices if d.get("status") == "paired")
        fresh_count = sum(1 for d in devices if d.get("report_fresh") is True)
        active_leases = sum(1 for ls in leases if ls.get("state") == "active")
        low_battery = battery_pct is not None and battery_pct < LOW_BATTERY_PCT
        if low_battery:
            visual_mode, still_profile = "still", "minimal_glyph"
        elif form == "watch":
            visual_mode, still_profile = "still", "code_driven_ui"
        else:
            visual_mode, still_profile = "compact", None
        brain_id = (snap.get("duties") or {}).get("brain_device_id")
        brain_scope = "local" if brain_id == "local_host" else ("paired" if brain_id else "none")
        payload = {
            "ok": True,
            "form": form,
            "visual_mode": visual_mode,
            "still_profile": still_profile,
            "title": "Troll OS Mesh",
            "subtitle": f"{paired_count} paired · {fresh_count} fresh · {active_leases} active",
            "actions": [{"id": "open_on_pc", "label": "Open on PC"}],
            "redacted": True,
            "paired_count": paired_count,
            "fresh_count": fresh_count,
            "active_leases": active_leases,
            "brain_scope": brain_scope,
            "lan_enabled": bool(lan_enabled),
            "battery_pct": battery_pct,
            "hardware_tested": False,
            "hardware_note": "emulated companion preview only; physical watch/phone hardware NOT_RUN",
        }
        return JSONResponse(content=payload, headers={"Cache-Control": "no-store, private"})

    @app.post("/api/v4/mesh/pair/challenge")
    async def v4_mesh_pair_challenge(request: Request):
        _require_user_actor(request, "M3: HIVE cannot issue device pairing challenges")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot pair devices")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before pairing devices")
        body = await _read_json_dict(request, allow_empty=True, max_bytes=16_384)
        extra_keys = {k for k in body.keys() if k not in ("device_name", "device_role", "ttl_s")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        device_name = body.get("device_name") or "companion-device"
        device_role = body.get("device_role") or "phone_companion"
        ttl_s = body.get("ttl_s", 120.0)
        if not isinstance(device_name, str) or not isinstance(device_role, str):
            raise HTTPException(status_code=400, detail="device_name and device_role must be strings")
        if isinstance(ttl_s, bool) or not isinstance(ttl_s, (int, float)):
            raise HTTPException(status_code=400, detail="ttl_s must be a finite number")
        try:
            ch = _get_v4_device_mesh().issue_pairing_challenge(
                device_name=device_name,
                device_role=device_role,
                ttl_s=float(ttl_s),
                actor="user",
                guest_mode=False,
            )
            return {"ok": True, "challenge": ch, **ch}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"device mesh store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/mesh/pair/confirm")
    async def v4_mesh_pair_confirm(request: Request):
        _require_user_actor(request, "M3: HIVE cannot confirm device pairing")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot confirm device pairing")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before confirming device pairing")
        body = await _read_json_dict(request, max_bytes=16_384)
        extra_keys = {k for k in body.keys() if k not in ("challenge_id", "device_id", "pubkey_hex", "signature_hex")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        from scaffold.v4_governance.trust_ladder import StoreWriteRejected
        from scaffold.v4_runtime.device_mesh import DeviceMeshError, PairingError
        challenge_id = body.get("challenge_id")
        device_id = body.get("device_id")
        pubkey_hex = body.get("pubkey_hex")
        signature_hex = body.get("signature_hex")
        if not all(isinstance(v, str) and v for v in (challenge_id, device_id, pubkey_hex, signature_hex)):
            raise HTTPException(status_code=400, detail="challenge_id, device_id, pubkey_hex, and signature_hex are required")
        try:
            dev = _get_v4_device_mesh().confirm_pairing(
                challenge_id=challenge_id,
                device_id=device_id,
                pubkey_hex=pubkey_hex,
                signature_hex=signature_hex,
                actor="user",
                guest_mode=False,
            )
            return {"ok": True, "device": dev}
        except (PairingError, StoreWriteRejected, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (DeviceMeshError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"device mesh store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/mesh/pair/revoke")
    async def v4_mesh_pair_revoke(request: Request):
        _require_user_actor(request, "M3: HIVE cannot revoke paired devices")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot revoke paired devices")
        body = await _read_json_dict(request, max_bytes=16_384)
        extra_keys = {k for k in body.keys() if k not in ("device_id", "reason")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        from scaffold.v4_runtime.device_mesh import DeviceMeshError, PairingError
        device_id = body.get("device_id")
        reason = body.get("reason") or "user_revoked"
        if not isinstance(device_id, str) or not device_id.strip() or not isinstance(reason, str):
            raise HTTPException(status_code=400, detail="device_id and reason strings are required")
        try:
            res = _get_v4_device_mesh().revoke_device(
                device_id=device_id.strip(),
                reason=reason,
                actor="user",
                guest_mode=False,
            )
            return {"ok": True, "revoked": True, "device_id": device_id.strip(), "detail": res}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (PairingError, DeviceMeshError, ValueError, KeyError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"device mesh store error: {type(exc).__name__}") from exc

    @app.get("/api/v4/ops/install-status")
    async def v4_ops_install_status():
        import platform as _platform
        from scaffold.v4_governance.windows_ops import PROTECTED_ROOT_PATTERNS
        res = _get_v4_windows_ops().get_install_status()
        return {
            "ok": True,
            "portable_verifier_ready": True,
            "platform": _platform.system(),
            "protected_roots": list(PROTECTED_ROOT_PATTERNS),
            **res,
        }

    # --- Focus 12: W12 Full Coverage Smoke, W07c Sanitized Projection Publisher, W13 Adapter Foundry, W08a MS3 Compounding, W10 Side-Tasks, Rank 24 Mail Drafts, Rank 16 Calm Milestones ---
    @app.get("/api/v4/coverage/w12")
    async def v4_coverage_w12_status():
        if _is_guest_active():
            from scaffold.v4_governance.capability_smoke_w12 import (
                ALL_CAPABILITY_IDS,
                ALL_SYSTEM_AREA_IDS,
                CAPABILITY_NAMES,
                SYSTEM_AREA_NAMES,
            )
            return {
                "ok": True,
                "capabilities": [{"id": cid, "name": CAPABILITY_NAMES[cid], "readiness": "UNKNOWN"} for cid in ALL_CAPABILITY_IDS],
                "system_areas": [{"id": sid, "name": SYSTEM_AREA_NAMES[sid], "readiness": "UNKNOWN"} for sid in ALL_SYSTEM_AREA_IDS],
                "summary": {
                    "total_capabilities": len(ALL_CAPABILITY_IDS),
                    "capabilities_smoke_passed": 0,
                    "total_system_areas": len(ALL_SYSTEM_AREA_IDS),
                    "system_areas_smoke_passed": 0,
                    "total_cases_run": 0,
                    "model_calls": 0,
                },
                "model_calls": 0,
            }
        try:
            return _get_v4_w12_smoke().latest_status()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"W12 coverage store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/coverage/w12/run")
    async def v4_coverage_w12_run(request: Request):
        _require_user_actor(request, "M3: HIVE cannot trigger W12 coverage smoke runs")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot run W12 coverage writes")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before running W12 coverage")
        body = await _read_json_dict(request, allow_empty=True, max_bytes=32_768)
        extra_keys = {k for k in body.keys() if k != "targets"}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        targets = body.get("targets")
        if targets is not None:
            if not isinstance(targets, list) or not all(isinstance(t, str) for t in targets):
                raise HTTPException(status_code=400, detail="targets must be a list of strings or null")
        from scaffold.v4_governance.capability_smoke_w12 import TamperDetectedError
        try:
            store = _get_v4_w12_smoke()
            store.run_smoke(targets=targets)
            latest = store.latest_status()
            return {"ok": True, **latest}
        except (sqlite3.Error, OSError, TamperDetectedError) as exc:
            raise HTTPException(status_code=503, detail=f"W12 coverage store error: {type(exc).__name__}") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v4/publish/preview")
    async def v4_publish_preview(release_id: str = "focus12-dev"):
        from scaffold.v4_governance.capability_smoke_w12 import TamperDetectedError
        from scaffold.v4_governance.projection_publisher import (
            PublicationError,
            build_publication_bundle,
            validate_projection_export_rules,
        )
        try:
            overrides, ev_index = _load_w12_publish_inputs()
            bundle = build_publication_bundle(
                status_overrides=overrides,
                evidence_index=ev_index,
                release_id=release_id,
            )
            validation = validate_projection_export_rules(
                bundle["projection"],
                evidence_index=ev_index,
                status_overrides=overrides,
            )
            return {
                "ok": True,
                "projection": bundle["projection"],
                "validation": validation,
                "export_rules_ok": bool(validation.get("ok") and not validation.get("errors")),
                "release_id": bundle["release_id"],
                "bundle_sha256": bundle["bundle_sha256"],
                "manifest_sha256": bundle["manifest_sha256"],
            }
        except HTTPException:
            raise
        except (sqlite3.Error, OSError, TamperDetectedError) as exc:
            raise HTTPException(status_code=503, detail=f"W12 coverage store error: {type(exc).__name__}") from exc
        except (PublicationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"publication preview error: {type(exc).__name__}") from exc

    @app.post("/api/v4/publish/stage")
    async def v4_publish_stage(request: Request):
        _require_user_actor(request, "M3: HIVE cannot stage public projection bundles")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot stage publication bundles")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before staging publication")
        body = await _read_json_dict(request, allow_empty=True, max_bytes=16_384)
        extra_keys = {k for k in body.keys() if k not in ("release_id", "source_head")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        release_id = body.get("release_id") or "focus12-dev"
        source_head = body.get("source_head")
        if not isinstance(release_id, str) or (source_head is not None and not isinstance(source_head, str)):
            raise HTTPException(status_code=400, detail="release_id must be a string and source_head string or null")
        from scaffold.v4_governance.capability_smoke_w12 import TamperDetectedError
        from scaffold.v4_governance.projection_publisher import (
            PublicationContainmentError,
            PublicationError,
            PublicationSanitizationError,
            stage_publication_bundle,
        )
        try:
            overrides, ev_index = _load_w12_publish_inputs()
            staging_dir = (state_root / "v4_publish_stage").resolve()
            staging_dir.mkdir(parents=True, exist_ok=True)
            res = stage_publication_bundle(
                staging_dir,
                status_overrides=overrides,
                evidence_index=ev_index,
                source_head=source_head,
                release_id=release_id,
            )
            return {
                "ok": True,
                "staged_dir": str(staging_dir),
                "manifest_sha256": res["manifest_sha256"],
                "bundle_sha256": res.get("bundle_sha256"),
                "files": res["files"],
            }
        except (sqlite3.Error, OSError, TamperDetectedError) as exc:
            raise HTTPException(status_code=503, detail=f"publication stage I/O error: {type(exc).__name__}") from exc
        except (PublicationContainmentError, PublicationSanitizationError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (PublicationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v4/foundry/adapters")
    async def v4_foundry_adapters_list(request: Request):
        _require_user_actor(request, "M3: HIVE cannot inspect adapter foundry as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot inspect owner adapter foundry")
        try:
            return _get_v4_adapter_foundry().list_adapters()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"adapter foundry store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/foundry/register")
    async def v4_foundry_register(request: Request):
        _require_user_actor(request, "M3: HIVE cannot register LoRA adapters directly")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot register LoRA adapters")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before registering adapters")
        body = await _read_json_dict(request, max_bytes=32_768)
        allowed = {
            "adapter_id", "base_seat_id", "base_model_sha256", "artifact_name",
            "spdx_license", "adapter_vram_mib", "rank", "target_modules",
            "eval_receipt_sha256", "trust_remote_code", "base_model_id",
        }
        extra_keys = {k for k in body.keys() if k not in allowed}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {[ascii(k) for k in sorted(extra_keys)]}")
        from scaffold.gateway.adapter_foundry import (
            AdapterAdmissionError,
            AdapterFoundryError,
            AdapterRefused,
        )
        adapter_id = body.get("adapter_id")
        base_seat_id = body.get("base_seat_id")
        base_model_sha256 = body.get("base_model_sha256")
        artifact_name = body.get("artifact_name")
        spdx_license = body.get("spdx_license")
        adapter_vram_mib = body.get("adapter_vram_mib")
        rank = body.get("rank")
        target_modules = body.get("target_modules")
        eval_receipt_sha256 = body.get("eval_receipt_sha256")
        trust_remote_code = body.get("trust_remote_code", False)
        base_model_id = body.get("base_model_id")
        if not all(isinstance(v, str) and v for v in (adapter_id, base_seat_id, base_model_sha256, artifact_name, spdx_license, eval_receipt_sha256)):
            raise HTTPException(status_code=400, detail="required string fields missing")
        if any(ord(c) < 32 or ord(c) == 127 for c in artifact_name):
            raise HTTPException(status_code=400, detail="artifact_name must not contain control characters")
        if artifact_name in (".", "..") or "/" in artifact_name or "\\" in artifact_name or ".." in artifact_name or ":" in artifact_name:
            raise HTTPException(status_code=403, detail="artifact_name must be a plain filename inside v4_foundry_artifacts")
        if artifact_name != Path(artifact_name).name:
            raise HTTPException(status_code=403, detail="artifact_name must be a single basename")
        if isinstance(adapter_vram_mib, bool) or not isinstance(adapter_vram_mib, (int, float)):
            raise HTTPException(status_code=400, detail="adapter_vram_mib must be a finite number")
        if isinstance(rank, bool) or not isinstance(rank, int):
            raise HTTPException(status_code=400, detail="rank must be an integer")
        if not isinstance(target_modules, list) or not all(isinstance(m, str) for m in target_modules):
            raise HTTPException(status_code=400, detail="target_modules must be a list of strings")
        if not isinstance(trust_remote_code, bool):
            raise HTTPException(status_code=400, detail="trust_remote_code must be a boolean")
        if base_model_id is not None and not isinstance(base_model_id, str):
            raise HTTPException(status_code=400, detail="base_model_id must be a string or null")
        try:
            art_root = (state_root / "v4_foundry_artifacts").resolve()
            art_root.mkdir(parents=True, exist_ok=True)
            art_path = (art_root / artifact_name).resolve()
        except OSError as exc:
            raise HTTPException(status_code=503, detail=f"adapter foundry artifact storage error: {type(exc).__name__}") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"invalid artifact_name: {exc}") from exc
        try:
            art_path.relative_to(art_root)
        except ValueError as exc:
            raise HTTPException(status_code=403, detail="artifact path escapes v4_foundry_artifacts") from exc
        try:
            rec = _get_v4_adapter_foundry().register_adapter(
                adapter_id=adapter_id,
                base_seat_id=base_seat_id,
                base_model_sha256=base_model_sha256,
                artifact_path=art_path,
                spdx_license=spdx_license,
                adapter_vram_mib=float(adapter_vram_mib),
                rank=rank,
                target_modules=target_modules,
                eval_receipt_sha256=eval_receipt_sha256,
                actor="user",
                guest_mode=False,
                trust_remote_code=trust_remote_code,
                base_model_id=base_model_id,
            )
            return {"ok": True, "adapter": rec}
        except (AdapterAdmissionError, AdapterRefused, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (AdapterFoundryError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"adapter foundry store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/foundry/promote")
    async def v4_foundry_promote(request: Request):
        _require_user_actor(request, "M3: HIVE cannot promote LoRA adapters directly")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot promote LoRA adapters")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before promoting adapters")
        body = await _read_json_dict(request, max_bytes=32_768)
        extra_keys = {k for k in body.keys() if k not in ("adapter_id", "grant")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        from scaffold.gateway.adapter_foundry import (
            AdapterFoundryError,
            AdapterGrantError,
            AdapterRefused,
            AdapterTamperError,
        )
        from scaffold.v4_governance.trust_ladder import StoreWriteRejected
        adapter_id = body.get("adapter_id")
        grant = body.get("grant")
        if not isinstance(adapter_id, str) or not adapter_id.strip():
            raise HTTPException(status_code=400, detail="adapter_id string is required")
        if not isinstance(grant, dict):
            raise HTTPException(status_code=403, detail="user-signed Ed25519 promotion grant dict is required")
        try:
            rec = _get_v4_adapter_foundry().promote_to_serving(
                adapter_id=adapter_id.strip(),
                grant=grant,
                actor="user",
                guest_mode=False,
                stop_latched=False,
            )
            return {"ok": True, "adapter": rec}
        except (AdapterGrantError, AdapterRefused, AdapterTamperError, StoreWriteRejected, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (AdapterFoundryError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"adapter foundry store error: {type(exc).__name__}") from exc

    @app.get("/api/v4/compounding/status")
    async def v4_compounding_status(request: Request):
        _require_user_actor(request, "M3: HIVE cannot inspect compounding trials as user")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot inspect owner compounding trials")
        try:
            return _get_v4_compounding().status()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"compounding store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/compounding/run")
    async def v4_compounding_run(request: Request):
        _require_user_actor(request, "M3: HIVE cannot run compounding cycles directly")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot run compounding cycles")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before running compounding cycle")
        body = await _read_json_dict(request, allow_empty=True, max_bytes=65_536)
        allowed = {"domain", "origin_mode", "target_mode", "min_pass_rate", "incumbent_recipe", "candidate_recipe"}
        extra_keys = {k for k in body.keys() if k not in allowed}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {[ascii(k) for k in sorted(extra_keys)]}")
        from scaffold.learning.compounding_harness import (
            CompoundingRefused,
            builtin_unseen_date_normalization_cases,
        )
        domain = body.get("domain") or "dates_unseen"
        origin_mode = body.get("origin_mode") or "experiment"
        target_mode = body.get("target_mode") or "duty"
        min_pass_rate = body.get("min_pass_rate", 0.8)
        incumbent_recipe = body.get("incumbent_recipe")
        candidate_recipe = body.get("candidate_recipe")
        if not all(isinstance(v, str) for v in (domain, origin_mode, target_mode)):
            raise HTTPException(status_code=400, detail="domain, origin_mode, and target_mode must be strings")
        if isinstance(min_pass_rate, bool) or not isinstance(min_pass_rate, (int, float)):
            raise HTTPException(status_code=400, detail="min_pass_rate must be a finite number")
        if incumbent_recipe is not None and not isinstance(incumbent_recipe, dict):
            raise HTTPException(status_code=400, detail="incumbent_recipe must be an object or null")
        if candidate_recipe is not None and not isinstance(candidate_recipe, dict):
            raise HTTPException(status_code=400, detail="candidate_recipe must be an object or null")
        try:
            trial = _get_v4_compounding().run_compounding_cycle(
                domain=domain,
                cases=builtin_unseen_date_normalization_cases(),
                incumbent_recipe=incumbent_recipe,
                candidate_recipe=candidate_recipe,
                origin_mode=origin_mode,
                target_mode=target_mode,
                min_pass_rate=float(min_pass_rate),
                actor="user",
                guest_mode=False,
            )
            return {"ok": True, "trial": trial, "verdict": trial["verdict"]}
        except (CompoundingRefused, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"compounding store error: {type(exc).__name__}") from exc

    @app.get("/api/v4/sidetasks/status")
    async def v4_sidetasks_status(request: Request):
        _require_user_actor(request, "M3: HIVE cannot inspect owner side-tasks/milestones")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot inspect owner side-tasks or milestones")
        try:
            return _get_stage6_sidetasks().status()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"sidetasks store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/sidetasks/run")
    async def v4_sidetasks_run(request: Request):
        _require_user_actor(request, "M3: HIVE cannot invoke user side-tasks")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot run side-tasks")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before running side-tasks")
        body = await _read_json_dict(request, max_bytes=131_072)
        extra_keys = {k for k in body.keys() if k not in ("kind", "payload", "query", "foreground_state")}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        kind = body.get("kind")
        payload = body.get("payload")
        query = body.get("query")
        if kind is None and isinstance(query, str) and query.strip():
            kind = "word_count"
            payload = query
        if not isinstance(kind, str) or payload is None:
            raise HTTPException(status_code=400, detail="kind + payload (or query string) are required")
        try:
            store = _get_stage6_sidetasks()
            res = store.run_side_task(
                kind=kind,
                payload=payload,
                foreground_state=body.get("foreground_state"),
                stop_latched=False,
                guest_mode=False,
                actor="user",
            )
            out = {"ok": True, "result": res, "foreground_untouched": bool(res.get("foreground_untouched", True))}
            if isinstance(query, str):
                out["query"] = query
            return out
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"sidetasks store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/mail/group")
    async def v4_mail_group(request: Request):
        _require_user_actor(request, "M3: HIVE cannot group local messages directly")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot group or draft mail")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before grouping messages")
        body = await _read_json_dict(request, max_bytes=262_144)
        extra_keys = {k for k in body.keys() if k != "messages"}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {sorted(extra_keys)}")
        messages = body.get("messages")
        if not isinstance(messages, list):
            raise HTTPException(status_code=400, detail="messages list is required")
        from scaffold.stage6.side_tasks_and_drafts import group_offline_messages
        try:
            res = group_offline_messages(messages)
            return {"ok": True, **res}
        except (ValueError, TypeError, IndexError, OverflowError, AttributeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"mail grouping store error: {type(exc).__name__}") from exc

    @app.post("/api/v4/milestones/record")
    async def v4_milestones_record(request: Request):
        _require_user_actor(request, "M3: HIVE cannot record personal milestones")
        if _is_guest_active():
            raise HTTPException(status_code=403, detail="Guest mode cannot persist milestones")
        if _is_stop_latched():
            raise HTTPException(status_code=409, detail="STOP is latched; clear stop before recording milestones")
        body = await _read_json_dict(request, max_bytes=16_384)
        allowed = {"domain", "title", "note", "parent_id", "state", "shared_with"}
        extra_keys = {k for k in body.keys() if k not in allowed}
        if extra_keys:
            raise HTTPException(status_code=400, detail=f"unsupported fields: {[ascii(k) for k in sorted(extra_keys)]}")
        domain = body.get("domain")
        title = body.get("title")
        note = body.get("note", "")
        parent_id = body.get("parent_id")
        state = body.get("state", "planned")
        shared_with = body.get("shared_with")
        if not isinstance(domain, str) or not isinstance(title, str) or not isinstance(note, str) or not isinstance(state, str):
            raise HTTPException(status_code=400, detail="domain, title, note, and state must be strings")
        if parent_id is not None and not isinstance(parent_id, str):
            raise HTTPException(status_code=400, detail="parent_id must be a string or null")
        if shared_with is not None and not isinstance(shared_with, str):
            raise HTTPException(status_code=400, detail="shared_with must be a string or null")
        try:
            ms = _get_stage6_sidetasks().add_milestone(
                domain=domain,
                title=title,
                note=note,
                parent_id=parent_id,
                state=state,
                shared_with=shared_with,
                actor="user",
                guest_mode=False,
                stop_latched=False,
            )
            return {"ok": True, "milestone": ms}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(status_code=503, detail=f"sidetasks store error: {type(exc).__name__}") from exc

    # ---- Focus 13 Everyday Suite APIRouters (Files, Office/PDF, Encrypted Comms, Utils) ----

    f13_workspace = (state_root / "f13_workspace").resolve()
    f13_workspace.mkdir(parents=True, exist_ok=True)
    _f13_plan_key = secrets.token_bytes(32)
    _f13_vault_lockers: list[Any] = []

    def _lock_f13_vaults_safe(reason: str) -> list[str]:
        errs: list[str] = []
        for fn in list(_f13_vault_lockers):
            try:
                out = fn(reason)
                if isinstance(out, dict) and (out.get("ok") is False or out.get("errors") or out.get("failed_profiles")):
                    sub = out.get("errors") or [f"{k}: {v}" for k, v in (out.get("failed_profiles") or {}).items()]
                    errs.extend(f"vault_lock: {e}" for e in (sub or ["vault lock reported failure"]))
            except Exception as exc:
                errs.append(f"vault_lock: {type(exc).__name__}: {exc}")
        return errs

    def _f13_register_vault_locker(fn: Any) -> None:
        if callable(fn):
            _f13_vault_lockers.append(fn)

    def _f13_is_guest() -> bool:
        with _stage6_lock:
            if _lazy["profiles"] is None and (state_root / "stage6_profiles" / "profiles.sqlite").exists():
                _get_stage6_profiles()
            return bool(_lazy["profiles"] is not None and _lazy["profiles"].guest_active)

    def _f13_active_profile_id() -> str:
        with _stage6_lock:
            if _lazy["profiles"] is None and (state_root / "stage6_profiles" / "profiles.sqlite").exists():
                _get_stage6_profiles()
            if _lazy["profiles"] is not None:
                if _lazy["profiles"].guest_active:
                    return "__guest__"
                active = _lazy["profiles"].active_profile() or {}
                if active.get("id"):
                    return str(active["id"])
            return "default"

    def _comms_identity() -> str:
        with _stage6_lock:
            pid = _f13_active_profile_id()
            pm = _lazy["profiles"]
            if pm is None or pid == "__guest__":
                return pid
            if pid == "default":
                raise HTTPException(status_code=403, detail="an active household profile is required")
            return pm.comms_identity(pid)

    def _f17_active_profile_id() -> str:
        """Focus 17 (r3 I18): initialise the profile manager and return the real id, never "default"."""
        pm = _get_stage6_profiles()
        with _stage6_lock:
            if pm.guest_active:
                return "__guest__"
            active = pm.active_profile() or {}
            return str(active.get("id") or "")  # "" is refused by f17_http (403 no_profile)

    def _f13_is_offline_switch() -> bool:
        mm = open_membrane()
        try:
            return bool(mm.control_state().get("offline_switch"))
        finally:
            mm.close()

    def _f13_get_profile_setting(key: str, default: Any = False, profile_id: str | None = None) -> Any:
        with _stage6_lock:
            if _lazy["profiles"] is None and (state_root / "stage6_profiles" / "profiles.sqlite").exists():
                _get_stage6_profiles()
            if _lazy["profiles"] is not None:
                if _lazy["profiles"].guest_active:
                    return default
                target_prof: dict[str, Any] | None = None
                if profile_id and profile_id != "default":
                    try:
                        target_prof = _lazy["profiles"].get_profile(profile_id)
                    except KeyError:
                        target_prof = None
                if target_prof is None:
                    target_prof = _lazy["profiles"].active_profile() or {}
                boundaries = target_prof.get("boundaries") or {}
                if isinstance(boundaries, dict) and key in boundaries:
                    return boundaries[key]
                prefs = target_prof.get("prefs") or {}
                if isinstance(prefs, dict) and key in prefs:
                    return prefs[key]
            return default

    def _f13_sign_plan_token(plan_digest: str, scope: str) -> str:
        return hmac.new(
            _f13_plan_key,
            f"f13-plan:{scope}:{plan_digest}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def _f13_verify_plan_token(plan_digest: str, scope: str, token_val: str) -> bool:
        if not isinstance(token_val, str) or not token_val:
            return False
        expected = _f13_sign_plan_token(plan_digest, scope)
        return hmac.compare_digest(expected, token_val)

    def _f13_submit_proposal(proposal: dict[str, Any]) -> dict[str, Any]:
        mm = open_membrane()
        try:
            res = mm.submit(proposal, actor="user")
            # Never broadcast P0 proposal payload fields over SSE
            pub_prop = res["proposal"]
            if pub_prop.get("data_class") == "P0":
                pub_prop = {
                    "id": pub_prop["id"],
                    "source": pub_prop["source"],
                    "kind": pub_prop["kind"],
                    "risk_tier": pub_prop["risk_tier"],
                    "data_class": "P0",
                }
            hub.publish_threadsafe({
                "type": "proposal",
                "decision": res["decision"],
                "provenance_id": res["provenance_id"],
                "proposal": pub_prop,
            })
            return res
        finally:
            mm.close()

    def _f13_submit_t2_proposal(
        tool_id: str,
        effect_kind: str,
        why_plain: str,
        *,
        data_class: str = "P1",
        payload: dict[str, Any] | None = None,
        rule_id: str | None = None,
    ) -> dict[str, Any]:
        pid = f"f13-{tool_id}-{secrets.token_hex(8)}"
        safe_why = " ".join(str(why_plain).split()[:25])[:180] or "Confirm T2 local action after read-back."
        prop = {
            "id": pid,
            "source": f"tool:{tool_id}",
            "kind": "ask_approval",
            "interruption_class": "timely",
            "risk_tier": 2,
            "data_class": data_class if data_class in ("P0", "P1", "P2") else "P1",
            "payload": dict(payload or {"effect_kind": effect_kind, "summary": safe_why}),
            "provenance": {
                "why_plain": safe_why,
                "rule_id": rule_id or f"f13.{tool_id}.t2",
                "signals": [f"effect_kind:{effect_kind}", "risk_tier:2"],
            },
            "overrides": ["not_now", "stop"],
        }
        return _f13_submit_proposal(prop)

    def _f13_verify_confirmed_t2_proposal(
        proposal_id: str,
        expected_tool_id: str,
        *,
        expected_digest: str | None = None,
        consume: bool = True,
    ) -> dict[str, Any]:
        if not isinstance(proposal_id, str) or not proposal_id.strip():
            raise PermissionError("T2 proposal_id is required")
        pid = proposal_id.strip()
        mm = open_membrane()
        try:
            row = mm.get_proposal(pid)
            if row is None:
                raise PermissionError(f"T2 proposal not found in Harmonia Membrane: {pid}")
            if row.get("source") != f"tool:{expected_tool_id}":
                raise PermissionError(f"T2 proposal source mismatch: expected tool:{expected_tool_id}")
            if int(row.get("risk_tier", 0)) < 2:
                raise PermissionError("T2 proposal must have risk_tier >= 2")
            if row.get("decision") != "delivered":
                raise PermissionError(
                    f"T2 proposal {pid} has not been confirmed by user or was already consumed (state={row.get('decision')!r})"
                )
            if expected_digest is not None:
                bound = (row.get("payload") or {}).get("plan_sha256") or (row.get("payload") or {}).get("file_sha256")
                if not bound or not hmac.compare_digest(str(bound), str(expected_digest)):
                    raise PermissionError("T2 proposal digest does not match requested target/plan")
            if consume:
                consumed = mm.consume_proposal(pid, actor="user")
                row = dict(row)
                row["decision"] = consumed["decision"]
                row["consumed_ts"] = consumed["consumed_ts"]
                row["consume_provenance_id"] = consumed["provenance_id"]
            return row
        finally:
            mm.close()

    f13_ctx: dict[str, Any] = {
        "workspace_root": f13_workspace,
        "state_dir": state_root,
        "check_origin": _check_origin,
        "check_token": _check_token,
        "require_user_actor": _require_user_actor,
        "is_guest": _f13_is_guest,
        "is_stopped": _is_stop_latched,
        "active_profile_id": _f13_active_profile_id,
        "submit_proposal": _f13_submit_proposal,
        "submit_t2_proposal": _f13_submit_t2_proposal,
        "verify_confirmed_t2_proposal": _f13_verify_confirmed_t2_proposal,
        "sign_plan_token": _f13_sign_plan_token,
        "verify_plan_token": _f13_verify_plan_token,
        "register_vault_locker": _f13_register_vault_locker,
        "get_profile_setting": _f13_get_profile_setting,
        "offline_switch": _f13_is_offline_switch,
    }

    from scaffold.coordinator.routes_f13_files import build_router as _build_f13_files_router
    from scaffold.coordinator.routes_f13_office import build_router as _build_f13_office_router
    from scaffold.coordinator.routes_f13_comms import build_router as _build_f13_comms_router
    from scaffold.coordinator.routes_f13_utils import build_router as _build_f13_utils_router

    app.include_router(_build_f13_files_router(f13_ctx))
    app.include_router(_build_f13_office_router(f13_ctx))
    app.include_router(_build_f13_comms_router({**f13_ctx, "active_profile_id": _comms_identity}))
    app.include_router(_build_f13_utils_router(f13_ctx))

    from scaffold.coordinator.routes_f15_photo import build_router as _build_f15_photo_router
    from scaffold.coordinator.routes_f16_game import build_router as _build_f16_game_router
    app.include_router(_build_f15_photo_router(f13_ctx))
    app.include_router(_build_f16_game_router(f13_ctx))

    # Only these legacy routes import the monolithic pinned CAD adapter.
    # A minimal machine should still boot into the desk and run other jobs.
    legacy_unavailable = "The legacy media adapter needs the local CAD libraries."
    try:
        from scaffold.adapters_factory import media_3d as legacy_media
    except ModuleNotFoundError as exc:
        if exc.name not in {"manifold3d", "trimesh"}:
            raise
        legacy_media = None

        async def missing_adapter(path: str):
            raise HTTPException(status_code=503, detail=legacy_unavailable)

        for prefix in ("/api/f15/video", "/api/f15/mediagen", "/api/f16/3d"):
            app.add_api_route(prefix + "/{path:path}", missing_adapter,
                              methods=["GET", "POST"], include_in_schema=False)
    else:
        from scaffold.coordinator.routes_f15_video import build_router as _build_f15_video_router
        from scaffold.coordinator.routes_f15_mediagen import build_router as _build_f15_mediagen_router
        from scaffold.coordinator.routes_f16_3d import build_router as _build_f16_3d_router
        app.include_router(_build_f15_video_router(f13_ctx))
        app.include_router(_build_f15_mediagen_router(f13_ctx))
        app.include_router(_build_f16_3d_router(f13_ctx))

    # Focus 17: Motion & Gestures, Glyph Avatar, Teaching Studio. No workspace, Membrane, stopper or runner keys.
    f17_ctx: dict[str, Any] = {
        **f13_ctx,
        "f17_gates": _f17_gates,
        "get_sensors": _get_v4_sensors,
        "f17_teach_db": state_root / "f17_teach.sqlite",
        "active_profile_id": _f17_active_profile_id,
    }
    app.state.f17_ctx = f17_ctx
    app.state.f17_gates = _f17_gates

    from scaffold.coordinator.routes_f17_motion import build_router as _build_f17_motion_router
    from scaffold.coordinator.routes_f17_avatar import build_router as _build_f17_avatar_router
    from scaffold.coordinator.routes_f17_teach import build_router as _build_f17_teach_router

    app.include_router(_build_f17_motion_router(f17_ctx))
    app.include_router(_build_f17_avatar_router(f17_ctx))
    app.include_router(_build_f17_teach_router(f17_ctx))

    from scaffold.coordinator.routes_f18_professions import build_router as _build_f18_router
    app.include_router(_build_f18_router({k: f17_ctx[k] for k in (
        "check_origin", "check_token", "require_user_actor", "is_guest", "is_stopped",
        "f17_gates", "active_profile_id",
    )}))

    # Sovereign harness (EXTEND): read-only status of the loopback audit gateway + verifier.
    from scaffold.coordinator.routes_sovereign_harness import build_router as _build_harness_router
    app.include_router(_build_harness_router({k: f13_ctx[k] for k in ("check_origin", "check_token")}))

    def _arena_voice_stop() -> dict[str, Any]:
        # from_voice=False: a spoken stop is never dropped as mic echo.
        res = _voice_transcript("stop", {}, from_voice=False)
        try:
            hub.publish({"type": "voice", "core_id": res.get("core_id", _core_id), "stop_generation": res.get("stop_generation", _f17_gates.stop_gen), "payload": {"state": voice_ctrl.state, "command": "stop"}})
        except Exception:
            pass
        return res

    from scaffold.coordinator.routes_arena import build_router as _build_arena_router
    app.include_router(_build_arena_router({
        **{k: f13_ctx[k] for k in ("check_origin", "check_token", "require_user_actor", "is_guest", "is_stopped")},
        "read_json": _read_json_dict, "publish": hub.publish,
        "voice_ctrl": voice_ctrl, "voice_stop": _arena_voice_stop,
        "voice_ticket": _voice_ticket, "recognize_connected": _recognize_connected,
        "gates": _f17_gates, "hardware_stop": _hardware_stop,
        "arena_assets_dir": html_file.parent / "arena-assets",
        "arena_assets_manifest": html_file.parent / "arena-assets" / "arena-assets.manifest.json",
    }))

    from scaffold.coordinator.routes_play import build_router as _build_play_router
    app.include_router(_build_play_router({
        **{k: f17_ctx[k] for k in (
            "check_origin", "check_token", "require_user_actor", "is_guest", "is_stopped", "f17_gates", "active_profile_id")},
        "state_root": state_root,
    }))

    from scaffold.coordinator.routes_circles import build_router as _build_circles_router
    app.include_router(_build_circles_router({**f17_ctx, "open_tasks": open_tasks}))

    from scaffold.coordinator.routes_ops import build_router as _build_ops_router
    app.include_router(_build_ops_router({
        **{k: f17_ctx[k] for k in (
            "check_origin", "check_token", "require_user_actor", "is_guest", "is_stopped", "f17_gates", "active_profile_id")},
        "state_root": state_root,
    }))

    from scaffold.coordinator.routes_hearth import build_router as _build_hearth_router
    app.include_router(_build_hearth_router({
        **{k: f17_ctx[k] for k in (
            "check_origin", "check_token", "require_user_actor", "is_guest", "is_stopped", "f17_gates", "active_profile_id")},
        "state_root": state_root,
        "open_membrane": open_membrane,
        "get_ledger": _get_v4_ledger,
    }))

    def _comp_confirm_and_consume_t2_proposal(
        proposal_id: str,
        expected_tool_id: str,
        *,
        input_modality: str,
        expected_digest: str | None = None,
    ) -> dict[str, Any]:
        mm = open_membrane()
        try:
            res = mm.confirm_and_consume_proposal(
                proposal_id,
                actor="user",
                read_back_confirmed=True,
                input_modality=input_modality,
                expected_tool_id=expected_tool_id,
                expected_digest=expected_digest,
            )
            hub.publish_threadsafe({"type": "proposal_confirmed", "id": res["id"], "decision": res["decision"]})
            return res
        finally:
            mm.close()

    _comp_vault_lock = threading.Lock()
    _comp_vault_cache: dict[str, tuple[str | None, bytes | None]] = {}

    def _comp_vault_keys() -> tuple[str | None, bytes | None]:
        with _comp_vault_lock:
            if "keys" not in _comp_vault_cache:
                from scaffold.harmonia.schema import derive_vault_keys, unlock_vault, vault_path

                hdb = state_root / "harmonia.sqlite"
                if passphrase is None and recovery_code is None and not vault_path(hdb).exists():
                    _comp_vault_cache["keys"] = (None, None)
                else:
                    master = unlock_vault(hdb, passphrase, recovery_code)
                    _comp_vault_cache["keys"] = derive_vault_keys(master)
            return _comp_vault_cache["keys"]

    def _comp_plan_key() -> bytes | None:
        return _comp_vault_keys()[1]

    def _comp_is_stopped() -> bool:
        from scaffold.harmonia.schema import open_isolated_db_connection

        if _hardware_stop():
            return True
        hdb = state_root / "harmonia.sqlite"
        if not hdb.exists():
            return False
        conn = None
        try:
            key_hex = _comp_vault_keys()[0]
            conn = open_isolated_db_connection(hdb, db_key_hex=key_hex, busy_timeout_ms=150)
            row = conn.execute("SELECT stop_latched FROM control_state ORDER BY id DESC LIMIT 1").fetchone()
            return bool(row and row[0]) or _hardware_stop()
        except Exception:
            return True
        finally:
            if conn is not None:
                conn.close()

    def _scout_online() -> None:
        from scaffold.harmonia.egress import check_egress
        from scaffold.scout.door import ROUTE

        with closing(open_membrane()) as m:
            check_egress(ROUTE, "P2", is_local=False, membrane=m, profile_boundaries=_active_profile_boundaries())

    from scaffold.coordinator.desk_live_feed import LiveDeskRegistry
    from scaffold.coordinator.routes_comp import build_router as _build_comp_router
    from scaffold.scout.scout import Scout
    from scaffold.scout.connected import serve
    live_desks = LiveDeskRegistry(
        publish=lambda ev: hub.publish_threadsafe({"type": "desk_changed", "event": str(ev.get("event") or "updated")}),
    )
    app.state.live_desks = live_desks
    scout = Scout(os.environ.get("HIVE_SCOUT_ROOT") or state_root / "scout", learning_signer,
                  may_go_online=_scout_online, passphrase=passphrase, recovery_code=recovery_code)
    serve(scout)
    app.include_router(_build_comp_router({
        **{k: f17_ctx[k] for k in (
            "check_origin", "check_token", "require_user_actor", "is_guest", "is_stopped",
            "f17_gates", "active_profile_id", "submit_t2_proposal", "verify_confirmed_t2_proposal")},
        "is_stopped": _comp_is_stopped,
        "is_offline": _f13_is_offline_switch,
        "open_membrane": open_membrane,
        "state_root": state_root,
        "confirm_and_consume_t2_proposal": _comp_confirm_and_consume_t2_proposal,
        "get_plan_encryption_key": _comp_plan_key,
        "register_intent_jobs": lambda jobs: setattr(app.state, "intent_jobs", jobs),
        "intent_changed": lambda: hub.publish_threadsafe({"type": "intent_tasks_changed"}),
        "live_desks": live_desks,
        "open_tasks": open_tasks,
        "get_intent_router": _get_v4_router,
        "tuner": tuner,
        "scout": scout,
        "models": local_models,
        "passphrase": passphrase,
        "recovery_code": recovery_code,
    }))
    app.state.tuner = tuner

    def _tuning_owner(request: Request, detail: str) -> None:
        _require_user_actor(request, detail)
        _voice_ticket(request)  # refuses a guest

    from scaffold.coordinator.hive_workers import HiveWorkers

    def _hive_profile():
        with _stage6_lock:
            pm = _get_stage6_profiles()
            if pm.guest_active or (pm.active_profile() or {}).get("kind") != "adult":
                raise HTTPException(403, "Switch to an adult profile to use HIVE.")
            return _f17_gates.action_snapshot(_f17_active_profile_id)

    def _hive_wait():
        if tuning._stop.is_set() or tuner.paused:
            return "self-tuning is paused"
        if not getattr(app.state, "intent_jobs", None) or app.state.intent_jobs.busy():
            return "a local job is running"
        return _tuning_wait()

    def _hive_clock_status():
        if tuner.paused:
            return "Self-tuning is paused. Say “resume self tuning” to let HIVE run."
        if not tuner._file or tuning._stop.is_set():
            return "Waiting for the review clock. If this persists, close other sessions and restart Troll OS."
        return None

    hive_workers = HiveWorkers(open_tasks, _hive_profile, _f17_gates, _hive_wait, _comp_is_stopped, _hive_clock_status)
    app.state.hive_workers = hive_workers
    app.include_router(hive_workers.router(_tuning_owner, _read_json_dict))

    def _bridge_ticket() -> tuple[str, tuple[int, int], int]:
        # Preserve the exact atomic (ticket, pid) snapshot from _hive_profile() before reading request body.
        ticket, pid = _hive_profile()
        return (pid, ticket, hive_workers.epoch)

    def _run_cohesive_bridge(probe_services: bool, snap: tuple[str, tuple[int, int], int] | None = None) -> dict[str, Any]:
        if not hive_workers._single.acquire(blocking=False):
            raise HTTPException(409, "A HIVE review or self-learning bridge cycle is already running.")
        try:
            pid, ticket, epoch = snap if snap is not None else _bridge_ticket()
            with hive_workers.guard(ticket):
                with closing(open_tasks()) as ts:
                    from scaffold.coordinator.hive_workers import _read as _hw_read

                    if not _hw_read(ts.store, pid).get("enabled"):
                        raise HTTPException(409, "HIVE review worker is disabled for this profile.")
            busy_reason = _hive_wait()
            if busy_reason:
                raise HTTPException(409, f"Bridge cycle deferred: {busy_reason}.")
            deadline = time.monotonic() + 30.0
            revoked = [False]

            def _still_valid() -> bool:
                if revoked[0]:
                    return False
                ok = (
                    epoch == hive_workers.epoch
                    and ticket == (_f17_gates.profile_gen, _f17_gates.stop_gen)
                    and not _comp_is_stopped()
                    and _hive_wait() is None
                    and time.monotonic() < deadline
                )
                if not ok:
                    revoked[0] = True
                return ok

            def _waiting() -> bool:
                if time.monotonic() >= deadline:
                    revoked[0] = True
                    raise TimeoutError("bridge_deadline_exceeded")
                return not _still_valid()

            def _adapter_inventory() -> dict[str, Any]:
                return _get_v4_adapter_foundry().list_adapters()

            def _shadow_status() -> dict[str, Any]:
                rtr = _lazy.get("router")
                art = getattr(rtr, "shadow_artifact", None) if rtr is not None else None
                return {
                    "attached": art is not None,
                    "version": getattr(art, "version", None),
                    "message": getattr(tuner, "shadow_message", ""),
                    "logged": len(getattr(rtr, "shadow_log", ())) if rtr is not None else 0,
                }

            from scaffold.learning import improvement_bridge

            result = improvement_bridge.run_cohesive_cycle(
                probe_services=probe_services,
                waiting=_waiting,
                guard=_still_valid,
                adapter_inventory_fn=_adapter_inventory,
                learned_router_status_fn=_shadow_status,
            )
            if not result.get("ok") or not _still_valid():
                raise HTTPException(409, "Self-learning bridge cycle aborted due to STOP, pause, or profile change.")
            with hive_workers.guard(ticket):
                return result
        finally:
            hive_workers._single.release()

    app.include_router(
        routes_self_tune.build_router(
            tuner,
            _tuning_owner,
            _read_json_dict,
            bridge_runner=_run_cohesive_bridge,
            bridge_ticket_fn=_bridge_ticket,
        )
    )

    def _show_owner(request: Request) -> None:
        _require_user_actor(request, "M3: only the user can read this page")
        if _is_guest_active():
            raise HTTPException(403, "A guest cannot see this. Go back to your own profile first.")

    def _open_projects() -> list[dict[str, Any]]:
        projects = _get_stage6_planning()[3]
        with _stage6_lock:
            rows = projects._db.execute("SELECT id, name FROM projects ORDER BY rowid DESC LIMIT 20").fetchall()
            return [{"id": i, "name": name, "tasks": _project_snapshot(projects, i)["tasks"]} for i, name in rows]

    from scaffold.coordinator import routes_show_it
    app.include_router(routes_show_it.build_router(scout, tuner, _open_projects, _show_owner))

    from scaffold.coordinator.phone_auth import PhoneHttpError as _PhoneHttpError, reconcile_pending_tasks as _reconcile_pending_phone_tasks
    from scaffold.coordinator.phone_store import PhoneCompanionStore as _PhoneCompanionStore
    from scaffold.coordinator.routes_phone import build_routers as _build_phone_routers, create_companion_app as _create_companion_app
    from scaffold.v4_runtime.mesh_lan_gate import MeshLanConfig as _MeshLanConfig

    app.add_exception_handler(
        _PhoneHttpError,
        lambda _req, exc: JSONResponse(
            status_code=exc.status_code,
            content={"ok": False, "detail": exc.detail, "error_code": exc.error_code},
            headers={"Cache-Control": "no-store, private"},
        ),
    )

    _desktop_bound_port = int(ready_info.get("port") or 8765) if isinstance(ready_info, dict) else 8765
    _desktop_mesh_cfg = _MeshLanConfig(lan_enabled=False, bind_host="127.0.0.1", mdns_enabled=False, port=_desktop_bound_port)
    _companion_mesh_cfg = (
        _MeshLanConfig(
            lan_enabled=bool(companion_config.lan_enabled),
            bind_host=str(companion_config.host),
            mdns_enabled=False,
            port=int(companion_config.port),
        )
        if companion_config is not None
        else None
    )

    _shared_phone_store = _PhoneCompanionStore(
        state_root / "phone_companion.sqlite",
        get_db_key_hex=lambda: _comp_vault_keys()[0],
    )

    def _single_phone_stop_hook() -> dict[str, Any]:
        stopped_rows = _shared_phone_store.stop_active()
        errs = _reconcile_pending_phone_tasks(phone_auth_ctx, _shared_phone_store, collect_errors=True)
        return {"stopped": len(stopped_rows), "errors": errs}

    _phone_stop_hooks.append(_single_phone_stop_hook)

    phone_auth_ctx.update({
        "state_root": state_root,
        "genesis_dir": _REPO_ROOT / "scaffold" / "interface" / "genesis",
        "check_origin": _check_origin,
        "check_token": _check_token,
        "is_guest": _is_guest_active,
        "is_stopped": _comp_is_stopped,
        "get_stop_health": _get_stop_health,
        "get_device_mesh": _get_v4_device_mesh,
        "get_vault_db_key_hex": lambda: _comp_vault_keys()[0],
        "phone_store": _shared_phone_store,
        "open_tasks": open_tasks,
        "open_membrane": open_membrane,
        "firewall_check": _firewall_check,
        "do_stop": _execute_global_stop,
        "publish_event": hub.publish_threadsafe,
        "serve_page": _serve_page,
        "mesh_config": _desktop_mesh_cfg,
        "bound_port": _desktop_bound_port,
        "companion_config": companion_config,
    })
    _companion_router, _phone_desktop_router = _build_phone_routers(phone_auth_ctx)
    app.include_router(_companion_router)
    app.include_router(_phone_desktop_router)

    from scaffold.coordinator.routes_edge import build_router as _build_edge_router
    app.include_router(_build_edge_router({
        **{k: f17_ctx[k] for k in (
            "check_origin", "check_token", "require_user_actor", "is_guest",
            "f17_gates", "active_profile_id")},
        "is_stopped": _comp_is_stopped,
        "is_offline": _f13_is_offline_switch,
        "trigger_stop": _execute_global_stop,
        "state_root": state_root,
    }))
    app.state.companion_app = None
    if companion_config is not None and _companion_mesh_cfg is not None:
        _companion_ctx = {
            **phone_auth_ctx,
            "mesh_config": _companion_mesh_cfg,
            "bound_port": int(companion_config.port),
        }
        _companion_only_router, _ = _build_phone_routers(_companion_ctx)
        app.state.companion_app = _create_companion_app(_companion_only_router, _companion_ctx)

    return app


def _do_stop(
    open_membrane,
    open_tasks,
    hub: EventHub,
    *,
    voice_ctrl: VoiceSessionController | None = None,
    stop_generation: int | None = None,
    core_id: str | None = None,
) -> dict[str, Any]:
    voice_res: dict[str, Any] | None = None
    if voice_ctrl is not None:
        voice_res = voice_ctrl.barge_in_stop()
    m = open_membrane()
    membrane_errors: list[str] = []
    try:
        res = m.override("stop", actor="user")
    finally:
        try:
            m.close()
        except Exception as close_exc:
            membrane_errors.append(f"membrane_close: {type(close_exc).__name__}: {close_exc}")
    paused: list[str] = []
    pause_errors: list[str] = []
    try:
        ts = open_tasks()
        try:
            try:
                _cancel_creator_jobs(ts)
            except Exception as exc:
                pause_errors.append(f"cancel_creator_jobs: {type(exc).__name__}: {exc}")
            for t in ts.list_tasks():
                if (t.get("run") or {}).get("state") == "running":
                    tid = str(t.get("id") or "")
                    try:
                        ts.pause_batch(tid)
                        paused.append(tid)
                    except Exception as exc:
                        pause_errors.append(f"pause_task[{tid}]: {type(exc).__name__}: {exc}")
        finally:
            try:
                ts.close()
            except Exception as close_exc:
                pause_errors.append(f"tasks_close: {type(close_exc).__name__}: {close_exc}")
    except Exception as exc:
        pause_errors.append(f"pause_tasks: {type(exc).__name__}: {exc}")
    out = {**res, "paused_tasks": paused}
    if membrane_errors:
        out["membrane_errors"] = membrane_errors
    if pause_errors:
        out["pause_errors"] = pause_errors
    if voice_res is not None:
        out["cancel_latency_ms"] = voice_res["cancel_latency_ms"]
        out["active_selection"] = voice_res["active_selection"]
        out["voice_state"] = voice_res["state"]
    try:
        ev: dict[str, Any] = {"type": "stop", "stop_generation": stop_generation, "result": {"ok": not (membrane_errors or pause_errors), "stopped": True, "override": "stop"}}
        if core_id is not None:
            ev["core_id"] = core_id
        hub.publish(ev)
    except Exception:
        pass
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
    ap.add_argument("--allow-lan", action="store_true", help="Opt-in OD14 private LAN/Tailscale bind for --companion-host (requires HIVE_MESH_LAN_ENABLED=1)")
    ap.add_argument("--companion-host", default=None, help="Optional dedicated TLS phone companion listener host (loopback, RFC1918, or Tailscale with --allow-lan)")
    ap.add_argument("--companion-port", type=int, default=0, help="Port for dedicated TLS phone companion listener (0 picks non-model port)")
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

    from scaffold.coordinator.phone_tls import bind_validated_socket, resolve_companion_config

    lan_flag = bool(args.allow_lan and os.environ.get("HIVE_MESH_LAN_ENABLED", "").strip().lower() in ("1", "true"))
    if args.allow_lan and not lan_flag:
        raise PermissionError("OD14: --allow-lan requires HIVE_MESH_LAN_ENABLED=1")
    # Desktop Coordinator stays strictly loopback-only; LAN access uses the isolated TLS companion listener.
    host = validate_bind_host(args.host)
    sock, host, bound_port = bind_validated_socket(host, args.port, lan_enabled=False)
    base_url = f"http://{host}:{bound_port}"
    localhost_url = f"http://localhost:{bound_port}"
    info: dict[str, Any] = {"baseUrl": base_url, "port": bound_port, "token": token, "launchUrl": f"{base_url}/?boot={boot_token}"}
    companion_sock = None
    companion_cfg = None
    if args.companion_host:
        companion_sock, valid_chost, c_port = bind_validated_socket(
            args.companion_host, args.companion_port, lan_enabled=lan_flag
        )
        companion_cfg = resolve_companion_config(
            Path(args.state_dir).resolve(), host=valid_chost, port=c_port, lan_enabled=lan_flag
        )
        info["companionUrl"] = companion_cfg.base_url
        info["companionPort"] = companion_cfg.port
        info["companionCertSha256"] = companion_cfg.cert_sha256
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
        companion_config=companion_cfg,
    )
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=bound_port, log_level="warning"))
    if companion_cfg is not None and companion_sock is not None and app.state.companion_app is not None:
        import ssl

        c_server = uvicorn.Server(
            uvicorn.Config(
                app.state.companion_app,
                host=companion_cfg.host,
                port=companion_cfg.port,
                log_level="warning",
                ssl_certfile=companion_cfg.cert_path,
                ssl_keyfile=companion_cfg.key_path,
                ssl_version=ssl.PROTOCOL_TLS_SERVER,
            )
        )

        async def _serve_both() -> None:
            await asyncio.gather(
                server.serve(sockets=[sock]),
                c_server.serve(sockets=[companion_sock]),
            )

        asyncio.run(_serve_both())
        return 0
    server.run(sockets=[sock])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

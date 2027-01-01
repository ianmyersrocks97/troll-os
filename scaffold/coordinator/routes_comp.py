"""Competitive upgrade routes (`/api/comp/*`, COMP-09).

Charter §12 / A9 / A11 / M3 invariants:
- Every write uses `guard_mutating` (auth -> STOP 423 -> guest 403 -> user actor 403).
- Every read uses `guard_user` (auth -> user actor 403; private reads sealed in guest 403).
- `/intent/plan` NEVER executes `exec_graph.run()`. Captures `f17_gates.profile_snapshot`
  before reading the body; re-checks `bound_profile(gen)`, `is_stopped()`, and `is_guest()`
  after planning; preserves `NEVER_EGRESS_CLASSES` as `data_class="P0"`; encrypts saved plans
  with AES-256-GCM using the Harmonia vault notes key whenever a vault is configured.
- `/intent/confirm` enforces A9 (`keyboard`/`pointer` only; `voice` refused with 403), binds
  to `f17_gates.profile_snapshot` + `bound_profile(gen)`, checks plan TTL, verifies active
  profile and canonical `plan_sha256`, executes atomic single-tx confirm+consume through
  Harmonia Membrane, and deletes the saved plan immediately on consume.
- `/byok/preview` never accepts `api_key`, never sends, and blocks P0/speech/sensor-derived.
- `/folders/*` and `/undo/{task_id}` are strictly isolated per active profile and run as `actor="user"`.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import math
import os
import re
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from scaffold.creative.design import RequestHint
from fastapi.responses import JSONResponse, Response

from scaffold.coordinator.f17_http import guard_mutating, guard_user, read_json
from scaffold.coordinator.genie_actions import (
    ActionError, LABELS, checked_graph, desk_binding, desk_drivers, portable_recipe, recognize, studio_plan,
)
from scaffold.coordinator.intent_jobs import IntentJobs, result as job_result
from scaffold.docs_pipeline.folder_index import OptInFolderIndex
from scaffold.durable.task_undo import JournalSizeError, TaskUndoJournal, UndoConflictError
from scaffold.learning.artifact_annotations import ArtifactAnnotationStore
from scaffold.exec_graph import graph as eg
from scaffold.gateway.model_packs import select_pack
from scaffold.v4_forge.app_bridge import detect_apps, launch_app, open_in_app
from scaffold.v4_forge.windows_switcher import focus_window, list_windows
from scaffold.coordinator.agent_escalation import (
    AgentEscalationBroker,
    EscalationBlockedError,
    MAX_TIMEOUT_SECONDS,
    MIN_TIMEOUT_SECONDS,
    list_available_agents,
)
from scaffold.v4_governance.byok_preview import build_byok_preview
from scaffold.v4_governance.resource_profiles import ResourceProfileController
from scaffold.v4_runtime.intent_planner import IntentPlanner
from scaffold.v4_runtime.router import NEVER_EGRESS_CLASSES, DirectRouter
from scaffold.voice.grammar import match_closed_grammar

_PROFILE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_PROPOSAL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_PLAN_TTL_SECONDS = 3600


def _graph_sha256(graph: dict[str, Any]) -> str:
    canonical = json.dumps(graph, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _atomic_write_bytes(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, suffix=".comp.tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, dest)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _default_drivers() -> eg.Drivers:
    return desk_drivers()


def build_router(ctx: dict[str, Any]) -> APIRouter:
    router = APIRouter(prefix="/api/comp", tags=["comp"])
    lock = threading.Lock()
    folder_index_lock = threading.Lock()
    state_root = Path(ctx["state_root"])
    explicit_ws_root = Path(ctx["comp_workspace_root"]) if ctx.get("comp_workspace_root") else None
    cache: dict[str, Any] = {}
    folder_indexes: dict[str, OptInFolderIndex] = {}
    undo_journals: dict[str, TaskUndoJournal] = {}
    folder_read_sem = asyncio.Semaphore(4)
    folder_write_sem = asyncio.Semaphore(4)
    pending: dict[tuple[str, str], tuple[float, int | None, str, dict]] = {}
    pending_lock = threading.Lock()
    compose_slots = asyncio.Semaphore(2)

    def _is_offline() -> bool:
        provider = ctx.get("is_offline")
        if not callable(provider):
            return True  # fail closed when offline switch provider is absent
        try:
            return bool(provider())
        except Exception:  # noqa: BLE001 - fail closed when offline switch cannot be read
            return True

    escalation_broker = AgentEscalationBroker(
        ledger_path=state_root / "v4_usage_ledger.jsonl",
        is_stopped_fn=lambda: bool(ctx["is_stopped"]()),
        is_offline_fn=_is_offline,
        membrane_factory=ctx.get("open_membrane"),
    )

    def _active_profile() -> str:
        provider = ctx.get("active_profile_id")
        raw = provider() if callable(provider) else (provider or "default")
        pid = str(raw).strip()
        if not _PROFILE_RE.fullmatch(pid):
            raise HTTPException(status_code=403, detail="invalid active profile id")
        return pid

    def _snapshot_profile() -> tuple[int | None, str]:
        gates = ctx.get("f17_gates")
        provider = ctx.get("active_profile_id")
        if gates is not None and callable(provider):
            return gates.profile_snapshot(provider)
        return None, _active_profile()

    def _bound_profile(gen: int | None):
        gates = ctx.get("f17_gates")
        if gates is not None and gen is not None:
            if isinstance(gen, tuple):
                return gates.bound_action(*gen)
            return gates.bound_profile(gen)
        return contextlib.nullcontext()

    def _recheck_guest() -> None:
        if ctx["is_guest"]():
            raise HTTPException(status_code=403, detail="guest session: changes are sealed")

    def _check_private_read_bound(gen: int | None) -> None:
        with _bound_profile(gen):
            _recheck_guest()

    def _is_voice_active() -> bool:
        probe = ctx.get("voice_priority_active")
        try:
            if callable(probe):
                val = probe()
            else:
                from scaffold.gateway.vram_swap import is_voice_priority_active

                val = is_voice_priority_active()
        except Exception:  # noqa: BLE001 - fail closed when voice priority cannot be probed
            return True
        return val is not False

    def _check_bound(gen: int | None) -> None:
        # Check STOP outside _stage6_lock so SQLite reads never stall STOP or sensor kill.
        if ctx["is_stopped"]():
            raise HTTPException(status_code=423, detail="STOP is latched")
        with _bound_profile(gen):
            _recheck_guest()

    def _is_stale_or_blocked(gen: int | None) -> bool:
        gates = ctx.get("f17_gates")
        if gates is not None and isinstance(gen, tuple):
            return (gates.profile_gen, gates.stop_gen) != gen or ctx["is_guest"]() or ctx["is_stopped"]()
        if ctx["is_stopped"]() or ctx["is_guest"]():
            return True
        return gates is not None and gen is not None and gates.profile_gen != gen

    @contextlib.contextmanager
    def _commit_guard(gen: int | None):
        # Check STOP before acquiring _stage6_lock; only check in-memory guest state under _stage6_lock.
        if ctx["is_stopped"]():
            raise HTTPException(status_code=423, detail="STOP is latched")
        with _bound_profile(gen):
            _recheck_guest()
            yield

    def _profile_dir(pid: str) -> Path:
        pdir = state_root / "comp_profiles" / pid
        pdir.mkdir(parents=True, exist_ok=True)
        return pdir

    def _workspace_for(pid: str) -> Path:
        ws = explicit_ws_root if explicit_ws_root is not None else (_profile_dir(pid) / "workspace")
        ws.mkdir(parents=True, exist_ok=True)
        return ws

    def _plans_dir(pid: str) -> Path:
        d = _profile_dir(pid) / "plans"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _plan_key() -> bytes | None:
        getter = ctx.get("get_plan_encryption_key")
        if callable(getter):
            return getter()
        return None

    def _sweep_expired_plans(pid: str) -> None:
        now = time.time()
        pdir = _plans_dir(pid)
        for pattern in ("*.enc", "*.json"):
            for path in pdir.glob(pattern):
                try:
                    if now - path.stat().st_mtime > _PLAN_TTL_SECONDS:
                        path.unlink(missing_ok=True)
                except OSError:
                    continue

    def _save_plan(pid: str, prop_id: str, record: dict[str, Any]) -> None:
        _sweep_expired_plans(pid)
        payload_rec = {**record, "created_ts": time.time()}
        raw = json.dumps(payload_rec, indent=2, sort_keys=True).encode("utf-8")
        key = _plan_key()
        pdir = _plans_dir(pid)
        if key is not None:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM

            nonce = os.urandom(12)
            aad = f"comp-plan-v1:{pid}:{prop_id}".encode("utf-8")
            ct = AESGCM(key).encrypt(nonce, raw, aad)
            _atomic_write_bytes(pdir / f"{prop_id}.enc", nonce + ct)
            (pdir / f"{prop_id}.json").unlink(missing_ok=True)
        else:
            _atomic_write_bytes(pdir / f"{prop_id}.json", raw)

    def _delete_plan(pid: str, prop_id: str) -> None:
        pdir = _plans_dir(pid)
        (pdir / f"{prop_id}.enc").unlink(missing_ok=True)
        (pdir / f"{prop_id}.json").unlink(missing_ok=True)

    def _load_plan(pid: str, prop_id: str) -> dict[str, Any]:
        pdir = _plans_dir(pid)
        enc_path = pdir / f"{prop_id}.enc"
        json_path = pdir / f"{prop_id}.json"
        if enc_path.is_file():
            key = _plan_key()
            if key is None:
                raise HTTPException(status_code=403, detail="encrypted plan requires vault key")
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM

            blob = enc_path.read_bytes()
            if len(blob) < 28:
                raise HTTPException(status_code=500, detail="encrypted plan corrupted")
            nonce, ct = blob[:12], blob[12:]
            aad = f"comp-plan-v1:{pid}:{prop_id}".encode("utf-8")
            try:
                raw = AESGCM(key).decrypt(nonce, ct, aad)
                saved = json.loads(raw.decode("utf-8"))
            except Exception:
                raise HTTPException(status_code=403, detail="encrypted plan could not be unlocked") from None
        elif json_path.is_file():
            try:
                saved = json.loads(json_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise HTTPException(status_code=500, detail="saved plan unreadable") from None
        else:
            raise HTTPException(status_code=403, detail="plan not found for active profile")
        created_ts = saved.get("created_ts")
        if isinstance(created_ts, (int, float)) and not isinstance(created_ts, bool):
            if time.time() - float(created_ts) > _PLAN_TTL_SECONDS:
                _delete_plan(pid, prop_id)
                raise HTTPException(status_code=403, detail="plan expired")
        return saved

    def get_profile_ctrl() -> ResourceProfileController:
        with lock:
            if "profile_ctrl" not in cache:
                cache["profile_ctrl"] = ctx.get("profile_controller") or ResourceProfileController()
            return cache["profile_ctrl"]

    def get_folder_index(pid: str) -> OptInFolderIndex:
        with folder_index_lock:
            if pid not in folder_indexes:
                folder_indexes[pid] = OptInFolderIndex(
                    _profile_dir(pid) / "folder_index.sqlite",
                    passphrase=ctx.get("passphrase"),
                    recovery_code=ctx.get("recovery_code"),
                )
            return folder_indexes[pid]

    def get_undo_journal(pid: str) -> TaskUndoJournal:
        with lock:
            if pid not in undo_journals:
                undo_journals[pid] = TaskUndoJournal(
                    _profile_dir(pid) / "undo_journal",
                    _workspace_for(pid),
                )
            return undo_journals[pid]

    def get_planner() -> IntentPlanner:
        with lock:
            if "planner" not in cache:
                if ctx.get("intent_router") is not None:
                    r = ctx["intent_router"]
                elif callable(ctx.get("get_intent_router")):
                    r = ctx["get_intent_router"]()
                else:
                    r = DirectRouter()
                d = ctx.get("intent_drivers") or _default_drivers()
                cache["planner"] = IntentPlanner(r, d)
            return cache["planner"]

    def _new_tasks():
        from scaffold.coordinator.task_store import TaskStore
        return TaskStore(state_root, passphrase=ctx.get("passphrase"), recovery_code=ctx.get("recovery_code"))

    from scaffold.coordinator.desk_live_feed import LiveDeskRegistry, assign_recipe_step, build_job_schedule
    live_desks = ctx.get("live_desks") or LiveDeskRegistry()
    jobs = IntentJobs(ctx.get("open_tasks") or _new_tasks, _is_stale_or_blocked, _commit_guard,
                      ctx.get("intent_changed", lambda: None), ctx.get("tuner"))
    jobs.recover(stopped=ctx["is_stopped"]())
    if ctx.get("register_intent_jobs"):
        ctx["register_intent_jobs"](jobs)

    def _action_snapshot():
        gates = ctx.get("f17_gates")
        if gates is not None and callable(ctx.get("active_profile_id")):
            return gates.action_snapshot(ctx["active_profile_id"])
        return _snapshot_profile()

    clar_secret = ctx.get("clarification_secret") or os.urandom(32)

    def _prepare_plan(body, gen, pid):
        from .trollie_dialogue import (
            _ABORT_RE, build_clarification_reply, build_readback_summary,
            looks_unintelligible, normalize_slang, verify_dialogue_token,
        )
        text = body.get("text", "")
        if not isinstance(text, str) or "\x00" in text or ("text" in body) == ("recipe" in body):
            raise HTTPException(400, "Provide one text request or one saved tool.")
        original_user_text = text
        clar_binding = (clar_secret, pid, gen)
        dialogue_session: dict[str, Any] | None = None
        extra_model_calls = 0
        if "clarification_context" in body:
            clar_ctx = body["clarification_context"]
            if isinstance(clar_ctx, dict) and clar_ctx.get("kind") == "trollie_dialogue_v1":
                if "recipe" in body or "parent_task_id" in body or "input_files" in body or "arguments" in body:
                    raise HTTPException(400, "Clarify a plain-text request without attachments or recipes.")
                try:
                    verified = verify_dialogue_token(clar_ctx, clar_secret, pid, gen)
                except ValueError as exc:
                    raise HTTPException(400, str(exc)) from None
                assert verified is not None
                if _ABORT_RE.match(text.strip()):
                    return build_clarification_reply(
                        original_text=verified["original_text"],
                        latest_text=text,
                        prior_history=verified["history"],
                        round_num=verified["round"],
                        secret=clar_secret, pid=pid, gen=gen,
                        router=None, data_class=body.get("data_class") or "P0",
                    ), {}
                hist = [dict(h) for h in verified["history"]]
                if hist and not hist[-1].get("a"):
                    hist[-1]["a"] = text.strip()[:600]
                else:
                    hist.append({"q": "Follow-up", "a": text.strip()[:600]})
                dialogue_session = {
                    "original_text": verified["original_text"],
                    "history": hist,
                    "round": int(verified["round"]),
                }
                original_user_text = f"{verified['original_text']} ({text.strip()})"
            else:
                from .layman_clarifier import evaluate_layman_request, sanitize_clarification_context
                try:
                    clar_ctx = sanitize_clarification_context(clar_ctx, binding=clar_binding)
                except ValueError as exc:
                    raise HTTPException(400, str(exc)) from None
                if "recipe" in body or "parent_task_id" in body or "input_files" in body or "arguments" in body:
                    raise HTTPException(400, "Clarify a plain-text request without attachments or recipes.")
                step = evaluate_layman_request(text, clarification_context=clar_ctx, binding=clar_binding)
                if step and step["action"] == "desktop_picker":
                    return {
                        "status": "needs_input",
                        "requires_approval": False,
                        "why_line": step["why_line"],
                        "clarification": None,
                        "desktop_picker_query": step["desktop_picker_query"],
                        "model_calls": 0,
                    }, {}
                if step and step["action"] in ("abort", "clarify"):
                    return {
                        "status": "needs_input",
                        "requires_approval": False,
                        "why_line": step["why_line"],
                        "clarification": step.get("clarification"),
                        "model_calls": 0,
                    }, {}
                if step and step["action"] == "resolved":
                    text = step["canonical_text"]
        spec = {}
        try:
            previous = None
            if "parent_task_id" in body:
                parent = jobs.lookup(pid, body["parent_task_id"])
                if parent.get("circle_use_id"):
                    raise ActionError("Run shared tools from Circles to check current access and version.")
                previous = parent.get("recipe")
                if parent["state"] != "done" or not previous:
                    raise ActionError("Select a completed, reusable tool first.")
                spec["parent_task_id"] = parent["id"]
            custom = "input_files" in body or "arguments" in body
            slot_request = set(body) == {"recipe", "circle_use_id", "input_files", "data_class"}
            if custom and not slot_request and (previous or "recipe" in body or "circle_use_id" in body):
                raise ActionError("Attach files and settings to a new request.")
            if len(text) > 8000:
                raise ActionError("Use a shorter request or attach the contents as a file.")

            def _try_resolve_local(candidate: str, *, allow_slang: bool = True) -> dict[str, Any] | None:
                from .code_memory import known_symbol
                from .operation_intent import resolve_request
                from .sequential_planner import is_compound_request, looks_multi_clause, plan_sequential, recognize_f18_studio

                found = None
                if not custom and looks_multi_clause(candidate):
                    found = plan_sequential(candidate, body, get_planner().router, data_class=body.get("data_class") or "P0")
                    if found is not None:
                        return found
                    if allow_slang:
                        norm_cand, was_slang = normalize_slang(candidate)
                        if was_slang and norm_cand and looks_multi_clause(norm_cand):
                            try:
                                found = plan_sequential(norm_cand, body, get_planner().router, data_class=body.get("data_class") or "P0")
                            except RequestHint:
                                found = None
                            if found is not None:
                                return found
                    # Fail closed: never drop unresolvable steps by falling through to a single-step resolver (M-2).
                    return None
                if not custom:
                    found = recognize_f18_studio(candidate)
                if found is None:
                    found = resolve_request(candidate, body, code_match=lambda term: known_symbol(jobs, pid, term))
                if found is None and allow_slang and not custom:
                    norm_cand, was_slang = normalize_slang(candidate)
                    if was_slang and norm_cand:
                        if looks_multi_clause(norm_cand):
                            try:
                                found = plan_sequential(norm_cand, body, get_planner().router, data_class=body.get("data_class") or "P0")
                            except RequestHint:
                                found = None
                            return found
                        try:
                            found = recognize_f18_studio(norm_cand)
                            if found is None:
                                found = resolve_request(norm_cand, body, code_match=lambda term: known_symbol(jobs, pid, term))
                        except (ActionError, RequestHint):
                            found = None
                return found

            if "recipe" in body:
                recipe = portable_recipe(body["recipe"])
                if slot_request:
                    from .circle_slots import bind_slot
                    recipe = bind_slot(recipe, body["input_files"])
                elif recipe["action"] == "circle_slot":
                    raise ActionError("Choose your own files for this tool in Circles.")
            elif previous:
                from .operation_intent import check_single_action
                check_single_action(text)
                recipe = recognize(text, previous)
            elif ctx.get("scout") and "arguments" not in body and (scouted := (
                    ctx["scout"].plan_with_files(text, body["input_files"]) if custom else ctx["scout"].plan(text))):
                if "say" in scouted:
                    return {"status": "needs_input", "requires_approval": False, "why_line": scouted["say"], "model_calls": 0}, {}
                recipe = {"version": 1, "action": "scout", "params": scouted["params"]}
            else:
                from .operation_intent import example_help, explicit_operation
                if not custom and dialogue_session is None:
                    cmd_fn = getattr(ctx.get("models"), "command", None)
                    if callable(cmd_fn) and (said := cmd_fn(text)):
                        return {"status": "needs_input", "requires_approval": False, **said}, {}
                    from .layman_clarifier import is_abort_request
                    if not explicit_operation(text) and is_abort_request(text):
                        return {
                            "status": "needs_input",
                            "requires_approval": False,
                            "why_line": "Okay, I stopped and did nothing. Tell me what you want to do instead.",
                            "clarification": None,
                            "model_calls": 0,
                        }, {}
                    if help_text := example_help(text):
                        return {"status": "needs_input", "requires_approval": False, "why_line": help_text, "model_calls": 0}, {}
                recipe = _try_resolve_local(text)
                if recipe is None and dialogue_session is not None:
                    # Also try combining the original request with the user's clarification reply.
                    combined_try = f"{dialogue_session['original_text']} {text.strip()}".strip()
                    try:
                        recipe = _try_resolve_local(combined_try)
                    except (ActionError, RequestHint):
                        recipe = None
                    if recipe is None:
                        clar_res = build_clarification_reply(
                            original_text=dialogue_session["original_text"],
                            latest_text=text,
                            prior_history=dialogue_session["history"],
                            round_num=dialogue_session["round"],
                            secret=clar_secret, pid=pid, gen=gen,
                            router=get_planner().router,
                            data_class=body.get("data_class") or "P0",
                        )
                        extra_model_calls += int(clar_res.get("model_calls") or 0)
                        if clar_res.get("status") == "resolved":
                            try:
                                recipe = _try_resolve_local(clar_res["canonical_text"])
                            except (ActionError, RequestHint):
                                recipe = None
                            if recipe is None:
                                return build_clarification_reply(
                                    original_text=dialogue_session["original_text"],
                                    latest_text=text,
                                    prior_history=dialogue_session["history"],
                                    round_num=dialogue_session["round"],
                                    secret=clar_secret, pid=pid, gen=gen,
                                    router=None,
                                    data_class=body.get("data_class") or "P0",
                                ), {}
                        else:
                            return clar_res, {}
            if "circle_use_id" in body:
                ticket = body["circle_use_id"]
                if ("recipe" not in body or not isinstance(ticket, str)
                        or not _PROPOSAL_ID_RE.fullmatch(ticket) or previous):
                    raise ActionError("Reopen the shared tool in Circles.")
                spec["circle_use_id"] = ticket
            if recipe is not None:
                if recipe["action"] == "code_memory":
                    from .code_memory import bind
                    bind(jobs, pid, recipe["params"])
                schedule = build_job_schedule(recipe)
                readback = build_readback_summary(original_user_text, recipe, schedule)
                spec["recipe"] = recipe
                spec["schedule"] = schedule
                spec["readback_summary"] = readback
                if "circle_use_id" in spec:
                    jobs.check_ticket(pid, spec)
                binding = _graph_sha256({"settings": spec, "profile": pid, "generation": gen,
                                         "session": jobs.session, "request": text})
                planned_out = studio_plan(recipe, binding)
                planned_out["schedule"] = schedule
                planned_out["readback_summary"] = readback
                if extra_model_calls:
                    planned_out["model_calls"] = int(planned_out.get("model_calls") or 0) + extra_model_calls
                return planned_out, spec
            if previous:
                raise ActionError("Describe a change to the selected tool or start a new request.")
            if not custom:
                from .layman_clarifier import evaluate_layman_request
                try:
                    guided = evaluate_layman_request(text, has_files=False, has_arguments=False, binding=clar_binding)
                except ValueError:
                    raise HTTPException(400, "Could not safely check this request. Rephrase in plain text.") from None
                if guided and guided["action"] in ("abort", "clarify"):
                    return {
                        "status": "needs_input",
                        "requires_approval": False,
                        "why_line": guided["why_line"],
                        "readback_summary": f"I caught '{text.strip()[:90]}', and there are a few local desks that could handle it — pick one or tell me a bit more.",
                        "clarification": guided.get("clarification"),
                        "model_calls": 0,
                    }, {}
                if looks_unintelligible(text):
                    return build_clarification_reply(
                        original_text=text,
                        latest_text=text,
                        prior_history=[],
                        round_num=1,
                        secret=clar_secret, pid=pid, gen=gen,
                        router=None,
                        data_class=body.get("data_class") or "P0",
                    ), {}
            if not custom and ctx.get("models") and (said := ctx["models"].talk(text, ctx["get_intent_router"](), body.get("data_class"))):
                return {"status": "needs_input", "requires_approval": False, **said}, {}
            bindings = []
            planned = get_planner().plan(text, data_class=body.get("data_class"),
                                         confidence=float(body.get("confidence", 1.0)),
                                         private_binding=bindings.append)
            if planned.get("status") == "declined" and not custom:
                clar_res = build_clarification_reply(
                    original_text=text,
                    latest_text=text,
                    prior_history=[],
                    round_num=1,
                    secret=clar_secret, pid=pid, gen=gen,
                    router=get_planner().router,
                    data_class=body.get("data_class") or "P0",
                )
                total_calls = int(planned.get("model_calls") or 0) + int(clar_res.get("model_calls") or 0)
                if clar_res.get("status") == "resolved":
                    try:
                        resolved_recipe = _try_resolve_local(clar_res["canonical_text"])
                    except (ActionError, RequestHint):
                        resolved_recipe = None
                    if resolved_recipe is not None:
                        schedule = build_job_schedule(resolved_recipe)
                        readback = build_readback_summary(original_user_text, resolved_recipe, schedule)
                        spec["recipe"] = resolved_recipe
                        spec["schedule"] = schedule
                        spec["readback_summary"] = readback
                        binding = _graph_sha256({"settings": spec, "profile": pid, "generation": gen,
                                                 "session": jobs.session, "request": clar_res["canonical_text"]})
                        planned_out = studio_plan(resolved_recipe, binding)
                        planned_out["schedule"] = schedule
                        planned_out["readback_summary"] = readback
                        planned_out["model_calls"] = int(planned_out.get("model_calls") or 0) + total_calls
                        return planned_out, spec
                    clar_res = build_clarification_reply(
                        original_text=text,
                        latest_text=text,
                        prior_history=[],
                        round_num=1,
                        secret=clar_secret, pid=pid, gen=gen,
                        router=None,
                        data_class=body.get("data_class") or "P0",
                    )
                clar_res["model_calls"] = total_calls
                return clar_res, {}
            if planned.get("graph") and planned.get("requires_approval"):
                public = checked_graph(planned["graph"], _default_drivers())
                try:
                    execution = desk_binding(bindings[-1] if bindings else public, text)
                except ActionError as exc:
                    return {"status": "needs_input", "requires_approval": False, "why_line": str(exc),
                            "model_calls": planned.get("model_calls", 0)}, {}
                # Never approve the model's free-form description of an operation.
                # Always name the actual registered action and bind its exact inputs.
                for node in public["nodes"]:
                    node["layer1_plain_english"] = LABELS[node["layer3_execution"]["tool_name"]]
                last_tool = public["nodes"][-1]["layer3_execution"]["tool_name"]
                schedule = [assign_recipe_step({"version": 1, "action": last_tool, "params": {}}, step_num=1)]
                readback = build_readback_summary(original_user_text, {"action": last_tool, "params": {}}, schedule)
                public["intent"]["input_sha256"] = _graph_sha256(
                    {"execution": execution, "profile": pid, "generation": gen,
                     "session": jobs.session, "request": text})
                spec["execution_graph"] = execution
                spec["schedule"] = schedule
                spec["readback_summary"] = readback
                planned["graph"] = public
                planned["schedule"] = schedule
                planned["readback_summary"] = readback
                planned.pop("proposal", None)  # The coordinator issues one authoritative T2 proposal.
            return planned, spec
        except RequestHint as exc:
            return {"status": "needs_input", "requires_approval": False, "why_line": str(exc), "model_calls": 0}, {}
        except ActionError as exc:
            raise HTTPException(400, str(exc)) from None
        except (KeyError, ValueError, TypeError):
            raise HTTPException(400, "The local planner returned an unsupported action.") from None

    @router.post("/intent/compose")
    async def intent_compose(request: Request):
        """Large, explicitly selected inputs have a separate budget from small text plans."""
        guard_mutating(request, ctx)
        gen, pid = _action_snapshot()
        async with compose_slots:
            _check_bound(gen)
            body = await read_json(request, max_bytes=44 << 20,
                                   allowed=("text", "input_files", "arguments", "data_class",
                                            "recipe", "circle_use_id"))
            _check_bound(gen)
            if not ("input_files" in body or "arguments" in body):
                raise HTTPException(400, "Choose files or settings.")
            body["data_class"] = "P0"
            return await _plan(body, gen, pid)

    @router.post("/intent/plan")
    async def intent_plan(request: Request):
        guard_mutating(request, ctx)
        gen, pid = _action_snapshot()
        body = await read_json(
            request,
            max_bytes=16384,
            allowed=("text", "data_class", "confidence", "recipe", "circle_use_id", "parent_task_id", "clarification_context"),
        )
        return await _plan(body, gen, pid)

    async def _plan(body, gen, pid):
        conf = body.get("confidence", 1.0)
        if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not 0 <= conf <= 1:
            raise HTTPException(status_code=400, detail="confidence must be between zero and one")
        if "data_class" in body and not isinstance(body["data_class"], str):
            raise HTTPException(400, "Invalid data class.")
        command = (
            match_closed_grammar(body["text"])
            if ctx.get("tuner") and "clarification_context" not in body and isinstance(body.get("text"), str)
            else None
        )
        if command and (said := ctx["tuner"].command(command.command)):
            _check_bound(gen)
            return {"status": "needs_input", "requires_approval": False, "why_line": said, "model_calls": 0}
        out, spec = await asyncio.to_thread(_prepare_plan, body, gen, pid)
        if "input_files" in body or "arguments" in body:
            spec["reserved_bytes"] = sum(len(f["b64"]) for f in body.get("input_files", ())) + 65536
        # A STOP/profile change during planning, Membrane access or a plan
        # write invalidates the whole approval, even after STOP is cleared.
        def publish():
            _check_bound(gen)
            if (
                out.get("status") == "planned"
                and out.get("requires_approval")
                and out.get("graph") is not None
                and "submit_t2_proposal" in ctx
            ):
                graph = out["graph"]
                plan_sha256 = _graph_sha256(graph)
                steps = out.get("sequential_steps") or [
                    str(n.get("layer1_plain_english") or n.get("node_id") or "")
                    for n in (graph.get("nodes") or [])
                    if isinstance(n, dict)
                ]
                raw_dc = out.get("data_class")
                dc = "P0" if (raw_dc == "P0" or raw_dc in NEVER_EGRESS_CLASSES) else "P1"
                t2 = ctx["submit_t2_proposal"](
                    "comp_intent",
                    "local_write",
                    out["why_line"],
                    data_class=dc,
                    payload={
                        "graph_id": graph["graph_id"],
                        "plan_sha256": plan_sha256,
                        "profile_id": pid,
                        "steps": steps,
                        "approval_channel": "keyboard_or_pointer",
                    },
                )
                prop_id = str(t2.get("id") or "")
                if not _PROPOSAL_ID_RE.fullmatch(prop_id):
                    raise HTTPException(status_code=500, detail="invalid T2 proposal id")
                try:
                    _check_bound(gen)
                    _save_plan(
                        pid,
                        prop_id,
                        {
                            "proposal_id": prop_id,
                            "profile_id": pid,
                            "profile_generation": gen,
                            "graph_id": graph["graph_id"],
                            "plan_sha256": plan_sha256,
                            "steps": steps,
                            "graph": graph,
                        },
                    )
                    _check_bound(gen)
                    with _bound_profile(gen), pending_lock:
                        now = time.monotonic()
                        for key in list(pending):
                            if pending[key][0] < now or pending[key][1] != gen:
                                pending.pop(key)
                        reserved = spec.get("reserved_bytes", 0)
                        while pending and (len(pending) >= 128 or reserved + sum(
                                row[3].get("reserved_bytes", 0) for row in pending.values()) > 48 << 20):
                            pending.pop(next(iter(pending)))
                        pending[pid, prop_id] = (now + _PLAN_TTL_SECONDS, gen, plan_sha256, spec)
                except BaseException:
                    with contextlib.suppress(OSError):
                        _delete_plan(pid, prop_id)
                    raise
                out.update(plan_sha256=plan_sha256, steps=steps, t2_proposal=t2)
            return JSONResponse(out, headers={"Cache-Control": "no-store, private"})

        response = await asyncio.to_thread(publish)
        with _bound_profile(gen):
            _recheck_guest()
            return response

    @router.post("/intent/confirm")
    async def intent_confirm(request: Request):
        guard_mutating(request, ctx)
        gen, pid = _action_snapshot()
        body = await read_json(
            request,
            max_bytes=4096,
            allowed=("proposal_id", "input_modality", "plan_sha256"),
            required=("proposal_id", "input_modality", "plan_sha256"),
        )
        modality = body["input_modality"]
        if not isinstance(modality, str) or modality not in ("keyboard", "pointer"):
            raise HTTPException(
                status_code=403,
                detail="A9: voice alone cannot approve T2 actions; confirm with keyboard or pointer",
            )
        prop_id = str(body["proposal_id"])
        if not _PROPOSAL_ID_RE.fullmatch(prop_id):
            raise HTTPException(status_code=400, detail="invalid proposal_id")
        caller_sha = body["plan_sha256"]
        if not isinstance(caller_sha, str) or not _SHA256_HEX_RE.fullmatch(caller_sha):
            raise HTTPException(status_code=400, detail="plan_sha256 must be 64 lowercase hex characters")
        saved = await asyncio.to_thread(_load_plan, pid, prop_id)
        _check_bound(gen)
        if saved.get("profile_id") != pid:
            raise HTTPException(status_code=403, detail="plan does not belong to active profile")
        expected_sha = str(saved.get("plan_sha256") or "")
        actual_sha = _graph_sha256(saved["graph"])
        if (
            not _SHA256_HEX_RE.fullmatch(expected_sha)
            or not hmac.compare_digest(expected_sha, caller_sha)
            or not hmac.compare_digest(expected_sha, actual_sha)
        ):
            raise HTTPException(status_code=403, detail="plan digest mismatch")

        with pending_lock:
            entry = pending.get((pid, prop_id))
        if (not entry or entry[0] < time.monotonic() or entry[1] != gen
                or saved.get("profile_generation") != (list(gen) if isinstance(gen, tuple) else gen)
                or entry[2] != expected_sha):
            raise HTTPException(409, "The session changed or the plan expired. Ask Trollie again.")
        spec = entry[3]

        def consume():
            confirm_and_consume = ctx.get("confirm_and_consume_t2_proposal")
            if callable(confirm_and_consume):
                try:
                    row = confirm_and_consume(
                        prop_id,
                        "comp_intent",
                        input_modality=modality,
                        expected_digest=expected_sha,
                    )
                except KeyError as exc:
                    raise HTTPException(status_code=404, detail=str(exc)) from None
                except PermissionError as exc:
                    raise HTTPException(status_code=403, detail=str(exc)) from None
            else:
                verify = ctx.get("verify_confirmed_t2_proposal")
                if verify is None:
                    raise HTTPException(status_code=503, detail="T2 verifier unavailable")
                try:
                    row = verify(prop_id, "comp_intent", expected_digest=expected_sha, consume=True)
                except PermissionError as exc:
                    raise HTTPException(status_code=403, detail=str(exc)) from None
            return row

        def start():
            row, task, checked = jobs.reserve(pid, prop_id, expected_sha, saved["graph"], spec, consume, gen)
            with pending_lock:
                pending.pop((pid, prop_id), None)
            # Even if cleanup is interrupted, the consumed approval cannot dispatch again.
            with contextlib.suppress(OSError):
                _delete_plan(pid, prop_id)
            return row, task, jobs.dispatch(task, checked, spec, gen)

        row, task, future = await asyncio.to_thread(start)
        # Return quick jobs in one round trip. Rendering continues after a client disconnect.
        done, _ = await asyncio.wait([asyncio.wrap_future(future)], timeout=0.35)
        if done:
            task = done.pop().result()
        with _bound_profile(gen):
            _recheck_guest()
            sched = spec.get("schedule") or []
            if sched:
                chain = " -> ".join(f"Step {s['step']} {s['desk_label']} ({s['pantheon_seat']} · {s['software']})" for s in sched)
                start_conf = (
                    f"Confirmed and started! Running {len(sched)} step(s) in order: {chain}. "
                    "Walk up to any desk or open Live Desk View to watch it build."
                )
            else:
                start_conf = f"Confirmed and started: {task.get('goal') or 'local desk job'}."
            return JSONResponse({
                **job_result(task),
                "input_modality": modality,
                "plan_sha256": expected_sha,
                "proposal": row,
                "graph": saved["graph"],
                "schedule": sched,
                "readback_summary": spec.get("readback_summary") or "",
                "start_confirmation": start_conf,
            }, headers={"Cache-Control": "no-store, private"})

    @router.get("/intent/jobs/{task_id}")
    async def intent_status(request: Request, task_id: str):
        guard_user(request, ctx, private=True)
        gen, pid = _snapshot_profile()
        task = await asyncio.to_thread(jobs.lookup, pid, task_id)
        with _bound_profile(gen):
            _recheck_guest()
            return JSONResponse(job_result(task), headers={"Cache-Control": "no-store, private"})

    @router.get("/intent/jobs/{task_id}/output")
    async def intent_output(request: Request, task_id: str):
        guard_user(request, ctx, private=True)
        gen, pid = _snapshot_profile()
        item, content = await asyncio.to_thread(jobs.lookup, pid, task_id, True)
        with _bound_profile(gen):
            _recheck_guest()
            return Response(content, media_type=item["type"], headers={
                "Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff",
                "Content-Disposition": 'attachment; filename="' + item["name"] + '"',
                "Content-Security-Policy": "default-src 'none'; sandbox",
            })

    @router.get("/desks")
    async def comp_desks(request: Request):
        guard_user(request, ctx, private=False)
        from .sequential_planner import specialist_desk_inventory
        return JSONResponse({"ok": True, "desks": await asyncio.to_thread(specialist_desk_inventory)},
                            headers={"Cache-Control": "no-store, private"})

    @router.get("/desks/live")
    async def comp_desks_live(request: Request):
        guard_user(request, ctx, private=True)
        gen, pid = _snapshot_profile()
        with _bound_profile(gen):
            _recheck_guest()
            snap = live_desks.snapshot(profile_id=pid, generation=gen)
        return JSONResponse(snap, headers={"Cache-Control": "no-store, private"})

    @router.post("/desks/{archetype_id}/watch")
    async def comp_desk_watch(request: Request, archetype_id: str):
        guard_mutating(request, ctx)
        gen, pid = _snapshot_profile()
        _check_bound(gen)
        body = await read_json(request, max_bytes=512, allowed=("watching",), required=("watching",))
        if not isinstance(body["watching"], bool):
            raise HTTPException(status_code=400, detail="watching must be a boolean")
        try:
            with _bound_profile(gen):
                _recheck_guest()
                snap = live_desks.set_watching(archetype_id, body["watching"], profile_id=pid, generation=gen)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        return JSONResponse({"ok": True, "desk": snap}, headers={"Cache-Control": "no-store, private"})

    @router.get("/profiles/status")
    async def profiles_status(request: Request):
        guard_user(request, ctx, private=False)
        return await asyncio.to_thread(lambda: get_profile_ctrl().status())

    @router.post("/profiles/switch")
    async def profiles_switch(request: Request):
        guard_mutating(request, ctx)
        body = await read_json(request, max_bytes=2048, allowed=("profile",), required=("profile",))
        try:
            target_profile = body["profile"]
            res = await asyncio.to_thread(lambda: get_profile_ctrl().switch(target_profile))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        if not res.get("ok"):
            raise HTTPException(status_code=409, detail=res.get("reason", "profile_switch_refused"))
        live_desks.clear()
        return res

    @router.get("/apps")
    async def list_apps(request: Request):
        guard_user(request, ctx, private=False)
        return {"apps": await asyncio.to_thread(detect_apps)}

    @router.post("/apps/open")
    async def apps_open(request: Request):
        guard_mutating(request, ctx)
        gen, pid = _snapshot_profile()
        body = await read_json(
            request,
            max_bytes=4096,
            allowed=("app_id", "file_path", "dry_run"),
            required=("app_id", "file_path"),
        )
        raw_dry = body.get("dry_run", True)
        if not isinstance(raw_dry, bool):
            raise HTTPException(status_code=400, detail="dry_run must be a boolean")
        app_id = body["app_id"]
        file_path = body["file_path"]
        if not isinstance(app_id, str) or not app_id.strip() or "\x00" in app_id:
            raise HTTPException(status_code=400, detail="app_id must be a non-empty string without NUL bytes")
        if not isinstance(file_path, str) or not file_path.strip() or "\x00" in file_path:
            raise HTTPException(status_code=400, detail="file_path must be a non-empty string without NUL bytes")
        _check_bound(gen)
        try:
            res = await asyncio.to_thread(
                lambda: open_in_app(
                    app_id,
                    file_path,
                    _workspace_for(pid),
                    actor="user",
                    dry_run=raw_dry,
                    before_launch=lambda: _check_bound(gen),
                )
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        _check_bound(gen)
        return res

    @router.post("/apps/launch")
    async def apps_launch(request: Request):
        guard_mutating(request, ctx)
        gen, _pid = _snapshot_profile()
        body = await read_json(
            request,
            max_bytes=2048,
            allowed=("app_id", "dry_run"),
            required=("app_id",),
        )
        raw_dry = body.get("dry_run", True)
        if not isinstance(raw_dry, bool):
            raise HTTPException(status_code=400, detail="dry_run must be a boolean")
        app_id = body["app_id"]
        if not isinstance(app_id, str) or not app_id.strip() or "\x00" in app_id:
            raise HTTPException(status_code=400, detail="app_id must be a non-empty string without NUL bytes")
        _check_bound(gen)
        try:
            res = await asyncio.to_thread(
                lambda: launch_app(
                    app_id,
                    actor="user",
                    dry_run=raw_dry,
                    before_launch=lambda: _check_bound(gen),
                )
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        _check_bound(gen)
        return res

    @router.get("/windows")
    async def windows_list(request: Request, limit: int = Query(default=40, ge=1, le=100)):
        guard_user(request, ctx, private=True)
        return {"windows": await asyncio.to_thread(lambda: list_windows(limit=limit))}

    @router.post("/windows/focus")
    async def windows_focus(request: Request):
        guard_mutating(request, ctx)
        gen, _pid = _snapshot_profile()
        body = await read_json(
            request,
            max_bytes=2048,
            allowed=("target", "dry_run"),
            required=("target",),
        )
        raw_dry = body.get("dry_run", True)
        if not isinstance(raw_dry, bool):
            raise HTTPException(status_code=400, detail="dry_run must be a boolean")
        _check_bound(gen)
        try:
            res = await asyncio.to_thread(
                lambda: focus_window(
                    body["target"],
                    actor="user",
                    dry_run=raw_dry,
                    stopped=bool(ctx["is_stopped"]()),
                    state_dir=state_root,
                )
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        _check_bound(gen)
        return res

    @router.get("/agents/available")
    async def agents_available(request: Request):
        guard_user(request, ctx, private=False)
        return {"agents": await asyncio.to_thread(list_available_agents)}

    @router.post("/agents/escalate/propose")
    async def agents_escalate_propose(request: Request):
        guard_mutating(request, ctx)
        gen, pid = _snapshot_profile()
        body = await read_json(
            request,
            max_bytes=16384,
            allowed=("objective", "workspace_root", "allowed_paths", "provider", "model"),
            required=("objective", "allowed_paths"),
        )
        raw_ws = body.get("workspace_root")
        if raw_ws is not None:
            if not isinstance(raw_ws, str) or not raw_ws.strip() or "\x00" in raw_ws:
                raise HTTPException(status_code=400, detail="workspace_root must be a non-empty string without NUL bytes")
            ws_root = raw_ws
        else:
            ws_root = str(_workspace_for(pid))
        allowed_paths = body["allowed_paths"]
        if not isinstance(allowed_paths, list) or not all(isinstance(p, str) for p in allowed_paths):
            raise HTTPException(status_code=400, detail="allowed_paths must be a list of strings")
        offline = _is_offline()
        _check_bound(gen)
        try:
            res = await asyncio.to_thread(
                lambda: escalation_broker.propose(
                    objective=str(body["objective"]),
                    workspace_root=ws_root,
                    allowed_paths=allowed_paths,
                    provider=str(body.get("provider") or "claude"),
                    model=body.get("model"),
                    stopped=bool(ctx["is_stopped"]()),
                    offline_switch=offline,
                )
            )
        except EscalationBlockedError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from None
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        _check_bound(gen)
        return res

    @router.post("/agents/escalate/confirm")
    async def agents_escalate_confirm(request: Request):
        guard_mutating(request, ctx)
        gen, _pid = _snapshot_profile()
        body = await read_json(
            request,
            max_bytes=4096,
            allowed=("proposal_id", "proposal_sha256", "confirm_mode", "timeout_s"),
            required=("proposal_id", "proposal_sha256"),
        )
        raw_timeout = body.get("timeout_s", 180.0)
        if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, (int, float)):
            raise HTTPException(
                status_code=400,
                detail=f"timeout_s must be a finite number in [{MIN_TIMEOUT_SECONDS}, {MAX_TIMEOUT_SECONDS}]",
            )
        try:
            timeout_val = float(raw_timeout)
        except (TypeError, ValueError, OverflowError):
            raise HTTPException(
                status_code=400,
                detail=f"timeout_s must be a finite number in [{MIN_TIMEOUT_SECONDS}, {MAX_TIMEOUT_SECONDS}]",
            ) from None
        if not math.isfinite(timeout_val) or timeout_val < MIN_TIMEOUT_SECONDS or timeout_val > MAX_TIMEOUT_SECONDS:
            raise HTTPException(
                status_code=400,
                detail=f"timeout_s must be in [{MIN_TIMEOUT_SECONDS}, {MAX_TIMEOUT_SECONDS}]",
            )
        offline = _is_offline()
        _check_bound(gen)
        try:
            res = await asyncio.to_thread(
                lambda: escalation_broker.confirm(
                    proposal_id=str(body["proposal_id"]),
                    proposal_sha256=str(body["proposal_sha256"]),
                    confirm_mode=str(body.get("confirm_mode") or "pointer"),
                    stopped=bool(ctx["is_stopped"]()),
                    offline_switch=offline,
                    timeout_s=timeout_val,
                )
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        except EscalationBlockedError as exc:
            raise HTTPException(status_code=403 if "A9:" in str(exc) else 423, detail=str(exc)) from None
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except TimeoutError as exc:
            raise HTTPException(status_code=504, detail=str(exc)) from None
        except FileNotFoundError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        except OSError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        _check_bound(gen)
        return res

    @router.get("/models/packs")
    async def model_packs(
        request: Request,
        ram_gib: float = Query(default=0.0, ge=0.0),
        vram_gib: float = Query(default=0.0, ge=0.0),
        free_disk_gib: float | None = Query(default=None, ge=0.0),
    ):
        guard_user(request, ctx, private=False)
        hw: dict[str, Any] = {"ram_gib": ram_gib, "vram_gib": vram_gib}
        if free_disk_gib is not None:
            hw["free_disk_gib"] = free_disk_gib
        return await asyncio.to_thread(select_pack, hw)

    @router.post("/byok/preview")
    async def byok_preview(request: Request):
        guard_user(request, ctx, private=True)
        body = await read_json(
            request,
            max_bytes=16384,
            allowed=("text", "data_class", "provider", "model", "expected_output_tokens"),
            required=("text",),
        )
        exp_out = body.get("expected_output_tokens", 256)
        if isinstance(exp_out, bool) or not isinstance(exp_out, int) or exp_out < 0:
            raise HTTPException(status_code=400, detail="expected_output_tokens must be a non-negative int")
        return build_byok_preview(
            str(body["text"]),
            data_class=body.get("data_class"),
            provider=str(body.get("provider", "unconfigured")),
            model=str(body.get("model", "unconfigured")),
            expected_output_tokens=exp_out,
        )

    def _require_folder_path(body: dict[str, Any]) -> str:
        raw = body.get("folder_path")
        if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
            raise HTTPException(status_code=400, detail="folder_path must be a non-empty string without NUL bytes")
        return raw

    @router.get("/folders")
    async def folders_list(request: Request):
        guard_user(request, ctx, private=True)
        gen, pid = _snapshot_profile()
        _check_private_read_bound(gen)
        async with folder_read_sem:
            folders = await asyncio.to_thread(lambda: get_folder_index(pid).list_folders())
        _check_private_read_bound(gen)
        return {"folders": folders}

    @router.post("/folders/add")
    async def folders_add(request: Request):
        guard_mutating(request, ctx)
        gen, pid = _snapshot_profile()
        body = await read_json(request, max_bytes=4096, allowed=("folder_path",), required=("folder_path",))
        _check_bound(gen)
        folder_path = _require_folder_path(body)
        try:
            async with folder_write_sem:
                return await asyncio.to_thread(
                    lambda: get_folder_index(pid).add_folder(
                        folder_path,
                        actor="user",
                        commit_guard=lambda: _commit_guard(gen),
                    )
                )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except (ValueError, FileNotFoundError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @router.post("/folders/pause")
    async def folders_pause(request: Request):
        guard_mutating(request, ctx)
        gen, pid = _snapshot_profile()
        body = await read_json(request, max_bytes=4096, allowed=("folder_path",), required=("folder_path",))
        _check_bound(gen)
        folder_path = _require_folder_path(body)
        try:
            async with folder_write_sem:
                return await asyncio.to_thread(
                    lambda: get_folder_index(pid).pause_folder(
                        folder_path,
                        actor="user",
                        commit_guard=lambda: _commit_guard(gen),
                    )
                )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @router.post("/folders/resume")
    async def folders_resume(request: Request):
        guard_mutating(request, ctx)
        gen, pid = _snapshot_profile()
        body = await read_json(request, max_bytes=4096, allowed=("folder_path",), required=("folder_path",))
        _check_bound(gen)
        folder_path = _require_folder_path(body)
        try:
            async with folder_write_sem:
                return await asyncio.to_thread(
                    lambda: get_folder_index(pid).resume_folder(
                        folder_path,
                        actor="user",
                        commit_guard=lambda: _commit_guard(gen),
                    )
                )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @router.post("/folders/unforget")
    async def folders_unforget(request: Request):
        guard_mutating(request, ctx)
        gen, pid = _snapshot_profile()
        body = await read_json(request, max_bytes=4096, allowed=("folder_path",), required=("folder_path",))
        _check_bound(gen)
        folder_path = _require_folder_path(body)
        try:
            async with folder_write_sem:
                return await asyncio.to_thread(
                    lambda: get_folder_index(pid).unforget_path(
                        folder_path,
                        actor="user",
                        commit_guard=lambda: _commit_guard(gen),
                    )
                )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @router.post("/folders/forget")
    async def folders_forget(request: Request):
        guard_mutating(request, ctx)
        gen, pid = _snapshot_profile()
        body = await read_json(request, max_bytes=4096, allowed=("folder_path",), required=("folder_path",))
        _check_bound(gen)
        folder_path = _require_folder_path(body)
        try:
            async with folder_write_sem:
                res = await asyncio.to_thread(
                    lambda: get_folder_index(pid).forget_folder(
                        folder_path,
                        actor="user",
                        commit_guard=lambda: _commit_guard(gen),
                    )
                )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        if _is_stale_or_blocked(gen):
            raise HTTPException(
                status_code=409,
                detail="active profile or session changed after folder forget committed",
            )
        return res

    @router.post("/folders/scan")
    async def folders_scan(request: Request):
        guard_mutating(request, ctx)
        gen, pid = _snapshot_profile()
        _check_bound(gen)
        if _is_voice_active():
            raise HTTPException(status_code=409, detail="voice_priority_active")
        gates = ctx.get("f17_gates")
        last_gate_check = [float("-inf")]

        def _scan_should_abort() -> bool:
            # Lock-free profile_gen check every file; throttle DB/guest/voice checks to >= 0.25s.
            if gates is not None and gen is not None and gates.profile_gen != gen:
                return True
            now = time.monotonic()
            if now - last_gate_check[0] >= 0.25:
                last_gate_check[0] = now
                if ctx["is_stopped"]() or ctx["is_guest"]() or _is_voice_active():
                    return True
            return False

        async with folder_write_sem:
            res = await asyncio.to_thread(
                lambda: get_folder_index(pid).scan_once(should_abort=_scan_should_abort)
            )
        _check_bound(gen)
        return res

    @router.get("/folders/search")
    async def folders_search(
        request: Request,
        q: str = Query(default="", max_length=512),
        limit: int = Query(default=20, ge=1, le=100),
    ):
        guard_user(request, ctx, private=True)
        gen, pid = _snapshot_profile()
        _check_private_read_bound(gen)
        async with folder_read_sem:
            hits = await asyncio.to_thread(lambda: get_folder_index(pid).search(q, limit=limit))
        _check_private_read_bound(gen)
        return {"hits": hits}

    @router.post("/undo/{task_id}")
    async def undo_task(request: Request, task_id: str):
        guard_mutating(request, ctx)
        gen, pid = _snapshot_profile()
        _check_bound(gen)
        try:
            res = await asyncio.to_thread(
                lambda: get_undo_journal(pid).undo(
                    task_id,
                    actor="user",
                    before_write=lambda: _check_bound(gen),
                )
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        except UndoConflictError as exc:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": str(exc),
                    "conflicts": exc.conflicts,
                    "partial": exc.partial,
                    "restored": exc.restored,
                    "removed": exc.removed,
                    "rolled_back": exc.rolled_back,
                    "rollback_errors": exc.rollback_errors,
                },
            ) from None
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except (ValueError, RuntimeError, JournalSizeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        if _is_stale_or_blocked(gen):
            raise HTTPException(
                status_code=409,
                detail="active profile or session changed after undo committed",
            )
        return res

    @router.post("/artifacts/{task_id}/annotate")
    async def annotate_artifact(request: Request, task_id: str):
        guard_mutating(request, ctx)
        gen, pid = _snapshot_profile()
        _check_bound(gen)
        body = await read_json(
            request,
            max_bytes=16384,
            allowed=("rating", "desk_id", "artifact_name", "correction", "tags", "anchor"),
            required=("rating",),
        )
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="body must be a JSON object")
        store = ArtifactAnnotationStore(_profile_dir(pid))
        try:
            res = await asyncio.to_thread(
                lambda: store.add(
                    task_id=task_id,
                    rating=str(body.get("rating") or ""),
                    desk_id=str(body.get("desk_id") or "general"),
                    artifact_name=str(body.get("artifact_name") or ""),
                    correction=str(body.get("correction") or ""),
                    tags=body.get("tags") if isinstance(body.get("tags"), list) else [],
                    anchor=str(body.get("anchor") or ""),
                )
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        _check_bound(gen)
        return res

    @router.get("/artifacts/{task_id}/annotations")
    async def list_artifact_annotations(
        request: Request,
        task_id: str,
        desk_id: str | None = Query(default=None, max_length=64),
        limit: int = Query(default=100, ge=1, le=500),
    ):
        guard_user(request, ctx, private=True)
        gen, pid = _snapshot_profile()
        _check_private_read_bound(gen)
        store = ArtifactAnnotationStore(_profile_dir(pid))
        try:
            annotations = await asyncio.to_thread(lambda: store.list_for_task(task_id, limit=limit))
            hints = await asyncio.to_thread(lambda: store.recent_hints_for_desk(desk_id=desk_id))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        _check_private_read_bound(gen)
        return {"ok": True, "task_id": task_id, "annotations": annotations, "hints": hints}

    return router

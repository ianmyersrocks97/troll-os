"""Desk responsibility dissemination, execution scheduling, and live build preview feed.

Maps every specialist action (desk, studio, F18 profession, HIVE operation, creator engine)
to its Sandbox 3D desk archetype, responsible Pantheon seat, and exact local software/engine.
Streams per-desk build state and completed step previews while honestly signaling resource sharing
when the 3D desk view stays open alongside local builds.
"""
from __future__ import annotations

import base64
import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

# Canonical 10 Sandbox 3D Desks (matching client/src/world/sandbox/sector-layout.js ARCHETYPE_REGISTRY).
DESK_CATALOG: dict[str, dict[str, str]] = {
    "bookshelf_nook": {"label": "Bookshelf Nook", "seat": "Athena", "role": "Planning, Notes & Docs", "verb": "reading_flipping"},
    "ledger_desk": {"label": "Ledger Desk", "seat": "The Steward", "role": "Budgets, Bookkeeping & Data", "verb": "writing_sorting"},
    "light_table": {"label": "Light Table", "seat": "Poseidon", "role": "Photo, Art & Brand Design", "verb": "sketching_inspecting"},
    "media_console": {"label": "Media Console", "seat": "Apollo", "role": "Music, Voice & Video", "verb": "tuning_listening"},
    "craft_workbench": {"label": "Craft Workbench", "seat": "Hephaestus", "role": "3D, CAD, Code & Forge", "verb": "forging_assembling"},
    "wall_board": {"label": "Wall Board", "seat": "Athena", "role": "Schedules, Math & Plans", "verb": "pinning_checking"},
    "comms_pedestal": {"label": "Comms Pedestal", "seat": "Hermes", "role": "Mail, Contacts & Continuity", "verb": "signaling_talking"},
    "kitchen_counter": {"label": "Kitchen Counter", "seat": "The Apothecary", "role": "Timers, Meals & Pacing", "verb": "prepping_timing"},
    "archive_vault": {"label": "Archive Vault", "seat": "The Chronicler", "role": "Files, Checksums & Backups", "verb": "filing_locking"},
    "omni_terminal": {"label": "Omni Terminal", "seat": "Daedalus", "role": "General Specialist Tools", "verb": "channeling_tapping"},
}

_F18_DESK_MAP: dict[str, tuple[str, str]] = {
    "bookkeeping": ("ledger_desk", "F18 Bookkeeping Reconciliation Studio"),
    "data": ("ledger_desk", "F18 DuckDB Data & Outlier Studio"),
    "brand": ("light_table", "F18 Brand Vector Wordmark Studio"),
    "marketing": ("light_table", "F18 Marketing Copy Studio"),
    "video": ("media_console", "F18 Non-Linear Video EDL Studio"),
    "audio": ("media_console", "F18 Audio Loudness Studio"),
    "game": ("craft_workbench", "F18 Game Forge Playtest Studio"),
    "cad": ("craft_workbench", "F18 Trimesh Watertight CAD Studio"),
    "software": ("craft_workbench", "F18 Software Patch & Rollback Studio"),
    "it": ("archive_vault", "F18 IT Backup Timeline Studio"),
    "project": ("wall_board", "F18 Critical-Path Project Planner"),
    "executive": ("wall_board", "F18 Executive Agenda Scheduler"),
    "tutor": ("bookshelf_nook", "F18 Interactive Math Tutor Engine"),
    "research": ("bookshelf_nook", "F18 Verified Quote & Citation Studio"),
    "legal": ("bookshelf_nook", "F18 Legal Date-Delta Studio"),
    "health": ("kitchen_counter", "F18 Health Visit Timeline Studio"),
}

_ACTION_DESK_MAP: dict[str, tuple[str, str, str]] = {
    "summarize_note": ("bookshelf_nook", "HexGenie Extractive Summarizer", "summarize your note"),
    "compare_docs": ("bookshelf_nook", "HexGenie Unified Diff Comparator", "compare the two texts"),
    "prepare_brief": ("bookshelf_nook", "HexGenie Brief & Commitment Extractor", "prepare a structured brief"),
    "pdf": ("bookshelf_nook", "HexGenie Local PDF Writer", "generate a PDF document"),
    "docx": ("bookshelf_nook", "HexGenie Local DOCX Writer", "generate a Word document"),
    "illustration": ("light_table", "HexGenie Pillow 2D Rose Studio", "draw a 2D rose PNG"),
    "rose": ("craft_workbench", "HexGenie Trimesh 3D Rose Studio", "build a 3D GLB rose model"),
    "sculta": ("craft_workbench", "Sculta 0.4.7 3D Modeler", "model a 3D part with Sculta"),
    "film": ("media_console", "FFmpeg Local Animation Renderer", "render an animated rose MP4"),
    "game": ("craft_workbench", "Night Garden Browser Game Builder", "build a playable HTML5 game"),
    "music": ("media_console", "HexGenie Instrumental Synthesizer", "compose an instrumental WAV loop"),
    "code_memory": ("craft_workbench", "HexGenie Local Code Memory", "map and inspect your codebase"),
}

_ENGINE_DESK_MAP: dict[str, tuple[str, str, str]] = {
    "sdxl-base-1.0": ("light_table", "SDXL 1.0 (Local GPU)", "render an SDXL 1.0 PNG image"),
    "juggernaut-xl": ("light_table", "Juggernaut XL (Local GPU)", "render a Juggernaut XL PNG image"),
    "ltx-2.5-22b-dev-int8": ("media_console", "LTX 2.5 Video (Local GPU)", "render an LTX 2.5 MP4 clip"),
    "ace-step-1.5-turbo": ("media_console", "ACE-Step 1.5 Music (Local GPU)", "compose music with ACE-Step 1.5"),
    "triposr": ("craft_workbench", "TripoSR 3D Reconstructor (CPU)", "reconstruct a 3D GLB mesh"),
    "voicebox-kokoro-82m": ("media_console", "Kokoro 82M Local TTS", "synthesize local spoken audio"),
    "tesseract-5.4-eng": ("bookshelf_nook", "Tesseract 5.4 Local OCR", "extract printed text via OCR"),
    "qwen3.5-4b": ("light_table", "Qwen 3.5 4B Vision (Local GPU)", "analyze the image with Qwen 3.5 4B"),
    "gemma-4-e4b-it-qat": ("light_table", "Gemma 4 E4B Vision (Local GPU)", "analyze the image with Gemma 4 E4B"),
    "gemma-4-26b-a4b-it-qat": ("light_table", "Gemma 4 26B Vision (GPU+CPU)", "analyze the image with Gemma 4 26B"),
    "qwen3-reranker-0.6b": ("bookshelf_nook", "Qwen 3 0.6B Reranker", "rerank passages by relevance"),
}

MAX_PREVIEW_BYTES = 220_000


def _desk_for_hive_operation(key: str) -> tuple[str, str]:
    """Map a HIVE-### catalog ID to its best-fitting Sandbox 3D desk."""
    try:
        num = int(key.split("-")[1])
    except (IndexError, ValueError):
        return "omni_terminal", f"HIVE Local Engine ({key})"
    if num in (1, 2, 11):
        return "wall_board", f"{key} Math & Calendar Engine"
    if num == 4:
        return "kitchen_counter", f"{key} Local Timer Engine"
    if 1 <= num <= 40:
        return "bookshelf_nook", f"{key} Office & Document Tool"
    if 41 <= num <= 120:
        return "ledger_desk", f"{key} Productivity & Data Tool"
    if 121 <= num <= 240:
        return "craft_workbench", f"{key} Dev & System Tool"
    if 241 <= num <= 360:
        return "light_table", f"{key} Media & Visual Tool"
    if 361 <= num <= 460:
        return "media_console", f"{key} Audio, Speech & Model Tool"
    if 461 <= num <= 580:
        return "archive_vault", f"{key} Knowledge & Archive Tool"
    return "omni_terminal", f"{key} Specialist Tool"


def assign_recipe_step(
    recipe: dict[str, Any],
    *,
    step_num: int = 1,
    depends_on: list[int] | None = None,
    uses_previous_output: bool = False,
) -> dict[str, Any]:
    """Resolve responsibility (desk, Pantheon seat, software, compute lane) for one recipe."""
    from scaffold.gateway import creator
    from scaffold.coordinator.genie_actions import describe

    action = recipe.get("action", "desk")
    params = recipe.get("params") or {}
    gpu_heavy = False

    if action == "f18_studio":
        sid = str(params.get("studio") or "bookkeeping")
        archetype_id, software = _F18_DESK_MAP.get(sid, ("omni_terminal", f"F18 {sid} Studio"))
        plain_goal = f"run the {sid} studio"
    elif action == "engine":
        eng = str(params.get("engine") or "")
        archetype_id, software, plain_goal = _ENGINE_DESK_MAP.get(eng, ("omni_terminal", eng or "Local Engine", f"run {eng}"))
        gpu_heavy = eng in creator.CARD_MIB
    elif action == "operation":
        key = str(params.get("key") or "HIVE-001")
        archetype_id, software = _desk_for_hive_operation(key)
        plain_goal = f"run {key}"
    elif action in _ACTION_DESK_MAP:
        archetype_id, software, plain_goal = _ACTION_DESK_MAP[action]
        if action == "pdf" and params.get("title"):
            plain_goal = f"create the PDF '{params['title']}'"
        elif action == "docx" and params.get("title"):
            plain_goal = f"create the Word doc '{params['title']}'"
    else:
        archetype_id, software, plain_goal = "omni_terminal", f"HexGenie ({action})", f"run {action}"

    desk = DESK_CATALOG[archetype_id]
    return {
        "step": step_num,
        "action": action,
        "label": describe(recipe),
        "plain_goal": plain_goal,
        "archetype_id": archetype_id,
        "desk_label": desk["label"],
        "pantheon_seat": desk["seat"],
        "pantheon_role": desk["role"],
        "verb": desk["verb"],
        "software": software,
        "gpu_heavy": gpu_heavy,
        "compute_lane": "GPU Exclusive · Auto-Yields 3D" if gpu_heavy else "CPU · Co-resident 3D",
        "depends_on": list(depends_on or []),
        "uses_previous_output": bool(uses_previous_output),
        "status": "scheduled",
    }


def build_job_schedule(recipe: dict[str, Any]) -> list[dict[str, Any]]:
    """Build the full ordered responsibility schedule for a single or multi-step recipe."""
    if recipe.get("action") == "sequential_plan":
        steps = (recipe.get("params") or {}).get("steps") or []
        return [
            assign_recipe_step(
                s["recipe"],
                step_num=idx,
                depends_on=[idx - 1] if idx > 1 else [],
                uses_previous_output=bool(s.get("uses_previous_output")),
            )
            for idx, s in enumerate(steps, start=1)
        ]
    return [assign_recipe_step(recipe, step_num=1)]


def build_artifact_preview(path: Path) -> dict[str, Any]:
    """Build a safe, size-bounded visual/text preview object for live desk inspection."""
    raw = path.read_bytes()
    ext = path.suffix.lower()
    base_info = {"filename": path.name, "bytes": len(raw)}

    if ext in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                ".webp": "image/webp", ".gif": "image/gif"}[ext]
        if len(raw) <= MAX_PREVIEW_BYTES:
            return {**base_info, "kind": "image", "mime": mime,
                    "data_b64": base64.b64encode(raw).decode("ascii"),
                    "summary": f"Rendered image ({len(raw):,} bytes)"}
        # Downscale large PNG/JPEG previews via Pillow so live desk viewing stays fast and bounded.
        try:
            import io
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as im:
                im.thumbnail((512, 512))
                buf = io.BytesIO()
                im.save(buf, format="PNG", optimize=True)
                thumb = buf.getvalue()
                return {**base_info, "kind": "image", "mime": "image/png",
                        "data_b64": base64.b64encode(thumb).decode("ascii"),
                        "summary": f"Live preview thumbnail (full output {len(raw):,} bytes)"}
        except Exception:  # noqa: BLE001
            return {**base_info, "kind": "text", "mime": "text/plain",
                    "text": f"Image artifact ready: {path.name} ({len(raw):,} bytes)"}

    if ext == ".json":
        txt = raw.decode("utf-8", errors="replace")
        try:
            parsed = json.loads(txt)
            # If F18 brand studio generated an SVG wordmark, expose it safely as image/svg+xml base64!
            svg = parsed.get("artifact", {}).get("svg") if isinstance(parsed, dict) else None
            if isinstance(svg, str) and svg.startswith("<svg") and len(svg.encode("utf-8")) <= MAX_PREVIEW_BYTES:
                return {
                    **base_info, "kind": "svg", "mime": "image/svg+xml",
                    "data_b64": base64.b64encode(svg.encode("utf-8")).decode("ascii"),
                    "text": parsed.get("summary") or txt[:1500],
                    "summary": parsed.get("summary") or "Vector brand wordmark",
                }
        except ValueError:
            pass
        return {**base_info, "kind": "json", "mime": "application/json",
                "text": txt[:2400], "summary": f"JSON output ({len(raw):,} bytes)"}

    if ext in (".txt", ".md", ".csv", ".ics"):
        txt = raw.decode("utf-8", errors="replace")
        return {**base_info, "kind": "text", "mime": "text/plain",
                "text": txt[:2400], "summary": f"Text output ({len(raw):,} bytes)"}

    if ext == ".pdf":
        return {**base_info, "kind": "pdf", "mime": "application/pdf",
                "text": f"PDF document compiled cleanly: {path.name} ({len(raw):,} bytes).",
                "summary": f"PDF ready ({len(raw):,} bytes)"}

    if ext in (".wav", ".mp3"):
        return {**base_info, "kind": "audio", "mime": "audio/wav" if ext == ".wav" else "audio/mpeg",
                "text": f"Local audio track generated: {path.name} ({len(raw):,} bytes).",
                "summary": f"Audio ready ({len(raw):,} bytes)"}

    if ext in (".glb", ".obj", ".stl"):
        return {**base_info, "kind": "mesh", "mime": "model/gltf-binary",
                "text": f"3D mesh built locally: {path.name} ({len(raw):,} bytes).",
                "summary": f"3D mesh ready ({len(raw):,} bytes)"}

    return {**base_info, "kind": "text", "mime": "text/plain",
            "text": f"Verified local artifact: {path.name} ({len(raw):,} bytes).",
            "summary": f"Output ready ({len(raw):,} bytes)"}


def _profile_gen(gen: Any) -> Any:
    """Normalize generation tokens so _action_snapshot() tuples (profile_gen, stop_gen)
    compare cleanly against _snapshot_profile() bare profile_gen ints."""
    if isinstance(gen, (tuple, list)):
        return gen[0] if gen else None
    return gen


def _blank_desk(aid: str) -> dict[str, Any]:
    meta = DESK_CATALOG[aid]
    return {
        "archetype_id": aid,
        "desk_label": meta["label"],
        "pantheon_seat": meta["seat"],
        "pantheon_role": meta["role"],
        "verb": meta["verb"],
        "profile_id": None,
        "generation": None,
        "state": "IDLE",
        "watching": False,
        "watch_slowdown_active": False,
        "watch_slowdown_note": "",
        "active_job_id": None,
        "software": None,
        "step": None,
        "step_total": None,
        "progress_pct": 0,
        "status_line": "Standing by for a local job.",
        "preview": None,
        "log_lines": [],
        "updated_at": 0.0,
    }


def _public_desk(desk: dict[str, Any]) -> dict[str, Any]:
    copy = json.loads(json.dumps(desk))
    copy.pop("profile_id", None)
    copy.pop("generation", None)
    return copy


def _public_job(job: dict[str, Any]) -> dict[str, Any]:
    copy = json.loads(json.dumps(job))
    copy.pop("profile_id", None)
    copy.pop("generation", None)
    copy.pop("epoch", None)
    return copy


def _watch_note(desk_label: str, *, watching: bool, active: bool) -> str:
    if not watching:
        return ""
    if active:
        return (
            f"Desk view is open on {desk_label} — completed step previews and thumbnails render as each step finishes. "
            "Keeping the 3D view open shares system resources with local builds; close or switch to Headless for maximum speed."
        )
    return (
        f"Watching {desk_label}. Step status updates live while running, and output previews appear as each step completes."
    )


class LiveDeskRegistry:
    """Tracks per-profile build progress, previews, schedule assignments, and active desk watchers."""

    def __init__(self, publish: Callable[[dict[str, Any]], None] | None = None) -> None:
        self._lock = threading.Lock()
        self._publish = publish or (lambda _ev: None)
        self._epoch = 0
        self._watchers: set[str] = set()
        self._desks: dict[str, dict[str, Any]] = {aid: _blank_desk(aid) for aid in DESK_CATALOG}
        self._jobs: dict[str, dict[str, Any]] = {}
        self._recent_job_ids: list[str] = []

    def _emit_changed(self, event: str) -> None:
        # Hub broadcasts are strictly content-free signals; clients re-read private /api/comp/desks/live.
        self._publish({"type": "desk_changed", "event": event})

    def _matches(self, entry: dict[str, Any], profile_id: str | None, generation: Any) -> bool:
        if entry.get("profile_id") != profile_id:
            return False
        if generation is not None and _profile_gen(entry.get("generation")) != _profile_gen(generation):
            return False
        return True

    def clear(self) -> None:
        with self._lock:
            self._epoch += 1
            self._watchers.clear()
            self._jobs.clear()
            self._recent_job_ids.clear()
            self._desks = {aid: _blank_desk(aid) for aid in DESK_CATALOG}
        self._emit_changed("cleared")

    def is_watching(self, archetype_id: str | None = None) -> bool:
        with self._lock:
            if archetype_id is None:
                return bool(self._watchers)
            return archetype_id in self._watchers

    def set_watching(
        self,
        archetype_id: str,
        watching: bool,
        *,
        profile_id: str | None = None,
        generation: Any = None,
    ) -> dict[str, Any]:
        if archetype_id not in self._desks:
            raise KeyError(f"Unknown desk '{archetype_id}'")
        with self._lock:
            if watching:
                self._watchers.add(archetype_id)
            else:
                self._watchers.discard(archetype_id)
            desk = self._desks[archetype_id]
            in_scope = desk.get("profile_id") is None or self._matches(desk, profile_id, generation)
            if in_scope:
                desk["watching"] = watching
                busy = desk["state"] == "RUNNING" or any(
                    j["state"] == "running" and self._matches(j, profile_id, generation)
                    for j in self._jobs.values()
                )
                desk["watch_slowdown_active"] = bool(watching and busy)
                desk["watch_slowdown_note"] = _watch_note(
                    desk["desk_label"], watching=watching, active=desk["watch_slowdown_active"],
                )
                snap = _public_desk(desk)
            else:
                blank = _blank_desk(archetype_id)
                blank["watching"] = watching
                busy = any(
                    j["state"] == "running" and self._matches(j, profile_id, generation)
                    for j in self._jobs.values()
                )
                blank["watch_slowdown_active"] = bool(watching and busy)
                blank["watch_slowdown_note"] = _watch_note(
                    blank["desk_label"], watching=watching, active=blank["watch_slowdown_active"],
                )
                snap = _public_desk(blank)
        self._emit_changed("watch_changed")
        return snap

    def start_job(
        self,
        task_id: str,
        goal: str,
        schedule: list[dict[str, Any]],
        readback: str = "",
        *,
        profile_id: str | None = None,
        generation: Any = None,
    ) -> dict[str, Any]:
        now = time.time()
        norm_gen = _profile_gen(generation)
        with self._lock:
            job = {
                "task_id": task_id,
                "profile_id": profile_id,
                "generation": norm_gen,
                "epoch": self._epoch,
                "goal": goal,
                "readback_summary": readback,
                "state": "running",
                "started_at": now,
                "updated_at": now,
                "current_step": 0,
                "step_total": len(schedule),
                "schedule": [dict(s, status="queued") for s in schedule],
            }
            self._jobs[task_id] = job
            self._recent_job_ids = ([task_id] + [j for j in self._recent_job_ids if j != task_id])[:12]
            keep = set(self._recent_job_ids)
            for jid in list(self._jobs):
                if jid not in keep and self._jobs[jid].get("state") != "running":
                    del self._jobs[jid]
            for s in job["schedule"]:
                d = self._desks[s["archetype_id"]]
                if d["state"] != "RUNNING":
                    d["profile_id"] = profile_id
                    d["generation"] = norm_gen
                    d["status_line"] = f"Scheduled Step {s['step']}/{len(schedule)}: {s['software']}"
                    d["updated_at"] = now
            ev_job = _public_job(job)
        self._emit_changed("job_started")
        return ev_job

    def update_step(
        self,
        task_id: str,
        step_num: int,
        *,
        status: str,
        progress_pct: int,
        status_line: str,
        preview: dict[str, Any] | None = None,
        log_line: str | None = None,
    ) -> dict[str, Any] | None:
        now = time.time()
        with self._lock:
            job = self._jobs.get(task_id)
            if not job or job.get("epoch") != self._epoch or not 1 <= step_num <= len(job["schedule"]):
                return None
            step = job["schedule"][step_num - 1]
            step["status"] = status
            job["current_step"] = step_num
            job["updated_at"] = now
            aid = step["archetype_id"]
            desk = self._desks[aid]
            desk["profile_id"] = job["profile_id"]
            desk["generation"] = job["generation"]
            desk["state"] = {"running": "RUNNING", "done": "DONE", "failed": "WAITING_FOR_USER", "cancelled": "IDLE"}.get(status, "RUNNING")
            desk["active_job_id"] = task_id
            desk["software"] = step["software"]
            desk["step"] = step_num
            desk["step_total"] = len(job["schedule"])
            desk["progress_pct"] = max(0, min(100, int(progress_pct)))
            desk["status_line"] = status_line
            desk["updated_at"] = now
            watching = aid in self._watchers
            desk["watching"] = watching
            desk["watch_slowdown_active"] = bool(watching and status == "running")
            desk["watch_slowdown_note"] = _watch_note(
                desk["desk_label"], watching=watching, active=desk["watch_slowdown_active"],
            )
            if preview is not None:
                desk["preview"] = preview
                step["preview_summary"] = preview.get("summary") or preview.get("filename")
            if log_line:
                desk["log_lines"] = (desk["log_lines"] + [f"[{time.strftime('%H:%M:%S')}] {log_line}"])[-24:]
            snap = _public_desk(desk)
        self._emit_changed(f"step_{status}")
        return snap

    def finish_job(self, task_id: str, state: str, message: str) -> None:
        now = time.time()
        with self._lock:
            job = self._jobs.get(task_id)
            if not job or job.get("epoch") != self._epoch:
                return
            job["state"] = state
            job["updated_at"] = now
            job["message"] = message
            for s in job["schedule"]:
                d = self._desks[s["archetype_id"]]
                if d.get("active_job_id") == task_id:
                    d["watch_slowdown_active"] = False
                    d["watch_slowdown_note"] = _watch_note(d["desk_label"], watching=bool(d.get("watching")), active=False)
                    if state == "done" and d["state"] == "RUNNING":
                        d["state"] = "DONE"
                        d["progress_pct"] = 100
                    elif state in ("failed", "cancelled") and d["state"] == "RUNNING":
                        d["state"] = "WAITING_FOR_USER" if state == "failed" else "IDLE"
                    d["updated_at"] = now
        self._emit_changed("job_finished")

    def snapshot(
        self,
        *,
        profile_id: str | None = None,
        generation: Any = None,
        gpu_lease_active: bool | None = None,
    ) -> dict[str, Any]:
        from scaffold.gateway import local_llm_fallback

        lease_on = local_llm_fallback.is_gpu_lease_active() if gpu_lease_active is None else bool(gpu_lease_active)
        with self._lock:
            jobs = [
                _public_job(self._jobs[jid])
                for jid in self._recent_job_ids
                if jid in self._jobs and self._matches(self._jobs[jid], profile_id, generation)
            ]
            active = next((j for j in jobs if j["state"] == "running"), jobs[0] if jobs else None)
            desks: dict[str, dict[str, Any]] = {}
            for aid, d in self._desks.items():
                if self._matches(d, profile_id, generation):
                    desks[aid] = _public_desk(d)
                else:
                    blank = _blank_desk(aid)
                    blank["watching"] = aid in self._watchers and d.get("profile_id") is None
                    blank["watch_slowdown_note"] = _watch_note(blank["desk_label"], watching=blank["watching"], active=False)
                    desks[aid] = _public_desk(blank)
            return {
                "ok": True,
                "gpu_lease_active": lease_on,
                "watching_desks": sorted(aid for aid in self._watchers if desks[aid]["watching"]),
                "any_watch_slowdown": any(d["watch_slowdown_active"] for d in desks.values()),
                "active_job": active,
                "recent_jobs": jobs[:6],
                "desks": desks,
            }


# Process-wide hook so worker runs publish directly into the active Coordinator's LiveDeskRegistry.
_LIVE_LOCK = threading.Lock()
_ACTIVE_REGISTRY: LiveDeskRegistry | None = None


def set_live_registry(reg: LiveDeskRegistry | None) -> None:
    global _ACTIVE_REGISTRY
    with _LIVE_LOCK:
        _ACTIVE_REGISTRY = reg


def get_live_registry() -> LiveDeskRegistry | None:
    with _LIVE_LOCK:
        return _ACTIVE_REGISTRY

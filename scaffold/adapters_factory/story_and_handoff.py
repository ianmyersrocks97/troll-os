"""Visual Storytelling Engine, HAUNT Session Handoff State Machine, and MoE Hardware-Fit Profiler.

Charter enforcement (Charter §12 / Rank 4 + HAUNT + MoE):
- §3A (On-device state): Storyboard projection, HAUNT JSON checkpoints, and hardware
  profiling run 100% locally with zero telemetry or cloud calls ($0 spend).
- §3B (Graceful degradation): HAUNT persists every transition atomically to JSON so
  disconnects recover cleanly without state loss.
- §5.1 (Data classes): TaskRecords and Harmonia provenance stay local (DATA_CLASS_MAX = "P0").
- §5A / §5B (Inspectable triggers & overrides): Every storyboard scene exposes a plain-language
  why_plain reason, rule_id, linked artifacts, and reversibility flag.
- §10.2 / §12 (Registry metadata): Declares HANDSFREE_LEVEL, DATA_CLASS_MAX,
  emits_provenance, interruption_class, and risk_tier.
- M6 / §10.7 (Voice compute priority): MoE hardware-fit profiling explicitly reads
  scaffold.gateway.vram_swap.VOICE_COMPUTE_POLICY and reserves CPU headroom for always-on voice.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Any

from scaffold.adapters_factory.media_paths import confine_path
from scaffold.gateway import vram_swap

CHARTER_SECTION = "§12"
HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P0"

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_HARDWARE_PROFILE = REPO_ROOT / "scaffold" / "config" / "hardware_profile.json"
STRATA_ROOT = Path(r"D:\External Tools\Strata")
STRATA_COMMIT = "d5ea713"
EDGE0_ROOT = Path(r"D:\Repos\Edge0")
EDGE0_COMMIT = "85b2a03"

HAUNT_STATES: tuple[str, ...] = ("Prepare", "Ready", "Cross", "Commit", "Recover")
HAUNT_TRANSITIONS: dict[str, frozenset[str]] = {
    "Prepare": frozenset({"Ready", "Recover"}),
    "Ready": frozenset({"Cross", "Recover"}),
    "Cross": frozenset({"Commit", "Recover"}),
    "Commit": frozenset({"Recover"}),
    "Recover": frozenset({"Prepare", "Ready", "Cross"}),
}

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "adapters_factory.story_and_handoff",
    "role_id": "plan",
    "charter_section": CHARTER_SECTION,
    "charter_subsections": ["3A", "3B", "5.1", "5A", "5B", "10.2", "10.7", "12", "M6"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "timely",
    "risk_tier": 0,
    "tools": {
        "strata": {
            "path": str(STRATA_ROOT),
            "commit": STRATA_COMMIT,
            "license": "MIT",
        },
        "edge0": {
            "path": str(EDGE0_ROOT),
            "commit": EDGE0_COMMIT,
        },
    },
}


class InvalidHandoffTransitionError(ValueError):
    """Raised when a HAUNT session attempts an illegal state-machine transition."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ms_to_iso(val: Any) -> str:
    if isinstance(val, str) and val.strip():
        return val.strip()
    if isinstance(val, (int, float)):
        secs = float(val) / 1000.0 if float(val) > 1e11 else float(val)
        return datetime.fromtimestamp(secs, tz=timezone.utc).isoformat(timespec="seconds")
    return _utc_now_iso()


def _canonical_digest(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------------------
# 1. Visual Storytelling Engine (Rank 4)
# ---------------------------------------------------------------------------

def load_harmonia_provenance_rows(db_path: str | os.PathLike[str]) -> list[dict[str, Any]]:
    """Read provenance_log rows from a local Harmonia SQLite database (read-only)."""
    path = Path(db_path).resolve(strict=True)
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, ts, proposal_id, action, why_plain, rule_id, signals_json, override, override_ts "
            "FROM provenance_log ORDER BY id ASC"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def _normalize_artifacts(raw_artifacts: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not raw_artifacts:
        return out
    if isinstance(raw_artifacts, dict):
        raw_artifacts = list(raw_artifacts.values())
    for item in raw_artifacts:
        if isinstance(item, dict):
            out.append({
                "id": str(item.get("id") or item.get("name") or item.get("path") or "artifact"),
                "path": str(item.get("path") or item.get("out_path") or ""),
                "sha256": str(item.get("sha256") or item.get("digest") or ""),
                "kind": str(item.get("kind") or item.get("mime") or "file"),
            })
        else:
            out.append({"id": str(item), "path": str(item), "sha256": "", "kind": "ref"})
    return out


def build_storyboard(
    *,
    task_records: list[dict[str, Any]] | None = None,
    provenance_rows: list[dict[str, Any]] | None = None,
    harmonia_db_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Convert canonical TaskRecords + Harmonia provenance_log rows into scrubbable scenes.

    Every scene strictly exposes: id, index, ts, title, why_plain, rule_id, artifacts, reversible.
    """
    raw_scenes: list[dict[str, Any]] = []

    for rec in list(task_records or []):
        task_id = str(rec.get("id") or rec.get("task_id") or "task")
        task_title = str(rec.get("title") or rec.get("goal") or f"Task {task_id}")
        artifacts = _normalize_artifacts(rec.get("artifacts") or rec.get("outputs"))
        events = list(rec.get("events") or [])
        if events:
            for ev in events:
                seq = ev.get("seq", 0)
                kind = str(ev.get("kind") or "event")
                data = dict(ev.get("data") or {})
                ev_artifacts = _normalize_artifacts(data.get("artifacts")) or artifacts
                reversible = bool(
                    data.get(
                        "reversible",
                        kind not in {"external_publish", "permanent_delete", "irreversible_send"},
                    )
                )
                why_plain = str(
                    data.get("why_plain")
                    or f"Recorded {kind} step for {task_title}."
                )
                raw_scenes.append({
                    "id": f"task:{task_id}:ev:{seq}",
                    "ts": _ms_to_iso(ev.get("at") or rec.get("updated_at") or rec.get("created_at")),
                    "title": f"{task_title} — {kind}",
                    "why_plain": why_plain,
                    "rule_id": str(data.get("rule_id") or f"task.{kind}"),
                    "artifacts": ev_artifacts,
                    "reversible": reversible,
                    "source_kind": "task_record",
                })
        else:
            status = str(rec.get("status") or "recorded")
            reversible = bool(rec.get("reversible", status != "published_external"))
            raw_scenes.append({
                "id": f"task:{task_id}",
                "ts": _ms_to_iso(rec.get("updated_at") or rec.get("created_at")),
                "title": f"{task_title} ({status})",
                "why_plain": str(rec.get("why_plain") or f"Task {task_id} reached status {status}."),
                "rule_id": str(rec.get("rule_id") or f"task.{status}"),
                "artifacts": artifacts,
                "reversible": reversible,
                "source_kind": "task_record",
            })

    all_prov: list[dict[str, Any]] = list(provenance_rows or [])
    if harmonia_db_path is not None:
        all_prov.extend(load_harmonia_provenance_rows(harmonia_db_path))

    for row in all_prov:
        pid = row.get("id", row.get("proposal_id", "prov"))
        action = str(row.get("action") or "decision")
        signals: dict[str, Any] = {}
        raw_sig = row.get("signals_json")
        if isinstance(raw_sig, str) and raw_sig.strip():
            try:
                parsed = json.loads(raw_sig)
                if isinstance(parsed, dict):
                    signals = parsed
            except ValueError:
                signals = {}
        elif isinstance(raw_sig, dict):
            signals = raw_sig

        artifacts = _normalize_artifacts(signals.get("artifacts"))
        override = row.get("override")
        reversible = bool(
            signals.get(
                "reversible",
                action not in {"irreversible_external_commit", "permanent_delete"},
            )
        )
        raw_scenes.append({
            "id": f"prov:{pid}",
            "ts": _ms_to_iso(row.get("ts")),
            "title": f"Harmonia: {action}" + (f" [override:{override}]" if override else ""),
            "why_plain": str(row.get("why_plain") or f"Harmonia logged {action}."),
            "rule_id": str(row.get("rule_id") or "harmonia.default"),
            "artifacts": artifacts,
            "reversible": reversible,
            "source_kind": "harmonia_provenance",
        })

    # Stable chronological order by ts then id
    raw_scenes.sort(key=lambda s: (s["ts"], s["id"]))
    scenes: list[dict[str, Any]] = []
    for idx, scene in enumerate(raw_scenes):
        scenes.append({
            "id": scene["id"],
            "index": idx,
            "ts": scene["ts"],
            "title": scene["title"],
            "why_plain": scene["why_plain"],
            "rule_id": scene["rule_id"],
            "artifacts": scene["artifacts"],
            "reversible": scene["reversible"],
            "source_kind": scene["source_kind"],
        })

    return {
        "schema": "hive.storyboard.v1",
        "scene_count": len(scenes),
        "reversible_count": sum(1 for s in scenes if s["reversible"]),
        "scenes": scenes,
        "provenance": {
            "ts": _utc_now_iso(),
            "tool": "visual_storytelling_engine",
            "data_class": DATA_CLASS_MAX,
            "handsfree_level": HANDSFREE_LEVEL,
            "why_plain": "Projected TaskRecords and Harmonia provenance into scrubbable scenes.",
        },
    }


class StoryScrubber:
    """Interactive scrubbable cursor over a Visual Storytelling Engine storyboard."""

    def __init__(self, storyboard: dict[str, Any]):
        self.storyboard = storyboard
        self.scenes: list[dict[str, Any]] = list(storyboard.get("scenes", []))
        self.cursor: int = 0

    def current(self) -> dict[str, Any] | None:
        if not self.scenes:
            return None
        return self.scenes[self.cursor]

    def seek(self, index: int) -> dict[str, Any]:
        if not self.scenes:
            raise IndexError("storyboard has no scenes")
        if index < 0 or index >= len(self.scenes):
            raise IndexError(f"scene index {index} out of range 0..{len(self.scenes) - 1}")
        self.cursor = int(index)
        return self.scenes[self.cursor]

    def next_scene(self) -> dict[str, Any]:
        if not self.scenes:
            raise IndexError("storyboard has no scenes")
        self.cursor = min(len(self.scenes) - 1, self.cursor + 1)
        return self.scenes[self.cursor]

    def prev_scene(self) -> dict[str, Any]:
        if not self.scenes:
            raise IndexError("storyboard has no scenes")
        self.cursor = max(0, self.cursor - 1)
        return self.scenes[self.cursor]

    def filter_reversible(self) -> list[dict[str, Any]]:
        return [s for s in self.scenes if s["reversible"]]

    def filter_by_rule(self, rule_id: str) -> list[dict[str, Any]]:
        return [s for s in self.scenes if s["rule_id"] == rule_id]


# ---------------------------------------------------------------------------
# 2. HAUNT Session Handoff Persisted JSON State Machine
# ---------------------------------------------------------------------------

def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".haunt_", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


class HauntHandoffSession:
    """Persisted JSON state machine: Prepare -> Ready -> Cross -> Commit -> Recover."""

    def __init__(
        self,
        session_id: str,
        state_path: str | os.PathLike[str],
        workspace_root: str | os.PathLike[str],
        *,
        source_device: str = "workstation",
        target_device: str = "edge-android",
        payload: dict[str, Any] | None = None,
        _state_doc: dict[str, Any] | None = None,
    ):
        self.workspace_root = Path(workspace_root).resolve(strict=True)
        self.state_path = confine_path(state_path, self.workspace_root, must_exist=False)
        if _state_doc is not None:
            self._doc = dict(_state_doc)
        else:
            payload_copy = dict(payload or {})
            self._doc = {
                "schema": "hive.haunt.handoff.v1",
                "session_id": str(session_id),
                "source_device": str(source_device),
                "target_device": str(target_device),
                "state": "Prepare",
                "sequence": 1,
                "payload": payload_copy,
                "payload_sha256": _canonical_digest(payload_copy),
                "last_checkpoint_state": "Prepare",
                "disconnect_count": 0,
                "recovery_count": 0,
                "history": [
                    {
                        "seq": 1,
                        "ts": _utc_now_iso(),
                        "from": None,
                        "to": "Prepare",
                        "note": "session_initialized",
                    }
                ],
            }
            self._persist()

    @property
    def state(self) -> str:
        return str(self._doc["state"])

    @property
    def doc(self) -> dict[str, Any]:
        return json.loads(json.dumps(self._doc))

    def _persist(self) -> None:
        body = {k: v for k, v in self._doc.items() if k != "state_sha256"}
        self._doc["state_sha256"] = _canonical_digest(body)
        _atomic_write_json(self.state_path, self._doc)

    def _transition(self, target_state: str, *, note: str = "", extra: dict[str, Any] | None = None) -> dict[str, Any]:
        if target_state not in HAUNT_STATES:
            raise InvalidHandoffTransitionError(f"Unknown HAUNT state: {target_state!r}")
        current = self.state
        allowed = HAUNT_TRANSITIONS[current]
        if target_state not in allowed:
            raise InvalidHandoffTransitionError(
                f"Illegal HAUNT transition {current!r} -> {target_state!r}; allowed: {sorted(allowed)}"
            )
        seq = int(self._doc["sequence"]) + 1
        if target_state != "Recover":
            self._doc["last_checkpoint_state"] = target_state
        self._doc["state"] = target_state
        self._doc["sequence"] = seq
        if extra:
            self._doc.update(extra)
        self._doc["history"].append({
            "seq": seq,
            "ts": _utc_now_iso(),
            "from": current,
            "to": target_state,
            "note": note,
        })
        self._persist()
        return self.doc

    def mark_ready(self, *, payload_update: dict[str, Any] | None = None) -> dict[str, Any]:
        extra: dict[str, Any] = {}
        if payload_update:
            merged = dict(self._doc["payload"])
            merged.update(payload_update)
            extra["payload"] = merged
            extra["payload_sha256"] = _canonical_digest(merged)
        return self._transition("Ready", note="handoff_ready", extra=extra)

    def cross(self, *, transport: str = "lan_loopback") -> dict[str, Any]:
        return self._transition("Cross", note=f"crossing_via:{transport}", extra={"transport": str(transport)})

    def commit(self, *, ack_payload_sha256: str | None = None) -> dict[str, Any]:
        expected = self._doc["payload_sha256"]
        if ack_payload_sha256 is not None and ack_payload_sha256 != expected:
            raise ValueError(
                f"Commit payload SHA-256 mismatch: expected {expected}, got {ack_payload_sha256}"
            )
        return self._transition("Commit", note="handoff_committed", extra={"committed_at": _utc_now_iso()})

    def recover(self, *, reason: str = "disconnect") -> dict[str, Any]:
        prev = self.state
        return self._transition(
            "Recover",
            note=f"recovering:{reason}",
            extra={
                "recovered_from_state": prev,
                "disconnect_count": int(self._doc.get("disconnect_count", 0)) + 1,
                "recovery_count": int(self._doc.get("recovery_count", 0)) + 1,
                "last_disconnect_reason": str(reason),
            },
        )

    def resume_after_recovery(self, *, resume_state: str = "Ready") -> dict[str, Any]:
        if self.state != "Recover":
            raise InvalidHandoffTransitionError(
                f"resume_after_recovery requires Recover state, currently in {self.state!r}"
            )
        if resume_state not in {"Prepare", "Ready", "Cross"}:
            raise InvalidHandoffTransitionError(f"Cannot resume to {resume_state!r}")
        return self._transition(resume_state, note=f"resumed_to:{resume_state}")

    @classmethod
    def load(
        cls,
        state_path: str | os.PathLike[str],
        workspace_root: str | os.PathLike[str],
    ) -> "HauntHandoffSession":
        """Reload a persisted HAUNT session JSON from disk and verify its integrity hash."""
        confined = confine_path(state_path, workspace_root, must_exist=True)
        raw = json.loads(confined.read_text(encoding="utf-8"))
        saved_sha = raw.get("state_sha256")
        body = {k: v for k, v in raw.items() if k != "state_sha256"}
        computed_sha = _canonical_digest(body)
        if saved_sha != computed_sha:
            raise ValueError(
                f"HAUNT state file integrity check failed: saved {saved_sha} != computed {computed_sha}"
            )
        return cls(
            session_id=raw["session_id"],
            state_path=confined,
            workspace_root=workspace_root,
            source_device=raw.get("source_device", "workstation"),
            target_device=raw.get("target_device", "edge-android"),
            _state_doc=raw,
        )


# ---------------------------------------------------------------------------
# 3. MoE Hardware-Fit Profiler (Strata d5ea713 / Edge0 85b2a03 + M6 Voice)
# ---------------------------------------------------------------------------

def load_hardware_profile(
    profile_path: str | os.PathLike[str] = DEFAULT_HARDWARE_PROFILE,
) -> dict[str, Any]:
    """Read scaffold/config/hardware_profile.json without side effects."""
    path = Path(profile_path).resolve(strict=True)
    return json.loads(path.read_text(encoding="utf-8"))


def profile_moe_fit(
    model_spec: dict[str, Any],
    *,
    hardware_profile_path: str | os.PathLike[str] = DEFAULT_HARDWARE_PROFILE,
    voice_cpu_threads_reserved: int = 2,
    vram_safety_headroom_gib: float = 1.5,
    ram_os_reserve_gib: float = 8.0,
) -> dict[str, Any]:
    """Compute MoE VRAM/RAM placement and engine fit respecting M6 CPU voice reservation.

    `model_spec` fields:
    - name: str
    - total_params_b: float (e.g. 35.0 or 125.0)
    - active_params_b: float (e.g. 3.8)
    - quant_bits: float (e.g. 4.5 for Q4_K_M, 2.5 for IQ2_XS)
    - context_tokens: int (default 32768)
    - is_moe: bool (default True)
    - preferred_engine: Optional[str] ("llama.cpp" | "strata" | "edge0")
    """
    hw = load_hardware_profile(hardware_profile_path)
    ws = hw["workstation"]
    gpu_vram_mib = int(ws["gpu"]["vram_mib"])
    gpu_vram_gib = round(gpu_vram_mib / 1024.0, 2)
    ram_gib = float(ws["system_ram"]["gib"])
    cpu_cores = int(ws["cpu"]["cores"])
    logical_cpus = int(ws["cpu"]["logical_processors"])

    # Charter M6 / §10.7: voice stays on CPU with 0 MiB VRAM and is never evicted.
    voice_policy = dict(vram_swap.VOICE_COMPUTE_POLICY)
    voice_slice = vram_swap.voice_reserved_slice()
    reserved_voice_threads = max(1, min(logical_cpus - 1, int(voice_cpu_threads_reserved)))
    moe_cpu_threads = max(1, logical_cpus - reserved_voice_threads)

    total_b = float(model_spec.get("total_params_b", 35.0))
    active_b = float(model_spec.get("active_params_b", total_b))
    quant_bits = float(model_spec.get("quant_bits", 4.5))
    ctx_tokens = int(model_spec.get("context_tokens", 32768))
    is_moe = bool(model_spec.get("is_moe", active_b < total_b))

    # Weight footprint in GiB: params * (bits / 8) * overhead
    total_weights_gib = round(total_b * (quant_bits / 8.0) * 1.05, 2)
    active_weights_gib = round(active_b * (quant_bits / 8.0) * 1.10, 2)
    # Conservative KV cache estimate (~0.06 GiB per 1K context for GQA models)
    kv_cache_gib = round((ctx_tokens / 1024.0) * 0.06, 2)

    usable_vram_gib = round(max(0.0, gpu_vram_gib - float(vram_safety_headroom_gib)), 2)
    usable_ram_gib = round(max(0.0, ram_gib - float(ram_os_reserve_gib)), 2)

    if total_weights_gib + kv_cache_gib <= usable_vram_gib:
        fit_class = "fits_vram"
        gpu_resident_gib = round(total_weights_gib + kv_cache_gib, 2)
        cpu_offload_gib = 0.0
        recommended_engine = str(model_spec.get("preferred_engine") or "llama.cpp")
        recommended_flags = ["--flash-attn", "--jinja"]
    elif is_moe and (active_weights_gib + kv_cache_gib <= usable_vram_gib) and (
        (total_weights_gib - active_weights_gib) <= usable_ram_gib
    ):
        gpu_resident_gib = round(min(usable_vram_gib, active_weights_gib + kv_cache_gib + 4.0), 2)
        cpu_offload_gib = round(max(0.0, total_weights_gib + kv_cache_gib - gpu_resident_gib), 2)
        if total_b >= 100.0:
            fit_class = "fits_strata_heavy_moe"
            recommended_engine = "strata"
            recommended_flags = ["--port", "8081", "--threads", str(moe_cpu_threads)]
        else:
            fit_class = "fits_hybrid_moe"
            recommended_engine = str(model_spec.get("preferred_engine") or "llama.cpp")
            recommended_flags = [
                "--cpu-moe",
                "--n-cpu-moe",
                str(max(1, int(hw.get("qwen4_goal", {}).get("recommended_n_cpu_moe", 12)))),
                "--threads",
                str(moe_cpu_threads),
                "--flash-attn",
                "--jinja",
            ]
    elif total_weights_gib <= usable_ram_gib + usable_vram_gib:
        fit_class = "fits_ram_streaming"
        gpu_resident_gib = usable_vram_gib
        cpu_offload_gib = round(total_weights_gib - usable_vram_gib, 2)
        recommended_engine = "strata" if total_b >= 80.0 else "edge0"
        recommended_flags = ["--threads", str(moe_cpu_threads)]
    else:
        fit_class = "exceeds_envelope"
        gpu_resident_gib = 0.0
        cpu_offload_gib = 0.0
        recommended_engine = "rejected_oversized"
        recommended_flags = []

    return {
        "model_name": str(model_spec.get("name", "unnamed-model")),
        "is_moe": is_moe,
        "total_params_b": total_b,
        "active_params_b": active_b,
        "quant_bits": quant_bits,
        "context_tokens": ctx_tokens,
        "workstation": {
            "gpu_name": ws["gpu"]["name"],
            "vram_gib": gpu_vram_gib,
            "vram_mib": gpu_vram_mib,
            "usable_vram_gib": usable_vram_gib,
            "system_ram_gib": ram_gib,
            "usable_ram_gib": usable_ram_gib,
            "cpu_cores": cpu_cores,
            "logical_processors": logical_cpus,
        },
        "voice_reservation": {
            "policy": voice_policy,
            "slice": voice_slice,
            "reserved_cpu_threads": reserved_voice_threads,
            "available_moe_cpu_threads": moe_cpu_threads,
            "voice_vram_mib": int(voice_policy["reserved_vram_mib"]),
            "swappable": bool(voice_policy["swappable"]),
        },
        "estimate": {
            "total_weights_gib": total_weights_gib,
            "active_weights_gib": active_weights_gib,
            "kv_cache_gib": kv_cache_gib,
            "gpu_resident_gib": gpu_resident_gib,
            "cpu_offload_gib": cpu_offload_gib,
        },
        "fit_class": fit_class,
        "fits": fit_class != "exceeds_envelope",
        "recommended_engine": recommended_engine,
        "recommended_flags": recommended_flags,
        "backends": {
            "strata": {
                "path": str(STRATA_ROOT),
                "commit": STRATA_COMMIT,
                "present": STRATA_ROOT.is_dir(),
                "port": int(hw["ports"]["strata"]),
                "ram_64gb_gate_satisfied": bool(ws["system_ram"]["strata_64gb_gate_satisfied"]),
            },
            "edge0": {
                "path": str(EDGE0_ROOT),
                "commit": EDGE0_COMMIT,
                "present": EDGE0_ROOT.is_dir(),
            },
        },
        "provenance": {
            "ts": _utc_now_iso(),
            "tool": "moe_hardware_fit_profiler",
            "hardware_profile": str(Path(hardware_profile_path).resolve()),
            "why_plain": (
                f"Profiled {model_spec.get('name', 'model')} against 16 GB VRAM / 64 GB RAM "
                f"while preserving M6 CPU voice compute slice."
            ),
        },
    }


__all__ = [
    "CHARTER_SECTION",
    "DATA_CLASS_MAX",
    "DEFAULT_HARDWARE_PROFILE",
    "EDGE0_COMMIT",
    "EDGE0_ROOT",
    "HANDSFREE_LEVEL",
    "HAUNT_STATES",
    "HAUNT_TRANSITIONS",
    "HauntHandoffSession",
    "InvalidHandoffTransitionError",
    "REGISTRY_ENTRY",
    "STRATA_COMMIT",
    "STRATA_ROOT",
    "StoryScrubber",
    "build_storyboard",
    "load_harmonia_provenance_rows",
    "load_hardware_profile",
    "profile_moe_fit",
]

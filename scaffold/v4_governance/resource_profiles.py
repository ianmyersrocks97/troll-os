"""Thin Work / Create / Play resource profiles over the existing VRAM swap owner (COMP-03 / A14).

Charter §12 invariants:
- HANDSFREE_LEVEL = "H3", DATA_CLASS_MAX = "P2".
- Never implements its own GPU evictor: delegates exclusively to injectable swap/restore callbacks
  defaulting to scaffold.gateway.vram_swap and scaffold.v4_governance.vram_broker.
- Fails closed (refuses to swap) when:
  - voice priority is active (Charter M6),
  - any GPU lane holds the card, or
  - fullscreen state is True OR unknown (e.g. Debian/Linux where foreground_fullscreen() returns None).
- Captures the exact incumbent snapshot before evicting and restores that exact snapshot when
  returning to desk/work OR when an error occurs mid-transition.
- Read-only telemetry consumption (never edits services/telemetry_daemon.py).
"""
from __future__ import annotations

from pathlib import Path
import threading
from typing import Any, Callable

from scaffold.gateway.vram_swap import (
    GpuBusy,
    INCIDENT_CONTEXT,
    INCIDENT_MODEL,
    INCIDENT_PARALLEL,
    LANE_STATES,
    _check_lanes,
    is_voice_priority_active,
    restore_lmstudio,
    tenant_lock,
    unload_llama_swap,
    unload_lmstudio,
)
from scaffold.v4_governance.vram_broker import foreground_fullscreen, sample_device_vram


class EvictionError(RuntimeError):
    """Wraps an eviction failure while recording whether the incumbent was actually unloaded."""

    def __init__(
        self,
        cause: Exception,
        *,
        unloaded_incumbent: bool,
        already_restored: bool = False,
        restore_error: str | None = None,
    ) -> None:
        super().__init__(f"{type(cause).__name__}: {cause}")
        self.cause = cause
        self.unloaded_incumbent = unloaded_incumbent
        self.already_restored = already_restored
        self.restore_error = restore_error

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P2"

VALID_PROFILES = frozenset({"desk", "create", "play"})
_ALIASES = {"work": "desk", "focus": "desk", "desk": "desk", "create": "create", "play": "play"}

PROFILE_SPECS: dict[str, dict[str, Any]] = {
    "desk": {
        "description": "Local AI seats resident; calm UI; normal governor.",
        "needs_eviction": False,
        "reserved_for": "local_ai",
    },
    "create": {
        "description": "Evicts idle local LLM to reserve VRAM for media/3D tools; keeps CPU voice active.",
        "needs_eviction": True,
        "reserved_for": "media_tools",
    },
    "play": {
        "description": "Evicts local LLM and yields GPU/CPU to foreground gaming; apply before opening a game.",
        "needs_eviction": True,
        "reserved_for": "foreground_game",
    },
}


def normalize_profile(name: str) -> str:
    if not isinstance(name, str):
        raise ValueError(f"profile name must be a string, got {type(name).__name__}")
    key = name.strip().lower()
    if key not in _ALIASES:
        raise ValueError(f"unknown profile {name!r}; expected one of {sorted(VALID_PROFILES)} (or alias 'work')")
    return _ALIASES[key]


def _default_snapshot_incumbent() -> dict[str, Any]:
    return {
        "model": INCIDENT_MODEL,
        "model_key": INCIDENT_MODEL,
        "selected_variant": INCIDENT_MODEL + "@mxfp4",
        "context_length": INCIDENT_CONTEXT,
        "parallel": INCIDENT_PARALLEL,
    }


def _default_evict() -> dict[str, Any]:
    with tenant_lock():
        _check_lanes()
        try:
            had = unload_lmstudio() is not False
        except GpuBusy:
            raise
        except Exception as exc:  # noqa: BLE001
            raise EvictionError(exc, unloaded_incumbent=False) from exc
        try:
            unload_llama_swap()
        except Exception as exc:  # noqa: BLE001
            restore_error: str | None = None
            already_restored = False
            if had:
                try:
                    restore_lmstudio(
                        model=INCIDENT_MODEL,
                        context_length=INCIDENT_CONTEXT,
                        parallel=INCIDENT_PARALLEL,
                    )
                    already_restored = True
                except Exception as r_exc:  # noqa: BLE001
                    restore_error = f"{type(r_exc).__name__}: {r_exc}"
            raise EvictionError(
                exc,
                unloaded_incumbent=had,
                already_restored=already_restored,
                restore_error=restore_error,
            ) from exc
        incumbent = (
            {
                "model": INCIDENT_MODEL,
                "model_key": INCIDENT_MODEL,
                "selected_variant": INCIDENT_MODEL + "@mxfp4",
                "context_length": INCIDENT_CONTEXT,
                "parallel": INCIDENT_PARALLEL,
            }
            if had
            else None
        )
        return {"had_incumbent": had, "incumbent": incumbent}


def _lmstudio_ps() -> list[dict[str, Any]]:
    import json
    from scaffold.gateway import vram_swap

    try:
        rows = json.loads(vram_swap._run_lms("ps", "--json"))
    except ValueError as exc:
        raise GpuBusy("LM Studio inventory is unavailable") from exc
    if not isinstance(rows, list):
        raise GpuBusy("LM Studio inventory is invalid")
    return rows


def _default_restore(snapshot: dict[str, Any]) -> Any:
    with tenant_lock():
        _check_lanes()
        rows = _lmstudio_ps()
        if len(rows) == 1 and isinstance(rows[0], dict):
            row = rows[0]
            if (
                row.get("identifier") == snapshot["model"]
                and row.get("modelKey") == snapshot.get("model_key", snapshot["model"])
                and row.get("selectedVariant") == snapshot.get("selected_variant", snapshot["model"] + "@mxfp4")
                and row.get("contextLength") == snapshot["context_length"]
                and row.get("parallel") == snapshot["parallel"]
                and row.get("ttlMs") is None
                and row.get("engineConfigFileEnabled") is False
            ):
                return "already_loaded"
            raise GpuBusy("LM Studio already holds a different tenant; refusing duplicate load")
        if rows:
            raise GpuBusy("LM Studio already holds multiple tenants; refusing duplicate load")
        return restore_lmstudio(
            model=snapshot["model"],
            context_length=snapshot["context_length"],
            parallel=snapshot["parallel"],
        )


def _default_held_lanes() -> list[str]:
    try:
        from scaffold.gateway import big_model

        data = Path(big_model.declaration()[0]["data_path"])
        return [name for name in LANE_STATES if (data / name).exists()]
    except Exception:  # noqa: BLE001 - fail closed when lane state cannot be probed
        return ["lane_probe_error"]


class ResourceProfileController:
    """Thin coordinator for desk(work)/create/play profiles delegating to existing swap owners."""

    def __init__(
        self,
        *,
        voice_active_fn: Callable[[], bool] = is_voice_priority_active,
        held_lanes_fn: Callable[[], list[str]] = _default_held_lanes,
        fullscreen_state_fn: Callable[[], bool | str | None] = foreground_fullscreen,
        snapshot_incumbent_fn: Callable[[], dict[str, Any] | None] = _default_snapshot_incumbent,
        evict_fn: Callable[[], Any] = _default_evict,
        restore_fn: Callable[[dict[str, Any]], Any] = _default_restore,
        telemetry_reader_fn: Callable[[], dict[str, Any] | None] = sample_device_vram,
    ) -> None:
        self._voice_active = voice_active_fn
        self._held_lanes = held_lanes_fn
        self._fullscreen_state = fullscreen_state_fn
        self._snapshot_incumbent = snapshot_incumbent_fn
        self._evict = evict_fn
        self._restore = restore_fn
        self._telemetry_reader = telemetry_reader_fn
        self._lock = threading.Lock()
        self._current = "desk"
        self._saved_incumbent: dict[str, Any] | None = None

    @property
    def current_profile(self) -> str:
        with self._lock:
            return self._current

    def status(self) -> dict[str, Any]:
        telemetry = None
        try:
            telemetry = self._telemetry_reader()
        except Exception:  # noqa: BLE001 - read-only status never fails on unavailable probe
            telemetry = None
        with self._lock:
            return {
                "profile": self._current,
                "spec": dict(PROFILE_SPECS[self._current]),
                "has_saved_incumbent": self._saved_incumbent is not None,
                "voice_priority_active": bool(self._voice_active()),
                "telemetry": telemetry,
                "available_profiles": sorted(VALID_PROFILES),
            }

    def switch(self, target: str) -> dict[str, Any]:
        """Switch to desk (alias work/focus), create, or play. Fails closed on M6/lane/fullscreen."""
        goal = normalize_profile(target)
        with self._lock:
            if goal == self._current:
                return {
                    "ok": True,
                    "changed": False,
                    "profile": self._current,
                    "previous_profile": self._current,
                    "reason": "already_active",
                }

            # M6: voice has priority over every profile swap (fail closed on unknown/error).
            try:
                voice_val = self._voice_active()
            except Exception:  # noqa: BLE001
                voice_val = None
            if voice_val is not False:
                return {
                    "ok": False,
                    "changed": False,
                    "profile": self._current,
                    "requested_profile": goal,
                    "reason": "voice_priority_active" if voice_val is True else "voice_priority_unknown",
                    "guidance": "Wait until voice finishes before switching resource profiles.",
                }

            # Refuse if another lane currently owns the GPU (fail closed on unknown/error).
            try:
                raw_lanes = self._held_lanes()
            except Exception:  # noqa: BLE001
                raw_lanes = None
            if not isinstance(raw_lanes, (list, tuple, set, frozenset)):
                return {
                    "ok": False,
                    "changed": False,
                    "profile": self._current,
                    "requested_profile": goal,
                    "reason": "gpu_lane_held",
                    "held_lanes": ["lane_probe_unknown"],
                    "guidance": "Finish or release active GPU lanes before switching profiles.",
                }
            lanes = list(raw_lanes)
            if lanes:
                return {
                    "ok": False,
                    "changed": False,
                    "profile": self._current,
                    "requested_profile": goal,
                    "reason": "gpu_lane_held",
                    "held_lanes": lanes,
                    "guidance": "Finish or release active GPU lanes before switching profiles.",
                }

            # Fullscreen True or unknown (None / "unknown", e.g. Debian) or error -> refuse swaps fail-closed.
            try:
                fs = self._fullscreen_state()
            except Exception:  # noqa: BLE001
                fs = None
            if fs is not False:
                return {
                    "ok": False,
                    "changed": False,
                    "profile": self._current,
                    "requested_profile": goal,
                    "reason": "fullscreen_active_or_unknown",
                    "fullscreen_state": True if fs is True else "unknown",
                    "guidance": "Apply Play mode before opening a fullscreen app (or on a host supporting fullscreen checks).",
                }

            prev = self._current

            # Leaving desk/work -> evict after capturing exact incumbent snapshot.
            if PROFILE_SPECS[goal]["needs_eviction"] and not PROFILE_SPECS[prev]["needs_eviction"]:
                snapshot = self._snapshot_incumbent()
                try:
                    evict_result = self._evict()
                except GpuBusy as exc:
                    return {
                        "ok": False,
                        "changed": False,
                        "profile": prev,
                        "requested_profile": goal,
                        "reason": "gpu_lane_held",
                        "detail": str(exc),
                        "restored_on_error": False,
                        "restore_error": None,
                    }
                except EvictionError as exc:
                    restore_error = exc.restore_error
                    restored_here = False
                    if exc.unloaded_incumbent and not exc.already_restored and snapshot is not None:
                        try:
                            self._restore(dict(snapshot))
                            restored_here = True
                        except Exception as r_exc:  # noqa: BLE001
                            restore_error = f"{type(r_exc).__name__}: {r_exc}"
                    restored_on_error = bool(
                        exc.unloaded_incumbent
                        and restore_error is None
                        and (exc.already_restored or restored_here)
                    )
                    return {
                        "ok": False,
                        "changed": False,
                        "profile": prev,
                        "requested_profile": goal,
                        "reason": f"evict_failed:{type(exc.cause).__name__}",
                        "restored_on_error": restored_on_error,
                        "restore_error": restore_error,
                    }
                except Exception as exc:  # noqa: BLE001 - restore only if incumbent was unloaded
                    unloaded = getattr(exc, "unloaded_incumbent", False) is True
                    restore_error = None
                    if unloaded and snapshot is not None:
                        try:
                            self._restore(dict(snapshot))
                        except Exception as r_exc:  # noqa: BLE001
                            restore_error = f"{type(r_exc).__name__}: {r_exc}"
                    return {
                        "ok": False,
                        "changed": False,
                        "profile": prev,
                        "requested_profile": goal,
                        "reason": f"evict_failed:{type(exc).__name__}",
                        "restored_on_error": bool(unloaded and snapshot is not None and restore_error is None),
                        "restore_error": restore_error,
                    }
                if isinstance(evict_result, dict):
                    had_incumbent = bool(evict_result.get("had_incumbent", False))
                    actual_snap = evict_result["incumbent"] if "incumbent" in evict_result else snapshot
                else:
                    had_incumbent = bool(evict_result)
                    actual_snap = snapshot
                self._saved_incumbent = (
                    dict(actual_snap) if (had_incumbent and actual_snap is not None) else None
                )
                self._current = goal
                return {
                    "ok": True,
                    "changed": True,
                    "profile": goal,
                    "previous_profile": prev,
                    "reason": "switched_evicted",
                    "evict_result": evict_result,
                    "incumbent_saved": self._saved_incumbent is not None,
                }

            # Moving between evicted profiles (create <-> play) keeps the saved incumbent intact.
            if PROFILE_SPECS[goal]["needs_eviction"] and PROFILE_SPECS[prev]["needs_eviction"]:
                self._current = goal
                return {
                    "ok": True,
                    "changed": True,
                    "profile": goal,
                    "previous_profile": prev,
                    "reason": "switched_reserved",
                    "incumbent_saved": self._saved_incumbent is not None,
                }

            # Returning to desk/work -> restore the exact saved incumbent (only if one was evicted).
            saved = self._saved_incumbent
            restored = False
            if saved is not None:
                try:
                    self._restore(dict(saved))
                    restored = True
                except GpuBusy as exc:
                    return {
                        "ok": False,
                        "changed": False,
                        "profile": prev,
                        "requested_profile": goal,
                        "reason": "gpu_lane_held",
                        "detail": str(exc),
                        "guidance": "GPU lease or lane busy; kept current profile state.",
                    }
                except Exception as exc:  # noqa: BLE001
                    return {
                        "ok": False,
                        "changed": False,
                        "profile": prev,
                        "requested_profile": goal,
                        "reason": f"restore_failed:{type(exc).__name__}",
                        "guidance": "Could not restore the prior local model; kept current profile state.",
                    }
            self._saved_incumbent = None
            self._current = goal
            return {
                "ok": True,
                "changed": True,
                "profile": goal,
                "previous_profile": prev,
                "reason": "switched_restored",
                "incumbent_restored": restored,
            }

"""Pure node capability scoring, hysteresis visual modes, deterministic duty advice, and offload routing.

Charter §12 annotations:
- HANDSFREE_LEVEL = "H0" (pure calculation module; no UI or actuation)
- DATA_CLASS_MAX = "P1" (device telemetry metadata only; no sockets, no files, no GPU probes)
- Coordinator-advisory only: never grants permissions, never performs network discovery or consensus.
- Physical multi-device, phone, and wearable hardware remain NOT_RUN (hardware_tested = False).

Vocabulary aligned with live HexGenieOS:
- Duties ("BRAIN", "BODY", "FACE") do not collide with device_mesh.VALID_DEVICE_ROLES.
- Visual modes ("headless", "full", "compact", "poses", "still") map 1:1 onto C6 DeviceProfile.motion.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Mapping, Sequence

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"
HARDWARE_TESTED = False
HARDWARE_NOTE = "software scoring verified; physical multi-device/wearable hardware NOT_RUN"

LOW_BATTERY_PCT = 30.0
MIN_BRAIN_GPU_VRAM_GB = 4.0
VALID_DUTIES = ("BRAIN", "BODY", "FACE")
VALID_VISUAL_MODES = ("headless", "full", "compact", "poses", "still")
VALID_STILL_PROFILES = ("code_driven_ui", "minimal_glyph")
VALID_REPORT_ROLES = ("local_host", "worker_node", "phone_companion", "tv_client")
COMPUTE_ELIGIBLE_ROLES = frozenset({"local_host", "worker_node"})
FULL_FACE_REPLACEMENT_ROLES = frozenset({"local_host", "worker_node", "tv_client"})
DISALLOWED_OFFLOAD_DATA_CLASSES = frozenset({"P0", "speech", "sensor", "private", "secret"})
ALLOWED_OVERRIDE_KEYS = frozenset({"BRAIN", "BODY", "HEADLESS_BRAIN"})

W_GPU = 0.45
W_CPU = 0.25
W_MEM = 0.30
W_THERMAL = 0.25
W_BATTERY = 0.35

_MAX_VRAM_GB = 2048.0
_MAX_RAM_GB = 16384.0
_MAX_CPU_CORES = 4096
_MAX_DISK_FREE_GB = 1_000_000.0
_MAX_BANDWIDTH_BPS = 1e13
_MAX_RTT_S = 3600.0

_EST_VRAM_SCALE_GB = 12.0
_EST_CPU_SCALE_CORES = 16.0
_EST_RAM_SCALE_GB = 32.0

_TIER_ORDER = {"still": 0, "poses": 1, "compact": 2, "full": 3}

REPORT_ALLOWED_KEYS = frozenset(
    {
        "device_id",
        "device_role",
        "vram_gb",
        "ram_gb",
        "cpu_cores",
        "disk_free_gb",
        "has_screen",
        "is_mobile",
        "is_wearable",
        "battery_pct",
        "gpu_norm",
        "cpu_norm",
        "mem_headroom_norm",
        "thermal_penalty",
        "measured_compute_score",
        "bandwidth_bps",
        "rtt_s",
    }
)


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _check_finite_float(
    value: Any,
    name: str,
    *,
    lo: float = 0.0,
    hi: float | None = None,
    allow_none: bool = False,
) -> float | None:
    if value is None:
        if allow_none:
            return None
        raise ValueError(f"{name} must not be None")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number (got {type(value).__name__})")
    try:
        fval = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} overflows float") from exc
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be finite (got {value!r})")
    if fval < lo:
        raise ValueError(f"{name} must be >= {lo} (got {fval})")
    if hi is not None and fval > hi:
        raise ValueError(f"{name} must be <= {hi} (got {fval})")
    return fval


def _check_int(value: Any, name: str, *, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer (got {type(value).__name__})")
    if value < lo or value > hi:
        raise ValueError(f"{name} must be in [{lo}, {hi}] (got {value})")
    return value


def _check_bool(value: Any, name: str) -> bool:
    if type(value) is not bool:
        raise ValueError(f"{name} must be a boolean (got {type(value).__name__})")
    return value


def _check_nonempty_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def validate_report_payload(payload: Any) -> dict[str, Any]:
    """Validate and normalize a raw telemetry report dict (rejects unknown keys, bools, NaN/Inf, out-of-range)."""
    if not isinstance(payload, dict):
        raise ValueError("report payload must be a dict")
    if any(not isinstance(k, str) for k in payload.keys()):
        raise ValueError("report keys must be strings")
    extra = sorted(k for k in payload.keys() if k not in REPORT_ALLOWED_KEYS)
    if extra:
        raise ValueError(f"unsupported report keys: {extra}")

    normalized: dict[str, Any] = {}
    if "device_id" in payload and payload["device_id"] is not None:
        normalized["device_id"] = _check_nonempty_str(payload["device_id"], "device_id")
    if "device_role" in payload and payload["device_role"] is not None:
        role = _check_nonempty_str(payload["device_role"], "device_role")
        if role not in VALID_REPORT_ROLES:
            raise ValueError(f"invalid device_role {role!r}; expected one of {VALID_REPORT_ROLES}")
        normalized["device_role"] = role

    normalized["vram_gb"] = _check_finite_float(
        payload.get("vram_gb"), "vram_gb", lo=0.0, hi=_MAX_VRAM_GB
    )
    normalized["ram_gb"] = _check_finite_float(
        payload.get("ram_gb"), "ram_gb", lo=0.0, hi=_MAX_RAM_GB
    )
    normalized["cpu_cores"] = _check_int(
        payload.get("cpu_cores"), "cpu_cores", lo=1, hi=_MAX_CPU_CORES
    )
    normalized["disk_free_gb"] = _check_finite_float(
        payload.get("disk_free_gb"), "disk_free_gb", lo=0.0, hi=_MAX_DISK_FREE_GB
    )
    normalized["has_screen"] = _check_bool(payload.get("has_screen"), "has_screen")
    normalized["is_mobile"] = _check_bool(payload.get("is_mobile"), "is_mobile")
    normalized["is_wearable"] = _check_bool(payload.get("is_wearable", False), "is_wearable")

    normalized["battery_pct"] = _check_finite_float(
        payload.get("battery_pct"), "battery_pct", lo=0.0, hi=100.0, allow_none=True
    )
    for norm_key in ("gpu_norm", "cpu_norm", "mem_headroom_norm", "measured_compute_score"):
        normalized[norm_key] = _check_finite_float(
            payload.get(norm_key), norm_key, lo=0.0, hi=1.0, allow_none=True
        )
    normalized["thermal_penalty"] = _check_finite_float(
        payload.get("thermal_penalty", 0.0), "thermal_penalty", lo=0.0, hi=1.0
    )
    normalized["bandwidth_bps"] = _check_finite_float(
        payload.get("bandwidth_bps"), "bandwidth_bps", lo=0.0, hi=_MAX_BANDWIDTH_BPS, allow_none=True
    )
    normalized["rtt_s"] = _check_finite_float(
        payload.get("rtt_s"), "rtt_s", lo=0.0, hi=_MAX_RTT_S, allow_none=True
    )
    return normalized


@dataclass(frozen=True)
class HysteresisConfig:
    """Provisional deadband and dwell thresholds pending real multi-device calibration."""

    full_min: float = 0.75
    compact_min: float = 0.45
    poses_min: float = 0.20
    deadband: float = 0.05
    dwell_s: float = 30.0

    def __post_init__(self) -> None:
        full_min = _check_finite_float(self.full_min, "full_min", lo=0.0, hi=1.0)
        compact_min = _check_finite_float(self.compact_min, "compact_min", lo=0.0, hi=1.0)
        poses_min = _check_finite_float(self.poses_min, "poses_min", lo=0.0, hi=1.0)
        _check_finite_float(self.deadband, "deadband", lo=0.0, hi=0.25)
        _check_finite_float(self.dwell_s, "dwell_s", lo=0.0, hi=3600.0)
        if not (poses_min < compact_min < full_min):  # type: ignore[operator]
            raise ValueError("hysteresis cutoffs must satisfy poses_min < compact_min < full_min")


@dataclass(frozen=True)
class NodeReport:
    device_id: str
    device_role: str
    vram_gb: float
    ram_gb: float
    cpu_cores: int
    disk_free_gb: float
    has_screen: bool
    is_mobile: bool
    is_wearable: bool = False
    battery_pct: float | None = None
    gpu_norm: float | None = None
    cpu_norm: float | None = None
    mem_headroom_norm: float | None = None
    thermal_penalty: float = 0.0
    measured_compute_score: float | None = None
    bandwidth_bps: float | None = None
    rtt_s: float | None = None
    fresh: bool = True
    paired: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "device_id", _check_nonempty_str(self.device_id, "device_id"))
        role = _check_nonempty_str(self.device_role, "device_role")
        if role not in VALID_REPORT_ROLES:
            raise ValueError(f"invalid device_role {role!r}; expected one of {VALID_REPORT_ROLES}")
        object.__setattr__(self, "device_role", role)
        object.__setattr__(self, "vram_gb", _check_finite_float(self.vram_gb, "vram_gb", lo=0.0, hi=_MAX_VRAM_GB))
        object.__setattr__(self, "ram_gb", _check_finite_float(self.ram_gb, "ram_gb", lo=0.0, hi=_MAX_RAM_GB))
        object.__setattr__(self, "cpu_cores", _check_int(self.cpu_cores, "cpu_cores", lo=1, hi=_MAX_CPU_CORES))
        object.__setattr__(
            self, "disk_free_gb", _check_finite_float(self.disk_free_gb, "disk_free_gb", lo=0.0, hi=_MAX_DISK_FREE_GB)
        )
        object.__setattr__(self, "has_screen", _check_bool(self.has_screen, "has_screen"))
        object.__setattr__(self, "is_mobile", _check_bool(self.is_mobile, "is_mobile"))
        object.__setattr__(self, "is_wearable", _check_bool(self.is_wearable, "is_wearable"))
        object.__setattr__(
            self, "battery_pct", _check_finite_float(self.battery_pct, "battery_pct", lo=0.0, hi=100.0, allow_none=True)
        )
        for norm_key in ("gpu_norm", "cpu_norm", "mem_headroom_norm", "measured_compute_score"):
            object.__setattr__(
                self, norm_key, _check_finite_float(getattr(self, norm_key), norm_key, lo=0.0, hi=1.0, allow_none=True)
            )
        object.__setattr__(
            self, "thermal_penalty", _check_finite_float(self.thermal_penalty, "thermal_penalty", lo=0.0, hi=1.0)
        )
        object.__setattr__(
            self,
            "bandwidth_bps",
            _check_finite_float(self.bandwidth_bps, "bandwidth_bps", lo=0.0, hi=_MAX_BANDWIDTH_BPS, allow_none=True),
        )
        object.__setattr__(
            self, "rtt_s", _check_finite_float(self.rtt_s, "rtt_s", lo=0.0, hi=_MAX_RTT_S, allow_none=True)
        )
        object.__setattr__(self, "fresh", _check_bool(self.fresh, "fresh"))
        object.__setattr__(self, "paired", _check_bool(self.paired, "paired"))


@dataclass(frozen=True)
class VisualModeState:
    mode: str
    still_profile: str | None = None
    pending_mode: str | None = None
    pending_since_s: float | None = None

    def __post_init__(self) -> None:
        if self.mode not in VALID_VISUAL_MODES:
            raise ValueError(f"invalid visual mode {self.mode!r}")
        if self.still_profile is not None and self.still_profile not in VALID_STILL_PROFILES:
            raise ValueError(f"invalid still_profile {self.still_profile!r}")
        if self.pending_mode is not None and self.pending_mode not in VALID_VISUAL_MODES:
            raise ValueError(f"invalid pending_mode {self.pending_mode!r}")
        if self.pending_since_s is not None:
            _check_finite_float(self.pending_since_s, "pending_since_s", lo=0.0)


@dataclass(frozen=True)
class DutyAdvice:
    device_id: str
    duties: tuple[str, ...]
    visual_mode: str
    still_profile: str | None
    render_score: float | None
    render_score_source: str
    compute_score: float | None
    compute_score_source: str
    fresh: bool
    paired: bool
    provenance: str

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["duties"] = list(self.duties)
        return out


def battery_penalty(battery_pct: float | None) -> float:
    """Penalty in [0.0, 1.0]. None means mains power (0.0); 0.0% returns full 1.0 penalty."""
    pct = _check_finite_float(battery_pct, "battery_pct", lo=0.0, hi=100.0, allow_none=True)
    if pct is None or pct >= LOW_BATTERY_PCT:
        return 0.0
    return round(_clamp((LOW_BATTERY_PCT - pct) / LOW_BATTERY_PCT, 0.0, 1.0), 6)


def compute_render_score(node: NodeReport) -> tuple[float | None, str]:
    """Return (score, source) for rendering capability. Headless nodes return (None, 'headless')."""
    if not node.has_screen:
        return None, "headless"
    if node.gpu_norm is not None and node.cpu_norm is not None and node.mem_headroom_norm is not None:
        g, c, m = node.gpu_norm, node.cpu_norm, node.mem_headroom_norm
        source = "measured"
    else:
        g = _clamp(node.vram_gb / _EST_VRAM_SCALE_GB, 0.0, 1.0)
        c = _clamp(node.cpu_cores / _EST_CPU_SCALE_CORES, 0.0, 1.0)
        m = _clamp(node.ram_gb / _EST_RAM_SCALE_GB, 0.0, 1.0)
        source = "estimated"
    raw = (
        W_GPU * g
        + W_CPU * c
        + W_MEM * m
        - W_THERMAL * node.thermal_penalty
        - W_BATTERY * battery_penalty(node.battery_pct)
    )
    return round(_clamp(raw, 0.0, 1.0), 6), source


def compute_inference_score(node: NodeReport) -> tuple[float | None, str]:
    """Return measured inference score only; never fabricate LLM throughput from graphics metrics."""
    if node.measured_compute_score is not None:
        return round(node.measured_compute_score, 6), "measured"
    return None, "unmeasured"


def _raw_tier(score: float, cfg: HysteresisConfig) -> str:
    if score >= cfg.full_min:
        return "full"
    if score >= cfg.compact_min:
        return "compact"
    if score >= cfg.poses_min:
        return "poses"
    return "still"


def _hysteresis_target(current_mode: str, score: float, cfg: HysteresisConfig) -> str:
    # Dropping down requires crossing cutoff - deadband; rising up requires crossing cutoff.
    cur_idx = _TIER_ORDER[current_mode]
    raw_mode = _raw_tier(score, cfg)
    raw_idx = _TIER_ORDER[raw_mode]
    if raw_idx >= cur_idx:
        return raw_mode

    # Check step-down thresholds with deadband applied below each boundary.
    if cur_idx >= 3 and score >= cfg.full_min - cfg.deadband:
        return "full"
    if cur_idx >= 2 and score >= cfg.compact_min - cfg.deadband:
        return "compact"
    if cur_idx >= 1 and score >= cfg.poses_min - cfg.deadband:
        return "poses"
    return "still"


def _still_profile_for(node: NodeReport) -> str:
    if node.battery_pct is not None and node.battery_pct < LOW_BATTERY_PCT:
        return "minimal_glyph"
    return "code_driven_ui"


def select_visual_mode(
    node: NodeReport,
    *,
    prev_state: VisualModeState | None = None,
    now_s: float = 0.0,
    config: HysteresisConfig = HysteresisConfig(),
    force_headless: bool = False,
) -> VisualModeState:
    """Select C6-aligned visual mode with symmetric down-band deadband and dwell timer."""
    now = _check_finite_float(now_s, "now_s", lo=0.0)
    assert now is not None

    if force_headless or not node.has_screen:
        return VisualModeState(mode="headless")

    if node.is_wearable:
        # Critical low-battery degradation on wearables takes effect immediately without dwell delay.
        return VisualModeState(mode="still", still_profile=_still_profile_for(node))

    score, _ = compute_render_score(node)
    assert score is not None
    raw_target = _raw_tier(score, config)

    if prev_state is None or prev_state.mode == "headless":
        return VisualModeState(
            mode=raw_target,
            still_profile=_still_profile_for(node) if raw_target == "still" else None,
        )

    desired = _hysteresis_target(prev_state.mode, score, config)
    if desired == prev_state.mode:
        return VisualModeState(
            mode=prev_state.mode,
            still_profile=_still_profile_for(node) if prev_state.mode == "still" else None,
            pending_mode=None,
            pending_since_s=None,
        )

    if prev_state.pending_mode == desired and prev_state.pending_since_s is not None:
        started = prev_state.pending_since_s if now >= prev_state.pending_since_s else now
        if (now - started) >= config.dwell_s:
            return VisualModeState(
                mode=desired,
                still_profile=_still_profile_for(node) if desired == "still" else None,
                pending_mode=None,
                pending_since_s=None,
            )
        return VisualModeState(
            mode=prev_state.mode,
            still_profile=_still_profile_for(node) if prev_state.mode == "still" else None,
            pending_mode=desired,
            pending_since_s=started,
        )

    return VisualModeState(
        mode=prev_state.mode,
        still_profile=_still_profile_for(node) if prev_state.mode == "still" else None,
        pending_mode=desired,
        pending_since_s=now,
    )


def _is_compute_eligible(node: NodeReport) -> bool:
    return (
        node.paired
        and node.fresh
        and not node.is_mobile
        and not node.is_wearable
        and node.device_role in COMPUTE_ELIGIBLE_ROLES
    )


def _brain_sort_key(node: NodeReport) -> tuple[Any, ...]:
    has_vram = 1 if node.vram_gb >= MIN_BRAIN_GPU_VRAM_GB else 0
    effective_vram = node.vram_gb if has_vram else 0.0
    measured = node.measured_compute_score if node.measured_compute_score is not None else -1.0
    return (-has_vram, -measured, -effective_vram, -node.ram_gb, -node.cpu_cores, node.device_id)


def _body_sort_key(node: NodeReport) -> tuple[Any, ...]:
    score = node.disk_free_gb * 0.5 + node.ram_gb * 3.0 + node.cpu_cores * 2.0
    return (-score, node.device_id)


def advise_mesh_duties(
    nodes: Sequence[NodeReport],
    *,
    owner_overrides: Mapping[str, str] | None = None,
    prev_visual_states: Mapping[str, VisualModeState] | None = None,
    now_s: float = 0.0,
    config: HysteresisConfig = HysteresisConfig(),
    allow_remote_brain_body: bool = True,
) -> dict[str, Any]:
    """Compute deterministic, coordinator-advisory BRAIN/BODY/FACE duties (order-independent)."""
    now = _check_finite_float(now_s, "now_s", lo=0.0)
    assert now is not None

    overrides: dict[str, str] = {}
    if owner_overrides is not None:
        if not isinstance(owner_overrides, Mapping):
            raise ValueError("owner_overrides must be a mapping")
        if any(not isinstance(k, str) for k in owner_overrides.keys()):
            raise ValueError("owner_overrides keys must be strings")
        extra = sorted(k for k in owner_overrides.keys() if k not in ALLOWED_OVERRIDE_KEYS)
        if extra:
            raise ValueError(f"unsupported owner_overrides keys: {extra}")
        for k, v in owner_overrides.items():
            overrides[k] = _check_nonempty_str(v, f"owner_overrides[{k!r}]")

    by_id: dict[str, NodeReport] = {}
    for node in nodes:
        if node.device_id in by_id:
            raise ValueError(f"duplicate device_id in mesh duty advisory: {node.device_id!r}")
        by_id[node.device_id] = node

    eligible = sorted((n for n in by_id.values() if _is_compute_eligible(n)), key=lambda n: n.device_id)

    advisory_note: str | None = None
    brain_id: str | None = None
    body_id: str | None = None
    if allow_remote_brain_body:
        if eligible:
            req_brain = overrides.get("BRAIN")
            if req_brain is not None and req_brain in {n.device_id for n in eligible}:
                brain_id = req_brain
            else:
                brain_id = min(eligible, key=_brain_sort_key).device_id

        if eligible:
            eligible_ids = {n.device_id for n in eligible}
            req_body = overrides.get("BODY")
            if req_body is not None and req_body in eligible_ids:
                body_id = req_body
            else:
                other_body = [n for n in eligible if n.device_id != brain_id]
                pool = other_body if other_body else eligible
                body_id = min(pool, key=_body_sort_key).device_id
    else:
        advisory_note = "local_report absent; BRAIN/BODY duties withheld so local PC keeps authority"

    # A non-mobile BRAIN may only go headless if explicitly overridden OR another fresh paired
    # non-mobile, non-wearable, healthy-battery node above poses_min can carry FACE.
    other_full_faces = [
        n
        for n in by_id.values()
        if n.paired
        and n.fresh
        and n.has_screen
        and not n.is_mobile
        and not n.is_wearable
        and n.device_role in FULL_FACE_REPLACEMENT_ROLES
        and (n.battery_pct is None or n.battery_pct >= LOW_BATTERY_PCT)
        and (compute_render_score(n)[0] or 0.0) >= config.poses_min
        and n.device_id != brain_id
    ]
    brain_can_go_headless = False
    if brain_id is not None:
        brain_node = by_id[brain_id]
        if (
            not brain_node.is_mobile
            and not brain_node.is_wearable
            and brain_node.device_role in COMPUTE_ELIGIBLE_ROLES
        ):
            if overrides.get("HEADLESS_BRAIN") == brain_id or len(other_full_faces) > 0:
                brain_can_go_headless = True

    assignments: dict[str, dict[str, Any]] = {}
    visual_states: dict[str, VisualModeState] = {}

    for dev_id in sorted(by_id.keys()):
        node = by_id[dev_id]
        duties: list[str] = []
        if dev_id == brain_id:
            duties.append("BRAIN")
        if dev_id == body_id:
            duties.append("BODY")

        force_headless = (dev_id == brain_id and brain_can_go_headless)
        if node.paired and node.fresh and node.has_screen and not force_headless:
            duties.append("FACE")

        prev = prev_visual_states.get(dev_id) if prev_visual_states is not None else None
        vstate = select_visual_mode(
            node,
            prev_state=prev,
            now_s=now,
            config=config,
            force_headless=force_headless or not node.has_screen,
        )
        visual_states[dev_id] = vstate

        r_score, r_src = compute_render_score(node)
        c_score, c_src = compute_inference_score(node)
        if node.device_role == "local_host":
            provenance = "local-host"
        elif node.paired:
            provenance = "paired-device"
        else:
            provenance = "unpaired-device"

        advice = DutyAdvice(
            device_id=dev_id,
            duties=tuple(duties),
            visual_mode=vstate.mode,
            still_profile=vstate.still_profile,
            render_score=r_score,
            render_score_source=r_src,
            compute_score=c_score,
            compute_score_source=c_src,
            fresh=node.fresh,
            paired=node.paired,
            provenance=provenance,
        )
        assignments[dev_id] = advice.to_dict()

    out: dict[str, Any] = {
        "authority": "coordinator_advisory",
        "hardware_tested": HARDWARE_TESTED,
        "hardware_note": HARDWARE_NOTE,
        "brain_device_id": brain_id,
        "body_device_id": body_id,
        "assignments": assignments,
        "visual_states": visual_states,
    }
    if advisory_note is not None:
        out["advisory_note"] = advisory_note
    return out


def _nonneg_finite_or_none(value: Any) -> float | None:
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        fval = float(value)
    except OverflowError:
        return None
    if not math.isfinite(fval) or fval < 0.0:
        return None
    return fval


def is_offload_data_class_allowed(
    data_class: Any,
    *,
    allow_p1_offload: bool = False,
) -> tuple[bool, str]:
    """Evaluate Charter §5.1 offload eligibility.

    Binding Charter §5.1 polarity:
      - P0 (and untagged / empty / non-string): most private — strictly local (NEVER offloaded).
      - P1 (personal work content): local by default; remote only with explicit owner opt-in.
      - P2 (public / non-personal): eligible for offload when faster.
    """
    if not isinstance(data_class, str) or not data_class.strip():
        return (False, "disallowed_data_class:untagged_p0")
    dc = data_class.strip()
    dc_lower = dc.lower()
    if dc in DISALLOWED_OFFLOAD_DATA_CLASSES or dc_lower in {"p0", "speech", "sensor", "private", "secret"}:
        return (False, f"disallowed_data_class:{dc_lower}")
    if dc_lower == "p1":
        if allow_p1_offload is True:
            return (True, "p1_opt_in_allowed")
        return (False, "p1_offload_not_allowed")
    if dc_lower == "p2":
        return (True, "p2_public_allowed")
    return (False, f"disallowed_data_class:{dc_lower}")


def should_offload_task(
    *,
    data_class: str,
    bytes_up: int,
    bytes_down: int,
    bits_per_s: float | None,
    rtt_s: float | None,
    setup_s: float | None,
    queue_remote_s: float | None,
    load_remote_s: float | None,
    run_remote_s: float | None,
    queue_local_s: float | None,
    load_local_s: float | None,
    run_local_s: float | None,
    margin_s: float = 0.05,
    allow_p1_offload: bool = False,
) -> dict[str, Any]:
    """Unit-safe offload decision in seconds and bytes with Charter §5.1 data-class gating.

    P0 (and untagged / empty / non-string) is strictly local and never offloaded.
    P1 is local by default unless ``allow_p1_offload=True``. P2 (public) is eligible.

    Offload iff data_class permits, bits_per_s > 0, all timing/size terms are known finite
    non-negative values, and:
        setup_s + rtt_s + 8*(bytes_up + bytes_down)/bits_per_s
        + queue_remote_s + load_remote_s + run_remote_s + margin_s
        < queue_local_s + load_local_s + run_local_s
    """
    base: dict[str, Any] = {
        "offload": False,
        "reason": "",
        "transfer_s": None,
        "t_remote_s": None,
        "t_local_s": None,
        "margin_s": None,
        "saved_s": None,
    }
    allowed, dc_reason = is_offload_data_class_allowed(data_class, allow_p1_offload=allow_p1_offload)
    if not allowed:
        return {**base, "reason": dc_reason}

    if (
        isinstance(bytes_up, bool)
        or not isinstance(bytes_up, int)
        or bytes_up < 0
        or isinstance(bytes_down, bool)
        or not isinstance(bytes_down, int)
        or bytes_down < 0
    ):
        return {**base, "reason": "unknown_or_invalid_term"}

    terms = (
        _nonneg_finite_or_none(bits_per_s),
        _nonneg_finite_or_none(rtt_s),
        _nonneg_finite_or_none(setup_s),
        _nonneg_finite_or_none(queue_remote_s),
        _nonneg_finite_or_none(load_remote_s),
        _nonneg_finite_or_none(run_remote_s),
        _nonneg_finite_or_none(queue_local_s),
        _nonneg_finite_or_none(load_local_s),
        _nonneg_finite_or_none(run_local_s),
        _nonneg_finite_or_none(margin_s),
    )
    if any(t is None for t in terms):
        return {**base, "reason": "unknown_or_invalid_term"}

    (
        bw,
        rtt,
        setup,
        q_rem,
        l_rem,
        r_rem,
        q_loc,
        l_loc,
        r_loc,
        margin,
    ) = terms  # type: ignore[misc]
    if bw <= 0.0:
        return {**base, "reason": "zero_bandwidth"}

    try:
        transfer_s = 8.0 * float(bytes_up + bytes_down) / bw
    except OverflowError:
        return {**base, "reason": "unknown_or_invalid_term"}
    if not math.isfinite(transfer_s):
        return {**base, "reason": "unknown_or_invalid_term"}
    t_remote_s = setup + rtt + transfer_s + q_rem + l_rem + r_rem
    t_local_s = q_loc + l_loc + r_loc
    saved_s = t_local_s - t_remote_s
    if not (
        math.isfinite(t_remote_s)
        and math.isfinite(t_local_s)
        and math.isfinite(saved_s)
        and math.isfinite(t_remote_s + margin)
    ):
        return {**base, "reason": "unknown_or_invalid_term"}
    offload = (t_remote_s + margin) < t_local_s
    return {
        "offload": offload,
        "reason": "offload_faster" if offload else "stay_local",
        "transfer_s": transfer_s,
        "t_remote_s": t_remote_s,
        "t_local_s": t_local_s,
        "margin_s": margin,
        "saved_s": saved_s,
    }


def choose_preferred_worker(
    candidates: Sequence[Mapping[str, Any]],
    *,
    data_class: str,
    bytes_up: int,
    bytes_down: int,
    queue_local_s: float | None,
    load_local_s: float | None,
    run_local_s: float | None,
    margin_s: float = 0.05,
    allow_p1_offload: bool = False,
) -> dict[str, Any]:
    """Select fastest eligible non-mobile worker for offload, or None ('stay_local')."""
    allowed, dc_reason = is_offload_data_class_allowed(data_class, allow_p1_offload=allow_p1_offload)
    if not allowed:
        return {
            "preferred_worker_id": None,
            "reason": dc_reason,
            "decision": None,
            "evaluated": [],
        }

    evaluated: list[dict[str, Any]] = []
    winners: list[tuple[float, str, dict[str, Any]]] = []

    for cand in candidates:
        wid = cand.get("worker_id")
        if not isinstance(wid, str) or not wid.strip():
            continue
        wid_clean = wid.strip()
        if (
            cand.get("paired") is False
            or cand.get("fresh") is False
            or cand.get("is_mobile") is True
            or cand.get("is_wearable") is True
            or cand.get("device_role") in ("phone_companion", "tv_client")
        ):
            evaluated.append({"worker_id": wid_clean, "offload": False, "reason": "worker_ineligible"})
            continue

        decision = should_offload_task(
            data_class=data_class,
            bytes_up=bytes_up,
            bytes_down=bytes_down,
            bits_per_s=cand.get("bits_per_s"),
            rtt_s=cand.get("rtt_s"),
            setup_s=cand.get("setup_s"),
            queue_remote_s=cand.get("queue_remote_s"),
            load_remote_s=cand.get("load_remote_s"),
            run_remote_s=cand.get("run_remote_s"),
            queue_local_s=queue_local_s,
            load_local_s=load_local_s,
            run_local_s=run_local_s,
            margin_s=margin_s,
            allow_p1_offload=allow_p1_offload,
        )
        evaluated.append({"worker_id": wid_clean, **decision})
        if decision["offload"] and decision["t_remote_s"] is not None:
            winners.append((float(decision["t_remote_s"]), wid_clean, decision))

    if not winners:
        return {
            "preferred_worker_id": None,
            "reason": "stay_local",
            "decision": None,
            "evaluated": sorted(evaluated, key=lambda item: item["worker_id"]),
        }

    winners.sort(key=lambda item: (item[0], item[1]))
    _, best_id, best_decision = winners[0]
    return {
        "preferred_worker_id": best_id,
        "reason": "offload_faster",
        "decision": best_decision,
        "evaluated": sorted(evaluated, key=lambda item: item["worker_id"]),
    }


__all__ = [
    "ALLOWED_OVERRIDE_KEYS",
    "COMPUTE_ELIGIBLE_ROLES",
    "DATA_CLASS_MAX",
    "DISALLOWED_OFFLOAD_DATA_CLASSES",
    "DutyAdvice",
    "HANDSFREE_LEVEL",
    "HARDWARE_NOTE",
    "HARDWARE_TESTED",
    "HysteresisConfig",
    "LOW_BATTERY_PCT",
    "MIN_BRAIN_GPU_VRAM_GB",
    "NodeReport",
    "REPORT_ALLOWED_KEYS",
    "VALID_DUTIES",
    "VALID_REPORT_ROLES",
    "VALID_STILL_PROFILES",
    "VALID_VISUAL_MODES",
    "VisualModeState",
    "W_BATTERY",
    "W_CPU",
    "W_GPU",
    "W_MEM",
    "W_THERMAL",
    "advise_mesh_duties",
    "battery_penalty",
    "choose_preferred_worker",
    "compute_inference_score",
    "compute_render_score",
    "is_offload_data_class_allowed",
    "select_visual_mode",
    "should_offload_task",
    "validate_report_payload",
]

"""Opt-In Spatial Head-Pose Bridge (#26 UniFace) & Procedural Companion Animator (#32 Neko).

P0 & Charter invariants:
- Strictly opt-in (`tracking_opted_in=True` required); processes only numeric Euler pose
  tuples (`yaw_deg`, `pitch_deg`, `roll_deg`) in RAM with zero camera frame persistence.
- Maps head orientation cleanly to Sandbox desk focus sectors (`DESK_CATALOG`) and selects
  procedural companion micro-animations (`idle_breathe`, `curious_tilt`, `working_nod`,
  `sleep_curl`, `stop_freeze`) with instant freeze when `STOP` is latched.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from scaffold.coordinator.desk_live_feed import DESK_CATALOG

HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P0"

# Ordered Sandbox desk ring sectors from left (-60 deg) to right (+60 deg)
_YAW_DESK_SECTORS: tuple[tuple[float, float, str], ...] = (
    (-90.0, -36.0, "bookshelf_nook"),
    (-36.0, -12.0, "light_table"),
    (-12.0, 12.0, "craft_workbench"),
    (12.0, 36.0, "media_console"),
    (36.0, 90.0, "wall_board"),
)


@dataclass(frozen=True)
class HeadPoseFrame:
    yaw_deg: float
    pitch_deg: float
    roll_deg: float
    confidence: float = 1.0


def clamp_pose(frame: HeadPoseFrame) -> HeadPoseFrame:
    """Validate finite numeric head pose and clamp angles to safe ergonomic bounds."""
    vals = (frame.yaw_deg, frame.pitch_deg, frame.roll_deg, frame.confidence)
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vals):
        raise ValueError("pose frame angles and confidence must be finite numbers")
    return HeadPoseFrame(
        yaw_deg=max(-90.0, min(90.0, float(frame.yaw_deg))),
        pitch_deg=max(-60.0, min(60.0, float(frame.pitch_deg))),
        roll_deg=max(-45.0, min(45.0, float(frame.roll_deg))),
        confidence=max(0.0, min(1.0, float(frame.confidence))),
    )


def map_pose_to_desk_focus(
    frame: HeadPoseFrame,
    *,
    tracking_opted_in: bool,
    stopped: bool = False,
) -> dict[str, Any]:
    """Map an opt-in head-pose frame to its Sandbox desk sector (never persists frames)."""
    if stopped:
        return {"ok": False, "desk_id": None, "reason": "STOP is latched", "frozen": True}
    if not tracking_opted_in:
        return {"ok": False, "desk_id": None, "reason": "P0 opt-in head tracking is disabled", "frozen": False}
    clean = clamp_pose(frame)
    if clean.confidence < 0.5:
        return {"ok": False, "desk_id": None, "reason": "low pose confidence", "pose": asdict(clean)}

    selected = "omni_terminal"
    for lo, hi, desk_id in _YAW_DESK_SECTORS:
        if lo <= clean.yaw_deg <= hi:
            selected = desk_id
            break
    if clean.pitch_deg < -28.0:
        selected = "ledger_desk"
    elif clean.pitch_deg > 30.0:
        selected = "archive_vault"

    meta = DESK_CATALOG[selected]
    return {
        "ok": True,
        "desk_id": selected,
        "desk_label": meta["label"],
        "seat": meta["seat"],
        "pose": asdict(clean),
        "ephemeral_ram_only": True,
    }


def select_companion_animation(
    *,
    activity_state: str,
    idle_seconds: float = 0.0,
    head_roll_deg: float = 0.0,
    stopped: bool = False,
) -> dict[str, Any]:
    """Procedural Neko-style companion animation selector (60 FPS lightweight state machine)."""
    if stopped:
        return {"clip": "stop_freeze", "blend_ms": 0, "loop": False, "priority": 100}

    state = str(activity_state or "idle").strip().lower()
    if state in ("building", "working", "planning"):
        return {"clip": "working_nod", "blend_ms": 180, "loop": True, "priority": 50}
    if state in ("clarifying", "listening", "question"):
        tilt = "curious_tilt_left" if head_roll_deg < -8.0 else ("curious_tilt_right" if head_roll_deg > 8.0 else "curious_tilt")
        return {"clip": tilt, "blend_ms": 150, "loop": True, "priority": 60}
    if state == "celebrate":
        return {"clip": "happy_hop", "blend_ms": 120, "loop": False, "priority": 70}
    if idle_seconds >= 300.0:
        return {"clip": "sleep_curl", "blend_ms": 600, "loop": True, "priority": 20}
    return {"clip": "idle_breathe", "blend_ms": 250, "loop": True, "priority": 10}

"""Focus 17 Lane 1: stateless gesture detection and rep counting for recorded landmark files (the F17 motion gate).

Charter enforcement (§12):
- 3A / §3.6 (Mic and camera rules): input is hand and pose LANDMARKS only, never pixels. Any key other than `t` and
  `hands` / `pose` in a frame is refused. Pose slots 0-10 are zeroed on entry by `coerce_pose`. There is no emotion,
  mood, identity, age or face inference of any kind, and no landmark or model library is imported.
- 3B (Graceful degradation): pure functions, no network, no file, no model. `model_calls` is always 0.
- 5B / M4: a detected gesture is reported as `{"gesture", "t"}` and nothing more. This module never routes it into
  Harmonia: no approval, no override, no provenance row, no Membrane. Gesture approval stays NOT_RUN.
- M7 / X51: counts only, in calm wording, with nothing that pulls the user back.
- No state: nothing here outlives one call. Every transient state belongs to `f17_http.F17Gates`.
- §12: HANDSFREE_LEVEL and DATA_CLASS_MAX are re-exported from gestures_and_audit through `motion_status`.
"""
from __future__ import annotations

from typing import Any, Callable, Sequence

from .gestures_and_audit import (
    DATA_CLASS_MAX, GESTURES, HANDSFREE_LEVEL, MOVEMENTS, GestureRouter, MovementSession, coerce_pose,
)

GESTURE_TIER_MAX = 1
MAX_GESTURE_FRAMES = 600
MAX_POSE_FRAMES = 1800
MAX_HANDS = 2
MAX_ASPECT = 10.0
MIN_ASPECT = 0.1
FAST_SAM_3D_BODY_PINNED_COMMIT = "d72aa36"
FAST_SAM_3D_BODY_BLOCK_REASONS = (
    "SAM 3D Body weights licence not cleared",
    "checkpoints are pickle files loaded with weights_only=False; only safetensors are admissible",
    "Ultralytics detector excluded by image licensing policy",
    "checkpoints auto-download on first run; offline-first forbids it",
)


class CameraKilledError(Exception):
    """The gate closed (kill, STOP, profile switch, guest change or camera off) while a request was being analysed."""


# ---------------------------------------------------------------- wire parsing (messages never carry a value)
def _num(v: Any, lo: float, hi: float) -> float:
    if type(v) not in (int, float):  # bool, str, None and containers are all refused
        raise ValueError("coordinate must be a number")
    try:
        f = float(v)
    except OverflowError:
        raise ValueError("coordinate out of range") from None
    if not lo <= f <= hi:  # NaN fails both comparisons; so does inf
        raise ValueError("coordinate out of range")
    return f


def _frames(frames: Any, limit: int, minimum: int) -> Sequence[Any]:
    if type(frames) not in (list, tuple):
        raise ValueError("frames must be a list")
    if len(frames) > limit:
        raise ValueError(f"at most {limit} frames per request")
    if len(frames) < minimum:
        raise ValueError("at least one frame is required")
    return frames


def _frame_time(fr: Any, key: str, prev: float) -> float:
    if type(fr) is not dict or set(fr) != {"t", key}:
        raise ValueError(f"each frame must have exactly t and {key}")
    t = _num(fr["t"], 0.0, 86400.0)
    if not t > prev:
        raise ValueError("frame times must strictly increase")
    return t


def _point(p: Any, n: int) -> Sequence[Any]:
    if type(p) not in (list, tuple) or len(p) != n:
        raise ValueError(f"each point must have exactly {n} numbers")
    return p


def parse_hand_frames(frames: Any) -> list[tuple[float, list[list[tuple[float, float, float]]]]]:
    """Strict wire check of `[{"t", "hands"}]`; returns plain tuples. ValueError on anything off."""
    out: list[tuple[float, list[list[tuple[float, float, float]]]]] = []
    prev = float("-inf")
    for fr in _frames(frames, MAX_GESTURE_FRAMES, 0):
        prev = t = _frame_time(fr, "hands", prev)
        hands = fr["hands"]
        if type(hands) not in (list, tuple) or len(hands) > MAX_HANDS:
            raise ValueError(f"hands must be a list of at most {MAX_HANDS} hands")
        parsed: list[list[tuple[float, float, float]]] = []
        for hand in hands:
            if type(hand) not in (list, tuple) or len(hand) != 21:
                raise ValueError("each hand must have exactly 21 points")
            pts = []
            for p in hand:
                _point(p, 3)
                pts.append((_num(p[0], -0.03, 1.03), _num(p[1], -0.03, 1.03), _num(p[2], -1.0, 1.0)))
            parsed.append(pts)
        out.append((t, parsed))
    return out


def parse_pose_frames(frames: Any) -> list[tuple[float, list[tuple[float, float, float]]]]:
    """Strict wire check of `[{"t", "pose"}]`; `coerce_pose` zeroes slots 0-10 and 27+. ValueError on anything off."""
    out: list[tuple[float, list[tuple[float, float, float]]]] = []
    prev = float("-inf")
    for fr in _frames(frames, MAX_POSE_FRAMES, 1):
        prev = t = _frame_time(fr, "pose", prev)
        pose = fr["pose"]
        if type(pose) not in (list, tuple) or len(pose) != 33:
            raise ValueError("pose must have exactly 33 points")
        raw = []
        for p in pose:
            _point(p, 3)
            raw.append((_num(p[0], -0.5, 1.5), _num(p[1], -0.5, 1.5), _num(p[2], 0.0, 1.0)))
        out.append((t, coerce_pose(raw)))
    return out


def check_aspect(aspect: Any) -> float:
    return _num(aspect, MIN_ASPECT, MAX_ASPECT)


def check_mode(mode: Any) -> str:
    if type(mode) is not str or mode not in MOVEMENTS:
        raise ValueError("mode must be one of " + ", ".join(sorted(MOVEMENTS)))
    return mode


# ---------------------------------------------------------------- analysis
def detect_gestures(frames: Any, *, aspect: float = 1.0, still_current: Callable[[], bool]) -> dict[str, Any]:
    """Held hand shapes and swipes found in one recorded file. Detection only: nothing is routed anywhere."""
    aspect = check_aspect(aspect)
    parsed = parse_hand_frames(frames)  # everything is checked before the first frame is analysed

    class _DetectOnly(GestureRouter):
        def _route(self, gesture: str, t: float) -> dict[str, Any]:  # no override, approval, provenance or Membrane
            return {"gesture": gesture, "t": t}

    router = _DetectOnly(None)
    found: list[dict[str, Any]] = []
    for t, hands in parsed:
        if not still_current():
            raise CameraKilledError("motion analysis was closed during the request")
        found.extend(router.update(hands, t, aspect))
    return {"ok": True, "gestures": found, "frames_seen": len(parsed), "model_calls": 0, "retained_frames": 0}


def count_reps(mode: str, frames: Any, *, still_current: Callable[[], bool]) -> dict[str, Any]:
    """Repetitions in one recorded pose file, from a fresh MovementSession that is dropped on return."""
    mode = check_mode(mode)
    parsed = parse_pose_frames(frames)
    session = MovementSession(mode)
    for t, pose in parsed:
        if not still_current():
            raise CameraKilledError("motion analysis was closed during the request")
        session.update(pose, t)
    return {"ok": True, "mode": mode, "count": session.count, "events": [{"n": e["n"], "t": e["t"]} for e in session.events],
            "frames_seen": len(parsed), "message": session.message, "model_calls": 0, "retained_frames": 0}


# ---------------------------------------------------------------- status
def fast_sam_3d_body_status() -> dict[str, Any]:
    """Constant. The external checkout is never opened, listed or imported."""
    return {"available": False, "code_license": "MIT", "pinned_commit": FAST_SAM_3D_BODY_PINNED_COMMIT,
            "weights_license_cleared": False, "status": "NOT_RUN", "block_reasons": list(FAST_SAM_3D_BODY_BLOCK_REASONS)}


def motion_status(analysis_open: bool) -> dict[str, Any]:
    return {"ok": True, "tool": "f17_motion", "gestures": list(GESTURES), "gesture_tier_max": GESTURE_TIER_MAX,
            "face_inference": False,
            "camera": {"backend": None, "live_capture": "NOT_RUN", "ram_only": True, "frames_on_disk": 0, "kill_switch": "B15",
                       "analysis_open": analysis_open is True},
            "rep_modes": sorted(MOVEMENTS), "fast_sam_3d_body": fast_sam_3d_body_status(), "paid_usd": 0.0,
            "handsfree_level": HANDSFREE_LEVEL, "data_class_max": DATA_CLASS_MAX, "gesture_approval": "NOT_RUN"}

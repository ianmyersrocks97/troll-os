"""Charter Step H10 + Ranks 11/12/14/15: gesture channel, movement counting, and the 14-loop hands-free audit.

Charter enforcement (§12 annotations):
- 3A / §3.6 (Mic and camera rules): input is pose and hand LANDMARKS only. Never pixels, never audio. Face
  landmarks (indices 0-10) are discarded on entry and lower-leg landmarks (27+) are ignored, as in the coach-app
  engine. There is NO emotion, mood, identity, age or face inference anywhere in this module.
- 5B (Immediate recalibration): five hand gestures route straight into Harmonia overrides, with actor="user":
  pause (flat stop) -> `stop`; cancel (open palm held) -> deny the pending approval, else `not_now`;
  next (swipe right) -> `later`; why (two fingers up) -> `why`; confirm (thumbs-up or pinch) -> approve a T1
  action. Confirm can NEVER satisfy a T2 read-back, and T3 is never approvable (M1, §3.4).
- M4 (Stop): the pause gesture latches Stop with no model in the path.
- 3B (Graceful degradation): audit and gestures run with the network socket layer blocked.
- M7: counts are corrections-friendly: a manual correction is appended to a ledger, history is never rewritten,
  and no streaks, XP or loss framing exist.
- Port notes: ported from the owner's D:/Repos/coach-app (READ ONLY): exercise-gestures.mjs (handShape,
  GestureConfirmation hold logic), gesture-controls.mjs, hand-gesture.mjs, exercise-library.mjs and
  movement-engine.mjs / movement-rules.mjs (calibration, jitter gates, repetition state machine). The task named
  `arcade/one-euro.mjs`, which does not exist in that repo; the One-Euro filter below follows Casiez et al. (2012).
- Core-loop numbering follows Charter section 1.2 (the task text called it 3.5; section 3.5 is "Feedback without a screen").
- §12: HANDSFREE_LEVEL and DATA_CLASS_MAX below; smoke tests in test_harmonia_channels.py.
"""
from __future__ import annotations

import math
import socket
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

from scaffold import hive_root
from scaffold.harmonia.membrane import Membrane

from . import log_provenance, spoken

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "harmonia_channels.gestures_and_audit",
    "charter_subsections": ["3A", "3B", "4B", "5B", "M1", "M4", "M7"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "timely",
    "risk_tier": 1,
}

GESTURES = ("confirm", "cancel", "pause", "next", "why")
FACE_INDICES = range(0, 11)  # discarded on entry: no facial inference of any kind
MAX_FRAME_GAP = 0.75  # seconds; ported from movement-engine.mjs
GRACE = 0.25  # a dropout this short is ignored instead of resetting the rep state machine


# =========================================================================== One-Euro filter
class OneEuroFilter:
    """Casiez, Roussel and Vogel (2012). Low lag when moving fast, strong smoothing when still."""

    def __init__(self, min_cutoff: float = 1.5, beta: float = 2.0, d_cutoff: float = 1.0):
        if min_cutoff <= 0 or d_cutoff <= 0 or beta < 0:
            raise ValueError("min_cutoff and d_cutoff must be > 0 and beta >= 0")
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.reset()

    def reset(self) -> None:
        self._t: float | None = None
        self._x: float | None = None
        self._dx = 0.0

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x: float, t: float) -> float:
        if not math.isfinite(x) or not math.isfinite(t):
            raise ValueError("One-Euro input must be finite")
        if self._t is None or self._x is None:
            self._t, self._x = t, x
            return x
        dt = t - self._t
        if dt <= 0:  # duplicate or out-of-order timestamp: hold the last output
            return self._x
        raw_dx = (x - self._x) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        self._dx = a_d * raw_dx + (1 - a_d) * self._dx
        cutoff = self.min_cutoff + self.beta * abs(self._dx)
        a = self._alpha(cutoff, dt)
        self._x = a * x + (1 - a) * self._x
        self._t = t
        return self._x


class LandmarkSmoother:
    """One OneEuroFilter per landmark axis."""

    def __init__(self, **kw: float):
        self._kw, self._f = kw, {}

    def reset(self) -> None:
        self._f.clear()

    def smooth(self, i: int, x: float, y: float, t: float) -> tuple[float, float]:
        fx, fy = self._f.setdefault(i, (OneEuroFilter(**self._kw), OneEuroFilter(**self._kw)))
        return fx(x, t), fy(y, t)


# =========================================================================== pose, calibration, rep counting
def coerce_pose(raw: Sequence[Any]) -> list[tuple[float, float, float]]:
    """33 (x, y, visibility) tuples. Face (0-10) and lower-leg (27+) landmarks are zeroed out on entry."""
    out: list[tuple[float, float, float]] = []
    for i, p in enumerate(list(raw)[:33]):
        if i in FACE_INDICES or i > 26:
            out.append((0.0, 0.0, 0.0))
            continue
        if isinstance(p, Mapping):
            x, y, v = p.get("x"), p.get("y"), p.get("visibility", 0.0)
        else:
            x, y, v = p[0], p[1], (p[2] if len(p) > 2 else 1.0)
        ok = all(isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n) for n in (x, y, v))
        out.append((float(x), float(y), float(v)) if ok else (0.0, 0.0, 0.0))
    out += [(0.0, 0.0, 0.0)] * (33 - len(out))
    return out


def joint_angle(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
    u, v = (a[0] - b[0], a[1] - b[1]), (c[0] - b[0], c[1] - b[1])
    d = math.hypot(*u) * math.hypot(*v)
    if d < 1e-8:
        return math.nan
    return math.degrees(math.acos(max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / d))))


SIDES = {"left": {"s": 11, "e": 13, "w": 15, "h": 23}, "right": {"s": 12, "e": 14, "w": 16, "h": 24}}
MOVEMENTS: dict[str, dict[str, Any]] = {  # recipes ported from exercise-library.mjs / movement-rules.mjs
    "squat": {"kind": "reps", "need": ("s", "h"), "min_cycle": 0.18, "dwell": 0.10, "travel": 0.25},
    "pushup": {"kind": "reps", "need": ("s", "e", "w", "h"), "min_cycle": 0.18, "dwell": 0.10},
    "curl": {"kind": "reps", "need": ("s", "e", "w"), "min_cycle": 0.50, "dwell": 0.10},
}
VISIBLE = 0.45


class MovementSession:
    """Rep counter over pose-landmark streams. Counting, not form grading."""

    def __init__(self, mode: str = "squat", *, aspect: float = 1.0, smoother: LandmarkSmoother | None = None):
        if mode not in MOVEMENTS:
            raise ValueError(f"unknown movement {mode!r}; expected one of {sorted(MOVEMENTS)}")
        self.mode, self.cfg, self.aspect = mode, MOVEMENTS[mode], aspect
        self.smoother = smoother or LandmarkSmoother()
        self.auto_count = 0
        self.events: list[dict[str, Any]] = []        # append-only: every automatic rep
        self.corrections: list[dict[str, Any]] = []   # append-only: every manual correction
        self.base: dict[str, float] | None = None
        self.side: str | None = None
        self._hard_reset()
        self.last_rep = -math.inf
        self.last_t: float | None = None
        self.miss_start: float | None = None

    # ---- count + manual correction (history is never rewritten)
    @property
    def adjustment(self) -> int:
        return sum(c["delta"] for c in self.corrections)

    @property
    def count(self) -> int:
        return max(0, self.auto_count + self.adjustment)

    def adjust_count(self, delta: int, reason: str = "manual correction", t: float | None = None) -> int:
        if isinstance(delta, bool) or not isinstance(delta, int) or delta == 0 or abs(delta) > 100:
            raise ValueError("a correction must be a non-zero integer between -100 and 100")
        before = self.count
        self.corrections.append({"t": t if t is not None else self.last_t, "delta": delta, "reason": reason[:120], "from": before,
                                 "to": max(0, before + delta)})
        return self.count

    def set_count(self, n: int, reason: str = "manual correction") -> int:
        if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= 10_000:
            raise ValueError("count must be an integer 0..10000")
        return self.adjust_count(n - self.count, reason) if n != self.count else self.count

    # ---- internals ported from movement-engine.mjs
    def _hard_reset(self) -> None:
        self.phase, self.phase_since, self.down_at = "ready", None, 0.0
        self.calibration: list[dict[str, float]] = []
        self.ema: dict[str, float] = {}
        self.tracking = False
        self.message = ""
        self.smoother.reset()

    def _lose(self, message: str) -> dict[str, Any]:
        self._hard_reset()
        self.message = message
        return self.snapshot()

    def _ema(self, key: str, value: float, dt: float) -> float:
        a = 1 - math.exp(-max(dt, 0.01) / 0.085)
        old = self.ema.get(key)
        self.ema[key] = value if old is None else old + (value - old) * a
        return self.ema[key]

    def _calibrate(self, sample: dict[str, float], ready: bool, t: float) -> bool:
        if not ready:
            self.calibration = []
            return False
        self.calibration = [c for c in self.calibration + [{"t": t, **sample}] if t - c["t"] <= 1.1]
        if len(self.calibration) < 3 or t - self.calibration[0]["t"] < 0.7:
            return False
        key = "hipY" if "hipY" in sample else "angle"
        vals = [c[key] for c in self.calibration]
        if max(vals) - min(vals) > (12.0 if key == "angle" else 0.025):  # a moving start is not a baseline
            return False
        self.base = {k: sorted(c[k] for c in self.calibration)[len(self.calibration) // 2] for k in sample}
        self.calibration = []
        self.phase, self.phase_since = "top", None
        return True

    def _repetition(self, down: bool, up: bool, t: float) -> None:
        cfg = self.cfg
        if self.phase == "ready":
            if up:
                self.phase, self.phase_since = "top", None
        elif self.phase == "top":
            if down:
                self.phase_since = t if self.phase_since is None else self.phase_since
                if t - self.phase_since >= cfg["dwell"]:
                    self.phase, self.phase_since, self.down_at = "bottom", None, t
            else:
                self.phase_since = None
        elif self.phase == "bottom":
            if up:
                self.phase_since = t if self.phase_since is None else self.phase_since
                if t - self.phase_since >= 0.10 and t - self.down_at >= cfg["min_cycle"] and t - self.last_rep >= 0.45:
                    self.auto_count += 1
                    self.last_rep = t
                    self.events.append({"n": self.auto_count, "t": t})
                    self.phase, self.phase_since = "top", None
            else:
                self.phase_since = None

    def _pick_side(self, p: list[tuple[float, float, float]]) -> str | None:
        ok = [name for name, ids in SIDES.items() if all(p[ids[k]][2] >= VISIBLE for k in self.cfg["need"])]
        if not ok:
            return None
        if self.side in ok:
            return self.side
        best = max(ok, key=lambda n: min(p[SIDES[n][k]][2] for k in self.cfg["need"]))
        if best != self.side:
            self.side, self.base, self.calibration = best, None, []
            self.phase, self.phase_since = "ready", None
        return best

    def snapshot(self) -> dict[str, Any]:
        return {"mode": self.mode, "count": self.count, "auto_count": self.auto_count, "adjustment": self.adjustment, "phase": self.phase,
                "tracking": self.tracking, "calibrated": self.base is not None, "message": self.message, "side": self.side}

    # ---- main entry
    def update(self, raw_pose: Sequence[Any], t: float) -> dict[str, Any]:
        if not math.isfinite(t):
            raise ValueError("timestamp must be finite")
        if self.last_t is not None and t <= self.last_t:
            return self.snapshot()  # duplicate / out-of-order frame
        if self.last_t is not None and t - self.last_t > MAX_FRAME_GAP and self.miss_start is None:
            self._hard_reset()  # a real interruption, not a slow stream
        pose = coerce_pose(raw_pose)
        side = self._pick_side(pose)
        if side is None:
            if self.miss_start is None:
                self.miss_start = t
            if t - self.miss_start > GRACE:
                self.last_t = t
                return self._lose("Counting paused: keep the needed joints in view.")
            return self.snapshot()
        self.miss_start = None
        dt = 0.033 if self.last_t is None else t - self.last_t
        self.last_t = t
        ids = SIDES[side]
        pts = {k: self.smoother.smooth(i, pose[i][0] * self.aspect, pose[i][1], t) for k, i in ids.items() if pose[i][2] >= VISIBLE}
        self.tracking = True
        if self.mode == "squat":
            torso = math.hypot(pts["s"][0] - pts["h"][0], pts["s"][1] - pts["h"][1])
            if torso < 0.035 or (pts["h"][1] - pts["s"][1]) / torso < 0.55:
                return self._lose("Stand side-on or front-on with shoulders and hips visible.")
            hip_y = self._ema("hipY", pts["h"][1], dt)
            if self.base is None:
                self._calibrate({"hipY": hip_y, "torso": torso}, True, t)
                self.message = "Hold the starting position briefly."
                return self.snapshot()
            travel = self._ema("travel", (hip_y - self.base["hipY"]) / self.base["torso"], dt)
            self._repetition(travel >= self.cfg["travel"], travel <= 0.09, t)
        else:
            bend = joint_angle(pts["s"], pts["e"], pts["w"])
            if not math.isfinite(bend):
                return self._lose("Keep your arm visible.")
            if self.mode == "pushup":
                torso = math.hypot(pts["s"][0] - pts["h"][0], pts["s"][1] - pts["h"][1])
                if torso < 0.035 or abs(pts["s"][0] - pts["h"][0]) / torso < 0.5 or pts["w"][1] < pts["s"][1] + 0.12 * torso:
                    return self._lose("Place the camera beside you so it can see your push-up position.")
                up, down = bend > 150, bend < 112
            else:  # curl: upper arm hangs, elbow below the shoulder
                arm = math.hypot(pts["s"][0] - pts["e"][0], pts["s"][1] - pts["e"][1])
                if arm < 0.04 or pts["e"][1] < pts["s"][1] + 0.3 * arm:
                    return self._lose("Let your upper arm hang by your side.")
                up, down = bend > 150, bend < 65
            angle = self._ema("angle", bend, dt)
            if self.base is None:
                self._calibrate({"angle": angle}, up, t)
                self.message = "Hold the starting position briefly."
                return self.snapshot()
            self._repetition(down, up, t)
        self.message = "Complete the full return to count." if self.phase == "bottom" else "Move with control."
        return self.snapshot()


# =========================================================================== hand gestures
HOLD_S = {"confirm": 0.6, "cancel": 0.8, "pause": 0.5, "why": 0.5}
DROPOUT_S = 0.2       # label flicker shorter than this does not reset a hold
RELEASE_S = 0.3       # hand must be gone/changed this long before the same gesture can fire again
COOLDOWN_S = 1.0
STABLE_MOVE = 0.05    # palm may drift this far (aspect-corrected units) during a static hold
SWIPE_WINDOW_S, SWIPE_MIN_DX, SWIPE_MIN_SPEED = 0.6, 0.22, 0.35


def _hand_points(raw: Sequence[Any]) -> list[tuple[float, float]] | None:
    if raw is None or len(raw) != 21:
        return None
    pts = []
    for p in raw:
        x, y = (p.get("x"), p.get("y")) if isinstance(p, Mapping) else (p[0], p[1])
        if not all(isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n) for n in (x, y)):
            return None
        if not -0.03 <= x <= 1.03 or not -0.03 <= y <= 1.03:
            return None
        pts.append((float(x), float(y)))
    return pts


def hand_shape(raw: Sequence[Any], aspect: float = 1.0) -> dict[str, Any] | None:
    """Static hand features from 21 landmarks (ported from exercise-gestures.mjs `handShape`)."""
    pts = _hand_points(raw)
    if pts is None:
        return None
    p = [(x * aspect, y) for x, y in pts]
    d = lambda a, b: math.hypot(p[a][0] - p[b][0], p[a][1] - p[b][1])  # noqa: E731
    span = d(0, 9)
    if span < 0.025:
        return None
    tips = (8, 12, 16, 20)
    extended = [d(t, 0) > d(t - 2, 0) * 1.25 for t in tips]
    curled = [d(t, 0) < d(t - 2, 0) * 1.12 for t in tips]
    fist = all(curled)
    thumbs_up = fist and p[4][1] < p[3][1] - span * 0.2 and p[4][1] < p[5][1] - span * 0.35 and d(4, 0) > span * 1.15
    spread = sum(d(a, b) for a, b in ((8, 12), (12, 16), (16, 20))) / 3 / span
    centre = (sum(p[i][0] for i in (0, 5, 9, 13, 17)) / 5, sum(p[i][1] for i in (0, 5, 9, 13, 17)) / 5)
    return {"extended": extended, "curled": curled, "fist": fist, "thumbs_up": thumbs_up, "spread": spread, "span": span,
            "pinch": d(4, 8) / span, "thumb_out": d(4, 5) / span > 0.55, "centre": centre,
            "up_vec": (p[12][0] - p[0][0], p[12][1] - p[0][1]), "n_extended": sum(extended)}


def classify_static(h: Mapping[str, Any]) -> str | None:
    """confirm / why / cancel / pause from a single hand shape, else None."""
    ext, cur = h["extended"], h["curled"]
    if h["thumbs_up"]:
        return "confirm"
    if h["pinch"] < 0.32 and sum(ext[1:]) >= 2:  # OK sign: thumb touching index tip, other fingers out
        return "confirm"
    dx, dy = h["up_vec"]
    if ext[0] and ext[1] and cur[2] and cur[3] and not h["thumb_out"] and dy < 0 and abs(dy) >= abs(dx):
        return "why"
    if all(ext):
        if h["thumb_out"] and h["spread"] >= 0.40:
            return "cancel"
        if not h["thumb_out"] and h["spread"] <= 0.28:
            return "pause"
    return None


@dataclass
class _Hold:
    label: str | None = None
    since: float = 0.0
    last_seen: float = -math.inf
    anchor: tuple[float, float] = (0.0, 0.0)
    latched: bool = False
    alt: tuple[str, float] | None = None


class GestureRouter:
    """Five hand gestures with hold/debounce logic, routed into Harmonia overrides and the approval manager."""

    def __init__(self, membrane: Any, approvals: Any = None, *, user_right_is_positive_x: bool = True):
        self.membrane, self.approvals = membrane, approvals
        self.right_sign = 1.0 if user_right_is_positive_x else -1.0
        self._hold = _Hold()
        self._trail: list[tuple[float, float, float]] = []
        self._last_fire = -math.inf
        self._swipe_block_until = -math.inf

    # ---- detection
    def _static_label(self, shapes: list[dict[str, Any]]) -> tuple[str | None, tuple[float, float]]:
        found = [(classify_static(s), s["centre"]) for s in shapes]
        for want in ("pause", "cancel", "why", "confirm"):  # stop wins when two hands disagree
            for label, centre in found:
                if label == want:
                    return label, centre
        return None, shapes[0]["centre"] if shapes else (0.0, 0.0)

    def _swipe(self, shapes: list[dict[str, Any]], t: float) -> bool:
        open_hands = [s for s in shapes if s["n_extended"] >= 3]
        if not open_hands or t < self._swipe_block_until:
            self._trail = [] if not open_hands else self._trail
            return False
        cx, cy = open_hands[0]["centre"]
        self._trail = [(tt, x, y) for tt, x, y in self._trail + [(t, cx, cy)] if t - tt <= SWIPE_WINDOW_S]
        if len(self._trail) < 4:
            return False
        (t0, x0, y0), (t1, x1, y1) = self._trail[0], self._trail[-1]
        dx, dy = (x1 - x0) * self.right_sign, y1 - y0
        steps = [(b[1] - a[1]) * self.right_sign for a, b in zip(self._trail, self._trail[1:])]
        mostly = sum(s > 0 for s in steps) >= 0.7 * len(steps)
        if dx >= SWIPE_MIN_DX and abs(dy) <= 0.5 * dx and dx / max(t1 - t0, 1e-6) >= SWIPE_MIN_SPEED and mostly:
            self._trail = []
            self._swipe_block_until = t + COOLDOWN_S
            return True
        return False

    def update(self, hands: Sequence[Sequence[Any]], t: float, aspect: float = 1.0) -> list[dict[str, Any]]:
        if not math.isfinite(t):
            raise ValueError("timestamp must be finite")
        shapes = [s for s in (hand_shape(h, aspect) for h in list(hands)[:2]) if s is not None]
        events: list[dict[str, Any]] = []
        if shapes and self._swipe(shapes, t) and t - self._last_fire >= 0.0:
            self._last_fire = t
            events.append(self._route("next", t))
            return events
        label, centre = self._static_label(shapes) if shapes else (None, (0.0, 0.0))
        h = self._hold
        if label is None:
            if h.label is not None and t - h.last_seen > DROPOUT_S:
                if t - h.last_seen > RELEASE_S:
                    self._hold = _Hold()
            return events
        if h.label is None or (label != h.label and t - h.last_seen > DROPOUT_S):
            self._hold = _Hold(label=label, since=t, last_seen=t, anchor=centre, latched=False)
            return events
        if label != h.label:  # a different label inside the dropout window must persist before it replaces the hold
            h.alt = h.alt if h.alt and h.alt[0] == label else (label, t)
            if t - h.alt[1] >= 0.15:
                self._hold = _Hold(label=label, since=t, last_seen=t, anchor=centre, latched=False)
            return events
        h.alt, h.last_seen = None, t
        if math.hypot(centre[0] - h.anchor[0], centre[1] - h.anchor[1]) > STABLE_MOVE:
            h.since, h.anchor = t, centre  # moving hand: not a held pose
            return events
        if not h.latched and t - h.since >= HOLD_S[label] and t - self._last_fire >= COOLDOWN_S:
            h.latched = True
            self._last_fire = t
            events.append(self._route(label, t))
        return events

    # ---- routing into Harmonia
    def _latest_provenance_id(self) -> int | None:
        # newest provenance row that belongs to a Membrane Proposal (not a gesture, firewall or channel row)
        row = self.membrane.conn.execute("SELECT id FROM provenance_log WHERE proposal_id IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
        return int(row["id"]) if row else None

    def _route(self, gesture: str, t: float) -> dict[str, Any]:
        m, ap = self.membrane, self.approvals
        pending = getattr(ap, "pending", None) if ap is not None else None
        if gesture == "pause":
            result = ap.respond("stop", source="gesture") if ap is not None else m.override("stop", actor="user")
            route = "override:stop"
        elif gesture == "cancel":
            if pending is not None:
                result, route = ap.respond("no", source="gesture"), "approval:deny"
            else:
                result, route = m.override("not_now", self._latest_provenance_id(), actor="user"), "override:not_now"
        elif gesture == "confirm":
            if pending is not None and pending.tier == 1:
                result, route = ap.respond("yes", source="gesture"), "approval:confirm"
            elif pending is not None:
                result, route = ap.respond("yes", source="gesture"), "approval:readback_required"  # T2 refuses gestures
            else:
                result, route = {"status": "idle", "spoken": "There is nothing to confirm."}, "approval:none"
        elif gesture == "next":
            result, route = m.override("later", self._latest_provenance_id(), actor="user"), "override:later"
        elif gesture == "why":
            why = m.why()
            result = {"why": why, "spoken": spoken(why["why_plain"]) if why else "There is nothing to explain yet."}
            route = "why"
        else:  # pragma: no cover - guarded by callers
            raise ValueError(gesture)
        log_provenance(m, f"gesture:{gesture}", f"You made the {gesture} gesture, so I routed it as {route.split(':')[-1].replace('_', ' ')}.",
                       "gesture.route", [{"gesture": gesture, "route": route}])
        return {"gesture": gesture, "route": route, "result": result, "t": t, "model_calls": 0}


# =========================================================================== the 14-loop hands-free audit
class _NetworkBlocked:
    """Blocks every socket path for the duration of the audit and counts any attempt."""

    def __init__(self) -> None:
        self.attempts = 0
        self._saved: list[tuple[Any, str, Any]] = []

    def __enter__(self) -> "_NetworkBlocked":
        def blocked(*a: Any, **k: Any) -> Any:
            self.attempts += 1
            raise OSError("network disabled during the hands-free audit")

        for obj, name in ((socket, "create_connection"), (socket, "getaddrinfo"), (socket, "gethostbyname"),
                          (socket.socket, "connect"), (socket.socket, "connect_ex")):
            self._saved.append((obj, name, getattr(obj, name)))
            setattr(obj, name, blocked)
        return self

    def __exit__(self, *exc: Any) -> None:
        for obj, name, orig in reversed(self._saved):
            setattr(obj, name, orig)


def _open_store(root: Path) -> Any:
    if str(hive_root.HIVE_SRC) not in sys.path:
        sys.path.insert(0, str(hive_root.HIVE_SRC))
    from hive.storage import Store

    return Store(root)


def _membrane(root: Path, name: str) -> Membrane:
    return Membrane(root / f"{name}.sqlite", root / f"{name}_notes")


def _proposal(pid: str, *, kind: str = "nudge", interruption: str = "timely", rule: str = "audit.nudge", source: str = "harmonia",
              risk: int = 0) -> dict[str, Any]:
    return {"id": pid, "source": source, "kind": kind, "interruption_class": interruption, "risk_tier": risk, "data_class": "P0",
            "payload": {"say": "Time to stretch."}, "provenance": {"rule_id": rule, "why_plain": "You have been seated for a while.", "signals": []},
            "overrides": ["not_now", "too_much", "why"]}


def _answer_locally(question: str, controller_ctx: Mapping[str, Any]) -> dict[str, Any]:
    """Deterministic local question answering for the audit: arithmetic via sympy. No model, no network."""
    from scaffold.learning.tutor_engine import _safe_parse

    q = question.lower().strip().rstrip("?")
    for word, sym in ((" plus ", "+"), (" minus ", "-"), (" times ", "*"), (" divided by ", "/")):
        q = q.replace(word, sym)
    q = q.removeprefix("what is ").removeprefix("what's ").replace(" ", "")
    return {"reply": f"The answer is {_safe_parse(q)}.", "model_calls": 0}


def _loops(root: Path) -> Iterator[tuple[int, str, str, Any]]:
    """(id, charter name, scope note, callable returning evidence dict). Each callable raises or asserts on failure."""
    from scaffold.harmonia_channels.ambient import AmbientController
    from scaffold.harmonia_channels.approvals_and_uia import (
        ApprovalManager, Dictation, HiveHandoff, MemoryDictationSink, RecordingActuator, WindowFocusReader, window_command,
    )
    from scaffold.voice.barge_in import VoiceSessionController
    from scaffold.voice.grammar import match_closed_grammar

    def l01() -> dict[str, Any]:
        v = VoiceSessionController()
        a = v.process_transcript("go to sleep")
        b = v.process_transcript("wake up")
        assert a["asleep"] is True and b["asleep"] is False and a["model_calls"] == b["model_calls"] == 0
        return {"sleep": a["asleep"], "wake": not b["asleep"], "route": a["route"]}

    def l02() -> dict[str, Any]:
        m, v = _membrane(root, "l02"), VoiceSessionController()
        r = v.process_transcript("set intent to write the quarterly report done when the draft is exported", membrane=m)
        back = v.process_transcript("what was I doing", membrane=m)
        assert r["persisted"] and back["intent"]["intent"].startswith("write the quarterly report")
        return {"intent": back["intent"]["intent"], "done_when": back["intent"]["done_when"]}

    def l03() -> dict[str, Any]:
        v = VoiceSessionController()
        r = v.process_transcript("what is 12 plus 30", free_text_handler=_answer_locally)
        assert r["handled"] and r["reply"] == "The answer is 42." and r["model_calls"] == 0
        return {"reply": r["reply"], "model_calls": r["model_calls"]}

    def l04() -> dict[str, Any]:
        m, sink = _membrane(root, "l04"), MemoryDictationSink()
        ap = ApprovalManager(m)
        d = Dictation(ap, sink, WindowFocusReader())
        began = d.begin()
        assert began["status"] == "awaiting_confirm"
        assert ap.respond("yes")["status"] == "executed" and d.active
        d.dictate("hello from the audit")
        assert sink.text == "hello from the audit"
        d.undo_line()
        assert sink.text == ""
        return {"os_effect": False, "sink": "memory"}

    def l05() -> dict[str, Any]:
        m, act = _membrane(root, "l05"), RecordingActuator()
        ap = ApprovalManager(m)
        assert window_command(ap, act, "open notepad")["status"] == "awaiting_confirm"
        assert ap.respond("yes")["status"] == "executed"
        assert window_command(ap, act, "switch to notepad")["status"] == "awaiting_confirm"
        assert ap.respond("yes")["status"] == "executed"
        closing = window_command(ap, act, "close notepad")
        assert closing["status"] == "awaiting_readback"
        assert ap.respond("yes")["status"] == "awaiting_readback"  # a bare yes never closes anything
        assert ap.respond("close notepad")["status"] == "executed"
        focus = WindowFocusReader().read()
        assert act.calls == [("open", "notepad"), ("switch", "notepad"), ("close", "notepad")]
        return {"calls": act.calls, "focus_available": focus["available"], "os_effect": False}

    def l06() -> dict[str, Any]:
        m, store = _membrane(root, "l06"), _open_store(root / "hive_store")
        ap = ApprovalManager(m)
        h = HiveHandoff(m, store, ap)
        req = h.request("summarise yesterday's build log")
        assert req["status"] == "awaiting_confirm"
        done = ap.respond("yes")
        job = done["result"]["job_id"]
        assert "queued" in h.spoken_result(job).lower()
        claimed = store.claim("audit", job)
        for step in ("VERIFYING", "REVIEWING"):  # simulated worker walking the Store state machine in a scratch store
            store.transition(job, step, owner="audit", generation=claimed["generation"])
        store.finish(job, "PROMOTED", {"summary": "The build passed. Two warnings were logged."}, "audit", claimed["generation"])
        said = h.spoken_result(job)
        assert len([s for s in said.split(".") if s.strip()]) <= 2 and "build passed" in said
        return {"spoken": said}

    def l07() -> dict[str, Any]:
        m = _membrane(root, "l07")
        ap = ApprovalManager(m)
        ap.propose("a1", summary="dim the lamp", tier=1)
        approved = ap.respond("yes")["status"]
        ap.propose("a2", summary="mute the speaker", tier=1)
        denied = ap.respond("no")["status"]
        ap.propose("a3", summary="delete the old exports", tier=2)
        mismatch = ap.respond("yes")["status"]
        t2 = ap.respond("delete the old exports")["status"]
        t3 = ap.propose("a4", summary="send money", tier=3)["status"]
        assert (approved, denied, mismatch, t2, t3) == ("executed", "denied", "awaiting_readback", "executed", "blocked")
        return {"t1_approved": approved, "t1_denied": denied, "t2_bare_yes": mismatch, "t2_readback": t2, "t3": t3}

    def l08() -> dict[str, Any]:
        m, v = _membrane(root, "l08"), VoiceSessionController()
        m.submit(_proposal("w1"), actor="harmonia")
        r = v.process_transcript("why", membrane=m)
        assert r["why"] and r["why"]["why_plain"]
        return {"why": r["why"]["why_plain"]}

    def l09() -> dict[str, Any]:
        m, v = _membrane(root, "l09"), VoiceSessionController()
        m.submit(_proposal("n1", rule="audit.nudge"), actor="harmonia")
        v.process_transcript("not now", membrane=m)
        v.process_transcript("too much", membrane=m)
        v.process_transcript("manual mode", membrane=m)
        weight = m.rule_weight("audit.nudge")
        assert weight["threshold"] > 1.0 and m.control_state()["manual_lock"] is True
        v.process_transcript("auto mode", membrane=m)
        assert m.control_state()["manual_lock"] is False
        return {"threshold": weight["threshold"], "manual_lock_roundtrip": True}

    def l10() -> dict[str, Any]:
        m = _membrane(root, "l10")
        amb = AmbientController(m, root / "l10_ambient")
        before = amb.state()
        amb.evening_transition()
        match = match_closed_grammar("undo that")
        assert match and match.command == "undo"
        out = amb.undo()
        assert out["undone"] and amb.state() == before
        return {"restored": amb.state() == before}

    def l11() -> dict[str, Any]:
        m, v = _membrane(root, "l11"), VoiceSessionController()
        m.start_intent("finish the slides", "deck exported")
        match = match_closed_grammar("wind down")
        assert match and match.command == "wind_down"
        res = m.override("wind_down", actor="user")
        assert res["ok"] and res["snapshot"]
        return {"snapshot_keys": sorted(res["snapshot"])[:6]}

    def l12() -> dict[str, Any]:
        m = _membrane(root, "l12")
        m.set_biological_state(mode="away")
        for i in range(3):
            assert m.submit(_proposal(f"d{i}", kind="digest_item", interruption="batch", rule="audit.digest"), actor="harmonia")["decision"] == "batched"
        m.set_biological_state(mode="light_work")
        digest = m.morning_digest()
        assert match_closed_grammar("what did I miss").command == "digest"
        items = digest.get("items", digest.get("delivered", []))
        assert items and len(spoken(f"You have {len(items)} items waiting.").split(".")) <= 3
        return {"items": len(items)}

    def l13() -> dict[str, Any]:
        m, v = _membrane(root, "l13"), VoiceSessionController()
        amb = AmbientController(m, root / "l13_ambient")
        amb.set(volume_pct=30)
        amb.set(brightness_pct=40)
        v.process_transcript("go quiet", membrane=m)
        assert amb.state()["volume_pct"] == 30 and amb.state()["brightness_pct"] == 40 and v.speech_enabled is False
        v.process_transcript("speak again", membrane=m)
        return {"volume": 30, "brightness": 40, "quiet_roundtrip": v.speech_enabled}

    def l14() -> dict[str, Any]:
        m = _membrane(root, "l14")
        amb = AmbientController(m, root / "l14_ambient")
        ap = ApprovalManager(m)
        ap.propose("s1", summary="dim the lamp", tier=1)
        stopped = ap.respond("stop everything")
        assert stopped["status"] == "stopped" and m.control_state()["stop_latched"]
        try:
            amb.set(brightness_pct=10)
            blocked = False
        except PermissionError:
            blocked = True
        assert blocked and ap.pending is None
        m.clear_stop()
        return {"stop_latched": True, "effects_blocked_while_latched": blocked}

    yield 1, "Wake and sleep the assistant", "closed grammar + VoiceSessionController", l01
    yield 2, "Start a session and set an intent", "closed grammar + Membrane intent anchor", l02
    yield 3, "Ask a question, get an answer", "local deterministic sympy answerer; no LLM exercised", l03
    yield 4, "Dictate text into the focused app", "approval + in-memory sink; no OS text injection (blocked: needs grant)", l04
    yield 5, "Open, switch and close apps and windows", "approval tiers + recording actuator + read-only focus read; no OS input", l05
    yield 6, "Give HIVE a task and hear the result", "real HIVE Store job + spoken summary", l06
    yield 7, "Approve or deny an agent action", "ApprovalManager T0-T3", l07
    yield 8, "Hear why the last automated action happened", "closed grammar + Membrane provenance", l08
    yield 9, "Override a nudge (not now / too much / manual mode)", "closed grammar + Membrane overrides", l09
    yield 10, "Undo the last automated action", "ambient provenance + undo", l10
    yield 11, "Snapshot and wind down", "Membrane wind-down snapshot", l11
    yield 12, "Hear the digest of what happened while away", "Membrane batched digest", l12
    yield 13, "Change a setting (volume, brightness, quiet mode)", "AmbientController + quiet mode", l13
    yield 14, "Stop everything", "approval cancel + Membrane Stop latch + firewall block", l14


def run_handsfree_14_loop_audit(workdir: str | Path | None = None) -> dict[str, Any]:
    """Run all 14 Charter core loops offline against the real Harmonia, voice, ambient and approval code."""
    holder = None if workdir else tempfile.TemporaryDirectory(prefix="hexgenie-audit-")
    root = Path(workdir) if workdir else Path(holder.name)  # type: ignore[union-attr]
    root.mkdir(parents=True, exist_ok=True)
    loops: list[dict[str, Any]] = []
    try:
        with _NetworkBlocked() as net:
            for loop_id, name, scope, fn in _loops(root):
                before = net.attempts
                try:
                    evidence = fn()
                    ok, err = net.attempts == before, None if net.attempts == before else "network attempted"
                except Exception as exc:  # noqa: BLE001 - a failing loop must be reported, not hidden
                    evidence, ok, err = {}, False, f"{type(exc).__name__}: {exc}"
                loops.append({"id": loop_id, "name": name, "passed": ok, "level": "H3" if ok else "H0", "scope": scope,
                              "evidence": evidence, "error": err})
            attempts = net.attempts
    finally:
        if holder is not None:
            try:
                holder.cleanup()
            except OSError:  # Windows may still hold SQLite handles; the temp dir is disposable
                pass
    passed = sum(1 for l in loops if l["passed"])
    return {"total": 14, "passed": passed, "handsfree_level": "H3" if passed == 14 and len(loops) == 14 else "H2",
            "coverage": round(passed / 14, 4), "offline": True, "network_attempts": attempts, "loops": loops,
            "caveats": ["Loops 4 and 5 verify the hands-free control path against an in-memory sink and a recording actuator; real OS "
                        "text injection and window actuation are BLOCKED: needs grant.",
                        "Loop 3 answers with a deterministic local evaluator; no language model is exercised.",
                        "Core loops are numbered per Charter section 1.2."]}

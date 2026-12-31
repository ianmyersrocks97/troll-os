#!/usr/bin/python3 -B
"""Pure-stdlib Linux evdev bridge for Xbox controller + 4 back paddles (P1-P4).

Zero new Debian packages required. Reads /dev/input/event* only after confirming the
device advertises BTN_SOUTH and accepting kernel EVIOCSMASK filtering limited strictly
to gamepad button and axis codes (no ordinary typing keys can ever be read).

Safety invariants:
- No gamepad/paddle action can approve a T2 plan (can_approve_t2 is always False).
- Privileged STOP belongs strictly to troll-stop-keys.service (User=trollkeys). This
  unprivileged bridge never fakes STOP acknowledgement; on_stop must return True.
- Uses integer microsecond event timestamps (CLOCK_MONOTONIC via EVIOCSCLOCKID best-effort)
  and evaluates elapsed STOP hold time before each release/transition.
- Incomplete frames stay buffered per device until SYN_REPORT so split reads between P1
  and P4 never briefly activate voice PTT.
- Deferred taps (LB/RB/P4) require an observed valid down transition and non-chord use.
- Per-device state isolates multiple controllers; rejected names cache (dev, ino, rdev)
  so reused eventN names are reprobed immediately.
"""
from __future__ import annotations

import array
from dataclasses import dataclass, field
import errno
try:
    import fcntl
except ImportError:  # Windows host tests import GamepadBridge without Linux evdev ioctl.
    fcntl = None
import os
import select
import struct
import time
from pathlib import Path
from typing import Callable

EVENT = struct.Struct("llHHi")  # struct input_event on 64-bit Linux
EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
SYN_REPORT, SYN_DROPPED = 0, 3
EVIOCGBIT_KEY = 0x80604521      # _IOR('E', 0x20 + EV_KEY, char[96])
EVIOCSMASK = 0x40104593         # _IOW('E', 0x93, struct input_mask)
EVIOCSCLOCKID = 0x400445A0      # _IOW('E', 0xA0, int)
CLOCK_MONOTONIC = 1
_US = 1_000_000
_EPOCH_US = 1_000_000_000 * _US

# Standard Linux input-event-codes.h codes for Xbox controllers + 4 extra back paddles.
BTN_SOUTH = 0x130               # A (304)
BTN_EAST = 0x131                # B (305)
BTN_NORTH = 0x133               # X (307)
BTN_WEST = 0x134                # Y (308)
BTN_TL = 0x136                  # LB (310)
BTN_TR = 0x137                  # RB (311)
BTN_SELECT = 0x13A              # View (314)
BTN_START = 0x13B               # Menu (315)
BTN_THUMBL = 0x13D              # LS (317)
BTN_THUMBR = 0x13E              # RS (318)

PADDLE_HAPPY = {
    0x2C4: "P1",                # BTN_TRIGGER_HAPPY5 (708)
    0x2C5: "P2",                # BTN_TRIGGER_HAPPY6 (709)
    0x2C6: "P3",                # BTN_TRIGGER_HAPPY7 (710)
    0x2C7: "P4",                # BTN_TRIGGER_HAPPY8 (711)
}
PADDLE_PROG = {
    148: "P1",                  # KEY_PROG1
    149: "P2",                  # KEY_PROG2
    202: "P3",                  # KEY_PROG3
    203: "P4",                  # KEY_PROG4
}
KEY_TO_BUTTON = {
    BTN_SOUTH: "A",
    BTN_EAST: "B",
    BTN_NORTH: "X",
    BTN_WEST: "Y",
    BTN_TL: "LB",
    BTN_TR: "RB",
    BTN_SELECT: "View",
    BTN_START: "Menu",
    BTN_THUMBL: "LS",
    BTN_THUMBR: "RS",
    **PADDLE_HAPPY,
    **PADDLE_PROG,
}

BUTTON_TO_ACTION = {
    "A": "select_primary",
    "B": "cancel_or_back",
    "X": "context_actions",
    "Y": "toggle_inspector",
    "LB": "undo_or_prev",
    "RB": "redo_or_next",
    "View": "toggle_inspector",
    "Menu": "context_actions",
    "LS": "grab_edit",
    "RS": "release_edit",
}
DEFERRED_TAP_BUTTONS = frozenset({"LB", "RB", "P4"})
CHORD_BUTTONS = frozenset({"LB", "RB", "P1", "P4"})

ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ, ABS_HAT0X, ABS_HAT0Y = 0, 1, 2, 3, 4, 5, 16, 17
ABS_WANTED = (ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ, ABS_HAT0X, ABS_HAT0Y)
STICK_MAX = 32768.0
TRIGGER_MAX = 255.0
STOP_HOLD_S = 1.2
P3_HOLD_S = 0.45
LOOK_EVERY = 3.0


def _bits(numbers, size: int) -> bytearray:
    row = bytearray(size)
    for n in numbers:
        row[n // 8] |= 1 << (n % 8)
    return row


def _node_id(path: Path) -> tuple[int, int, int] | None:
    try:
        st = os.stat(path)
        return (st.st_dev, st.st_ino, st.st_rdev)
    except OSError:
        return None


def _to_us(sec: int, usec: int, fallback_us: int) -> int:
    if sec or usec:
        return sec * _US + usec
    return fallback_us


def is_gamepad_fd(fd: int) -> bool:
    """Return True only when the evdev node advertises standard gamepad BTN_SOUTH."""
    if fcntl is None:
        return False
    try:
        have = fcntl.ioctl(fd, EVIOCGBIT_KEY, bytes(96))
    except OSError:
        return False
    return bool((have[BTN_SOUTH // 8] >> (BTN_SOUTH % 8)) & 1)


def apply_gamepad_mask(fd: int) -> bool:
    """Restrict kernel delivery strictly to gamepad buttons and axes (never typing keys)."""
    if fcntl is None:
        raise OSError(errno.ENOTSUP, "fcntl unavailable")
    for kind, numbers, size in (
        (0, (EV_KEY, EV_ABS), 8),
        (EV_KEY, tuple(sorted(KEY_TO_BUTTON)), 96),
        (EV_ABS, ABS_WANTED, 8),
    ):
        codes = array.array("B", _bits(numbers, size))
        fcntl.ioctl(fd, EVIOCSMASK, struct.pack("IIQ", kind, size, codes.buffer_info()[0]))
    try:
        fcntl.ioctl(fd, EVIOCSCLOCKID, struct.pack("i", CLOCK_MONOTONIC))
        return True
    except OSError:
        return False  # Best-effort monotonic clock selection; EVIOCSMASK above stays strict.


def _chord_reason(held: set[str]) -> str | None:
    if {"LB", "RB", "P4"}.issubset(held):
        return "LB+RB+P4"
    if {"P1", "P4"}.issubset(held):
        return "P1+P4"
    return None


@dataclass
class _DeviceState:
    held: set[str] = field(default_factory=set)
    valid_down: set[str] = field(default_factory=set)
    axes: dict[int, float] = field(
        default_factory=lambda: {ABS_X: 0.0, ABS_Y: 0.0, ABS_RX: 0.0, ABS_RY: 0.0, ABS_Z: 0.0, ABS_RZ: 0.0}
    )
    precision_held: bool = False
    voice_held: bool = False
    grabbing: bool = False
    dropping: bool = False
    stop_since_us: int | None = None
    stop_fired: bool = False
    p3_since_us: int | None = None
    p3_hold_fired: bool = False
    chord_used: set[str] = field(default_factory=set)
    pending_frame: list[tuple[int, int, int, int, bool]] = field(default_factory=list)
    last_us: int | None = None
    monotonic_clock: bool = True
    clock_offset_us: int | None = None
    last_raw_us: int | None = None
    paired_offset_us: int | None = None
    paired_sample_us: int | None = None
    live_open_offset_us: int | None = None
    live_open_sample_us: int | None = None
    step_seen_us: int | None = None

    def reset(self, *, dropping: bool = False) -> None:
        self.held.clear()
        self.valid_down.clear()
        for k in self.axes:
            self.axes[k] = 0.0
        self.precision_held = False
        self.voice_held = False
        self.grabbing = False
        self.dropping = dropping
        self.stop_since_us = None
        self.stop_fired = False
        self.p3_since_us = None
        self.p3_hold_fired = False
        self.chord_used.clear()
        self.pending_frame.clear()
        self.clock_offset_us = None
        self.last_raw_us = None
        self.paired_offset_us = None
        self.paired_sample_us = None
        self.live_open_offset_us = None
        self.live_open_sample_us = None


class GamepadBridge:
    """Stateful per-device evdev decoder for Xbox controller + P1..P4 back paddles."""

    def __init__(
        self,
        *,
        on_action: Callable[[dict], None] | None = None,
        on_stop: Callable[[dict], bool] | None = None,
        is_stopped: Callable[[], bool] | None = None,
        deadzone: float = 0.14,
        precision_scale: float = 0.25,
        stop_hold_s: float = STOP_HOLD_S,
        p3_hold_s: float = P3_HOLD_S,
        context: str = "everywhere",
        stick_max: float = STICK_MAX,
        trigger_max: float = TRIGGER_MAX,
        clock: Callable[[], tuple[float, float]] | None = None,
    ) -> None:
        self._clock = clock
        self.on_action = on_action
        self.on_stop = on_stop
        self.is_stopped = is_stopped
        self.deadzone = max(0.0, min(0.45, float(deadzone)))
        self.precision_scale = max(0.05, min(1.0, float(precision_scale)))
        self.stop_hold_s = max(0.2, float(stop_hold_s))
        self.stop_hold_us = int(round(self.stop_hold_s * _US))
        self.p3_hold_s = max(0.15, float(p3_hold_s))
        self.p3_hold_us = int(round(self.p3_hold_s * _US))
        self.context = context
        self.stick_max = max(1.0, float(stick_max))
        self.trigger_max = max(1.0, float(trigger_max))

        self.stopped = False
        self._devices: dict[str, _DeviceState] = {}

    def _dev(self, device_id: str) -> _DeviceState:
        dev = self._devices.get(device_id)
        if dev is None:
            dev = self._devices[device_id] = _DeviceState()
        return dev

    @property
    def held(self) -> set[str]:
        return self._dev("default").held

    @property
    def axes(self) -> dict[int, float]:
        return self._dev("default").axes

    @property
    def precision_held(self) -> bool:
        return self._dev("default").precision_held

    @property
    def voice_held(self) -> bool:
        return self._dev("default").voice_held

    @property
    def grabbing(self) -> bool:
        return self._dev("default").grabbing

    def _sync_stop(self) -> None:
        if self.is_stopped is None:
            return
        try:
            auth = bool(self.is_stopped())
        except Exception:
            auth = True  # Fail closed on unreadable STOP state.
        if auth != self.stopped:
            self.set_stopped(auth)

    def _emit(self, action: str, device_id: str, dev: _DeviceState, **extra) -> dict | None:
        if self.stopped and action not in ("emergency_stop", "emergency_stop_unacknowledged", "syn_dropped_reset"):
            return None
        evt = {
            "action": action,
            "source": "evdev",
            "device": device_id,
            "context": self.context,
            "precision": dev.precision_held,
            "can_approve_t2": False,
            **extra,
        }
        if self.on_action is not None:
            self.on_action(evt)
        return evt

    def _scale_axis(self, dev: _DeviceState, raw: int, max_val: float, *, signed: bool = True) -> float:
        val = raw / max_val
        val = max(-1.0, min(1.0, val)) if signed else max(0.0, min(1.0, val))
        mag = abs(val)
        if mag < self.deadzone:
            return 0.0
        norm = min(1.0, (mag - self.deadzone) / max(0.01, 1.0 - self.deadzone))
        scale = self.precision_scale if dev.precision_held else 1.0
        return (1.0 if val >= 0 else -1.0) * norm * scale if signed else norm * scale

    def reset_device(self, device_id: str = "default", *, dropping: bool = False) -> None:
        self._dev(device_id).reset(dropping=dropping)

    def forget_device(self, device_id: str) -> None:
        self._devices.pop(device_id, None)

    def _sample_clock_us(self) -> tuple[int, int]:
        if self._clock is not None:
            m, r = self._clock()
            return int(round(m * _US)), int(round(r * _US))
        return time.monotonic_ns() // 1000, time.time_ns() // 1000

    def _refresh_clock_samples(self, mono_us: int, rt_us: int) -> None:
        new_off = mono_us - rt_us
        for dev in self._devices.values():
            if dev.monotonic_clock:
                continue
            prev_off = dev.paired_offset_us if dev.paired_offset_us is not None else dev.live_open_offset_us
            # Only refresh sample time when offset is steady (<=10ms); preserve pre-step offset for unread events.
            if prev_off is None or abs(new_off - prev_off) <= 10_000:
                dev.paired_offset_us = new_off
                dev.paired_sample_us = mono_us
                dev.step_seen_us = None
            elif dev.step_seen_us is None:
                dev.step_seen_us = mono_us

    def set_clock_monotonic(
        self,
        device_id: str,
        ok: bool,
        *,
        now: float | None = None,
        realtime_now: float | None = None,
    ) -> None:
        dev = self._dev(device_id)
        dev.monotonic_clock = bool(ok)
        dev.step_seen_us = None
        if not ok:
            if now is not None and realtime_now is not None:
                mono_us = int(round(now * _US))
                dev.paired_offset_us = mono_us - int(round(realtime_now * _US))
                dev.paired_sample_us = mono_us
            elif now is None and realtime_now is None:
                mono_us, rt_us = self._sample_clock_us()
                dev.live_open_offset_us = mono_us - rt_us
                dev.live_open_sample_us = mono_us

    def _normalize_batch_us(
        self,
        dev: _DeviceState,
        events: list[tuple[int, int, int, int, int]],
        fallback_us: int,
        *,
        realtime_us: int | None = None,
        live_clock: bool = False,
    ) -> list[int]:
        raw_items = [(i, sec * _US + usec) for i, (sec, usec, _k, _c, _v) in enumerate(events) if sec or usec]
        needs_norm = bool(raw_items) and (
            (not dev.monotonic_clock) or (max(ts for _, ts in raw_items) >= _EPOCH_US and fallback_us < _EPOCH_US)
        )
        if not needs_norm:
            return [(sec * _US + usec) if (sec or usec) else fallback_us for sec, usec, _k, _c, _v in events]
        split_idx = None
        for k in range(1, len(raw_items)):
            if raw_items[k][1] < raw_items[k - 1][1]:
                split_idx = raw_items[k][0]
                break
        if realtime_us is not None:
            curr_off = fallback_us - realtime_us
            prev_off = dev.paired_offset_us
            prev_sample_us = dev.paired_sample_us
            step_seen_us = dev.step_seen_us
            if prev_off is None and live_clock:
                prev_off = dev.live_open_offset_us
                prev_sample_us = dev.live_open_sample_us
            fwd_idx = None
            if prev_off is not None and curr_off < prev_off:
                for idx, ts in raw_items:
                    if ts + prev_off > fallback_us:
                        fwd_idx = idx
                        break
            out: list[int] = []
            for idx, (sec, usec, _k, _c, _v) in enumerate(events):
                if not (sec or usec):
                    out.append(fallback_us)
                    continue
                ts = sec * _US + usec
                if prev_off is not None and curr_off > prev_off:
                    if (split_idx is not None and idx < split_idx) or (ts + curr_off > fallback_us and ts + prev_off <= fallback_us):
                        use_off = prev_off
                    else:
                        use_off = curr_off
                elif prev_off is not None and curr_off < prev_off:
                    if fwd_idx is not None:
                        use_off = prev_off if idx < fwd_idx else curr_off
                    elif step_seen_us is not None and ts + curr_off >= step_seen_us:
                        use_off = curr_off
                    elif ts + prev_off <= fallback_us:
                        use_off = prev_off
                    else:
                        use_off = curr_off
                else:
                    use_off = curr_off
                out.append(min(ts + use_off, fallback_us))
            dev.paired_offset_us = curr_off
            dev.paired_sample_us = fallback_us
            dev.step_seen_us = None
            dev.last_raw_us = raw_items[-1][1]
            return out
        if split_idx is not None:
            post_off = fallback_us - raw_items[-1][1]
            pre_off = dev.clock_offset_us
            if pre_off is None:
                pre_off = fallback_us - max(ts for i, ts in raw_items if i < split_idx)
            dev.clock_offset_us = post_off
            dev.last_raw_us = raw_items[-1][1]
            return [
                min(sec * _US + usec + (pre_off if idx < split_idx else post_off), fallback_us)
                if (sec or usec) else fallback_us
                for idx, (sec, usec, _k, _c, _v) in enumerate(events)
            ]
        raw_ts = [ts for _, ts in raw_items]
        min_raw, max_raw = min(raw_ts), max(raw_ts)
        off = dev.clock_offset_us
        hold_active = (
            dev.stop_since_us is not None
            or dev.p3_since_us is not None
            or bool(dev.pending_frame)
        )
        if off is None:
            off = fallback_us - max_raw
        else:
            mapped_max = max_raw + off
            if dev.last_raw_us is not None and min_raw < dev.last_raw_us:
                off = fallback_us - max_raw
            elif mapped_max > fallback_us + 500_000:
                off = fallback_us - max_raw
            elif not hold_active and (mapped_max < fallback_us - 100_000 or mapped_max > fallback_us):
                off = fallback_us - max_raw
        dev.clock_offset_us = off
        dev.last_raw_us = max_raw
        return [(sec * _US + usec + off) if (sec or usec) else fallback_us for sec, usec, _k, _c, _v in events]

    def set_stopped(self, flag: bool) -> bool:
        self.stopped = bool(flag)
        if self.stopped:
            for dev in self._devices.values():
                dev.voice_held = False
                dev.precision_held = False
                dev.valid_down.clear()
                dev.p3_since_us = None
                dev.p3_hold_fired = False
                dev.grabbing = False
                if dev.pending_frame:
                    dev.pending_frame = [
                        (ts, kind, code, value, False)
                        for ts, kind, code, value, _allow in dev.pending_frame
                    ]
        return self.stopped

    def _request_stop(self, device_id: str, dev: _DeviceState, reason: str) -> dict:
        dev.stop_fired = True
        if dev.voice_held:
            dev.voice_held = False
            self._emit("voice_ptt_hold", device_id, dev, phase="up", cancelled=True)
        dev.p3_since_us = None
        dev.p3_hold_fired = False
        dev.grabbing = False
        evt = {
            "action": "emergency_stop",
            "source": "evdev",
            "device": device_id,
            "chord": reason,
            "context": self.context,
            "precision": False,
            "can_approve_t2": False,
            "acknowledged": False,
        }
        ack = False
        if self.on_stop is not None:
            try:
                ack = bool(self.on_stop(evt))
            except Exception:
                ack = False
        if ack:
            evt["acknowledged"] = True
            self.set_stopped(True)
        else:
            evt["action"] = "emergency_stop_unacknowledged"
            self._sync_stop()
        if self.on_action is not None:
            self.on_action(evt)
        return evt

    def _tick_us(self, now_us: int) -> list[dict]:
        emitted: list[dict] = []
        for device_id, dev in list(self._devices.items()):
            reason = _chord_reason(dev.held)
            if reason is not None:
                if dev.stop_since_us is None:
                    dev.stop_since_us = now_us
                elif not dev.stop_fired and (now_us - dev.stop_since_us) >= self.stop_hold_us:
                    emitted.append(self._request_stop(device_id, dev, reason))
                continue
            dev.stop_since_us = None
            dev.stop_fired = False
            if dev.p3_since_us is not None and not dev.p3_hold_fired and not self.stopped:
                if (now_us - dev.p3_since_us) >= self.p3_hold_us:
                    dev.p3_hold_fired = True
                    ev = self._emit("clarify_or_readback", device_id, dev, phase="hold", mode="edit_draft")
                    if ev:
                        emitted.append(ev)
        return emitted

    def tick(self, now: float | None = None, *, realtime_now: float | None = None) -> list[dict]:
        """Advance hold timers using integer microseconds and sync authoritative STOP state."""
        self._sync_stop()
        if now is None and realtime_now is None:
            now_us, rt_us = self._sample_clock_us()
            self._refresh_clock_samples(now_us, rt_us)
        else:
            now_us = self._sample_clock_us()[0] if now is None else int(round(now * _US))
            if realtime_now is not None:
                self._refresh_clock_samples(now_us, int(round(realtime_now * _US)))
        return self._tick_us(now_us)

    def next_deadline(self, now: float) -> float | None:
        """Seconds until the next un-fired STOP chord or P3 hold timer expires."""
        now_us = int(round(now * _US))
        deadlines: list[int] = []
        for dev in self._devices.values():
            if dev.stop_since_us is not None and not dev.stop_fired:
                deadlines.append(max(0, (dev.stop_since_us + self.stop_hold_us) - now_us))
            elif dev.p3_since_us is not None and not dev.p3_hold_fired and not self.stopped:
                deadlines.append(max(0, (dev.p3_since_us + self.p3_hold_us) - now_us))
        return min(deadlines) / _US if deadlines else None

    def _process_frame(
        self,
        device_id: str,
        dev: _DeviceState,
        frame: list[tuple[int, int, int, int, bool]],
        frame_us: int,
    ) -> list[dict]:
        out: list[dict] = []
        key_events = [
            (code, value, allow)
            for _us, kind, code, value, allow in frame
            if kind == EV_KEY and code in KEY_TO_BUTTON and value != 2
        ]
        abs_events = [(code, value) for _us, kind, code, value, allow in frame if kind == EV_ABS and allow]

        # 1. Check elapsed STOP hold BEFORE applying releases in this frame.
        prev_reason = _chord_reason(dev.held)
        releasing_chord = any(value == 0 and KEY_TO_BUTTON[code] in CHORD_BUTTONS for code, value, _allow in key_events)
        if prev_reason is not None and releasing_chord and dev.stop_since_us is not None and not dev.stop_fired:
            if (frame_us - dev.stop_since_us) >= self.stop_hold_us:
                out.append(self._request_stop(device_id, dev, prev_reason))

        # 2. Apply all key state transitions for the SYN_REPORT frame together so P1+P4 never starts PTT.
        transitions: list[tuple[str, bool, bool]] = []
        for code, value, allow in key_events:
            name = KEY_TO_BUTTON[code]
            pressed = value == 1
            if pressed:
                dev.held.add(name)
            else:
                dev.held.discard(name)
            transitions.append((name, pressed, allow))

        curr_reason = _chord_reason(dev.held)
        if curr_reason is not None:
            dev.chord_used.update(CHORD_BUTTONS & dev.held)
            if dev.voice_held:
                dev.voice_held = False
                ev = self._emit("voice_ptt_hold", device_id, dev, phase="up", cancelled=True)
                if ev:
                    out.append(ev)
            dev.p3_since_us = None
            dev.p3_hold_fired = False
            if dev.stop_since_us is None:
                dev.stop_since_us = frame_us
            elif not dev.stop_fired and (frame_us - dev.stop_since_us) >= self.stop_hold_us:
                out.append(self._request_stop(device_id, dev, curr_reason))
            for name, pressed, allow in transitions:
                if name == "P2":
                    prev_prec = dev.precision_held
                    dev.precision_held = pressed and allow and not self.stopped
                    if dev.precision_held != prev_prec:
                        ev = self._emit(
                            "edit_precision_hold",
                            device_id,
                            dev,
                            phase="down" if dev.precision_held else "up",
                            scale=self.precision_scale if dev.precision_held else 1.0,
                        )
                        if ev:
                            out.append(ev)
                if pressed and allow and not self.stopped:
                    dev.valid_down.add(name)
                else:
                    dev.valid_down.discard(name)
            return out

        dev.stop_since_us = None
        dev.stop_fired = False

        # 3. Emit safe key actions (LB/RB/P4 emit on release ONLY after observed valid down and no chord use).
        for name, pressed, allow in transitions:
            can_arm = allow and not self.stopped
            if name == "P2":
                prev_prec = dev.precision_held
                dev.precision_held = pressed and can_arm
                if pressed and can_arm:
                    dev.valid_down.add(name)
                else:
                    dev.valid_down.discard(name)
                if dev.precision_held != prev_prec:
                    ev = self._emit(
                        "edit_precision_hold",
                        device_id,
                        dev,
                        phase="down" if dev.precision_held else "up",
                        scale=self.precision_scale if dev.precision_held else 1.0,
                    )
                    if ev:
                        out.append(ev)
            elif name == "P1":
                if pressed:
                    if can_arm:
                        dev.valid_down.add("P1")
                    if name in dev.chord_used:
                        continue
                    if can_arm:
                        dev.voice_held = True
                        ev = self._emit("voice_ptt_hold", device_id, dev, phase="down")
                        if ev:
                            out.append(ev)
                else:
                    dev.valid_down.discard("P1")
                    dev.chord_used.discard("P1")
                    if dev.voice_held:
                        dev.voice_held = False
                        ev = self._emit("voice_ptt_hold", device_id, dev, phase="up")
                        if ev:
                            out.append(ev)
            elif name == "P3":
                if pressed:
                    if can_arm:
                        dev.valid_down.add("P3")
                        dev.p3_since_us = frame_us
                        dev.p3_hold_fired = False
                else:
                    had_down = "P3" in dev.valid_down
                    dev.valid_down.discard("P3")
                    if had_down and dev.p3_since_us is not None and not dev.p3_hold_fired:
                        ev = self._emit("clarify_or_readback", device_id, dev, phase="tap", mode="readback")
                        if ev:
                            out.append(ev)
                    dev.p3_since_us = None
                    dev.p3_hold_fired = False
            elif name in DEFERRED_TAP_BUTTONS:
                if pressed:
                    if can_arm:
                        dev.valid_down.add(name)
                    continue
                had_down = name in dev.valid_down
                dev.valid_down.discard(name)
                used_in_chord = name in dev.chord_used
                dev.chord_used.discard(name)
                if not had_down or used_in_chord:
                    continue
                if name == "P4":
                    ev = self._emit("toggle_gesture_bridge", device_id, dev, phase="tap")
                else:
                    ev = self._emit(BUTTON_TO_ACTION[name], device_id, dev, button=name, phase="tap")
                if ev:
                    out.append(ev)
            elif pressed and can_arm and name in BUTTON_TO_ACTION:
                action = BUTTON_TO_ACTION[name]
                if action == "grab_edit":
                    dev.grabbing = True
                elif action == "release_edit":
                    dev.grabbing = False
                ev = self._emit(action, device_id, dev, button=name, phase="down")
                if ev:
                    out.append(ev)

        if self.stopped:
            return out

        for code, value in abs_events:
            if code in (ABS_HAT0X, ABS_HAT0Y):
                if value != 0:
                    dx = int(value) if code == ABS_HAT0X else 0
                    dy = int(value) if code == ABS_HAT0Y else 0
                    ev = self._emit(
                        "aim_pointer",
                        device_id,
                        dev,
                        dx=dx,
                        dy=dy,
                        dpad=True,
                        scale=self.precision_scale if dev.precision_held else 1.0,
                    )
                    if ev:
                        out.append(ev)
            elif code in (ABS_X, ABS_Y):
                dev.axes[code] = self._scale_axis(dev, value, self.stick_max, signed=True)
                ev = self._emit(
                    "pan_view",
                    device_id,
                    dev,
                    dx=dev.axes[ABS_X],
                    dy=dev.axes[ABS_Y],
                    scale=self.precision_scale if dev.precision_held else 1.0,
                )
                if ev:
                    out.append(ev)
            elif code in (ABS_RX, ABS_RY):
                dev.axes[code] = self._scale_axis(dev, value, self.stick_max, signed=True)
                ev = self._emit(
                    "drag_handle" if dev.grabbing else "orbit_or_scroll",
                    device_id,
                    dev,
                    dx=dev.axes[ABS_RX],
                    dy=dev.axes[ABS_RY],
                    scale=self.precision_scale if dev.precision_held else 1.0,
                )
                if ev:
                    out.append(ev)
            elif code in (ABS_Z, ABS_RZ):
                dev.axes[code] = self._scale_axis(dev, value, self.trigger_max, signed=False)
                if dev.axes[code] > 0:
                    ev = self._emit(
                        "zoom_out" if code == ABS_Z else "zoom_in",
                        device_id,
                        dev,
                        value=dev.axes[code],
                        scale=self.precision_scale if dev.precision_held else 1.0,
                    )
                    if ev:
                        out.append(ev)
        return out

    def feed(
        self,
        raw: bytes,
        now: float | None = None,
        *,
        device_id: str = "default",
        realtime_now: float | None = None,
    ) -> list[dict]:
        """Decode raw struct input_event bytes; hold incomplete frames per device until SYN_REPORT."""
        self._sync_stop()
        if now is None and realtime_now is None:
            fallback_us, realtime_us = self._sample_clock_us()
            live_clock = True
        else:
            fallback_us = self._sample_clock_us()[0] if now is None else int(round(now * _US))
            realtime_us = None if realtime_now is None else int(round(realtime_now * _US))
            live_clock = False
        dev = self._dev(device_id)
        events = [EVENT.unpack_from(raw, at) for at in range(0, len(raw) - EVENT.size + 1, EVENT.size)]
        ev_times = self._normalize_batch_us(dev, events, fallback_us, realtime_us=realtime_us, live_clock=live_clock)
        out: list[dict] = []
        for (_sec, _usec, kind, code, value), ev_us in zip(events, ev_times):
            if dev.last_us is not None and ev_us < dev.last_us:
                ev_us = dev.last_us
            dev.last_us = ev_us
            if kind == EV_SYN and code == SYN_DROPPED:
                dev.reset(dropping=True)
                out.append({
                    "action": "syn_dropped_reset",
                    "source": "evdev",
                    "device": device_id,
                    "context": self.context,
                    "precision": False,
                    "can_approve_t2": False,
                })
                continue
            if kind == EV_SYN and code == SYN_REPORT:
                if dev.dropping:
                    dev.dropping = False
                    dev.pending_frame.clear()
                    continue
                if dev.pending_frame:
                    frame = dev.pending_frame
                    dev.pending_frame = []
                    out.extend(self._process_frame(device_id, dev, frame, ev_us))
                continue
            if dev.dropping:
                continue
            dev.pending_frame.append((ev_us, kind, code, value, not self.stopped))
        out.extend(self._tick_us(fallback_us))
        return out


def watch(
    folder: Path = Path("/dev/input"),
    *,
    on_action: Callable[[dict], None] | None = None,
    on_stop: Callable[[dict], bool] | None = None,
    is_stopped: Callable[[], bool] | None = None,
    stop_event=None,
    probe: Callable[[int], bool] = is_gamepad_fd,
    apply_mask: Callable[[int], None] = apply_gamepad_mask,
    max_polls: int | None = None,
) -> int:
    """Poll /dev/input/event* for masked Xbox controllers; dormant when none are attached."""
    if not hasattr(select, "poll") or not hasattr(os, "O_NONBLOCK"):
        return 0
    bridge = GamepadBridge(
        on_action=on_action,
        on_stop=on_stop,
        is_stopped=is_stopped,
    )
    open_fds: dict[int, str] = {}
    ignored: dict[str, tuple[int, int, int]] = {}
    poller = select.poll()
    due = 0.0
    polls = 0
    try:
        while stop_event is None or not stop_event.is_set():
            if max_polls is not None and polls >= max_polls:
                break
            polls += 1
            now = time.monotonic()
            if now >= due:
                due = now + LOOK_EVERY
                present = {p.name for p in folder.glob("event*")} if folder.is_dir() else set()
                for name in list(ignored):
                    if name not in present or _node_id(folder / name) != ignored[name]:
                        ignored.pop(name, None)
                for name in present - set(open_fds.values()) - set(ignored):
                    nid = _node_id(folder / name)
                    if nid is None:
                        continue
                    try:
                        fd = os.open(folder / name, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
                    except OSError as exc:
                        if exc.errno not in (errno.EACCES, errno.ENOENT, errno.ENODEV, errno.ENXIO):
                            ignored[name] = nid
                        continue
                    try:
                        if not probe(fd):
                            raise LookupError
                        mono_ok = apply_mask(fd)
                    except (OSError, LookupError):
                        os.close(fd)
                        ignored[name] = nid
                        continue
                    bridge.set_clock_monotonic(name, mono_ok is not False)
                    open_fds[fd] = name
                    poller.register(fd, select.POLLIN)
            rem = bridge.next_deadline(time.monotonic())
            wait_ms = 200 if rem is None else min(200, max(5, int(rem * 1000) + 1))
            events = poller.poll(wait_ms)
            for fd, _mask in events:
                name = open_fds[fd]
                try:
                    raw = os.read(fd, EVENT.size * 64)
                    if not raw:
                        raise OSError(errno.ENODEV, "unplugged")
                except BlockingIOError:
                    continue
                except OSError:
                    poller.unregister(fd)
                    os.close(fd)
                    open_fds.pop(fd, None)
                    bridge.forget_device(name)
                    continue
                bridge.feed(raw, device_id=name)
            bridge.tick()
    finally:
        for fd in list(open_fds):
            try:
                poller.unregister(fd)
            except KeyError:
                pass
            try:
                os.close(fd)
            except OSError:
                pass
    return 0

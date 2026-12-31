#!/usr/bin/python3 -B
"""Pure-stdlib Linux evdev bridge for Xbox controller + 4 back paddles (P1-P4).

Zero new Debian packages required. Reads /dev/input/event* only when a gamepad device
is present and exposes the exact same action names and safety invariants as the
browser unifiedController.js module:
- No gamepad/paddle action can approve a T2 plan (can_approve_t2 is always False).
- LB+RB+P4 or P1+P4 held for 1.2s triggers emergency STOP with zero model in path.
- P1 push-to-talk is blocked while STOP is active.
- SYN_DROPPED clears held buttons, zeroes axes, and resets chord timers cleanly.
"""
from __future__ import annotations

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
SYN_DROPPED = 3
EVIOCGBIT_KEY = 0x80604521      # _IOR('E', 0x20 + EV_KEY, char[96])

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

ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ, ABS_HAT0X, ABS_HAT0Y = 0, 1, 2, 3, 4, 5, 16, 17
STICK_MAX = 32768.0
TRIGGER_MAX = 255.0
STOP_HOLD_S = 1.2
P3_HOLD_S = 0.45
LOOK_EVERY = 3.0


def _default_stop() -> None:
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "troll_stop_keys",
            Path(__file__).with_name("troll-stop-keys.py"),
        )
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.press()
    except Exception:
        pass


def is_gamepad_fd(fd: int) -> bool:
    """Return True if the evdev fd advertises standard gamepad South button or happy paddles."""
    if fcntl is None:
        return False
    try:
        have = fcntl.ioctl(fd, EVIOCGBIT_KEY, bytes(96))
    except OSError:
        return False
    for code in (BTN_SOUTH, *PADDLE_HAPPY):
        if (have[code // 8] >> (code % 8)) & 1:
            return True
    return False


class GamepadBridge:
    """Stateful evdev decoder for Xbox controller + P1..P4 back paddles."""

    def __init__(
        self,
        *,
        on_action: Callable[[dict], None] | None = None,
        on_stop: Callable[[dict], None] | None = None,
        deadzone: float = 0.14,
        precision_scale: float = 0.25,
        stop_hold_s: float = STOP_HOLD_S,
        p3_hold_s: float = P3_HOLD_S,
        context: str = "everywhere",
        stick_max: float = STICK_MAX,
        trigger_max: float = TRIGGER_MAX,
    ) -> None:
        self.on_action = on_action
        self.on_stop = on_stop
        self.deadzone = max(0.0, min(0.45, float(deadzone)))
        self.precision_scale = max(0.05, min(1.0, float(precision_scale)))
        self.stop_hold_s = max(0.2, float(stop_hold_s))
        self.p3_hold_s = max(0.15, float(p3_hold_s))
        self.context = context
        self.stick_max = max(1.0, float(stick_max))
        self.trigger_max = max(1.0, float(trigger_max))

        self.held: set[str] = set()
        self.axes: dict[int, float] = {ABS_X: 0.0, ABS_Y: 0.0, ABS_RX: 0.0, ABS_RY: 0.0, ABS_Z: 0.0, ABS_RZ: 0.0}
        self.stopped = False
        self.precision_held = False
        self.voice_held = False
        self.grabbing = False
        self._stop_since: float | None = None
        self._stop_fired = False
        self._p3_since: float | None = None
        self._p3_hold_fired = False

    def _emit(self, action: str, **extra) -> dict | None:
        if self.stopped and action != "emergency_stop":
            return None
        evt = {
            "action": action,
            "source": "evdev",
            "context": self.context,
            "precision": self.precision_held,
            "can_approve_t2": False,
            **extra,
        }
        if self.on_action is not None:
            self.on_action(evt)
        return evt

    def _scale_axis(self, raw: int, max_val: float, *, signed: bool = True) -> float:
        val = raw / max_val
        val = max(-1.0, min(1.0, val)) if signed else max(0.0, min(1.0, val))
        mag = abs(val)
        if mag < self.deadzone:
            return 0.0
        norm = min(1.0, (mag - self.deadzone) / max(0.01, 1.0 - self.deadzone))
        scale = self.precision_scale if self.precision_held else 1.0
        return (1.0 if val >= 0 else -1.0) * norm * scale if signed else norm * scale

    def reset_device(self) -> None:
        """Recover cleanly from SYN_DROPPED or unplug."""
        self.held.clear()
        for k in self.axes:
            self.axes[k] = 0.0
        self.precision_held = False
        self.voice_held = False
        self.grabbing = False
        self._stop_since = None
        self._stop_fired = False
        self._p3_since = None
        self._p3_hold_fired = False

    def _chord_reason(self) -> str | None:
        if {"LB", "RB", "P4"}.issubset(self.held):
            return "LB+RB+P4"
        if {"P1", "P4"}.issubset(self.held):
            return "P1+P4"
        return None

    def tick(self, now: float) -> list[dict]:
        """Advance hold timers (STOP chord and P3 tap/hold)."""
        emitted: list[dict] = []
        reason = self._chord_reason()
        if reason is not None:
            if self._stop_since is None:
                self._stop_since = now
            elif not self._stop_fired and (now - self._stop_since) >= self.stop_hold_s:
                self._stop_fired = True
                self.stopped = True
                self.voice_held = False
                self._p3_since = None
                self._p3_hold_fired = False
                self.grabbing = False
                evt = {
                    "action": "emergency_stop",
                    "source": "evdev",
                    "chord": reason,
                    "context": self.context,
                    "precision": False,
                    "can_approve_t2": False,
                }
                if self.on_stop is not None:
                    self.on_stop(evt)
                if self.on_action is not None:
                    self.on_action(evt)
                emitted.append(evt)
            return emitted

        self._stop_since = None
        self._stop_fired = False

        if self._p3_since is not None and not self._p3_hold_fired and not self.stopped:
            if (now - self._p3_since) >= self.p3_hold_s:
                self._p3_hold_fired = True
                ev = self._emit("clarify_or_readback", phase="hold", mode="edit_draft")
                if ev:
                    emitted.append(ev)
        return emitted

    def set_stopped(self, flag: bool) -> bool:
        self.stopped = bool(flag)
        if self.stopped:
            self.voice_held = False
            self._p3_since = None
            self._p3_hold_fired = False
            self.grabbing = False
        return self.stopped

    def feed(self, raw: bytes, now: float | None = None) -> list[dict]:
        """Decode raw struct input_event bytes and emit unified action events."""
        ts = time.monotonic() if now is None else now
        out: list[dict] = []
        for at in range(0, len(raw) - EVENT.size + 1, EVENT.size):
            _, _, kind, code, value = EVENT.unpack_from(raw, at)
            if kind == EV_SYN and code == SYN_DROPPED:
                self.reset_device()
                out.append({
                    "action": "syn_dropped_reset",
                    "source": "evdev",
                    "context": self.context,
                    "precision": False,
                    "can_approve_t2": False,
                })
                continue

            if kind == EV_KEY:
                name = KEY_TO_BUTTON.get(code)
                if not name:
                    continue
                if value == 2:
                    continue  # ignore autorepeat
                pressed = value == 1
                if pressed:
                    self.held.add(name)
                else:
                    self.held.discard(name)

                # Update stop chord state first so it wins over all other inputs.
                chord_out = self.tick(ts)
                out.extend(chord_out)
                if self._chord_reason() is not None:
                    if name == "P2":
                        self.precision_held = pressed
                    continue

                if name == "P2":
                    self.precision_held = pressed
                    ev = self._emit(
                        "edit_precision_hold",
                        phase="down" if pressed else "up",
                        scale=self.precision_scale if pressed else 1.0,
                    )
                    if ev:
                        out.append(ev)
                elif name == "P1":
                    if pressed:
                        if not self.stopped:
                            self.voice_held = True
                            ev = self._emit("voice_ptt_hold", phase="down")
                            if ev:
                                out.append(ev)
                    elif self.voice_held:
                        self.voice_held = False
                        ev = self._emit("voice_ptt_hold", phase="up")
                        if ev:
                            out.append(ev)
                elif name == "P3":
                    if pressed:
                        self._p3_since = ts
                        self._p3_hold_fired = False
                    else:
                        if self._p3_since is not None and not self._p3_hold_fired:
                            ev = self._emit("clarify_or_readback", phase="tap", mode="readback")
                            if ev:
                                out.append(ev)
                        self._p3_since = None
                        self._p3_hold_fired = False
                elif name == "P4":
                    if pressed:
                        ev = self._emit("toggle_gesture_bridge", phase="tap")
                        if ev:
                            out.append(ev)
                elif pressed and name in BUTTON_TO_ACTION:
                    action = BUTTON_TO_ACTION[name]
                    if action == "grab_edit":
                        self.grabbing = True
                    elif action == "release_edit":
                        self.grabbing = False
                    ev = self._emit(action, button=name, phase="down")
                    if ev:
                        out.append(ev)
                continue

            if kind == EV_ABS:
                if self._chord_reason() is not None or self.stopped:
                    continue
                if code in (ABS_HAT0X, ABS_HAT0Y):
                    if value != 0:
                        dx = int(value) if code == ABS_HAT0X else 0
                        dy = int(value) if code == ABS_HAT0Y else 0
                        ev = self._emit(
                            "aim_pointer",
                            dx=dx,
                            dy=dy,
                            dpad=True,
                            scale=self.precision_scale if self.precision_held else 1.0,
                        )
                        if ev:
                            out.append(ev)
                elif code in (ABS_X, ABS_Y):
                    self.axes[code] = self._scale_axis(value, self.stick_max, signed=True)
                    ev = self._emit(
                        "pan_view",
                        dx=self.axes[ABS_X],
                        dy=self.axes[ABS_Y],
                        scale=self.precision_scale if self.precision_held else 1.0,
                    )
                    if ev:
                        out.append(ev)
                elif code in (ABS_RX, ABS_RY):
                    self.axes[code] = self._scale_axis(value, self.stick_max, signed=True)
                    ev = self._emit(
                        "drag_handle" if self.grabbing else "orbit_or_scroll",
                        dx=self.axes[ABS_RX],
                        dy=self.axes[ABS_RY],
                        scale=self.precision_scale if self.precision_held else 1.0,
                    )
                    if ev:
                        out.append(ev)
                elif code in (ABS_Z, ABS_RZ):
                    self.axes[code] = self._scale_axis(value, self.trigger_max, signed=False)
                    if self.axes[code] > 0:
                        ev = self._emit(
                            "zoom_out" if code == ABS_Z else "zoom_in",
                            value=self.axes[code],
                            scale=self.precision_scale if self.precision_held else 1.0,
                        )
                        if ev:
                            out.append(ev)

        out.extend(self.tick(ts))
        return out


def watch(
    folder: Path = Path("/dev/input"),
    *,
    on_action: Callable[[dict], None] | None = None,
    on_stop: Callable[[dict], None] | None = None,
    stop_event=None,
    probe: Callable[[int], bool] = is_gamepad_fd,
    max_polls: int | None = None,
) -> int:
    """Poll /dev/input/event* for Xbox controllers; dormant when none are attached."""
    if not hasattr(select, "poll") or not hasattr(os, "O_NONBLOCK"):
        return 0
    bridge = GamepadBridge(
        on_action=on_action,
        on_stop=on_stop or (lambda _ev: _default_stop()),
    )
    open_fds: dict[int, str] = {}
    ignored: set[str] = set()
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
                ignored &= present
                for name in present - set(open_fds.values()) - ignored:
                    try:
                        fd = os.open(folder / name, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
                    except OSError as exc:
                        if exc.errno not in (errno.EACCES, errno.ENOENT, errno.ENODEV, errno.ENXIO):
                            ignored.add(name)
                        continue
                    if not probe(fd):
                        os.close(fd)
                        ignored.add(name)
                        continue
                    open_fds[fd] = name
                    poller.register(fd, select.POLLIN)
            events = poller.poll(200)
            for fd, _mask in events:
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
                    bridge.reset_device()
                    continue
                bridge.feed(raw)
            bridge.tick(time.monotonic())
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

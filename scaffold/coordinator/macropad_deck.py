"""Native Android Companion MacroPad Deck Protocol (Phase 3 #23 — native permissive replacement).

Provides a native, copyleft-free MacroPad tactile deck layout and action dispatcher for
`scaffold/android-companion` over local LAN/loopback pairing:
- Built-in safety buttons (`STOP`, `Offline Switch`, `Switch Desk`, `Live Desk View`, `Run Tests`).
- Charter voice-STOP guarantee: `latch_stop` is ALWAYS allowed via `voice` as well as touch/pointer/keyboard,
  and fails with 503 if no real STOP handler is wired (never reports false 200!).
- Going online / toggling network (`toggle_offline`) requires T2 confirmation (`risk_tier=2`) and A9 input.
- Constant-time UTF-8 byte token comparison (non-ASCII safe).
"""
from __future__ import annotations

import hmac
import time
from dataclasses import asdict, dataclass
from typing import Any, Callable

from scaffold.coordinator.desk_live_feed import DESK_CATALOG

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

ALLOWED_INPUT_MODES = frozenset({"touch", "pointer", "keyboard"})
STOP_INPUT_MODES = frozenset({"touch", "pointer", "keyboard", "voice"})


@dataclass(frozen=True)
class MacroButton:
    button_id: str
    label: str
    action: str
    risk_tier: int
    desk_id: str = ""
    color: str = "#3b82f6"
    payload: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def default_macropad_layout() -> list[MacroButton]:
    """Return the default 8-button Troll OS MacroPad deck for the Android Companion."""
    return [
        MacroButton("btn_stop", "STOP AI", "latch_stop", risk_tier=0, color="#ef4444"),
        MacroButton("btn_offline", "Offline Switch", "toggle_offline", risk_tier=2, color="#f59e0b"),
        MacroButton("btn_craft", "Craft Bench", "focus_desk", risk_tier=0, desk_id="craft_workbench", color="#8b5cf6"),
        MacroButton("btn_light", "Light Table", "focus_desk", risk_tier=0, desk_id="light_table", color="#06b6d4"),
        MacroButton("btn_media", "Media Console", "focus_desk", risk_tier=0, desk_id="media_console", color="#ec4899"),
        MacroButton("btn_live_view", "Live Desk View", "toggle_live_view", risk_tier=0, color="#10b981"),
        MacroButton("btn_tests", "Run Fast Tests", "run_selective_tests", risk_tier=1, color="#3b82f6"),
        MacroButton("btn_briefing", "Morning Brief", "refresh_briefing", risk_tier=0, color="#6366f1"),
    ]


class MacroPadDeck:
    """Native MacroPad button registry & guarded dispatcher for Android Companion."""

    def __init__(self, *, pairing_secret: str, buttons: list[MacroButton] | None = None) -> None:
        if not pairing_secret or len(pairing_secret) < 12:
            raise ValueError("pairing_secret must be at least 12 characters")
        self._secret_bytes = pairing_secret.encode("utf-8")
        self._buttons: dict[str, MacroButton] = {}
        self._handlers: dict[str, Callable[[MacroButton, dict[str, Any]], Any]] = {}
        self._history: list[dict[str, Any]] = []
        for btn in buttons if buttons is not None else default_macropad_layout():
            self.register_button(btn)

    def register_button(self, button: MacroButton) -> None:
        if button.desk_id and button.desk_id not in DESK_CATALOG:
            raise ValueError(f"unknown desk_id {button.desk_id!r}")
        if button.risk_tier not in (0, 1, 2):
            raise ValueError("MacroPad buttons support risk_tier 0..2 only (T3 requires desktop console)")
        self._buttons[button.button_id] = button

    def register_handler(self, action: str, handler: Callable[[MacroButton, dict[str, Any]], Any]) -> None:
        self._handlers[action] = handler

    def export_deck_manifest(self) -> dict[str, Any]:
        return {
            "schema": "trollos.macropad-deck.v1",
            "button_count": len(self._buttons),
            "buttons": [b.to_dict() for b in self._buttons.values()],
        }

    def press(
        self,
        button_id: str,
        *,
        token: str,
        input_mode: str = "touch",
        stopped: bool = False,
        t2_confirmed: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        tok_bytes = str(token or "").encode("utf-8", errors="replace")
        if not hmac.compare_digest(tok_bytes, self._secret_bytes):
            return {"ok": False, "status": 401, "error": "invalid companion pairing token"}

        btn = self._buttons.get(button_id)
        if btn is None:
            return {"ok": False, "status": 404, "error": f"unknown button_id {button_id!r}"}

        mode = str(input_mode or "").strip().lower()
        allowed_modes = STOP_INPUT_MODES if btn.action == "latch_stop" else ALLOWED_INPUT_MODES
        if mode not in allowed_modes:
            return {"ok": False, "status": 403, "error": f"A9: input_mode {mode!r} is forbidden on MacroPad"}

        # STOP latch blocks every action EXCEPT latching STOP itself!
        if stopped and btn.action != "latch_stop":
            return {"ok": False, "status": 423, "error": "STOP is latched"}

        if btn.risk_tier >= 2 and not t2_confirmed:
            return {"ok": False, "status": 403, "error": f"button '{btn.label}' requires explicit T2 confirmation"}

        handler = self._handlers.get(btn.action)
        if handler is None:
            return {"ok": False, "status": 503, "error": f"no handler registered for action {btn.action!r}"}

        result = handler(btn, extra or {})
        handler_ok = not (isinstance(result, dict) and result.get("ok") is False)
        event = {
            "at": round(time.time(), 3),
            "button_id": btn.button_id,
            "action": btn.action,
            "input_mode": mode,
            "ok": handler_ok,
        }
        self._history.append(event)
        if not handler_ok:
            return {"ok": False, "status": 503, "button": btn.button_id, "action": btn.action, "result": result}
        return {"ok": True, "status": 200, "button": btn.button_id, "action": btn.action, "result": result}

    def history(self, *, limit: int = 25) -> list[dict[str, Any]]:
        return list(self._history[-max(1, int(limit)):])

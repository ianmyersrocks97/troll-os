"""Tests for Native Android Companion MacroPad Deck Protocol (#23, post-Claude-audit)."""
from __future__ import annotations

import pytest

from scaffold.coordinator.macropad_deck import MacroButton, MacroPadDeck


def test_macropad_deck_auth_a9_voice_stop_no_handler_503_and_t2_guards():
    with pytest.raises(ValueError, match="at least 12"):
        MacroPadDeck(pairing_secret="short")

    deck = MacroPadDeck(pairing_secret="local-pair-secret-9999")
    deck.register_button(MacroButton("btn_prune", "Clean Temp", "prune_temp", risk_tier=2))
    called: list[str] = []

    # Without a registered handler, STOP must return 503 (never fake 200!)
    assert deck.press("btn_stop", token="local-pair-secret-9999", input_mode="voice")["status"] == 503

    deck.register_handler("focus_desk", lambda btn, ex: called.append(btn.desk_id) or {"focused": btn.desk_id})
    deck.register_handler("latch_stop", lambda btn, ex: {"stopped": True})
    deck.register_handler("prune_temp", lambda btn, ex: {"pruned": True})
    deck.register_handler("toggle_offline", lambda btn, ex: {"online": True})

    manifest = deck.export_deck_manifest()
    assert manifest["schema"] == "trollos.macropad-deck.v1"
    assert manifest["button_count"] >= 9

    # Bad token + non-ASCII token -> 401 (no TypeError!)
    assert deck.press("btn_craft", token="wrong")["status"] == 401
    assert deck.press("btn_craft", token="tökén-🔥")["status"] == 401

    # Voice mode blocked on normal buttons (403 A9), but ALWAYS allowed on STOP (Charter voice-STOP!)
    assert deck.press("btn_craft", token="local-pair-secret-9999", input_mode="voice")["status"] == 403
    assert deck.press("btn_stop", token="local-pair-secret-9999", input_mode="voice")["ok"] is True

    # Offline Switch toggle is T2 (cannot go online without confirmation)
    assert deck.press("btn_offline", token="local-pair-secret-9999", t2_confirmed=False)["status"] == 403
    assert deck.press("btn_offline", token="local-pair-secret-9999", t2_confirmed=True)["ok"] is True

    # Touch focus_desk -> 200
    r = deck.press("btn_craft", token="local-pair-secret-9999", input_mode="touch")
    assert r["ok"] is True
    assert called == ["craft_workbench"]

    # T2 button blocked without confirmation, succeeds with confirmation
    assert deck.press("btn_prune", token="local-pair-secret-9999", t2_confirmed=False)["status"] == 403
    assert deck.press("btn_prune", token="local-pair-secret-9999", t2_confirmed=True)["ok"] is True

    # STOP latch blocks normal buttons (423), but STOP itself still succeeds (200)
    assert deck.press("btn_craft", token="local-pair-secret-9999", stopped=True)["status"] == 423
    assert deck.press("btn_stop", token="local-pair-secret-9999", stopped=True)["ok"] is True

"""Deterministic offline mocks for Harmonia Step H1 adapters.

Enforces Charter §3B (graceful degradation offline) and Step H1 ('Mocks for every adapter').
No network access, no external process spawning, no telemetry.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

HANDSFREE_LEVEL = "H0"  # Step H1 deterministic offline adapters; H2 voice enters in Focus 4


@dataclass
class MockActivityWatch:
    """Offline stand-in for ActivityWatch localhost:5600."""

    active_app: str = "HexGenieOS"
    switches_last_10m: int = 2
    focus_streak_minutes: int = 25

    def snapshot(self) -> dict[str, Any]:
        return {
            "source": "mock_activitywatch",
            "active_app": self.active_app,
            "switches_last_10m": self.switches_last_10m,
            "focus_streak_minutes": self.focus_streak_minutes,
        }


@dataclass
class MockHomeAssistant:
    """Offline stand-in for Home Assistant ambient lighting."""

    state: str = "calm"
    brightness: int = 180

    def mirror_state(self, blob_state: str) -> dict[str, Any]:
        self.state = blob_state
        return {"source": "mock_home_assistant", "state": self.state, "brightness": self.brightness}


@dataclass
class MockWearable:
    """Offline stand-in for Gadgetbridge/Syncthing wearable metrics (P0)."""

    stress_score: float = 0.25
    data_class: str = "P0"

    def snapshot(self) -> dict[str, Any]:
        return {"source": "mock_wearable", "stress_score": self.stress_score, "data_class": self.data_class}


def make_mock_hive_proposal(
    *,
    pid: str = "prop_mock_1",
    kind: str = "nudge",
    interruption_class: str = "batch",
    risk_tier: int = 0,
    data_class: str = "P2",
    say: str = "Photo batch finished cleanly.",
    rule_id: str = "hive.batch.complete",
    why_plain: str = "Your background photo batch finished all items cleanly.",
    signal_score: float | None = None,
) -> dict[str, Any]:
    """Build a valid §5.3 Proposal from HIVE for membrane tests."""
    prop: dict[str, Any] = {
        "id": pid,
        "source": "hive",
        "kind": kind,
        "interruption_class": interruption_class,
        "risk_tier": risk_tier,
        "data_class": data_class,
        "payload": {"say": say, "why_plain": why_plain, "rule_id": rule_id},
        "provenance": {
            "rule_id": rule_id,
            "why_plain": why_plain,
            "signals": [{"name": "mock", "value": True}],
        },
        "overrides": ["not_now", "too_much", "why"],
    }
    if signal_score is not None:
        prop["signal_score"] = signal_score
    return prop

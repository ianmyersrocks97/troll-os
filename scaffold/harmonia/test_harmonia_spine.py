"""Offline Step H1 Harmonia spine tests.

Verifies Charter §1A-5B, Membrane rules M1-M7, §5.1-5.3, §10.2, and Step H1 Done criteria
with network sockets disabled and zero model calls.
"""
from __future__ import annotations

import socket
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scaffold.harmonia import (  # noqa: E402
    Membrane,
    MockActivityWatch,
    MockHomeAssistant,
    MockWearable,
    check_egress,
    default_registry_entries,
    make_mock_hive_proposal,
    normalize_data_class,
    validate_proposal,
    validate_registry_entry,
)


def _block_sockets(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("network must not be touched by Harmonia Step H1")

    monkeypatch.setattr(socket, "create_connection", denied)


def test_h1_done_criteria_deep_focus_batch_flush_why_and_too_much(tmp_path, monkeypatch):
    _block_sockets(monkeypatch)
    m = Membrane(tmp_path / "harmonia.sqlite", tmp_path / "notes")
    try:
        # 1. Mock deep_focus batches non-critical HIVE proposals (2B)
        m.set_biological_state(mode="deep_focus", solar_phase="day", cycle_minute=30)
        for i in range(10):
            p = make_mock_hive_proposal(
                pid=f"prop_focus_{i}",
                interruption_class="batch",
                say=f"Batch note {i}",
                rule_id="hive.nudge.test",
                why_plain=f"Rule fired for background check {i}.",
            )
            res = m.submit(p)
            assert res["decision"] == "batched"

        assert len(m.list_proposals("delivered")) == 0
        assert len(m.list_proposals("batched")) == 10

        # 2. Transition delivers one finite batch with provenance rows (1A, 2B, 5A)
        flushed = m.flush_transition()
        assert flushed["count"] == 10
        assert flushed["end_of_batch"] is True
        assert len(m.list_proposals("batched")) == 0
        assert len(m.list_proposals("delivered")) == 10

        # 3. "Why?" returns plain-language one-sentence provenance (5A)
        why = m.why()
        assert why is not None
        assert why["rule_id"] == "hive.nudge.test"
        assert "Rule fired" in why["why_plain"]

        # 4. "Too much" raises rule_weight threshold above 1.0 so even max signal_score drops (5B)
        ov = m.override("too_much")
        assert ov["ok"] is True
        assert ov["threshold"] > 1.0
        suppressed = m.submit(
            make_mock_hive_proposal(
                pid="prop_after_too_much",
                interruption_class="timely",
                rule_id="hive.nudge.test",
                why_plain="Should be suppressed immediately after too much.",
                signal_score=1.0,
            )
        )
        assert suppressed["decision"] == "dropped"
        assert suppressed["provenance_id"] is not None
        assert m.why(suppressed["provenance_id"])["action"].endswith(":dropped")

        # 5. Standard §5.3 proposal WITHOUT payload.why_plain preserves exact provenance across flush
        m.set_biological_state(mode="deep_focus", solar_phase="day", cycle_minute=35)
        raw_only = {
            "id": "prop_raw_prov",
            "source": "hive",
            "kind": "digest_item",
            "interruption_class": "digest",
            "risk_tier": 0,
            "data_class": "P2",
            "payload": {"say": "Overnight check finished."},
            "provenance": {
                "rule_id": "hive.overnight.done",
                "why_plain": "Your scheduled overnight run finished cleanly at dawn.",
                "signals": [{"name": "exit_code", "value": 0}],
            },
            "overrides": ["why", "later"],
        }
        assert m.submit(raw_only)["decision"] == "batched"
        m.flush_transition()
        why_raw = m.why()
        assert why_raw is not None
        assert why_raw["rule_id"] == "hive.overnight.done"
        assert why_raw["why_plain"] == "Your scheduled overnight run finished cleanly at dawn."
        assert why_raw["signals"] == [{"name": "exit_code", "value": 0}]
    finally:
        m.close()


def test_membrane_rules_m1_to_m7_and_intent_container(tmp_path, monkeypatch):
    _block_sockets(monkeypatch)
    m = Membrane(tmp_path / "harmonia.sqlite", tmp_path / "notes")
    try:
        # M1: reject non-Proposal payload
        with pytest.raises(ValueError, match="M1"):
            m.submit({"raw": "not a proposal"})

        # M7: reject pull-back mechanics (streaks, countdowns, scarcity)
        bad = make_mock_hive_proposal(pid="prop_streak", say="Don't lose your 5 day streak!")
        with pytest.raises(ValueError, match="M7"):
            validate_proposal(bad)

        # M3: HIVE, override:* spoofs, and arbitrary unknown callers cannot edit biological state or overrides
        with pytest.raises(PermissionError, match="M3"):
            m.set_biological_state(manual_lock=0, actor="hive")
        with pytest.raises(PermissionError, match="M3"):
            m.set_biological_state(manual_lock=0, actor="override:spoof")
        with pytest.raises(PermissionError, match="M3"):
            m.set_biological_state(manual_lock=0, actor="untrusted")
        with pytest.raises(PermissionError, match="M3"):
            m.override("auto_mode", actor="hive")

        # M5 & Defect 3: Manual lock blocks HIVE self-declared critical, allows owner-allowlisted critical;
        # HIVE cannot spoof source='harmonia'; flush_transition respects manual_lock.
        m.override("manual_mode", actor="user")
        timely = m.submit(make_mock_hive_proposal(pid="prop_t", interruption_class="timely"))
        assert timely["decision"] == "batched"
        hive_crit = m.submit(make_mock_hive_proposal(pid="prop_hive_c", interruption_class="critical"))
        assert hive_crit["decision"] == "batched"
        assert m.flush_transition(actor="user")["count"] == 0
        assert len(m.list_proposals("batched")) == 2

        owner_crit = {
            **make_mock_hive_proposal(pid="prop_c", interruption_class="critical", rule_id="safety.emergency"),
            "source": "harmonia",
        }
        with pytest.raises(PermissionError, match="M3"):
            m.submit(owner_crit, actor="hive")
        with pytest.raises(PermissionError, match="M3"):
            m.submit({**owner_crit, "id": "prop_c_def"})  # default actor="hive"
        crit = m.submit(owner_crit, actor="harmonia")
        assert crit["decision"] == "delivered"

        # 2B: deep_focus defers T2/T3 proposals BEFORE prompting; signal_score validates [0, 1] finite
        m.override("auto_mode", actor="user")
        m.flush_transition(actor="user")
        m.set_biological_state(mode="deep_focus", actor="user")
        df_t2 = m.submit(make_mock_hive_proposal(pid="prop_df_t2", interruption_class="timely", risk_tier=2))
        assert df_t2["decision"] == "batched"
        for bad_score in (float("nan"), float("inf"), -0.1, 1.5, True):
            with pytest.raises(ValueError, match="5B"):
                validate_proposal(make_mock_hive_proposal(pid="prop_bad_score", signal_score=bad_score))

        # 5B: not_now defers rule for current cycle and clears on transition
        m.set_biological_state(mode="light_work", actor="user")
        m.flush_transition(actor="user")
        d1 = m.submit(make_mock_hive_proposal(pid="prop_nn1", interruption_class="timely", rule_id="hive.defer.rule"))
        assert d1["decision"] == "delivered"
        m.override("not_now", provenance_id=d1["provenance_id"], actor="user")
        d2 = m.submit(make_mock_hive_proposal(pid="prop_nn2", interruption_class="timely", rule_id="hive.defer.rule"))
        assert d2["decision"] == "batched"
        m.flush_transition(actor="user")
        d3 = m.submit(make_mock_hive_proposal(pid="prop_nn3", interruption_class="timely", rule_id="hive.defer.rule"))
        assert d3["decision"] == "delivered"

        # Risk tiers T2/T3 require confirmation when unlocked and not in deep_focus
        m.flush_transition(actor="user")
        m.set_biological_state(mode="light_work", actor="user")
        t2 = m.submit(make_mock_hive_proposal(pid="prop_t2", interruption_class="timely", risk_tier=2))
        assert t2["decision"] == "awaiting_confirm"
        assert t2["requires_second_factor"] is False
        t3 = m.submit(make_mock_hive_proposal(pid="prop_t3", interruption_class="timely", risk_tier=3))
        assert t3["decision"] == "awaiting_confirm"
        assert t3["requires_second_factor"] is True

        # M4: Stop works immediately with zero model calls
        stop_res = m.override("stop")
        assert stop_res["stopped"] is True
        assert stop_res["model_calls"] == 0

        # 1A + 3A: Intent anchor persists to SQLite and plain Markdown
        anchor = m.start_intent("Wire Focus 2 cleanly", "All H1 and Focus 2 tests pass")
        note_path = Path(anchor["note_path"])
        assert note_path.is_file()
        assert "Wire Focus 2 cleanly" in note_path.read_text(encoding="utf-8")
        closed = m.close_intent(anchor["id"], "done")
        assert closed["outcome"] == "done"
        assert m.active_intent() is None
    finally:
        m.close()


def test_egress_gate_and_mocks_and_registry(tmp_path):
    # 5.1: untagged defaults strictly to P0
    assert normalize_data_class(None) == "P0"
    assert normalize_data_class("") == "P0"
    with pytest.raises(ValueError):
        normalize_data_class("P9")

    # Local accepts P0/P1/P2
    for dc in (None, "P0", "P1", "P2"):
        assert check_egress("local-vlm", dc, is_local=True) in ("P0", "P1", "P2")

    # Remote refuses untagged / P0 and un-opted P1, caps P2 and P0 routes against P1, and requires provenance for P1
    with pytest.raises(PermissionError):
        check_egress("remote-free", None, is_local=False)
    with pytest.raises(PermissionError):
        check_egress("remote-free", "P0", is_local=False)
    with pytest.raises(PermissionError):
        check_egress("remote-free", "P1", is_local=False, opted_in_p1=False)
    for bad_cap in ("P2", "P0", ""):
        with pytest.raises(PermissionError):
            check_egress("remote-free", "P1", is_local=False, route_max_class=bad_cap, opted_in_p1=True)
    with pytest.raises(PermissionError, match="provenance"):
        check_egress("remote-optin", "P1", is_local=False, route_max_class="P1", opted_in_p1=True)

    m = Membrane(tmp_path / "egress_prov.sqlite", tmp_path / "notes")
    try:
        assert (
            check_egress("remote-optin", "P1", is_local=False, route_max_class="P1", opted_in_p1=True, membrane=m)
            == "P1"
        )
        eg_why = m.why()
        assert eg_why is not None and eg_why["rule_id"] == "egress.p1_opt_in"
    finally:
        m.close()
    assert check_egress("remote-free", "P2", is_local=False) == "P2"

    # Mocks work completely offline
    assert MockActivityWatch().snapshot()["source"] == "mock_activitywatch"
    assert MockHomeAssistant().mirror_state("listening")["state"] == "listening"
    assert MockWearable().snapshot()["data_class"] == "P0"

    # Registry entries satisfy §10.2
    entries = default_registry_entries()
    assert len(entries) >= 5
    with pytest.raises(ValueError, match="10.2"):
        validate_registry_entry({"id": "bad", "role_id": "craft", "emits_provenance": False})

"""Tests for the Python focus_manifest validator, compiler, and Charter A9 Tier 2 preview."""
from __future__ import annotations

from pathlib import Path

import pytest

from scaffold.coordinator import focus_manifest as fm


def test_compile_and_build_refocus_plan_respects_a9():
    plan = fm.build_refocus_plan("Family budgeting, vacation photo cleanup, and light recipes")
    manifest = plan["manifest"]
    assert manifest["manifest_version"] == "1.0"
    assert "finance_hub" in manifest["sectors_promoted"]
    assert "media_studio" in manifest["sectors_promoted"]
    assert "kitchen_board" in manifest["sectors_promoted"]
    assert set(manifest["sectors_promoted"]).isdisjoint(manifest["sectors_hibernated"])

    ids = {p["id"] for p in manifest["packages_to_pull"]}
    assert "org.gnucash.GnuCash" in ids
    assert "org.darktable.Darktable" in ids
    assert "voice_timer_and_recipe_readout" in manifest["trolley_pinned_skills"]

    t1 = plan["tier1_changes"]
    assert t1["reversible"] is True
    assert t1["undo"] == "one_click_local_undo"

    t2 = plan["tier2_proposal_preview"]
    assert t2["requires_approval"] is True
    assert t2["can_approve_t2"] is False
    assert t2["can_approve_by_voice"] is False
    assert t2["can_approve_by_gesture"] is False
    assert t2["auto_download"] is False
    assert t2["rollback_boundary"] == "atomic_sector_snapshot"


def test_validate_focus_manifest_rejects_injection_and_overlap():
    base = fm.compile_focus_manifest("budgeting")
    bad_cases = [
        None,
        {**base, "manifest_version": "2.0"},
        {**base, "profile_id": "bad;id"},
        {**base, "focus_scope": "everything"},
        {**base, "focus_scope": ["specific"]},
        {**base, "focus_scope": {"a": 1}},
        {**base, "user_intent": "bad\x00text"},
        {**base, "user_intent": "\ufeffbom text"},
        {**base, "user_intent": "😀" * 281},
        {**base, "sectors_promoted": []},
        {**base, "sectors_hibernated": [base["sectors_promoted"][0]]},
        {**base, "packages_to_pull": [{"id": "org.app;whoami", "source": "flatpak", "assigned_sector": "finance_hub", "archetype_prop": "ledger_desk"}]},
        {**base, "packages_to_pull": [{"id": "com.evil.Miner", "source": "oci", "assigned_sector": "finance_hub", "archetype_prop": "ledger_desk"}]},
        {**base, "packages_to_pull": [{"id": "org.gnucash.GnuCash", "source": "oci", "assigned_sector": "finance_hub", "archetype_prop": "ledger_desk"}]},
        {**base, "packages_to_pull": [{"id": "org.gnucash.GnuCash", "source": ["flatpak"], "assigned_sector": "finance_hub", "archetype_prop": "ledger_desk"}]},
        {**base, "packages_to_pull": [{"id": "org.gnucash.GnuCash", "source": "bash", "assigned_sector": "finance_hub", "archetype_prop": "ledger_desk"}]},
        {**base, "trolley_pinned_skills": ["bad skill!"]},
    ]
    for bad in bad_cases:
        with pytest.raises(ValueError):
            fm.validate_focus_manifest(bad)

    with pytest.raises(ValueError):
        fm.compile_focus_manifest("budgeting", profile_id=["bad"])  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        fm.compile_focus_manifest("budgeting", focus_scope={"a": 1})  # type: ignore[arg-type]

    emoji_ok = fm.validate_focus_manifest({**base, "user_intent": "😀" * 280})
    assert len(emoji_ok["user_intent"]) == 280
    assert base["sectors_hibernated"] == sorted(base["sectors_hibernated"])


def test_focus_manifest_has_no_em_dashes():
    txt = Path(fm.__file__).read_text(encoding="utf-8")
    assert "\u2014" not in txt

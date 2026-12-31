"""Tests for editable Markdown briefing profiles and Morning Briefing synthesizer (#16)."""
from __future__ import annotations

from pathlib import Path

from scaffold.learning.briefing_profiles import (
    load_or_create_profile,
    parse_briefing_profile,
    synthesize_morning_briefing,
)


def test_parse_and_synthesize_briefing_profile(tmp_path: Path):
    profile_path = tmp_path / "Briefing_Profile.md"
    prof = load_or_create_profile(profile_path)
    assert profile_path.is_file()
    assert prof["window_hours"] == 24
    assert prof["max_items_per_topic"] == 5
    assert len(prof["topics"]) == 4

    out_path = tmp_path / "Morning_Briefing.md"
    res = synthesize_morning_briefing(
        profile=prof,
        journal_summaries=[
            {
                "desk_id": "craft_workbench",
                "seat": "Hephaestus",
                "recent": ["Built watertight 3D mesh for World Tree kiosk"],
            },
            {
                "desk_id": "archive_vault",
                "seat": "The Chronicler",
                "recent": ["Verified Restic backup and WireGuard pins"],
            },
        ],
        open_blockers=[
            {"topic": "lan-caddy", "sender": "athena", "body": "Confirm Caddy CA trust on phone"}
        ],
        annotation_hints={
            "recent_corrections": [
                {"desk_id": "wall_board", "task_id": "t-9", "rating": "needs_fix", "correction": "Add rollback check to plan"}
            ]
        },
        sleep_job_lines=["- light_sleep: 2 finished, 0 failed"],
        output_path=out_path,
        now=1798740000.0,
    )
    assert res["ok"] is True
    assert res["blocker_count"] == 1
    assert res["matched_items"] == 3
    md = out_path.read_text(encoding="utf-8")
    assert "## Needs You / Open Blockers" in md
    assert "Home Ecosystem & Safety (high)" in md
    assert "3D, Media & Forge Builds (normal)" in md
    assert "Planning & Reviews (normal)" in md
    assert "light_sleep: 2 finished" in md


def test_custom_editable_markdown_profile():
    custom = (
        "# My Custom Profile\n\n"
        "## Cadence\n- Window: 12h\n- Max items per topic: 2\n\n"
        "## Topics\n- Custom Audio | priority=high | desk=media_console | keywords=stem,mix\n"
    )
    prof = parse_briefing_profile(custom)
    assert prof["window_hours"] == 12
    assert prof["max_items_per_topic"] == 2
    assert prof["topics"][0].name == "Custom Audio"
    assert prof["topics"][0].keywords == ("stem", "mix")

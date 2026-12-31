"""Tests for persistent Pantheon work journals (#12) and TopicBoard over real NeedsYouQueue (#7)."""
from __future__ import annotations

from pathlib import Path

import pytest

from scaffold.coordinator.work_journals import DeskWorkJournal, TopicBoard
from scaffold.v4_governance.needs_you_and_sensors import NeedsYouQueue


def test_desk_work_journal_persists_markdown_sanitizes_newlines_and_summarizes(tmp_path: Path):
    j = DeskWorkJournal(tmp_path / "journals")
    r1 = j.append_entry(
        desk_id="craft_workbench",
        task_id="task-42",
        summary="Built watertight gear mesh and ran Trimesh checks",
        software="Trimesh 3D Studio\n- injected line",
        status="done",
        artifacts=["/tmp/secret/gear.glb"],
        next_step="Hand off to light_table for turntable render",
        at=1798740000.0,
    )
    assert r1["ok"] is True
    assert r1["seat"] == "Hephaestus"
    text = j.read_recent("craft_workbench")
    assert "Craft Workbench Work Journal" in text
    assert "`gear.glb`" in text
    assert "/tmp/secret" not in text
    assert "Software: `Trimesh 3D Studio - injected line`" in text

    summary = j.summarize_all()
    assert len(summary) == 1
    assert summary[0]["desk_id"] == "craft_workbench"
    assert summary[0]["entry_count"] == 1


def test_topic_board_escalates_into_real_needs_you_queue(tmp_path: Path):
    real_queue = NeedsYouQueue(tmp_path / "needs_you.sqlite3")
    board = TopicBoard(tmp_path / "board.jsonl", needs_you_queue=real_queue)
    board.post(topic="release-prep", sender="hephaestus", body="Unit tests green", kind="status", at=100.0)
    esc = board.post(
        topic="release-prep",
        sender="athena",
        body="Need owner confirmation before enabling LAN Caddy",
        kind="needs_you",
        priority="high",
        at=110.0,
    )
    assert esc["escalated_to_needs_you"] is True

    # Verify the item ACTUALLY landed in the real SQLite NeedsYouQueue!
    pending = real_queue.list_items(state="pending")
    assert len(pending) == 1
    assert pending[0]["urgent"] is True
    assert "LAN Caddy" in pending[0]["question"]
    assert len(board.open_blockers()) == 1

    # Resolving the topic clears the open blocker
    board.post(topic="release-prep", sender="ian", body="Approved", kind="resolved", at=120.0)
    assert board.open_blockers() == []

    with pytest.raises(ValueError, match="kind must be"):
        board.post(topic="x", sender="a", body="hi", kind="unknown_kind")

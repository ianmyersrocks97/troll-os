"""Tests for COMP-05 TaskUndoJournal."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from scaffold.durable.task_undo import JournalSizeError, TaskUndoJournal, UndoConflictError


def test_multifile_modify_create_and_undo_restores_exact_bytes(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    a = ws / "a.txt"
    b = ws / "sub" / "b.txt"
    b.parent.mkdir()
    a.write_bytes(b"original-a")
    b.write_bytes(b"original-b")
    c = ws / "new.txt"

    j = TaskUndoJournal(tmp_path / "journal", ws)
    snap = j.snapshot_before("task-01", [a, b], created_paths=[c], external_effects=["email:sent-1"])
    assert snap["snapshot_files"] == 2 and snap["declared_created"] == 1

    a.write_bytes(b"changed-a")
    b.write_bytes(b"changed-b")
    c.write_bytes(b"created-c")
    j.commit_after("task-01")

    with pytest.raises(PermissionError, match="M3"):
        j.undo("task-01", actor="hive")

    res = j.undo("task-01", actor="user")
    assert res["ok"] is True
    assert a.read_bytes() == b"original-a"
    assert b.read_bytes() == b"original-b"
    assert not c.exists()
    assert res["external_effects_undone"] is False
    assert "cannot be undone" in res["non_reversible_notice"]


def test_user_edit_after_task_refuses_undo_without_overwriting(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    f = ws / "doc.md"
    f.write_text("v1", encoding="utf-8")

    j = TaskUndoJournal(tmp_path / "journal", ws)
    j.snapshot_before("task-02", [f])
    f.write_text("v2-task", encoding="utf-8")
    j.commit_after("task-02")

    f.write_text("v3-user-edit", encoding="utf-8")
    with pytest.raises(UndoConflictError) as exc_info:
        j.undo("task-02", actor="user")
    assert exc_info.value.conflicts[0]["rel_path"] == "doc.md"
    assert f.read_text(encoding="utf-8") == "v3-user-edit"


def test_size_cap_and_traversal_refused(tmp_path: Path, monkeypatch):
    from scaffold.durable import task_undo as tu

    ws = tmp_path / "ws"
    ws.mkdir()
    big = ws / "big.bin"
    big.write_bytes(b"x" * 1024)

    j = TaskUndoJournal(tmp_path / "journal", ws, max_journal_bytes=512)
    with pytest.raises(JournalSizeError):
        j.snapshot_before("task-big", [big])

    with pytest.raises(PermissionError):
        j.snapshot_before("task-esc", ["../escape.txt"])

    # Unconditional reparse-point / link refusal test on all platforms.
    normal = ws / "rep.txt"
    normal.write_text("hi", encoding="utf-8")
    monkeypatch.setattr(tu, "_is_link", lambda p: Path(p) == normal)
    with pytest.raises(PermissionError, match="symlink/junction"):
        j.snapshot_before("task-reparse", [normal])


def test_symlink_refused(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    outside = tmp_path / "out.txt"
    outside.write_text("outside", encoding="utf-8")
    link = ws / "link.txt"
    try:
        os.symlink(outside, link)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable on this host: {exc}")
    j = TaskUndoJournal(tmp_path / "journal", ws)
    with pytest.raises(PermissionError):
        j.snapshot_before("task-sym", [link])


def test_created_path_collisions_corrupt_blob_and_partial_undo_retry(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    existing = ws / "keep.txt"
    existing.write_bytes(b"precious-user-data")
    a = ws / "a.txt"
    b = ws / "b.txt"
    a.write_bytes(b"orig-a")
    b.write_bytes(b"orig-b")

    j = TaskUndoJournal(tmp_path / "journal", ws)

    # Pre-existing file declared in created_paths is refused (never deleted without backup).
    with pytest.raises(FileExistsError):
        j.snapshot_before("t-pre", [], created_paths=[existing])

    # Overlap between target_paths and created_paths is refused.
    with pytest.raises(ValueError, match="overlaps"):
        j.snapshot_before("t-overlap", [a], created_paths=[a])

    # Undeclared created_paths in commit_after is refused.
    new_ok = ws / "new_ok.txt"
    j.snapshot_before("t-commit", [a], created_paths=[new_ok])
    existing2 = ws / "surprise.txt"
    existing2.write_bytes(b"do-not-delete")
    with pytest.raises(ValueError, match="not declared"):
        j.commit_after("t-commit", created_paths=[existing2])

    # Corrupted blob raises BEFORE overwriting ANY target file.
    j.snapshot_before("t-corrupt", [a, b])
    a.write_bytes(b"post-a")
    b.write_bytes(b"post-b")
    j.commit_after("t-corrupt")
    blobs = sorted((tmp_path / "journal" / "t-corrupt" / "blobs").glob("*.bak"))
    blobs[1].write_bytes(b"CORRUPTED-GARBAGE")
    with pytest.raises(RuntimeError, match="integrity"):
        j.undo("t-corrupt", actor="user")
    assert a.read_bytes() == b"post-a" and b.read_bytes() == b"post-b"

    # Partial interrupted undo retries cleanly without UndoConflictError.
    a2 = ws / "a2.txt"
    b2 = ws / "b2.txt"
    c2 = ws / "c2.txt"
    a2.write_bytes(b"v1-a")
    b2.write_bytes(b"v1-b")
    j.snapshot_before("t-retry", [a2, b2], created_paths=[c2])
    a2.write_bytes(b"v2-a")
    b2.write_bytes(b"v2-b")
    c2.write_bytes(b"v2-c")
    j.commit_after("t-retry")
    # Simulate prior undo having restored a2 and removed c2 before crashing.
    a2.write_bytes(b"v1-a")
    c2.unlink()
    res = j.undo("t-retry", actor="user")
    assert res["ok"] is True
    assert a2.read_bytes() == b"v1-a" and b2.read_bytes() == b"v1-b" and not c2.exists()

    # N5: repeated commit_after is refused (cannot re-baseline later user edits).
    u = ws / "u.txt"
    u.write_bytes(b"ORIG")
    j.snapshot_before("t-once", [u])
    u.write_bytes(b"TASK")
    j.commit_after("t-once")
    u.write_bytes(b"USER")
    with pytest.raises(RuntimeError, match="already committed"):
        j.commit_after("t-once")
    with pytest.raises(UndoConflictError):
        j.undo("t-once", actor="user")
    assert u.read_bytes() == b"USER"

    # N5: repeated undo on an already-undone task is a no-op and never deletes recreated user files.
    c2.write_bytes(b"v2-c")
    noop = j.undo("t-retry", actor="user")
    assert noop["ok"] is True and noop["already_undone"] is True and noop["removed"] == []
    assert c2.read_bytes() == b"v2-c"

    # Mode recorded in manifest.
    manifest = __import__("json").loads((tmp_path / "journal" / "t-once" / "manifest.json").read_text(encoding="utf-8"))
    assert isinstance(manifest["entries"][0]["pre_mode"], int)

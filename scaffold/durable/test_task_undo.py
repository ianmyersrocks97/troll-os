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


def test_concurrent_edit_during_before_write_refuses_modify_and_create_undo(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    doc = ws / "doc.txt"
    doc.write_bytes(b"v1-original")
    created = ws / "created.txt"

    j = TaskUndoJournal(tmp_path / "journal", ws)
    j.snapshot_before("t-race-mod", [doc])
    doc.write_bytes(b"v2-task")
    j.commit_after("t-race-mod")

    def _edit_mid_undo():
        doc.write_bytes(b"v3-concurrent-user-edit")

    with pytest.raises(UndoConflictError):
        j.undo("t-race-mod", actor="user", before_write=_edit_mid_undo)
    assert doc.read_bytes() == b"v3-concurrent-user-edit"

    j.snapshot_before("t-race-create", [], created_paths=[created])
    created.write_bytes(b"task-created-bytes")
    j.commit_after("t-race-create")

    def _edit_created_mid_undo():
        created.write_bytes(b"user-edited-created-file")

    with pytest.raises(UndoConflictError):
        j.undo("t-race-create", actor="user", before_write=_edit_created_mid_undo)
    assert created.read_bytes() == b"user-edited-created-file"


def test_mid_phase3_conflict_rolls_back_and_reports_partial_errors(tmp_path: Path, monkeypatch):
    from scaffold.durable import task_undo as tu

    ws = tmp_path / "ws"
    ws.mkdir()
    a = ws / "a.txt"
    b = ws / "b.txt"
    a.write_bytes(b"v1-a")
    b.write_bytes(b"v1-b")

    j = TaskUndoJournal(tmp_path / "journal", ws)
    j.snapshot_before("t-mid-rb", [a, b])
    a.write_bytes(b"v2-a")
    b.write_bytes(b"v2-b")
    j.commit_after("t-mid-rb")

    orig_atomic = tu._atomic_write_bytes
    triggered = {"done": False}

    def _mutate_b_after_a(dest: Path, data: bytes, *, mode: int | None = None) -> None:
        orig_atomic(dest, data, mode=mode)
        if not triggered["done"] and Path(dest) == a.resolve():
            triggered["done"] = True
            b.write_bytes(b"v3-user-b")

    monkeypatch.setattr(tu, "_atomic_write_bytes", _mutate_b_after_a)
    with pytest.raises(UndoConflictError) as exc_info:
        j.undo("t-mid-rb", actor="user")
    exc = exc_info.value
    assert exc.partial is False
    assert exc.restored == []
    assert exc.removed == []
    assert exc.rolled_back == ["a.txt"]
    assert exc.rollback_errors == []
    assert exc.conflicts[0]["rel_path"] == "b.txt"
    assert a.read_bytes() == b"v2-a"
    assert b.read_bytes() == b"v3-user-b"

    # Non-rollbackable case: a2 is concurrently modified before rollback runs.
    a2 = ws / "a2.txt"
    b2 = ws / "b2.txt"
    a2.write_bytes(b"v1-a2")
    b2.write_bytes(b"v1-b2")
    j.snapshot_before("t-mid-partial", [a2, b2])
    a2.write_bytes(b"v2-a2")
    b2.write_bytes(b"v2-b2")
    j.commit_after("t-mid-partial")

    triggered2 = {"wrote": False, "mutated": False}
    orig_sha = tu._sha256_file

    def _mark_after_a2_write(dest: Path, data: bytes, *, mode: int | None = None) -> None:
        orig_atomic(dest, data, mode=mode)
        if Path(dest) == a2.resolve():
            triggered2["wrote"] = True

    def _mutate_after_a2_verified(path: Path) -> str:
        digest = orig_sha(path)
        if triggered2["wrote"] and not triggered2["mutated"] and Path(path) == a2.resolve():
            triggered2["mutated"] = True
            a2.write_bytes(b"v4-concurrent-a2")
            b2.write_bytes(b"v3-user-b2")
        return digest

    monkeypatch.setattr(tu, "_atomic_write_bytes", _mark_after_a2_write)
    monkeypatch.setattr(tu, "_sha256_file", _mutate_after_a2_verified)
    with pytest.raises(UndoConflictError) as exc_info2:
        j.undo("t-mid-partial", actor="user")
    exc2 = exc_info2.value
    assert exc2.partial is True
    assert exc2.restored == ["a2.txt"]
    assert exc2.removed == []
    assert exc2.rolled_back == []
    assert len(exc2.rollback_errors) == 1
    assert exc2.rollback_errors[0]["rel_path"] == "a2.txt"
    assert a2.read_bytes() == b"v4-concurrent-a2"
    assert b2.read_bytes() == b"v3-user-b2"


def test_verify_window_concurrent_edit_rolls_back_as_conflict(tmp_path: Path, monkeypatch):
    from scaffold.durable import task_undo as tu

    ws = tmp_path / "ws"
    ws.mkdir()
    a3 = ws / "a3.txt"
    b3 = ws / "b3.txt"
    a3.write_bytes(b"v1-a3")
    b3.write_bytes(b"v1-b3")

    j = TaskUndoJournal(tmp_path / "journal", ws)
    j.snapshot_before("t-verify-win", [a3, b3])
    a3.write_bytes(b"v2-a3")
    b3.write_bytes(b"v2-b3")
    j.commit_after("t-verify-win")

    orig_atomic = tu._atomic_write_bytes
    triggered = {"done": False}

    def _corrupt_b3_before_verify(dest: Path, data: bytes, *, mode: int | None = None) -> None:
        orig_atomic(dest, data, mode=mode)
        if not triggered["done"] and Path(dest) == b3.resolve():
            triggered["done"] = True
            b3.write_bytes(b"v3-concurrent-during-verify")

    monkeypatch.setattr(tu, "_atomic_write_bytes", _corrupt_b3_before_verify)
    with pytest.raises(UndoConflictError) as exc_info:
        j.undo("t-verify-win", actor="user")
    exc = exc_info.value
    assert exc.partial is False
    assert exc.restored == []
    assert exc.removed == []
    assert exc.rolled_back == ["a3.txt"]
    assert exc.rollback_errors == []
    assert exc.conflicts[0]["rel_path"] == "b3.txt"
    assert a3.read_bytes() == b"v2-a3"
    assert b3.read_bytes() == b"v3-concurrent-during-verify"


def test_task_deleted_file_rollback_and_partial_error(tmp_path: Path, monkeypatch):
    from scaffold.durable import task_undo as tu

    ws = tmp_path / "ws"
    ws.mkdir()
    j = TaskUndoJournal(tmp_path / "journal", ws)
    orig_atomic = tu._atomic_write_bytes
    orig_sha = tu._sha256_file

    # Clean rollback: a4 was deleted by task (live_bytes is None), recreated by undo, then unlinked on b4 conflict.
    a4 = ws / "a4.txt"
    b4 = ws / "b4.txt"
    a4.write_bytes(b"v1-a4")
    b4.write_bytes(b"v1-b4")
    j.snapshot_before("t-del-rb", [a4, b4])
    a4.unlink()
    b4.write_bytes(b"v2-b4")
    j.commit_after("t-del-rb")

    triggered = {"done": False}

    def _mutate_b4_after_a4_recreate(dest: Path, data: bytes, *, mode: int | None = None) -> None:
        orig_atomic(dest, data, mode=mode)
        if not triggered["done"] and Path(dest) == a4.resolve():
            triggered["done"] = True
            b4.write_bytes(b"v3-user-b4")

    monkeypatch.setattr(tu, "_atomic_write_bytes", _mutate_b4_after_a4_recreate)
    with pytest.raises(UndoConflictError) as exc_info:
        j.undo("t-del-rb", actor="user")
    exc = exc_info.value
    assert exc.partial is False
    assert exc.restored == []
    assert exc.removed == []
    assert exc.rolled_back == ["a4.txt"]
    assert exc.rollback_errors == []
    assert not a4.exists()
    assert b4.read_bytes() == b"v3-user-b4"

    # Reset monkeypatches before non-rollbackable case.
    monkeypatch.setattr(tu, "_atomic_write_bytes", orig_atomic)
    monkeypatch.setattr(tu, "_sha256_file", orig_sha)

    a5 = ws / "a5.txt"
    b5 = ws / "b5.txt"
    a5.write_bytes(b"v1-a5")
    b5.write_bytes(b"v1-b5")
    j.snapshot_before("t-del-partial", [a5, b5])
    a5.unlink()
    b5.write_bytes(b"v2-b5")
    j.commit_after("t-del-partial")

    triggered2 = {"wrote": False, "mutated": False}

    def _mark_after_a5_write(dest: Path, data: bytes, *, mode: int | None = None) -> None:
        orig_atomic(dest, data, mode=mode)
        if Path(dest) == a5.resolve():
            triggered2["wrote"] = True

    def _mutate_after_a5_verified(path: Path) -> str:
        digest = orig_sha(path)
        if triggered2["wrote"] and not triggered2["mutated"] and Path(path) == a5.resolve():
            triggered2["mutated"] = True
            a5.write_bytes(b"v4-user-recreated-a5")
            b5.write_bytes(b"v3-user-b5")
        return digest

    monkeypatch.setattr(tu, "_atomic_write_bytes", _mark_after_a5_write)
    monkeypatch.setattr(tu, "_sha256_file", _mutate_after_a5_verified)
    with pytest.raises(UndoConflictError) as exc_info2:
        j.undo("t-del-partial", actor="user")
    exc2 = exc_info2.value
    assert exc2.partial is True
    assert exc2.restored == ["a5.txt"]
    assert exc2.removed == []
    assert exc2.rolled_back == []
    assert len(exc2.rollback_errors) == 1
    assert exc2.rollback_errors[0]["rel_path"] == "a5.txt"
    assert a5.read_bytes() == b"v4-user-recreated-a5"
    assert b5.read_bytes() == b"v3-user-b5"


def test_rollback_unlink_window_preserves_concurrent_save_before_stage(tmp_path: Path, monkeypatch):
    from scaffold.durable import task_undo as tu

    ws = tmp_path / "ws"
    ws.mkdir()
    a = ws / "a.txt"
    b = ws / "b.txt"
    a.write_bytes(b"v1-a")
    b.write_bytes(b"v1-b")

    j = TaskUndoJournal(tmp_path / "journal", ws)
    j.snapshot_before("t-rb-unlink-before", [a, b])
    a.unlink()
    b.write_bytes(b"v2-b")
    j.commit_after("t-rb-unlink-before")

    orig_atomic = tu._atomic_write_bytes
    orig_sha = tu._sha256_file
    state = {"b_mutated": False, "a_saved": False}

    def _mutate_b_after_a_recreate(dest: Path, data: bytes, *, mode: int | None = None) -> None:
        orig_atomic(dest, data, mode=mode)
        if not state["b_mutated"] and Path(dest) == a.resolve():
            state["b_mutated"] = True
            b.write_bytes(b"v3-user-b")

    def _save_a_before_stage(path: Path) -> str:
        digest = orig_sha(path)
        if state["b_mutated"] and not state["a_saved"] and Path(path) == a.resolve():
            state["a_saved"] = True
            a.write_bytes(b"v5-user-save-before-unlink")
        return digest

    monkeypatch.setattr(tu, "_atomic_write_bytes", _mutate_b_after_a_recreate)
    monkeypatch.setattr(tu, "_sha256_file", _save_a_before_stage)
    with pytest.raises(UndoConflictError) as exc_info:
        j.undo("t-rb-unlink-before", actor="user")
    exc = exc_info.value
    assert state["a_saved"] is True
    assert exc.partial is True
    assert exc.restored == ["a.txt"]
    assert exc.rolled_back == []
    assert exc.rollback_errors == [{"rel_path": "a.txt", "reason": "modified_before_rollback"}]
    assert a.read_bytes() == b"v5-user-save-before-unlink"
    assert b.read_bytes() == b"v3-user-b"
    assert not any(p.name.startswith(".undo-") for p in ws.iterdir())


def test_rollback_unlink_window_preserves_concurrent_save_after_stage(tmp_path: Path, monkeypatch):
    from scaffold.durable import task_undo as tu

    ws = tmp_path / "ws"
    ws.mkdir()
    a = ws / "a.txt"
    b = ws / "b.txt"
    a.write_bytes(b"v1-a")
    b.write_bytes(b"v1-b")

    j = TaskUndoJournal(tmp_path / "journal", ws)
    j.snapshot_before("t-rb-unlink-after", [a, b])
    a.unlink()
    b.write_bytes(b"v2-b")
    j.commit_after("t-rb-unlink-after")

    orig_atomic = tu._atomic_write_bytes
    orig_stage = tu._stage_move
    state = {"b_mutated": False, "a_saved": False}

    def _mutate_b_after_a_recreate(dest: Path, data: bytes, *, mode: int | None = None) -> None:
        orig_atomic(dest, data, mode=mode)
        if not state["b_mutated"] and Path(dest) == a.resolve():
            state["b_mutated"] = True
            b.write_bytes(b"v3-user-b")

    def _save_a_after_stage(src: Path) -> Path | None:
        staged = orig_stage(src)
        if state["b_mutated"] and not state["a_saved"] and Path(src) == a.resolve():
            state["a_saved"] = True
            a.write_bytes(b"v6-user-save-after-stage")
        return staged

    monkeypatch.setattr(tu, "_atomic_write_bytes", _mutate_b_after_a_recreate)
    monkeypatch.setattr(tu, "_stage_move", _save_a_after_stage)
    with pytest.raises(UndoConflictError) as exc_info:
        j.undo("t-rb-unlink-after", actor="user")
    exc = exc_info.value
    assert state["a_saved"] is True
    assert exc.partial is True
    assert exc.restored == ["a.txt"]
    assert exc.rolled_back == []
    assert exc.rollback_errors == [{"rel_path": "a.txt", "reason": "recreated_before_rollback"}]
    assert a.read_bytes() == b"v6-user-save-after-stage"
    assert b.read_bytes() == b"v3-user-b"
    assert not any(p.name.startswith(".undo-") for p in ws.iterdir())


def test_rollback_replace_and_create_windows_preserve_concurrent_saves(tmp_path: Path, monkeypatch):
    from scaffold.durable import task_undo as tu

    ws = tmp_path / "ws"
    ws.mkdir()
    j = TaskUndoJournal(tmp_path / "journal", ws)
    orig_atomic = tu._atomic_write_bytes
    orig_sha = tu._sha256_file
    orig_stage = tu._stage_move
    orig_place = tu._place_no_clobber

    # Part A: modify rollback with prev_bytes is not None preserves save between pre-check and stage.
    a = ws / "a.txt"
    b = ws / "b.txt"
    a.write_bytes(b"v1-a")
    b.write_bytes(b"v1-b")
    j.snapshot_before("t-rb-replace", [a, b])
    a.write_bytes(b"v2-a")
    b.write_bytes(b"v2-b")
    j.commit_after("t-rb-replace")

    state_a = {"b_mutated": False, "a_saved": False}

    def _mutate_b_after_a_restore(dest: Path, data: bytes, *, mode: int | None = None) -> None:
        orig_atomic(dest, data, mode=mode)
        if not state_a["b_mutated"] and Path(dest) == a.resolve():
            state_a["b_mutated"] = True
            b.write_bytes(b"v3-user-b")

    def _save_a_before_replace(path: Path) -> str:
        digest = orig_sha(path)
        if state_a["b_mutated"] and not state_a["a_saved"] and Path(path) == a.resolve():
            state_a["a_saved"] = True
            a.write_bytes(b"v5-user-save-before-replace")
        return digest

    monkeypatch.setattr(tu, "_atomic_write_bytes", _mutate_b_after_a_restore)
    monkeypatch.setattr(tu, "_sha256_file", _save_a_before_replace)
    with pytest.raises(UndoConflictError) as exc_info_a:
        j.undo("t-rb-replace", actor="user")
    exc_a = exc_info_a.value
    assert state_a["a_saved"] is True
    assert exc_a.partial is True
    assert exc_a.restored == ["a.txt"]
    assert exc_a.rolled_back == []
    assert exc_a.rollback_errors == [{"rel_path": "a.txt", "reason": "modified_before_rollback"}]
    assert a.read_bytes() == b"v5-user-save-before-replace"
    assert b.read_bytes() == b"v3-user-b"
    assert not any(p.name.startswith(".undo-") for p in ws.iterdir())

    # Reset hooks before Part B.
    monkeypatch.setattr(tu, "_atomic_write_bytes", orig_atomic)
    monkeypatch.setattr(tu, "_sha256_file", orig_sha)

    # Part B: create rollback refuses to clobber a concurrently recreated file.
    c = ws / "c.txt"
    c2 = ws / "c2.txt"
    j.snapshot_before("t-rb-create", [], created_paths=[c, c2])
    c.write_bytes(b"task-created-c")
    c2.write_bytes(b"task-created-c2")
    j.commit_after("t-rb-create")

    state_c = {"c2_mutated": False, "c_recreated": False}

    def _mutate_c2_after_c_staged(src: Path) -> Path | None:
        staged = orig_stage(src)
        if not state_c["c2_mutated"] and Path(src) == c.resolve():
            state_c["c2_mutated"] = True
            c2.write_bytes(b"v3-user-c2")
        return staged

    def _recreate_c_before_place(staged: Path, dest: Path) -> bool:
        if state_c["c2_mutated"] and not state_c["c_recreated"] and Path(dest) == c.resolve():
            state_c["c_recreated"] = True
            c.write_bytes(b"v5-user-recreated-c")
        return orig_place(staged, dest)

    monkeypatch.setattr(tu, "_stage_move", _mutate_c2_after_c_staged)
    monkeypatch.setattr(tu, "_place_no_clobber", _recreate_c_before_place)
    with pytest.raises(UndoConflictError) as exc_info_c:
        j.undo("t-rb-create", actor="user")
    exc_c = exc_info_c.value
    assert state_c["c_recreated"] is True
    assert exc_c.partial is True
    assert exc_c.removed == ["c.txt"]
    assert exc_c.rolled_back == []
    assert exc_c.rollback_errors == [{"rel_path": "c.txt", "reason": "recreated_before_rollback"}]
    assert c.read_bytes() == b"v5-user-recreated-c"
    assert c2.read_bytes() == b"v3-user-c2"
    assert not any(p.name.startswith(".undo-") for p in ws.iterdir())


def test_open_writable_handle_blocks_staged_deletion_across_rollback_and_create(tmp_path: Path, monkeypatch):
    from scaffold.durable import task_undo as tu

    handles = []
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.WriteFile.argtypes = [
            wintypes.HANDLE,
            wintypes.LPCVOID,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPVOID,
        ]
        k32.WriteFile.restype = wintypes.BOOL
        k32.SetFilePointer.argtypes = [wintypes.HANDLE, wintypes.LONG, ctypes.POINTER(wintypes.LONG), wintypes.DWORD]
        k32.SetFilePointer.restype = wintypes.DWORD
        k32.SetEndOfFile.argtypes = [wintypes.HANDLE]
        k32.SetEndOfFile.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL

        generic_rw = 0x80000000 | 0x40000000
        share_all = 0x1 | 0x2 | 0x4
        open_existing = 3
        attr_normal = 0x80
        invalid = wintypes.HANDLE(-1).value

        def _open_rw_share_all(p: Path):
            h = k32.CreateFileW(str(p), generic_rw, share_all, None, open_existing, attr_normal, None)
            assert h != invalid, f"CreateFileW failed with err={ctypes.get_last_error()}"
            return h

        def _overwrite_via_handle(h, payload: bytes) -> None:
            assert k32.SetFilePointer(h, 0, None, 0) != 0xFFFFFFFF
            assert k32.SetEndOfFile(h)
            written = wintypes.DWORD(0)
            assert k32.WriteFile(h, payload, len(payload), ctypes.byref(written), None)
            assert written.value == len(payload)

        def _close_handle(h) -> None:
            k32.CloseHandle(h)
    else:
        def _open_rw_share_all(p: Path):
            return open(p, "r+b", buffering=0)

        def _overwrite_via_handle(h, payload: bytes) -> None:
            h.seek(0)
            h.truncate(0)
            h.write(payload)

        def _close_handle(h) -> None:
            h.close()

    ws = tmp_path / "ws"
    ws.mkdir()
    j = TaskUndoJournal(tmp_path / "journal", ws)
    orig_atomic = tu._atomic_write_bytes
    expected_rollback_reasons = {"modified_before_rollback", "lease_unavailable_for_rollback"}

    # (a) Task-deleted file rollback unlink with open writable handle.
    a = ws / "a.txt"
    b = ws / "b.txt"
    a.write_bytes(b"v1-a")
    b.write_bytes(b"v1-b")
    j.snapshot_before("t-open-del", [a, b])
    a.unlink()
    b.write_bytes(b"v2-b")
    j.commit_after("t-open-del")

    try:
        state_a = {"done": False}

        def _hold_a_after_recreate(dest: Path, data: bytes, *, mode: int | None = None) -> None:
            orig_atomic(dest, data, mode=mode)
            if not state_a["done"] and Path(dest) == a.resolve():
                state_a["done"] = True
                handles.append(_open_rw_share_all(a))
                b.write_bytes(b"v3-user-b")

        monkeypatch.setattr(tu, "_atomic_write_bytes", _hold_a_after_recreate)
        with pytest.raises(UndoConflictError) as exc_a:
            j.undo("t-open-del", actor="user")
        assert exc_a.value.partial is True
        assert exc_a.value.rolled_back == []
        assert len(exc_a.value.rollback_errors) == 1
        assert exc_a.value.rollback_errors[0]["rel_path"] == "a.txt"
        assert exc_a.value.rollback_errors[0]["reason"] in expected_rollback_reasons
        assert a.exists()
        _overwrite_via_handle(handles[-1], b"v7-written-via-open-handle-a")
        assert a.read_bytes() == b"v7-written-via-open-handle-a"
        assert not any(p.name.startswith(".undo-") for p in ws.iterdir())
    finally:
        for h in handles:
            _close_handle(h)
        handles.clear()

    # (b) Modified file rollback replace with open writable handle.
    monkeypatch.setattr(tu, "_atomic_write_bytes", orig_atomic)
    a2 = ws / "a2.txt"
    b2 = ws / "b2.txt"
    a2.write_bytes(b"v1-a2")
    b2.write_bytes(b"v1-b2")
    j.snapshot_before("t-open-mod", [a2, b2])
    a2.write_bytes(b"v2-a2")
    b2.write_bytes(b"v2-b2")
    j.commit_after("t-open-mod")

    try:
        state_a2 = {"done": False}

        def _hold_a2_after_restore(dest: Path, data: bytes, *, mode: int | None = None) -> None:
            orig_atomic(dest, data, mode=mode)
            if not state_a2["done"] and Path(dest) == a2.resolve():
                state_a2["done"] = True
                handles.append(_open_rw_share_all(a2))
                b2.write_bytes(b"v3-user-b2")

        monkeypatch.setattr(tu, "_atomic_write_bytes", _hold_a2_after_restore)
        with pytest.raises(UndoConflictError) as exc_a2:
            j.undo("t-open-mod", actor="user")
        assert exc_a2.value.partial is True
        assert exc_a2.value.rolled_back == []
        assert len(exc_a2.value.rollback_errors) == 1
        assert exc_a2.value.rollback_errors[0]["rel_path"] == "a2.txt"
        assert exc_a2.value.rollback_errors[0]["reason"] in expected_rollback_reasons
        assert a2.exists()
        _overwrite_via_handle(handles[-1], b"v7-written-via-open-handle-a2")
        assert a2.read_bytes() == b"v7-written-via-open-handle-a2"
        assert not any(p.name.startswith(".undo-") for p in ws.iterdir())
    finally:
        for h in handles:
            _close_handle(h)
        handles.clear()

    # (c) Forward create removal with open writable handle.
    monkeypatch.setattr(tu, "_atomic_write_bytes", orig_atomic)
    c = ws / "c.txt"
    j.snapshot_before("t-open-create", [], created_paths=[c])
    c.write_bytes(b"task-created-c")
    j.commit_after("t-open-create")

    try:
        handles.append(_open_rw_share_all(c))
        with pytest.raises(UndoConflictError) as exc_c:
            j.undo("t-open-create", actor="user")
        assert exc_c.value.conflicts[0]["rel_path"] == "c.txt"
        assert c.exists()
        _overwrite_via_handle(handles[-1], b"v7-written-via-open-handle-c")
        assert c.read_bytes() == b"v7-written-via-open-handle-c"
        assert not any(p.name.startswith(".undo-") for p in ws.iterdir())
    finally:
        for h in handles:
            _close_handle(h)
        handles.clear()


def test_place_no_clobber_fallback_failure_preserves_concurrent_replacement(tmp_path: Path, monkeypatch):
    from scaffold.durable import task_undo as tu

    staged = tmp_path / "staged.tmp"
    dest = tmp_path / "dest.txt"
    replacement = tmp_path / "replacement.tmp"
    staged.write_bytes(b"staged-original")
    replacement.write_bytes(b"concurrent-user-replacement")

    def _no_link(_src, _dst):
        raise OSError("hardlinks unsupported")

    def _replace_and_fail(fd: int, *_args, **_kwargs):
        os.close(fd)
        os.replace(replacement, dest)
        raise OSError("disk full")

    monkeypatch.setattr(os, "link", _no_link)
    monkeypatch.setattr(os, "fdopen", _replace_and_fail)
    with pytest.raises(OSError, match="disk full"):
        tu._place_no_clobber(staged, dest)
    assert dest.read_bytes() == b"concurrent-user-replacement"
    assert staged.exists() and staged.read_bytes() == b"staged-original"


def test_exception_recovery_reports_preserved_path_when_restore_blocked(tmp_path: Path, monkeypatch):
    from scaffold.durable import task_undo as tu

    ws = tmp_path / "ws"
    ws.mkdir()
    a = ws / "a.txt"
    b = ws / "b.txt"
    a.write_bytes(b"v1-a")
    b.write_bytes(b"v1-b")

    j = TaskUndoJournal(tmp_path / "journal", ws)
    j.snapshot_before("t-rec-blocked", [a, b])
    a.unlink()
    b.write_bytes(b"v2-b")
    j.commit_after("t-rec-blocked")

    orig_atomic = tu._atomic_write_bytes
    orig_verify = tu._verify_and_consume_staged
    state = {"b_mutated": False}

    def _mutate_b_after_a_recreate(dest: Path, data: bytes, *, mode: int | None = None) -> None:
        orig_atomic(dest, data, mode=mode)
        if not state["b_mutated"] and Path(dest) == a.resolve():
            state["b_mutated"] = True
            b.write_bytes(b"v3-user-b")

    def _block_restore_and_raise(staged: Path, target: Path, expected_sha256: str, on_verified):
        if state["b_mutated"] and Path(target) == a.resolve():
            a.write_bytes(b"v6-concurrent-target")
            raise OSError("io failure")
        return orig_verify(staged, target, expected_sha256, on_verified)

    monkeypatch.setattr(tu, "_atomic_write_bytes", _mutate_b_after_a_recreate)
    monkeypatch.setattr(tu, "_verify_and_consume_staged", _block_restore_and_raise)
    with pytest.raises(UndoConflictError) as exc_info:
        j.undo("t-rec-blocked", actor="user")
    exc = exc_info.value
    assert exc.partial is True
    assert exc.rolled_back == []
    assert len(exc.rollback_errors) == 1
    assert exc.rollback_errors[0]["rel_path"] == "a.txt"
    preserved_path = exc.rollback_errors[0].get("preserved_path")
    assert preserved_path is not None and Path(preserved_path).is_file()
    assert a.read_bytes() == b"v6-concurrent-target"
    assert b.read_bytes() == b"v3-user-b"


def test_posix_verify_and_consume_staged_fail_closed_and_recovery(tmp_path: Path, monkeypatch):
    import errno
    import hashlib
    import sys
    import types
    from scaffold.durable import task_undo as tu

    def _make_fcntl(set_exc: OSError | None = None, lease_state: dict | None = None):
        mod = types.ModuleType("fcntl")
        mod.F_SETLEASE = 1024
        mod.F_GETLEASE = 1025
        mod.F_RDLCK = 0
        mod.F_UNLCK = 2

        def _fcntl(_fd, cmd, arg=0):
            if cmd == mod.F_SETLEASE:
                if set_exc is not None:
                    raise set_exc
                if lease_state is not None:
                    lease_state["current"] = arg
                return 0
            if cmd == mod.F_GETLEASE:
                return lease_state["current"] if lease_state is not None else mod.F_RDLCK
            raise AssertionError(f"unexpected fcntl cmd={cmd}")

        mod.fcntl = _fcntl
        return mod

    ws = tmp_path / "ws"
    ws.mkdir()
    orig_bytes = b"v1-posix-data"
    orig_sha = hashlib.sha256(orig_bytes).hexdigest()

    # 1. Missing fcntl -> lease_unavailable without unlinking staged; unlink/replace restore target intact.
    staged = ws / "staged_no_fcntl.tmp"
    staged.write_bytes(orig_bytes)
    monkeypatch.setitem(sys.modules, "fcntl", None)
    assert tu._posix_verify_and_consume_staged(staged, ws / "t.txt", orig_sha, lambda: "removed") == ("lease_unavailable", None)
    assert staged.is_file() and staged.read_bytes() == orig_bytes

    # 2. EOPNOTSUPP / EACCES -> lease_unavailable through both _atomic_unlink_if_sha256 and _atomic_replace_if_sha256.
    target = ws / "target.txt"
    target.write_bytes(orig_bytes)
    monkeypatch.setattr(tu, "_verify_and_consume_staged", tu._posix_verify_and_consume_staged)
    for err_no in (errno.EOPNOTSUPP, errno.EACCES):
        monkeypatch.setitem(sys.modules, "fcntl", _make_fcntl(OSError(err_no, "denied")))
        assert tu._atomic_unlink_if_sha256(target, orig_sha) == ("lease_unavailable", None)
        assert target.is_file() and target.read_bytes() == orig_bytes
        assert tu._atomic_replace_if_sha256(target, orig_sha, b"replacement") == ("lease_unavailable", None)
        assert target.is_file() and target.read_bytes() == orig_bytes

    # 3. EAGAIN -> busy without unlinking; _atomic_unlink_if_sha256 restores target intact.
    monkeypatch.setitem(sys.modules, "fcntl", _make_fcntl(OSError(errno.EAGAIN, "busy")))
    assert tu._posix_verify_and_consume_staged(staged, target, orig_sha, lambda: "removed") == ("busy", None)
    assert staged.is_file()
    assert tu._atomic_unlink_if_sha256(target, orig_sha) == ("modified", None)
    assert target.is_file() and target.read_bytes() == orig_bytes

    # 4. Hardlinked file (st_nlink > 1) -> busy without unlinking.
    hard_a = ws / "hard_a.tmp"
    hard_b = ws / "hard_b.tmp"
    hard_a.write_bytes(orig_bytes)
    os.link(hard_a, hard_b)
    monkeypatch.setitem(sys.modules, "fcntl", _make_fcntl(None, {"current": 0}))
    assert tu._posix_verify_and_consume_staged(hard_a, ws / "hard_t.txt", orig_sha, lambda: "removed") == ("busy", None)
    assert hard_a.is_file() and hard_b.is_file()

    # 5. Lease broken during unlink -> recovers concurrent bytes to absent target AND to recovery file when occupied.
    orig_unlink = Path.unlink
    for occupied in (False, True):
        lease_state = {"current": 0}
        monkeypatch.setitem(sys.modules, "fcntl", _make_fcntl(None, lease_state))
        st_file = ws / f"staged_break_{int(occupied)}.tmp"
        tgt_file = ws / f"tgt_break_{int(occupied)}.txt"
        st_file.write_bytes(orig_bytes)
        if occupied:
            tgt_file.write_bytes(b"concurrent-occupant")

        def _simulate_break_on_unlink(self: Path, missing_ok: bool = False):
            if self == st_file:
                self.write_bytes(b"v2-open-fd-write")
                lease_state["current"] = 2  # F_UNLCK
                return None
            return orig_unlink(self, missing_ok=missing_ok)

        monkeypatch.setattr(Path, "unlink", _simulate_break_on_unlink)
        try:
            status, rec_path = tu._posix_verify_and_consume_staged(st_file, tgt_file, orig_sha, lambda: "removed")
            assert status == "modified_recovered"
            if not occupied:
                assert rec_path is None
                assert tgt_file.read_bytes() == b"v2-open-fd-write"
            else:
                assert rec_path is not None and rec_path.is_file()
                assert rec_path.read_bytes() == b"v2-open-fd-write"
                assert tgt_file.read_bytes() == b"concurrent-occupant"
        finally:
            monkeypatch.setattr(Path, "unlink", orig_unlink)
            st_file.unlink(missing_ok=True)


def test_busy_restore_fallback_failure_reports_preserved_path(tmp_path: Path, monkeypatch):
    from scaffold.durable import task_undo as tu

    ws = tmp_path / "ws"
    ws.mkdir()
    orig_bytes = b"v1-busy"
    import hashlib

    orig_sha = hashlib.sha256(orig_bytes).hexdigest()

    monkeypatch.setattr(tu, "_verify_and_consume_staged", lambda *_args: ("busy", None))

    def _fail_place(_staged: Path, _dest: Path, *, allow_copy_fallback: bool = True) -> bool:
        raise OSError("disk full")

    monkeypatch.setattr(tu, "_place_no_clobber", _fail_place)

    u_target = ws / "unlink_target.txt"
    u_target.write_bytes(orig_bytes)
    status_u, preserved_u = tu._atomic_unlink_if_sha256(u_target, orig_sha)
    assert status_u == "modified"
    assert preserved_u is not None and preserved_u.is_file() and preserved_u.read_bytes() == orig_bytes

    r_target = ws / "replace_target.txt"
    r_target.write_bytes(orig_bytes)
    status_r, preserved_r = tu._atomic_replace_if_sha256(r_target, orig_sha, b"v0-prev")
    assert status_r == "modified"
    assert preserved_r is not None and preserved_r.is_file() and preserved_r.read_bytes() == orig_bytes

    # End-to-end undo rollback reports preserved_path when busy restoration fails.
    a = ws / "a.txt"
    b = ws / "b.txt"
    a.write_bytes(b"v1-a")
    b.write_bytes(b"v1-b")
    j = TaskUndoJournal(tmp_path / "journal", ws)
    j.snapshot_before("t-busy-rec", [a, b])
    a.unlink()
    b.write_bytes(b"v2-b")
    j.commit_after("t-busy-rec")

    orig_atomic = tu._atomic_write_bytes
    state = {"b_mutated": False}

    def _mutate_b_after_a_recreate(dest: Path, data: bytes, *, mode: int | None = None) -> None:
        orig_atomic(dest, data, mode=mode)
        if not state["b_mutated"] and Path(dest) == a.resolve():
            state["b_mutated"] = True
            b.write_bytes(b"v3-user-b")

    monkeypatch.setattr(tu, "_atomic_write_bytes", _mutate_b_after_a_recreate)
    with pytest.raises(UndoConflictError) as exc_info:
        j.undo("t-busy-rec", actor="user")
    exc = exc_info.value
    assert exc.partial is True
    assert exc.rolled_back == []
    assert len(exc.rollback_errors) == 1
    assert exc.rollback_errors[0]["rel_path"] == "a.txt"
    preserved_path = exc.rollback_errors[0].get("preserved_path")
    assert preserved_path is not None and Path(preserved_path).is_file()
    assert Path(preserved_path).read_bytes() == b"v1-a"
    assert b.read_bytes() == b"v3-user-b"


def test_restore_when_hardlink_unavailable_retains_live_staged_inode_and_reports_preserved_path(
    tmp_path: Path, monkeypatch
):
    import hashlib
    import sys
    from scaffold.durable import task_undo as tu

    handles = []
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.WriteFile.argtypes = [
            wintypes.HANDLE,
            wintypes.LPCVOID,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPVOID,
        ]
        k32.WriteFile.restype = wintypes.BOOL
        k32.SetFilePointer.argtypes = [wintypes.HANDLE, wintypes.LONG, ctypes.POINTER(wintypes.LONG), wintypes.DWORD]
        k32.SetFilePointer.restype = wintypes.DWORD
        k32.SetEndOfFile.argtypes = [wintypes.HANDLE]
        k32.SetEndOfFile.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL

        generic_rw = 0x80000000 | 0x40000000
        share_all = 0x1 | 0x2 | 0x4
        open_existing = 3
        attr_normal = 0x80
        invalid = wintypes.HANDLE(-1).value

        def _open_rw_share_all(p: Path):
            h = k32.CreateFileW(str(p), generic_rw, share_all, None, open_existing, attr_normal, None)
            assert h != invalid, f"CreateFileW failed with err={ctypes.get_last_error()}"
            return h

        def _overwrite_via_handle(h, payload: bytes) -> None:
            assert k32.SetFilePointer(h, 0, None, 0) != 0xFFFFFFFF
            assert k32.SetEndOfFile(h)
            written = wintypes.DWORD(0)
            assert k32.WriteFile(h, payload, len(payload), ctypes.byref(written), None)
            assert written.value == len(payload)

        def _close_handle(h) -> None:
            k32.CloseHandle(h)
    else:
        def _open_rw_share_all(p: Path):
            return open(p, "r+b", buffering=0)

        def _overwrite_via_handle(h, payload: bytes) -> None:
            h.seek(0)
            h.truncate(0)
            h.write(payload)

        def _close_handle(h) -> None:
            h.close()

    ws = tmp_path / "ws"
    ws.mkdir()
    j = TaskUndoJournal(tmp_path / "journal", ws)

    def _no_link(_src, _dst):
        raise OSError("hardlinks unsupported")

    # (a) _atomic_unlink_if_sha256 retains live staged inode when os.link fails.
    u_target = ws / "unlink_nolink.txt"
    u_bytes = b"v1-unlink-nolink"
    u_target.write_bytes(u_bytes)
    u_sha = hashlib.sha256(u_bytes).hexdigest()

    monkeypatch.setattr(os, "link", _no_link)
    try:
        handles.append(_open_rw_share_all(u_target))
        status_u, preserved_u = tu._atomic_unlink_if_sha256(u_target, u_sha)
        assert status_u in ("modified", "lease_unavailable")
        assert preserved_u is not None and preserved_u.is_file()
        assert not u_target.exists()
        _overwrite_via_handle(handles[-1], b"v8-live-write-unlink-nolink")
        assert preserved_u.read_bytes() == b"v8-live-write-unlink-nolink"
    finally:
        for h in handles:
            _close_handle(h)
        handles.clear()

    # (b) _atomic_replace_if_sha256 retains live staged inode when os.link fails.
    r_target = ws / "replace_nolink.txt"
    r_bytes = b"v1-replace-nolink"
    r_target.write_bytes(r_bytes)
    r_sha = hashlib.sha256(r_bytes).hexdigest()

    try:
        handles.append(_open_rw_share_all(r_target))
        status_r, preserved_r = tu._atomic_replace_if_sha256(r_target, r_sha, b"v0-prev")
        assert status_r in ("modified", "lease_unavailable")
        assert preserved_r is not None and preserved_r.is_file()
        assert not r_target.exists()
        _overwrite_via_handle(handles[-1], b"v8-live-write-replace-nolink")
        assert preserved_r.read_bytes() == b"v8-live-write-replace-nolink"
    finally:
        for h in handles:
            _close_handle(h)
        handles.clear()

    # (c) End-to-end undo rollback retains live staged inode and reports preserved_path.
    a = ws / "a.txt"
    b = ws / "b.txt"
    a.write_bytes(b"v1-a")
    b.write_bytes(b"v1-b")
    j.snapshot_before("t-nolink-rb", [a, b])
    a.unlink()
    b.write_bytes(b"v2-b")
    j.commit_after("t-nolink-rb")

    orig_atomic = tu._atomic_write_bytes
    state = {"done": False}

    def _hold_a_after_recreate(dest: Path, data: bytes, *, mode: int | None = None) -> None:
        orig_atomic(dest, data, mode=mode)
        if not state["done"] and Path(dest) == a.resolve():
            state["done"] = True
            handles.append(_open_rw_share_all(a))
            b.write_bytes(b"v3-user-b")

    monkeypatch.setattr(tu, "_atomic_write_bytes", _hold_a_after_recreate)
    try:
        with pytest.raises(UndoConflictError) as exc_info:
            j.undo("t-nolink-rb", actor="user")
        exc = exc_info.value
        assert exc.partial is True
        assert exc.rolled_back == []
        assert len(exc.rollback_errors) == 1
        assert exc.rollback_errors[0]["rel_path"] == "a.txt"
        preserved_path = exc.rollback_errors[0].get("preserved_path")
        assert preserved_path is not None and Path(preserved_path).is_file()
        assert not a.exists()
        _overwrite_via_handle(handles[-1], b"v8-live-write-rollback-nolink")
        assert Path(preserved_path).read_bytes() == b"v8-live-write-rollback-nolink"
        assert b.read_bytes() == b"v3-user-b"
    finally:
        for h in handles:
            _close_handle(h)
        handles.clear()

    # (d) POSIX lease_unavailable retains live staged inode when os.link fails.
    monkeypatch.setattr(tu, "_verify_and_consume_staged", tu._posix_verify_and_consume_staged)
    monkeypatch.setitem(sys.modules, "fcntl", None)
    pu_target = ws / "posix_unlink_nolink.txt"
    pu_target.write_bytes(u_bytes)
    p_status_u, p_preserved_u = tu._atomic_unlink_if_sha256(pu_target, u_sha)
    assert p_status_u == "lease_unavailable"
    assert p_preserved_u is not None and p_preserved_u.is_file() and p_preserved_u.read_bytes() == u_bytes
    assert not pu_target.exists()

    pr_target = ws / "posix_replace_nolink.txt"
    pr_target.write_bytes(r_bytes)
    p_status_r, p_preserved_r = tu._atomic_replace_if_sha256(pr_target, r_sha, b"v0-prev")
    assert p_status_r == "lease_unavailable"
    assert p_preserved_r is not None and p_preserved_r.is_file() and p_preserved_r.read_bytes() == r_bytes
    assert not pr_target.exists()

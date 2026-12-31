"""Unit tests for read-only D23 Disk Floor & Stale Worktree GC report."""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from scaffold.v4_governance.worktree_gc import (
    DEFAULT_C_FLOOR_GIB,
    build_gc_report,
    drive_space,
    scan_stale_temp_dirs,
    scan_worktrees,
)


def test_drive_space_enforces_d23_floor(tmp_path: Path):
    info = drive_space(tmp_path, floor_gib=DEFAULT_C_FLOOR_GIB)
    assert info["exists"] is True
    assert info["floor_gib"] == 50.0
    assert info["total_gib"] > 0
    assert info["below_floor"] == (info["free_gib"] < 50.0)


def test_scan_stale_temp_dirs_is_read_only_and_filters_age(tmp_path: Path):
    stale = tmp_path / "hx-smooth-bench-old"
    stale.mkdir()
    f = stale / "dummy.bin"
    f.write_bytes(b"x" * 4096)
    old_ts = time.time() - 48 * 3600
    os.utime(stale, (old_ts, old_ts))

    fresh = tmp_path / "hx-smooth-bench-new"
    fresh.mkdir()
    (fresh / "fresh.bin").write_bytes(b"y" * 1024)

    res = scan_stale_temp_dirs(tmp_path, min_age_hours=12.0)
    assert res["candidate_count"] == 1
    assert res["candidates"][0]["path"] == str(stale)
    assert res["candidates"][0]["requires_t2"] is True
    # Read-only guarantee: directory must still exist!
    assert stale.is_dir() and f.is_file()


def test_scan_worktrees_excludes_protected_and_dirty(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@local"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
    (repo / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)

    wt_clean = tmp_path / "stale-clean-wt"
    wt_dirty = tmp_path / "stale-dirty-wt"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-b", "b1", str(wt_clean)], check=True)
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-b", "b2", str(wt_dirty)], check=True)
    (wt_dirty / "dirty.txt").write_text("uncommitted", encoding="utf-8")

    old_ts = time.time() - 10 * 86400
    os.utime(wt_clean, (old_ts, old_ts))
    os.utime(wt_dirty, (old_ts, old_ts))

    res = scan_worktrees(repo, max_age_days=3.0)
    assert res["ok"] is True
    paths = [Path(c["path"]).resolve() for c in res["candidates"]]
    assert wt_clean.resolve() in paths
    assert wt_dirty.resolve() not in paths

    report = build_gc_report(repo, c_root=tmp_path, d_root=tmp_path, temp_root=tmp_path)
    assert report["mode"] == "read_only"
    assert report["requires_t2_for_cleanup"] is True

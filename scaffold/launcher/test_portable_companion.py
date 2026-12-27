"""Tests for COMP-16 PortableCompanion, export-only importer, and read-only worktree hygiene report."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from scaffold.launcher.portable_companion import (
    PortableCompanion,
    generate_worktree_hygiene_report,
    import_user_export,
)


def test_portable_companion_delegates_without_admin_or_registry():
    comp = PortableCompanion()
    comp._mgr = MagicMock()
    comp._mgr.install_from_archive.return_value = {"ok": True, "registry_writes": 0, "privileged_ops": 0}
    comp._mgr.verify_install.return_value = {"ok": True}
    comp._mgr.repair_install.return_value = {"ok": True}
    comp._mgr.uninstall.return_value = {"ok": True}

    res = comp.install("a.tar.gz", "m.json", "dest")
    assert res["ok"] is True and res["registry_writes"] == 0 and res["privileged_ops"] == 0
    assert res["auto_start"] is False and res["signed"] is False and res["admin_required"] is False
    assert comp.verify("dest")["ok"] is True
    assert comp.repair("a.tar.gz", "m.json", "dest")["ok"] is True
    assert comp.uninstall("dest")["ok"] is True


def test_import_user_export_allows_exports_and_refuses_profiles_secrets_links(tmp_path: Path, monkeypatch):
    from scaffold.launcher import portable_companion as pc

    good = tmp_path / "bookmarks.html"
    good.write_text("<html><body>Bookmarks</body></html>", encoding="utf-8")
    dest = tmp_path / "imported"
    res = import_user_export(good, dest, actor="user")
    assert res["ok"] is True and (dest / "bookmarks.html").is_file()

    # Exclusive create refuses to overwrite an existing file.
    with pytest.raises(FileExistsError):
        import_user_export(good, dest, actor="user")

    with pytest.raises(PermissionError, match="M3"):
        import_user_export(good, dest, actor="hive")

    chrome_dir = tmp_path / "Chrome" / "User Data"
    chrome_dir.mkdir(parents=True)
    prof_file = chrome_dir / "bookmarks.json"
    prof_file.write_text("{}", encoding="utf-8")
    with pytest.raises(PermissionError, match="A11"):
        import_user_export(prof_file, dest, actor="user")

    secret = tmp_path / ".env"
    secret.write_text("TOKEN=abc", encoding="utf-8")
    with pytest.raises(PermissionError, match="A11"):
        import_user_export(secret, dest, actor="user")

    creds = tmp_path / "Cookies"
    creds.write_text("cookie", encoding="utf-8")
    with pytest.raises(PermissionError, match="A11"):
        import_user_export(creds, dest, actor="user")

    for bad_name in ("service-account.json", "tokens.json"):
        bad = tmp_path / bad_name
        bad.write_text('{"secret":"x"}', encoding="utf-8")
        with pytest.raises(PermissionError, match="A11"):
            import_user_export(bad, dest, actor="user")

    exe = tmp_path / "tool.exe"
    exe.write_bytes(b"MZ")
    with pytest.raises(ValueError, match="unsupported"):
        import_user_export(exe, dest, actor="user")

    # Unconditional link/reparse check on all hosts.
    monkeypatch.setattr(pc, "_is_link", lambda p: Path(p) == good)
    with pytest.raises(PermissionError, match="symlink/junction"):
        import_user_export(good, dest, actor="user")

    # Intermediate ancestor link/reparse refused before resolve().
    nested_dir = tmp_path / "anc_parent" / "sub"
    nested_dir.mkdir(parents=True)
    nested_file = nested_dir / "note.md"
    nested_file.write_text("hi", encoding="utf-8")
    anc_parent = tmp_path / "anc_parent"
    monkeypatch.setattr(pc, "_is_link", lambda p: Path(p) == anc_parent)
    with pytest.raises(PermissionError, match="symlink/junction"):
        import_user_export(nested_file, dest, actor="user")


def test_import_user_export_symlink_refused(tmp_path: Path):
    good = tmp_path / "bookmarks.html"
    good.write_text("<html></html>", encoding="utf-8")
    dest = tmp_path / "imported"
    link = tmp_path / "link.txt"
    try:
        os.symlink(good, link)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable on this host: {exc}")
    with pytest.raises(PermissionError):
        import_user_export(link, dest, actor="user")


def test_worktree_hygiene_report_is_read_only(tmp_path: Path):
    import shutil

    repo = tmp_path / "repo"
    repo.mkdir()
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.local",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.local",
    }

    def git(cwd: Path, *args: str):
        p = subprocess.run(["git", "-C", str(cwd), *args], env=env, capture_output=True, text=True, check=True)
        return p.stdout.strip()

    git(repo, "init", "-b", "main")
    (repo / "README.md").write_text("hello\n", encoding="utf-8")
    git(repo, "add", "README.md")
    git(repo, "commit", "-m", "init")
    base = git(repo, "rev-parse", "HEAD")

    wt1 = tmp_path / "wt_clean"
    wt2 = tmp_path / "wt_dirty"
    wt3 = tmp_path / "wt_missing"
    git(repo, "worktree", "add", "-b", "clean-b", str(wt1), base)
    git(repo, "worktree", "add", "-b", "dirty-b", str(wt2), base)
    git(repo, "worktree", "add", "-b", "miss-b", str(wt3), base)
    (wt2 / "scratch.txt").write_text("dirty\n", encoding="utf-8")
    shutil.rmtree(wt3)

    rep = generate_worktree_hygiene_report(repo, trunk_ref=base)
    assert rep["read_only"] is True and rep["deleted_count"] == 0
    assert rep["worktree_count"] == 4
    by_path = {Path(w["path"]).name: w for w in rep["worktrees"]}
    assert by_path["wt_clean"]["clean"] is True and by_path["wt_clean"]["merged_into_trunk"] is True
    assert by_path["wt_clean"]["size_bytes"] > 0
    assert by_path["wt_dirty"]["clean"] is False and by_path["wt_dirty"]["untracked_count"] == 1
    assert by_path["wt_missing"]["exists"] is False and by_path["wt_missing"]["clean"] is None
    assert by_path["wt_missing"]["size_bytes"] is None
    assert wt1.is_dir() and wt2.is_dir() and (wt2 / "scratch.txt").is_file()

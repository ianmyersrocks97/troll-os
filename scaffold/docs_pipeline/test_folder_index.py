"""Tests for COMP-04 OptInFolderIndex."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from scaffold.docs_pipeline.folder_index import OptInFolderIndex
from scaffold.harmonia.maintenance_scheduler import MaintenanceScheduler


class _FakeMembrane:
    def __init__(self):
        self.logs = []

    def _log_action(self, outcome, why, target, signals):
        self.logs.append((outcome, why, target, signals))


def test_zero_defaults_m3_consent_scan_pause_and_zero_hit_forget(tmp_path: Path):
    idx = OptInFolderIndex(tmp_path / "index.sqlite")
    try:
        assert idx.list_folders() == []
        docs = tmp_path / "my_notes"
        docs.mkdir()
        note = docs / "roadmap.md"
        note.write_text("Project alpha milestone quantumzebra", encoding="utf-8")

        with pytest.raises(PermissionError, match="M3"):
            idx.add_folder(docs, actor="hive")

        idx.add_folder(docs, actor="user")
        rep = idx.scan_once()
        assert rep["indexed"] == 1
        hits = idx.search("quantumzebra")
        assert len(hits) == 1 and hits[0]["data_class"] == "P0" and hits[0]["untrusted_data"] is True

        # Pause skips new files.
        idx.pause_folder(docs, actor="user")
        (docs / "later.md").write_text("Paused content cobaltgiraffe", encoding="utf-8")
        rep2 = idx.scan_once()
        assert rep2["paused_folders"] == 1 and idx.search("cobaltgiraffe") == []

        # Forget deletes consent, SQL rows, FTS5 rows, wipes raw bytes, and proves 0 hits.
        res = idx.forget_folder(docs, actor="user")
        assert res["remaining_hits"] == 0 and res["wal_checkpoint_busy"] == 0
        assert idx.search("quantumzebra") == []
        assert idx.list_folders() == []
    finally:
        idx.close()

    db_path = tmp_path / "index.sqlite"
    wal_path = tmp_path / "index.sqlite-wal"
    assert b"quantumzebra" not in db_path.read_bytes()
    if wal_path.exists():
        assert b"quantumzebra" not in wal_path.read_bytes()


def test_excludes_secrets_and_browser_profiles_before_read_and_refuses_links(tmp_path: Path, monkeypatch):
    from scaffold.docs_pipeline import folder_index as fi

    docs = tmp_path / "workspace"
    docs.mkdir()
    (docs / "ok.txt").write_text("safe searchable mintfalcon", encoding="utf-8")
    (docs / ".env").write_text("API_KEY=do_not_index_secret", encoding="utf-8")
    (docs / "private.key").write_text("-----BEGIN PRIVATE KEY-----", encoding="utf-8")
    (docs / "service-account.json").write_text('{"secret":"sa_secret_tok"}', encoding="utf-8")
    for rel_dir, fname, text in (
        ("User Data", "Cookies", "cookie_secret_val"),
        (".config/google-chrome/Default", "notes.txt", "linux_chrome_tok"),
        (".config/chromium/Default", "notes.txt", "linux_chromium_tok"),
        (".mozilla/firefox/abc.default", "notes.txt", "linux_firefox_tok"),
        ("Opera Software/Opera Stable", "notes.txt", "opera_tok"),
        (".aws", "credentials.json", "aws_cred_tok"),
        (".ssh", "config.txt", "ssh_cfg_tok"),
        (".gnupg", "keys.txt", "gpg_tok"),
        ("apps/alarm", "note.txt", "alarm_protected_tok"),
    ):
        d = docs / rel_dir
        d.mkdir(parents=True)
        (d / fname).write_text(text, encoding="utf-8")

    read_paths = []
    orig_read = Path.read_bytes

    def spy_read(self):
        read_paths.append(self.name.lower())
        return orig_read(self)

    monkeypatch.setattr(Path, "read_bytes", spy_read)

    idx = OptInFolderIndex(tmp_path / "index.sqlite")
    try:
        idx.add_folder(docs, actor="user")
        rep = idx.scan_once()
        assert rep["indexed"] == 1 and rep["skipped_excluded"] >= 3
        assert "ok.txt" in read_paths
        assert ".env" not in read_paths and "private.key" not in read_paths and "service-account.json" not in read_paths
        for secret in (
            "do_not_index_secret", "sa_secret_tok", "cookie_secret_val", "linux_chrome_tok",
            "linux_chromium_tok", "linux_firefox_tok", "opera_tok", "aws_cred_tok",
            "ssh_cfg_tok", "gpg_tok", "alarm_protected_tok",
        ):
            assert idx.search(secret) == [], f"leaked {secret}"

        # Protected path refusal (including direct Linux Chrome Default profile dir).
        bad = tmp_path / "Chrome" / "User Data"
        bad.mkdir(parents=True)
        with pytest.raises(PermissionError, match="protected"):
            idx.add_folder(bad, actor="user")
        direct_profile = tmp_path / "Default"
        direct_profile.mkdir()
        (direct_profile / "Cookies").write_text("x", encoding="utf-8")
        with pytest.raises(PermissionError, match="protected"):
            idx.add_folder(direct_profile, actor="user")

        # Unconditional reparse-point check on all hosts.
        flagged = docs / "ok.txt"
        orig_link = fi._is_link_or_reparse
        monkeypatch.setattr(fi, "_is_link_or_reparse", lambda p: Path(p) == flagged or orig_link(p))
        rep_link = idx.scan_once()
        assert rep_link["skipped_links"] >= 1
    finally:
        idx.close()


def test_symlink_skipped(tmp_path: Path):
    docs = tmp_path / "workspace"
    docs.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside_escape_token", encoding="utf-8")
    link = docs / "escape.txt"
    try:
        os.symlink(outside, link)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable on this host: {exc}")
    idx = OptInFolderIndex(tmp_path / "index.sqlite")
    try:
        idx.add_folder(docs, actor="user")
        idx.scan_once()
        assert idx.search("outside_escape_token") == []
    finally:
        idx.close()


def test_overlapping_paused_child_and_encrypted_store(tmp_path: Path):
    from scaffold.harmonia.schema import vault_path

    parent = tmp_path / "parent"
    child = parent / "child"
    child.mkdir(parents=True)
    (parent / "p.txt").write_text("parentvisibletoken", encoding="utf-8")
    (child / "c.txt").write_text("childpausedtoken", encoding="utf-8")

    db = tmp_path / "enc.sqlite"
    idx = OptInFolderIndex(db, passphrase="correct-horse-battery-staple", recovery_code="my-recovery-code-77")
    try:
        assert idx.encrypted is True
        idx.add_folder(parent, actor="user")
        idx.add_folder(child, actor="user")
        idx.pause_folder(child, actor="user")
        idx.scan_once()
        assert len(idx.search("parentvisibletoken")) == 1
        assert idx.search("childpausedtoken") == []
        # Raw bytes encrypted at rest even before forget.
        raw_db = db.read_bytes()
        wal = tmp_path / "enc.sqlite-wal"
        raw_wal = wal.read_bytes() if wal.exists() else b""
        assert b"parentvisibletoken" not in (raw_db + raw_wal)
    finally:
        idx.close()

    with pytest.raises(PermissionError):
        OptInFolderIndex(db)
    with pytest.raises(PermissionError):
        OptInFolderIndex(db, passphrase="wrong-password")

    # Vault reuse: reopening with ONLY the recovery code succeeds.
    idx_rec = OptInFolderIndex(db, recovery_code="my-recovery-code-77")
    try:
        assert len(idx_rec.search("parentvisibletoken")) == 1
    finally:
        idx_rec.close()

    # Refuses encrypting over an existing plaintext DB without leaving a vault sidecar.
    plain_db = tmp_path / "plain.sqlite"
    idx_plain = OptInFolderIndex(plain_db)
    idx_plain.close()
    with pytest.raises(ValueError, match="plaintext"):
        OptInFolderIndex(plain_db, passphrase="new-password")
    assert not vault_path(plain_db).exists()
    OptInFolderIndex(plain_db).close()

    # N6: forgetting a child whose rows belong to an ancestor wipes child rows, raw bytes,
    # and excludes that subtree from future ancestor scans.
    n6_parent = tmp_path / "n6_parent"
    n6_child = n6_parent / "sub"
    n6_child.mkdir(parents=True)
    (n6_parent / "top.txt").write_text("n6parentkeep", encoding="utf-8")
    (n6_child / "secret_child.txt").write_text("n6childwipe999", encoding="utf-8")
    (n6_child / "child_note.txt").write_text("n6childwipe999", encoding="utf-8")
    n6_db = tmp_path / "n6.sqlite"
    idx_n6 = OptInFolderIndex(n6_db)
    try:
        idx_n6.add_folder(n6_parent, actor="user")
        idx_n6.scan_once()
        assert len(idx_n6.search("n6childwipe999")) == 1
        fg = idx_n6.forget_folder(n6_child, actor="user")
        assert fg["remaining_hits"] == 0 and fg["excluded_from_ancestors"] is True
        assert idx_n6.search("n6childwipe999") == []
        # Subsequent parent scan still skips forgotten subtree.
        idx_n6.scan_once()
        assert idx_n6.search("n6childwipe999") == []
        assert len(idx_n6.search("n6parentkeep")) == 1
    finally:
        idx_n6.close()
    assert b"n6childwipe999" not in n6_db.read_bytes()

    # Re-consenting a subfolder of a forgotten parent works (most-specific decision wins),
    # while forgetting a deeper subfolder under the re-consented subfolder stays excluded.
    docs_root = tmp_path / "Docs"
    notes_sub = docs_root / "Notes"
    priv_sub = notes_sub / "Private"
    priv_sub.mkdir(parents=True)
    (docs_root / "top.txt").write_text("docstoptoken", encoding="utf-8")
    (notes_sub / "ok.txt").write_text("reconsentednotes888", encoding="utf-8")
    (priv_sub / "nope.txt").write_text("deeperforgotten777", encoding="utf-8")

    idx_prec = OptInFolderIndex(tmp_path / "prec.sqlite")
    try:
        idx_prec.add_folder(docs_root, actor="user")
        idx_prec.forget_folder(docs_root, actor="user")
        idx_prec.add_folder(notes_sub, actor="user")
        rep = idx_prec.scan_once()
        assert rep["indexed"] == 2
        assert len(idx_prec.search("reconsentednotes888")) == 1
        assert idx_prec.search("docstoptoken") == []

        idx_prec.forget_folder(priv_sub, actor="user")
        idx_prec.scan_once()
        assert len(idx_prec.search("reconsentednotes888")) == 1
        assert idx_prec.search("deeperforgotten777") == []

        # Nit 2: forgetting a single file persists across subsequent scans.
        keep_f = notes_sub / "keep_me.txt"
        drop_f = notes_sub / "drop_me.txt"
        keep_f.write_text("singlefilekeep111", encoding="utf-8")
        drop_f.write_text("singlefiledrop222", encoding="utf-8")
        idx_prec.scan_once()
        assert len(idx_prec.search("singlefiledrop222")) == 1
        fg_file = idx_prec.forget_folder(drop_f, actor="user")
        assert fg_file["remaining_hits"] == 0
        idx_prec.scan_once()
        assert idx_prec.search("singlefiledrop222") == []
        assert len(idx_prec.search("singlefilekeep111")) == 1

        # Round 5 Nit 1: unforget_path lets a forgotten single file back in (still M3-gated).
        with pytest.raises(PermissionError, match="M3"):
            idx_prec.unforget_path(drop_f, actor="hive")
        uf = idx_prec.unforget_path(drop_f, actor="user")
        assert uf["unforgotten"] is True
        idx_prec.scan_once()
        assert len(idx_prec.search("singlefiledrop222")) == 1
    finally:
        idx_prec.close()


def test_offline_network_folder_winerror_64_does_not_break_ops(tmp_path: Path, monkeypatch):
    local_dir = tmp_path / "local_ok"
    offline_dir = tmp_path / "offline_share"
    local_dir.mkdir()
    offline_dir.mkdir()
    (local_dir / "keep.txt").write_text("localoktoken555", encoding="utf-8")
    (offline_dir / "off.txt").write_text("offlinesharetoken666", encoding="utf-8")

    idx = OptInFolderIndex(tmp_path / "offline.sqlite")
    try:
        idx.add_folder(local_dir, actor="user")
        idx.add_folder(offline_dir, actor="user")
        first = idx.scan_once()
        assert first["indexed"] == 2 and first["skipped_offline"] == 0

        offline_prefix = os.path.normcase(os.path.normpath(str(offline_dir)))
        orig_resolve = Path.resolve

        def _fail_offline_resolve(self, strict: bool = False):
            norm = os.path.normcase(os.path.normpath(str(self)))
            if norm == offline_prefix or norm.startswith(offline_prefix + os.sep):
                err = OSError(64, "The specified network name is no longer available")
                err.winerror = 64
                raise err
            return orig_resolve(self, strict=strict)

        monkeypatch.setattr(Path, "resolve", _fail_offline_resolve)

        # Pause, resume, scan, forget(local), and forget(offline) must all succeed cleanly.
        p_res = idx.pause_folder(offline_dir, actor="user")
        assert p_res["paused"] is True and p_res["updated"] is True
        r_res = idx.resume_folder(offline_dir, actor="user")
        assert r_res["paused"] is False and r_res["updated"] is True

        rep = idx.scan_once()
        assert rep["skipped_offline"] >= 1
        # Offline file isn't falsely dropped just because the share was unreachable.
        assert len(idx.search("offlinesharetoken666")) == 1

        fg_local = idx.forget_folder(local_dir, actor="user")
        assert fg_local["remaining_hits"] == 0
        assert idx.search("localoktoken555") == []

        fg_offline = idx.forget_folder(offline_dir, actor="user")
        assert fg_offline["remaining_hits"] == 0
        assert idx.search("offlinesharetoken666") == []
    finally:
        idx.close()


def test_forget_5000_files_holds_commit_guard_briefly(tmp_path: Path):
    import contextlib
    import random
    import time

    drop_dir = tmp_path / "bulk_drop"
    keep_dir = tmp_path / "bulk_keep"
    drop_dir.mkdir()
    keep_dir.mkdir()
    canon_drop = str(drop_dir.resolve())
    canon_keep = str(keep_dir.resolve())
    db_path = tmp_path / "bulk_realistic.sqlite"

    rng = random.Random(42)
    vocab = [f"w{k}" for k in range(20_000)]

    def _doc(sentinel: str) -> str:
        words = [vocab[int((rng.random() ** 2) * 20_000)] for _ in range(499)]
        words.append(sentinel)
        return " ".join(words)

    idx = OptInFolderIndex(db_path)
    try:
        idx.add_folder(drop_dir, actor="user")
        idx.add_folder(keep_dir, actor="user")
        drop_files = [
            (str(drop_dir.resolve() / f"f_{i:05d}.txt"), canon_drop, i, 3500, f"{i:064x}", "P0", 1)
            for i in range(1, 1501)
        ]
        drop_fts = [
            (str(drop_dir.resolve() / f"f_{i:05d}.txt"), canon_drop, _doc("secretforgettok500"))
            for i in range(1, 1501)
        ]
        keep_files = [
            (str(keep_dir.resolve() / f"k_{i:05d}.txt"), canon_keep, i, 3500, f"a{i:063x}", "P0", 1)
            for i in range(1, 101)
        ]
        keep_fts = [
            (str(keep_dir.resolve() / f"k_{i:05d}.txt"), canon_keep, _doc("keptafterforgettok"))
            for i in range(1, 101)
        ]
        with idx.conn:
            idx.conn.executemany(
                "INSERT INTO indexed_files(file_path, folder_path, mtime_ns, size_bytes, sha256, data_class, untrusted_data) VALUES (?, ?, ?, ?, ?, ?, ?)",
                drop_files + keep_files,
            )
            idx.conn.executemany(
                "INSERT INTO indexed_fts(file_path, folder_path, content) VALUES (?, ?, ?)",
                drop_fts + keep_fts,
            )

        guard_held = []

        @contextlib.contextmanager
        def _timed_guard():
            t0 = time.monotonic()
            try:
                yield
            finally:
                guard_held.append(time.monotonic() - t0)

        res = idx.forget_folder(drop_dir, actor="user", commit_guard=_timed_guard)
        assert res["removed_files"] == 1500
        assert res["remaining_hits"] == 0
        assert res["wal_checkpoint_busy"] == 0
        assert idx.search("secretforgettok500") == []
        assert len(idx.search("keptafterforgettok")) >= 1
        assert len(guard_held) == 1 and guard_held[0] < 0.3, f"commit_guard held too long: {guard_held}"
        idx.conn.execute("INSERT INTO indexed_fts(indexed_fts) VALUES ('integrity-check')")
    finally:
        idx.close()

    assert b"secretforgettok500" not in db_path.read_bytes()
    wal_path = tmp_path / "bulk_realistic.sqlite-wal"
    if wal_path.exists():
        assert b"secretforgettok500" not in wal_path.read_bytes()


def test_reopen_recovers_orphaned_fts_rows_and_rejects_bad_paths(tmp_path: Path):
    docs = tmp_path / "crash_docs"
    docs.mkdir()
    (docs / "note.txt").write_text("alpha crashtoken9999 omega", encoding="utf-8")
    db_path = tmp_path / "crash.sqlite"

    idx = OptInFolderIndex(db_path)
    try:
        idx.add_folder(docs, actor="user")
        assert idx.scan_once()["indexed"] == 1
        assert len(idx.search("crashtoken9999")) == 1
        # Simulate crash between Phase 1 (metadata/consent delete) and Phase 2 (FTS purge).
        with idx.conn:
            idx.conn.execute("DELETE FROM indexed_files")
            idx.conn.execute("DELETE FROM consented_folders")
            idx.conn.execute("INSERT INTO indexed_fts(indexed_fts, rank) VALUES ('secure-delete', 0)")
    finally:
        idx.close()

    idx2 = OptInFolderIndex(db_path)
    try:
        assert idx2.conn.execute("SELECT count(*) FROM indexed_fts").fetchone()[0] == 0
        for bad in ("", "   ", "bad\x00path"):
            with pytest.raises(ValueError):
                idx2.add_folder(bad, actor="user")
            with pytest.raises(ValueError):
                idx2.pause_folder(bad, actor="user")
            with pytest.raises(ValueError):
                idx2.resume_folder(bad, actor="user")
            with pytest.raises(ValueError):
                idx2.unforget_path(bad, actor="user")
            with pytest.raises(ValueError):
                idx2.forget_folder(bad, actor="user")
    finally:
        idx2.close()

    assert b"crashtoken9999" not in db_path.read_bytes()
    wal_path = tmp_path / "crash.sqlite-wal"
    if wal_path.exists():
        assert b"crashtoken9999" not in wal_path.read_bytes()


def test_case_insensitive_missing_paths_and_unc_offline_detection(tmp_path: Path, monkeypatch):
    import shutil

    docs = tmp_path / "Docs"
    docs.mkdir()
    note = docs / "Alpha.txt"
    note.write_text("casefoldtoken777", encoding="utf-8")
    docs_upper = Path(str(docs).replace("Docs", "DOCS"))
    note_upper = Path(str(note).replace("Alpha.txt", "ALPHA.TXT"))

    idx = OptInFolderIndex(tmp_path / "case_unc.sqlite")
    try:
        idx.add_folder(docs, actor="user")
        assert idx.scan_once()["indexed"] == 1

        # Remove folder to simulate offline/missing path where resolve() preserves caller casing.
        shutil.rmtree(docs)
        p_res = idx.pause_folder(docs_upper, actor="user")
        assert p_res["paused"] is True and p_res["updated"] is True
        r_res = idx.resume_folder(docs_upper, actor="user")
        assert r_res["paused"] is False and r_res["updated"] is True
        fg = idx.forget_folder(docs_upper, actor="user")
        assert fg["remaining_hits"] == 0

        # Recreate folder with original casing; add_folder must clear the DOCS tombstone so scan indexes files.
        docs.mkdir()
        note.write_text("casefoldtoken777", encoding="utf-8")
        idx.add_folder(docs, actor="user")
        assert idx.scan_once()["indexed"] == 1
        assert len(idx.search("casefoldtoken777")) == 1

        # Single-file forget with uppercase path; unforget_path with original casing clears it.
        fg_f = idx.forget_folder(note_upper, actor="user")
        assert fg_f["remaining_hits"] == 0
        assert idx.unforget_path(note, actor="user")["unforgotten"] is True
        assert idx.scan_once()["indexed"] == 1
        assert len(idx.search("casefoldtoken777")) == 1

        # M3: unreachable UNC share raising FileNotFoundError(winerror=53) counts as skipped_offline.
        unc_root = r"\\10.255.255.1\share\docs"
        with idx.conn:
            idx.conn.execute(
                "INSERT OR IGNORE INTO consented_folders(folder_path, paused, data_class) VALUES (?, 0, 'P0')",
                (unc_root,),
            )
        orig_lstat = os.lstat

        def _fake_lstat(path, *args, **kwargs):
            if str(path) == unc_root:
                err = FileNotFoundError(2, "The network path was not found")
                err.winerror = 53
                raise err
            return orig_lstat(path, *args, **kwargs)

        monkeypatch.setattr(os, "lstat", _fake_lstat)
        rep_unc = idx.scan_once()
        assert rep_unc["skipped_offline"] >= 1
    finally:
        idx.close()


def test_scheduler_integration_defers_during_voice_priority(tmp_path: Path):
    docs = tmp_path / "notes"
    docs.mkdir()
    (docs / "a.txt").write_text("schedulertoken123", encoding="utf-8")

    clock = [0.0]
    voice_on = [True]
    mem = _FakeMembrane()
    sched = MaintenanceScheduler(
        mem,
        cycles={"wal_checkpoint": 2},
        tick_seconds=10.0,
        clock=lambda: clock[0],
        voice_active=lambda: voice_on[0],
    )
    idx = OptInFolderIndex(tmp_path / "index.sqlite")
    try:
        idx.add_folder(docs, actor="user")
        idx.register_with_scheduler(sched, interval_cycles=17)

        clock[0] = 170.0
        deferred = sched.tick()
        assert any(r["job"] == "folder_index_scan" and r["status"] == "deferred" for r in deferred)
        assert idx.search("schedulertoken123") == []

        voice_on[0] = False
        clock[0] = 180.0
        ran = sched.tick()
        assert any(r["job"] == "folder_index_scan" and r["status"] == "ran" for r in ran)
        assert len(idx.search("schedulertoken123")) == 1
    finally:
        idx.close()


def test_ancestor_link_refused_and_non_path_inputs_and_open_wal_checkpoint(tmp_path: Path, monkeypatch):
    import sqlite3
    from scaffold.docs_pipeline import folder_index as fi

    parent = tmp_path / "anc_parent"
    child = parent / "sub"
    child.mkdir(parents=True)
    db_path = tmp_path / "wal_chk.sqlite"

    idx = OptInFolderIndex(db_path)
    try:
        # Claude Round 8 Minor 2: non-path values raise ValueError (never TypeError).
        for bad in (5, None, ["a"], b"bytes"):
            with pytest.raises(ValueError):
                idx.add_folder(bad, actor="user")
            with pytest.raises(ValueError):
                idx.pause_folder(bad, actor="user")
            with pytest.raises(ValueError):
                idx.resume_folder(bad, actor="user")
            with pytest.raises(ValueError):
                idx.unforget_path(bad, actor="user")
            with pytest.raises(ValueError):
                idx.forget_folder(bad, actor="user")

        # Codex I1: intermediate ancestor link/reparse point is refused before resolve().
        orig_is_link = fi._is_link_or_reparse
        monkeypatch.setattr(fi, "_is_link_or_reparse", lambda p: Path(p) == parent or orig_is_link(p))
        with pytest.raises(PermissionError, match="folder link"):
            idx.add_folder(child, actor="user")
        monkeypatch.setattr(fi, "_is_link_or_reparse", orig_is_link)
    finally:
        idx.close()

    # Claude Round 8 Minor 1: best-effort wal_checkpoint(TRUNCATE) on open flushes leftover WAL bytes.
    import shutil

    wal_path = tmp_path / "wal_chk.sqlite-wal"
    crash_db = tmp_path / "wal_crash.sqlite"
    crash_wal = tmp_path / "wal_crash.sqlite-wal"
    raw_conn = sqlite3.connect(str(db_path))
    try:
        raw_conn.execute("PRAGMA wal_autocheckpoint = 0")
        raw_conn.execute("PRAGMA journal_mode = WAL")
        raw_conn.execute("INSERT INTO forgotten_subtrees(folder_path) VALUES (?)", ("C:\\leftover_wal_marker",))
        raw_conn.commit()
        assert wal_path.exists() and wal_path.stat().st_size > 0
        shutil.copy2(db_path, crash_db)
        shutil.copy2(wal_path, crash_wal)
    finally:
        raw_conn.close()
    assert crash_wal.exists() and crash_wal.stat().st_size > 0
    assert b"leftover_wal_marker" in crash_wal.read_bytes()
    idx_reopen = OptInFolderIndex(crash_db)
    try:
        assert not crash_wal.exists() or crash_wal.stat().st_size == 0
    finally:
        idx_reopen.close()

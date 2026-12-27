"""Passive opt-in semantic folder indexer (COMP-04 / A11 / A12).

Charter §12 invariants:
- HANDSFREE_LEVEL = "H2", DATA_CLASS_MAX = "P0".
- ZERO default folders. Explicit user consent (actor="user", M3) per folder.
- All indexed snippets are tagged data_class="P0" and untrusted_data=True (data, never instructions).
- Excludes credentials, .env*, private keys, .git, and browser profile roots BEFORE reading bytes (A11).
- Rejects symlinks, junctions, traversal, and protected MOM/alarm/b2-b4 roots.
- Polls by (mtime_ns, size, sha256) with zero new filesystem-watcher dependencies.
- Runs through MaintenanceScheduler so voice priority (M6) defers scans whole.
- forget_folder() removes consent + SQL rows + FTS5 rows, truncates WAL, and proves 0 hits.
"""
from __future__ import annotations

import contextlib
import hashlib
import os
import re
import sqlite3
import stat
import threading
from pathlib import Path
from typing import Any

from scaffold.harmonia.maintenance_scheduler import MaintenanceScheduler

HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P0"

DEFAULT_MAX_FILE_BYTES = 2 * 1024 * 1024
INDEXABLE_EXTS = frozenset({".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml", ".py", ".js", ".ts", ".mjs"})

_EXCLUDED_DIR_PARTS = frozenset({
    ".git",
    ".ssh",
    ".aws",
    ".gnupg",
    "gnupg",
    ".kube",
    ".docker",
    ".npm",
    "node_modules",
    "__pycache__",
    "user data",
    "profiles",
    "google-chrome",
    "chromium",
    "firefox",
    "mozilla",
    "opera software",
    "opera",
    "vivaldi",
    "arc",
    "waterfox",
    "librewolf",
    "tor browser",
    "microsoft edge",
    "brave-browser",
    "bravesoftware",
    "mom-postiz",
    "b2",
    "b3",
    "b4",
})
_EXCLUDED_FILE_NAMES = frozenset({
    "cookies",
    "cookies-journal",
    "login data",
    "login data-journal",
    "web data",
    "local state",
    "key4.db",
    "cert9.db",
    "history",
    "logins.json",
    "places.sqlite",
    "credentials",
    "credentials.json",
    "service-account.json",
    "service_account.json",
    "application_default_credentials.json",
    "token.json",
    "tokens.json",
    "auth.json",
    "secret.json",
    "secrets.json",
    ".netrc",
    ".pypirc",
    ".npmrc",
    ".git-credentials",
    "known_hosts",
    "authorized_keys",
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "id_dsa",
})
_EXCLUDED_FILE_PATTERNS = (
    re.compile(r"^\.env(\..+)?$", re.I),
    re.compile(r"\.(pem|key|pfx|p12|kdbx|gpg)$", re.I),
    re.compile(r"^id_(rsa|ed25519|ecdsa|dsa)(\.pub)?$", re.I),
    re.compile(r"(^|[._-])(service[-_]?account|credentials?|secrets?|token|apikey|api[-_]?key|private[-_]?key)([._-]|$)", re.I),
)
_PROTECTED_MARKERS = (
    "mom-postiz",
    "apps/alarm",
    "chrome/user data",
    "edge/user data",
    "firefox/profiles",
    ".config/google-chrome",
    ".config/chromium",
    ".config/brave-browser",
    ".config/opera",
    ".config/vivaldi",
    ".mozilla/firefox",
    "mozilla/firefox",
    "opera software",
    "application support/google/chrome",
    "application support/firefox",
    "bravesoftware",
    "/.ssh",
    "/.aws",
    "/.gnupg",
)
_BROWSER_PROFILE_SENTINELS = frozenset({
    "cookies",
    "login data",
    "web data",
    "local state",
    "key4.db",
    "logins.json",
    "places.sqlite",
    "cert9.db",
})


def _is_link_or_reparse(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    return bool(getattr(st, "st_file_attributes", 0) & reparse_flag)


def _is_protected_path(path: Path) -> bool:
    norm = str(path).replace("\\", "/").lower()
    if any(marker in norm for marker in _PROTECTED_MARKERS):
        return True
    parts = {p.lower() for p in path.parts}
    return bool(parts & _EXCLUDED_DIR_PARTS)


def _is_browser_profile_dir(path: Path) -> bool:
    try:
        with os.scandir(path) as it:
            return any(entry.name.lower() in _BROWSER_PROFILE_SENTINELS for entry in it)
    except OSError:
        return False


def _is_excluded_file(rel: Path) -> bool:
    if any(part.lower() in _EXCLUDED_DIR_PARTS for part in rel.parts[:-1]):
        return True
    name_low = rel.name.lower()
    if name_low in _EXCLUDED_FILE_NAMES:
        return True
    return any(pat.search(rel.name) for pat in _EXCLUDED_FILE_PATTERNS)


def _has_link_or_reparse_in_ancestors(path: Path) -> bool:
    cur = Path(os.path.abspath(str(path)))
    while True:
        if _is_link_or_reparse(cur):
            return True
        if cur == cur.parent:
            return False
        cur = cur.parent


def _validate_path_input(folder_path: str | Path) -> str:
    if not isinstance(folder_path, (str, os.PathLike)):
        raise ValueError("folder_path must be a text path")
    raw = os.fspath(folder_path)
    if not isinstance(raw, str):
        raise ValueError("folder_path must be a text path")
    if "\x00" in raw:
        raise ValueError("folder_path must not contain NUL bytes")
    if not raw.strip():
        raise ValueError("folder_path must not be empty")
    return raw


def _safe_canonical(path: str | Path) -> Path:
    raw_str = _validate_path_input(path)
    p = Path(raw_str)
    try:
        return p.resolve(strict=False)
    except OSError:
        return Path(os.path.normpath(str(p)))


def _norm_key(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _norm_parts(path: str | Path) -> tuple[str, ...]:
    return tuple(os.path.normcase(part) for part in Path(os.path.normpath(str(path))).parts)


def _path_is_same_or_under(path: str | Path, ancestor: str | Path) -> bool:
    p_parts = _norm_parts(path)
    a_parts = _norm_parts(ancestor)
    return len(p_parts) >= len(a_parts) and p_parts[: len(a_parts)] == a_parts


def _is_blocked_most_specific(
    path: Path,
    *,
    active_consented: list[Path],
    blocked: list[Path],
) -> bool:
    """Most-specific consent/forget/pause rule wins; ties fail closed (blocked)."""
    matched_blocked = [_norm_parts(b) for b in blocked if _path_is_same_or_under(path, b)]
    if not matched_blocked:
        return False
    deepest_blocked = max(len(bp) for bp in matched_blocked)
    matched_active = [_norm_parts(c) for c in active_consented if _path_is_same_or_under(path, c)]
    deepest_active = max((len(cp) for cp in matched_active), default=-1)
    return deepest_blocked >= deepest_active


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_fts_query(query: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9_]+", query)
    return " ".join(f'"{tok}"' for tok in tokens[:16])


class OptInFolderIndex:
    """Consent-gated local SQLite WAL + FTS5 folder index (P0, untrusted_data=True).

    When passphrase or recovery_code is supplied (or a `<db_path>.vault.json` sidecar already exists),
    reuses `scaffold.harmonia.schema` (`unlock_vault` / `derive_vault_keys`) for SQLCipher encryption
    supporting both passphrase and recovery code slots (fail-closed if missing or wrong, and refuses
    to encrypt over an existing plaintext SQLite DB without leaving a sidecar).
    In both encrypted and plaintext modes, `PRAGMA secure_delete=ON`, FTS5 `secure-delete=1`,
    `VACUUM`, and verified `PRAGMA wal_checkpoint(TRUNCATE)` ensure forgotten text is wiped.
    """

    def __init__(
        self,
        db_path: str | Path,
        *,
        max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
        passphrase: str | None = None,
        recovery_code: str | None = None,
    ) -> None:
        from scaffold.harmonia.schema import _SQLITE_MAGIC, derive_vault_keys, unlock_vault, vault_path

        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_file_bytes = int(max_file_bytes)
        self._lock = threading.RLock()
        vp = vault_path(self.db_path)
        if passphrase is not None or recovery_code is not None or vp.exists():
            if not vp.exists() and self.db_path.exists() and self.db_path.read_bytes()[:16] == _SQLITE_MAGIC:
                raise ValueError("refusing to encrypt over an existing plaintext folder index")
            master = unlock_vault(self.db_path, passphrase, recovery_code)
            key_hex, _ = derive_vault_keys(master)
            import sqlcipher3.dbapi2 as sqlcipher

            self.conn = sqlcipher.connect(str(self.db_path), check_same_thread=False)
            self.conn.row_factory = sqlcipher.Row
            self.conn.execute("PRAGMA cipher_log_level = NONE")
            self.conn.execute(f"PRAGMA key = \"x'{key_hex}'\"")
            self.conn.execute("PRAGMA cipher_compatibility = 4")
            try:
                self.conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
            except Exception as exc:
                self.conn.close()
                raise PermissionError("failed to unlock encrypted folder index") from exc
            self.encrypted = True
        else:
            self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            self.encrypted = False
        self.conn.execute("PRAGMA secure_delete = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._init_schema()

    def _init_schema(self) -> None:
        with self.conn:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS consented_folders (
                    folder_path TEXT PRIMARY KEY,
                    paused INTEGER NOT NULL DEFAULT 0,
                    data_class TEXT NOT NULL DEFAULT 'P0'
                )
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS indexed_files (
                    file_path TEXT PRIMARY KEY,
                    folder_path TEXT NOT NULL,
                    mtime_ns INTEGER NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    data_class TEXT NOT NULL DEFAULT 'P0',
                    untrusted_data INTEGER NOT NULL DEFAULT 1,
                    FOREIGN KEY (folder_path) REFERENCES consented_folders(folder_path) ON DELETE CASCADE
                )
                """
            )
            self.conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS indexed_fts USING fts5(
                    file_path UNINDEXED,
                    folder_path UNINDEXED,
                    content
                )
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS forgotten_subtrees (
                    folder_path TEXT PRIMARY KEY
                )
                """
            )
            self.conn.execute("INSERT INTO indexed_fts(indexed_fts, rank) VALUES ('secure-delete', 1)")
        self._recover_orphaned_fts_locked()
        with contextlib.suppress(Exception):
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def _purge_fts_rowids_locked(self, rowids: list[int]) -> int:
        """Delete FTS5 rows, compact posting lists, restore secure-delete=1, VACUUM, and truncate WAL."""
        if rowids:
            try:
                with self.conn:
                    self.conn.execute("INSERT INTO indexed_fts(indexed_fts, rank) VALUES ('secure-delete', 0)")
                    self.conn.executemany(
                        "DELETE FROM indexed_fts WHERE rowid = ?",
                        [(rid,) for rid in rowids],
                    )
                    self.conn.execute("INSERT INTO indexed_fts(indexed_fts) VALUES ('optimize')")
                    self.conn.execute("INSERT INTO indexed_fts(indexed_fts, rank) VALUES ('secure-delete', 1)")
            except BaseException:
                with contextlib.suppress(Exception):
                    with self.conn:
                        self.conn.execute("INSERT INTO indexed_fts(indexed_fts, rank) VALUES ('secure-delete', 1)")
                raise
        else:
            with self.conn:
                self.conn.execute("INSERT INTO indexed_fts(indexed_fts, rank) VALUES ('secure-delete', 1)")
        self.conn.execute("VACUUM")
        chk = self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if chk is None or int(chk[0]) != 0:
            raise RuntimeError(f"WAL checkpoint incomplete after forget: {chk!r}")
        return int(chk[0])

    def _recover_orphaned_fts_locked(self) -> int:
        """Wipe any orphaned FTS5 rows left if a prior process crashed between metadata commit and FTS purge."""
        orphan_rows = self.conn.execute(
            """
            SELECT f.rowid
            FROM indexed_fts f
            LEFT JOIN indexed_files m ON m.file_path = f.file_path
            WHERE m.file_path IS NULL
            """
        ).fetchall()
        orphan_rowids = [int(r[0]) for r in orphan_rows]
        if not orphan_rowids:
            return 0
        self._purge_fts_rowids_locked(orphan_rowids)
        return len(orphan_rowids)

    def close(self) -> None:
        self.conn.close()

    @contextlib.contextmanager
    def locked(self):
        """Acquire the index lock (global lock order: index lock BEFORE coordinator profile lock)."""
        with self._lock:
            yield

    def _check_user_actor(self, actor: str) -> None:
        if actor != "user":
            raise PermissionError(f"M3: only actor='user' may change folder consent, got {actor!r}")

    def _validate_root(self, folder_path: str | Path) -> str:
        raw_str = _validate_path_input(folder_path)
        raw = Path(raw_str)
        if ".." in raw.parts or _is_link_or_reparse(raw) or _has_link_or_reparse_in_ancestors(raw):
            raise PermissionError(f"folder link or traversal refused: {folder_path}")
        resolved = raw.resolve(strict=True)
        if not resolved.is_dir():
            raise ValueError(f"not a directory: {folder_path}")
        if _is_protected_path(resolved) or _is_browser_profile_dir(resolved):
            raise PermissionError(f"protected folder cannot be indexed: {resolved}")
        return str(resolved)

    def _matching_rows(self, table: str, target_key: str) -> list[str]:
        if table not in ("consented_folders", "forgotten_subtrees"):
            raise ValueError(f"unsupported table: {table}")
        return [
            r["folder_path"]
            for r in self.conn.execute(f"SELECT folder_path FROM {table}").fetchall()
            if _norm_key(r["folder_path"]) == target_key
        ]

    def add_folder(
        self,
        folder_path: str | Path,
        *,
        actor: str = "user",
        commit_guard: Any = None,
    ) -> dict[str, Any]:
        self._check_user_actor(actor)
        # Validate and resolve strictly outside self._lock and commit_guard (no I/O under coordinator lock).
        canonical = self._validate_root(folder_path)
        canon_key = _norm_key(canonical)
        with self._lock:
            stale_forgotten = self._matching_rows("forgotten_subtrees", canon_key)
            existing_consented = self._matching_rows("consented_folders", canon_key)
            guard_cm = commit_guard() if callable(commit_guard) else contextlib.nullcontext()
            with guard_cm:
                with self.conn:
                    if stale_forgotten:
                        self.conn.executemany(
                            "DELETE FROM forgotten_subtrees WHERE folder_path = ?",
                            [(fp,) for fp in stale_forgotten],
                        )
                    if not existing_consented:
                        self.conn.execute(
                            "INSERT OR IGNORE INTO consented_folders(folder_path, paused, data_class) VALUES (?, 0, 'P0')",
                            (canonical,),
                        )
        return {"folder_path": canonical, "paused": False, "data_class": "P0"}

    def pause_folder(
        self,
        folder_path: str | Path,
        *,
        actor: str = "user",
        commit_guard: Any = None,
    ) -> dict[str, Any]:
        self._check_user_actor(actor)
        canonical = str(_safe_canonical(folder_path))
        canon_key = _norm_key(canonical)
        with self._lock:
            matched = self._matching_rows("consented_folders", canon_key)
            guard_cm = commit_guard() if callable(commit_guard) else contextlib.nullcontext()
            with guard_cm:
                with self.conn:
                    changed = sum(
                        self.conn.execute(
                            "UPDATE consented_folders SET paused = 1 WHERE folder_path = ?",
                            (fp,),
                        ).rowcount
                        for fp in matched
                    )
        return {"folder_path": canonical, "paused": True, "updated": bool(changed)}

    def resume_folder(
        self,
        folder_path: str | Path,
        *,
        actor: str = "user",
        commit_guard: Any = None,
    ) -> dict[str, Any]:
        self._check_user_actor(actor)
        canonical = str(_safe_canonical(folder_path))
        canon_key = _norm_key(canonical)
        with self._lock:
            matched = self._matching_rows("consented_folders", canon_key)
            guard_cm = commit_guard() if callable(commit_guard) else contextlib.nullcontext()
            with guard_cm:
                with self.conn:
                    changed = sum(
                        self.conn.execute(
                            "UPDATE consented_folders SET paused = 0 WHERE folder_path = ?",
                            (fp,),
                        ).rowcount
                        for fp in matched
                    )
        return {"folder_path": canonical, "paused": False, "updated": bool(changed)}

    def unforget_path(
        self,
        folder_path: str | Path,
        *,
        actor: str = "user",
        commit_guard: Any = None,
    ) -> dict[str, Any]:
        """Remove a path (including a previously forgotten single file) from forgotten_subtrees."""
        self._check_user_actor(actor)
        canonical = str(_safe_canonical(folder_path))
        canon_key = _norm_key(canonical)
        with self._lock:
            matched = self._matching_rows("forgotten_subtrees", canon_key)
            guard_cm = commit_guard() if callable(commit_guard) else contextlib.nullcontext()
            with guard_cm:
                with self.conn:
                    changed = sum(
                        self.conn.execute(
                            "DELETE FROM forgotten_subtrees WHERE folder_path = ?",
                            (fp,),
                        ).rowcount
                        for fp in matched
                    )
        return {"folder_path": canonical, "unforgotten": bool(changed)}

    def list_folders(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT folder_path, paused, data_class FROM consented_folders ORDER BY folder_path"
            ).fetchall()
        return [{"folder_path": r["folder_path"], "paused": bool(r["paused"]), "data_class": r["data_class"]} for r in rows]

    def forget_folder(
        self,
        folder_path: str | Path,
        *,
        actor: str = "user",
        commit_guard: Any = None,
    ) -> dict[str, Any]:
        self._check_user_actor(actor)
        target_root = _safe_canonical(folder_path)
        canonical = str(target_root)
        canon_key = _norm_key(canonical)

        def _under_target(raw_p: str) -> bool:
            return _path_is_same_or_under(raw_p, target_root)

        with self._lock:
            all_files = self.conn.execute("SELECT file_path, folder_path FROM indexed_files").fetchall()
            all_fts = self.conn.execute("SELECT rowid, file_path, folder_path FROM indexed_fts").fetchall()
            all_folders = [r["folder_path"] for r in self.conn.execute("SELECT folder_path FROM consented_folders").fetchall()]
            existing_forgotten = self._matching_rows("forgotten_subtrees", canon_key)

            drop_files = sorted({
                r["file_path"] for r in all_files
                if _under_target(r["folder_path"]) or _under_target(r["file_path"])
            })
            drop_fts_rowids = sorted({
                int(r["rowid"]) for r in all_fts
                if _under_target(r["folder_path"]) or _under_target(r["file_path"])
            })
            drop_folders = sorted({cf for cf in all_folders if _under_target(cf)})
            ancestors = sorted({
                cf for cf in all_folders
                if cf not in drop_folders and _path_is_same_or_under(target_root, cf)
            })

            removed_files = 0
            removed_folders = 0
            guard_cm = commit_guard() if callable(commit_guard) else contextlib.nullcontext()
            # Phase 1 (under commit_guard): drop metadata/consent and record tombstone so search()
            # immediately returns 0 hits without holding the coordinator lock during FTS5 text purge.
            with guard_cm:
                with self.conn:
                    if drop_files:
                        removed_files += self.conn.executemany(
                            "DELETE FROM indexed_files WHERE file_path = ?",
                            [(fp,) for fp in drop_files],
                        ).rowcount
                    if drop_folders:
                        removed_folders += self.conn.executemany(
                            "DELETE FROM consented_folders WHERE folder_path = ?",
                            [(cf,) for cf in drop_folders],
                        ).rowcount
                    if existing_forgotten:
                        self.conn.executemany(
                            "DELETE FROM forgotten_subtrees WHERE folder_path = ?",
                            [(fp,) for fp in existing_forgotten],
                        )
                    self.conn.execute("INSERT OR IGNORE INTO forgotten_subtrees(folder_path) VALUES (?)", (canonical,))
            # Phase 2 (after commit_guard exits, still under self._lock): purge FTS5 text, optimize,
            # restore secure-delete=1, VACUUM, and truncate WAL.
            wal_busy = self._purge_fts_rowids_locked(drop_fts_rowids)

            rem_files = sum(
                1 for r in self.conn.execute("SELECT file_path, folder_path FROM indexed_files").fetchall()
                if _under_target(r["folder_path"]) or _under_target(r["file_path"])
            )
            rem_fts = sum(
                1 for r in self.conn.execute("SELECT file_path, folder_path FROM indexed_fts").fetchall()
                if _under_target(r["folder_path"]) or _under_target(r["file_path"])
            )
        return {
            "folder_path": canonical,
            "removed_folders": removed_folders,
            "removed_files": removed_files,
            "remaining_hits": int(rem_files + rem_fts),
            "wal_checkpoint_busy": wal_busy,
            "still_covered_by": ancestors,
            "excluded_from_ancestors": bool(ancestors),
            "encrypted": self.encrypted,
        }

    def scan_once(self, *, should_abort: Any = None) -> dict[str, Any]:
        """Poll all unpaused consented folders by (mtime_ns, size, sha256)."""
        with self._lock:
            return self._scan_once_locked(should_abort=should_abort)

    def _scan_once_locked(self, *, should_abort: Any = None) -> dict[str, Any]:
        folders = self.conn.execute(
            "SELECT folder_path, paused FROM consented_folders ORDER BY folder_path"
        ).fetchall()
        active_consented = [Path(r["folder_path"]) for r in folders if not r["paused"]]
        paused_roots = [Path(r["folder_path"]) for r in folders if r["paused"]]
        forgotten_roots = [
            Path(r["folder_path"])
            for r in self.conn.execute("SELECT folder_path FROM forgotten_subtrees").fetchall()
        ]
        blocked_roots = paused_roots + forgotten_roots
        indexed = 0
        skipped_excluded = 0
        skipped_links = 0
        skipped_offline = 0
        removed = 0
        paused_count = 0

        def _aborted() -> bool:
            return callable(should_abort) and bool(should_abort())

        def _abort_result() -> dict[str, Any]:
            return {
                "indexed": indexed,
                "removed": removed,
                "paused_folders": paused_count,
                "skipped_excluded": skipped_excluded,
                "skipped_links": skipped_links,
                "skipped_offline": skipped_offline,
                "aborted": True,
            }

        for row in folders:
            if _aborted():
                return _abort_result()
            folder_str = row["folder_path"]
            if row["paused"]:
                paused_count += 1
                continue
            root = Path(folder_str)
            try:
                st_root = os.lstat(root)
            except FileNotFoundError as exc:
                winerr = getattr(exc, "winerror", None)
                if winerr in (53, 64, 67, 121, 1231, 1232) or (str(root).startswith("\\\\") and winerr not in (2, 3)):
                    skipped_offline += 1
                continue
            except OSError:
                skipped_offline += 1
                continue
            reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
            if stat.S_ISLNK(st_root.st_mode) or bool(getattr(st_root, "st_file_attributes", 0) & reparse_flag):
                skipped_links += 1
                continue
            if not stat.S_ISDIR(st_root.st_mode):
                continue
            if _has_link_or_reparse_in_ancestors(root):
                skipped_links += 1
                continue
            try:
                root_resolved = root.resolve(strict=True)
            except OSError:
                skipped_offline += 1
                continue
            if _is_protected_path(root_resolved) or _is_browser_profile_dir(root_resolved):
                continue
            if _is_blocked_most_specific(
                root_resolved, active_consented=active_consented, blocked=forgotten_roots
            ):
                continue
            seen_files: set[str] = set()

            for dirpath, dirnames, filenames in os.walk(root_resolved, followlinks=False):
                if _aborted():
                    return _abort_result()
                dp = Path(dirpath)
                # Prune excluded, protected, browser-profile, paused, forgotten, or symlinked dirs before descending.
                kept_dirs = []
                for d in dirnames:
                    cand = dp / d
                    if _is_link_or_reparse(cand):
                        skipped_links += 1
                        continue
                    try:
                        cand_res = cand.resolve(strict=True)
                    except OSError:
                        skipped_links += 1
                        continue
                    if (
                        d.lower() in _EXCLUDED_DIR_PARTS
                        or _is_protected_path(cand_res)
                        or _is_browser_profile_dir(cand_res)
                        or _is_blocked_most_specific(
                            cand_res, active_consented=active_consented, blocked=blocked_roots
                        )
                    ):
                        skipped_excluded += 1
                        continue
                    kept_dirs.append(d)
                dirnames[:] = kept_dirs

                for name in filenames:
                    if _aborted():
                        return _abort_result()
                    fpath = dp / name
                    if _is_link_or_reparse(fpath):
                        skipped_links += 1
                        continue
                    try:
                        rel = fpath.relative_to(root_resolved)
                    except ValueError:
                        skipped_links += 1
                        continue
                    if _is_excluded_file(rel):
                        skipped_excluded += 1
                        continue
                    if fpath.suffix.lower() not in INDEXABLE_EXTS:
                        continue
                    try:
                        resolved = fpath.resolve(strict=True)
                    except OSError:
                        continue
                    if not resolved.is_relative_to(root_resolved):
                        skipped_links += 1
                        continue
                    if _is_protected_path(resolved):
                        skipped_excluded += 1
                        continue
                    if _is_blocked_most_specific(
                        resolved, active_consented=active_consented, blocked=blocked_roots
                    ):
                        skipped_excluded += 1
                        continue
                    try:
                        st = resolved.stat()
                    except OSError:
                        continue
                    if not stat.S_ISREG(st.st_mode) or st.st_size > self.max_file_bytes:
                        continue

                    fstr = str(resolved)
                    seen_files.add(fstr)
                    existing = self.conn.execute(
                        "SELECT mtime_ns, size_bytes, sha256 FROM indexed_files WHERE file_path = ?",
                        (fstr,),
                    ).fetchone()
                    if existing and existing["mtime_ns"] == st.st_mtime_ns and existing["size_bytes"] == st.st_size:
                        continue

                    try:
                        raw = resolved.read_bytes()
                    except OSError:
                        continue
                    digest = _sha256_bytes(raw)
                    if existing and existing["sha256"] == digest:
                        with self.conn:
                            self.conn.execute(
                                "UPDATE indexed_files SET mtime_ns = ?, size_bytes = ? WHERE file_path = ?",
                                (st.st_mtime_ns, st.st_size, fstr),
                            )
                        continue

                    text = raw.decode("utf-8", errors="replace")
                    with self.conn:
                        self.conn.execute(
                            """
                            INSERT OR REPLACE INTO indexed_files
                            (file_path, folder_path, mtime_ns, size_bytes, sha256, data_class, untrusted_data)
                            VALUES (?, ?, ?, ?, ?, 'P0', 1)
                            """,
                            (fstr, folder_str, st.st_mtime_ns, st.st_size, digest),
                        )
                        self.conn.execute("DELETE FROM indexed_fts WHERE file_path = ?", (fstr,))
                        self.conn.execute(
                            "INSERT INTO indexed_fts(file_path, folder_path, content) VALUES (?, ?, ?)",
                            (fstr, folder_str, text),
                        )
                    indexed += 1

            # Drop vanished files inside this folder.
            prior = self.conn.execute(
                "SELECT file_path FROM indexed_files WHERE folder_path = ?", (folder_str,)
            ).fetchall()
            for p_row in prior:
                if p_row["file_path"] not in seen_files:
                    with self.conn:
                        self.conn.execute("DELETE FROM indexed_fts WHERE file_path = ?", (p_row["file_path"],))
                        self.conn.execute("DELETE FROM indexed_files WHERE file_path = ?", (p_row["file_path"],))
                    removed += 1

        return {
            "indexed": indexed,
            "removed": removed,
            "paused_folders": paused_count,
            "skipped_excluded": skipped_excluded,
            "skipped_links": skipped_links,
            "skipped_offline": skipped_offline,
        }

    def search(self, query: str, *, limit: int = 20) -> list[dict[str, Any]]:
        safe = _safe_fts_query(query)
        if not safe:
            return []
        with self._lock:
            rows = self.conn.execute(
                """
                SELECT f.file_path, f.folder_path, snippet(indexed_fts, 2, '[', ']', '...', 12) AS excerpt,
                       m.sha256, m.data_class, m.untrusted_data
                FROM indexed_fts f
                JOIN indexed_files m ON m.file_path = f.file_path
                WHERE indexed_fts MATCH ?
                LIMIT ?
                """,
                (safe, max(1, min(int(limit), 100))),
            ).fetchall()
        return [
            {
                "file_path": r["file_path"],
                "folder_path": r["folder_path"],
                "excerpt": r["excerpt"],
                "sha256": r["sha256"],
                "data_class": r["data_class"],
                "untrusted_data": bool(r["untrusted_data"]),
            }
            for r in rows
        ]

    def register_with_scheduler(
        self,
        scheduler: MaintenanceScheduler,
        *,
        job_name: str = "folder_index_scan",
        interval_cycles: int | None = None,
    ) -> str:
        """Attach scan_once to an existing MaintenanceScheduler so M6 voice priority defers scans."""
        if interval_cycles is not None:
            import math

            if type(interval_cycles) is not int or interval_cycles < 1:
                raise ValueError("interval_cycles must be a positive int")
            for other_name, other_c in scheduler.cycles.items():
                if other_name != job_name and math.gcd(interval_cycles, other_c) != 1:
                    raise ValueError(f"interval_cycles={interval_cycles} is not coprime with {other_name}={other_c}")
            scheduler.cycles[job_name] = interval_cycles
        scheduler.jobs[job_name] = lambda _membrane: self.scan_once()
        return job_name

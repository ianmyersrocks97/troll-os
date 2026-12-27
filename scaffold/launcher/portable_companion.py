"""Portable Windows Companion wrapper, export-only importer, and read-only worktree hygiene report (COMP-16).

Charter §12 invariants:
- HANDSFREE_LEVEL = "H1", DATA_CLASS_MAX = "P0".
- Wraps PortableInstallManager: zero admin elevation, zero registry writes, zero auto-start, zero signing (A3).
- Safe export-only import (A11): accepts ONLY explicit user-picked exported files with safe extensions.
  Refuses symlinks, directories, browser profile roots, credential databases, and secret files.
- Read-only worktree hygiene report (5b): NEVER deletes, resets, prunes, or modifies any worktree or ref.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any

from scaffold.v4_governance.windows_ops import PortableInstallManager

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

ALLOWED_EXPORT_EXTS = frozenset({".html", ".json", ".ics", ".csv", ".md", ".txt"})
DEFAULT_MAX_IMPORT_BYTES = 20 * 1024 * 1024
_FORBIDDEN_PROFILE_MARKERS = (
    "chrome/user data",
    "edge/user data",
    "firefox/profiles",
    ".config/google-chrome",
    ".config/chromium",
    ".config/brave-browser",
    ".config/opera",
    ".mozilla/firefox",
    "bravesoftware",
    "opera software",
    "mozilla/firefox",
    "/.ssh",
    "/.aws",
    "/.gnupg",
)
_FORBIDDEN_FILENAMES = frozenset({
    "cookies",
    "cookies-journal",
    "login data",
    "login data-journal",
    "web data",
    "local state",
    "key4.db",
    "logins.json",
    "places.sqlite",
    "credentials.json",
})
_FORBIDDEN_PATTERNS = (
    re.compile(r"^\.env(\..+)?$", re.I),
    re.compile(r"\.(pem|key|pfx|p12|kdbx)$", re.I),
)


def _is_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & reparse_flag)


def _has_link_in_ancestors(path: Path) -> bool:
    cur = Path(os.path.abspath(str(path)))
    while True:
        if (cur.exists() or cur.is_symlink()) and _is_link(cur):
            return True
        if cur == cur.parent:
            return False
        cur = cur.parent


class PortableCompanion:
    """Non-privileged portable Windows wrapper over PortableInstallManager (no admin/registry/autostart)."""

    def __init__(self, target_dir: str | Path | None = None, *, data_dir: str | Path | None = None) -> None:
        self._mgr = PortableInstallManager(target_dir, data_dir=data_dir)

    def install(
        self,
        archive_path: str | Path,
        manifest_path: str | Path,
        target_dir: str | Path,
        *,
        data_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        res = self._mgr.install_from_archive(archive_path, manifest_path, target_dir, data_dir=data_dir)
        return {**res, "auto_start": False, "signed": False, "admin_required": False}

    def verify(self, target_dir: str | Path) -> dict[str, Any]:
        return self._mgr.verify_install(target_dir)

    def repair(
        self,
        archive_path: str | Path,
        manifest_path: str | Path,
        target_dir: str | Path,
    ) -> dict[str, Any]:
        return self._mgr.repair_install(archive_path, manifest_path, target_dir)

    def uninstall(self, target_dir: str | Path, *, data_dir: str | Path | None = None) -> dict[str, Any]:
        return self._mgr.uninstall(target_dir, data_dir=data_dir)


def import_user_export(
    source_file: str | Path,
    dest_dir: str | Path,
    *,
    actor: str = "user",
    max_bytes: int = DEFAULT_MAX_IMPORT_BYTES,
) -> dict[str, Any]:
    """Copy a single explicit user-picked export file into dest_dir (A11: never reads browser profiles)."""
    if actor != "user":
        raise PermissionError(f"M3: only actor='user' may import an export file, got {actor!r}")

    src_raw = Path(source_file)
    if ".." in src_raw.parts:
        raise PermissionError(f"path traversal refused: {source_file}")
    if _is_link(src_raw) or _has_link_in_ancestors(src_raw):
        raise PermissionError(f"symlink/junction refused: {source_file}")
    dest_raw = Path(dest_dir)
    if ".." in dest_raw.parts:
        raise PermissionError(f"path traversal refused: {dest_dir}")
    if _is_link(dest_raw) or _has_link_in_ancestors(dest_raw):
        raise PermissionError(f"symlink/junction refused in dest_dir: {dest_dir}")
    src = src_raw.resolve(strict=True)
    if not src.is_file():
        raise ValueError(f"source must be a regular file: {source_file}")

    from scaffold.docs_pipeline.folder_index import (
        _EXCLUDED_FILE_NAMES,
        _EXCLUDED_FILE_PATTERNS,
        _is_protected_path,
    )

    norm = str(src).replace("\\", "/").lower()
    if any(marker in norm for marker in _FORBIDDEN_PROFILE_MARKERS) or _is_protected_path(src):
        raise PermissionError(f"A11: refusing browser profile or protected path: {src}")
    name_low = src.name.lower()
    if (
        name_low in _FORBIDDEN_FILENAMES
        or name_low in _EXCLUDED_FILE_NAMES
        or any(pat.search(src.name) for pat in _FORBIDDEN_PATTERNS)
        or any(pat.search(src.name) for pat in _EXCLUDED_FILE_PATTERNS)
    ):
        raise PermissionError(f"A11: refusing credential/secret file: {src.name}")
    if src.suffix.lower() not in ALLOWED_EXPORT_EXTS:
        raise ValueError(f"unsupported export extension {src.suffix!r}; allowed: {sorted(ALLOWED_EXPORT_EXTS)}")

    size = src.stat().st_size
    if size > int(max_bytes):
        raise ValueError(f"export exceeds max_bytes ({size} > {max_bytes})")

    dest_root = Path(dest_dir).resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    dest_file = dest_root / src.name
    # Exclusive create: never overwrite an existing file on import.
    fd = os.open(str(dest_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    h = hashlib.sha256()
    try:
        with os.fdopen(fd, "wb") as out_fh, src.open("rb") as in_fh:
            for chunk in iter(lambda: in_fh.read(65536), b""):
                out_fh.write(chunk)
                h.update(chunk)
    except BaseException:
        dest_file.unlink(missing_ok=True)
        raise
    return {
        "ok": True,
        "source": str(src),
        "destination": str(dest_file),
        "bytes": size,
        "sha256": h.hexdigest(),
    }


def _git_ro(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _dir_size_bytes(root: Path) -> int | None:
    if not root.is_dir():
        return None
    total = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        dirnames[:] = [d for d in dirnames if not _is_link(dp / d)]
        for name in filenames:
            fp = dp / name
            if _is_link(fp):
                continue
            try:
                total += os.lstat(fp).st_size
            except OSError:
                continue
    return total


def _parse_worktree_porcelain(text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    for line in text.splitlines():
        if not line.strip():
            if cur.get("path"):
                rows.append(cur)
            cur = {}
            continue
        key, _, val = line.partition(" ")
        if key == "worktree":
            cur["path"] = val.strip()
        elif key == "HEAD":
            cur["head"] = val.strip()
        elif key == "branch":
            cur["branch"] = val.strip()
        elif key in ("detached", "bare", "prunable"):
            cur[key] = True
    if cur.get("path"):
        rows.append(cur)
    return rows


def generate_worktree_hygiene_report(
    repo_root: str | Path,
    *,
    trunk_ref: str = "fe1c779",
) -> dict[str, Any]:
    """Read-only git worktree inventory: HEAD, dirty/untracked counts, merged status. Deletes NOTHING."""
    root = Path(repo_root).resolve(strict=True)
    wt_proc = _git_ro(root, "worktree", "list", "--porcelain")
    if wt_proc.returncode != 0:
        raise RuntimeError(f"git worktree list failed: {wt_proc.stderr.strip()}")
    raw_entries = _parse_worktree_porcelain(wt_proc.stdout)
    entries: list[dict[str, Any]] = []
    for item in raw_entries:
        wt_path = Path(item["path"])
        head = item.get("head")
        exists = wt_path.is_dir()
        dirty: int | None = None
        untracked: int | None = None
        clean: bool | None = None
        if exists and not item.get("bare"):
            st = _git_ro(wt_path, "status", "--porcelain")
            if st.returncode == 0:
                dirty = 0
                untracked = 0
                for line in st.stdout.splitlines():
                    if line.startswith("??"):
                        untracked += 1
                    elif line.strip():
                        dirty += 1
                clean = dirty == 0 and untracked == 0
        merged = None
        if head:
            anc = _git_ro(root, "merge-base", "--is-ancestor", head, trunk_ref)
            if anc.returncode in (0, 1):
                merged = anc.returncode == 0
        entries.append({
            "path": str(wt_path),
            "branch": item.get("branch"),
            "head": head,
            "exists": exists,
            "size_bytes": _dir_size_bytes(wt_path) if exists else None,
            "dirty_count": dirty,
            "untracked_count": untracked,
            "clean": clean,
            "merged_into_trunk": merged,
            "prunable": bool(item.get("prunable", False)),
        })
    return {
        "schema": "hexgenie.worktree_hygiene.v1",
        "repo_root": str(root),
        "trunk_ref": trunk_ref,
        "read_only": True,
        "deleted_count": 0,
        "worktree_count": len(entries),
        "worktrees": entries,
    }

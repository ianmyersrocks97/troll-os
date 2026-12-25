"""Multi-file task undo journal (COMP-05).

Charter §12 invariants:
- HANDSFREE_LEVEL = "H2", DATA_CLASS_MAX = "P0".
- Confines all targets strictly inside workspace_root (rejects traversal, symlinks, protected roots).
- Enforces max_journal_bytes cap (default 64 MiB — safe for the 2 GiB state partition).
- Refuses undo (UndoConflictError) if the user edited any modified/created file after commit_after().
- Atomically restores original bytes, removes files created by the task, and verifies restored SHA-256.
- Explicitly states external effects (sent messages, etc.) cannot be undone.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path
from typing import Any, Callable, Iterable

HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P0"

DEFAULT_MAX_JOURNAL_BYTES = 64 * 1024 * 1024
NON_REVERSIBLE_NOTICE = (
    "Only local workspace files recorded in this journal were undone. "
    "Sent messages, published items, and other external effects cannot be undone."
)
_TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
_PROTECTED_MARKERS = ("mom-postiz", "apps/alarm")


class UndoConflictError(RuntimeError):
    """Raised when one or more files changed after the task finished; nothing was overwritten."""

    def __init__(self, message: str, conflicts: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.conflicts = conflicts


class JournalSizeError(RuntimeError):
    """Raised when snapshotting a task would exceed the journal size ceiling."""


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & reparse_flag)


def _atomic_write_bytes(dest: Path, data: bytes, *, mode: int | None = None) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, suffix=".undo.tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        if mode is not None:
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
        os.replace(tmp, dest)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class TaskUndoJournal:
    """Content-verified multi-file snapshot and rollback journal for T2+ tasks."""

    def __init__(
        self,
        journal_dir: str | Path,
        workspace_root: str | Path,
        *,
        max_journal_bytes: int = DEFAULT_MAX_JOURNAL_BYTES,
    ) -> None:
        self.journal_dir = Path(journal_dir).resolve()
        self.workspace_root = Path(workspace_root).resolve(strict=True)
        if not self.workspace_root.is_dir():
            raise ValueError(f"workspace_root is not a directory: {self.workspace_root}")
        self.max_journal_bytes = int(max_journal_bytes)
        self.journal_dir.mkdir(parents=True, exist_ok=True)

    def _task_dir(self, task_id: str) -> Path:
        if not isinstance(task_id, str) or not _TASK_ID_RE.fullmatch(task_id):
            raise ValueError(f"invalid task_id: {task_id!r}")
        return self.journal_dir / task_id

    def _confine(self, raw_path: str | Path, *, must_exist: bool) -> Path:
        p = Path(raw_path)
        if ".." in p.parts:
            raise PermissionError(f"path traversal refused: {raw_path}")
        cand = p if p.is_absolute() else (self.workspace_root / p)
        if cand.exists() and _is_link(cand):
            raise PermissionError(f"symlink/junction refused: {raw_path}")
        # Walk parents up to workspace_root to reject intermediate links.
        probe = cand.parent
        while probe != self.workspace_root and probe != probe.parent:
            if probe.exists() and _is_link(probe):
                raise PermissionError(f"intermediate symlink refused: {raw_path}")
            probe = probe.parent
        resolved = cand.resolve(strict=must_exist)
        if not resolved.is_relative_to(self.workspace_root):
            raise PermissionError(f"path escapes workspace_root: {raw_path}")
        norm = str(resolved).replace("\\", "/").lower()
        if any(m in norm for m in _PROTECTED_MARKERS):
            raise PermissionError(f"protected path refused: {resolved}")
        return resolved

    def _current_journal_bytes(self) -> int:
        total = 0
        for p in self.journal_dir.rglob("*"):
            if p.is_file():
                try:
                    total += p.stat().st_size
                except OSError:
                    continue
        return total

    def snapshot_before(
        self,
        task_id: str,
        target_paths: Iterable[str | Path],
        *,
        created_paths: Iterable[str | Path] = (),
        external_effects: Iterable[str] = (),
    ) -> dict[str, Any]:
        """Hash and back up target_paths before a T2+ task mutates them."""
        tdir = self._task_dir(task_id)
        if tdir.exists():
            raise ValueError(f"snapshot already exists for task_id={task_id!r}")
        blobs_dir = tdir / "blobs"
        used = self._current_journal_bytes()
        entries: list[dict[str, Any]] = []
        staged_bytes: list[tuple[str, bytes]] = []
        seen_rels: set[str] = set()
        added_bytes = 0

        for tp in target_paths:
            resolved = self._confine(tp, must_exist=True)
            if not resolved.is_file():
                raise ValueError(f"target is not a regular file: {resolved}")
            rel = resolved.relative_to(self.workspace_root).as_posix()
            if rel in seen_rels:
                raise ValueError(f"duplicate target path in snapshot: {rel}")
            seen_rels.add(rel)
            pre_mode = stat.S_IMODE(resolved.stat().st_mode)
            raw = resolved.read_bytes()
            added_bytes += len(raw)
            if used + added_bytes > self.max_journal_bytes:
                raise JournalSizeError(
                    f"snapshot exceeds max_journal_bytes ({used + added_bytes} > {self.max_journal_bytes})"
                )
            digest = hashlib.sha256(raw).hexdigest()
            blob_name = f"{len(staged_bytes):04d}_{digest[:16]}.bak"
            staged_bytes.append((blob_name, raw))
            entries.append({
                "rel_path": rel,
                "kind": "modify",
                "blob_name": blob_name,
                "pre_sha256": digest,
                "pre_size": len(raw),
                "pre_mode": pre_mode,
                "post_sha256": None,
            })

        for cp in created_paths:
            resolved = self._confine(cp, must_exist=False)
            rel = resolved.relative_to(self.workspace_root).as_posix()
            if rel in seen_rels:
                raise ValueError(f"path overlaps target_paths or duplicates created_paths: {rel}")
            if resolved.exists():
                raise FileExistsError(f"created_path already exists before task: {rel}")
            seen_rels.add(rel)
            entries.append({
                "rel_path": rel,
                "kind": "create",
                "blob_name": None,
                "pre_sha256": None,
                "pre_size": 0,
                "post_sha256": None,
            })

        blobs_dir.mkdir(parents=True, exist_ok=True)
        for blob_name, raw in staged_bytes:
            _atomic_write_bytes(blobs_dir / blob_name, raw)

        manifest = {
            "task_id": task_id,
            "workspace_root": str(self.workspace_root),
            "committed": False,
            "undone": False,
            "external_effects": [str(e) for e in external_effects],
            "entries": entries,
        }
        _atomic_write_bytes(
            tdir / "manifest.json",
            json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8"),
        )
        return {
            "task_id": task_id,
            "snapshot_files": len(staged_bytes),
            "declared_created": sum(1 for e in entries if e["kind"] == "create"),
            "bytes_saved": added_bytes,
            "external_effects": manifest["external_effects"],
        }

    def commit_after(
        self,
        task_id: str,
        *,
        created_paths: Iterable[str | Path] = (),
    ) -> dict[str, Any]:
        """Record post-task SHA-256 values after the task finishes."""
        tdir = self._task_dir(task_id)
        mpath = tdir / "manifest.json"
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        if manifest.get("committed"):
            raise RuntimeError(f"task_id={task_id!r} was already committed")
        by_rel = {e["rel_path"]: e for e in manifest["entries"]}
        for cp in created_paths:
            resolved = self._confine(cp, must_exist=False)
            rel = resolved.relative_to(self.workspace_root).as_posix()
            existing = by_rel.get(rel)
            if existing is None or existing.get("kind") != "create":
                raise ValueError(f"created_path was not declared in snapshot_before: {rel}")

        for entry in manifest["entries"]:
            target = self._confine(entry["rel_path"], must_exist=False)
            if target.is_file():
                entry["post_sha256"] = _sha256_file(target)
            else:
                entry["post_sha256"] = None

        manifest["committed"] = True
        _atomic_write_bytes(mpath, json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8"))
        return {"task_id": task_id, "committed": True, "entry_count": len(manifest["entries"])}

    def undo(
        self,
        task_id: str,
        *,
        actor: str = "user",
        before_write: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        """Restore pre-task bytes and delete created files if no post-task user edits occurred."""
        if actor != "user":
            raise PermissionError(f"M3: only actor='user' may undo a task journal, got {actor!r}")
        tdir = self._task_dir(task_id)
        mpath = tdir / "manifest.json"
        if not mpath.is_file():
            raise FileNotFoundError(f"no undo journal for task_id={task_id!r}")
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        if not manifest.get("committed"):
            raise RuntimeError(f"task_id={task_id!r} was never committed; call commit_after first")
        if manifest.get("undone"):
            return {
                "ok": True,
                "already_undone": True,
                "task_id": task_id,
                "restored": [],
                "removed": [],
                "external_effects": manifest.get("external_effects", []),
                "external_effects_undone": False,
                "non_reversible_notice": NON_REVERSIBLE_NOTICE,
            }

        # Phase 1: retry-safe conflict check (accepts files already restored/removed by interrupted undo).
        conflicts: list[dict[str, Any]] = []
        current_states: list[tuple[dict[str, Any], Path, str | None]] = []
        for entry in manifest["entries"]:
            target = self._confine(entry["rel_path"], must_exist=False)
            expected_post = entry.get("post_sha256")
            current_sha = _sha256_file(target) if target.is_file() else None
            if entry["kind"] == "modify":
                already_undone = current_sha == entry.get("pre_sha256")
            else:
                already_undone = current_sha is None
            if current_sha != expected_post and not already_undone:
                conflicts.append({
                    "rel_path": entry["rel_path"],
                    "expected_post_sha256": expected_post,
                    "current_sha256": current_sha,
                })
            current_states.append((entry, target, current_sha))
        if conflicts:
            raise UndoConflictError(
                f"undo refused: {len(conflicts)} file(s) were edited after task {task_id}",
                conflicts,
            )

        # Phase 2: pre-verify EVERY backup blob BEFORE the first write so corruption never overwrites user files.
        verified_blobs: dict[str, bytes] = {}
        for entry, _target, current_sha in current_states:
            if entry["kind"] != "modify" or current_sha == entry["pre_sha256"]:
                continue
            blob_name = entry.get("blob_name")
            if not isinstance(blob_name, str) or not blob_name or "/" in blob_name or "\\" in blob_name or ".." in blob_name:
                raise RuntimeError(f"invalid backup blob reference for {entry['rel_path']}")
            blob = tdir / "blobs" / blob_name
            if not blob.is_file():
                raise RuntimeError(f"missing backup blob for {entry['rel_path']}")
            raw = blob.read_bytes()
            if hashlib.sha256(raw).hexdigest() != entry["pre_sha256"]:
                raise RuntimeError(f"backup blob integrity check failed for {entry['rel_path']}")
            verified_blobs[entry["rel_path"]] = raw

        # Re-check caller guard (STOP/guest/profile binding) right before the first disk write.
        if callable(before_write):
            before_write()

        # Phase 3: apply verified restores and remove created files.
        restored: list[str] = []
        removed: list[str] = []
        for entry, target, current_sha in current_states:
            if entry["kind"] == "modify":
                if current_sha == entry["pre_sha256"]:
                    restored.append(entry["rel_path"])
                    continue
                _atomic_write_bytes(target, verified_blobs[entry["rel_path"]], mode=entry.get("pre_mode"))
                actual = _sha256_file(target)
                if actual != entry["pre_sha256"]:
                    raise RuntimeError(f"restored hash mismatch for {entry['rel_path']}")
                restored.append(entry["rel_path"])
            elif entry["kind"] == "create":
                if target.is_file():
                    target.unlink()
                    removed.append(entry["rel_path"])

        manifest["undone"] = True
        _atomic_write_bytes(mpath, json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8"))
        return {
            "ok": True,
            "task_id": task_id,
            "restored": restored,
            "removed": removed,
            "external_effects": manifest.get("external_effects", []),
            "external_effects_undone": False,
            "non_reversible_notice": NON_REVERSIBLE_NOTICE,
        }

    def prune_journal(self, task_id: str, *, actor: str = "user") -> bool:
        """Explicitly discard an old journal entry after user approval."""
        if actor != "user":
            raise PermissionError(f"M3: only actor='user' may prune a task journal, got {actor!r}")
        tdir = self._task_dir(task_id)
        if not tdir.exists():
            return False
        shutil.rmtree(tdir)
        return True

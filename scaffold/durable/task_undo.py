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

import ctypes
import errno
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import threading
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
    """Raised when one or more files changed after the task finished.

    When detected before Phase 3 writes, nothing is overwritten. When detected
    mid-Phase-3 after earlier writes, applied writes are best-effort rolled back
    if still matching what undo wrote, and partial/restored/removed/rolled_back/
    rollback_errors report the exact outcome.
    """

    def __init__(
        self,
        message: str,
        conflicts: list[dict[str, Any]],
        *,
        partial: bool = False,
        restored: list[str] | None = None,
        removed: list[str] | None = None,
        rolled_back: list[str] | None = None,
        rollback_errors: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.conflicts = conflicts
        self.partial = bool(partial)
        self.restored = list(restored) if restored is not None else []
        self.removed = list(removed) if removed is not None else []
        self.rolled_back = list(rolled_back) if rolled_back is not None else []
        self.rollback_errors = list(rollback_errors) if rollback_errors is not None else []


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


def _stage_move(src: Path) -> Path | None:
    fd, staged_str = tempfile.mkstemp(dir=src.parent, prefix=".undo-stage-", suffix=".tmp")
    os.close(fd)
    staged = Path(staged_str)
    try:
        os.replace(src, staged)
    except FileNotFoundError:
        staged.unlink(missing_ok=True)
        return None
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    return staged


def _atomic_unlink_if_inode(target: Path, expected_dev: int, expected_ino: int) -> None:
    if expected_ino == 0:
        return
    try:
        st = os.lstat(target)
    except OSError:
        return
    if (st.st_dev, st.st_ino) != (expected_dev, expected_ino):
        return
    staged = _stage_move(target)
    if staged is None:
        return
    try:
        sst = os.lstat(staged)
    except FileNotFoundError:
        return
    if (sst.st_dev, sst.st_ino) == (expected_dev, expected_ino):
        staged.unlink(missing_ok=True)
    else:
        try:
            os.link(staged, target)
            staged.unlink(missing_ok=True)
        except OSError:
            pass


def _place_no_clobber(staged: Path, dest: Path, *, allow_copy_fallback: bool = True) -> bool:
    try:
        os.link(staged, dest)
    except FileExistsError:
        return False
    except OSError:
        if not allow_copy_fallback:
            return False
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
        try:
            mode = stat.S_IMODE(staged.stat().st_mode)
            data = staged.read_bytes()
            fd = os.open(dest, flags)
        except FileExistsError:
            return False
        fst = os.fstat(fd)
        fd_dev, fd_ino = fst.st_dev, fst.st_ino
        wrote_ok = False
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                if hasattr(os, "fchmod"):
                    try:
                        os.fchmod(fh.fileno(), mode)
                    except OSError:
                        pass
            wrote_ok = True
        except BaseException:
            if not wrote_ok:
                try:
                    _atomic_unlink_if_inode(dest, fd_dev, fd_ino)
                except OSError:
                    pass
            raise
        if not hasattr(os, "fchmod"):
            try:
                os.chmod(dest, mode)
            except OSError:
                pass
    staged.unlink(missing_ok=True)
    return True


def _restore_staged_or_preserve(staged: Path, target: Path) -> Path | None:
    try:
        if _place_no_clobber(staged, target, allow_copy_fallback=False):
            return None
    except OSError:
        pass
    except BaseException as exc:
        if os.path.lexists(staged):
            try:
                setattr(exc, "preserved_path", str(staged))
            except AttributeError:
                pass
        raise
    return staged if os.path.lexists(staged) else None


def _recover_staged_on_error(staged: Path, target: Path, exc: BaseException) -> None:
    preserved = _restore_staged_or_preserve(staged, target)
    if preserved is not None:
        try:
            setattr(exc, "preserved_path", str(preserved))
        except AttributeError:
            pass


def _write_recovery_file(parent: Path, data: bytes, *, mode: int | None = None) -> Path:
    fd, rec_str = tempfile.mkstemp(dir=parent, prefix=".undo-recovered-", suffix=".tmp")
    rec = Path(rec_str)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    if mode is not None:
        try:
            os.chmod(rec, mode)
        except OSError:
            pass
    return rec


def _win32_verify_and_consume_staged(
    staged: Path,
    expected_sha256: str,
    on_verified: Callable[[], str],
) -> str:
    from ctypes import wintypes

    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class _BY_HANDLE_FILE_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("dwFileAttributes", wintypes.DWORD),
            ("ftCreationTime", _FILETIME),
            ("ftLastAccessTime", _FILETIME),
            ("ftLastWriteTime", _FILETIME),
            ("dwVolumeSerialNumber", wintypes.DWORD),
            ("nFileSizeHigh", wintypes.DWORD),
            ("nFileSizeLow", wintypes.DWORD),
            ("nNumberOfLinks", wintypes.DWORD),
            ("nFileIndexHigh", wintypes.DWORD),
            ("nFileIndexLow", wintypes.DWORD),
        ]

    class _FILE_DISPOSITION_INFO(ctypes.Structure):
        _fields_ = [("DeleteFile", wintypes.BOOL)]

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
    k32.GetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.POINTER(_BY_HANDLE_FILE_INFORMATION)]
    k32.GetFileInformationByHandle.restype = wintypes.BOOL
    k32.ReadFile.argtypes = [
        wintypes.HANDLE,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPVOID,
    ]
    k32.ReadFile.restype = wintypes.BOOL
    k32.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, wintypes.INT, wintypes.LPVOID, wintypes.DWORD]
    k32.SetFileInformationByHandle.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL

    win_path = os.path.abspath(os.fspath(staged))
    if len(win_path) >= 240 and not win_path.startswith(("\\\\?\\", "\\\\")):
        win_path = "\\\\?\\" + win_path
    generic_read = 0x80000000
    delete_access = 0x00010000
    open_existing = 3
    file_attribute_normal = 0x80
    file_flag_open_reparse_point = 0x00200000
    file_attribute_directory = 0x10
    file_attribute_reparse_point = 0x400
    invalid_handle_value = wintypes.HANDLE(-1).value
    file_disposition_info_class = 4

    h = k32.CreateFileW(
        win_path,
        generic_read | delete_access,
        0,  # dwShareMode=0: exclusive access rejects any open handle (even FILE_SHARE_DELETE) and blocks new opens.
        None,
        open_existing,
        file_attribute_normal | file_flag_open_reparse_point,
        None,
    )
    if h == invalid_handle_value:
        err = ctypes.get_last_error()
        if err in (32, 33):  # ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
            return "busy"
        if err == 2:  # ERROR_FILE_NOT_FOUND
            return "already_absent"
        raise ctypes.WinError(err)
    try:
        info = _BY_HANDLE_FILE_INFORMATION()
        if not k32.GetFileInformationByHandle(h, ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        if info.dwFileAttributes & (file_attribute_directory | file_attribute_reparse_point):
            return "mismatch"
        hasher = hashlib.sha256()
        buf = ctypes.create_string_buffer(65536)
        read_n = wintypes.DWORD(0)
        while True:
            if not k32.ReadFile(h, buf, 65536, ctypes.byref(read_n), None):
                raise ctypes.WinError(ctypes.get_last_error())
            if read_n.value == 0:
                break
            hasher.update(buf.raw[: read_n.value])
        if hasher.hexdigest() != expected_sha256:
            return "mismatch"
        result = on_verified()
        disp = _FILE_DISPOSITION_INFO(True)
        if not k32.SetFileInformationByHandle(h, file_disposition_info_class, ctypes.byref(disp), ctypes.sizeof(disp)):
            raise ctypes.WinError(ctypes.get_last_error())
        return result
    finally:
        k32.CloseHandle(h)


def _posix_verify_and_consume_staged(
    staged: Path,
    target: Path,
    expected_sha256: str,
    on_verified: Callable[[], str],
) -> tuple[str, Path | None]:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        sfd = os.open(staged, flags)
    except FileNotFoundError:
        return "already_absent", None
    closed = False
    try:
        st = os.fstat(sfd)
        if not stat.S_ISREG(st.st_mode):
            return "mismatch", None
        if st.st_nlink != 1:
            return "busy", None
        try:
            import fcntl
        except ImportError:
            return "lease_unavailable", None
        if not (hasattr(fcntl, "F_SETLEASE") and hasattr(fcntl, "F_GETLEASE") and hasattr(fcntl, "F_RDLCK")):
            return "lease_unavailable", None
        try:
            fcntl.fcntl(sfd, fcntl.F_SETLEASE, fcntl.F_RDLCK)
        except OSError as lease_exc:
            if lease_exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                return "busy", None
            if lease_exc.errno in (
                errno.EACCES,
                errno.EPERM,
                errno.EINVAL,
                errno.ENOSYS,
                errno.EOPNOTSUPP,
            ):
                return "lease_unavailable", None
            raise
        os.lseek(sfd, 0, os.SEEK_SET)
        hasher = hashlib.sha256()
        while True:
            chunk = os.read(sfd, 65536)
            if not chunk:
                break
            hasher.update(chunk)
        if hasher.hexdigest() != expected_sha256:
            return "mismatch", None
        staged.unlink(missing_ok=True)
        post_lease = fcntl.fcntl(sfd, fcntl.F_GETLEASE)
        post_st = os.fstat(sfd)
        os.lseek(sfd, 0, os.SEEK_SET)
        chunks: list[bytes] = []
        post_hasher = hashlib.sha256()
        while True:
            chunk = os.read(sfd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
            post_hasher.update(chunk)
        os.close(sfd)
        closed = True
        if post_lease != fcntl.F_RDLCK or post_st.st_nlink != 0 or post_hasher.hexdigest() != expected_sha256:
            post_bytes = b"".join(chunks)
            file_mode = stat.S_IMODE(st.st_mode)
            if _atomic_create_exclusive(target, post_bytes, mode=file_mode):
                return "modified_recovered", None
            return "modified_recovered", _write_recovery_file(target.parent, post_bytes, mode=file_mode)
        return on_verified(), None
    finally:
        if not closed:
            os.close(sfd)


def _verify_and_consume_staged(
    staged: Path,
    target: Path,
    expected_sha256: str,
    on_verified: Callable[[], str],
) -> tuple[str, Path | None]:
    if os.name == "nt":
        return _win32_verify_and_consume_staged(staged, expected_sha256, on_verified), None
    return _posix_verify_and_consume_staged(staged, target, expected_sha256, on_verified)


def _atomic_unlink_if_sha256(target: Path, expected_sha256: str) -> tuple[str, Path | None]:
    if not os.path.lexists(target):
        return "already_absent", None
    if _is_link(target) or not target.is_file():
        return "modified", None
    try:
        if _sha256_file(target) != expected_sha256:
            return "modified", None
    except FileNotFoundError:
        return "already_absent", None
    staged = _stage_move(target)
    if staged is None:
        return "already_absent", None
    try:
        status, recovered = _verify_and_consume_staged(
            staged,
            target,
            expected_sha256,
            lambda: "removed",
        )
    except BaseException as exc:
        _recover_staged_on_error(staged, target, exc)
        raise
    if status == "already_absent":
        return "already_absent", None
    if status == "removed":
        if os.path.lexists(target):
            return "recreated", None
        return "removed", None
    if status == "modified_recovered":
        return "modified", recovered
    if status == "lease_unavailable":
        return "lease_unavailable", _restore_staged_or_preserve(staged, target)
    return "modified", _restore_staged_or_preserve(staged, target)


def _atomic_replace_if_sha256(
    target: Path,
    expected_sha256: str,
    data: bytes,
    *,
    mode: int | None = None,
) -> tuple[str, Path | None]:
    if not os.path.lexists(target) or _is_link(target) or not target.is_file():
        return "modified", None
    try:
        if _sha256_file(target) != expected_sha256:
            return "modified", None
    except FileNotFoundError:
        return "modified", None
    fd, new_tmp_str = tempfile.mkstemp(dir=target.parent, prefix=".undo-rb-", suffix=".tmp")
    new_tmp = Path(new_tmp_str)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        if mode is not None:
            try:
                os.chmod(new_tmp, mode)
            except OSError:
                pass
        staged = _stage_move(target)
    except BaseException:
        new_tmp.unlink(missing_ok=True)
        raise
    if staged is None:
        new_tmp.unlink(missing_ok=True)
        return "modified", None

    def _on_verified() -> str:
        if _place_no_clobber(new_tmp, target):
            return "replaced"
        new_tmp.unlink(missing_ok=True)
        return "recreated"

    try:
        status, recovered = _verify_and_consume_staged(
            staged,
            target,
            expected_sha256,
            _on_verified,
        )
    except BaseException as exc:
        new_tmp.unlink(missing_ok=True)
        _recover_staged_on_error(staged, target, exc)
        raise
    if status in ("replaced", "recreated"):
        return status, None
    new_tmp.unlink(missing_ok=True)
    if status == "already_absent":
        return "modified", None
    if status == "modified_recovered":
        return "modified", recovered
    if status == "lease_unavailable":
        return "lease_unavailable", _restore_staged_or_preserve(staged, target)
    return "modified", _restore_staged_or_preserve(staged, target)


def _atomic_create_exclusive(target: Path, data: bytes, *, mode: int | None = None) -> bool:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, new_tmp_str = tempfile.mkstemp(dir=target.parent, prefix=".undo-rb-", suffix=".tmp")
    new_tmp = Path(new_tmp_str)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        if mode is not None:
            try:
                os.chmod(new_tmp, mode)
            except OSError:
                pass
        if _place_no_clobber(new_tmp, target):
            return True
        new_tmp.unlink(missing_ok=True)
        return False
    except BaseException:
        new_tmp.unlink(missing_ok=True)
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
        self._lock = threading.RLock()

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
        with self._lock:
            return self._snapshot_before_locked(
                task_id,
                target_paths,
                created_paths=created_paths,
                external_effects=external_effects,
            )

    def _snapshot_before_locked(
        self,
        task_id: str,
        target_paths: Iterable[str | Path],
        *,
        created_paths: Iterable[str | Path] = (),
        external_effects: Iterable[str] = (),
    ) -> dict[str, Any]:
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
        with self._lock:
            return self._commit_after_locked(task_id, created_paths=created_paths)

    def _commit_after_locked(
        self,
        task_id: str,
        *,
        created_paths: Iterable[str | Path] = (),
    ) -> dict[str, Any]:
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
        with self._lock:
            return self._undo_locked(task_id, before_write=before_write)

    def _check_entry_state(self, entry: dict[str, Any]) -> tuple[Path, str | None, bool]:
        target = self._confine(entry["rel_path"], must_exist=False)
        expected_post = entry.get("post_sha256")
        current_sha = _sha256_file(target) if target.is_file() else None
        if entry["kind"] == "modify":
            already_undone = current_sha == entry.get("pre_sha256")
        else:
            already_undone = current_sha is None
        return target, current_sha, (current_sha != expected_post and not already_undone)

    def _undo_locked(
        self,
        task_id: str,
        *,
        before_write: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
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

        # Final pre-write verification pass after before_write() so concurrent edits never get clobbered.
        final_conflicts: list[dict[str, Any]] = []
        final_states: list[tuple[dict[str, Any], Path, str | None]] = []
        for entry, _target, _prev_sha in current_states:
            target, current_sha, is_conflict = self._check_entry_state(entry)
            if is_conflict:
                final_conflicts.append({
                    "rel_path": entry["rel_path"],
                    "expected_post_sha256": entry.get("post_sha256"),
                    "current_sha256": current_sha,
                })
            final_states.append((entry, target, current_sha))
        if final_conflicts:
            raise UndoConflictError(
                f"undo refused: {len(final_conflicts)} file(s) changed concurrently before write for task {task_id}",
                final_conflicts,
            )

        # Phase 3: apply verified restores and remove created files, re-verifying each target immediately before write.
        restored: list[str] = []
        removed: list[str] = []
        applied: list[tuple[dict[str, Any], bytes | None, int | None]] = []

        def _rollback_applied() -> tuple[list[str], list[str], list[str], list[dict[str, Any]]]:
            rolled_back: list[str] = []
            rollback_errors: list[dict[str, Any]] = []
            for prev_entry, prev_bytes, prev_mode in reversed(applied):
                prev_rel = prev_entry["rel_path"]
                try:
                    confined_prev = self._confine(prev_rel, must_exist=False)
                    if prev_entry["kind"] == "modify":
                        if prev_bytes is None:
                            status, preserved = _atomic_unlink_if_sha256(confined_prev, prev_entry["pre_sha256"])
                            if status in ("removed", "already_absent"):
                                rolled_back.append(prev_rel)
                            else:
                                err: dict[str, Any] = {
                                    "rel_path": prev_rel,
                                    "reason": (
                                        "lease_unavailable_for_rollback"
                                        if status == "lease_unavailable"
                                        else ("recreated_before_rollback" if status == "recreated" else "modified_before_rollback")
                                    ),
                                }
                                if preserved is not None:
                                    err["preserved_path"] = str(preserved)
                                rollback_errors.append(err)
                        else:
                            status, preserved = _atomic_replace_if_sha256(
                                confined_prev,
                                prev_entry["pre_sha256"],
                                prev_bytes,
                                mode=prev_mode,
                            )
                            if status == "replaced":
                                rolled_back.append(prev_rel)
                            else:
                                err = {
                                    "rel_path": prev_rel,
                                    "reason": (
                                        "lease_unavailable_for_rollback"
                                        if status == "lease_unavailable"
                                        else ("recreated_before_rollback" if status == "recreated" else "modified_before_rollback")
                                    ),
                                }
                                if preserved is not None:
                                    err["preserved_path"] = str(preserved)
                                rollback_errors.append(err)
                    elif prev_entry["kind"] == "create":
                        if prev_bytes is not None and _atomic_create_exclusive(confined_prev, prev_bytes, mode=prev_mode):
                            rolled_back.append(prev_rel)
                        else:
                            rollback_errors.append({
                                "rel_path": prev_rel,
                                "reason": "recreated_before_rollback",
                            })
                except Exception as rb_exc:  # noqa: BLE001 - report best-effort rollback failure
                    err = {
                        "rel_path": prev_rel,
                        "reason": f"{type(rb_exc).__name__}: {rb_exc}",
                    }
                    preserved_attr = getattr(rb_exc, "preserved_path", None)
                    if preserved_attr is not None:
                        err["preserved_path"] = str(preserved_attr)
                    rollback_errors.append(err)
            rolled_back_set = set(rolled_back)
            remaining_restored = [r for r in restored if r not in rolled_back_set]
            remaining_removed = [r for r in removed if r not in rolled_back_set]
            return remaining_restored, remaining_removed, rolled_back, rollback_errors

        for entry, _target, _prev_sha in final_states:
            try:
                target = self._confine(entry["rel_path"], must_exist=False)
                live_bytes: bytes | None = None
                live_mode: int | None = None
                if target.is_file():
                    live_mode = stat.S_IMODE(target.stat().st_mode)
                    live_bytes = target.read_bytes()
                    current_sha = hashlib.sha256(live_bytes).hexdigest()
                else:
                    current_sha = None
                expected_post = entry.get("post_sha256")
                if entry["kind"] == "modify":
                    already_undone = current_sha == entry.get("pre_sha256")
                else:
                    already_undone = current_sha is None
                is_conflict = current_sha != expected_post and not already_undone
                if is_conflict:
                    remaining_restored, remaining_removed, rolled_back, rollback_errors = _rollback_applied()
                    raise UndoConflictError(
                        f"undo aborted: {entry['rel_path']} changed concurrently during undo for task {task_id}",
                        [{
                            "rel_path": entry["rel_path"],
                            "expected_post_sha256": expected_post,
                            "current_sha256": current_sha,
                        }],
                        partial=bool(remaining_restored or remaining_removed),
                        restored=remaining_restored,
                        removed=remaining_removed,
                        rolled_back=rolled_back,
                        rollback_errors=rollback_errors,
                    )
                if entry["kind"] == "modify":
                    if current_sha == entry["pre_sha256"]:
                        restored.append(entry["rel_path"])
                        continue
                    _atomic_write_bytes(target, verified_blobs[entry["rel_path"]], mode=entry.get("pre_mode"))
                    try:
                        actual = _sha256_file(target) if target.is_file() else None
                    except FileNotFoundError:
                        actual = None
                    if actual != entry["pre_sha256"]:
                        remaining_restored, remaining_removed, rolled_back, rollback_errors = _rollback_applied()
                        raise UndoConflictError(
                            f"undo aborted: {entry['rel_path']} changed concurrently during restore verification for task {task_id}",
                            [{
                                "rel_path": entry["rel_path"],
                                "expected_post_sha256": expected_post,
                                "expected_pre_sha256": entry["pre_sha256"],
                                "current_sha256": actual,
                            }],
                            partial=bool(remaining_restored or remaining_removed),
                            restored=remaining_restored,
                            removed=remaining_removed,
                            rolled_back=rolled_back,
                            rollback_errors=rollback_errors,
                        )
                    applied.append((entry, live_bytes, live_mode))
                    restored.append(entry["rel_path"])
                elif entry["kind"] == "create":
                    if target.is_file() and isinstance(expected_post, str):
                        try:
                            status, preserved = _atomic_unlink_if_sha256(target, expected_post)
                        except Exception as unlink_exc:
                            preserved_attr = getattr(unlink_exc, "preserved_path", None)
                            if preserved_attr is None:
                                raise
                            remaining_restored, remaining_removed, rolled_back, rollback_errors = _rollback_applied()
                            raise UndoConflictError(
                                f"undo aborted: {entry['rel_path']} failed during removal for task {task_id}",
                                [{
                                    "rel_path": entry["rel_path"],
                                    "expected_post_sha256": expected_post,
                                    "reason": f"{type(unlink_exc).__name__}: {unlink_exc}",
                                    "preserved_path": str(preserved_attr),
                                }],
                                partial=bool(remaining_restored or remaining_removed),
                                restored=remaining_restored,
                                removed=remaining_removed,
                                rolled_back=rolled_back,
                                rollback_errors=rollback_errors,
                            ) from unlink_exc
                        if status == "removed":
                            applied.append((entry, live_bytes, live_mode))
                            removed.append(entry["rel_path"])
                        elif status == "already_absent":
                            continue
                        else:
                            try:
                                latest_sha = _sha256_file(target) if target.is_file() else None
                            except FileNotFoundError:
                                latest_sha = None
                            remaining_restored, remaining_removed, rolled_back, rollback_errors = _rollback_applied()
                            conflict: dict[str, Any] = {
                                "rel_path": entry["rel_path"],
                                "expected_post_sha256": expected_post,
                                "current_sha256": latest_sha,
                            }
                            if status == "lease_unavailable":
                                conflict["reason"] = "lease_unavailable"
                            if preserved is not None:
                                conflict["preserved_path"] = str(preserved)
                            raise UndoConflictError(
                                f"undo aborted: {entry['rel_path']} changed concurrently during removal for task {task_id}",
                                [conflict],
                                partial=bool(remaining_restored or remaining_removed),
                                restored=remaining_restored,
                                removed=remaining_removed,
                                rolled_back=rolled_back,
                                rollback_errors=rollback_errors,
                            )
            except UndoConflictError:
                raise
            except Exception:
                if applied:
                    _rollback_applied()
                raise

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
        with self._lock:
            tdir = self._task_dir(task_id)
            if not tdir.exists():
                return False
            shutil.rmtree(tdir)
            return True

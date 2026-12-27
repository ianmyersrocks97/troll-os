"""Focus 13 Wave 1 — Lane 1 (Files & Preservation Desk) extension over utility_suite.

Charter enforcement (Charter §12):
- §3A (On-device state): 100% local deterministic operations; zero network egress; $0 spend.
- §3B (Graceful degradation): Optional tools (restic, udisks2 D-Bus) fail closed cleanly with
  installed=False; Windows SMART explicitly returns BLOCKED (requires elevated privilege).
- §5.1 (Data classes): Local files capped at DATA_CLASS_MAX = "P1"; secrets (e.g. restic
  vault passwords) are never logged, echoed, or placed in argv.
- §5A (Inspectable triggers): Sync, batch rename, and backup/restore are dry-run by default;
  mutating sync apply and restic restore require explicit approved T2 proposals.
- §10.2 / §12 (Registry metadata): Declares HANDSFREE_LEVEL="H1", DATA_CLASS_MAX="P1",
  emits_provenance=True, interruption_class="timely", risk_tier=1.
- Reuse & Confinement:
  * Directly imports and wraps scaffold.adapters_factory.utility_suite (zero duplication).
  * Reuses scaffold.adapters_factory.media_3d.confine_path and scaffold.stage6._is_link.
  * Reuses scaffold.v4_governance.retention.is_protected and PROTECTED_TOKENS (no 5th list).
  * Hardens path confinement against Windows reserved device names, trailing dots/spaces,
    8.3 short-name bypasses, symlinks/junctions, hardlink writes (st_nlink > 1), and TOCTOU
    symlink swaps via O_NOFOLLOW + atomic writes.
"""
from __future__ import annotations

from datetime import datetime, timezone
import fnmatch
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tarfile
from typing import Any, Callable
import unicodedata
import zipfile

from PIL import Image

from scaffold.adapters_factory.media_paths import (
    UnsafeMediaPathError,
    confine_path,
    sha256_file,
    validate_workspace_root,
)
from scaffold.adapters_factory import utility_suite
from scaffold.adapters_factory.utility_suite import UnsafeUtilityPathError
from scaffold.stage6 import _is_link
from scaffold.v4_governance.retention import PROTECTED_TOKENS, is_protected

CHARTER_SECTION = "§12"
HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P1"

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "adapters_factory.f13_files_ext",
    "role_id": "archive",
    "charter_section": CHARTER_SECTION,
    "charter_subsections": ["3A", "3B", "5.1", "5A", "10.2", "12", "M3"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "timely",
    "risk_tier": 1,
    "tools": {
        "utility_suite": {
            "module": "scaffold.adapters_factory.utility_suite",
            "mode": "in-process-wrapped",
        },
        "pillow_dhash": {
            "version": getattr(Image, "__version__", "unknown"),
            "license": "MIT-CMU",
            "mode": "in-process",
        },
        "tarfile": {
            "mode": "stdlib-in-process",
        },
        "restic": {
            "license": "BSD-2-Clause",
            "mode": "optional-external-subprocess-local-only",
        },
        "udisks2_smart": {
            "mode": "linux-dbus-optional-windows-blocked",
        },
    },
}

MAX_ARCHIVE_EXTRACT_BYTES = 128 * 1024 * 1024
MAX_ARCHIVE_MEMBER_BYTES = 32 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 5000

_RESERVED_WIN_NAMES: frozenset[str] = frozenset({
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "CONIN$",
    "CONOUT$",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
    "COM\u00b9",
    "COM\u00b2",
    "COM\u00b3",
    "LPT\u00b9",
    "LPT\u00b2",
    "LPT\u00b3",
})
_SHORT_NAME_83_RE = re.compile(r"~\d+")
_DRIVE_ROOT_SEG_RE = re.compile(r"^[A-Za-z]:$")
_REMOTE_REPO_SCHEME_RE = re.compile(
    r"^(?:s3|rest|sftp|rclone|b2|azure|gs|swift|http|https|ssh|ftp|ftps):",
    re.IGNORECASE,
)
_SAFE_SNAPSHOT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_IMAGE_EXTS: frozenset[str] = frozenset({
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
    ".tif",
    ".tiff",
    ".gif",
})
_REMOTE_BACKENDS_BLOCKED: tuple[str, ...] = (
    "s3:",
    "rest:",
    "sftp:",
    "rclone:",
    "b2:",
    "azure:",
    "gs:",
    "swift:",
    "http:",
    "https:",
    "ssh:",
    "ftp:",
    "ftps:",
)
_WINDOWS_SMART_BLOCKED_REASON = (
    "BLOCKED: needs grant (Windows SMART requires elevated privilege)"
)


class FilesExtError(UnsafeUtilityPathError):
    """Base confinement/safety error for Focus 13 files & preservation operations."""


class ProtectedAssetError(FilesExtError, PermissionError):
    """Raised fail-closed when a raw or resolved path touches a protected owner asset."""


class HardlinkRefusedError(FilesExtError, PermissionError):
    """Raised fail-closed when a read or write target is a hardlink (st_nlink > 1)."""


class UnsafeArchiveMemberError(FilesExtError):
    """Raised fail-closed on Zip-Slip, Tar-Slip, link/device members, or size bombs."""


class ProposalRequiredError(PermissionError):
    """Raised fail-closed when a T2-gated operation lacks an explicit approved T2 proposal."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _has_control_or_nul(raw: str) -> bool:
    return any(
        ord(ch) < 32 or ord(ch) == 127 or unicodedata.category(ch) == "Cc"
        for ch in raw
    )


def _has_bidi_or_zero_width(raw: str) -> bool:
    """Detect Unicode BiDi override and zero-width spoofing characters."""
    for ch in raw:
        cp = ord(ch)
        if (
            0x200B <= cp <= 0x200F
            or 0x202A <= cp <= 0x202E
            or 0x2066 <= cp <= 0x2069
            or cp == 0xFEFF
        ):
            return True
    return False


def _has_unc_or_device_prefix(raw: str) -> bool:
    norm = raw.replace("\\", "/")
    upper = norm.upper()
    if (
        upper.startswith(("//?/", "//./", "/??/"))
        or upper in ("//?", "//.", "/??")
        or norm.startswith("//")
        or "GLOBALROOT" in upper
    ):
        return True
    return False


def _path_is_link(p: Path) -> bool:
    """Detect POSIX symlinks and Windows symlinks/junctions/reparse points."""
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    try:
        if p.is_symlink() or os.path.islink(p):
            return True
    except OSError:
        return True
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    if bool(getattr(st, "st_file_attributes", 0) & reparse_attr):
        return True
    return _is_link(p)


def _reject_links_between(candidate: Path, stop_at: Path | None = None) -> None:
    """Refuse symlinks/junctions on candidate and its existing ancestors."""
    stop_norm = os.path.normcase(str(stop_at)) if stop_at is not None else None
    for q in (candidate, *candidate.parents):
        if _path_is_link(q):
            raise FilesExtError(f"symlink/junction refused: {q}")
        if stop_norm is not None and os.path.normcase(str(q)) == stop_norm:
            break


def _validate_filename_segments(segments: list[str], *, raw_for_err: str) -> None:
    """Reject Windows reserved device names, BiDi/zero-width spoofs, trailing dots/spaces, and 8.3 names."""
    for idx, seg in enumerate(segments):
        if not seg or seg == ".":
            continue
        if idx == 0 and _DRIVE_ROOT_SEG_RE.fullmatch(seg):
            continue
        if _has_bidi_or_zero_width(seg):
            raise FilesExtError(f"BiDi or zero-width spoofing character rejected: {seg!r}")
        if seg == ".." or seg.strip(" ") == "..":
            raise FilesExtError(f"path traversal segment rejected: {raw_for_err!r}")
        if seg.endswith(".") or seg.endswith(" "):
            raise FilesExtError(f"trailing dot or space segment rejected: {seg!r}")
        base_raw = seg.split(".", 1)[0].rstrip(" ").upper()
        base_nfkc = unicodedata.normalize("NFKC", base_raw).rstrip(" ").upper()
        if base_raw in _RESERVED_WIN_NAMES or base_nfkc in _RESERVED_WIN_NAMES:
            raise FilesExtError(f"Windows reserved device name rejected: {seg!r}")
        if _SHORT_NAME_83_RE.search(seg):
            raise FilesExtError(f"8.3 short-name pattern rejected: {seg!r}")


def _extract_checked_segments(raw: str, root: Path) -> list[str]:
    """Return path segments to check without false-positiving on host temp-dir prefixes."""
    raw_norm = raw.replace("\\", "/")
    root_norm = str(root).replace("\\", "/").rstrip("/")
    raw_cmp = os.path.normcase(raw_norm)
    root_cmp = os.path.normcase(root_norm)
    if raw_cmp == root_cmp:
        return []
    if raw_cmp.startswith(root_cmp + "/"):
        tail = raw_norm[len(root_norm) + 1 :]
        return [s for s in tail.split("/") if s != ""]
    return [s for s in raw_norm.split("/") if s != ""]


def _assert_not_hardlink_file(path: Path) -> None:
    """Refuse existing regular files with st_nlink > 1 (hardlinks) on BOTH reads and writes."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise FilesExtError(f"unable to lstat target {path}: {exc}") from exc
    if stat.S_ISLNK(st.st_mode) or _path_is_link(path):
        raise FilesExtError(f"symlink/junction target refused: {path}")
    if stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
        raise HardlinkRefusedError(
            f"hardlinked file refused (st_nlink={st.st_nlink}): {path}"
        )


def confine_file_op(
    path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    must_exist: bool = False,
    allow_dir: bool = False,
    write: bool = False,
) -> Path:
    """Hardened confinement helper over media_3d.confine_path + retention.is_protected.

    Enforces:
    - Non-empty, NUL/control-free, UNC/device-free, ADS-free, traversal-free raw paths.
    - Protected-asset refusal via retention.is_protected on BOTH raw and resolved real paths.
    - Rejection of Windows reserved device names (CON, PRN, AUX, NUL, COM1..9, LPT1..9),
      trailing dots/spaces, and 8.3 short-name bypass patterns (~digits).
    - Symlink/junction rejection on workspace_root, target, and existing ancestors.
    - Hardlink rejection (st_nlink > 1) on write/overwrite/rename targets.
    """
    if workspace_root is None:
        raise FilesExtError("workspace_root is required")
    raw_root_str = os.fspath(workspace_root)
    if (
        not isinstance(raw_root_str, str)
        or not raw_root_str.strip()
        or _has_control_or_nul(raw_root_str)
        or _has_bidi_or_zero_width(raw_root_str)
    ):
        raise FilesExtError("invalid workspace_root")
    if _has_unc_or_device_prefix(raw_root_str):
        raise FilesExtError(f"UNC/device workspace_root refused: {raw_root_str!r}")
    raw_root_path = Path(raw_root_str)
    if _path_is_link(raw_root_path):
        raise FilesExtError(f"symlink/junction workspace_root refused: {raw_root_path}")
    try:
        root = validate_workspace_root(workspace_root)
    except UnsafeMediaPathError as exc:
        raise FilesExtError(str(exc)) from exc

    if is_protected(raw_root_str) or is_protected(str(root)):
        raise ProtectedAssetError(f"protected workspace_root refused: {root}")

    if path is None:
        raise FilesExtError("path is required")
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw.strip():
        raise FilesExtError("empty path rejected")
    if _has_control_or_nul(raw):
        raise FilesExtError(f"control or NUL character rejected in path: {raw!r}")
    if _has_bidi_or_zero_width(raw):
        raise FilesExtError(f"BiDi or zero-width spoofing character rejected in path: {raw!r}")
    if _has_unc_or_device_prefix(raw):
        raise FilesExtError(f"UNC or device namespace path refused: {raw!r}")

    # Check raw path against protected tokens BEFORE any path resolution.
    if is_protected(raw):
        raise ProtectedAssetError(f"protected asset path refused (raw): {raw!r}")

    # Reject ADS / colon syntax outside valid Windows drive prefix (e.g. C:\ or C:/).
    has_drive_prefix = (
        len(raw) >= 3
        and raw[0].isascii()
        and raw[0].isalpha()
        and raw[1] == ":"
        and raw[2] in ("\\", "/")
    )
    colon_tail = raw[2:] if has_drive_prefix else raw
    if ":" in colon_tail:
        raise FilesExtError(f"alternate data stream or colon path rejected: {raw!r}")

    raw_segments = _extract_checked_segments(raw, root)
    _validate_filename_segments(raw_segments, raw_for_err=raw)

    raw_path = Path(raw)
    candidate = raw_path if raw_path.is_absolute() else (root / raw_path)
    if raw_path.is_absolute():
        _reject_links_between(candidate)
    else:
        _reject_links_between(candidate, stop_at=root)

    try:
        resolved = confine_path(
            raw,
            root,
            must_exist=must_exist,
            allow_dir=allow_dir,
        )
    except UnsafeMediaPathError as exc:
        raise FilesExtError(str(exc)) from exc

    # Re-check protected assets on resolved real path AND relative posix path.
    rel_posix = resolved.relative_to(root).as_posix()
    if is_protected(str(resolved)) or is_protected(rel_posix):
        raise ProtectedAssetError(f"protected asset path refused (resolved): {resolved}")

    # Re-validate resolved relative segments.
    if rel_posix != ".":
        _validate_filename_segments(list(resolved.relative_to(root).parts), raw_for_err=str(resolved))

    # Re-check links on resolved path itself.
    if _path_is_link(resolved):
        raise FilesExtError(f"symlink/junction resolved path refused: {resolved}")

    # Refuse hardlinks (st_nlink > 1) on BOTH reads and writes (prevents workspace escape via hardlink).
    _assert_not_hardlink_file(resolved)

    return resolved


def safe_open_read(
    path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> bytes:
    """Read a confined regular file using O_NOFOLLOW (where available) + fstat TOCTOU check."""
    resolved = confine_file_op(path, workspace_root, must_exist=True, allow_dir=False, write=False)
    pre_st = os.lstat(resolved)
    if stat.S_ISLNK(pre_st.st_mode) or not stat.S_ISREG(pre_st.st_mode):
        raise FilesExtError(f"expected regular non-symlink file: {resolved}")

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(str(resolved), flags)
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode):
            raise FilesExtError(f"TOCTOU violation: fd is not a regular file: {resolved}")
        if fst.st_nlink > 1:
            raise HardlinkRefusedError(f"hardlinked file refused during read (st_nlink={fst.st_nlink}): {resolved}")
        if pre_st.st_ino and fst.st_ino and (pre_st.st_ino != fst.st_ino or pre_st.st_dev != fst.st_dev):
            raise FilesExtError(f"TOCTOU swap detected on {resolved}")
        chunks: list[bytes] = []
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def safe_write_bytes(
    path: str | os.PathLike[str],
    data: bytes,
    workspace_root: str | os.PathLike[str],
) -> Path:
    """Atomically write bytes to a confined path using O_NOFOLLOW temp file + hardlink guard."""
    resolved = confine_file_op(path, workspace_root, must_exist=False, allow_dir=False, write=True)
    root = validate_workspace_root(workspace_root)
    parent = resolved.parent
    parent.mkdir(parents=True, exist_ok=True)
    _reject_links_between(parent, stop_at=root)
    _assert_not_hardlink_file(resolved)

    tmp_name = f".{resolved.name}.{secrets.token_hex(8)}.tmp"
    tmp_path = parent / tmp_name
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_BINARY", 0)
    )
    fd = os.open(str(tmp_path), flags, 0o600)
    try:
        view = memoryview(data)
        written = 0
        while written < len(view):
            n = os.write(fd, view[written:])
            if n <= 0:
                raise OSError("short write during safe_write_bytes")
            written += n
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    os.close(fd)

    try:
        # Final TOCTOU & hardlink check right before atomic replace.
        _reject_links_between(resolved, stop_at=root)
        _assert_not_hardlink_file(resolved)
        os.replace(tmp_path, resolved)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return resolved


# ---------------------------------------------------------------------------
# Wrapped utility_suite.py operations (zero duplication, hardened confinement)
# ---------------------------------------------------------------------------

def file_checksum(
    file_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    algorithm: str = "sha256",
) -> dict[str, Any]:
    """Hardened wrapper around utility_suite.file_checksum."""
    confined = confine_file_op(file_path, workspace_root, must_exist=True, allow_dir=False, write=False)
    return utility_suite.file_checksum(confined, workspace_root, algorithm=algorithm)


def find_duplicates(
    target_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Hardened wrapper around utility_suite.find_duplicates."""
    confined = confine_file_op(target_dir, workspace_root, must_exist=True, allow_dir=True, write=False)
    return utility_suite.find_duplicates(confined, workspace_root)


def measure_folder_usage(
    target_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Hardened wrapper around utility_suite.measure_folder_usage."""
    confined = confine_file_op(target_dir, workspace_root, must_exist=True, allow_dir=True, write=False)
    return utility_suite.measure_folder_usage(confined, workspace_root)


def inspect_file_metadata(
    target_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Hardened wrapper around utility_suite.inspect_file_metadata."""
    confined = confine_file_op(target_path, workspace_root, must_exist=True, allow_dir=False, write=False)
    return utility_suite.inspect_file_metadata(confined, workspace_root)


def diff_text_files(
    path_a: str | os.PathLike[str],
    path_b: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    context_lines: int = 3,
) -> dict[str, Any]:
    """Hardened wrapper around utility_suite.diff_text_files."""
    fa = confine_file_op(path_a, workspace_root, must_exist=True, allow_dir=False, write=False)
    fb = confine_file_op(path_b, workspace_root, must_exist=True, allow_dir=False, write=False)
    return utility_suite.diff_text_files(fa, fb, workspace_root, context_lines=context_lines)


def create_zip_archive(
    source_paths: list[str | os.PathLike[str]],
    archive_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Hardened wrapper around utility_suite.create_zip_archive."""
    confined_dst = confine_file_op(archive_path, workspace_root, must_exist=False, allow_dir=False, write=True)
    confined_srcs = [
        confine_file_op(sp, workspace_root, must_exist=True, allow_dir=False, write=False)
        for sp in source_paths
    ]
    return utility_suite.create_zip_archive(confined_srcs, confined_dst, workspace_root)


def _open_confined_archive_fh(resolved: Path):
    """Open a confined regular non-symlink, non-hardlink archive file handle safely (O_NOFOLLOW)."""
    pre_st = os.lstat(resolved)
    if stat.S_ISLNK(pre_st.st_mode) or not stat.S_ISREG(pre_st.st_mode):
        raise FilesExtError(f"expected regular non-symlink archive file: {resolved}")
    if pre_st.st_nlink > 1:
        raise HardlinkRefusedError(f"hardlinked archive file refused (st_nlink={pre_st.st_nlink}): {resolved}")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(str(resolved), flags)
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode):
            raise FilesExtError(f"TOCTOU violation: archive fd is not a regular file: {resolved}")
        if fst.st_nlink > 1:
            raise HardlinkRefusedError(f"hardlinked archive file refused (st_nlink={fst.st_nlink}): {resolved}")
        if pre_st.st_ino and fst.st_ino and (pre_st.st_ino != fst.st_ino or pre_st.st_dev != fst.st_dev):
            raise FilesExtError(f"TOCTOU swap detected on archive {resolved}")
    except BaseException:
        os.close(fd)
        raise
    return os.fdopen(fd, "rb")


def extract_zip_archive(
    archive_path: str | os.PathLike[str],
    destination_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    max_total_bytes: int = MAX_ARCHIVE_EXTRACT_BYTES,
    max_member_bytes: int = MAX_ARCHIVE_MEMBER_BYTES,
    max_members: int = MAX_ARCHIVE_MEMBERS,
) -> dict[str, Any]:
    """Extract a ZIP archive with strict 2-pass Zip-Slip, case-collision, bomb & TOCTOU defense.

    Pre-validates all members against Zip-Slip, symlinks, case-insensitive collisions, size bombs,
    Windows reserved names, BiDi/zero-width spoofing, 8.3 patterns, trailing dots/spaces,
    protected assets, and hardlink overwrite targets, then extracts via safe_write_bytes
    (O_NOFOLLOW atomic writes — closing the TOCTOU symlink-follow window).
    """
    src = confine_file_op(archive_path, workspace_root, must_exist=True, allow_dir=False, write=False)
    dest = confine_file_op(destination_dir, workspace_root, must_exist=False, allow_dir=True, write=True)
    root = validate_workspace_root(workspace_root)
    dest_expected = dest.resolve(strict=False)

    with _open_confined_archive_fh(src) as raw_fh:
        with zipfile.ZipFile(raw_fh, "r") as zf:
            infos = zf.infolist()
            if len(infos) > int(max_members):
                raise UnsafeArchiveMemberError(
                    f"zip member count {len(infos)} exceeds limit {max_members}"
                )

            # Pass 1: fail-closed validation of EVERY member BEFORE writing anything.
            validated: list[tuple[zipfile.ZipInfo, Path]] = []
            seen_lower: set[str] = set()
            total_bytes = 0
            for info in infos:
                name = info.filename
                if (
                    not name
                    or _has_control_or_nul(name)
                    or _has_bidi_or_zero_width(name)
                    or name.startswith(("/", "\\"))
                    or ":" in name
                ):
                    raise UnsafeArchiveMemberError(f"Zip-Slip unsafe member rejected: {name!r}")
                norm_name = name.replace("\\", "/")
                raw_parts = [p for p in norm_name.split("/") if p != ""]
                if any(p == ".." or p.strip(" ") == ".." for p in raw_parts):
                    raise UnsafeArchiveMemberError(f"Zip-Slip traversal member rejected: {name!r}")
                unix_mode = info.external_attr >> 16
                if (unix_mode & 0o170000) == 0o120000:
                    raise UnsafeArchiveMemberError(f"Zip symlink member rejected: {name!r}")
                if info.file_size < 0 or info.file_size > int(max_member_bytes):
                    raise UnsafeArchiveMemberError(
                        f"Zip member size bomb rejected ({info.file_size} bytes): {name!r}"
                    )
                total_bytes += info.file_size
                if total_bytes > int(max_total_bytes):
                    raise UnsafeArchiveMemberError(
                        f"Zip cumulative size bomb rejected ({total_bytes} > {max_total_bytes})"
                    )
                if is_protected(name):
                    raise ProtectedAssetError(f"Zip member targets protected asset: {name!r}")

                norm_parts = [p for p in raw_parts if p != "."]
                if not norm_parts:
                    if info.is_dir():
                        continue
                    raise UnsafeArchiveMemberError(f"Zip invalid empty member rejected: {name!r}")

                member_norm = "/".join(norm_parts)
                member_key = member_norm.lower()
                if member_key in seen_lower:
                    raise UnsafeArchiveMemberError(
                        f"Zip case-insensitive duplicate member rejected: {name!r}"
                    )
                seen_lower.add(member_key)

                target = confine_file_op(
                    dest_expected / member_norm,
                    root,
                    must_exist=False,
                    allow_dir=info.is_dir(),
                    write=True,
                )
                if not target.is_relative_to(dest_expected):
                    raise UnsafeArchiveMemberError(f"Zip-Slip destination escape rejected: {name!r}")
                validated.append((info, target))

            # Pass 2: streaming decompressed size checks + atomic O_NOFOLLOW writes via safe_write_bytes.
            dest.mkdir(parents=True, exist_ok=True)
            _reject_links_between(dest, stop_at=root)
            dest_resolved = dest.resolve(strict=True)
            extracted: list[dict[str, Any]] = []
            actual_total = 0

            for info, target in validated:
                if info.is_dir():
                    _reject_links_between(target, stop_at=root)
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                chunks: list[bytes] = []
                member_read = 0
                with zf.open(info, "r") as fh:
                    while True:
                        chunk = fh.read(65536)
                        if not chunk:
                            break
                        member_read += len(chunk)
                        actual_total += len(chunk)
                        if member_read > int(max_member_bytes):
                            raise UnsafeArchiveMemberError(
                                f"Zip decompressed member size bomb exceeded {max_member_bytes}: {info.filename!r}"
                            )
                        if actual_total > int(max_total_bytes):
                            raise UnsafeArchiveMemberError(
                                f"Zip decompressed total size bomb exceeded {max_total_bytes}"
                            )
                        chunks.append(chunk)
                payload = b"".join(chunks)
                written_path = safe_write_bytes(target, payload, root)
                extracted.append({
                    "arcname": info.filename,
                    "path": str(written_path),
                    "bytes": len(payload),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                })

    return {
        "archive_path": str(src),
        "destination_dir": str(dest_resolved),
        "extracted_count": len(extracted),
        "total_bytes": actual_total,
        "extracted": extracted,
        "emits_provenance": True,
    }


def plan_batch_rename(
    target_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    prefix: str = "",
    suffix: str = "",
    replace_from: str = "",
    replace_to: str = "",
    glob: str = "*",
    apply: bool = False,
) -> dict[str, Any]:
    """Hardened wrapper around utility_suite.plan_batch_rename.

    Validates all planned sources and targets via confine_file_op (rejecting protected paths,
    reserved names, 8.3 names, trailing dots/spaces, symlinks/junctions, and hardlinks when applying).
    """
    folder = confine_file_op(target_dir, workspace_root, must_exist=True, allow_dir=True, write=bool(apply))
    root = validate_workspace_root(workspace_root)

    # First run dry-run via utility_suite to compute deterministic plan without mutating disk.
    dry = utility_suite.plan_batch_rename(
        folder,
        root,
        prefix=prefix,
        suffix=suffix,
        replace_from=replace_from,
        replace_to=replace_to,
        glob=glob,
        apply=False,
    )
    for entry in dry["plan"]:
        confine_file_op(entry["source"], root, must_exist=True, allow_dir=False, write=bool(apply))
        confine_file_op(entry["target"], root, must_exist=False, allow_dir=False, write=True)

    if not apply:
        return dry
    return utility_suite.plan_batch_rename(
        folder,
        root,
        prefix=prefix,
        suffix=suffix,
        replace_from=replace_from,
        replace_to=replace_to,
        glob=glob,
        apply=True,
    )


# ---------------------------------------------------------------------------
# 1. Confined Directory Browser & Filename Search
# ---------------------------------------------------------------------------

def browse_directory(
    rel_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    query: str | None = None,
    max_entries: int = 500,
) -> dict[str, Any]:
    """Confined safe directory listing & filename search inside workspace_root."""
    limit = int(max_entries)
    if limit < 1 or limit > 5000:
        raise ValueError("max_entries must be between 1 and 5000")
    rel_arg: str | os.PathLike[str] = "." if rel_dir == "" else rel_dir
    root = validate_workspace_root(workspace_root)
    target_dir = confine_file_op(rel_arg, root, must_exist=True, allow_dir=True, write=False)
    if not target_dir.is_dir():
        raise FilesExtError(f"target is not a directory: {target_dir}")

    q = (query or "").strip()
    q_lower = q.lower()
    use_glob = any(ch in q for ch in ("*", "?", "["))

    entries: list[dict[str, Any]] = []
    skipped_unsafe = 0
    truncated = False

    def _matches(name: str) -> bool:
        if not q:
            return True
        if use_glob:
            return fnmatch.fnmatch(name.lower(), q_lower)
        return q_lower in name.lower()

    def _record(item: Path) -> bool:
        nonlocal skipped_unsafe, truncated
        if _path_is_link(item):
            skipped_unsafe += 1
            return True
        try:
            rel_posix = item.relative_to(root).as_posix()
        except ValueError:
            skipped_unsafe += 1
            return True
        if is_protected(item.name) or is_protected(rel_posix) or is_protected(str(item)):
            skipped_unsafe += 1
            return True
        try:
            st = os.lstat(item)
        except OSError:
            skipped_unsafe += 1
            return True
        if stat.S_ISLNK(st.st_mode):
            skipped_unsafe += 1
            return True
        is_dir = stat.S_ISDIR(st.st_mode)
        if not is_dir and not stat.S_ISREG(st.st_mode):
            skipped_unsafe += 1
            return True
        if not is_dir and st.st_nlink > 1:
            skipped_unsafe += 1
            return True
        if not _matches(item.name):
            return True
        if len(entries) >= limit:
            truncated = True
            return False
        entries.append({
            "name": item.name,
            "relative_path": rel_posix,
            "kind": "dir" if is_dir else "file",
            "bytes": 0 if is_dir else st.st_size,
            "mtime_iso": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(timespec="seconds"),
        })
        return True

    if q:
        # Recursive search (never following symlinks/junctions or entering protected dirs).
        stack: list[Path] = [target_dir]
        while stack and not truncated:
            cur = stack.pop(0)
            try:
                children = sorted(cur.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            except OSError:
                skipped_unsafe += 1
                continue
            for child in children:
                if _path_is_link(child):
                    skipped_unsafe += 1
                    continue
                rel_child = child.relative_to(root).as_posix()
                if is_protected(child.name) or is_protected(rel_child) or is_protected(str(child)):
                    skipped_unsafe += 1
                    continue
                if not _record(child):
                    break
                if child.is_dir():
                    stack.append(child)
    else:
        children = sorted(target_dir.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        for child in children:
            if not _record(child):
                break

    return {
        "dir": target_dir.relative_to(root).as_posix(),
        "query": q,
        "entries": entries,
        "count": len(entries),
        "truncated": truncated,
        "skipped_unsafe_count": skipped_unsafe,
        "emits_provenance": True,
    }


# ---------------------------------------------------------------------------
# 2. Safe TAR / TAR.GZ Create & Extract (Strict Tar-Slip + Size-Bomb Defense)
# ---------------------------------------------------------------------------

def _tar_modes_for_path(path: Path) -> tuple[str, str, str]:
    lower = path.name.lower()
    if lower.endswith(".tar.gz") or lower.endswith(".tgz"):
        return ("w:gz", "r:gz", "tar.gz")
    if lower.endswith(".tar"):
        return ("w", "r", "tar")
    raise UnsafeArchiveMemberError(
        f"archive_path must end with .tar, .tar.gz, or .tgz: {path.name!r}"
    )


def create_tar_archive(
    source_paths: list[str | os.PathLike[str]],
    archive_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Create a confined .tar or .tar.gz archive with deterministic member SHA-256 manifest."""
    root = validate_workspace_root(workspace_root)
    dst = confine_file_op(archive_path, root, must_exist=False, allow_dir=False, write=True)
    write_mode, _, fmt = _tar_modes_for_path(dst)

    confined_srcs = [
        confine_file_op(sp, root, must_exist=True, allow_dir=False, write=False)
        for sp in source_paths
    ]
    dst.parent.mkdir(parents=True, exist_ok=True)
    _reject_links_between(dst.parent, stop_at=root)
    _assert_not_hardlink_file(dst)

    tmp_path = dst.parent / f".{dst.name}.{secrets.token_hex(8)}.tmp"
    members: list[dict[str, Any]] = []
    try:
        with tarfile.open(tmp_path, write_mode, dereference=False) as tf:
            for src in confined_srcs:
                arcname = src.relative_to(root).as_posix()
                tf.add(src, arcname=arcname, recursive=False)
                members.append({
                    "arcname": arcname,
                    "bytes": src.stat().st_size,
                    "sha256": sha256_file(src),
                })
        _reject_links_between(dst, stop_at=root)
        _assert_not_hardlink_file(dst)
        os.replace(tmp_path, dst)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    return {
        "archive_path": str(dst),
        "format": fmt,
        "archive_sha256": sha256_file(dst),
        "archive_bytes": dst.stat().st_size,
        "member_count": len(members),
        "members": members,
        "emits_provenance": True,
    }


def extract_tar_archive(
    archive_path: str | os.PathLike[str],
    destination_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    max_total_bytes: int = MAX_ARCHIVE_EXTRACT_BYTES,
    max_member_bytes: int = MAX_ARCHIVE_MEMBER_BYTES,
    max_members: int = MAX_ARCHIVE_MEMBERS,
) -> dict[str, Any]:
    """Extract a .tar / .tar.gz archive with strict streaming Tar-Slip, collision, link & bomb defense."""
    root = validate_workspace_root(workspace_root)
    src = confine_file_op(archive_path, root, must_exist=True, allow_dir=False, write=False)
    _, read_mode, fmt = _tar_modes_for_path(src)
    dest = confine_file_op(destination_dir, root, must_exist=False, allow_dir=True, write=True)
    dest_expected = dest.resolve(strict=False)

    with _open_confined_archive_fh(src) as raw_fh:
        # Pass 1: streaming fail-closed validation via tf.next() (never tf.getmembers() up front!)
        member_count = 0
        planned_total = 0
        seen_lower: set[str] = set()
        validated_targets: list[tuple[str, bool, Path]] = []

        with tarfile.open(fileobj=raw_fh, mode=read_mode) as tf:
            while (member := tf.next()) is not None:
                member_count += 1
                if member_count > int(max_members):
                    raise UnsafeArchiveMemberError(
                        f"tar member count exceeded limit {max_members}"
                    )
                if member.issym():
                    raise UnsafeArchiveMemberError(f"Tar symlink member rejected: {member.name!r}")
                if member.islnk():
                    raise UnsafeArchiveMemberError(f"Tar hardlink member rejected: {member.name!r}")
                if member.isfifo():
                    raise UnsafeArchiveMemberError(f"Tar FIFO member rejected: {member.name!r}")
                if member.ischr() or member.isblk() or member.isdev():
                    raise UnsafeArchiveMemberError(f"Tar device member rejected: {member.name!r}")
                if not (member.isreg() or member.isdir()):
                    raise UnsafeArchiveMemberError(
                        f"Tar unsupported member type ({member.type!r}) rejected: {member.name!r}"
                    )

                name = member.name
                if (
                    not isinstance(name, str)
                    or not name
                    or _has_control_or_nul(name)
                    or _has_bidi_or_zero_width(name)
                ):
                    raise UnsafeArchiveMemberError(f"Tar invalid member name rejected: {name!r}")
                if name.startswith(("/", "\\")) or "\\" in name or ":" in name:
                    raise UnsafeArchiveMemberError(
                        f"Tar-Slip absolute/colon/backslash member rejected: {name!r}"
                    )
                raw_parts = [p for p in name.split("/") if p != ""]
                if any(p == ".." or p.strip(" ") == ".." for p in raw_parts):
                    raise UnsafeArchiveMemberError(f"Tar-Slip traversal member rejected: {name!r}")
                if is_protected(name):
                    raise ProtectedAssetError(f"Tar member targets protected asset: {name!r}")

                if member.size < 0 or member.size > int(max_member_bytes):
                    raise UnsafeArchiveMemberError(
                        f"Tar member size bomb rejected ({member.size} bytes): {name!r}"
                    )
                planned_total += member.size
                if planned_total > int(max_total_bytes):
                    raise UnsafeArchiveMemberError(
                        f"Tar cumulative size bomb rejected ({planned_total} > {max_total_bytes})"
                    )

                norm_parts = [p for p in raw_parts if p != "."]
                if not norm_parts:
                    if member.isdir():
                        continue
                    raise UnsafeArchiveMemberError(f"Tar invalid empty member rejected: {name!r}")

                rel_clean = "/".join(norm_parts)
                member_key = rel_clean.lower()
                if member_key in seen_lower:
                    raise UnsafeArchiveMemberError(
                        f"Tar case-insensitive duplicate member rejected: {name!r}"
                    )
                seen_lower.add(member_key)

                target = confine_file_op(
                    dest_expected / rel_clean,
                    root,
                    must_exist=False,
                    allow_dir=member.isdir(),
                    write=True,
                )
                if not target.is_relative_to(dest_expected):
                    raise UnsafeArchiveMemberError(f"Tar-Slip destination escape rejected: {name!r}")
                validated_targets.append((name, member.isdir(), target))

        # Pass 2: streaming extraction via tf.next() with runtime size limits + atomic O_NOFOLLOW writes.
        raw_fh.seek(0)
        dest.mkdir(parents=True, exist_ok=True)
        _reject_links_between(dest, stop_at=root)
        dest_resolved = dest.resolve(strict=True)
        extracted: list[dict[str, Any]] = []
        actual_total = 0
        target_iter = iter(validated_targets)

        with tarfile.open(fileobj=raw_fh, mode=read_mode) as tf:
            while (member := tf.next()) is not None:
                raw_parts = [p for p in member.name.split("/") if p != ""]
                norm_parts = [p for p in raw_parts if p != "."]
                if not norm_parts and member.isdir():
                    continue
                expected_name, expected_isdir, target = next(target_iter)
                if member.name != expected_name or member.isdir() != expected_isdir:
                    raise UnsafeArchiveMemberError(
                        f"Tar stream mismatch between validation and extraction: {member.name!r}"
                    )
                if member.isdir():
                    _reject_links_between(target, stop_at=root)
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                fh = tf.extractfile(member)
                if fh is None:
                    raise UnsafeArchiveMemberError(f"unable to extract tar member: {member.name!r}")
                chunks: list[bytes] = []
                member_read = 0
                while True:
                    chunk = fh.read(65536)
                    if not chunk:
                        break
                    member_read += len(chunk)
                    actual_total += len(chunk)
                    if member_read > int(max_member_bytes):
                        raise UnsafeArchiveMemberError(
                            f"Tar decompressed member size bomb exceeded {max_member_bytes}: {member.name!r}"
                        )
                    if actual_total > int(max_total_bytes):
                        raise UnsafeArchiveMemberError(
                            f"Tar decompressed total size bomb exceeded {max_total_bytes}"
                        )
                    chunks.append(chunk)
                payload = b"".join(chunks)
                written_path = safe_write_bytes(target, payload, root)
                extracted.append({
                    "arcname": member.name,
                    "path": str(written_path),
                    "bytes": len(payload),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                })

    return {
        "archive_path": str(src),
        "format": fmt,
        "destination_dir": str(dest_resolved),
        "extracted_count": len(extracted),
        "total_bytes": actual_total,
        "extracted": extracted,
        "emits_provenance": True,
    }


# ---------------------------------------------------------------------------
# 3. Perceptual Image Duplicate Detection (Pillow 8x8 dHash, 100% offline)
# ---------------------------------------------------------------------------

def _dhash_64(img: Image.Image) -> int:
    """Compute 64-bit horizontal difference hash (8x8 comparisons from 9x8 grayscale)."""
    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.LANCZOS)
    gray = img.convert("L").resize((9, 8), resample)
    get_px = getattr(gray, "get_flattened_data", gray.getdata)
    pixels = list(get_px())
    bits = 0
    for row in range(8):
        row_offset = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if pixels[row_offset + col] > pixels[row_offset + col + 1] else 0)
    return bits


def compute_image_dhash(
    image_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Compute 8x8 64-bit perceptual dHash for a single confined image."""
    root = validate_workspace_root(workspace_root)
    confined = confine_file_op(image_path, root, must_exist=True, allow_dir=False, write=False)
    with Image.open(confined) as img:
        width, height = img.size
        h_int = _dhash_64(img)
    return {
        "relative_path": confined.relative_to(root).as_posix(),
        "dhash": f"{h_int:016x}",
        "dhash_int": h_int,
        "bytes": confined.stat().st_size,
        "width": width,
        "height": height,
    }


def find_perceptual_duplicates(
    folder: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    max_hamming: int = 4,
) -> dict[str, Any]:
    """Detect perceptually similar images via Pillow 8x8 dHash (read-only, 100% offline)."""
    threshold = int(max_hamming)
    if threshold < 0 or threshold > 64:
        raise ValueError("max_hamming must be between 0 and 64")
    root = validate_workspace_root(workspace_root)
    scan_dir = confine_file_op(folder, root, must_exist=True, allow_dir=True, write=False)
    if not scan_dir.is_dir():
        raise FilesExtError(f"folder is not a directory: {scan_dir}")

    hashed: list[dict[str, Any]] = []
    unreadable: list[str] = []

    stack: list[Path] = [scan_dir]
    while stack:
        cur = stack.pop(0)
        for child in sorted(cur.iterdir(), key=lambda p: p.name.lower()):
            if _path_is_link(child):
                continue
            rel_child = child.relative_to(root).as_posix()
            if is_protected(child.name) or is_protected(rel_child) or is_protected(str(child)):
                continue
            if child.is_dir():
                stack.append(child)
                continue
            if not child.is_file() or child.suffix.lower() not in _IMAGE_EXTS:
                continue
            try:
                info = compute_image_dhash(child, root)
                hashed.append(info)
            except Exception as exc:
                unreadable.append(f"{rel_child}: {exc}")

    hashed.sort(key=lambda item: item["relative_path"])

    # Union-Find for deterministic similarity grouping
    n = len(hashed)
    parent = list(range(n))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    pairs: list[dict[str, Any]] = []
    pair_dist: dict[tuple[int, int], int] = {}
    for i in range(n):
        hi = hashed[i]["dhash_int"]
        for j in range(i + 1, n):
            hj = hashed[j]["dhash_int"]
            dist = (hi ^ hj).bit_count()
            if dist <= threshold:
                _union(i, j)
                pair_dist[(i, j)] = dist
                pairs.append({
                    "file_a": hashed[i]["relative_path"],
                    "file_b": hashed[j]["relative_path"],
                    "hamming_distance": dist,
                    "dhash_a": hashed[i]["dhash"],
                    "dhash_b": hashed[j]["dhash"],
                })

    clusters: dict[int, list[int]] = {}
    for idx in range(n):
        clusters.setdefault(_find(idx), []).append(idx)

    groups: list[dict[str, Any]] = []
    for members in sorted(clusters.values(), key=lambda idxs: hashed[idxs[0]]["relative_path"]):
        if len(members) < 2:
            continue
        max_d = 0
        for a_idx in range(len(members)):
            for b_idx in range(a_idx + 1, len(members)):
                i, j = members[a_idx], members[b_idx]
                d = (hashed[i]["dhash_int"] ^ hashed[j]["dhash_int"]).bit_count()
                if d > max_d:
                    max_d = d
        groups.append({
            "representative": hashed[members[0]]["relative_path"],
            "count": len(members),
            "max_pair_distance": max_d,
            "files": [
                {
                    "relative_path": hashed[idx]["relative_path"],
                    "dhash": hashed[idx]["dhash"],
                    "bytes": hashed[idx]["bytes"],
                    "width": hashed[idx]["width"],
                    "height": hashed[idx]["height"],
                }
                for idx in members
            ],
        })

    return {
        "folder": scan_dir.relative_to(root).as_posix(),
        "algorithm": "dhash_8x8_64bit",
        "max_hamming": threshold,
        "scanned_images": n,
        "duplicate_group_count": len(groups),
        "pair_count": len(pairs),
        "deleted_files": 0,
        "groups": groups,
        "pairs": pairs,
        "unreadable_images": unreadable,
        "emits_provenance": True,
    }


# ---------------------------------------------------------------------------
# 4. Dry-Run Folder Sync Plan & T2-Gated Apply
# ---------------------------------------------------------------------------

def _compute_sync_plan_sha256(
    src_rel: str,
    dst_rel: str,
    delete_extraneous: bool,
    actions: list[dict[str, Any]],
) -> str:
    canonical = json.dumps(
        {
            "src_dir": src_rel,
            "dst_dir": dst_rel,
            "delete_extraneous": bool(delete_extraneous),
            "actions": actions,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def compute_sync_plan_digest(plan: dict[str, Any]) -> str:
    """Deterministically recompute SHA-256 digest from (src_dir, dst_dir, delete_extraneous, actions)."""
    if not isinstance(plan, dict) or not isinstance(plan.get("actions"), list):
        raise ValueError("invalid folder sync plan")
    actions = plan["actions"]
    for act in actions:
        if not isinstance(act, dict):
            raise ValueError("invalid folder sync plan: every action must be an object")
    src_rel = str(plan.get("src_dir") or "")
    dst_rel = str(plan.get("dst_dir") or "")
    delete_extraneous = bool(plan.get("delete_extraneous", False))
    return _compute_sync_plan_sha256(src_rel, dst_rel, delete_extraneous, actions)


def _sign_sync_plan_digest(digest: str, plan_key: bytes) -> str:
    return hmac.new(
        plan_key,
        f"f13-plan:f13.sync:{digest}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _collect_confined_files(folder: Path, root: Path) -> dict[str, Path]:
    """Collect regular confined files under folder, refusing symlinks/junctions & protected paths."""
    found: dict[str, Path] = {}
    if not folder.exists():
        return found
    stack: list[Path] = [folder]
    while stack:
        cur = stack.pop(0)
        for child in sorted(cur.iterdir(), key=lambda p: p.name.lower()):
            if _path_is_link(child):
                raise FilesExtError(f"symlink/junction refused during folder sync: {child}")
            rel_root = child.relative_to(root).as_posix()
            if is_protected(child.name) or is_protected(rel_root) or is_protected(str(child)):
                raise ProtectedAssetError(f"protected asset refused during folder sync: {child}")
            if child.is_dir():
                stack.append(child)
            elif child.is_file():
                confined = confine_file_op(child, root, must_exist=True, allow_dir=False, write=False)
                rel_from_folder = confined.relative_to(folder).as_posix()
                found[rel_from_folder] = confined
    return found


def plan_folder_sync(
    src_dir: str | os.PathLike[str],
    dst_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    delete_extraneous: bool = False,
    approval_proposal_id: str | None = None,
    plan_key: bytes | None = None,
) -> dict[str, Any]:
    """Build a deterministic SHA-256 dry-run folder sync plan.

    ALWAYS dry-run (never mutates disk). delete_extraneous defaults to False and is refused
    unless an explicit T2 approval_proposal_id is passed.
    """
    if delete_extraneous:
        if not approval_proposal_id or not str(approval_proposal_id).strip():
            raise ProposalRequiredError(
                "delete_extraneous=True refused: requires explicit T2 approval_proposal_id"
            )

    root = validate_workspace_root(workspace_root)
    src = confine_file_op(src_dir, root, must_exist=True, allow_dir=True, write=False)
    if not src.is_dir():
        raise FilesExtError(f"src_dir is not a directory: {src}")
    dst = confine_file_op(dst_dir, root, must_exist=False, allow_dir=True, write=True)
    if dst.exists() and not dst.is_dir():
        raise FilesExtError(f"dst_dir exists and is not a directory: {dst}")

    if src == dst or dst.is_relative_to(src) or src.is_relative_to(dst):
        raise FilesExtError("src_dir and dst_dir must be disjoint directories")

    src_files = _collect_confined_files(src, root)
    dst_files = _collect_confined_files(dst, root) if dst.exists() else {}

    actions: list[dict[str, Any]] = []
    counts = {"copy": 0, "update": 0, "skip": 0, "delete": 0}
    extraneous_preserved: list[str] = []

    for rel in sorted(src_files.keys()):
        src_file = src_files[rel]
        src_sha = sha256_file(src_file)
        src_bytes = src_file.stat().st_size
        target_path = dst / rel
        if rel not in dst_files:
            confine_file_op(target_path, root, must_exist=False, allow_dir=False, write=True)
            actions.append({
                "op": "copy",
                "rel_path": rel,
                "src_sha256": src_sha,
                "dst_sha256": None,
                "bytes": src_bytes,
            })
            counts["copy"] += 1
        else:
            dst_file = dst_files[rel]
            dst_sha = sha256_file(dst_file)
            if dst_sha == src_sha:
                actions.append({
                    "op": "skip",
                    "rel_path": rel,
                    "src_sha256": src_sha,
                    "dst_sha256": dst_sha,
                    "bytes": src_bytes,
                })
                counts["skip"] += 1
            else:
                # Enforce hardlink/protected/name guards on overwrite target.
                confine_file_op(dst_file, root, must_exist=True, allow_dir=False, write=True)
                actions.append({
                    "op": "update",
                    "rel_path": rel,
                    "src_sha256": src_sha,
                    "dst_sha256": dst_sha,
                    "bytes": src_bytes,
                })
                counts["update"] += 1

    for rel in sorted(dst_files.keys()):
        if rel in src_files:
            continue
        dst_file = dst_files[rel]
        if delete_extraneous:
            confine_file_op(dst_file, root, must_exist=True, allow_dir=False, write=True)
            actions.append({
                "op": "delete",
                "rel_path": rel,
                "src_sha256": None,
                "dst_sha256": sha256_file(dst_file),
                "bytes": dst_file.stat().st_size,
            })
            counts["delete"] += 1
        else:
            extraneous_preserved.append(rel)

    src_rel = src.relative_to(root).as_posix()
    dst_rel = dst.relative_to(root).as_posix()
    plan_sha256 = _compute_sync_plan_sha256(src_rel, dst_rel, bool(delete_extraneous), actions)

    plan_out: dict[str, Any] = {
        "dry_run": True,
        "applied": False,
        "src_dir": src_rel,
        "dst_dir": dst_rel,
        "delete_extraneous": bool(delete_extraneous),
        "approval_proposal_id": str(approval_proposal_id).strip() if approval_proposal_id else None,
        "plan_sha256": plan_sha256,
        "actions": actions,
        "summary": {
            **counts,
            "extraneous_preserved": len(extraneous_preserved),
        },
        "extraneous_preserved": extraneous_preserved,
        "emits_provenance": True,
    }
    if plan_key is not None:
        plan_out["plan_hmac"] = _sign_sync_plan_digest(plan_sha256, plan_key)
    return plan_out


def apply_folder_sync_plan(
    plan: dict[str, Any],
    workspace_root: str | os.PathLike[str],
    *,
    proposal_id: str | None = None,
    proposal_approved: bool = False,
    proposal_tier: int = 2,
    plan_hmac: str | None = None,
    plan_key: bytes | None = None,
    require_hmac_verifier: Callable[[str, str], bool] | None = None,
    t2_proposal_verifier: Callable[[str, str], Any] | None = None,
) -> dict[str, Any]:
    """Apply a verified folder sync plan under explicit approved T2 proposal & HMAC gating.

    Always recomputes plan digest from (src_dir, dst_dir, delete_extraneous, actions) rather than
    trusting caller-supplied plan_sha256. Refuses forged plans when require_hmac_verifier or
    plan_key is supplied, and never executes delete actions unless BOTH delete_extraneous was
    approved in the signed plan AND a confirmed T2 proposal is verified.
    Never reads or overwrites hardlinks (st_nlink > 1), symlinks/junctions, or protected roots.
    """
    if not isinstance(proposal_id, str) or not proposal_id.strip():
        raise ProposalRequiredError("explicit T2 proposal_id is required to apply folder sync")
    try:
        tier = int(proposal_tier)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid proposal_tier: {proposal_tier!r}") from exc
    if tier < 2:
        raise ProposalRequiredError(f"folder sync apply requires proposal_tier >= 2, got {tier}")

    recomputed_sha = compute_sync_plan_digest(plan)
    src_rel = str(plan.get("src_dir") or "")
    dst_rel = str(plan.get("dst_dir") or "")
    delete_extraneous = bool(plan.get("delete_extraneous", False))
    actions = plan["actions"]

    if "plan_sha256" in plan and plan.get("plan_sha256") != recomputed_sha:
        raise FilesExtError("folder sync plan_sha256 mismatch (plan tampered or stale)")

    # Keyed HMAC verification (closes caller-forged plan attacks).
    token = plan_hmac if plan_hmac is not None else plan.get("plan_hmac")
    if require_hmac_verifier is not None:
        if not isinstance(token, str) or not token.strip() or not require_hmac_verifier(recomputed_sha, token):
            raise PermissionError("forged or tampered sync plan: invalid plan_hmac")
    elif plan_key is not None:
        expected_tok = _sign_sync_plan_digest(recomputed_sha, plan_key)
        if not isinstance(token, str) or not hmac.compare_digest(expected_tok, token):
            raise PermissionError("forged or tampered sync plan: invalid plan_hmac")

    # Confirmed T2 proposal verification.
    pid_clean = proposal_id.strip()
    if t2_proposal_verifier is not None:
        t2_proposal_verifier(pid_clean, recomputed_sha)
    else:
        if not proposal_approved:
            raise ProposalRequiredError("T2 proposal must be explicitly approved before applying folder sync")

    root = validate_workspace_root(workspace_root)
    src = confine_file_op(src_rel, root, must_exist=True, allow_dir=True, write=False)
    dst = confine_file_op(dst_rel, root, must_exist=False, allow_dir=True, write=True)
    if src == dst or dst.is_relative_to(src) or src.is_relative_to(dst):
        raise FilesExtError("src_dir and dst_dir must be disjoint directories")

    dst.mkdir(parents=True, exist_ok=True)

    copied = 0
    updated = 0
    skipped = 0
    deleted = 0

    for action in actions:
        op = action.get("op")
        rel_path = str(action.get("rel_path") or "")
        if not rel_path:
            raise FilesExtError("sync action missing rel_path")
        if op == "skip":
            skipped += 1
            continue
        if op in ("copy", "update"):
            src_file = confine_file_op(src / rel_path, root, must_exist=True, allow_dir=False, write=False)
            dst_file = confine_file_op(dst / rel_path, root, must_exist=False, allow_dir=False, write=True)
            data = safe_open_read(src_file, root)
            actual_sha = hashlib.sha256(data).hexdigest()
            if action.get("src_sha256") and actual_sha != action["src_sha256"]:
                raise FilesExtError(f"source file changed since sync plan: {rel_path}")
            safe_write_bytes(dst_file, data, root)
            if op == "copy":
                copied += 1
            else:
                updated += 1
        elif op == "delete":
            if not delete_extraneous or not plan.get("approval_proposal_id"):
                raise ProposalRequiredError("delete action refused without delete_extraneous T2 approval")
            if t2_proposal_verifier is None and not proposal_approved:
                raise ProposalRequiredError("delete action refused without confirmed T2 proposal")
            dst_file = confine_file_op(dst / rel_path, root, must_exist=True, allow_dir=False, write=True)
            dst_file.unlink()
            deleted += 1
        else:
            raise ValueError(f"unsupported sync action op: {op!r}")

    return {
        "dry_run": False,
        "applied": True,
        "proposal_id": pid_clean,
        "proposal_tier": tier,
        "plan_sha256": recomputed_sha,
        "src_dir": src_rel,
        "dst_dir": dst_rel,
        "copied": copied,
        "updated": updated,
        "skipped": skipped,
        "deleted": deleted,
        "applied_utc": _utc_now_iso(),
        "emits_provenance": True,
    }


# ---------------------------------------------------------------------------
# 5. Local-Only Restic (BSD-2) Adapter (Vault Secret Only, Fail-Closed)
# ---------------------------------------------------------------------------

def _assert_local_restic_repo(repo_path: str | os.PathLike[str], workspace_root: str | os.PathLike[str]) -> Path:
    """Refuse remote restic backend URLs (s3:, rest:, sftp:, rclone:, etc.) and confine locally."""
    if repo_path is None:
        raise FilesExtError("repo_path is required")
    raw = os.fspath(repo_path)
    if not isinstance(raw, str) or not raw.strip():
        raise FilesExtError("repo_path must be non-empty")
    stripped = raw.strip()
    if _REMOTE_REPO_SCHEME_RE.match(stripped):
        raise FilesExtError(
            f"remote restic repository URL refused (local-only policy): {stripped.split(':', 1)[0]}:"
        )
    if _has_unc_or_device_prefix(stripped):
        raise FilesExtError("UNC/network restic repository refused (local-only policy)")
    return confine_file_op(stripped, workspace_root, must_exist=False, allow_dir=True, write=True)


def _validate_vault_secret(vault_secret: str | None) -> str:
    if not isinstance(vault_secret, str) or len(vault_secret.strip()) < 8:
        raise ValueError("vault_secret must be a non-empty caller-supplied secret (at least 8 characters)")
    return vault_secret


validate_vault_secret = _validate_vault_secret


def _assert_secret_not_leaked(payload: dict[str, Any], secret: str) -> dict[str, Any]:
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    if secret in serialized:
        raise RuntimeError("secret redaction invariant violated: vault_secret appeared in output")
    return payload


def _find_restic_binary(binary_override: str | os.PathLike[str] | None = None) -> Path | None:
    if binary_override is not None:
        p = Path(binary_override)
        return p if p.is_file() else None
    found = shutil.which("restic")
    return Path(found) if found else None


def restic_status(binary_override: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Inspect local restic binary availability; fails closed cleanly with installed=False."""
    bin_path = _find_restic_binary(binary_override)
    if bin_path is None:
        return {
            "tool": "restic",
            "license": "BSD-2-Clause",
            "installed": False,
            "binary_path": None,
            "version": None,
            "local_only": True,
            "remote_backends_blocked": list(_REMOTE_BACKENDS_BLOCKED),
            "reason": "restic binary not installed (optional; fail-closed)",
            "emits_provenance": True,
        }
    version = None
    try:
        proc = subprocess.run(
            [str(bin_path), "version"],
            capture_output=True,
            text=True,
            timeout=5,
            shell=False,
            check=False,
        )
        if proc.returncode == 0:
            version = (proc.stdout or "").strip().splitlines()[0] if proc.stdout else None
    except (OSError, subprocess.SubprocessError):
        version = None
    return {
        "tool": "restic",
        "license": "BSD-2-Clause",
        "installed": True,
        "binary_path": str(bin_path),
        "version": version,
        "local_only": True,
        "remote_backends_blocked": list(_REMOTE_BACKENDS_BLOCKED),
        "emits_provenance": True,
    }


def plan_restic_backup(
    repo_path: str | os.PathLike[str],
    source_paths: list[str | os.PathLike[str]],
    workspace_root: str | os.PathLike[str],
    *,
    vault_secret: str,
    binary_override: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Build a local-only restic backup plan; secret is NEVER logged/echoed/placed in argv."""
    secret = _validate_vault_secret(vault_secret)
    repo = _assert_local_restic_repo(repo_path, workspace_root)
    root = validate_workspace_root(workspace_root)
    if not source_paths:
        raise ValueError("source_paths must contain at least one confined path")

    confined_srcs = [
        confine_file_op(sp, root, must_exist=True, allow_dir=True, write=False)
        for sp in source_paths
    ]
    status = restic_status(binary_override=binary_override)
    bin_label = status["binary_path"] or "restic"
    command = [bin_label, "-r", str(repo), "backup", "--dry-run", *(str(s) for s in confined_srcs)]

    result: dict[str, Any] = {
        "mode": "backup",
        "dry_run": True,
        "executed": False,
        "installed": status["installed"],
        "status": "READY_DRY_RUN" if status["installed"] else "UNAVAILABLE",
        "local_only": True,
        "repo_path": repo.relative_to(root).as_posix(),
        "sources": [s.relative_to(root).as_posix() for s in confined_srcs],
        "command": command,
        "env_keys": ["RESTIC_PASSWORD"],
        "password_source": "vault_secret_env_only",
        "password_redacted": "<redacted>",
        "secret_sha256_prefix": hashlib.sha256(secret.encode("utf-8")).hexdigest()[:8],
        "emits_provenance": True,
    }
    return _assert_secret_not_leaked(result, secret)


def validate_restic_restore_params(
    repo_path: str | os.PathLike[str],
    target_dir: str | os.PathLike[str],
    snapshot_id: str,
    workspace_root: str | os.PathLike[str],
) -> dict[str, str]:
    """Validate local-only restic restore repo/target/snapshot without echoing secrets."""
    snap = str(snapshot_id or "").strip()
    if not _SAFE_SNAPSHOT_ID_RE.fullmatch(snap):
        raise ValueError(f"invalid restic snapshot_id: {snapshot_id!r}")
    repo = _assert_local_restic_repo(repo_path, workspace_root)
    root = validate_workspace_root(workspace_root)
    target = confine_file_op(target_dir, root, must_exist=False, allow_dir=True, write=True)
    if target.exists():
        if not target.is_dir():
            raise FilesExtError(
                f"restic restore target_dir must be a brand-new empty directory, not a file: {target}"
            )
        if any(target.iterdir()):
            raise FilesExtError(
                f"restic restore target_dir must be a brand-new empty directory (non-empty refused): {target}"
            )
    return {
        "repo_path": repo.relative_to(root).as_posix(),
        "target_dir": target.relative_to(root).as_posix(),
        "snapshot_id": snap,
    }


def plan_restic_restore(
    repo_path: str | os.PathLike[str],
    target_dir: str | os.PathLike[str],
    snapshot_id: str,
    workspace_root: str | os.PathLike[str],
    *,
    vault_secret: str,
    proposal_id: str | None = None,
    proposal_approved: bool = False,
    proposal_tier: int = 2,
    binary_override: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Build a T2-gated local-only restic restore plan targeting a brand-new empty directory."""
    secret = _validate_vault_secret(vault_secret)
    if not proposal_id or not str(proposal_id).strip():
        raise ProposalRequiredError("restic restore requires an explicit T2 proposal_id")
    if not proposal_approved:
        raise ProposalRequiredError("restic restore requires an explicitly approved T2 proposal")
    if int(proposal_tier) < 2:
        raise ProposalRequiredError(f"restic restore requires proposal_tier >= 2, got {proposal_tier}")

    snap = str(snapshot_id or "").strip()
    if not _SAFE_SNAPSHOT_ID_RE.fullmatch(snap):
        raise ValueError(f"invalid restic snapshot_id: {snapshot_id!r}")

    repo = _assert_local_restic_repo(repo_path, workspace_root)
    root = validate_workspace_root(workspace_root)
    target = confine_file_op(target_dir, root, must_exist=False, allow_dir=True, write=True)

    # Restore MUST ALWAYS target a brand-new empty directory.
    if target.exists():
        if not target.is_dir():
            raise FilesExtError(f"restic restore target_dir must be a brand-new empty directory, not a file: {target}")
        if any(target.iterdir()):
            raise FilesExtError(
                f"restic restore target_dir must be a brand-new empty directory (non-empty refused): {target}"
            )

    status = restic_status(binary_override=binary_override)
    bin_label = status["binary_path"] or "restic"
    command = [bin_label, "-r", str(repo), "restore", snap, "--target", str(target)]

    result: dict[str, Any] = {
        "mode": "restore",
        "dry_run": True,
        "executed": False,
        "installed": status["installed"],
        "status": "READY_DRY_RUN" if status["installed"] else "UNAVAILABLE",
        "local_only": True,
        "proposal_id": str(proposal_id).strip(),
        "proposal_tier": int(proposal_tier),
        "repo_path": repo.relative_to(root).as_posix(),
        "target_dir": target.relative_to(root).as_posix(),
        "target_is_new_empty": True,
        "snapshot_id": snap,
        "command": command,
        "env_keys": ["RESTIC_PASSWORD"],
        "password_source": "vault_secret_env_only",
        "password_redacted": "<redacted>",
        "secret_sha256_prefix": hashlib.sha256(secret.encode("utf-8")).hexdigest()[:8],
        "emits_provenance": True,
    }
    return _assert_secret_not_leaked(result, secret)


# ---------------------------------------------------------------------------
# 6. SMART Drive Health (Linux udisks2 D-Bus; Windows explicitly BLOCKED)
# ---------------------------------------------------------------------------

def _query_linux_udisks2_dbus() -> dict[str, Any]:
    """Query UDisks2 over D-Bus on Linux without shell; fail closed cleanly if unavailable."""
    busctl = shutil.which("busctl")
    if not busctl:
        return {
            "status": "UNAVAILABLE",
            "installed": False,
            "platform": "linux",
            "backend": "udisks2-dbus",
            "reason": "busctl / udisks2 D-Bus client not installed",
            "drives": [],
            "emits_provenance": True,
        }
    try:
        proc = subprocess.run(
            [
                busctl,
                "--system",
                "--json=short",
                "call",
                "org.freedesktop.UDisks2",
                "/org/freedesktop/UDisks2",
                "org.freedesktop.DBus.ObjectManager",
                "GetManagedObjects",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            shell=False,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "status": "UNAVAILABLE",
            "installed": False,
            "platform": "linux",
            "backend": "udisks2-dbus",
            "reason": f"udisks2 D-Bus query failed: {exc}",
            "drives": [],
            "emits_provenance": True,
        }

    if proc.returncode != 0 or not (proc.stdout or "").strip():
        return {
            "status": "UNAVAILABLE",
            "installed": False,
            "platform": "linux",
            "backend": "udisks2-dbus",
            "reason": "udisks2 D-Bus service unavailable or returned non-zero status",
            "drives": [],
            "emits_provenance": True,
        }

    try:
        parsed = json.loads(proc.stdout)
    except ValueError:
        return {
            "status": "UNAVAILABLE",
            "installed": False,
            "platform": "linux",
            "backend": "udisks2-dbus",
            "reason": "udisks2 D-Bus returned unparseable JSON",
            "drives": [],
            "emits_provenance": True,
        }

    drives: list[dict[str, Any]] = []
    data_list = parsed.get("data") if isinstance(parsed, dict) else None
    objects = data_list[0] if isinstance(data_list, list) and data_list and isinstance(data_list[0], dict) else {}
    for obj_path, ifaces in sorted(objects.items()):
        if not isinstance(ifaces, dict):
            continue
        ata = ifaces.get("org.freedesktop.UDisks2.Drive.Ata")
        if not isinstance(ata, dict):
            continue
        drive_meta = ifaces.get("org.freedesktop.UDisks2.Drive") or {}

        def _val(container: dict[str, Any], key: str, default: Any = None) -> Any:
            entry = container.get(key)
            if isinstance(entry, dict) and "data" in entry:
                return entry["data"]
            return default

        drives.append({
            "object_path": str(obj_path),
            "model": _val(drive_meta, "Model", ""),
            "serial_redacted": bool(_val(drive_meta, "Serial", "")),
            "smart_supported": bool(_val(ata, "SmartSupported", False)),
            "smart_enabled": bool(_val(ata, "SmartEnabled", False)),
            "smart_failing": bool(_val(ata, "SmartFailing", False)),
            "smart_temperature_k": _val(ata, "SmartTemperature", None),
            "smart_power_on_seconds": _val(ata, "SmartPowerOnSeconds", None),
        })

    return {
        "status": "OK",
        "installed": True,
        "platform": "linux",
        "backend": "udisks2-dbus",
        "drives": drives,
        "drive_count": len(drives),
        "emits_provenance": True,
    }


def smart_drive_health(*, platform_override: str | None = None) -> dict[str, Any]:
    """Query SMART drive health via Linux udisks2 D-Bus; explicitly BLOCKED on Windows."""
    plat = (platform_override or sys.platform).lower()
    if plat.startswith("win"):
        return {
            "status": "BLOCKED",
            "reason": _WINDOWS_SMART_BLOCKED_REASON,
            "platform": plat,
            "installed": False,
            "drives": [],
            "emits_provenance": True,
        }
    if plat.startswith("linux"):
        return _query_linux_udisks2_dbus()
    return {
        "status": "UNAVAILABLE",
        "installed": False,
        "platform": plat,
        "reason": f"SMART drive health unsupported on platform {plat!r}",
        "drives": [],
        "emits_provenance": True,
    }


__all__ = [
    "CHARTER_SECTION",
    "DATA_CLASS_MAX",
    "HANDSFREE_LEVEL",
    "MAX_ARCHIVE_EXTRACT_BYTES",
    "MAX_ARCHIVE_MEMBER_BYTES",
    "MAX_ARCHIVE_MEMBERS",
    "PROTECTED_TOKENS",
    "REGISTRY_ENTRY",
    "FilesExtError",
    "HardlinkRefusedError",
    "ProposalRequiredError",
    "ProtectedAssetError",
    "UnsafeArchiveMemberError",
    "apply_folder_sync_plan",
    "browse_directory",
    "compute_image_dhash",
    "compute_sync_plan_digest",
    "confine_file_op",
    "create_tar_archive",
    "create_zip_archive",
    "diff_text_files",
    "extract_tar_archive",
    "extract_zip_archive",
    "file_checksum",
    "find_duplicates",
    "find_perceptual_duplicates",
    "inspect_file_metadata",
    "is_protected",
    "measure_folder_usage",
    "plan_batch_rename",
    "plan_folder_sync",
    "plan_restic_backup",
    "plan_restic_restore",
    "restic_status",
    "safe_open_read",
    "safe_write_bytes",
    "smart_drive_health",
    "validate_restic_restore_params",
    "validate_vault_secret",
]

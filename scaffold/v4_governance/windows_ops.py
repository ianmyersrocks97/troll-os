"""W07b Portable Windows Ops Verifier: install, verify, repair, and clean uninstall.

Spec v4 §7.1 (W07b, U22, T48, AX15, B17):
- Strictly non-privileged and portable: zero Windows Registry writes, zero writes to
  ``C:\\Program Files``, ``C:\\Windows``, ``C:\\ProgramData``, protected owner assets
  (``MOM Inc.``, ``MOM-Postiz``, ``apps/alarm``, ``D:\\.git``, ``b2/b3/b4``), or any symlink/junction.
- Safe archive extraction refuses path traversal (``..``), absolute/drive paths, backslashes,
  symlinks, hardlinks, FIFOs, and device nodes, and verifies 100% SHA-256 integrity against the
  external manifest BEFORE writing any bytes to ``target_dir``.
- ``verify_install`` checks every file recorded in ``install_receipt.json`` and detects missing,
  corrupted, and unexpected extra files.
- ``repair_install`` restores ONLY missing or corrupted files from the verified archive while
  leaving healthy files and user ``data_dir`` completely untouched, then re-verifies 100% integrity.
- ``uninstall`` enforces B17 graceful-exit safety: if ``preserve_user_data=False``, it refuses
  unless ``export_verified=True``. Cleanly removes every installed file and empty directory from
  ``install_receipt.json`` leaving zero orphan installed files.
- Pure local filesystem operations; zero network sockets, zero paid spend.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import secrets
import tarfile
import tempfile
import time
import unicodedata
from pathlib import Path
from typing import Any

try:
    from scaffold.v4_governance.trust_ladder import _is_link
except ImportError:  # pragma: no cover - fallback for direct script invocation
    from v4_governance.trust_ladder import _is_link  # type: ignore

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

RECEIPT_NAME = "install_receipt.json"
RECEIPT_SCHEMA = "hexgenie.windows.portable_install.v1"
RELEASE_MANIFEST_NAME = "RELEASE_MANIFEST.json"

MAX_ARCHIVE_BYTES = 128 * 1024 * 1024
MAX_MEMBER_BYTES = 32 * 1024 * 1024
MAX_MEMBER_COUNT = 5000

DRIVE_RE = re.compile(r"^[A-Za-z]:")
_EXTENDED_DRIVE_RE = re.compile(r"^//\?/([a-zA-Z]:(?:/.*|$))")
_DRIVE_ROOT_RE = re.compile(r"^[a-z]:/?$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

PROTECTED_ROOT_PATTERNS: tuple[str, ...] = (
    r"^(?:hkey_[a-z_]+|hkcu|hklm|hkcr|hku|hkcc|registry::)(?:[:\\/]|$)",
    r"^[a-z]:/(?:windows|program files|program files \(x86\)|programdata)(?:/|$)",
    r"^/(?:windows|program files|program files \(x86\)|programdata)(?:/|$)",
    r"(?:^|/)mom inc\.?(?:/|$)",
    r"(?:^|/)mom-postiz(?:/|$)",
    r"(?:^|/)apps/alarm(?:/|$)",
    r"(?:^|/)owner-inputs-v2(?:/|$)",
    r"(?:^|/)workout_scores(?:/|$)",
    r"(?:^|/)\.git(?:/|$)",
    r"(?:^|/)(?:b2|b3|b4)(?:/|$)",
)
_PROTECTED_REGEXES = tuple(re.compile(pat, re.IGNORECASE) for pat in PROTECTED_ROOT_PATTERNS)


class WindowsOpsError(RuntimeError):
    """Base error for portable Windows install/verify/repair/uninstall operations."""


class ProtectedPathError(WindowsOpsError, ValueError):
    """Target or input path violates containment, traversal, symlink, or protected-root policy."""


class UnsafeArchiveError(WindowsOpsError, ValueError):
    """Archive contains unsafe paths, links, devices, or unreadable tar data."""


class IntegrityError(WindowsOpsError):
    """Manifest or archive SHA-256 verification failed."""


class ExportRequiredError(WindowsOpsError, PermissionError):
    """B17 graceful-exit guard: refusing to erase user data without export_verified=True."""


ExportGuardError = ExportRequiredError


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _has_control_or_nul(raw: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 or unicodedata.category(ch) == "Cc" for ch in raw)


def _has_unc_or_device_prefix(raw: str) -> bool:
    """Return True for UNC paths (\\\\server\\share, //server/share, \\\\?\\UNC\\...) or device namespaces."""
    for variant in (raw, unicodedata.normalize("NFKC", raw)):
        s = variant.replace("\\", "/")
        if _EXTENDED_DRIVE_RE.match(s):
            continue
        if s.startswith("//?/") or s == "//?":
            return True
        if s.startswith("//./") or s == "//.":
            return True
        if s.startswith("/??/") or s == "/??":
            return True
        if s.startswith("//"):
            return True
    return False


def _strip_extended_drive_prefix(raw: str) -> str:
    """Strip \\\\?\\ (or //?/) prefix when followed by a Windows drive letter."""
    s = raw.replace("\\", "/")
    m = _EXTENDED_DRIVE_RE.match(s)
    if m:
        return m.group(1)
    return raw


def _normalize_slash(raw: str) -> str:
    s = raw.replace("\\", "/")
    while "//" in s:
        s = s.replace("//", "/")
    return s


def _normalize_for_protected_check(cand: str) -> str:
    """NFKC + lowercase + strip \\\\?\\ drive prefix + strip trailing dots/spaces per Win32 rules."""
    nfkc = unicodedata.normalize("NFKC", cand)
    s = _strip_extended_drive_prefix(nfkc)
    s = _normalize_slash(s)
    parts = [p.rstrip(". ") for p in s.split("/")]
    return "/".join(parts).lower()


def _has_traversal(raw: str) -> bool:
    if _has_control_or_nul(raw):
        return True
    parts = [p for p in re.split(r"[\\/]+", raw) if p != ""]
    return any(p == ".." or p.strip(" ") == ".." for p in parts)


def _reject_links(path: str | Path) -> Path:
    """Refuse symlinks and Windows junctions/reparse points on path and every existing ancestor."""
    p = Path(path)
    for ancestor in (p, *p.parents):
        if ancestor.is_symlink() or (ancestor.exists() and _is_link(ancestor)):
            raise ProtectedPathError(f"refusing symlink/junction path: {ancestor}")
    return p


def is_protected_path(path: str | Path) -> bool:
    """Return True if path touches UNC/device namespaces, Registry, OS system dirs, protected assets, or roots."""
    if path is None:
        return True
    raw_orig = str(path)
    if _has_control_or_nul(raw_orig):
        return True
    raw = raw_orig.strip()
    if not raw:
        return True
    if _has_unc_or_device_prefix(raw):
        return True

    stripped_raw = _strip_extended_drive_prefix(raw)
    candidates: list[str] = [raw, stripped_raw]
    for probe in (raw, stripped_raw):
        try:
            candidates.append(os.path.abspath(probe))
        except (OSError, ValueError):
            return True
        try:
            resolved = Path(probe).resolve(strict=False)
            candidates.append(str(resolved))
            if resolved.parent == resolved:
                return True
        except (OSError, ValueError):
            return True

    for cand in candidates:
        if _has_control_or_nul(cand) or _has_unc_or_device_prefix(cand):
            return True
        norm = _normalize_for_protected_check(cand)
        if norm == "/" or _DRIVE_ROOT_RE.match(norm):
            return True
        for rx in _PROTECTED_REGEXES:
            if rx.search(norm):
                return True
    return False


def _assert_safe_target(path: str | Path, *, label: str = "path") -> Path:
    """Enforce non-empty, no-control/NUL, no-UNC/device, no-traversal, no-symlink/junction, and non-protected policy."""
    if not isinstance(path, (str, Path)):
        raise ProtectedPathError(f"{label} must be a path")
    raw_orig = str(path)
    if _has_control_or_nul(raw_orig):
        raise ProtectedPathError(f"refusing NUL or control character in {label}: {raw_orig!r}")
    raw = raw_orig.strip()
    if not raw:
        raise ProtectedPathError(f"{label} must not be empty")
    if _has_unc_or_device_prefix(raw):
        raise ProtectedPathError(f"refusing UNC or device namespace path for {label}: {raw!r}")
    if _has_traversal(raw):
        raise ProtectedPathError(f"refusing path traversal in {label}: {raw!r}")
    if is_protected_path(raw):
        raise ProtectedPathError(f"refusing protected root/path for {label}: {raw!r}")
    clean_raw = _strip_extended_drive_prefix(raw)
    if _has_traversal(clean_raw) or is_protected_path(clean_raw):
        raise ProtectedPathError(f"refusing protected path for {label}: {raw!r}")
    p = _reject_links(Path(clean_raw))
    resolved = p.resolve(strict=False)
    if _has_unc_or_device_prefix(str(resolved)) or is_protected_path(resolved):
        raise ProtectedPathError(f"refusing protected resolved path for {label}: {resolved}")
    return resolved


def _assert_safe_input_file(path: str | Path, *, label: str = "input") -> Path:
    """Validate read-only input paths (archive/manifest): refuse traversal, links, protected roots."""
    resolved = _assert_safe_target(path, label=label)
    if not resolved.is_file():
        raise FileNotFoundError(f"{label} does not exist or is not a file: {resolved}")
    return resolved


def _validate_rel_member(name: str) -> str:
    if not isinstance(name, str) or not name or "\x00" in name:
        raise UnsafeArchiveError(f"unsafe member name: {name!r}")
    if name.startswith(("/", "\\")) or DRIVE_RE.match(name) or "\\" in name:
        raise UnsafeArchiveError(f"unsafe absolute/drive/backslash member path: {name!r}")
    trimmed = name.rstrip("/")
    if not trimmed:
        raise UnsafeArchiveError(f"empty member path: {name!r}")
    parts = trimmed.split("/")
    if any(p in ("..", ".", "") for p in parts):
        raise UnsafeArchiveError(f"unsafe traversal segment in member path: {name!r}")
    if any(p.lower() in (".git", "b2", "b3", "b4") for p in parts):
        raise UnsafeArchiveError(f"protected segment in archive member path: {name!r}")
    if trimmed == RECEIPT_NAME:
        raise UnsafeArchiveError(f"archive may not overwrite {RECEIPT_NAME!r}")
    return trimmed


def _load_manifest(manifest_path: Path) -> tuple[dict[str, str], str]:
    raw = manifest_path.read_bytes()
    manifest_sha = _sha256_bytes(raw)
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise IntegrityError(f"manifest is not valid UTF-8 JSON: {manifest_path}") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("files"), dict) or not doc["files"]:
        raise IntegrityError("manifest must be a JSON object with a non-empty 'files' mapping")

    files: dict[str, str] = {}
    for rel, digest in doc["files"].items():
        clean_rel = _validate_rel_member(rel)
        if not isinstance(digest, str) or not SHA256_RE.match(digest.lower()):
            raise IntegrityError(f"invalid sha256 digest in manifest for {rel!r}")
        files[clean_rel] = digest.lower()
    return files, manifest_sha


def _read_verified_archive(
    archive_path: Path,
    expected_files: dict[str, str],
) -> tuple[dict[str, bytes], str]:
    """Read and validate every tar member in memory BEFORE touching the target directory."""
    try:
        archive_size = archive_path.stat().st_size
    except OSError as exc:
        raise UnsafeArchiveError(f"failed to stat archive {archive_path}: {exc}") from exc
    if archive_size > MAX_ARCHIVE_BYTES:
        raise UnsafeArchiveError(
            f"archive size {archive_size} exceeds MAX_ARCHIVE_BYTES ({MAX_ARCHIVE_BYTES})"
        )

    raw_archive = archive_path.read_bytes()
    if len(raw_archive) > MAX_ARCHIVE_BYTES:
        raise UnsafeArchiveError(
            f"archive size {len(raw_archive)} exceeds MAX_ARCHIVE_BYTES ({MAX_ARCHIVE_BYTES})"
        )
    archive_sha = _sha256_bytes(raw_archive)
    extracted: dict[str, bytes] = {}
    total_extracted_bytes = 0

    try:
        with tarfile.open(fileobj=io.BytesIO(raw_archive), mode="r:*") as tf:
            members = tf.getmembers()
            if len(members) > MAX_MEMBER_COUNT:
                raise UnsafeArchiveError(
                    f"archive member count {len(members)} exceeds MAX_MEMBER_COUNT ({MAX_MEMBER_COUNT})"
                )
            for m in members:
                if m.name == "pax_global_header":
                    continue
                if not (m.isfile() or m.isdir()):
                    raise UnsafeArchiveError(
                        f"refusing non-regular member {m.name!r} (symlink/hardlink/device/fifo)"
                    )
                clean = _validate_rel_member(m.name)
                if m.isdir():
                    continue
                if clean in extracted:
                    raise UnsafeArchiveError(f"duplicate archive member: {clean!r}")
                if m.size < 0 or m.size > MAX_MEMBER_BYTES:
                    raise UnsafeArchiveError(
                        f"archive member {clean!r} size {m.size} exceeds MAX_MEMBER_BYTES ({MAX_MEMBER_BYTES})"
                    )
                if total_extracted_bytes + m.size > MAX_ARCHIVE_BYTES:
                    raise UnsafeArchiveError(
                        f"cumulative extracted size exceeds MAX_ARCHIVE_BYTES ({MAX_ARCHIVE_BYTES})"
                    )
                fh = tf.extractfile(m)
                if fh is None:
                    raise UnsafeArchiveError(f"unreadable archive member: {clean!r}")
                blob = fh.read(MAX_MEMBER_BYTES + 1)
                if len(blob) > MAX_MEMBER_BYTES:
                    raise UnsafeArchiveError(
                        f"archive member {clean!r} stream exceeds MAX_MEMBER_BYTES ({MAX_MEMBER_BYTES})"
                    )
                total_extracted_bytes += len(blob)
                if total_extracted_bytes > MAX_ARCHIVE_BYTES:
                    raise UnsafeArchiveError(
                        f"cumulative extracted size exceeds MAX_ARCHIVE_BYTES ({MAX_ARCHIVE_BYTES})"
                    )
                extracted[clean] = blob
    except (UnsafeArchiveError, IntegrityError):
        raise
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise UnsafeArchiveError(f"failed to read archive {archive_path}: {exc}") from exc

    # Allow embedded RELEASE_MANIFEST.json (produced by release_archive.py) if not explicitly listed.
    unlisted = sorted(
        p for p in extracted if p not in expected_files and p != RELEASE_MANIFEST_NAME
    )
    if unlisted:
        raise IntegrityError(f"unmanifested extra file(s) in archive: {unlisted[:10]}")

    missing = sorted(p for p in expected_files if p not in extracted)
    if missing:
        raise IntegrityError(f"manifest file(s) missing from archive: {missing[:10]}")

    mismatched: list[str] = []
    verified: dict[str, bytes] = {}
    for rel, expected_sha in sorted(expected_files.items()):
        blob = extracted[rel]
        if _sha256_bytes(blob) != expected_sha:
            mismatched.append(rel)
        else:
            verified[rel] = blob
    if mismatched:
        raise IntegrityError(f"SHA-256 mismatch in archive for: {mismatched[:10]}")

    return verified, archive_sha


def _ensure_under_root(root: Path, rel_path: str) -> Path:
    raw_dest = root / rel_path
    # Check unresolved path and every intermediate component under root for symlinks/junctions first.
    cur = raw_dest
    while cur != root and cur != cur.parent:
        if cur.is_symlink() or (cur.exists() and _is_link(cur)):
            raise ProtectedPathError(f"refusing symlink/junction inside target_dir: {cur}")
        cur = cur.parent
    dest = raw_dest.resolve(strict=False)
    if root not in dest.parents:
        raise ProtectedPathError(f"path {rel_path!r} escapes target_dir {root}")
    return dest


def _write_atomic_bytes(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    _reject_links(dest)
    fd, tmp_name = tempfile.mkstemp(prefix=dest.name + ".", suffix=".tmp", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, dest)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _relative_subdir(parent: Path, child: Path | None) -> str | None:
    if child is None:
        return None
    try:
        rel = child.resolve(strict=False).relative_to(parent.resolve(strict=False))
        s = rel.as_posix()
        return None if s in ("", ".") else s
    except ValueError:
        return None


def _is_same_or_inside(candidate: Path, root: Path | None) -> bool:
    """Return True if candidate equals root or resides anywhere inside root."""
    if root is None:
        return False
    cand_norm = Path(os.path.normcase(str(candidate.resolve(strict=False))))
    root_norm = Path(os.path.normcase(str(root.resolve(strict=False))))
    try:
        cand_norm.relative_to(root_norm)
        return True
    except ValueError:
        return False


def _preflight_scan_tree(root: Path, *, label: str) -> list[Path]:
    """Recursively scan a directory tree with _reject_links and _assert_safe_target before any deletion."""
    _assert_safe_target(root, label=label)
    _reject_links(root)
    if not root.exists():
        return []
    if root.is_symlink() or _is_link(root):
        raise ProtectedPathError(f"refusing symlink/junction {label}: {root}")
    regular_files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        cur = Path(dirpath)
        _reject_links(cur)
        _assert_safe_target(cur, label=label)
        for dname in dirnames:
            dpath = cur / dname
            if dpath.is_symlink() or _is_link(dpath):
                raise ProtectedPathError(f"refusing symlink/junction inside {label}: {dpath}")
            _reject_links(dpath)
            _assert_safe_target(dpath, label=label)
        for fname in filenames:
            fpath = cur / fname
            if fpath.is_symlink() or _is_link(fpath):
                raise ProtectedPathError(f"refusing symlink/junction inside {label}: {fpath}")
            _reject_links(fpath)
            _assert_safe_target(fpath, label=label)
            if fpath.is_file():
                regular_files.append(fpath)
    regular_files.sort()
    return regular_files


def _verify_export_receipt(
    export_receipt_path: str | Path | None,
    *,
    target_root: Path | None = None,
    data_root: Path | None = None,
    data_files: list[Path] | None = None,
    install_receipt: dict[str, Any] | None = None,
) -> Path:
    """Verify an on-disk external B17 export receipt and bind it to actual data_dir contents."""
    if export_receipt_path is None:
        raise ExportRequiredError(
            "B17 graceful-exit violation: export_receipt_path is required when preserve_user_data=False"
        )
    receipt_file = _assert_safe_target(export_receipt_path, label="export_receipt_path")
    receipt_dir = receipt_file.parent

    # Blocking #6: refuse export receipt or export directory inside target_dir or data_dir
    # so uninstall can never wipe its own backup.
    for forbidden_label, forbidden_root in (("target_dir", target_root), ("data_dir", data_root)):
        if _is_same_or_inside(receipt_file, forbidden_root):
            raise ProtectedPathError(
                f"B17 export receipt may not reside inside {forbidden_label}: {receipt_file}"
            )
        if _is_same_or_inside(receipt_dir, forbidden_root):
            raise ProtectedPathError(
                f"B17 export directory may not reside inside {forbidden_label}: {receipt_dir}"
            )

    if not receipt_file.is_file():
        raise ExportRequiredError(f"B17 export receipt file not found: {receipt_file}")
    try:
        if receipt_file.stat().st_size > MAX_MEMBER_BYTES:
            raise ExportRequiredError(f"B17 export receipt exceeds maximum size: {receipt_file}")
        raw = receipt_file.read_bytes()
        doc = json.loads(raw.decode("utf-8"))
    except ExportRequiredError:
        raise
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ExportRequiredError(f"B17 export receipt is not valid UTF-8 JSON: {receipt_file}") from exc

    if not isinstance(doc, dict):
        raise ExportRequiredError("B17 export receipt must be a JSON object")
    if doc.get("ok") is False:
        raise ExportRequiredError("B17 export receipt reports ok=False")
    verify_block = doc.get("verify")
    if isinstance(verify_block, dict) and verify_block.get("ok") is not True:
        raise ExportRequiredError("B17 export receipt verify.ok is not True")

    has_verify_ok = isinstance(verify_block, dict) and verify_block.get("ok") is True
    sha_val = doc.get("sha256")
    has_ok_sha = (
        doc.get("ok") is True
        and isinstance(sha_val, str)
        and bool(SHA256_RE.match(sha_val.strip().lower()))
    )
    schema_val = doc.get("schema")
    files_val = doc.get("files")
    has_schema_files = (
        isinstance(schema_val, str)
        and bool(schema_val.strip())
        and isinstance(files_val, (dict, list))
        and len(files_val) > 0
    )
    if not (has_verify_ok or has_ok_sha or has_schema_files):
        raise ExportRequiredError(
            "B17 export receipt missing valid verification structure "
            "(expected verify.ok=True, ok=True+sha256, or schema+files)"
        )

    receipt_dir_resolved = receipt_dir.resolve(strict=False)
    receipt_file_resolved = receipt_file.resolve(strict=False)
    verified_file_digests = 0
    verified_exported_hashes: set[str] = set()

    def _assert_external_export_file(exported_path: Path, desc: str) -> None:
        for forbidden_label, forbidden_root in (("target_dir", target_root), ("data_dir", data_root)):
            if _is_same_or_inside(exported_path, forbidden_root):
                raise ProtectedPathError(
                    f"B17 exported file ({desc}) may not reside inside {forbidden_label}: {exported_path}"
                )

    # Recompute artifact sha256 if sha256 and an artifact path are both present.
    if sha_val is not None:
        if not isinstance(sha_val, str) or not SHA256_RE.match(sha_val.strip().lower()):
            raise ExportRequiredError("B17 export receipt has invalid sha256 digest")
        expected_sha = sha_val.strip().lower()
        for path_key in ("export_path", "archive_path", "bundle_path", "artifact_path", "file_path"):
            ref = doc.get(path_key)
            if ref is not None:
                if not isinstance(ref, str) or not ref.strip():
                    raise ExportRequiredError(f"B17 export receipt has invalid {path_key}")
                ref_path = Path(ref.strip())
                if not ref_path.is_absolute():
                    try:
                        clean_rel = _validate_rel_member(ref.strip().replace("\\", "/"))
                    except UnsafeArchiveError as exc:
                        raise ExportRequiredError(f"B17 export receipt has unsafe {path_key}: {ref!r}") from exc
                    artifact = _ensure_under_root(receipt_dir, clean_rel)
                else:
                    artifact = _assert_safe_target(ref_path, label=path_key)
                    if receipt_dir_resolved not in artifact.parents:
                        raise ExportRequiredError(
                            f"B17 export receipt {path_key}={ref!r} must reside inside receipt directory"
                        )
                _assert_external_export_file(artifact, path_key)
                if artifact.resolve(strict=False) == receipt_file_resolved:
                    raise ExportRequiredError(
                        f"B17 export receipt {path_key} may not reference the receipt itself"
                    )
                if not artifact.is_file() or _sha256_file(artifact) != expected_sha:
                    raise ExportRequiredError(
                        f"B17 export receipt digest mismatch for {path_key}={ref!r}"
                    )
                verified_file_digests += 1
                verified_exported_hashes.add(expected_sha)

    # Recompute per-file digests when 'files' is present; reject unhashed string-only entries.
    if "files" in doc and files_val is not None:
        if isinstance(files_val, dict):
            for rel, digest in files_val.items():
                try:
                    clean_rel = _validate_rel_member(rel)
                except UnsafeArchiveError as exc:
                    raise ExportRequiredError(f"B17 export receipt has unsafe file entry {rel!r}") from exc
                if not isinstance(digest, str) or not SHA256_RE.match(digest.strip().lower()):
                    raise ExportRequiredError(f"B17 export receipt has invalid digest for {rel!r}")
                entry_path = _ensure_under_root(receipt_dir, clean_rel)
                _assert_external_export_file(entry_path, clean_rel)
                if entry_path.resolve(strict=False) == receipt_file_resolved:
                    raise ExportRequiredError(
                        "B17 export receipt 'files' may not reference the receipt itself"
                    )
                expected_hex = digest.strip().lower()
                if not entry_path.is_file() or _sha256_file(entry_path) != expected_hex:
                    raise ExportRequiredError(
                        f"B17 export file missing or SHA-256 mismatch: {clean_rel!r}"
                    )
                verified_file_digests += 1
                verified_exported_hashes.add(expected_hex)
        elif isinstance(files_val, list):
            for item in files_val:
                if isinstance(item, dict):
                    rel = item.get("path") if "path" in item else item.get("name")
                    try:
                        clean_rel = _validate_rel_member(rel)
                    except UnsafeArchiveError as exc:
                        raise ExportRequiredError(f"B17 export receipt has unsafe file entry {rel!r}") from exc
                    item_sha = item.get("sha256")
                    if not isinstance(item_sha, str) or not SHA256_RE.match(item_sha.strip().lower()):
                        raise ExportRequiredError(
                            f"B17 export receipt missing or invalid sha256 digest for {clean_rel!r}"
                        )
                    entry_path = _ensure_under_root(receipt_dir, clean_rel)
                    _assert_external_export_file(entry_path, clean_rel)
                    if entry_path.resolve(strict=False) == receipt_file_resolved:
                        raise ExportRequiredError(
                            "B17 export receipt 'files' may not reference the receipt itself"
                        )
                    expected_hex = item_sha.strip().lower()
                    if not entry_path.is_file() or _sha256_file(entry_path) != expected_hex:
                        raise ExportRequiredError(
                            f"B17 export file missing or SHA-256 mismatch: {clean_rel!r}"
                        )
                    verified_file_digests += 1
                    verified_exported_hashes.add(expected_hex)
                elif isinstance(item, str):
                    raise ExportRequiredError(
                        f"B17 export receipt unhashed string file entry refused: {item!r}"
                    )
                else:
                    raise ExportRequiredError("B17 export receipt 'files' list contains invalid entry")
        else:
            raise ExportRequiredError("B17 export receipt 'files' must be a mapping or list of hashed entries")

    if verified_file_digests < 1:
        raise ExportRequiredError(
            "B17 export receipt must verify at least one on-disk exported file SHA-256 digest"
        )

    # Important #2: bind optional install_id / source_data_dir metadata and require every
    # regular file currently in data_dir to have its exact SHA-256 present in the verified export.
    if "install_id" in doc and doc["install_id"] is not None:
        exp_install_id = doc["install_id"]
        if not isinstance(exp_install_id, str) or not exp_install_id.strip():
            raise ExportRequiredError("B17 export receipt has invalid install_id")
        if install_receipt is not None and install_receipt.get("install_id"):
            if exp_install_id.strip() != str(install_receipt["install_id"]).strip():
                raise ExportRequiredError(
                    "B17 export receipt install_id does not match install_receipt.json"
                )

    if "source_data_dir" in doc and doc["source_data_dir"] is not None:
        raw_src_dir = doc["source_data_dir"]
        if not isinstance(raw_src_dir, str) or not raw_src_dir.strip():
            raise ExportRequiredError("B17 export receipt has invalid source_data_dir")
        try:
            src_dir_resolved = _assert_safe_target(raw_src_dir, label="source_data_dir")
        except ProtectedPathError as exc:
            raise ExportRequiredError(
                f"B17 export receipt has unsafe source_data_dir: {raw_src_dir!r}"
            ) from exc
        expected_data_root = data_root
        if (
            expected_data_root is None
            and install_receipt is not None
            and isinstance(install_receipt.get("data_dir"), str)
            and install_receipt["data_dir"].strip()
        ):
            expected_data_root = Path(install_receipt["data_dir"]).resolve(strict=False)
        if expected_data_root is not None:
            if os.path.normcase(str(src_dir_resolved)) != os.path.normcase(
                str(expected_data_root.resolve(strict=False))
            ):
                raise ExportRequiredError(
                    "B17 export receipt source_data_dir does not match data_dir"
                )

    if data_files is not None:
        for df in data_files:
            if df.is_symlink() or _is_link(df):
                raise ProtectedPathError(f"refusing symlink/junction in data_dir: {df}")
            if not df.is_file():
                continue
            df_sha = _sha256_file(df)
            if df_sha not in verified_exported_hashes:
                rel_label = (
                    df.relative_to(data_root).as_posix()
                    if data_root is not None and _is_same_or_inside(df, data_root)
                    else str(df)
                )
                raise ExportRequiredError(
                    f"B17 export receipt does not cover user data file {rel_label!r} "
                    f"(sha256={df_sha} not found in verified external export)"
                )

    return receipt_file


def _is_under_rel_prefix(rel_posix: str, prefix: str | None) -> bool:
    if not prefix:
        return False
    return rel_posix == prefix or rel_posix.startswith(prefix + "/")


class PortableInstallManager:
    """Non-privileged portable Windows install, integrity verify, surgical repair, and uninstall."""

    def __init__(
        self,
        target_dir: str | Path | None = None,
        *,
        data_dir: str | Path | None = None,
    ):
        self._target_dir: Path | None = (
            _assert_safe_target(target_dir, label="target_dir") if target_dir is not None else None
        )
        self._data_dir: Path | None = (
            _assert_safe_target(data_dir, label="data_dir") if data_dir is not None else None
        )
        self._last_target_dir: Path | None = self._target_dir
        self._last_data_dir: Path | None = self._data_dir

    def _load_receipt(self, target_root: Path) -> dict[str, Any] | None:
        receipt_path = target_root / RECEIPT_NAME
        if receipt_path.is_symlink() or (receipt_path.exists() and _is_link(receipt_path)):
            raise ProtectedPathError(f"refusing symlink receipt: {receipt_path}")
        if not receipt_path.is_file():
            return None
        try:
            doc = json.loads(receipt_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(doc, dict) or not isinstance(doc.get("files"), dict):
            return None
        return doc

    def install_from_archive(
        self,
        archive_path: str | Path,
        manifest_path: str | Path,
        target_dir: str | Path,
        *,
        data_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        """Verify and extract a portable release archive into target_dir with install_receipt.json."""
        arch = _assert_safe_input_file(archive_path, label="archive_path")
        man = _assert_safe_input_file(manifest_path, label="manifest_path")
        target_root = _assert_safe_target(target_dir, label="target_dir")

        data_root: Path | None = None
        if data_dir is not None:
            data_root = _assert_safe_target(data_dir, label="data_dir")
            if data_root == target_root:
                raise ProtectedPathError("data_dir must be distinct from target_dir")

        expected_files, manifest_sha = _load_manifest(man)
        verified_blobs, archive_sha = _read_verified_archive(arch, expected_files)

        target_root.mkdir(parents=True, exist_ok=True)
        _reject_links(target_root)
        if data_root is not None:
            data_root.mkdir(parents=True, exist_ok=True)
            _reject_links(data_root)

        installed_dirs: set[str] = set()
        for rel, blob in sorted(verified_blobs.items()):
            dest = _ensure_under_root(target_root, rel)
            _write_atomic_bytes(dest, blob)
            rel_parent = Path(rel).parent
            while str(rel_parent) not in ("", "."):
                installed_dirs.add(rel_parent.as_posix())
                rel_parent = rel_parent.parent

        install_id = f"inst_{secrets.token_hex(8)}"
        receipt = {
            "schema": RECEIPT_SCHEMA,
            "install_id": install_id,
            "installed_at": time.time(),
            "archive_name": arch.name,
            "archive_sha256": archive_sha,
            "manifest_sha256": manifest_sha,
            "target_dir": str(target_root),
            "data_dir": str(data_root) if data_root is not None else None,
            "files": {rel: expected_files[rel] for rel in sorted(verified_blobs)},
            "directories": sorted(installed_dirs),
        }
        receipt_path = target_root / RECEIPT_NAME
        _write_atomic_bytes(
            receipt_path,
            json.dumps(receipt, indent=2, sort_keys=True).encode("utf-8"),
        )

        self._last_target_dir = target_root
        self._last_data_dir = data_root

        return {
            "ok": True,
            "install_id": install_id,
            "target_dir": str(target_root),
            "data_dir": str(data_root) if data_root is not None else None,
            "receipt_path": str(receipt_path),
            "installed_count": len(verified_blobs),
            "archive_sha256": archive_sha,
            "manifest_sha256": manifest_sha,
            "registry_writes": 0,
            "privileged_ops": 0,
        }

    def verify_install(self, target_dir: str | Path) -> dict[str, Any]:
        """Verify every installed file in target_dir against install_receipt.json."""
        target_root = _assert_safe_target(target_dir, label="target_dir")
        receipt = self._load_receipt(target_root)
        if receipt is None:
            return {
                "ok": False,
                "error": "missing_or_invalid_receipt",
                "missing": [],
                "corrupted": [],
                "extra": [],
                "verified_count": 0,
            }

        expected_files: dict[str, str] = {}
        for rel, digest in receipt["files"].items():
            clean = _validate_rel_member(rel)
            expected_files[clean] = str(digest).lower()

        data_dir_str = receipt.get("data_dir")
        nested_data_prefix = (
            _relative_subdir(target_root, Path(data_dir_str))
            if isinstance(data_dir_str, str) and data_dir_str
            else None
        )

        missing: list[str] = []
        corrupted: list[str] = []
        verified_count = 0

        for rel, expected_sha in sorted(expected_files.items()):
            raw_dest = target_root / rel
            has_link = False
            cur = raw_dest
            while cur != target_root and cur != cur.parent:
                if cur.is_symlink() or (cur.exists() and _is_link(cur)):
                    has_link = True
                    break
                cur = cur.parent
            if has_link:
                corrupted.append(rel)
                continue
            dest = raw_dest.resolve(strict=False)
            if target_root not in dest.parents:
                corrupted.append(rel)
                continue
            if not dest.exists():
                missing.append(rel)
                continue
            if not dest.is_file():
                corrupted.append(rel)
                continue
            if _sha256_file(dest) != expected_sha:
                corrupted.append(rel)
            else:
                verified_count += 1

        extra: list[str] = []
        for dirpath, dirnames, filenames in os.walk(target_root, followlinks=False):
            cur_dir = Path(dirpath)
            # Never descend into nested user data_dir or symlinks/junctions.
            kept_dirs: list[str] = []
            for dname in dirnames:
                dpath = cur_dir / dname
                rel_d = dpath.relative_to(target_root).as_posix()
                if _is_under_rel_prefix(rel_d, nested_data_prefix):
                    continue
                if dpath.is_symlink() or _is_link(dpath):
                    extra.append(rel_d)
                    continue
                kept_dirs.append(dname)
            dirnames[:] = kept_dirs

            for fname in filenames:
                fpath = cur_dir / fname
                rel_f = fpath.relative_to(target_root).as_posix()
                if rel_f == RECEIPT_NAME:
                    continue
                if _is_under_rel_prefix(rel_f, nested_data_prefix):
                    continue
                if rel_f not in expected_files:
                    extra.append(rel_f)

        extra.sort()
        ok = (
            len(missing) == 0
            and len(corrupted) == 0
            and len(extra) == 0
            and verified_count == len(expected_files)
        )
        return {
            "ok": ok,
            "missing": missing,
            "corrupted": corrupted,
            "extra": extra,
            "verified_count": verified_count,
        }

    def repair_install(
        self,
        archive_path: str | Path,
        manifest_path: str | Path,
        target_dir: str | Path,
    ) -> dict[str, Any]:
        """Restore ONLY missing or corrupted installed files from verified archive; preserve data_dir."""
        arch = _assert_safe_input_file(archive_path, label="archive_path")
        man = _assert_safe_input_file(manifest_path, label="manifest_path")
        target_root = _assert_safe_target(target_dir, label="target_dir")

        expected_files, manifest_sha = _load_manifest(man)
        verified_blobs, archive_sha = _read_verified_archive(arch, expected_files)

        receipt = self._load_receipt(target_root)
        preserved_data_dir = receipt.get("data_dir") if receipt else (
            str(self._last_data_dir) if self._last_data_dir is not None else None
        )

        target_root.mkdir(parents=True, exist_ok=True)
        _reject_links(target_root)

        repaired_files: list[str] = []
        untouched_files: list[str] = []
        installed_dirs: set[str] = set()

        for rel, expected_sha in sorted(expected_files.items()):
            dest = _ensure_under_root(target_root, rel)
            rel_parent = Path(rel).parent
            while str(rel_parent) not in ("", "."):
                installed_dirs.add(rel_parent.as_posix())
                rel_parent = rel_parent.parent

            healthy = (
                dest.exists()
                and dest.is_file()
                and not dest.is_symlink()
                and not _is_link(dest)
                and _sha256_file(dest) == expected_sha
            )
            if healthy:
                untouched_files.append(rel)
            else:
                _write_atomic_bytes(dest, verified_blobs[rel])
                repaired_files.append(rel)

        # Ensure receipt exists and matches repaired installation without touching user data_dir.
        receipt_needs_write = (
            receipt is None
            or receipt.get("files") != expected_files
            or receipt.get("manifest_sha256") != manifest_sha
        )
        if receipt_needs_write:
            preserved_install_id = (
                str(receipt["install_id"])
                if receipt and isinstance(receipt.get("install_id"), str) and receipt["install_id"].strip()
                else f"inst_{secrets.token_hex(8)}"
            )
            new_receipt = {
                "schema": RECEIPT_SCHEMA,
                "install_id": preserved_install_id,
                "installed_at": receipt.get("installed_at", time.time()) if receipt else time.time(),
                "repaired_at": time.time(),
                "archive_name": arch.name,
                "archive_sha256": archive_sha,
                "manifest_sha256": manifest_sha,
                "target_dir": str(target_root),
                "data_dir": preserved_data_dir,
                "files": {rel: expected_files[rel] for rel in sorted(expected_files)},
                "directories": sorted(installed_dirs),
            }
            _write_atomic_bytes(
                target_root / RECEIPT_NAME,
                json.dumps(new_receipt, indent=2, sort_keys=True).encode("utf-8"),
            )

        verification = self.verify_install(target_root)
        if verification["missing"] or verification["corrupted"]:
            raise IntegrityError(
                f"post-repair verification failed: missing={verification['missing']}, "
                f"corrupted={verification['corrupted']}"
            )

        return {
            "ok": verification["ok"],
            "repaired_files": repaired_files,
            "untouched_files": untouched_files,
            "repaired_count": len(repaired_files),
            "verified_count": verification["verified_count"],
            "verification": verification,
            "data_dir_preserved": preserved_data_dir,
        }

    def uninstall(
        self,
        target_dir: str | Path,
        *,
        preserve_user_data: bool = True,
        export_verified: bool = False,
        export_receipt_path: str | Path | None = None,
    ) -> dict[str, Any]:
        """Cleanly remove every installed file recorded in install_receipt.json (B17 safe)."""
        target_root = _assert_safe_target(target_dir, label="target_dir")
        if not preserve_user_data and not export_verified:
            raise ExportRequiredError(
                "B17 graceful-exit violation: refusing to remove user data without export_verified=True"
            )

        receipt = self._load_receipt(target_root)
        if receipt is None:
            raise IntegrityError(f"cannot uninstall: missing or invalid {RECEIPT_NAME} in {target_root}")

        expected_files = sorted(_validate_rel_member(rel) for rel in receipt["files"])
        data_dir_str = receipt.get("data_dir")
        data_root: Path | None = None
        if isinstance(data_dir_str, str) and data_dir_str.strip():
            data_root = _assert_safe_target(data_dir_str, label="data_dir")
        nested_data_prefix = _relative_subdir(target_root, data_root)

        if not preserve_user_data and data_root is not None:
            # Fail-closed BEFORE deleting anything: never delete an arbitrary data_dir outside target_dir.
            if target_root not in data_root.parents or nested_data_prefix is None:
                raise ProtectedPathError(
                    f"refusing to delete data_dir outside target_dir: {data_root} is not strictly inside {target_root}"
                )
            _ensure_under_root(target_root, nested_data_prefix)

        # Important #1: Pre-flight recursive link & safety scan of BOTH target_dir and data_dir
        # BEFORE unlinking or removing ANY file (including app files and install_receipt.json).
        _preflight_scan_tree(target_root, label="target_dir")
        data_dir_regular_files = (
            _preflight_scan_tree(data_root, label="data_dir")
            if (data_root is not None and data_root.exists())
            else []
        )

        # Validate every target path & candidate directory before touching disk.
        planned_file_targets: list[tuple[str, Path]] = []
        candidate_dirs: set[Path] = set()
        for rel in expected_files:
            dest = _ensure_under_root(target_root, rel)
            if dest.exists() and (dest.is_symlink() or _is_link(dest)):
                raise ProtectedPathError(f"refusing to unlink symlink/junction: {dest}")
            planned_file_targets.append((rel, dest))
            cur = dest.parent
            while cur != target_root and target_root in cur.parents:
                candidate_dirs.add(cur)
                cur = cur.parent

        for drel in receipt.get("directories", []):
            if isinstance(drel, str) and drel:
                dpath = _ensure_under_root(target_root, _validate_rel_member(drel))
                candidate_dirs.add(dpath)

        receipt_path = target_root / RECEIPT_NAME
        _reject_links(receipt_path)

        # Blocking #6 & Important #2: Verify external B17 export receipt and bind to actual
        # data_dir contents BEFORE deleting a single file.
        verified_export_receipt: Path | None = None
        if not preserve_user_data:
            verified_export_receipt = _verify_export_receipt(
                export_receipt_path,
                target_root=target_root,
                data_root=data_root,
                data_files=data_dir_regular_files,
                install_receipt=receipt,
            )

        removed_files: list[str] = []
        for rel, dest in planned_file_targets:
            if dest.exists():
                if dest.is_symlink() or _is_link(dest):
                    raise ProtectedPathError(f"refusing to unlink symlink/junction: {dest}")
                if dest.is_file():
                    dest.unlink()
                    removed_files.append(rel)

        if receipt_path.exists():
            receipt_path.unlink()

        # Remove installed directories deepest-first only when empty and outside preserved data_dir.
        removed_dirs: list[str] = []
        for dpath in sorted(candidate_dirs, key=lambda p: len(p.parts), reverse=True):
            rel_d = dpath.relative_to(target_root).as_posix()
            if preserve_user_data and _is_under_rel_prefix(rel_d, nested_data_prefix):
                continue
            if dpath.exists() and dpath.is_dir() and not dpath.is_symlink() and not _is_link(dpath):
                try:
                    dpath.rmdir()
                    removed_dirs.append(rel_d)
                except OSError:
                    # Directory still has non-installed / user files; leave untouched.
                    pass

        user_data_removed = False
        if not preserve_user_data and data_root is not None and data_root.exists():
            # Safely remove files inside data_dir without following symlinks/junctions.
            for dirpath, dirnames, filenames in os.walk(data_root, topdown=False, followlinks=False):
                cur = Path(dirpath)
                _reject_links(cur)
                for fname in filenames:
                    fpath = cur / fname
                    if fpath.is_symlink() or _is_link(fpath):
                        raise ProtectedPathError(f"refusing symlink in data_dir: {fpath}")
                    fpath.unlink()
                for dname in dirnames:
                    dpath = cur / dname
                    if dpath.is_symlink() or _is_link(dpath):
                        raise ProtectedPathError(f"refusing symlink dir in data_dir: {dpath}")
                    dpath.rmdir()
            data_root.rmdir()
            user_data_removed = True

        # Remove target_root itself only if completely empty.
        target_removed = False
        if target_root.exists() and target_root.is_dir():
            try:
                target_root.rmdir()
                target_removed = True
            except OSError:
                target_removed = False

        # Verify zero orphan installed files remain.
        orphans = [rel for rel in expected_files if (target_root / rel).exists()]
        if receipt_path.exists():
            orphans.append(RECEIPT_NAME)

        return {
            "ok": len(orphans) == 0,
            "removed_files": removed_files,
            "removed_count": len(removed_files),
            "removed_dirs": removed_dirs,
            "orphans": orphans,
            "user_data_preserved": preserve_user_data,
            "user_data_removed": user_data_removed,
            "export_receipt_path": str(verified_export_receipt) if verified_export_receipt is not None else None,
            "data_dir": str(data_root) if data_root is not None else None,
            "target_dir_removed": target_removed,
            "registry_writes": 0,
            "privileged_ops": 0,
        }

    def get_install_status(self, target_dir: str | Path | None = None) -> dict[str, Any]:
        """Read-only install status summary for ``GET /api/v4/ops/install-status``."""
        target = target_dir if target_dir is not None else (self._target_dir or self._last_target_dir)
        if target is None:
            return {
                "ok": True,
                "installed": False,
                "verified": False,
                "target_dir": None,
                "data_dir": str(self._data_dir) if self._data_dir is not None else None,
                "file_count": 0,
                "portable": True,
                "registry_writes": 0,
                "privileged_ops": 0,
            }

        target_root = _assert_safe_target(target, label="target_dir")
        receipt = self._load_receipt(target_root)
        if receipt is None:
            return {
                "ok": True,
                "installed": False,
                "verified": False,
                "target_dir": str(target_root),
                "data_dir": str(self._data_dir) if self._data_dir is not None else None,
                "file_count": 0,
                "portable": True,
                "registry_writes": 0,
                "privileged_ops": 0,
            }

        verification = self.verify_install(target_root)
        return {
            "ok": True,
            "installed": True,
            "verified": verification["ok"],
            "target_dir": str(target_root),
            "data_dir": receipt.get("data_dir"),
            "installed_at": receipt.get("installed_at"),
            "archive_name": receipt.get("archive_name"),
            "archive_sha256": receipt.get("archive_sha256"),
            "manifest_sha256": receipt.get("manifest_sha256"),
            "file_count": len(receipt.get("files", {})),
            "verification": verification,
            "portable": True,
            "registry_writes": 0,
            "privileged_ops": 0,
        }


__all__ = [
    "DATA_CLASS_MAX",
    "ExportGuardError",
    "ExportRequiredError",
    "HANDSFREE_LEVEL",
    "IntegrityError",
    "MAX_ARCHIVE_BYTES",
    "MAX_MEMBER_BYTES",
    "MAX_MEMBER_COUNT",
    "PROTECTED_ROOT_PATTERNS",
    "PortableInstallManager",
    "ProtectedPathError",
    "RECEIPT_NAME",
    "RECEIPT_SCHEMA",
    "UnsafeArchiveError",
    "WindowsOpsError",
    "is_protected_path",
]

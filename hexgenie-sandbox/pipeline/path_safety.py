"""Path validation for Ability Factory inputs and outputs.

Rejects parent-directory traversal, unsafe drive/backslash forms, query or
fragment suffixes, and symlink escapes outside an allowed root.
"""

from __future__ import annotations

import re
from pathlib import Path

ASSET_URL_RE = re.compile(r"^/assets/[A-Za-z0-9/_-]+\.[A-Za-z0-9]+$")
DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")


class PathSafetyError(ValueError):
    """Raised when a path fails the factory safety policy."""


def _require_text(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PathSafetyError("path must be a non-empty string")
    if value != value.strip():
        raise PathSafetyError("path has surrounding whitespace")
    return value


def reject_unsafe_text(value: str, *, allow_backslash: bool = False) -> str:
    text = _require_text(value)
    posix = text.replace("\\", "/")
    if ".." in Path(posix).parts or ".." in posix.split("/"):
        raise PathSafetyError(f"path traversal rejected: {value}")
    if DRIVE_PREFIX_RE.match(text) or text.startswith("//") or text.startswith("\\\\"):
        raise PathSafetyError(f"drive or UNC prefix rejected: {value}")
    if not allow_backslash and "\\" in text:
        raise PathSafetyError(f"backslash rejected: {value}")
    if "?" in text or "#" in text or "\x00" in text:
        raise PathSafetyError(f"query, fragment, or NUL rejected: {value}")
    return text


def validate_asset_url(url: str) -> str:
    text = reject_unsafe_text(url, allow_backslash=False)
    if not text.startswith("/assets/"):
        raise PathSafetyError(f"asset path must begin with /assets/: {url}")
    if "//" in text or not ASSET_URL_RE.fullmatch(text):
        raise PathSafetyError(f"asset path failed allow-list: {url}")
    return text


def is_within(path: Path, root: Path) -> bool:
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (ValueError, OSError):
        return False


def resolve_under_root(root: Path, candidate: Path | str, *, must_exist: bool = False) -> Path:
    root_resolved = Path(root).resolve()
    raw = Path(candidate)
    if ".." in raw.parts:
        raise PathSafetyError(f"path traversal rejected: {candidate}")
    if raw.is_absolute():
        resolved = raw.resolve()
    else:
        reject_unsafe_text(str(candidate).replace("\\", "/"), allow_backslash=True)
        resolved = (root_resolved / raw).resolve()
    if not is_within(resolved, root_resolved):
        raise PathSafetyError(f"symlink or path escape rejected: {candidate}")
    if must_exist and not resolved.exists():
        raise PathSafetyError(f"path does not exist: {resolved}")
    return resolved


def asset_url_to_fs(sandbox_root: Path, url: str) -> Path:
    safe = validate_asset_url(url)
    relative = safe[len("/assets/") :]
    assets_root = resolve_under_root(sandbox_root, "assets")
    folder, _, name = relative.partition("/")
    if not name:
        raise PathSafetyError("missing asset folder")
    return resolve_under_root(resolve_under_root(assets_root, folder), name)


def local_path(value: str) -> Path:
    """Allow native local absolute paths, never UNC, ADS or drive-relative paths."""
    text = _require_text(value)
    path = Path(text)
    if (text.replace("\\", "/").startswith("//") or ".." in text
            or any(c in text for c in "?#\x00") or ":" in text[len(path.drive):]
            or (not path.is_absolute() and (path.anchor or "\\" in text))):
        raise PathSafetyError(f"unsafe local path: {text}")
    return path


def reject_cli_path(value: str, root: Path, *, must_exist: bool = False) -> Path:
    candidate = local_path(value)
    if not candidate.is_absolute():
        candidate = Path(root).resolve() / candidate
    resolved = resolve_under_root(root, candidate, must_exist=must_exist)
    if resolved != candidate:
        raise PathSafetyError(f"linked CLI path rejected: {value}")
    return resolved


def safe_write_path(root: Path, relative: str) -> Path:
    reject_unsafe_text(str(relative))
    return resolve_under_root(root, relative)


def ensure_parent_dir(path: Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)

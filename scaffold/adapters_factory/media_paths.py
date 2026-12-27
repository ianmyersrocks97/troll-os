"""Path checks for jobs that run without CAD libraries.

Keep these in sync with the separately pinned Debian media_3d adapter.
"""
from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path


_WINGET_FFMPEG_BIN = (
    Path.home()
    / "AppData"
    / "Local"
    / "Microsoft"
    / "WinGet"
    / "Packages"
    / "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
    / "ffmpeg-9.0-full_build"
    / "bin"
)

def find_ffmpeg_binary(name: str = "ffmpeg") -> Path:
    """Locate external ffmpeg or ffprobe executable without shell execution."""
    if name not in {"ffmpeg", "ffprobe"}:
        raise ValueError(f"unsupported binary name: {name}")
    found = shutil.which(name)
    if found:
        return Path(found)
    candidate = _WINGET_FFMPEG_BIN / f"{name}.exe"
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(f"{name} executable not found on PATH or {_WINGET_FFMPEG_BIN}")


class UnsafeMediaPathError(ValueError):
    """Raised when a media path escapes workspace_root or contains traversal tokens."""


def sha256_file(path: str | os.PathLike[str]) -> str:
    """Stream-compute SHA-256 hex digest of a local file without mutating it."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def validate_workspace_root(workspace_root: str | os.PathLike[str]) -> Path:
    """Validate and resolve a confined workspace root directory."""
    if workspace_root is None:
        raise UnsafeMediaPathError("workspace_root is required")
    raw = os.fspath(workspace_root)
    if not raw or "\x00" in raw:
        raise UnsafeMediaPathError("invalid workspace_root")
    root = Path(raw).resolve(strict=True)
    if not root.is_dir():
        raise UnsafeMediaPathError(f"workspace_root is not a directory: {root}")
    return root


def confine_path(
    path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    must_exist: bool = False,
    allow_dir: bool = False,
) -> Path:
    """Resolve a path and enforce strict confinement inside workspace_root."""
    root = validate_workspace_root(workspace_root)
    if path is None:
        raise UnsafeMediaPathError("path is required")
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        raise UnsafeMediaPathError("empty or NUL-containing path")
    tail = raw[2:] if len(raw) >= 2 and raw[0].isalpha() and raw[1] == ":" else raw
    if ":" in tail:
        raise UnsafeMediaPathError(f"alternate data stream or colon path rejected: {raw}")
    raw_path = Path(raw)
    if ".." in raw_path.parts:
        raise UnsafeMediaPathError(f"path traversal rejected: {raw}")

    candidate = raw_path if raw_path.is_absolute() else (root / raw_path)
    if must_exist:
        try:
            resolved = candidate.resolve(strict=True)
        except OSError as exc:
            raise UnsafeMediaPathError(f"missing or unreadable path: {raw}") from exc
        if not allow_dir and not resolved.is_file():
            raise UnsafeMediaPathError(f"expected regular file: {raw}")
    else:
        resolved = candidate.resolve(strict=False)
        # Ensure no existing parent symlink escapes root
        probe = resolved
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        if probe.exists():
            real_probe = probe.resolve(strict=True)
            if not real_probe.is_relative_to(root):
                raise UnsafeMediaPathError(f"parent symlink escapes workspace_root: {raw}")

    if not resolved.is_relative_to(root):
        raise UnsafeMediaPathError(f"path escapes workspace_root ({root}): {raw}")
    return resolved

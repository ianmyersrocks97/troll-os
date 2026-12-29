"""Stage 6: multi-profile privacy, declarative community covers (M61), offline planning.

Everything is local-only: stdlib SQLite/JSON, zero network, zero paid spend.
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path


class UnsafePathError(ValueError):
    """Raised when a path escapes confinement (.., UNC, ADS ':', symlink/junction)."""


def _is_link(p: Path) -> bool:
    try:
        if p.is_symlink():
            return True
        # Windows junctions/mount points are reparse points (Path.is_junction needs 3.12).
        return bool(getattr(os.lstat(p), "st_file_attributes", 0) & 0x400)
    except OSError:
        return True


def check_path_text(raw) -> str:
    """Reject traversal, UNC and NTFS alternate-data-stream syntax in a raw path string."""
    s = os.fspath(raw)
    if not isinstance(s, str) or not s or "\x00" in s:
        raise UnsafePathError("empty or invalid path")
    norm = s.replace("\\", "/")
    if norm.startswith("//"):
        raise UnsafePathError(f"UNC path refused: {s!r}")
    if ".." in norm.split("/"):
        raise UnsafePathError(f"path traversal refused: {s!r}")
    # A drive letter 'C:' is allowed only as the first two chars; any other ':' is an ADS.
    body = norm[2:] if len(norm) >= 2 and norm[1] == ":" and norm[0].isalpha() else norm
    if ":" in body:
        raise UnsafePathError(f"alternate data stream refused: {s!r}")
    return s


def confine(state_dir, name: str) -> Path:
    """Return <state_dir>/<name>, created dir, refusing any unsafe component."""
    base = Path(check_path_text(state_dir))
    check_path_text(name)
    if Path(name).is_absolute() or "/" in name.replace("\\", "/"):
        raise UnsafePathError(f"file name must be a bare name: {name!r}")
    for p in [base, *base.parents]:
        if p.exists() and _is_link(p):
            raise UnsafePathError(f"symlink/junction refused: {p}")
    base.mkdir(parents=True, exist_ok=True)
    target = base / name
    if target.exists() and _is_link(target):
        raise UnsafePathError(f"symlink/junction refused: {target}")
    if not target.resolve().is_relative_to(base.resolve()):
        raise UnsafePathError(f"escapes state dir: {target}")
    return target


def save_new(path: Path, data: bytes) -> None:
    """A key file is on the drive, whole, before any stored data may depend on it. A power cut leaves it complete or absent,
    never empty: an empty one locks everything it protects for good. FileExistsError if another process was first."""
    tmp = path.with_name(f"{secrets.token_hex(8)}.{path.name}")   # keeps the ending, so exports leave it out like the key itself
    try:
        with open(tmp, "xb") as fh:
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        (os.rename if os.name == "nt" else os.link)(tmp, path)   # both refuse to replace a file that is already there
    finally:
        tmp.unlink(missing_ok=True)
    if os.name != "nt":
        folder = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)


def check_actor(actor: str) -> None:
    """Charter M3: only the user may change identity, boundaries or covers."""
    if actor != "user":
        raise PermissionError(f"actor {actor!r} may not perform this action (M3: user only)")


from .profiles import ProfileManager  # noqa: E402
from .covers import CoverStore, validate_cover_spec, private_leak_check  # noqa: E402
from .planning import (  # noqa: E402
    MealPlanner,
    MomResourceCatalog,
    DailyPlanner,
    ProjectPlanner,
)

__all__ = [
    "UnsafePathError", "confine", "check_path_text", "check_actor",
    "ProfileManager", "CoverStore", "validate_cover_spec", "private_leak_check",
    "MealPlanner", "MomResourceCatalog", "DailyPlanner", "ProjectPlanner",
]

"""Contract for code attached to a master HIVE catalog row.

Production and independent checks call the same operation. Examples run only
in an explicit verification session. A real result for a narrower operation
can never promote a complete master capability to PASS.
"""
from __future__ import annotations

import re
import stat
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Callable

from . import catalog_files

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


class Blocked(RuntimeError):
    """A missing grant, engine, device or data source. Supply an owner-safe explanation."""


class RecoveryRequired(Blocked):
    """An owned resource still needs recovery, including after cancellation."""


def confined(root: Path, relative: str, *, must_exist: bool = True) -> Path:
    """Resolve a file below a job root, rejecting links, streams and drive-qualified names."""
    if (not isinstance(relative, str) or not 0 < len(relative) <= 360
            or re.search(r'[:\\\x00-\x1f<>|"*?]', relative)):
        raise ValueError("Use a relative file name within this job.")
    parts = relative.split("/")
    base = Path(root).resolve(strict=True)
    if not base.is_dir() or len(parts) > 12:
        raise ValueError("Invalid job folder.")
    path = base
    for part in parts:
        if not part or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved():
            raise ValueError("Invalid path component.")
        path /= part
        try:
            info = path.lstat()
        except FileNotFoundError:
            if must_exist:
                raise
            continue
        if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or stat.S_ISREG(info.st_mode) and info.st_nlink > 1):
            raise ValueError("Linked files cannot be used in jobs.")
    if not path.resolve(strict=must_exist).is_relative_to(base):
        raise ValueError("Outside job folder.")
    if must_exist and not path.is_file():
        raise ValueError("Choose a regular file.")
    return path


@dataclass(frozen=True)
class Tool:
    number: int
    run: Callable[[dict, Path], dict]
    example: Callable[[Path], dict]
    verify: Callable[[dict, dict, Path], bool]
    scope: str = field(default="full", kw_only=True)
    limits: str = field(default="", kw_only=True)
    aliases: tuple[str, ...] = field(default=(), kw_only=True)

    def __post_init__(self):
        if type(self.number) is not int or not 1 <= self.number <= catalog_files.size():
            raise ValueError("A tool needs a master capability number.")
        if self.scope not in {"full", "bounded"} or self.scope == "bounded" and not self.limits.strip():
            raise ValueError("Declare the actual limits of a bounded operation.")
        if not all(callable(fn) for fn in (self.run, self.example, self.verify)):
            raise ValueError("A live operation, isolated input and result check are required.")

    @property
    def id(self):
        return f"HIVE-{self.number:03d}"

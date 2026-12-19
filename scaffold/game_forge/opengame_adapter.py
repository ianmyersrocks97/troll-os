"""Read-only discovery adapter for local OpenGame (Apache-2.0, pinned commit 7fb78d3).

Never executes untrusted scripts, never invokes subprocesses through a shell, and
makes zero network requests. Gracefully reports unavailable when absent.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

OPENGAME_ROOT = Path(r"D:\External Tools\OpenGame")
OPENGAME_LICENSE = "Apache-2.0"
OPENGAME_PINNED_COMMIT = "7fb78d3"

_MAX_PACKAGE_JSON_BYTES = 262_144


def _is_safe_regular_file(path: Path) -> bool:
    try:
        return path.is_file() and not path.is_symlink()
    except OSError:
        return False


def _read_package_metadata(package_json: Path) -> tuple[str | None, str | None, str | None]:
    if not _is_safe_regular_file(package_json):
        return (None, None, None)
    try:
        if package_json.stat().st_size > _MAX_PACKAGE_JSON_BYTES:
            return (None, None, None)
        data = json.loads(package_json.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return (None, None, None)
    if not isinstance(data, dict):
        return (None, None, None)
    name = data.get("name") if isinstance(data.get("name"), str) else None
    version = data.get("version") if isinstance(data.get("version"), str) else None
    description = data.get("description") if isinstance(data.get("description"), str) else None
    return (name, version, description)


def _list_packages(packages_dir: Path) -> list[str]:
    try:
        if not packages_dir.is_dir() or packages_dir.is_symlink():
            return []
        entries = [
            entry.name
            for entry in packages_dir.iterdir()
            if entry.is_dir() and not entry.is_symlink()
        ]
    except OSError:
        return []
    return sorted(entries)


class OpenGameAdapter:
    """Read-only filesystem discovery adapter for a local OpenGame checkout."""

    def __init__(self, root: str | os.PathLike[str] | None = None) -> None:
        self.root = Path(root) if root is not None else OPENGAME_ROOT

    def inspect_installation(self) -> dict[str, Any]:
        """Inspect local OpenGame metadata without executing code or accessing the network."""
        try:
            exists = self.root.exists() and self.root.is_dir()
        except OSError:
            exists = False

        if not exists:
            return {
                "available": False,
                "root": str(self.root),
                "license": OPENGAME_LICENSE,
                "license_file_present": False,
                "pinned_commit": OPENGAME_PINNED_COMMIT,
                "package_name": None,
                "package_version": None,
                "package_description": None,
                "packages": [],
                "package_count": 0,
                "network_calls": 0,
                "subprocess_shell": False,
            }

        package_name, package_version, package_description = _read_package_metadata(
            self.root / "package.json"
        )
        packages = _list_packages(self.root / "packages")
        license_present = _is_safe_regular_file(self.root / "LICENSE")

        return {
            "available": True,
            "root": str(self.root),
            "license": OPENGAME_LICENSE,
            "license_file_present": license_present,
            "pinned_commit": OPENGAME_PINNED_COMMIT,
            "package_name": package_name,
            "package_version": package_version,
            "package_description": package_description,
            "packages": packages,
            "package_count": len(packages),
            "network_calls": 0,
            "subprocess_shell": False,
        }

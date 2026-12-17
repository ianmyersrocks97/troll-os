"""Canonical HIVE source-root resolver.

Reads HIVE_REPO_ROOT from the environment (defaulting to D:/Repos/hive-ai on
Windows and /mnt/d/Repos/hive-ai on POSIX) and derives the source tree paths
used across scaffold/, ops/ and tools/. Stdlib-only; zero side effects on import.
"""
from __future__ import annotations

import os
from pathlib import Path


def resolve_hive_root(env=None, os_name=None) -> Path:
    """Resolve the HIVE repo root.

    Reads HIVE_REPO_ROOT from env (or os.environ) if non-empty; otherwise
    defaults to D:/Repos/hive-ai when (os_name or os.name) == "nt" and to
    /mnt/d/Repos/hive-ai on POSIX.
    """
    env = env if env is not None else os.environ
    root = env.get("HIVE_REPO_ROOT", "").strip()
    if root:
        return Path(root)
    if (os_name or os.name) == "nt":
        return Path("D:/Repos/hive-ai")
    return Path("/mnt/d/Repos/hive-ai")


def resolve_executor_src(env=None, os_name=None) -> Path:
    """Resolve the executor source path.

    Reads HIVE_EXECUTOR_SRC from env (or os.environ) if set; otherwise defaults
    to <HIVE_ROOT>/scripts/project_run.py.
    """
    env = env if env is not None else os.environ
    src = env.get("HIVE_EXECUTOR_SRC", "").strip()
    if src:
        return Path(src)
    return resolve_hive_root(env=env, os_name=os_name) / "scripts" / "project_run.py"


HIVE_ROOT = resolve_hive_root()
HIVE_SRC = HIVE_ROOT / "src"
HIVE_PKG = HIVE_SRC / "hive"
HIVE_EXECUTOR_SRC = resolve_executor_src()

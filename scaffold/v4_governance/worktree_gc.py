"""Read-only Disk Floor (D23) and Stale Git Worktree / Temp GC Inspector.

Charter invariants:
- HANDSFREE_LEVEL = "H0" (read-only reporting; NEVER deletes anything automatically).
- DATA_CLASS_MAX = "P0" (local filesystem stats only; zero network).
- Enforces D23's 50 GiB free-space floor on C: and a configurable floor on D:.
- Any cleanup execution requires an explicit user T2-approved candidate list; protected
  active worktrees (hx-all-join-1229, hx-hive-service, current checkout, dirty trees) are
  always excluded.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

DEFAULT_C_FLOOR_GIB = 50.0
DEFAULT_D_FLOOR_GIB = 50.0
GIB = 1024 ** 3

PROTECTED_WORKTREE_NAMES = frozenset({
    "hx-all-join-1229",
    "hx-hive-service",
    "hexGenieOS",
    "hive-ai",
})


def drive_space(root: str | Path, *, floor_gib: float = 50.0) -> dict[str, Any]:
    """Return free/total GiB and whether the drive meets the required floor."""
    p = Path(root)
    if not p.exists():
        return {"root": str(root), "exists": False, "free_gib": 0.0, "total_gib": 0.0, "floor_gib": floor_gib, "below_floor": True}
    usage = shutil.disk_usage(p)
    free_gib = round(usage.free / GIB, 2)
    total_gib = round(usage.total / GIB, 2)
    used_gib = round(usage.used / GIB, 2)
    deficit = round(max(0.0, floor_gib - free_gib), 2)
    return {
        "root": str(root),
        "exists": True,
        "free_gib": free_gib,
        "used_gib": used_gib,
        "total_gib": total_gib,
        "floor_gib": float(floor_gib),
        "below_floor": free_gib < floor_gib,
        "deficit_gib": deficit,
    }


def _parse_worktree_porcelain(raw: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            if cur:
                entries.append(cur)
                cur = {}
            continue
        key, _, val = line.partition(" ")
        if key in ("bare", "detached", "locked", "prunable"):
            cur[key] = val or True
        else:
            cur[key] = val
    if cur:
        entries.append(cur)
    return entries


def _is_clean_worktree(path: Path) -> bool | None:
    if not path.is_dir():
        return None
    try:
        env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
        res = subprocess.run(
            ["git", "-C", str(path), "status", "--porcelain", "--untracked-files=normal"],
            capture_output=True, text=True, timeout=3, check=False, env=env,
        )
        if res.returncode != 0:
            return None
        return not bool(res.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return None


def scan_worktrees(repo_root: Path, *, max_age_days: float = 3.0) -> dict[str, Any]:
    """Inspect all git worktrees attached to repo_root without modifying any of them."""
    try:
        res = subprocess.run(
            ["git", "-C", str(repo_root), "worktree", "list", "--porcelain"],
            capture_output=True, text=True, timeout=10, check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc), "total": 0, "candidates": [], "protected": []}

    now = time.time()
    raw_entries = _parse_worktree_porcelain(res.stdout)
    resolved_self = repo_root.resolve()
    candidates: list[dict[str, Any]] = []
    protected: list[str] = []

    from concurrent.futures import ThreadPoolExecutor

    stale_to_check: list[tuple[dict[str, Any], float]] = []
    for idx, entry in enumerate(raw_entries):
        wt_str = entry.get("worktree", "")
        if not wt_str:
            continue
        wt_path = Path(wt_str)
        name = wt_path.name
        is_primary = idx == 0
        if is_primary or name in PROTECTED_WORKTREE_NAMES or wt_path.resolve() == resolved_self:
            protected.append(wt_str)
            continue
        if entry.get("locked"):
            protected.append(wt_str)
            continue
        exists = wt_path.is_dir()
        if not exists or entry.get("prunable"):
            candidates.append({
                "path": wt_str,
                "branch": entry.get("branch", "(detached)"),
                "reason": "missing_or_prunable",
                "clean": True,
                "age_days": None,
                "requires_t2": True,
            })
            continue
        try:
            age_days = round((now - wt_path.stat().st_mtime) / 86400.0, 1)
        except OSError:
            age_days = 0.0
        if age_days >= max_age_days:
            stale_to_check.append((entry, age_days))

    if stale_to_check:
        with ThreadPoolExecutor(max_workers=6) as pool:
            checks = list(pool.map(lambda item: _is_clean_worktree(Path(item[0]["worktree"])), stale_to_check))
        for (entry, age_days), clean in zip(stale_to_check, checks):
            if clean is True:
                candidates.append({
                    "path": entry["worktree"],
                    "branch": entry.get("branch", "(detached)"),
                    "reason": f"clean_stale_{age_days}d",
                    "clean": True,
                    "age_days": age_days,
                    "requires_t2": True,
                })

    return {
        "ok": True,
        "total": len(raw_entries),
        "protected_count": len(protected),
        "candidate_count": len(candidates),
        "candidates": candidates,
    }


def scan_stale_temp_dirs(temp_root: Path | None = None, *, min_age_hours: float = 12.0, max_files_per_dir: int = 2000) -> dict[str, Any]:
    """Read-only scan of stale agent/test temp directories (pytest/playwright/hx-*)."""
    root = temp_root or Path(os.environ.get("TEMP") or os.environ.get("TMP") or "/tmp")
    if not root.is_dir():
        return {"root": str(root), "candidates": [], "reclaimable_mib": 0.0}
    prefixes = ("pytest-of-", "hx-smooth-bench-", "hx-genie-", "playwright-", "tmp-hx-")
    cutoff = time.time() - min_age_hours * 3600.0
    found: list[dict[str, Any]] = []
    total_bytes = 0
    for child in root.iterdir():
        if not child.is_dir() or not child.name.startswith(prefixes):
            continue
        try:
            st = child.stat()
            if st.st_mtime > cutoff:
                continue
            size = 0
            counted = 0
            truncated = False
            for dirpath, _dirnames, filenames in os.walk(child):
                for fn in filenames:
                    counted += 1
                    if counted > max_files_per_dir:
                        truncated = True
                        break
                    try:
                        size += os.lstat(os.path.join(dirpath, fn)).st_size
                    except OSError:
                        pass
                if truncated:
                    break
            total_bytes += size
            found.append({"path": str(child), "mib": round(size / (1024 ** 2), 2), "truncated": truncated, "requires_t2": True})
        except OSError:
            continue
    return {
        "root": str(root),
        "candidate_count": len(found),
        "reclaimable_mib": round(total_bytes / (1024 ** 2), 2),
        "candidates": found[:40],
    }


def build_gc_report(
    repo_root: Path,
    *,
    c_root: str | Path = "C:/",
    d_root: str | Path = "D:/",
    c_floor_gib: float = DEFAULT_C_FLOOR_GIB,
    d_floor_gib: float = DEFAULT_D_FLOOR_GIB,
    temp_root: Path | None = None,
) -> dict[str, Any]:
    """Produce a read-only D23 disk-floor & worktree GC report (zero deletions)."""
    drives = {
        "C": drive_space(c_root, floor_gib=c_floor_gib),
        "D": drive_space(d_root, floor_gib=d_floor_gib),
    }
    worktrees = scan_worktrees(repo_root)
    temps = scan_stale_temp_dirs(temp_root)
    alerts = [
        f"Drive {k}: {v['free_gib']} GiB free is below {v['floor_gib']} GiB floor (short by {v['deficit_gib']} GiB)."
        for k, v in drives.items()
        if v["exists"] and v["below_floor"]
    ]
    return {
        "schema": "trollos.worktree_gc_report.v1",
        "mode": "read_only",
        "requires_t2_for_cleanup": True,
        "drives": drives,
        "alerts": alerts,
        "worktrees": worktrees,
        "stale_temp_dirs": temps,
    }


if __name__ == "__main__":
    default_repo = Path(__file__).resolve().parents[2]
    print(json.dumps(build_gc_report(default_repo), indent=2))

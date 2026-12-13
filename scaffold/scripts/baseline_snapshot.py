#!/usr/bin/env python3
"""HIVE S0-01 baseline snapshot (read-only).

Writes baseline_snapshot.json describing the machine and repos as they are now.
It never writes inside the scanned roots, never runs git commands that change
state, and records `null` + a reason for anything it cannot measure.

Usage:
  python baseline_snapshot.py --repo-root C:/hive-work --repo-root D:/mominc \
      --frozen C:/hive-work/b3 --frozen C:/hive-work/b4 \
      --out receipts/baseline_snapshot.json

Runs on Windows, Linux and WSL2 with only the Python standard library.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

TIMEOUT = 20
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".gradle", "build", "dist"}
RUNTIMES = {
    # name: argv used to print a version (read-only)
    "python": [sys.executable, "--version"],
    "git": ["git", "--version"],
    "docker": ["docker", "--version"],
    "podman": ["podman", "--version"],
    "wsl": ["wsl", "--version"],
    "nvidia-smi": ["nvidia-smi", "--version"],
    "lms (LM Studio CLI)": ["lms", "version"],
    "llama-server": ["llama-server", "--version"],
    "llama-swap": ["llama-swap", "--version"],
    "ollama": ["ollama", "--version"],
    "uv": ["uv", "--version"],
    "node": ["node", "--version"],
    "gradle": ["gradle", "--version"],
    "adb": ["adb", "version"],
    "godot": ["godot", "--version"],
    "blender": ["blender", "--version"],
    "ffmpeg": ["ffmpeg", "-version"],
    "obs": ["obs", "--version"],
    "claude (Claude Code)": ["claude", "--version"],
    "codex": ["codex", "--version"],
    "inspect": ["inspect", "--version"],
    "cosign": ["cosign", "version"],
}
MODEL_SERVER_HINTS = ("lm studio", "lmstudio", "llama-server", "llama-swap", "ollama", "vllm", "litellm", "obs64", "obs")


def run(argv: list[str], cwd: str | None = None) -> dict:
    exe = shutil.which(argv[0]) if not os.path.isabs(argv[0]) else argv[0]
    if not exe:
        return {"ok": False, "value": None, "reason": f"{argv[0]} not on PATH"}
    try:
        p = subprocess.run([exe, *argv[1:]], cwd=cwd, capture_output=True, text=True,
                           timeout=TIMEOUT, errors="replace")
        out = (p.stdout or p.stderr).strip()
        return {"ok": p.returncode == 0, "value": out[:4000], "reason": None if p.returncode == 0 else f"exit {p.returncode}"}
    except Exception as e:  # noqa: BLE001 - record, never crash
        return {"ok": False, "value": None, "reason": f"{type(e).__name__}: {e}"}


def memory() -> dict:
    try:
        if sys.platform.startswith("linux"):
            info = {}
            for line in Path("/proc/meminfo").read_text().splitlines():
                k, v = line.split(":", 1)
                info[k] = int(v.strip().split()[0]) * 1024
            return {"total_bytes": info.get("MemTotal"), "available_bytes": info.get("MemAvailable"), "reason": None}
        if sys.platform == "win32":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return {"total_bytes": m.ullTotalPhys, "available_bytes": m.ullAvailPhys, "reason": None}
    except Exception as e:  # noqa: BLE001
        return {"total_bytes": None, "available_bytes": None, "reason": f"{type(e).__name__}: {e}"}
    return {"total_bytes": None, "available_bytes": None, "reason": f"unsupported platform {sys.platform}"}


def disks(paths: list[str]) -> dict:
    usage = {}
    for p in sorted(set(paths)):
        try:
            u = shutil.disk_usage(p)
            usage[p] = {"total_bytes": u.total, "free_bytes": u.free}
        except Exception as e:  # noqa: BLE001
            usage[p] = {"total_bytes": None, "free_bytes": None, "reason": str(e)}
    if sys.platform == "win32":
        model = run(["powershell", "-NoProfile", "-Command",
                     "Get-PhysicalDisk | Select-Object FriendlyName,MediaType,BusType,Size | ConvertTo-Json"])
    else:
        model = run(["lsblk", "-J", "-d", "-o", "NAME,MODEL,SIZE,ROTA,TRAN"])
    return {"usage": usage, "physical": model,
            "sustained_read_mb_s": None,
            "sustained_read_reason": "not measured by this read-only script; S0-01 step 4 measures it on a scratch file"}


def gpu() -> dict:
    q = run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total,memory.used,pcie.link.gen.current,temperature.gpu",
             "--format=csv,noheader"])
    procs = run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader"])
    return {"summary": q, "compute_apps": procs}


def processes() -> dict:
    r = run(["tasklist", "/FO", "CSV"]) if sys.platform == "win32" else run(["ps", "-eo", "pid,comm,rss"])
    if not r["ok"] or not r["value"]:
        return {"matches": None, "reason": r["reason"]}
    hits = [ln for ln in r["value"].splitlines() if any(h in ln.lower() for h in MODEL_SERVER_HINTS)]
    return {"matches": hits[:50], "reason": None}


def find_repos(root: str, max_depth: int = 4) -> list[Path]:
    found: list[Path] = []
    base = Path(root)
    if not base.exists():
        return found
    for dirpath, dirnames, _ in os.walk(base):
        depth = len(Path(dirpath).relative_to(base).parts)
        if (Path(dirpath) / ".git").exists():
            found.append(Path(dirpath))
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS] if depth < max_depth else []
    return found


def repo_state(repo: Path) -> dict:
    # Read-only git plumbing only. --no-optional-locks prevents index refresh writes.
    g = ["git", "--no-optional-locks", "-C", str(repo)]
    head = run([*g, "rev-parse", "HEAD"])
    branch = run([*g, "rev-parse", "--abbrev-ref", "HEAD"])
    status = run([*g, "status", "--porcelain=v1", "--untracked-files=normal"])
    remotes = run([*g, "remote", "-v"])
    dirty = None if not status["ok"] else [ln for ln in (status["value"] or "").splitlines() if ln.strip()]
    return {"path": str(repo), "head": head["value"] if head["ok"] else None,
            "branch": branch["value"] if branch["ok"] else None,
            "dirty_count": None if dirty is None else len(dirty), "dirty_sample": None if dirty is None else dirty[:40],
            "remotes": remotes["value"] if remotes["ok"] else None,
            "reason": None if head["ok"] else head["reason"]}


def tree_hash(root: str, max_files: int = 200_000) -> dict:
    """Hash-only manifest of a frozen directory. Opens files read-only."""
    base = Path(root)
    if not base.exists():
        return {"path": root, "sha256": None, "files": 0, "reason": "path does not exist"}
    h = hashlib.sha256()
    n = 0
    total = 0
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames.sort()
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for f in sorted(filenames):
            p = Path(dirpath) / f
            try:
                fh = hashlib.sha256()
                with open(p, "rb") as fp:
                    for chunk in iter(lambda: fp.read(1 << 20), b""):
                        fh.update(chunk)
                rel = p.relative_to(base).as_posix()
                h.update(f"{rel}\0{fh.hexdigest()}\n".encode())
                n += 1
                total += p.stat().st_size
            except Exception as e:  # noqa: BLE001
                h.update(f"{p}\0ERROR:{type(e).__name__}\n".encode())
            if n >= max_files:
                return {"path": root, "sha256": None, "files": n, "reason": f"stopped at {max_files} files"}
    return {"path": root, "sha256": h.hexdigest(), "files": n, "bytes": total, "reason": None}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo-root", action="append", default=[], help="directory to scan for git repos (repeatable)")
    ap.add_argument("--frozen", action="append", default=[], help="frozen experiment dir to hash only (repeatable)")
    ap.add_argument("--disk", action="append", default=[], help="extra path whose volume to report")
    ap.add_argument("--out", default="baseline_snapshot.json")
    a = ap.parse_args()

    out_path = Path(a.out).resolve()
    for r in a.repo_root + a.frozen:
        try:
            out_path.relative_to(Path(r).resolve())
            print(f"refusing: --out is inside scanned root {r}", file=sys.stderr)
            return 2
        except ValueError:
            pass

    repos = [repo_state(p) for root in a.repo_root for p in find_repos(root)]
    snap = {
        "schema": "hive.baseline_snapshot/1",
        "taken_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "read_only": True,
        "host": {"platform": platform.platform(), "machine": platform.machine(), "python": sys.version.split()[0],
                 "in_wsl": "microsoft" in platform.release().lower()},
        "cpu": {"logical_cores": os.cpu_count(), "name": platform.processor() or None},
        "memory": memory(),
        "gpu": gpu(),
        "disks": disks(a.disk + a.repo_root + [str(Path.home())]),
        "runtimes": {name: run(argv) for name, argv in RUNTIMES.items()},
        "model_server_processes": processes(),
        "repos": repos,
        "frozen": [tree_hash(f) for f in a.frozen],
        "unknowns": [],
    }
    for section in ("memory",):
        if snap[section].get("reason"):
            snap["unknowns"].append({section: snap[section]["reason"]})
    if not repos:
        snap["unknowns"].append({"repos": "no git repos found under the given --repo-root values"})
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(snap, indent=2), encoding="utf-8")
    print(f"wrote {out_path} ({len(repos)} repos, {len(a.frozen)} frozen dirs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

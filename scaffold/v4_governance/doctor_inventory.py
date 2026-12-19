"""Read-only ``hive doctor --inventory`` (B3 / v4 §8).

Charter enforcement (Charter §12):
- Strictly read-only on inspected repos: git runs with ``GIT_OPTIONAL_LOCKS=0`` (so ``git status``
  never refreshes the index) and ``WSL_UTF8=1``; only stat + sha256 reads happen on files.
  SQLite databases in source trees are listed but never opened or read.
- Writes only inside ``out_dir``: paths.csv, git.csv, docs-and-patches.csv, runtime.json (secrets
  redacted) and a CURRENT_STATE.md whose generated block is replaced in place.
- ``out_dir`` inside a scanned root is refused. No network, no paid spend.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

REDACTED = "[REDACTED]"
SECRET_KEY_RE = re.compile(r"api[_-]?key|token|secret|passw(?:or)?d", re.IGNORECASE)
SECRET_VALUE_RES = (
    re.compile(r"(?<=://)[^/\s@]+(?=@)"),  # user:pass@ or token@ in URLs
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"ghp_[A-Za-z0-9_]+"),
    re.compile(r"nvapi-[A-Za-z0-9_\-]+"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+"),
)
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache"}
SQLITE_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".db3", ".sqlitedb"}
DOC_SUFFIXES = {".md", ".patch", ".diff", ".rst", ".txt"}
MAX_HASH_BYTES = 5 * 1024 * 1024
MAX_PATHS = 50_000
BEGIN, END = "<!-- hive-doctor:begin -->", "<!-- hive-doctor:end -->"
AGUI_REL = Path("scaffold/v4_runtime/agui_gateway.py")
LEVEL_A_REL = Path("docs/genesis-1217/v2/level_a_u_matrix.md")
AGUI_EXPECTED = "ag-ui/1.0"
AGUI_RE = re.compile(r'AGUI_PROTOCOL\s*=\s*"([^"]+)"')


def redact(obj: Any, key: str = "") -> Any:
    if isinstance(obj, Mapping):
        return {k: redact(v, str(k)) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact(v, key) for v in obj]
    if isinstance(obj, str):
        if key and SECRET_KEY_RE.search(key):
            return REDACTED
        for rx in SECRET_VALUE_RES:
            obj = rx.sub(REDACTED, obj)
        return obj
    return REDACTED if key and SECRET_KEY_RE.search(key) and obj is not None else obj


def _env() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["WSL_UTF8"] = "1"
    return env


def _git(repo: Path, *args: str) -> str | None:
    try:
        p = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "--no-optional-locks", "-C", str(repo), *args],
            capture_output=True, text=True,
            encoding="utf-8", errors="replace", env=_env(), timeout=60, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def _is_reparse(e: os.DirEntry) -> bool:
    """True for symlinks and Windows NTFS directory junctions / reparse points (0x400)."""
    try:
        if e.is_symlink():
            return True
        st = e.stat(follow_symlinks=False)
        return bool(getattr(st, "st_file_attributes", 0) & 0x400)
    except OSError:
        return True


def _walk(root: Path) -> Iterable[tuple[Path, bool]]:
    """Yield (path, is_dir) without following links/junctions or entering SKIP_DIRS."""
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            continue
        for e in entries:
            if _is_reparse(e):
                continue
            is_dir = e.is_dir(follow_symlinks=False)
            if is_dir and e.name in SKIP_DIRS:
                if e.name == ".git":
                    yield Path(e.path), True
                continue
            yield Path(e.path), is_dir
            if is_dir:
                stack.append(Path(e.path))


def _sha256(p: Path) -> str | None:
    try:
        if p.stat().st_size > MAX_HASH_BYTES:
            return None
        return hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        return None


def _write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def run_inventory(roots: Iterable[str | Path], out_dir: str | Path,
                  extra_runtime: Mapping[str, Any] | None = None,
                  env: Mapping[str, str] | None = None, release_check: bool = False) -> dict:
    roots = [Path(r).resolve() for r in roots]
    out = Path(out_dir).resolve()
    for r in roots:
        if out == r or r in out.parents:
            raise ValueError(f"out_dir {out} is inside scanned root {r}; refusing to write there")
    out.mkdir(parents=True, exist_ok=True)

    paths_rows: list[dict] = []
    git_rows: list[dict] = []
    doc_rows: list[dict] = []
    truncated = False
    key_files: list[str] = []
    litellm_configs: list[str] = []
    for root in roots:
        for p, is_dir in _walk(root):
            if len(paths_rows) >= MAX_PATHS:
                truncated = True
                break
            try:
                st = p.lstat()
            except OSError:
                continue
            kind = "repo" if (is_dir and p.name == ".git") else ("dir" if is_dir else "file")
            if kind == "repo":
                repo = p.parent
                status = _git(repo, "status", "--porcelain=v1")
                git_rows.append({
                    "repo": str(repo),
                    "branch": _git(repo, "rev-parse", "--abbrev-ref", "HEAD"),
                    "head": _git(repo, "rev-parse", "HEAD"),
                    "last_commit_utc": _git(repo, "log", "-1", "--format=%cI"),
                    "dirty_files": None if status is None else len([ln for ln in status.splitlines() if ln]),
                    "remote": redact(_git(repo, "remote", "get-url", "origin") or ""),
                })
                continue
            suffix = p.suffix.lower()
            if not is_dir and (suffix in (".key", ".pem") or any(part.lower() == "v4_keys" for part in p.parts)):
                key_files.append(str(p))
            if not is_dir and p.name.lower() == "litellm.config.yaml":
                litellm_configs.append(str(p))
            paths_rows.append({"path": str(p), "kind": kind, "size": 0 if is_dir else st.st_size,
                               "mtime_utc": _iso(st.st_mtime),
                               "note": "sqlite_not_opened" if suffix in SQLITE_SUFFIXES else ""})
            if not is_dir and suffix in DOC_SUFFIXES:
                doc_rows.append({"path": str(p), "type": "patch" if suffix in (".patch", ".diff") else "doc",
                                 "size": st.st_size, "mtime_utc": _iso(st.st_mtime), "sha256": _sha256(p)})

    extra = dict(extra_runtime or {})
    if release_check:
        agui = None
        for r in roots:
            try:
                m = AGUI_RE.search((r / AGUI_REL).read_text(encoding="utf-8"))
            except OSError:
                continue
            agui = m.group(1) if m else agui
        matrix = any((r / LEVEL_A_REL).is_file() for r in roots)
        extra["release_health"] = {
            "agui_protocol": agui, "level_a_u_matrix_present": matrix,
            "key_files": key_files, "litellm_configs": litellm_configs,
            "truncated": truncated,
            "pass": (not truncated) and agui == AGUI_EXPECTED and matrix and not key_files and not litellm_configs,
        }
    source = dict(os.environ if env is None else env)
    runtime = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version.split()[0], "platform": platform.platform(),
        "git_version": _git(Path("."), "--version") or shutil.which("git"),
        "subprocess_env": {"GIT_OPTIONAL_LOCKS": "0", "WSL_UTF8": "1"},
        "env": dict(sorted(source.items())),
        "extra": extra,
    }
    runtime = redact(runtime)

    _write_csv(out / "paths.csv", ["path", "kind", "size", "mtime_utc", "note"], paths_rows)
    _write_csv(out / "git.csv", ["repo", "branch", "head", "last_commit_utc", "dirty_files", "remote"], git_rows)
    _write_csv(out / "docs-and-patches.csv", ["path", "type", "size", "mtime_utc", "sha256"], doc_rows)
    (out / "runtime.json").write_text(json.dumps(runtime, indent=2, sort_keys=True), encoding="utf-8")

    summary = {"roots": [str(r) for r in roots], "paths": len(paths_rows), "repos": len(git_rows),
               "docs_and_patches": len(doc_rows), "truncated": truncated,
               "dirty_repos": sum(1 for g in git_rows if g["dirty_files"])}
    block = (f"{BEGIN}\n## hive doctor --inventory\n"
             f"- generated: {runtime['generated_utc']}\n- roots: {', '.join(summary['roots'])}\n"
             f"- paths: {summary['paths']} · repos: {summary['repos']} (dirty: {summary['dirty_repos']})"
             f" · docs/patches: {summary['docs_and_patches']}\n- truncated: {truncated}\n{END}\n")
    state = out / "CURRENT_STATE.md"
    if state.exists():
        text = state.read_text(encoding="utf-8")
        if BEGIN in text and END in text:
            head, rest = text.split(BEGIN, 1)
            tail = rest.split(END, 1)[1].lstrip("\n")
            text = head + block + tail
        else:
            text = text.rstrip("\n") + "\n\n" + block
    else:
        text = "# CURRENT_STATE\n\n" + block
    state.write_text(text, encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="hive doctor --inventory")
    ap.add_argument("roots", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--release-check", action="store_true",
                    help="add runtime.json extra.release_health (AG-UI pin, Level-A matrix, no keys/litellm config)")
    a = ap.parse_args(argv)
    print(json.dumps(run_inventory(a.roots, a.out, release_check=a.release_check), indent=2))
    return 0


__all__ = ["DATA_CLASS_MAX", "HANDSFREE_LEVEL", "REDACTED", "main", "redact", "run_inventory"]

if __name__ == "__main__":
    raise SystemExit(main())

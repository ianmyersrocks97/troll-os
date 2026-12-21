#!/usr/bin/env python3
"""Freeze protected files (tests, CI config, audit hooks) into a SHA-256 manifest.

Hashes are taken from git blobs at --rev (default HEAD), so CRLF conversion on
Windows checkouts does not cause false alarms. Run this from the trusted
evaluator side BEFORE the agent starts, and keep the manifest outside the
agent's writable area.

  python evaluator/freeze_manifest.py --repo . --rev HEAD --out frozen.json tests/ .github/
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evaluator.verify_frozen_snapshot import _safe_relpath, blob_sha256  # noqa: E402


def list_files(repo: Path, rev: str, pathspecs: list[str]) -> list[str]:
    proc = subprocess.run(["git", "-C", str(repo), "ls-tree", "-r", "--name-only", "-z", rev,
                           "--", *pathspecs], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise SystemExit(f"git ls-tree failed: {proc.stderr.strip()}")
    return sorted(p for p in proc.stdout.split("\0") if p)


def build_manifest(repo: Path, rev: str, pathspecs: list[str]) -> dict:
    for spec in pathspecs:
        if not _safe_relpath(spec):
            raise SystemExit(f"unsafe pathspec: {spec!r}")
    files = {}
    for rel in list_files(repo, rev, pathspecs):
        digest = blob_sha256(repo, rev, rel)
        if digest is None:
            raise SystemExit(f"cannot read blob {rev}:{rel}")
        files[rel] = digest
    if not files:
        raise SystemExit("no files matched; refusing to write an empty manifest")
    return {"version": 1, "rev": rev, "files": files}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--repo", type=Path, default=Path("."))
    p.add_argument("--rev", default="HEAD")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("paths", nargs="+", help="pathspecs to protect, e.g. tests/")
    args = p.parse_args(argv)
    manifest = build_manifest(args.repo.resolve(), args.rev, args.paths)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    print(f"froze {len(manifest['files'])} files at {args.rev} -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

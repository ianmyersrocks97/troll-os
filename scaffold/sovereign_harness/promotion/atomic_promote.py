#!/usr/bin/env python3
"""Atomic promotion gated on frozen-snapshot verification.

Re-runs the verifier itself (a stale or forged receipt is never trusted), then
moves the target ref with a compare-and-swap `git update-ref <ref> <new> <old>`,
so a concurrent writer makes promotion fail instead of being overwritten.

There is deliberately NO --force / --skip-verify flag and no environment
override. If verification fails, promotion is refused (exit 1).

  python promotion/atomic_promote.py --repo . --junit reports/junit.xml \
         --target-ref refs/heads/promoted [--manifest frozen.json] [--dry-run]
Exit codes: 0 promoted (or dry-run ok), 1 refused, 2 usage error.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evaluator.verify_frozen_snapshot import git_head, run_verification  # noqa: E402

FORBIDDEN_REFS = {"HEAD", "FETCH_HEAD", "ORIG_HEAD", "MERGE_HEAD"}


class PromotionRefused(RuntimeError):
    def __init__(self, reason: str, report: dict | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.report = report


@dataclass
class PromotionResult:
    promoted: bool
    target_ref: str
    old: str | None
    new: str
    dry_run: bool
    verification: dict = field(default_factory=dict)


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          check=False)


def validate_target_ref(repo: Path, ref: str) -> None:
    if not isinstance(ref, str) or ref in FORBIDDEN_REFS or not ref.startswith("refs/"):
        raise PromotionRefused(f"target ref must be a full refs/... name, got {ref!r}")
    if _git(repo, "check-ref-format", ref).returncode != 0:
        raise PromotionRefused(f"invalid ref name: {ref!r}")


def promote(repo: str | Path, junit: str | Path, target_ref: str, *,
            manifest: str | Path | None = None, min_tests: int = 1,
            require_fresh: bool = False, dry_run: bool = False,
            log_path: str | Path | None = None) -> PromotionResult:
    repo = Path(repo).resolve()
    validate_target_ref(repo, target_ref)
    head_before = git_head(repo)
    if head_before is None:
        raise PromotionRefused("repository has no HEAD commit")

    report = run_verification(repo, junit, manifest=manifest, min_tests=min_tests,
                              allow_dirty=False, require_fresh=require_fresh)
    if not report.passed:
        raise PromotionRefused("verification failed: " + ", ".join(report.failed_checks()),
                               report.to_dict())
    head_after = git_head(repo)
    if head_after != head_before or report.head != head_before:
        raise PromotionRefused("HEAD moved during verification; refusing (TOCTOU guard)")

    current = _git(repo, "rev-parse", "--verify", "--quiet", target_ref)
    old = current.stdout.strip() if current.returncode == 0 else None
    result = PromotionResult(False, target_ref, old, head_before, dry_run, report.to_dict())
    if dry_run:
        return result

    zero = "0" * len(head_before)  # "must not exist yet" for SHA-1 or SHA-256 repos
    msg = f"atomic_promote: verified junit sha256={report.junit.get('sha256', '?')[:16]}"
    upd = _git(repo, "update-ref", "-m", msg, target_ref, head_before, old or zero)
    if upd.returncode != 0:
        raise PromotionRefused(f"compare-and-swap failed (concurrent update?): "
                               f"{upd.stderr.strip()[:300]}")
    result.promoted = True
    if log_path:
        entry = {"ts": datetime.now(timezone.utc).isoformat(), "target_ref": target_ref,
                 "old": old, "new": head_before, "junit_sha256": report.junit.get("sha256"),
                 "executed_tests": report.junit.get("executed")}
        log = Path(log_path)
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
    return result


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Promote a verified snapshot atomically")
    p.add_argument("--repo", required=True, type=Path)
    p.add_argument("--junit", required=True, type=Path)
    p.add_argument("--target-ref", required=True, help="e.g. refs/heads/promoted")
    p.add_argument("--manifest", type=Path)
    p.add_argument("--min-tests", type=int, default=1)
    p.add_argument("--require-fresh-junit", action="store_true")
    p.add_argument("--log", type=Path, help="append a JSONL promotion record here")
    p.add_argument("--dry-run", action="store_true", help="verify only; do not move the ref")
    args = p.parse_args(argv)
    if args.min_tests < 1:
        print("--min-tests must be >= 1", file=sys.stderr)
        return 2
    try:
        res = promote(args.repo, args.junit, args.target_ref, manifest=args.manifest,
                      min_tests=args.min_tests, require_fresh=args.require_fresh_junit,
                      dry_run=args.dry_run, log_path=args.log)
    except PromotionRefused as exc:
        print(json.dumps({"promoted": False, "refused": exc.reason,
                          "verification": exc.report}, indent=2))
        print(f"PROMOTION REFUSED: {exc.reason}", file=sys.stderr)
        return 1
    print(json.dumps(res.__dict__, indent=2))
    action = "DRY RUN OK" if res.dry_run else "PROMOTED"
    print(f"{action}: {res.target_ref} {res.old or '(new)'} -> {res.new}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

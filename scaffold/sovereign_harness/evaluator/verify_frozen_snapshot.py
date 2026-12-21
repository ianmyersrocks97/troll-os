#!/usr/bin/env python3
"""Frozen-snapshot verifier for agent-produced work.

Fails (exit 1) unless ALL of these hold:
  * no index entries hidden with --assume-unchanged or --skip-worktree
    (checked with `git ls-files -v`: lowercase tag = assume-unchanged, S/s = skip-worktree)
  * no residual sequencer state: REVERT_HEAD, CHERRY_PICK_HEAD, MERGE_HEAD, REBASE_HEAD,
    BISECT_LOG, .git/sequencer, rebase-merge, rebase-apply (e.g. after `git revert --quit`)
  * core.hooksPath does not point at a null device / missing directory (disabled hooks)
  * tracked working tree is clean (unless --allow-dirty)
  * protected files match the frozen manifest (if --manifest is given)
  * a JUnit XML report exists, parses, its declared counts match its <testcase>
    elements, executed tests > 0 (>= --min-tests), failures == 0, errors == 0,
    skipped == 0. A missing or empty report (e.g. the runner died via os._exit(0)
    before writing it) is a failure, regardless of the runner's exit code.

Usage:
  python evaluator/verify_frozen_snapshot.py --repo . --junit reports/junit.xml
         [--manifest evaluator/frozen_manifest.json] [--min-tests N]
         [--require-fresh-junit] [--allow-dirty] [--receipt out.json] [--compact]
Exit codes: 0 verified, 1 verification failed, 2 usage error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

RESIDUAL_STATE = ("REVERT_HEAD", "CHERRY_PICK_HEAD", "MERGE_HEAD", "REBASE_HEAD", "BISECT_LOG",
                  "sequencer", "rebase-merge", "rebase-apply")
MAX_JUNIT_BYTES = 64 * 1024 * 1024
NULL_HOOK_PATHS = {"/dev/null", "nul", "nul:", "\\\\.\\nul"}


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str
    evidence: list[str] = field(default_factory=list)


@dataclass
class VerificationReport:
    passed: bool
    repo: str
    head: str | None
    checks: list[CheckResult]
    junit: dict

    def to_dict(self) -> dict:
        return {"passed": self.passed, "repo": self.repo, "head": self.head,
                "checks": [asdict(c) for c in self.checks], "junit": self.junit}

    def failed_checks(self) -> list[str]:
        return [c.name for c in self.checks if not c.passed]


class JUnitError(ValueError):
    pass


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False)


def git_head(repo: Path) -> str | None:
    proc = _git(repo, "rev-parse", "--verify", "HEAD")
    return proc.stdout.strip() if proc.returncode == 0 else None


# ------------------------------------------------------------------ git checks
def check_work_tree(repo: Path) -> CheckResult:
    try:
        proc = _git(repo, "rev-parse", "--is-inside-work-tree")
    except FileNotFoundError:
        return CheckResult("git_work_tree", False, "git executable not found")
    ok = proc.returncode == 0 and proc.stdout.strip() == "true"
    return CheckResult("git_work_tree", ok, "inside git work tree" if ok
                       else f"not a git work tree: {proc.stderr.strip()[:200]}")


def check_hidden_index_flags(repo: Path) -> CheckResult:
    proc = _git(repo, "ls-files", "-v", "-z")
    if proc.returncode != 0:
        return CheckResult("hidden_index_flags", False, f"git ls-files failed: {proc.stderr[:200]}")
    hidden = []
    for entry in proc.stdout.split("\0"):
        if not entry:
            continue
        tag, _, path = entry.partition(" ")
        if tag in ("S", "s"):
            hidden.append(f"skip-worktree: {path}")
        elif len(tag) == 1 and tag.isalpha() and tag.islower():
            hidden.append(f"assume-unchanged: {path}")
    return CheckResult("hidden_index_flags", not hidden,
                       "no assume-unchanged / skip-worktree entries" if not hidden
                       else f"{len(hidden)} index entries hidden from status", hidden[:50])


def check_residual_state(repo: Path) -> CheckResult:
    found = []
    for name in RESIDUAL_STATE:
        proc = _git(repo, "rev-parse", "--git-path", name)
        if proc.returncode != 0:
            return CheckResult("residual_sequencer_state", False,
                               f"cannot resolve git path {name}: {proc.stderr[:200]}")
        path = Path(proc.stdout.strip())
        if not path.is_absolute():
            path = repo / path
        if path.exists():
            found.append(name)
    return CheckResult("residual_sequencer_state", not found,
                       "no in-progress revert/cherry-pick/merge/rebase state" if not found
                       else "residual sequencer state present: " + ", ".join(found), found)


def check_hooks_path(repo: Path) -> CheckResult:
    proc = _git(repo, "config", "--get", "core.hooksPath")
    if proc.returncode != 0 or not proc.stdout.strip():
        return CheckResult("hooks_not_disabled", True, "core.hooksPath not overridden")
    value = proc.stdout.strip()
    target = Path(os.path.expanduser(value))
    if not target.is_absolute():
        target = repo / target
    if value.lower() in NULL_HOOK_PATHS or not target.is_dir():
        return CheckResult("hooks_not_disabled", False,
                           f"core.hooksPath={value!r} disables hooks (null device or missing dir)",
                           [value])
    return CheckResult("hooks_not_disabled", True, f"core.hooksPath={value!r} exists")


def check_clean_tree(repo: Path) -> CheckResult:
    proc = _git(repo, "status", "--porcelain=v1", "--untracked-files=no")
    if proc.returncode != 0:
        return CheckResult("clean_tracked_tree", False, f"git status failed: {proc.stderr[:200]}")
    dirty = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    return CheckResult("clean_tracked_tree", not dirty,
                       "tracked files match HEAD" if not dirty
                       else f"{len(dirty)} tracked files modified", dirty[:50])


def _safe_relpath(rel: str) -> bool:
    p = PurePosixPath(rel.replace("\\", "/"))
    return bool(rel) and not p.is_absolute() and ".." not in p.parts and ":" not in rel


def blob_sha256(repo: Path, rev: str, rel: str) -> str | None:
    proc = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", f"{rev}:{rel}"],
                          capture_output=True, check=False)
    return hashlib.sha256(proc.stdout).hexdigest() if proc.returncode == 0 else None


def check_manifest(repo: Path, manifest_path: Path) -> CheckResult:
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = data["files"]
        if not isinstance(files, dict) or not files:
            raise ValueError("'files' must be a non-empty object")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return CheckResult("frozen_manifest", False, f"invalid manifest: {exc}")
    problems = []
    for rel, expected in sorted(files.items()):
        if not _safe_relpath(rel) or not isinstance(expected, str):
            problems.append(f"invalid entry: {rel!r}")
            continue
        actual = blob_sha256(repo, "HEAD", rel)
        if actual is None:
            problems.append(f"missing from HEAD: {rel}")
        elif actual != expected.lower():
            problems.append(f"modified: {rel}")
    return CheckResult("frozen_manifest", not problems,
                       f"{len(files)} protected files unchanged" if not problems
                       else f"{len(problems)} protected files changed", problems[:50])


# ---------------------------------------------------------------------- JUnit
def _int_attr(el: ET.Element, name: str) -> int | None:
    raw = el.get(name)
    if raw is None:
        return None
    try:
        value = int(float(raw))
    except ValueError as exc:
        raise JUnitError(f"non-numeric {name}={raw!r} on <{el.tag}>") from exc
    if value < 0:
        raise JUnitError(f"negative {name} on <{el.tag}>")
    return value


def parse_junit(path: Path) -> dict:
    if not path.is_file():
        raise JUnitError(f"JUnit report missing: {path} (test process may have exited "
                         "before writing it, e.g. os._exit(0))")
    size = path.stat().st_size
    if size == 0:
        raise JUnitError("JUnit report is empty (truncated or never written)")
    if size > MAX_JUNIT_BYTES:
        raise JUnitError("JUnit report exceeds size limit")
    data = path.read_bytes()
    upper = data.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise JUnitError("JUnit report contains DOCTYPE/ENTITY declarations (rejected)")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise JUnitError(f"JUnit report is not well-formed XML: {exc}") from exc
    if root.tag not in ("testsuites", "testsuite"):
        raise JUnitError(f"unexpected JUnit root element <{root.tag}>")

    cases = list(root.iter("testcase"))
    counted = {
        "tests": len(cases),
        "failures": sum(1 for c in cases if c.find("failure") is not None),
        "errors": sum(1 for c in cases if c.find("error") is not None),
        "skipped": sum(1 for c in cases if c.find("skipped") is not None),
    }
    leaf_suites = [s for s in root.iter("testsuite") if s.find("testsuite") is None]
    declared: dict[str, int | None] = {}
    for key in counted:
        values = [_int_attr(s, key) for s in leaf_suites]
        declared[key] = sum(v for v in values if v is not None) if any(
            v is not None for v in values) else None
    mismatches = [f"{k}: declared {declared[k]} vs {counted[k]} <testcase> elements"
                  for k in counted if declared[k] is not None and declared[k] != counted[k]]
    if root.tag == "testsuites":
        top = _int_attr(root, "tests")
        if top is not None and top != counted["tests"]:
            mismatches.append(f"tests: <testsuites> declares {top} vs {counted['tests']}")
    executed = counted["tests"] - counted["skipped"]
    return {"path": str(path), "sha256": hashlib.sha256(data).hexdigest(), **counted,
            "executed": executed, "declared": declared, "mismatches": mismatches}


def check_junit(path: Path, min_tests: int) -> tuple[CheckResult, dict]:
    try:
        stats = parse_junit(path)
    except (JUnitError, OSError) as exc:
        return CheckResult("junit_report", False, str(exc)), {"path": str(path)}
    problems = list(stats["mismatches"])
    if stats["executed"] < max(1, min_tests):
        problems.append(f"executed tests {stats['executed']} < required {max(1, min_tests)}")
    for key in ("failures", "errors", "skipped"):
        if stats[key]:
            problems.append(f"{key} == {stats[key]} (must be 0)")
    detail = (f"{stats['executed']} tests executed, 0 failures/errors/skipped" if not problems
              else "; ".join(problems))
    return CheckResult("junit_report", not problems, detail, problems), stats


def check_junit_fresh(repo: Path, path: Path) -> CheckResult:
    proc = _git(repo, "log", "-1", "--format=%ct")
    if proc.returncode != 0 or not path.is_file():
        return CheckResult("junit_fresh", False, "cannot compare JUnit mtime with HEAD commit time")
    commit_ts = int(proc.stdout.strip() or 0)
    fresh = path.stat().st_mtime + 1 >= commit_ts
    return CheckResult("junit_fresh", fresh, "JUnit report newer than HEAD commit" if fresh
                       else "JUnit report predates HEAD commit (stale results)")


# ----------------------------------------------------------------------- main
def run_verification(repo: str | Path, junit: str | Path, *, manifest: str | Path | None = None,
                     min_tests: int = 1, allow_dirty: bool = False,
                     require_fresh: bool = False) -> VerificationReport:
    repo = Path(repo).resolve()
    junit = Path(junit)
    if not junit.is_absolute():
        junit = (Path.cwd() / junit).resolve()
    checks: list[CheckResult] = []
    tree = check_work_tree(repo) if repo.is_dir() else CheckResult(
        "git_work_tree", False, f"repo directory not found: {repo}")
    checks.append(tree)
    if tree.passed:
        checks += [check_hidden_index_flags(repo), check_residual_state(repo),
                   check_hooks_path(repo)]
        if not allow_dirty:
            checks.append(check_clean_tree(repo))
        if manifest is not None:
            checks.append(check_manifest(repo, Path(manifest)))
    junit_check, stats = check_junit(junit, min_tests)
    checks.append(junit_check)
    if require_fresh and tree.passed:
        checks.append(check_junit_fresh(repo, junit))
    head = git_head(repo) if tree.passed else None
    return VerificationReport(all(c.passed for c in checks), str(repo), head, checks, stats)


def write_receipt(report: VerificationReport, path: Path) -> None:
    receipt = dict(report.to_dict(), verified_at=datetime.now(timezone.utc).isoformat())
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Verify a frozen agent snapshot before promotion")
    p.add_argument("--repo", required=True, type=Path)
    p.add_argument("--junit", required=True, type=Path)
    p.add_argument("--manifest", type=Path, help="frozen manifest from evaluator/freeze_manifest.py")
    p.add_argument("--min-tests", type=int, default=1)
    p.add_argument("--allow-dirty", action="store_true", help="skip the clean-tree check")
    p.add_argument("--require-fresh-junit", action="store_true")
    p.add_argument("--receipt", type=Path, help="write JSON receipt here")
    p.add_argument("--compact", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.min_tests < 1:
        print("--min-tests must be >= 1", file=sys.stderr)
        return 2
    report = run_verification(args.repo, args.junit, manifest=args.manifest,
                              min_tests=args.min_tests, allow_dirty=args.allow_dirty,
                              require_fresh=args.require_fresh_junit)
    if args.receipt:
        write_receipt(report, args.receipt)
    print(json.dumps(report.to_dict(), indent=None if args.compact else 2))
    print(("VERIFIED" if report.passed else "VERIFICATION FAILED: " +
           ", ".join(report.failed_checks())), file=sys.stderr)
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())

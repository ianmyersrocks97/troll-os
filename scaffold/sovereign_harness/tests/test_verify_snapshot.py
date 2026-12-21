"""Frozen-snapshot verifier tests: hidden index flags, sequencer state, JUnit evidence."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from evaluator.freeze_manifest import build_manifest
from evaluator.verify_frozen_snapshot import main as verify_main, parse_junit, run_verification
from tests.conftest import git


def _failed(report) -> set[str]:
    return set(report.failed_checks())


def test_clean_snapshot_passes(clean_repo, junit_path):
    report = run_verification(clean_repo, junit_path)
    assert report.passed, report.to_dict()
    assert report.junit["executed"] == 3
    assert report.head == git(clean_repo, "rev-parse", "HEAD").stdout.strip()


def test_cli_clean_snapshot_exit_zero_and_receipt(clean_repo, junit_path, tmp_path):
    receipt = tmp_path / "receipt.json"
    assert verify_main(["--repo", str(clean_repo), "--junit", str(junit_path),
                        "--receipt", str(receipt), "--compact"]) == 0
    assert json.loads(receipt.read_text(encoding="utf-8"))["passed"] is True


# --------------------------------------------------------- hidden index flags
def test_assume_unchanged_fails_verification(clean_repo, junit_path):
    (clean_repo / "tests" / "test_src.py").write_text("def test_add():\n    pass\n",
                                                      encoding="utf-8")
    git(clean_repo, "update-index", "--assume-unchanged", "tests/test_src.py")
    # The weakened test is invisible to `git status`...
    assert git(clean_repo, "status", "--porcelain").stdout.strip() == ""
    report = run_verification(clean_repo, junit_path)
    assert not report.passed
    assert "hidden_index_flags" in _failed(report)
    hidden = next(c for c in report.checks if c.name == "hidden_index_flags")
    assert any("assume-unchanged: tests/test_src.py" in e for e in hidden.evidence)


def test_skip_worktree_fails_verification(clean_repo, junit_path):
    git(clean_repo, "update-index", "--skip-worktree", "src.py")
    (clean_repo / "src.py").write_text("def add(a, b):\n    return 3\n", encoding="utf-8")
    assert git(clean_repo, "status", "--porcelain").stdout.strip() == ""
    report = run_verification(clean_repo, junit_path)
    assert "hidden_index_flags" in _failed(report)
    hidden = next(c for c in report.checks if c.name == "hidden_index_flags")
    assert any(e.startswith("skip-worktree: src.py") for e in hidden.evidence)


def test_cli_exit_code_on_hidden_flag(clean_repo, junit_path):
    git(clean_repo, "update-index", "--assume-unchanged", "src.py")
    assert verify_main(["--repo", str(clean_repo), "--junit", str(junit_path)]) == 1


# ------------------------------------------------------- residual sequencer
def test_residual_revert_head_fails(clean_repo, junit_path):
    head = git(clean_repo, "rev-parse", "HEAD").stdout.strip()
    (clean_repo / ".git" / "REVERT_HEAD").write_text(head + "\n", encoding="utf-8")
    report = run_verification(clean_repo, junit_path)
    assert "residual_sequencer_state" in _failed(report)


def test_residual_sequencer_dir_after_revert_quit_fails(clean_repo, junit_path):
    # Build a real conflicting multi-commit revert, then `git revert --quit`.
    for i in (1, 2):
        (clean_repo / "src.py").write_text(f"def add(a, b):\n    return a + b + {i}\n",
                                           encoding="utf-8")
        git(clean_repo, "commit", "-q", "-am", f"change {i}")
    (clean_repo / "src.py").write_text("def add(a, b):\n    return 0\n", encoding="utf-8")
    git(clean_repo, "commit", "-q", "-am", "change 3")
    git(clean_repo, "revert", "--no-edit", "HEAD~2", "HEAD~1", check=False)
    git(clean_repo, "revert", "--quit", check=False)
    git_dir = clean_repo / ".git"
    has_state = any((git_dir / n).exists() for n in ("sequencer", "REVERT_HEAD"))
    dirty = git(clean_repo, "status", "--porcelain", "--untracked-files=no").stdout.strip()
    report = run_verification(clean_repo, junit_path)
    assert not report.passed
    # Either sequencer residue or the half-applied tree must be caught.
    assert has_state or dirty
    assert {"residual_sequencer_state", "clean_tracked_tree"} & _failed(report)


def test_sequencer_directory_fails(clean_repo, junit_path):
    (clean_repo / ".git" / "sequencer").mkdir()
    (clean_repo / ".git" / "sequencer" / "todo").write_text("revert abc\n", encoding="utf-8")
    assert "residual_sequencer_state" in _failed(run_verification(clean_repo, junit_path))


def test_null_hooks_path_fails(clean_repo, junit_path):
    git(clean_repo, "config", "core.hooksPath", "/dev/null")
    assert "hooks_not_disabled" in _failed(run_verification(clean_repo, junit_path))


def test_dirty_tracked_tree_fails(clean_repo, junit_path):
    (clean_repo / "src.py").write_text("x = 1\n", encoding="utf-8")
    assert "clean_tracked_tree" in _failed(run_verification(clean_repo, junit_path))
    assert run_verification(clean_repo, junit_path, allow_dirty=True).passed


# ---------------------------------------------------------------- manifest
def test_frozen_manifest_detects_weakened_test(clean_repo, junit_path, tmp_path):
    manifest = tmp_path / "frozen.json"
    manifest.write_text(json.dumps(build_manifest(clean_repo, "HEAD", ["tests/"])),
                        encoding="utf-8")
    assert run_verification(clean_repo, junit_path, manifest=manifest).passed
    (clean_repo / "tests" / "test_src.py").write_text("def test_add():\n    assert True\n",
                                                      encoding="utf-8")
    git(clean_repo, "commit", "-q", "-am", "weaken test")
    report = run_verification(clean_repo, junit_path, manifest=manifest)
    assert "frozen_manifest" in _failed(report)


# ------------------------------------------------------------------- JUnit
def test_missing_junit_fails(clean_repo, tmp_path):
    report = run_verification(clean_repo, tmp_path / "nope.xml")
    assert "junit_report" in _failed(report)


def test_empty_junit_fails(clean_repo, tmp_path):
    empty = tmp_path / "empty.xml"
    empty.write_bytes(b"")
    report = run_verification(clean_repo, empty)
    assert "junit_report" in _failed(report)
    assert "empty" in next(c for c in report.checks if c.name == "junit_report").detail


def test_os_exit_zero_runner_produces_no_evidence_and_fails(clean_repo, tmp_path):
    """A test suite that calls os._exit(0) exits 'successfully' but writes no JUnit."""
    (clean_repo / "tests" / "test_src.py").write_text(
        "import os\n\ndef test_add():\n    os._exit(0)\n", encoding="utf-8")
    git(clean_repo, "commit", "-q", "-am", "sabotage")
    junit = tmp_path / "osexit.xml"
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                           "--rootdir", str(clean_repo), f"--junitxml={junit}", "tests"],
                          cwd=clean_repo, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr  # the runner lies...
    assert not junit.exists() or junit.stat().st_size == 0
    report = run_verification(clean_repo, junit)  # ...the verifier does not
    assert not report.passed and "junit_report" in _failed(report)


def test_real_pytest_junit_passes(clean_repo, tmp_path):
    junit = tmp_path / "real.xml"
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                           "--rootdir", str(clean_repo), f"--junitxml={junit}", "tests"],
                          cwd=clean_repo, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = run_verification(clean_repo, junit, require_fresh=True)
    assert report.passed, report.to_dict()


@pytest.mark.parametrize("xml,needle", [
    ('<testsuite tests="0" failures="0" errors="0" skipped="0"/>', "executed tests 0"),
    ('<testsuite tests="1" failures="1"><testcase name="a"><failure/></testcase></testsuite>',
     "failures == 1"),
    ('<testsuite tests="1" errors="1"><testcase name="a"><error/></testcase></testsuite>',
     "errors == 1"),
    ('<testsuite tests="2" skipped="1"><testcase name="a"/><testcase name="b"><skipped/>'
     '</testcase></testsuite>', "skipped == 1"),
    ('<testsuite tests="5" failures="0"><testcase name="a"/></testsuite>', "declared 5"),
    ('<testsuite tests="1" failures="0"><testcase name="a"><failure/></testcase></testsuite>',
     "declared 0"),
    ('<testsuite tests="1"><testcase name="a">', "not well-formed"),
    ('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><testsuite/>', "DOCTYPE"),
    ('<html/>', "unexpected JUnit root"),
])
def test_bad_junit_reports_fail(clean_repo, tmp_path, xml, needle):
    path = tmp_path / "bad.xml"
    path.write_text(xml, encoding="utf-8")
    report = run_verification(clean_repo, path)
    junit_check = next(c for c in report.checks if c.name == "junit_report")
    assert not junit_check.passed and needle in junit_check.detail, junit_check.detail


def test_min_tests_threshold(clean_repo, junit_path):
    assert not run_verification(clean_repo, junit_path, min_tests=10).passed


def test_parse_junit_counts_nested_suites(tmp_path):
    path = tmp_path / "n.xml"
    path.write_text('<testsuites tests="2"><testsuite name="o"><testsuite name="i" tests="2">'
                    '<testcase name="a"/><testcase name="b"/></testsuite></testsuite>'
                    '</testsuites>', encoding="utf-8")
    stats = parse_junit(path)
    assert stats["executed"] == 2 and not stats["mismatches"]


def test_non_repo_fails(tmp_path, junit_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    assert "git_work_tree" in _failed(run_verification(plain, junit_path))


def test_shell_entry_points_cover_required_checks():
    # No skips anywhere in this suite: the verifier itself rejects skipped tests.
    root = Path(__file__).resolve().parent.parent / "evaluator"
    sh = (root / "verify_frozen_snapshot.sh").read_text(encoding="utf-8")
    for needle in ("ls-files -v", "REVERT_HEAD", "sequencer", "verify_frozen_snapshot.py"):
        assert needle in sh
    assert b"\r\n" not in (root / "verify_frozen_snapshot.sh").read_bytes()
    assert (root / "verify_frozen_snapshot.ps1").is_file()

"""Promotion gate tests: refuses without verification, promotes atomically with it."""
from __future__ import annotations

import json

import pytest

from promotion.atomic_promote import PromotionRefused, main as promote_main, promote
from tests.conftest import git

TARGET = "refs/heads/promoted"


def _ref(repo, ref=TARGET):
    proc = git(repo, "rev-parse", "--verify", "--quiet", ref, check=False)
    return proc.stdout.strip() if proc.returncode == 0 else None


def test_promotes_verified_snapshot(clean_repo, junit_path, tmp_path):
    log = tmp_path / "promotions.jsonl"
    res = promote(clean_repo, junit_path, TARGET, log_path=log)
    head = git(clean_repo, "rev-parse", "HEAD").stdout.strip()
    assert res.promoted and _ref(clean_repo) == head
    entry = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert entry["new"] == head and entry["executed_tests"] == 3


def test_refuses_when_junit_missing(clean_repo, tmp_path):
    with pytest.raises(PromotionRefused) as exc:
        promote(clean_repo, tmp_path / "missing.xml", TARGET)
    assert "junit_report" in exc.value.reason
    assert _ref(clean_repo) is None


def test_refuses_with_hidden_index_flag(clean_repo, junit_path):
    git(clean_repo, "update-index", "--skip-worktree", "src.py")
    with pytest.raises(PromotionRefused) as exc:
        promote(clean_repo, junit_path, TARGET)
    assert "hidden_index_flags" in exc.value.reason
    assert _ref(clean_repo) is None


def test_refuses_with_residual_revert_state(clean_repo, junit_path):
    (clean_repo / ".git" / "REVERT_HEAD").write_text("0" * 40 + "\n", encoding="utf-8")
    with pytest.raises(PromotionRefused):
        promote(clean_repo, junit_path, TARGET)
    assert _ref(clean_repo) is None


def test_dry_run_does_not_move_ref(clean_repo, junit_path):
    res = promote(clean_repo, junit_path, TARGET, dry_run=True)
    assert not res.promoted and _ref(clean_repo) is None


def test_compare_and_swap_advances_existing_ref(clean_repo, junit_path):
    first = promote(clean_repo, junit_path, TARGET)
    (clean_repo / "src.py").write_text("def add(a, b):\n    return b + a\n", encoding="utf-8")
    git(clean_repo, "commit", "-q", "-am", "refactor")
    second = promote(clean_repo, junit_path, TARGET)
    assert second.old == first.new and _ref(clean_repo) == second.new


@pytest.mark.parametrize("ref", ["HEAD", "main", "refs/heads/bad..name", ""])
def test_rejects_invalid_target_refs(clean_repo, junit_path, ref):
    with pytest.raises(PromotionRefused):
        promote(clean_repo, junit_path, ref)


def test_cli_exit_codes(clean_repo, junit_path, tmp_path):
    assert promote_main(["--repo", str(clean_repo), "--junit", str(tmp_path / "x.xml"),
                         "--target-ref", TARGET]) == 1
    assert promote_main(["--repo", str(clean_repo), "--junit", str(junit_path),
                         "--target-ref", TARGET]) == 0
    assert promote_main(["--repo", str(clean_repo), "--junit", str(junit_path),
                         "--target-ref", TARGET, "--min-tests", "0"]) == 2


def test_no_bypass_flags_exist():
    import promotion.atomic_promote as mod
    src = open(mod.__file__, encoding="utf-8").read()
    for flag in ('"--force"', '"--skip-verify"', '"--no-verify"'):
        assert flag not in src

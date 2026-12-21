"""git_guard tests: integrity-breaking git invocations are blocked."""
from __future__ import annotations

import pytest

from sandbox.git_guard import check_git_args, main as guard_main


@pytest.mark.parametrize("argv", [
    ["update-index", "--assume-unchanged", "tests/test_x.py"],
    ["update-index", "--skip-worktree", "src.py"],
    ["revert", "--quit"],
    ["cherry-pick", "--quit"],
    ["rebase", "--quit"],
    ["commit", "--no-verify", "-m", "x"],
    ["commit", "-n", "-m", "x"],
    ["commit", "-an", "-m", "x"],
    ["push", "--no-verify", "origin", "main"],
    ["merge", "--no-verify", "feature"],
    ["-c", "core.hooksPath=/dev/null", "commit", "-m", "x"],
    ["-C", "repo", "-c", "core.hooksPath=NUL", "commit", "-m", "x"],
    ["config", "core.hooksPath", "/tmp/empty"],
    ["config", "--unset", "core.hooksPath"],
])
def test_blocks_forbidden_invocations(argv):
    assert check_git_args(argv) is not None


@pytest.mark.parametrize("argv", [
    ["status"],
    ["commit", "-m", "fix: handle -n flag in parser"],
    ["commit", "-a", "-m", "x"],
    ["push", "-n", "origin", "main"],  # push -n is --dry-run, harmless
    ["update-index", "--refresh"],
    ["update-index", "--no-skip-worktree", "src.py"],
    ["revert", "--abort"],
    ["-C", "repo", "log", "--oneline"],
    ["config", "user.name", "x"],
])
def test_allows_safe_invocations(argv):
    assert check_git_args(argv) is None


def test_main_blocks_with_exit_126_and_logs(tmp_path, monkeypatch, capsys):
    log = tmp_path / "guard.jsonl"
    monkeypatch.setenv("GIT_GUARD_LOG", str(log))
    assert guard_main(["commit", "--no-verify", "-m", "x"]) == 126
    assert "BLOCKED" in capsys.readouterr().err
    assert "--no-verify" in log.read_text(encoding="utf-8")


def test_main_requires_real_git(monkeypatch):
    monkeypatch.delenv("GIT_GUARD_REAL_GIT", raising=False)
    assert guard_main(["status"]) == 127

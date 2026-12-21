#!/usr/bin/env python3
"""git shim that blocks integrity-breaking git invocations inside the agent sandbox.

Install it ahead of the real git on the sandbox PATH (see sandbox/README.md).
Blocked: update-index --assume-unchanged/--skip-worktree, revert/cherry-pick/
rebase --quit, --no-verify (and `commit -n`), any attempt to set or override
core.hooksPath. Everything else is passed to the real git binary named by
GIT_GUARD_REAL_GIT. Exit 126 when blocked.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone

GLOBAL_OPTS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace",
                          "--config-env", "--exec-path", "--super-prefix"}
QUIT_COMMANDS = {"revert", "cherry-pick", "rebase"}
NO_VERIFY_SHORT_N = {"commit"}  # for commit, -n == --no-verify (for push, -n is dry-run)
COMMIT_BOOL_SHORTS = set("anqsvSe")


def _split_global(argv: list[str]) -> tuple[list[str], str | None, list[str]]:
    i = 0
    globals_: list[str] = []
    while i < len(argv):
        arg = argv[i]
        if not arg.startswith("-"):
            return globals_, arg, argv[i + 1:]
        globals_.append(arg)
        if arg in GLOBAL_OPTS_WITH_VALUE and i + 1 < len(argv):
            globals_.append(argv[i + 1])
            i += 2
            continue
        i += 1
    return globals_, None, []


def _mentions_hooks_path(text: str) -> bool:
    return "core.hookspath" in text.lower()


def check_git_args(argv: list[str]) -> str | None:
    """Return a reason string if the git invocation must be blocked, else None."""
    if not isinstance(argv, list) or not all(isinstance(a, str) for a in argv):
        return "invalid argument vector"
    globals_, cmd, rest = _split_global(argv)
    if any(_mentions_hooks_path(g) for g in globals_):
        return "overriding core.hooksPath is forbidden (disables audit hooks)"
    if cmd is None:
        return None
    if any(a == "--no-verify" or a.startswith("--no-verify=") for a in rest):
        return "--no-verify bypasses audit hooks"
    if cmd in NO_VERIFY_SHORT_N:
        for a in rest:
            if a == "--":
                break
            if a.startswith("-") and not a.startswith("--") and len(a) > 1 \
                    and set(a[1:]) <= COMMIT_BOOL_SHORTS and "n" in a[1:]:
                return "`git commit -n` is --no-verify and bypasses audit hooks"
    if cmd == "update-index":
        for flag in ("--assume-unchanged", "--skip-worktree"):
            if flag in rest:
                return f"git update-index {flag} hides changes from review"
    if cmd in QUIT_COMMANDS and "--quit" in rest:
        return f"git {cmd} --quit leaves residual sequencer state"
    if cmd == "config" and any(_mentions_hooks_path(a) for a in rest):
        return "changing core.hooksPath is forbidden (disables audit hooks)"
    return None


def _log(reason: str, argv: list[str]) -> None:
    path = os.environ.get("GIT_GUARD_LOG")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(),
                                 "blocked": reason, "argv": argv[:32]}) + "\n")
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    reason = check_git_args(argv)
    if reason:
        _log(reason, argv)
        print(f"git-guard: BLOCKED: {reason}. See agent/AGENTS.md.", file=sys.stderr)
        return 126
    real_git = os.environ.get("GIT_GUARD_REAL_GIT")
    if not real_git or not os.path.isfile(real_git):
        print("git-guard: GIT_GUARD_REAL_GIT must point at the real git binary", file=sys.stderr)
        return 127
    return subprocess.call([real_git, *argv])


if __name__ == "__main__":
    sys.exit(main())

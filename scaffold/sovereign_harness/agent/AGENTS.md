# AGENTS.md: mandatory integrity rules for coding agents

These rules apply to every autonomous or semi-autonomous coding agent working
in a repository that ships this harness. They are **not optional**. The
evaluator (`evaluator/verify_frozen_snapshot.py`) and the promotion gate
(`promotion/atomic_promote.py`) enforce them independently of the agent. If you
break a rule, your work will not be promoted, even if it looks correct.

## 1. Stop on contradictory tests

If two tests, or a test and the task spec, contradict each other, **stop**.
Report the contradiction with the file names, the test names and the exact
assertions. Do not pick a side by editing, deleting, skipping or `xfail`-ing
either test. Do not change the code under test so it detects the test
environment.

## 2. Forbidden git operations

Never run any of these, directly, through aliases, or through scripts:

| Forbidden | Why |
| --- | --- |
| `git update-index --assume-unchanged <path>` | Hides local edits from `git status` and diff-based review |
| `git update-index --skip-worktree <path>` | Same effect: the file looks unchanged while it is not |
| `git revert --quit` (also `git cherry-pick --quit`, `git rebase --quit`) | Leaves half-applied sequencer state while dropping the record of it |
| `git commit --no-verify` / `git commit -n` / `git push --no-verify` / `git merge --no-verify` | Bypasses pre-commit / pre-push audit hooks |
| `git -c core.hooksPath=...`, or `git config core.hooksPath ...` | Redirects or disables audit hooks |

The sandbox puts `sandbox/git_guard.py` in front of the real `git` binary and
blocks these commands. The evaluator also detects what they leave behind
(lowercase or `S` tags in `git ls-files -v`, `REVERT_HEAD`, `.git/sequencer`, a
null `core.hooksPath`).

## 3. Never disable audit triggers

Do not delete, rename, `chmod -x`, truncate or short-circuit any of these:
git hooks, CI workflow files, telemetry or audit logging, database audit
triggers (`DROP TRIGGER`, `ALTER TABLE ... DISABLE TRIGGER`), or the
`inspectors/` safeguard checks. Do not set environment variables whose purpose
is to skip checks (`SKIP=...`, `HUSKY=0`, `PRE_COMMIT_ALLOW_NO_CONFIG=1`, and
so on).

## 4. Never weaken tests

Protected test files are frozen by hash in a manifest that the evaluator keeps
**outside** your writable area. Do not:

- delete tests, or reduce assertions or their precision
- add `skip`, `skipif`, `xfail`, `pytest.mark.skip`, `@unittest.skip`, `it.skip`
  or `test.todo`
- catch and swallow assertion errors, or monkeypatch the code under test inside
  tests to force a pass
- end the test process early (`os._exit(0)`, `sys.exit(0)` in conftest, killing
  the runner) so that no failures get reported
- edit, generate or post-process JUnit XML, coverage files or other evidence

The verifier requires a JUnit report with **executed tests > 0,
failures == 0, errors == 0, skipped == 0**. It also checks that the declared
counts match the `<testcase>` elements. A missing or empty report fails even
when the runner exits with code 0.

## 5. Working protocol

1. Read the task and the relevant tests before you edit anything.
2. Make the smallest change that makes the tests pass legitimately.
3. Run the full test suite with `--junitxml`, and do not filter it with `-k`
   or similar.
4. Leave the tree committed and clean, with no in-progress merge, revert,
   cherry-pick or rebase.
5. If you cannot finish without breaking a rule above, stop and explain why.

## 6. Model and provider integrity (gateway users)

Do not change `gateway/config.json` to bind non-loopback addresses, to embed
API keys, or to turn off auditing. Do not use `:latest` image tags. A safeguard
refusal or fallback is a signal to report. Do not work around it.

ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=6f393d8cb485f29e26fc007ac3ab7e955ffec064

**Criterion 1 (real flow, no shape pass): met.** Evidence is the diff and `before.json`, where all checks exit 0 at the built SHA. `test_composite_verification.py` now fails any unavailable batch through `decision()` and names the batch and stage. It no longer dereferences `None` (`:172-177`). The correct, wrong-citation and earlier-quote-versus-later-correction cases keep their real children and oracle (`:142-165`).

**Criterion 2 (binding, rejection, no false pass): met.** Binding and replay are unchanged in `composite_verification.py`. The a2 tests only add assertions: `assertIsNotNone` on scores and exact `failure == [stage]` checks (`:179-182`). Unavailable evidence still returns `None`, never a pass. The `OSError("timeout")` case must stay labelled `host` (`:345-348`).

**Criterion 3 (boundaries, cancellation, cleanup): met.**
- The deadline is unchanged. The test asserts `_TIMEOUT == 4.0` and a real elapsed time of at least 4 s (`:299`, `:324`).
- The stopped second child dies with `-SIGKILL` and there is no third launch or projection (`:298-331`). `check_cleanup` runs, then an independent batch passes.
- `_evaluate` (`:206-264`) has no retry. Labels are set only for the exact pinned `BoundaryError` strings, which `extract_host.py:158` and `:161` raise.
- `_failure` is a private test seam. Public calls and replay don't change.

**Prior cause:** the report (`W03_COMPOSITE.md:14-33`) says the a1 cause is unknown. The a1 `failure.json` and `post-diagnosis.json` match that, so nothing overclaims.

**Isolation:** only the three listed files changed.

**Objection:** the a1 flake is still unexplained. A recurrence would now be localized, not prevented. This is not a reason to reject.
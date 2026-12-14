ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=7243634192faf238ef0a59740c44b2e0f0a3f6ba

**Criterion 1: PASS.**
- `scoped_collector.py:243-270` takes an OS-assigned port, holds it with an exclusive probe, and starts a fresh private root.
- `_verify` (:94-114) pins the pins file, archive, unique member, installed binary and template hash (`_config`, :121-135) before each validate and launch.
- `_child` (:178-217) uses constants only, so there is no caller-supplied exec path or launch options. It starts the child suspended in a kill-on-close job and rejects a non-empty ledger folder.
- `_ready` (:228) and the scope entry at :264 expose the scope and sender only after the listener and PID are verified.

**Criterion 2: PASS.**
- The two role orders both give 40/16 (`before-test.log`, `before-contract.log`).
- The raw-recalculation log recomputes (17,9), (20,5), (3,2) from the retained JSONL and checks the hashes and the marker pair.
- The canary-absence sweep covers the whole root (`test_scoped_collector.py:162-164`).
- The owner 4318 listener is compared read-only, and the real CLI is never called.

**Criterion 3: PASS, with a gap.**
- Covered: failure cleanup (:253), config drift (:228 and the disk-drift test), unsafe paths, a child lost after readiness (:262), route restore, and an uncertain send made once (`owned.call_count==1`).
- Gap: nothing tests the child dying before listener readiness (`_ready`, :228).

**Security.**
- Environment is minimal and scratch-scoped; no secrets and no service or package changes.
- Only the scoped child is killed.
- Residual: the port is released briefly before launch (the PID check mitigates this), and the cleanup `finally` can mask the original error.

**Objections (non-blocking).**
- `before-fallback.log` and `before-no_duplicate_effects.log` come from a legacy probe, not this diff. Treat them as supporting evidence only.
- Add a pre-readiness exit test.
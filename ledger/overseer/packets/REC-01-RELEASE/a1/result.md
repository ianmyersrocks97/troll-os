# BUILT · REC-01-RELEASE a1

Branch `hive/REC-01-RELEASE-a1` at `aa4d611319c78bb86d1d86c70b270c06de6b2271`. EXTEND.
Changed `scaffold/transport/inspect_repair.py`, `scaffold/transport/test_lease_release.py`, `docs/REPAIR_LEASE_RELEASE.md`.

Ran `D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe -IB D:/hive-work/hx-resume-20261213/integration/scaffold/transport/test_lease_release.py <mode>` in isolated profiles. Logs beside this file.

1. `test` exit 1 before fix (`builder-baseline-test.log`), premature cancellation at lock, exit and invalid-ID rollback. Final exit 0, 3 checks (`builder-final-test.log`). Release waits for the unchanged worker lock and occurs once.
2. `security` exit 0, 2 checks (`builder-final-security.log`). Shared teardown failure, repeated and cancelled waiters, closed operations, rollback failure.
3. `contract` exit 0, 5 checks (`builder-final-contract.log`). Same-task AnyIO exit, scope cancellation, handoff, entry interruption and clean rollback. Intermediate entry message failure (`builder-entry-contract.log`, exit 1) corrected. In-memory leases only. Prior protocol tests reserved for coordinator. Engine and live acceptance NOT_RUN.

Scoped add, staged whitespace and exact-path checks, commit and final status exited 0. Clean tree. Wall 337 s from first timed worktree read through commit. Actual token counters and peak RAM/VRAM unknown, no telemetry available. Class A subscription unmetered. No paid API.

status: BUILT
branch: hive/A-02-a1
commit: 194469b6f9dc8e85621ccee9317e9f72a63d459f
changed: tools/audit_spawn_locks.py
failure class: none

Checks ran in integration. Logs are stdout only, no log files.

- python -IB tools/audit_spawn_locks.py test (0, 0.619 s)
- python -IB tools/audit_spawn_locks.py contract (0, 0.621 s)
- python -IB tools/audit_spawn_locks.py security (0, 0.612 s)
- git --no-optional-locks diff --cached --check -- tools/audit_spawn_locks.py (0)
- Guarded exact-path git add and commit (0 each), postcommit diff --exit-code HEAD for the file (0).

1. contract prints the three advisory references, ranges, fixes, resolved paths, versions, lines and direct parents. 17 of 54 JS locks across 10 targets pin 7.0.6 with 49 affected direct edges. Ten others pin 7.1.2. No runtime assessment or transitive reachability claim.
2. security verified pinned report/index, 24 receipts, 26 scans and 773 snapshots including supplements. git --no-optional-locks ls-files -z showed zero tracked JS locks. No patch applicable.
3. test checked inert clean, affected and malformed inputs and rejected unsafe relative paths. No acquired code or hooks were executed.

Tokens and peak resources unknown. Final check wall time 1.852 s combined. Full builder elapsed time unknown.

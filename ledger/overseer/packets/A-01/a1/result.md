# A-01 a1
- Status BUILT
- Branch hive/A-01-a1
- Commit 1055de947e7f4337138b80bbbe91bf8a50802e0b
- Changed tools/audit_raven_core.py only
- Failure class for build none. Raven runtime BLOCKED for unsafe installation.

Commands exited 0. Logs were stdout only, no log files authorized.
- python -IB tools/audit_raven_core.py test
- python -IB tools/audit_raven_core.py contract
- python -IB tools/audit_raven_core.py security
- Repeated each with identical stdout and measured each via stdlib runpy/tracemalloc.
- Guarded git add, git -c core.whitespace=cr-at-eol diff --cached --check, guarded git commit and git diff --exit-code HEAD, each scoped to tools/audit_raven_core.py.

1. Contract reconciles 41 direct requirements, 125 core versions and 275 lock rows. It prints versioned paths, marker edges, 19 optional groups and four excluded plugins.
2. Security reconciles 241 matches to 199 alias clusters. Core has 166 matches and 124 clusters including 8 critical. All 1,724 core wheel records carry SHA-256. Wheel bytes and target compatibility remain unproved. Windows Python is below 3.12, isolated Linux DBOS omits Raven, ToolHive and srt are absent, terms unresolved, S0-02 admission absent.
3. Test rejects nine invalid cases and checks a version split in memory. No install or Raven launch.

Token counters unknown. Wall time approximately 242 seconds. Peak traced Python allocations 9,540,483 bytes. Process RSS unknown.
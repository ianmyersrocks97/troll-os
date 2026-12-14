# W01-FLUSH a1 | BUILT | VERIFY | EXTEND W01

Branch hive/W01-FLUSH-a1, commit a632536c06349a5bc483ec9f81d89dba22a53755.
Changed reports/W01_OWNERSHIP.md and tools/check_ownership_map.py.

1. Compared original W01 (876b413d852f) and W01-FLUSH (e2cdaecbd8ed) by full SHA-256 and JSON equality after accounting for provenance, runner file hash and _attempt_tokens hash. All HIVE records and both inputs preserved.
2. Committed diff changes only report provenance and PACKET, PIN, REPORT. All 26 owners, 80 symbols, ranges, contracts and controls unchanged. Staged whitespace check exited 0.
3. Local checks confirmed 7 continuation files and 15 definitions against bytes and AST. Test and security rejected all 13 controls, including altered source and ownership metadata. Runtime NOT_RUN.

Logs relative to ledger/overseer/packets/W01-FLUSH/a1/
- python -IB tools/check_ownership_map.py test exited 0, builder-test.log
- python -IB tools/check_ownership_map.py contract exited 0, builder-contract.log
- python -IB tools/check_ownership_map.py security exited 0, builder-security.log

Failure class none. Actual input/output tokens, total wall time and peak RAM/VRAM unknown, no complete session counters available. Class A subscription, per-call cost unmetered.

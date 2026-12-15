# W20-SOURCE a3 result
status: BUILT
branch: hive/W20-SOURCE-a3
commit: 03835d590337ea3b47bb6772a8fb2784e0ceb5d4 (base a92aeed970ec56e329bd57176bbf7511f1921719)
changed: os-image/scripts/check_source_identity.py, os-image/tests/test_source_identity.py, reports/W20_SOURCE.md
start: a2 delta.patch (sha d5511f07...) applied, failure.json sha verified; branch clean after commit.

commands (all exit 0, Windows Python 3.11 -IB, logs in this packet):
- test     builder-test.log     ~1s
- contract builder-contract.log ~0s (output sha 8fddf103... unchanged, 75 reads, 107,225,483 bytes)
- security builder-security.log ~67s, 28 tests

criteria:
- C1/C2 unchanged from a2 (contract bytes identical; decision all false).
- C3 reviewed(): split into review_record, review_header, merge_record, entry_set; typed and exact-reason. Exit must be int 0 (false/0.0/"0" refused); entry LF digests pinned independently (DEV_LF), so forged self-consistent entries fail. Direct plus replayed tests for both lanes, every check in both stages, roster, ids/commits (reordered, swapped), revision, header/family/model/build, entry set, bytes/mode/blob/line endings, lane swaps.
- Historical manifest guard now reached (reordered, rehashed, same-length manifest).
- Omissions: harness makes each require() guard and each conjunct vacuous in an in-memory copy (132 variants) and reruns the retained negatives: 132 caught, 0 missed, control passes (builder-security.log). First run missed 36; closed with exact-reason tests (primitives, read, historical, comparison, subject, measure, contract).

production changes (no config switches): reasons on every require; read() short-read no longer loops; added historical total reason; reviewed() hardening above.
limits: omission harness covers require() guards and And-conjuncts only, not chained comparisons or all() internals. Peak RAM, token counters unknown.
failure class: none.

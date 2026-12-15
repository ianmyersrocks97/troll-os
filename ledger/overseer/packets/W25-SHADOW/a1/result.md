BUILT | hive/W25-SHADOW-a1 | 0d165893099d3abb43da0fd913d4fb0e37e48076
Changed scaffold/durable/extraction_shadow.py, scaffold/durable/test_extraction_shadow.py and reports/W25_SHADOW.md.

From D:/hive-work/hx-resume-20261213/integration the command for each mode was
`wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/durable/test_extraction_shadow.py <mode>`.
Logs relative to ledger/overseer/packets/W25-SHADOW/a1/.

1. test exit 0, builder-test.log, 9.007 s. D1 wrong valid quote. Development first/last/correction scored 2/4/6 of 6. Frozen correction scored 10/10 vs baseline 4/10. Six wins, four ties, zero regressions or unknowns. 38 real launches in 4.481 s. Report contains paired outcomes and costs.
2. test also verified document-only pipes, W03 exact offsets, 38 fresh replay checks without launch, tamper rejection and direct fallback. contract exit 0, builder-contract.log, 2.334 s. Invalid input, ties, loss and missing-score controls passed. No activation or adoption.
3. security exit 0, builder-security.log, 0.693 s. STOP and pin controls, actual second-child cancellation, reaping and scratch checks passed. No sealed, model or live work.

Commands totaled 12.034 s. No failure class. HIVE model tokens and paid API calls zero. Builder token counters, total session wall and peak RAM/VRAM unknown, no telemetry available. Development only, pending independent review.

# W13-TRACK a1

BUILT on `hive/W13-TRACK-a1` at `01fd9e827e0746d5c6ea69eb6bf9efa488c71e2f`.

Changed `scaffold/runner/expression_track.py`, `scaffold/runner/test_expression_track.py`, `reports/W13_TRACK.md`. Staged whitespace check exited 0. Clean branch.

Commands ran at the assigned root. Logs below are relative to `ledger/overseer/packets/W13-TRACK/a1/`.

1. `python -IB scaffold/runner/test_expression_track.py test` exited 0 in 12.820 s. `builder-test.log` covers Fern, Rami, Wisp and changed Fern input. Independent GLB and PCM checks matched 243 keys over 174,123 samples with maximum time error 0.00246 samples. Smoothing leads first activity by 38-41 ms. Intensity only.
2. `python -IB scaffold/runner/test_expression_track.py security` exited 0 in 13.546 s. `builder-security.log` covers W04, stale grants, pause, interruption, STOP and revocation. No additional speech on replay. All runs cleaned private scratch.
3. `python -IB scaffold/runner/test_expression_track.py contract` exited 0 in 7.659 s. `builder-contract.log` covers 37 corruptions including role swap, reversed weights, three-key delay and malformed files. Independent W08 fallback matched 16,000 samples.

No outstanding builder failure. Initial observer mishandled the Windows executable argument and was corrected in the test. Final suites took 34.025 s total. Full builder wall time, token counts, peak RAM and VRAM are unknown because no task meters were available. No paid API, release or live action. Independent review pending.

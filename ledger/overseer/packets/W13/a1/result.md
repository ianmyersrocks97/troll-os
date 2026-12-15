BUILT | W13 a1 | hive/W13-a1 | 90a1a8ec8af8c4747bd192d8ab5fbb1514252a71

Changed scaffold/runner/character_recording.py, scaffold/runner/test_character_recording.py and reports/W13.md. Local commit only. Clean checkout. Independent review pending.

Run python -IB scaffold/runner/test_character_recording.py followed by each argument below from the assigned integration root. Logs under ledger/overseer/packets/W13/a1/.

- test exited 0 in 14.297 s, builder-test.log. Criterion 1 produced four distinct REC rows, three isolated roles, changed Fern cue, 239 frames, 174123 unchanged samples, exact W08 edit. Two W06 reads observed +760 host render frames and zero skipped or output delta. No OBS recording.
- contract exited 0 in 7.940 s, builder-contract.log. Criterion 2 verified independent geometry, RIFF, index and PCM. 24 controls refused including a 100 ms mouth delay. Only checked positives used WinMM. Earlier contract exits 1 in builder-contract-first.log and builder-contract-second.log corrected a smile reference and identical audio in the attempted substitution.
- security exited 0 in 9.091 s, builder-security.log. Criterion 3 confirmed W04 denials, STOP, expiry, interruption, explicit recovery, failed and approved audio edit paths, teardown. No partial output or native retry.

No outstanding failure. Three successful suites totaled 31.328 s. Whole builder wall time, model token counters and peak RAM/VRAM unknown, no instrumentation. No playback, release, live route or memory service.

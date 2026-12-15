BUILT | HI-02 a1 | hive/HI-02-a1 | a354b3e94247672dd4367d9102519fa3fe7a1c0e

Added scaffold/durable/test_recovery_decision.py and reports/HI02_RECOVERY.md only.
Final commands and logs under ledger/overseer/packets/HI-02/a1

- python -IB scaffold/durable/test_recovery_decision.py test | 0 | builder-test.log | 38.270 s
- python -IB scaffold/durable/test_recovery_decision.py contract | 0 | builder-contract.log | 14.397 s
- python -IB scaffold/durable/test_recovery_decision.py security | 0 | builder-security.log | 22.068 s

1. Test and contract logs show direct cancellation, one effect, direct fallback and duplicate checks. Uninterrupted and exit-83 Store jobs retained one receipt, 40 rows and zero prefix repeats. Fresh hosts 4372 and 8660.
2. Test log shows explicit retry of HX-W05-099ea6153b0e57c0a73708af. No launch while cancelled. c1-c4 unchanged, invocation 5 interrupted, c6 passed, one receipt. Fresh replay identical. Security log covers closed stdin, missing grant, wrong nonce, 20 further denials and 9 baseline refusals. Both repeated grants refused in test. Expected child exit 17.
3. Report retains DBOS and direct_step. No measured gap on this fixture. TGT-05 BLOCKED, challenger and model NOT_RUN. No activation or rollback.

Initial PID assumption refused the handoff before launch. Corrected for the Windows launcher and reran all groups after whitespace cleanup. Final check wall 74.736 s. Total builder time, token counters, peak RAM/VRAM and GPU minutes unknown. No paid API. Subscription unmetered.

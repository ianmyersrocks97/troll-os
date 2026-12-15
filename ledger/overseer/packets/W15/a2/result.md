# BUILT | W15 a2

Branch `hive/W15-a2` at `36cebf5258a8b4d25a45f6903dd3375e4c8904db`. Only `scaffold/workspace/test_workspace_journey.py` and `reports/W15.md` changed. Local development only. Activation NOT_RUN.

Run `python -IB scaffold/workspace/test_workspace_journey.py` with each argument below. All logs are in `ledger/overseer/packets/W15/a2/`.

1. `test` exited 0 in 86.719s, builder-checkpointed-test.log. All 15 labels and markers, wrapping, paging, settings, live resize, held and verified restarts passed. Guide and contrast measurements in report.
2. `contract` exited 0 in 18.531s, builder-checkpointed-contract.log. Direct fallback and historical Glass passed, six mutations refused. Test also verified one R1 binding, receipts, all five ZIP members and two usage rows. Status constants documented.
3. `security` exited 0 in 104.765s, builder-checkpointed-security.log. Hold, cancellation, missing ledger and substitute ZIP blocked. Repeated Do advanced only the submission timestamp (+21s). Other rows, attempts, effects, results and receipts matched.

Initial `test` exit 1 in builder-test.log hit the Pilot deadline at Pack. Initial `contract` exit 0 in builder-contract.log. Split the harness at durable checkpoints without extending either deadline. Final groups ran sequentially, 210.015s total with 1,065 stable pins and cleanup.

Prints Store input, cached and output tokens each 0. Builder token counters, subscription cost, overall wall time and RAM/VRAM peaks unknown, no meter available.

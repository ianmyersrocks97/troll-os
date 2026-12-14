# HI-02 | Windows incumbent recovery

**EXTEND** the W05 and W06 tests. One real DBOS workflow per fixture, one
HIVE Store per job. The incumbent and its policy are unchanged. LongHorizon
`fb7e1b677d85` remains unadmitted with unresolved dependencies. Candidate
and model routes are **NOT_RUN**.

## Observations

| Path | Contexts | Repeated accepted steps | Receipt step entries | Publications / files | Elapsed |
|---|---:|---:|---:|---:|---:|
| Uninterrupted | 1 | 0 | 1 | 1 / 1 | 8.266 s |
| Worker exit 83, fresh host | 2 | 0 | 2 | 1 / 1 | 13.156 s |

Single observations from first reservation through verified completion,
including fault handling and fresh interpreter startup, excluding replay.
Both replays preserved history, effects, checkpoints and receipt identity.
The 4.890 s difference does not estimate typical overhead.

Host 19532 paused worker 26720 after create-only publication with four
steps complete and `store_receipt` in flight. The host checked the pinned
bridge's c1–c4 step lists and hashes. It opened the pinned public shop
database read-only and immutable, counted 40 customer rows and cross-checked
the fixed count query. The stub receipt reports SQL and a match flag only.
The host compares SQL exactly and never executes receipt text.

Before releasing the crash, the host recorded the assessment, input and
job bindings, receipt hash, file ID, timestamp, usage and first attempt in
Store. Only the metadata digest crossed stdin. Host 8588 reopened Store,
checked that digest, called `Driver.renew` and used the bounded summary to
identify the same workflow. It repeated the independent checks **before**
DBOS launch. Worker 14508 reconciled the identical file. HIVE recorded
attempt 5 interrupted and c6 passed with the receipt hash. DBOS diagnostics
showed four then five completed steps. Store retained both attempts, zero
debit, the 8,192-unit allowance and no total cap.

Nine negative cases refused a wrong context, workflow, job, input, producer
flag alone, rehashed wrong count, c4 drift, receipt drift and wrong query
with a positive verdict. Only detached test views changed. Separate W05
cancellation stopped before publication despite exit 0. Windows handles
confirmed worker and grandchild exit with the unrelated control still alive.

## Reproduction

From the checkout root run `python -IB scaffold/durable/test_context_recovery.py`
with each argument below. All exited 0. Logs under
`ledger/overseer/packets/HI-02-BASE/a1/builder-<argument>.log` include hashes
and process IDs. Store directories there and private W05/a1 directories
share the workflow ID. Each rerun allocates new IDs.

| Argument | W05 workflow | Store job |
|---|---|---|
| test | HX-W05-7388881672387385b6052f06 | f6278154fdae4b9d8329191ab2f5c760 |
| contract | HX-W05-b4a8f5ea7027c7a261da3ae9 | 8425d2d1b097449d93e2b4c4144fcdf8 |
| security | HX-W05-ac2da9fe39d38dfe7de3f2d4 | e37d610fd583491f9febdc46a8cfda04 |
| security cancellation | HX-W05-04a0bf7b3386175ccae30e08 | W05 only |

The trusted test supervisor survives. The digest checks continuity, with
no authentication against a malicious local writer. Only private SQL
fixture completion uses Store's `PROMOTED` state. No production controller,
planner, release, remote effect or host-loss recovery was exercised. Stub
token counters are null. Peak RAM, VRAM and GPU minutes were unmeasured.
No paid API call ran.

# HI-02 | Retain DBOS and the direct runner

**KEEP_INCUMBENT.** The installed Windows workflow resumed at the first
unfinished step in both interruptions. Neither lost nor repeated any of the
four accepted steps. [TGT-05](../receipts/targets/TGT-05.json) stays
**BLOCKED**. LongHorizon-Harness at `fb7e1b677d85b8dd7a03368f6c7d976c1d0c54bd`
was **NOT_RUN**. Its fresh-context component would duplicate the specific
recovery behavior tested here. This says nothing about other planning tasks.

## Observations

**EXTEND** test coverage only. The Windows controls use the unchanged HI-01
runner tests and [HI-02-BASE](HI02_BASELINE.md) launcher. Each workflow
answers the same customer-count question against the pinned public SQL
fixture. A host independently counted 40 rows and checked the fixed query.
SQL from receipts is never executed. The fixed stub route remains **NOT_RUN**.

| Workflow and fault | Controller PIDs through completion | HIVE calls / successful steps | Repeated accepted steps | Publications / receipts | Seconds through verification |
|---|---|---:|---:|---:|---:|
| Uninterrupted `HX-W05-26d8cbe31dd2ac79e943e94e` | 28232 | 5 / 5 | 0 | 1 / 1 | 5.828 |
| Exit 83 after publication `HX-W05-fe8969414bdc4c16da791592` | 4372, 8660 | 6 / 5 | 0 | 1 / 1 | 13.063 |
| Cancel before publication `HX-W05-099ea6153b0e57c0a73708af` | W05 driver via 17048, retry 29148 | 6 / 5 | 0 | 1 / 1 | 10.968 |

Each row is one observation. The first two timers start with the first
reservation. The third starts before allocation and includes a 350 ms idle
check, pin verification and a fresh authorization. Replays are excluded.
No timing or quality comparison to a challenger is available.

* The uninterrupted Store job used one attempt. The crash job used two,
  with one forced worker exit and one fresh context. The first host observed
  the receipt before releasing the crash. Store bound the original job,
  inputs and accepted prefix. `Driver.renew` retained its 8,192-unit allowance
  with zero lifetime debit and no total cap. Worker 8052 reconciled the
  identical file left by 3408. Replay changed nothing.
* In the separate W05 case, one deliberate cancellation stopped worker
  7880 and grandchild 25452 before publication. W05 checked live handles
  and an unrelated control, then closed the control. Exit 0 accompanied
  `CANCEL`. The pending job held four DBOS completions, one launch log,
  no receipt and invocation 5 in flight. It stayed unchanged during the
  observation window and up to explicit re-entry. Worker 26224 retried
  only `store_receipt` once. Invocation 5 became `INTERRUPTED`. Successful
  invocation 6 named `c6.json` in history. The earlier coordinator probe
  expected c5 by mistake. All four earlier checkpoint hashes survived.
  A separately authorized replay in controller 26356 preserved HIVE state,
  operation evidence, effect log, checkpoint hashes, receipt bytes, file ID
  and mtime. Neither replay added a HIVE invocation.
* HI-01 exercised one real Windows child through `run_order` and
  `direct_step`. A single guard cancellation after the sleep marker left
  one effect and one blocked attempt receipt, with 0.078 s from cancellation
  to receipt. The direct fallback ran synthetic build and review children
  once each and correctly failed for lack of a verifier verdict. Timeout,
  failure, duplicate receipt and authority checks also held. Git and worktrees
  were simulated. This measures single-step control only.

## Explicit retry boundary

The private test host stays up. It records allocation identities before
running W05 and binds a 60-second, one-use intent to the exact action, job,
owner, attempt, wrapper and observed evidence. Only the live host sends
the nonce, intent hash and launcher PID over stdin. An initial test refused
the handoff because the virtual-environment launcher can be the immediate
parent. The successful retry checked launcher 7268 separately from controller
29148 and verified host ownership against the private intent.

Before calling the unmodified W05 demo, the fresh controller independently
reopens the reserved files and reconciles the task, SQL fixture, inputs,
cancelled worker IDs, checkpoint contents and hashes, HIVE history, effects
and absent receipt. It checks the sole private DBOS workflow and compares
its inputs and operation outputs to locally constructed wire bytes without
unpickling stored values. DBOS diagnostics cannot grant HIVE authority.
The controller consumes the matching grant by exclusive creation before
launch. The surviving host independently checks the resulting evidence.

Closed input, missing intent, wrong nonce and reuse of either consumed grant
were refused in new processes (expected exit 17). The security fixture
`HX-W05-631e387d085e153e6e562a87` stayed cancelled with one launch. Twenty
further checks covered revoked and expired intent, wrong owner, action,
job or attempt, producer-only and changed evidence, alias, foreign receipt,
STOP and other invalid views. W05 actually substituted an empty DB file
before starting. Other file corruptions used detached views. STOP was
simulated at the gate only. W05 retains its real in-flight stop polling.
The original nine crash reconciliation refusals also passed.

This is a trusted single-host test. The intent assumes private directories
and no hostile local writer. No automatic revival, persistent retry policy,
host-loss recovery, external effect, production controller or release
authority was exercised. DBOS can recover pending work **on launch**.
A user cancellation never grants permission to relaunch.

## Reproduce and decide

From the assigned Windows integration root with system Python 3.11, run

```
python -IB scaffold/durable/test_recovery_decision.py test
python -IB scaffold/durable/test_recovery_decision.py contract
python -IB scaffold/durable/test_recovery_decision.py security
```

All three exited 0. See `ledger/overseer/packets/HI-02/a1/builder-<group>.log`
for fresh process IDs, timings and hashes. Each run reserves new private
fixtures. The wrapper SHA-256 was
`7a5be4293a67d5d010640b4d29b87238adb6b0a2edf842518e03fd12815bf51f`.
The checks pin the W05 preflight, interpreter, lock, eleven RECORDs, count
178 wheel metadata entries and use the existing 112-file bridge manifest.
They do not establish independent upstream provenance. The tests used no
paid API or model. Token counters, peak RAM, VRAM and GPU minutes are
unknown. No budget reset was observed in the Store control. The separate
cancellation fixture has no Store budget experiment.

[Admission criteria](HARNESS_ADMISSION.md#hi-02-recovery) require reopening
if fresh-context loss reproducibly causes a wrong next step, lost progress
or repeated accepted work on identical interrupted W05 fixtures. Keep the
candidate quarantined pending that gap, verified build and runtime closure,
terms review, isolation and bounded resources. Its 504 historical advisory
matches concern evaluation dependencies. The root build remains unresolved.
Require improved independent S0-04 completion, zero repeated accepted
steps, one receipt, no lifetime budget reset, measured recovery, tested
fallback and independent review. Authenticated-engine and isolated VERIFY
evidence remain outstanding. No challenger ran, no switch occurred and
candidate rollback remains untested. With the added tests switched off,
the original runner, Store, policy, DBOS pipeline and checkpoints are unchanged.

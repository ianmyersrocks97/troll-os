# W09 development checks

**EXTEND** the durable verification step through [checked_families.py](../scaffold/durable/checked_families.py).
The [W01 owners](W01_OWNERSHIP.md), [W02 catalog](W02_CATALOG.md) and
[W08 independent workflow](W08_NATIVE.md) stay in place. These are deterministic
checks of proposed answers on Windows. No routing, registration or publication changed.

## Run

Use Windows system Python 3.11.9 at `D:/hive-work/hx-resume-20261213/integration`
with the approved W03 dependencies and private preflight packets present.

```powershell
python -IB scaffold/durable/test_checked_families.py test
python -IB scaffold/durable/test_checked_families.py contract
python -IB scaffold/durable/test_checked_families.py security
```

The final builder runs exited 0 for all 14 tests. The four trial tests took
37.586 s, four contract tests took 17.275 s and six security tests took 9.474 s.
The [driver](../scaffold/durable/test_checked_families.py) exercises the host directly.
Private logs are in `ledger/overseer/packets/W09-DEV/a1/builder-<mode>.log`.
Run each group with the same branch and pins. An absent dependency or STOP
prevents a valid pass. To revert, omit this development adapter and use the
unchanged W03 and W08 tests independently.

## What ran

| Case | Observation | Negative control |
| --- | --- | --- |
| HIVE-156 | The public customer count was **40** for both allowed count forms. Each earned 1.0 from the real [Inspect scorer](W03_INSPECT.md). | The allowed subtraction returned **39** in the same one-cell shape and scored 0.0. |
| HIVE-429 | Both approved document orders scored 1.0 with their own fact offsets and null missing fields. | Citing a real claim or omitting the fact scored 0.0. |
| HIVE-429 conflict | A separate synthetic document repeats both cities as office names. [W03-EXTRACT](W03_EXTRACT.md) accepted both conflicting city spans in reverse order. | Omitting one required span or citing the matching office text fails. This direct scorer control has no Inspect metric. |
| HIVE-173 | The correct trace explanation and selected accepted repair passed with fresh [W03-TEST](W03_TEST.md) evidence. | Moving the cause by one line or explaining the stale-stage cleanup race failed even with a passing repair. |

HIVE-156 uses W03's exact ASCII grammar before the host invokes the pinned
`sqlcheck.check`. The checker uses a read-only URI, query-only mode, SQLite
authorizer and step limit. The adapter checks the measured rows against the
accepted expression and requires agreement with the separate decorated scorer.
It checks the fixture hash and refuses journal, WAL and SHM sidecars. The seven
Inspect trials grade supplied answers directly, without running a solver or model.

## Historical trace and repair

The coordinator's measured frame is pinned in `W09/a1/s9-trace.json`
(SHA-256 `b833e4a4851e2df2df206f64236e3c86a4fa95ddc4f5a08eceba8e01bea200da`).
The failing assertion is in `test_receipt_effect.py`, line 38,
`Publication.test_replay_and_conflict`. It expected Conflict on a second work ID.
The former `receipt_effect.py` line 70 validated an existing receipt against the
incoming ID. That made a complete receipt look invalid. Line 75 renamed it as
partial and freed the destination. In the repaired writer, lines 87–93 validate
the stored data independently, recognize exact replay and raise Conflict for a
different valid receipt. Only a proven prefix is recoverable.

The typed choice pins that frame, module, cause location, diagnosis, remedy,
both revisions, repaired writer hash and test hash. It selects a known change.
W03 reruns the same test bytes (LF SHA-256
`441f9f7a1fdbb98cfb504c3cbd295d78f1131e917170a443597a38c8b2280a6f`) on both
writers under **HIVE-167**, policy `w05-receipt-conflict-v1`. The host checks
both complete report hashes and exit codes before judging the HIVE-173 choice.

| Writer revision | Exit | Assertions | Links | Renames |
| --- | ---: | ---: | ---: | ---: |
| `4c00967e87a87ce4ae0ec2e1d6af29be9cfdf494` | 1 | 3 | 2 | 1 |
| `3b7f94fac0e037a74a08b2287929e246251d2780` | 0 | 6 | 1 | 0 |

## Host boundary

1. The trusted host keeps a private random 32-byte key. Call
   `prepare(work_id, case, binding_key=key)` before submission. Use 1–80 ASCII
   letters, digits, hyphens or underscores and one constant from `SQL`, `CITY`,
   `REORDERED`, `CONFLICT`, `TRACE`. The immutable request binds the exact source,
   family, policy, work ID, fresh nonce, monotonic issue time and adapter digest.
   Its 180-second lifetime bounds this single-host development check.
2. Call `verify(request, out, binding_key=key)`. Only the nonce echo in
   `out["request"]` and the completion (up to 2,048 characters) or fixed trace
   fields from the driver's `CASE` are producer data. The host owns references.
   Each verification derives a fresh child key and authenticates the W03 verdict
   before binding the entire proposal and evidence. Keep all evidence private.
   A measured negative has `passed=False`. Invalid, expired or unavailable
   evidence yields `None`.
3. Call `replay(verdict, request, out, binding_key=key)` for the original pass.
   It verifies the bound decision, exact inputs, host pins and lifetime without
   reissuing SQL, a child command, a producer request or a publication. A new
   evaluation calls `verify` and obtains new child evidence.

Only the original W03 adapters launch children. Inspect retains its 50-second
limit and the fixed Git and regression children have five-second waits. The
driver checks child completion and disposable scratch removal, including a
forced wait failure on a real regression child. The controls cover malformed
answers, forged scores, stale tags, swapped evidence, changed pins, unknown
policy, expiry, STOP and unavailable checks.

The trusted local host, stable installation, key custody and exclusive driver
are assumptions. There is no submitted code execution, fresh agent diagnosis,
newly applied patch or inference result. S0-04, W07, a true sandbox, live
activation and sealed evaluation remain separate and **NOT_RUN** here.

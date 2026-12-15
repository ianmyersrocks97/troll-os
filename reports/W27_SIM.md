# W27-SIM | Offline resource scenarios

**EXTEND** W19's same-host checksum comparison and W26's inert quarantine
measurements. The experiment reuses their reviewed observations. All work is
synthetic. Real contributions, attribution and credit are **zero**. Production
activation, trusted cross-owner operation, public isolation, W23 and release
are **NOT_RUN** here.

## Scope and assumptions

The pinned W02 catalog keeps HIVE-597's prohibition on duplicate or synthetic
credit, HIVE-598's independent provenance requirement and HIVE-599's scenario
scope. ALT:HIVE-535 remains a conditional alias proposal. The ordinary HIVE-535
replay row is distinct. HIVE-624 is unregistered by this work. No owner,
registry, runtime or policy changes.

Before comparing paths, define one **dimensionless tick** per recorded attempt
or operation, plus one per started 128 bytes of each of two aggregate counters,
rounded separately in each group. The counters are W19 input and local copies,
or W26 inspected input and staged bytes. For example, six attempts with 9,600
input bytes and no copies use 6 + 75 = 81 ticks. Keep pipe and work bytes out
of this formula because they overlap payload. Keep measured durations separate.
The weights and budgets are invented sensitivity controls. They describe
neither energy nor real operating cost. Compare only identical workloads
within a trial. W19 and W26 have different operations.

One group is one W19 arm across both input orders, one W19 recovery case or
one W26 test group. Limits are 48 operations, 49,152 input bytes and 32,768
local bytes per group, at most 688 ticks. Allow 48 references to at most
12 groups and a budget of 0 to 8,256 ticks. A repeated reference adds nothing.
A separate measured run still consumes resources. A missing byte counter
leaves only a known subtotal. Total, remaining budget and shortfall are
unknown. A changed or absent required record stops the entire comparison.

## Reviewed inputs

The fixed W27 capsule `ledger/overseer/packets/W27/a1/s9-inputs.json`
(SHA-256 `90b702614b588d1c58401a06a081830839aa3479cd49c11ab04f5f4d06d9f7bf`)
binds the following Codex builds, Claude ACCEPT reviews and protected merges.

| Trial | Before, build | After, integration |
| --- | --- | --- |
| W19-PAIR | `720153d0f62b61dfe2731af9d84653423fba64cd` | `9bff54a44209007080f6ece62bce3e3042949b78` |
| W26-QUARANTINE | `de0e2f17182261598f023140968d8113f2f57735` | `efe0c94d607dbbf61fe9407f5140e5fcf6eeb2be` |

The checker pins the catalog and capsule before use, hashes each integration,
review and protection record, checks all nine commands and recorded checksums
in each phase, then verifies the six test, contract and security logs per trial
by length and SHA-256. Commands remain inert. The coordinator checked ancestry
and rehashed the other logs. This calculation never opens those logs, the old
Stores or receipts. The protection records retain an unresolved VANTA location.
Review covers local development only. Historical preflights using bare Python
leave interpreter identity uncertain. Stable local files and the coordinator's
capsule are trust assumptions. This cannot detect host compromise.

## W19 observations

Each arm used the same two ordered sessions, AB and BA. A is the byte sequence
0 through 127. B is 0 through 255 repeated 12 times. The fixed file_checksum
operation and SHA-256 of those exact bytes define two content keys. The trial
checked each result locally. Each session completed both inputs and cancelled
a second dispatch of its first input. Each arm had six attempts, four receipts,
two cancellations and zero unexpected errors. Input includes 6,400 completed
and 3,200 cancelled bytes. Each phase recorded eight accepted observations
and eight unchanged replays. The two phases repeat the same content.

The tables use the two pinned test logs directly. Historical report and review
figures differ from these logs. All bytes are per arm.

| Phase | Path | TX | RX | Pipe | Work | Input | Copied | Ticks |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Before | Direct | 15,875 | 3,549 | 19,424 | 12,706 | 9,600 | 0 | 81 |
| Before | Copy | 15,876 | 3,550 | 19,426 | 12,706 | 9,600 | 17,639 | 219 |
| After | Direct | 15,873 | 3,550 | 19,423 | 12,706 | 9,600 | 0 | 81 |
| After | Copy | 15,877 | 3,555 | 19,432 | 12,706 | 9,600 | 17,642 | 219 |

Work exceeds input by 3,106 bytes in every arm. Pipe also includes setup and
shutdown traffic. Its excess over work ranges from 6,717 to 6,726 bytes.
Copy adds one local pass over opaque traffic, 138 modeled ticks in each phase.
These bytes do not represent extra user work or extra traffic on a remote link.

| Phase | Path | Setup ms | First ms | Warm ms | Cancel ms | Close ms | Segment sum ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Before | Direct | 1018.31 | 2357.58 | 3044.79 | 2525.22 | 34.60 | 8980.50 |
| Before | Copy | 993.45 | 3641.71 | 3436.83 | 2487.84 | 33.28 | 10593.11 |
| After | Direct | 1034.26 | 6008.79 | 4672.93 | 4492.30 | 39.94 | 16248.22 |
| After | Copy | 1099.68 | 14081.99 | 4746.66 | 4541.93 | 33.89 | 24504.15 |

These sums use exact logged decimal segments. Setup includes pairing. First
and warm include local verification and publication. Copy took 1,612.61 ms
more before and 8,255.93 ms more after across the five segments. Four sessions
per phase on one host cannot isolate causation or predict remote performance.

Each contract recovery dispatched A twice, once on a lost peer and once on
a fresh pairing. The stale answer failed. Two attempts consumed 256 input
bytes and produced one receipt. The known subtotal is four ticks. Separate
copy, pipe and timing figures for recovery are absent. Recovery adds no new
input. Across the four arms and two recoveries there are 18 historical
completions of just two inputs. Changed sessions, forwarding, retries and
fixture labels cannot establish independent contributions. Cross-peer,
pressure, cancellation, withdrawal, expiry and stale controls are separate
denials. Their full resource counters are unknown.

## W26 observations

| Phase | Group | Operations | Input B | Staged B | Verify ms | Trial s | Wall s | Ticks |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Before | Test | 8 | 1992 | 1314 | 48.257 | 0.155 | 2.388 | 35 |
| Before | Contract | 22 | 664 | 1314 | 15.092 | 0.128 | 2.282 | 39 |
| Before | Security | 48 | 25772 | 650 | 366.843 | 0.500 | 2.626 | 256 |
| After | Test | 8 | 1992 | 1314 | 49.170 | 0.248 | 2.969 | 35 |
| After | Contract | 22 | 664 | 1314 | 15.861 | 0.161 | 2.936 | 39 |
| After | Security | 48 | 25774 | 650 | 370.398 | 0.503 | 2.703 | 256 |

Per phase, two prior sightings yielded a 586-byte inventory. Three inspections
of a 664-byte archive cover interruption, reauthorization and unchanged replay.
Two gateway calls produced one inert quarantine import, subsequently withdrawn.
A test signature supplies no independent author proof. Neither negative group
imported anything, including the 24 signed hostile cases in each security run.
Verification time overlaps trial and wall time. No per-rejection timing or
lasting admission can be inferred. These controls consume 39 and 256 ticks
despite zero imports. Pack inspection supplies no checksum observation.

## Sensitivity and limits

- At an invented budget of 81 ticks, direct has zero remaining and copy is
  short by 138. At 219, direct retains 138 and copy exactly fits. No budget
  changes authorization. With no workload, all 32 of a 32-tick budget remain.
- Four references to one direct arm under changed request or session flags
  leave 81 ticks, four historical observations and two distinct inputs.
  Competing ownership claims reject the comparison in either order.
- A hypothetical hold for missing proof or consent, pressure, partial output,
  failed verification, withdrawal, stale evidence, signature alone or closed
  gates leaves measured effort visible and removes the affected sample from
  output comparison. A duplicate cannot clear a hold. The twelve measured
  groups together have a 1,268-tick lower bound and unknown total.
- The two experiments measured no useful live workload, energy, peak memory
  or market value. Test sensors, test keys and same-host controls establish
  no trust across owners. No pack execution, device, service, persistent
  record, real acceptance, reward, settlement or release follows.

## Local verification

Run `python -IB tools/test_contribution_scenarios.py` with exactly one mode.
All three exited 0 on Windows Python 3.11.9. **test** reconciles the two phases
against independent rational sums and fixed observations. **contract** checks
1,210 short sequence and budget cases in both orders, 108 boundary combinations,
the full cap and missing counters. **security** substitutes bytes in all 20
fixed inputs in memory, checks incomplete and altered records, false counters,
ambiguous JSON, ownership conflicts and unauthorized claims. The checker
reads only pinned local evidence and emits fixed status lines. Prior runner
suites were outside this calculation and were left untouched.

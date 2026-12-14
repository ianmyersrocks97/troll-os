# W06 | Measured admission for a private Windows job

**EXTEND** the existing continuation path. One fresh packet directory contains
one job. `Driver` owns its Store, usage lock, lease checkpoints, handoff and
debit history. The pinned executor bridge validates the HIVE import closure.
W05 supplies the interpreter, environment allowlist (with the state override
removed), public fixture pin and expected count. `processes.owned_run` owns the
suspended child before resume. The only work is 26 paced rounds counting 40
customers in immutable, read-only SQLite and checking the fixture SHA-256 64
times per round. No CLI, controller wake, model request or DBOS workflow runs.

The supervisor samples before claiming, again before dispatch, during work
and before publication. Readings expire after 1 s for host metrics and 2 s
for OBS. Any new skipped frames, failed validation, missing reading or exceeded
limit denies or stops work. GetStats reads are spaced by at least 1.2 s. The
pinned D17(d) helper uses an existing portable OBS listener, verified by
executable hash, PID and start time before and after each read. The guard
permits one connection to 127.0.0.1 port 4456 per read. Helper output stays
inside the private packet.

## Measured run

From the checkout root, run `python -IB scaffold/runner/test_resource_window.py`
with one argument from the table. The harness rechecks runtime pins and
launches the isolated Windows interpreter under a new packet profile.
Builder logs are under `ledger/overseer/packets/W06/a1/`.

| Check | Exit | Evidence |
|---|---|---|
| test | 0 | builder-test.log, profile-935dca80f9ef4c80/HX-W06-0530dda536a48580 |
| contract | 0 | builder-contract.log, profile-b684b40453db502f |
| security | 0 | builder-security.log, profile-e5f9c18d0901e9bd |

The measured test took 5.406 s through publication, including 2.875 s in
the owned process window and 0.15625 s of child CPU time. Eleven host
samples and four authenticated OBS reads covered admission, work and completion.

| Metric | Admission and continuation | Observed min–max |
|---|---|---|
| CPU % | <85 | 0–29.5 |
| Available RAM bytes | ≥2 GiB | 33,071,800,320–33,102,057,472 |
| Free packet volume bytes | ≥1 GiB | 358,347,546,624–358,347,550,720 |
| GPU % | <30 | 0–0 |
| Free VRAM bytes | ≥128 MiB | 385,064,960–386,048,000 |
| Used VRAM bytes | accounting cross-check | 16,708,886,528–16,709,869,568 |
| GPU °C | <80 | 43–43 |
| OBS active FPS | ≥30 | 60.0000024–60.0000024 |

The free-space and utilization bounds preserve the continuation path's
headroom for closed CPU work. The GPU temperature and FPS checks yield early
under thermal or rendering pressure. OBS rendered 244 frames with zero new
skips. Output was idle (zero frames), so output drop rate is unknown.
These are sampled host and device counters. Child peak RAM, peak VRAM and
GPU minutes are unknown because these probes do not isolate child usage.
The local workload incurred zero model input/output tokens, zero debit and
$0 paid API usage. The private Store state `PROMOTED` verifies only the
SQL/hash output. Model readiness, streaming and BUILD promotion remain untested.

## Recovery and controls

Two attempts share a 20 s monotonic window including any pause, with 8 s
per child. Limits are polled and can overshoot by a guard interval. The
existing 8,192-unit handoff renews per attempt. No global token cap changed.
A confirmed pressure stop can return RETRY_READY for a fresh admission.
Unresolved reservations require reconciliation. The lease and STOP checks
run again before `receipt_effect.write_once`. Replay reopened Store, checked
the receipt digest and retained identical history, one child log and one
unchanged receipt.

Contract and security used **fixture sensors with real children**. The
0.65 s test budget stopped the child in 0.735 s. Two thermal yields exhausted
the attempt allowance. Oversized context was rejected. Security denied 23
inputs before launch, stopped active work under pressure, recovered once
and tested prelaunch and active cancellation. Stale ownership and lease
expiry at publication prevented effects. Stopped PIDs were gone even when
Windows reported exit 0, so the recorded Job Object stop reason takes
precedence. No host pressure was induced. The trusted single-writer proof
does not establish isolation against malicious local writers or hard real-time limits.

ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=8a97ee15eb8f426a8527be6700692beccffca194

**Criterion 1: met.** Real child under `owned_run` (resource_window.py:401). Admission runs before claim and before dispatch (:368, :399), and monitoring continues during work. Time-limit stop is shown (contract log, 0.734 s). Pressure yields retry and then exhaust attempts. Unknown counters are explicit (:421-422, GPU minutes null). The worker is thin: SQLite plus hashing, no GPU load. The bounds are fixed constants, not measured baselines.

**Criterion 2: met.** `Driver` is the single Store and usage owner (:449). The fresh sensors are psutil CPU, RAM and disk, NVML VRAM and temperature, and GetStats (:251-280). `assess` (:290-329) checks staleness, finiteness, VRAM accounting and frame discontinuity. Handoff renews per attempt. Replay writes no new receipt (test_resource_window.py:568-571). `before.json` shows prior receipt, process and gateway suites at exit 0.

**Criterion 3: met.** Cancellation, malformed or offline samples (23 denials), stale owner, lease expiry and pause/recovery are all exercised. Policy and incumbent paths are untouched, and there is no inference.

**Security notes:**
- GetStats helper is hash-pinned. Listener identity (executable hash, PID, start time) is checked before and after. The audit guard allows one connection to 127.0.0.1:4456 and write-scopes output to the packet. There is a hash-to-exec TOCTOU gap, acceptable on a trusted host.
- Reads are not restricted, and the audit hook is process-wide.

**Objections (non-blocking):**
- Contract and security use fixture sensors; only `test` ran live sensors.
- `assess` at :429 can raise uncaught, leaving the job in REVIEWING. That fails closed and later returns RECONCILE.
- `Path(args[0])` in `guard` would raise on an integer file descriptor. That also fails closed.
- Free VRAM is thin (~340–386 MB).
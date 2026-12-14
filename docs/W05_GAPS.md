# W05 gaps: what the S0-06 durable pipeline does NOT cover

Disposition for S0-06: **EXTEND** the live HIVE executor (`C:/hive-work/cmp/scripts/project_run.py`, read-only here), with DBOS Transact 3.7.0 as private infra only. Nothing here creates a second canonical store: DBOS keeps its own SQLite system DB (infra), the executor-shaped `state.json` under the caller's `HIVE_STATE_DIR` is an adaptation aid, and the receipt is the work-order artifact.

## What S0-06 proves (and where)
- Five kill points (intake, route, execute, verify, store_receipt) plus a torn receipt write: completed steps do not re-run, the killed step runs twice (killed + resumed), later steps once, exactly one valid receipt, and a second `start` with the same work id creates no workflow row, no step run and no new receipt. Evidence: `evidence/s0-06-builder/matrix-*.json`.
- Kill mechanism is recorded per run. **Linux SIGKILL (kill -9)** ran in the owned distro `hexgenie` against hash-verified DBOS. **Windows TerminateProcess** ran natively; it is a different mechanism and is not the Linux kill -9 acceptance.
- Reconciled external effect: the receipt is written create-only and atomically (`receipt_effect.py`); a pre-existing unparsable file is quarantined as `<name>.partial.<ns>` and re-created; a different valid receipt is refused, never overwritten. The torn case injects a non-atomic writer dying mid-write and asserts the leftover is invalid JSON before resume and a valid receipt after.

## Executor mapping (EXTEND)
| `project_run.py` | S0-06 scaffold |
|---|---|
| `state.json` via tmp + `os.replace` (`save`) | the executor's own `save`, bound by `executor_bridge.py`; `executor_boundary.py` carries a labelled local copy only in `bridge_mode: local-fallback` (the matrix requires `executor-functions`) |
| `driver_pid`, abort if another live driver | `Boundary.__init__`: the executor's own `pid_alive` on Windows (it shells out to `tasklist`); on Linux a POSIX `os.kill(pid, 0)` check, because the executor function is Windows-only |
| `in_flight` -> history `INTERRUPTED` on resume ("counted, edits lost") | same rule per DBOS step |
| `invocations`, `history[]` | one invocation per executed (not replayed) step |
| `checkpoint()` / adaptive foci / `keep_best` (project-specific) | `executor_bridge.py` binds the actual pinned `checkpoint` function and `save`, then calls them at boundaries; the full `run_project` loop remains outside this adapter |
| `src/hive/checkpoint_manager.py` (policy/promotion checkpoints), `memory_store.py` | **not touched**: different concern (model policy, memory); no adapter yet |
Not wired: running the real `run_project` under DBOS. That needs owner-code changes or a worktree and a packet; out of S0-06 scope and forbidden here (no owner-code edits).

The final bridge pins the source and its static transitive import closure. Import-time
write, process and network operations are refused before the effect. This is a guard
around reviewed Python code, not an OS sandbox. Owner configuration data read during
import is hashed in the evidence; it is not part of the source pin.

Parent verification independently passed all six Linux SIGKILL cases, the Windows
matrix with an absolute state path, both deliberately broken receipt effects and
the receipt-validator negatives. Three real public SQL questions passed, with the
second interrupted inside execute and resumed. Actual serving headers identify the
incumbent; saved LM Studio settings and loaded state stayed unchanged.

The generic Linux installer had one remaining pre-existing `.part` deletion bug,
found with a task-owned sentinel. It now refuses that collision. This parent fix
and the updated documentation remained unmerged pending a different-family review.
Review 2026-12-13 (Claude Sonnet 5.5, a different family from the Codex author of the
fix, but the same family and session lineage that wrote the original installer, so
independence is partial): the `.part` change is a one-line hardening (refuse instead of
delete); the installer's other code was re-read; no defect found; both platforms' offline
tests pass against installer sha256 `e493ea78d641...`, including a new pre-existing-`.part`
negative. Residual: a stale `.part` from an interrupted run now blocks the install until a human removes it. The existing Linux runtime was independently
rechecked: all 648 installed files match the eleven locked wheels. Relative Windows
matrix state paths fail; use a new absolute path (the failed diagnostic is retained).

## Gaps and where they go
| Gap | Why DBOS does not cover it | Goes to |
|---|---|---|
| **Owned process trees and cancellation** | DBOS checkpoints step results, it does not own the OS process (or children, GPU model servers) a step starts. After a kill, children of the killed driver may live on; the matrix does not spawn any. `taskkill /T` by recorded PID is used only for the gateway launcher. | **W06 leases**: systemd scope (`MemoryMax`, `CPUQuota`) on Linux, Job Objects on the Windows host; cancel = kill the scope/job, not the PID |
| **Stale remote results (zombie writers)** | A recovered workflow can run while an old, partitioned process still holds a request open and later writes. Receipt writes are create-only so a late duplicate is refused, but a late *different* result for a new attempt is only refused by content comparison, not by ordering. `driver_epoch` is observability only. | **W19 fencing tokens**: monotonic token issued at lease grant, checked by every external effect and remote result |
| **Uncertain external effects** | Steps are at-least-once. Only the receipt file is made idempotent. Any other effect (sent message, API call with side effects, payment, publish) needs its own idempotency key or a reconcile step that *queries the world* before retrying. The partial-write quarantine is the file-effect instance of this. | **Reconcile step per effect type**, designed with each new effect (message send, publish, deploy are `BLOCKED` until granted) |
| Concurrent same-work-id drivers on one host | Single-driver rule via `driver_pid` liveness is advisory (check-then-act); two simultaneous `start`s race on the state file. DBOS workflow id uniqueness still prevents a duplicate workflow. | W06 lease (exclusive) |
| Multi-host / Postgres | Slice 0 uses SQLite. Concurrent workers or hosts need the shared Postgres (AGENTS.md). Not exercised. | when concurrency is introduced |
| Power loss / disk faults | Kills were process kills. `fsync` is called before publishing the receipt; the test cannot prove behaviour on real power loss. | not planned in Slice 0 |
| Model-route durability beyond the call | A killed `execute` repeats the gateway call (tokens and GPU time are spent twice, recorded as 2 `execute` runs). No dedupe of inference. | accepted cost; budgets count both |

## Platform notes
- Linux DBOS install used no pip, apt, root or uv: `linux_wheel_plan.py` selects, per package of the dbos closure, the one cp312/manylinux wheel whose SHA-256 is **in `requirements.lock`**; `linux_wheel_install.py` re-checks that, downloads over HTTPS, recomputes the SHA-256 before opening, refuses sdists and path escapes, and runs nothing. `psycopg-binary` was added explicitly because dbos imports `psycopg`, which otherwise needs a system libpq. Wheel tags come from `packaging.tags` for cp312 / linux x86_64 with manylinux up to the distro's actual glibc (2.39), never an arbitrary newer tag. The installer is create-only: the current verified runtime is `/home/hexgenie/s0-06/venv-r2` (11 wheels, 648 files, plan `evidence/s0-06-builder/linux-wheel-plan-3.json`); the older `venv` (pure-Python sqlalchemy, plan-2) is kept untouched and is not used by `run_matrix_wsl.sh`. Offline positive and negative tests: `test_wheel_installer.py` (traversal filename, cache symlink, mismatched cached wheel kept, pre-existing `.part` kept, lock/plan mismatch, overlap, member traversal, symlink member, existing venv, tamper detection). This is a purpose-built minimal installer and deserves the same supply-chain review as `tools/install_python_runtime.py`; the S0-02 lock itself was resolved for Windows/py3.11, so the Linux closure comes from the *same pinned versions*, not from a Linux resolution.
- Linux state lives on the distro's ext4 (`/home/hexgenie/s0-06/work`), not `/mnt/d`: `os.link` and fsync semantics differ on DrvFs.

## REC-03 continuation

The parent review above applies to its recorded installer hash. The revised
standalone verifier now checks the checkout lock, the complete Linux package
set, the existing virtual environment and its site directory before comparing
wheel bytes. Verification leaves a missing cache absent. See the
[runtime and recovery procedure](WSL_RECOVERY_CONTINUATION.md) for both
launchers and their evidence paths.

The installer refuses a pre-existing or concurrently created `.part` before
creating a virtual environment. It publishes a verified wheel with a create-only
hardlink and checks the published bytes again. A concurrent destination stays
untouched and the temporary file remains for investigation. If hardlinks are
unsupported, publication stops and the installer removes only its own temporary
file. Use a private cache per job. Establish ownership and writer state before
handling stale files. These checks assume no hostile process runs under the
same account.

## W05 Windows development pilot

**EXTEND** the existing DBOS workflow, HIVE checkpoint bridge, create-only
receipt effect and Windows Job owner. The direct S0-06 path is unchanged.
Under the checked S0-02 Windows runtime, `owned_pipeline.allocate()` reserves
a new private packet directory and work ID. Call `run(id, cancel=event)`
with that same ID for a bounded attempt. A Windows file lock excludes another
supervisor, an attempt token pairs the worker with its owner, and a second
lock excludes an overlapping worker during Job teardown. Check `stop_reason`
even on exit code 0. Cancellation closes this Job and leaves unfinished DBOS
work recoverable on an explicit retry.

DBOS starts pending recovery **at launch**, before `list_workflows`. The
launcher checks the reserved SQLite file identity, fixed public SQL inputs
and fixture hash before launch. It requires a private, trusted local directory
throughout. File identity cannot detect malicious in-place writes. Never copy
in an existing store or share this directory with other writers. DBOS is
private infrastructure. The HIVE boundary still owns checkpoint history.

Run `python -IB scaffold/durable/test_owned_pipeline.py` with one group
from the worktree root under the W05 development grant.

- `test` interrupts the worker just after the real receipt publication.
  Recovery completes the fifth DBOS step, preserves the first four HIVE
  checkpoints, reconciles the original file and validates the checkpoint
  digest. A further replay leaves the effect log and receipt unchanged.
- `contract` runs normally, repeats the same work and rejects changed
  question or expected rows before another launch.
- `security` rejects a substituted store and invalid IDs, checks environment
  isolation, and cancels before publication. Both interruption cases use
  open Windows process handles and a separate surviving control process.

This covers the local receipt effect only. Inference remains stub
`NOT_RUN`. Remote fencing, other external effects, Linux process ownership,
power loss, live routes and production controller integration remain outside
this pilot.

# WO-06 private adapter trial

Run `& $python -IB scaffold/creative/test_adapters.py` at the integration root using the W28 interpreter. The existing synthetic calendar and film must match the pins in `adapters.py`. A different render requires separate review. No document supplies a file path, command, grant or program.

The trial creates an owner-only Windows profile in `runtime/media-<id>` and prints its exact path. The pinned HIVE Store records the queued grant, execution lease and checked receipt. Daedalus can save the calendar at frame 106 in Blender. Poseidon can extract a single 1600 Ã— 900 poster using FFmpeg. Both operations write only to private review staging.

Each operation is cancelled and revoked in separate queued trials. A third worker exits immediately after creating its output. On restart, Blender reopens the scene in another offline process and checks the camera, geometry labels and source event. The poster checker parses P6 and compares its RGB bytes with the pinned raw frame digest. Another process then requests the same job. The event cursor, file hash and modification time must all remain unchanged. Missing or damaged output after dispatch blocks automatic retry.

Read `receipts.json` inside the printed profile for the accepted effects. The original checks cover synthetic grants, pre-dispatch cancellation and recovery.

## Withdraw a running grant

Run `& $python -IB scaffold/creative/test_live_withdrawal.py` from this private checkout. Both tests use the same two hash-pinned files in `artifacts/notes-film-yg1u6gfk`, copied byte for byte from the original integration artifacts. Do not substitute a new render.

The trusted host opens a second pinned HIVE Store on the same owner-only profile, then calls `withdraw(store, job, seat, lease)` with the exact running lease. The worker retains its coordinator lock. The controller checks the lease under the same SQLite write lock as acceptance. It creates a lease-specific withdrawal marker before flushing the terminal HIVE event, so the worker can stop while storage is busy. A marker left by an interrupted controller blocks acceptance on restart. Retrying the same withdrawal can finish the event. Repeating the same withdrawal returns the recorded result. An old or unrelated lease cannot stop a different job.

The program monitor polls the active HIVE record every 15 ms during execution. A withdrawn grant stops the owned child and discards the private review file. The final acceptance transaction checks the original running record again under a write lock, including its event cursor. After a coordinator crash the revoked record still refuses acceptance. An orphaned private scratch file after a hard crash may require separate cleanup.

The second test observes real Windows child processes during FFmpeg extraction, Blender save and Blender reopen. It verifies nonzero child exit, no review file, refusal of a late commit, no change to a second job and refusal to rerun after the coordinator reopens the profile. One observation per phase cannot establish a p95. See the [trial receipt](../../receipts/WO06-withdrawal.json).

These are local synthetic grants. Live identity issuance, production authority and independent human review remain open. The [Odysseus intake](../../ops/pantheon_intake/candidates.json) records metadata only, zero installed bytes and no admission. No Odysseus process was started.

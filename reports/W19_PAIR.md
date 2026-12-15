# W19-PAIR | Same-host checksum trial

**EXTEND.** The acquisitions table points to Tailscale or Headscale and DBOS queues or Ray for a later PC test. This fixture needs only HIVE's existing Store, Windows Job ownership and standard TLS over inherited anonymous pipes. No network, device, inference, scheduler change or activation. This provides no L13 or release clearance.

## Authority and verification

The fixed Windows launcher checks the interpreter, lock, W05 and W19 preflights, package RECORDs and hashed site-packages files including native libraries. It skips launchers and the SDK header. The isolated driver and worker start with site initialization disabled, fresh homes, telemetry disabled and HIVE_RESOURCE_FIXTURE=1. The W04 bridge checks its pinned HIVE closure. No live sensor path runs.

The driver owns a fresh test CA. The fixed child supplies a public key on its inherited pipe. Each side generates its own P-256 private key. A new owner-restricted profile holds encrypted, exclusive temporary files only for SSLContext loading. Each endpoint deletes its file immediately. Only certificates, a public key and a pin bootstrap the pipe. TLS 1.3 checks the test root, certificate purposes, worker DNS name and both certificate pins. No system trust or key logging. The worker advertises one role and HIVE-024 after authentication. Trust assumes the reviewed driver, worker, interpreter and stable local files under the same Windows user. This is no OS sandbox or cross-host enrollment protocol.

The host separately approves a peer, file_checksum, public fixture, work ID, input SHA-256, owner, generation, attempt and expiry. W08 FileHost uses W04's real gateway for the local operation. The driver also submits the paired grant digest to the gateway at dispatch and commit. Only the closed synthetic bytes and typed header travel. The child hashes in two parts with a cancellation point. The host checks the request binding and reruns W08 locally before accepting the 32-byte checksum.

A locked continuation.Driver uses a private Store per task, an eight-second lease, at most two attempts and a 20-second job window. Session timers limit the child to 24 seconds and processes.owned_run bounds the whole group to 68 seconds inside a kill-on-close Job. W06 assesses synthetic samples only. Lease and policy checks immediately precede dispatch and W05 write_once. The receipt effect and Store finish are separate. A lost lease with a pending reservation needs reconciliation. There is no claim of crash-atomic commit across them.

## Observations

The Windows commands below ran at the assigned worktree root. All exited 0. The three builder logs are in ledger/overseer/packets/W19-PAIR/a1.

- `python -IB scaffold/runner/test_paired_trial.py test` measured the direct pipe and one extra local framing and copy pass over opaque TLS bytes. A is 128 bytes and B is 3,072 bytes. Each session ran two jobs and cancelled a third after dispatch of the first payload again.
- `python -IB scaffold/runner/test_paired_trial.py contract` killed the first child after its answer, renewed the Store claim and paired a fresh identity. Two attempts sent 256 bytes and produced one receipt. The late answer failed before and after fresh publication. Cross-peer use, withdrawal, cancellation, pressure, expiration, stale generation and final-check revocation produced no receipt.
- `python -IB scaffold/runner/test_paired_trial.py security` verified missing client certificate, wrong pins on both sides and timed-out child teardown. Malformed frames, non-public sources, changed scope, denied gateway and invalid or equal-length incorrect answers failed closed. The direct W08 result survived.

| Order | Path | Setup ms | First ms | Warm ms | Cancel ms | Close ms | Pipe TX / RX bytes | Work bytes |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 AB | Direct | 518.62 | 1427.42 | 1443.10 | 1292.58 | 17.09 | 6465 / 1775 | 4881 |
| 2 AB | Copy | 493.83 | 1221.79 | 1204.48 | 1392.01 | 17.09 | 6467 / 1776 | 4881 |
| 3 BA | Copy | 487.04 | 1893.21 | 1689.96 | 1047.82 | 16.98 | 9411 / 1778 | 7825 |
| 4 BA | Direct | 485.91 | 1214.97 | 1291.95 | 1517.62 | 17.53 | 9408 / 1774 | 7825 |

Setup includes child startup, preflight and pairing. First and warm include new Stores, local verification and durable publication on the same channel. Close includes worker exit. Pipe totals include public bootstrap, TLS and shutdown. Work bytes cover framed traffic between pairing and shutdown. Certificate sizes vary. Each arm sent 9,600 input bytes, accepted 6,400, cancelled 3,200, transferred 12,706 framed work bytes and produced four receipts from six attempts with zero unexpected errors. Eight exact replays retained bytes, file identities and Store state. Conflicting writes failed. The copy arm processed 17,643 additional opaque bytes locally. Four sessions cannot establish a speed advantage or predict relay performance.

The closed operation uses zero model tokens and zero model spend. Subscription counters, peak RAM, VRAM, GPU time and energy are unmeasured. Test sensors carry no hardware credit. A later private two-PC trial still needs independently enrolled machines, real direct and relay paths, measured resource limits, power and adverse link tests. Desktop pairing UX and release gates remain open.

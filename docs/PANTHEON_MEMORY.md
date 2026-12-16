# Pantheon memory and teaching threat model

WO-04 / AQ-06 and WO-07 / AQ-08 extend HI-03 and W04. The [receipt](../artifacts/pantheon-memory.json) records six Windows tests on a temporary, pinned HIVE Store. Every example uses the existing synthetic swatches. No private memory or keys were loaded.

| Input | Threat | Boundary and evidence |
| --- | --- | --- |
| File | Embedded directions acquire privileges | Planted text is outside the closed fixture vocabulary. No file content becomes an action. |
| Shared memory | Poison, wrong scope, false verification | Host binds role and source. Origin remains SIM. Verification references the exact key, scope, fixture value and check version. Dispute excludes a row from lookup. Correction clears old proof. |
| Teaching | Replay, forged role, stale or withdrawn permission | W04 grant binds the project, operation, destination, body hash and expiry. Only a single exact message is accepted. Parent witness is required. Revocation during the write rolled back the transaction. |
| Skills and packs | Claimed authority, revocation bypass | W11 pinned documents round-trip inertly. Retain W26 quarantine. AgentShield and signed pack assessment remain open. |
| Outside programs | Direct database changes, rollback to old key | After signature or hash drift the host refuses to read or mutate the snapshot. No external program receives the database or key through this fixture. OS-enforced isolation remains untested. |
| Archive | Stale restore reintroduces forgotten data | Latest Ed25519 witness, content hash and manifest must agree. Restore targets an unused namespace. The reopened Store preserved the other IDs, excluded the forgotten value and matched the source bytes. Earlier archives were rejected. |

The trusted, single-driver test holder keeps its monotonic witness and ephemeral signing key separately from the disposable Store. The signature covers a project-specific snapshot with a parent hash, sequence and key epoch. This trial does not solve persistent key custody, atomic witness recovery after a supervisor crash, secure deletion of old backups, or deployment isolation. The archive represents only a synthetic swatch project. No live Ruflo copy, 4-bit turbovec comparison or AgentShield assessment was attempted. An approved isolated copy and pinned tool intake are prerequisites.

Run from the integration checkout with the pinned Python runtime.

```powershell
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -IB -m unittest discover -s scaffold/runner -p 'test_pantheon_memory.py' -v
```

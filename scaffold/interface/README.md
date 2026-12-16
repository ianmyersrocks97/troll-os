# WO-04 · Headless replay checkpoint

Base 4481255, separate from the Session 15 seal. NEW read-only C1 projection per the [master plan](../../MASTER_BUILD_PLAN.md#interface-track). No dependency install. The queue adapter accepts the three observed Session 15 states and uses a planning role for the overview. Sequence zero is the snapshot boundary. The caller supplies the session and truth. RUNLOG lines are not C1 events.

From this directory with Node 24.19.0 run `node --permission --allow-fs-read=. check.mts`. The check requires file writes and child processes to be disabled. Only the synthetic fixture is used. No services, models or renderer are needed.

Recorded result on 16 December 2026

    REPLAY | synthetic-15 | simulated | 2026-12-16T09:00:03.000Z | 2000 ms old | effects off
    G1 blocked CPU admission evidence missing
    PASS snapshot | virtual clock | captions | source | effects off | duplicate | gap | restore | isolation

The harness compares two runs and an earlier virtual time. It drops an event, checks one resync request, rejects stale snapshots and restores from a covering snapshot. It checks separate attempts and rejects malformed queue states. Claude Sonnet reviewed the projection and passed it with two minor findings. Regression checks now cover repeated identities at new sequence numbers and reversed time. Review token usage unknown.

This is a trusted synthetic input contract. No real history was replayed. Before admitting recorded input, redact fields, confirm the session mapping and validate the stream at the boundary. Keep recorded history and rendered acceptance open. Next independent order is WO-06.

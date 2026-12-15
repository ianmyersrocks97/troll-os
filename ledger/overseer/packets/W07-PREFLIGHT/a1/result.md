# BUILT

Branch `hive/W07-PREFLIGHT-a1` at `61a9884219fcf6bb3589ed9e192c3de5710acad8`.
Changed `ops/local_route_preflight.py`, `ops/test_local_route_preflight.py`, `reports/W07_PREFLIGHT.md`.
Staged path and whitespace checks passed. Clean after commit.

Logs in `ledger/overseer/packets/W07-PREFLIGHT/a1/`.

| Command | Exit | Log | Seconds |
|---|---:|---|---:|
| `python -IB ops/test_local_route_preflight.py test` | 0 | builder-test.log | 6.112 |
| `python -IB ops/test_local_route_preflight.py contract` | 0 | builder-contract.log | 1.910 |
| `python -IB ops/test_local_route_preflight.py security` | 0 | builder-security.log | 1.510 |

1. Test reproduced seven W04 gateway request and decision digest pairs. Both accepted profiles matched historical independent hashes. NO_ALTERNATIVE for current evidence.
2. Test swept all 4,097 inputs in 4.589 s. 3,072 fit both, 204 only direct, 821 neither. Single synthetic proposal and identity, absence, age, reserve exclusions logged. Contract denied altered decisions, permission, positive cost and expired budget.
3. Security refused replay, swaps, changed policy, STOP, revocation and simulated audit events. Isolated fixture cleaned up. No effects, model access, inference or fallback change. W07 and S0-05 live gates remain BLOCKED. Independent VERIFY pending.

Builder token counters and total authoring wall time unknown without telemetry. Peak RAM and VRAM unmeasured. Model execution NOT_RUN. No paid calls.

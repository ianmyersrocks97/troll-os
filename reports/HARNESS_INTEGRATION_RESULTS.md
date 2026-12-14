# Harness integration results

PRODUCTION_UNCHANGED. [Previous results](../../../hexgenie-continuation-20261212/reports/HARNESS_INTEGRATION_RESULTS.md) remain historical. [Ownership](HARNESS_OWNERSHIP_MAP.md) and the [current queue](../ledger/overseer/summary.json) distinguish source review, local integration and admission.

| Order | State and tests | Scope and review or blocker |
|---|---|---|
| HI-00 | [DONE](../ledger/overseer/packets/HI-00/a1/integration.json) | [Capability ownership and overlap audit](../ledger/overseer/packets/HI-00/a1/result.md) ? [Review](../ledger/overseer/packets/HI-00/a1/review.md) |
| HI-01 | [DONE](../ledger/overseer/packets/HI-01/a1/integration.json) | [Adapter contract + Omnigent vs thin direct runner](../ledger/overseer/packets/HI-01/a1/result.md) ? [Review](../ledger/overseer/packets/HI-01/a1/review.md) |
| HI-02 | WAITING | Waiting for S0-04 |
| HI-03 | BLOCKED_HARD | Three isolation variants exhausted. Configuration access denied. No relaxed containment. |
| HI-04 | WAITING | Waiting for S0-04 |
| HI-05 | WAITING | Waiting for S0-04 |
| HI-06 | WAITING | Waiting for HI-02 |
| HI-07 | [DONE](../ledger/overseer/packets/HI-07/a1/integration.json) | [Paperclip UI projection](../ledger/overseer/packets/HI-07/a1/result.md) ? [Review](../ledger/overseer/packets/HI-07/a1/review.md) |
| HI-08 | WAITING | Waiting for W11, W25 |
| HI-09 | [DONE](../ledger/overseer/packets/HI-09/a1/integration.json) | [Remaining challengers and archive](../ledger/overseer/packets/HI-09/a1/result.md) ? [Review](../ledger/overseer/packets/HI-09/a1/review.md) |
| HI-10 | [DONE](../ledger/overseer/packets/HI-10/a1/integration.json) | [Independent decision + plan delta](../ledger/overseer/packets/HI-10/a1/result.md) ? [Review](../ledger/overseer/packets/HI-10/a1/review.md) |

## Incumbent execution

[HI-01](../ledger/overseer/packets/HI-01/a1/pilot.json) retained direct execution. The bounded Python child ran locally under the existing owner with synthetic inputs, test identities and simulated Git. The original and integrated paths each produced one build effect, one review effect and a single fresh-verdict receipt. The [original](../ledger/overseer/packets/HI-01/a1/incumbent-positive.log) and [integrated](../ledger/overseer/packets/HI-01/a1/integrated-positive.log) checks show the added start and finish events. The runner still requires a verifier verdict.

The guard-to-receipt intervals were 0.031 s on the task branch and 0.063 s after integration. These single samples establish cancellation behavior only. CPU, child peak memory, VRAM and subscription tokens are unknown. The [11 checks](../ledger/overseer/packets/HI-01/a1/after-test.log) include forged completions, cancellation, timeout and receipt replay. No new daemon, third-party executor, live subscription run or model comparison. An execution exception can leave an error without step events. No throughput or quality improvement is claimed. Retain the prior direct owned_run path for rollback and preserve attempt markers and receipts.

## Admission limits

The [24-source check](../ledger/overseer/packets/HX-NEXT-06/a1/admission.json) records the pin, terms, owner, restrictions and rollback for each source. No acquired runtime is authorized. [HI-07](../ledger/overseer/packets/HI-07/a1/after-contract.log) confirms an existing HIVE task summary by source and synthetic cases only. Paperclip stays deferred. Real UI parity and workforce costs were not tested. Keep the current UI. Gas Town remains archive-only. No private memory or hidden scores were used.

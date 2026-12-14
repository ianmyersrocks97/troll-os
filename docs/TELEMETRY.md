# Measured usage in Slice 0

Disposition: **ADOPT: OpenTelemetry Collector; EXTEND: its privacy configuration and a small JSONL rollup**. The collector and NVML binding are already hash-pinned by S0-02. No user-wide CLI configuration is edited.

`tools/telemetry.py start` verifies the installed collector against its pinned archive, validates a generated config, and starts a user process on `127.0.0.1:4318`. It refuses an occupied port. The file exporter writes `ledger/otel/<local-date>.jsonl`; restart the owned collector at a date boundary to open the next file. Process/config evidence is under `evidence/s0-07-builder/`. No system service is installed.

The exporter explicitly sets `append: true`. The initial configuration omitted this option, so a restart truncated early task-generated raw telemetry. That gap, retained CLI logs/metadata, and the correction are recorded in `evidence/s0-07-builder/retention-correction.json`; missing raw records have not been reconstructed. The corrected configuration passes a real restart test preserving the prior byte prefix and appending new records (`restart-retention-proof.json`).

Use `environment(work_id, lane, executor_class, run_id)` only for the child being launched. It inherits only the explicit OS-variable allowlist, including normal HOME/USERPROFILE and AppData subscription-auth locations. Unknown variables, credentials, runtime/config overrides, proxies and VERIFY paths are dropped even from an explicit base. Reviewed callers add purpose-specific values afterwards: the gateway adds its local WinCred key, and a VERIFY holdout invocation adds its scoped role/path. Work-order tags and loopback exporter destinations are generated here; prompt, response, tool and raw-body capture are disabled. Codex additionally takes `codex_config_args(...)` as invocation-only `-c` options. The pinned CLI versions and actual headless smoke evidence belong to S0-08.

LiteLLM must enable its built-in `otel` callback and set `turn_off_message_logging: true`. Requests carry `metadata.work_id` and `metadata.lane`. The response body names the requested alias; actual backend identity comes from LiteLLM's `litellm.provider.model` span attribute or the gateway's `x-litellm-model-name` response header. The collector preserves that attribute, and the rollup leaves `served_by` null for older records containing only an alias. The gateway configuration contains only approved loopback routes. A local gateway authentication secret is not a paid provider credential.

The collector strips non-allowlisted attributes, log bodies, span names, event contents, links, metric names/descriptions/units/exemplars and error text before writing. Metadata values are bounded identifiers; numeric usage fields survive. The live synthetic privacy test sends all three OTLP signals, injects a canary into content locations, checks it is absent from the ledger, recomputes 17 input / 5 output tokens, and checks duplicate export does not double-count. Synthetic records are clearly tagged and do not count as an inference acceptance result.

For LiteLLM 1.113.3, request metadata promotion uses `requester_metadata.work_id`, `requester_metadata.lane` and `requester_metadata.run_id` in `LITELLM_OTEL_BAGGAGE_METADATA_KEYS`. Exported attributes are named `litellm.metadata.*`; the rollup gives the request work ID precedence over the gateway process's startup tag. Initial S0-05 public baseline spans retained the startup tag because the first promotion configuration used the wrong paths. Those original records remain unchanged; measured API usage in their Inspect logs remains available. Do not treat the earlier startup-tag total as an accurate S0-03 work-order total.

Inspect 0.3.297 also removes `metadata` from Chat Completions `extra_body` (`inspect_ai/model/_openai.py`, `openai_completion_params`). The S0-05 harness attaches its accounting tags at the local SDK client's create call and rejects an outgoing request if they are missing. This affects accounting only; it leaves model messages, parameters and scoring unchanged. The original `sql-fault-v1` has correct serving-model and token evidence in Inspect, but lacks request tags in OTLP; that limitation remains recorded. [Inspect's provider documentation](https://inspect.aisi.org.uk/providers.html#responses-metadata) describes metadata support for the Responses API, whereas this gateway uses Chat Completions.

Pass `--run-id <id>` to `ledger_rollup.py` to restrict both raw events and measured GPU windows to a particular run. Work-order totals without this filter include every matching run, including failed tests.

`tools/ledger_rollup.py <work_id> --class A|B --out <receipt-fragment.json>` recomputes usage from the raw collector JSONL. Class B uses inference spans. Class A recognizes Claude's incremental `api_request` events (uncached plus cache-read and cache-write input) and Codex's unique measured usage spans (cache-read is already included). Codex automatic-review operations can produce additional trace IDs; their measured usage is included even when its main `turn.completed` counter omits it. Evidence is in `evidence/s0-07-builder/cli-usage-comparison.json`. Cumulative metrics are never added to incremental events. Unsupported counters remain null with a reason. Class A paid cost is always null (`subscription (not metered per call)`), never a fabricated zero. Class B zero cost relies on the independently checked local-only provider configuration.

Wrap each sequential local inference run in `GPUWindow(work_id, run_id)`. It samples NVML once per second and integrates whole-device utilization over the measured window. This includes OBS, desktop and other GPU users; it is **not** per-process GPU execution time. Gaps over 2.5 seconds are not filled. The rollup refuses overlapping windows to avoid double attribution.

Independent review passes Class B usage, privacy and rollup code. All four held-out S0-05 runs reconcile token-for-token with the retained ledger. Historical Class A raw coverage is BLOCKED: no Class A records survived the earlier retention gap. CLI output cannot replace those missing raw records. The environment-allowlist follow-up has deterministic regression coverage; it does not constitute another real CLI smoke. GPU integration reports only covered intervals and may undercount when samples are missing; consult covered_seconds and the full window before interpreting it as a total.

## Isolated local runner call

The default port belongs to another checkout during recovery. Leave it alone. A trusted coordinator must establish ownership of a dedicated loopback port (exact integer 49152–65535) and the pinned collector. Use the runner's own telemetry module in the same process. This example assumes you have imported `run_workorder` as `runner` and uses the coordinator's verified port and existing order options.

```python
with runner.telemetry.collector_scope(port):
    config = runner.telemetry.collector_config(ledger_path)
    # Coordinator validates this config, starts its collector and checks listener ownership.
    result = runner.run_order(**order_options)
    # Check actual exporter flush to the intended ledger before tearing down the owned process.
```

The coordinator owns startup, failure cleanup and flush checks. Check the expected work and role run IDs on disk, including on interrupted attempts. An HTTP acknowledgement alone cannot prove file export. A synthetic flush provides no evidence of live subscription coverage or missing historical usage.

The scope selects only the receiver, child environment and three Codex exporter destinations. It accepts no URL, CLI or environment override and provides no isolation against untrusted Python. Legacy `start_collector()` refuses scoped calls. Nested exits and exceptions restore the caller's endpoint. In Python 3.11 ordinary new threads start with the default. Copied contexts, new asyncio tasks and `asyncio.to_thread` propagate the selection. Finish those tasks and children before teardown since copied contexts and generated arguments can outlive the scope.

Sources checked against installed code and official documentation on 2026-12-12:

- [Collector 0.167.0 transform processor](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/v0.167.0/processor/transformprocessor/README.md)
- [Codex configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference)
- [Claude Code monitoring](https://code.claude.com/docs/en/monitoring-usage)
- Installed LiteLLM 1.113.3: `litellm/integrations/opentelemetry.py`, content-capture precedence and usage attributes; `custom_logger_registry.py`, `otel` callback.

Routing: Ruflo default coder confidence 0.30, Sonnet recommendation 0.79. Actual builder is the existing parent Codex, as S0-07 requires; independent Claude review is separate. No new paid API route was selected.

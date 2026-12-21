# Observability: catching silent model swaps and HTTP-200 refusals

Safeguard side effects are invisible to ordinary uptime monitoring: refusals
arrive as **HTTP 200** with `stop_reason: "refusal"`, and server-side
fallbacks return a perfectly normal message that was produced by a
*different* model. You only see them if you compare attributes.

## The two attributes that matter

| Attribute (OTel GenAI semconv) | Source |
| --- | --- |
| `gen_ai.request.model` | `model` field the client sent |
| `gen_ai.response.model` | `model` field the provider returned |
| `gen_ai.response.finish_reasons` | `[stop_reason]` (Anthropic) / `[finish_reason]` (OpenAI) |

Alert when `gen_ai.request.model != gen_ai.response.model` (after allowing
dated snapshots such as `claude-sonnet-4-6` → `claude-sonnet-4-6-20260115`,
which `inspectors/common.py::models_match` already does), and when
`gen_ai.response.finish_reasons` contains `refusal` (Anthropic) or
`content_filter` (OpenAI).

A mismatch alone is not proof of a fallback. The inspector also emits
`sticky_fallback` when **either** a `content[].type == "fallback"` block is
present **or** `usage.iterations[].type == "fallback_message"` appears. The
iterations marker can show up with no fallback content block, so check both.

## What the gateway emits

`gateway/server.py` appends one JSON line per request to
`logs/telemetry.jsonl` (gitignored). Keys use the semconv names above plus:

- `sovereign.findings`: inspector categories (`refusal`, `sticky_fallback`,
  `model_mismatch`, `fallback_credit_token`, `fallback_has_prefill_claim`,
  `billed_prestream_bio|frontier_llm|reasoning_extraction`, `upstream_error`, ...)
- `sovereign.refusal.category`: `stop_details.category`
- `sovereign.fallback_credit_token`: **SHA-256 fingerprint only**, never the token
- `sovereign.local_fallback`: name of the local upstream used, or null

Prompt and completion bodies are never logged (`telemetry.log_bodies` is
reserved and defaults to false).

Summarise a log:

```powershell
python observability\summarize_telemetry.py logs\telemetry.jsonl
```

It exits with code 1 when it sees any model mismatch, sticky fallback, or
billed pre-stream refusal, so you can use it as a cron or CI gate.

## OTLP pipeline (optional)

`otel-collector.yaml` is a collector config that listens on loopback only.
It tags spans where the request and response models differ, and tags
refusal finish reasons. `alert_rules.yaml` holds Prometheus-style alert
rules over span metrics. `docker-compose.yml` at the repo root runs the
collector with a pinned tag, never `:latest`, and publishes ports on
`127.0.0.1` only.

Billing note: pre-output refusals in `bio`, `frontier_llm` and
`reasoning_extraction` are billed at normal token rates. Other categories,
and a null category, are not billed but still count against rate limits.
Track `billed_prestream_*` separately so cost dashboards stay accurate.

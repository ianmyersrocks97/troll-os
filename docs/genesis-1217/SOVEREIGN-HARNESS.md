# Sovereign harness in HIVE / HexGenieOS

Status: integrated on branch `hx/sovereign-harness-1220` (worktree `D:\hive-work\hx-sovereign-harness`),
base `bca59aa`. Source: `D:\Repos\sovereign-llm-harness` (no commits yet; vendored as a working-tree copy).

**Disposition: EXTEND.** The harness extends the existing loopback seat. It does not replace llama-swap
(`127.0.0.1:8080`) or Strata (`127.0.0.1:8081`), it does not bring back LiteLLM `:4000`, and it adds no
second router, registry, store or task graph. `scaffold/v4_runtime/router.py` still decides who answers.
`docs/ACQUISITIONS.md` has no harness entry; this file records the disposition.

## What it is

Two layers that sit beside the gateway the runtime already uses:

1. **Safeguard telemetry.** The offline inspectors read a model response and report findings:
   - `refusal`: HTTP-200 refusals (`stop_reason == "refusal"`, OpenAI `content_filter` / `message.refusal`)
   - `sticky_fallback`: a fallback block, or a `fallback_message` iteration
   - `model_mismatch`: the model that served the call is not the model that was requested
   - credit-token, prefill-claim and billed or unbilled pre-stream refusal categories

   Telemetry is one JSONL line per call with OTel `gen_ai.*` names. It never contains a prompt, a reply
   body or a raw token.
2. **Tamper-evident verification.** Before agent work is promoted, the frozen-snapshot verifier checks for
   hidden index flags (`--assume-unchanged`, `--skip-worktree`), leftover sequencer state, disabled hooks,
   a dirty tracked tree, protected files that changed against a frozen manifest, and a JUnit report that is
   missing, empty, malformed or has failures, errors or skips. Its receipt gives PASS or FAIL. A missing
   receipt reads as NOT_RUN, never as PASS.

## Where it lives

| Path | Role |
| --- | --- |
| `scaffold/sovereign_harness/` | Vendored harness: gateway, inspectors, canaries, evaluator, promotion, sandbox and tests. Upstream layout kept, so its own suite runs from that folder. |
| `scaffold/sovereign_harness/gateway/config.hive.json` | HIVE profile: listens on `127.0.0.1:8787`, falls back to llama-swap `127.0.0.1:8080` (alias `local-second`), `egress.allow_remote_upstreams: false`. |
| `scaffold/v4_runtime/harness_adapter.py` | HIVE adapter: `audit_anthropic`, `audit_openai`, `AuditedRouter` / `make_audited_router`, `verify_snapshot`, `last_verification`. |
| `scaffold/v4_runtime/harness_status.py` | Status for the panel (loopback `/healthz` probe, telemetry summary, last receipt) and the CLI. |
| `scaffold/coordinator/routes_sovereign_harness.py` | `GET /api/sovereign-harness/status`, read-only, origin and token checked. |
| `scaffold/interface/genesis/harness-panel.mjs` | Genesis place `harness` ("Sovereign Harness"). |

## Rules it keeps

- **$0, no Class B paid calls (D16).** The HIVE profile keeps the Anthropic and OpenAI upstream entries so
  that both request formats still get audited. `egress.allow_remote_upstreams: false` refuses every
  non-loopback upstream *before* a credential is read, and the request is then served by llama-swap. Tests
  prove that, with `ANTHROPIC_API_KEY` set, the gateway's credential resolver is never asked for a remote upstream and that no remote socket is opened. Remote upstreams never follow redirects and never use proxy environment variables. No key is in any
  file, and `secrets_file` is `null`.
- **Loopback only.** The gateway refuses non-loopback binds and Host headers. The status probe accepts
  only `http://127.0.0.1:8787` (the literal address; `localhost` and `::1` are refused) and refuses proxies and redirects. Started with no `--config`, the gateway loads `config.hive.json`.
- **No ad-hoc model servers.** `local-llm/` launchers and `docker-compose.yml` are upstream reference
  material. Do not run them in HIVE: their `:8081` port is Strata's seat. No weights are downloaded.
- **Router unchanged.** `AuditedRouter` subclasses `DirectRouter`. Skills, endpoints, the `:4000` refusal,
  egress and the ledger all behave exactly as before. The only change is that each Tier-1 local reply is
  audited, and the finding categories go on the B8 why record as `audit_categories`. With
  `decline_on={"refusal"}` (opt-in), a flagged reply becomes the router's normal graceful decline. llama-swap
  aliases come from `scaffold/config/llama-swap.yaml`, so `local-second` served as `nanbeige4.3-3b` is not a
  mismatch.

## Use

```powershell
# Pinned runtime python (has fastapi / cryptography for the HIVE side)
$py = "D:\Plans\hexGenieOS\runtime\python\Scripts\python.exe"

# Harness suite, from its own folder
cd scaffold\sovereign_harness; & $py -m pytest -q; cd ..\..

# Optional audit gateway (loopback :8787, falls back to llama-swap :8080)
cd scaffold\sovereign_harness; & $py -m gateway.server --config gateway\config.hive.json; cd ..\..

# Status, audit a capture, verify a snapshot (writes the receipt the panel reads)
& $py -m scaffold.v4_runtime.harness_status status
& $py -m scaffold.v4_runtime.harness_status audit --provider anthropic --response resp.json --request req.json
& $py -m scaffold.v4_runtime.harness_status verify --repo <ws> --junit <outside-ws>\junit.xml --manifest <outside-ws>\frozen.json
```

From Python:

```python
from scaffold.v4_runtime.harness_adapter import make_audited_router, verify_snapshot
router = make_audited_router(telemetry_path="scaffold/sovereign_harness/logs/telemetry.jsonl")
```

Telemetry and receipts default to `scaffold/sovereign_harness/logs/`, which is gitignored. They are
infrastructure state, not HIVE truth.

## Genesis panel

Open Settings, then the **Sovereign Harness** place. The panel shows:

- gateway health (ok / unreachable / error, the local fallback, whether paid egress is parked)
- counts of refusal, sticky fallback and model mismatch findings, plus the newest flagged records
- the verifier verdict (PASS / FAIL with failed checks / NOT_RUN)

It makes no call until you press Refresh. With no live Coordinator, it shows built-in demo data labelled
"Demo data … nothing below is a real result".

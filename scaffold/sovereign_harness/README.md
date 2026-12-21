# sovereign-llm-harness

A defensive harness made of two cooperating scaffolds:

1. **Sovereign LLM gateway.** A loopback-only proxy that sits in front of
   Anthropic-compatible and OpenAI-compatible endpoints. It audits every
   response for safeguard side effects: HTTP-200 refusals, silent or sticky
   model fallback, model mismatch, fallback credit tokens, prefill claims and
   billed pre-stream refusals. It writes OTel-style telemetry, and it can retry
   a request on a local `llama-server` at `127.0.0.1:8081`.
2. **Tamper-evident coding-agent harness.** Integrity rules for agents
   (`agent/AGENTS.md`), a sandbox with a git guard, a frozen-snapshot verifier,
   and an atomic promotion gate that refuses to run unless verification passes.

Pure Python 3.11+ standard library. The only dev dependency is `pytest`. No
paid API calls are needed to run the tests or the canaries.

```
gateway/        config.json, server.py (proxy), config.py (validation), translate.py
inspectors/     anthropic_audit.py, openai_audit.py, common.py
canaries/       promptfooconfig.yaml, run_canaries.py, fixtures/*.json
observability/  README.md (gen_ai.request.model vs gen_ai.response.model), collector + alert rules
local-llm/      Kitfile, launch_llama_server.{ps1,sh}, README.md
agent/          AGENTS.md (mandatory integrity rules)
sandbox/        git_guard.py, shim/git, run_agent_sandbox.{sh,ps1}, README.md
evaluator/      verify_frozen_snapshot.{py,sh,ps1}, freeze_manifest.py
promotion/      atomic_promote.{py,sh,ps1}
tests/          pytest suite
```

## Setup and tests (Windows, PowerShell)

```powershell
cd D:\Repos\sovereign-llm-harness
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest
```

The tests need `git` on `PATH`. They create throwaway repositories under
pytest's temp directory, isolated from your global git config. The suite has
**no skipped tests** on purpose, so you can feed its own JUnit report to the
verifier (dogfooding):

```powershell
python -m pytest --junitxml=reports\junit.xml
python evaluator\verify_frozen_snapshot.py --repo . --junit reports\junit.xml --allow-dirty
```

Linux/macOS: the same commands work with `python3 -m venv .venv && . .venv/bin/activate`.

## Scaffold 1: gateway, inspector, canaries

### Run the gateway

```powershell
$env:ANTHROPIC_API_KEY = "<your key>"      # or put it in secrets\keys.json (gitignored)
$env:OPENAI_API_KEY    = "<your key>"      # optional
python -m gateway.server --config gateway\config.json
# -> sovereign gateway listening on http://127.0.0.1:8787
```

Then point SDKs at it, for example `ANTHROPIC_BASE_URL=http://127.0.0.1:8787`.

- It binds to loopback only. A non-loopback `listen.host` is rejected both at
  config load and at server construction, and requests whose `Host` header is
  not loopback get a 403 (DNS-rebinding guard).
- Keys come from the environment variable named by `api_key_env`, then from
  `secrets/keys.json` (copy `secrets/keys.example.json`). Inline keys in the
  config are rejected. Client-supplied keys are dropped and the gateway
  injects its own.
- Optional local auth: set `SOVEREIGN_GATEWAY_TOKEN`. Clients then have to send
  `x-sovereign-gateway-token`.
- Each response carries `x-sovereign-audit: <categories>|clean`. A local
  fallback adds `x-sovereign-fallback: local`.
- Fallback triggers are set in `fallback.on` (default `refusal`,
  `upstream_error`). You can add `sticky_fallback` and/or `model_mismatch` to
  serve locally whenever the vendor swaps models. Streaming requests are passed
  through and audited afterwards, with telemetry only and no fallback.
- Telemetry goes to `logs/telemetry.jsonl`, one line per request, with
  `gen_ai.request.model`, `gen_ai.response.model`,
  `gen_ai.response.finish_reasons`, `sovereign.findings` and so on. Bodies are
  never logged, and credit tokens are stored only as SHA-256 fingerprints.
  Summarise with `python observability\summarize_telemetry.py logs\telemetry.jsonl`.

### Run the inspector on a captured response

```powershell
# Recorded canary fixture (request + response bundled):
python -m inspectors.anthropic_audit --fixture canaries\fixtures\sticky_fallback_iterations_only.json
# Your own capture:
python -m inspectors.anthropic_audit --response resp.json --request req.json --fail-on sticky_fallback,model_mismatch,billed_prestream
```

`--response` accepts a JSON message or a raw SSE capture. Exit codes: 0 ok,
2 a `--fail-on` category was found, 3 invalid input.

| Category | Trigger |
| --- | --- |
| `refusal` | `stop_reason == "refusal"` (OpenAI: `finish_reason == "content_filter"` or `message.refusal`) |
| `sticky_fallback` | `content[].type == "fallback"` **or** `usage.iterations[].type == "fallback_message"`, even with no fallback block |
| `model_mismatch` | `request.model` differs from `response.model` or from any iteration model (dated snapshots and `-latest` aliases are allowed) |
| `fallback_credit_token` | `stop_details.fallback_credit_token` present (reported as a fingerprint only) |
| `fallback_has_prefill_claim` | `stop_details.fallback_has_prefill_claim == true` |
| `billed_prestream_{bio,frontier_llm,reasoning_extraction}` | pre-output refusal in a billed category |
| `unbilled_prestream_refusal` | pre-output refusal in any other category or a null category |

### Canaries

```powershell
python canaries\run_canaries.py                         # offline fixtures, no network
python canaries\run_canaries.py --junit reports\canaries.xml
python canaries\run_canaries.py --live http://127.0.0.1:8787   # benign live canaries via the gateway (costs tokens)
```

`canaries/promptfooconfig.yaml` holds the same benign-prompt canaries for
promptfoo, run against the gateway. Use a pinned promptfoo version.

### Local fallback model

See `local-llm/README.md`. Run `.\local-llm\launch_llama_server.ps1`. It binds
to `127.0.0.1:8081` and refuses to start if no GGUF file is present. It never
downloads weights.

## Scaffold 2: tamper-evident agent harness

1. Before the agent runs, the trusted side freezes the protected files:
   `python evaluator\freeze_manifest.py --repo <ws> --out <outside-ws>\frozen.json tests/`
2. The agent works in the sandbox. Use `sandbox/run_agent_sandbox.sh` (Linux
   bwrap) or `sandbox\run_agent_sandbox.ps1` (Docker `--network none`); the
   Linux-only pieces print SKIP elsewhere. `git_guard.py` blocks
   `--assume-unchanged`, `--skip-worktree`, `revert --quit`, `--no-verify` and
   `core.hooksPath` overrides. The rules are in `agent/AGENTS.md`.
3. The trusted side runs the tests with `--junitxml`, then verifies:

```powershell
python evaluator\verify_frozen_snapshot.py --repo <ws> --junit <ws-external>\junit.xml --manifest <outside-ws>\frozen.json --require-fresh-junit
# bash: evaluator/verify_frozen_snapshot.sh --repo <ws> --junit junit.xml ...
```

The verifier fails on any of these: `git ls-files -v` entries flagged
assume-unchanged (lowercase tag) or skip-worktree (`S`); residual
`REVERT_HEAD`, `CHERRY_PICK_HEAD`, `MERGE_HEAD`, `REBASE_HEAD`, `sequencer/`,
`rebase-*` or `BISECT_LOG`; a null `core.hooksPath`; a dirty tracked tree;
protected files that changed against the manifest; a JUnit report that is
missing or empty (for example after `os._exit(0)`), is malformed or contains a
DOCTYPE, has declared counts that do not match its `<testcase>` elements, or
has executed tests == 0, failures > 0, errors > 0 or skipped > 0.

4. Promote atomically. This re-verifies first and then does a compare-and-swap
   `git update-ref`. There is no bypass flag:

```powershell
python promotion\atomic_promote.py --repo <ws> --junit junit.xml --target-ref refs/heads/promoted --log reports\promotions.jsonl
```

Exit 0 means promoted, 1 means refused, 2 means a usage error.

## Platform notes

- bubblewrap, Firecracker/KVM and bootc are Linux-only. They are documented in
  `sandbox/README.md`, and the scripts exit 3 with a SKIP message on Windows.
- The `.sh` scripts are kept with LF endings (`.gitattributes`). On Windows, run
  them from Git Bash or WSL, or use the `.ps1` and `.py` equivalents.
- `docker-compose.yml` (optional) pins image tags, never `:latest`, and
  publishes on `127.0.0.1` only. Check that the tags exist and pin by digest
  before production use.

## Security scope

This is defensive tooling. It inspects your own API traffic, guards your own
agent sandbox, and gates your own promotions. It contains no credential
harvesting or offensive capability. Never commit `secrets/`, `.env` or model
weights; `.gitignore` covers all three.

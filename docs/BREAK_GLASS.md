# Break-glass: calling llama-swap directly (S0-03)

Class B traffic always goes through the gateway (`http://127.0.0.1:4000/v1`). Use the direct
route **only** when the gateway itself is the thing under test or is down. It reaches the second
local route only (Nanbeige via llama-swap); the LM Studio incumbent has its own loopback
`127.0.0.1:1234/v1` and is not covered by this note.

## Call
```
curl http://127.0.0.1:8080/v1/chat/completions -H "Content-Type: application/json" \
  -d '{"model":"nanbeige4.3-3b","max_tokens":64,"messages":[{"role":"user","content":"Reply with the single word: ready"}]}'
```
No key is required (loopback only, no provider credential). Model ids: `nanbeige4.3-3b` or its alias `local-second`.
`GET /v1/models`, `GET /running`, `POST /unload` (unloads only llama-swap's own child) also exist.
Never start another model server; if llama-swap is down, `python scaffold/gateway/launch_gateway.py swap`
(pinned runtime python, `-I`) restarts it.

## Receipt rules
- Label the call in the receipt: `routes_used[].path: "BREAK-GLASS direct llama-swap :8080 (gateway bypassed)"`.
- `served_by` is the response `model` field: llama-swap passes the backend's id through
  (`nanbeige4.3-3b`). Through the gateway the body `model` is the gateway **alias**; read
  `x-litellm-model-name` / `x-litellm-model-api-base` response headers for the backend.
- Do not count break-glass calls as gateway acceptance evidence, and do not use them for
  Class B work that the gateway could serve.
- Telemetry: direct calls bypass LiteLLM's OpenTelemetry callback, so they are **not** in the
  ledger. Record input/output tokens from the response `usage` in the receipt and say
  `telemetry: not captured (bypass)`.

Proven live in `evidence/s0-03-builder/live-*.json` (`break_glass_direct_swap`).

#!/usr/bin/env bash
# Launch llama-server for the sovereign local fallback. Loopback only.
# Never downloads weights; refuses to start if the model file is missing.
set -euo pipefail
# HIVE guard: :8081 is Strata's seat and llama-swap owns :8080. Never start this by accident inside HIVE.
if [[ "${HIVE_ALLOW_ADHOC_MODEL_SERVER:-}" != "1" ]]; then
  echo "REFUSED: ad-hoc model server (binds :8081 = Strata). Set HIVE_ALLOW_ADHOC_MODEL_SERVER=1 only if you mean it." >&2
  exit 4
fi
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODEL="${LLAMA_MODEL:-$SCRIPT_DIR/models/model.gguf}"
BIN="${LLAMA_SERVER_BIN:-llama-server}"
CTX="${LLAMA_CTX:-8192}"
HOST="127.0.0.1"
PORT="8081"

if [[ ! -f "$MODEL" ]]; then
  echo "SKIP: model not found at $MODEL (place a vetted GGUF there or set LLAMA_MODEL)" >&2
  exit 3
fi
if ! command -v "$BIN" >/dev/null 2>&1; then
  echo "SKIP: llama-server binary not found ($BIN); set LLAMA_SERVER_BIN" >&2
  exit 3
fi
if ! [[ "$CTX" =~ ^[0-9]+$ ]]; then
  echo "LLAMA_CTX must be an integer" >&2
  exit 2
fi
echo "starting llama-server on http://$HOST:$PORT with $MODEL"
exec "$BIN" -m "$MODEL" --host "$HOST" --port "$PORT" --ctx-size "$CTX" --jinja

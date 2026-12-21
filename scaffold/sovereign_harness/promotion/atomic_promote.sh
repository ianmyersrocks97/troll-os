#!/usr/bin/env bash
# Atomic promotion (bash entry point). Refuses unless verification passes.
#   promotion/atomic_promote.sh --repo DIR --junit FILE --target-ref refs/heads/promoted [...]
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${PYTHON:-}"
if [[ -z "$PY" ]]; then
  if command -v python3 >/dev/null 2>&1; then PY=python3; else PY=python; fi
fi
exec "$PY" "$SCRIPT_DIR/atomic_promote.py" "$@"

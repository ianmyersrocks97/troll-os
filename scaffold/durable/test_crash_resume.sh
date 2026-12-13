#!/usr/bin/env bash
# S0-06 acceptance entry point (Linux / WSL). Kills the pipeline with SIGKILL (kill -9) during each of the
# five steps plus a torn-receipt-write case, resumes, and checks: step counts (1 before the kill, 2 for the
# killed step, 1 after), exactly one valid receipt, idempotent second `start` with the same work id,
# executor-boundary INTERRUPTED record. Each case uses a fresh state dir. Prints PASS/FAIL per case.
#   PY=/path/to/python-with-dbos bash scaffold/durable/test_crash_resume.sh [--cases execute store_receipt_torn] [--out file.json]
# In the owned WSL distro use run_matrix_wsl.sh (hash-verified venv). The stub route means receipts are NOT_RUN
# for model routes by design; this proves durability mechanics only.
set -euo pipefail
PY=${PY:-python3}
HERE="$(cd "$(dirname "$0")" && pwd)"
exec "$PY" -I -B "$HERE/crash_matrix.py" --python "$PY" "$@"

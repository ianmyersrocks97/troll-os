#!/usr/bin/env bash
# S0-06 acceptance test: kill -9 during `execute`, restart, confirm resume at the right step
# and exactly one receipt. Linux/WSL2. Needs: python with dbos installed, fixtures built.
set -euo pipefail
PY=${PY:-python3}
HERE="$(cd "$(dirname "$0")" && pwd)"
export HIVE_STATE_DIR="$(mktemp -d)"
WID="HX-S0-06-crash-$$"
DB="$HERE/../evals/hive_sql/data/shop.sqlite"
[ -f "$DB" ] || "$PY" "$HERE/../evals/hive_sql/build_fixtures.py" --out-dev "$HERE/../evals/hive_sql/data" --out-holdout "$(mktemp -d)" >/dev/null

HIVE_TEST_EXECUTE_DELAY=8 "$PY" "$HERE/hive_pipeline.py" start --work-id "$WID" --expected '[[40]]' &
PID=$!
for _ in $(seq 1 80); do grep -q "$WID execute" "$HIVE_STATE_DIR/effects.log" 2>/dev/null && break; sleep 0.25; done
kill -9 "$PID"; wait "$PID" 2>/dev/null || true
echo "--- killed during execute; effects so far:"; cat "$HIVE_STATE_DIR/effects.log"
[ ! -e "$HIVE_STATE_DIR/receipts/$WID.json" ] || { echo "FAIL receipt written before crash"; exit 1; }

"$PY" "$HERE/hive_pipeline.py" resume
echo "--- after resume:"; cat "$HIVE_STATE_DIR/effects.log"
[ -e "$HIVE_STATE_DIR/receipts/$WID.json" ] || { echo "FAIL resume exited without finishing the workflow"; exit 1; }
"$PY" "$HERE/hive_pipeline.py" start --work-id "$WID" --expected '[[40]]'   # same id again: must not duplicate

count() { grep -c "$WID $1" "$HIVE_STATE_DIR/effects.log" || true; }
fail=0
[ "$(count intake)" = 1 ] || { echo "FAIL intake ran $(count intake)x (want 1)"; fail=1; }
[ "$(count route)" = 1 ]  || { echo "FAIL route ran $(count route)x (want 1)"; fail=1; }
[ "$(count execute)" = 2 ] || { echo "FAIL execute ran $(count execute)x (want 2: killed + resumed)"; fail=1; }
[ "$(count store_receipt)" = 1 ] || { echo "FAIL store_receipt ran $(count store_receipt)x (want 1)"; fail=1; }
n=$(ls "$HIVE_STATE_DIR/receipts" | grep -c "$WID" || true)
[ "$n" = 1 ] || { echo "FAIL $n receipts (want 1)"; fail=1; }
grep -q '"status": "NOT_RUN"' "$HIVE_STATE_DIR/receipts/$WID.json" || { echo "FAIL stub run must be NOT_RUN"; fail=1; }
grep -q '"passed": true' "$HIVE_STATE_DIR/receipts/$WID.json" || { echo "FAIL verifier did not pass the stub SQL"; fail=1; }
[ $fail = 0 ] && echo "PASS crash/resume: completed steps not repeated, one receipt, stub marked NOT_RUN"
exit $fail

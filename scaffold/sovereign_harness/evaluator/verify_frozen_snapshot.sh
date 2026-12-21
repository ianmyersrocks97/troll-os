#!/usr/bin/env bash
# Frozen-snapshot verifier (bash entry point for Linux CI / evaluator VMs).
# Runs the git integrity checks natively (defence in depth), then delegates the
# full verification, including JUnit parsing, to verify_frozen_snapshot.py.
#
#   evaluator/verify_frozen_snapshot.sh --repo DIR --junit FILE [more verifier args]
#
# Exit: 0 verified, 1 failed, 2 usage error.
set -euo pipefail
export LC_ALL=C

usage() { echo "usage: $0 --repo DIR --junit FILE [--manifest F] [--min-tests N] ..." >&2; exit 2; }
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ARGS=("$@")
REPO=""
JUNIT=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo) [[ $# -ge 2 ]] || usage; REPO="$2"; shift 2 ;;
    --junit) [[ $# -ge 2 ]] || usage; JUNIT="$2"; shift 2 ;;
    -h|--help) usage ;;
    *) shift ;;
  esac
done
[[ -n "$REPO" && -n "$JUNIT" ]] || usage
[[ -d "$REPO" ]] || { echo "FAIL: repo not found: $REPO" >&2; exit 2; }

fail=0

# 1. Hidden index flags: lowercase tag = assume-unchanged, S/s = skip-worktree.
hidden="$(git -C "$REPO" ls-files -v | grep -E '^[abcdefghijklmnopqrstuvwxyzS] ' || true)"
if [[ -n "$hidden" ]]; then
  echo "FAIL: index entries hidden from git status:" >&2
  echo "$hidden" >&2
  fail=1
fi

# 2. Residual revert / cherry-pick / merge / rebase state.
for name in REVERT_HEAD CHERRY_PICK_HEAD MERGE_HEAD REBASE_HEAD BISECT_LOG sequencer rebase-merge rebase-apply; do
  p="$(git -C "$REPO" rev-parse --git-path "$name")"
  [[ "$p" = /* || "$p" =~ ^[A-Za-z]: ]] || p="$REPO/$p"
  if [[ -e "$p" ]]; then
    echo "FAIL: residual sequencer state: $name" >&2
    fail=1
  fi
done

# 3. JUnit must exist and be non-empty before we even parse it.
if [[ ! -s "$JUNIT" ]]; then
  echo "FAIL: JUnit report missing or empty: $JUNIT" >&2
  fail=1
fi

# 4. Full verification (JUnit counts, clean tree, hooks, manifest).
PY="${PYTHON:-}"
if [[ -z "$PY" ]]; then
  if command -v python3 >/dev/null 2>&1; then PY=python3; else PY=python; fi
fi
if ! "$PY" "$SCRIPT_DIR/verify_frozen_snapshot.py" "${ARGS[@]}"; then
  fail=1
fi

if [[ "$fail" -ne 0 ]]; then
  echo "VERIFICATION FAILED" >&2
fi
exit "$fail"

#!/usr/bin/env bash
# Run a coding agent inside a bubblewrap (bwrap) sandbox. LINUX ONLY.
#
#   sandbox/run_agent_sandbox.sh /path/to/workspace -- <agent command...>
#
# Layout inside the sandbox:
#   /work            workspace (read-write): the only writable project path
#   /harness         this repo (read-only): AGENTS.md, git_guard, inspectors
#   /usr, /etc, ...  host system (read-only)
#   network          disabled (--unshare-net); use the loopback gateway via a
#                    socket bind if you need LLM access, never the open internet
# git is shadowed by sandbox/git_guard.py (blocks --no-verify, assume-unchanged, ...).
# The frozen manifest and JUnit evidence live OUTSIDE /work and are checked by
# the evaluator after the agent exits.
set -euo pipefail

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "SKIP: bubblewrap sandbox requires Linux (see sandbox/README.md for Windows options)" >&2
  exit 3
fi
command -v bwrap >/dev/null 2>&1 || { echo "SKIP: bwrap not installed" >&2; exit 3; }
[[ $# -ge 3 && "$2" == "--" ]] || { echo "usage: $0 WORKSPACE -- CMD..." >&2; exit 2; }

WORKSPACE="$(realpath "$1")"; shift 2
HARNESS="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REAL_GIT="$(command -v git)"
[[ -d "$WORKSPACE/.git" ]] || { echo "workspace must be a git repository" >&2; exit 2; }

exec bwrap \
  --die-with-parent --new-session \
  --unshare-all --unshare-net \
  --ro-bind /usr /usr --ro-bind /etc /etc \
  --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --proc /proc --dev /dev --tmpfs /tmp \
  --ro-bind "$HARNESS" /harness \
  --ro-bind "$REAL_GIT" /real-git \
  --bind "$WORKSPACE" /work \
  --ro-bind "$WORKSPACE/.git/hooks" /work/.git/hooks \
  --chdir /work \
  --clearenv \
  --setenv PATH "/harness/sandbox/shim:/usr/bin" \
  --setenv HOME /tmp \
  --setenv GIT_GUARD_REAL_GIT /real-git \
  --setenv GIT_CONFIG_NOSYSTEM 1 \
  -- "$@"

#!/bin/sh
# STOP without the STOP service: when that is missing or hangs, a mark alone still ends what is running. As long as one of the
# marks is there nothing in the slice stays alive. It only ever ends things. STOP is cleared by troll-stop.py alone.
# "$1": another folder instead of /, for the tests.
r=${1:-} own=$r/var/lib/troll-os/STOP core=$r/var/lib/hexgenie/STOP pending=$r/var/lib/hexgenie/coordinator/stop_pending.json
now=$r/run/hexgenie/STOP keys=$r/run/troll-stop-keys/STOP slice=$r/sys/fs/cgroup/troll.slice/troll-ai.slice
is() { [ -e "$1" ] || [ -L "$1" ]; }
others() { is "$core" || is "$pending" || is "$now" || is "$keys"; }
runs() { grep -q "populated 1" "$slice/cgroup.events" 2>/dev/null; }

while is "$own" || others; do
  # The STOP service's own mark, so that this STOP outlives a power cut. While STOP is being cleared that one goes last.
  if ! is "$own" && others; then
    : > "$own" && sync "$own" "$(dirname "$own")" && echo "STOP was not written down by its service. It is now."
  fi
  # Only the keys know of it: then the AI core is told by its own mark, in its own name. The folder belongs to it.
  if is "$keys"; then
    is "$core" || (umask 077; if [ -n "$r" ]; then : > "$core"; else setpriv --reuid hexgenie --regid hexgenie --clear-groups sh -c ': > "$1"' - "$core"; fi)
    if is "$own" && is "$core"; then rm -f "$keys"; fi
  fi
  if runs; then
    { is "$own" || others; } && echo 1 > "$slice/cgroup.kill"
    [ -n "$r" ] || systemctl stop --no-block troll-ai.slice
    echo "Something was still running under STOP. It was ended."
  fi
  sleep 1
done

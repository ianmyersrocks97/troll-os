#!/bin/sh
# STOP without the STOP service: when that is missing or hangs, a mark alone still ends what is running. As long as one of the
# marks is there nothing in the slice stays alive. It only ever ends things. STOP is cleared by troll-stop.py alone.
#
# Ending comes first, each second, and this loop waits for no drive and no other program. Whatever can hang or fail (writing
# STOP down, asking systemd) runs beside it, one of each at a time, and is begun again when it went away.
# "$1": another folder instead of /, for the tests.
r=${1:-} own=$r/var/lib/troll-os/STOP core=$r/var/lib/hexgenie/STOP pending=$r/var/lib/hexgenie/coordinator/stop_pending.json
now=$r/run/hexgenie/STOP keys=$r/run/troll-stop-keys/STOP slice=$r/sys/fs/cgroup/troll.slice/troll-ai.slice
is() { [ -e "$1" ] || [ -L "$1" ]; }
others() { is "$core" || is "$pending" || is "$now" || is "$keys"; }
on() { is "$own" || others; }
runs() {   # what cannot be read counts as running
  [ -d "$slice" ] || return 1
  while read -r what n; do [ "$what $n" != "populated 0" ] || return 1; done 2>/dev/null < "$slice/cgroup.events"
  return 0
}

# On the drive, both the mark and its name in the folder. Any "no" here means: not yet, again in a second.
written() {
  # The STOP service's own mark, so that this STOP outlives a power cut. While STOP is being cleared that one goes last.
  is "$own" || { others && touch "$own"; } || return 1
  sync "$own" "${own%/*}" || return 1
  is "$keys" || return 0
  # Only the keys know of it: then the AI core is told by its own mark, in its own name. The folder belongs to it.
  as=; [ -n "$r" ] || as="setpriv --reuid hexgenie --regid hexgenie --clear-groups"
  $as sh -c 'umask 077; [ -e "$1" ] || [ -L "$1" ] || touch "$1"; sync "$1" "${1%/*}"' - "$core" || return 1
  # Only now may the mark in memory go. It is the only trace of this STOP until both others are on the drive.
  is "$own" && is "$core" && rm -f "$keys"
}
write_down() {
  safe=no said=no
  while on; do
    if [ $safe = no ] || is "$keys" || ! is "$own"; then
      if written 2>/dev/null; then safe=yes
      else
        safe=no
        [ $said = yes ] || echo "STOP is not written down yet. It counts, and I keep trying."
        said=yes
      fi
    fi
    sleep 1
  done
}
tell_systemd() {
  echo "Something was still running under STOP. It was ended."
  [ -n "$r" ] || timeout -k 1 10 systemctl stop --no-block troll-ai.slice   # also stops what would start again
}

writer= teller=
while on; do
  if runs; then
    on && echo 1 2>/dev/null > "$slice/cgroup.kill"
    [ -n "$teller" ] && kill -0 "$teller" 2>/dev/null || { tell_systemd & teller=$!; }
  fi
  [ -n "$writer" ] && kill -0 "$writer" 2>/dev/null || { write_down & writer=$!; }
  sleep 1
done

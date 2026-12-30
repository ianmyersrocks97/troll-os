#!/bin/sh
# The X server of the safe screen (troll-safe-x.service). A new key at every start, readable by this account only.
set -eu
umask 077
at=/run/troll-screen
# An Xauthority entry for every display: family, no address, no number, the name (18 letters), 16 random bytes.
{ printf '\377\377\000\000\000\000\000\022MIT-MAGIC-COOKIE-1\000\020'; head -c 16 /dev/urandom; } > "$at/key.new"
mv "$at/key.new" "$at/key"
rm -f /tmp/.X0-lock /tmp/.X11-unix/X0
exec /usr/bin/Xorg :0 vt7 -keeptty -noreset -nolisten tcp -nolisten local -auth "$at/key" -extension GLX -logfile /dev/null -verbose 3

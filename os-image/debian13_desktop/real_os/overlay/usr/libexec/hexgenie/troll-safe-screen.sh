#!/bin/sh
# The safe screen starts without a graphics driver, so there is no screen device for Sway. An X server on the firmware's picture
# (troll-safe-x.service, /dev/fb0) carries it instead. Sway sees /run/troll-screen as its own folder $XDG_RUNTIME_DIR.
set -eu
at=$XDG_RUNTIME_DIR
rm -f "$SWAYSOCK"
if ! grep -qsx connected /sys/class/drm/card*-*/status; then
  [ -c /dev/fb0 ] || { echo "This PC has no picture to draw on: no screen device and no /dev/fb0." >&2; exit 1; }
  n=0
  while [ ! -S "$at/x/X0" ]; do
    n=$((n + 1))
    [ "$n" -le 120 ] || { echo "The X server did not start." >&2; exit 1; }
    sleep 0.5
  done
  export DISPLAY="unix:$at/x/X0" XAUTHORITY="$at/key" WLR_BACKENDS=x11 WLR_X11_OUTPUTS=1 WLR_RENDERER=pixman
  size="output * mode --custom $(tr , x < /sys/class/graphics/fb0/virtual_size)"      # one window as large as the screen
else
  size=
fi
cat > "$at/safe-screen.conf" <<EOF
include /etc/hexgenie/sway/config
$size
EOF
exec /usr/bin/sway -c "$at/safe-screen.conf"

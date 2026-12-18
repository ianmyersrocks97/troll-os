#!/bin/sh
# Start Sway; use the headless pixman backend when no physical DRM connector is connected.
set -eu
connected=0
for s in /sys/class/drm/card*-*/status; do
  [ -e "$s" ] && [ "$(cat "$s")" = connected ] && connected=1
done
if [ "$connected" = 0 ]; then
  export WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1
fi
exec /usr/bin/sway -c /etc/hexgenie/sway/config

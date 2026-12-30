#!/bin/sh
# The safe screen starts without a graphics driver, so there is no screen device for Sway. An X server on the firmware's picture
# (/dev/fb0) carries it instead. Same account, and its socket and key are in this service's own /tmp: nobody else reaches it.
set -eu
for s in /sys/class/drm/card*-*/status; do
  if [ "$(cat "$s" 2>/dev/null)" = connected ]; then exec /usr/libexec/hexgenie/sway-launch.sh; fi
done
[ -c /dev/fb0 ] || { echo "This PC has no picture to draw on: no screen device and no /dev/fb0." >&2; exit 1; }
export DISPLAY=:0 XAUTHORITY=/tmp/x-key
rm -f /tmp/.X0-lock /tmp/.X11-unix/X0
python3 -I -c 'import os, struct
part = lambda b: struct.pack(">H", len(b)) + b
with open(os.environ["XAUTHORITY"], "wb", opener=lambda p, f: os.open(p, f, 0o600)) as f:
    f.write(b"\xff\xff" + part(b"") + part(b"") + part(b"MIT-MAGIC-COOKIE-1") + part(os.urandom(16)))'
/usr/bin/Xorg :0 vt7 -keeptty -noreset -nolisten tcp -auth "$XAUTHORITY" -extension GLX -logfile "$TMPDIR/safe-screen.log" &
x=$!
n=0
while [ ! -S /tmp/.X11-unix/X0 ]; do
  n=$((n + 1))
  if [ "$n" -gt 120 ] || ! kill -0 "$x" 2>/dev/null; then echo "The X server did not start." >&2; exit 1; fi
  sleep 0.5
done
# One window as large as the screen. The words stay until the person closes them; two short lines, so a small screen shows all.
cat > "$TMPDIR/safe-screen.conf" <<EOF
include /etc/hexgenie/sway/config
output * mode --custom $(tr , x < /sys/class/graphics/fb0/virtual_size)
exec swaynag --layer overlay --type warning --dismiss-button "OK" --message "To leave: press the PC's power button once, then start the PC again. If it stays dark then, wait: this screen comes back."
exec swaynag --layer overlay --type warning --dismiss-button "OK" --message "Safe screen: you chose it, or the other screens showed nothing. It is slow. AI models and downloads are off."
EOF
export WLR_BACKENDS=x11 WLR_X11_OUTPUTS=1 WLR_RENDERER=pixman
exec /usr/bin/sway -c "$TMPDIR/safe-screen.conf"

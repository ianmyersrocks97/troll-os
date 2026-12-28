#!/bin/sh
# Say that Trollie could not open, and take the message away by itself as soon as he is back.
set -eu
note() {
  method=$1; shift
  gdbus call --session --dest org.freedesktop.Notifications --object-path /org/freedesktop/Notifications \
    --method "org.freedesktop.Notifications.$method" "$@"
}
id=$(note Notify "Troll OS" 0 troll-os "Trollie could not open" \
  "Your desktop and apps still work. Press Super+Home to try Trollie again." "[]" "{'urgency': <byte 2>}" 0 |
  sed 's/^(uint32 \([0-9]*\),)$/\1/')
# His folder is emptied when he stops, so this file is always about the Trollie running now.
until grep -q '"live": *true' "$XDG_RUNTIME_DIR/troll-home/kiosk-state.json" 2>/dev/null; do sleep 2; done
note CloseNotification "$id" || true

#!/bin/sh
# The desktop keys and the Trollie icon. home: start Trollie, also after repeated crashes. ask, reload: one of its two flags.
set -eu
run="$XDG_RUNTIME_DIR/troll-home"
start() {
  systemctl --user reset-failed troll-home.service 2>/dev/null || true
  systemctl --user start troll-home.service
}
case "${1:-}" in
  home) start ;;
  ask) start; : > "$run/kiosk-focus-intent" ;;
  reload) start; : > "$run/kiosk-reload" ;;
  *) exit 2 ;;
esac

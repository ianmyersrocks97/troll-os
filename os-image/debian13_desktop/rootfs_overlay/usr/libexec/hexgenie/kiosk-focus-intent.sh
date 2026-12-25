#!/bin/sh
# Super+Space: ask the kiosk host to focus the Intent Bar. Does not touch jobs, STOP, or network policy.
set -eu
flag=/run/hexgenie/kiosk-focus-intent
umask 077
date -u +%Y-%m-%dT%H:%M:%SZ > "$flag"

#!/bin/sh
# Super+Z: ask the kiosk host to reload the WebView. Does not touch jobs or STOP.
set -eu
flag=/run/hexgenie/kiosk-reload
umask 077
date -u +%Y-%m-%dT%H:%M:%SZ > "$flag"

#!/bin/sh
# Super+Space: ask the kiosk host to focus the Intent Bar. Does not touch jobs, STOP, or network policy.
set -eu
dir=/run/hexgenie
flag="$dir/kiosk-focus-intent"
[ ! -L "$dir" ] || exit 1
[ -d "$dir" ] || exit 1
umask 077
tmp="$(mktemp "$dir/kiosk-focus-intent.XXXXXX")"
trap 'rm -f "$tmp"' EXIT INT TERM
date -u +%Y-%m-%dT%H:%M:%SZ > "$tmp"
rm -f "$flag"
mv -f "$tmp" "$flag"
trap - EXIT INT TERM

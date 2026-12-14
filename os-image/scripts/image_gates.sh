#!/usr/bin/env bash
# Post-build gates: Syft SBOM of the OS image + both quadlet payload images, strict no-AGPL gate, secret scan of the image filesystem.
# Usage: image_gates.sh <release-id>   Evidence goes to $EVIDENCE_DIR.
# Every invocation owns two fresh mktemp -d dirs under $EVIDENCE_DIR: .scratch-<release-id>.* (syft TMPDIR + fs export, always
# removed) and gate-<release-id>.* (the reports, kept, written under their usual names; its path goes to stderr). Nothing else
# under $EVIDENCE_DIR is read, reused, overwritten or removed, so repeat or parallel runs of one release id are safe.
# Exit: 1 = AGPL or secret found (hard FAIL), 2 = unknown licence (BLOCKED), 64 = unsafe release id;
# any tool failure exits with that tool's own nonzero code (partial reports of such a run are removed).
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"; cd "$here"
rel="${1:?release id}"; ev="${EVIDENCE_DIR:?set EVIDENCE_DIR}"
# the release id becomes file and image names: accept only a plain token, before any effect
LC_ALL=C
case "$rel" in *[!A-Za-z0-9._-]*|[!A-Za-z0-9]*|*..*) rel_bad=1;; *) rel_bad=0;; esac
[ "$rel_bad" = 0 ] && [ "${#rel}" -le 64 ] || { echo "image_gates: unsafe release id" >&2; exit 64; }
img="localhost/hexgenieos-image:${rel}"
mkdir -p -- "$ev"
cid=""; root=""; out=""; fin=0
cleanup() {   # removes only what this invocation created: its container, scratch root, and its report dir unless the gates completed
  local rc=$?; trap - EXIT
  # cid is set only after a successful create and exact id validation; a failed removal can never turn into exit 0
  [ -z "$cid" ] || podman rm "$cid" >/dev/null 2>&1 || { echo "image_gates: container $cid not removed" >&2; [ "$rc" != 0 ] || rc=1; }
  case "$root" in "$ev"/.scratch-*) rm -rf -- "$root" || { [ "$rc" != 0 ] || rc=1; } ;; esac
  case "$out" in "$ev"/gate-*) [ "$fin" = 1 ] || rm -rf -- "$out" || { [ "$rc" != 0 ] || rc=1; } ;; esac
  exit "$rc"
}
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM HUP
root="$(mktemp -d "$ev/.scratch-${rel}.XXXXXX")"; out="$(mktemp -d "$ev/gate-${rel}.XXXXXX")"
# syft unpacks the 8 GB image into $TMPDIR; /tmp is a 4.9 GB tmpfs on Fedora cloud guests (first run failed: ENOSPC) -> use disk, in our own root
export TMPDIR="$root/tmp"; mkdir -- "$TMPDIR"
syft "containers-storage:${img}" -o syft-json > "$out/sbom-os-${rel}.json"
lite="$(python3 -I -c 'import json;print(json.load(open("pins/os-pins.yaml"))["gateway_quadlet_images"]["litellm"]["image"])')"
swap="$(python3 -I -c 'import json;print(json.load(open("pins/os-pins.yaml"))["gateway_quadlet_images"]["llama_swap_cpu"]["image"])')"
[ -n "$lite" ] && [ -n "$swap" ] || { echo "image_gates: payload image pins missing" >&2; exit 1; }
syft "registry:${lite}" -o syft-json > "$out/sbom-litellm.json"
syft "registry:${swap}" -o syft-json > "$out/sbom-llama-swap.json"
for f in "sbom-os-${rel}.json" sbom-litellm.json sbom-llama-swap.json; do [ -s "$out/$f" ] || { echo "image_gates: empty SBOM $f" >&2; exit 1; }; done
# One licence gate per payload so a third-party payload's BLOCKED cannot hide, or be hidden by, the OS image's own result.
lg=0
for pair in "os=$out/sbom-os-${rel}.json" "litellm=$out/sbom-litellm.json" "llama-swap=$out/sbom-llama-swap.json"; do
  n="${pair%%=*}"; r=0
  python3 -I scripts/license_gate.py --sbom "$pair" --resolutions pins/licence-resolutions.json --out "$out/license-gate-${n}-${rel}.json" || r=$?
  [ "$r" != 0 ] || [ -s "$out/license-gate-${n}-${rel}.json" ] || r=2   # a clean exit without a report is not a pass
  # precedence: 1 (AGPL = hard FAIL) beats 2 (unknown licence = BLOCKED) beats 0; never max() over mixed codes
  if [ "$r" = 1 ]; then lg=1; elif [ "$r" != 0 ] && [ "$lg" != 1 ]; then lg=2; fi
done
cout="$(podman create "$img" /bin/true)"   # errexit: a failed create exits with its own code, and whatever it printed is never trusted
case "$cout" in *[!0-9a-f]*) cout="";; esac   # one full 64-char lowercase hex id; any name, option, newline or short value is refused
[ "${#cout}" = 64 ] || { echo "image_gates: malformed container id" >&2; exit 1; }
cid="$cout"
podman export "$cid" > "$root/fs.tar"
[ -s "$root/fs.tar" ] || { echo "image_gates: empty image export" >&2; exit 1; }
podman rm "$cid" >/dev/null   # errexit: a failed removal fails the run (cleanup retries once)
cid=""
ss=0; python3 -I scripts/secret_scan.py --tar "$root/fs.tar" --out "$out/secret-scan-image-${rel}.json" || ss=$?
[ "$ss" != 0 ] || [ -s "$out/secret-scan-image-${rel}.json" ] || ss=1   # a clean exit without a report is not a pass
rm -f -- "$root/fs.tar"
fin=1; echo "image_gates: evidence in $out" >&2
echo "license_gate_rc=${lg} secret_scan_rc=${ss}"
# exit 1 = AGPL or secret found (hard FAIL, takes precedence); exit 2 = unknown licence (BLOCKED). Both stop publication, including the private dev package.
[ "$ss" = 0 ] || exit 1
[ "$lg" = 0 ] || exit "$lg"

# Fedora 44 minimal base (candidate A): expanded-size measurement (2026-12-16)

Data only. Closes the "expanded size unmeasured" gap in `../fedora_min/REPORT.md` for the two-layer image `quay.io/bootc-devel/fedora-bootc-44-minimal` (amd64 manifest `sha256:1f8cdde3…ff5d`). No licence waiver, product-trust, install or boot claim is made.

Check it (pinned runtime, offline):
`python -I -B verify_fedora_measure.py` (exit 2 = consistent, trust gaps + a fit BLOCKER remain; 1 = a check failed)
`python -I -B test_verify_fedora_measure.py` (24 tests: synthetic tar.gz layers, bomb/hash/length/truncation refusals, whiteout merge, 21 report mutations, one real-blob rescan that reproduces `measurement.json` byte for byte when the scratch blobs exist)
Optional full re-check: `verify_fedora_measure.py --rescan --blobs D:/hive-work/genesis-checks-1217/fedora-measure/blobs`.

## What was done (exact scope)

1. Preconditions: no `STOP` file in the repo root, `ledger/overseer`, or the scratch dir; pinned runtime `python-no-build-s0-02-fix` = Python 3.11.9 under `-IB`; D: had 303 GB free (>12 GB); `fedora_min` tests (18) and verifier (exit 2) re-run clean. **Pin status:** `fedora_min/` is untracked in Git (no commit contains it), so "frozen" here means `candidate.json` sha256 `40d09010…2ba8`, recorded in the report and checked by the verifier.
2. `fetch_layers.py` (not part of the verifier): anonymous public pull grant from quay.io, sent to quay.io only; layer blobs by pinned digest; the registry redirected to `cdn01.quay.io` (HTTPS only, host allow-list `*.quay.io`, `*.cloudfront.net`, no auth header to the CDN); stream-capped at the pinned size; accepted only if length and sha256 both equal the pin. Fetched 437,929,773 + 443 bytes (< 500 MB), both matched. Blobs sit in `D:/hive-work/genesis-checks-1217/fedora-measure/blobs`; nothing was extracted, mounted or executed.
3. `verify_fedora_measure.py --scan`: compressed length + sha256 checked first; then gzip → tar header parse only (data skipped, never held), with the uncompressed stream hashed and compared to the pinned `diff_id` (both matched). Bounds: 8 GiB decompressed per layer, 2,000,000 entries, 4096-char names. Output is `measurement.json` (sanitised: no host paths, user names or credentials; the verifier greps for them).

## Findings (all from tar headers; exact unless marked heuristic)

| | layer 0 | layer 1 | merged |
|---|---|---|---|
| compressed bytes | 437,929,773 | 443 | 437,930,216 |
| uncompressed tar bytes | 753,402,368 | 4,096 | 753,406,464 |
| entries (reg/dir/sym/hardlink) | 14,760 / 4,463 / 2,910 / 582 | 1 / 3 / 0 / 0 | 22,717 paths |
| regular-file bytes | 737,944,846 | 616 | 737,945,462 |
| 4 KiB-block footprint (heuristic) | 790,331,392 | 16,384 | 790,339,584 |

- **Whiteouts:** none (0 `.wh.*`, 0 opaque dirs). Layer 1 is only `usr/share/buildinfo/labels.json` (616 B) plus three directories, so it removes nothing.
- **Boot artifacts (path classes only; nothing booted or parsed):** kernel `usr/lib/modules/7.3.8-200.fc44.x86_64/{vmlinuz (19.3 MB), initramfs.img (68.5 MB)}` plus `System.map`; the modules dir is 247 MB of file bytes; EFI binaries `shim`/`grubx64.efi` etc. under `usr/lib/efi/` (7 files, 6.2 MB); 312 GRUB files (5.9 MB); 13 bootupd metadata files; `/boot` is an empty directory entry. The kernel path matches the SBOM's `kernel-core 7.3.8-200.fc44`.
- **Path safety:** 0 absolute names, `..` names, over-long names, NUL/odd names, devices or FIFOs. Normal rootfs facts counted, never acted on: 8 setuid/setgid files, 352 absolute symlinks, 1,261 symlinks containing `..`.
- Largest files: initramfs 68.5 MB, `podman` 45.4 MB, `skopeo` 26.2 MB, rpm-ostree base rpmdb 20.1 MB, `vmlinuz` 19.3 MB, `bootc` 17.9 MB.

## Fit against the 60 GB planning cap (heuristic; assumptions printed in the report)

Heuristic expanded size = 4 KiB block rounding + 256 B per entry = **796,163,840 B (1×)**; conservative = **×2** (one extracted copy in the builder plus one installed copy; ostree hardlink dedup not credited) = **1,592,327,680 B**. Pinned budget: 43,002,783,744 preserved + 5 GiB overlay + target, plus staged compressed layers + context (+ bootc-image-builder 208,913,927 B).

| accounting | result at 10 GiB target |
|---|---|
| expanded bytes **additive** to the 60 GB sum, ×2, with bib | **does not fit**: deficit 1,349,926,127 B; largest target 9,387,492,113 B (8.74 GiB) |
| additive, ×2, no bib | does not fit: deficit 1,141,012,200 B; largest target 9,596,406,040 B |
| additive, ×1, with bib | does not fit: deficit 553,762,287 B; largest target 10,183,655,953 B (9.48 GiB) |
| installed copy **inside** the 10 GiB target (not additive) | fits: 1× needs 0.80 GB, 9.94 GB free for payload |
| builder-side copy inside the 5 GiB overlay (the `fedora_min` premise) | fits: 4.57 GB free |

Break-even: the prior margin with bib was 242,401,553 B, which is only **0.304×** the 1× estimate. So the "fits at 10 GiB" statement in `fedora_min` holds only if the expanded data is counted *inside* the existing target/overlay terms and not in addition. Which accounting applies is a layout decision for the owner; this work changes no accounting rule. The verifier reports the strict (additive ×2) result as a `BLOCKER` row, not a verdict on the layout.

## Trust gap (unchanged by this measurement)

- Layer bytes are proven equal to what the registry manifest names (pinned sha256, plus diff_id), over TLS. The upstream cosign signature is still **unverified** (no public key published) and no RPM signature was checked (no rpmdb or file content was read).
- Only headers were parsed: package identity, licences (the unresolved SBOM classes) and SELinux labels are as before; nothing here clears D13.
- Unmeasured: bootc-image-builder expanded size, application payload, container-storage/ostree-repo overhead, any boot or disk image; the ×2 factor and 4 KiB/256 B figures are assumptions.
- The `bootc-devel` registry is a development location (README: subject to change); the pin is by digest only.

Files: `measurement.json` (report), `verify_fedora_measure.py` (scanner + verifier, no network/subprocess/extraction, asserted by a test), `test_verify_fedora_measure.py`, `fetch_layers.py` (one-shot, network, not imported by the verifier). Scratch copy of the report: `D:/hive-work/genesis-checks-1217/fedora-measure/measurement.json`.

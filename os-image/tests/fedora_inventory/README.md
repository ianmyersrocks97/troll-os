# Fedora 44 minimal base (candidate A): rpmdb inventory, RPM header signatures, file digests (2026-12-17)

Data + checker only, fully offline and inert, for `quay.io/bootc-devel/fedora-bootc-44-minimal` (amd64 manifest `sha256:1f8cdde3…ff5d`). It reads the two already verified layers in scratch; nothing is fetched, extracted, mounted, installed or executed. **No licence waiver, product-trust, install, boot or admission claim is made** (D13 stands: counsel signs; nothing here is a legal conclusion).

## Commands (all offline)

Pinned runtime (preferred), from `os-image/tests/fedora_inventory/`:

```
PY=D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe     # Python 3.11.9
$PY -IB fedora_inventory.py                                    # verify inventory.json offline (exit 2 = consistent, open items remain; 1 = a check FAILED)
$PY -IB fedora_inventory.py --rescan --blobs D:/hive-work/genesis-checks-1217/fedora-measure/blobs --meta D:/hive-work/genesis-checks-1217/fedora-min
$PY -IB fedora_inventory.py --scan   --blobs <blobs> --meta <meta> --out <file> --date 2026-12-17   # (re)write the report
$PY -IB test_fedora_inventory.py                               # 55 tests, ~17 s
```

Unprivileged WSL (also run, same results): `wsl -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S <script> …` with `/mnt/d/...` paths (Python 3.12.3, SQLite 3.45.1; `--rescan` reproduced the report, tests 55 OK, 2 skipped because the real-blob tests hard-code `D:/` scratch paths).

Reads: `../fedora_min/candidate.json` (pins), the two layer blobs, `fedora-min/devmin-sbom.spdx.json` (SPDX witness, hash-pinned) and `fedora-min/keys/RPM-GPG-KEY-fedora-44-primary` (hash- and fingerprint-pinned). Imports the sibling modules `fedora_measure/verify_fedora_measure.py` and `fedora_min/verify_fedora_min.py` (read-only reuse of `Tap`, `sha_file`, `jload`, CRC24). The module has no network, subprocess, `extractall`, `ctypes` or `load_extension` (asserted by a test).

## What the program does

1. **Rehash.** Each layer: length + sha256 against the pin before parsing; then gzip → tar stream with an 8 GiB / 2,000,000-entry bound, hashing the uncompressed stream to the pinned `diff_id`. Whiteout markers, absolute / `..` / NUL / over-long names make it fail closed.
2. **One streaming pass.** Regular-file bytes are only hashed (sha256); under `usr/share/licenses/` the first 4 MiB are searched for AGPL text. Exactly one member, `usr/lib/sysimage/rpm-ostree-base-db/rpmdb.sqlite` (20,099,072 B, sha256 `119feef0…50b3`, `usr/share/rpm/rpmdb.sqlite` is a hardlink to it), is copied (≤ 64 MiB) to an `O_EXCL` file in a fresh work dir created by the program and removed at the end (a planted file makes it refuse).
3. **SQLite read.** `mode=ro&immutable=1`, `query_only=ON`, `trusted_schema=OFF`, `quick_check`, schema allow-list (tables/indexes only, expected table names, the exact `Packages` definition; no views, triggers or virtual tables), an authorizer that denies everything except SELECT/READ, a progress-handler work bound, and row/blob/total bounds. Header consistency (page size × page count = file length) is checked first. Only `Packages`, `Name` and `Sha1header` are read.
4. **Header parse.** Strict: lengths, types, alignment, duplicate tags, region trailer, no data over the trailer. The original signed header (region) is rebuilt and checked against `SHA256HEADER` and `SHA1HEADER`.
5. **Signature.** `RSAHEADER` (tag 268) is verified in pure Python (PKCS#1 v1.5, SHA-2 only; SHA-1/MD5 refused, key ≥ 2048 bits, issuer fingerprint must be the pinned key) against **only** the pinned Fedora 44 primary key. The key file hash, v4 fingerprint, armor CRC and its own self-signature are checked, plus no revocation and no expiry.
6. **Inventory vs SPDX witness.** name/epoch/version/release/arch sets, `LICENSE` vs `licenseDeclared`, `SOURCERPM` vs purl `upstream`, `versionInfo`.
7. **File content.** Every signed per-file SHA-256 (`FILEDIGESTS`, algo 8) against the hashed layer file, after resolving symlinked ancestors (`/lib` → `usr/lib`). Files no signed header lists are classified as content-identical to a signed digest or unattested.
8. **Licence checks.** Distinct ids, `LicenseRef-*`, legacy non-SPDX ids, AGPL strings in tags and in `usr/share/licenses` (licence-text title vs any mention).

## Results (`inventory.json`, sha256 `63237d01…2a4d`)

| Check | Result |
|---|---|
| Layers | both pinned length+sha256 and diff_id verified again |
| rpmdb | 240 packages, SQLite quick_check ok, no WAL, 50 schema objects, all allow-listed |
| Header digests | 240/240 `SHA256HEADER` and `SHA1HEADER` equal the rebuilt region; rpmdb index tables (`Name`, `Sha1header`) agree |
| **RPM header signatures** | **240/240 RSA-SHA256 verify against the pinned Fedora 44 key** (`36F6 12DC F27F 7D1A 48A8 35E4 DBFC F71C 6D9F 90A6`, RSA-4096, created 2025-01-14, no expiry, self-signature verified); signature dates 2026-01-16 … 2026-12-08, none before key creation. The image's own `etc/pki/rpm-gpg/RPM-GPG-KEY-fedora-44-primary` is byte-identical to the pinned file (consistency only, not independent trust). |
| SPDX witness | 240 = 240 RPM identities, no extras either way, no duplicates; `SOURCERPM` and `versionInfo` all equal; no AGPL/Affero string anywhere in the witness |
| Licence tag vs SPDX | 212 equal; 28 differ and are all classified generator rewrites: 13 `LicenseRef-Fedora-Public-Domain` → `LicenseRef-scancode-public-domain`, 6 syntax only (case of `and`, parentheses), 3 id rewritten (`LLVM-Exception`→`-exception`, deprecated `BSD-2-Clause-FreeBSD`→`-Views`), 6 whole expression wrapped as one `LicenseRef-…` (gettext ×3, kmscon, nss-altfiles, libtool-ltdl). 0 unclassified. |
| Signed file entries | 39,206 listed: 16,517 ghost, 13,789 regular files **digest-verified against the layer**, 4,787 dirs, 2,319 symlinks equal, 0 type conflicts, 0 unsupported digest algorithms |
| Setuid/setgid | the 8 files are all package-owned and digest-verified (util-linux ×3, util-linux-core ×2, pam ×2, grub2-tools-minimal) |
| Boot | all 7 EFI binaries and `vmlinuz` are owned by signed packages and digest-verified; **`initramfs.img` (68.5 MB) is not covered by any Fedora signature** (generated at image build) |
| AGPL | 0 AGPL licence-text files, 0 AGPL ids in any signed licence tag. 9 licence files merely mention the AGPL (GPL-3.0 §13 text in coreutils-common, cpio, gdbm-libs, gettext-envsubst, gmp, gnupg2, libksba, publicsuffix-list-dafsa; EUPL-1.2 text in util-linux). A mention is not a licence finding. |

## Unresolved issues (not waived, not admitted)

1. **12 signed files differ from their signed digest** (5 `%config`, 7 not): `selinux-policy-targeted` `file_contexts`, `file_contexts.homedirs`, `file_contexts.subs_dist`, `policy.35`; `systemd-udev` `usr/lib/kernel/install.conf`; `systemd` `usr/lib/tmpfiles.d/provision.conf`; `glibc` `gconv-modules.cache` (signed as empty); config: `setup` `etc/{passwd,group,shadow,gshadow}`, `libsemanage` `semanage.conf`. They are modified or regenerated after package install (policy store rebuild, image post-processing; `usr/share/rpm-ostree/treefile.json` carries post-process scripts). The cause of each is **unverified**: nobody executed the build recipe. These bytes are not Fedora's.
2. **107 regular files / 96,844,023 B are unattested** (not in any signed header, content not equal to a signed digest). 68.5 MB is `initramfs.img`; 20.1 MB is the rpmdb itself (the hardlink alias is counted twice by path); 8.2 MB SELinux policy artifacts under `etc/selinux/targeted/active`; kernel `modules.*` metadata (depmod output); `bootupd`, `ostree`, `dracut`, `rpm-ostree`, authselect, buildinfo bits. Another 1,284 unowned files (6.9 MB) match a signed digest (relocations).
3. **1,296 signed regular files are absent at their listed path.** 1,280 have the same content elsewhere in the layer (the `var/lib/selinux/targeted/active/*` store, 1,285 listed there, appears under `etc/selinux/targeted/active/`). 16 have no copy: `boot/grub2/grubenv`, three `etc/grub.d` scripts, five grub2 systemd files, `usr/lib/tmpfiles.d/home.conf`, and six `var/lib/selinux/targeted/active` files. Plausibly deliberate removals (treefile exclusions/post-processing) but **not verified**. 476 signed directories are absent (mostly `var/`, `run/`); 6 are replaced by symlinks (`/home`, `/media`, `/mnt`, `/root`, `/srv`, `usr/lib/sysimage/rpm`: the normal ostree layout).
4. **Licences still open (D13).** 17 signed tags contain `LicenseRef-*` (16 `Fedora-Public-Domain`, one `Fedora-Firmware` in microcode_ctl), 5 tags use lowercase `and` (not valid SPDX syntax: gettext ×3, kmscon, nss-altfiles), `libtool-ltdl` carries the legacy non-SPDX id `LGPLv2+`, and 67 packages ship no `%license` file in their signed header. The ids are **not validated against an SPDX list** (none is held offline). The SBOM's 180 Go modules (`NOASSERTION`), kernel-module `LicenseRef` classes and 3 OCI entries are untouched by this work.
5. **Trust root.** See Proof limits. The cosign signature on the image remains unverified.

## Proof limits (also printed by the verifier as `trust_gap`)

* The Fedora key is trusted only through its sha256/fingerprint pins (fetched over TLS from `src.fedoraproject.org`, fingerprint also recorded for the Fedora Cloud guest signer in the W14 packet). No key ceremony, no second source for the key file.
* `RSAHEADER` authenticates the original package header (names, versions, licence tags, file lists, `FILEDIGESTS`, modes). It does not cover rpmdb "dribble" tags (`FILESTATES`, install time, IMA signatures); those are unauthenticated and used only to explain absence (none were marked not-installed).
* Package payloads and `PAYLOADDIGEST` (present in all 240 headers) cannot be checked: no `.rpm` files exist offline. Layer bytes are attested only through signed per-file digests; the layers are not signed by Fedora as a whole.
* Hardlinks are resolved to their target's digest; ELF content, SELinux xattrs, capabilities, owners and modes beyond setuid listing were not compared.
* The AGPL search covers only `usr/share/licenses` (147 files, 1.5 MB scanned); it is a string search, not a licence determination.
* SQLite and the header parser run in the checker's own process (no VM/sandbox). The input is hash-pinned but originates from an untrusted registry; run only under `-I` in the pinned runtime or the unprivileged `hexgenie` WSL user.
* Date semantics: `--date` is recorded, not read from the clock, so reports are byte-reproducible. Key expiry/revocation reflect only the key file held, not a live keyserver.
* These files are untracked in Git. Pins are frozen by `candidate.json` sha256 `40d09010…2ba8` (checked by the verifier).

## Snapshot / review requirements

A reviewer snapshot must include, preserving relative paths: `os-image/tests/fedora_inventory/` (module, tests, `fixtures/`, `inventory.json`, this README), `os-image/tests/fedora_min/{candidate.json,verify_fedora_min.py}` and `os-image/tests/fedora_measure/verify_fedora_measure.py` (imported). Verification of the report and 53 of 55 tests need nothing else. A full rescan additionally needs the two blobs in `D:/hive-work/genesis-checks-1217/fedora-measure/blobs` (437,930,216 B, not committed) and `D:/hive-work/genesis-checks-1217/fedora-min/{devmin-sbom.spdx.json,keys/}` (about 12 MB). Scratch copy of the report: `D:/hive-work/genesis-checks-1217/fedora-inventory/inventory.json`. The fixtures are one real public Fedora package header (smallest of the 240, 3,964 B, sha256 `50086ba7…60a2`) and the pinned public key file; no private key exists or was generated.

## Files

`fedora_inventory.py` (scanner + verifier), `test_fedora_inventory.py`, `inventory.json` (sanitised report: no host paths or credentials, checked by the verifier), `fixtures/`.

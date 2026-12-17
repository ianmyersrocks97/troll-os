# Fedora 44 minimal base (candidate A): initramfs payload trace and cause evidence (2026-12-17)

Data + checker only, fully offline and inert. It builds on `../fedora_inventory/` (240 verified RPM header signatures; 12 changed, 107 unattested, 16 absent files) and answers: *what is in the delivered `initramfs.img`, which of it is covered by a signed Fedora digest, and what explains the files that are not?* Nothing is fetched, extracted, mounted, installed, booted or executed. **No trust is conferred on changed, regenerated or unattested bytes**; equality to recipe text or to another image file only shows the image is self-consistent. No licence, product-trust, install, boot or admission claim is made (D13 stands).

## Commands (all offline; pinned runtime, from `os-image/tests/fedora_trace/`)

```
PY=D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe      # Python 3.11.9
$PY -IB fedora_trace.py                                       # verify trace.json offline (exit 2 = consistent, open items remain; 1 = a check FAILED)
$PY -IB fedora_trace.py --rescan --blobs D:/hive-work/genesis-checks-1217/fedora-measure/blobs --meta D:/hive-work/genesis-checks-1217/fedora-min
$PY -IB fedora_trace.py --scan --blobs <blobs> --meta <meta> --out <file> --date 2026-12-17 [--entries <tsv>]   # (re)write the report (~35 s)
$PY -IB test_fedora_trace.py                                  # 34 tests, ~32 s (incl. the real-blob rescan test, which is skipped if the blobs are absent)
```

Run only under `-I` in the pinned runtime. Not run under WSL (not needed; the task allowed it only if essential). Python 3.12 is untested.

## What the program does

1. **Reuses `fedora_inventory` read-only**: both pinned layers re-hashed (length, sha256, diff_id), the rpmdb copy opened immutable/read-only, **every one of the 240 headers re-verified** (SHA-256/SHA-1 header digests + RSA signature against the one pinned Fedora 44 key; any failure aborts). Signed per-file SHA-256 digests (`FILEDIGESTS`) are the only "attested" material.
2. **Second bounded layer pass** keeps in memory only: the initramfs member (68.5 MB), the 152 `intel-ucode` inputs, the signed dracut files (text search), `treefile.json`, the seven non-account changed files and the five priority-200 `hll` files. Nothing is written; no tree is extracted.
3. **initramfs walker** (`walk_initramfs`): newc cpio parser (fail-closed on bad magic/lengths/names, 300k entries), segment loop (uncompressed early cpio, zero padding, zstd / gzip / xz / bzip2 segments; lz4, legacy lzma and unknown formats are reported as **gaps**, never skipped). Regular-file bytes are only hashed. **Account databases (`etc/passwd|group|shadow|gshadow|subuid|subgid` and `usr/lib/passwd|group`) are never hashed or parsed**: size only.
4. **`zstd_pure.py`**: bounded pure-Python Zstandard (RFC 8878) decoder (FSE, Huffman, repeat offsets, XXH64 content checksum, 128 KiB block cap, output cap; no dictionaries). Python 3.11 has no zstd.
5. **Classification** of every initramfs entry against the signed tables (paths resolved through the initramfs' own `bin -> usr/bin` style symlinks), plus evidence for the 12 changed, 16 absent and 107 unattested layer files (recipe text in `treefile.json` read as inert data only, signed scriptlets, dracut text, constructive probes below).

## Results (`trace.json`, sha256 `6c068958…e7ab`, built against `inventory.json` sha256 `63237d01…2a4d`)

The numbers of `fedora_inventory` are reproduced exactly (13,789 digest-ok, 12 changed, 1,296 missing of which 1,280 present elsewhere, 107 unattested).

### The delivered initramfs

`usr/lib/modules/7.3.8-200.fc44.x86_64/initramfs.img`: 68,501,367 B, sha256 `2334a94c…291f` (equal to the layer scan). Five segments:

| Segment | Bytes | Result |
|---|---|---|
| early cpio, plain | 16,779,128 | 6 entries: `kernel/x86/microcode/GenuineIntel.bin` (16,778,240 B) + `early_cpio` (2 B) |
| zstd frame | 51,721,925 → 93,191,168 | decoded; **content checksum present and verified**; 2,701 entries (339 dir, 2,213 reg, 149 sym) |
| gzip | 171 → 1,024 | 4 entries (2 dir, 2 device nodes) |
| zero padding | 136 + 7 | only padding |

2,711 entries: 2,215 regular files (110.9 MB, hard-link data counted per link), 345 dirs, 149 symlinks, 2 devices. Entry-table fingerprint `39d7905e…7eeb` (`kind\tpath\tsize\tsha256-or-link`, sorted; a builder can compare against it).

| Class | Files | Bytes | Meaning |
|---|---|---|---|
| `signed_exact_path` | 2,094 | 92.7 MB | bytes equal a signed digest of the same resolved path (kernel modules, binaries, libs) |
| `signed_digest_other_path` | 88 | 0.16 MB | bytes equal a signed digest of another path (dracut module scripts installed under `usr/lib`, `etc/udev/rules.d` ...) |
| `no_signed_counterpart` | 18 | 17.8 MB | 16.8 MB is `GenuineIntel.bin`; the rest is generated (see below) |
| `equals_unsigned_image_file` | 4 | 0.13 MB | `modules.builtin.*`, `modules.weakdep`, `prepare-root.conf`: equal to image files that are themselves unattested |
| `signed_path_digest_differs` | 1 | 4.9 KB | `etc/pki/tls/openssl.cnf` differs from the signed file and from the image's own copy |
| `empty_file_unlisted` | 4 | 0 | `etc/machine-id`, `etc/.pwd.lock`, `etc/fstab.empty`, `usr/lib/dracut/need-initqueue` |
| `account_class_not_read` | 6 | 3.2 KB | size only |
| symlinks | 121 signed-equal / 28 not in any signed header | | the 28 are dracut/systemd wiring (`init`, `etc/os-release`, `*.wants/*`, `usr/bin/halt -> systemctl` ...) |

**2,182 of 2,215 regular files are covered by a verified signed Fedora digest (98.5 %, 92.9 MB of 110.9 MB; they come from 86 signed packages, listed with counts and bytes in `contributing_packages`).** The 760 kernel modules named in the initramfs' `modules.dep` are all present and all `signed_exact_path` (760/760).

Evidence for the unmatched files (all of it checkable, none of it trust):

* **`GenuineIntel.bin` is derived from signed inputs, verified.** Its sha256 equals the byte-sorted concatenation of the 152 `usr/lib/firmware/intel-ucode/*` files (5 are tar hard links), every one digest-verified by a signed header (16,778,240 B = the file size; 227 microcode blocks, block multiset equal).
* **Dracut build record is inside the image**: `build-parameter.txt` = ` --reproducible -v --add 'ostree' --tmpdir '/tmp/dracut' -f --no-hostonly --kver '7.3.8-200.fc44.x86_64'`, marker `dracut-108-8.fc44`, and `modules.txt` (42 modules, order recorded in `build_text`). `dracut` itself and 51 of its files are signed and in the initramfs.
* `etc/ld.so.cache`, `modules.{alias,dep,symbols,devname,softdep}(.bin)`, `etc/fips*`, `etc/conf.d/systemd.conf`, `usr/lib/initrd-release`: each name is mentioned by a signed dracut file (`usr/bin/dracut`, `module-setup.sh`, `dracut-init.sh` ...; per-row `signed_dracut_files_mentioning`). This explains who writes them, it does not verify their bytes.
* **Not explained**: `etc/pki/tls/openssl.cnf` (no signed dracut text mentions it).

### The 12 changed signed files (all `trust: none`)

| Class | Files | Evidence |
|---|---|---|
| `layer_equals_signed_plus_added_lines` | `etc/selinux/semanage.conf` | **deleting the blank line + `store-root=/etc/selinux` restores the signed digest exactly** (constructive probe) |
| `recipe_reproduced` | `usr/lib/kernel/install.conf` | the `echo -e … \| tee` text in `treefile.json` postprocess[4] reproduces the layer bytes exactly (sha equal) |
| `store_rebuild_candidate` | `file_contexts`, `file_contexts.homedirs`, `policy.35` | byte-equal to `etc/selinux/targeted/active/{file_contexts,file_contexts.homedirs,policy.kern}` (rebuilt store; five priority-200 modules added, see below) |
| `recipe_edit_candidate` | `usr/lib/tmpfiles.d/provision.conf` | postprocess[5] runs two `sed -i` on it; content not reproduced (signed bytes unavailable) |
| `package_scriptlet_candidate` | `glibc` `gconv-modules.cache` (signed empty, layer 2,258 B); `setup` `etc/{passwd,group,shadow,gshadow}` | the owner's signed `%post` scriptlet mentions the file / the four names; account files **not read** (sizes only) |
| `unexplained` | `file_contexts.subs_dist` (+375 B) | layer text cites rpm-ostree issues/PRs in 5 lines; no probe restores the signed digest (more than one added block) |

SELinux store: 429 modules, 424 hll files equal a signed digest; the 5 others (priority 200: `container`, `passt`, `passt-repair`, `pasta`, `pesto`) are **bit-exact `bzip2 -5` recompressions of their signed `.pp`/`.pp.bz2`** (decodes to the signed module; recompression reproduces the layer bytes). `policy.35 == policy.kern`, `policy.35 != policy.linked`.

### The 16 absent signed files (no copy anywhere in the layer; `trust: none`)

* 9 explained by the recipe: the three `etc/grub.d/*` scripts and five `grub*` systemd units match `treefile.json` `remove-from-packages` for `grub2-tools` (signed owner = `grub2-tools`, regex matches); `usr/lib/tmpfiles.d/home.conf` is `rm -f`'d in postprocess[10].
* 1 explained by layout: `boot/grub2/grubenv` (the layer has no `boot/` content; `boot-location: modules`).
* 6 are members of the rebuilt policy store that exist under `etc/selinux/targeted/active/` with different bytes (`commit_num`, `file_contexts`, `file_contexts.homedirs`, `homedir_template`, `modules_checksum`, `policy.kern`).
* The other 1,280 absent signed files (`var/lib/selinux/targeted/active/*` etc.) are present byte-equal under `etc/selinux/targeted/active/`.

### The 107 unattested layer files (by class; account files carry no hash)

`rpm_database` 1 (20.1 MB), `initramfs_image` 1 (68.5 MB, now analysed above), `selinux_policy_store` 19, `bootc_base_imagectl_files` 44, `ostree_bootupd_rpmostree_metadata` 17, `authselect_state` 5, `rpm_ostree_generated_tmpfiles` 3, `alternatives_state` 1, `build_info` 1, `account_class_not_read` 2, **`recipe_text_reproduced` 12 + `recipe_add_file_equals_shipped_source` 1**: 13 files byte-equal to heredoc/echo text in `treefile.json` or to the shipped source of an `add-files` entry (dracut `*.conf`, `prepare-root.conf`, `kernel/install.conf.d`, presets, tmpfiles, dnf5 conf, `atomic-update-ca-trust.service`). `treefile.json` is not signed by Fedora.

## Defects / limits found (nothing hidden)

1. **Not a proof of how the initramfs was made.** 98.5 % of files are byte-equal to signed digests, but the assembly (dracut run, order, owners, modes, mtimes, xattrs) is unattested and unrepeatable from this data.
2. **Three changed files stay unexplained or only candidates** (`openssl.cnf` in the initramfs, `file_contexts.subs_dist`, `provision.conf`). The deletion probe is bounded (one contiguous run, ≤ 200 lines and 24 KiB); `file_contexts`, `homedirs` and `policy.35` are over that bound (explained only by equality to the rebuilt store).
3. **Recipe analysis is regex-based static text matching** (heredocs, `echo … >>`, `tee`, `rm`, `sed -i`, simple `VAR=path`); only byte-equal reproductions count as evidence, other hits are "candidate".
4. **`is_account` is name + directory based** (`etc/`, `usr/etc/`, `usr/lib/`); an account file elsewhere would be hashed. None exists in this image.
5. **zstd decoder is not hardened**: validated by libzstd vectors (levels 1/3/19 and a bsdtar newc archive), 150 random bit-flip tests and truncation at 40+ offsets, and, decisively, the real frame's content checksum plus 2,182 signed-digest matches. No dictionaries, no lz4. Pure Python; runs in this process.
6. Byte totals count hard-link data per link (110.9 MB vs 93.2 MB decoded). Peak memory not measured; bounded by construction (member 256 MiB, decoded 1 GiB per segment, capture 320 MiB).
7. Early on, three throwaway probe scripts went to the system temp folder (outside the allowed scratch) and a 4 KiB head of the initramfs to the scratch folder; all four were deleted before any result was produced. They held no account data.

## Capabilities left open for an offline build

1. Stage the signed `.rpm` files (86 contributing packages; `PAYLOADDIGEST` is in each signed header) by hash, then **run dracut in the isolated builder** with the recorded parameters/module list and the four reproduced `dracut.conf.d` files; compare per-file sha256 and `entry_table_sha256` with this report. Expected: 2,182 equal, 23 new to compare.
2. depmod (`modules.*`, 10 files) needs kmod in the builder over the 760 verified modules; `ldconfig` for `ld.so.cache`; fips/systemd/initrd-release are dracut outputs.
3. SELinux store rebuild (`semodule`, priority-200 modules) to compare `policy.kern`, `file_contexts*`, `commit_num`; the `hll` derivation is already verified.
4. rpm-ostree compose steps (passwd/group generation, rpmdb rewrite, policy-store relocation, `subs_dist` additions, `provision.conf` edits) are unsigned and unreproduced; closing them needs the signed payloads and a builder run.
5. ELF-level equivalence, xattrs, SELinux labels, owners and modes are not compared.
6. lz4/legacy-lzma initramfs formats and zstd dictionaries are not decodable here (reported as gaps).

## Files

`fedora_trace.py` (scanner + verifier), `zstd_pure.py` (decoder), `test_fedora_trace.py`, `trace.json` (sanitised report: no host paths, no account values, checked), `fixtures/` (3 files, synthetic, made by `C:\Windows\System32\tar.exe --zstd --options zstd:compression-level=N -cf small<N>.tar.zst small.bin` and `tar.exe --format newc --zstd -cf init.cpio.zst -C tree etc usr` from a seeded generator; plaintext is regenerated inside the tests). Untracked in Git. Scratch copies (not committed): `D:/hive-work/genesis-checks-1217/fedora-trace/{trace.json,initramfs-entries.tsv}` (the TSV lists every initramfs entry with size and sha256; account files carry a placeholder).

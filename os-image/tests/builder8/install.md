# Builder8 guest install: kernel, initramfs, systemd, udev and Python 3.13 over the builder7 base

`install.py` adds `b8_install(plan)`. It runs in the offline disposable guest right after `b7_run(challenge, boot_id, keep=True)`, in the same Python globals, and installs the 40 delta `.deb` files (111 packages in total, with `linux-image-6.12.121+deb13-amd64`) over the verified 78-package tree. It was written and statically tested only. Nothing in it has run in a VM, so "Unverified" below is the honest risk list.

## Contract with the caller

1. **Injection.** Put `install.py` after builder7's `guest.py`. It uses `B6_*`, `b6_*`, `B7_*`, `b7_*` names only and defines only `B8_*` and `b8_*` names (a test enforces both). Nothing runs at import. Its top-level imports (`zlib`, `lzma`, `hashlib`, ...) matter: the audit runs chrooted in the target, where no new module can be loaded.
2. **Call.** `b8_install(plan)` where `plan` is the verified plan dict: `base` (78 rows), `install` (40), `target` (111), each `{name, version, arch, path, size, sha256, installed_kib, suite}` with `path` relative to `/mirror` (`debian/pool/...` or `debian-security/pool/updates/...`), plus `kernel` (`6.12.121+deb13-amd64`) and `payload` (path to `{package,size,sha256}` or `{package,link}`; it must hold `/boot/vmlinuz-<kernel>` and `/boot/config-<kernel>`). `plan["disk"]["min_free_bytes"]` is optional and can only raise the 671,088,640-byte free-space floor.
3. **Requires** `B7_STATE` as left by `b7_run(keep=True)` (`target`, `mirror`, `chroot_target`, `index`, `expected_sha256`) and the tool root `B6_ROOT` with the staged mirror. Anything else is `b8-b7 state`.
4. **Returns** a bounded evidence dict (JSON under 2000 bytes, about 1.8 KB measured on the fake run; optional keys are dropped and `trimmed: true` is set if it would not fit). **Raises** `B7Error` on any failure with `code` = `b8-<reason>` (at most 48 characters) and `detail` = `stage=<stage> <function>:<line> <info>` (printable ASCII, at most 240 characters). `b7_code(exc)` works on it. The marker, challenge and boot id are the caller's job.
5. **Serial output.** `HX_B8_STAGE:<plan|mirror|preflight|install|audit|done>` lines only. It never emits `HX_B7_STAGE` or `HX_B7:`, so builder7's stage-order check stays valid. On failure it emits sanitised `HX_B7_DIAG:<name>:<seq>:<base64>` lines through `b7_diag` (at most 16 KiB): `b8-install-out`, `b8-install-err`, `b8-smoke-out`, `b8-smoke-err`, `b8-dpkg` (tail of `dpkg.log`), `b8-term` (tail of apt `term.log`), `b8-avc`. A host that treats any `HX_B7_DIAG:` as a builder7 failure must read the B7 result before B8 starts.
6. **After the call** (success or failure) the caller owns export and cleanup: delete `B6_ROOT/b7` (`b7_finish(B6_ROOT, False)`) before power-off. `b8_install` leaves no mount (they died with their namespaces), removes `policy-rc.d` and the `/mirror` mountpoint even on failure, calls `os.sync()` after the install, and leaves the target otherwise as dpkg left it.
7. **Resources.** One call is bounded to `B8_WALL = 720` s. The mirror re-hash is the first step; `110` s are kept back for smoke tests, audit and cleanup, and the apt run gets the rest (it fails closed under 120 s). Free space needs at least 671,088,640 bytes (about 0.5 GB is used; the `b7_layout` floor of 1.2 GB also applies). RAM is `b7_layout`'s existing 3.4 GB check.

## What it does, in order

| Stage | Action (fail closed) |
| --- | --- |
| plan | Shape and relations: exactly (78, 40, 111) rows (`B8_COUNTS`), unique names and paths, name/version/arch/suite/path regexes, path equals `<group>/pool/.../name_version_arch.deb` (no epoch in the file name) and matches the suite's group, `target` = base with the install rows replacing or adding names, upgrades change the version and keep the arch, **base equals builder7's `B7_EXPECTED` and `B7_STATE["index"]` (arch, sha, size) and its `expected_sha256`**, kernel regex and `linux-image-<kernel>` in target, payload entries well formed, with the kernel image and config present |
| mirror | `b7_mirror(B6_ROOT)` re-hashes the whole staged mirror against `B6_INVENTORY` (391 files, modes, owner, links). Every base and install deb must match its row's size and sha256 there. Then for each suite (`trixie`, `trixie-security`, ...): `InRelease` lists `Packages` and `Packages.xz` by SHA256, the staged `Packages.xz` and the decompressed index (bounded to 160 MB, must reach EOF) match those lines, and every plan row has exactly one index row with the same version, arch, `Filename`, SHA256, Size and Installed-Size |
| preflight | Free space, then a chrooted read-only look: dpkg status is exactly the 78 base packages (version, arch, `install ok installed`), `/boot` empty, no `/etc/initramfs-tools`, `policy-rc.d`, `/mirror` or `/debootstrap`, empty `proc` |
| install | See below. Then three smoke runs and removal of the helper files |
| audit | A chrooted read-only pass (builder7's `b7_survey` plus `b8_after`), judged by `b8_judge` |
| done | Evidence is built and bounded |

### The install step

- **Local files only, no network.** `/mirror` is bound read-only into the target (`bind-ro`) and `/proc` is mounted, both by `b7_spawn` in fresh mnt/pid/ipc/uts/net namespaces with the builder7 capability drops. There are no apt sources, no daemons, no `/sys`, and the empty network namespace has no route anyway.
- **Command.** `apt-get install -y -q --no-install-recommends --no-remove -o Dpkg::Use-Pty=0 ... --force-confdef --force-confold --force-unsafe-io /mirror/<path> ...` with the 40 paths sorted by name. apt orders the unpack and configure steps itself, which matters because packages such as `python3.13-minimal` can Pre-Depend on packages in the same set (plain `dpkg -i` would refuse those). `--no-remove` makes any resolver surprise fatal. Environment: `DEBIAN_FRONTEND=noninteractive`, `DEBIAN_PRIORITY=critical`, `DEBCONF_NONINTERACTIVE_SEEN=true`, `SYSTEMD_OFFLINE=1`, `HOME=/root`, plus builder6's fixed `PATH`, `LC_ALL=C` and `SOURCE_DATE_EPOCH`.
- **Legacy upgrades.** The 7 packages in both lists (`libc6`, `libc-bin`, `libssl3t64`, `libzstd1`, `login.defs`, `passwd`, `openssl-provider-legacy` in the current plan) are upgraded in the same apt transaction. `--force-confold` keeps existing conffiles; any `*.dpkg-new|tmp|old|bak|dist|remove` left anywhere is a failure.
- **policy-rc.d.** `/usr/sbin/policy-rc.d` (`exit 101`) is created before apt and removed after, so no maintainer script starts a service. It is absent from the final tree (checked).
- **initramfs.** `/etc/initramfs-tools/conf.d/hx-b8` is written before apt: `COMPRESS=gzip` and `MODULES=most` (the snippet is read after `initramfs.conf`, which says zstd; the file name has no dot so run-parts style loops accept it). The kernel postinst then builds `/boot/initrd.img-<kernel>`. It stays in the image so later kernel updates also use gzip. A package-owned `/etc/initramfs-tools/modules` conffile is deliberately not touched.
- **RLIMIT_FSIZE.** Builder7's 96 MiB file-size limit is below the 108,753,088-byte kernel deb. `b8_spawn` raises only `FSIZE` for this one spawn, to the largest planned deb plus 4 MiB, rounded up to a whole MiB: 113,246,208 bytes (108 MiB) for the real plan. It never lowers it, and restores `B7_RLIMITS` in a `finally`. CPU (300 s), address space (3 GiB), core and open-file limits are unchanged. The wall time and the 150 MB low-disk stop are `b7_spawn`'s own.
- **Result check.** rc 0, no namespace failure, no `timeout` or `lowdisk` flag, no `E:` line. `W:`/`N:` lines (for example about the missing `_apt` sandbox user) and a `truncated` flag are tolerated: the audit is the judge, not the log.
- **Smoke runs** have 30 seconds each and require empty stderr. `dpkg --audit` prints nothing. `python3 -I -B` imports `sqlite3` and `ssl` and prints the Python and SQLite versions. `udevadm --version` must report `257`, `257.13` or the pinned `257.13-1~deb13u1` followed by a newline. The separate dpkg audit still requires the exact Debian package version and installed state.

## What the audit proves

All of these must hold, or `b8-verification` carries `{kind: up to 6 items}` in `detail`:

- **dpkg state:** exactly the 111 target names, once each, `install ok installed`, exact version and arch.
- **Archives:** the 78 builder7 cache debs are untouched. A cached delta deb is allowed only if it is byte-identical to its plan row (`cached_delta` reports how many).
- **Installed bytes:** every `*.md5sums` entry of every installed package matches the file on disk. At most `B8_MAX_NOMD5 = 16` packages may lack an md5sums file.
- **Payload:** each plan payload path has exactly the plan's size and sha256 (files) or link target (links), including the kernel image `/boot/vmlinuz-<kernel>` and its config.
- **Boot files:** `/boot` has `config-`, `vmlinuz-` and `initrd.img-<kernel>` and no dpkg temp name, `modules.dep` is non-empty, and `hx-b8` is exactly what was written.
- **initrd** must be a regular file between 1 and 160 MiB. The pinned Debian 0.148.4 `mkinitramfs` script (SHA-256 `16780cbe540fa1a9d7b1faad173b1fd74bdd4de3e56e773d10462d9ce77161bf`, lines 514–548) puts `.xz` and `.zst` files and their parent directories in an optional plain newc archive before the main gzip stream. The guest reads both sections without extraction. It checks termination, alignment, CRC, the final stream boundary, `init`, and both kernel modules `virtio_blk` and `ext4` against the plan. The combined limit is 600 MiB and 40,000 entries. `plain` counts entries in the first section. `compress` describes the main section. This package-generated initrd stays inside `/boot`. The separate RAM root exported for the direct-kernel test uses one gzip archive.
- **Tree hygiene:** `/dev` has no regular files, block devices or sockets, and the eight standard nodes keep their major/minor numbers (extra character nodes are reported by name, not fatal); no special files elsewhere; empty `proc`/`sys`; no `/mirror`, `/debootstrap` or `policy-rc.d`; `os-release` is Debian 13 trixie; every apt source is `file:`; apt-get, apt-config and dpkg exist.

## Evidence (success)

`ok`, `status: "target-installed-verified"`, `stages`, `installed_sha256 == target_sha256` (sha256 of sorted `name\0version\n` rows, the same function as builder7's `expected_sha256`), `delta_sha256` (name, version and deb sha256 of the 40 installs), `counts`, `kernel`, `vmlinuz`/`initrd` (size, sha256; initrd also `entries`, `compress: "gzip"`, `modules`), `md5`, `usr_tree_sha256`, `tree`, `archives_sha256`, `cached_delta`, `payload_files`, `machine_id` (see below), `tmp_entries`, `boot`, `apt` (rc, wall, output digest and sizes, flags, `fsize`), `smoke`, `mirror` (files, inventory, suites, rows, index digest), `limits` (wall, install wall, free before/after, free floor), `timing`, `elapsed`. `B8_STATE` also gets `target`, `kernel`, `vmlinuz` and `initrd` paths.

## Failure codes

| `code` | Likely cause |
| --- | --- |
| `b8-b7 state` / `b8-target dir` | `b7_run(keep=True)` did not run or the state was cleaned |
| `b8-plan *`, `b8-row *`, `b8-payload *` | The plan is malformed, or its base differs from builder7's (`detail` names the field) |
| `b8-mirror file`, `b8-mirror inventory` | A deb or the staged mirror is not what was verified |
| `b8-index *`, `b8-release *` | Signed index and plan disagree (`detail` names suite or package) |
| `b8-preflight state` | The target is not the clean builder7 base |
| `b8-resources`, `b8-time budget`, `b8-wall` | Free space under the floor; not enough of the 720 s left; the whole call overran |
| `b8-apt` | apt failed, timed out, hit the low-disk stop or printed `E:`; read `b8-install-out`, `b8-dpkg`, `b8-term` |
| `b8-smoke`, `b8-smoke output` | An installed binary does not run or prints something else |
| `b8-verification` | The tree differs from the plan; `detail` is `{kind: items}` |
| `b8-evidence size` | Mandatory evidence over 2000 bytes (should not happen) |

## Unverified (never run in a VM)

1. **apt behaviour.** The plan relies on `apt-get install /abs/x.deb` using files in place (no copy into the cache), resolving every dependency from the given debs plus dpkg status, and honouring `--no-remove`. If apt wants a download or removal it fails with `E:` and the diagnostics say which. A `dpkg --unpack`/`--configure` sequence is not implemented.
2. **Maintainer scripts without `/sys`, `/dev/pts` or a running systemd.** `systemd`, `udev`, `libc6` and the kernel postinst run in a bare chroot. `systemd`'s postinst probably writes a fresh `/etc/machine-id` (reported in `machine_id`, not removed; the caller should truncate it before export if it wants a first-boot id). apt leaves `/var/cache/apt/*.bin`, `/var/lib/dpkg/*-old`, `/var/log/{dpkg,apt/*,alternatives}.log` and the 78 cached base debs; cleaning them is the caller's choice.
3. **initramfs.** The `conf.d` override of `COMPRESS`, `MODULES=most` time and size, and `update-initramfs` running inside the namespace. The audit checks the result instead of trusting the log.
4. **md5 policy.** Any md5sums mismatch fails the audit; a file modified by a maintainer script would trip it, and `detail` names the first few.
5. **Signatures.** The guest binds every plan row to `InRelease` and the indexes by hash, and to the staged mirror by `B6_INVENTORY`, but does not re-run gpgv on the `InRelease` files. The signature was checked outside (the W14 lock pins each release hash) and for trixie main by builder6's debootstrap.
6. **`bind-ro`** is builder7's least exercised mount helper, and the 720 s total is an estimate. The `2.4 GB` free-space assumption is checked at run time.

## Tests

`test_install.py` is fake-only: a guard makes every fork, chroot, mknod, exec, kill, unshare, setsid, waitpid and `subprocess.Popen` call fail the test, and `b7_spawn`, `b7_in_root`, `b7_mirror` and the serial port are replaced by in-process fakes.

```powershell
$env:TMP = $env:TEMP = "D:\hive-work\genesis-checks-1217\b8-install\tmp"
D:\Plans\hexGenieOS\runtime\python-no-build-s0-02-fix\Scripts\python.exe -IB -S os-image\tests\builder8\test_install.py -v
```

It covers source shape and name collisions, the committed `package-plan.json` (78/40/111, the 7 upgrades, the FSIZE value), dozens of plan mutations, the mirror and index chain, the initrd parser, the survey and judge on a fake finished tree (dozens of mutations), the evidence bound, and `b8_install` orchestration: success (stage order, exact apt argv, mounts, environment, rlimit raise and restore, helper-file removal, marker hygiene), apt, smoke and verification failures with diagnostics, stops before any mutation, bad plans and states, and the time guards. Two tests skip where symlinks cannot be created (Windows without privilege): the link-payload case and the symlinked-parent refusal in `b8_put`.

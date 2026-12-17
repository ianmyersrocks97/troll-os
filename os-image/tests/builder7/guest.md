# Builder7 guest: real offline Debian trixie minbase install

`guest.py` adds `b7_run()`. It installs the 78 approved packages with the real
debootstrap, configures them, and verifies the result against the approved map
and the signed mirror index. It was written and statically tested only. Nothing
in it has run in a VM, so the "Unverified" section below is the honest risk list.

## What it does, in order

All stage names are emitted as `HX_B7_STAGE:<name>` on ttyS0.

| Stage | Action (fail closed on any mismatch) |
| --- | --- |
| layout | `b6_layout()` (four drives, sizes, ro flags, `lo` only, no mount under the tool root), plus: no 9p, virtiofs, nfs, cifs or fuse mount, tool-root filesystem not `ro`, `nodev` or `noexec`, MemTotal at least 3.4 GB, at least 1.2 GB free |
| expect | `B7_EXPECTED` is a dict of exactly 78 valid names whose sorted list hashes to `B6_NAMES`, with valid Debian versions |
| tools | Re-hashes the pinned `B6_PINS` tools, the `trixie -> sid` link, and the whole staged mirror against `B6_INVENTORY` (391 files, modes, owner, links). Pins `Packages.xz` and `Packages`. Binds each approved name and version to exactly one signed-index row whose pool archive is in the verified mirror |
| prepare | Creates `B6_ROOT/b7` (root, 0700). Replaces the tool root's regular-file `dev/null` with a real char device 1:3. Proves the filesystem honours device nodes |
| probe | Runs a throwaway namespace (below) that mounts proc, then tmpfs, then `mknod` and `umount` through the tool root's own binaries. Failure here names the exact step and errno without starting the install |
| install | `debootstrap --force-check-sig --keyring=... --arch=amd64 --variant=minbase --components=main trixie /b7/target file:///mirror/debian`. This is the B6 command minus `--print-debs`, with a root-only target |
| audit | A forked, chrooted, read-only Python pass over the finished target. It does not execute anything from the target |
| judge | See the next section |
| clean | Removes `B6_ROOT/b7` (the whole target). It then re-runs `b6_layout()` to prove no mount residue. `keep=True` skips the removal |
| done | Emitted only if `ok` |

### Isolation of the package scripts

The debootstrap process runs as root inside this stack:

- `fork`, then `unshare(NEWNS|NEWUTS|NEWIPC|NEWPID|NEWNET)`, then PID 1 of the new namespaces.
- The new PID 1 runs `mount / MS_REC|MS_PRIVATE`, verifies no `shared:` tag remains, and mounts `proc` on `B6_ROOT/proc` (nosuid, nodev, noexec).
- It forks the worker, which does `chroot(B6_ROOT)`, sets rlimits (core 0, cpu 300 s, fsize 96 MiB, as 3 GiB, nofile 1024), drops 25 unneeded bounding-set capabilities, and calls `execve`.

Properties:

- No network at all: lo-only guest, plus a fresh empty netns.
- Every mount debootstrap makes (proc and sysfs on the target) dies with the namespace. The parent verifies no mount remains under the tool root.
- The whole namespace is `SIGKILL`ed on the 420 s wall limit, on free space below 150 MB, and on any exit. It confirms the init pid is gone.
- stdout is capped at 256 KiB and stderr at 64 KiB.
- The target's `/dev` has only the 8 nodes debootstrap makes: null, zero, full, random, urandom, tty, console and ptmx. This is checked afterwards.
- Honesty note: root plus `CAP_SYS_ADMIN` in a chroot is not a security boundary. The boundary is the offline, read-only-media QEMU guest that you verify over QMP.

## Contract with your launcher

1. **Injection:** put `guest.py` after builder6's `guest.py` text, and define the seed global `B7_EXPECTED`. See the field list below. Call it as `b7_run(challenge, boot_id)`.
   - Recommended placement: right after `b6_checkpoint("complete")` in `b6_closure`.
   - Requirements: the B6 resolver has finished (debootstrap deleted its own target) and `B6_ROOT` still holds the tools and mirror.
   - Placing it between `b6_run()` and `b6_result()` also works.
   - `b7_run` never raises. It always emits exactly one `HX_B7:` marker, so the B6 proof is not lost if B7 fails.
   - Keep the guest's poweroff path as is.
2. **`B7_EXPECTED` fields:** a plain `dict[str, str]`.
   - Key: binary package name, as in the signed `Packages` `Package:` field.
   - Value: the exact `Version:` string from the same signed index row, including any epoch such as `1:2.41-5`.
   - Exactly 78 entries. No architecture, hash or size is needed, because the guest derives those from the pinned index.
   - A ready, parser-checked map from the real signed mirror is in `D:/hive-work/genesis-checks-1217/b7-guest/expected-from-mirror.json`.
     - It was derived read-only with `derive_expected.py` in the same directory, using builder7's own `b7_rows`.
     - It is a convenience copy, not an authority: pin your own.
   - The guest reports `expected_sha256` as the sha256 of `"name\0version\n"` rows sorted by name. For the map above this is `f1b2c678586af74bec0f4a8bc099b90495d3d21a6b9a2d43e1902b6990618021`. Compare it with your own pin on the host.
3. **Injected size:** about 120.2 KB of the 128,000-byte user-data limit, with the real builder5 seed, the B6 guest, the B7 guest and a compact `B7_EXPECTED` literal. A test enforces this.
4. **Resources:**
   - 4 GiB RAM is fine (`MemTotal` is checked at 3.4 GB or more).
   - The checks allow about 3 GiB free, with 1.2 GB required at start. A real install needs about 0.5 GB of it.
   - `b6_layout` still hardcodes `vda` at 5368709120 bytes, so change that there too if your overlay size changes.
   - Budget the QEMU wall limit as B6's 250 s plus the up-to-420 s install plus about 60 s for the mirror re-hash, audit and cleanup. Use 900 s or more.
   - The console cap of 4 MiB is plenty: B7 adds roughly 20 KB on success and at most about 35 KB on failure.
5. **Host parsing:**
   - `HX_B7:<base64 json>` is one line under 3000 characters, so the existing 3060-character regex works. Count it exactly once.
   - `HX_B7_STAGE:<stage>` and `HX_B7_DIAG:<name>:<seq>:<base64>` are separate prefixes. Diagnostics appear only on failure, at most 16 KiB of ASCII-sanitised data.
   - Diagnostic names are: `probe-out`, `probe-err`, `install-out`, `install-err`, `log` (debootstrap.log tail), `log2` (bootstrap.log tail) and `avc` (SELinux denials from `/dev/kmsg`).
6. **Success** is `ok: true`, `status: "base-installed-verified"` and `cleaned: true`, plus `challenge`, `boot_id` and `expected_sha256` matching, and `installed_sha256 == expected_sha256`.
   - `target_removed` is true unless you passed `keep=True`.
   - Other fields: `archives_sha256`, `usr_tree_sha256`, `keyring_sha256`, `tree` (file counts), `md5` (packages and files verified), `log_sha256`, `debootstrap` (rc, wall, output digest), `limits`, `free_before`, `free_after`, `elapsed`.
   - Failure carries `stage`, `code`, `where` (the innermost b7 function and line in the injected script), `detail` (at most 240 characters) and `x` (exit code, namespace failure and flags per spawn).

## What "verified" means

After the install, a chrooted read-only pass compares the target with the approved set. All of these must hold:

- **`dpkg` state:** `var/lib/dpkg/status` has exactly the 78 names, once each, all `install ok installed`, with the exact versions and the index's architecture.
- **Archives:** `var/cache/apt/archives` holds exactly 78 `.deb` files, named `name_version_arch.deb` with `:` encoded as `%3a`. Their size and sha256 equal the signed index rows, which were already bound to the verified mirror files.
- **Installed bytes:** every file listed in each package's `*.md5sums` matches on disk. At most 8 packages may lack an md5sums file. The count of those is reported.
- **Devices:** `/dev` contains only the 8 expected char nodes with the right majors and minors, plus fd, stdin, stdout and stderr links and the pts and shm dirs. There are no other special files anywhere.
- **Residue:** `proc`, `sys` and `/debootstrap` are empty or absent, and there is no `/mirror` in the target.
- **Release and sources:** `os-release` says debian 13 trixie. `sources.list` has no non-`file:` entries. debootstrap leaves it empty for a `file://` mirror.
- **Tools:** apt-get, apt-config and dpkg exist.
- **Install log:** exactly one `I: Valid Release signature` from a pinned signer, `Base system installed successfully.`, and no `E:` or `W:` line. This is strict on purpose. A benign warning shows up in `detail` and can be relaxed in one place (`b7_log_ok`).

## Preparing the next step (offline product package set)

- `b7_run(..., keep=True)` leaves the verified target in place, with no mounts, and fills the `B7_STATE` global:
  - `target` (host path) and `chroot_target` (`/b7/target`)
  - `mirror` (`B6_ROOT/mirror`)
  - `expected_sha256` and `index` (name to arch, sha, size, deb)
  - `mounts`
  - You must then call `b7_finish(B6_ROOT, False)` (or delete `B6_ROOT/b7`) before the guest powers off.
- `b7_spawn(root, argv, env, mounts, wall)` is generic. For the product step, call it with `root=target` (and its `chroot` form) and mounts such as:
  - `("proc", None, target/"proc")`
  - `("bind-ro", B6_ROOT/"mirror", target/"mirror")`
  - It supports only proc and read-only bind mounts, and the bind-ro path is the least exercised. `b7_in_root(root, func)` runs read-only Python chrooted in a tree.
- The target already contains apt, `debian-archive-keyring` (the trixie `.pgp`) and a consistent dpkg database, which is what the product step needs. The proposed step is:
  - bind the signed mirror read-only at `/mirror`;
  - write a `file:///mirror/debian` deb822 source with `Signed-By: /usr/share/keyrings/debian-archive-keyring.pgp`;
  - run `apt-get update`, then `apt-get install --no-install-recommends` for the product list;
  - re-run the same verification with the product map.
- The 12 epoch versions and the 9 arch-all packages are handled. The real 78-row index parse was checked.

## Failure code to next fix

| `code` | Likely cause and fix |
| --- | --- |
| `expected map` / `expected names` | `B7_EXPECTED` is not the 78-name approved map |
| `mirror dir` / `mirror file` / `mirror inventory` / `index pin` / `pool archive` / `index row` | The staged mirror or index changed after B6, or `B7_EXPECTED` versions are not in the signed index (`detail` names the package) |
| `tool mount options` | The guest's `/var/tmp` filesystem is `ro`, `nodev` or `noexec` |
| `resources` | `detail` has `mem` and `free` |
| `probe` | `x.probe` and `detail` give the failing step (setsid, unshare, fork, private, propagation, mount, worker, stdin, chroot, rlimit, caps, exec) and errno. `avc` is the first place to look for SELinux. See "Unverified" |
| `install` | Non-zero rc, namespace failure, timeout or low disk. `install-out` and `log` tails show the failing package (`dpkg: error processing ...`) |
| `install log` | A `W:` or `E:` line or a missing signature line. `detail` lists them |
| `audit child` / `audit bounds` | Survey crashed or exceeded the 90 s or 1 MiB bound. `detail` has the inner error |
| `verification` | `detail` is a map of failure kind to at most 6 items: package set, package version, package state, archives, file hashes, device list, special files, residue, os release, network source, apt tools |
| `child stuck` / `namespace alive` | A process survived `SIGKILL`. Treat the run as failed and investigate |

## Unverified (never executed in a VM)

1. **SELinux.** Fedora's enforcing policy may deny `cloud_init_t` the `mount`, `unshare` or `setpcap` operations. The probe will show an errno and `avc` text if so.
   - The plan then depends on your authority.
   - It could be a documented permissive-mode step inside the disposable guest, or a different invocation.
   - I did not add or assume one.
2. **ctypes calls.** `mount`, `unshare` and `prctl` are called through ctypes in a fresh `-I -S` Python 3.14. Arguments are passed as `c_ulong`, but the code is untested here.
3. **debootstrap in the tool root.** First stage runs `mknod`, then `mount -t proc` and `mount -t sysfs` through the chroot'd util-linux. The B6 run only used `--print-debs`, so none of that has been proven. The tool root's link filter keeps only `bin`, `lib`, `lib64`, `sbin` and `usr/{bin,lib,lib64,sbin}`.
4. **Strict log and md5 policy.** Any warning line fails the install, and any md5 mismatch fails verification. Both may trip on a harmless detail on first contact. The diagnostics are bounded so the next fix is exact.
5. **Install time.** The 420 s wall limit and 900 s launcher advice are estimates, since B6 took 117 s total.
6. **Capability drop.** The guest stops when a required capability cannot be dropped. Check the denial inside the disposable VM before further trials.

## Tests

`test_guest.py` exercises fake data only. It refuses (by a guard) every fork, chroot, mknod, exec, kill and unshare primitive, so nothing here can run guest code.

```powershell
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/builder7/test_guest.py -v
```

It also passes on Windows CPython 3.11 (`python -IB -S`, 2 POSIX-only skips). It covers:

- source shape, the injection size budget and no side effects at import
- the exact command, which is the B6 command minus `--print-debs`
- the `B7_EXPECTED` map (accepts the real map, rejects 6 bad shapes)
- mountinfo policy
- index rows (7 mutations) and the xz and decompression-bomb pins
- survey and judge on a fake target tree (about 17 mutations, including device nodes, residue and network sources)
- status pipe parsing
- the log policy
- cap and mount call sequences against a fake libc
- full `b7_run` orchestration: success, `keep`, probe failure that stops before install, install failure, verification failure, an index mismatch that stops before any mutation, cleanup failure, and bad inputs, with exactly one marker and a bounded diagnostic every time

Not covered: the real fork, namespace, mount and chroot paths (by design), and `b7_mirror` against a real root-owned mirror (skipped unless run as root).

Source digests are recorded in the handoff. `guest.py` is ASCII, contains no tab, and contains no `HX_UNPACK`, `HX_PY` or `W14_PY`.

# Builder8 offline Debian package plan

This is a host-side, read-only check for the amd64 Debian 13.8 guest. It reconstructs a package plan from existing authenticated inputs. It runs no package code. A successful check establishes the input bytes and declared dependencies. A separate guest run must demonstrate installation, generation of a working initramfs, a fresh kernel boot and the application checks.

## Reproduce

From the project root on the existing Windows checkout, run either set of checks. Both use Python's standard library.

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $python -IB os-image/tests/builder8/packages.py
& $python -IB os-image/tests/builder8/test_packages.py -v
```

```powershell
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S /mnt/d/hive-work/genesis-1217/os-image/tests/builder8/packages.py
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S /mnt/d/hive-work/genesis-1217/os-image/tests/builder8/test_packages.py -v
```

Use `test_packages.py Rules` for the nine local failure and policy tests without opening the external mirror. The complete suite also reconstructs the plan from the 391 files in the mirror. The checked-in `package-plan.json` is ASCII, sorted by key, two-space indented, with one trailing LF. SHA-256 is `7e43425b58ba965bbd331977b623d4350977b28cb40b0836646f7a1a7946ed22`.

`packages.read_plan()` verifies and returns the exact plan. Each of `base`, `install` and `target` is a name-sorted list of records with `name`, `version`, `arch`, `path`, `size` in bytes, `sha256`, `installed_kib` and `suite`. Paths are relative to `/mirror` inside the guest. `install` is an explicit set of requested archives. Let APT order the transaction, including pre-dependencies.

## Provenance and expiry

- The B6 resolver receipt `receipts/g1_builder6-result.json` pins the successful signed verification of the exact `mirror/full-a/mirror.tar` under `D:/hive-work/genesis-checks-1217`. The tar is 424,202,240 bytes. Its SHA-256 is `814cda2f81d0a26f9195d4e561f9e5ca0e142508eb596e0a867792ee86bec45a`. The checker also recomputes the B6 ordered member inventory and checks the 379 package files plus 12 metadata files.
- The packet root is `D:/hive-work/hx-resume-20261213/integration/ledger/overseer/packets`. W14-DUAL `a1/meta1/locks2.json` and W14-GUEST `a1/debian/debian-2025.gpg` must match the original SHA-256 pins. The three InRelease files and compressed and expanded package indexes must match the lock. B7's minbase fingerprints in `../builder7/preflight.json` must match the exact 78 names, versions and archive identities independently derived from trixie.
- This verifier uses B6's prior signature result for the byte-identical media. Keep the actual launcher's fresh cryptographic signature and STOP checks. This lane does not invoke gpgv or advance the clock. The first expiry is **2026-12-22 14:12:13 UTC** for trixie-updates. At that instant the plan fails closed. A new snapshot needs renewed signatures, corresponding pins and a newly reviewed plan.
- Missing input, changed digest, duplicate fields, changed metadata during reading, unexpected archive type, path traversal, hard links or symlinks in the mirror or input paths, future dates, missing dependencies, incompatible versions and conflicts all stop verification. Expected Debian symlinks inside the individual package data streams are compared as literal link targets and never followed.

## Selected packages

| Selection | Count | Compressed bytes | Installed KiB |
|---|---:|---:|---:|
| W14 guest | 155 | 167,795,484 | 328,289 |
| B7 trixie minbase | 78 | 32,772,900 | 120,105 |
| B8 target | 111 | 155,962,036 | 283,847 |
| B8 install set, including replacement files | 40 | 131,184,116 | 193,462 |

The B8 target retains every B7 package and takes the W14 version of each. The seven upgrades are `libc-bin`, `libc6`, `libssl3t64`, `libzstd1`, `login.defs`, `openssl-provider-legacy` and `passwd`. The 33 new packages include `linux-image-amd64`, `initramfs-tools`, `systemd-sysv`, `udev`, `python3` and `python3.13`. `libsqlite3-0` is already in minbase. BusyBox is an explicit boot helper. The guest uses gzip from minbase because the default recommended zstd executable is absent. Other recommended packages are excluded unless required independently.

The check found **zero unsatisfied Depends or Pre-Depends** and no active Breaks or Conflicts in either the 155-package W14 set or the 111-package target. It handles versioned relations, alternatives, virtual Provides, epochs, revisions and tilde ordering for the pinned records. The projection uses already selected alternatives first, then the first available signed candidate. It is specific to this snapshot. All 44 exclusions, including cloud-init and the live-boot and live-config stacks, appear in `w14_guest.excluded`.

The installer should require **640 MiB free after minbase** on a single target filesystem. This estimate includes the full 131,184,116-byte archive cache, 198,105,088 bytes of replacement and new installed payload, 128 MiB of initramfs workspace, 96 MiB for the initrd and 64 MiB for metadata and margin, rounded up to 64 MiB. Check free inodes and any separate temporary or boot filesystems too. Keep staging, the mirror and the builder's own disk budget separate. Installed-Size excludes some generated files. Reject a real space shortfall or an oversized generated file. The largest archive is 108,753,088 bytes, above the old B7 96 MiB single-file write limit. Any staging copy must accommodate that exact size.

## Offline guest procedure

These steps apply inside a disposable, network-isolated builder VM with no host shares. They are a procedure for the launcher and have not been executed by the plan verifier.

1. Start with a clean ext4 target and the B7 minbase. Verify every configured package against `base` with `dpkg-query`. Recheck the mirror and the plan identity. Keep `/mirror` read-only inside the installation namespace. Require canonical regular files beneath that mount, comparing exact size and SHA-256 for all 40 paths before passing absolute arguments to APT. Keep the namespace free of external network routes and real host devices. Provide private proc, sysfs and device mounts as required by the install scripts. Suppress service starts during image construction with a temporary `policy-rc.d` returning 101 and restore its prior state afterward.
2. Before kernel post-install scripts run, put `MODULES=most` and `COMPRESS=gzip` on separate lines in `/etc/initramfs-tools/conf.d/zz-hexgenie`. Include `virtio_blk` and `ext4` in `/etc/initramfs-tools/modules`. Use a clean, directly attached ext4 root and a matching fstab. There is no e2fsprogs in this selection, so format and check the filesystem in the builder and use fs_passno 0 for this disposable boot test.
3. Use a clean APT configuration with empty remote sources and lists, `LC_ALL=C` and `DEBIAN_FRONTEND=noninteractive`. Pass the verified local archives as an argument array. A simulation must select exactly 33 new packages and seven upgrades, without removals, additional downloads, held-package overrides or downgrades. Repeat the same transaction with `--assume-yes` in place of `--simulate` only after checking the planned names and versions. Do not use a shell to expand package paths. The command shape below uses Python notation for guest arguments.

```python
archives = ["/mirror/" + row["path"] for row in plan["install"]]
args = ["/usr/bin/apt-get", "--simulate", "--no-download", "--no-remove",
        "--no-install-recommends", "-o", "Dir::Etc::sourcelist=/dev/null",
        "-o", "Dir::Etc::sourceparts=-", "-o", "Acquire::Retries=0",
        "install", *archives]
```

4. Require `dpkg --audit` to produce no findings. Query `${Package}`, `${Architecture}`, `${Version}` and `${Status}` for every package. Compare each configured record with `target`. The SHA-256 of sorted `name + NUL + version + LF` lines is `8447a10dc674f5f80c0915a830162573ac097b20de365b58be55dac9ec9e88c4`. Check `/etc/os-release` against `os_release` and the 29 runtime files and exact link targets in `payload`. This includes `/sbin/init` through usrmerge, systemd-udevd, the Python 3.13 interpreter, the SQLite extension and shared library.
5. Build or refresh `/boot/initrd.img-6.12.121+deb13-amd64` with `update-initramfs` using `-c` for a missing image or `-u` for an existing one and `-k 6.12.121+deb13-amd64`. Verify the initrd content with `lsinitramfs`. Expect `init`, the udev hook output, `virtio_blk`, `ext4` and their dependencies. The kernel has built-in virtio PCI, serial console and gzip support. The two root-device modules are signed-package payloads with matching kernel vermagic. Record the generated initrd's digest and exact size.
6. The target has no bootloader. For the proof, direct-boot the verified `/boot/vmlinuz-6.12.121+deb13-amd64` and its generated initrd against the prepared disk. For an unpartitioned first virtio disk the kernel arguments include `root=/dev/vda rootfstype=ext4 rw rootwait console=ttyS0`. Match the actual root identity if the disk layout differs. A standalone firmware-bootable disk would need a separately reviewed bootloader path.
7. On a fresh boot verify `uname -r`, the root device and filesystem, PID 1 running systemd, a working `udevadm settle`, and the exact package roster. With `/usr/bin/python3 -IB -S` import `sqlite3`, check Python 3.13, create an in-memory table, insert a value and read it back. Repeat after reboot with a persisted test row on the designated guest disk to demonstrate persistence. A successful archive check alone cannot demonstrate a running guest.

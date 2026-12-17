# Debian 13 disposable boot acceptance

**EXTEND** the existing product verifier, frozen SQL emitter and Linux
Notes restart trial. This overlay is for the authorized no-NIC KVM guest
only. It has no installer, enablement target, bootloader or release
authority. No guest, service manager, AppArmor load or shutdown was
executed during development. Product release remains blocked.

## Inputs and identity

The sealed overlay lives at
`D:\hive-work\genesis-checks-1217\boot13\boot13-fix3.tar`. It contains 12
regular USTAR entries, 92,160 bytes, SHA-256
`82eee57952f0c9eaf5eaee9a549ca8b6f2bb145402658ba4601a44de79093317`
(overlay `081bcaf36d133698eda9457970bcdd1a90060c65448f3af8c054a6f9079dadf2`).
The earlier `boot13.tar` and `boot13-fix2.tar` are spent overlays and are kept unchanged.
`boot.lock.json` pins the individual files and companion media hashes.
It includes both systemd units, the guest supervisor and marker helpers,
a compact package measurement, the original six product-emitter files
and the fixed image ID `hexgenie-debian13-boot13-v1`.

The external controller must verify the archive bytes before parsing.
Strip only `image/`. Project the exact allowlist into a fresh Debian root
alongside the 758 runtime13 image entries, six Linux Notes files and the
separately verified policy supplement. Keep private application and
fixture directories root-owned 0555 and files root-owned 0444. Preserve
the existing OS directory permissions. No target may be replaced. Do
not install either unit on a normal machine.

The controller separately supplies `/etc/systemd/system/hexgenie-policy.service`,
the verified parser and the `hexgenie-emitter` profile. Loading must
succeed before the product emitter can run. The profile must permit the
same Python interpreter to execute the pinned emitter, SQL child and
`/usr/lib/hexgenie-boot13/stamp.py`. It needs read access to the probe
and product material, the OS and kernel facts checked by the emitter,
the private runtime marker, and `/proc/<pid>/attr/apparmor/current`.
Allow only the intended ephemeral scratch operations in
`/run/hexgenie-product-probe/` and writes to the inherited append output
`/run/hexgenie-product-v1.frame`. The supplement is outside the 111
configured package rows.

## Controller contract

Use only the verified Debian amd64 kernel `6.12.121+deb13-amd64`, a
fresh RAM root and a matching host-measured initramfs digest. Keep
`/var/lib/dpkg/status`, all 29 files and links in the pinned package plan,
the Debian merged-/usr links, systemd, the full Python 3.13.5 runtime and
SQLite 3.46.1. The selected kernel must have AppArmor enabled. PID 1
provides procfs, sysfs, /dev and an empty /run. Use an isolated two-core
6 GiB guest, a fresh writable /tmp with at least the planned 1.5 GiB,
no host shares or network adapter, and only the serial console.

Use the kernel argument channel only. Supply exactly one generated
`hexgenie.challenge=<32 lowercase hex>`,
`rdinit=/lib/systemd/systemd`, `systemd.unit=hexgenie-check.service` and
`console=ttyS0`. Keep status output and unrelated writes off ttyS0.
A matching `ttyS0,115200n8` also passes. No cloud-init, default target
enablement or fw_cfg read is required. Validate the kernel, root archive,
VM identity, clock, approvals and host STOP state independently.

The service flow is as follows.

1. `hexgenie-emitter.service` requires the external policy service and
   runs the original probe as nobody:nogroup under the enforcing
   `hexgenie-emitter` profile. The probe makes its existing one-use
   marker in a preserved 0700 runtime directory. Systemd appends stdout
   to a root-controlled file under /run. Only after a successful exit
   does a second invocation of the same interpreter check the precise
   AppArmor label and append the consumed challenge. This stamp never
   goes to the serial channel.
2. `hexgenie-check.service` starts after that service. A failed or absent
   emitter cannot produce a valid product record. The independent Notes
   diagnostic can still run. Its supervisor checks PID 1, the serial
   device, exact kernel arguments, boot UUID, Debian identity, network,
   privilege boundary, 111 packages, 29 critical runtime paths, and all
   12 overlay files. It claims the boot once under /run. A valid product
   record must include the exact six SQL outcomes, inventory and stamp.
3. The supervisor launches one fixed Notes test in a new process group
   with uid and gid 65534, no supplementary groups, no input and a clean
   environment. It accepts at most 4096 output bytes and requires a clean
   exit. The two pinned Python sites and fixture logic are specified in
   `../linux_notes13/README.md`. Kernel and file observations are repeated
   before publishing the challenge-bound result.
4. Only the disposable guest's PID 1 requests normal poweroff on success
   or failure. The services have no installation section and require a
   VM and the exact trial arguments. No Python path issues a host power
   command. The controller must independently enforce a finite wall
   limit and observe the actual shutdown. The emitter has a 60 second
   limit, Notes has 580 seconds, and the check unit has 620 seconds.
   A skipped unit, timeout, output overflow or missing shutdown fails
   the overall trial.

## Host API

Use the existing `product_probe.issue("debian13", now)` and a clean
interpreter loading this directory's `verify.py`. The caller supplies
a UTC time, the raw serial console bytes, an expected dictionary with
`image_id` and the actual boot media `media_sha256`, and a ledger set of
previous challenges and boot IDs. The overlay hash is not the boot media
hash. The functions leave the caller's set unchanged. Consume IDs
atomically in the host ledger, including failed and diagnostic attempts.

- `verify(issued, expected, console, now, seen)` runs the original host
  product verification and checks the Notes proof against that same boot.
  Returns a dictionary with `product`, `notes` and `boot`.
- `verify_notes(console, product, expected)` is for an already verified
  product from the exact same console. Returns `notes` and `boot`.
- `verify_notes_only(issued, expected, console, now, seen)` requires an
  explicit product refusal and no product record. It checks the issue,
  expiry, package locks, media, replay ledger and Notes result. It returns
  `product=None`. This diagnostic cannot pass combined acceptance.

The console limit is 4 MiB. Each marker must begin a clean line with
canonical base64 of sorted, compact ASCII JSON and exactly LF or CRLF.
The original `HIVE_PRODUCT_V1:` marker allows 98,304 base64 characters.
The separate `HIVE_NOTES13_V1:` marker allows 8,192. It binds the
challenge, UUID, image, system, packages, file and medium digests, exact
product line with LF, and exact LF-terminated Notes record. The host
uses the pinned `linux_notes13/check.py` to independently reconstruct
the Markdown, HTML, citations, ZIP and proposal hashes. Only an explicit
`HIVE_BOOT13_REFUSED:product` line permits an independent Notes result
without the product line. Any Notes refusal or missing result precludes
combined acceptance.

Before any early exit the supervisor writes one line to `/dev/ttyS0`:
`HX_BOOT13_STAGE:<phase>:<code>`. Both fields come from the fixed
`frames.PHASES` / `frames.CODES` vocabulary (guard names and errno
names; anything else becomes `other`). It never carries a path, value
or message. A passing console never contains it. The host records the
pairs as enums in `serial_check.stages`, and any such line is a guest
failure marker, also for direct callers of `verify.py`. If `/dev/ttyS0`
cannot be opened, the line goes to fd 1 when that is a character device.
A failed module import writes `HX_BOOT13_STAGE:import:other`.

For failures before Python runs, the check unit's privileged
`ExecStopPost=` runs `/usr/bin/dash` and maps `$SERVICE_RESULT` and
`$EXIT_STATUS` through a fixed `case` to one `HX_BOOT13_STAGE:exec:<code>`
line on its stdout (`TTYPath=/dev/ttyS0`). The codes are `frames.EXEC`:
`chdir` 200, `exec` 203, `limits` 205, `stdout` 209, `group` 216, `user`
217, `caps` 218, `nnp` 227, `seccomp` 228, `lib` 126/127, `usage` 2,
`timeout`, `signal`, `oom` and `other`. It is silent on success and on
exit status 1, so passing runs and Notes-only diagnostics stay clean.
Kernel arguments and `systemd.show_status=0` are unchanged. No stage
line at all now means systemd could not attach stdout to `/dev/ttyS0`.

The privilege boundary reports each sub-cause separately: `cap-bnd-`, `cap-prm-` and
`cap-eff-` followed by `extra` (a capability outside kill/setgid/setuid) or `missing`,
then `cap-ambient`, `cap-inheritable`, `cap-format` and `no-new-privs`. Attempt 2 stopped at
the old single code `identity:capabilities`. The cause was `User=root` in the check unit. When
`User=` is set alongside seccomp options and `CAP_SYS_ADMIN` is not kept, systemd 255+
drops `CAP_SETUID` from the permitted set, so the Notes child could not change uid.
This was reproduced with `systemd-run` on systemd 255. The guest's 257.13 executor has the same path.
The unit no longer sets `User=` or `Group=`. A system service runs as root by default.

## Offline replay

From `D:\hive-work\genesis-1217`, the Windows and WSL commands below
run no guest entry points. The package measurement comes from the pinned
plan. The public SQL fixture is reconstructed from trusted original
bytes and the literal cases in the comparison controller.

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $python -IB -S os-image/tests/boot13/bundle.py --verify
& $python -IB -S os-image/tests/boot13/test_boot13.py
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/boot13/bundle.py --verify
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/boot13/test_boot13.py
```

Only if the target is absent, `bundle.py --build` creates the fixed file
exclusively and verifies the complete readback. The controls reject a
changed approval, lock or STOP marker. WSL passed 24 tests; Windows
passed 22 and skipped two: the exec hook under the Linux `dash` and the
real-procfs capability parse. They cover synthetic positive and negative records, membership,
package state, replay, challenge mismatch, stamp, content, role
separation, refusal behavior and every stage marker path. `verification.json` separates that evidence from the
outstanding real-boot checks. AppArmor transitions, systemd-owned append
output, complete serial transport, physical package state, the actual
Notes lifecycle and clean guest shutdown all require a live trial.

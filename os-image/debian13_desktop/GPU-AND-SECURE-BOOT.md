# Offline NVIDIA module build and the Secure Boot handoff

The desktop image can boot without NVIDIA. The compiler runs in a separate, networkless guest with
no GPU attached. It leaves unsigned modules and a manifest outside the desktop payload. There is no
runtime DKMS job. Building the files does not prove that they load or that the physical GPU works.

## Selection

The RTX 5070 Ti is a Blackwell card. The pinned Debian 550 series does not list its PCI device
2C05 in [NVIDIA's 550 supported chips](https://download.nvidia.com/XFree86/Linux-x86_64/550.163.01/README/supportedchips.html).
That ID appears in [the 570 list](https://download.nvidia.com/XFree86/Linux-x86_64/570.124.04/README/supportedchips.html).
Use [the open kernel module line for Blackwell](https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/kernel-modules.html).
The separate compiler locks the NVIDIA Debian 13 open source package at 620.70.10-1 against
Debian kernel 6.12.121+deb13-amd64. Confirm the installed board's PCI and subsystem IDs before any grant.

## Reproduce the build

Use the configured unprivileged Debian image builder with KVM. Run from this directory with the
signed metadata, archive keys and offline package cache already staged. The NVIDIA archive signing
key must match [NVIDIA's published key](https://packages.nvidia.com/keys/). Refresh expired indexes by
reviewing a new snapshot and lock. A failed signature, unexpected digest or kernel mismatch blocks the build.

```sh
python3 -B gpu_builder.py verify
python3 -B gpu_builder.py build
```

Keep the reported directory and check the hashes in `modules.json` after transport. Inspect all five
files with `modinfo`. The version, license, kernel release, source notice, architecture and build flags must
match the manifest and target kernel. Each kernel or driver update requires a fresh build. The desktop
SBOM covers the desktop. Any future driver payload needs its own complete SBOM, notices and review.

## Before putting any driver on a device

1. Obtain the owner's device and distribution approval. Identify the exact target and verify a recovery
   path with the known-good OS and its existing enrolled keys. Keep the current configuration intact if
   the owner has not approved the change.
2. Prepare matching, reviewed GSP firmware and NVIDIA user-space components of the same driver release.
   [NVIDIA requires matching versions](https://github.com/NVIDIA/open-gpu-kernel-modules#how-to-build).
   Those components are separate and have their own license terms. Neither is present in this build.
3. Use a dedicated owner-controlled module signing certificate trusted only for this purpose. Keep the
   private key on the protected signing system. It must never be copied to the build disk, install
   media, state partition, evidence archive or project. RAUC development certificates are unrelated.
4. Finalize the module bytes, then use the target kernel's `scripts/sign-file` and a digest supported
   by that kernel. Follow [kernel module signing](https://docs.kernel.org/admin-guide/module-signing.html).
   Check the signer and signing key ID on every file with `modinfo`. Do not strip or modify a signed
   module. Build a new versioned slot image and regenerate its module index, initramfs if needed,
   manifests and signed update. Never write to the active read-only slot.

## Owner at the keyboard

For an approved device booting through shim, use a trusted maintenance environment on that device.
Check `mokutil --sb-state` and the currently enrolled keys. Compare the SHA-256 fingerprint of the
public DER certificate with the owner's independent record. Request enrollment of only that certificate
with `mokutil --import OWNER-MODULE.der`. The owner enters the one-time password locally. Check
`mokutil --list-new`, reboot, inspect the requested certificate in MokManager and approve only the
expected entry. A mismatch means cancel. Leave Secure Boot enabled. See
[Debian's enrollment procedure](https://wiki.debian.org/SecureBoot) and
[the mokutil manual](https://manpages.debian.org/trixie/mokutil/mokutil.1.en.html).

After reboot, verify the Secure Boot state and `mokutil --test-key OWNER-MODULE.der`. Check the booted
kernel release, the signed module signer, the kernel log, firmware initialization, display, GPU ID
and a small local workload on the approved slot. Repeat after rollback to the known-good slot. Record
the two outcomes separately. A failed load or boot means fall back, keep the previous slot available
and investigate. Do not delete existing keys or bypass signature checking.

The UEFI regression VM uses disposable OVMF variables. It cannot establish physical enrollment, Secure
Boot validation, display output or inference on the RTX 5070 Ti.

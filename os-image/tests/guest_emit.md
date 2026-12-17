# W14 guest-side product evidence

**EXTEND** the product verifier, HIVE stage layout and public SQL comparison. This is a disposable test overlay. The emitter has no disk, service, network or boot-management command. Its only writes are a once-per-boot marker, temporary SQL output under the guest's volatile runtime directory, and its console record.

## What was verified

Run from the source checkout on the Windows development host with the pinned interpreter.

```powershell
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -IB -S os-image/tests/test_guest_emit.py
```

Both synthetic roots use the actual 89-file payload from this checkout and the reviewed CMP source. The manifest digest is `409aaf96383232fa67215e4328c38790ad0585ee3278850230254ff1f2f06d10`. The sorted inventory digest is `b4d9bc63e51a3a83eb41ff6f84621624db7ff0e0948472d3f36d7d30aa991c20`. The older W14 report describes an earlier 88-file revision.

Both tests launch the pinned SQL child against the real public database. Its six observations and all file hashes are checked by the guest implementation and the existing host verifier. With the test image ID, each record was 15,217 bytes including its newline. Test substitutes supply OS and boot identity, Linux ownership, kernel state and launch credentials. Windows tests omit the Linux resource-limit callback. Neither guest has been booted.

## Build and launch contract

1. Verify the owner approval, build source, host profile, signing and lock status with the existing W14 controller. Stage HIVE using `os-image/hive/stage.py`. The in-memory `guest_emit_bundle.bundle(image_id)` returns six additional read-only files under `/usr/libexec/hexgenie-product-probe` for a **test image only**. Use the actual build identity and independently bind it to the media hash on the host. Do not accept an image ID from a challenge argument.
2. The image builder owns the staged files and test overlay as root. Files and private directories must be read-only. No symlinks, hard-linked files, bytecode or unlisted HIVE files are accepted. Keep the overlay outside the private HIVE tree. Preserve one private `/run/hexgenie-product-probe` directory, mode 0700, owned by 65534:65534 for the lifetime of this boot.
3. Start a fresh disposable offline guest with only loopback. Use the existing host-side `issue` function and deliver its token through QEMU fw_cfg or the kernel argument. An identical value on both channels is allowed. A malformed value, duplicate argument or disagreement fails. The guest accepts no token on stdin, argv or through environment variables.
4. The supervisor supplies a clean serial output stream to `/usr/bin/python3 -IB -S /usr/libexec/hexgenie-product-probe/guest_emit.py`. Run the entire command as uid and gid 65534 without supplementary privileges or Linux capabilities. Fedora requires SELinux enforcement. Debian requires AppArmor enabled and an enforcing profile on the probe process. These are observations only. The emitter does not change policy, mount security filesystems, switch identity or open a serial device.
5. The supervisor must preserve the marker through service restarts, carry one complete line without log prefixes and handle clean shutdown. The emitter fails closed if the marker already exists, including after a failed SQL trial. Use a fresh boot for the next challenge.

## What the host must still prove

Verify the exact image and media before launch, the trusted hypervisor boot identity and trial association, and the complete serial transcript through `product_probe.verify`. Keep the challenge and boot ID in a durable host-owned replay ledger. Compare boot IDs across boots. Confirm the guest exits cleanly and recheck the disk or installed tree after shutdown. The guest record alone cannot establish media provenance, freshness across snapshots, or shutdown. No host-side evidence is inferred from these tests.

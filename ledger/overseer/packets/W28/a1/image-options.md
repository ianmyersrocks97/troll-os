# W34 | Candidate image paths and recovery design

No base, release image, drive or key was selected. The [double build](w34-result.json) reproduced only [builder inputs](builder-inputs.json). Equal hashes required no diffoscope investigation. The historic [W20 projection](w20-recomputed.json), [notice exceptions](notices.json) and [host inventory](host-models.cdx.json) do not clear redistribution.

| Option | Useful property | Required trial |
| --- | --- | --- |
| [bootc](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html-single/using_image_mode_for_rhel_to_build_deploy_and_manage_operating_systems/using_image_mode_for_rhel_to_build_deploy_and_manage_operating_systems) | An OCI-based OS with staged deployments and rollback to the previous boot entry. | Pin the base digest, builder and repository snapshots. Prove an offline first boot, signed update and return to the previous deployment while keeping user data separate. |
| [mkosi](https://github.com/systemd/mkosi) with [systemd-sysupdate](https://www.freedesktop.org/software/systemd/man/latest/systemd-sysupdate.html) | Build a disk image and update versioned partition resources. | Design paired root slots, a boot counter, boot success confirmation and an independent user partition. Test interrupted update and automatic fallback. |
| [RAUC](https://rauc.readthedocs.io/en/latest/basic.html) | Signed bundles, compatibility checks and selectable slots. | Supply the image builder, board manifest, bootloader integration and a compatible inactive slot. Exercise bad-signature, wrong-target and mark-good controls. |

Keep the original W14 live-build and bootc comparison as its own gate. A portable CPU guest still needs a permitted image and isolated tooling even with virtualization enabled. No driver changes, host Docker socket, administrator action or physical disk is implied.

## Release controls still needed

1. Keep an offline root. Delegate short-lived metadata and payload signing with revocation and rotation. Verify channel, target, length, hash, signature and expiry before a write.
2. Bind the bootloader, signed kernel and verified root to a pinned manifest. Store the highest admitted security sequence outside the replaceable slot. Require separately authorized, expiring recovery for a known previous slot. Never lower the floor.
3. Encrypt the data volume and backups with separately recoverable keys. Rehearse cold restore, enrollment and key loss on disposable data. A copied SQLite file cannot silently assume the authority of the original.
4. Generate fresh image SBOMs and model entries with exact revisions, upstream SHA-256, terms and attribution. Check CUDA and driver redistribution, ffmpeg build flags, fonts and derivative restrictions. No AGPL in the shipped image. Hold GPL-3.0 pending the specific packaging decision. No production signature or deployment.

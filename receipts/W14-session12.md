# hexGenieOS | Local OS trials | 15 December 2026

Ian [authorized the planned local tests and additions](../ledger/overseer/packets/W14-GUEST/a1/approval.md). No repeat approval is needed for this work. Local merge `192755d8543d3786121f84be2496674ab510a43d` adds [the guest probe](../reports/W14_GUEST.md). The [review](../ledger/overseer/packets/W14-GUEST/a1/review.md), [integration checks](../ledger/overseer/packets/W14-GUEST/a1/integration.json) and [protection check](../ledger/overseer/packets/W14-GUEST/a1/protected.json) passed. No release or public deployment.

## What booted

The signed-checksum Fedora Cloud 44 **build guest** ran under QEMU/KVM, offline, two virtual CPUs, 2 GiB RAM. Each run used its own overlay and a read-only seed. No physical disk, shared folder, host boot change, login, GPU or API key. Each guest requested shutdown. QEMU exited 0, the overlay was discarded, the backing image hash matched, and the previous build disk's inode, size and modification time were unchanged.

| Run | Time through shutdown | Result |
| --- | ---: | --- |
| [First](../ledger/overseer/packets/W14-GUEST/a1/boot1/verified.json) | 48.898 s | Six expected SQL results |
| [Repeat](../ledger/overseer/packets/W14-GUEST/a1/boot2/verified.json) | 49.250 s | Fresh marker, new boot ID, same results |
| [Stale marker](../ledger/overseer/packets/W14-GUEST/a1/fault1/host-observed.json) | 49.645 s | Rejected at marker check, no SQL record |
| [Clean retry](../ledger/overseer/packets/W14-GUEST/a1/recovery1/verified.json) | 56.749 s | Fresh overlay passed all six cases |
| [Merged checkout](../ledger/overseer/packets/W14-GUEST/a1/merged1/full-check.json) | 60.765 s | Complete stream accepted, missing and duplicate markers rejected |
| [Service check](../ledger/overseer/packets/W14-GUEST/a1/health1/full-check.json) | 52.864 s | Same results, no failed units listed at the final sample |

A preliminary smoke boot established the tool versions and is excluded. Each of the five successful measured runs had a unique boot ID and challenge. The guest reported only loopback. The child setup checks actual user and group IDs before running SQL. The fixed numeric IDs in its result are labels. Three matches, two intentional mismatches and one rejected DELETE were required on every success.

The serial log showed six read-only preset warnings and an OpenSSH startup failure. SSH key generation is disabled. No network adapter exists. The final service sample cannot establish overall health. Raw consoles were discarded. The first trial pair and retry used host framing of the complete stream and verified the single result line. The final two runs passed the complete stream to the checker in memory.

The reviewer counted four identical SQL records in one sentence. Only three of those four pre-merge trials produced records. [The fault runner](../ledger/overseer/packets/W14-GUEST/a1/fault-boot.py) expects the specific rejection. The [replay](../ledger/overseer/packets/W14-GUEST/a1/replay.py) reconstructs the exact cloud-init change and checks trial separation. The first post-merge byte comparison detected Windows CRLF conversion. Both Git blobs matched, and input generation reproduced the recorded seeds exactly.

From the continuation root, replay the saved evidence without starting a VM.

```powershell
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -IB ledger/overseer/packets/W14-GUEST/a1/replay.py
```

## Debian preparation

Verified the [trixie signatures and source pins](../ledger/overseer/packets/W14-GUEST/a1/debian/signed-build-inputs.json), including the live-build source descriptor, source archive and binary. The initial historical archive keyring knew one trixie signer. The keyring from the checked index verified all three. The initial simulation omitted essential tools. The [revised simulation](../ledger/overseer/packets/W14-GUEST/a1/debian/offline-plans.json) includes 35 common base packages. The proposed builder has 118 packages and the guest has 155, with 189 distinct across both.

[Cached and rehashed](../ledger/overseer/packets/W14-GUEST/a1/debian/verified-cache.json) 182,757,726 bytes of package data locally. [Read-only archive inspection](../ledger/overseer/packets/W14-GUEST/a1/debian/package-inspection.json) matched all package identities and located the kernel, live-boot hook, cloud-init, Python and SQLite extension, live-build and SquashFS tools. No package scripts ran. The cache is outside Git. These are unadmitted candidate inputs from a dated main index with no security overlay.

180 direct notice files and [nine same-plan documentation links](../ledger/overseer/packets/W14-GUEST/a1/debian/notice-paths.json) accounted for all package names. The base-files notice references AGPL license texts. The ca-certificates and python3-certifi notices contain the same Affero reference. Review those contexts, all layers and actual installed files. No legal or security clearance follows from this check.

## What remains

- Produce checked, current Fedora bootc and Debian live-build outputs in isolated builders. Resolve the earlier Fedora inventory, provenance and scan issues. Keep both candidate VMs offline. No production base selected.
- Verify signed update and rollback on actual images with a rejected unsigned switch, deliberate service fault, real reboot and recovered v1 health. The fresh-overlay retry proves only test isolation. The previous failed product attempt remains recorded.
- The independent evaluation still needs someone outside the builders to hold at least 20 unseen test cases. Keep their contents out of this workspace and chat. No spare drive or credentials needed for the present work.

[Machine receipt](W14-session12.json) · [Open requirements](../ledger/overseer/HANDOFF.md) · [Prior evaluations](W34-session11.md)

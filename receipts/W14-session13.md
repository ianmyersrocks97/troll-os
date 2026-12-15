# HexGenieOS local trial | Session 13 | 15 December 2026

**BLOCKED. Neither candidate has a bootable artifact.** No production selection, public URL, launch, installation or production signature. No physical device was touched. Both reviewed changes are development work. The two new tasks take the queue from 110 of 134 to 112 of 136. All 24 existing blockers remain.

[Machine receipt](W14-session13.json) | [Current W23 matrix](release-readiness-session13.json) | [Approved local scope](../ledger/overseer/packets/W14-GUEST/a1/approval.md) | [Queue](../ledger/overseer/QUEUE.json)

## What worked

From `D:/hive-work/hx-resume-20261213/integration` on `hx/next03-20261213`, I continued from `0476acfcc674a9509a7f3222022186d9f9dba17d`, a descendant of the reviewed W14-GUEST merge. I preserved the dirty original checkout. [Initial replay](../ledger/overseer/packets/W14-DUAL/a1/start.json) checked the interpreter, dependency pin, CLI pins, five prior successful stock guest boots and the stale marker refused before SQL. The [fixture](../ledger/overseer/packets/W14-DUAL/a1/builder2/target.json) has Git LF SHA-256 f28a58b1... and CRLF checkout SHA-256 18e14419.... No historical fixture or rejected result was rewritten. [Prior failure](W34-session11.md) and [last trial](W14-session12.md) remain in force within their original scopes.

1. **HIVE on Linux.** [W14-DUAL](../ledger/overseer/packets/W14-DUAL/a1/integration.json) merged at 8491157 and [W14-PROMPT](../ledger/overseer/packets/W14-PROMPT/a1/integration.json) at 3c742ae. Independent Claude reviews [one](../ledger/overseer/packets/W14-DUAL/a1/review.md) and [two](../ledger/overseer/packets/W14-PROMPT/a1/review.md) accepted the respective Codex changes. The second fixes a setup path that could skip confinement on retry. The injected failure now requires restart and leaves state untouched. Each revision passed the same two commands before and after merge. Six criteria refer to those two commands. They count once.
2. **The exact question.** "Using only these local notes, what changed between the two versions? Cite each change and save an editable summary." The [diagnostic run](../ledger/overseer/packets/W14-PROMPT/a1/after-test.log) checked the change from Friday 17:00 to Thursday 12:00. The two byte ranges are 54+57 and 52+59 in the packaged notes. Job `wo-65370ae3c78fcbdb` survived a worker kill after retrieval. One resume and a replay preserved a single publication and unchanged receipts. A process restart reopened revision 1 with SHA-256 `8f2deff6deb50379a7904a72151086b2c68919823628add174245367a56f8d78`. The checklist used the same sources and reached its own result. Cancellation, stale saves, corrupt edits, unauthorized scope, unavailable state and duplicate workers were checked.
3. **Integration path.** The [Linux adapter](../reports/W14_DUAL.md) preserves W28 Journey, HIVE FileHost policy, Pantheon C07 dispatch, the registered LexRank worker, SQLite Store, S05 verdicts and artifact reopen. The [initial sketch](../ledger/overseer/packets/W14-DUAL/a1/screen.md) uses illustrative ranges. The GTK client and CLI use the same v1 socket contract. The application and base fragments repeat byte for byte. Each template expects a distinct ext4 UUID, `/var/lib/hexgenie/work` at 0700 and uid 1000 before user service and UI startup. No user or disk was provisioned.
4. **Limits.** Tests used private temporary WSL state, Python 3.12.3 and resource fixtures. No DBOS recovery, power-loss test, real model call or guest GUI ran. PyYAML in WSL is 6.0.1 and the Debian archive is 6.0.2, against the project's 6.0.3 pin. GTK introspection is missing in WSL. The [rehash](../ledger/overseer/packets/W14-DUAL/a1/oci1/result.json) covers a 39,390,272-byte MIT smoke fixture unsuitable for this task and a 2,793,675,360-byte Apache-2.0 Nanbeige 4.3 3B Q4_K_M instruction candidate. Neither establishes an admitted inference path. CPU server and gateway manifest checks alone cannot establish working offline inference. No cloud fallback or model changes.

## Two builders and the outstanding holds

**Fedora.** The [OCI records](../ledger/overseer/packets/W14-DUAL/a1/oci1/result.json) pin the bootc-labelled Fedora 44 base manifest, config, 259 layer identities and image builder. The [stock builder](../ledger/overseer/packets/W14-DUAL/a1/builder2/host-observed.json) has Podman 5.8.1, approximately 4 GB free at root and no installed bootc, OSTree or bootc-image-builder. Its SSH service failed early, and six read-only preset attempts failed even though the late failed-unit list was empty. The old product attempt timed out. Prior reports still hold 18 flagged RPMs, 1,262 unresolved license occurrences, 53 scanner findings and four additional matching OSTree objects. New digest checks do not resolve the old data or replace verification of new layer contents. D13 and source and signature review remain open.

The [allocation estimate](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) is 43,002,783,744 reserved bytes plus 5,368,709,120 for a builder overlay and 12 GiB for one target. That totals 61,256,394,752 bytes before new layers and staging, above the 60,000,000,000-byte planning allowance. Free host space alone cannot settle the allocation review. No prior disk was reclaimed.

**Debian.** [Keyring history](../ledger/overseer/packets/W14-DUAL/a1/trust.json) and [InRelease checks](../ledger/overseer/packets/W14-DUAL/a1/meta1/verified.json) cover main with three valid signatures and updates and security with two each. The first validation window ends 22 December 2026 at 14:12:13 UTC. Revalidate before any use and refresh on expiry. The [cache check](../ledger/overseer/packets/W14-DUAL/a1/meta1/cache2.json) rehashed 189 older archives totalling 182,757,726 bytes, reused 177 and verified all 367 current locks totalling 267,503,130 bytes. The [delta](../ledger/overseer/packets/W14-DUAL/a1/meta1/locks2.json) has 13 keys including old and new kernel names. [Source indexes](../ledger/overseer/packets/W14-DUAL/a1/source1/sources.json) map the binaries to 234 source versions. Source delivery is incomplete. Archive inspection found 357 direct notices and ten links. The proposed desktop uses evilwm after the earlier plan brought in Ghostscript. In the active builder and guest sets, [Affero references](../ledger/overseer/packets/W14-DUAL/a1/meta1/audit2/references.json) concern license texts and a secondary-license clause. D13 and final counsel review remain open.

The [offline mirror check](../ledger/overseer/packets/W14-DUAL/a1/mirror-validation.log) verified 379 archives, all current locks and three detached Release signatures. [Empty-state APT simulations](../ledger/overseer/packets/W14-DUAL/a1/closure.json) resolved the 144 builder and 292 Pantheon packages and 78 minimal bootstrap packages. The default trixie script includes Priority important, per [script inspection](../ledger/overseer/packets/W14-DUAL/a1/bootstrap-inspection.json). The main-only 144-package bootstrap projection initially lacked 35 archives. The [separate supplement](../ledger/overseer/packets/W14-DUAL/a1/meta1/bootstrap.json) closes that projection with 5,798,368 bytes and maps all 144 to 95 source versions. These files remain separate. Never downgrade current security locks. The [bootstrap metadata scan](../ledger/overseer/packets/W14-DUAL/a1/meta1/bootstrap-scan/summary.json) retains 383 matches including 116 High. Native debootstrap, package configuration and live-build's dynamic stage requirements still need review and execution.

The [scanner record](../ledger/overseer/packets/W14-DUAL/a1/meta1/scan1/tools.json) pins Syft 1.57.2 and Grype 0.122.1 with database built 2026-12-12 06:22:59 UTC. The [projected builder](../ledger/overseer/packets/W14-DUAL/a1/meta1/scan1/summary.json) had 331 matches with 87 High and 36 Unknown. The [unpacked builder](../ledger/overseer/packets/W14-DUAL/a1/root2/summary.json) has 355 matches on 154 components including 94 High and 36 Unknown. The [unconfigured guest](../ledger/overseer/packets/W14-DUAL/a1/guestroot2/summary.json) has 1,507 matches on 4,536 components including 32 Critical matches across 28 advisory IDs. [Debian tracker lookups](../ledger/overseer/packets/W14-DUAL/a1/critical-tracker.json) recorded 14 fixed and 14 vulnerable labels. They do not establish applicability or give any waiver. Preserve all findings. Counts overlap. Neither scan covers a final installed filesystem.

## Trials and integrity

The first [builder review](../ledger/overseer/packets/W14-DUAL/a1/builder-review.md) and first [configuration proposal](../ledger/overseer/packets/W14-DUAL/a1/configuration-gate.md) were rejected. A [fresh review](../ledger/overseer/packets/W14-DUAL/a1/config-review.md) accepted only the fixed version and configuration commands. Trial 1 used the wrong checker host and was excluded. Trial 2 validated the stock KVM observer. Trial 3 failed on serial I/O after privilege drop. Trial 4 used a supervisor and checked read-only media, a flipped-byte refusal and 7,344 regular files plus 872 links. Trial 5 ran `lb --version` and `lb config` as uid 65534 in a disposable chroot. It matched 20250505+deb13u1 and [all eight expected fields](../ledger/overseer/packets/W14-DUAL/a1/builder5/verified.json). No maintainer scripts ran. No product boot was attempted.

Three accepted stock Fedora builder trials used 2 vCPU and 2 GiB each, KVM, no NIC, no host shares or physical devices, separate overlays, loopback only, distinct challenges, unique boot IDs and six SQL observations each. Missing, duplicate and stale markers failed on the complete streams. Trial times including shutdown were 50.054, 103.483 and 123.790 seconds. Full stream digests, event summaries and exact observation rows remain. Scratch streams and overlays were discarded. These durations do not measure boot readiness. Product resource, latency, recovery and token measurements remain unknown. [Exit inventory](../ledger/overseer/packets/W14-DUAL/a1/windows-exit.json) shows no hexgenie QEMU and matching WSL states. [Before](../ledger/overseer/packets/W14-DUAL/a1/before.json) and [after](../ledger/overseer/packets/W14-DUAL/a1/after.json) disk records match. [Protection](../ledger/overseer/packets/W14-PROMPT/a1/protected.json) covers 160 repository or fixture entries, 29 paths and 185 manifest records with zero detected changes. The prior VANTA location uncertainty remains.

[Cosign 3.1.6](../ledger/overseer/packets/W14-DUAL/a1/sign3/result.json) accepted the input digest signature and refused absent and changed inputs separately. The temporary private material was removed. Neither boot target was switched. [Regression logs](../ledger/overseer/packets/W14-DUAL/a1/regression/runs.json) retain the rejected comparison fixture interpreter. The [pinned base interpreter](../ledger/overseer/packets/W14-DUAL/a1/regression/fixture.json) passed all three reruns. The three Windows W28 groups passed. No new paid service was used. Per-provider token and cache counters were unavailable.

## Gate matrix

Each cell links to its evidence or missing prerequisite. Shared lab evidence is shown in both columns once for applicability. Product gates require their own guest. UNRUN means no qualifying trial. BLOCKED identifies a missing prerequisite. FAIL records a specific failed check or historical attempt.

| Gate | Fedora bootc | Debian live-build |
|---|---|---|
| Current base digest or release hash | [PASS](../ledger/overseer/packets/W14-DUAL/a1/oci1/result.json) | [PASS](../ledger/overseer/packets/W14-DUAL/a1/meta1/verified.json) |
| Upstream base signature or signed distribution indexes | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/oci1/result.json) | [PASS](../ledger/overseer/packets/W14-DUAL/a1/meta1/verified.json) |
| Proposed package or layer inventory with file scan | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/oci1/result.json) | [PASS](../ledger/overseer/packets/W14-DUAL/a1/guestroot2/summary.json) |
| Final installed filesystem, provenance and license review | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/meta1/audit2/scope.json) |
| Prior Fedora product gates or current Debian finding disposition | [FAIL](../ledger/overseer/packets/S0-09/a1/s9-gates.json) | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/scan-delta.json) |
| Stock KVM builder has bootc tooling or runs Debian configuration | [FAIL](../ledger/overseer/packets/W14-DUAL/a1/builder2/host-observed.json) | [PASS](../ledger/overseer/packets/W14-DUAL/a1/builder5/verified.json) |
| Builder boot free of SSH and preset errors | [FAIL](../ledger/overseer/packets/W14-DUAL/a1/builder2/host-observed.json) | [FAIL](../ledger/overseer/packets/W14-DUAL/a1/builder5/host-observed.json) |
| Product build admission | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/configuration-gate.md) |
| Shared application packaged twice with identical bytes | [PASS](../ledger/overseer/packets/W14-DUAL/a1/hive-v1-final.json) | [PASS](../ledger/overseer/packets/W14-DUAL/a1/hive-v1-final.json) |
| Per-base packaging fragments staged twice with identical bytes | [PASS](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [PASS](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Two clean v1 image builds | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Boot artifact comparison and any conversion checks | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Offline stock Fedora builder SQL and marker controls | [PASS](../ledger/overseer/packets/W14-DUAL/a1/builder2/verified.json) | [PASS](../ledger/overseer/packets/W14-DUAL/a1/builder5/verified.json) |
| Two fresh offline product boots using own boot chain | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Product identity, challenge, service account and six SQL cases | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Linux process startup and injected setup failure | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-security.log) | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-security.log) |
| Guest HIVE activation and dedicated state volume | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Local weights rehashed | [PASS](../ledger/overseer/packets/W14-DUAL/a1/oci1/result.json) | [PASS](../ledger/overseer/packets/W14-DUAL/a1/oci1/result.json) |
| CPU inference admission and settings | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/oci1/result.json) | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/oci1/result.json) |
| Real in-guest model request and output | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/oci1/result.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/oci1/result.json) |
| GTK source and v1 contract review | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/review.md) | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/review.md) |
| WSL exact request, cited passages and deterministic checklist | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-test.log) | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-test.log) |
| Graphical Pantheon, keyboard, focus and screenshots in guest | [BLOCKED](../reports/W14_DUAL.md) | [BLOCKED](../reports/W14_DUAL.md) |
| Guest recipe reuse and citation navigation | [UNRUN](../reports/W14_DUAL.md) | [UNRUN](../reports/W14_DUAL.md) |
| Linux retrieval pause, process restart and one resume | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-test.log) | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-test.log) |
| Replayed start without duplicate publication or receipts | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-test.log) | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-test.log) |
| Edited Markdown save and reopen across process restart | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-test.log) | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-test.log) |
| Guest reboot, same task, volume persistence and edit hash | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Linux cancellation after restart | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-test.log) | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-test.log) |
| Linux path, scope and missing-state denials | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-security.log) | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-security.log) |
| Linux corrupted edit and operator tamper denials | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-test.log) | [PASS](../ledger/overseer/packets/W14-PROMPT/a1/after-test.log) |
| Guest cancellation and access control checks | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Guest missing model and state volume recovery | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| v1 state migration compatibility | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Disposable signed input manifest verified | [PASS](../ledger/overseer/packets/W14-DUAL/a1/sign3/result.json) | [PASS](../ledger/overseer/packets/W14-DUAL/a1/sign3/result.json) |
| Unsigned input manifest refused | [PASS](../ledger/overseer/packets/W14-DUAL/a1/sign3/result.json) | [PASS](../ledger/overseer/packets/W14-DUAL/a1/sign3/result.json) |
| Modified input manifest refused | [PASS](../ledger/overseer/packets/W14-DUAL/a1/sign3/result.json) | [PASS](../ledger/overseer/packets/W14-DUAL/a1/sign3/result.json) |
| Deployment trust, read-only update media and selectable targets | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [BLOCKED](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Unsigned OS switch refused with targets unchanged | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/sign3/result.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/sign3/result.json) |
| Tampered OS switch refused with targets unchanged | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/sign3/result.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/sign3/result.json) |
| Signed healthy v2 upgrade retaining saved work | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Supported return to healthy v1 | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Signed fault deployment, health detection and automatic rollback | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Recovered v1 task, history, edited file and loop prevention | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Firmware Secure Boot | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Product timing, memory, disk, task, tokens and recovery | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) | [UNRUN](../ledger/overseer/packets/W14-DUAL/a1/contexts2/inputs.json) |
| Independent unseen evaluation | [BLOCKED](../ledger/overseer/OWNER_QUEUE.md) | [BLOCKED](../ledger/overseer/OWNER_QUEUE.md) |
| Physical hardware | [UNRUN](../ledger/overseer/OWNER_QUEUE.md) | [UNRUN](../ledger/overseer/OWNER_QUEUE.md) |
| Production signing | [UNRUN](../receipts/release-readiness.json) | [UNRUN](../receipts/release-readiness.json) |
| Release | [BLOCKED](../receipts/release-readiness.json) | [BLOCKED](../receipts/release-readiness.json) |

## Local files and replay

The following files are development inputs and inspection data. Large files remain outside Git. The [complete file index](../ledger/overseer/packets/W14-DUAL/a1/artifacts.json) is relative to `ledger/overseer/packets/W14-DUAL/a1`. The JSON receipt also includes the W14-PROMPT evidence hashes, exact VM arguments and timing records.

| File | Bytes | SHA-256 |
|---|---:|---|
| [hive-v1-final-a.tar](../ledger/overseer/packets/W14-DUAL/a1/hive-v1-final-a.tar) | 1,822,720 | `fc5a197a923cbc4f788fe685e1834719e904136b41fddcb40b7fc55e08e3fa2a` |
| [hive-v1-final-b.tar](../ledger/overseer/packets/W14-DUAL/a1/hive-v1-final-b.tar) | 1,822,720 | `fc5a197a923cbc4f788fe685e1834719e904136b41fddcb40b7fc55e08e3fa2a` |
| [contexts2/fedora-inputs-a.tar](../ledger/overseer/packets/W14-DUAL/a1/contexts2/fedora-inputs-a.tar) | 1,843,200 | `a70ea1f394133795baf2271efd0d4612e7017e560a28c9351b0f220fab2fbca2` |
| [contexts2/fedora-inputs-b.tar](../ledger/overseer/packets/W14-DUAL/a1/contexts2/fedora-inputs-b.tar) | 1,843,200 | `a70ea1f394133795baf2271efd0d4612e7017e560a28c9351b0f220fab2fbca2` |
| [contexts2/debian-inputs-a.tar](../ledger/overseer/packets/W14-DUAL/a1/contexts2/debian-inputs-a.tar) | 1,832,960 | `6c138490a1a9bc8504f87df4b0dd3655664bb3b10385890a129fad5770a93c74` |
| [contexts2/debian-inputs-b.tar](../ledger/overseer/packets/W14-DUAL/a1/contexts2/debian-inputs-b.tar) | 1,832,960 | `6c138490a1a9bc8504f87df4b0dd3655664bb3b10385890a129fad5770a93c74` |
| [deb1/packages.raw](../ledger/overseer/packets/W14-DUAL/a1/deb1/packages.raw) | 62,238,720 | `3fffe2261211d266888b284397f5012fc0453474a56504892325747860a92451` |
| [projected1/packages.raw](../ledger/overseer/packets/W14-DUAL/a1/projected1/packages.raw) | 243,005,440 | `7b62a08dd9904e0669a51d7ef562219e396a20eba4d6ea93aa72b22bfe1ed8c9` |
| [root2/layer.tar](../ledger/overseer/packets/W14-DUAL/a1/root2/layer.tar) | 234,721,280 | `82bed4db78a677b2c1d0353fc30c45cc7dd9f5496d0cda83b72863d9eb203b16` |
| [guestroot2/layer.tar](../ledger/overseer/packets/W14-DUAL/a1/guestroot2/layer.tar) | 637,399,040 | `f884cb329ecfec82895e46c4e7c359dcf733dd76dc5f00d4d0ffc5845ce3f4f4` |
| [meta1/locks2.json](../ledger/overseer/packets/W14-DUAL/a1/meta1/locks2.json) | 158,149 | `08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59` |
| [meta1/bootstrap.json](../ledger/overseer/packets/W14-DUAL/a1/meta1/bootstrap.json) | 126,223 | `1bdfd227d1737db55ba63a95806f8fcaf9c5b0373891a942769ae88d12471a46` |
| [mirror1.json](../ledger/overseer/packets/W14-DUAL/a1/mirror1.json) | 55,314 | `c380f318b868cdf81e10dc1a9b097dcfb5404f88ac7e40a6b6efee3a8ef91e4f` |
| [sign3/media/inputs.json](../ledger/overseer/packets/W14-DUAL/a1/sign3/media/inputs.json) | 534 | `ffc58e391f0576a4a306d108dcbfd31cabfc202ebaae7870ca562522dc8fce28` |
| [sign3/media/inputs.sig](../ledger/overseer/packets/W14-DUAL/a1/sign3/media/inputs.sig) | 96 | `8a09108c4307572a1119404f5ea08403e301f59314ad856b523eb8a3bd02e3e4` |
| [sign3/verifier/cosign.pub](../ledger/overseer/packets/W14-DUAL/a1/sign3/verifier/cosign.pub) | 178 | `d5fd2a0e4c53a2ad568ec9445c5c34230b70a9020c5af6d1ea9fa751cc265253` |

Use this checkout and the W28 receipt pins. Stop on STOP, path, branch, hash or freshness drift. The first command verifies local evidence. The next three check cached inputs. The last two create and discard fresh private Linux test state.

```powershell
& 'D:\Plans\hexGenieOS\runtime\python-no-build-s0-02-fix\Scripts\python.exe' -IB ledger/overseer/packets/W14-DUAL/a1/verify_final.py
& 'D:\Plans\hexGenieOS\runtime\python-no-build-s0-02-fix\Scripts\python.exe' -IB ledger/overseer/packets/W14-DUAL/a1/bootstrap.py
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB ledger/overseer/packets/W14-DUAL/a1/verify_mirror.py
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB ledger/overseer/packets/W14-DUAL/a1/closure.py
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB scaffold/workspace/test_linux_genie.py --security
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB scaffold/workspace/test_linux_genie.py
```

The verified configuration run used `& 'D:\Plans\hexGenieOS\runtime\python-no-build-s0-02-fix\Scripts\python.exe' -IB ledger/overseer/packets/W14-DUAL/a1/config_host.py builder5`. Keep builder5 immutable. A repeat requires a fresh unused tag such as builder6, unchanged [criteria and script pins](../ledger/overseer/packets/W14-DUAL/a1/config-criteria.json), a valid signed index, protection and capacity checks. The existing helper powers the disposable builder down. Product launch, shutdown, reboot and recovery commands have no test target. There are no guest screenshots.

## Resume queue

- **W14/Fedora** (OS builder and independent reviewer). Reconcile actual reservations without deleting disks. Review a smaller isolated layout or revised allocation. Verify layer signatures and scan a clean D13-compatible root before conversion.
- **W14/Debian** (Debian builder and independent reviewer). Refresh expiring locks, replay mirror, then reconcile bootstrap-only versions to updated locks. Review script and mount scope, native offline build dependencies and root findings before installation.
- **W28/HIVE** (Linux runtime builder). Resolve the lock with matching reviewed Linux dependencies. Wire read-only instruction weights, disabled network fallback, real accounting and explicit model health.
- **W14/Pantheon** (Desktop builder). Provision uid 1000, mount each UUID before the private work directory and service, validate v1 migration and launch the GTK client. Test keyboard and both recipes across reboots.
- **W34/recovery** (OS verification). Verify an independent guest trust key. Reuse W34 negative checks on actual bootc deployments and Debian slots. Test healthy v2, return, signed fault, automatic v1 and data hash.
- **W23/release** (Independent custodian and release owner). Custodian retains at least 20 unseen cases outside the workspace. Hardware, production trust, legal review and launch remain separate.

No repeated VM permission is needed. W23 retains 10 blocked and 10 unrun release journeys. The current matrix links back to the pinned baseline without modifying it or double counting. No independent cases were requested, created or stored.

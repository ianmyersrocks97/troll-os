# hexGenieOS | Decisions and local results | 15 December 2026

## Two decisions that unlock the next tests

1. **Choose a local OS trial.** I recommend a new, bounded Fedora bootc development trial on this machine using a disposable, offline virtual machine at $0. Keep host disks, boot settings, existing guests and running services untouched. This tests the path already prepared for this PC. The earlier trial exhausted its time limit. The old image remains ineligible. Comparing Debian separately is still part of [W14](../reports/W14_FIXTURE.md).
2. **Name an independent evaluator.** That person or team keeps the unseen test material away from builders. The correction test needs at least 20 unseen examples. Human ratings and fresh route tests have separate requirements in the [evaluation policy](../ledger/overseer/packets/W28/a1/evaluation-freeze.json). Only the evaluator's name is needed here. Keep cases and answers outside the project.

## What can wait

| Milestone | Input needed then |
| --- | --- |
| First machine boot | Wait for proven VM rollback, a reviewed component list and a separate go for a spare drive. |
| Real-device checks | Identify a second PC and the original Endless Corgi Android source, APK manifest and test target. A paired phone and a LAN connection remain separate choices. |
| Optional providers or distributed trials | Leave them off. No credentials or paid services are needed for the local path. |
| Launch | Separate approval after packaging, verification, licensing review and recovery. No public deployment. |

## What the engineering checks found

- The [offline rollback evaluator](../reports/W34_ROLLBACK.md) rejects a dropped SSH connection. The historical predicate accepted any nonzero exit. The [independent replay](../ledger/overseer/packets/W34-ROLLBACK/a1/coordinator-replay.json) accepted one complete synthetic sequence and rejected 15 broken sequences. The historical shell remains unchanged. Live verification still needs an authenticated observer, actual policy failures, signed image identities, proof of the injected service fault, and an independent reboot and restore.
- [Package records](../ledger/overseer/packets/W34-ROLLBACK/a1/package-witness.json) identify 18 flagged RPMs. My dependency check found 17 more packages affected, matching the old dry run's total of 35. All 33 visible rows matched. The omitted pair is inferred to be Ghostscript and its font utilities. A new test build should account for the loss of printing and ImageMagick. This analysis did not remove anything.
- The historical image inventory contains 421 distinct nonempty file hashes across 425 package paths. Four more OSTree objects match the same files by size and SHA-256, totalling 23,576,328 bytes. These include Ghostscript, libgs, libijs and libjbig2dec. The [inventory checker](../reports/W34_RESIDUE.md) can flag known bytes after a rename. The inventory also leaves 404 file records without a SHA-256 hash. After integration, [14 checks](../ledger/overseer/packets/W34-RESIDUE/a1/post-recheck.json) reproduced all 11 original results and rejected duplicate artifact IDs, missing layers and an invalid layer digest. A clean candidate still needs scans of the actual layers and files, including content missing from the inventory. The prior 1,262 missing license entries and 53 scanner findings remain unresolved. Findings alone do not establish an exposed secret.
- [Host readback](../ledger/overseer/packets/W34-ROLLBACK/a1/host-readback.json) matched both QEMU executables to the earlier inventory and the Fedora backing file to its pinned hash. No VM was launched. A new candidate, dependency validation, storage check and recovery test remain engineering work.
- Both [local reports](W28-session10.md) reopened with eight unchanged files. [All open dependencies](../ledger/overseer/packets/W28/a1/remaining.md) and the [release requirements](../reports/W23_EVIDENCE.md) remain separate from these checks.

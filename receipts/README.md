# HexGenieOS local continuation

Local integrations on hx/next03-20261213. The owner exception covers the existing host mode and project folder for this run. See [the verified release pin decision](../decisions/OWNER_2026-12-13_cli_repin.md).

[Handoff](../ledger/overseer/HANDOFF.md) | [Queue summary](../ledger/overseer/summary.json) | [Owner decisions and blockers](../ledger/overseer/OWNER_QUEUE.md) | [Previous campaign](../../receipts/BUILD_CONTINUATION_2026-12-13.md) | [Run log](../ledger/overseer/RUNLOG.jsonl)

## Current development

**W06** at local merge 016669318c7e1aec26e73cd0a1d0d80d25c108bb. The [Windows monitor](../reports/W06_RESOURCES.md) observed an owned SQL and SHA-256 job. Before merge, 11 host samples and four portable GetStats reads showed 239 rendered frames, no skips and idle output. The [initial post-merge trial](../ledger/overseer/packets/W06/a1/first-live-denial.json) safely withheld a receipt on UNKNOWN/ValueError. There was a 3.406 s gap from the last good sample start to the stop. The precise invalid reading was not retained. The post-merge records cover a fresh job on unchanged code and thresholds. Controls covered replay, pressure, cancellation, timeout and 23 sensor refusals. Reviewer line numbers refer to the combined diff. Fixed limits for trusted CPU work only, no model use or inference capacity claim. Stale completion requires reconciliation. [Builder](../ledger/overseer/packets/W06/a1/result.md) | [Review](../ledger/overseer/packets/W06/a1/review.md) | [Checks](../ledger/overseer/packets/W06/a1/integration.json) | [Protection](../ledger/overseer/packets/W06/a1/protected.json)

**W06** [Short Windows baseline](../ledger/overseer/packets/W06/a1/s9-resources-preflight.json) used the existing D17(d) read-only portable OBS helper, NVML and psutil. The two GetStats observations span 198 rendered frames, zero additional skipped render frames and no output frames. No streaming measurement. Four host-wide samples showed 42 C GPU temperature and about 275 MiB of free VRAM. This run measured no model or worker overhead. The S0-02 runtime inventory included 178 metadata directories. W05 checked 11 selected RECORDs. For W06 the three relevant RECORDs additionally verified 69 installed files.

**W04** at local merge 29c6289b7cbed6a0970e18237fa92b2a5843795f. [Grant-scoped staging](../reports/W04_AUTHORITY.md) through the existing pinned HIVE gateway. 13 tests, real Windows hardlink and DrvFS file and directory symlink controls, emergency stop, expiry, revocation, no canary disclosure and preserved conflicts. Independent publication control refused five invalid requests, created one receipt, replayed it six times unchanged and refused it after revocation. Trusted single driver in private Windows workspace only. Host checks ledger STOP separately from workspace policy. No vault access, hostile concurrent writer isolation, service, live model or other operation. [Builder](../ledger/overseer/packets/W04/a1/result.md) | [Review](../ledger/overseer/packets/W04/a1/review.md) | [Checks](../ledger/overseer/packets/W04/a1/integration.json) | [Protection](../ledger/overseer/packets/W04/a1/protected.json)

**HX-NEXT-06** local verification notes for Ruflo 3.88.0. [Three upstream Windows notices and four installed parent paths](../ledger/overseer/packets/HX-NEXT-06/a1/s9-windows-advisories.json) corroborate the [A-02 ranges](../ledger/overseer/packets/A-02/a1/windows-advisories.json). The installed cross-spawn 7.1.2 falls outside all three. The 17 affected source snapshots across 10 targets remain quarantined. No applicable tracked lock in the continuation. [Optional peers](../ledger/overseer/packets/HX-NEXT-06/a1/s9-optional-peers.json) and [range comparisons](../ledger/overseer/packets/HX-NEXT-06/a1/s9-range-witnesses.json) follow [npm's range definitions](https://github.com/npm/node-semver/blob/main/README.md#ranges). Of 1,271 requested edges, 132 optional edges are absent, 1,136 match the checked versions and three optional peer requirements disagree with the nearest provider. Two Darwin paths request ruv-fann 0.1.2 and find 0.1.0. fastmcp requests jose ^5.0.0 and finds 6.3.1. [Independent static review](../ledger/overseer/packets/HX-NEXT-06/a1/s9-scope-review.md) confirmed the three optional discrepancies, all 32 interval witnesses and the installed cross-spawn version against the recorded bounds. The reviewer did not independently reproduce the aggregate dependency graph or fetch advisory ranges. Actual module resolution, provenance, containment and runtime acceptance remain open. No installations, patches or model calls.

**W04** [Native link capabilities](../ledger/overseer/packets/W04/a1/s9-staging-link-preflight.json) and [unprivileged Linux symlinks on DrvFS](../ledger/overseer/packets/W04/a1/s9-drvfs-link-preflight.json). Windows returned 1314 for symlink creation, then detected both Linux fixtures as reparse points. No elevation or setting change. See [five scoped gateway decisions](../ledger/overseer/packets/W04/a1/s9-gateway-preflight.json).

**A-04** at local merge dd1f1eed4b0798766c36e7173de4edca2e731be1. Ruflo 3.88.0 [static lifecycle comparison](../reports/RUFLO_LIFECYCLE.md). 621 manifest identities matched the original capture. 64 declarations across 61 paths, 10 install flags, nine direct inputs present and one missing preparation file. The ten include one possible implicit native build. Extensionless references remain unresolved. No package called. Runtime NOT_RUN and admission WITHHELD. [Builder](../ledger/overseer/packets/A-04/a1/result.md) | [Review](../ledger/overseer/packets/A-04/a1/review.md) | [Checks](../ledger/overseer/packets/A-04/a1/integration.json) | [Protection](../ledger/overseer/packets/A-04/a1/protected.json)

**W05** at local merge 023d7b6e2f50871967f681d0d3e94c1632fc6341. Windows Job, DBOS and pinned HIVE checkpoints together. Worker interruption after receipt publication recovered the same workflow from 4 completed steps to 5 with one unchanged receipt. Cancellation before publication also [resumed and replayed](../ledger/overseer/packets/W05/a1/supplement-cancel-retry.json) with one effect. Owned child and grandchild exited. Control survived. Dedicated trusted private state, public SQL, inference NOT_RUN. No Linux ownership, remote effects, live controller or power-loss claim. [Builder](../ledger/overseer/packets/W05/a1/result.md) | [Review](../ledger/overseer/packets/W05/a1/review.md) | [Checks](../ledger/overseer/packets/W05/a1/integration.json) | [Protection](../ledger/overseer/packets/W05/a1/protected.json)

**W05-RECEIPT** at local merge 3b7f94fac0e037a74a08b2287929e246251d2780. [Durable receipts](../docs/RECEIPT_RECONCILIATION.md) now preserve another job's valid receipt and reject malformed writes before publication. A matching partial prefix is retained as evidence during recovery. Competing writers produced a single receipt, and unrelated files survived. The Windows DBOS tests verified both interruption cases, detected duplicate and missing effects, and passed the nine continuation tests. A quarantine collision requires inspection. This is a local single-driver guarantee. No live model or external effects. [Builder](../ledger/overseer/packets/W05-RECEIPT/a1/result.md) | [Review](../ledger/overseer/packets/W05-RECEIPT/a1/review.md) | [Checks](../ledger/overseer/packets/W05-RECEIPT/a1/integration.json) | [Protection](../ledger/overseer/packets/W05-RECEIPT/a1/protected.json)

**REC-05-SENDER** at local merge 54c7c647737d5c04214ddd61df728afd9d33c7f0. The [Windows marker sender](../docs/SCOPED_RECEIPT_SENDER.md) verifies the collector process and accepted socket before transmission. All 16 sender and flush tests passed. The pinned collector returned exactly 40 input and 16 output tokens from synthetic events in both role orders. Missing confirmation produced unknown counts. No live CLI, owner collector changes or new service. The host must verify the binary and configuration and ensure both clients finish exporting. [Builder](../ledger/overseer/packets/REC-05-SENDER/a1/result.md) | [Review](../ledger/overseer/packets/REC-05-SENDER/a1/review.md) | [Checks](../ledger/overseer/packets/REC-05-SENDER/a1/integration.json) | [Protection](../ledger/overseer/packets/REC-05-SENDER/a1/protected.json)

**REC-01-PEER** at local merge fb8b3844fc5c73bd112d2e17b9216d7358eb3856. The [Linux peer connector](../docs/REPAIR_PEER.md) checked the live child and Linux socket credentials before every request. Four ExecCore connections succeeded. A replacement received zero bytes. Six concurrent clients opened 24 fresh streams without a descriptor leak. Eight connector tests, 14 Linux protocol checks and 33 Windows adapter and protocol checks passed. The cancellation reproduction also passed. These were synthetic peers. No dedicated engine, container ownership, live scoring or VERIFY isolation is established. The connector remains unregistered. [Builder](../ledger/overseer/packets/REC-01-PEER/a1/result.md) | [Review](../ledger/overseer/packets/REC-01-PEER/a1/review.md) | [Checks](../ledger/overseer/packets/REC-01-PEER/a1/integration.json) | [Protection](../ledger/overseer/packets/REC-01-PEER/a1/protected.json)

**A-03** at local merge 7059cf00c3fa3875b609c3167bc01cb972101c73. The [Ruflo audit](../reports/RUFLO_OUTPUTS.md) reproduced all four binary hashes and five unresolved package records. One local cache match and three build outputs lack independent provenance. Five READMEs label MIT without manifest declarations. Fourteen input controls, [supplemental drift checks](../ledger/overseer/packets/A-03/a1/independent-controls.json) and A-02 regressions ran. No package ran. HX-NEXT-06, HI-03 and TGT-02 remain open. [Builder](../ledger/overseer/packets/A-03/a1/result.md) | [Review](../ledger/overseer/packets/A-03/a1/review.md) | [Checks](../ledger/overseer/packets/A-03/a1/integration.json) | [Protection](../ledger/overseer/packets/A-03/a1/protected.json)

**W01-FLUSH** at local merge 09b84c7c1383c0c232a75177be13228416ec772f. The [ownership map](../reports/W01_OWNERSHIP.md) uses the reviewed post-flush runner hash and the refreshed _attempt_tokens hash. All 26 owners and 80 symbol ranges remain unchanged. The original W01 capture is retained. The verification logic is identical and rejects both the stale and altered runner. No runtime change. [Builder](../ledger/overseer/packets/W01-FLUSH/a1/result.md) | [Review](../ledger/overseer/packets/W01-FLUSH/a1/review.md) | [Checks](../ledger/overseer/packets/W01-FLUSH/a1/integration.json) | [Protection](../ledger/overseer/packets/W01-FLUSH/a1/protected.json)

**REC-05-FLUSH** at local merge dbe2356968dcabf768d26edd99350dfbecc2abed. The [scoped receipt check](../docs/SCOPED_RECEIPT_FLUSH.md) waits for fresh markers in the trace and log pipelines, then measures both roles from one snapshot. Synthetic events on the actual pinned collector reproduced the premature 37/14 counts. Scoped accounting recovered 40/16 in both role orders. Missing confirmation leaves both counts unknown. The default listener and configuration were untouched. This is a host callback for ordered, owned collectors. It cannot recover events a client did not export. S0-07 and S0-08 remain open. [Builder](../ledger/overseer/packets/REC-05-FLUSH/a1/result.md) | [Review](../ledger/overseer/packets/REC-05-FLUSH/a1/review.md) | [Checks](../ledger/overseer/packets/REC-05-FLUSH/a1/integration.json) | [Protection](../ledger/overseer/packets/REC-05-FLUSH/a1/protected.json)

**REC-01-RELEASE** at local merge 13fe4b06f6b9ab05e771a62b42d396b66aa79f98. The [Inspect adapter](../docs/REPAIR_LEASE_RELEASE.md) now finishes lease teardown before propagating cancellation. All three interruption regressions failed on the original implementation. Ten new tests, nine existing adapter tests, fourteen protocol tests and the [original reproduction](../ledger/overseer/packets/S0-04/a1/s8-cleanup-preflight.json) passed both before and after integration. Real Inspect and synthetic leases only. S0-04 still needs a dedicated authenticated engine, teardown proof and VERIFY containment. Five additional [acquisition failure probes](../ledger/overseer/packets/REC-01-RELEASE/a1/entry-check.json) left no pending tasks. [Builder](../ledger/overseer/packets/REC-01-RELEASE/a1/result.md) | [Review](../ledger/overseer/packets/REC-01-RELEASE/a1/review.md) | [Checks](../ledger/overseer/packets/REC-01-RELEASE/a1/integration.json) | [Protection](../ledger/overseer/packets/REC-01-RELEASE/a1/protected.json)

**W03-EXTRACT** at local merge c402333f58c4a1e19c3e52ad9aaa685c29d8aaf3. The [host extraction adapter](../reports/W03_EXTRACT.md) reuses the pinned HIVE-429 scorer. Ten tests and 14 public dev examples passed before and after merge. All 40 omitted facts and 14 producer verdict overrides were rejected. A [further 76 substitutions](../ledger/overseer/packets/W03-EXTRACT/a1/public-alternates.json) kept real quotes, offsets, status and span counts but gave the wrong fact. Every one was rejected. Python 3.11.9 confirmed. The host supplies a 32-byte binding key. No model inference, sealed holdout, worker OS isolation or registry activation. W03 stays open. [Builder](../ledger/overseer/packets/W03-EXTRACT/a1/result.md) | [Review](../ledger/overseer/packets/W03-EXTRACT/a1/review.md) | [Checks](../ledger/overseer/packets/W03-EXTRACT/a1/integration.json) | [Protection](../ledger/overseer/packets/W03-EXTRACT/a1/protected.json)

**REC-06-TEMP** at local merge 14aaa2372c57a37c4bfbd9d92094598cf3062bd2. Each invocation saves reports in its own gate-<release>.<suffix> subdirectory and regenerates both payload inventories. The staged Bash script passed offline repeat, failure, cleanup and ownership tests with fake tools on Git Bash and the dedicated HIVE WSL distro. Six separate fault injections and five original licence precedence cases were rerun. An interruption immediately after container creation but before ID assignment could leave an orphan. The original 59 files were left in place. No real image build, scan, signing, publishing or boot. [Builder](../ledger/overseer/packets/REC-06-TEMP/a3/result.md) | [Review](../ledger/overseer/packets/REC-06-TEMP/a3/review.md) | [Checks](../ledger/overseer/packets/REC-06-TEMP/a3/integration.json) | [Protection](../ledger/overseer/packets/REC-06-TEMP/a3/protected.json)

**REC-05-SCOPE** at local merge be421228fada6de2265d3bed13a406521e47ab0e. Scoped the development receiver, child environment and Codex exporters to an explicit loopback port. The pinned local collector flushed one synthetic 17-input, 9-output event on each branch, without retaining the privacy canary or changing the existing listener. The scope is opt-in. The test does not establish live CLI export, final delivery of every event or completion of S0-07 and S0-08. [Builder](../ledger/overseer/packets/REC-05-SCOPE/a1/result.md) | [Review](../ledger/overseer/packets/REC-05-SCOPE/a1/review.md) | [Checks](../ledger/overseer/packets/REC-05-SCOPE/a1/integration.json) | [Protection](../ledger/overseer/packets/REC-05-SCOPE/a1/protected.json)

**W02** at local merge a65b964b4789368f2578dc26bcab4d087a546ed1. [Migration rehearsal](../reports/W02_CATALOG.md) staged and rolled back 802 catalog records. All 2,354 links matched the [independent source comparison](../ledger/overseer/packets/W02/a1/independent.json) in both directions, and the full dry-run result was byte-identical after merge. The four packet inputs are tracked at 250e6e3, verified with git ls-files after review. Seven proposals remain inactive. No production registry or private Store access. [Builder](../ledger/overseer/packets/W02/a1/result.md) | [Review](../ledger/overseer/packets/W02/a1/review.md) | [Checks](../ledger/overseer/packets/W02/a1/integration.json) | [Protection](../ledger/overseer/packets/W02/a1/protected.json)

**W01** at local merge 35201aac0078093d5bd82d05b1c457ae87c3ed79. The [ownership map](../reports/W01_OWNERSHIP.md) links 80 symbols in 26 files. The coordinator compared the HIVE checkout and local files with the captured ranges and [checked call sites](../ledger/overseer/packets/W01/a1/observed-calls.json). Source ownership does not establish runtime health. [Builder](../ledger/overseer/packets/W01/a1/result.md) | [Review](../ledger/overseer/packets/W01/a1/review.md) | [Checks](../ledger/overseer/packets/W01/a1/integration.json) | [Protection](../ledger/overseer/packets/W01/a1/protected.json)

**W00** at local merge 7408967e2271059e3ccb0e9259c6b992397e5174. Inventory checked against 29 protected paths, 160 repositories, 72 frozen files and nine evidence links. The reviewer checked the figures. The checker covers selected report claims and needs the two local baseline files and the original CRLF host capture. VANTA, sustained read speed, service health and live site responses remain unverified. [Builder](../ledger/overseer/packets/W00/a2/result.md) | [Review](../ledger/overseer/packets/W00/a2/review.md) | [Checks](../ledger/overseer/packets/W00/a2/integration.json) | [Protection](../ledger/overseer/packets/W00/a2/protected.json)

[Session 7 release](../ledger/overseer/owner-release-20261213.json) opens all unfinished work. The [live summary](../ledger/overseer/summary.json) and [handoff](../ledger/overseer/HANDOFF.md) take precedence over earlier closure reports.

## Local repairs after I-03

Session 6 ended with 24 completed tasks, 43 waiting, 7 blocked and no active dispatch. The completed count includes two scoped repairs and 14 target dispositions. The live S0-07 and S0-08 work orders remain open.

The pinned collector received synthetic records over a temporary loopback port. After restart it retained all prior bytes, the privacy canary was absent, and the two classes recomputed independently. [Retention](../ledger/overseer/packets/S0-07/local-collector-1797219098383061900/retention.json) | [Recomputation](../ledger/overseer/packets/S0-07/local-collector-1797219098383061900/recomputed.json) | [Merged receipt readback](../ledger/overseer/packets/REC-05-RECEIPT/a1/after-collector-to-receipt.json)

**Limits.** The current live collector targets the protected parent. Export lag within a role cannot be detected from a partial ledger. A changed Claude timestamp creates a different identity. The runner returns unknown for malformed daily records and snapshots above 256 directory entries or 32 MiB. The test files use their packet directories and should run as separate Python processes. No owner collector changes, provider smoke, publishing or deployment.

**REC-05-RECEIPT** at local merge 5d125f1c6bb51c291afb2e8c22e9f4021a3b083e. The runner writes measured Class A usage only for two completed roles with a fresh verdict and consistent sanitized records. All 23 receipt tests, 11 direct runner tests, 12 environment tests and 3 rollup suites succeeded before and after merge. With real collector output from synthetic inputs, two local test children preserved the explicit failure verdict. Both roles yielded 20 input and 5 output tokens. Removing the verifier measurement yielded two nulls. No real CLI usage is claimed. [Builder](../ledger/overseer/packets/REC-05-RECEIPT/a1/result.md) | [Review](../ledger/overseer/packets/REC-05-RECEIPT/a1/review.md) | [Checks](../ledger/overseer/packets/REC-05-RECEIPT/a1/integration.json) | [Protection](../ledger/overseer/packets/REC-05-RECEIPT/a1/protected.json)

**REC-05-ROLLUP** at local merge 5837eb0486b2577b1a69b48e6b0ed3b46ca6bf33. Codex and Claude subscription records now stay separate from gateway measurements. Identical exports count once. The CLI and API rejected six same-identity conflicts in both orders. Timestamp changes create distinct Claude identities. The historical data gap remains. [Builder](../ledger/overseer/packets/REC-05-ROLLUP/a1/result.md) | [Review](../ledger/overseer/packets/REC-05-ROLLUP/a1/review.md) | [Checks](../ledger/overseer/packets/REC-05-ROLLUP/a1/integration.json) | [Protection](../ledger/overseer/packets/REC-05-ROLLUP/a1/protected.json)

## Previous checkpoint at cd7aa81

Section 9 stopped this run with 22 tasks complete, 43 waiting on dependencies and 7 blocked. No task was ready or running. The [release record](../ledger/overseer/owner-release-20261213.json) preserves the earlier dependency chains. The two release pins changed locally after checksum verification. The [direct runner pilot](../ledger/overseer/packets/HI-01/a1/pilot.json) tested bounded local Python tasks with simulated Git and configuration. The candidate decisions did not install or launch new runtimes. Nothing was pushed or deployed.

The final check linked all 22 local merges to independent reviews, exact builder parents, protected-state receipts and 138 logged command results. The 14 target records rejected all 115 individual evidence-hash changes. The owner inventory identified one change since HI-00, the runner. Its three current files match the independently reviewed HI-01 revision ba8d6b7e7f916c301e4aea85c58014efa8d7cd83. All 11 [runner tests](../ledger/overseer/packets/HI-01/a1/final-runner.log) succeeded again. Raw logs remain in the continuation checkout. The VANTA location is still unconfirmed.

## HX-NEXT-06 and the remaining gates

HX-NEXT-01 through HX-NEXT-05 are historical completions. HX-NEXT-06 is open for development. No new runtime has cleared admission. The coordinator uses serial task branches under section 6. The [current queue](../ledger/overseer/summary.json) records live totals and the [ledger](../ledger/overseer/QUEUE.json) records dependencies. Preflight findings below do not grant runtime access.

### Reviewed local integrations

- **CLI-REPIN** Verify and update the two installed subscription release checksums. Merge 91d3f2ed22098a21c1372b3606f22612d676b867. [Result](../ledger/overseer/packets/CLI-REPIN/a1/result.md) | [Independent review](../ledger/overseer/packets/CLI-REPIN/a1/review.md) | [Verification](../ledger/overseer/packets/CLI-REPIN/a1/integration.json) | [Protection](../ledger/overseer/packets/CLI-REPIN/a1/protected.json)

- **A-01** Raven core dependency and isolation triage. Merge a714ca88e882721d8518fb3ddbdaa0bf10e42fdf. [Result](../ledger/overseer/packets/A-01/a1/result.md) | [Independent review](../ledger/overseer/packets/A-01/a1/review.md) | [Verification](../ledger/overseer/packets/A-01/a1/integration.json) | [Protection](../ledger/overseer/packets/A-01/a1/protected.json)

### Source eligibility

The [Ruflo 3.88.0 cache check](../ledger/overseer/packets/HX-NEXT-06/a1/ruflo-3.88-preflight.json) updates the earlier 3.87.0 observations. The lock matched 621 installed names and versions. The local cache corroborated 280 archives by SHA-512, five packages were bundled and 336 lacked local archive evidence. Ten install flags and 61 manifests with lifecycle hooks were observed. No script ran. The installed tree and isolation remain unverified.

The [runtime gate](../ledger/overseer/packets/HX-NEXT-06/a1/admission.json) reconciles 24 pinned source receipts to the installed build. No new candidate has a runtime pin in S0-02. Keep the current owners and isolation boundaries. Ten receipt labels differ from the index, including eight scope or precision differences. Hermes Agent and Agent Zero carry NOASSERTION in the upstream metadata despite an MIT lead. No licence clearance is inferred.

- [Core advisories](../ledger/overseer/packets/A-01/a1/after-security.log) show 166 scanner matches grouped into 124 clusters using the supplied aliases. Eight clusters have critical labels. Markers and platform-specific reachability are unresolved. The 1,724 wheel records contain hashes, with wheel bytes and compatibility still unproven.
- [Lock evidence](../ledger/overseer/packets/A-02/a1/after-contract.log) covers 27 lockfiles naming cross-spawn out of 54 JavaScript locks. The affected 17 snapshots have 49 immediate parent edges. The tracked continuation contains no eligible JS lockfile to patch.
- [Repair transport](../ledger/overseer/packets/S0-04/a1/lease-audit.json) repeats 14 synthetic checks. The exclusive engine lease and separate VERIFY run remain outstanding.

- **A-02** Map Windows cross-spawn advisories to exact dependency paths. Merge 49ef201b4cee54c2e3bd213fdbde8e8830ae3c45. [Result](../ledger/overseer/packets/A-02/a1/result.md) | [Independent review](../ledger/overseer/packets/A-02/a1/review.md) | [Verification](../ledger/overseer/packets/A-02/a1/integration.json) | [Protection](../ledger/overseer/packets/A-02/a1/protected.json)

- **HI-00** Capability ownership and overlap audit. Merge df9afe47ba575876a749a02039b2a1b8dac1aad6. [Result](../ledger/overseer/packets/HI-00/a1/result.md) | [Independent review](../ledger/overseer/packets/HI-00/a1/review.md) | [Verification](../ledger/overseer/packets/HI-00/a1/integration.json) | [Protection](../ledger/overseer/packets/HI-00/a1/protected.json)

- **HI-01** Adapter contract + Omnigent vs thin direct runner. Merge 76ebed965a45feacc934ffc25c0175b4266db773. [Result](../ledger/overseer/packets/HI-01/a1/result.md) | [Independent review](../ledger/overseer/packets/HI-01/a1/review.md) | [Verification](../ledger/overseer/packets/HI-01/a1/integration.json) | [Protection](../ledger/overseer/packets/HI-01/a1/protected.json)

- **HI-07** Paperclip UI projection. Merge c0abfc077ca55b1f34d40f53b36f6807aa1a072b. [Result](../ledger/overseer/packets/HI-07/a1/result.md) | [Independent review](../ledger/overseer/packets/HI-07/a1/review.md) | [Verification](../ledger/overseer/packets/HI-07/a1/integration.json) | [Protection](../ledger/overseer/packets/HI-07/a1/protected.json)

- **HI-09** Remaining challengers and archive. Merge 243bdd218ca4e75183b5178f1af45df1ccf9b9cc. [Result](../ledger/overseer/packets/HI-09/a1/result.md) | [Independent review](../ledger/overseer/packets/HI-09/a1/review.md) | [Verification](../ledger/overseer/packets/HI-09/a1/integration.json) | [Protection](../ledger/overseer/packets/HI-09/a1/protected.json)

- **HI-10** Independent decision + plan delta. Merge 720b7ca8538006f8efa75999934329e118123c8b. [Result](../ledger/overseer/packets/HI-10/a1/result.md) | [Independent review](../ledger/overseer/packets/HI-10/a1/review.md) | [Verification](../ledger/overseer/packets/HI-10/a1/integration.json) | [Protection](../ledger/overseer/packets/HI-10/a1/protected.json)

- **TGT-04** Omnigent. Merge ca76a04cfc0955beb6e2d33f4fe684ffb78ffb83. [Result](../ledger/overseer/packets/TGT-04/a1/result.md) | [Independent review](../ledger/overseer/packets/TGT-04/a1/review.md) | [Verification](../ledger/overseer/packets/TGT-04/a1/integration.json) | [Protection](../ledger/overseer/packets/TGT-04/a1/protected.json)

- **TGT-06** Paperclip. Merge 17040fd2b3026ad9c70a0a90cecc025451829940. [Result](../ledger/overseer/packets/TGT-06/a1/result.md) | [Independent review](../ledger/overseer/packets/TGT-06/a1/review.md) | [Verification](../ledger/overseer/packets/TGT-06/a1/integration.json) | [Protection](../ledger/overseer/packets/TGT-06/a1/protected.json)

- **TGT-11** Kiro Crew. Merge bcbb398811078c40f9bf77a864da195c43edc4f1. [Result](../ledger/overseer/packets/TGT-11/a1/result.md) | [Independent review](../ledger/overseer/packets/TGT-11/a1/review.md) | [Verification](../ledger/overseer/packets/TGT-11/a1/integration.json) | [Protection](../ledger/overseer/packets/TGT-11/a1/protected.json)

- **TGT-10** OpenClaw. Merge a50b50e1f534cc123299519407eb4261f61b198c. [Result](../ledger/overseer/packets/TGT-10/a2/result.md) | [Independent review](../ledger/overseer/packets/TGT-10/a2/review.md) | [Verification](../ledger/overseer/packets/TGT-10/a2/integration.json) | [Protection](../ledger/overseer/packets/TGT-10/a2/protected.json)

- **TGT-12** Agent Zero. Merge e125ca47621c59dc4e200792225942cfd53dca17. [Result](../ledger/overseer/packets/TGT-12/a1/result.md) | [Independent review](../ledger/overseer/packets/TGT-12/a1/review.md) | [Verification](../ledger/overseer/packets/TGT-12/a1/integration.json) | [Protection](../ledger/overseer/packets/TGT-12/a1/protected.json)

- **TGT-13** Microsoft Agent Framework. Merge a0e374b828e0b01d400ef981955aa730e77999a9. [Result](../ledger/overseer/packets/TGT-13/a1/result.md) | [Independent review](../ledger/overseer/packets/TGT-13/a1/review.md) | [Verification](../ledger/overseer/packets/TGT-13/a1/integration.json) | [Protection](../ledger/overseer/packets/TGT-13/a1/protected.json)

- **TGT-14** LangGraph. Merge db5589a49d3fde4f1ae7c058e3cdba87e284388b. [Result](../ledger/overseer/packets/TGT-14/a1/result.md) | [Independent review](../ledger/overseer/packets/TGT-14/a1/review.md) | [Verification](../ledger/overseer/packets/TGT-14/a1/integration.json) | [Protection](../ledger/overseer/packets/TGT-14/a1/protected.json)

- **TGT-15** Letta. Merge 25ea6acd82195d3d0846d36c934b1b084a24d5de. [Result](../ledger/overseer/packets/TGT-15/a1/result.md) | [Independent review](../ledger/overseer/packets/TGT-15/a1/review.md) | [Verification](../ledger/overseer/packets/TGT-15/a1/integration.json) | [Protection](../ledger/overseer/packets/TGT-15/a1/protected.json)

- **TGT-16** Letta Code. Merge 1bcb70cd2ff6cda78d5a2c007e481b93c7529868. [Result](../ledger/overseer/packets/TGT-16/a1/result.md) | [Independent review](../ledger/overseer/packets/TGT-16/a1/review.md) | [Verification](../ledger/overseer/packets/TGT-16/a1/integration.json) | [Protection](../ledger/overseer/packets/TGT-16/a1/protected.json)

- **TGT-18** Google ADK. Merge 9c8e13bd82c021c7e43c247778f83f806feb65d1. [Result](../ledger/overseer/packets/TGT-18/a1/result.md) | [Independent review](../ledger/overseer/packets/TGT-18/a1/review.md) | [Verification](../ledger/overseer/packets/TGT-18/a1/integration.json) | [Protection](../ledger/overseer/packets/TGT-18/a1/protected.json)

- **TGT-19** OpenAI Agents SDK. Merge 1ee2b26a12a3269adcc55d6113158fac03eea1a6. [Result](../ledger/overseer/packets/TGT-19/a1/result.md) | [Independent review](../ledger/overseer/packets/TGT-19/a1/review.md) | [Verification](../ledger/overseer/packets/TGT-19/a1/integration.json) | [Protection](../ledger/overseer/packets/TGT-19/a1/protected.json)

- **TGT-20** CrewAI. Merge 864b3742aa1c635bbc9990caff38249762e432e3. [Result](../ledger/overseer/packets/TGT-20/a1/result.md) | [Independent review](../ledger/overseer/packets/TGT-20/a1/review.md) | [Verification](../ledger/overseer/packets/TGT-20/a1/integration.json) | [Protection](../ledger/overseer/packets/TGT-20/a1/protected.json)

- **TGT-23** Temporal Agent Kit. Merge f3b5566538046212b320bf498c971c70e53e78ce. [Result](../ledger/overseer/packets/TGT-23/a1/result.md) | [Independent review](../ledger/overseer/packets/TGT-23/a1/review.md) | [Verification](../ledger/overseer/packets/TGT-23/a1/integration.json) | [Protection](../ledger/overseer/packets/TGT-23/a1/protected.json)

- **TGT-24** Gas Town. Merge 6df8d22b62f94faf818c3c1c7d49dd39f2ada93e. [Result](../ledger/overseer/packets/TGT-24/a1/result.md) | [Independent review](../ledger/overseer/packets/TGT-24/a1/review.md) | [Verification](../ledger/overseer/packets/TGT-24/a1/integration.json) | [Protection](../ledger/overseer/packets/TGT-24/a1/protected.json)

### Preflight

- [A-01](../ledger/overseer/packets/A-01/a1/static-closure.json) 41 declared direct names, 125 names in the marker union. Thirteen critical scanner matches in that union can overlap. Python 3.12 or newer is required. The admitted Windows runtime and restricted DBOS environment do not establish a compatible Raven closure.
- [A-02](../ledger/overseer/packets/A-02/a1/windows-advisories.json) 17 lockfiles across ten targets have cross-spawn 7.0.6. The Ruflo snapshot has 7.1.2. No tracked JS lock in the continuation worktree. Never modify acquisition stores or incumbent dependencies.
- [HI-00](../ledger/overseer/packets/HI-00/a1/current-owners.json) All 22 original inputs matched. Three file hashes differ in the continuation checkout. All 24 target references map to incumbent symbols or the existing Ruflo metadata. VANTA binding remains unresolved.
- [S0-04](../ledger/overseer/packets/S0-04/a1/engine-gates.json) All 14 local synthetic transport checks succeeded. No tested real-engine lease or independent hidden suite acceptance. The presence of the Docker client is insufficient.
- [HI-09](../ledger/overseer/packets/HI-09/a1/challengers.json) All 24 source receipt pins matched. The 23 object stores are isolated. Ruflo is already installed. Agent Zero and Hermes Agent have unresolved upstream licence labels. The matrix is static evidence. No pilot was admitted or executed.

### Raven

Of 241 scanner matches, 102 came from direct dependencies and 64 from the transitive dependency union. Another 69 corresponded to other locked Python packages and six fell outside that lock. The 13 critical matches in the core union include aliases. This is a conservative union across markers and platform variants. It does not establish runtime reachability. No candidate code or lifecycle hook ran.

### Windows dependency evidence

The [batch-file advisory](https://github.com/moxystudio/node-cross-spawn/security/advisories/GHSA-ghv9-86vm-4v8m) and the [argument advisory](https://github.com/moxystudio/node-cross-spawn/security/advisories/GHSA-m6qr-m48x-3xhh) were followed by the [command-name advisory](https://github.com/moxystudio/node-cross-spawn/security/advisories/GHSA-w3gc-668g-rf8f). The combined minimum fixes are 6.0.8 on 6.x and 7.1.1 on 7.x. Verify compatibility at admission. Evidence is limited to the 773 supplied manifest snapshots. The following exact files pin 7.0.6.

| Candidate | Lockfile | Immediate parent packages |
|---|---|---|
| Raven | ui-tui/package-lock.json | eslint |
| Raven | ui-web/package-lock.json | eslint |
| Omnigent | pnpm-lock.yaml | @earendil-works/pi-coding-agent@1.3.0(@aws-sdk/credential-provider-node@3.972.84)(@modelcontextprotocol/sdk@1.32.1(supports-color@10.2.2)(zod@4.6.7))(@smithy/signature-v4@5.7.4)(supports-color@10.2.2)(ws@8.22.0)(zod@4.6.7), @earendil-works/pi-mcp@1.3.0, @malept/cross-spawn-promise@2.0.0, @modelcontextprotocol/sdk@1.32.1(supports-color@10.2.2)(zod@3.25.76), @modelcontextprotocol/sdk@1.32.1(supports-color@10.2.2)(zod@4.6.7), builder-util@26.15.3(supports-color@10.2.2), execa@5.1.1, execa@9.6.1 |
| Omnigent | .github/actions/setup-harness-cli/locks/pi/package-lock.json | @earendil-works/pi-coding-agent, @earendil-works/pi-mcp |
| Paperclip | pnpm-lock.yaml | @modelcontextprotocol/sdk@1.31.0(zod@4.6.7), cross-env@10.1.0, execa@5.1.1 |
| Paperclip | packages/paperclip-runner/scripts/pi-distribution/package-lock.json | @earendil-works/pi-coding-agent, @earendil-works/pi-coding-agent/node_modules/@earendil-works/pi-mcp |
| DeerFlow | frontend/pnpm-lock.yaml | eslint@9.39.2(jiti@2.6.1), execa@8.0.1, execa@9.6.1 |
| Gas City | contrib/mayor-chat/package-lock.json | @modelcontextprotocol/sdk |
| Gas City | contrib/openclaw-bridge/package-lock.json | openclaw, openclaw/node_modules/@modelcontextprotocol/sdk |
| Gas City | internal/api/dashboardspa/web/package-lock.json | @hey-api/shared, eslint |
| OpenClaw | .github/release/vercel-cli/package-lock.json | @vercel/backends/node_modules/execa, execa |
| Kiro Crew | site/package-lock.json | eslint |
| Kiro Crew | test/real_adapters/package-lock.json | @agentclientprotocol/codex-acp, @earendil-works/pi-coding-agent, @earendil-works/pi-mcp, @modelcontextprotocol/client, @modelcontextprotocol/sdk, @strands-agents/cli, pi-acp |
| Kiro Crew | website/electron/package-lock.json | @malept/cross-spawn-promise, builder-util |
| Letta Code | bun.lock | . (workspace root), @modelcontextprotocol/client, @modelcontextprotocol/sdk |
| OpenHands | package-lock.json | @malept/cross-spawn-promise, builder-util, cross-env, eslint, execa |
| Gas Town | gt-model-eval/package-lock.json | @modelcontextprotocol/sdk, @posthog/core, execa, foreground-child |

## Target register

The recorded dispositions below describe the earlier candidate assessments. The [release](../ledger/overseer/owner-release-20261213.json) reopened development on all unfinished targets. The [integration report](../reports/HARNESS_INTEGRATION_RESULTS.md) lists the next checks for each lane.

All 24 pins match their acquisition receipts. All 23 stored Git revisions resolve. Ruflo is an existing installation. Labels are licence leads only. The [owner spans](../ledger/overseer/packets/HI-00/a1/current-owners.json) and [per-target gate evidence](../ledger/overseer/packets/HI-09/a1/challengers.json) retain source paths, full pins, ownership, admissions, rollback and test limits. No new adapter, runtime invocation or fallback test was accepted.

| Target | Pin | Lane | Licence lead | Disposition | Reason |
|---|---|---|---|---|---|
| [Raven](../../acquisition/reports/01.md) | 40e6276f587d | HI-06 | Apache-2.0 | BLOCKED | HI-06 bounded planning requires a distinct gap after HI-02. No admitted Python 3.12 wheel set. |
| [Ruflo](../../acquisition/reports/02.md) | c509778f9c44 | HI-03 | MIT | BLOCKED | HI-03 exhausted containment checks. No retry or live memory access. |
| [Aden Hive](../../acquisition/reports/03.md) | 5ce5c5c218c9 | HI-06 | Apache-2.0 | BLOCKED | HI-06 awaits bounded planning comparison. Keep existing Store and DBOS job control. |
| [Omnigent](../../acquisition/reports/04.md) | 19841e211897 | HI-01 | Apache-2.0 | BLOCKED | HI-01 requires the runner comparison and normalized cancellation. Keep the direct path. |
| [LongHorizon-Harness](../../acquisition/reports/05.md) | fb7e1b677d85 | HI-02 | MIT | BLOCKED | HI-02 checkpoint comparison needs S0-04. DBOS retains durable state. |
| [Paperclip](../../acquisition/reports/06.md) | 89c6e38ad182 | HI-07 | MIT | DEFERRED | HI-07 needs missing read-only UI evidence before considering a second service. |
| [DeerFlow](../../acquisition/reports/07.md) | 58fc5bd5b8e6 | HI-05 | MIT | BLOCKED | HI-05 needs isolated research artifacts and S0-04. |
| [Hermes Agent](../../acquisition/reports/08.md) | 0d1146454c1f | HI-05 | NOASSERTION | BLOCKED | HI-05 needs terms resolution, S0-04 and a distinct capability. |
| [Gas City](../../acquisition/reports/09.md) | bdce367a8a79 | HI-04 | MIT | BLOCKED | HI-04 needs S0-04 and independent review in disposable worktrees. |
| [OpenClaw](../../acquisition/reports/10.md) | 0f68edcaed4a | HI-09 | MIT | DEFERRED | No demonstrated channel gap in the existing gateway. Keep external connectors disabled. |
| [Kiro Crew](../../acquisition/reports/11.md) | 744a5d68bf75 | HI-09 | Apache-2.0 | DEFERRED | Compare only if the existing DBOS resume path lacks a measured workspace feature. No second ACP bridge. |
| [Agent Zero](../../acquisition/reports/12.md) | 2b0b3a416d80 | HI-09 | NOASSERTION | DEFERRED | Unresolved licence and no admitted browser or shell containment. No arbitrary terminal. |
| [Microsoft Agent Framework](../../acquisition/reports/13.md) | 5aac71c017b4 | HI-09 | MIT | DEFERRED | No missing typed handoff demonstrated beyond the work-order contract. |
| [LangGraph](../../acquisition/reports/14.md) | 288f4046d72b | HI-09 | MIT | DEFERRED | Existing DBOS owns restart and cancellation. Require a demonstrated inner graph gap. |
| [Letta](../../acquisition/reports/15.md) | 1131535716e8 | HI-09 | Apache-2.0 | DEFERRED | Ruflo owns retrieval. No unserved memory requirement or authority for a second store. |
| [Letta Code](../../acquisition/reports/16.md) | 17026e2fb2f4 | HI-09 | Apache-2.0 | DEFERRED | Preserve incumbent runner and retrieval. No distinct session gap shown. |
| [OpenHands](../../acquisition/reports/17.md) | 720355c9b4ba | HI-05 | MIT | BLOCKED | HI-05 needs an isolated repair artifact with verified sandbox ownership. |
| [Google ADK](../../acquisition/reports/18.md) | cac3311a4e3c | HI-09 | Apache-2.0 | DEFERRED | Existing contracts already cover task definitions. Require a distinct composition gap. |
| [OpenAI Agents SDK](../../acquisition/reports/19.md) | 3da5edaaaf56 | HI-09 | MIT | DEFERRED | Existing capability and dispatch contracts cover tool handoff. No cloud activation. |
| [CrewAI](../../acquisition/reports/20.md) | a9ede40f0bf3 | HI-09 | MIT | DEFERRED | W11 defines recipe acceptance. No verified additional role requirement. |
| [Google Harness²](../../acquisition/reports/21.md) | 686881751887 | HI-08 | Apache-2.0 | DEFERRED | HI-08 offline evaluation waits on W11 and W25. |
| [MetaHarness](../../acquisition/reports/22.md) | 5706d0c75743 | HI-08 | MIT | DEFERRED | HI-08 requires W11 and W25 before recipe generation. |
| [Temporal Agent Kit](../../acquisition/reports/23.md) | 51121b2f8559 | HI-09 | MIT | DEFERRED | Keep DBOS for recovery. No additional durable coordinator or measured callback gap. |
| [Gas Town](../../acquisition/reports/24.md) | 319d33a91b2d | HI-09 | MIT | ARCHIVE | Source order designates archive only. Gas City is the active comparison candidate. |

## Final disposition receipts

[Ownership map](../reports/HARNESS_OWNERSHIP_MAP.md) | [Integration results](../reports/HARNESS_INTEGRATION_RESULTS.md) | [Reviewed proposal](../reports/HARNESS_PLAN_DELTA.md)

The 14 records below cover dependency-ready decisions. A completed record establishes the decision only. The other ten targets are open for development using their existing source evidence. No acquired runtime was activated.

| Record | Build order | Candidate | Evidence |
|---|---|---|---|
| [TGT-04 Omnigent](targets/TGT-04.json) | S0-08/W07/W08 | BLOCKED | [Review](../ledger/overseer/packets/TGT-04/a1/review.md) ? [Checks](../ledger/overseer/packets/TGT-04/a1/integration.json) |
| [TGT-06 Paperclip](targets/TGT-06.json) | W06/W15 | DEFERRED | [Review](../ledger/overseer/packets/TGT-06/a1/review.md) ? [Checks](../ledger/overseer/packets/TGT-06/a1/integration.json) |
| [TGT-10 OpenClaw](targets/TGT-10.json) | W08/W15/W19 | DEFERRED | [Review](../ledger/overseer/packets/TGT-10/a2/review.md) ? [Checks](../ledger/overseer/packets/TGT-10/a2/integration.json) |
| [TGT-11 Kiro Crew](targets/TGT-11.json) | S0-08/W05 | DEFERRED | [Review](../ledger/overseer/packets/TGT-11/a1/review.md) ? [Checks](../ledger/overseer/packets/TGT-11/a1/integration.json) |
| [TGT-12 Agent Zero](targets/TGT-12.json) | W08/W09/W16/W17 | DEFERRED | [Review](../ledger/overseer/packets/TGT-12/a1/review.md) ? [Checks](../ledger/overseer/packets/TGT-12/a1/integration.json) |
| [TGT-13 Microsoft Agent Framework](targets/TGT-13.json) | W05/W08 | DEFERRED | [Review](../ledger/overseer/packets/TGT-13/a1/review.md) ? [Checks](../ledger/overseer/packets/TGT-13/a1/integration.json) |
| [TGT-14 LangGraph](targets/TGT-14.json) | S0-06/W05 | DEFERRED | [Review](../ledger/overseer/packets/TGT-14/a1/review.md) ? [Checks](../ledger/overseer/packets/TGT-14/a1/integration.json) |
| [TGT-15 Letta](targets/TGT-15.json) | W01/W11/W25 | DEFERRED | [Review](../ledger/overseer/packets/TGT-15/a1/review.md) ? [Checks](../ledger/overseer/packets/TGT-15/a1/integration.json) |
| [TGT-16 Letta Code](targets/TGT-16.json) | W08/W11/W22 | DEFERRED | [Review](../ledger/overseer/packets/TGT-16/a1/review.md) ? [Checks](../ledger/overseer/packets/TGT-16/a1/integration.json) |
| [TGT-18 Google ADK](targets/TGT-18.json) | W08/W11 | DEFERRED | [Review](../ledger/overseer/packets/TGT-18/a1/review.md) ? [Checks](../ledger/overseer/packets/TGT-18/a1/integration.json) |
| [TGT-19 OpenAI Agents SDK](targets/TGT-19.json) | W08/W11 | DEFERRED | [Review](../ledger/overseer/packets/TGT-19/a1/review.md) ? [Checks](../ledger/overseer/packets/TGT-19/a1/integration.json) |
| [TGT-20 CrewAI](targets/TGT-20.json) | W08/W11 | DEFERRED | [Review](../ledger/overseer/packets/TGT-20/a1/review.md) ? [Checks](../ledger/overseer/packets/TGT-20/a1/integration.json) |
| [TGT-23 Temporal Agent Kit](targets/TGT-23.json) | W05 | DEFERRED | [Review](../ledger/overseer/packets/TGT-23/a1/review.md) ? [Checks](../ledger/overseer/packets/TGT-23/a1/integration.json) |
| [TGT-24 Gas Town](targets/TGT-24.json) | W11/W22 | ARCHIVE | [Review](../ledger/overseer/packets/TGT-24/a1/review.md) ? [Checks](../ledger/overseer/packets/TGT-24/a1/integration.json) |

## Verification

The [protocol log](../ledger/overseer/packets/S0-04/a1/protocol.log) covers 14 successful synthetic tests. The real engine, held-out scoring, live CLI smoke, signing, VM rollback and physical boot remain gated. [Tool checks](../ledger/overseer/packets/BOOT/a2/checks.json) include expected refusals. [Negative controls](../ledger/overseer/packets/BOOT/a2/negatives.json) used synthetic temporary inputs. The runner was syntax-checked only. Unknown limits and measurements remain unknown.

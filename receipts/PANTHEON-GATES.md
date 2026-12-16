# Pantheon private gates | 16 December 2026

Base 9b1c4327d3 on hive/a2-integration. Changes are in the separate hive/pantheon-gates worktree. No merge, release, promotion or provider use. The historical queue is unchanged.

## G1 remains blocked

- [Verified model files](G1-assets.json) against their full hashes. Both matched. Nanbeige matched its upstream template. GPT-OSS differs in three parsed nodes, including the message loop. Its 12,109,565,632 bytes exceed this 8 GiB guest profile. The host sample showed 205 MiB free of 16,303 MiB VRAM. Existing workloads were left running.
- [gw5](G1-gw5.json) failed readiness at 20 seconds. [gw6](G1-gw6.json) used an 85-second readiness limit inside the existing VM ceiling. The isolated Fedora 44 guest had no NIC, host mounts or GPU. The checked HIVE DecisionGateway used a disposable single-route diagnostic policy with verified=false. It rejected an unallocated model, oversized input and STOP. This is a local development policy decision only. No standing W28 grant was issued.
- The direct response named local-second. Its LiteLLM header identified openai/a2-nanbeige and the authenticated server listed a2-nanbeige. Its token counter rose by two, matching two output tokens on 36 prompt tokens in 5,006 ms. The public question returned the exact digit. Missing and invalid keys returned 401. Both aliases reached the same backend. With it stopped, the proxy returned 500. The proxy log flagged a traceback during this run with deliberate failures. Raw logs stayed inside the guest.
- A fresh guest process reopened the exact saved answer. The [durable host receipt](G1-host.json) was created once, replayed identically and reopened by ID from another Windows process. The host stores the verification result. The disposable guest answer is not an editable Notes report.
- [Windows controller recovery](G1-recovery.json) used the original integration checkout. The controller rejected a mismatched DBOS application, recovered the original after publication and suppressed duplicate delivery. The older contract expected b262ce80 rather than the current 41b73338. Its failure remains recorded. A separate exact-version check rejected a torn projection, recovered a pre-publication interruption and verified the Orchard report. Stale work and cancellation were refused before the security group failed on four changed source files. The legacy probe passed on its matching December 13 checkout only. The old suites and their inputs remain unchanged.

The full gate still needs an admitted route through the host Notes workflow, a second independently eligible model with real failover and restoration, resolution of the inherited contract and corpus mismatches, the remaining host fault matrix, a disposable GPU lease and an authorized sleep test. No model substitutions or physical sleep were attempted.

## G2 remains blocked

Open [Pantheon](../Pantheon.cmd) here and choose Meeting prep. [Desktop guide](../docs/G2_COMPOSITION.md). The real Tk controls passed save, reopen, layout, undo and stop checks in disposable storage. Forge and City regressions passed. W28 Notes continues to use the original pinned integration controller and profile. [Five baseline jobs and four composition checks](G2-composition.json) passed. Chromium opened five offline sections without external requests. The synthetic Harbor draft uses fixed C1 and C3 selections and a correction overlay. An approved additional pair, actual source revision, clean install, integrated permissions, independent review and G1 remain open.

[Public evaluation](G2-evaluation.md) measured a deterministic baseline of 47/100. The W25 public rehearsal scored 4/10 versus 10/10. Neither is a sealed result. [Custodian requirements](../docs/G2_CUSTODIAN_BRIEF.md) cover independent ownership, offline environment and the 20-case minimum. Human ratings and the independent model evaluation remain pending. No private cases were accessed.

## Recheck the recorded trial

Run the pinned Windows Python from this checkout. Keep the original guest witness and archive at their reviewed locations. These commands do not start a VM.

~~~powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $py -IB ops/pantheon_gateway/review_job.py
& $py -IB ops/pantheon_gateway/host_job.py open HX-G1-CPU
& $py -IB -m unittest discover -s ops/pantheon_gateway
& $py -IB -m unittest discover -s scaffold/durable -p test_receipt_effect.py
~~~

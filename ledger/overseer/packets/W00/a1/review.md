REJECT
family=codex model=gpt-6 built_sha=f7cdb0214cd9efbfbfc8df5338b299e0a4e4eed5

C1. tools/check_live_baseline.py:65-92 authenticates the snapshot, protection files and checkout observations. However, line 80 accepts the inventory digest under any source key. Removing the HX-S0-01 entry from ledger/overseer/sources.json:21 and placing its digest under an unrelated key still satisfies the check. Verify the exact receipt path and digest together.

C2. reports/W00_BASELINE.md:26-39 matches the pinned evidence for 72 frozen files, T4, the bounded b3/b4 absence, GPU, RAM, listeners and tracked routes. VANTA, storage speed, service health and live feeds are explicitly unresolved or unmeasured.

C3. before.json:1-44 records three successful runs at this revision. Log hashes match and before-test.log records 12 rejected controls. The contract at tools/check_live_baseline.py:157-172 accepts a missing evidence link if one other link remains. Changing the integration state from dirty to clean also leaves it satisfied, contrary to reports/W00_BASELINE.md:3. Require the expected evidence paths and verify the reported branch and state. Add negative controls for these cases.

Isolation. The supplied diff is read-only in operation. However, tools/check_live_baseline.py:167-171 calls resolve().exists() on unchecked relative traversal or Windows UNC link targets. This can query paths outside the checkout. Validate links against the fixed local evidence map before filesystem access and enforce containment.

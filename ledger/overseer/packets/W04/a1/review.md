ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=ac59e93a6a5f014f48abd9b61daf2d3ace0c13b2

**C1 (denials, no leaks, routine work proceeds):** Met.
- `test_stage_receipt.py` covers real DrvFS file and ancestor symlinks, a Windows hardlink, a directory in place of the file, protected names, and egress and content attacks.
- Each denial asserts `write_once` was not called, and egress is tested with socket and Popen patched.
- `test_no_canary_disclosure` checks that a canary stays out of logs, exceptions and the file.
- The approved create and replay path passes (`before-test.log`).

**C2 (authority binding):** Met.
- The `PERMISSION_CHECK` goes to the hash-pinned real gateway (`stage_receipt.py:120-135`, `244-254`), and the answer's kind, input hash and policy version are verified.
- The `Grant` binds work_id, operation, destination, digest, expiry and revocation (`:101-117`, `195-209`).
- Expiry and revocation are re-checked at each submit, including during the check (`before-contract.log`).
- Emergency stop returns DENY from the real gateway (`before-baseline-permission.log`).
- `vault_ref` is only format-checked and never resolved.
- The code adds no policy service, store or shell.

**C3 (proof):** Met.
- Logs show create-only publication, six identical replays that leave the file unchanged, revocation denied, and conflict and prefix preservation.
- The incumbent `test_receipt_effect.py` and the concurrency run still pass. The diff leaves the original writer unchanged.

**Limitations (no objection):**
- A check-to-write race window remains (`:219-238`). The scope disclaims hostile concurrent changes.
- Only the workspace STOP flag is honored, not the ledger-level one.
- `before-prior-security.log` was out of my allowed reading, so I did not review it.
- The pass logs show names only, not assertion detail.
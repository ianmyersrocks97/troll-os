ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=87dea067ec63a215ddf7adf68ea923806f019feb

**Criterion 1 (pass).** `media_primitives.py:193-205` converts with `(s-128)*256`. Trim slices `[start,end)`. Normalize is `(|s|·P + peak//2)//peak`, signed. I checked this against exact half-up rounding for odd and even peaks and found no mismatch. The sample hashes, durations and RMS in the report match my hand calculations. `test_media_primitives.py:439-480` decodes with `wave` and uses a Fraction oracle for the tone. Tone input and output differ in length and level, so the result is not a fixed answer. The scope limits are stated at report lines 27-31.

**Criterion 2 (pass).** `_permit` runs for every submit and replay (`:265`, `:426-435`). `check()` covers expiry, revocation, STOP, policy, workspace and scope identity (`:255-258`). The destination must be `directory/result` (`:241-242`). A sentinel file at the destination is denied (`:655-659`). Fallback to `bind_files` is exercised (`:483-498`). No effects occur, and the scope is empty after each run (`:436`). `before-workflow.log` shows 10 replays, 10 revocations and 0 published.

**Criterion 3 (pass).** `_decode:181-190` compares the header exactly and checks the length, pad byte, rate range and frame cap. Truncation that leaves the frame count looking right is rejected (`:537-556`). `_request:154-173` rejects bool, float, nonfinite and out-of-range values, extra keys and `end` past the end of the source. Silence, the -32768 sample, half-step ties and the 32746-frame maximum are tested. `_verify` independently rejects forged output (`:500-513`).

**Regressions.** `before.json` shows exit 0 for every control, including file, stage and data families.

**Objections (nits).** A request with `end` beyond the actual frame count reaches the gateway ALLOW before the denial. No effect results. Supplied `before-*` logs read: test, contract, security and workflow only.

**Isolation.** Read-only; no shell, Git or execution.
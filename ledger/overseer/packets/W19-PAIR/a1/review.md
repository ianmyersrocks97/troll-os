ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=720153d0f62b61dfe2731af9d84653423fba64cd

- **C1 (pairing, TLS):** Met. `paired_trial.py:120-145` and `:274-287` use a fresh CA, TLSv1.3, mutual auth, an SNI/DNS check, both pins and a role advertisement checked by the driver. The checksum is independently re-run by W08 (`:376-387`, `:489`). Network is blocked only by an audit hook (`test_paired_trial.py:670`), which is not an OS-level block.
- **C2 (lease, denials, teardown):** Met. `before-contract.log` and `before-security.log` show every listed fault passing. Late-answer rejection after re-pair is covered at `test_paired_trial.py:792-811`. Teardown is bounded by 24s and 68s timers plus the Job (`paired_trial.py:271`, `:311-326`). Stderr must be empty and `key-*` files must be gone.
- **C3 (measurement):** Met. Direct and copy arms assert equal outcomes and work bytes (`test_paired_trial.py:777`). The count line reconciles: 12 attempts, 8 receipts, 19200 input bytes. The report states its limits honestly.

**Objections:**
- The report table (setup, first, and warm ms; copied 17,643) matches none of the supplied logs. The logs give 17,639 and 17,637 copied bytes, and the timings differ.
- Worker-side replay and grant checks (`:246-248`) are never exercised, because the driver blocks first.
- `LAUNCHER` is a self-computed hash, not a pin (`paired_trial.py:331`).
- The reviewed preflights `before-fallback`, `no_duplicate_receipts`, `authority` and `prior-security` used bare `python`, so the interpreter identity is unconfirmed.

**Not viewed:** `before-no_duplicate_receipts.log`, `before-authority.log`, `before-prior-security.log`, `processes.py`, `continuation.py` and `resource_window.py`. The Job kill-on-close and the lease semantics are therefore taken from the logs and the report only.
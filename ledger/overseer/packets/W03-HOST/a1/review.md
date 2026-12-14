ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=ed904aa8847343afa566aaeaff27e37cbb95a2c7

Line numbers are new-file lines: H = extract_host.py, T = test_extract_host.py.

**C1 (isolation) – met.** `_restrict` H:37 handles all 16 Landlock rights (0xffff) with no grants, and requires ABI 7 and no-new-privs. `_prepare` H:63-86 checks UID, argv, an exact env, one thread and only FIFO fds 0-2. It then requires EACCES on the target sentinel, scorer, adapter and a write-open of the write sentinel. The host sends the document only after the "restricted" line (H:173). `T:157` runs this in the real distro with a deliberately inheritable pipe and an env marker. Only the document bytes are sent, and the scorer and adapter hashes are unchanged afterwards. Key, target and verdict never leave the host.

**C2 (scoring and replay) – met.**
- The adapter is pinned and loaded by hash (H:~139).
- The real scorer rejects a plausible wrong answer at another valid quote with "fact/span mismatch" (T:91).
- Malformed output is tested, though only via an injected completion.
- Replay (H:236) rejects tampered completion, job, target and key (T:112).
- `no_duplicate_effects` shows 12 valid replays, 12 refused replays and 0 producer reissues. Only three files were added.

**C3 (limits and cleanup) – met.**
- The 4 s deadline, 20 ms polling, cancel/STOP checks and byte caps are in `_exchange` (H:165) and `_produce` (H:193).
- Timeout and cancel kill the stopped child (T:242).
- Tests assert reaped children, closed pipes, unchanged fd set and removed scratch.
- Proof limits are documented.
- The fallback and prior verifier runs exit 0.

**Objections (non-blocking):**
- Denials are self-reported by the child, with no negative control showing the sentinel is readable without Landlock.
- The write probe targets a sentinel, not the verifier files.
- Missing-restriction failures are mock-only.
- Network and signals are not confined (disclosed).
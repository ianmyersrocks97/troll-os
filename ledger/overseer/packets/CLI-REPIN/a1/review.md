ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=8ea3693f50b46dc09de463c026451815303c66d1

**Criterion 1 (binaries match official metadata): met.**
- The signed manifest gives version 2.1.346 and win32-x64 checksum 04bb5343…655a with size 309195424 (manifest.json:2,37-41). That matches official-verification.json:10,12 and before-test.log:2.
- Codex 0.177.4, size 389464880 and digest a7e94506…03b come from the GitHub release asset (official-verification.json:16-26, verify.py:27-39). The installed file hashes match both.
- before-security.log:1 shows VALIDSIG from signer 31DDDE24…CACE. The check is in verify.py:56-62.
- I recognise that fingerprint as Anthropic's published signing key, but I could not confirm that offline.

**Criterion 2 (exactly two pins, rest intact): met.**
- builder.diff:10 and :18 change only the two sha256 lines. The claude and codex old values match official-verification.json:8,19.
- before-contract.log:3 reports only the two scalars differ from base c49e476. verify.py:42-49 does this by string replacement against `git show` of base. Executor settings, grants and gates are untouched.

**Criterion 3 (offline rejection): met, with a limit.**
- verify.py:60-61 rejects an altered manifest with BADSIG. Lines 63-69 reject a changed digest and a mismatched binary hash (before-security.log:2-3).
- "Modified executable" is simulated by hash-string mismatch, not by a mutated file. That is acceptable offline.
- No live lane runs. All three runs exit 0 against this revision (before.json:9-11,23-25,37-39).

**Findings**
- signature.log:1-11 is a failed capture: invalid keyring path, NO_PUBKEY, "Can't check signature". It contradicts official-verification.json:39 (`signature_exit: 0`) and its recorded command.
- The passing evidence of record is before-security.log, produced by verify.py. Treat signature.log as a stale failed attempt, and have the coordinator relabel or replace it so it doesn't read as the proof.
- release.gpg isn't in the pinned metadata hashes (official-verification.json:43-49). Trust rests on the VALIDSIG fingerprint, which a forged key can't reproduce.

**Isolation and security**
- verify.py is read-only and offline. Its only subprocesses are `git show` and `gpgv` (absolute Git path). It runs under `-IB`.
- It writes nothing and has no network access.
- The diff touches nothing outside lanes.yaml, so only the authorized pins change.

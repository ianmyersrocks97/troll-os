ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=9e1e9e1e5e5f0cc385c656fcb28ced20c82e3369

**Criterion 1: met.**
- s9-comparison-pins.json:11-48 binds the Debian and bootc versions, URLs, digests and amd64. review-input.log:626-655 repeats them.
- The bundle is a 40960-byte USTAR archive with pinned archive and member hashes (log:136-141). Contract and test both reproduce it (before-contract.log:4).
- Windows and the non-root hexgenie distro (uid 1000) give the same six observations (before-test.log:5-7).
- The Debian source and package hashes are recorded only, not retrieved or signature-verified. The report says so (log:637-642) and marks the signature `PRESENT_NOT_VERIFIED`.

**Criterion 2: met.**
- Controls run on the real path: wrong count (39), wrong ID pair, DELETE, damaged database or checker, sidecars, CRLF, archive substitution, mismatched trial, stale trial, duplicate result and self-declared claims (log:403-448, 466-499; before-contract.log, before-security.log).
- The SQL control matches the pinned checker and database (before-sql-control.log).
- The guest driver blocks sockets, subprocess and writes through an audit hook (log:35-44). Guest identity comes from the host controller, not from the guest.
- Hardware, signing, update and rollback stay unmeasured. There is no selection or promotion.

**Criterion 3: met.**
- The two-arm protocol covers gates, recovery, stop, bounds and cleanup (log:657-699).
- The fallback replays the public owner directly on Windows, and scaffold/durable passes (before-fallback.log:21).
- Linux metadata probing ran nothing and did not boot (before-linux-metadata.log).

**Objections (non-blocking):**
- The guest `recheck` CLI entry (driver log:95-100) is never exercised. The controller calls `run()` directly.
- A guest without a trusted supervisor is unsandboxed. The report admits this (log:620-621).

**Isolation:** read-only access to the permitted files only.
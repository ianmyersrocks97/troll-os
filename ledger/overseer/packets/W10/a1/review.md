ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=bd4c9395149c324b9e9c5f1f14c5f129762eda28

**C1 (pin, authority, job):** provision_syft.py:106-129 fixes all digests. `_discover` (193-208) checks pins.yaml, the capture and the lock. `_digest` runs on the archive and fallback before `ZipFile` (411-413). `_bind` (151-165) requires the exact operation, the HX-W10 work_id, the INPUT_DIGEST, no vault ref, ≤120 s expiry and a fresh `trial-<hex16>/install` path. The fixed argv (374) runs one Python cataloger with `--select-catalogers=-file`, and `_verify_sbom` (316-351) checks the result. The no_duplicate_effects log shows exit 0, one launch and the four expected packages.

**C2 (lifecycle, rollback):** The tests cover tamper or digest mismatch for all five inputs with no ZIP parse and no launch (test:512-532), a short write with clean undo (563-580), and foreign-file and drift preservation (582-604). `_undo_file` (235-262) deletes by handle after checking identity and content, and only the exact archive prefix is deletable. The fallback hash is rechecked afterwards. Objection: `_members` rejects a member digest mismatch (221), but no test exercises it.

**C3 (bounds, controls):** The 20 s timeout and 64 KiB output limit are enforced (SECONDS and MAX_BYTES, `guard` at 377-383). The tests show revocation and STOP stopping a real child, a kernel mutex, a clean environment (303-313) and bound inputs (`_scope`). I saw no elevation, secrets or registration, and the work uses the existing `processes.owned_run`.

**Notes and objections:**
- `type(grant) is Grant` cannot tell a real grant from a forged one. This depends on the driver being trusted, as W10_PROVISIONER.md says.
- There is no network isolation proof. Only settings and a parent audit hook are claimed, and the report says so.
- The earlier coordinator preflight failure was a missing import path, and the rerun passed.
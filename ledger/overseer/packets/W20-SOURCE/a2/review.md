REJECT
family=claude model=claude-sonnet-5-5 built_sha=4baf5e97a781f26a3df7200366fbef8ca377cf62

**C1: pass.** `check_source_identity.py:173-195` compares all 59 files to the manifest and W20 pins. `:198-205` checks the CRLF-to-LF blobs, and the report's byte deltas match W20. `:233-244` keeps the gate-only variant separate, with `applied` false.

**C2: pass.** `:247-308` binds images, inventories and gates by filename and path, with no positional use. The A1 `files[5:8]` weakness is gone. The decision block is all false, and the AGPL, missing-licence, counsel and 53-finding counts are explicit. The scan report is never opened.

**C3: fail.**
- A1's circularity is fixed for `historical`, `subjects`, `verify_subject` and `comparison`. The direct tests (`test_source_identity.py:543-722`) replay the real reads and fail if `verify_contract` is reached.
- `reviewed()` (`check_source_identity.py:208-230`) has no direct control. Nothing tests the review header or `built_sha`, the integration id, commit or revision, a non-zero exit, a missing check, or the entry-set mismatch. Only `verify_blob` is exercised.
- The 20 omissions skip named guards that do have tests: `S0-09 receipt`, `evidence paths`, `evidence pin`, `gate names`, `binding names`, `manifest names`, `historical names`, `historical entry` and `image fields`. They are also not shown to be caught.
- `historical manifest` (`:184`) appears unreachable in the test.

**Objections:** the `reviewed()` gap, and the incomplete omission set.

**Unviewed:** `before-determinism.log`, the historical files, and `integration.json`/`review.md` for the two lanes.
ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=eb8110db8c52ddb191fa6c65c9fc193592496089

Reviewed from the packet only. File:line refs are into change.diff.

**C1: A2UI layout.**
- Pass. `validate` (genie_surface hunk, diff 1057-1072) takes bytes up to 4096, rejects duplicate keys, then compares canonical bytes to a regenerated stream. That rejects unknown components, events, URLs and markup.
**C2: Same W28 profile, no dispatch.**
- Pass. `snapshot` only calls `status` and `open`, and `viewer=True` denies spawns (diff 413) and profile creation (diff 401, 418).
**C3: Keyboard, accessibility, fallback.**
- Pass.
- Keyboard: 12 frames each at 80x24 (max 78x21) and 62x20 (max 60x18) (`before-keyboard.json`).
- Fallback: `fallback` passes, including an invalid layout that is not overwritten (diff 1489-1491). The legacy groups all exit 0 (`before-legacy.json`).
**C4: D1 scope.**
- Pass.
- Fresh `local` profile with the scope bound into the intent hash (`_binding`, diff 103-125).
- Both recipes accepted in Markdown and HTML (`local-fixed-verified.json`).
- Legacy `desk` jobs still reopen (`old-brief.log`). Reopen runs only for an ACCEPTED, committed job whose spec exactly equals the pinned `ORIGINAL_*` or `D1_*` binding in its own profile, with inputs re-hashed (`healthy`, diff 233-244).
**Stale control and consent.**
- `finish_stop` retries only the checkpoint, up to 6 times, and re-checks job, spec, payloads, DB identity and revision.
- `controls-fixed.log` shows CANCELLED and WITHDRAWN with no redispatch and open refused.
**Browser security.**
- Pass. Loopback only, with exact Host, Origin and Fetch-Metadata checks and a terminal-approved pairing.
**Residual gaps (non-blocking):**
- Pairing can be requested by any local process, so it relies on the trusted-account assumption and the human `yes`.
- A browser can lag in noticing revocation by up to 6 s plus the 12 s fetch timeout.
- No physical hardware, power-loss or release clearance.
No blocking defect found.

[Full verbatim review including all caveats](review-full.md)

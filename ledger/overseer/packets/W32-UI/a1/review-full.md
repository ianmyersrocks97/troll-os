ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=eb8110db8c52ddb191fa6c65c9fc193592496089

Reviewed from the packet only. File:line refs are into change.diff.

**C1: A2UI layout.**
- Pass. `validate` (genie_surface hunk, diff 1057-1072) takes bytes up to 4096, rejects duplicate keys, then compares canonical bytes to a regenerated stream. That rejects unknown components, events, URLs and markup.
- The default order is the keyboard default, and `install` is create-only.
- Evidence: the contract test refuses 22 invalid payloads (`builder-contract-2.log:1`). `before-schema.json` has six publisher-schema negatives. `no_duplicate_effects` shows the layout bytes and mtime unchanged across launches (diff 1509-1512).
- Residual: `before-schema.json` reports "events": 2, but the catalog defines 4 leaf events. Cosmetic.

**C2: Same W28 profile, no dispatch.**
- Pass. `snapshot` only calls `status` and `open`, and `viewer=True` denies spawns (diff 413) and profile creation (diff 401, 418).
- Evidence: `no_duplicate_effects` finds `status` unchanged and DBOS size 0 (diff 1524-1527). `no_duplicate_receipts` finds the receipt identity unchanged and one receipt (diff 1545-1546).
- Revoked, drifted and unavailable states clear the preview (diff 1475-1479). The browser's offline view had no old data (`web-final.json`).

**C3: Keyboard, accessibility, fallback.**
- Pass.
- Keyboard: 12 frames each at 80x24 (max 78x21) and 62x20 (max 60x18) (`before-keyboard.json`).
- Contrast and motion: minimum tested contrast 5.86, and a `prefers-reduced-motion` rule is present.
- Roles: live region, headings and nav are present (`web-initial.json`).
- Fallback: `fallback` passes, including an invalid layout that is not overwritten (diff 1489-1491). The legacy groups all exit 0 (`before-legacy.json`).
- Gap: the measured focus indicator was `none` because focus came from script, not keyboard (`web-final.json`, steps desktop, width 320 and width 375). So `:focus-visible` is only checked as a CSS token (diff 1429-1430). No assistive-technology or physical-phone test.

**C4: D1 scope.**
- Pass.
- Fresh `local` profile with the scope bound into the intent hash (`_binding`, diff 103-125).
- Fault injection is denied outside `trial-` profiles (`genie_workflow.py:324`, `genie.py:426` and `:434`).
- Both recipes accepted in Markdown and HTML (`local-fixed-verified.json`).
- Legacy `desk` jobs still reopen (`old-brief.log`). Reopen runs only for an ACCEPTED, committed job whose spec exactly equals the pinned `ORIGINAL_*` or `D1_*` binding in its own profile, with inputs re-hashed (`healthy`, diff 233-244).
- New work still requires the exact current spec (`submit`, diff 165).

**Stale control and consent.**
- `finish_stop` retries only the checkpoint, up to 6 times, and re-checks job, spec, payloads, DB identity and revision.
- `controls-fixed.log` shows CANCELLED and WITHDRAWN with no redispatch and open refused.
- Cancel and withdraw on the desk need a typed confirmation (`genie.py` diff 468-473).

**Browser security.**
- Pass. Loopback only, with exact Host, Origin and Fetch-Metadata checks and a terminal-approved pairing.
- The bearer is a 30-minute in-memory token, compared with `compare_digest`.
- The CSP is hash-pinned, there is no `innerHTML`, and the preview is built from DOM text nodes.
- The 403 cases in `security` pass.

**Residual gaps (non-blocking):**
- Pairing can be requested by any local process, so it relies on the trusted-account assumption and the human `yes`.
- A browser can lag in noticing revocation by up to 6 s plus the 12 s fetch timeout.
- No physical hardware, power-loss or release clearance.

No blocking defect found.

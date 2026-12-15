ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=36cebf5258a8b4d25a45f6903dd3375e4c8904db

I reviewed the diff and logs only. I executed nothing, and I did not read the s9 or W15-FOCUS files or the builder logs.

**C1 (keyboard first-use):** `test_workspace_journey.py:346-460` drives real Tab, Shift+Tab, Enter and PageUp/PageDown keys at 80x24 and 62x20. Each step checks all 15 full labels, one `>` marker, wrap in both directions (`:392-400`), and resize during the held job (`:523`). `before-test.log` shows clipped `{}` and focus 15/15 at both sizes. The first-use guide is `reports/W15.md:21-29`, and its limits are at `:79-83`.

**C2 (presentation changes, ZIP, Glass):** job, binding and permissions are held fixed across label and contrast changes (`:402-423`). Contrast is measured from rendered colors, with ratios of at least 4.5 and higher under High (`:324-342`; 12 samples, minimum 10.52). The five-file ZIP is compared byte for byte against the W11 fixture (`:259-263`). Glass is reconciled against pinned hashes with 6 mutations, all refused (`:610-686`). Measured and static accounting are separated (`:305-321`).

**C3 (lost evidence, cancel, replay):**
- Cancel holds through `g` and `b` presentation changes (`:536-540`).
- A substituted same-size ZIP and a removed usage ledger are both denied (`:561-600`).
- Replay adds no events, rows or receipts. Only `desk-prints.at` advances on a late Do (`:562-584`).
- The direct fallback ran with 0 replay steps and 0 receipts.
- The 55-second and 70-second deadlines are kept, and profiles are cleaned up.

**Objections (non-blocking):** timings differ between runs. Contrast is sampled at only three glyphs per size. The Glass chunks (`:610-686`) are coordinator observations that can't be re-measured here.
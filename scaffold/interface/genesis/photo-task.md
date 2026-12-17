# Stage 1B: a photo task (items 7–11)

Status words: PASS | FAIL | BLOCKED | NOT_RUN. Evidence levels: proposed, connected, demonstrated, repeatably verified. "Repeatably verified" means an automated test in `photo-task.test.mjs` (pure, Node) or `photo-task.browser.test.mjs` (real Chrome, network blocked) passes on every run. Raw counts are in `D:/hive-work/genesis-checks-1217/reviews/stage1b-builder-notes.md`.

## Items and gate

| # | Item | Status | Evidence | Proof |
|---|---|---|---|---|
| 7 | Task record and event log (M06) | PASS | repeatably verified | `task-record.mjs`; pure tests for record parts, corrections, versions, damaged records and the event cap; export as JSON lines from Local control |
| 8 | Four modes on one task; switching halfway keeps the work | PASS | repeatably verified | Pure "mode switching keeps work"; browser "four modes" test does 40 rapid switches and checks the params, outputs and prediction are unchanged |
| 9 | Resize and export, working copy, original untouched, before/after under a rubbing finger, touch and typed paths | PASS (PC Chrome) | repeatably verified | Exact output sizes on real bytes; original SHA-256 unchanged; rub by pointer, by keys (arrows + Space), by switch (stripe) and with a Show original button |
| 10 | Make it a tool: named, editable inputs, optional cover, preview of effects, run on one photo or a folder, pause, resume after a restart with no duplicate exports | PASS (PC Chrome) | repeatably verified | Browser batch gate: 6 files, pause, close the page mid-photo, reopen, Resume, 6 unique exports, 6 unique events and a ZIP with 6 unique names |
| 11 | Local control: device, model, sensor and files; revoke; restore a version | PASS | repeatably verified | Browser Local control test: statements shown, all 20 versions listed, Restore version 1 gives 800 px, Remove stored photos, Delete task, Hold tilt off writes `tilt:false`; B2 test inspects IndexedDB after Remove stored photos |
| Gate | Interrupted batch resumes without duplicate exports | PASS | repeatably verified | Pure batch restart gate (pause, failed commit, two runners) and the browser gate above |
| Gate | Touch works with models unloaded | PASS (software) | demonstrated | No model is used anywhere in 1B; the Photo tool runs with no model loaded. Real touch on a phone is NOT_RUN |
| Gate | Both animation styles keep the same controls | PASS | repeatably verified | Exit matrix and screenshots under normal and motion=reduce; same buttons in both |
| Gate | Art test | PASS (desktop look) | demonstrated | Gate-2 screenshots in `reviews/stage1b-gate2-shots/`, 390×844 and 1180×820, normal, reduce, contrast; chrome is glyphs, user pixels only inside a glyph frame (R1) |
| Gate | Frame-time percentiles on PC and phone | NOT_RUN for 1B screens | none | 1A's percentiles still apply to Hold; the Photo screen draws only on change (no loop, checked under reduce and contrast). Phone needs Ian's phone |

Should-fix items from the 1A review:

| Id | Fix | Test (fails on the old code) |
|---|---|---|
| SF-G5-1 | `release()` treats only `pointerup` as a tap; `lostpointercapture` also releases | `orb-hold.browser.test.mjs` "SF-G5-1 mouse" and "SF-G5-1 touch (CDP)" |
| SF-G5-2 | Long-press timer is module-level, cleared on panel and hidden, and checks the gesture generation when it fires | "SF-G5-2 long press" |
| SF-G5-3 | `engine.contact()` drops events from an older generation; pointermove also checks | "SF-G5-3 stale pointer after Escape" |

All three were run against HEAD's `main.mjs`/`engine.mjs` in a scratch copy: all FAIL there, PASS here.

## Gate 2 fixes (review `stage1b-gate1-antigravity.md`)

| Id | What changed | Test |
|---|---|---|
| B1 | `scaffold/interface/genesis/.gitattributes` marks images, fonts, audio, video, ZIP, GLB and BIN as `-text`, so the root `eol=lf` rule no longer strips 0x0D from the PNG. The root file is untouched; history is not rewritten. | clean `git archive` from a temp index: every fixture byte-identical, all tests pass there |
| B2 | **Remove stored photos** deletes every stored byte derived from the task's photos in one transaction: originals (`orig/…`), results (`out/…`) and covers of tools made from this task (`cover/<tool>`, found by `coverFrom`). It keeps the record: names, sizes, settings, events and version params, and says so. **Delete task** removes the record too. | browser "B2: Remove stored photos", which lists IndexedDB keys before and after |
| B3 | Delete tool, Delete batch, Remove stored photos, Delete task and Delete everything ask first in a glyph-framed panel (no `confirm()`), naming what will be lost. **Keep it** has focus, so Enter and a switch press keep. The question closes through `rest()` on every exit (page, Escape, hidden, mode). After the action, focus returns to the trigger or the notice. | browser "B3: every delete" |
| B4 | Every write goes through `commit()`, which returns true (written), null (nothing to do) or false (failed, reason already said). A notice reports success only after the write commits. Deletes refuse while a batch runs. | browser "B4: delete", pure "B2/B4 store" |
| B5 | `readouts()` derives every displayed value from the record: summary after presets, rub controls and Show original off with no photo, Do it / Export / Run on this photo off with no photo; Teach me steps are counted, not hand-numbered. | browser "B5" |
| B6 | Store writes are inside try/catch and abort the transaction; the photo module edits a copy and adopts it only after commit, so memory and database cannot disagree. Storage errors say "this device has no room left for it" (quota) or "this browser could not store it", and "Free space by deleting tasks or results on Local control, then try again." | pure "B6: a write that fails", browser "B6" (quota throw and abort) |
| SF-1B-1 | pick-token and stale-preview tests now fail on the old code (slowed decode list; timer true→false) | "Double taps", "A preview being drawn" |
| SF-1B-2 | Space rubs at the cursor; blur keeps the reveal unless a finger is down; covers are not tab stops and their bitmaps are closed on re-render | "Before and after", "SF-1B-2, -7 and -8" |
| SF-1B-3 | Only the runner that marks the last item done logs `batch-done` | pure "SF-1B-3" |
| SF-1B-4 | Versions are in a folding list showing all of them; restoring a task deleted in another tab says so and writes nothing | browser "SF-1B-4" |
| SF-1B-5 | The WebP/JPEG note names the sRGB profile the browser adds; Tools section on Local control with Delete tool; tool-row inputs are under "Change inputs for this run (the saved tool keeps its settings)" | browser "SF-1B-5 and SF-1B-6" |
| SF-1B-6 | PNG `eXIf` and WebP `EXIF` chunks are read for previews. Chrome turns PNG by eXIf but does **not** turn WebP by EXIF, so WebP previews report GPS only and the size matches what export gives | pure "SF-1B-6", browser "SF-1B-5 and SF-1B-6" |
| SF-1B-7 | Teach me asks for the width of a portrait (and the height never) | pure "SF-1B-7" |
| SF-1B-8 | The frame glyphs use the muted ink and show at 390 px; `controls.mjs` sets `data-*` as attributes; a tiny copy is drawn at most 2× its real size, so it is never shown stretched; a name at its limit says it was cut | browser "SF-1B-2, -7 and -8" |

## Gate 3 fixes (review `stage1b-gate2-antigravity.md`)

**Write and sync design.** The database is the truth; a tab's copy is only what it last saw.
- Every write to a task is one IndexedDB transaction that reads the *stored* record (and anything else it depends on: the tool, the source task), checks the action still fits it (`need`: a refusal in words), applies the change to the stored record and bumps `rev`. Work another tab added (outputs, versions, events, batch items) is therefore kept, never overwritten. A refused write takes the stored record into the tab and says why.
- A task this tab has read or written (`known`) that is gone from storage was deleted elsewhere: it is never written back, the tab says so plainly and offers **Start a new task**.
- Every delete and revoke decides what to remove inside its own transaction (`purge`): the record, `orig/<task>/*`, `out/<task>/*`, the covers of every stored tool made from the task, and the copies and results of batches run on its photo (`run.from`), whose records are marked as removed. Covers, bitmaps and previews held by the tab are closed after it.
- Tabs tell each other what changed (`BroadcastChannel('hexgenie-tasks')`); each reloads from the database. `window.__noSync` (tests) turns the listening off, to make the race a message cannot close.
- Focus is restored by identity after every redraw (`data-key`, else `data-item` + label): the same control, else the next one in its list (`data-list`), else the previous one, else the notice (`role="status"`, focusable).

| Id | What changed | Test (each fails on the gate-2 code) |
|---|---|---|
| G2-B1 | Remove stored photos / Delete task decide covers from the stored tools inside the purge, not from the tab's list | tabs "G2-B1" (two pages, one database) |
| G2-B2 | `commit()` is read-modify-write on the stored record with `rev`; export, keep a version and save tool refuse when the stored settings or photo are not what the tab showed | tabs "G2-B2", matrix |
| G2-B3 | The question awaits the redraw, then restores focus by identity; the notice is the last fallback | tabs "G2-B3" (keyboard and pointer), "Focus walk" |
| G2-B4 | Every handler copes with no record; a deleted task is said, never written back | tabs "G2-B4" (106 controls in four modes and Local control) |
| G2-SF-1 | A question whose trigger has left the page is not opened | tabs "G2-SF-1" |
| G2-SF-2 | A failed setting write redraws the fields from the stored record | tabs "G2-SF-2" |
| G2-SF-3 | **Keep it** is the primary (gold) button; the destructive one is plain | tabs "G2-SF-3" |
| G2-SF-4 | Covers are closed whenever a removal lets go of a task or tool, on any page | tabs "G2-SF-4" |
| G2-SF-5 | (1) the line under the picture says "Stored original removed: …"; (2) Local control measures its space on every redraw; (3) Download results on a deleted batch says so in plain words; (4) choice 3 below names WebP | tabs "G2-SF-5" |
| found in gate 3 | Pause that lands on a batch deleted elsewhere says "deleted in another tab" (it said nothing); purge touches a batch's bytes only together with its record | matrix "deleteAll→pause", pure "Gate 3 runner", "Gate 3 store: purge" |

**Two-tab matrix** (`photo-task.tabs.browser.test.mjs`): 15 writing actions (pick, size, mode, name, export, save tool, run, pause, resume, revoke, delete task, delete tool, delete batch, delete all, restore version) × 15 = 225 ordered pairs. Each pair starts from one seeded database (task T exported and versioned, tool K with a cover from T, finished batch B, paused batch P). Tab one shows Y's screen and stops listening; tab two does X; tab one then does Y on what it last saw. After each pair: no orphan blob, no missing blob, nothing tab two wrote is lost (outputs, versions, event seqs, done items, tools) unless Y deletes it, nothing deleted comes back, and Y either landed or tab one said why not.

## Design choices (proposals; owner may overrule)

1. **Record store is IndexedDB, not WORKSPACE JSONL.** Stage 0 put M06 as append-only JSON lines in WORKSPACE. A web page opened from file:// cannot write files (R3, R2), so the record lives in the browser profile and **Export record** gives the same JSON lines. The JSONL writer is `toLines()` in `task-record.mjs`, ready for the PC host later. Evidence: proposed.
2. **An export is a stored result plus a download.** Each output is kept under a fixed key and can be downloaded again. A batch gives one ZIP (stored, no compression, CRC32 checked) so there is one download, not 200.
3. **Metadata is stripped, always.** Output is re-encoded from pixels: EXIF (and GPS), XMP, the source colour profile, comments and PNG text are not copied. A turned photo is saved upright. Chrome's JPEG and WebP encoders add their own standard sRGB profile (456 bytes each, measured in Chrome 159); PNG gets none; the UI says so. There is no "keep metadata" option in 1B. Evidence: repeatably verified on real fixture bytes.
4. **The rub reveal stays until an exit.** Lifting the finger keeps what was revealed, so it can be looked at; any exit (page, Escape, motion, contrast, mode, hidden, blur, pointercancel, resize) clears it through `rest()`.
5. **A batch is a job, not in-flight UI state.** Exits do not reset it. It is stopped only by Pause, by closing the page, or by deleting it; reopening finds it and offers Resume.
6. **No duplicate exports by construction.** The export key is `out/<task>/<item>`; the item is marked done, its output written and its event logged in one IndexedDB transaction, which first checks the item is still pending. A second runner, a crash or a double tap cannot write twice.
7. **Tools have no versions in 1B.** Editing a tool's saved settings changes it in place; inputs changed on a tool row apply to that run only. Task records keep their own versions (20 kept, all listed).
9. **The database is the truth.** Writes are serialized in the tab and each is a read-modify-write of the stored record in one transaction, with a revision number; a change is shown only after it is stored. Where the action no longer fits what is stored, it is refused with a message and the stored state is shown. A task deleted in another tab is never written back.
10. **Confirms default to safe.** One question at a time; any exit closes it as "keep".
8. **Crop from Hold** uses the crop frame Hold already shares (`hold.stats.tool`); there is no second crop UI.

## State audit (Photo module)

The one owner is `createPhoto()`; the one reset is `rest(reason)`, which also calls `engine.cancel()`.

| State | Owner | Set by | Cleared by | Exits that reach it |
|---|---|---|---|---|
| `rubbing` (pointer id, generation) | photo | pointerdown on the viewer | `rest`, pointerup | page, Escape, motion, contrast, mode, hidden, blur (only while a finger is down), pointercancel, lostpointercapture, resize |
| revealed cells | viewer | rub moves, keys, stripe | `viewer.reset()` in `rest` | same |
| Show original | viewer + button `aria-pressed` | button / key | `rest` sets both | same |
| keyboard cursor | viewer | arrow keys | `viewer.reset()` | same |
| preview timer + token | photo | `schedulePreview()` | `rest` clears the timer and bumps the token; a late result is closed and dropped | same; the preview is then scheduled again if still on Photo |
| stale moves | engine | — | generation check on each move and in `engine.contact()` | every exit (cancel bumps generation) |
| `pickToken` | photo | each photo pick | newer pick | not an exit: an older pick that finishes late is dropped |
| `exporting` | photo | Export / Do it | when the export finishes | not an exit: a second tap waits for the first |
| `asking` (open confirm) | photo | a Delete / Remove button | Keep it, the action, `rest` | page, Escape, hidden, mode, every exit |
| batch run | runner | Start / Resume | done, Pause, close page, Delete batch | none by design (choice 5); deleted or emptied in another tab: stops and says so |
| `rec` (the task shown) | photo | load, pick, every stored write (`take`) | `gone()` when deleted elsewhere, a delete here | another tab's message reloads it from storage; a refused write replaces it with the stored record |
| `known` (tasks seen here) | photo | load, take | Delete everything | not an exit: a known task missing from storage is never recreated |
| `goneGoal` (deleted-elsewhere notice) | photo | `gone()` | Start a new task, a pick, load | the panel shows it until the person starts again |
| `tools` (tool list) | photo | `refreshTools()` from storage | each refresh | open, panel, every tool or task message from another tab |
| `bc` (BroadcastChannel) | photo | `open()` (IndexedDB only) | page close | `tell()` after each stored write; `heard()` reloads task, tools, batches, Local control |
| `lastSpot` (where focus was) | photo | focusin outside a question; the question's trigger | pointerdown on nothing focusable | every redraw (`swap`, `redrawPhoto`, `readouts`, the question) calls `settle()`, which acts only if focus was lost |
| cover bitmaps | photo | tool rows on Make this reusable | `closeCovers()` on redraw, page change, every removal | page, mode, revoke, delete tool, delete task, delete all |

## Storage and deletion

- Where: IndexedDB database **hexgenie-tasks** in this browser profile, stores `tasks`, `tools`, `blobs` (originals as `orig/<task>/<item>`, outputs as `out/<task>/<item>`, tool covers as `cover/<tool>`). If IndexedDB is unavailable, memory only, and the page says so.
- Nothing leaves the device: CSP `default-src 'none'`, no fetch possible.
- Delete (each asks first): Local control → per task **Remove stored photos** (drops originals, results, covers made from them, and the copies and results of batches run on that photo; keeps the record text) and **Delete task**; Tools section → **Delete tool**; Photo screen → **Delete batch**; and **Delete all tasks, photos and tools**. Deletes refuse while a batch runs.
- If storage is full or fails, nothing is half-written: the screen keeps showing what is stored and says how to free space. Clearing site data for the file in the browser also removes it.

## Imported files are untrusted

Type is read from the bytes (JPEG, PNG, WebP only); name and MIME are ignored. Dimensions are read from the header before decoding. SVG, HTML and anything else is refused and never rendered. Limits (all **proposed**, `photo-settings.mjs`): 40 MB per file, 50 MP, 12000 px per side; output up to 8192 px per side and 40 MP; batches up to 200 files and 600 MB; names up to 80 characters, tool names up to 60; at most 1000 events per record (oldest trimmed and counted).

## Mock and phone

- Nothing in 1B is mock: the batch is a real local run in the page, not HIVE. R5's mock coordinator is not used in 1B.
- Needs a phone: real touch rubbing, phone memory with large photos, folder picking (`webkitdirectory`) on Android, frame times.
- Deferred by plan: subject masks (M22/M56); speech is Stage 2.

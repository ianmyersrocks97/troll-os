# HexGenieOS Stage 0 · Capability ledger

**Written 2026-12-17 by the Stage 0 inventory agent.** One row per ability, ranks 1–40 of `HexGenieOS_Master_Experience.md` Part 1. Slots and paths are from `LOCAL_INVENTORY.md` in this folder.

**Evidence levels:** proposed · connected · demonstrated · repeatably verified. A level describes the **HexGenieOS ability**, not the provider's code. In Stage 0 nothing is wired to HexGenieOS, so **no ability is above `proposed`.** Where a provider's own unit tests ran, that is written under "Latest evidence" and does not raise the level. v1 shell code (`"D:/hive-work/genesis-1217/scaffold/interface/genesis/"`) is audited by the other Stage 0 agent and was not run here.

"Offline behaviour" is the intended behaviour under R2, marked *intended* until a stage measures it.

The Build Plan §6 Stage 0 step 3 mapping of the 500 smaller capabilities onto these 40 ranks is not done: the source document is missing (`OPEN_INPUTS.md` E5c).

| Rank | Ability | Provider (slot · source) | User-visible result | Offline behaviour | Evidence level | Latest evidence |
|---:|---|---|---|---|---|---|
| 1 | Personal preferences and boundaries | M06 task record (write new) | Rules like "short answers at work" shown, edited, switched to guest | *intended:* fully local | proposed | No provider found. |
| 2 | Live voice conversation | M10 faster-whisper 1.2.1 (PC) · M11 none · M12 write new | Speak, interrupt, continue by text with the selection kept | *intended:* local STT/TTS; phone route open | proposed | faster-whisper installed (pip), not run. No speech-out provider in roots. HIVE record: no qualified speech route. |
| 3 | Transforming 3D interface | M01 renderer (62e247b bundle; v1 genesis engine) · M04 touch physics · M09 characters | Press, pull and reshape the glyph orb; it becomes a character and unfolds into controls | *intended:* works with every model unloaded, no network | proposed | Renderer bundle and 23 bases / 49 head entries located at 62e247b (the 49 head entries are 48 `.glb` heads plus `manifest.json`), not run. Owner touch boards: 84/84 unit tests pass (`"D:/Repos/coach-app"` w/r118-recovered); not connected. |
| 4 | Visual storytelling | M06 task record · M01 renderer | "What happened?" becomes scrubbable scenes of one task | *intended:* local, from the stored record | proposed | No provider. |
| 5 | Personal memory and continuity | M06 · M49 (SQLite FTS; nomic embed in LM Studio) | Reopen a project with decisions, files, unfinished work; forget one memory | *intended:* local store | proposed | Embedding model listed by `lms ls`; not called. |
| 6 | Recursive learning | HIVE selection pipeline (read via `status_from_root`) | A correction becomes a tested improvement, restorable | *intended:* local HIVE | proposed | `status_from_root` on `"C:/hive-work/demo/c5d"`: every comparison checked is `unverified`, `controlled_fixture`, reason `source_manifest_binding_missing`. HIVE accepts no learned change today. |
| 7 | Work automation | M06 · DBOS (per AGENTS.md) | A request becomes a repeatable run; preview, pause, recover, inspect | *intended:* local | proposed | No provider wired. |
| 8 | Personal tool creation | M06 · M07 (Pillow 12.3.0 or sharp: owner flag) | A finished task becomes a named tool applied to one item or a folder | *intended:* local | proposed | Pillow installed; sharp in `"D:/Repos/ghost-trail"` and `"D:/Repos/starnet"`. Not run. |
| 9 | Accessible interaction | v1 shell (audit agent) · platform keyboard/ARIA | Every gesture has a keyboard or switch path; motion, contrast, reading level, size set apart | *intended:* local | proposed | Not checked by this ledger. See `BASELINE_AUDIT.md`: G-13, MENU-09 met; MENU-12 met in software; Check 11 partial. |
| 10 | Local control and recovery | M06 · local control view (write new) | See device, model, sensor, files per task; revoke; restore | *intended:* local | proposed | No provider. |
| 11 | Full-body motion tracking | M19 MediaPipe `PoseLandmarker` lite, tasks-vision 0.10.14 (`"D:/Repos/coach-app/app.mjs:203"`) · M23 `arcade/one-euro.mjs` | Calibrate, live pose overlay, replay, manual fallback | *intended:* local model + WASM served same-origin (coach-app already pins them by SHA-256 at build) | proposed | Rep-counting / pose-frame unit tests pass on synthetic landmarks (92/93 in set; 1 failure = vendored model folder absent, build output). No camera run. |
| 12 | Hand and gesture control | M20 MediaPipe `HandLandmarker` (`"D:/Repos/coach-app/gesture-controls.mjs:26"`), `exercise-gestures.mjs` `GestureConfirmation` | Bind a pinch or open palm to a command; see when it is armed | *intended:* local | proposed | Gesture unit tests pass. No camera run. |
| 13 | Facial tracking and expression | M21 FaceLandmarker model in `"C:/Users/ianmy/Documents/Codex/Apps/MOM Channel Surf/assets/emotion-memes/"` | Mouth, brow, head drive a character; face processing switchable | *intended:* local | proposed | Found, not run. Existing use infers emotion, which v2 forbids: owner flag. |
| 14 | Live coaching | M42 MyR5 coach (`"D:/Repos/coach-app"`) · M10/M11 voice | Demo, try, one timely cue, compare attempts | *intended:* local | proposed | Coach code located, not run. |
| 15 | Gamified workouts | M42 MyR5 workout game, rep counting | Detected or logged reps become game actions; correct a count without losing progress | *intended:* local, history preserved | proposed | `rep-counting.test.mjs` passes (5 reps at 2 s and 3 s count; jitter never counts). Workout history not run. |
| 16 | Shared gamification | M42 · no provider listed in `LOCAL_INVENTORY.md` (site achievements code was not inspected) | Quests, skill trees, personal bests across lessons, fitness, chores | *intended:* local | proposed | No HexGenieOS provider. |
| 17 | Adaptive tutoring | M36 local LLM host (LM Studio, 5 models) | Explanation, language, pace changed on demand; fresh-example check | *intended:* local model | proposed | `lms ls` only; no inference call. |
| 18 | Interactive educational experiences | M01 renderer · M42 reward rules | A lesson becomes a demo, prediction, experiment and challenge | *intended:* local | proposed | No provider. |
| 19 | Meal planning and shopping | M54 site `apps/coach/food-worker.mjs`, `nutrition-data.mjs` | Plan by household, pantry, budget, time; swap updates list and schedule | *intended:* local; ships without MOM catalogue | proposed | Located at 62e247b / origin/main 4f66fcc3; not run. |
| 20 | MOM Inc resource discovery | MOM catalogue (not supplied) | "What help is available to me?" with sources and dates | *intended:* browse without a profile; source unknown | proposed | Catalogue not located (Sources E). |
| 21 | Daily planning and focus | M52 `.ics` code (62e247b `tv/card.js`) · M06 | A realistic day from calendars, reminders, energy | *intended:* local | proposed | `.ics` writer located, not run. Alarm app untouched. |
| 22 | Project management | M06 · M01 | Goal → dependencies, milestones, next actions; zoom to the deliverable | *intended:* local | proposed | No provider. |
| 23 | Writing and documents | M47 (missing) · M10 dictation | Dictate, draft, revise, compare, export | *intended:* local | proposed | No pandoc / markitdown on the machine. |
| 24 | Email, messages and meetings | none | Group threads, prepare replies, follow-ups | needs accounts: off by default (R2) | proposed | No provider. Off by default because it needs accounts (R2). |
| 25 | Files, search, personal knowledge | M46 (rg not on PATH) · M48 Tesseract 5.4.0 · M49 | Find by meaning, OCR scans, open the source behind an answer | *intended:* local | proposed | Tesseract installed (not on PATH), not run. |
| 26 | Spreadsheets and analysis | M50 pandas 3.0.5 | Clean tables, formulas, scenarios, trace a number | *intended:* local | proposed | pandas installed, not run. |
| 27 | Research and comparison | M36 local LLM | Compare sources, save a dated brief | internet research is opt-in (R2); offline = local files only | proposed | No provider wired. |
| 28 | Presentations and visual communication | M51 (missing) · M01 | Talk, slideshow, storyboard from the same evidence | *intended:* local | proposed | Marp not installed. |
| 29 | Visual code understanding | M43 (write new) · M45 | Follow a click through functions and values; scrub to the first wrong value | *intended:* local | proposed | No provider. |
| 30 | Software creation and repair | M45 T3 Code (Beta) 0.1.16 · opencode · Claude Code | Describe, generate, test, preview; patch + tests + rollback together | coding agents need their subscriptions; local models via LM Studio | proposed | T3 Code installed (this session runs under it); not wired to HexGenieOS. |
| 31 | Lightweight music library and playback | M13 62e247b `HexGenieOS/assets/audio-*.js`, site `apps/jump/soundtrack.mjs` | Local tracks, queue, loop, speed | *intended:* local | proposed | Located, not run. |
| 32 | Music creation and editing | M15 (write new) · M16 librosa 0.11.0 · M17 ffmpeg 9.0 | Hum into a loop, edit by voice, export | *intended:* local | proposed | librosa and ffmpeg present, not run. |
| 33 | Voice and audio production | M10 · M17 ffmpeg · Audacity 3.7.8 (GPL: separate program only, Manifest §6) | Record narration, clean, level, caption | *intended:* local | proposed | Tools installed, not run. |
| 34 | Photo editing | M07 Pillow / OpenCV / sharp (flag) · M56 rembg 2.0.81 | Select, crop, relight, remove, batch, compare with originals | *intended:* local | proposed | Installed, not run; rembg weights not located. |
| 35 | Image generation and design | M55 (ComfyUI outside roots) | Sketch or description → assets, covers, variations | *intended:* local service on demand | proposed | No provider inside SEARCH_ROOTS. |
| 36 | Video editing | M57 ffmpeg 9.0 · M10 transcripts | Find moments, cut pauses, caption, export | *intended:* local | proposed | ffmpeg on PATH, not run. |
| 37 | Animation and character creation | M09 characters · M19/M20 trackers · handborne rig | Direct a character, record a tracked performance, export 2.5D | *intended:* local | proposed | Characters and handborne rig located; trackers unit-tested only. |
| 38 | Cross-device continuity and compute | M24 HAUNT session pattern (`"C:/AR-Party-Horror/host/"`) · secure-context route | Start on the phone, PC does the heavy work, resume after disconnect | paired local traffic only (R2) | proposed | **No phone attached** (adb lists 2 emulators); `adb reverse` not tried. HAUNT code located, not run. |
| 39 | Personal home and environment | M38 / M39 (none running) | Lights, sound, screens combined into routines | needs local devices; none found | proposed | :1883 and :8123 closed. |
| 40 | Community covers and customization | M61 (write new) | Browse, preview, remix, credit covers; private setups stay private | *intended:* declarative files, no fetches | proposed | No provider. |

## Summary

- **40 of 40 abilities: proposed.** None is connected, demonstrated or repeatably verified for HexGenieOS.
- **Provider evidence I saw myself** (raises no level): owner touch-physics boards 84/84 unit tests; MyR5 pose, rep counting, hand gestures and tilt 92/93 unit tests (the failure is a missing build-output model folder); HIVE `status_from_root` answered `unverified` for every comparison checked.
- **Unknown, with reason:** phone secure context (no phone attached); whether any local model takes images (not queried, no model launched); three.js revision in the live bundle (not confirmed); v1 shell abilities (audited by the other agent).

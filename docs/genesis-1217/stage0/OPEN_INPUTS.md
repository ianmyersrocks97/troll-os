# Stage 0 · Open inputs and owner questions

Lane: AUDIT, written 2026-12-17. I searched only this worktree (`D:/hive-work/genesis-1217`) and the paths that its build files name. The machine-wide search for physics modules, hand tracking and MyR5 was done by the inventory agent (`LOCAL_INVENTORY.md`). Reconciled with that file on 2026-12-17 after the independent review (`D:/hive-work/genesis-checks-1217/reviews/stage0-antigravity.md`): items E2, E3, E4 and E10 and section 3 questions 1, 2 and 6 now quote the inventory's paths. Status words: **found**, **partly found**, **missing**.

## 1. Build Prompt v2, Sources E

| # | Item | Status | What I saw |
|---|---|---|---|
| E1 | HexGenieOS source project (unbundled) | **partly found** | `"C:/Repos/hexgenie-city"` is the City source. `genesis/build.mjs:11` names it as `CITY_ROOT` and the build pins its files. Its git head is `b42edd3` (2026-12-12, "WIP snapshot 2026-12-12 (before hexGenieOS agents)"). `BUILD.md` calls this the "editable City checkout" behind https://mominc.online/HexGenieOS/. I did not confirm that it is the exact source of the live bundle at site commit `62e247b`. The new shell's own source is `"D:/hive-work/genesis-1217/scaffold/interface/genesis/"`. |
| E2 | Six touch-physics modules (jelly, water, paper, cloth, fire, crystal) | **found (owner's boards) + builder versions here** | **Owner's boards, per `LOCAL_INVENTORY.md` §3 #5 and M04:** `"D:/Repos/coach-app/modules/portal/"` on branch `w/r118-recovered` @ `16618a6`: `portal-board-jelly.mjs`, `portal-board-pond.mjs`, `portal-board-paper.mjs`, `portal-board.mjs`, `portal-board-wood.mjs`, `portal-board-ice.mjs`. The inventory ran 12 test files there: 84 of 84 pass (unit tests only, no touch hardware, no browser). The mapping jelly/water/paper/cloth/fire/crystal to Jelly/Pond/Paper/Quilt/Wood/Crystal(ice) is the inventory's reading, not confirmed. **Builder versions in this worktree:** the worktree has in-repo implementations of all six: `"scaffold/interface/genesis/touch.mjs"`, `"touch-motion.mjs"`, `"touch-waves.mjs"` and `"material-fields.mjs"`. Commit `93a3047` reads "sculpt water, crystal, fire, cloth and paper on contact". The previous builder (Codex) wrote these. `docs/INTERFACE_ACCEPTANCE.md` states "No … six tactile sources … identified". **Under R7 these are not the owner's modules.** Both sets now exist, so M04 is a two-candidate slot that needs an owner ruling (Q-B, Q-H). |
| E3 | Hand-tracking code | **found (outside this worktree)** | Not in this worktree. Per `LOCAL_INVENTORY.md` §3 #2 and M20: `"D:/Repos/coach-app/gesture-controls.mjs:26"` (MediaPipe `HandLandmarker`, `@mediapipe/tasks-vision` 0.10.14, `hand_landmarker.task`) and `"D:/Repos/coach-app/exercise-gestures.mjs"`, on `w/r118-recovered` @ `16618a6`. Gesture unit tests pass; no camera run. |
| E4 | MyR5 source (`MomInc-MBS/coach-app`, Sept 2026 worktree) | **partly found: Sept worktree gone, repo found elsewhere** | Per `LOCAL_INVENTORY.md` §2: the Sept 2026 worktree `"C:/Users/ianmy/Documents/Codex/2026-09-20/myr5-consolidated-implementation-and-stack-plan/worktrees/myr5-foundation"` **does not exist**. The MyR5 repo is `"D:/Repos/coach-app"` (checked out: `codex/material-redesign` @ `f1b6b5d`). Two candidate bases: `w/r118-recovered` @ `16618a6` (2026-11-24, used for the inventory) and `fix/storage-first-ar-20261205` @ `a3ec606` (2026-12-05, newer, same physics and tracking files). Which is current is an owner question (Q-J). |
| E5a | *HexGenieOS Unified Experience* | **found** | `"docs/interface-20261216/HexGenieOS_Unified_Experience.md"` (46,379 bytes, dated 16 Dec 2026, committed in `4481255`). |
| E5b | *HIVE Pantheon Gap Map* | **missing** | Only cited in the v2 docs. |
| E5c | *HIVE 500 Capabilities and Pantheon Orb Estimate* | **found** | `D:\Plans\HexGenesisOS\.assembly\recovery-check\S07__HIVE_500_Computer_Capabilities.md` (read, not modified): 500 capabilities across 25 domains with L1–L6 architecture classification and domain index. Maps to `CAPABILITY_500_TO_40_MAP.md` for the 500→40 mapping in `CAPABILITY_LEDGER.md`; unblocked. |
| E5d | *MOMs App Suite Implementation Prompt v2* | **missing** | Only cited in the v2 docs. |
| E6 | Owner's Pantheon and Forge design | **partly found: unclear if it is the owner's** | `"docs/interface-20261216/HexGenieOS_Pantheon_and_Hephaestus_Forge.md"` (25,540 bytes, 15 Dec) describes itself as "Linux interface research and proposed HIVE design … a design handoff". Is that the owner's design or a proposal? I can't tell, so the owner has to answer (Q-A below). The code has placeholders: `genesis/pantheon.mjs` and `forge-studio.mjs`. |
| E7 | Tier rules from HIVE | **missing** | `genesis/tiers.md` says tiers are presentation only: "No edition … or extra permission is earned". No HIVE rule source exists in this worktree. |
| E8 | Build docs titled "HexGenieOS × H3XC0RTEX" | **missing** | `H3XC0RTEX` appears in 21 files (`AGENTS.md` and `ledger/overseer/packets/HX-MASTER/a2/scope-v2.json`, `scope-v3.json` and others). None has that title. |
| E9 | Which MOM catalogue feeds resource discovery, and how it is read | **missing** | Only mentioned in the v2 docs. |
| E10 | Hardware: PC webcam, spare phone or tablet, LED matrix, projector, smart clock | **partly found** | Per `LOCAL_INVENTORY.md` §1 and §5: PC confirmed (Windows 11 Home 10.0.26300, RTX 5070 Ti 16303 MiB, driver 610.88). `adb devices -l` lists two Android emulators (`emulator-5554`, `emulator-5556`) and **no physical phone**. `adb reverse` and the phone probes (Android and Chrome versions, ARCore, `com.mominc.*` packages) were not run, so the **Pixel 10 secure-context route is unknown**. Webcam, spare phone or tablet, LED matrix, projector and smart clock: unknown, nothing records them. `performance.md` says no phone hardware or GPU took part in this worktree's tests. |

## 2. Owner questions raised by the audit

- **Q-A.** Is `docs/interface-20261216/HexGenieOS_Pantheon_and_Hephaestus_Forge.md` your Pantheon and Forge design, or still a proposal? This decides whether v1 S7 and S9 can unpark.
- **Q-B.** R7 conflict: the builder's own six-material touch code already ships in the desk (`touch*.mjs`, `material-fields.mjs`). If your originals are found, should they replace it? Or does the builder version stand in as an interim provider, labelled as such?
- **Q-C.** Check 2 says shapes must fire "from real events". With R5's mock coordinator, does a labelled mock or recorded event script count as "real events" for the Phase 1 gate? Today there is no event source at all (`BASELINE_AUDIT.md` §2).
- **Q-D.** G-01 as amended by R1 covers your own media only. Should the DOM form controls in the panels (inputs, selects, CSS borders in `surface.css`) be counted as chrome that has to become glyph-drawn, or accepted?
- **Q-E.** Braille is absent from the pinned JetBrains Mono Bold v2.304 (`glyphs.md`). Adding it needs a second font, with its own licence and hash. Add a second font, or drop Braille from REN-05?
- **Q-F.** Head silhouettes (BLOB-09) exist only in the `--private-heads` build, held by the Tripo licensing hold (`heads.md`). Are the Tripo terms confirmed?
- **Q-G.** The committed `genesis/HexGenieOS.html` is stale against the uncommitted working tree (`build.mjs --check` fails). Should the previous builder's uncommitted files be committed, reviewed or set aside before Stage 1 builds on this worktree? At audit time `BASELINE_AUDIT.md` §0 counted 16 modified files, four untracked `portable-forge.*` files and untracked `t3host/` and `t3layer/`. The old "21 files" figure was the test-run file count in `BASELINE_AUDIT.md` §3, not a count of uncommitted files. Commit `08223f5` has since committed some of them, and `HexGenieOS.html` was still modified afterwards. Re-count with `git status` before Stage 1. This audit did not touch them.
- **Q-H (M04).** The coach-app portal boards (`"D:/Repos/coach-app/modules/portal/"`, three.js) and the v1 glyph materials (`touch.mjs`, `touch-motion.mjs`, `touch-waves.mjs`, `material-fields.mjs`) both carry six material names. Which is "the owner's six"? Confirm the mapping Jelly/Pond/Paper/Quilt/Wood/Ice to jelly/water/paper/cloth/fire/crystal (the boards are labelled Jelly, Pond, Paper, Quilt, Wood and Crystal(ice)). Licence facts, stated only: `portal-board-jelly.mjs`, `portal-board-pond.mjs`, `portal-board.mjs`, `portal-board-wood.mjs` and `portal-board-ice.mjs` carry an `AGPL-3.0-or-later` header; `portal-board-paper.mjs` has no header of its own; the repo-root `LICENSE` is the GNU Affero GPL v3. How do the three.js boards meet glyph rule G-01?
- **Q-I (M03).** Two tilt candidates: site `arcade/pyramid-jump/tilt.mjs` (62e247b, `gamma` only) or `"D:/Repos/coach-app/character-phone-sensor.mjs"` `createTiltLook` (beta and gamma, dead zone, recentring). Which one? Related: `"D:/Repos/coach-app/modules/portal/peer.mjs"` is off-axis tilt window peering for the living window, not a network transport.
- **Q-J (coach-app base).** `w/r118-recovered` @ `16618a6` or `fix/storage-first-ar-20261205` @ `a3ec606`?
- **Q-K (M07).** PC batch photo operations: Pillow 12.3.0, sharp (0.35.5 in ghost-trail, 0.35.4 in starnet) or opencv-python-headless 5.0.0.93?
- **Q-L (M21).** The only local face-landmark code (`"C:/Users/ianmy/Documents/Codex/Apps/MOM Channel Surf/emotion-memes.js"`) maps faces to emotions. Reuse only the tasks-vision package and `face_landmarker.task`, without the emotion logic?
- **Q-M (outside the search roots).** **Answered 17 Dec 2026 (owner ruling D-LOCAL-ROOTS-ALL):** all local PC software roots are opened for read/audit/adapter wiring. Read-only inspection confirmed; D-LOCAL-ROOTS-ALL addendum recorded in `LOCAL_INVENTORY.md` §8. Third-party GPL/AGPL tools (ComfyUI GPL v3, OpenMontage AGPL v3, Mellow AGPL-3.0-only) run as separate processes only and nothing AGPL goes in the OS image; `MOM-Postiz` is protected (not stopped, restarted, exec'd, or modified; gated HTTP `:4007` boundary). Both `C:/Repos/hexgenie-city` (already SHA-256 pinned in `scaffold/interface/grid05a/build.mjs`) and `C:/lbf-work/lb016` are authorized under `D-LOCAL-ROOTS-ALL` (`OWNER_SETTINGS.md`); `lb016` remains queued for deep inspection in a later focus.
- **Q-N (phone and rulings).** Attach the Pixel 10 with USB debugging on, so `adb reverse` and the phone probes can run. Confirm rulings R1 to R7 one by one, or name any to change (the owner's 17 Dec word below says they stand as written).

## 3. Build Plan section 10 questions, with what the repo already answers

| # | Question | What the repo says |
|---|---|---|
| 1 | Where are the six touch-physics modules? | **Answered by the inventory:** `"D:/Repos/coach-app/modules/portal/"` on `w/r118-recovered` @ `16618a6` (E2). The builder versions here are a second candidate. Which set is "the owner's six" is open (Q-B, Q-H). |
| 2 | Where is the hand-tracking code, and which library? | **Answered by the inventory:** `"D:/Repos/coach-app/gesture-controls.mjs:26"` and `"D:/Repos/coach-app/exercise-gestures.mjs"`, MediaPipe `HandLandmarker`, tasks-vision 0.10.14 (E3). |
| 3 | Where did the v1 prompt build, and how far did Phase 1 get? | **Answered by this audit.** In `scaffold/interface/genesis/` on `hx/genesis-1217`, audited at HEAD `36690e7` plus uncommitted files (see Q-G; code lines were judged against commit `08223f5`). Phase 1 is partly done: 23 met, 25 partly, 3 not met, 4 not assessed. Checks 1, 3 and 12 pass in software. Check 11 is partial. Check 2 has no test and is not met by the code. |
| 4 | Can the unbundled source and Interface Spec v0.1 be attached? | The spec is present: `docs/genesis-1217/HexGenieOS-Interface-Spec.md`. The source is partly present: `C:/Repos/hexgenie-city` at `b42edd3` (E1). |
| 5 | Do R1–R7 stand? | **Answered 2026-12-17:** they stand as written (section 4). Q-N asks for explicit confirmation of the individual rulings if he wants to change any. |
| 6 | Pixel 10? Webcam, spare phone or tablet, LED matrix, projector, smart clock? | Per `LOCAL_INVENTORY.md` §5: no physical phone attached, two emulators running, Pixel 10 secure-context route unknown (E10). `scaffold/interface/android-local/` holds a zero-permission Android test package (commit `1ac70b2`, "isolated zero-permission Android tests"). That doesn't confirm a device model. Webcam and the other devices: open. |
| 7 | Which MOM catalogue, and how is it read? | Not recorded. Open. |
| 8 | When are the Pantheon design, the Forge design and HIVE tier rules ready? | A candidate Pantheon and Forge document exists (E6, Q-A). Tier rules are missing (E7). Open. |
| 9 | Can the four Master reference documents be attached? | Only the Unified Experience is here (E5a). The other three are missing. |
| 10 | Should T3 Code hosting start right after Stage 1, or wait? | No owner answer. `os-image/tests/t3guest/`, `t3host/` and `t3layer/` exist, the last two untracked. They are image-test probes, not interface hosting. Open. |

## 4. Owner answers received 17 Dec 2026

Source: `"D:/hive-work/genesis-1217/docs/genesis-1217/v2/OWNER_SETTINGS.md"`, which quotes Ian (T3 thread "Take Over HexGenieOS Build"): "Install all and I list all limitations, you my unload the gpu as it benefits your work." The conductor reads this as follows, and the answers are:

- Installs are approved.
- Stage gates do not stop for owner review.
- Rulings R1 to R7 stand as written.
- Local GPU models may be unloaded and restored.

Not assumed lifted: paid spend, pushing or deploying, changing the live page, release signing.

## 5. Conductor's working defaults (pending the owner's word, not owner decisions)

- M04 uses the owner's six portal boards per ruling R7 (Q-H stays open).
- M03 uses `createTiltLook` from `"D:/Repos/coach-app/character-phone-sensor.mjs"` (Q-I stays open).
- M21 face tracking is deferred, because the only face code found maps faces to emotions (Q-L stays open).

Everything else stays open: Q-A to Q-G, Q-J, Q-K, the Pixel 10 attachment and the remaining missing documents in section 1 (E5b, E5d, E7; E5c found and Q-M answered 17 Dec 2026 via D-LOCAL-ROOTS-ALL).

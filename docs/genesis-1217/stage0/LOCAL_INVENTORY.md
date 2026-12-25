# HexGenieOS Stage 0 · Local inventory

**Written 2026-12-17 by the Stage 0 inventory agent (Claude Opus, lane: builder, Stage 0 task 2–7 half).** Read-only. Nothing was installed, fetched, committed, checked out, killed or launched. The only files written are this one and `CAPABILITY_LEDGER.md`. Scratch copies and logs live outside the workspace in the session scratchpad and are not evidence anyone else can re-open; every result below is quoted inline.

**Evidence level reached: unit tests run on archived copies of owner code (six physics boards, pose/rep counting, hand gestures, tilt). Nothing was run on a camera, a sensor, a phone or in a browser. No slot is connected to HexGenieOS.**

SEARCH_ROOTS used, nothing outside them was read: `"D:/hive-work/genesis-1217"`, `"D:/Plans/hexGenieOS"`, `"D:/hive-work"`, `"C:/hive-work"`, `"D:/Repos/coach-app"`, `"D:/MBS Pages"`, `"C:/AR-Party-Horror"`, `"D:/Repos"`, `"C:/Users/ianmy/Documents/Codex"`. Installed-software probes (registry, PATH, pip, `lms ls`, `ollama list`, ports, `adb devices`) are machine-wide by design of manifest §3 and were read-only.

## 1. Machine

| Item | Result |
|---|---|
| OS | Microsoft Windows 11 Home 10.0.26300 |
| GPU | NVIDIA GeForce RTX 5070 Ti, 16303 MiB, driver 610.88 |
| Free disk | C: 66.9 GB · D: 280.6 GB |
| Node / Python | v24.19.0 · Python 3.11.9 (`"C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe"`) |

**CLI tools on PATH** (PowerShell `Get-Command`): python, node, npm (`"C:/Program Files/nodejs/npm.ps1"`), pnpm, git, ffmpeg + ffprobe (`"C:/Users/ianmy/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.0-full_build/bin/"`, a GPL full build: external program only), adb (`"C:/Program Files (x86)/Touch Portal/plugins/adb/platform-tools/adb.exe"`, ADB 1.0.41 / platform-tools 28.0.3, old), lms (`"C:/Users/ianmy/.lmstudio/bin/lms.exe"`), ollama, opencode (`"C:/Users/ianmy/AppData/Roaming/npm/opencode.ps1"`). **Not on PATH:** rg, llama-server, mosquitto, deskflow, ssocr, tesseract, pandoc, magick, blender, t3, duckdb.

**Installed apps** (registry match): Audacity 3.7.8 · Tesseract-OCR 5.4.0.20240606 (installed, not on PATH) · Unity 2022.3.62f3 and 6000.6.8f1 · Blender 4.5.10 (`"C:/Program Files/Blender Foundation/Blender 4.5/"`) · OBS Studio 32.2.2 · LM Studio 0.4.26+4 · T3 Code (Beta) 0.1.16 · Ollama 0.40.21. No Android Studio, Deskflow, Home Assistant, Mosquitto, ComfyUI match in the registry.

**Python packages** (matching the probe list, plus pillow/pandas): faster-whisper 1.2.1 · hive-local 0.1.0 (editable, `"D:/Repos/hive-ai"`) · librosa 0.11.0 · onnxruntime 1.29.0 · opencv-python-headless 5.0.0.93 · pandas 3.0.5 · pillow 12.3.0 · rembg 2.0.81. No mediapipe, sherpa, whisper.cpp bindings, pipecat, torch, basic-pitch, demucs, paddle, markitdown, duckdb.

**Local services:** port 1883 (MQTT) closed · 8123 (Home Assistant) closed · 1234 (LM Studio) open.

**Local models** (`lms ls`): openai/gpt-oss-20b 12.11 GB (LOADED) · ornith-1.0-9b 5.63 GB · qwen/qwen3.8-27b 17.74 GB · qwen35-9b-antidoom 5.63 GB · text-embedding-nomic-embed-text-v1.5 84 MB. Ollama: `myr5-hold-local:latest` 5.6 GB. Whether any accepts images: **unknown** (not queried; no model was launched).

**Model files inside SEARCH_ROOTS** (`.task .tflite .onnx .gguf .safetensors`, node_modules/.git pruned): 2,666 hits, almost all tiny test fixtures (`model.safetensors` ×1487, `adapter_model.safetensors` ×1007, fixture GGUFs). Over 1 MB: `"D:/Plans/hexGenieOS/evidence/s0-09-builder/fixture/stories15M_MOE-Q8_0.gguf"` 37.6 MB · two 8.8 MB LoRA adapters under `"C:/hive-work/p09-adapter/run-00{2,3}/out/train/adapter/"` · `"C:/Users/ianmy/Documents/Codex/Apps/MOM Channel Surf/assets/emotion-memes/face_landmarker.task"` 3.6 MB. **Limit:** the walk of `"D:/Repos"` hit its 240 s timeout and is incomplete. The MediaPipe pose and hand `.task` files are not in any git tree: coach-app downloads them at build time (see M19).

**JavaScript dependencies matching the probe** (package.json, depth ≤4, node_modules pruned): three ^0.169.0 (`"D:/Repos/coach-app/package.json"`, installed 0.169.0), three ^0.180.0 (`"D:/Repos/coach-app/handborne/source/package.json"`), mind-ar 1.2.5 + three 0.160.1 + sharp 0.35.5 (`"D:/Repos/ghost-trail/package.json"`), sharp 0.35.4 + @tauri-apps/cli ^2 (`"D:/Repos/starnet/package.json"`), @tauri-apps 2.x (`"D:/Repos/Mellow"`, `"D:/Repos/Edge0"`), zod ^3.23.8 (`"C:/AR-Party-Horror/host/package.json"`), @mediapipe/tasks-vision 1.2.2 + three ^0.187.0 and pixi.js ^8.23.0 (both under `"D:/Repos/screenshot-collection-2026-11-21/"`, collected third-party demos, not owner products). No `@mediapipe` package.json dependency in any owner product: coach-app vendors tasks-vision 0.10.14 directly.

## 2. Repositories and branches found

| Project | Path | Branch checked out | Last commit | Branch used for this inventory |
|---|---|---|---|---|
| MyR5 / Coach | `"D:/Repos/coach-app"` | codex/material-redesign (f1b6b5d, 2026-09-11) | — | **w/r118-recovered @ 16618a6 (2026-11-24)**, read with `git show` / `git grep` / `git archive`, no checkout. Also present: fix/storage-first-ar-20261205 @ a3ec606 (2026-12-05, newer, contains the same physics/tracking files), origin/codex/r7-r8-live. Two candidate bases: owner to confirm which is current. |
| Site repo (with 62e247b) | `"D:/Repos/mominc-mbs.github.io"` | ship-haunt-v7 (37e507d4, 2026-11-22) | 62e247b8 2026-12-12 is in the object store | **62e247b**, read with `git show` |
| Site repo (named root) | `"D:/MBS Pages"` | armie-unlock-chain (70f787b3, 2026-12-12) | origin/main d44fc71a 2026-12-08 | origin/main; **62e247b is not in this clone** and `HexGenieOS/` is on no local ref here |
| HexGenieOS v1 workspace | `"D:/hive-work/genesis-1217"` | hx/genesis-1217 (36690e7, 2026-12-16) | uncommitted edits in progress by another agent (`scaffold/interface/genesis/*`, `ops/*`, `os-image/tests/*`) | working tree, read only |
| HexGenieOS plan | `"D:/Plans/hexGenieOS"` | plan/owner-20261212 (bf4461a, 2026-12-13) | — | — |
| HIVE prototype | `"C:/hive-work/cmp"` | build/prototype (db59862, 2026-12-12) | — | source of `status_from_root` |
| HIVE store | `"C:/hive-work/demo/c5d"` | (not a repo) | `hive.sqlite3` + WAL | queried read-only |
| hive-ai | `"D:/Repos/hive-ai"` | build/working-prototype (cc50630, 2026-12-12) | — | installed as `hive-local 0.1.0` |
| HAUNT | `"C:/AR-Party-Horror"` | build/haunt-full-roster-20261121 (ef8187a, 2026-12-12) | — | working tree |
| Little Boyfriend LIVE | `"D:/Repos/little-boyfriend-live"` | w/memory-universe (c7d77f9, 2026-11-24) | — | `applicationId = "com.mominc.littleboyfriend"` |
| Sept myr5-foundation worktree | `"C:/Users/ianmy/Documents/Codex/2026-09-20/myr5-consolidated-implementation-and-stack-plan/worktrees/myr5-foundation"` | **does not exist** | — | — |

Referenced but outside SEARCH_ROOTS, so **not read**: `"C:/Repos/hexgenie-city"` (the v1 genesis build aliases `city` to its `src/`; likely the unbundled renderer source), `"C:/lbf-work/lb016"` (memory says LB 0.16.0 was built there), `"D:/External Tools/ComfyUI"` and `"D:/External Tools/voicebox"` (workspace folders named in the session, not in SEARCH_ROOTS).

## 3. The 20 owner assets (Source Manifest §2)

"Ran" means a read-only run (unit tests on a `git archive` copy in the scratchpad with a junction to coach-app's existing `node_modules`; no install). "Not run" means found only.

| # | Asset | Found at (quoted) | Branch / commit | Ran it? Result |
|---:|---|---|---|---|
| 1 | Body motion tracking | `"D:/Repos/coach-app"` `app.mjs:203`, `gesture-controls.mjs:25`, `modules/dance/android-game/camera.mjs`, `standalone/cardio-worlds/tracking/motion.mjs`, `modules/coach-world-rts/ar-people-worker.js`; bundle `apps/coach/training-runtime.mjs` in site 62e247b | w/r118-recovered @ 16618a6 | **Ran** `rep-counting`, `pose-frame`, `exercise-gestures` and 6 others: 92 of 93 pass. The 1 failure is `mediapipe-assets.test.mjs` (`ENOENT … vendor/mediapipe/0.10.14`): the vendored model folder is build output, absent from git. Synthetic landmarks only; **no camera run**. |
| 2 | Hand tracking | `"D:/Repos/coach-app"` `gesture-controls.mjs:26` (MediaPipe `HandLandmarker`, `hand_landmarker.task`, 2 hands, CPU, VIDEO), `exercise-gestures.mjs` (`GestureConfirmation`), `modules/coach-world-rts/ar-people-composite.mjs`; `hand-gesture.mjs` on codex/material-redesign | w/r118-recovered @ 16618a6; codex/material-redesign @ f1b6b5d | **Ran** `exercise-gestures`, `hand-companion`, `ar-observed-hand` tests (in the 92/93 set, all pass). No camera run. Not in handborne. |
| 3 | Hand model, pose rig, poses | `"D:/Repos/coach-app/handborne/source/app/"` (in r118 tree); site 62e247b `handborne/source/app/{hand-model,pose-rig,poses,motion}.ts` (origin/main in `"D:/MBS Pages"`: hand-model 82ebc265 2026-10-05) | as left | Not run. A drawing rig, not a tracker (no Landmarker calls in `handborne/`). |
| 4 | Tilt input | site `arcade/pyramid-jump/tilt.mjs` (62e247b; last change 26c1a4cb 2026-11-26) reads `gamma` only; **second candidate** `"D:/Repos/coach-app"` `character-phone-sensor.mjs` `createTiltLook` (beta + gamma through gravity, `TILT={gain:1,maxDeg:18,deadDeg:1.5,recentreS:3}`, time-based recentring) and `character-phone-physics.mjs` | 62e247b; w/r118-recovered | site file: not run (no test). coach-app: **ran** `tilt-look`, `character-phone-sensor`, `character-phone-physics` tests, all pass. No sensor run. |
| 5 | Six touch-physics modules | `"D:/Repos/coach-app/modules/portal/"`: `portal-board-jelly.mjs` (Jelly), `portal-board-pond.mjs` (Pond = water), `portal-board-paper.mjs` (Paper), `portal-board.mjs` (Quilt = cloth, Ten Minute Physics cloth solver port, MIT), `portal-board-wood.mjs` (Wood = fire: burning embers), `portal-board-ice.mjs` (labelled **'Crystal'** in `portal.mjs:74`); shared `portal-board-glb.mjs`, `portal-board-layout.mjs`. Also clay, mache, grass, cogs, pixel boards. `PRODUCTION_PORTALS` = pixel, clay, paper, mache, quilt, ice, grass, jelly, wood, pond (`portal.mjs:70`). | w/r118-recovered @ 16618a6 (last touch of `modules/portal/` is that snapshot; earlier 0effe22) | **Ran** 12 test files (jelly, pond, wood, ice, glb, surface, paper-secret, and quilt/jelly/pond/wood/ice secrets): **84 of 84 pass**. Not run on touch hardware or in a browser. The mapping jelly/water/paper/cloth/fire/crystal → Jelly/Pond/Paper/Quilt/Wood/Crystal(ice) is my reading of labels and headers: **owner to confirm.** Files carry an `AGPL-3.0-or-later` header. |
| 6 | Scene renderer, material table, glyph pass | site 62e247b `HexGenieOS/assets/renderer-D-G_5BI2.js`, `renderer-dxwtLIqs.js`, `grid-Br80sfRI.js`, `atlas-MkpQMuGM.png`; v1 glyph engine `"D:/hive-work/genesis-1217/scaffold/interface/genesis/engine.mjs"` imports `city/renderer/grid.ts` from `"C:/Repos/hexgenie-city"` (outside roots) | 62e247b | Not run. three.js revision in the bundle: not confirmed by my grep (unknown). |
| 7 | Character creator, heads, bases | 62e247b `HexGenieOS/assets/idcard-_V2iXQDp.js`, `HexGenieOS/assets/characters/`: 23 `bases/*.glb` incl. `alien.genie-multi.glb`; 49 entries under `heads/` | 62e247b | Not run. 49 vs the manifest's 48 is a file count, possibly one non-head file: not checked. |
| 8 | Text-seeded ASCII animation | 62e247b `HexGenieOS/assets/brand-BjRCawAf.js` | 62e247b | Not run. |
| 9 | Audio playback | 62e247b `HexGenieOS/assets/audio-BVQbvzmM.js`; `apps/jump/soundtrack.mjs` (origin/main 26c1a4cb); `gala/workout-tracks.js` (c8fc6dda); coach-app `audio/physical-sound.mjs`, `audio/sfx/jelly-squish-*.mp3`, `water-*.mp3`, `cloth-rustle-*.mp3` | as left | Not run. |
| 10 | Workout game, rules, progress | `"D:/Repos/coach-app"` (rep counting, `launch-runtime.mjs`, `app.mjs`); site bundles `apps/coach/launch-runtime.mjs`, `training-runtime.mjs` (4f66fcc3 2026-11-25 on origin/main) | w/r118-recovered | **Ran** `rep-counting` (squat, pushup, … 5 reps at 2 s and 3 s count; jitter never counts): pass. Workout history: not run. |
| 11 | Food recognition, nutrition | site `apps/coach/food-worker.mjs`, `apps/coach/nutrition-data.mjs` (4f66fcc3) | origin/main / 62e247b | Not run. |
| 12 | Alarm app + tests | site `apps/alarm/` (3e3229de 2026-11-26), 18 `tools/*alarm*.test.mjs`, `backend/adhd-push/` | origin/main | **Not run, not touched** (preserve). |
| 13 | Android camera app | `"D:/Repos/little-boyfriend-live"` (Gradle Kotlin, `com.mominc.littleboyfriend`) | w/memory-universe @ c7d77f9 | Not run. The 0.16.0 release branch (memory: w/lb016 @ 579d6d1) is in `"C:/lbf-work/lb016"`, outside roots. |
| 14 | Local-network session pattern | `"C:/AR-Party-Horror/host/"` (`src/`, `package.json` with `socket.io ^4.7.5`, `zod ^3.23.8`, `xstate ^5.14.0`, `better-sqlite3 13.2.0`; no `ws`) | build/haunt-full-roster-20261121 @ ef8187a | Not run. Lease/heartbeat code not read in detail. |
| 15 | App shell, installer, signed release list | site `apps/shell.mjs`, `apps/install.mjs`, `apps/update.mjs`, `apps/releases.json(.sig)` (3e3229de) | origin/main / 62e247b | Not run. |
| 16 | HIVE runtime | `"C:/hive-work/cmp/src/hive/learning_status.py:245"` (`status_from_root`); `hive-local 0.1.0` editable from `"D:/Repos/hive-ai"`. The `hive_local-0.4.0.dev1` wheel: not located (not searched for by name). | build/prototype @ db59862 | **Ran** `status_from_root` (see §4). |
| 17 | Coding agent hosts | T3 Code (Beta) 0.1.16 (registry); opencode on PATH (version not queried); Claude Code (this session) | — | This session only. |
| 18 | Local model host | LM Studio 0.4.26+4, server on :1234, 5 models (§1) | — | `lms ls` ran. No inference call. |
| 19 | Blender, OBS, Unity, Android | Blender 4.5.10, OBS 32.2.2, Unity 2022.3.62f3 / 6000.6.8f1, Gradle wrapper in LB repo, adb 1.0.41 | — | Not run. |
| 20 | Third-party notice file | site `THIRD_PARTY_NOTICES.md` (62e247b; origin/main e0dc7c0c 2026-10-16) | 62e247b | Found, not opened. |

**Correction to manifest §2 / Build Plan finding 2:** at w/r118-recovered MyR5 does **not** fetch the pose model from Google at run time. `scripts/mediapipe.mjs` downloads tasks-vision 0.10.14 and the two `.task` models at **build** time with SHA-256 pins (`pose_landmarker_lite.task` 59929e1d…d574a, `hand_landmarker.task` fbc2a300…7cde1) and the app loads them same-origin from `/vendor/mediapipe/0.10.14`. The deployed site bundle (`apps/coach/training-runtime.mjs`) was not checked for this. The local vendored copy does not exist until a build runs; HexGenieOS still needs its own local copy with hashes.

## 4. HIVE (task 3)

Query-only call of `status_from_root(root, comparison_id)` from `"C:/hive-work/cmp/src/hive/learning_status.py"`, run with `python -I` from the scratchpad against store `"C:/hive-work/demo/c5d"`. `SP.open_readonly` copies the main+WAL bytes and opens the copy with `PRAGMA query_only=ON`. Size and mtime of `hive.sqlite3*` were identical before and after every call (`store files unchanged: True`). Nothing was written to HIVE.

Raw answers:

```
status_from_root("C:/hive-work/demo/c5d", "no-comparison-found") ->
{"schema": "hive-receipt-status-v1", "comparison_id": "no-comparison-found", "status": "unverified", "read_only": true, "learning_accepted": false, "acceptance_scope": [], "reasons": ["frozen_comparison_unavailable_or_invalid"], "evidence_class": null}

status_from_root("C:/hive-work/demo/c5d", "20cd0c2e2c3c08f188504b2f67afe86682a0c1578c7228c29b264b67413ceca0") ->
{"schema": "hive-receipt-status-v1", "comparison_id": "20cd0c2e…ceca0", "status": "unverified", "read_only": true, "learning_accepted": false, "acceptance_scope": [], "reasons": ["source_manifest_binding_missing"], "evidence_class": "controlled_fixture"}

status_from_root(…, "a326b691d42519905013328671f7590c1aa4e16a7510f7bac675e436d82011fb") -> same: unverified, source_manifest_binding_missing, controlled_fixture
```

(Comparison ids came from `selection/comparison/<hash>` keys in the store's `kv` table, read on the same read-only snapshot.) **Reading:** `status_from_root` answers learning-acceptance status for one comparison, not "what capabilities HIVE has". Every comparison checked is `unverified`, fixture-class, with no source-manifest binding. HIVE offers HexGenieOS no accepted learned capability today. HIVE's capability list exists only as the published record at 62e247b `hive/implementation/cohesive-20261206/capability-inventory.json` (48 rows A01–E40 + addenda), not read row by row here.

## 5. Secure-context route (task 7)

`adb devices -l` with the adb on PATH (`"C:/Program Files (x86)/Touch Portal/plugins/adb/platform-tools/adb.exe"`, 1.0.41):

```
List of devices attached
emulator-5554  device product:sdk_gphone64_x86_64 model:sdk_gphone64_x86_64 device:emu64xa transport_id:3
emulator-5556  device product:sdk_gphone64_x86_64 model:sdk_gphone64_x86_64 device:emu64xa transport_id:5
```

**No physical phone is attached.** Two Android emulators are running (not mine, not touched). Per the brief I stopped here: `adb reverse` was **not** tried, and the phone probes (Android version, Chrome version, ARCore, `com.mominc.*` packages) were **not** run. The Pixel 10 secure-context route is **unknown**. Next step for the owner: plug in the Pixel 10 with USB debugging on, then run `adb reverse tcp:<port> tcp:<port>` and open `http://localhost:<port>` in Chrome. Note this adb is 28.0.3, which is old but supports `reverse`.

## 6. Slots M01–M61

Status words and decisions follow Source Manifest §3. **FLAG** = two candidates or a conflict; I picked neither and the owner decides.

### Stage 1

| Slot | Status | Found at | Version / commit | Evidence | Decision |
|---|---|---|---|---|---|
| M01 Scene renderer + glyph pass | HAVE-UNVERIFIED | 62e247b `HexGenieOS/assets/renderer-*.js`, `grid-*.js` in `"D:/Repos/mominc-mbs.github.io"`; v1 glyph engine `"D:/hive-work/genesis-1217/scaffold/interface/genesis/engine.mjs"` (imports source from `"C:/Repos/hexgenie-city"`, outside roots) | 62e247b; genesis HEAD 36690e7 at the time (`engine.mjs` last committed in `a8ba333`) + uncommitted edits | bundle and source located, not run; three revision unconfirmed | reuse |
| M02 Glyph font + atlas | HAVE-UNVERIFIED | 62e247b `"HexGenieOS/assets/atlas-MkpQMuGM.png"` in `"D:/Repos/mominc-mbs.github.io"`; `"D:/hive-work/genesis-1217/scaffold/interface/genesis/glyphs.mjs"` | 62e247b | found, not opened; JetBrains Mono file not searched | reuse |
| M03 Tilt input | PARTIAL · **FLAG** | (a) `"D:/Repos/mominc-mbs.github.io"` 62e247b `"arcade/pyramid-jump/tilt.mjs"`: roll only, iPhone permission step; related: `"D:/Repos/coach-app/modules/portal/peer.mjs"` (off-axis head-coupled tilt window peering for the living window, Stage 1 step 1); (b) `"D:/Repos/coach-app/character-phone-sensor.mjs"` `createTiltLook`: pitch + roll, dead zone, recentring | (a) 62e247b; (b) w/r118-recovered 16618a6 | (a) not run; (b) unit tests pass | reuse + extend (candidate a or b: owner picks) |
| M04 Touch physics | HAVE-DEMONSTRATED (unit tests) · **FLAG** | (a) owner's boards `"D:/Repos/coach-app/modules/portal/portal-board-jelly.mjs"`, `"D:/Repos/coach-app/modules/portal/portal-board-pond.mjs"`, `"D:/Repos/coach-app/modules/portal/portal-board-paper.mjs"`, `"D:/Repos/coach-app/modules/portal/portal-board-wood.mjs"`, `"D:/Repos/coach-app/modules/portal/portal-board-ice.mjs"` and `"D:/Repos/coach-app/modules/portal/portal-board.mjs"` (quilt); (b) v1 glyph materials `"D:/hive-work/genesis-1217/scaffold/interface/genesis/touch.mjs:8"` (`materials` = jelly, water, paper, cloth, fire, crystal), `"D:/hive-work/genesis-1217/scaffold/interface/genesis/touch-motion.mjs"`, `"…/touch-waves.mjs"`, `"…/material-fields.mjs"`, written by v1 agents 2026-12-16 | (a) w/r118-recovered 16618a6; (b) committed in `bcdecb0`, `b03d4f8`, `93a3047` | (a) 84/84 tests pass; (b) not run (the audit agent owns v1) | reuse + extend. R7 points to (a); (b) bears the same six names in glyph form, so confirm which is "the owner's six" and how (a)'s three.js boards meet the glyph rule G-01. Licence facts: five of the six (a) boards carry an `AGPL-3.0-or-later` header, `portal-board-paper.mjs` has none of its own, the repo-root `LICENSE` is AGPL v3 (details in §3 #5). Owner to confirm. |
| M05 Haptics | HAVE-UNVERIFIED | `navigator.vibrate` already used in coach-app `app.mjs`, `full-workout-ui.mjs`, `arcade/slice/camera-slice.mjs` | w/r118-recovered | not run | platform API |
| M06 Task record store | MISSING | nothing HexGenieOS-specific found | — | — | write new (append-only JSON lines in WORKSPACE) |
| M07 Photo operations | HAVE-UNVERIFIED · **FLAG** | Pillow 12.3.0 and opencv-python-headless 5.0.0.93 (system Python); sharp 0.35.5 in `"D:/Repos/ghost-trail"`, 0.35.4 in `"D:/Repos/starnet"`; ImageMagick absent | as listed | not run | reuse (browser canvas in client; PC batch on Pillow, sharp **or** OpenCV: owner picks) |
| M08 2.5D layer renderer | MISSING | no owner use of PixiJS (only a collected demo); whether the existing renderer draws sprite layers: unknown | — | — | defer (decide at Stage 1 step 5 after baking poses) |
| M09 Character models | HAVE-UNVERIFIED | 62e247b `"HexGenieOS/assets/characters/bases/"` in `"D:/Repos/mominc-mbs.github.io"` (23 GLB incl. `alien.genie-multi.glb`), `heads/` (49 entries = 48 `.glb` heads + `manifest.json`) | 62e247b | counted, not loaded | reuse (placeholder until Pantheon) |

### Stage 2

| Slot | Status | Found at | Version / commit | Evidence | Decision |
|---|---|---|---|---|---|
| M10 VAD + speech-to-text | PARTIAL (PC only) | faster-whisper 1.2.1 (system Python); onnxruntime 1.29.0 | pip | installed, not run; no phone route | reuse (faster-whisper on PC); phone route open |
| M11 Speech out | MISSING (inside roots) | none in roots; a Voicebox project exists at `"D:/External Tools/voicebox"` (outside roots, not read; its MCP failed to connect this session) | — | — | adopt sherpa-onnx@v2.0.4 voice, unless the owner names Voicebox (ask) |
| M12 Turn-taking, barge-in | MISSING | — | — | — | write new |
| M13 Client audio engine | HAVE-UNVERIFIED | 62e247b `"HexGenieOS/assets/audio-BVQbvzmM.js"`, `"apps/jump/soundtrack.mjs"` in `"D:/Repos/mominc-mbs.github.io"`; `"D:/Repos/coach-app/audio/physical-sound.mjs"` + material SFX | as listed | not run | reuse (on Web Audio) |
| M14 Track metadata | MISSING | — | — | — | adopt music-metadata@v13.6.1 (Node only, when needed) |
| M15 Hum to notes | MISSING | — | — | — | write new |
| M16 Beat and tempo | HAVE-UNVERIFIED | librosa 0.11.0 | pip | not run | reuse (librosa offline; Web Audio onsets in client) |
| M17 Edit list + export | HAVE-UNVERIFIED | ffmpeg 9.0 full_build (Gyan, GPL configuration) on PATH: `"C:/Users/ianmy/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.0-full_build/bin/ffmpeg.exe"` | 9.0 | found on PATH, not run | reuse (external program) |
| M18 Stem separation | MISSING | — | — | — | adopt demucs@v4.1.0 (on demand) |

### Stage 3

| Slot | Status | Found at | Version / commit | Evidence | Decision |
|---|---|---|---|---|---|
| M19 Body pose | HAVE-DEMONSTRATED (unit tests, synthetic) | `"D:/Repos/coach-app/app.mjs:203"`, `gesture-controls.mjs:25`; pins in `scripts/mediapipe.mjs:8-17` | tasks-vision 0.10.14, `pose_landmarker_lite.task` sha256 59929e1d…; w/r118-recovered | rep-counting tests pass; no camera run; model folder is build output | reuse + extend |
| M20 Hand landmarks + gestures | HAVE-DEMONSTRATED (unit tests) | `"D:/Repos/coach-app/gesture-controls.mjs:26"` (HandLandmarker), `exercise-gestures.mjs`; `hand-gesture.mjs` (codex/material-redesign) | 0.10.14, `hand_landmarker.task` sha256 fbc2a300… | gesture tests pass; no camera run. No `GestureRecognizer` use found. | reuse + extend |
| M21 Face landmarks | PARTIAL · **FLAG** | `"C:/Users/ianmy/Documents/Codex/Apps/MOM Channel Surf/emotion-memes.js"` + `assets/emotion-memes/face_landmarker.task` (3.6 MB) + vendored `vision_bundle.mjs` | unknown | not run. It maps faces to **emotions**, which the v2 rule forbids ("never infer … mood … from a face"). | reuse + extend the package and model only; do not reuse the emotion logic (owner confirm) |
| M22 Hair/skin/clothing masks | MISSING | no `ImageSegmenter` use in coach-app; no segmenter model in roots | — | — | reuse + extend (same tasks-vision 0.10.14; needs a model file, under INSTALL ask) |
| M23 Landmark smoothing | HAVE-UNVERIFIED | `"D:/Repos/coach-app/arcade/one-euro.mjs"` (used by `arcade/power/aura-*.mjs`, `arcade/slice/hand-glow.mjs`) | w/r118-recovered | not run, licence/provenance of the file not read | reuse |
| M24 Device transport | HAVE-UNVERIFIED | HAUNT `"C:/AR-Party-Horror/host/src/"`; `"C:/AR-Party-Horror/host/package.json"` lists `socket.io ^4.7.5`, `zod ^3.23.8`, `xstate ^5.14.0`, `better-sqlite3 13.2.0` (no `ws`). `"D:/Repos/coach-app/modules/portal/peer.mjs"` is not a transport (off-axis tilt window peering), see M03 | ef8187a | not run | reuse (HAUNT pattern) |
| M25 Desktop host window | PARTIAL | Tauri 2.x used in `"D:/Repos/Mellow"`, `"D:/Repos/Edge0"`, `"D:/Repos/starnet"` | ^2 | not run | platform API (browser tab first; Tauri 2.x later) |
| M26 Desktop-pet behaviour | MISSING | — | — | — | write new (study Helju DesktopPet) |
| M27 One scene across windows | MISSING | — | — | — | write new (ideas only) |
| M28 Phone camera view | HAVE-UNVERIFIED | `"D:/Repos/coach-app/camera.mjs"` (`openCamera`, `widestZoom`, `getUserMedia`; line 2: `// AGPL-3.0-or-later, like the accompanying app.`) | w/r118-recovered | not run | reuse |
| M29 Android wrapper | PARTIAL | native Gradle/Kotlin in `"D:/Repos/little-boyfriend-live"`; no Capacitor | c7d77f9 | not run | defer (measured gap only) |
| M30 PC-to-PC crossing | HARDWARE-ABSENT | one computer | — | — | defer (R6) |
| M31 Realtime media link | MISSING | — | — | — | defer |

### Stage 4

| Slot | Status | Found at | Version / commit | Evidence | Decision |
|---|---|---|---|---|---|
| M32 Room placement (WebXR) | HARDWARE-ABSENT | no phone attached; ARCore unknown | — | adb shows emulators only | platform API (WebXR, once the phone is attached) |
| M33 Marker tracking | HAVE-UNVERIFIED | opencv-python-headless 5.0.0.93 (cv2, ArUco in main modules) | pip | not run | reuse |
| M34 Image-target tracking | HAVE-UNVERIFIED | mind-ar 1.2.5 in `"D:/Repos/ghost-trail/package.json"` | 1.2.5 | not run | defer (only if marker + anchor fall short) |
| M35 Seven-segment reading | MISSING | — | — | — | write new |
| M36 Scene questions | PARTIAL | LM Studio :1234 (gpt-oss-20b loaded, text), qwen3.8-27b, Ollama `myr5-hold-local` | LM Studio 0.4.26+4 | `lms ls` only; image input **unknown** | reuse (if a local model accepts images; else open) |
| M37 Pixel display | HARDWARE-ABSENT | — | — | — | defer |
| M38 Broker | MISSING | :1883 closed; mosquitto absent | — | port probe | defer (no display hardware) |
| M39 Home control | MISSING | :8123 closed | — | port probe | defer |
| M40 Projection | HARDWARE-ABSENT | — | — | — | defer |
| M41 Extra display | HARDWARE-ABSENT | spare phone/tablet not confirmed | — | — | platform API (a browser page on that device) |

### Stage 5

| Slot | Status | Found at | Version / commit | Evidence | Decision |
|---|---|---|---|---|---|
| M42 Workout game + history | HAVE-DEMONSTRATED (rep counting unit tests) | `"D:/Repos/coach-app"` rep counting, `launch-runtime.mjs`; site bundles | w/r118-recovered | history/progress not run | reuse (versioned read-only adapter) |
| M43 Execution tracing | MISSING | — | — | — | write new (Python `sys.monitoring`; recorded JS event log) |
| M44 Code structure | MISSING | — | — | — | defer (only if M45 hosts lack it) |
| M45 Coding agent host | HAVE-UNVERIFIED | T3 Code (Beta) 0.1.16; opencode | 0.1.16 | this session runs under T3 | reuse |
| M46 Search in files | MISSING (on PATH) | rg not on PATH | — | Get-Command empty | adopt ripgrep@16.0.0 (ask) |

### Stage 6

| Slot | Status | Found at | Version / commit | Evidence | Decision |
|---|---|---|---|---|---|
| M47 Document conversion | MISSING | no pandoc, LibreOffice not matched, no markitdown | — | — | adopt MarkItDown@v0.1.10; Pandoc 3.14 external |
| M48 Text from scans | HAVE-UNVERIFIED | Tesseract-OCR 5.4.0.20240606 (installed, not on PATH): `"C:/Program Files/Tesseract-OCR/tesseract.exe"` (registry InstallLocation empty; default path exists) | 5.4.0 | registry only | reuse |
| M49 Search by meaning | PARTIAL | nomic-embed-text-v1.5 in LM Studio; SQLite FTS via Python stdlib | — | not run | reuse (FTS first) |
| M50 Tables + analysis | HAVE-UNVERIFIED | pandas 3.0.5; no duckdb | pip | not run | reuse |
| M51 Slides | MISSING | — | — | — | adopt Marp CLI@v4.5.1 |
| M52 Calendar files | HAVE-UNVERIFIED | 62e247b `"tv/card.js"` in `"D:/Repos/mominc-mbs.github.io"` (writes `BEGIN:VCALENDAR`); alarm recurrence tests | 62e247b | not run; alarm not touched | reuse + extend (outside `apps/alarm/`) |
| M53 PDF viewing | MISSING | — | — | — | adopt pdf.js@v6.5.438 |
| M54 Meal planning | HAVE-UNVERIFIED | `"D:/Repos/mominc-mbs.github.io"` 62e247b `"apps/coach/food-worker.mjs"`, `"apps/coach/nutrition-data.mjs"` | 4f66fcc3 | not run | reuse |
| M55 Image generation | MISSING (inside roots) | ComfyUI at `"D:/External Tools/ComfyUI"` is outside roots, not read | — | — | defer (ask whether ComfyUI, GPL, as a separate service) |
| M56 Select/remove in photos | HAVE-UNVERIFIED | rembg 2.0.81 | pip | not run; model weights not located | reuse |
| M57 Video editing | PARTIAL | ffmpeg 9.0 on PATH; auto-editor and PySceneDetect absent | 9.0 | not run | reuse + extend |
| M58 Translation | MISSING | — | — | — | adopt Argos Translate@v1.11.0 |
| M59 Screen capture + narration | HAVE-UNVERIFIED | OBS Studio 32.2.2: `"C:/Program Files/obs-studio/bin/64bit/obs64.exe"` (registry InstallLocation empty; default path exists) | 32.2.2 | not run | reuse |
| M60 3D asset work | HAVE-UNVERIFIED | Blender 4.5.10 | 4.5.10 | not run | reuse |
| M61 Community covers | MISSING | — | — | — | write new |

### Decision count (61 slots)

| Decision | Slots | Count |
|---|---|---:|
| reuse | M01 M02 M07 M09 M10 M13 M16 M17 M23 M24 M28 M33 M36 M42 M45 M48 M49 M50 M54 M56 M59 M60 | 22 |
| reuse + extend | M03 M04 M19 M20 M21 M22 M52 M57 | 8 |
| platform API | M05 M25 M32 M41 | 4 |
| adopt | M11 M14 M18 M46 M47 M51 M53 M58 | 8 |
| write new | M06 M12 M15 M26 M27 M35 M43 M61 | 8 |
| defer | M08 M29 M30 M31 M34 M37 M38 M39 M40 M44 M55 | 11 |

**Flags for the owner (no choice made):** M03 tilt (site `tilt.mjs` vs coach-app `createTiltLook`), M04 touch physics (coach-app portal boards vs v1 genesis glyph materials; plus AGPL header and the six-name mapping), M07 PC photo batches (Pillow vs sharp vs OpenCV), M21 face (the only local FaceLandmarker use infers emotion). Also: which coach-app branch is the MyR5 base (w/r118-recovered @ 16618a6 vs the newer fix/storage-first-ar-20261205 @ a3ec606).

## 7. What was not done, and why

- `rg` is not on PATH; ripgrep searches ran through the agent's own Grep tool and `git grep`. One Grep over `"C:/hive-work"` stopped at its time limit (results partial).
- The model-file walk of `"D:/Repos"` timed out at 240 s (partial).
- Phone probes and `adb reverse`: no physical phone attached.
- Assets inside `"C:/Repos/hexgenie-city"`, `"C:/lbf-work/lb016"`, `"D:/External Tools/*"`: outside SEARCH_ROOTS.
- No browser, camera, sensor or GPU run. Unit tests ran on `git archive` copies of w/r118-recovered with a junction to coach-app's existing `node_modules` (three 0.169.0); nothing was installed and no repo state changed.

## 8. Expanded Local Roots Addendum (D-LOCAL-ROOTS-ALL, 2026-12-17)

Read-only physical inspection of software roots outside the original SEARCH_ROOTS. Every entry below was verified against actual on-disk files (`LICENSE*`/`COPYING*`, `README.md`, `package.json`/`pyproject.toml`, directory entries, model manifests). No root was installed, launched, committed, checked out, or modified. Boundary classification follows the project limits: third-party GPL/AGPL tools run as separate processes only and nothing GPL/AGPL goes in the OS image; permissive (MIT/Apache-2.0) roots are embeddable candidates. `MOM-Postiz` was not stopped, restarted, exec'd, or modified.

### 8.1 D:\External Tools\ (45 folders)

14 folders were opened and license-checked in detail; the remaining 31 are recorded as directory listing only (no license file read).

**License-checked (detail read):**

| Root | License (actual file/field) | Stack / entrypoint | Key capability | Boundary |
|---|---|---|---|---|
| `voicebox` | MIT (`LICENSE`) | Tauri (Rust) + React/TypeScript + FastAPI (Python); `bun dev`, port 17493 | Local AI voice studio: 7 TTS engines, Whisper STT, voice cloning, agent voice output via MCP/REST | permissive-embeddable (MIT) |
| `anydoc` | MIT (`LICENSE`, Sideguide Technologies Inc.) | Rust crate with Node.js / Python / WASM bindings | Convert office documents (Word/PowerPoint/Excel/ODT/PDF/EPUB/RTF/CSV) to GitHub-Flavored Markdown | permissive-embeddable (MIT) |
| `OmniRoute` | MIT (`license` field in `package.json`; `LICENSE`) | Node.js / Next.js 16 + React + TypeScript + SQLite; `bin/omniroute.mjs` | Unified AI router/proxy: 355 providers, 19 routing strategies, RTK+Caveman compression, MCP/A2A | permissive-embeddable (MIT) |
| `code-review-graph` | MIT (`LICENSE`, Tirth Kanani) | Python 3.10+ + Tree-sitter + SQLite + FastMCP; `code-review-graph` CLI | Token-efficient code review graph with blast-radius analysis, incremental updates | permissive-embeddable (MIT) |
| `graphify` | Apache-2.0 (`LICENSE`) | Python + tree-sitter AST; `graphify` CLI (PyPI package `graphifyy`) | Project knowledge graph: query/path/explain across ~40 languages, communities | permissive-embeddable (Apache-2.0) |
| `ComfyUI` | GNU GPL v3 (`LICENSE`) | Python + PyTorch node-based UI/API; `main.py` | AI creation engine: image/video/3D/audio generation via node graph | third-party GPL external-process-only |
| `showtime` | MIT (`LICENSE`, Favio Vazquez) | Local video studio tooling | Motion graphics, voice-over, music, captions, footage editing, platform exports; no cloud AI, no API keys | permissive-embeddable (MIT) |
| `OpenMontage` | GNU AGPL v3 (`LICENSE`) | Agentic video production system | Agentic video production | third-party AGPL external-process-only |
| `sovereign-agent-mesh` | Apache-2.0 (`LICENSE`) | Go + protobuf; sam-control-plane/sam-router/sam-node/sam-one; local MCP + OpenAI-compatible API | Private mesh network for AI agents: publish tools/models, discovery, verifiable identity, NAT traversal | permissive-embeddable (Apache-2.0) |
| `artifact-server` | MIT OR Apache-2.0 (`LICENSE-MIT` + `LICENSE-APACHE`; `package.json` `license: "(MIT OR Apache-2.0)"`) | TypeScript/Effect + Hono + Node.js; MCP server, SQLite/Postgres/S3 | Publish, version, serve browser artifacts; built-in MCP server for agents | permissive-embeddable (MIT OR Apache-2.0) |
| `colibri-p02b` | Apache-2.0 (`LICENSE`) | Pure C inference engine; `coli` CLI | Run frontier MoE models (744B–2.8T params) on consumer hardware via storage/RAM/VRAM multitiering | permissive-embeddable (Apache-2.0) |
| `Strata` | MIT (`LICENSE`, Niko1221) | C++/CUDA/HIP engine + Python server (OpenAI/Anthropic-compatible API) + web app | Run Qwen3.8-Flash-Next (~125B MoE) on a gaming PC | permissive-embeddable (MIT) |
| `Soup` | Apache-2.0 (`LICENSE`) | Python 3.10–3.12 CLI; lazy torch/transformers/peft/trl/mlx | Fine-tune/post-train LLMs in one command | permissive-embeddable (Apache-2.0) |
| `agent-candidates` | NOT FOUND (no `LICENSE`/`COPYING`/`README.md`/`package.json` at root) | 50 `.md` agent persona files only (no license read) | Agent persona catalog (academic/design/engineering/finance/marketing/product/support/testing roles) | license-missing/unverified |

**Directory listing only (remaining 31 folders, not license-checked):**
`4DAnyone`, `agency-agents-app`, `agency-agents`, `agent-room`, `airship`, `Calibri`, `claude-hermes`, `Claude-of-Tanks`, `colibri-msys2`, `colibri-tesseract`, `DeepCamera`, `deepseek-harness`, `Fast-SAM-3D-Body`, `flutter_scene`, `gitreverse`, `gods-eye-view`, `herdr-bin`, `herdr`, `itsgiving`, `mesh-avatar-studio`, `OpenGame`, `openstudio`, `orca`, `p02b-evidence`, `SimFoundry`, `simstudio`, `social-sources`, `TRELLIS2`, `TripoSR`, `vault-graph`, `Wan2GP`.

### 8.2 D:\Skill Sources\ (6 folders)

| Root | Skill count / structure | License | Notes |
|---|---|---|---|
| `anthropic` | 19 skill folders under `skills/` (algorithmic-art, brand-guidelines, canvas-design, claude-academy-guide, claude-api, discernment-nudge, doc-coauthoring, docx, frontend-design, internal-comms, mcp-builder, pdf, pptx, skill-creator, slack-gif-creator, theme-factory, web-artifacts-builder, webapp-testing, xlsx) plus `spec/` and `template/` | Apache-2.0 for most skills (docx/pdf/pptx/xlsx source-available); `THIRD_PARTY_NOTICES.md` lists BSD-2, GPL v3 (FFmpeg), MIT-CMU (Pillow), SIL OFL fonts | Anthropic's reference Agent Skills implementation |
| `coreyhaines` | `skills/` + `tools/clis/` (51 zero-dependency Node CLIs) | MIT (Corey Haines) | Marketing skills; Claude Code plugin marketplace |
| `impeccable` | `skill/` source + tracked harness folders (`.agents/`, `.claude/`, …) + `cli/`, `extension/`, `site/` | Apache-2.0 (Paul Bakaus), v3.6.0 | Design skills + anti-pattern detection |
| `mattpocock` | `skills/` | MIT (Matt Pocock), `mattpocock-skills` v1.2.3 | Engineering agent skills |
| `remotion` | `skills/` | (private) `@remotion/skills` v4.0.512 | Remotion video agent skills |
| `ui-ux-pro-max-skill` | `src/ui-ux-pro-max/` data CSVs + `scripts/` + `cli/` + `.claude/skills/` mirror | MIT (Next Level Builder) | UI/UX design intelligence searchable databases; no root `package.json` (Python) |

### 8.3 Local model stores (no GPU load; file/manifest listing only)

| Store | Layout | Models found | Disk footprint |
|---|---|---|---|
| `D:\LMStudio\models` | `jiguack/`, `lmstudio-community/`, `ornith-ai/` | `qwen35-9b-antidoom-run9-Q4_K_M.gguf`; `gpt-oss-20b-MXFP4.gguf`; `Qwen3.8-27B-Q4_K_M.gguf` + `mmproj-Qwen3.8-27B-BF16.gguf`; `ornith-1.0-9b-Q4_K_M.gguf` | ~41.1 GB (5 `.gguf` files) |
| `D:\Ollama\models` | `blobs/` (9 sha256 files), `manifests/registry.ollama.ai/library/qwen3/` (2 manifests), `metadata/` (2 json) | `qwen3:1.7b`, `qwen3:30b-a3b-instruct-2507-q4_K_M` | 19.92 GB / 18.55 GiB (19,915,981,292 bytes) |
| `C:\Users\ianmy\.ollama\models` | `blobs/` (3 sha256 files), `manifests-v2/ollama.com/library/myr5-hold-local/latest`, `metadata/` (1 json) | `myr5-hold-local:latest` (active in `ollama list`) | 5.63 GB / 5.24 GiB (5,627,044,857 bytes) |

LM Studio `:1234` was open with `gpt-oss-20b` loaded per §1; no inference call was made here.

### 8.4 D:\Repos\ & D:\reference-repos\

All six target roots live under `D:\Repos\`; none exist under `D:\reference-repos\`.

| Root | Actual location | License | Stack / entrypoint | Key capability | Boundary |
|---|---|---|---|---|---|
| `Edge0` | `D:\Repos\Edge0` | Apache-2.0 (`LICENSE`) | Python + iOS/macOS/Android/Windows native; MoE inference framework | Streaming MoE inference, SSD expert offload + Recover-LoRA + prerouter (Edge0-35B/8B) | permissive-embeddable (Apache-2.0) |
| `laya` | `D:\Repos\laya` | Apache-2.0 (`LICENSE`, `pyproject.toml` `license`) | Python v0.4.8 (`pip install laya`) | Non-autoregressive System 1 decision engine, 33 ms single forward pass | permissive-embeddable (Apache-2.0) |
| `deer-flow` | `D:\Repos\deer-flow` | MIT (`LICENSE`, Bytedance) | Python 3.12+ + Node 22; FastAPI Gateway + LangGraph + Next.js UI; nginx :2026 | Super agent harness: sub-agents, memory, sandboxes, extensible skills | permissive-embeddable (MIT) |
| `Kiln` | `D:\Repos\Kiln` | Mixed (`LICENSE.txt`, Chesterfield Laboratories) | uv workspace; Python (FastAPI, pydantic) + Svelte/Tailwind web UI + PyInstaller desktop | App + library to build AI products: evals, synthetic data, fine-tuning, RAG | license-mixed/unverified (per-component) |
| `Mellow` | `D:\Repos\Mellow` | AGPL-3.0-only (`package.json` `license`) | Tauri 2.x + React v1.5.0; `tauri` dev/build | Pixel-art Windows desktop companion (listens, speaks, helps) | third-party AGPL external-process-only |
| `bigcapital-local` | `D:\Repos\bigcapital-local` | AGPL-3.0 (`app/LICENSE`; no root LICENSE file) | Docker Compose; `http://127.0.0.1:8085` | Open-source accounting (QuickBooks/Xero replacement), localhost-only | third-party AGPL external-process-only (`HOLD: D13 counsel`) |

`D:\reference-repos\` exists (86 top-level entries, mostly `actual-dj-*` files plus `Codync/`, `JZZ-20261009/`, `BitChord-20261009/`, `sakura-crossing/`, `serato-cli-20261009/`, `WS-MIDI-Server-20261009/`); none of Edge0, laya, deer-flow, Kiln, Mellow, bigcapital-local are there.

### 8.5 D:\MOM Rig\* & D:\Bestiary-Studio (hands-off; protected MOM assets)

| Root | Top-level entries | License / stack notes |
|---|---|---|
| `D:\MOM Rig\` | 51 entries (`ai-marketing-skills/`, `ai-visualizer/`, `backtalk/`, `barehands/`, `mom-agent/`, `mom-station/`, `pipeline/`, `scripts/`, `models/`, `mom.py`, `Start-MOM.ps1`, …) | MOM Inc. production rig; hands-off per limits. No license read. |
| `D:\Bestiary-Studio` | 20 entries (`.git/`, `assets/`, `build/`, `docs/`, `packages/`, `production/`, `UnityProject/`, `README.md`, `analyze_rig.py`, …) | Bestiary Studio 0.8; Unity 6000.6.8f1 native Windows desktop + Python 3.11 worker; `build/BestiaryStudio.exe`. No license read. |

MOM assets (MOM-Postiz WSL distro, `apps/alarm/`, `mominc.online/HexGenieOS/`, etc.) were not touched.

### 8.6 E5c evidence file

`D:\Plans\HexGenesisOS\.assembly\recovery-check\S07__HIVE_500_Computer_Capabilities.md` — present (read, not modified). 500 capabilities across 25 domains (HIVE-001…HIVE-500), L1–L6 architecture classification, domain index table, full registry. This is the E5c source (`HIVE 500 Capabilities and Pantheon Orb Estimate`) referenced for the `CAPABILITY_500_TO_40_MAP.md` mapping. Not modified here.

### 8.7 C:\hive-work\cmp

`pyproject.toml`: `name = "hive-local"`, `version = "0.4.0.dev1"`, `dependencies = ["PyYAML==6.0.3"]`, optional test deps, `[project.scripts] hive = "hive.cli:main"`, packages found under `src`. `src\hive\` contains 154 top-level `.py` modules plus subpackages `adapters/`, `benchmarks/`, `sensing/`. Read-only; `status_from_root` previously queried read-only against `C:\hive-work\demo\c5d`.

### 8.8 D:\postiz (read-only)

`README.md` present: "MOM Inc. local Postiz", self-hosted draft/publishing desk at `http://localhost:4007` (loopback only), runs in `MOM-Postiz` WSL distro with Docker Compose project `mom-postiz`. No `LICENSE` at root. Gated HTTP `:4007` boundary; MOM-Postiz protected — not stopped, restarted, exec'd, or modified. Read-only metadata inspected only.

**Classification flags used**
- **permissive-embeddable**: MIT or Apache-2.0 confirmed via actual `LICENSE*` file or `license` field.
- **third-party GPL/AGPL external-process-only**: GPL v3 or AGPL v3 confirmed; runs as a separate process only, nothing goes in the OS image.
- **license-missing/unverified**: no `LICENSE`/`COPYING`/`license` field found at root.
- **license-mixed/unverified**: components under different licenses (Kiln).

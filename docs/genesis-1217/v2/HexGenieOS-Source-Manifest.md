# HexGenieOS | Source manifest

**Reuse first, adopt second · 16 December 2026 · read with Build Plan v2 and Build Prompt v2**

One rule governs this file: **a capability that already works on the owner's machine is never installed a second time.** Each slot says what to look for locally, what to take only if nothing is found, and where the limits are.

| Jump to | What it covers |
|---|---|
| [1. Lookup order](#1-lookup-order-for-every-slot) | The six places to look, in order |
| [2. Already on hand](#2-already-on-hand) | What the owner has, with the evidence for each |
| [3. Stage 0 inventory](#3-stage-0-inventory) | Read-only probes and the inventory file format |
| [4. Slots](#4-slots) | 61 capability slots, grouped by the stage that first needs them |
| [5. What checking upstream changed](#5-what-checking-upstream-changed) | Corrections to the Master shortlist |
| [6. Licence boundaries](#6-licence-boundaries) | What may be linked, what must stay a separate process |
| [7. How this was checked](#7-how-this-was-checked) | Method, date and what was not checked |

## 1. Lookup order for every slot

1. **The owner's own projects.** HexGenieOS source, MyR5 / Coach, the site repo, HAUNT, Little Boyfriend LIVE, Handborne.
2. **HIVE**, query-only, through `status_from_root`.
3. **Software already installed** on the PC or the phone.
4. **What the platform gives for free.** Browser APIs cost nothing to add and nothing to maintain.
5. **An upstream project from this file**, pinned to an exact version or commit.
6. **New code**, the smallest version that passes the stage gate.

Stop at the first step that meets the slot's contract. Wrap it in an adapter. Do not fork it, and do not add a second implementation beside it.

## 2. Already on hand

Evidence is one of: **owner** (the owner said so), **repo** (seen in the public site repo `MomInc-MBS/mominc-mbs.github.io` at `62e247b`), **HIVE record** (HIVE's own published status and capability inventory, 6–8 Dec 2026). "Repo" items are built bundles unless marked source. Confirm each on the machine in Stage 0.

| # | Asset | Where | Evidence | Use it for |
|---:|---|---|---|---|
| 1 | Body motion tracking | MyR5 Coach. Deployed bundle `apps/coach/training-runtime.mjs`. Source repo `MomInc-MBS/coach-app` (private). | owner + repo | Shoulder mode, workouts, coaching. It runs MediaPipe Tasks Vision `PoseLandmarker` with the `pose_landmarker_lite` float16 model, CPU delegate, one person, video mode. Landmarks 11 and 12 are the shoulders. |
| 2 | Hand tracking | Not in the public repo. Local. | owner | Gesture commands, grab-and-release. Locate first. |
| 3 | Hand model, pose rig, poses | `handborne/source/app/` (`hand-model.ts`, `pose-rig.ts`, `poses.ts`, `motion.ts`). Source. | repo | Drawing a hand or a hand-driven character. Not a tracker. |
| 4 | Tilt input | `arcade/pyramid-jump/tilt.mjs`. Source. | repo | Gentle sway. It listens to `deviceorientation`, handles the iPhone permission step, and reads left/right lean only. |
| 5 | Six touch-physics modules | Local. Jelly, water, paper, cloth, fire, crystal. | owner | Touch with weight, the material library. |
| 6 | Scene renderer, 11-entry material table, glyph pass | `HexGenieOS/assets/renderer-*.js` (three.js r187), `grid-*.js`. The unbundled source has not been supplied yet. | repo | Everything drawn. |
| 7 | Character creator, 48 heads, 23 base bodies | `HexGenieOS/assets/idcard-*`, `characters/heads/`, `characters/bases/*.glb` | repo | Blob silhouettes and the selected character. One base is already named `alien.genie-multi`. |
| 8 | Text-seeded ASCII animation | `HexGenieOS/assets/brand-*.js` | repo | Word-driven shapes. |
| 9 | Audio playback code | `HexGenieOS/assets/audio-*.js`, `apps/jump/soundtrack.mjs`, `gala/workout-tracks.js` | repo | Lightweight music player. |
| 10 | Workout game, rules, progress, reminders | MyR5 Coach (`launch-runtime.mjs`, `training-runtime.mjs`) | repo | Gamified workouts through a versioned adapter. |
| 11 | Food recognition and nutrition data | `apps/coach/food-worker.mjs`, `nutrition-data.mjs` | repo | Meal planning inputs. |
| 12 | Alarm app with game challenges and its tests | `apps/alarm/`, `tools/*alarm*.test.mjs`, `backend/adhd-push/` | repo | **Preserve, do not change.** This is the "existing alarm behaviour". |
| 13 | Android camera app | Little Boyfriend LIVE, `com.mominc.littleboyfriend`, v0.16.0 APK. Source is not in the public repo. | repo | A starting point if Genie Camera ever needs a native Android build. |
| 14 | Local-network session pattern | HAUNT: WebSocket snapshots and commands, leases with heartbeats, JSON checkpoints, a latching stop. Uses `ws` and `zod`. Source is private. | repo | Device handoff protocol. Borrow the pattern, not the game. |
| 15 | App shell, installer, signed release list | `apps/shell.mjs`, `apps/install.mjs`, `apps/update.mjs`, `apps/releases.json(.sig)` | repo | Installing and updating the HexGenieOS client as a web app. |
| 16 | HIVE runtime | `hive_local-0.4.0.dev1` wheel. Tasks, checkpoints, stop / restart / explicit resume, read-only replay, selection pipeline. | HIVE record | Jobs, memory, evidence. Read-only from the UI. |
| 17 | Coding agent hosts | T3-owned Codex control, Claude host callback, OpenCode 1.18.33 | HIVE record | T3 Code hosting, software creation and repair. |
| 18 | Local model host | LM Studio, four slots | HIVE record | Text and, if a loaded model accepts images, scene questions. |
| 19 | Blender, OBS, Unity, Android build and install | Scoped use recorded per tool | HIVE record | 3D assets, screen capture, native phone client, APK packaging. |
| 20 | Third-party notice file | `THIRD_PARTY_NOTICES.md` at the repo root | repo | The pattern for recording licences of anything redistributed. |

**Gaps HIVE's own record shows.** Production status and UI wiring are not complete. No qualified live speech route. Broad vision and speech recognition remain open. Treat speech and vision as slots to fill, not as providers to reuse.

**One thing to fix on reuse.** MyR5 downloads the pose model from Google's storage at run time. HexGenieOS carries a local copy of the model and the WASM files, each with a recorded hash.

## 3. Stage 0 inventory

Nothing is installed, downloaded or changed in Stage 0. Probes are read-only, limited to `SEARCH_ROOTS`, with every path quoted.

### Steps

1. Record the machine: OS, GPU, free disk, Node, Python.
2. Walk `SEARCH_ROOTS` for the owner's projects in section 2. Record the path, branch and last commit of each.
3. Ask HIVE what it has, through `status_from_root` only.
4. List installed apps, command-line tools, Python packages and JavaScript dependencies that match a slot.
5. List model files and their sizes.
6. On the phone, over `adb`: Android version, Chrome version, whether Google Play Services for AR is installed, which `com.mominc.*` packages are installed.
7. Write `LOCAL_INVENTORY.md`. One row per slot in section 4.

### Probes (PowerShell on the Windows PC)

```powershell
$ROOTS = @('<SEARCH_ROOTS, one quoted path each>')

# Machine
Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
Get-PSDrive -PSProvider FileSystem | Select-Object Name, Free

# Command-line tools: prints the path, or nothing
'python','node','npm','pnpm','git','rg','ffmpeg','ffprobe','adb','lms','ollama','llama-server',
'mosquitto','deskflow','ssocr','tesseract','pandoc','magick','blender','opencode','t3','duckdb' |
  ForEach-Object { $c = Get-Command $_ -ErrorAction SilentlyContinue; '{0,-13} {1}' -f $_, $c.Source }

# Installed apps
Get-ItemProperty 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
  'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
  'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue |
  Where-Object { $_.DisplayName -match 'LM Studio|Ollama|Blender|OBS|Unity|Android Studio|Deskflow|Home Assistant|Mosquitto|Audacity|ComfyUI|Tesseract|T3' } |
  Select-Object DisplayName, DisplayVersion, InstallLocation

# Python packages
python -m pip list 2>$null | Select-String 'mediapipe|opencv|onnxruntime|sherpa|whisper|pipecat|torch|librosa|basic.pitch|demucs|rembg|paddle|markitdown|duckdb|hive'

# JavaScript dependencies in the owner's projects
Get-ChildItem -LiteralPath $ROOTS -Recurse -Filter package.json -ErrorAction SilentlyContinue |
  Where-Object { $_.FullName -notmatch 'node_modules' } |
  Select-String '@mediapipe|"three"|pixi\.js|mind-ar|"tone"|"mqtt"|@tauri-apps|@capacitor|livekit|"sharp"|"ws"|"zod"'

# Tracking code, by what it calls
rg -l 'PoseLandmarker|HandLandmarker|GestureRecognizer|FaceLandmarker|ImageSegmenter|HolisticLandmarker|tasks-vision' $ROOTS -g '!node_modules'

# Touch-physics modules and tilt code
rg -l -i 'jelly|cloth|crystal' $ROOTS -g '*.{js,mjs,ts,glsl,wgsl}' -g '!node_modules'
rg -l 'deviceorientation|DeviceOrientationEvent' $ROOTS -g '!node_modules'

# Model files
Get-ChildItem -LiteralPath $ROOTS -Recurse -File -ErrorAction SilentlyContinue |
  Where-Object { $_.Extension -in '.task','.tflite','.onnx','.gguf','.safetensors' } |
  Select-Object FullName, Length

# Local services, if any are listening
Test-NetConnection localhost -Port 1883 -InformationLevel Quiet   # MQTT broker
Test-NetConnection localhost -Port 8123 -InformationLevel Quiet   # Home Assistant
Test-NetConnection localhost -Port 1234 -InformationLevel Quiet   # LM Studio server

# Phone
adb shell getprop ro.build.version.release
adb shell dumpsys package com.android.chrome | Select-String 'versionName'
adb shell dumpsys package com.google.ar.core | Select-String 'versionName'
adb shell pm list packages | Select-String 'mominc'
```

### Inventory row format

```
| Slot | Status | Found at | Version / commit | Evidence | Decision |
```

- **Status** is one of `HAVE-DEMONSTRATED` (ran it and saw it work), `HAVE-UNVERIFIED` (found, not run), `PARTIAL` (covers part of the slot, say which part), `MISSING`, `HARDWARE-ABSENT`.
- **Decision** is one of `reuse`, `reuse + extend`, `platform API`, `adopt <project@version>`, `write new`, `defer`.
- Two candidates for one slot: record both, pick neither, and ask.

## 4. Slots

Columns: **Check locally** is what to look for before anything else. **If missing** is the first choice upstream, with the newest tag seen on 16–17 December 2026. **Licence** is from the licence file in the repository. **Rule** is the limit on its use.

### Stage 1 · The orb you can hold

| Slot | Need | Check locally | If missing | Licence | Rule |
|---|---|---|---|---|---|
| M01 | Scene renderer and glyph pass | On hand, item 6. Get the unbundled source. | three.js r187 | MIT | r187 is what the live page ships. No engine upgrade during this work. One rendering engine per surface. |
| M02 | Glyph font and atlas | Atlas in the bundle | JetBrains Mono v2.304 | SIL OFL 1.1 | v2.304 is the newest tag and matches the atlas. Bundle the font locally. |
| M03 | Tilt input | On hand, item 4 | Platform: `deviceorientation` | none | Add a neutral pose captured at entry, pitch as well as roll, and recentring. W3C now steers new work to Device Orientation events over the Generic Sensor orientation classes. Needs a secure context. |
| M04 | Touch physics | On hand, item 5. Locate. | Nothing upstream | owner | Stage 1 needs jelly only. If the modules cannot be found, stop and ask. |
| M05 | Haptics | Nothing to find | Platform: Vibration API | none | Present in Chrome on Android. Treat every other device as having none until tested. Silent no-op where absent. |
| M06 | Task record store | Whatever the workspace already uses for local data | SQLite, or append-only JSON lines | none | Lives inside `WORKSPACE`. Never HIVE's learning, selection or checkpoint state. |
| M07 | Photo operations | `sharp`, ImageMagick, Pillow or OpenCV already installed | Browser canvas for crop and resize. `sharp` v0.35.6 for folder batches on the PC. | Apache-2.0 | Always a working copy. Originals untouched. |
| M08 | 2.5D layer renderer | Does the existing renderer already draw sprite layers? | PixiJS v8.23.0 | MIT | Bake a pose atlas from the 3D glyph render first. Add the engine only if the existing renderer cannot draw it. |
| M09 | Character models | On hand, item 7 | Nothing upstream | owner | Placeholder character until the Pantheon design arrives. Mark it as a placeholder. |

### Stage 2 · Voice and music

| Slot | Need | Check locally | If missing | Licence | Rule |
|---|---|---|---|---|---|
| M10 | Voice detection and speech-to-text | Any installed Whisper or sherpa build. HIVE has no qualified live route. | sherpa-onnx v2.0.4. Alternates: whisper.cpp v1.9.6, Silero VAD v6.3. | Apache-2.0 · MIT · MIT | One runtime covers detection, recognition and synthesis. Model weights carry their own terms. Benchmark one language on the PC and on the phone. |
| M11 | Speech out | Voices already installed | A sherpa-onnx voice whose own licence is cleared. Kokoro as a model source. | Apache-2.0 | Kokoro's repository has no tags and was last touched Aug 2025. Piper now lives at `OHF-Voice/piper1-gpl` v1.9.2 under GPL-3.0: separate process only. |
| M12 | Turn-taking and barge-in | Nothing to find | A small state machine of our own. Pipecat v1.18.0 as reference. | BSD-2-Clause | HIVE keeps job ownership. Interrupt target ≤ 150 ms, from the v1 spec. |
| M13 | Audio engine in the client | On hand, item 9 | Platform: Web Audio | none | Covers playback, looping, speed and panning. Add Tone.js (MIT) only if loop scheduling outgrows it. |
| M14 | Local track metadata | Nothing to find | music-metadata v13.6.1 | MIT | Only when scanning files from Node. |
| M15 | Hum to notes | Nothing to find | A monophonic pitch tracker of our own. basic-pitch v0.4.0 if that falls short. | Apache-2.0 | A hum is one note at a time. Try the no-dependency tracker first. |
| M16 | Beat and tempo | `librosa` installed? | Onset energy in Web Audio for haptic taps. librosa for offline analysis. | ISC | aubio 0.4.9 is GPL-3.0: separate process only. |
| M17 | Edit list and export | `ffmpeg` on the path? | FFmpeg n9.1. Our own JSON edit list. | LGPL or GPL by build | Call FFmpeg as an external program. OpenTimelineIO v0.18.1 (Apache-2.0) only if edits must travel to another editor. |
| M18 | Stem separation | Nothing to find | Demucs v4.1.0 (`adefossez/demucs`) | MIT | Load on demand. Unload after the job. |

### Stage 3 · Presence and tracking

| Slot | Need | Check locally | If missing | Licence | Rule |
|---|---|---|---|---|---|
| M19 | Body pose | **On hand, item 1.** | MediaPipe v1.4.0 | Apache-2.0 | Do not install again. Wrap the existing tracker behind the shared input contract. Test upper-body selfies separately from full-body exercise. Move to the heavier model or the GPU delegate only if measured error requires it. |
| M20 | Hand landmarks and gestures | **On hand, item 2.** Locate. | `HandLandmarker` and `GestureRecognizer` from the Tasks Vision package MyR5 already uses | Apache-2.0 | Do not install again. If the owner's tracker is a different library, keep it and adapt its output. |
| M21 | Face landmarks and expression | Search the owner's projects for `FaceLandmarker` | The same Tasks Vision package | Apache-2.0 | Separately switchable. Never infer a diagnosis, mood or identity. |
| M22 | Hair, skin and clothing masks | Search for `ImageSegmenter` | The same Tasks Vision package | Apache-2.0 | Near the attachment point only. Lower mask rate first when the phone heats up. |
| M23 | Landmark smoothing | Whatever MyR5 uses before it counts a rep | One Euro filter written from the published method | none | The reference repository `casiez/OneEuroFilter` has no licence file. MediaPipe's own implementation is Apache-2.0. |
| M24 | Device transport | On hand, item 14. Any existing HIVE connection. | WebSocket with `ws` and `zod` | MIT | Start with the connection that exists. libdatachannel v0.25.0 (MPL-2.0) only for a measured need. Never two transports for one job. |
| M25 | Desktop host window | Does an existing shell give transparent, click-through windows? | A browser tab first. Tauri `tauri-v2.13.1` later. | MIT or Apache-2.0 | Tauri 3.0 is in alpha. Stay on 2.x. |
| M26 | Desktop-pet behaviour | Nothing to find | Study Helju DesktopPet v1.0.0 | MIT | Windows geometry and input handling. Original Genie visuals. |
| M27 | One scene across windows | Nothing to find | Study multipleWindow3dScene | README says MIT, no licence file | Ideas only. It syncs through localStorage in one browser and ships three.js r124. Untouched since Nov 2023. |
| M28 | Phone camera view | MyR5's camera training. On hand, item 13. | Platform: `getUserMedia` | none | Browser camera first. A native lock-screen entry waits. |
| M29 | Android wrapper | How the owner's existing APKs are built | Capacitor 9.2.0 | MIT | Only for a measured gap the browser cannot close, such as a live wallpaper. |
| M30 | Computer-to-computer crossing | A second computer | Deskflow v1.27.0 | GPL-2.0 | **Deferred: the owner has one computer.** External program only. |
| M31 | Realtime media link | Nothing to find | LiveKit Swift 2.21.0 | Apache-2.0 | Skip until there is an iPhone client and a measured streaming need. |

### Stage 4 · The clock and the room

| Slot | Need | Check locally | If missing | Licence | Rule |
|---|---|---|---|---|---|
| M32 | Room placement on the phone | Google Play Services for AR on the phone | Platform: WebXR in Chrome on Android | none | Chrome uses ARCore underneath. Hit test, anchors, depth and light estimation have shipped. Plane detection is still a developer trial. Enable each feature only when the live session reports it. Samples: `immersive-web/webxr-samples` (MIT). |
| M33 | Marker tracking | `cv2` installed? | OpenCV 5.1.0 ArUco on the PC | Apache-2.0 | In the browser, js-aruco2 (MIT, small, untouched since Aug 2023) or OpenCV.js. A removable marker beside the clock beats tracking the digits. |
| M34 | Image-target tracking | Nothing to find | MindAR v1.2.5 | MIT | Untouched since Jan 2024. Only if a marker plus a WebXR anchor is not enough. |
| M35 | Seven-segment reading | Nothing to find | A template matcher of our own over the corrected crop. ssocr v2.26.0 if that falls short. | GPL-3.0 | ssocr runs as a separate program on the PC. Colon and status icons handled apart. |
| M36 | Scene questions | On hand, item 18. Does a loaded model accept images? | llama.cpp multimodal | MIT | llama.cpp ships rolling builds. Pin the build in use. Verify the model's own terms. |
| M37 | Pixel display | Compatible LED matrix hardware | PixelIt 3.2.3. ESPHome 2026.12.1 if the device already runs it. | MIT · MIT and GPL-3.0 split | No hardware, no slot. An unmodified segment clock cannot run either. |
| M38 | Message broker for tiny displays | A broker on port 1883 | Mosquitto v2.1.4. Browser client MQTT.js v5.18.0. | EPL-2.0 or EDL-1.0 · MIT | Expire transient commands so a reconnect never replays an old arrival. |
| M39 | Home control | A running Home Assistant | Home Assistant Core 2026.12.2 | Apache-2.0 | Only where an integration exposes the control. A device name proves nothing. |
| M40 | Projection | A projector | MapMap 1.0.0-beta.1 | GPL-3.0 | External program. Fixed viewpoint and suitable light. |
| M41 | Extra display | A spare phone or tablet | A browser page on that device | none | DisplayMesh (Apache-2.0, no tags, last commit Jan 2026) is not needed: an ID and a local loop cost less than a streamed screen. |

### Stage 5 · Code and coaching

| Slot | Need | Check locally | If missing | Licence | Rule |
|---|---|---|---|---|---|
| M42 | Workout game and history | On hand, item 10 | Nothing upstream | owner | Versioned adapter, read-only first. Manual entry stays. |
| M43 | Execution tracing | Nothing to find | Python's own tracing hooks. For JavaScript, a recorded event log from an instrumented build. | none | Python Tutor is a behaviour reference only. Its original repository is no longer publicly reachable. |
| M44 | Code structure | Nothing to find | tree-sitter v0.27.3 | MIT | Only if the coding hosts in M45 do not already provide it. |
| M45 | Coding agent host | On hand, item 17 | T3 Code | MIT | T3 Code publishes nightly builds. Pin the build installed. It runs as a local server with a web client. |
| M46 | Search in files | `rg` on the path? | ripgrep 16.0.0 | MIT or Unlicense | |

### Stage 6 · Work, creative and community

| Slot | Need | Check locally | If missing | Licence | Rule |
|---|---|---|---|---|---|
| M47 | Document conversion | Pandoc or LibreOffice installed? | MarkItDown v0.1.10 for extraction. Pandoc 3.14 for conversion. | MIT · GPL-2.0-or-later | Pandoc as an external program. |
| M48 | Text from scans | Tesseract installed? | Tesseract 5.5.5. Alternate: PaddleOCR v3.8.0. | Apache-2.0 | |
| M49 | Search by meaning | Embeddings from the model host in item 18 | SQLite full-text search first | none | sqlite-vec is still pre-release (v0.1.10-alpha.4, last commit May 2026). Add it only after full-text search proves too weak. |
| M50 | Tables and analysis | DuckDB or pandas installed? | DuckDB v2.0.1 | MIT | SheetJS on GitHub is a stale mirror (v0.18.5, Jan 2024). Ask before adding any spreadsheet file library. |
| M51 | Slides | Nothing to find | Marp CLI v4.5.1 | MIT | |
| M52 | Calendar files | The site's existing `.ics` reminder code | ical.js v2.2.1 | MPL-2.0 | |
| M53 | PDF viewing | Nothing to find | pdf.js v6.5.438 | Apache-2.0 | |
| M54 | Meal planning | On hand, item 11 | Local recipes and manual pantry entry | owner | Ships without the MOM catalogue. Mealie v3.33.0 is AGPL-3.0: use only if the owner already runs it, as a separate service. |
| M55 | Image generation | ComfyUI or an image model already installed? | stable-diffusion.cpp | MIT | ComfyUI v0.49.2 is GPL-3.0: separate local service only. Load on demand. |
| M56 | Select and remove in photos | Nothing to find | rembg v2.0.93 | MIT | SAM 2 (Apache-2.0, no tags, last commit Dec 2024) and IOPaint 1.5.3 (Apache-2.0, last commit Apr 2025) only on demand. |
| M57 | Video editing | `ffmpeg` on the path? | FFmpeg, plus auto-editor 31.12.0 for pauses and PySceneDetect v0.7.4 for scenes | Unlicense · BSD-3-Clause | Transcripts come from M10. |
| M58 | Translation | Nothing to find | Argos Translate v1.11.0 | MIT | Offline. |
| M59 | Screen capture and narration | On hand, item 19: OBS | Nothing upstream | GPL, external | HIVE's record covers one capture path. Reuse that path. |
| M60 | 3D asset work | On hand, item 19: Blender | Nothing upstream | GPL, external | |
| M61 | Community covers | Nothing to find | A declarative JSON file and a static image | none | Our own validator. No scripts, external fetches, credentials or live bindings. |

## 5. What checking upstream changed

Each line is a difference from the Master Experience shortlist, or something it did not say.

1. **Deskflow.** v1.27.0 does carry the hook. The settings are `core/enterCommand` and `core/exitCommand`, each with an enable flag. The command is started detached with only the arguments written in the setting. It receives no direction, speed, coordinate or screen name. It needs two computers, and the owner has one. **Deferred.**
2. **multipleWindow3dScene.** No licence file in the repository. The README says MIT. Last commit Nov 2023, bundles three.js r124. Study the idea, take no code.
3. **MetalPetal.** Last commit Feb 2023. Drop it from the plan unless a native iPhone client is ever built.
4. **MindAR.** Last commit Jan 2024. Demoted to a fallback behind WebXR anchors and a printed marker.
5. **DisplayMesh.** Exists under Apache-2.0, but has no tagged release and no commits since Jan 2026. Not needed.
6. **HuggingSnap.** No licence file. Behaviour reference only, as the Master already said.
7. **One Euro filter reference repository.** No licence file. Write the filter from the published method.
8. **Python Tutor.** The original repository cannot be reached publicly. Use the live site as a behaviour reference.
9. **Tauri.** 3.0 is in alpha. Pin 2.x.
10. **Piper.** Development moved to a GPL-3.0 repository. Keep it outside the process if it is used at all.
11. **SheetJS.** The GitHub copy stopped at v0.18.5 in Jan 2024.
12. **MediaPipe is already in use.** MyR5 runs it for pose. Shoulder mode, hands, face and masks all come from the package that is already there, so the "adopt MediaPipe" line becomes "reuse and extend".
13. **Phone AR needs no native app for the first trial.** Chrome on Android reaches ARCore through WebXR.
14. **HIVE has no speech or vision route to reuse.** Its own record lists both as open.

## 6. Licence boundaries

- **MIT, BSD, ISC, Apache-2.0, MPL-2.0, OFL:** may be bundled. Keep the notice. Add an entry to the notices file.
- **GPL and AGPL** (Deskflow, ssocr, MapMap, Piper, aubio, Pandoc, ComfyUI, Mealie, OBS, Blender, Audacity): run as a separate program reached through a command line or a network port. Never linked, never bundled into the client.
- **FFmpeg:** licence depends on how the build was configured. Record the build's own licence line. Call it as an external program.
- **Model weights, voices, fonts, example assets:** each has its own terms. Review them apart from the code that loads them.
- **Repository labels are signals, not clearance.** Read the actual licence file at the pinned revision before shipping.
- **Borrowed ideas** (desktop pet, multi-window scene, Python Tutor): original Genie visuals and our own code.

## 7. How this was checked

- **Upstream projects.** Each repository was read directly over git on 16–17 December 2026: it exists, its newest tag, its last commit date, and the text of its licence file. Tags are the newest seen, not a recommendation to upgrade. Whatever version is already installed locally wins.
- **The owner's assets.** Read from the public site repository at `62e247b`, which was still the head on 16 December 2026. Private repositories (`coach-app`, HAUNT, Little Boyfriend LIVE) and the local machine were not read. That is what Stage 0 is for.
- **Web platform notes.** ARCore features available through WebXR in Chrome: <https://developers.google.com/ar/develop/webxr/arcore-comparison>. Orientation sensor guidance: <https://www.w3.org/TR/orientation-sensor/>.
- **Not checked.** Runtime behaviour, performance on the 5070 Ti or the phone, model and voice licences, API details beyond the Deskflow hook, and whether each project builds on Windows. Every one of those is a measurement for the stage that first uses it.

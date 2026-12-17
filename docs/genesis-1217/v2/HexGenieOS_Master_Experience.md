# HexGenieOS | Abilities, interaction design and Genie Presence

**Combined product and engineering handoff · 16 December 2026**

Genie should fit the person using it. A person can ask Genie to do something, show how it works, teach the skill or save the process for next time. They can switch between those choices without losing their work.

**Genie Presence** keeps one conversation going as the character moves from a phone to a shoulder, a computer or a household display. HIVE keeps the task, memory and evidence together. The visible character can move to a device that has only enough computing power to play a short animation.

| Jump to | What it covers |
|---|---|
| [1. Product](#1-product) | [40 ranked abilities](#ranked-abilities), personalization, MOM Inc integration and animation quality |
| [2. Interaction design](#2-interaction-design) | Platform research, [Pixel 10 sway](#reuse-the-pixel-10-for-gentle-sway) and [100 interactions](#the-100-interactions) |
| [3. Genie Presence](#3-genie-presence) | [22 software candidates](#acquisition-shortlist), [shoulder tracking](#a-companion-that-stays-on-the-chosen-shoulder), [device handoff](#reliable-handoff) and [the clock experiment](#the-alarm-clock-experiment) |
| [4. Integration and verification](#4-integration-and-verification) | Shared build order, demonstrations, measurements and research scope |

**Status.** This is a design and research handoff. The examples describe intended behavior. Hardware performance, software compatibility, access to MOM Inc data and the existing workout game still need verification.

## 1. Product

**Make technology fit the person.** Let people decide what to do themselves, what to learn, what to delegate and what to keep private. Give them back time and leave them more capable. Local ownership makes that promise credible.

These are 40 outcomes a person can recognize. Use them to organize the existing 500 smaller capabilities. A single operation can serve several outcomes. The ranking favors abilities that change the most experiences, then daily utility and specialist depth. Rank does not dictate delivery order. The meal planner, existing workout play, lightweight music tools and community covers belong in the shipping experience.

### What changes in the product

- **Animation gets the highest sustainable quality.** The same orb becomes a character, a demonstration, an instrument or a tool. The lettering and tactile materials of the existing design survive every quality level.
- **Every substantial task supports “do it,” “show me,” “teach me” and “make this reusable.”** People can change modes halfway through without starting over.
- **Controls appear when useful.** A voice command can complete an edit. “Show me” opens the relevant waveform, slider, diagram or timeline. The person can pin it or dismiss it while the project remains intact.
- **Personalization reaches behavior.** People choose how often Genie interrupts, how it teaches, how it celebrates, what it remembers and how much it can do alone. Each choice can be temporary, project-specific or a personal default.

### Ranked abilities

#### 1–10 · A Genie that fits its owner

| Rank | Ability | What a person can do |
|---:|---|---|
| 1 | Personal preferences and boundaries | Set “short answers at work, visual examples when learning, quiet coaching after 8.” Inspect the rules, change one or use a guest session. |
| 2 | Live voice conversation | Speak naturally, interrupt mid-sentence, point at something and say “change just that.” Continue by text or captions without losing the selection. |
| 3 | Transforming 3D interface | Press, pull and reshape the glyph orb. Watch it become the selected Pantheon character and unfold into working controls. Keep interacting throughout. |
| 4 | Visual storytelling | Ask “what happened?” Turn a task into narrated, scrubbable scenes showing the starting point, meaningful changes, result and available next action. |
| 5 | Personal memory and continuity | Resume a project days later with the relevant decisions, files, unfinished work and reasons. Correct, export or forget individual memories. |
| 6 | Recursive learning | Correct a repeated mistake once. Have HIVE propose a reusable improvement, test it against old and new examples and restore the previous behavior if it regresses. |
| 7 | Work automation | Turn a request into a repeatable sequence triggered by time, an event, a file or a deliberate command. Preview effects, pause, recover and inspect each run. |
| 8 | Personal tool creation | Turn a successful task into a named tool with editable inputs, an optional cover and a voice shortcut. Apply it to one item or a whole folder. |
| 9 | Accessible interaction | Mix speech, keyboard, switches, touch, gestures, captions and screen reader output. Choose motion, contrast, reading level and target size independently. |
| 10 | Local control and recovery | See which device, model, sensor and files a task uses. Revoke access, work offline where supported, restore versions and take projects elsewhere. |

#### 11–20 · Movement, coaching, education and everyday care

| Rank | Ability | What a person can do |
|---:|---|---|
| 11 | Full-body motion tracking | Calibrate for a room, camera position and seated or standing movement. See a live pose overlay, replay a movement or use manual tracking when visibility drops. |
| 12 | Hand and gesture control | Bind a pinch, open palm or other comfortable motion to a command. Practice it and see when it is armed. Keep incidental movement from firing actions. |
| 13 | Facial tracking and expression | Animate a character with mouth, brow and head movement, or use a chosen expression as an accessibility input. Disable face processing separately. |
| 14 | Live coaching | Get a demonstration, try it, hear one timely cue and compare attempts. Choose encouragement, technical detail or silence. Apply the same cycle to exercise, speaking and music. |
| 15 | Gamified workouts | Bring forward the existing workout game, progression and history. Turn detected or manually logged reps into game actions. Pause, correct a count and resume without losing progress. |
| 16 | Shared gamification | Add quests, skill trees, cooperative challenges and personal bests to lessons, fitness or chores. Choose private progress or turn rewards off without losing work. |
| 17 | Adaptive tutoring | Learn from a real project. Change the explanation, language, pace or difficulty on demand. Demonstrate understanding through a fresh example and revisit weak spots later. |
| 18 | Interactive educational experiences | Turn a lesson into an animated demonstration, a prediction, an experiment and a playable challenge. Use the same visual scenes and reward rules as coaching. |
| 19 | Meal planning and shopping | Plan around household size, exclusions, pantry, budget, prep time and leftovers. Swap a meal and update quantities, shopping list and cooking schedule together. |
| 20 | MOM Inc resource discovery | Ask “what help is available to me?” Explore relevant resources, requirements, source dates and next steps using a connected MOM catalog. Browse without disclosing a personal profile. |

#### 21–30 · Work, productivity and understanding code

| Rank | Ability | What a person can do |
|---:|---|---|
| 21 | Daily planning and focus | Combine calendars, reminders, priorities and available energy into a realistic day. Recover from interruptions and protect chosen quiet hours. |
| 22 | Project management | Break a goal into dependencies, milestones, owners and next actions. Zoom from a visual project overview into the exact unfinished deliverable. |
| 23 | Writing and documents | Dictate notes, draft and revise documents, fill forms, compare versions and export editable or print-ready files in the appropriate voice. |
| 24 | Email, messages and meetings | Group related threads, prepare replies, capture permitted meeting notes and turn decisions into assigned follow-ups. Keep drafts and sent items clearly distinct. |
| 25 | Files, search and personal knowledge | Find an item by meaning, extract text from scans, tag related work and preview bulk changes. Open the source behind an answer. |
| 26 | Spreadsheets and analysis | Clean tables, build formulas, explore scenarios, chart trends and trace a surprising number back to its input cells. |
| 27 | Research and comparison | Investigate a question, compare sources, highlight disagreements and save a dated brief. Refresh only the facts that may have changed. |
| 28 | Presentations and visual communication | Turn work into a talk, slideshow, storyboard or illustrated guide. Switch between a quick overview and a detailed walkthrough from the same evidence. |
| 29 | Visual code understanding | Follow a click through functions, changing values, storage and screen updates. Scrub to the first wrong value, inspect the line and compare before and after. |
| 30 | Software creation and repair | Describe a tool, generate or edit it, run checks and preview the result. Keep the patch, tests, explanation and rollback together. Save useful pieces for future tools. |

#### 31–40 · Creative work, home and community

| Rank | Ability | What a person can do |
|---:|---|---|
| 31 | Lightweight music library and playback | Find local tracks, queue music, build playlists, loop a passage, change playback speed and route sound. Leave production tools unloaded. |
| 32 | Music creation and editing | Hum or record an idea, tap a beat, arrange loops, trim, crossfade, mix and export by voice. Call up a piano roll, waveform or mixer only when useful. |
| 33 | Voice and audio production | Record narration, clean speech, adjust levels, synchronize captions and reuse a voice track in a lesson, video or presentation. |
| 34 | Photo editing | Select by pointing or speaking, crop, relight, remove distractions and apply a saved look to a batch. Compare with the untouched originals. |
| 35 | Image generation and design | Turn a sketch or description into illustrations, assets, covers and variations. Keep chosen colors, composition and character references across a project. |
| 36 | Video editing | Find moments by transcript or scene, remove pauses, cut to a beat, reframe, caption and export. Reveal a timeline for frame-level corrections. |
| 37 | Animation and character creation | Direct a character, record a performance through tracking and reuse its poses in an explainer, stream or personal theme. Export a lightweight 2.5D version. |
| 38 | Cross-device continuity and compute | Start on a phone, let a paired PC perform heavy work and review on a TV or tablet. See what transfers and resume after a disconnect. |
| 39 | Personal home and environment | Combine supported lights, sound, screens and routines into a study room, workout space or family evening. Respect household members’ separate preferences. |
| 40 | Community covers and customization | Browse, preview, remix, credit and remove visual covers for tools and integrations. Share an appearance while keeping personal setups and connected accounts private. |

### Motion is part of the experience

Use the richest mode that keeps input, speech, tracking and the current job responsive. Let someone choose the stop-motion look even on a powerful PC.

| Mode | Art direction | Behavior |
|---|---|---|
| Full 3D | Volumetric glyphs, expressive faces, secondary motion, material deformation, depth and lighting | The orb becomes the character, then the scene. Motion can reverse or change destination immediately. |
| Lean 3D | Preserve silhouette, contact, expression and speech timing. Reduce particles, shadows, resolution and background work first. | Hold the interaction steady during a model load, camera session or export. |
| Authored 2.5D | Flat illustrated layers with depth, deliberate held poses, anticipation, overshoot, contact shadows, parallax and mouth shapes | Start with 8–12 distinct poses per second for the character. Keep input and controls at display cadence. Cache poses by character and action. |
| Reduced motion or still | Clear poses, captions, focus indicators and immediate state changes | Available by choice or when the device surface cannot animate. Preserve actions and explanations. |

**Performance test.** On the 5070 Ti host, compare idle, live voice plus tracking, and concurrent media export. Start with a 60 Hz interaction target where supported. Record frame-time percentiles, dropped camera frames, voice interruptions, input latency, VRAM and time to first usable control. Step down under sustained pressure and recover after stability. No decorative wait once a tool is ready. These are proposed targets, pending measurement.

**Art test.** Play the same press, drag, fling, speaking, listening, correction and return-to-orb sequence in 3D and 2.5D. The fallback passes when someone can recognize the same character, action and state without a label. A choppy recording of 3D motion fails.

### How the engines work together

**One task record** holds the goal, relevant preferences, inputs, authorized actions, observed events, outputs, corrections and recovery point. Visuals, voice and automation read that record. A scene points back to the real event or source it describes. Label predictions and illustrative reconstructions clearly.

#### “Show me why my workout counted twice.”

1. Replay a consented example or a synthetic test. Show the tracked joint crossing the threshold and the rep counter advancing twice.
2. Freeze the second increment. Highlight the actual event handler, timestamps and old and new values. Distinguish a recorded trace from an inferred explanation.
3. In teaching mode, ask the learner to predict what happens if the joint hovers near the threshold. Let them test a reset condition.
4. Apply the proposed fix in a working copy. Replay the failing example plus slow, normal and interrupted reps. Show changes to the score side by side. Preserve historical scores.
5. Save the passing replay as a regression test. HIVE can reuse the lesson when checking other gesture triggers.

#### “Make a 45-second workout mix and show me the transition.”

Genie retrieves selected local tracks, makes a reversible edit list and plays a preview. Three scenes show the intro, beat change and finish. Tapping the middle scene reveals only the overlapping waveforms. “Two beats earlier” updates the preview. Dismiss the waveform and retain the edit. Save the mix recipe for the next workout or export the audio. Load heavier separation or synthesis tools only on demand.

#### “Dinner for four, 20 minutes, use what we have.”

Use the household’s chosen constraints. Show three options, what is missing and which ingredients carry over to tomorrow. If prices are unknown, flag the estimate. A learner can ask for a visual cooking lesson. A busy parent can skip directly to the checklist. Show relevant MOM resources only when requested or enabled.

### Personalization that people can feel

| Same request | One person | Another person |
|---|---|---|
| “Help me start work.” | Read out one priority, mute routine reminders and reopen yesterday’s draft. | Show a visual board, calendar gaps and three tasks to choose from. |
| “Teach me loops.” | Animate a music loop and count beats aloud. | Trace a real function, hide the explanation and offer a prediction challenge. |
| “Coach me.” | Use seated movements, large captions and private progress. | Mirror a full-body demonstration with a timed game and spoken cues. |
| “Finish this video.” | Apply a saved style and play a short preview. | Open the timeline at uncertain cuts and explain each choice. |

Apply the current instruction first, then task settings, then personal defaults, then device defaults, within the person’s permissions and actual device limits. Keep separate household identities. Offer “just this time,” “remember here,” “remember everywhere” and “forget.” A temporary change must stay temporary. Never infer a diagnosis, mood or identity from facial movement.

### Reuse and launch decisions

- **MOM Coach.** Locate the real game rules, movement events, saved progress, food records and reminders. Connect them through a versioned adapter. Replay a known session and compare scores and history before and after restart. Keep manual entry available. The saved suite plan describes tracking flows. The game implementation and data interfaces still need inspection.
- **MOM information.** Confirm which educational catalog the user means, its schema, access rights, update method and coverage. Prefer the same maintained source through a read-only interface. Keep private Coach history separate. If an authorized snapshot is available, display its date offline. Ship meal planning with local recipes and manual pantry entry independently. Show disconnected status where live access is unavailable.
- **Community v1.** Allow static artwork, color tokens, layout choices and references to built-in motion presets. Use sample data for previews, strip metadata, validate formats and size, and provide creator credit, reporting and one-click restore. Exclude scripts, external fetches, credentials, live bindings, personal media traces and executable recipes from shared covers.
- **Learning.** Start with editable preferences, recipes and routing. Compare candidate behavior against the incumbent on held-out tasks, including unrelated skills. Log the reason for promotion and keep rollback. Separate personal adaptation from model training. Keep camera and microphone use visible, optional and local by default. Discard raw captures unless recording is explicitly enabled.
- **Lightweight operation.** Keep interaction, playback, task state and recovery available without a large model. Load specialist providers per job. Retrieve only relevant context, use short role-specific handoffs and preserve resumable summaries. Record actual input, output, cache reads, cache writes and cost where reported. Mark unknowns and avoid double counting.

## 2. Interaction design

**Start with the illusion that the screen is a window.** Pick up the phone and see around one side of the glyph orb. Touch it and feel the skin yield. Ask for your music and the letters you just touched stretch into a waveform. Say “keep playing, show me yesterday’s code” and the same object takes you there, with a faint beat still traveling around its rim.

This sequence matters more than any one effect. Motion establishes depth, touch establishes a physical rule, voice gives the person control, and the continuing beat shows that the first job survived the transition.

### The strongest precedents

| Platform | What the maker documents | Decision for Genie |
|---|---|---|
| [Huawei · HarmonyOS 7 launch FAQ](https://consumer.huawei.com/cn/support/content/zh-cn16103427/) · [Huawei · HarmonyOS 7](https://consumer.huawei.com/cn/harmonyos-7/) · [Huawei · 3D wallpaper device coverage](https://consumer.huawei.com/cn/support/content/zh-cn16100936/) | Huawei’s September 2026 release describes wallpaper responding to phone movement, icon trails, particle dismissals and scenes inside Weather and Calendar. Specific wallpaper modes vary by device. | Closest phone reference for the sway. Apply depth to an object people manipulate throughout the OS. |
| [Huawei · Air transfer](https://consumer.huawei.com/cn/support/content/zh-cn16090787/) · [Huawei · Grip-aware controls](https://consumer.huawei.com/cn/support/content/zh-cn16075323/) | HarmonyOS also supports grabbing content and releasing it on compatible nearby devices, and shifts controls for left or right grips. | The best demonstration for a phone plus PC. Give the receiving surface a visible response before release. |
| [Samsung · One UI 9 rollout](https://news.samsung.com/global/samsung-begins-official-rollout-of-one-ui-9-bringing-the-latest-galaxy-experiences-to-more-devices) · [Samsung · One UI 9 interaction design](https://www.samsung.com/us/apps/one-ui/) | One UI 9 rollout began September 16. Samsung describes reframing one person after recording, editable daily cards and spoken photo editing. | Let someone choose the subject first. Reveal the relevant controls around that subject. |
| [Samsung · Galaxy XR](https://www.samsung.com/us/xr/galaxy-xr/galaxy-xr/) · [Samsung · Real-time Audio Eraser](https://news.samsung.com/us/feature-story-audio-eraser-galaxy-s26-series/) | Galaxy XR combines gaze, hand, voice and spatial sound. Galaxy S26 supports real-time sound filtering in supported playback contexts. | Aim with one sense and refine with another. On a phone, touch plus voice can replace gaze plus pinch. |
| [Apple · Lock Screen spatial scenes](https://support.apple.com/guide/iphone/create-a-custom-lock-screen-iph4d0e6c351/27/ios/27) · [Apple · iOS 27](https://support.apple.com/guide/iphone/whats-new-in-ios-27-iphfed2c4091/27/ios/27) | Spatial lock screens give photos depth. iOS 27 adds adjustable Liquid Glass appearance, dual capture and contextual assistance. Siri AI is identified as beta. | Protect legibility. Let the owner set the visual intensity and keep it independent of animation quality. |
| [Apple · visionOS 27](https://support.apple.com/en-lamr/149067) · [Apple · visionOS 26](https://www.apple.com/newsroom/2025/06/visionos-26-introduces-powerful-new-spatial-experiences-for-apple-vision-pro/) | visionOS 27 describes a placeable Siri, look-to-speak, expressive voice controls and spatial model previews. Earlier spatial widgets and Personas make presence persistent. | Closest reference for an assistant that occupies a place. Save a chosen position and distinguish looking from issuing a command. |
| [Google · Android 17](https://blog.google/products-and-platforms/platforms/android/android-17-features/) · [Google · Material 3 Expressive motion](https://blog.google/products-and-platforms/platforms/android/material-3-expressive-android-wearos-launch/) · [Google · Gemini Live background actions](https://blog.google/innovation-and-ai/products/gemini-app/new-gemini-live-agent/) | Android 17 supports floating app bubbles and screen reactions. Material couples nearby motion to touch. Google describes a Gemini Live rollout where conversation can continue during tasks. | Make Genie interruptible. Put each real background job somewhere a person can retrieve it. |
| [Meta · Display glasses and Neural Band](https://about.fb.com/news/2025/09/meta-ray-ban-display-ai-glasses-emg-wristband/) · [Sony · DualSense](https://www.playstation.com/en-us/accessories/dualsense-wireless-controller/) · [Apple · Music Haptics](https://support.apple.com/guide/iphone/play-music-as-taps-textures-and-more-iphff2ceeb16/ios) | Wrist muscle signals, variable trigger resistance and music translated into taps show three ways to move interaction off the display. | Borrow the physical vocabulary first. Offer standard touch controls for every accessory-dependent action. |

**How to read the evidence.** The linked features are precedents. Each numbered experience below is a proposed Genie adaptation. A visual reference does not imply a reusable API, license, installed integration or available device. Huawei sources are mainland Chinese documentation translated in summary. Some examples are earlier foundations, specialist apps or experimental tools. Availability varies by region, hardware and rollout. The first ten are ranked by distinctiveness, reuse across the Top 40 and practical reach. The remaining ninety are grouped by purpose.

### Reuse the Pixel 10 for gentle sway

**Check the existing reference.** In Pixel wallpaper settings, open Wallpaper & style → Live effects → Photos, choose a photo, select Cinematic and enable “Add 3D motion to this photo.” Google documents Cinematic on Pixel 6 and later. Compare against this built-in effect on your device. Huawei explicitly describes the change of viewing angle with tilt. [Pixel · Cinematic motion and weather effects](https://support.google.com/pixelphone/answer/16517561) · [Huawei · Tilt-responsive 3D wallpaper](https://consumer.huawei.com/cn/support/content/zh-cn16120502/)

**Reuse the sensors and the 3D orb.** The public wallpaper instructions do not establish an embeddable Pixel effect. Genie already has a design for actual geometry, so it can use the phone’s orientation to change the view without estimating depth from a photograph. A camera-free illusion responds to rotation. It cannot tell that your head moved sideways while the phone stayed still.

| Mode | What drives the view | When to use it |
|---|---|---|
| Gentle sway | Relative device orientation, no camera | Everyday Genie, home scene and live wallpaper. A phone or paired pointer can also drive desktop previews. |
| Window tracking | Optional front-camera face position relative to a calibrated center | When the phone rests on a stand or a desktop user leans. Keep an ordinary pointer fallback. [MediaPipe · Face landmarks and expressions](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker) |
| Room placement | Rear camera, tracked pose, surface hit, anchor, optional lighting and depth | Explicit “put it on my desk.” Google lists Pixel 10 with Depth API support. Check live session capabilities and tracking quality before enabling occlusion. [ARCore · Supported devices and depth](https://developers.google.com/ar/devices) · [ARCore · Tracking and surfaces](https://developers.google.com/ar/develop/fundamentals) · [ARCore · Anchors](https://developers.google.com/ar/develop/anchors) · [ARCore · Depth](https://developers.google.com/ar/develop/depth) · [ARCore · Lighting](https://developers.google.com/ar/develop/c/lighting-estimation/developer-guide) |

#### Proposed motion settings for the first comparison

These are proposed settings for testing.

1. Read Android’s game rotation vector when available. Capture a neutral attitude at entry. Map the sensor axes to current display orientation, including landscape. Compute the relative rotation and use pitch and roll only. Ignore yaw drift. Recenter on rotation, return from background or an explicit reset. [Android · Game rotation vector](https://developer.android.com/develop/sensors-and-location/sensors/sensors_position) · [Android · Display coordinates](https://developer.android.com/develop/sensors-and-location/sensors/sensors_overview)
2. Ignore approximately 0.4° of tremor. Ease into full travel near 10–12° of tilt. Start with a camera offset that shifts the foremost visible glyphs by **0.6% of screen width**, about 6.5 pixels on a 1080-pixel-wide render. Compare 0.3%, 0.6% and 1.0% at the same viewing distance.
3. In full 3D, move the virtual viewpoint slightly around a fixed target and let perspective generate the depth. Keep the orb centered. Do not add a second full-screen translation. Let a delicate rim reflection follow the virtual light. Keep text, captions, touch targets and controls fixed.
4. Smooth orientation using frame-time-aware damping. Start near a 70 ms time constant. Apply touch immediately, independent of tilt smoothing. Freeze or reduce camera movement while dragging a precise control. Let the material settle once on release. A stationary phone should stay calm.
5. For the authored **2.5D stop-motion** version, move foreground glyphs, middle silhouette and distant dust at different rates. Try +6, +2 and −2 pixels at full tilt on a 1080-wide canvas. Draw character poses at 8–12 distinct poses per second while compositing layer movement at display cadence. Provide still and reduced-motion options.
6. Pause sensor work when hidden. On Android, a wallpaper service can present the ambient layer. Use the foreground Genie surface for full interaction. For an iOS app, use Core Motion relative attitude. Keep one renderer and adapt the input source. [Android · Live wallpaper lifecycle](https://developer.android.com/reference/android/service/wallpaper/WallpaperService.Engine) · [Apple · Core Motion](https://developer.apple.com/documentation/coremotion/getting-processed-device-motion-data)

**Reality check.** Compare on-device with no sway, the three strengths and camera-based placement. Test seated, walking, phone flat, landscape, one-handed typing, rapid interruptions and concurrent local speech. Record frame times, missed touches, voice dropouts, battery draw and whether people describe a solid object, a floating sticker or unwanted screen motion. Choose the smallest movement that still conveys depth. No device benchmarks were run for this report.

### The 100 interactions

**A · Software first** uses ordinary display, touch, audio, motion sensors or a standard desktop input. **B · Specialist** needs additional tracking, synthesis, media processing or connected-device integration. **C · Hardware dependent** needs particular accessories or spatial hardware for the full effect. These labels describe dependencies, not effort estimates. Haptics always depend on available actuators.


#### 1–10 · The ten signature interactions, in recommended order

| # | Genie experience | Path | Research precedent |
|---:|---|:---:|---|
| 1 | **A living window** Tilt the phone and a sliver of the orb’s far side comes into view. Its bright outer letters move farther than its core. The controls stay still. | A | [Huawei · Tilt-responsive 3D wallpaper](https://consumer.huawei.com/cn/support/content/zh-cn16120502/) · [Pixel · Cinematic motion and weather effects](https://support.google.com/pixelphone/answer/16517561) · [Android · Game rotation vector](https://developer.android.com/develop/sensors-and-location/sensors/sensors_position) |
| 2 | **Touch with weight** Press into jelly, pull out a neck of glyphs and release. One small tap lands exactly when the skin snaps back. | A | [Google · Material 3 Expressive motion](https://blog.google/products-and-platforms/platforms/android/material-3-expressive-android-wearos-launch/) · [Android · Haptic primitives and hardware support](https://developer.android.com/develop/ui/views/haptics/haptics-apis) |
| 3 | **A trail that becomes a tool** Trace an arc through the blob. The lit path becomes the edge of a waveform, a photo crop or a brush. The orb supplies the letters for the tool. | A | [Huawei · HarmonyOS 7](https://consumer.huawei.com/cn/harmonyos-7/) · [Huawei · HarmonyOS 6](https://consumer.huawei.com/cn/harmonyos-6/) |
| 4 | **Point and say “that one”** While speaking, point at a real object or screen region. Genie outlines the exact target before answering. Move the outline to correct it. | B | [Google · Gemini Live background actions](https://blog.google/innovation-and-ai/products/gemini-app/new-gemini-live-agent/) · [Google · Gemini Live camera highlights](https://blog.google/products-and-platforms/products/gemini/gemini-live-updates-august-2025/) |
| 5 | **Keep talking while wishes run** Send a job away mid-sentence. A small satellite tracks its real progress while the main orb keeps listening. Tap it to bring the result back. | A | [Google · Gemini Live background actions](https://blog.google/innovation-and-ai/products/gemini-app/new-gemini-live-agent/) · [Samsung · Now Bar](https://www.samsung.com/in/support/mobile-devices/how-to-use-the-now-bar-on-the-lock-screen-of-your-samsung-galaxy-device/) |
| 6 | **Grab here, release there** Close a hand around a photo on the PC. A glowing seed appears on the paired phone. Open your hand to unfold it there. Keep the source until receipt. | B | [Huawei · Air transfer](https://consumer.huawei.com/cn/support/content/zh-cn16090787/) · [MediaPipe · Gesture recognition](https://developers.google.com/edge/mediapipe/solutions/vision/gesture_recognizer) |
| 7 | **Walk inside a mistake** Say “show me why.” A real code trace becomes three scenes. Scrub to the first wrong value and touch it to reveal the responsible line. | A | [Python Tutor · Execution visualizer](https://pythontutor.com/visualize.html/visualize.html) · [Microsoft · Copilot Vision Highlights](https://www.microsoft.com/en-us/microsoft-copilot/blog/2025/06/12/copilot-vision-on-windows-with-highlights-is-now-available-in-the-u-s/) |
| 8 | **Become the character** Raise an eyebrow and the Pantheon character mirrors it in glyphs. Let the same performance drive a recorded lesson or a stream. | B | [MediaPipe · Face landmarks and expressions](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker) · [Apple · visionOS 26](https://www.apple.com/newsroom/2025/06/visionos-26-introduces-powerful-new-spatial-experiences-for-apple-vision-pro/) |
| 9 | **Hum something into existence** Hum a melody. A ribbon curls around Genie, becomes a loop and keeps playing as you say “slower, warmer, keep the ending.” | B | [Google · Pixel 10 features and Recorder music](https://blog.google/products-and-platforms/devices/pixel/google-pixel-10-ai-features-updates/) · [Ableton · Capture in Note](https://help.ableton.com/hc/en-us/articles/5953167728796-Capture-in-Note) |
| 10 | **Land on my desk** Say “come out here.” The orb passes through the edge of the screen into a camera view, settles above a detected desk and casts a soft contact shadow. | B | [ARCore · Supported devices and depth](https://developers.google.com/ar/devices) · [ARCore · Anchors](https://developers.google.com/ar/develop/anchors) · [ARCore · Lighting](https://developers.google.com/ar/develop/c/lighting-estimation/developer-guide) |

#### 11–20 · Light, matter and motion

| # | Genie experience | Path | Research precedent |
|---:|---|:---:|---|
| 11 | **A clean dismissal** Sweep away an alert. Its letters disperse along the swipe direction and rejoin the orb. Undo pulls those same letters back. | A | [Huawei · HarmonyOS 7](https://consumer.huawei.com/cn/harmonyos-7/) |
| 12 | **Light with a purpose** A band of light travels from the tool that produced a result to the object it changed. Failed work never gets the success flourish. | A | [Huawei · HarmonyOS 6](https://consumer.huawei.com/cn/harmonyos-6/) |
| 13 | **Time tucked into depth** Weave digits behind the orb’s outer rim. If a digit becomes hard to read, bring the whole clock forward. | A | [Huawei · HarmonyOS 7](https://consumer.huawei.com/cn/harmonyos-7/) · [Apple · Lock Screen spatial scenes](https://support.apple.com/guide/iphone/create-a-custom-lock-screen-iph4d0e6c351/27/ios/27) |
| 14 | **Compose around the person** Move a portrait under the home scene. Genie moves the controls clear of the face and keeps them clear after rotation. | A | [Samsung · One UI 9 interaction design](https://www.samsung.com/us/apps/one-ui/) |
| 15 | **Weather you can touch** Local rain beads on the surface. Drag a fingertip through it. The trail clears briefly, with an intensity control down to zero. | A | [Pixel · Cinematic motion and weather effects](https://support.google.com/pixelphone/answer/16517561) |
| 16 | **Travel through the calendar** Spin the orb through months. Seasonal glyphs sweep around its far side. A marked date comes to rest beneath your thumb. | A | [Huawei · HarmonyOS 7](https://consumer.huawei.com/cn/harmonyos-7/) |
| 17 | **A city inside a drop** Open weather to a miniature local skyline. Slide through the forecast and watch the light move across landmarks. Label illustrative scenery. | B | [Huawei · HarmonyOS 7](https://consumer.huawei.com/cn/harmonyos-7/) |
| 18 | **A connected surface** Pull one card and neighboring cards yield slightly. Each springs home from its current velocity when you let go. | A | [Google · Material 3 Expressive motion](https://blog.google/products-and-platforms/platforms/android/material-3-expressive-android-wearos-launch/) |
| 19 | **A readable glass dial** Turn one dial from luminous translucency to solid ink. Preserve the layout and contrast across bright wallpaper and dark rooms. | A | [Apple · iOS 27](https://support.apple.com/guide/iphone/whats-new-in-ios-27-iphfed2c4091/27/ios/27) |
| 20 | **A companion with secrets** Assign a nickname or phrase to a hidden pose. Whisper it and a little creature peeks out of the same character grid. | A | [Huawei · HarmonyOS 6](https://consumer.huawei.com/cn/harmonyos-6/) |

#### 21–30 · Spatial computing beyond the screen

| # | Genie experience | Path | Research precedent |
|---:|---|:---:|---|
| 21 | **Real objects in front** Move a mug across the camera. It hides the correct part of the orb when depth is reliable. Fade to a simple overlay when it is uncertain. | B | [ARCore · Depth](https://developers.google.com/ar/develop/depth) |
| 22 | **Light from the room** Walk from a window into warm light. The orb’s rim light changes direction and tint to match the scene. | B | [ARCore · Lighting](https://developers.google.com/ar/develop/c/lighting-estimation/developer-guide) |
| 23 | **Walk around a lesson** Place a model on a table. Walk behind it to inspect the back. If tracking breaks, offer repositioning instead of letting it slide away. | B | [ARCore · Tracking and surfaces](https://developers.google.com/ar/develop/fundamentals) · [ARCore · Anchors](https://developers.google.com/ar/develop/anchors) |
| 24 | **A place for your assistant** Pin Genie beside a monitor in a headset. Look toward it to talk, then return attention to work. A tap arms the phone equivalent. | C | [Apple · visionOS 27](https://support.apple.com/en-lamr/149067) |
| 25 | **Tools that stay where put** Leave the timer near the oven and the sheet music over a keyboard. Reopen the room and restore only confidently located tools. | C | [Apple · visionOS 26](https://www.apple.com/newsroom/2025/06/visionos-26-introduces-powerful-new-spatial-experiences-for-apple-vision-pro/) |
| 26 | **A personal horizon** Use a panorama of a favorite place as the scene around a focus session. Keep the horizon steady as the work surface moves. | B | [Apple · visionOS 27](https://support.apple.com/en-lamr/149067) |
| 27 | **Pull a model out of the desktop** Drag a 3D part off a paired monitor into a headset view. Rotate it at real scale and return edits to the original document. | C | [Apple · visionOS 27](https://support.apple.com/en-lamr/149067) |
| 28 | **See beneath the skin** Roll a dial from shaded model to wireframe to skeleton. Use the same fixed viewpoint so learners can compare layers. | A | [Apple · visionOS 27](https://support.apple.com/en-lamr/149067) |
| 29 | **A room-sized storyboard** Lift related cards off a board as a group, arrange them around you, then flatten the arrangement back into an ordered slide deck. | C | [Apple · visionOS 27](https://support.apple.com/en-lamr/149067) |
| 30 | **A photograph becomes a prop** Make a turntable model from one photo. Mark unseen sides as generated guesses. Use the prop in an explanation. | B | [Huawei · HarmonyOS 7](https://consumer.huawei.com/cn/harmonyos-7/) |

#### 31–40 · Hands, eyes and subtle commands

| # | Genie experience | Path | Research precedent |
|---:|---|:---:|---|
| 31 | **Meet the thumb** Offer a left or right reach zone. As the grip changes, move the next action toward that thumb only after release. | B | [Huawei · Grip-aware controls](https://consumer.huawei.com/cn/support/content/zh-cn16075323/) |
| 32 | **An open hand to pause** Hold a palm in an armed camera session. A ring fills, then playback pauses. Lower the hand to disarm. | B | [MediaPipe · Gesture recognition](https://developers.google.com/edge/mediapipe/solutions/vision/gesture_recognizer) |
| 33 | **A fist to hold a moment** Clench to freeze a coaching replay. Relax to resume from the same frame. Provide a keyboard hold equivalent. | B | [Samsung · Watch Universal Gestures](https://news.samsung.com/us/how-samsung-galaxy-watch-universal-gesture-features-enhanced-accessibility) · [MediaPipe · Gesture recognition](https://developers.google.com/edge/mediapipe/solutions/vision/gesture_recognizer) |
| 34 | **Two fingers, no screen** Double pinch on a supported wearable to advance the current recipe step while hands are busy. | C | [Samsung · Watch Universal Gestures](https://news.samsung.com/us/how-samsung-galaxy-watch-universal-gesture-features-enhanced-accessibility) |
| 35 | **Look to aim, pinch to choose** Brighten what the wearer looks at. Only a pinch selects it. Separate curiosity from commitment. | C | [Apple · Vision Pro gesture controls](https://support.apple.com/guide/apple-vision-pro/basic-gestures-and-controls-tan1e2a29e00/27/visionos/27) |
| 36 | **A head-controlled cursor** Calibrate a comfortable head range. Move a small halo across targets and dwell or use a switch to activate one. | B | [Apple · Accessible interaction](https://www.apple.com/accessibility/features/) |
| 37 | **Answer silently** Use supported earbud head gestures for yes or no on a low-risk prompt. Display the recognized choice with undo. | C | [Apple · AirPods gestures](https://support.apple.com/guide/airpods/use-controls-and-gestures-with-your-airpods-devb2c431317/27/web/27) |
| 38 | **Almost invisible controls** Use a compatible muscle-sensing wristband for tiny scroll and click gestures. Keep a ring dial or phone touchpad as the standard alternative. | C | [Meta · Display glasses and Neural Band](https://about.fb.com/news/2025/09/meta-ray-ban-display-ai-glasses-emg-wristband/) |
| 39 | **Flick away an interruption** A deliberate wrist flick on a paired watch dismisses a tip without ending the workout or changing the task. | C | [Apple · watchOS 26](https://www.apple.com/newsroom/2025/06/watchos-26-delivers-more-personalized-ways-to-stay-active-and-connected/) |
| 40 | **Touch devices to introduce them** Bring a phone to a paired display tag. A small matching ripple on both screens identifies the destination before a handoff. | B | [Huawei · HarmonyOS feature guide](https://consumer.huawei.com/cn/support/content/zh-cn16112033/) |

#### 41–50 · Sound as part of the interface

| # | Genie experience | Path | Research precedent |
|---:|---|:---:|---|
| 41 | **A voice with a location** Drag Genie from left to right. Pan its voice modestly with it. Keep a centered dialogue setting for maximum clarity. | A | [Samsung · Galaxy XR](https://www.samsung.com/us/xr/galaxy-xr/galaxy-xr/) · [Android · Spatial audio](https://developer.android.com/media/grow/spatial-audio) |
| 42 | **Sound that stays put** With compatible head tracking, turn away and hear the tutor remain near the board. Fall back to ordinary stereo. | C | [Apple · Spatial Audio and head tracking](https://support.apple.com/en-az/guide/airpods/-dev00eb7e0a3/web) · [Android · Spatial audio](https://developer.android.com/media/grow/spatial-audio) |
| 43 | **Tune the illusion to your ears** Play a short location game. Adjust stereo width and cue placement from the positions the listener actually hears. | A | [Sony · Personal 3D audio setup](https://www.playstation.com/en-us/support/hardware/3d-audio-ps5/) |
| 44 | **Make room for the human** When the user speaks during a reply, duck Genie immediately and cancel queued speech if interrupted. Resume only the relevant point. | A | [Apple · Conversation Awareness](https://support.apple.com/en-gw/104979) |
| 45 | **Pull a voice out of noise** Touch the speaker in a clip to audition clearer dialogue. Compare with the original at matched loudness. | B | [Samsung · Real-time Audio Eraser](https://news.samsung.com/us/feature-story-audio-eraser-galaxy-s26-series/) |
| 46 | **Direct the delivery** Change speech pace and expressiveness separately. Keep the same voice when moving from quiet explanation to excited celebration. | A | [Apple · visionOS 27](https://support.apple.com/en-lamr/149067) |
| 47 | **Two-language conversation** Show opposing caption lanes. Tap a phrase to hear it again or compare with the original while the conversation continues. | B | [Apple · AirPods translation](https://support.apple.com/guide/airpods/translate-in-person-conversations-dev9c215ca94/web) · [Samsung · One UI 9 rollout](https://news.samsung.com/global/samsung-begins-official-rollout-of-one-ui-9-bringing-the-latest-galaxy-experiences-to-more-devices) |
| 48 | **Captions that follow the moment** A live word highlight follows playback. Tap a caption to loop the difficult phrase and slow it down. | A | [Apple · Accessibility and captioning](https://www.apple.com/newsroom/2026/05/apple-unveils-new-accessibility-features-and-updates-with-apple-intelligence/) · [Apple · iOS 27](https://support.apple.com/guide/iphone/whats-new-in-ios-27-iphfed2c4091/27/ios/27) |
| 49 | **Different sound for different rooms** Save a quiet bedside mix and a clearer kitchen mix. Offer a visible switch before adapting automatically. | A | [Apple · Conversation Awareness](https://support.apple.com/en-gw/104979) |
| 50 | **Tell distance by ear** As a dragged object nears a valid destination, shorten the space between quiet tones. Lock with a single consonant chord. | A | [Samsung · Galaxy XR](https://www.samsung.com/us/xr/galaxy-xr/galaxy-xr/) · [Sony · DualSense](https://www.playstation.com/en-us/accessories/dualsense-wireless-controller/) |

#### 51–60 · Haptics, peripheral displays and ambient signals

| # | Genie experience | Path | Research precedent |
|---:|---|:---:|---|
| 51 | **Feel the bass line** Turn strong beats into scaled taps on supported phones. Let the listener feel rhythm while the screen is dark. | A | [Apple · Music Haptics](https://support.apple.com/guide/iphone/play-music-as-taps-textures-and-more-iphff2ceeb16/ios) · [Android · Haptic primitives and hardware support](https://developer.android.com/develop/ui/views/haptics/haptics-apis) |
| 52 | **A material library for touch** Give paper a dry tick, crystal a crisp click and jelly a rounded pulse. Test whether people can tell them apart eyes closed. | A | [Android · Haptic primitives and hardware support](https://developer.android.com/develop/ui/views/haptics/haptics-apis) · [Sony · DualSense](https://www.playstation.com/en-us/accessories/dualsense-wireless-controller/) |
| 53 | **Wind up a wish** Build a gentle vibration as a long press charges. Release at the threshold to launch a shortcut. Cancel by sliding out. | A | [Android · Haptic primitives and hardware support](https://developer.android.com/develop/ui/views/haptics/haptics-apis) |
| 54 | **Resistance you can learn from** Use supported adaptive triggers to demonstrate tension in a bow or stiffness in a spring. A visual gauge serves touchscreens. | C | [Sony · DualSense](https://www.playstation.com/en-us/accessories/dualsense-wireless-controller/) |
| 55 | **A dial with teeth** Scrub audio freely between markers. Feel a small detent only at beat boundaries, chapter starts or saved positions. | A | [Android · Haptic primitives and hardware support](https://developer.android.com/develop/ui/views/haptics/haptics-apis) |
| 56 | **A tiny second face** Reduce the orb to a few animated dots on a secondary display, watch or desktop tray. Preserve its listening and waiting poses. | A | [Nothing · Phone (3) launch release](https://prtimes.jp/a/?c=82566&f=d82566-43-fa7214e49bfcf207632cc2c753f7b01d.pdf&r=43#page=2) |
| 57 | **Turn over for quiet** An opt-in face-down gesture enters a silent focus scene. Show a subtle status on a paired display. Never start recording implicitly. | A | [Nothing · Phone (3) launch release](https://prtimes.jp/a/?c=82566&f=d82566-43-fa7214e49bfcf207632cc2c753f7b01d.pdf&r=43#page=2) |
| 58 | **A timer with a pulse** A thin ring follows real time around the compact orb. A single touch opens remaining time and controls. | A | [Samsung · Now Bar](https://www.samsung.com/in/support/mobile-devices/how-to-use-the-now-bar-on-the-lock-screen-of-your-samsung-galaxy-device/) |
| 59 | **A hint at the right moment** Surface the next relevant tool as one small mark at the edge of the current scene. Let ignored hints expire. | A | [Apple · watchOS 26](https://www.apple.com/newsroom/2025/06/watchos-26-delivers-more-personalized-ways-to-stay-active-and-connected/) |
| 60 | **A shared surprise** When two people deliberately pair theme previews, each contributes a color and both see a temporary hybrid creature. | A | [Huawei · HarmonyOS 6](https://consumer.huawei.com/cn/harmonyos-6/) |

#### 61–70 · Creation by performing

| # | Genie experience | Path | Research precedent |
|---:|---|:---:|---|
| 61 | **Save the riff you just played** In an active instrument session, capture recent note events retrospectively. No open microphone is needed. | A | [Ableton · Capture in Note](https://help.ableton.com/hc/en-us/articles/5953167728796-Capture-in-Note) |
| 62 | **Build a drum kit from the room** Record three taps on different surfaces. Each becomes a playable glyph with a distinct pitch and color. | B | [Ableton · Sampling in Note](https://help.ableton.com/hc/en-us/articles/5573865783452-Working-with-Samples-in-Note) |
| 63 | **Conduct a changing soundtrack** Blend several style prompts like mixer channels. Preserve the rhythm while changing the texture in real time. | B | [Google DeepMind · MusicFX DJ](https://deepmind.google/blog/new-generative-ai-tools-open-the-doors-of-music-creation/) |
| 64 | **Music that lands on the cut** Mark a video ending and one important hit. Suggest a musical rearrangement that preserves both. Audition the joins. | B | [Adobe · Remix](https://helpx.adobe.com/premiere/desktop/add-audio-effects/apply-audio-effects/remix-in-premiere.html) |
| 65 | **Edit speech by editing words** Cross out a sentence in the transcript. Play the splice immediately and restore the sentence with one gesture. | A | [Adobe · Text-based editing](https://helpx.adobe.com/premiere/desktop/edit-projects/edit-video-using-text-based-editing/overview-of-text-based-editing.html) |
| 66 | **Retouch by conversation** Say “warm the sky, leave the faces alone.” Show the affected region, then let a finger rub between before and after. | B | [Samsung · One UI 9 interaction design](https://www.samsung.com/us/apps/one-ui/) |
| 67 | **Choose the star after filming** Tap a dancer in recorded wide footage. Generate a follow crop with manual corrections wherever tracking wanders. | B | [Samsung · One UI 9 rollout](https://news.samsung.com/global/samsung-begins-official-rollout-of-one-ui-9-bringing-the-latest-galaxy-experiences-to-more-devices) |
| 68 | **A director beside the lens** Show a ghost frame for a suggested composition. Move until the guides meet. The person decides when to shoot. | B | [Pixel · Camera Coach](https://support.google.com/pixelcamera/answer/17367411) |
| 69 | **Narrate over anything** Record a reaction above a screen demonstration. Replace the camera bubble with a gesture-driven glyph avatar if preferred. | B | [Google · Android 17](https://blog.google/products-and-platforms/platforms/android/android-17-features/) |
| 70 | **Show both sides of the camera** Record the maker and the workbench together. Swap the large view at the exact instant a technique needs emphasis. | B | [Apple · iOS 27](https://support.apple.com/guide/iphone/whats-new-in-ios-27-iphfed2c4091/27/ios/27) |

#### 71–80 · Live teaching, exercise and play

| # | Genie experience | Path | Research precedent |
|---:|---|:---:|---|
| 71 | **A practice partner** Place a reference skeleton next to a live pose. Align by movement phase so a slower learner can compare the same instant. | B | [MediaPipe · Body pose](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker) · [Samsung · Watch running coach](https://news.samsung.com/global/new-features-on-one-ui-8-watch-help-users-build-healthier-habits) |
| 72 | **Turn a rep into a game action** A completed movement powers a jump in the existing workout game. A lost landmark pauses counting and allows correction. | B | [MediaPipe · Body pose](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker) |
| 73 | **A coach who waits for the gap** Time a brief personal cue for a rest interval. Choose spoken, haptic or silent feedback. Never talk over an instruction. | A | [Apple · watchOS 26](https://www.apple.com/newsroom/2025/06/watchos-26-delivers-more-personalized-ways-to-stay-active-and-connected/) |
| 74 | **A challenge built from a baseline** Use a chosen practice result to set the next game challenge. Let the person lower difficulty without losing progress. | A | [Samsung · Watch running coach](https://news.samsung.com/global/new-features-on-one-ui-8-watch-help-users-build-healthier-habits) |
| 75 | **Predict before the reveal** Stop a program just before a variable changes. Let the learner place a prediction beside the real value and run one step. | A | [Python Tutor · Execution visualizer](https://pythontutor.com/visualize.html/visualize.html) |
| 76 | **A guide that points** Instead of describing a menu path, illuminate the next real control. Recompute the target if the window moves. | A | [Microsoft · Copilot Vision Highlights](https://www.microsoft.com/en-us/microsoft-copilot/blog/2025/06/12/copilot-vision-on-windows-with-highlights-is-now-available-in-the-u-s/) |
| 77 | **A lesson on your workbench** Point the camera at a toolkit. Ask which part the lesson means. Trace its outline and offer alternate matches if uncertain. | B | [Google · Gemini Live camera highlights](https://blog.google/products-and-platforms/products/gemini/gemini-live-updates-august-2025/) |
| 78 | **Learn a song by sound** Reveal pronunciation under a selected lyric, then meaning, then a timed practice loop using licensed or user-provided material. | A | [Apple · Music translation and AutoMix](https://www.apple.com/newsroom/2025/06/apple-services-deliver-powerful-features-and-intelligent-updates-to-users-this-fall/) |
| 79 | **A book becomes a lesson** Flatten a photographed curved page, highlight the chosen paragraph and turn it into a narrated diagram linked back to the scan. | B | [Samsung · One UI 9 rollout](https://news.samsung.com/global/samsung-begins-official-rollout-of-one-ui-9-bringing-the-latest-galaxy-experiences-to-more-devices) |
| 80 | **A story that answers questions** Pause a chapter and ask who a character is. Rebuild the relationships using only pages already read. | A | [Huawei · HarmonyOS 7](https://consumer.huawei.com/cn/harmonyos-7/) |

#### 81–90 · Work that feels like a continuous conversation

| # | Genie experience | Path | Research precedent |
|---:|---|:---:|---|
| 81 | **Design your own morning briefing** Ask for three cards in a chosen order. Edit the content of each directly. Keep the layout stable tomorrow. | A | [Samsung · One UI 9 rollout](https://news.samsung.com/global/samsung-begins-official-rollout-of-one-ui-9-bringing-the-latest-galaxy-experiences-to-more-devices) |
| 82 | **The next object appears** While drafting a reply, surface the exact photo or appointment being discussed as a draggable suggestion with its source. | A | [Samsung · One UI 9 rollout](https://news.samsung.com/global/samsung-begins-official-rollout-of-one-ui-9-bringing-the-latest-galaxy-experiences-to-more-devices) · [Google · Pixel 10 features and Recorder music](https://blog.google/products-and-platforms/devices/pixel/google-pixel-10-ai-features-updates/) |
| 83 | **Shrink any task into a bubble** Collapse a working tool into a floating orb and restore its exact selection, playhead and unsaved edits. | A | [Google · Android 17](https://blog.google/products-and-platforms/platforms/android/android-17-features/) |
| 84 | **A meeting becomes a table** Assemble decisions, owners and dates from recorded speech. Tap any cell to hear the supporting moment. | A | [Samsung · One UI 9 rollout](https://news.samsung.com/global/samsung-begins-official-rollout-of-one-ui-9-bringing-the-latest-galaxy-experiences-to-more-devices) |
| 85 | **A creative invitation** An upcoming event suggests a blank cover, palette or greeting. One tap starts the design. Nothing is sent automatically. | A | [Samsung · One UI 9 rollout](https://news.samsung.com/global/samsung-begins-official-rollout-of-one-ui-9-bringing-the-latest-galaxy-experiences-to-more-devices) |
| 86 | **Tabs gather into topics** Pull scattered research pages into labeled clusters. Pin a page across clusters and recover the original order. | A | [Apple · iOS 27](https://support.apple.com/guide/iphone/whats-new-in-ios-27-iphfed2c4091/27/ios/27) |
| 87 | **Pick up a conversation in place** Reopen the exact selected object, question and answer from yesterday. Continue on another paired screen. | A | [Apple · visionOS 27](https://support.apple.com/en-lamr/149067) · [Apple · iOS 27](https://support.apple.com/guide/iphone/whats-new-in-ios-27-iphfed2c4091/27/ios/27) |
| 88 | **Let the call end first** End the voice session while a local task continues. Receive a quiet result card with evidence, remaining issues and resume. | A | [Google · Gemini Live background actions](https://blog.google/innovation-and-ai/products/gemini-app/new-gemini-live-agent/) |
| 89 | **Replay what Genie actually did** Scrub through recorded tool actions and changed artifacts. Offer restoration where a version exists. Label simulated steps separately. | A | [Samsung · One UI 9 interaction design](https://www.samsung.com/us/apps/one-ui/) |
| 90 | **Copy something and watch it become useful** With an explicit paste, turn an address into a route preview or a foreign paragraph into paired text without leaving the document. | A | [Huawei · HarmonyOS 7](https://consumer.huawei.com/cn/harmonyos-7/) |

#### 91–100 · A world built for one person

| # | Genie experience | Path | Research precedent |
|---:|---|:---:|---|
| 91 | **A working miniature of home** Tap a room in a 3D floor plan to reveal connected lights and speakers. Show device acknowledgments before the miniature changes state. | B | [Samsung · SmartThings 3D Map View](https://news.samsung.com/global/samsung-launches-3d-map-view-feature-based-on-smartthings-and-ai) |
| 92 | **A single wish changes the room** “Practice mode” brings up sheet music, sets a supported light scene and arms the metronome. Report each part that succeeded. | B | [Apple · visionOS 27](https://support.apple.com/en-lamr/149067) |
| 93 | **Playlists by intention** Ask for music for a task, a duration and a desired ending. Show the energy curve and let a fingertip reshape it. | A | [Huawei · HarmonyOS 7](https://consumer.huawei.com/cn/harmonyos-7/) |
| 94 | **A seamless change of mood** Line up compatible beats across tracks. Show their overlap as two ribbons. Let the listener peel them apart for a hard cut. | A | [Apple · Music translation and AutoMix](https://www.apple.com/newsroom/2025/06/apple-services-deliver-powerful-features-and-intelligent-updates-to-users-this-fall/) |
| 95 | **A signature made of living letters** Turn a chosen name into a glyph monogram that stretches into the orb when the workspace opens. | A | [Huawei · HarmonyOS 6](https://consumer.huawei.com/cn/harmonyos-6/) |
| 96 | **A theme that speaks your language** Build a coordinated type, color and motion preview from a short description. Export only declarative cover settings for community sharing. | A | [Huawei · HarmonyOS 7](https://consumer.huawei.com/cn/harmonyos-7/) |
| 97 | **One wish across sizes** Move from a small phone to a monitor. The same object opens outward into controls instead of restarting in a different app. | A | [Samsung · One UI 9 interaction design](https://www.samsung.com/us/apps/one-ui/) |
| 98 | **A shared object in the same room** Let two people rotate one lesson model together. Give each a distinct pointer and a personal viewing angle. | B | [Apple · visionOS 26](https://www.apple.com/newsroom/2025/06/visionos-26-introduces-powerful-new-spatial-experiences-for-apple-vision-pro/) |
| 99 | **A different home for each mode** Pair a focus setting with an orb material, voice, visible tools and interruption rules. Restore the last scene on exit. | A | [Apple · Lock Screen spatial scenes](https://support.apple.com/guide/iphone/create-a-custom-lock-screen-iph4d0e6c351/27/ios/27) |
| 100 | **Teach Genie a personal ritual** Demonstrate a sequence once. Genie plays it back as editable scenes. Correct a step, test with sample inputs and name the reusable wish. | A | [Huawei · HarmonyOS 7](https://consumer.huawei.com/cn/harmonyos-7/) · [Google · Gemini Live background actions](https://blog.google/innovation-and-ai/products/gemini-app/new-gemini-live-agent/) · [Python Tutor · Execution visualizer](https://pythontutor.com/visualize.html/visualize.html) |

## 3. Genie Presence

**Keep one continuous conversation. Move the visible character.** HIVE can stay on the home PC while a phone tracks a shoulder, a laptop draws the same character and a tiny clock display plays a few frames. Give the user one place to look and one voice to follow. Show the actual computer doing the work in the optional details view.

Fit scores reflect usefulness for this particular experience, not measured software quality.

### The experience to prove

You are walking home. In the selfie view Genie sits on your left shoulder. It leans into the turn when you change direction. You switch sides with a tap. It ducks behind your head and peeks out on the right. You say “Remember the clock I wanted to fix?” It turns toward you and answers without stopping your music longer than necessary.

At home, switch to the rear camera. The same little figure grabs the edge of the phone preview. Point at the clock. Genie looks at it, compresses into a bright bead, then springs across the view. On a plain clock it reappears through the phone. With a paired pixel strip, it lands on the physical clock where anyone can see it.

“Looks like it’s twelve minutes slow. Want me to walk you through the buttons?” If it has a real control path, Genie can act within the user’s permissions, then read the result again. If it only has a camera, it can diagnose and guide. The delightful fiction is where Genie lives. The result must be real.

### Three discoveries that change the build

1. **Deskflow already has the trigger.** The [1.27.0 release notes](https://github.com/deskflow/deskflow/releases/tag/v1.27.0) include [merged change 9564](https://github.com/deskflow/deskflow/pull/9564) for running a command when entering or leaving a computer. Connect that command to a small local Genie event adapter. Test the exact installed version. The hook establishes a crossing. Do not assume it supplies direction, velocity or a cursor coordinate.
2. **A tiny display can perform locally.** [PixelIt’s API](https://pixelit-project.github.io/api.html) supports bitmap animation, RGB565 frames, playback delay and forward/backward playback. Its documented ESP32 budget can fit up to 40 full 32×8 frames before transport and memory constraints. A six-frame sleeping animation is enough for a convincing visit.
3. **Selfie mode needs its own camera experience.** [Apple AVCam](https://developer.apple.com/documentation/avfoundation/avcam-building-a-camera-app) and [LockedCameraCapture](https://developer.apple.com/documentation/LockedCameraCapture/Creating-a-camera-experience-for-the-Lock-Screen) support a Genie camera and quick entry from supported controls. I found no public API to insert this layer into Apple’s stock Camera preview. Provide a recognizable Genie Camera control in the same convenient spot. [Apple’s extension guidance](https://developer.apple.com/videos/play/wwdc2024/10204/) restricts network access while locked. Render a local greeting there and continue connected conversation in the unlocked app.

### Acquisition shortlist

Prioritize existing HIVE providers that already work. Adopt the components below only where a gap exists. A score of 10 means a direct match with a practical integration path. A 7 or 8 indicates a narrower role, more integration work or an alternative to another candidate. “Study” means learn from the interaction before deciding whether to reuse code.

| Fit | Project and license signal | What to take | Limit or decision |
|---|---|---|---|
| 10 | [MediaPipe](https://github.com/google-ai-edge/mediapipe) and [samples](https://github.com/google-ai-edge/mediapipe-samples) • Apache-2.0 | Shared pose, landmarks, masks and gesture inputs for shoulder mode, workouts and characters | Test upper-body selfies separately from full-body exercise. Check chosen model terms. |
| 10 | [Deskflow](https://github.com/deskflow/deskflow) • GPL-2.0 repository label | Real computer enter/exit commands on supported desktops | Optional external integration. Phones use the Genie client. Keep HIVE independent of input forwarding. |
| 10 | [PixelIt](https://github.com/pixelit-project/PixelIt) • MIT | Physical pixel face, REST/MQTT/WebSocket commands and local animation | Requires compatible display hardware. An unmodified segmented clock cannot run its firmware. |
| 10 | [Three.js](https://github.com/mrdoob/three.js) • MIT | Existing web orb, material changes, clipping, morphs and [animation blending](https://threejs.org/manual/en/animation-system.html) | Reuse the same assets and timing across clients. Keep one active rendering engine per surface. |
| 9.5 | [multipleWindow3dScene](https://github.com/bgstaal/multipleWindow3dScene) • MIT | Closest visual study for one scene extending beyond browser windows | Its localStorage synchronization is a same-browser example. Replace the transport for separate machines. |
| 9.5 | [Helju DesktopPet](https://github.com/Arvinth-Krishna/Helju_DesktopPet) • MIT | Window-edge walking, dragging and click-through desktop behavior | Study Windows geometry and input handling. Use original Genie visuals. |
| 9.5 | [MetalPetal](https://github.com/MetalPetal/MetalPetal) • MIT core | GPU compositing for iPhone video, masks and contact shadows | Examples carry separate terms. Compare with direct Metal rendering before adding a dependency. |
| 9 | [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) • Apache-2.0 | Local speech detection, recognition and voice synthesis for low-connectivity days | Benchmark one voice and language on the intended phones. Weights vary. |
| 9 | [Pipecat](https://github.com/pipecat-ai/pipecat) • BSD-2-Clause | Interruptible audio and [turn handling](https://github.com/pipecat-ai/docs/blob/main/pipecat/learn/speech-input.mdx) | Use as a media pipeline or reference. HIVE retains job ownership. |
| 9 | [OpenCV](https://github.com/opencv/opencv) • Apache-2.0 for current core | [ArUco fiducials](https://github.com/opencv/opencv/blob/5.x/doc/tutorials/objdetect/aruco_detection/aruco_detection.markdown), clock rectification and display crops | A small removable marker next to a reflective clock is easier to track than changing digits. |
| 9 | [Home Assistant Core](https://github.com/home-assistant/core) • Apache-2.0 | [Device events and service calls](https://developers.home-assistant.io/docs/api/websocket/) for connected objects | Check each integration’s exposed controls. A device name alone proves nothing. |
| 9 | [Eclipse Mosquitto](https://github.com/eclipse-mosquitto/mosquitto) • [license](https://github.com/eclipse-mosquitto/mosquitto/blob/master/LICENSE.txt) | Lightweight MQTT bridge for tiny displays | Reuse an existing broker if available. Expire transient commands so reconnects never replay old arrivals. |
| 8.5 | [MindAR](https://github.com/hiukim/mind-ar-js) • MIT | Web image tracking to attach Genie to a printed object or detailed clock surround | Avoid targeting a blank shiny face or moving digits. Test low light and oblique angles. |
| 8.5 | [ssocr](https://github.com/auerswal/ssocr) • GPL-3.0 | Specialized seven-segment digit reader on the PC | Feed one corrected row, handle colon and status icons separately. Do not infer alarm settings from the time. |
| 8.5 | [PixiJS](https://github.com/pixijs/pixijs) • MIT | Optional layered 2.5D renderer for thin web clients | Export a pose atlas first. Skip the engine if the existing renderer handles sprites. |
| 8.5 | [LiveKit Swift](https://github.com/livekit/client-sdk-swift) • Apache-2.0 | [Realtime audio processing](https://github.com/livekit/client-sdk-swift/blob/main/Docs/audio.md) and mobile media transport | Add only for a measured streaming need. Local animation should survive a dropped media link. |
| 8 | [Tauri](https://github.com/tauri-apps/tauri) • MIT or Apache-2.0 | Lightweight desktop host and [window controls](https://docs.rs/tauri/latest/tauri/window/struct.WindowBuilder.html) | Keep an existing shell if it already supports transparent windows and selective input. |
| 8 | [llama.cpp multimodal](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md) • MIT core | On-demand scene analysis for a selected frame | Prefer the already running local model provider if it accepts images. Verify the model separately. |
| 8 | [ESPHome animation](https://esphome.io/components/image/animation/) • [split runtime and tooling terms](https://github.com/esphome/esphome/blob/dev/LICENSE) | Preloaded animation loops on a compatible custom clock display | Alternative when the hardware is already managed by ESPHome. |
| 8 | [MapMap](https://github.com/mapmapteam/mapmap) • GPL-3.0 | Project a mapped animation onto a clock housing or nearby wall | Needs a physical projector, a fixed viewpoint and suitable light. Test compatibility before adopting. |
| 7.5 | [DisplayMesh](https://github.com/displaymesh/displaymesh) • Apache-2.0 | Evaluate extending a desktop to a spare tablet or browser | Screen streaming costs more bandwidth than an ID and local loop. Verify driver and OS support independently. |
| 7 | [libdatachannel](https://github.com/paullouisageneau/libdatachannel) • MPL-2.0 | Optional WebRTC data or media path for native peers | Start with the existing local connection. Do not ship two transports for the same job. |

**Further design studies.** [HuddleLamp](https://doi.org/10.1145/2669485.2676584) explores spatial relationships between nearby displays. [HuggingSnap](https://github.com/huggingface/HuggingSnap) demonstrates compact visual understanding on iPhone. Its repository license was not established in this review, so use it as a behavioral reference. [RoomAlive Toolkit](https://github.com/microsoft/RoomAliveToolkit) illustrates calibrated projection. None is required for the first build.

The license column records repository signals, not distribution clearance. Pin exact revisions, inspect the actual file licenses and preserve notices. Review models, voices, fonts, examples, drivers and assets separately. Apple frameworks are platform dependencies.

### A companion that stays on the chosen shoulder

#### Tracking, drawing and recording

Use the same input contract on iOS and Android. On iPhone compare [Apple Vision body pose](https://developer.apple.com/documentation/vision/detecting-human-body-poses-in-images) with [MediaPipe’s iOS implementation](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker/ios). The [landmark guide](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker) identifies 11 as anatomical left shoulder and 12 as right, with optional person masks. Start with MediaPipe for cross-platform reuse. Let the existing exercise tracker supply the data if it already meets the need.

1. **Choose once.** Offer “my left”, “my right” and a visual tap on either shoulder. Save anatomical side per profile. Apply [preview mirroring](https://developer.apple.com/documentation/avfoundation/avcaptureconnection/isvideomirrored), orientation, crop and scale exactly once. Test the unmirrored recording separately. Make clean capture and capture with Genie explicit choices.
2. **Fit the body.** Map both joints into displayed pixels. Let D be shoulder span, u point from the opposite shoulder toward the selected joint S, and n be the perpendicular pointing toward the head. Start the foot contact at S − 0.06D × u + 0.05D × n. Set height near 0.30D, clamped for framing. Tune against the actual shoulder contour. These are proposed starting values.
3. **Separate contact from acting.** Keep the foot or blob base attached. Smooth the anchor with an adaptive filter such as [MediaPipe’s One Euro implementation](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/calculators/util/landmarks_smoothing_calculator_utils.cc). Give the upper body a softer spring. A step makes the top lag, while the feet stay put. Do not apply full phone sway a second time over camera motion.
4. **Let real things pass in front.** Use [hair, skin and clothing masks](https://developers.google.com/edge/mediapipe/solutions/vision/image_segmenter) near the attachment and a narrow contact shadow. Do not cut out Genie with the entire person mask. Use front and back layers for a convincing hop behind the head. Masks alone cannot resolve exact arm depth. Where ambiguous, use a brief stylized dissolve.
5. **Protect identity.** Lock onto the initial wearer using position continuity and an explicit tap if ambiguous. Never jump to a passerby. If one shoulder vanishes, hold its last reliable offset briefly. If framing stays tight, cling to the screen edge. Return with a small hop only after stable reacquisition.
6. **Stay responsive.** Try 15–24 tracking updates per second, interpolated to display cadence. Keep only the latest frame when inference is busy. If the phone heats up, reduce mask frequency and detail first, then use authored 8–12 pose-per-second 2.5D acting over smoothly tracked contact. Measure on hardware.
7. **Handle the camera closing.** Stop camera processing when the foreground view ends. [iOS limits background camera use](https://developer.apple.com/documentation/avfoundation/averror-swift.struct/code/deviceisnotavailableinbackground). An intentionally active, supported voice session may continue separately. Reopen with the saved side and conversation, then reacquire the shoulder.

#### Make the commentary feel earned

**Three independent rhythms** keep motion cheap and speech relevant. Local animation continuously follows movement. A small event detector checks for meaningful changes. Only a selected observation reaches a vision model or the conversation planner. A tilt, step or blink rarely deserves a sentence.

| Situation | Physical behavior | Example response |
|---|---|---|
| You start walking | Shift weight, steady the feet and glance ahead | Silence |
| You speak over Genie | Stop playback and mouth motion together, turn to listen | Wait for the new request |
| You say “look at this” while using selfie mode | Gesture toward the camera switch | “Show me what you’re seeing.” |
| A new clock fills the rear view | Lean forward, wait for a stable crop | “Is this the one that keeps losing time?” only if that detail was actually remembered |
| The clock is partly obscured | Squint and point toward the unreadable area | “I can see the hour. The minutes are catching glare.” |
| A task finishes during conversation | Give a small wave and hold the result | Wait for a pause unless the result was explicitly urgent |
| The link disappears | Settle into local idle | “I lost the connection.” once, only when relevant |

A selfie camera mainly sees the wearer and what is behind them. Never narrate the unseen path ahead. Provide **Quiet, Occasional and Conversational** settings plus a plain “just hang out” command. Prefer an earbud for private replies. Keep one speaking device, duck playback on interruption, suppress echo and discard comments whose subject has left view. While walking, prioritize hands-free interaction.

**When away from the home PC.** Keep shoulder tracking, reactions and cached poses local. If a paired remote connection is already available, send a selected crop or an event for heavier work. Otherwise use a tested local speech or vision model, or stay in companion-only mode. Do not silently assume home Wi-Fi follows the user. Do not retain bystander footage or send a continuous camera feed by default.

### Moving the mind without moving the model

HIVE owns the ongoing session, memory, verified tools and task queue. Each paired client advertises what it can show, hear, say and control. A phone can be the microphone while the clock is the face and the PC executes. One session ID survives the trip. A device capable only of pixels gets an animation, never conversation history.

| Destination | Send | Execute there |
|---|---|---|
| Full desktop or phone | Session reference, role, current expression, entry geometry, animation phase and optional speech position | Local rendering, permitted inputs and selected tools |
| Browser, TV or old tablet | Cached asset ID, theme, scene, progress and a timestamp | Draw a sprite or WebGL scene while connected |
| Pixel display | Small verified bitmap sequence or named local animation, delay and return state | Play a loop and restore normal clock mode |
| Ordinary physical object | Object identifier and pose to the viewing phone or projector | The viewer draws the illusion. The object receives nothing. |

#### Reliable handoff

Use a paired, authenticated local channel. Keep the existing HIVE connection where possible. MQTT is useful for tiny displays. Commands should use known scene IDs and a fixed local bridge. Never let a network animation message become arbitrary shell input.

1. **Prepare.** The user drags, throws, points or crosses an enabled Deskflow boundary. Assign a unique transfer ID and a monotonically increasing session revision. The source keeps control while the target loads a compatible scene.
2. **Ready.** A capable target reports the asset it can render, entry edge and first-frame readiness. A simple clock may acknowledge only receipt. Keep that lower evidence level visible to the coordinator.
3. **Cross.** Use one trajectory, exit height, direction and shared time reference. Schedule the first visible destination frame after the last visible source frame, except when intentionally drawing the two clipped halves of one object. For unknown layouts, use a dissolve or a portal instead of guessing physical direction.
4. **Commit.** The coordinator assigns the new visible host and a single audio owner. The same task ID keeps running. A silent clock can borrow the phone’s voice. Clients ignore duplicates and older revisions. A transfer never repeats the underlying task.
5. **Recover.** Before commit, a failed destination causes the source to pull Genie back. After commit, reconnect to the coordinator’s latest state. Expire stale ownership and stop speech on disconnected clients. A cached pixel loop must return to ordinary clock mode through a tested local timer or watchdog.

Proposed message sent between trusted Genie clients, with no raw prompt or private memory:

```json
{
  "type": "presence.prepare",
  "transfer": "trip-074",
  "revision": 42,
  "session": "local-session-7",
  "from": "office-pc",
  "to": "bedside-display",
  "scene": "glyph.perch.v1",
  "entry": {"edge": "left", "heightFraction": 0.58},
  "phase": 0.32,
  "audioOwner": "phone",
  "jobRef": "clock-check-19",
  "expiresInMs": 2500
}
```

Translate this into the destination’s own protocol. PixelIt does not understand this example directly. The expiry is for a stale arrival message only. It never stops the underlying work.

#### The visual language of escaping the screen

| Movement | Animation direction | Where it works |
|---|---|---|
| Squeeze through | Press against the bezel, flatten, leak three glyphs through, then pull the rest after them | Adjacent desktops |
| Bridge the gap | Two clipped views of the same mesh, with an invisible strip representing the monitor bezels | Calibrated side-by-side displays |
| Hook and vault | Catch a window title bar, pendulum once and leap onto the next window | Windows desktop |
| Slip behind glass | Front letters peel away while the core appears behind the camera preview, then lands on the shoulder | Entering selfie mode |
| Shoulder switch | Crouch, travel behind the head with a moving sound cue, peek over the other side | Selfie mode |
| Catch a throw | Collapse into a moving point and stretch back along the same velocity vector on receipt | Phone to TV |
| Change resolution | Remove glyph detail in stages until the last silhouette matches the first 8×8 frame | Desktop to pixel clock |
| Borrow a shadow | Land feet first, then tighten a soft shadow to the surface as tracking settles | Camera AR or calibrated projection |
| Rebound | Miss the destination, catch the source edge and climb back with an apologetic shrug | Failed or cancelled transfer |
| Leave a calling card | Leave one quiet, hollow marker at the source that summons Genie back | Distant rooms |

For adjacent displays, configure left/right order, physical height, vertical offset, scale and bezel gap. Map the crossing in physical coordinates where known. Use a normalized edge fraction otherwise. For the first trial, compare a 250–400 ms crossing with a slower playful vault. Do not make Genie follow every mouse crossing unless the user chooses that behavior. A purposeful drag or “come with me” is a better default.

### The alarm clock experiment

#### Choose the display path before writing a driver

| What you actually have | Where Genie appears | Visible without the phone? | What can change |
|---|---|---|---|
| Traditional fixed seven-segment clock | Camera overlay locked to the housing | No | Read visible digits and guide the user. Hidden firmware and alarm state remain unknown. |
| Same clock plus a spare phone or small tablet | A borderless companion page docked immediately above or beside the digits | Yes, while that screen is on | Local animation and PC-backed voice. The old clock remains independent. |
| Same clock plus compatible LED matrix | Thin removable strip on the casing | Yes | The strip can react, show appointment cues and loop poses. Separate integration is needed to control the clock. |
| Same clock plus a fixed projector | Matte area of the casing, wall or small removable card | Yes, in suitable light | Projection only. Avoid washing out the original digits. |
| Smart clock or display with a documented interface | Its own display if custom graphics are supported | Yes, if the device permits | Only the documented display and control functions. A time-setting API and a bitmap API are separate capabilities. |

**Best first experiment using existing equipment.** Put the old clock within the PC webcam’s field of view. Place a spare phone immediately behind the top edge, showing a black full-screen page with a tiny ivory glyph creature. Drag the desktop orb toward a thumbnail of the clock. When the phone confirms it can draw, drop the orb behind the monitor edge. Let the creature climb up from the clock’s top edge on the phone. Close the camera preview. If everyone in the room can still see Genie, the physical illusion works. A single-phone version can demonstrate the AR visit without the second device.

#### Read, reason, act, verify

1. **Locate.** Select the clock once. Track a removable marker on the case or a textured surrounding feature. Calibrate a rectangle for the digits. Keep the display crop separate from the location used to draw Genie.
2. **Read.** Perspective-correct the rectangle, handle light-on-dark or dark-on-light, separate the colon, and compare readings across frames to reduce glare, refresh bands and partially lit segments. Reject impossible times. Confirm AM/PM, timezone and display mode before comparing. Use a clean camera frame captured before drawing the overlay.
3. **Explain.** Compare the visible time with the selected trusted reference at capture time. A single difference is an offset. Claim drift only after repeated evidence over time. A clock showing 7:30 could be in alarm-setting mode.
4. **Choose the actual intervention.** With a connected device, look up its advertised actions. With physical buttons, use a verified model-specific guide and have the person press them. A PC can provide a separate backup reminder when requested. Never describe that reminder as an alarm saved on the old clock.
5. **Check again.** Read the resulting display or query the actual device. A matching clock face verifies displayed time only. Verify alarm time and enabled state separately. Preserve the original independent alarm during the demonstration.

#### A practical pixel performance

For a 32×8 strip, put an 8×8 creature on the left and reserve the remainder for a simple cue or time if the layout supports it. Design a persistent asymmetric curl and one bright eye so the silhouette remains recognizable at eight pixels. Use the same accent color and timing as the large orb.

| Scene | Suggested frames | Playback |
|---|---:|---|
| Arrive | 6 | A point enters, overshoots and settles once |
| Perch | 6 | Slow breathing with a held final pose |
| Listen | 4 | Curl turns toward the voice input |
| Work | 8 | One orbiting dot only while work is active |
| Verified | 5 | One upward bounce after a real result |
| Leave | 6 | Unfold toward the handoff edge and restore time |

[PixelIt’s frame table](https://pixelit-project.github.io/api.html) gives 160 frames at 8×8 or 40 at 32×8 on ESP32/ESP32-C3, and 28 or 7 respectively on ESP8266. Six 8×8 RGB565 frames are 768 raw bytes. Six 32×8 frames are 3,072 raw bytes. JSON encoding, transport overhead and free memory affect actual limits. Send one short state at a time. Check the firmware’s automatic clock fallback and confirm it survives a lost network. PixelIt’s forced display duration alone does not restore a previous scene. Do not assume named clip storage or one-shot playback without verifying the selected firmware.

## 4. Integration and verification

### Recommended build order

The ability numbers refer to Part 1. Interaction numbers refer to Part 2. This sequence combines the three plans so each demonstration reuses the previous work.

| Stage | Demonstration | Abilities | Interactions | Evidence |
|---|---|---|---|---|
| 1 | Tilt, squeeze and release the orb. Turn a photo edit into a reusable batch tool. | 3, 7–10, 34 | 1–3, 18, 66 | Touch works with models unloaded. Both animation styles preserve the same controls. An interrupted batch resumes without duplicate exports. |
| 2 | Hum a loop, edit it by voice and keep it playing while switching tasks. | 2, 5, 31–33 | 5, 9, 44, 51, 61 | Interrupt speech and dismiss the waveform without losing the edit or playhead. |
| 3 | Move Genie between PC and phone, then onto the chosen shoulder. | 11–13, 37, 38 | 6, 8, 31–33, 97 | One voice and one task survive the crossing. Test a failed transfer, mirrored recording and tracking loss. |
| 4 | Put Genie on a clock through the camera, then on a spare display. | 4, 10, 38, 39 | 10, 21–23, 91 | Distinguish what the camera saw, what the display played and what the device actually changed. |
| 5 | Replay a miscounted workout rep, explain the code and test a correction. | 6, 14–18, 29, 30 | 7, 71–76 | A recorded example shows the error. The correction passes new examples and preserves past scores. |
| 6 | Finish a workday, plan meals and create a family video. Share only the visual cover. | 1, 19–28, 35, 36, 40 | 64–70, 81–90, 96, 100 | Personal settings survive device changes. A second profile sees no private work, household history or connected credentials. |

### Product acceptance scenarios


1. **One task becomes a tool.** Extend the existing resize-and-export plan with interruptible voice, both animation paths, visual before/after, batch reuse, restart recovery and a shareable cover.
2. **One movement becomes a game and a lesson.** Connect the existing workout to tracking, live cues, scoring, visual replay and a code explanation. Test tracking loss, manual correction and camera-off use.
3. **One workday becomes easier.** Turn meeting notes into a sourced brief, spreadsheet, presentation and scheduled follow-up draft. Change one fact and update dependent outputs.
4. **One household gets a personal week.** Combine meals, shopping, MOM discovery, workouts and music. Switch profiles and verify that private records stay separate.
5. **One creative project crosses devices.** Assemble pictures, generated artwork, voice and music into a video. Resume on a second device and share only its cover.

Map every smaller capability to one or more ranks, its provider, user-visible result, offline behavior and latest evidence. Track proposed, connected, demonstrated and repeatably verified separately. Measure time saved, corrections needed, successful interruption and recovery, independent learning on a new example and unwanted interruptions. Reward the system for helping people finish and leave.

### Shared engineering work


| Order | Demonstration | Reusable work | Top 40 abilities |
|---|---|---|---|
| 1 | Pick up, squeeze, speak, interrupt, resume | Relative camera, glyph materials, haptic timing, local speech state and an interruptible transition | 2, 3, 4, 9 |
| 2 | Hum a tune, edit by voice, feel the beat and switch to another task | Timed events for sound, waveform, tactile accents and persistent job state | 7, 31, 32, 33 |
| 3 | Grab a photo from the PC, open on the phone and place it on a desk | Shared object identity, delivery acknowledgments, gesture detection and optional AR anchors | 8, 12, 34, 38 |
| 4 | Work out, replay a missed rep, trace the cause and turn it into a lesson | Timestamped pose events, existing game scoring, trace playback, narrated scenes and correction tests | 6, 11, 14–18, 29, 30 |
| 5 | Save the experience as a personal ritual and share just the look | Editable steps, local preferences, visual presets, sample content and cover-only export | 1, 5, 8, 40 |

**The first proof should work with language models unloaded.** Finger pressure, sway, release, visual feedback, basic sound and interruption should remain available while a provider loads. Drive the speaking pose from actual playback. Give a background job a satellite only when it exists. If the task finishes early, the result is usable immediately.

**What to leave for later.** A headset, a muscle-sensing wristband and adaptive triggers can extend the experience. None is necessary to prove that the orb feels present. The hardest work is preserving object identity, timing and the user’s place while switching tools.

### Companion tests


| Priority | End-to-end demonstration | What proves it |
|---|---|---|
| 1 | Existing PC and phone, same original Genie moving between them | One continuous task, one active voice, no repeated actions. Compare a real Deskflow crossing on two computers with a touch-triggered phone handoff. |
| 2 | Shoulder selfie walk with an interruption and camera reversal | Stable anatomical side in portrait, landscape and saved video. No transfer to a second person. Speech stops when interrupted. |
| 3 | Plain clock observed through AR | Report a stable reading or uncertainty. Never claim a write without a control path. |
| 4 | Spare screen or pixel companion perched on the physical clock | Visible to a second person without the AR viewer. Normal clock function survives a disconnected PC. |
| 5 | Supported real device action and return trip | Record pre-state, action, observed post-state and task continuity. Replaying the arrival message produces no second device action. |

**Suggested first measurements.** Record p50/p95 shoulder contact error relative to shoulder span in labeled clips, time to reacquire, false side switches, display frame times, thermal change, voice cancellation latency, unintended remarks, transfer gap, duplicate audio duration, failed recoveries and clock-reading accuracy. Test dim light, partial bodies, bystanders, different screen densities, a sleeping receiver and a network drop during each transfer phase. In a short user test, ask “Where did Genie go?” and “What did it actually change?” Both answers matter.

**HIVE integration discipline.** Reuse the existing capability registry, renderer, job ledger, speech route and local model host. The first movement should work with every language model unloaded. Keep the 5070 Ti available for occasional visual reasoning and heavier synthesis. Route only the relevant observation, recent correction and compact job summary. Log actual input, output, cache reads, cache writes and cost where available. Treat unavailable measurements as unknown. Keep resumable checkpoints and continue independent implementation and verification within authorized scope. Preserve MOM Inc components and existing alarm behavior.

**The part worth owning** is the continuity between these systems. A person should recognize the same posture, timing, remembered question and unfinished action whether Genie has millions of pixels or sixty-four.
### References and scope


Existing inputs include *HexGenieOS Unified Experience*, *HIVE Pantheon Gap Map*, *HIVE 500 Capabilities and Pantheon Orb Estimate* and *MOMs App Suite Implementation Prompt v2*. This proposal expands their product scope. It does not certify implementation or revise the earlier engineering estimate.

- [MediaPipe Holistic Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/holistic_landmarker) provides a reference for combining body, face and hand landmarks. Benchmark the selected implementation on each target.
- [Python Tutor](https://pythontutor.com/visualize.html) illustrates step-by-step execution. Extend that idea to recorded application events and tests.
- [Audacity Macros](https://manual.audacityteam.org/man/macros.html) illustrates reusable chains of audio edits. Evaluate providers separately for headless operation.
- [Apple Shortcuts](https://support.apple.com/guide/shortcuts/enable-or-disable-a-personal-automation-apd602971e63/ios) illustrates individual controls for personal automations.

**Research scope for Part 2.** 62 linked references across manufacturer documentation, release announcements, developer guides and specialist software. The interaction examples draw on the linked sources throughout Part 2.

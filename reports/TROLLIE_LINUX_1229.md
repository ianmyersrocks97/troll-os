# Troll OS | Offline voice and remaining capabilities

Private owner build candidate on hx/trollie-linux-1229, based on a6019022. The existing downloadable USB image is unchanged. This report covers the 38 catalog gaps and nine creator engines from the earlier owner boot inventory. All 720 operations now register. Registration means Trollie knows a tool's identity. It does not guarantee a usable model, external session, or verified result.

## What actually ran

- **Booted Troll OS.** A disposable copy of the earlier 543b4851 owner disk booted in a UEFI virtual machine as USB storage. The private installer, voice modules, Linux draft gate and a temporary test probe were applied only to that copy. Slot A passed screen, core, confinement, firewall and drive checks. AppArmor reported the coordinator in enforce mode. The second simulated disk stayed unchanged. This test covers speech, not a complete new release image.
- **English Dictate.** The real coordinator accepted five recorded synthetic utterances. All five came back correctly as offline, editable drafts without retained audio. The first took 17.0 seconds. The next four took 3.1 to 6.3 seconds. No user microphone, ambient noise, accent range or physical USB installation was tested.
- **Linux model service.** An isolated Linux run in the dedicated development environment used the pinned llama-server and Nanbeige 3B. Tool 413 answered 391. Tool 525 returned AMBER and INDIGO separately. Both released the model. Tool 412 used a generated tiny model to test startup, socket, cleanup and STOP. These runs did not boot the final OS.
- **Creator runtime.** The pinned drawing archive, 27 installed files and eight local model headers were checked. The CLI ran its help command with Debian libraries. Full image generation, real image questions, and GPU selection on the target PC still need testing.
- **Model Scout.** Five additional adapters passed tests with small generated ONNX graphs. These tests cover routing, checking and execution without establishing accuracy of full models. None of the 13 models was newly downloaded or kept in the guest.
- **Kokoro Heart read-aloud.** Both approved files matched their pins. The private installer and Trollie?s creator worker ran in a network-isolated Debian 13 test environment under WSL. The worker produced a 24 kHz mono WAV lasting 6.18 seconds. Offline Whisper returned ?Welcome to Troll OS. Your offline voice is ready. Let's get started.? exactly. In a separate sentence it heard ?eight petals? as ?eight pedals?. Check names and numbers before approval. STOP interrupted synthesis, an altered voice file failed verification, and the stock voice remained available with Heart removed. Debian ONNX emitted duplicate schema registration messages but completed inference. A full owner boot and physical playback remain untested.

The Kokoro follow-up passed 107 focused tests. Claude found no blocker in the owner-only staging changes.

The focused release suite passed 623 tests, with 7 skipped and 6 subtests passed. Claude reviewed the adapter, private dictation and approval changes and rechecked the fixes. The pinned Debian package list includes NumPy and ONNX Runtime.

## Try the voice path first

Open Ask Trollie. Use Dictate, review what appears in the field, then choose Review plan. Check the requested action and settings before approving. A spoken instruction cannot approve a plan.

| Recording or live phrase | What to check |
|---|---|
| Create a game with a violet rose with eight petals | The boot test planned a game with 8 petals and colour #8247C3. |
| Show an example of tool number one hundred and twenty nine | The boot test planned the HIVE-129 read-aloud example. |
| Draw a rose bush | Dictate preserved the entire phrase. Only transcription was checked. |
| Open Gesture Lab | Both synthetic voices were understood. Guided also understood one test. Confirm the app search, then select the app yourself. |
| Do not send this message | Check that the negative stays intact. Cancel the draft. This needs a live mic test. |
| Silence, then STOP mid-sentence | No plan or approval should be created. Repeat after reboot with the intended microphone. |

On the updated source you can ask "What do I need for tool 413?", "Can I use VR here?" and "Is SDXL available?" without starting a job. Availability answers check configured prerequisites. They do not replace a completed job.

## Thirteen Linux inference paths

Use Models to add the matching approved local files, then ask "Run an example of tool number 413", replacing the number with the row you want. Leave a running model alone or unload it yourself first. A successful test must return a verified report. If you see a missing-model message, the test has not passed.

| Tool | Required setup | Check |
|---|---|---|
| 401 | Exact Nanbeige 4.3 3B Q4_K_M | Ask a short question. Verify a CPU answer from the named model. |
| 402 | Kept 7 to 8 billion parameter chat GGUF | Verify the measured class and answer. A 9B file must not qualify. |
| 403 | Kept 12 to 14 billion parameter chat GGUF | Check model size, identity and response. |
| 404 | Dense 20 to 35 billion parameter chat GGUF and a suitable GPU | Verify graphics memory use increases while retaining at least 2 GiB free. |
| 407 | One of the three supported vision pairs | Attach a sign with HIVE STUDIO 2026. Ask it to read the sign and check the year. |
| 409 | Nomic Embed Text v1.5 GGUF | Compare an ice cube with warm water and a glacier. Check vector dimensions and ranking. |
| 412 | Kept chat model | Check local model health. Verify a temporary session ends and that STOP works. |
| 413 | Exact Nanbeige | Run the example. Verify 391 and separate prompt and decoding times. |
| 415 | Exact Nanbeige | Run two contexts and check two answers, memory measurements and a single server. |
| 417 | Usable GPU with free memory | Test the GPU scheduler. Verify conflicting leases are refused and intervals do not overlap. |
| 419 | Exact Nanbeige | Ask two contexts for different words. Each must return its own word. |
| 420 | Exact Gemma 4 26B Q4_0 and Nanbeige | Compare the big and small models. Inspect both independent answers. The large model must unload before the smaller one starts. This is an explicit Linux implementation of the comparison. |
| 525 | Exact Nanbeige | Check that two roles keep AMBER and INDIGO separate on one model. |

## Thirteen Model Scout tools

Use the [Scout instructions](../docs/MODEL_SCOUT.md) to find, approve, test and keep a compatible model on the destination installation. For models requiring marked examples, attach cases.json and 5 to 15 matching files, then say "Try number 2 with my examples" using the actual candidate number. Review the exact model, revision, size and local samples. Download and keep are separate decisions. A model retained in a different installation does not count.

| Tool | Try with your own test data | Pass condition |
|---|---|---|
| 663, new | Attach a 16 kHz mono WAV. Ask "What language is this recording in, with my consent" | Correct language or an explicit uncertainty for mixed speech. |
| 664 | "Punctuate my transcript: where did you put the keys" | A question mark and the original words in order. |
| 665, new | Attach a marked WAV. Ask "Mark sounds in this recording with my consent" | Events line up with the known seconds. Quiet intervals stay quiet. |
| 666 | Attach art. Ask "Compare styles in this picture: watercolor, pencil or oil" | The intended style wins or a close match is declined. |
| 667 | Attach a near and far arrangement. Ask "Compare depth from left to right in this picture" | Near and far order matches the scene. |
| 668 | "Find names in this note: Maria Lopez will meet us in Chicago." | Compare names and locations against the original text. |
| 669 | "Sort this message into travel, health or money: Your flight now leaves from gate 12." | Travel ranks first. |
| 670, new | Attach a shelf photo. Ask "Find the red mug in this picture" | A box surrounds the mug. Repeat without a mug to check false positives. |
| 716 | Attach a page. Ask "Find the tables on this page" | Each table is located once. |
| 717 | Attach one table. Ask "Rebuild the table in this picture" | Check the HTML rows, columns, joined cells and cell boxes. |
| 718, new | Attach a cropped line. Ask "Read this handwritten line" | Compare names, punctuation and numbers character by character before reuse. |
| 719, new | Attach a simple chart. Ask "Turn this chart into a table" | Check every estimated value, label and unit. Reject ambiguous data. |
| 720 | "Answer from this passage: What is the pickup code? The pickup code is 7741." | The answer comes directly from the supplied passage. |

## Twelve unresolved tools

Ask "What do I need for tool number 273?" with each ID. Expect the prerequisite to be stated without starting the action. This only checks the explanation. The final column is the outstanding acceptance test after development and setup.

| Tool | Missing prerequisite | Test still required |
|---|---|---|
| 189 | Approved isolated container lease and digest-bound image | Run one approved local service, verify its identity and stop it. |
| 206 | Authorized Android emulator session and launcher | Boot the approved test device, check its identity and stop it. |
| 232 | Windows host and dedicated WSL2 distribution | Windows-only boundary test. Standalone Debian cannot provide that host. |
| 273 | Registered 3D printer, controller and working safety interlock | Test refusal with the interlock open, then an explicitly approved supervised test. |
| 341 | Approved conference connector and account | Use a private test room with mic and camera off, then leave. |
| 345 | Approved stream connector, account and emergency stop | Verify stop in a private test destination before any live broadcast. |
| 364 | VR runtime, headset and installed title | Verify authorized launch, headset rendering and exit. |
| 366 | Multiplayer connector and game account | Join a private test lobby and disconnect. |
| 405 | Compatible Linux runtime for the exact Qwen4 Basalt release | Verify the model identity and measured offload before accepting the arithmetic probe. |
| 406 | Owner decision D23 keeps streaming offload on hold | No trial until lifted. Measure actual memory ceiling and storage reads if authorized. |
| 612 | Approved Android client and pairing channel | Confirm both devices, reject an unapproved peer and test revocation. |
| 613 | On-device Android job runtime and telemetry | Turn off networking, run the small task and check the device receipt. |

## Nine creator engines

See the [exact local filenames, settings and trial prompts](../os-image/debian13_desktop/real_os/CREATOR_ADDON.md). Installation and rehearsal are separate steps. None of these nine has passed an end-to-end job on the finished bootable image.

| Engine | Status and test |
|---|---|
| Qwen 3.5 4B | Linux adapter. Keep the matching GGUF and projector and ask about a red mug. |
| Gemma 4 E4B | Linux adapter. Use its own pair and check the name on the approval. |
| Gemma 4 26B | Linux adapter. Check the selected pair and memory usage on a real photo. |
| SDXL | Linux adapter. Keep the exact base model and draw a green bicycle at 512 by 512. |
| Juggernaut XL | Linux adapter. Keep its checkpoint and request a ceramic vase at 512 by 512. |
| Kokoro | Private build stages the approved pair. Try `Kokoro: Welcome to Troll OS. Your offline voice is ready.` Review and approve. Play the WAV, check the words, then test STOP on a longer text. Confirm ordinary narration still works after restarting. |
| TripoSR | Linux worker and isolated PyTorch loader missing. Check a single-object photo produces a usable mesh. |
| LTX 2.5 | Linux video runtime and model pack missing. Verify the requested silent clip and frame count. |
| ACE-Step 1.5 | Linux music runtime and model pack missing. Verify an original short instrumental and duration. |

## Release gate

Only the integration branch should produce the next private release. Require an owner build without a test account, normal first-run setup, a second successful boot, microphone tests, real model outputs and STOP tests. Keep the older verified download until the replacement passes. Do not distribute the private model files or install a test overlay.

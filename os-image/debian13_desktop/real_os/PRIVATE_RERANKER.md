# Private Trollie reranking proof

This is a private test image with automatic login, for the approved machine only. Keep the image, its build directory and the four files private. Never install this proof disk on a PC or distribute it. The standard build does not look in the host model cache.

## Prepare the inputs

In a clean, committed checkout, follow the [GNOME USB proof setup](../LOCAL_TOOLS.md#gnome-usb-proof-on-troll-os-13) through the exports. Keep the approved speech archive directory and a fresh isolated build slot. Before running the build command, also set the following in the same shell, using the actual location of a separate local directory on D.

~~~bash
export HX_PRIVATE_RERANK_DIR=/mnt/d/private/trollie-reranker
~~~

That directory must contain the four approved original files listed below. Preserve the original bytes, including line endings. The build reads only these four names and refuses symbolic links.

| File in the directory | Approved source | Bytes |
|---|---|---:|
| model.safetensors | Qwen/Qwen3-Reranker-0.6B weights | 1,191,588,280 |
| tokenizer.json | Tokenizer from the same revision | 11,422,654 |
| approval.json | Owner's existing qwen3-reranker-0.6b.roster.approval.json | 1,336 |
| receipt.json | Existing successful roster load check qwen3-reranker-0.6b.json | 242 |

The model and tokenizer are Apache-2.0 revision e61197ed45024b0ed8a2d74b80b4d909f1255473. [The runtime pin table](../../../scaffold/gateway/local_reranker.py) contains all four SHA-256 values. A license does not grant permission to share the owner's approval or receipt.

## Build and verify

Run from os-image/debian13_desktop with the same environment throughout.

~~~bash
python3 -B real_os/build.py build --proof
python3 -B real_os/build.py prove usb
~~~

The host verifies the staged copies. The private builder checks for the proof marker and speech lock, imports the packaged media lane, NumPy, ONNX, ONNX Runtime and tokenizers, then checks all four hashes in the target root. Each installed file under /usr/share/hexgenie/models/Qwen3-Reranker-0.6B must be owned by root with group root and mode 0444. The packaged CPU lane needs no psutil. The build does not perform inference.

On the running private desktop, with an approved inference call available, ask Trollie once using the catalog example.

> Reranker: Which fruit is yellow? | A ripe banana | A green apple

Check the draft and approve only the correct local ranking plan. Inspect the two scores. This example produced a weak, incorrect preference for the apple in the virtual USB test. Expect an explicit warning on weak or close scores. For the grounded HIVE-410 sample the passage about the rose must rank first. Count the invocation against the owner's existing call budget. A build or USB pass alone cannot establish this result. On the stock image a request for this engine should explain the missing pack and offer no executable plan. To restore the stock build environment unset HX_PRIVATE_RERANK_DIR, HX_LOCAL_TOOLS, HX_BUILD_SLOT and HX_LOCAL_DEBS.

## Ian's private installable build

On 28 December Ian asked for both private packs in his actual bootable OS. This extends the private use of the exact reviewed inputs to his installable copy. Keep the disk and its archive private. The normal build still excludes these files. Never install a proof disk.

Use the same fresh build slot, approved four-file folder and speech inputs above. Also set HX_MEDIAPIPE to the local Arena 0.10.14 directory containing vision_bundle.mjs, wasm/, hand_landmarker.task and pose_landmarker_lite.task. The build checks the existing Arena SHA-256 pins. Set HX_SCULTA_CACHE and HX_CBM_CACHE as described in LOCAL_TOOLS.md. To add the faster listener, set HX_WHISPER_DIR to the Whisper folder described in [whisper/README.md](../whisper/README.md). Leave HX_GUIDED_TEST_SAMPLES unset. From this directory run

    python3 -B build.py build --owner
    python3 -B build.py prove account

Require owner=true, proof=false, successful first-run setup, reboot and a raw digest. This mode requires the reranker, both speech backends, the drawing runtime and Gesture Lab. The normal proof services, login and test recordings stay out. Use Ask Trollie to open Gesture Lab, select the installed app, start the camera and allow access. Practice only previews mapped actions. No gesture or speech transcript approves a job.


### Private English dictation

The owner build reads only the approved revision at
`/mnt/d/hf-cache/hub/models--Systran--faster-whisper-small.en/snapshots/d1d751a5f8271d482d14ca55d9e2deeebbae577f`.
Keep the four original files there. Set `HX_DICTATION_CACHE` to the folder with the exact
CTranslate2 wheel in pins.yaml if it moves from `/mnt/d/outputs/Troll-OS-2026-12-28/whisper-private`.
No runtime download, public package or test account is involved.

After setup, choose Dictate and say ?Show an example of tool number one hundred and twenty nine.?
Verify that the number is right, the draft stays editable and no work begins.
Cancel, then test ?Open Gesture Lab? and ?Do not send this message.?
Try silence and STOP during recognition. Neither should return a draft.
Guided uses the separately verified PocketSphinx pack. Test it independently after reboot.

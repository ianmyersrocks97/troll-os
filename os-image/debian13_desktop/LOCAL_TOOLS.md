# Local engines on Troll OS

## Codebase Memory on the bootable GNOME image

Set `HX_CBM_CACHE` to a directory containing the unmodified [v0.13.0 Linux amd64 portable archive](https://github.com/DeusData/codebase-memory-mcp/releases/tag/v0.13.0) named `codebase-memory-mcp-linux-amd64-portable.tar.gz` before either a proof or a product build. Use the URL, archive checksum and three file checksums in `pins.yaml` under `codebase_memory`. Only the executable, copyright and third-party notices enter the payload. Budget 336 MiB per root slot for the executable. Keep the archive outside the repository. The builder works offline and rejects missing or mismatched files. No upstream installer is needed.

The private runtime requires the coordinator service, its AppArmor policy, a Linux amd64 kernel with Landlock and libseccomp. Each job verifies the executable again, uses a temporary HOME and CBM_RUNTIME_DIR and disables the upstream browser UI. Only the approved project copy is parsed. No editor setup, network fetch or persistent indexing service is required. See the [Trollie walkthrough](../../docs/TROLLIE_CODE_MEMORY.md) for acceptance steps.


## GNOME USB proof on Troll OS 13

Use a clean committed checkout in the dedicated hexgenie WSL distribution and the reviewed local files on D:. This variant is a private VM test with a test login. Never install or distribute it. The stock real-PC build stays separate.

```bash
export HX_CBM_CACHE=/path/to/verified/codebase-memory
export HX_LOCAL_TOOLS=resources-speech
export HX_BUILD_SLOT=trollie-test-01  # use a fresh name for each build
export HX_LOCAL_DEBS=/mnt/d/outputs/hive-os-first-20261226/os-path/proposed-debs
export HX_SCULTA_CACHE=/mnt/d/outputs/hive-os-first-20261226/work/sculta-audit
python3 -B real_os/build.py build --proof
python3 -B real_os/build.py prove usb
```

Keep these exports in the same shell for both commands. The usual verified Home Room HTML and all base build inputs must be available. The Sculta cache supplies the pinned Linux CAD executable and notice. Omit that export only to test the missing-engine path. GNOME already carries the approved psutil archive. The builder checks the signed speech package closure and adds six archives. Check the voice proof independently of the package build. A missing, rejected or misheard draft is a failed recognition test even when speech synthesis succeeds.

Press Super + Space to open Ask Trollie, type “What can you do?” and try “Show me demos for photos”. Ask “What is six times four?” and check for a calculation. Try the same request through Guided and Dictate. Compare each editable transcript to the actual words and numbers. Only approve the correct plan. Try “Open Settings” and verify that the app picker waits for a separate selection. On-device microphone capture, sound playback, GPU operation and account switching each need a separate hardware test.

## Sealed desktop test image

The normal Debian desktop image still uses the tracked 652-package lock. Selecting a label with `HX_VARIANT` does not change the package set.

For the isolated D: test image, use a fresh named slot and a separate directory containing the seven reviewed archives. Never put review files in the normal package cache. The example assumes the signed indexes and both existing offline caches are already present.

```bash
export HX_BUILD_SLOT=resources-speech-01
export HX_LOCAL_TOOLS=resources-speech
export HX_LOCAL_DEBS=/mnt/d/outputs/hive-os-first-20261226/os-path/proposed-debs
python3 -B trixie_pins.py verify
```

Use these same variables for packaging, the disk build, the SBOM and the proof. Choose a new slot if a previous build created the slot. For a preflight before the build, give the packager and audit explicit output paths in a separate scratch directory. The final audit must include copyright scanning. These tools never fetch the opt-in archives.

The resolver verifies the signed Debian 13 main index and recomputes the complete dependency set. It requires the unchanged base lock with digest `c5aa9fde19e7a7c56285d78127b932620c6ef70196e3fcf1b614d402dbd0721a`. The opt-in 659-package digest is `ec04184e932c305138d83e20acff0373ae639ca8df5ae4a309e30d5f9426dc1b`. The additions are `python3-psutil`, `espeak-ng`, `espeak-ng-data`, `libespeak-ng1`, `libpcaudio0`, `libsonic0` and `pocketsphinx-en-us`. The local image carries this digest in `/usr/share/hexgenie/local-tools.lock`. A missing receipt prevents the local-tools SBOM from passing.

The trusted base covers the Debian Python interpreter, standard library, dynamic loader, shared dependencies, and root-generated Python caches in the read-only system image. The two resource capabilities additionally verify the package's 30 source and native files, owner, permissions, installed version and import location. The speech path checks the signed binary, libraries, voice data, directory names and SONAME links before use. These checks assume trusted boot and a trusted, read-only system volume. They do not authenticate the rest of an arbitrary Linux installation.

The [private image ruling](../../decisions/OWNER_2026-12-26_debian_speech.md) permits only Debian’s signed `pocketsphinx-en-us` `0.8+5prealpha+1-15` in the isolated D: proof image. `--product` is refused. Dictation uses the pinned English files under `/usr/share/pocketsphinx/model/en-us` and supplies editable text only. Only the private overlay retains this package’s 2,644-byte Debian changelog alongside its copyright. The builder and the installed service both require a clean `dpkg --verify pocketsphinx-en-us`. Clearing the apt archive cache leaves the installed-file checks intact. The offline recognizer can mishear requests. Always check the draft before reviewing its plan. Native voice shortcuts retain only acoustic features and their editable drafts while the user keeps Genie open. Every recording requires a direct button press. No recording can approve work. A missing or damaged optional voice fails the optional-image boot journey. The base-image boot journey checks for an explicit unavailable response and no audio.

## Speaking one request

Ian's private Troll OS also has [Whisper](whisper/README.md) for **Dictate**. Guided is the same on both.

On the private Debian image, choose **Guided** to try a short request with a small vocabulary. Choose **Finish speaking** within 15 seconds. Correct the editable draft, choose **Review plan**, and check its format and settings before **Approve and run**. A microphone recording cannot grant approval.

- “Draw a two dimensional coral rose with twenty petals.”
- “Make a game with a blue rose.”
- “Create a movie of a violet rose.”
- “Make some gentle music at one hundred and five beats per minute for twelve seconds.”
- “Run an example of tool number two hundred forty two.”

A numbered example uses sample data. To work on your own files, select them and use **Dictate** or type the request. Use those same options for open questions and edits to earlier results. A tool may still need a device or engine that this image does not have.

Guided uses a fixed English grammar with the same approved acoustic data and a short-lived, offline decoder. It can confuse similar words, substitute numbers or decline a valid phrase. If the draft is wrong, edit it before review or close to discard. The fit check has only been exercised with synthetic speech. In particular, Guided declined the test phrases spoken by eSpeak NG. This is a limitation of the recognizer, independent of whether eSpeak NG can read text aloud.


## Verifying the private test image

The three-boot test uses the native keyboard path for a drawing, a game, a WAV track, a movie, a numbered tool example and a Word document. It reads back each file and checks its contents, size and digest. On fallback, the probe reopens the original task IDs and requires the same bytes.

For a synthetic dictation check, set `HX_GUIDED_TEST_SAMPLES` to a dedicated D: directory when building the private **test** image. Only the three exact synthetic Windows English voice files pinned in `payload_packager.py` are accepted. The probe requires two exact drafts and refusal of a similar but unsupported phrase. It never approves a transcript. This option does not accept personal recordings. If the samples are omitted, the returned `synthetic` map is empty and no Guided speech accuracy result can be inferred.

Review `markers.boot1.creation_proof` and `markers.boot3.creation_proof` separately in each firmware report. Check both `pass` values, the matching six artifacts, and all three synthetic results when samples were supplied. These extra checks are separate from the standard guest verdict.

**Local testing only.** The seven signed notices are checked even in partial audits. Distribution is on hold pending resolution of the libpcaudio0 GPL and LGPL notice discrepancy and a review of corresponding source and GPL source-offer obligations. A successful local image audit does not remove that hold.

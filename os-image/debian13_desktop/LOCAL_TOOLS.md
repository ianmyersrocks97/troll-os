# Optional local resource sampling and speech

The normal Debian desktop image still uses the tracked 652-package lock. Selecting a label with `HX_VARIANT` does not change the package set.

For the isolated D: test image, use a fresh named slot and a separate directory containing the seven reviewed archives. Never put review files in the normal package cache. The example assumes the signed indexes and both existing offline caches are already present.

```bash
export HX_BUILD_SLOT=resources-speech-01
export HX_LOCAL_TOOLS=resources-speech
export HX_LOCAL_DEBS=/mnt/d/outputs/hive-os-first-20261226/os-path/proposed-debs
python3 -IB trixie_pins.py verify
```

Use these same variables for packaging, the disk build, the SBOM and the proof. Choose a new slot if a previous build created the slot. For a preflight before the build, give the packager and audit explicit output paths in a separate scratch directory. The final audit must include copyright scanning. These tools never fetch the opt-in archives.

The resolver verifies the signed Debian 13 main index and recomputes the complete dependency set. It requires the unchanged base lock with digest `c5aa9fde19e7a7c56285d78127b932620c6ef70196e3fcf1b614d402dbd0721a`. The opt-in 659-package digest is `ec04184e932c305138d83e20acff0373ae639ca8df5ae4a309e30d5f9426dc1b`. The additions are `python3-psutil`, `espeak-ng`, `espeak-ng-data`, `libespeak-ng1`, `libpcaudio0`, `libsonic0` and `pocketsphinx-en-us`. The local image carries this digest in `/usr/share/hexgenie/local-tools.lock`. A missing receipt prevents the local-tools SBOM from passing.

The trusted base covers the Debian Python interpreter, standard library, dynamic loader, shared dependencies, and root-generated Python caches in the read-only system image. The two resource capabilities additionally verify the package's 30 source and native files, owner, permissions, installed version and import location. The speech path checks the signed binary, libraries, voice data, directory names and SONAME links before use. These checks assume trusted boot and a trusted, read-only system volume. They do not authenticate the rest of an arbitrary Linux installation.

The [private image ruling](../../decisions/OWNER_2026-12-26_debian_speech.md) permits only Debian’s signed `pocketsphinx-en-us` `0.8+5prealpha+1-15` in the isolated D: proof image. `--product` is refused. Dictation uses the pinned English files under `/usr/share/pocketsphinx/model/en-us` and supplies editable text only. Clearing the apt archive cache leaves the installed-file checks intact. The offline recognizer can mishear requests. Always check the draft before reviewing its plan. Native voice shortcuts retain only acoustic features and their editable drafts while the user keeps Genie open. Every recording requires a direct button press. No recording can approve work. A missing or damaged optional voice fails the optional-image boot journey. The base-image boot journey checks for an explicit unavailable response and no audio.

**Local testing only.** The seven signed notices are checked even in partial audits. Distribution is on hold pending resolution of the libpcaudio0 GPL and LGPL notice discrepancy and a review of corresponding source and GPL source-offer obligations. A successful local image audit does not remove that hold.

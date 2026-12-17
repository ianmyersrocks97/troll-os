# W28 calendar explainer

This private WO-11/12 trial reuses the recorded synthetic W28 event at cursor 58. The frozen event retains the hashes of the specific test run that supplied the narration. Later compatibility tests use separate logs. The narrator accepts a single pinned receipt, regenerates the original source documents from their seed and verifies both hashes before selecting the fixed sentence. No source text becomes an instruction.

From the Windows integration checkout, run the following with the W28 environment. The first command creates a new directory and prints its name. Pass that name to the checker.

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $python -IB scaffold/creative/build.py
& $python -IB scaffold/creative/check.py notes-film-yg1u6gfk
```

The local build used Blender 4.5.10 in offline factory mode, six CPU threads, Windows SAPI Zira and the pinned FFmpeg 9.0 binaries. The scene consists of original geometric objects and Blender's bundled Bfont. No external media, microphone, playback or network provider is used. Three separate camera views are cut into a 12-second video. The second Blender process opens the saved scene and renders the shots. The checker measures four decoded frames against the source images and compares the decoded narration with the WAV.

File data latency is measured from the SAPI call until the first observed WAV data beyond the header. It does not measure human-perceived latency. The interrupt trial purges queued speech immediately after the asynchronous request. No concurrent GPU trial, Supertonic or Kokoro comparison, recognition, Baku preemption, Reanimate comparison, external Checker approval or redistribution clearance is claimed. Keep the SAPI rendition private.

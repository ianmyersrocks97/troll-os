# Pantheon on Windows

Open [Pantheon.cmd](../Pantheon.cmd) from the private gates checkout. The launcher uses the installed Windows Python 3.11 and Pillow 12.3.0. W28 uses its own pinned interpreter. Keep the original a2 integration checkout, reviewed Session 15 tree and HIVE source checkout available. This is a machine-specific local development build.

## Prepare a meeting

Choose **Meeting prep** beside Apply. Select a synthetic pair and two claims, then choose **Open draft**. Each combination has its own saved history. **Revise source** changes the private working copy. **Set date** applies a correction without changing that copy. Both preserve the frozen originals. **Build five slides** saves an offline deck. See [the desktop guide](G2_MEETING_DESKTOP.md) for withdrawal and reopening.

## Ask Hephaestus

Apply **Make a resize-and-export tool**, **Fit PNG inside 800 x 800** or **Resize JPEG to 640 x 480**. These local commands edit the same fields as the form. They cannot select files or grant access. Hold the portrait for one second to open the radial controls and release in the center to cancel. F2 opens the same menu by keyboard. The desk uses static portraits and no motion by default.

## Resize a folder

1. Choose files or one folder of PNG and JPEG stills. The folder picker scans only the top level. A batch can contain 128 files, 16 MiB per file, 128 MiB total. Use locally owned images. Valid snapshots and history persist in the owner-only Windows runtime directory.
2. Set the bounding box and format. **Run** saves the tile, switches from Hephaestus to Poseidon and checks each result. Small inputs retain their dimensions. JPEG flattens transparency onto white.
3. **Stop** or Escape keeps previously committed results. After reopening, **Resume** continues the frozen job. **Revoke** prevents an unfinished job from resuming. Exported copies and audit evidence remain.
4. Select a result to preview it. **Export checked files** creates one file per successful effect in the review folder and rejects conflicting contents. A corrupt source keeps the batch failed. **History** reads prior jobs, parameters, checks, hashes and effect IDs.
5. Edit the tile and select **Reuse inputs** to work from the saved snapshots. **Restore parent** and **Reuse inputs** restore the prior recipe without losing the later job. The editor keeps one active tile and one active batch. Decode and resize run off the UI thread. Stop discards pending work. Local snapshot writes and preview updates use the desktop thread.

[Text view](../Pantheon-Text.cmd) shows the same checked progress and failure state in a screen-reader status region without a canvas or WebGL context. Both live views hide stale data on disconnect and restore the last checkpoint only after it verifies again.

[City](../Pantheon-City.cmd) opens a separate read-only software-rendered view. The host checks the local Store event chain and snapshot digest. Only status, progress and opaque identity reach the page. The backdrop is synthetic. City requires the pinned local renderer and its installed Chromium. The [offline tour](../scaffold/interface/HexGenie.html) remains a replay.

**Skills** shows checked capability IDs once per tree, separate from provider, availability, permissions and preferences. Open a Notes result first for its evidence to appear. Remember saved settings, recall them into the draft or reset the preference without changing the saved recipe or its history.

## Compare deadlines

Open **W28 Notes**. Select **New comparison**, then **Changed deadlines + citations**. The app generates a disposable synthetic pair. Hold the replacement and reopen the panel. Select its ID, resume and choose **Run all pending Notes**. The Hold button targets the selected ID while the queue drains. Choose **Checklist** and **Slides** to inspect the same verified result. Both views show the original and new source spans. **Inspect record** opens the underlying receipt. Ambiguous dates need review. **Withdraw** removes access to the selected result. [W28 commands and safety checks](../reports/W28_NOTES.md) cover the terminal route.

This build uses typed local commands. It cannot control another app or OBS. The desktop has no network client, model calls, microphone or background scheduler. The Android demo contains a historical synthetic receipt and no live transport. Its debug signature is disposable.

## Repeat the checks

From this checkout use Windows Python 3.11 for the following commands.

~~~powershell
python -IB tools/verify_pantheon.py
python -IB tools/check_pantheon.py
python -IB scaffold/workspace/test_notes_panel.py --visible
$env:NODE_PATH="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
node scaffold/interface/verify-all.mts
node scaffold/interface/grid05a/test.mjs
~~~

The Forge suite also uses a pinned local FFmpeg binary to independently decode three PNG exports. The visible Notes test moves focus to a second native Tk window, uses a temporary profile and changes the selected ID while an open command is pending. It verifies job identity independently of the current selection. Native cross-application focus and human usability remain unmeasured.

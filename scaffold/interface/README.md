# HexGenieOS offline desk

Open [HexGenie.html](HexGenie.html) directly. The page is self-contained and does not require a server or model. Choose **Start guided tour**, then **Try Alpha export** and **Jump to encounter**. Inspect the failed RGB export, continue to the second attempt, and use [ and ] to compare attempts. In **Forge ? Workbench**, trace Alpha and try the RGBA writer in a copy. This changes the displayed graph only.

### Session 15 replay

Choose **Session 15 / redacted** under Recording. The first frame shows the G1 refusal at the timestamp of the first checkpoint that sealed it. Scrub through four recorded fault tests. Switch between Map and Work orders to follow the same attempt. The desk uses a virtual replay clock and local display order. The tests deliberately triggered errors. Their failed attempts do not imply job loss or a failed control.

The adapter validates exact SHA-256 pins for step-003.json, controller-c.json and faults-after.jsonl under ledger/overseer/packets/HX-MASTER/a2. It projects reviewed captions and timestamps only. These receipts establish observations, not a complete native event log. No live commands are available.

### What the page shows

- G1 admission, Alpha export and the guided tour are synthetic recordings. Replay age uses the fixture clock. They contain no Session 15 event history. Inventory and the six role previews cannot activate tools.
- The inspector extracts the pinned HIVE-437 manifest at build time. It does not run its driver. The resource view includes a dated local GPU sample. No live collector or model probe runs.
- Tab, arrows and Enter reach the commands. F2 opens the wheel. Hold the orb for one second, move and release to choose. Release in the center or press Escape to cancel. Plain list retains the commands. Static poses stand in for the unadmitted renderer.
- The original integration checkout stays at 8f66c2d. See [the interface plan](../../MASTER_BUILD_PLAN.md#interface-track) and [the acceptance record](../../docs/INTERFACE_ACCEPTANCE.md). All counts below are local fixture evidence only.

### Reproduce

Run from this directory with Node 24.19.0. The HTML build uses the experimental built-in TypeScript stripper. No new packages were installed.

~~~powershell
node verify-all.mts --headless-only
# Full acceptance also needs the locally installed Playwright package and Chrome.
$env:NODE_PATH="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
node verify-all.mts
# Regenerate only after intentional source changes.
$evidence = 'step-003.json','controller-c.json','faults-after.jsonl' | ForEach-Object { "--allow-fs-read=../../ledger/overseer/packets/HX-MASTER/a2/$_" }
node --permission --allow-fs-read=. --allow-fs-read=../skills/site-preview-transfer/hive.capability.yaml @evidence --allow-fs-write=HexGenie.html build.mts
~~~

The build refuses a changed W11 digest. Verification compares the committed HTML to a fresh in-memory build, checks text captures, and runs the project tests with filesystem writes and child processes denied. Browser tests run separately in a disposable offline profile with GPU acceleration disabled. The harness checks 100 simulated hold cancellations and a timed pointer hold, then tests the drag guard. No full GPU budget measurement is implied.

## Historical checkpoint

### WO-04 · Headless replay checkpoint

Base 4481255, separate from the Session 15 seal. NEW read-only C1 projection per the [master plan](../../MASTER_BUILD_PLAN.md#interface-track). No dependency install. The queue adapter accepts the three observed Session 15 states and uses a planning role for the overview. Sequence zero is the snapshot boundary. The caller supplies the session and truth. RUNLOG lines are not C1 events.

From this directory with Node 24.19.0 run `node --permission --allow-fs-read=. check.mts`. The check requires file writes and child processes to be disabled. Only the synthetic fixture is used. No services, models or renderer are needed.

Recorded result on 16 December 2026

    REPLAY | synthetic-15 | simulated | 2026-12-16T09:00:03.000Z | 2000 ms old | effects off
    G1 blocked CPU admission evidence missing
    PASS snapshot | virtual clock | captions | source | effects off | duplicate | gap | restore | isolation

The harness compares two runs and an earlier virtual time. It drops an event, checks one resync request, rejects stale snapshots and restores from a covering snapshot. It checks separate attempts and rejects malformed queue states. Claude Sonnet reviewed the projection and passed it with two minor findings. Regression checks now cover repeated identities at new sequence numbers and reversed time. Review token usage unknown.

This is a trusted synthetic input contract. No real history was replayed. Before admitting recorded input, redact fields, confirm the session mapping and validate the stream at the boundary. Keep recorded history and rendered acceptance open. WO-06 followed in the subsequent worktree.

## City software demo

From this directory run `node grid05a/test.mjs --demo` to open the offline Chromium demo with SwiftShader. Select **Session 15** to switch from the synthetic card to five verified, redacted observations. Move with **Back** and **Next**. **Advance scene** changes the synthetic city behind the recording. Toggle **Session 15** again to restore the test card. Closing the window ends the demo.

Run `node grid05a/test.mjs` for headless verification. It requires the pinned City source and its installed dependencies at C:/Repos/hexgenie-city, or set CITY_ROOT to an identical checkout. No web server, model or live controller is involved. The [captured frame](grid05a/Session15.png) shows the first checkpoint. The full WebGL canvas runs in this test harness. The desk uses the same redacted observations with three offline street captures.

## Integrated desk / EXTEND

Open [HexGenie.html](HexGenie.html) directly and choose **ASCII City / Session 15**. Back and Next follow the desk timeline. Advance scene changes only the backdrop. Close City leaves the recording and position selected. Plain list hides the backdrop. [Desktop capture](DeskCity.png).

The three embedded WebP images contain no receipt text. To reproduce them in a fresh output location, copy the interface checkout without street-*.webp and run node grid05a/capture-street.mjs using the pinned City installation. It refuses to overwrite existing captures. Run node build.mts after changes. For full verification in PowerShell with the default City location:

    $env:NODE_PATH='C:/Repos/hexgenie-city/node_modules'
    node verify-all.mts
    node grid05a/test.mjs

Letters now samples CPU transitions, including clipping, fades and release. The shape reference measures six equal areas per glyph on the existing 110-slot atlas. The WebGL harness checks those means against the pinned coverage values. The reference supports public word order and edge choices. Expanded pages, GPU shape matching, instanced animation and hardware acceptance remain open.

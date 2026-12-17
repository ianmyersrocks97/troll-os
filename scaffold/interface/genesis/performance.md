# Standalone desk timing

This run checks REN-15 and MENU-12 on one Windows host. The three sizes are Chrome viewports. Phone and watch use synthetic touch and a device scale factor of 2. There is no hardware GPU in the test. These observations cannot establish performance on physical devices, display scanout, power use or operating system suspension.

## Run again

From `scaffold/interface/genesis` on the build host with the existing City Playwright dependency and installed Chrome, run the following.

```powershell
# Copy the current standalone HTML by content hash and benchmark that copy.
node performance.mjs

# Repeat the exact baseline below, even after a new build.
node performance.mjs D:/hive-work/genesis-checks-1217/performance/HexGenieOS-da7785081698.html

# Short diagnostic only. This skips the extended glyph wait and idle test, and uses water alone.
node performance.mjs --smoke
```

Each invocation uses one new headless Chrome process and one disposable offline context at a time. It uses the local HTML file directly, blocks service workers and external requests, and verifies the snapshot digest before and after the run. The script leaves the application and built HTML unchanged. Snapshots, temporary profiles, per-viewport raw JSON and the final report all live under `D:/hive-work/genesis-checks-1217/performance`. Every full report includes the exact snapshot identity, sizes, Chrome and Node versions, and SHA-256 of each raw sample file. Every run uses a fresh timestamp. A nonzero exit indicates a failed structural check or invalid run. Check **drawFPS** separately against the reference rates, even on a zero exit. The script does not invent a pass margin around a target.

## Measurements

- The first ready mark is the HTML body's `data-ready` transition. The first draw is the first observation of a positive public `genieStats.draws` counter. Both use the page's monotonic navigation clock. Wall load and first draw observation use elapsed host time from navigation, including automation overhead. The glyph page is timed separately. Home measurements start after it resolves, outside startup work.
- Each raw frame records observer time, animation callback time, draw count, last draw cost, selected rate, columns, rows and physics stride. Each rate uses the change in the app counter divided by elapsed observation time. Intervals and cost percentiles use observed draws only. Quantiles use nearest rank. Absolute residual measures the distance of a draw interval from `1000 / targetFPS` in milliseconds. A late interval exceeds 1.5 times that reference. The report also counts draws that happened between observations and frames using coarser physics.
- A real Escape key event anchors 33.8 seconds without input. Home excludes the first 250 ms and stops at 29.6 seconds. The idle window starts 80 ms after the first observed 15 Hz selection. F2 wakes the desk. No virtual time, frame injection or manual rendering is used.
- Every menu path starts from home with F2, waits for the drawn menu and its focus, then sends the relevant arrow and Enter. The path ends at the first observed destination draw with a laid-out control or clock, a visible panel and title focus. The report separates activation to DOM, activation to usable, whole keyboard path, next paint opportunity and decorative motion end. The keyboard path includes test driver latency. Geometric intersection of title and first control with the viewport is recorded separately. A laid-out control below the fold still requires scrolling.
- The contact path sets a material in Forge, returns home, then draws a 1.55-second figure eight at up to 25 motion events per second. It records actual down/up events, input count and 1.8 seconds of settling after a 50 ms gap. Input invalidation may trigger more draws than the normal phone target.
- A confirmed Chrome debugger stop holds the renderer for 1.1 seconds and compares the app counter on both sides of the same statement. The first new draw after resume is timed. A headless lifecycle freeze command by itself left the page visible and drawing, so it cannot establish suspension here. A separate reduced-motion check uses Chrome's media preference, verifies zero app draws during two still periods separated by F2 and Escape, restores motion and checks that drawing restarts. The observer itself continues requesting animation callbacks in this check.

## Measured baseline on 17 December 2026

The full run used Chrome 158.0.8127.109 and Node v24.19.0, from 06:51:16 to 06:54:32 UTC. Browser launch took 642.37 ms. The actual frozen standalone file was 766,728 bytes with SHA-256 `da7785081698ac891e21b69f52ac98fa789b51ed9d5f179a6563c7f42488b93e`. Local evidence is in `D:/hive-work/genesis-checks-1217/performance/run-da7785081698-20261217065116831.json` and its three matching raw files. Later builds require their own measurements.

**REN-15** — Desktop selected 60 Hz and delivered 49.42 draws/s in software. The phone and watch viewports each delivered 30.00. All three switched to 15 Hz after 30 seconds and woke on the first F2. The highest grid observed was 13,920 cells, within the 36,000-cell limit. These viewports sample the cap rather than exhausting every possible size.

| Viewport | Home grid | Max cells | Wall load / first draw observed, ms | Page ready / draw / 928-glyph page, ms |
|---|---:|---:|---:|---:|
| 1440 × 900, 1× | 240 × 58 | 13,920 | 117.21 / 290.37 | 103.0 / 156.6 / 5493.4 |
| 390 × 844, 2× | 78 × 64 | 4,992 | 130.32 / 312.58 | 117.4 / 176.7 / 2350.8 |
| 240 × 240, 2× | 96 × 42 | 4,032 | 117.61 / 232.22 | 102.9 / 142.7 / 1690.2 |

| Viewport | Home draws/s | Draw cost p50 / p95, ms | Gap p95, ms | Residual p95, ms | Late intervals | Idle onset, ms | Idle draws/s | F2 wake, ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Desktop | 49.42 | 5.6 / 6.4 | 24.3 | 7.63 | 34 / 1448 | 30022.2 | 15.18 | 15.7 |
| Phone | 30.00 | 3.7 / 4.3 | 35.1 | 2.23 | 0 / 879 | 30004.4 | 15.14 | 12.3 |
| Watch | 30.00 | 3.2 / 3.6 | 34.9 | 1.77 | 0 / 879 | 30005.6 | 15.07 | 15.1 |

No home draws were lost between observer samples. Idle p95 residuals were 2.37, 1.93 and 1.13 ms respectively. Each idle rate spans about 3.7 seconds, so a single frame shifts the displayed rate appreciably.

| Draws/s while dragging / after release | Desktop | Phone | Watch |
|---|---:|---:|---:|
| Water | 58.63 / 53.75 | 38.16 / 29.99 | 38.71 / 30.23 |
| Cloth | 46.47 / 45.41 | 37.60 / 29.99 | 38.67 / 30.00 |
| Fire | 45.27 / 45.14 | 38.12 / 30.01 | 38.78 / 30.01 |
| Crystal | 44.49 / 40.83 | 37.56 / 29.98 | 38.10 / 30.24 |

**MENU-12** — All four keyboard routes in each viewport reached the drawn and focused panel within 400 ms. The latest subsequent paint opportunity was 198.7 ms. Decorative travel finished later, between 406.5 and 528.8 ms after F2. Each timing is one keyboard route, with no statistical claim about worst-case latency.

| F2 to usable, ms | Settings | Messages | Phone | Clock |
|---|---:|---:|---:|---:|
| Desktop | 142.3 | 150.1 | 166.2 | 140.6 |
| Phone | 51.9 | 50.9 | 41.1 | 76.5 |
| Watch | 55.6 | 31.9 | 38.1 | 37.9 |

Every title and 11 of the 12 first controls intersected the viewport. In the 240 × 240 Phone panel the first dial key began below the fold. A separate keyboard probe on the same snapshot confirmed that Tab to Close, Tab to the first key and Enter scrolled the key from y=244 to y=92 and entered the digit 1.

Each controlled renderer pause recorded zero draws over 1116.4, 1112.0 and 1106.8 ms, followed by another draw in 6.7, 4.3 and 4.3 ms. Reduced motion held at zero app draws before and after menu input on all three viewports. Restoring full motion on crystal produced 41.27, 29.98 and 30.01 draws/s respectively.

## Desktop comparison and bounded cache

The same captured HTML was tested with four narrowly scoped changes at 1440 × 900 and device scale 1. Every sample used a new context, waited for all 928 glyphs, then measured full-motion home for about 6.1 seconds. The first run used the order in the table and the second reversed it. The host could have concurrent workloads. Treat this as a controlled comparison within software Chrome. The captures use a still frame after timing. Raw results and images are in `ab/trial-20261217065657889` under the benchmark scratch directory.

| Desktop variant | Backing dimensions | Grid | First draws/s | Reverse order draws/s |
|---|---:|---:|---:|---:|
| Original 1.5× floor | 2160 × 810 | 240 × 58 | 44.12 | 43.40 |
| Native 1× | 1440 × 540 | 240 × 60 | 54.31 | 56.89 |
| Cached violet background | 2160 × 810 | 240 × 58 | 57.41 | 59.30 |
| Native 1× and cache | 1440 × 540 | 240 × 60 | 59.99 | 60.03 |

The original desktop home timer cost 6.4 ms at p95 in the long baseline, yet the p95 gap between animation callback timestamps was 33.4 ms. The sustained shortfall is consistent with software painting, compositing or scheduling costs outside the direct draw timer. The paired comparison supports reducing the backing surface and reusing the violet radial background. It cannot isolate the exact browser cost. The native captures also show sharper small glyph edges at 1×. The two additional grid rows reflect intrinsic cell rounding.

The candidate `ab/patch2/engine.patch` lowers the desktop floor to 1× while retaining the compact floor. It caches a single opaque violet canvas on desktop up to 4,194,304 pixels, roughly 16 MiB of raw RGBA at the limit and 2.97 MiB in the test. Larger canvases paint directly. Non-violet and high-contrast states bypass the cached image. The selected rate and coarser physics policy stay unchanged.

The longer follow-up used a separately rebuilt source snapshot with the bounded change. Its SHA-256 is `b4c3340914d06677ef8906bdaf500c19bfef00c117c418dc7879304b16c65d16`. The report is `run-b4c3340914d0-20261217065946650.json` in the same scratch directory. This follow-up checks the candidate build as a whole. The four-way comparison above isolates the renderer edits against a common source.

| Candidate viewport | Home draws/s | Cells | P95 draw / absolute residual, ms | Idle onset, ms | Idle draws/s | Range of four usable panels, ms |
|---|---:|---:|---:|---:|---:|---:|
| Desktop | 60.00 | 14,400 | 6.5 / 3.03 | 30015.5 | 15.07 | 81.7–93.9 |
| Phone | 29.99 | 4,992 | 3.5 / 2.23 | 30017.8 | 15.07 | 38.8–55.3 |
| Watch | 30.00 | 4,032 | 3.4 / 2.23 | 30001.7 | 15.00 | 25.2–43.1 |

Desktop delivered 1,760 home draws in 29.331 seconds, with no gaps above 25 ms. Drag and release ranged from 59.94 to 60.32 draws/s for all four desktop materials. The 928-glyph page finished at 2288.8 ms on desktop. The time per JavaScript draw stayed close to the baseline while callback gaps narrowed. Both still periods and every controlled pause recorded zero draws. The watch Phone panel still placed the first key below the fold.

Additional stills and checks are in `ab/patch2/views-20261217070302477`. These verified that high contrast returned a black background, the City scene replaced violet, and a resize through 390, 240, 960 and 1440 CSS pixels restored the initial backing dimensions and grid. A 1920 × 1080 viewport at 2× produced a visible 3840 × 1296 backing surface above the cache limit. These checks establish software rendering in the named candidate. Any subsequent integration or device deployment needs its own verification.

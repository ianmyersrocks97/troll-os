# W12 PCM | Keep the reviewed W08 workflow

**EXTEND** the [W08 media proof](W08_MEDIA.md) with a private development
comparison. **Experiment PASS. Candidate semantics FAIL. Activation NOT_RUN.**
The candidate changed 24,580 samples while matching every peak and duration.
No registry, policy, grant, receipt, runtime, installation or delivery change.
The [acquisition list](../docs/ACQUISITIONS.md) names broader audio tools.
This trial uses only the already installed Windows CPython built-in.

## Decision rule and fixed scope

First require pinned code, installed artifacts, fresh W08 permission checks,
a complete approved corpus, bounded execution and identical output on replay.
Require every frame to match independent expected values in order, at the same
rate, count, rational duration and sample peak, with a canonical header.
One wrong sample disqualifies the engine regardless of timing. Even an exact
result would require independent review and separate runtime admission.
Missing evidence, STOP, bad scope, drift or denial stops the trial. No retry
through another engine on a denied call. Only a trusted local driver runs
the fixed experiment.

W02 HIVE-323 covers conversion, HIVE-324 trim and peak normalization.
Use W08's 44-byte mono PCM WAV, 8,000 to 48,000 Hz, 1 to 32,746 frames,
32,790 bytes maximum PCM8 with odd zero pad, 65,536 maximum PCM16LE.
Preserve rate. Multiply unsigned offset samples by 256, keep the half-open
frame interval, or scale to an integer peak from 1 through 32,767. Silence
stays zero. Round nearest with ties away from zero. Sample peaks do not
establish perceptual loudness, LUFS or true peak.

## Findings

The [parent](../tools/tests/test_compare_pcm.py) uses wave decoding, canonical
re-encoding, exact fractions and signed half-step rounding. The candidate
returns complete WAVs over a private memory pipe. The parent scores each
sample against the [oracle](../tools/compare_pcm.py), independently of both
engines. The W08 scoped host and W08 raw kernel matched all 98,617 frames.
All errors below were exactly one integer step low.

| Generated input | Candidate discrepancies |
|---|---:|
| W08 conversion, crop [2,8), then six frames at half gain | 0 |
| All 256 unsigned values, one padded frame, maximum expansion | 0 |
| Last frame at the upper bound and a full-length trim | 0 |
| Silence and single negative sample boosted to 32,767 | 0 |
| Symmetric five-word ramp from -2 through 2 at peak 1 | 1 of 5 |
| Symmetric seven-word ramp from -3 through 3 at peak 1 | 2 of 7 |
| Signed extremes and both half-scale polarities at peak 32,767 | 1 of 4 |
| Complete signed PCM16 domain at gain 1/4 | 24,576 of 65,536 unique words |

On the five-word ramp the built-in rounded positive 0.5 to zero. The
negative tie matched W08. At thirds, negative one third became -1 and
positive two thirds became zero. In the complete sweep three disjoint
chunks each append one exact -32,768 reference to hold the source peak.
Those three extra frames matched. The chunks produced 6,144, 10,240 and
8,192 errors, or 37.5% of the distinct words overall. No tolerance used.

## Measurement protocol

The fixed batch ID is SHA-256 of compact sorted ASCII JSON rows containing
case name, request and complete WAV hash. Each process regenerates those
same 230,424 input bytes in memory. Each arm returns 197,938 bytes per batch.
The W08 kernel uses the reviewed decode and transform. The alternative
reads the prevalidated payload, uses `audioop.bias` and `lin2lin`, a bounded
byte slice, or `audioop.max` and `mul`, then packages the result. W08
also performs its own structural decoding checks inside the timer.

Run one W04 host child first, then four pairs of fresh kernel processes
in W08/candidate, candidate/W08, candidate/W08, W08/candidate order.
In each process time the first complete batch, then five warm batches,
then a separate traced batch. Compare every repeat byte for byte. Each arm
performs 448 operations including the traced passes. Each batch has a
10-second check on return. Each child has a 20-second watchdog and
256 KiB pipe bound. The entire comparison needs fresh evidence within
60 seconds. The report is capped at 16 KiB. Timings use perf_counter_ns.

| Local observations in ms, median (min to max) | W08 | audioop |
|---|---:|---:|
| Launch to script entry, 4 | 32.336 (31.518 to 33.939) | 17.611 (17.156 to 21.071) |
| First batch, 4 | 13.335 (13.095 to 14.049) | 0.519 (0.503 to 0.576) |
| Warm batch, 20 | 13.028 (12.665 to 17.086) | 0.415 (0.395 to 0.479) |
| Entire kernel child, 4 | 600.922 (590.107 to 617.116) | 122.338 (117.894 to 131.275) |

Launch starts just before Popen. Child lifetime also includes imports,
pin verification, fixtures, tracing, IPC and exit. Process cold leaves OS
caches intact. W08 runs in the admitted environment with site enabled.
The candidate uses system Python with site disabled. These test-only
microbenchmarks omit gateway and release checks. Local scheduling, caches,
different wrappers and validation work limit timing comparisons.

The separate [W04](W04_AUTHORITY.md) child took 1,543.209 ms including
35.466 ms launch. Sixteen initial bound submissions totaled 76.443 ms
including 1.281 ms inside real DecisionGateway calls. Binding and replay
are outside that subtotal. W08 actually chained the first three outputs
and validated input digests, scope, expiry and policy. Each replay needed
a new decision. Empty result scopes proved no duplicate publication.
The separate denial run exercised revocation 15 times and workspace STOP
once. No candidate command followed denial. No candidate end-to-end route
exists here.

Peak traced allocations during one extra batch were 2,435,445 bytes for
W08 and 264,929 for audioop in each block, including retained outputs.
The 16 MiB traced limit is checked after the batch. RSS, untraced native
allocation, VRAM, disk allocation and transient disk high-water are unknown.
Each kernel scratch directory was empty at exit. Host scratch held only
the 18-byte policy, empty scopes and, in the denial control, an empty STOP.
Private scratch removal was checked. No audio files or device operations.

## Identity and reproduction

Use the assigned Windows integration worktree and its private evidence.
Run at its root with system Python from
`C:/Users/ianmy/AppData/Local/Programs/Python/Python311`. CPython 3.11.9
is little endian. The launcher checks its base executable, prefix, runtime
DLL file and wave origin. Only the built-in importer may load audioop in
the `-IB -S` child. Its local DeprecationWarning names removal in 3.13.
Installed LICENSE.txt section B identifies PSF License Version 2, retention
of agreement and copyright notice, and a change summary for derivatives
made available to others. It also flags separately licensed components.
This is inventory evidence only. No redistribution or legal clearance.

| Artifact | SHA-256 |
|---|---|
| python.exe | `5f7b89a612c9b8af1d6456cdfcd1dbe5ca630849e79aebced9bee9a6694952ec` |
| python311.dll | `0817a2a657a24c0d5fbb60df56960f42fc66b3039d522ec952dab83e2d869364` |
| Lib/wave.py | `5787bc028a48c2b1cc970d603def5190c51cdf0e42daad44c5aadcd6ff4ba971` |
| LICENSE.txt | `e502c6b880ff58d614901495a9009c136539cd0b1e2a2abb8fc00b934c203419` |
| W02 CSV (LF) | `81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae` |
| W08 media (LF) | `b6c8d12d2676170f5bf77b272fcb6a06a1cdfd178dc0dbca029c46a65fdf9ee4` |
| Batch | `a5ac83fa807f9066c0d778b5823cc5f01eedcc824f9b6ca98f9fd0de217ff02d` |

The launcher pins W08-MEDIA integration evidence and its after-workflow
log, W05 preflight, interpreter, 11 package RECORDs, lock and SQLite fixture.
The reviewed bridge verifies its owner closure to load gateway and policy.
Continuation sources accept uniform LF or CRLF. Binary pins stay exact.
The process assumes a trusted stable checkout and installed runtimes.
The audit hook and watchdog do not provide a hostile-code sandbox.

| Command | Exit | Seconds | Private evidence |
|---|---:|---:|---|
| `python -IB tools/tests/test_compare_pcm.py test` | 0 | 5.134 | builder-test.log |
| `python -IB tools/tests/test_compare_pcm.py contract` | 0 | 0.381 | builder-contract.log |
| `python -IB tools/tests/test_compare_pcm.py security` | 0 | 2.078 | builder-security.log |

Inspect the JSON in `ledger/overseer/packets/W12-PCM/a1/`. Compare
`cases` with `w08_sha256` by index, then inspect the timing arrays.
Contract rejects 21 changed or malformed plans and five false proofs.
Security checks changed pins, line endings, expiry and denied authority.
Repeat hashes and mismatch counts should agree. Timings may vary.
The scope ends at generated mono PCM in this development environment.

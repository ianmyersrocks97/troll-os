# W13-TRACK | Offline VRM expression clips

**EXTEND** [W13-FILE](W13_FILE.md), [W04](W04_AUTHORITY.md) and [W08](W08_MEDIA.md).
The [acquisition list](../docs/ACQUISITIONS.md) identifies the character stack.
This [D15](../decisions/D15.md) sample adds a small binary writer to the existing
pinned file path. No added dependency, asset, model, route or live action.

## Recording and verification

The [adapter](../scaffold/runner/expression_track.py) takes a genuine synthetic
file turn from one of three enrolled configurations. Each output combines the
unchanged stock WAV, a separate GLB and host evidence tying both digests to the
exact request and expiry. The three roles share one stock voice. A different
recognized cue selects a different reply within the same configuration.

The [VRM Animation 1.0](https://github.com/vrm-c/vrm-specification/blob/master/specification/VRMC_vrm_animation-1.0/README.md)
preset `aa` references node zero. The [glTF 2.0](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html)
animation has one LINEAR translation channel with float32 second timestamps
and VEC3 weights (X only). No mesh, URI, script, extra channels or custom artwork.

For mono 22,050 Hz samples, place a regular key every 735 samples before the
end. Assign each sample to its nearest regular key, including any tail in the
last bin. Check every W13 Timeline block against the WAV, using its peak when
contained and splitting boundary blocks against the samples. For peak absolute
amplitude `p`, clamp `(p - 512) / 11776` to [0, 1]. Smooth adjacent bins with
weights 1/4, 1/2, 1/4. Require activity and quiet boundary bins. Append a neutral
key at the exact sample duration rounded to float32.

The adapter checks the fixed metadata bytes, chunk
layout and every sample-derived key before release. The [test reader](../scaffold/runner/test_expression_track.py)
separately decodes RIFF and physical GLB chunks, checks padding and all fields,
resolves the two bounded views and reads each float. It visits each signed
sample using nearest-key rounding, computes expected motion independently and
compares all ordered keys. The reference uses neither the writer nor the Timeline.

## Observations

Four full turns produced four distinct audio and GLB hashes. All 243 keys
matched across 174,123 samples. Quiet windows count regular keys with no
above-threshold sample in their bin or either neighbor. All 94 were neutral,
as were all four added endpoints. Times include repeated authorization checks.

| Role and cue | Samples | Keys | Moving | Quiet | First and last offsets in samples | Max drift in samples | Speech ms | Track ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Fern, red kite | 44742 | 62 | 38 | 23 | -893, +1069 | 0.0012267 | 2024.396 | 772.478 |
| Rami, red kite | 40996 | 57 | 33 | 23 | -893, +408 | 0.0012419 | 2007.150 | 726.080 |
| Wisp, red kite | 45626 | 64 | 39 | 24 | -893, +630 | 0.0024567 | 1990.249 | 795.043 |
| Fern, blue lantern | 42759 | 60 | 35 | 24 | -845, +631 | 0.0012267 | 2012.137 | 734.431 |

Drift compares every stored time to its intended sample index. The worst
error was under 0.00246 samples. Smoothing gives separate timing offsets.
First nonzero keys preceded the first absolute sample above 512 by 38-41 ms.
Last nonzero keys trailed the last such sample by 19-48 ms (rounded).
Linear interpolation can extend motion by another key interval on either side.
A squared-error search over circular shifts of up to six keys found zero lag
against the reference on each clip and detected a three-key delay (100 ms).

Run `python -IB scaffold/runner/test_expression_track.py` at the integration
root with each argument below. Logs are in `ledger/overseer/packets/W13-TRACK/a1/`.
All three runs removed their private scratch.

| Argument | Exit | Seconds | Evidence |
|---|---:|---:|---|
| test | 0 | 12.820 | `builder-test.log` records the table, 12 native launches and none for replay. |
| contract | 0 | 7.659 | `builder-contract.log` records 37 refusals including reversed and delayed weights, a same-count role swap with recomputed hashes, malformed GLB, bad WAV and forged validity. A separately approved retained Fern reply produced all 16,000 expected W08 samples with no launch. |
| security | 0 | 13.546 | `builder-security.log` records invalid grants, expiry, revocation on return from W04, a pause after sample 4840 and an exact resume. Source interruption, workspace STOP, revocation and adapter interruption cleared partial turns in 1.034-4.025 ms. Stale replay failed. |

## Consent and limits

The trusted driver creates a fresh `vrm_aa` W04 Grant in addition to speech
and media permissions. The exact request covers the operation, mapping,
actor, index, configuration, cue and reply enrollment and fixed speech routine.
The host checks work ID, private destination, policy, physical identity, STOP
and expiry. A matching gateway decision precedes speech, each pull, release
and replay. Speech retains its own grant and cancellation checks inside the
unmodified W13-FILE call. The animation grant is checked around that call.
On interruption or denial, the adapter revokes the binding and discards its
partial state. A completed binding retains only the evidence hash for replay.
It cannot recall bytes already delivered to an authorized caller.

The original one-attempt marker, isolated profiles, native pins, 12-second
per-child limit and private cleanup remain active. The launcher bounds each
suite at 120 seconds. The adapter accepts enrolled WAVs up to 250,000 bytes
and GLBs up to 8,192 bytes. It never parses caller-supplied JSON. Trust is
limited to the single-driver host and its disposable workspace. No protection
against arbitrary code running inside the trusted host is claimed.

This is a smoothed intensity signal. Phoneme accuracy, external loader
compatibility, render quality, device synchronization and live latency are
unknown. No persona, memory access, playback, capture, broadcast, installation,
artifact retention or production change. Independent review remains open.

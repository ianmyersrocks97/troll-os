# W13-FILE | Three synthetic file conversations

**EXTEND** the [W01 permission owner](W01_OWNERSHIP.md) through the existing
[W04 host](W04_AUTHORITY.md) and [W08 PCM adapter](W08_MEDIA.md).
[Acquisitions](../docs/ACQUISITIONS.md) lists character and media stacks.
This bounded Windows experiment uses the already installed stock voice and
HIVE file recognizer. No new runner, service, registry, model or dependency.
It supplies development evidence for HIVE-603 timing, HIVE-358 turn behavior
and HIVE-300 configuration reuse. Readiness and the full W13 remain unassessed.

## Fixed experiment

The [driver](../scaffold/runner/file_character.py) uses one grammar and one
neutral Microsoft Zira Desktop voice at rate zero for all nine turns. A fixed
routine selects literal lines by ID and writes to a fresh memory stream.
The hash-pinned `windows_speech.ps1` reads only the newly generated private
file through `-File` under ordinary policy. The Python speech wrapper is never run.
No device capture, playback, broadcast, renderer, inference service, owner
media, memory API, or data publication.

The initial three-phrase trial recognized every original cue. The full enrollment
pass froze twelve whole-WAV digests. Each new run must reproduce those bytes.
The test oracle separately checks text, frame counts, the fixed script mapping,
the combined digest, and every media sample. A changed stock voice or changed
rendering can fail closed. No matching by cue label alone. The recognizer
must return the expected grammar member, exact input hashes and engine identity
with confidence at least 0.80.

| Cue | Frames | First active | Last exclusive | End decision | Confidence |
|---|---:|---:|---:|---:|---:|
| red kite | 32840 | 2258 | 15867 | 18072 | 0.91838 |
| blue lantern | 36256 | 3007 | 19821 | 22026 | 0.95253 |
| green garden | 36257 | 2402 | 19485 | 21690 | 0.95431 |

Each actor uses the same recognized-choice index for a different reply row.
The edit workflow cuts a one-second window from that reply, repacks its
18-byte WAVEFORMATEX format chunk to canonical PCM, and sends 22,050 frames
to W08 under the 32,746-frame ceiling. Actual HIVE-324 trim and normalization
produce 16,000 frames (725.62 ms) with the same rate, checked against a
separate wave decoder and rounded gain calculation.

| Guide | Example for blue lantern | Reply frames in cue order | Trim range | Peak |
|---|---|---|---|---:|
| Fern, garden | Turn toward the pond. | 44742, 42759, 44523 | [900,16900) | 12000 |
| Rami, room | Turn toward the desk. | 40996, 43200, 41658 | [1400,17400) | 15000 |
| Wisp, workshop | Turn toward the shelf. | 45626, 43972, 41988 | [1900,17900) | 18000 |

## Timing and boundaries

All values below are from the nine complete file turns on this host.
Native timings include fresh process startup, file checks and teardown.
The total starts at submission after the host is initialized and ends when
the reply and timing metadata return. The edit timings are separate.

| Stage | Observed ms |
|---|---:|
| Cue synthesis | 593.583–617.854 |
| Cue scan | 2.294–3.119 |
| Grammar recognition | 752.116–794.722 |
| Reply synthesis | 593.466–618.433 |
| Reply envelope | 2.779–5.932 |
| Total turn | 1968.311–2013.578 |
| Trim | 3.534–3.982 |
| Normalize | 8.809–9.170 |

Frame indices count mono samples at 22,050 Hz. The offline scan finds runs at
absolute amplitude ≥512 and requires 2,205 quiet frames (100 ms) after the
last crossing. Mouth activity is the absolute peak per 220-frame block
(9.98 ms maximum spacing), including the final partial block. Tests compare
each timestamp and amplitude against independent decoding. A 4,410-frame
pause and halved amplitudes changed the envelope as expected. The peak
alignment check identified a deliberately shifted 317-frame track, with zero
residual offset after correction.

An interruption after frame 2420 stopped metadata delivery in 0.895 ms.
The next approved turn returned in 2018.096 ms. The stale timeline stayed
empty. A timeout, workspace STOP and revocation killed and reaped actual
native children. Times from child creation to denial including cleanup were
28.513, 5.780 and 5.571 ms respectively (30 ms injected timeout measured
from before launch). These are individual host observations. Live latency,
device sync, phonemes, perceptual intelligibility, broad VAD or ASR quality,
animation accuracy and general conversational ability are unknown.

## Authority and reproduction

A trusted single driver in a disposable packet profile creates distinct
work directories and affirmative 90-second synthetic W04 grants. The
operation, actor, work ID, exact cue and reply hashes, grammar, fixed
routine and configuration are bound before use. Only exact manifest bytes
are submitted, plus the exact retained reply for review. W08 additionally
checks each edit's own exact request and payload. Gateway checks precede
effects. Expiry, revocation, STOP, host policy and physical identity are
checked at boundaries and during the child wait. One exclusive empty marker
per workflow consumes the attempt before launch, including interrupted work.
Restart protection lasts within that private workspace. Cleanup ends the
experiment. Hostile concurrent filesystem changes and code execution in
the trusted host are outside this test.

Run `python -IB scaffold/runner/test_file_character.py` with each argument
below at the assigned integration root. The Python 3.11 launcher checks
W05 and W13 preflights, interpreter and dependency pins, W04/W08 sources
and the catalog. Logs under `ledger/overseer/packets/W13-FILE/a1/` contain
whole-file hashes, frames and stage observations. No WAVs are retained.

| Argument | Exit | Builder evidence |
|---|---:|---|
| test | 0 | `builder-test.log` records nine correct choices, nine distinct replies, nine distinct edits and replay denial. |
| contract | 0 | `builder-contract.log` covers native silence rejection, malformed samples, pause, gain, timing shift, a substituted valid answer, simulated recognizer failure and a missing launch target. A separately approved retained Fern file reproduced the same W08 edit without a speech launch. |
| security | 0 | `builder-security.log` covers grant and manifest swaps, altered clips, stale consent, real cancellation, isolation, denied stale output and replay after interpreter restart. |

Independent review remains open. No production or release status changed.

# W08-MEDIA | Synthetic mono PCM

**EXTEND** the [W01 runner](W01_OWNERSHIP.md) with the [W02 catalog](W02_CATALOG.md),
[W04 grant](W04_AUTHORITY.md) and [W08 file host](W08_FILES.md). The
[adapter](../scaffold/runner/media_primitives.py) uses stdlib `struct` in memory.
Catalog identity comes from the pinned CSV. Live occupancy, runtime admission
and production behavior are unknown. No registry, Store, executor or policy
changed. No device, model, network, playback, recording or media publication.

| ID | Operation | Input and result |
|---|---|---|
| HIVE-323 | `audio_convert` | Unsigned PCM8 to signed PCM16LE using `(sample - 128) * 256`. Every original value is recoverable. |
| HIVE-324 | `audio_trim` | Signed PCM16LE. Keep exactly the zero-based frames in `[start, end)` with `0 <= start < end <= frame_count`. |
| HIVE-324 | `audio_normalize` | Signed PCM16LE. Scale by `peak / max(abs(samples))`. Round once to the nearest integer, ties away from zero. Silence stays silent. |

All operations preserve rate and return a complete mono PCM16LE WAV. Only
plain integer arguments are accepted. Peak is 1–32,767 to avoid clipping
either polarity. Source −32,768 is valid. Gain can quantize lower samples to
zero. Peak and RMS here measure sample amplitudes only. Perceptual loudness,
true peak, LUFS and live audio are outside scope.

## Trusted invocation

After the [test launcher's](../scaffold/runner/test_media_primitives.py) preflight
use one pinned Windows process, a stable checkout and an exclusive absolute
workspace Path with plain `policy.yaml` containing `policy_version: 1` and a newline.
The following driver owns the synthetic bytes and independently approves each
step. Never construct a grant from producer data. Expose only a bound submit
function to plain data.

```python
import io, secrets, time, wave
from scaffold.runner import media_primitives as media, stage_receipt as stage

host = media.MediaHost(workspace)
buf = io.BytesIO()
with wave.open(buf, "wb") as audio:
    audio.setparams((1, 1, 8000, 0, "NONE", "not compressed"))
    audio.writeframes(bytes([0, 127, 128, 129, 192, 64, 160, 96, 255, 128]))
raw = buf.getvalue()
for op, capability, args in (
    ("audio_convert", "HIVE-323", {}),
    ("audio_trim", "HIVE-324", dict(start=2, end=8)),
    ("audio_normalize", "HIVE-324", dict(peak=8192)),
):
    directory = workspace / ("media-" + secrets.token_hex(8))
    directory.mkdir()
    request = dict(work_id="HX-W08", operation=op, capability=capability, **args)
    grant = stage.Grant("HX-W08", op, directory / "result",
                        media.input_digest(directory, request, raw), time.time_ns() + 60_000_000_000)
    submit = host.bind_media(directory=directory, grant=grant)
    answer = submit(request, raw)
    if answer == "denied":
        raise ValueError("media denied")
    raw = answer.value
```

The digest is SHA-256 of compact key-sorted ASCII JSON with `scope` (child
name), `request` and `payload_sha256` (lowercase SHA-256 of the whole WAV).
The logical result path stays vacant. The host checks the empty scope's
identity, policy, expiry, revocation, workspace and ledger STOP around the
real gateway and before release. Each replay needs its own matching version 1
PERMISSION_CHECK ALLOW. Binding errors raise ValueError. Submissions return
`"denied"` or immutable `Result(capability, operation, value)`. Separate W04
and W08-FILES approvals remain available. Denial has no automatic fallback.

## Bounds and builder checks

The 44-byte canonical header must declare RIFF/WAVE, exactly one 16-byte PCM
format chunk followed by data, the precise byte rate and alignment, and exact
chunk lengths. Odd PCM8 data requires one final zero byte, counted in RIFF
only. No extensions, metadata or extra bytes. Limits are 8,000–48,000 Hz,
1–32,746 frames, 32,790 bytes for PCM8 and 65,536 bytes for PCM16. The limits
reserve the entire expanded output before decoding. The host checks a ten-second
deadline at operation boundaries. It cannot interrupt a blocked system call
or protect against hostile concurrent mutation in a trusted process.

Run at the integration root with system Python 3.11. The launcher checks the
W05 preflight, pinned interpreter, lock, RECORDs, SQLite fixture, CSV and owner
sources before the isolated 80-second child. Private scratch and logs stay in
`ledger/overseer/packets/W08-MEDIA/a1/`.

| Command | Builder result | Evidence |
|---|---|---|
| `python -IB scaffold/runner/test_media_primitives.py test` | 3 passed, exit 0 | `builder-test.log` covers independent wave decoding, maximum sizes, both signs, silence, half steps, gateway and replay. |
| `python -IB scaffold/runner/test_media_primitives.py contract` | 4 passed, exit 0 | `builder-contract.log` covers catalog, file fallback, binding, malformed chunks and false results with the right count but wrong order, time or amplitude. Removing one source byte still reports ten frames, reads nine and is refused. |
| `python -IB scaffold/runner/test_media_primitives.py security` | 4 passed, exit 0 | `builder-security.log` covers decision faults, late revocation, expiry, physical scope replacement, output collisions, real workspace STOP, simulated ledger STOP and policy drift, authority injection, nonfinite values and bounds. |

Observed SHA-256 covers the entire input WAV and only the final PCM16 sample
bytes. Input levels use the equivalent expanded PCM16 scale.

| Signal | Frames | Rate | Duration | Peak | RMS | SHA-256 |
|---|---:|---:|---:|---:|---:|---|
| Reference input | 10 | 8000 Hz | 1.25 ms | 32768 | 16739.1508 | `b1130cc6e52609a9db02ce34a5287d4ae46c21d4e87b4654a2db0b2f2d3d145c` |
| Reference output | 6 | 8000 Hz | 0.75 ms | 8192 | 5288.1715 | `75a660c3e16e87bb98cbe7f639a691a6a1896883df9915b21afb3b24c3647de5` |
| 375 Hz tone input | 96 | 12000 Hz | 8 ms | 15360 | 10835.4854 | `e0012f2e670bf5ac49a21321ea415f02a52208d7de133431bd8f1e2c3b6548df` |
| Tone after [8,72) and normalization | 64 | 12000 Hz | 16/3 ms | 10000 | 7054.2767 | `ae157da004ca7f00562c6e0ee2579c294c9c11c74364a69fc6daa0dfbe0bbd18` |

Independent review and remaining W08 families stay open.

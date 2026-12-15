"""Fixed W12 development trial. No converter API, runtime registration or media I/O."""
import hashlib
import io
import json
import struct
import time
import tracemalloc
from fractions import Fraction
from typing import NamedTuple

CONVERT, TRIM, NORMALIZE = "audio_convert", "audio_trim", "audio_normalize"
IDS = {CONVERT: "HIVE-323", TRIM: "HIVE-324", NORMALIZE: "HIVE-324"}
FRAMES = 32746
ORDER = ("w08", "audioop"), ("audioop", "w08"), ("audioop", "w08"), ("w08", "audioop")
WARM = 5
BATCH = "a5ac83fa807f9066c0d778b5823cc5f01eedcc824f9b6ca98f9fd0de217ff02d"


def require(ok):
    if not ok:
        raise ValueError("PCM trial refused")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


class Job(NamedTuple):
    name: str
    request: dict
    raw: bytes


def wav(samples, rate, width=2):
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((1, width, rate, 0, "NONE", "not compressed"))
        out.writeframes(bytes(samples) if width == 1 else struct.pack(f"<{len(samples)}h", *samples))
    raw = buf.getvalue()
    if len(raw) % 2:  # wave omits the terminal RIFF pad.
        raw = raw[:4] + (len(raw) - 7).to_bytes(4, "little") + raw[8:] + b"\0"
    return raw


def fixtures():
    vector = (0, 127, 128, 129, 192, 64, 160, 96, 255, 128)
    expanded = (-32768, -256, 0, 256, 16384, -16384, 8192, -8192, 32512, 0)
    jobs = []

    def add(name, op, samples, rate=8000, **args):
        request = dict(operation=op, work_id="HX-W12", capability=IDS[op], **args)
        jobs.append(Job(name, request, wav(samples, rate, 1 if op == CONVERT else 2)))

    add("vector", CONVERT, vector)
    add("crop", TRIM, expanded, start=2, end=8)
    add("half", NORMALIZE, expanded[2:8], peak=8192)
    add("ramp", CONVERT, range(256), 44100)
    add("single", CONVERT, (128,))
    add("maximum", CONVERT, (0, 255) * (FRAMES // 2), 48000)
    add("last", TRIM, (-32768, 32767) * (FRAMES // 2), 48000, start=FRAMES - 1, end=FRAMES)
    add("full", TRIM, (1, 2, 0, -3), 11025, start=0, end=4)
    add("ties", NORMALIZE, range(-2, 3), peak=1)
    add("thirds", NORMALIZE, range(-3, 4), 12000, peak=1)
    add("silent", NORMALIZE, (0,) * 31, 22050, peak=2048)
    add("boost", NORMALIZE, (-1,), 48000, peak=32767)
    add("edges", NORMALIZE, (-32768, -16384, 16384, 32767), 48000, peak=32767)
    # Every signed word once. A sentinel in each chunk fixes gain at 1/4.
    for index, low in enumerate(range(-32768, 32768, 24576)):
        add(f"all{index}", NORMALIZE, (*range(low, min(low + 24576, 32768)), -32768), 48000, peak=8192)
    return tuple(jobs)


def batch_id(jobs):
    require(type(jobs) is tuple and len(jobs) == 16)
    rows = []
    for job in jobs:
        require(type(job) is Job and type(job.name) is str and len(job.name) <= 10
                and type(job.raw) is bytes and 44 < len(job.raw) <= 65536
                and type(job.request) is dict and 3 <= len(job.request) <= 5
                and all(type(k) is str and len(k) <= 16 and
                        (type(v) is str and len(v) <= 32 or type(v) is int and 0 <= v <= 32767)
                        for k, v in job.request.items()))
        rows.append((job.name, job.request, sha(job.raw)))
    return sha(canonical(rows))


def decode(raw, width):
    import wave
    require(type(raw) is bytes and 44 < len(raw) <= 44 + FRAMES * width)
    with wave.open(io.BytesIO(raw), "rb") as src:
        channels, size, rate, count, codec, _ = src.getparams()
        require((channels, size, codec) == (1, width, "NONE")
                and 8000 <= rate <= 48000 and 1 <= count <= FRAMES)
        data = src.readframes(count + 1)
        require(len(data) == count * width and not src.readframes(1))
    samples = tuple(int.from_bytes(data[i:i+width], "little", signed=width == 2)
                    for i in range(0, len(data), width))
    require(wav(samples, rate, width) == raw)
    return rate, samples


def oracle(job):
    req = job.request
    op = req["operation"]
    rate, src = decode(job.raw, 1 if op == CONVERT else 2)
    if op == CONVERT:
        target = tuple((sample << 8) - 32768 for sample in src)
    elif op == TRIM:
        target = tuple(src[i] for i in range(req["start"], req["end"]))
    else:
        peak = max(map(abs, src))
        gain = Fraction(req["peak"], peak) if peak else 1
        target = tuple(int(abs(s) * gain + Fraction(1, 2)) * (-1 if s < 0 else 1) for s in src)
    return rate, target


def compare(job, expected, raw):
    rate, target = expected
    hz, samples = decode(raw, 2)
    require(rate == hz and len(samples) == len(target)
            and Fraction(len(samples), hz) == Fraction(len(target), rate))
    peak = max(map(abs, samples))
    errors = [a - b for a, b in zip(samples, target, strict=True) if a != b]
    return dict(case=job.name, input_sha256=sha(job.raw), output_sha256=sha(raw),
                bytes=len(raw), frames=len(samples), hz=hz, peak=peak,
                peak_ok=peak == max(map(abs, target)), differences=len(errors),
                max_abs_error=max(map(abs, errors), default=0), signed_error=sum(errors))


def _alternative(audioop, job):
    # Only called on the digest-bound immutable batch in the isolated test process.
    req = job.request
    rate, size = struct.unpack_from("<I", job.raw, 24)[0], struct.unpack_from("<I", job.raw, 40)[0]
    pcm = job.raw[44:44 + size]
    if req["operation"] == CONVERT:
        out = audioop.lin2lin(audioop.bias(pcm, 1, -128), 1, 2)
    elif req["operation"] == TRIM:
        out = pcm[2 * req["start"]:2 * req["end"]]
    else:
        peak = audioop.max(pcm, 2)
        out = audioop.mul(pcm, 2, req["peak"] / peak) if peak else pcm
    return struct.pack("<4sI8sIHHIIHH4sI", b"RIFF", 36 + len(out), b"WAVEfmt ", 16, 1,
                       1, rate, rate * 2, 2, 16, b"data", len(out)) + out


def kernels(jobs, media, audioop):
    """Both arms start at validated canonical WAVs and end at complete WAVs."""
    require(batch_id(jobs) == BATCH)
    require((media is None) != (audioop is None))
    if media is None:
        def run(job):
            return _alternative(audioop, job)
    else:
        def run(job):
            width = 1 if job.request["operation"] == CONVERT else 2
            return media._transform(job.request, *media._decode(job.raw, width))

    def once():
        start = time.perf_counter_ns()
        output = tuple(run(job) for job in jobs)
        elapsed = time.perf_counter_ns() - start
        require(0 < elapsed < 10**10 and all(type(raw) is bytes and 44 < len(raw) <= 65536 for raw in output))
        return output, elapsed

    first, cold = once()
    warm = []
    for _ in range(WARM):
        output, elapsed = once()
        require(first == output)
        warm.append(elapsed)
    tracemalloc.start()
    output, _ = once()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    require(first == output and 0 < peak <= 16 * 1024**2)
    return dict(cold_ns=cold, warm_ns=warm, traced_peak_bytes=peak), first


def scoped(jobs, media, workspace, negative=False):
    """Fresh incumbent calls only. No grant or policy object leaves this process."""
    import secrets
    from unittest.mock import patch
    require(batch_id(jobs) == BATCH)
    host = media.MediaHost(workspace)
    decide = host._gateway.decide
    checks, outputs, grants = [], [], []
    total = 0
    for index, job in enumerate(jobs):
        directory = workspace / ("media-" + secrets.token_hex(8))
        directory.mkdir()
        req = job.request
        raw = job.raw
        if index in (1, 2):
            require(outputs[-1] == raw)  # Actual W08 chain
            raw = outputs[-1]
        op = req["operation"]
        digest = sha(canonical(dict(scope=directory.name, request=req, payload_sha256=sha(raw))))
        grant = media.stage.Grant("HX-W12", op, directory / "result", digest, time.time_ns() + 60 * 10**9)
        grants.append(grant)
        submit = host.bind_media(directory=directory, grant=grant)

        def timed(check):
            require(check == dict(kind="PERMISSION_CHECK", tool=op, allowed_tools=[op],
                                  path=str(grant.destination), allowed_roots=[str(directory)], input_digest=digest))
            start = time.perf_counter_ns()
            verdict = decide(check)
            checks.append(time.perf_counter_ns() - start)
            return verdict

        with patch.object(host._gateway, "decide", new=timed):
            require(submit(dict(req, work_id="HX-OTHER"), raw) == submit(req, raw[:-1]) == "denied")
            start = time.perf_counter_ns()
            answer = submit(req, raw)
            total += time.perf_counter_ns() - start
            require(type(answer) is media.Result and answer.operation == op and answer.capability == IDS[op])
            require(submit(dict(reversed(list(req.items()))), raw) == answer)
            outputs.append(answer.value)
            if negative:
                if index == len(jobs) - 1:
                    (workspace / "STOP").touch(exist_ok=False)
                else:
                    grant.revoke()
                require(submit(req, raw) == "denied")
        require(len(checks) == 2 * len(outputs) and not any(directory.iterdir()))
    allowed = all(g.active() for g in grants) and not (workspace / "STOP").exists()
    require(allowed != negative)
    return dict(allowed=allowed, grants=len(outputs), replays=len(outputs),
                gateway_ns=sum(checks[::2]), submit_ns=total), tuple(outputs)


def exact(rows):
    return len(rows) == 16 and all(row["peak_ok"] and row["differences"] == 0 for row in rows)

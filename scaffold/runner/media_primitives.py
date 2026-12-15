"""W08 synthetic mono PCM only. A trusted driver binds each operation separately."""
from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

from scaffold.runner import file_primitives as files, stage_receipt as stage
from scaffold.runner.file_primitives import _require

OPERATIONS = MappingProxyType({
    "audio_convert": "HIVE-323", "audio_trim": "HIVE-324", "audio_normalize": "HIVE-324",
})
HEADER = struct.Struct("<4sI8sIHHIIHH4sI")
MAX_BYTES = 65536
MAX_FRAMES = (MAX_BYTES - HEADER.size) // 2  # Reserve space for the full PCM16 output.


@dataclass(frozen=True, slots=True)
class Result:
    capability: str
    operation: str
    value: bytes = field(repr=False)


def input_digest(directory: Path, request: dict, payload: bytes) -> str:
    """Host approval over independently chosen parameters and exact WAV bytes."""
    body = dict(scope=directory.name, request=request, payload_sha256=hashlib.sha256(payload).hexdigest())
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def _request(request, grant):
    op = grant.operation
    args = {"audio_convert": (), "audio_trim": ("start", "end"), "audio_normalize": ("peak",)}[op]
    _require(type(request) is dict and len(request) == 3 + len(args))
    data = {}
    for key, value in request.items():
        _require(type(key) is str and len(key) <= 16)
        if key in args:
            _require(type(value) is int and 0 <= value <= 32767)
        else:
            _require(type(value) is str and len(value) <= 74)
        data[key] = value
    _require(data.keys() == {"operation", "work_id", "capability", *args}
             and data["operation"] == op and data["work_id"] == grant.work_id
             and data["capability"] == OPERATIONS[op])
    if op == "audio_trim":
        _require(data["start"] < data["end"] <= MAX_FRAMES)
    if op == "audio_normalize":
        _require(data["peak"] > 0)
    return data


def _header(rate, width, size):
    return HEADER.pack(b"RIFF", 36 + size + size % 2, b"WAVEfmt ", 16, 1, 1, rate,
                       rate * width, width, 8 * width, b"data", size)


def _decode(raw, width):
    _require(type(raw) is bytes and HEADER.size < len(raw) <= MAX_BYTES)
    rate, size = struct.unpack_from("<I", raw, 24)[0], struct.unpack_from("<I", raw, 40)[0]
    frames, remainder = divmod(size, width)
    _require(8000 <= rate <= 48000 and 1 <= frames <= MAX_FRAMES and not remainder
             and len(raw) == HEADER.size + size + size % 2 and (not size % 2 or raw[-1] == 0)
             and raw[:HEADER.size] == _header(rate, width, size))
    if width == 1:
        return rate, raw[HEADER.size:HEADER.size + size]
    return rate, struct.unpack_from(f"<{frames}h", raw, HEADER.size)


def _transform(req, rate, samples):
    if req["operation"] == "audio_convert":
        output = tuple((s - 128) * 256 for s in samples)
    elif req["operation"] == "audio_trim":
        output = samples[req["start"]:req["end"]]
    else:
        peak = max(map(abs, samples))
        output = samples
        if peak:
            # Exact nearest integer, with half steps away from zero. Never saturate.
            output = tuple((1 if s >= 0 else -1) * ((abs(s) * req["peak"] + peak // 2) // peak)
                           for s in samples)
    return _header(rate, 2, 2 * len(output)) + struct.pack(f"<{len(output)}h", *output)


def _verify(req, rate, source, result):
    """Check exact timing and every decoded sample before returning any bytes."""
    actual_rate, actual = _decode(result, 2)
    _require(actual_rate == rate)
    if req["operation"] == "audio_convert":
        _require(len(actual) == len(source) and all(a == (s << 8) - 32768 for s, a in zip(source, actual)))
    elif req["operation"] == "audio_trim":
        _require(actual == source[req["start"]:req["end"]])
    else:
        peak = max(map(abs, source))
        _require(len(actual) == len(source) and max(map(abs, actual)) == (req["peak"] if peak else 0))
        if peak:
            for s, a in zip(source, actual):
                # The rounded magnitude may overshoot by half a step but never undershoot by half.
                error = abs(a) * peak - abs(s) * req["peak"]
                _require(s * a >= 0 and -peak < 2 * error <= peak)


def _scope(directory):
    identity = files._identity(stage._directory(directory))
    _require(str(directory.resolve(strict=True)) == str(directory))
    with os.scandir(directory) as entries:
        _require(next(entries, None) is None)
    return identity


class MediaHost(files.FileHost):
    """One trusted driver, one fresh empty private scope per approval."""

    def bind_media(self, *, directory: Path, grant: stage.Grant):
        try:
            _require(type(grant) is stage.Grant and grant.vault_ref is None
                     and type(directory) is type(self._root) and str(directory.parent) == str(self._root)
                     and re.fullmatch(r"media-[a-f0-9]{16}", directory.name)
                     and type(grant.destination) is type(directory) and str(grant.destination) == str(directory / "result")
                     and type(grant.operation) is str and grant.operation in OPERATIONS
                     and type(grant.work_id) is str and re.fullmatch(r"HX-[A-Z0-9][A-Z0-9_-]{0,70}", grant.work_id)
                     and type(grant.input_digest) is str and re.fullmatch("[a-f0-9]{64}", grant.input_digest))
            self._check(grant)
            original = _scope(directory)
        except Exception:
            raise ValueError("invalid media binding") from None

        def submit(request, payload):
            try:
                deadline = time.monotonic_ns() + 10_000_000_000

                def check():
                    _require(original == _scope(directory))
                    self._check(grant)
                    _require(time.monotonic_ns() < deadline)

                data = _request(request, grant)
                width = 1 if grant.operation == "audio_convert" else 2
                _require(type(payload) is bytes and HEADER.size < len(payload) <= HEADER.size + width * MAX_FRAMES)
                _require(grant.input_digest == input_digest(directory, data, payload))
                check()
                self._permit(grant)
                check()
                rate, samples = _decode(payload, width)
                if grant.operation == "audio_trim":
                    _require(data["end"] <= len(samples))
                result = _transform(data, rate, samples)
                _verify(data, rate, samples, result)
                check()
                return Result(data["capability"], grant.operation, result)
            except Exception:
                return "denied"

        return submit

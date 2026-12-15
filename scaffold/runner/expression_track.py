"""Trusted single-driver W13-FILE adapter. No CLI, paths, devices or retained output."""
import json
import os
import struct
import time
from dataclasses import dataclass

from scaffold.runner import file_character as fc, stage_receipt as stage
from scaffold.runner.file_primitives import _require

OP = "vrm_aa"
PACKET = fc.LEDGER / "packets/W13-TRACK/a1"
STEP = 735  # 22050 Hz / 30
EXT = "VRMC_vrm_animation"


@dataclass(frozen=True, slots=True, repr=False)
class Pair:
    audio: bytes
    glb: bytes
    evidence: bytes


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def manifest(actor, index):
    work, speech = fc.manifest(actor, index, fc.TURN)
    return work, _json(dict(operation=OP, turn=json.loads(speech), profile="aa-30hz-peak-v1"))


def _weights(peaks):
    # Equal spacing except the final neutral key at the exact duration.
    levels = [min(11776, max(0, p - 512)) for p in peaks]
    _require(any(levels) and not any(levels[:2] + levels[-2:]))
    return [0.] + [(a + 2*b + c) / 47104 for a, b, c in zip(levels, levels[1:], levels[2:])] + [0., 0.]


def _profile(count, duration):
    node = {"expressions": {"preset": {"aa": {"node": 0}}}, "specVersion": "1.0"}
    raw = _json(dict(
        asset={"version": "2.0"}, extensionsUsed=[EXT], extensions={EXT: node},
        scene=0, scenes=[{"nodes": [0]}], nodes=[{"name": "aa"}],
        buffers=[{"byteLength": count*16}],
        bufferViews=[dict(buffer=0, byteOffset=0, byteLength=count*4),
                     dict(buffer=0, byteOffset=count*4, byteLength=count*12)],
        accessors=[dict(bufferView=0, componentType=5126, count=count, type="SCALAR",
                        min=[0.], max=[duration]),
                   dict(bufferView=1, componentType=5126, count=count, type="VEC3")],
        animations=[dict(samplers=[dict(input=0, output=1, interpolation="LINEAR")],
                         channels=[dict(sampler=0, target=dict(node=0, path="translation"))])]))
    return raw + b" " * (-len(raw) % 4)


def _encode(samples, blocks):
    """Assign each sample to its nearest regular key. Split straddling Timeline peaks."""
    frames = len(samples)
    positions = range(0, frames, STEP)
    peaks = [0] * len(positions)
    for start, end, peak in blocks:
        left = min((start + STEP//2)//STEP, len(peaks)-1)
        right = min((end-1 + STEP//2)//STEP, len(peaks)-1)
        if left == right:
            peaks[left] = max(peaks[left], peak)
        else:
            cut = right*STEP - STEP//2
            peaks[left] = max(peaks[left], max(map(abs, samples[start:cut])))
            peaks[right] = max(peaks[right], max(map(abs, samples[cut:end])))
    weights = _weights(peaks)
    times = b"".join(struct.pack("<f", i/fc.RATE) for i in (*positions, frames))
    binary = times + b"".join(struct.pack("<fff", w, 0, 0) for w in weights)
    meta = _profile(len(weights), struct.unpack("<f", times[-4:])[0])
    return (struct.pack("<4sIII4s", b"glTF", 2, 28+len(meta)+len(binary), len(meta), b"JSON")
            + meta + struct.pack("<I4s", len(binary), b"BIN\0") + binary)


def _validate(raw, pcm):
    """Closed profile. Never parse caller JSON, sizes or offsets. Recheck all keys from PCM."""
    _require(type(raw) is bytes and 28 < len(raw) <= 8192)
    frames = len(pcm)
    positions = [*range(0, frames, STEP), frames]
    n = len(positions)
    duration = struct.unpack("<f", struct.pack("<f", frames / fc.RATE))[0]
    meta = _profile(n, duration)
    pos = 20 + len(meta)
    _require(struct.unpack_from("<4sIII4s", raw) == (b"glTF", 2, len(raw), len(meta), b"JSON")
             and len(raw) == pos + 8 + n*16 and raw[20:pos] == meta
             and struct.unpack_from("<I4s", raw, pos) == (n*16, b"BIN\0"))
    # Independent of block boundaries and of the supplied timing metadata.
    peaks = [max(map(abs, pcm[max(0, p-367):p+368 if i < n-2 else frames]))
             for i, p in enumerate(positions[:-1])]
    base = pos+8
    for i, (offset, weight) in enumerate(zip(positions, _weights(peaks), strict=True)):
        _require(raw[base+4*i:base+4*i+4] == struct.pack("<f", offset / fc.RATE))
        out = base + 4*n + i*12
        _require(raw[out:out+12] == struct.pack("<fff", weight, 0, 0))


class Track:
    """Construct only at the trusted host. A denial permanently consumes this binding."""

    def __init__(self, host, actor, index, speech_grants, grant):
        work, self.request = manifest(actor, index)
        self._speech = fc._Binding(host, actor, index, fc.TURN, speech_grants)
        directory = self._speech.directory
        _require(type(grant) is stage.Grant and grant.vault_ref is None
                 and type(grant.work_id) is str and grant.work_id == work
                 and type(grant.operation) is str and grant.operation == OP
                 and type(grant.destination) is type(directory) and str(grant.destination) == str(directory / OP)
                 and type(grant.input_digest) is str and grant.input_digest == fc.sha(self.request)
                 and type(grant.expires_ns) is int and grant.expires_ns <= min(g.expires_ns for g in speech_grants))
        self._grant = grant
        self._deadline = time.monotonic() + 120
        self._submit = fc.bind_turn(host, actor, index, speech_grants)
        self._index, self._line = index, fc.ACTORS[actor][1] + str(index)
        self._turn = self._pcm = self._seal = None
        self._blocks = []
        self._check()

    def _check(self):
        self._speech.check()
        _require(time.monotonic() < self._deadline and self._grant.active()
                 and not os.path.lexists(PACKET / "STOP") and not os.path.lexists(self._grant.destination))

    def _permit(self, request):
        _require(type(request) is bytes and request == self.request)
        self._check()
        self._speech.host._permit(self._grant)
        self._check()

    def _clear(self):
        if self._turn is not None:
            self._turn.timeline.interrupt()
        self._turn = self._pcm = None
        self._blocks.clear()

    def interrupt(self):
        self._grant.revoke()
        self._seal = None
        self._clear()
        return "denied"

    def begin(self, request):
        try:
            self._permit(request)
            _require(self._turn is None and self._seal is None)
            turn = self._submit(self._speech.approved)
            _require(type(turn) is fc.Turn and type(turn.timeline) is fc.Timeline)
            self._turn = turn
            self._check()
            _require(turn.line == self._line and turn.text == fc.GRAMMAR[self._index]
                     and fc.sha(turn.cue) == fc.WAV[f"c{self._index}"]
                     and fc.sha(turn.reply) == fc.WAV[self._line])
            self._pcm = fc._samples(turn.reply)
            self._check()
            return "pending"
        except Exception:
            return self.interrupt()

    def _evidence(self, pair):
        _require(type(pair) is Pair and type(pair.audio) is bytes and len(pair.audio) <= 250000
                 and fc.sha(pair.audio) == fc.WAV[self._line])
        _validate(pair.glb, fc._samples(pair.audio))
        return _json(dict(request_sha256=self._grant.input_digest, reply_sha256=fc.sha(pair.audio),
                          glb_sha256=fc.sha(pair.glb), expires_ns=self._grant.expires_ns))

    def set_paused(self, paused):
        """Trusted driver control. A pause does not extend consent."""
        try:
            self._check()
            _require(type(paused) is bool and self._turn is not None)
            self._turn.timeline.paused = paused
        except Exception:
            return self.interrupt()

    def advance(self, request):
        """One pull, never a partial clip."""
        try:
            self._permit(request)
            _require(self._turn is not None)
            timeline = self._turn.timeline
            block = timeline.pull()
            self._check()
            if timeline.paused:
                _require(block is None)
                return "paused"
            start = len(self._blocks)*220
            end = min(len(self._pcm), start+220)
            _require(block == (start, end, max(map(abs, self._pcm[start:end]))))
            self._blocks.append(block)
            if end < len(self._pcm):
                return "pending"
            _require(timeline.pull() is None)
            self._check()
            audio, glb = self._turn.reply, _encode(self._pcm, self._blocks)
            evidence = self._evidence(Pair(audio, glb, b""))
            self._clear()
            self._permit(request)
            self._seal = fc.sha(evidence)
            return Pair(audio, glb, evidence)
        except Exception:
            return self.interrupt()

    def _verify(self, pair):
        _require(self._seal is not None and type(pair) is Pair and type(pair.evidence) is bytes
                 and pair.evidence == self._evidence(pair) and fc.sha(pair.evidence) == self._seal)

    def replay(self, request, pair):
        try:
            self._permit(request)
            self._verify(pair)
            self._check()
            return pair
        except Exception:
            return self.interrupt()

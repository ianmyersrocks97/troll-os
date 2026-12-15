"""W13 trusted single-driver development recording. No device, file output or player."""
import math
import os
import struct
import time
from bisect import bisect_right

from scaffold.runner import expression_track as et, file_character as fc, stage_receipt as stage
from scaffold.runner.file_primitives import _require

PACKET = fc.LEDGER / "packets/W13/a1"
OP = "desk_avi"
WIDTH, HEIGHT, FPS = 160, 120, 30
FRAME = WIDTH * HEIGHT * 3
LIMIT = 10 << 20
INK, MILK, PEACH = 0x261C39, 0xFFF8DE, 0xFF897B
# enamel shadow, body, rim, face
PALETTE = {
    "FERN": (0x226C68, 0x57BC82, 0xC2ED87, 0xEEFFB9),
    "RAMI": (0x9C4453, 0xF79651, 0xFFD773, 0xFFE1A6),
    "WISP": (0x4E4BA0, 0x7C95EB, 0x82F6EF, 0xCDF8FF),
}


class _Dib:
    """Inclusive pixel spans on a bottom-up 24-bit DIB. Row width is DWORD aligned."""
    def __init__(self, base):
        self.pixels = bytearray(base)

    def box(self, left, top, right, bottom, color):
        row = color.to_bytes(3, "little") * (right-left+1)
        for y in range(top, bottom+1):
            at = ((HEIGHT-1-y)*WIDTH+left)*3
            self.pixels[at:at+len(row)] = row

    def oval(self, x, y, a, b, color):
        for dy in range(-b, b+1):
            r = math.isqrt(a*a*(b*b-dy*dy)) // b
            self.box(x-r, y+dy, x+r, y+dy, color)

    def star(self, x, y, color):
        self.box(x-2, y, x+2, y, color)
        self.box(x, y-3, x, y+3, color)


def _portrait(actor, lift, blink):
    """Midnight desk. A sprout in stoneware, a library cat and a workshop lantern."""
    d = _Dib(FRAME)
    box, oval = d.box, d.oval
    shade, coat, edge, face = PALETTE[actor]
    for y in range(94):
        box(0, y, 159, y, 0x141932 + (y//4)*0x020205)
    # Arched window, moon and layered rooftops
    oval(80, 54, 52, 51, 0x5C577C)
    oval(80, 54, 50, 49, 0x263565)
    oval(110, 32, 11, 11, 0xFFD894)
    oval(106, 28, 9, 9, 0x263565)
    for x, y in ((38, 37), (123, 44), (51, 22), (131, 65), (13, 49), (144, 23), (100, 17)):
        d.star(x, y, 0xFFE09A)
    for x, y in ((2, 73), (16, 59), (28, 69), (111, 73), (128, 70), (145, 54)):
        box(x, y, x+13, 94, 0x28284C)
        for yy in range(y+5, 92, 8):
            box(x+4, yy, x+6, yy+2, 0xE6A779)
    box(0, 92, 159, 119, 0x89485B)
    box(0, 92, 159, 94, 0xFFB579)
    box(0, 111, 159, 119, 0x512D4A)
    box(0, 112, 159, 113, 0xB6605D)
    oval(80, 101, 44, 7, 0x5C3249)
    # Pocket notebook with bookmark and a tiny cup with a reflection
    box(9, 94, 37, 101, INK)
    box(12, 96, 36, 99, MILK)
    box(8, 92, 37, 94, coat)
    box(29, 95, 31, 102, PEACH)
    oval(147, 93, 6, 6, MILK)
    oval(147, 93, 4, 4, INK)
    oval(137, 101, 13, 2, 0x5C3249)
    box(128, 86, 145, 98, edge)
    oval(137, 98, 8, 3, coat)
    oval(137, 86, 9, 3, MILK)
    oval(137, 86, 7, 2, INK)
    box(131, 90, 132, 95, MILK)
    oval(80, 88, 26, 16, INK)
    oval(80, 87, 24, 15, shade)
    oval(80, 86, 21, 13, coat)
    oval(80, 91, 6, 6, INK)
    d.star(80, 91, edge)
    for sign in (-1, 1):
        x = 80+22*sign
        oval(x, 97, 9, 6, INK)
        oval(x, 96, 7, 5, edge)
        oval(x-2, 95, 2, 1, MILK)
    y = 55-lift
    if actor == "FERN":
        box(78, y-34, 81, y-18, INK)
        for s in (-1, 1):
            for j in range(24):
                x, h = 80+s*j, y-28-j//2
                r = min(7, j, 23-j)
                box(x, h-r-1, x, h+r+1, INK)
                if r:
                    box(x, h-r, x, h+r, coat)
                    box(x, h-r, x, h-1, edge)
                    box(x, h, x, h, shade)
    elif actor == "RAMI":
        for s in (-1, 1):
            for j in range(25):
                x, r = 80+s*(28-j//3), j//2+1
                box(x-r, y-36+j, x+r, y-36+j, INK)
                if j >= 6:
                    box(x-r+3, y-36+j, x+r-3, y-36+j, PEACH)
    else:
        box(78, y-32, 82, y-19, INK)
        oval(80, y-33, 7, 7, INK)
        oval(80, y-33, 5, 5, edge)
        d.star(80, y-33, MILK)
        for x in (44, 116):
            oval(x, y, 9, 15, INK)
            oval(x, y, 7, 13, shade)
            box(x-3, y-6, x+3, y+6, edge)
    oval(80, y, 37, 30, INK)
    oval(80, y, 35, 28, shade)
    oval(80, y-2, 35, 26, coat)
    oval(77, y-4, 31, 23, edge)
    oval(80, y+3, 30, 22, face)
    oval(65, y-20, 6, 2, MILK)
    for s in (-1, 1):
        x = 80+15*s
        oval(x+s*6, y+7, 5, 2, PEACH)
        if actor == "RAMI":
            box(77, y-4, 83, y-3, shade)
            oval(x, y-3, 12, 11, shade)
            oval(x, y-3, 10, 9, face)
        if blink:
            box(x-5, y-3, x+5, y-2, INK)
        else:
            oval(x, y-3, 5, 7, INK)
            oval(x, y, 3, 2, shade)
            oval(x-1, y-6, 2, 2, MILK)
            box(x+2, y-2, x+2, y-2, MILK)
    return bytes(d.pixels)


def _frame(actor, i, keys, cache):
    # LINEAR translation X from W13-TRACK's validated, sole aa channel.
    times, values = keys
    t = i/FPS
    left = bisect_right(times, t)-1
    frac = (t-times[left])/(times[left+1]-times[left])
    weight = values[left] + frac*(values[left+1]-values[left])
    lift = min(i%16, 16-i%16)//4
    pose = lift, 41 <= i <= 43
    if pose not in cache:
        cache[pose] = _portrait(actor, *pose)
    d = _Dib(cache[pose])
    # A little firefly gives each presentation slot its own visible position.
    x, y = 17+2*i, 4+abs(i%16-8)//5
    d.box(x-8, y, x-3, y, 0xF9A963)
    d.star(x, y, MILK)
    if weight < .00001:
        d.box(74, 65-lift, 86, 66-lift, INK)
        for x in (73, 86):
            d.box(x, 64-lift, x+1, 65-lift, INK)
    else:
        radius = 2+round(6*weight)
        d.oval(80, 63-lift+radius, 8, radius, INK)
        if radius >= 4:
            d.oval(80, 61-lift+2*radius, 4, 1, PEACH)
    _require(len(d.pixels) == FRAME)
    return d.pixels


def _chunk(tag, data):
    # All chunks in this closed profile have even sizes.
    _require(len(data) % 2 == 0)
    return struct.pack("<4sI", tag, len(data)) + data


def _header(n, samples):
    def stream(kind, handler, scale, rate, count, buffer, unit, width, height, fmt):
        header = struct.pack("<4s4sIHH8I4h", kind, handler, 0, 0, 0, 0, scale, rate, 0,
                             count, buffer, 0xFFFFFFFF, unit, 0, 0, width, height)
        return _chunk(b"LIST", b"strl" + _chunk(b"strh", header) + _chunk(b"strf", fmt))

    block = 2 * et.STEP
    main = struct.pack("<14I", round(1_000_000/FPS), (FRAME+block+16)*FPS, 0, 0x110,
                       n, 0, 2, FRAME, WIDTH, HEIGHT, 0, 0, 0, 0)
    dib = struct.pack("<IiiHH6I", 40, WIDTH, HEIGHT, 1, 24, 0, FRAME, 0, 0, 0, 0)
    pcm = struct.pack("<HHIIHH", 1, 1, fc.RATE, fc.RATE*2, 2, 16)
    video = stream(b"vids", b"DIB ", 1, FPS, n, FRAME, 0, WIDTH, HEIGHT, dib)
    audio = stream(b"auds", bytes(4), 2, fc.RATE*2, samples, block, 2, 0, 0, pcm)
    return _chunk(b"LIST", b"hdrl" + _chunk(b"avih", main) + video + audio)


class Role:
    """Host-owned, ephemeral conversation context. Only the last receipt survives a turn."""

    def __init__(self, host, actor):
        _require(type(host) is fc.media.MediaHost and type(actor) is str and actor in PALETTE)
        self.host, self.actor = host, actor
        self._last = self._live = None
        self._serial = 0
        self._nonce = os.urandom(16).hex()

    def close(self):
        if self._live is not None:
            self._live.interrupt()
        self._last = self._nonce = None

    def proposal(self, index, track, pair):
        work, request = et.manifest(self.actor, index)
        _require(self._nonce and type(track) is et.Track and track.request == request
                 and track._speech.host is self.host)
        track._check()
        track._verify(pair)
        return et._json(dict(work=work, actor=self.actor, index=index, operation=OP,
                             profile="desk-160x120-30-v1", turn=fc.sha(request), audio=fc.sha(pair.audio),
                             track=fc.sha(pair.glb), evidence=fc.sha(pair.evidence), context=self._nonce,
                             generation=self._serial, previous=self._last))


class Recorder:
    """One approval, one render. Never expose a prefix. A failure consumes the binding."""

    def __init__(self, role, index, track, pair, grant):
        _require(type(role) is Role and type(grant) is stage.Grant)
        self.request = role.proposal(index, track, pair)
        directory = track._speech.directory
        _require(grant.vault_ref is None and type(grant.operation) is str and grant.operation == OP
                 and type(grant.work_id) is str and grant.work_id == track._speech.work
                 and type(grant.destination) is type(directory) and str(grant.destination) == str(directory/OP)
                 and type(grant.input_digest) is str and grant.input_digest == fc.sha(self.request)
                 and type(grant.expires_ns) is int and grant.active()
                 and grant.expires_ns <= min(time.time_ns()+15_000_000_000, track._grant.expires_ns)
                 and not os.path.lexists(PACKET/"STOP") and not os.path.lexists(grant.destination))
        self._role, self._grant, self._track, self._pair = role, grant, track, pair
        self._deadline = time.monotonic()+15
        self._seal = None
        self._movi, self._idx, self._cache = bytearray(b"movi"), bytearray(), {}
        self.frames = 0
        self._samples = (len(pair.audio)-46)//2
        self._count = (self._samples+et.STEP-1)//et.STEP
        _require(0 < self._count <= 63)
        n = self._count+1
        # The validated profile has two contiguous buffer views at the end of the GLB.
        times = struct.unpack_from(f"<{n}f", pair.glb, len(pair.glb)-n*16)
        values = [v for v, in struct.iter_unpack("<f8x", pair.glb[-n*12:])]
        self._keys = times, values
        if role._live is not None:
            role._live.interrupt()
        role._serial += 1
        role._live = self

    def _check(self):
        _require(self._role._live is self and time.monotonic() < self._deadline
                 and self._grant.active() and not os.path.lexists(PACKET/"STOP")
                 and not os.path.lexists(self._grant.destination))
        self._track._check()

    def _permit(self, request):
        _require(type(request) is bytes and request == self.request)
        self._check()
        self._role.host._permit(self._grant)
        self._check()

    def _source(self):
        _require(self._track.replay(self._track.request, self._pair) is self._pair)
        self._check()

    def _clear(self):
        self._movi.clear()
        self._idx.clear()
        self._cache.clear()
        self._keys = None

    def interrupt(self):
        self._grant.revoke()
        self._clear()
        self._seal = self._pair = None
        if self._role._live is self:
            self._role._live = None
        return "denied"

    def advance(self, request):
        try:
            self._permit(request)
            i = self.frames
            _require(self._seal is None and i < self._count)
            if not i:
                self._source()
            frame = _frame(self._role.actor, i, self._keys, self._cache)
            self._check()
            start = 46 + i*et.STEP*2
            pcm = self._pair.audio[start:start+et.STEP*2]
            for tag, data in ((b"00db", frame), (b"01wb", pcm)):
                self._idx.extend(struct.pack("<4sIII", tag, 16, len(self._movi), len(data)))
                self._movi.extend(_chunk(tag, data))
            self._check()
            self.frames += 1
            if self.frames < self._count:
                return "pending"
            avi = _chunk(b"RIFF", b"AVI " + _header(self.frames, self._samples)
                         + _chunk(b"LIST", self._movi) + _chunk(b"idx1", self._idx))
            _require(len(avi) <= LIMIT)
            self._clear()
            self._source()
            self._seal = fc.sha(avi)
            self._permit(request)
            self._role._last = (self._role.actor, self._grant.work_id, self._grant.input_digest, self._seal)
            return avi
        except Exception:
            return self.interrupt()

    def reinspect(self, request, avi):
        """Only the bytes previously released by this live host binding."""
        try:
            self._permit(request)
            _require(self._seal and type(avi) is bytes and len(avi) <= LIMIT and fc.sha(avi) == self._seal)
            self._source()
            self._permit(request)
            return avi
        except Exception:
            return self.interrupt()

"""python -IB scaffold/runner/test_character_recording.py test|contract|security"""
import bisect
import ctypes as ct
import hashlib
import json
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
PACKET = BASE / "ledger/overseer/packets/W13/a1"
WIN = Path("C:/Windows/System32/winmm.dll")
STATS_HOME = None
COHORT = (("FERN", 0), ("RAMI", 0), ("WISP", 0), ("FERN", 1))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pins():
    assert Path(__file__).resolve() == BASE/"scaffold/runner/test_character_recording.py"
    assert PACKET.resolve(strict=True) == PACKET and not os.path.lexists(PACKET/"STOP")
    proof = PACKET/"s9-media-memory.json"
    assert proof.resolve(strict=True) == proof and proof.stat().st_size < 10000
    raw = proof.read_bytes()
    assert sha(raw) == "5d6042966fc991ef4e504abccde08e23f5f6c75a408413790aa098aa2079185a"
    manifest = json.loads(raw)
    for filename, digest in manifest["pins"].items():
        path = BASE/filename
        assert path.resolve(strict=True) == path and path.stat().st_size < 6000000
        assert sha(path.read_bytes()) == digest
    assert WIN == WIN.resolve(strict=True) == Path(manifest["result"]["path"])
    assert not any(p.lstat().st_file_attributes & 1024 for p in (WIN, *WIN.parents))
    info = WIN.stat()
    assert info.st_size == 236760 and info.st_nlink == 2 and sha(WIN.read_bytes()) == manifest["result"]["sha256"]
    return info.st_dev, info.st_ino, info.st_mtime_ns


def preflight():
    tf.pins()
    tt.pins()
    w.preflight()
    assert tf.PYTHON == w.PYTHON
    packages = w.PYTHON.parents[1]/"Lib/site-packages"
    for name in ("W05/a1/s9-dbos-preflight.json", "W06/a1/s9-resources-preflight.json"):
        # Both preflight hashes were checked in pins().
        for dist, spec in json.loads((PACKET.parents[1]/name).read_bytes())["records"].items():
            if "version" in spec:
                dist = dist.replace("-", "_")+"-"+spec["version"]+".dist-info"
            path = packages/dist/"RECORD"
            assert path.resolve(strict=True) == path and path.stat().st_size < 5000000
            assert sha(path.read_bytes()) == spec.get("record", spec.get("record_hash"))


def launch(mode):
    assert Path.cwd().resolve() == BASE
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(dir=tf.PACKET, prefix="turns-") as tmp:
        assert Path(tmp).resolve() == Path(tmp)
        env = tf.private_env(tmp)
        env.update(PATH=str(tf.PYTHON.parent)+";"+env["PATH"], PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([str(tf.PYTHON), "-IB", __file__, mode, "--child"], cwd=tmp, env=env,
                       timeout=120, stdin=subprocess.DEVNULL, check=True)
    assert not os.path.lexists(tmp) and pins() == initial
    preflight()
    print("PASS", mode, "scratch-removed seconds", round(time.perf_counter()-started, 3))


def scope(event, args):
    if event in ("socket.connect", "socket.getaddrinfo"):
        assert STATS_HOME and group == "test"
        if event == "socket.connect":
            assert args[1] == ("127.0.0.1", 4456)
        else:
            assert args[0] == "127.0.0.1"
    if event in ("socket.bind", "socket.sendto", "os.system", "os.spawn", "os.exec"):
        raise PermissionError("scope")
    if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC):
        if not isinstance(args[0], int):
            assert Path(args[0]).resolve().is_relative_to(STATS_HOME or here)
    tt.observe(event, args)


def stats():
    global STATS_HOME
    assert group == "test" and STATS_HOME is None and pins() == initial
    preflight()
    with tempfile.TemporaryDirectory(prefix="stats-", dir=PACKET) as tmp:
        home = Path(tmp)
        assert home.resolve(strict=True) == home and not any(home.iterdir())
        STATS_HOME = home
        try:
            start = time.perf_counter()
            owner, counts = w._stats(home)
            elapsed = time.perf_counter()-start
        except Exception as exc:
            # Never emit an exception payload from the authentication boundary.
            safe = ("OBS listener", "OBS identity", "portable stats helper", "stats port",
                    "OBS change", "stats destination or redirect", "stats DNS", "stats output",
                    "stats scope", "no stats connection")
            reason = str(exc) if type(exc) is PermissionError and str(exc) in safe else type(exc).__name__
            raise RuntimeError("GetStats unavailable: "+reason) from None
        finally:
            STATS_HOME = None
    assert elapsed <= 2 and not os.path.lexists(tmp) and 0 < counts["activeFps"] <= 240
    assert all(type(counts[k]) is int and 0 <= counts[k] < 2**63 for k in w.FRAMES)
    assert all(counts[b] <= counts[a] for a, b in zip(w.FRAMES[::2], w.FRAMES[1::2]))
    return owner, counts, start, round(elapsed*1000, 3)


def read_avi(raw, samples):
    """Parse only the closed RIFF profile. Each descent is expected, never input-driven."""
    assert type(raw) is bytes and 0 < len(raw) <= 10485760
    n = math.ceil(samples*30/22050)
    assert 1 <= n <= 63
    spans, index, packets = [], [], []

    def chunk(offset, end, tag, size, depth, form=b""):
        assert offset % 2 == 0 and offset+8+size <= end
        assert raw[offset:offset+4] == tag and int.from_bytes(raw[offset+4:offset+8], "little") == size
        body = offset+8
        assert raw[body:body+len(form)] == form
        spans.append((depth, tag, body, size, form))
        return body+len(form), body+size

    # 4 bytes of form, 8+56 main header, 2 stream lists (124 and 100 bytes).
    top, end = chunk(0, len(raw), b"RIFF", len(raw)-8, 0, b"AVI ")
    hd, hd_end = chunk(top, end, b"LIST", 292, 1, b"hdrl")
    av, pos = chunk(hd, hd_end, b"avih", 56, 2)
    assert struct.unpack_from("<14I", raw, av) == (
        33333, 1772580, 0, 272, n, 0, 2, 57600, 160, 120, 0, 0, 0, 0)
    for video in (True, False):
        sh, pos = chunk(pos, hd_end, b"LIST", 116 if video else 92, 2, b"strl")
        header, fmt = chunk(sh, pos, b"strh", 56, 3)
        assert raw[header:header+8] == (b"vidsDIB " if video else b"auds"+bytes(4))
        assert raw[header+8:header+20] == bytes(12)
        assert struct.unpack_from("<7I4h", raw, header+20) == (
            (1, 30, 0, n, 57600, 4294967295, 0, 0, 0, 160, 120) if video else
            (2, 44100, 0, samples, 1470, 4294967295, 2, 0, 0, 0, 0))
        data, stop = chunk(fmt, pos, b"strf", 40 if video else 16, 3)
        assert stop == pos
        if video:
            assert struct.unpack_from("<IiiHHIIIIII", raw, data) == (40, 160, 120, 1, 24, 0, 57600, 0, 0, 0, 0)
        else:
            assert struct.unpack_from("<HHIIHH", raw, data) == (1, 1, 22050, 44100, 2, 16)
    assert pos == hd_end
    length = 4+57616*n+samples*2
    pos, stop = chunk(hd_end, end, b"LIST", length, 1, b"movi")
    origin = pos-4
    for i in range(n):
        start = 735*i
        count = min(samples-start, 735)
        frame, pos = chunk(pos, stop, b"00db", 57600, 2)
        audio, pos = chunk(pos, stop, b"01wb", 2*count, 2)
        packets.append((frame, audio, start, count))
        index.extend(((b"00db", 16, frame-8-origin, 57600), (b"01wb", 16, audio-8-origin, count*2)))
    assert pos == stop
    idx, pos = chunk(stop, end, b"idx1", 32*n, 1)
    assert pos == end and list(struct.iter_unpack("<4sIII", raw[idx:])) == index
    return spans, packets


def winmm(verified, spans):
    """Positive test only, after RIFF, all pixels and all samples have passed."""
    assert pins() == initial
    u, s, p = ct.c_uint32, ct.c_int32, ct.c_void_p

    class Info(ct.Structure):
        _pack_ = 1
        _fields_ = [("dwFlags", u), ("fccIOProc", u), ("pIOProc", p), ("wErrorRet", u),
                    ("htask", p), ("cchBuffer", s), ("pchBuffer", p), ("pchNext", p),
                    ("pchEndRead", p), ("pchEndWrite", p), ("lBufOffset", s), ("lDiskOffset", s),
                    ("adwInfo", u*3), ("dwReserved1", u), ("dwReserved2", u), ("hmmio", p)]

    class Chunk(ct.Structure):
        _pack_ = 1
        _fields_ = [("ckid", u), ("cksize", u), ("fccType", u), ("dwDataOffset", u), ("dwFlags", u)]

    assert ct.sizeof(Info) == 100 and ct.sizeof(Chunk) == 20
    dll = ct.WinDLL(str(WIN), winmode=0x800)
    P = ct.POINTER(Chunk)
    dll.mmioOpenW.restype, dll.mmioOpenW.argtypes = p, [ct.c_wchar_p, ct.POINTER(Info), u]
    dll.mmioDescend.restype, dll.mmioDescend.argtypes = u, [p, P, P, u]
    dll.mmioAscend.restype, dll.mmioAscend.argtypes = u, [p, P, u]
    dll.mmioRead.restype, dll.mmioRead.argtypes = s, [p, p, s]
    dll.mmioClose.restype, dll.mmioClose.argtypes = u, [p, u]
    buf = ct.create_string_buffer(verified, len(verified))
    info = Info(fccIOProc=int.from_bytes(b"MEM ", "little"), cchBuffer=len(buf), pchBuffer=ct.addressof(buf))
    stack = []
    handle = dll.mmioOpenW(None, ct.byref(info), 0)
    assert handle
    try:
        for depth, tag, offset, size, form in spans:
            while len(stack) > depth:
                assert dll.mmioAscend(handle, ct.byref(stack.pop()), 0) == 0
            assert len(stack) == depth
            current = Chunk()
            parent = ct.byref(stack[-1]) if stack else None
            assert dll.mmioDescend(handle, ct.byref(current), parent, 0) == 0
            assert current.ckid.to_bytes(4, "little") == tag
            assert current.dwDataOffset == offset and current.cksize == size
            if form:
                assert current.fccType.to_bytes(4, "little") == form
            else:
                part = ct.create_string_buffer(size)
                assert dll.mmioRead(handle, part, size) == size and part.raw == verified[offset:offset+size]
            stack.append(current)
        while stack:
            assert dll.mmioAscend(handle, ct.byref(stack.pop()), 0) == 0
    finally:
        assert dll.mmioClose(handle, 0) == 0
        assert pins() == initial and buf.raw == verified
    print("WinMM verified_chunks", len(spans), "closed", flush=True)


def geometry(raw, packets, actor, keys):
    """Read the visible pose at each PTS. No calls into the rasterizer."""
    times, values = keys
    heights = []
    static = {}
    # The firefly crosses a static nine-row sky. Recover unobscured halves at opposite ends.
    sky = []
    for y in range(9):
        offset = (119-y)*480
        a = packets[-1][0]+offset
        b = packets[0][0]+offset
        sky.append(raw[a:a+240]+raw[b+240:b+480])
    face, crown = {
        "FERN": (0xEEFFB9, (68, -34, 0x226C68)),
        "RAMI": (0xFFE1A6, (56, -24, 0xFF897B)),
        "WISP": (0xCDF8FF, (42, 0, 0x82F6EF)),
    }[actor]
    for i, (offset, _, _, _) in enumerate(packets):
        frame = bytearray(raw[offset:offset+57600])

        def color(x, y):
            at = (119-y)*480+x*3
            return int.from_bytes(frame[at:at+3], "little")

        x0, y0 = 17+i*2, 4+int(i % 16 in (0, 1, 2, 3, 13, 14, 15))
        for y, row in enumerate(sky):
            target = bytearray(row)
            if abs(y-y0) <= 3:
                target[3*x0:3*x0+3] = bytes.fromhex("de f8 ff")
            if y == y0:
                target[(x0-8)*3:(x0-2)*3] = bytes.fromhex("63 a9 f9")*6
                target[(x0-2)*3:(x0+3)*3] = bytes.fromhex("de f8 ff")*5
            assert frame[(119-y)*480:(120-y)*480] == target
        center = 55-(0, 0, 0, 0, 1, 1, 1, 1, 2, 1, 1, 1, 1, 0, 0, 0)[i % 16]
        closed = i in (41, 42, 43)
        assert color(crown[0], center+crown[1]) == crown[2] and color(80, center) == face
        for x in (65, 95):
            assert color(x, center-3) == 0x261C39
            assert color(x-1, center-6) == (face if closed else 0xFFF8DE)
        # Interpolate at the exact video presentation instant, including float32 time error.
        target = i/30
        k = max(1, bisect.bisect_left(times, target))
        u, v = times[k-1:k+1]
        level = ((v-target)*values[k-1]+(target-u)*values[k])/(v-u)
        assert abs(level-values[i]) < 1e-5
        radius = 0 if level < 1e-5 else 2+int(.5+level*6)
        heights.append(radius)
        for dy in range(17):
            for dx in range(-8, 9):
                expected = face
                if radius:
                    if dx*dx*radius**2 + (dy-radius)**2*64 <= radius**2*64:
                        expected = 0x261C39
                    if radius >= 4 and dx*dx+16*(dy+2-2*radius)**2 <= 16:
                        expected = 0xFF897B
                elif (dy in (2, 3) and abs(dx) <= 6) or (dy in (1, 2) and abs(dx) in (6, 7)):
                    expected = 0x261C39
                assert color(80+dx, center+8+dy) == expected, (i, dx, dy, radius)
            at = (119-center-8-dy)*480+72*3
            frame[at:at+51] = bytes(51)
        # Every other pixel must recur exactly at every repeat of the pose.
        rest = frame[:111*480]
        assert static.setdefault((center, closed), rest) == rest
    assert len(static) == 4 and heights[0] == heights[-1] == 0 and max(heights) >= 4
    return [i for i, r in enumerate(heights) if r]


def inspect(raw, actor, original, keys):
    spans, packets = read_avi(raw, len(original))
    assert len(packets)+1 == len(keys[0])
    for _, offset, start, count in packets:
        assert struct.unpack_from(f"<{count}h", raw, offset) == original[start:start+count]
    active = geometry(raw, packets, actor, keys)
    return spans, packets, active


def source(actor, index):
    track, req, _, permission, turn = tt.start(actor, index)
    cue = tf.decode(turn.cue, tf.CUES[index][1])
    spoken = [i for i, sample in enumerate(cue) if abs(sample) >= 512]
    assert (turn.first, turn.last, turn.end) == (spoken[0], spoken[-1]+1, spoken[-1]+2206)
    assert turn.end <= len(cue)
    assert f"{turn.line}='{tf.ORACLE[actor][2][index][1]}'" in fc.SYNTH
    start = time.perf_counter()
    pair = tt.finish(track, req)
    elapsed = fc._elapsed(start)
    assert type(pair) is et.Pair and pair.audio == turn.reply and not track._blocks
    print("source", actor, index, "end_sample", turn.end, "speech_stage_ms", *turn.stage_ms,
          "track_ms", elapsed, flush=True)
    tt.inspect(actor, index, permission, pair)
    samples = tf.decode(turn.reply, tf.ORACLE[actor][2][index][2])
    return index, track, pair, samples, tt.unpack(pair.glb, len(samples))


def approval(role, turn, life=12):
    index, track, pair, _, _ = turn
    request = role.proposal(index, track, pair)
    work = f"HX-W13-{role.actor}-{index}"
    return stage.Grant(work, "desk_avi", here/work/"desk_avi", sha(request),
                       time.time_ns()+int(life*1e9))


def bind(role, turn):
    return rec.Recorder(role, *turn[:3], approval(role, turn))


def complete(job, turn, report=False):
    index, track, pair, samples, keys = turn
    actor = job._role.actor
    count = len(tt.launches)
    start = time.perf_counter()
    for _ in range(63):
        raw = job.advance(job.request)
        if raw != "pending":
            break
    elapsed = fc._elapsed(start)
    assert type(raw) is bytes and not job._cache and not job._idx and not job._movi
    assert job.reinspect(job.request, raw) is raw and count == len(tt.launches)
    assert not job._grant.destination.exists()
    spans, packets, moving = inspect(raw, actor, samples, keys)
    n = len(packets)
    assert job.frames == n and len(raw) == 332+57648*n+2*len(samples)
    last = packets[-1][3]
    slack = 735*n-len(samples)
    assert 0 <= slack == 735-last < 735 and abs(keys[0][-1]*22050-len(samples)) < .01
    winmm(raw, spans)
    assert job.reinspect(job.request, raw) is raw
    print("verified", actor, index, "render_ms", elapsed, "all_index_entries", 2*n, "open_frames", len(moving),
          "first_last_open", moving[0], moving[-1], "last_pcm_count", last, "overhang_samples", slack,
          "avi", sha(raw), flush=True)
    if report:
        data = dict(actor=actor, cue_index=index, pcm_samples=len(samples), fps=30, video_frames=n,
                    audio_sha256=sha(pair.audio), glb_sha256=sha(pair.glb), avi_sha256=sha(raw),
                    avi_bytes=len(raw), duration_ms=round(len(samples)*1000/22050, 6),
                    time_bound_ms=round(slack*1000/22050, 6),
                    rounding="ceil(samples/735) frames, PCM duration and video overhang in ms to nearest 1e-6")
        print("REC", json.dumps(data, sort_keys=True), flush=True)
    return raw


def workflow(roles):
    before, first, t0, ms1 = stats()
    seen = set()
    for actor, index in COHORT:
        role = roles[actor]
        previous = {a: r._last for a, r in roles.items()}
        turn = source(actor, index)
        job = bind(role, turn)
        ref = json.loads(job.request)["previous"]
        if index:
            assert ref == list(previous[actor]) and ref[:2] == ["FERN", "HX-W13-FERN-0"]
            assert ref[-1] in seen
        else:
            assert previous[actor] is ref is None
        output = complete(job, turn, True)
        assert role._last == (actor, job._grant.work_id, sha(job.request), sha(output))
        assert all(r._last == previous[a] for a, r in roles.items() if a != actor)
        seen.add(sha(output))
        if not index and actor == "FERN":
            original = turn[2].audio
            fern = job, output
    after, final, t1, ms2 = stats()
    assert before == after and 1.2 <= t1-t0 < 120
    diff = {k: final[k]-first[k] for k in w.FRAMES}
    assert diff["renderTotalFrames"] > 0
    assert all(0 <= diff[b] <= diff[a] for a, b in zip(w.FRAMES[::2], w.FRAMES[1::2]))
    print("host GetStats elapsed_ms", ms1, ms2, "start_separation_s", round(t1-t0, 3),
          "delta", json.dumps(diff, sort_keys=True), flush=True)
    stale, old = fern
    assert stale.reinspect(stale.request, old) == "denied"
    assert len(seen) == 4 and len(tt.launches) == 12
    print("isolated roles", len(roles), "updated reference FERN 0 -> 1, stale refused", flush=True)
    tt.fallback("FERN", 0, original)
    assert len(tt.launches) == 12


def contract(roles):
    fern = source("FERN", 0)
    rami = source("RAMI", 0)
    job = bind(roles["FERN"], fern)
    raw = complete(job, fern)
    second = complete(bind(roles["RAMI"], rami), rami)
    _, packets = read_avi(raw, len(fern[3]))
    _, other = read_avi(second, len(rami[3]))
    n = len(packets)
    idx = len(raw)-32*n

    def alter(offset, data):
        return raw[:offset]+data+raw[offset+len(data):]

    def reject(name, bad, same_layout=False):
        assert type(bad) is not bytes or bad != raw
        if same_layout:
            assert read_avi(bad, len(fern[3]))[1] == packets
        try:
            inspect(bad, "FERN", *fern[3:])
        except AssertionError:
            print("rejected", name, "intact_layout", same_layout, flush=True)
            return
        raise AssertionError(name)

    for name, offset, data in (
        ("riff-length", 4, bytes(4)), ("hdrl", 20, b"movi"), ("count", 48, bytes(4)),
        ("fps", 132, bytes(4)), ("frame-count", 140, bytes(4)), ("codec", 188, b"jpeg"),
        ("pcm-rate", 300, bytes(4)), ("chunk-overrun", packets[0][0]-4, b"\xff"*4),
        ("unaligned", packets[-1][1]-4, b"\x01"), ("index-offset", idx+8, b"\x08"),
        ("index-size", idx+12, bytes(4)), ("index-flags", idx+4, bytes(4)),
        ("index-order", idx, raw[idx+16:idx+32]+raw[idx:idx+16]),
    ):
        changed = alter(offset, data)
        assert raw != changed
        reject(name, changed)
    reject("oversize", bytes(10485761))
    reject("truncated", raw[:-2])
    reject("trailing", raw+b"\0\0")
    reject("mutable", bytearray(raw))
    a, b = packets[0][0], packets[1][0]
    swapped = bytearray(raw)
    swapped[a:a+57600], swapped[b:b+57600] = swapped[b:b+57600], swapped[a:a+57600]
    reject("reordered-video", bytes(swapped), True)
    reject("stale-frame", alter(b, raw[a:a+57600]), True)
    reject("changed-pixel", alter(a, bytes([raw[a]^1])), True)
    reject("foreign-actor", alter(a, second[other[0][0]:other[0][0]+57600]), True)
    # These lines share a spoken prefix. Choose the first actually different full PCM slot.
    a, b = next((left[1], right[1]) for left, right in zip(packets, other)
                if left[3] == right[3] == 735 and raw[left[1]:left[1]+1470] != second[right[1]:right[1]+1470])
    reject("foreign-audio", alter(a, second[b:b+1470]), True)
    final = idx-9
    reject("last-sample", alter(final, bytes([raw[final]^1])), True)
    # Move only actual mouth rectangles. Keep the actor, eye poses, firefly, headers,
    # PCM, index and histogram of speaking poses identical, even over the bob cycle.
    late = bytearray(raw)
    for i, (frame, _, _, _) in enumerate(packets):
        j = (i-3) % n
        for y in range(63, 80):
            def mouth(k):
                lift = min(k%16, 16-k%16)//4
                return packets[k][0]+480*(119-y+lift)+216
            dst, src = mouth(i), mouth(j)
            late[dst:dst+51] = raw[src:src+51]
    delayed = bytes(late)
    assert delayed != raw
    reject("100ms-mouth-only", delayed, True)
    assert job.reinspect(job.request, delayed) == job.reinspect(job.request, raw) == "denied"
    assert not job._grant.active() and len(tt.launches) == 6
    print("denied substituted output and stale original, no new speech", flush=True)


def security(roles):
    role = roles["WISP"]
    turn = source("WISP", 0)
    fern = source("FERN", 0)
    sibling = roles["FERN"]
    template = approval(role, turn)
    wrong = approval(sibling, fern)
    first = bind(sibling, fern)
    prior = complete(first, fern)
    assert first._role._last[-1] == sha(prior)
    assert role._last is None and not (template.destination.parent/"review_reel.used").exists()
    for invalid in (None, True, turn[1]._grant, wrong, replace(template, expires_ns=0),
                    replace(template, expires_ns=time.time_ns()+20_000_000_000),
                    replace(template, operation="vrm_aa"), replace(template, work_id=wrong.work_id),
                    replace(template, destination=wrong.destination), replace(template, vault_ref="synthetic"),
                    replace(template, input_digest=wrong.input_digest)):
        tf.rejected(rec.Recorder, role, *turn[:3], invalid)
    tf.rejected(rec.Recorder, role, *fern[:3], template)
    tf.rejected(role.proposal, 0, turn[1], fern[2])
    tf.rejected(role.proposal, 0, turn[1], tt.forge(turn[2], audio=fern[2].audio))
    tf.rejected(role.proposal, 0, turn[1], tt.forge(turn[2], glb=fern[2].glb))
    tf.rejected(role.proposal, True, *turn[1:3])
    req = role.proposal(*turn[:3])
    forged = json.loads(req)
    forged["previous"] = sibling._last
    stale = replace(template, input_digest=sha(et._json(forged)))
    tf.rejected(rec.Recorder, role, *turn[:3], stale)
    for payload in (None, first.request, bytearray(req), req+b" ", b'{"approve":true}', bytes(300000)):
        job = bind(role, turn)
        assert job.advance(payload) == job.advance(job.request) == "denied" and job.frames == 0
    tf.rejected(rec.Recorder, role, *turn[:3], template)
    job = bind(role, turn)
    assert tt.observe_decision(job._grant, lambda: job.advance(job.request), revoke=True) == "denied"
    assert job.frames == 0 and not job._grant.active()
    print("W04 ALLOW revoked on return, missing and foreign grants, state, responses and requests denied", flush=True)
    stop = here/"STOP"
    for event in ("interrupt", "revoke", "STOP", "expiry", "render-error", "revoke-on-release"):
        grant = approval(role, turn, .5 if event == "expiry" else 12)
        job = rec.Recorder(role, *turn[:3], grant)
        prefix = 62 if event == "revoke-on-release" else 13
        for _ in range(prefix):
            assert job.advance(job.request) == "pending"
        assert len(job._movi) == 4+59086*prefix and len(job._idx) == 32*prefix
        assert job._cache and job.frames == prefix
        before = time.perf_counter()
        injected = []

        def fault(frame, kind, result):
            if kind != "return":
                return
            if event == "render-error" and frame.f_code is rec._frame.__code__:
                assert len(result) == 57600
                injected.append(time.perf_counter())
                raise OSError("injected after raster")
            if event == "revoke-on-release" and frame.f_code is host._gateway.decide.__func__.__code__:
                if job.frames == 63 and result.inputs_sha256 == tt.decision_for(grant):
                    assert result.outcome == "ALLOW"
                    injected.append(time.perf_counter())
                    grant.revoke()

        if event == "interrupt":
            job.interrupt()
        elif event == "revoke":
            grant.revoke()
        elif event == "STOP":
            stop.touch(exist_ok=False)
        elif event == "expiry":
            time.sleep(max(0, (grant.expires_ns-time.time_ns())/1e9)+.01)
            assert not grant.active()
            before = time.perf_counter()
        else:
            assert sys.getprofile() is None
            sys.setprofile(fault)
        try:
            assert job.advance(job.request) == "denied"
            elapsed = fc._elapsed(injected[0] if injected else before)
        finally:
            sys.setprofile(None)
            if event == "STOP":
                stop.unlink()
        assert bool(injected) == (event in ("render-error", "revoke-on-release"))
        assert job.frames == prefix + (event == "revoke-on-release")
        assert not job._movi and not job._idx and not job._cache and not grant.active()
        assert role._last is role._live is job._pair is job._keys is job._seal is None
        assert job.advance(job.request) == job.reinspect(job.request, prior) == "denied"
        assert not grant.destination.exists() and not (grant.destination.parent/"review_reel.used").exists()
        assert len(tt.launches) == 6
        print("denied", event, "frames_muxed", job.frames, "samples_muxed", min(735*job.frames, len(turn[3])),
              "released", 0, "denial_ms", elapsed, "cleared", flush=True)
    # A failed recording never retries speech or silently creates a W08 fallback.
    request, grants, edits, _ = tf.approve_edits("WISP", 0, turn[2].audio)
    review = fc.bind_review(host, "WISP", 0, grants, edits)
    assert review(request, fern[2].audio) == "denied"
    edits[-1].revoke()
    assert review(request, turn[2].audio) == "denied"
    assert (template.destination.parent/"review_reel.used").is_file() and not edits[-1].active()
    assert all(not edit.destination.exists() for edit in edits)
    assert len(tt.launches) == 6
    tt.fallback("FERN", 0, fern[2].audio)
    restored = bind(role, turn)
    raw = complete(restored, turn)
    assert role._last[-1] == sha(raw)
    turn[1]._grant.revoke()
    assert restored.reinspect(restored.request, raw) == "denied"
    fern[1]._speech.grants[-1].revoke()
    assert first.reinspect(first.request, prior) == "denied" and len(tt.launches) == 6
    print("explicit fresh recording verified, track and speech revocation refused, new launches 0", flush=True)


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 11):
        raise SystemExit(1)
    initial = pins()
    sys.path.insert(0, str(BASE))
    from scaffold.runner import test_file_character as tf, test_expression_track as tt, resource_window as w
    preflight()
    group = sys.argv[1]
    assert group in ("test", "contract", "security")
    if len(sys.argv) == 2:
        launch(group)
    else:
        here = Path.cwd()
        assert sys.argv[2:] == ["--child"] and Path(sys.executable) == tf.PYTHON
        assert here == here.resolve() == Path(os.environ["HIVE_STATE_DIR"]) and here.parent == tf.PACKET
        assert re.fullmatch("turns-[a-z0-9_]{8}", here.name) and not any(here.iterdir())
        from scaffold.runner import file_character as fc, media_primitives as media, stage_receipt as stage
        from scaffold.runner import expression_track as et, character_recording as rec
        sys.addaudithook(scope)
        with (here/"policy.yaml").open("xb") as policy:
            policy.write(b"policy_version: 1\n")
        host = media.MediaHost(here)
        tf.fc, tf.stage, tf.media = fc, stage, media
        tt.tf, tt.fc, tt.stage, tt.et, tt.host = tf, fc, stage, et, host
        identity = fc._pins()
        roles = {actor: rec.Role(host, actor) for actor in tf.ORACLE}
        try:
            {"test": workflow, "contract": contract, "security": security}[group](roles)
        finally:
            for role in roles.values():
                role.close()
                assert role._last is role._nonce is role._live is None
        print("native launches", len(tt.launches), "all contexts cleared", flush=True)
        assert fc._pins() == identity and pins() == initial
        preflight()

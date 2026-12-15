"""python -IB scaffold/runner/test_expression_track.py test|contract|security"""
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
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W13-TRACK/a1"
PINS = {
    "scaffold/runner/file_character.py": "1a3efdd17d6705610fb96863748f5145731534213a686a4c1a5523f8543b115b",
    "scaffold/runner/test_file_character.py": "2cb1ff61dd99c363575c0778f0103a450df9d59736673a70ed488b9046b433e2",
    "ledger/overseer/packets/W13-FILE/a1/integration.json": "9903e87da7cc48ba68da73714fd97cd6bfcab838bf65e478007dc459754385f7",
}
launches = []


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pins():
    assert Path(__file__).resolve() == BASE / "scaffold/runner/test_expression_track.py"
    assert PACKET.resolve(strict=True) == PACKET and not os.path.lexists(PACKET / "STOP")
    for name, digest in PINS.items():
        path = BASE / name
        assert path.resolve(strict=True) == path and path.stat().st_size < 500000
        assert sha(path.read_bytes()) == digest


def launch(group):
    assert Path.cwd().resolve() == BASE and sys.version_info[:2] == (3, 11)
    with tempfile.TemporaryDirectory(dir=tf.PACKET, prefix="turns-") as tmp:
        assert Path(tmp).resolve() == Path(tmp)
        env = tf.private_env(tmp)
        env.update(PATH=str(tf.PYTHON.parent) + ";" + env["PATH"], PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([str(tf.PYTHON), "-IB", __file__, group, "--child"], env=env,
                       cwd=tmp, timeout=120, stdin=subprocess.DEVNULL, check=True)
    assert not os.path.lexists(tmp)
    tf.pins()
    pins()
    print("PASS", group, "scratch-removed", flush=True)


def observe(event, args):
    if event == "subprocess.Popen":
        prefix = str(fc.SHELL) + " -NoProfile -NonInteractive -NoLogo "
        assert args[0] in (None, str(fc.SHELL)) and args[1].startswith(prefix) and len(launches) < 15
        launches.append(time.monotonic())


def prepare(actor, index):
    _, speech = tf.approve(actor, index, fc.TURN)
    work, request = et.manifest(actor, index)
    grant = stage.Grant(work, "vrm_aa", Path.cwd()/work/"vrm_aa", sha(request),
                        min(g.expires_ns for g in speech))
    return request, speech, grant


def start(actor, index):
    tf.running()
    request, speech, grant = prepare(actor, index)
    track = et.Track(host, actor, index, speech, grant)
    count = len(launches)
    before = time.perf_counter()
    assert track.begin(request) == "pending"
    elapsed = fc._elapsed(before)
    turn = track._turn
    assert len(launches) == count + 3 and turn.text == tf.CUES[index][0]
    assert 0.80 <= turn.confidence <= 1 and turn.line == tf.ORACLE[actor][2][index][0]
    assert sha(turn.cue) == fc.WAV[f"c{index}"] and sha(turn.reply) == fc.WAV[turn.line]
    assert not tuple(grant.destination.parent.glob("native-*"))
    print("speech", actor, index, sha(turn.cue), sha(turn.reply), round(turn.confidence, 5),
          "ms", elapsed, "launches", len(launches)-count, flush=True)
    return track, request, speech, grant, turn


def finish(track, request):
    for _ in range(570):
        answer = track.advance(request)
        if answer != "pending":
            return answer
    raise AssertionError("unbounded")


def capture(actor, index):
    track, request, speech, grant, turn = start(actor, index)
    before = time.perf_counter()
    pair = finish(track, request)
    elapsed = fc._elapsed(before)
    assert type(pair) is et.Pair and pair.audio == turn.reply
    assert not grant.destination.exists() and not track._blocks and track._turn is track._pcm is None
    print("animation", actor, index, "ms", elapsed, "bytes", len(pair.glb), "sha", sha(pair.glb), flush=True)
    return track, request, speech, grant, pair


def unique(pairs):
    assert len(dict(pairs)) == len(pairs)
    return dict(pairs)


def exact(actual, expected):
    """Strict JSON shapes, including integer indices, no bool-as-int or extra fields."""
    assert type(actual) is type(expected)
    if type(expected) is dict:
        assert actual.keys() == expected.keys()
        for key in expected:
            exact(actual[key], expected[key])
    elif type(expected) is list:
        assert len(actual) == len(expected)
        for a, b in zip(actual, expected):
            exact(a, b)
    else:
        assert actual == expected


def unpack(raw, frames):
    """Separate GLB reader. Bounds precede JSON decoding, slicing and float reads."""
    assert type(raw) is bytes and 28 < len(raw) <= 8192 and len(raw) % 4 == 0
    assert raw[:8] == b"glTF\x02\0\0\0" and int.from_bytes(raw[8:12], "little") == len(raw)
    size = int.from_bytes(raw[12:16], "little")
    assert 0 < size <= 2048 and size % 4 == 0 and size+28 < len(raw) and raw[16:20] == b"JSON"
    meta = raw[20:20+size]
    text = meta.rstrip(b" ")
    assert text[:1] == b"{" and text[-1:] == b"}" and size-len(text) < 4
    doc = json.loads(text.decode("ascii"), object_pairs_hook=unique)
    binary = raw[28+size:]
    n = math.ceil(frames / 735) + 1
    assert raw[24+size:28+size] == b"BIN\0"
    assert int.from_bytes(raw[20+size:24+size], "little") == len(binary) == n*16
    views = doc["bufferViews"]
    assert len(views) == 2
    ranges = []
    for view, length in zip(views, (n*4, n*12)):
        offset = sum(len(r) for r in ranges)
        exact(view, {"buffer": 0, "byteOffset": offset, "byteLength": length})
        ranges.append(binary[offset:offset+length])
    times = [entry[0] for entry in struct.iter_unpack("<f", ranges[0])]
    vectors = list(struct.iter_unpack("<3f", ranges[1]))
    assert len(times) == len(vectors) == n and times[0] == 0.
    assert all(math.isfinite(t) and t > s for s, t in zip(times, times[1:]))
    assert all(0 <= x <= 1 and y == z == 0 for x, y, z in vectors)
    ext = "VRMC_vrm_animation"
    exact(doc, {
        "asset": {"version": "2.0"}, "extensionsUsed": [ext],
        "extensions": {ext: {"specVersion": "1.0", "expressions": {"preset": {"aa": {"node": 0}}}}},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "aa"}],
        "buffers": [{"byteLength": len(binary)}], "bufferViews": views,
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": n, "type": "SCALAR",
             "min": [min(times)], "max": [max(times)]},
            {"bufferView": 1, "componentType": 5126, "count": n, "type": "VEC3"}],
        "animations": [{"channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}],
                        "samplers": [{"input": 0, "output": 1, "interpolation": "LINEAR"}]}]})
    return times, [v[0] for v in vectors]


def f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def lag(expected, observed):
    return min(range(-6, 7), key=lambda d: sum((v-observed[(i+d) % len(expected)])**2
                                               for i, v in enumerate(expected)))


def inspect(actor, index, grant, pair):
    """No producer parser or Timeline as ground truth. Visit every signed sample."""
    _, _, rows = tf.ORACLE[actor]
    line, _, frames = rows[index]
    wav = pair.audio
    assert type(wav) is bytes and len(wav) == 46+2*frames and sha(wav) == fc.WAV[line]
    assert int.from_bytes(wav[4:8], "little") == len(wav)-8 and int.from_bytes(wav[42:46], "little") == 2*frames
    assert type(pair.evidence) is bytes and len(pair.evidence) < 512
    exact(json.loads(pair.evidence, object_pairs_hook=unique),
          dict(request_sha256=grant.input_digest, expires_ns=grant.expires_ns,
               glb_sha256=sha(pair.glb), reply_sha256=sha(wav)))
    pcm = tf.decode(wav, frames)
    times, motion = unpack(pair.glb, frames)
    positions = [i*735 for i in range(len(times)-1)] + [frames]
    drift = max(abs(t*22050-p) for t, p in zip(times, positions))
    assert drift <= 0.5 and times == [f32(p / 22050) for p in positions]
    bins = [0.] * (len(times)-1)
    active = []
    for sample, value in enumerate(pcm):
        if abs(value) > 512:
            active.append(sample)
        key = min(round(sample / 735), len(bins)-1)
        bins[key] = max(bins[key], min(1., (abs(value)-512) / 11776))
    expected = [f32(0.5*v + 0.25*(bins[i-1] if i else 0.) + 0.25*sum(bins[i+1:i+2]))
                for i, v in enumerate(bins)] + [0.]
    assert motion == expected and motion[0] == motion[-1] == 0 and any(0 < v < 1 for v in motion)
    moving = [positions[i] for i, v in enumerate(motion) if v > 0]
    quiet = [i for i in range(len(bins)) if not any(bins[max(0, i-1):i+2])]
    assert quiet and all(motion[i] == 0 for i in quiet)
    assert all(motion[i] > 0 for i, v in enumerate(bins) if v > 0)
    onset, tail = moving[0]-active[0], moving[-1]-active[-1]
    assert abs(onset) <= 1102 and abs(tail) <= 1102 and lag(expected, motion) == 0
    print("decoded", actor, index, "samples", frames, "keys", len(times), "moving", len(moving),
          "quiet_windows", len(quiet), "first_pcm_key", active[0], moving[0],
          "last_pcm_key", active[-1], moving[-1], "onset_tail", onset, tail,
          "max_drift_samples", round(drift, 7), "shift_keys", 0, flush=True)
    return motion


def workflow():
    clips = set()
    audio = set()
    for actor, index in (("FERN", 0), ("RAMI", 0), ("WISP", 0), ("FERN", 1)):
        track, request, _, grant, pair = capture(actor, index)
        inspect(actor, index, grant, pair)
        count = len(launches)
        assert track.replay(request, pair) is pair and count == len(launches)
        clips.add(sha(pair.glb))
        audio.add(sha(pair.audio))
    assert len(clips) == len(audio) == 4 and len(launches) == 12
    print("distinct", len(clips), "replay_launches", 0, flush=True)


def fallback(actor, index, source):
    count = len(launches)
    request, grants, edits, original = tf.approve_edits(actor, index, source)
    submit = fc.bind_review(host, actor, index, grants, edits)
    raw, times = submit(request, source)
    assert submit(request, source) == "denied" and len(launches) == count
    samples = tf.decode(raw, 16000)
    peak = tf.ORACLE[actor][1]
    maximum = max(map(abs, original))
    for sample, observed in zip(original, samples, strict=True):
        level = (2*abs(sample)*peak+maximum)//(2*maximum)
        assert observed == (level if sample >= 0 else -level)
    assert max(map(abs, samples)) == peak
    print("fallback", actor, index, "samples", len(samples), "peak", peak, "ms", *times,
          sha(raw), "new_launches", len(launches)-count, flush=True)


def forge(pair, **changes):
    # Recompute public hashes. The trusted host still requires enrollment and ordered motion.
    result = replace(pair, **changes)
    data = json.loads(pair.evidence)
    data.update(glb_sha256=sha(result.glb), reply_sha256=sha(result.audio))
    return replace(result, evidence=json.dumps(data, sort_keys=True, separators=(",", ":")).encode())


def contract():
    session, request, _, grant, pair = capture("FERN", 1)
    other, req2, _, grant2, rami = capture("RAMI", 1)
    weights = inspect("FERN", 1, grant, pair)
    foreign = inspect("RAMI", 1, grant2, rami)
    n = len(weights)
    assert n == len(foreign) and weights != foreign
    raw = pair.glb
    meta_end = 20 + int.from_bytes(raw[12:16], "little")
    base = meta_end + 8
    values = base + 4*n

    def edit(offset, data):
        return raw[:offset] + data + raw[offset+len(data):]

    def altered(before, after):
        text = raw[20:meta_end].rstrip()
        assert before in text
        meta = text.replace(before, after, 1)
        meta += b" " * (-len(meta) % 4)
        return (raw[:8] + struct.pack("<II", len(raw)-meta_end+20+len(meta), len(meta))
                + b"JSON" + meta + raw[meta_end:])

    def motion(xs):
        return raw[:values] + b"".join(struct.pack("<3f", v, 0, 0) for v in xs)

    delayed = weights[-3:] + weights[:-3]
    assert sorted(delayed) == sorted(weights) and lag(weights, delayed) == 3
    assert unpack(motion(foreign), 42759)[1] == foreign
    bad = {
        "shift": motion(delayed), "reverse": motion(reversed(weights)), "actor-motion": motion(foreign),
        "actor-clip": rami.glb, "neutral": motion([0]*n), "over-one": edit(values, struct.pack("<f", 1.01)),
        "nan": edit(values, struct.pack("<f", math.nan)), "extra-axis": edit(values+4, struct.pack("<f", 0.1)),
        "nan-time": edit(base+4, struct.pack("<f", math.nan)), "duplicate": edit(base+4, bytes(4)),
        "descending": edit(base+8, struct.pack("<f", 0.001)), "drift": edit(base+4, struct.pack("<f", 0.034)),
        "magic": edit(0, b"vrma"), "version": edit(4, b"\x01"), "size": edit(8, bytes(4)),
        "json-overrun": edit(12, b"\xff"*4), "bin-size": edit(meta_end, bytes(4)),
        "chunk": edit(meta_end+4, b"JSON"), "padding": edit(meta_end-1, b"\0"),
        "short": raw[:-4], "unaligned": raw[:-1], "oversize": bytes(8193),
        "external": altered(b'"buffers":[{', b'"buffers":[{"uri":"file:x",'),
        "extra": altered(b'"scene":0', b'"scene":0,"extras":{"valid":true}'),
        "repeated": altered(b'"scene":0', b'"scene":0,"scene":0'),
        "bool": altered(b'"scene":0', b'"scene":false'),
        "binding": altered(b'"aa":{"node":0}', b'"aa":{"node":1}'),
        "offset": altered(b'"byteOffset":0', b'"byteOffset":4'),
        "target": altered(b'"translation"', b'"rotation"'),
        "interpolation": altered(b'"LINEAR"', b'"STEP"'),
        "component": altered(b'5126', b'5125'),
        "range": altered(b'"min":[0.0]', b'"min":[0.1]'),
        "count": altered(b'"count":60', b'"count":59'),
    }
    cases = {name: forge(pair, glb=data) for name, data in bad.items()}
    cases.update(swapped=forge(pair, audio=rami.audio, glb=rami.glb),
                 missing=forge(pair, audio=pair.audio[:-2]), changed=forge(pair, audio=pair.audio[:-2]+b"\x01\0"),
                 validity=replace(pair, evidence=pair.evidence[:-1]+b',"valid":true}'))
    for name, forged in cases.items():
        tf.rejected(session._verify, forged)
        try:
            inspect("FERN", 1, grant, forged)
        except (AssertionError, ValueError):
            continue
        raise AssertionError(name)
    assert session.replay(request, cases["actor-motion"]) == "denied"
    assert session.replay(request, pair) == "denied" and not grant.active()
    late = rami.glb[:-n*12] + rami.glb[-36:] + rami.glb[-n*12:-36]
    assert lag(foreign, unpack(late, 43200)[1]) == 3
    assert other.replay(req2, forge(rami, glb=late)) == "denied"
    print("rejected", len(cases), *cases, "shift_samples", lag(weights, delayed)*735, flush=True)
    fallback("FERN", 1, pair.audio)
    assert len(launches) == 6


def decision_for(grant):
    data = dict(kind="PERMISSION_CHECK", tool=grant.operation, allowed_tools=[grant.operation],
                path=str(grant.destination), allowed_roots=[str(grant.destination.parent)],
                input_digest=grant.input_digest)
    return host._module.DecisionRequest.from_mapping(data).sha256()


def observe_decision(grant, action, revoke=False):
    """Observe the real W04 decision as it returns. Never substitute a gateway or turn."""
    answers = []
    code = host._gateway.decide.__func__.__code__

    def trace(frame, event, answer):
        if event == "return" and frame.f_code is code:
            answers.append(answer)
            if revoke:
                grant.revoke()

    assert sys.getprofile() is None
    sys.setprofile(trace)
    try:
        result = action()
    finally:
        sys.setprofile(None)
    assert len(answers) == 1
    decision, m = answers[0], host._module
    assert type(decision) is m.Decision and decision.kind is m.DecisionKind.PERMISSION_CHECK
    assert decision.outcome == "ALLOW" and decision.inputs_sha256 == decision_for(grant)
    assert decision.policy_version == 1
    return result


def security():
    req, speech, template = prepare("FERN", 2)
    other, foreign, wrong = prepare("WISP", 2)
    args = host, "FERN", 2, speech
    for invalid in (None, True, speech[0], wrong, replace(template, expires_ns=0),
                    replace(template, expires_ns=speech[0].expires_ns+1),
                    replace(template, operation="file_timing"), replace(template, vault_ref="synthetic"),
                    replace(template, work_id=wrong.work_id), replace(template, destination=wrong.destination),
                    replace(template, input_digest=wrong.input_digest)):
        tf.rejected(et.Track, *args, invalid)
    tf.rejected(et.Track, host, "FERN", 2, foreign, template)
    tf.rejected(et.Track, host, "OTHER", 2, speech, template)
    tf.rejected(et.Track, host, "FERN", True, speech, template)
    for payload in (None, other, bytearray(req), req+b" ", bytes(300000), {"approved": True},
                    req.replace(b"garden", b"studio"), req.replace(b"aa-30hz", b"aa-60hz"),
                    req.replace(b'"index":2', b'"index":1'), b'{"wav":"X","text":"arbitrary"}'):
        grant = replace(template)
        track = et.Track(*args, grant)
        assert track.begin(payload) == track.begin(req) == "denied"
        assert not grant.active() and not track._blocks
    expiry = replace(template, expires_ns=time.time_ns()+150_000_000)
    track = et.Track(*args, expiry)
    time.sleep(0.16)
    assert track.begin(req) == "denied"
    track = et.Track(*args, template)
    assert observe_decision(template, lambda: track.begin(req), revoke=True) == "denied"
    tf.rejected(et.Track, *args, template)
    assert not launches and not (template.destination.parent/"cue_tts.used").exists()
    print("preflight enrollment manifest grant expiry revoked-at-W04-ALLOW launches", len(launches), flush=True)

    # The real source pauses with a nonempty prefix. Check the entire result after resumption.
    track, req, speech, grant, turn = start("FERN", 0)
    for _ in range(22):
        assert track.advance(req) == "pending"
    prefix = track._blocks.copy()
    track.set_paused(True)
    assert turn.timeline.paused
    assert track.advance(req) == track.advance(req) == "paused" and track._blocks == prefix
    track.set_paused(False)
    assert not turn.timeline.paused
    pair = finish(track, req)
    inspect("FERN", 0, grant, pair)
    assert observe_decision(grant, lambda: track.replay(req, pair)) is pair
    speech[-1].revoke()
    assert track.replay(req, pair) == "denied" and track._seal is None and not grant.active()
    assert len(launches) == 3
    print("paused_samples", prefix[-1][1], "resumed exact, W04 replay, revoked speech refused", flush=True)

    for index, event in enumerate(("source-interrupt", "STOP", "revoke", "interrupt")):
        actor, cue = ("RAMI", index) if index < 3 else ("WISP", 0)
        track, req, _, grant, turn = start(actor, cue)
        for _ in range(22):
            assert track.advance(req) == "pending"
        assert any(block[2] > 512 for block in track._blocks)
        stop = Path.cwd() / "STOP"
        before = time.perf_counter()
        if event == "source-interrupt":
            turn.timeline.interrupt()
        elif event == "STOP":
            stop.touch(exist_ok=False)
        elif event == "revoke":
            grant.revoke()
        else:
            track.interrupt()
        try:
            assert track.advance(req) == "denied"
            elapsed = fc._elapsed(before)
        finally:
            if event == "STOP":
                stop.unlink()
        assert not track._blocks and track._turn is track._pcm is track._seal is None
        assert not grant.active() and turn.timeline.pull() is None and not grant.destination.exists()
        assert track.advance(req) == track.begin(req) == track.replay(req, pair) == "denied"
        assert len(launches) == 6+index*3
        print("cancel", event, "after_samples", 22*220, "denied_ms", elapsed, "cleared", flush=True)


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise SystemExit(1)
    pins()
    sys.path.insert(0, str(BASE))
    from scaffold.runner import test_file_character as tf
    tf.pins()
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
        from scaffold.runner import expression_track as et
        tf.fc, tf.media, tf.stage = fc, media, stage
        with (here / "policy.yaml").open("xb") as policy:
            policy.write(b"policy_version: 1\n")
        host = media.MediaHost(here)
        assert fc._pins()
        sys.addaudithook(observe)
        {"test": workflow, "contract": contract, "security": security}[group]()
        print("native", len(launches), flush=True)
        tf.pins()
        pins()

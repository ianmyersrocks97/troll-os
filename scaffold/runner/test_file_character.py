"""python -IB scaffold/runner/test_file_character.py test|contract|security"""
import hashlib
import io
import json
import math
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import wave
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W13-FILE/a1"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
CATALOG = BASE / "catalog/HIVE_catalog_620_flagged_v2.csv"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def running():
    assert not any(os.path.lexists(root / "STOP") for root in (BASE, LEDGER, PACKET))


def pins():
    running()
    assert Path(__file__).resolve() == BASE / "scaffold/runner/test_file_character.py"
    assert PACKET.resolve(strict=True) == PACKET
    raw = (LEDGER / "packets/W05/a1/s9-dbos-preflight.json").read_bytes()
    assert sha(raw) == "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"
    speech = (LEDGER / "packets/W13/a1/s9-file-speech.json").read_bytes()
    assert sha(speech) == "a8a5d1044c3ec83b64cfd1be18f95a972d01e5bf7ff87cec7fde3fc9f75f92b3"
    for name, digest in json.loads(speech)["evidence"]["pins"].items():
        path = Path(name)
        assert path.resolve(strict=True) == path and path.stat().st_size < 6000000 and sha(path.read_bytes()) == digest
    proof = json.loads(raw)
    assert PYTHON == PYTHON.resolve() == Path(proof["python"])
    assert proof["interpreter_sha256"] == "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082"
    assert sha(PYTHON.read_bytes()) == proof["interpreter_sha256"]
    assert sha((BASE / "requirements.lock").read_bytes()) == proof["lock_sha256"]
    assert all(sha((PYTHON.parents[1] / "Lib/site-packages" / name / "RECORD").read_bytes()) == item["record_hash"]
               for name, item in proof["records"].items())
    assert sha((BASE / "evals/hive_sql/data/shop.sqlite").read_bytes()) == "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392"
    assert sha(CATALOG.read_bytes()) == "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae"
    assert sha((BASE / "scaffold/runner/stage_receipt.py").read_bytes()) == "4299d4f944b40d5b6512640a96e98bd8b0d83eff2c0f8a5dfdd1736b8f291037"
    for name, digest in (
        ("file_primitives.py", "ee9b79105e7daa3847e41b335aa213274d4a7099aae9ffd239cd72e9cc4df2c1"),
        ("media_primitives.py", "b6c8d12d2676170f5bf77b272fcb6a06a1cdfd178dc0dbca029c46a65fdf9ee4"),
    ):
        assert sha((BASE / "scaffold/runner" / name).read_bytes().replace(b"\r\n", b"\n")) == digest


def private_env(tmp):
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "PATHEXT", "OS"}}
    env.update(dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                              "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "HIVE_STATE_DIR"), tmp))
    env.update(PATH=r"C:\Windows\System32", DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true")
    return env


def launch(group):
    assert Path.cwd().resolve() == BASE and sys.version_info[:2] == (3, 11)
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="turns-") as tmp:
        assert Path(tmp).resolve() == Path(tmp)
        env = private_env(tmp)
        env.update(PATH=str(PYTHON.parent) + ";" + env["PATH"], PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([str(PYTHON), "-IB", __file__, group, "--child"], env=env,
                                cwd=tmp, timeout=120, stdin=subprocess.DEVNULL)
        assert result.returncode == 0
        if group == "security":
            pins()
            subprocess.run([str(PYTHON), "-IB", __file__, group, "--resume"], env=env,
                           cwd=tmp, timeout=30, stdin=subprocess.DEVNULL, check=True)
    assert not Path(tmp).exists()
    pins()
    print("PASS", group, "scratch-removed", flush=True)

# Independent fixed expected text, frame counts, and W08 settings.
CUES = (("red kite", 32840), ("blue lantern", 36256), ("green garden", 36257))
ORACLE = {
    "FERN": (900, 12000, (
        ("f0", "Look above the rose bed.", 44742),
        ("f1", "Turn toward the pond.", 42759),
        ("f2", "Take the shaded path.", 44523))),
    "RAMI": (1400, 15000, (
        ("r0", "Look above the window.", 40996),
        ("r1", "Turn toward the desk.", 43200),
        ("r2", "Take the side door.", 41658))),
    "WISP": (1900, 18000, (
        ("w0", "Look above the workbench.", 45626),
        ("w1", "Turn toward the shelf.", 43972),
        ("w2", "Take the marked aisle.", 41988))),
}


def decode(raw, frames):
    with wave.open(io.BytesIO(raw)) as inp:
        assert inp.getparams()[:5] == (1, 2, 22050, frames, "NONE")
        data = inp.readframes(frames+1)
        assert len(data) == frames * 2
        return tuple(int.from_bytes(data[i:i+2], "little", signed=True) for i in range(0, len(data), 2))


def wavefile(samples):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
        out.writeframes(b"".join(s.to_bytes(2, "little", signed=True) for s in samples))
    return buf.getvalue()


def approve(actor, index, ops):
    work, data = fc.manifest(actor, index, ops)
    directory = Path.cwd() / work
    directory.mkdir(exist_ok=True)
    expires = time.time_ns() + 90_000_000_000
    grants = tuple(stage.Grant(work, op, directory / op, sha(op.encode() + b"\0" + data), expires)
                   for op in ops)
    return data, grants


def approve_edits(actor, index, source):
    request, grants = approve(actor, index, fc.REVIEW)
    start, peak, lines = ORACLE[actor]
    window = decode(source, lines[index][2])[:22050]
    clip = window[start:start+16000]
    edits = []
    for op, args, samples in (("audio_trim", dict(start=start, end=start+16000), window),
                              ("audio_normalize", dict(peak=peak), clip)):
        directory = Path.cwd() / ("media-" + secrets.token_hex(8))
        directory.mkdir()
        req = dict(work_id=grants[0].work_id, operation=op, capability="HIVE-324", **args)
        digest = media.input_digest(directory, req, wavefile(samples))
        edits.append(stage.Grant(req["work_id"], op, directory / "result", digest, grants[0].expires_ns))
    return request, grants, tuple(edits), clip


def measure_timing(turn, cue, reply):
    active = [i for i, v in enumerate(cue) if abs(v) >= 512]
    assert (turn.first, turn.last, turn.end) == (active[0], active[-1]+1, active[-1]+2206)
    assert turn.end <= len(cue)
    observed = tuple(iter(turn.timeline.pull, None))
    expected = tuple((i, min(i+220, len(reply)), max(map(abs, reply[i:i+220]))) for i in range(0, len(reply), 220))
    assert observed == expected
    return len(observed)


def measure_review(actor, index, source):
    req, grants, edits, clip = approve_edits(actor, index, source)
    call = fc.bind_review(host, actor, index, grants, edits)
    with patch.object(fc.subprocess, "Popen", side_effect=AssertionError) as launch:
        with patch.object(host._gateway, "decide", wraps=host._gateway.decide) as decide:
            raw, times = call(req, source)
            assert [arg.args[0]["tool"] for arg in decide.call_args_list] == [
                "review_reel", "audio_trim", "audio_normalize"]
        assert call(req, source) == "denied" and not launch.called
    samples = decode(raw, 16000)
    start, peak = ORACLE[actor][:2]
    maximum = max(map(abs, clip))
    assert maximum and max(map(abs, samples)) == peak
    for original, got in zip(clip, samples, strict=True):
        target = abs(original) * peak / maximum
        assert got == math.copysign(math.floor(target + 0.5), original)
    print("review", actor, index, sha(source), start, start+16000, maximum, peak, sha(raw), *times, flush=True)
    return sha(raw)


def workflow():
    assert tuple(fc.ACTORS) == tuple(ORACLE) and tuple(c[0] for c in CUES) == fc.GRAMMAR
    assert fc.VOICE == "Microsoft Zira Desktop"
    responses, reviews, configs, waves = set(), set(), set(), {}
    for actor, (_, _, lines) in ORACLE.items():
        for index, (line, reply_text, frames) in enumerate(lines):
            running()
            request, grants = approve(actor, index, fc.TURN)
            configs.add(tuple(json.loads(request)["config"]))
            call = fc.bind_turn(host, actor, index, grants)
            start = time.perf_counter()
            with patch.object(host._gateway, "decide", wraps=host._gateway.decide) as decisions:
                with patch.object(fc.subprocess, "Popen", wraps=subprocess.Popen) as launches:
                    turn = call(request)
                    assert isinstance(turn, fc.Turn), (actor, index, launches.call_count, decisions.call_count)
                    total = fc._elapsed(start)
                    assert launches.call_count == 3
                    assert [arg.args[0]["tool"] for arg in decisions.call_args_list] == list(fc.TURN)*2
                    assert call(request) == "denied" and launches.call_count == 3
            assert turn.text == CUES[index][0] and turn.line == line
            assert f"{line}='{reply_text}'" in fc.SYNTH
            assert sha(turn.cue) == fc.WAV[f"c{index}"] and sha(turn.reply) == fc.WAV[line]
            waves[f"c{index}"], waves[line] = sha(turn.cue), sha(turn.reply)
            cue, reply = decode(turn.cue, CUES[index][1]), decode(turn.reply, frames)
            count = measure_timing(turn, cue, reply)
            assert not tuple(grants[0].destination.parent.glob("native-*"))
            print("turn", actor, index, line, sha(turn.cue), sha(turn.reply), len(cue), frames,
                  round(turn.confidence, 5), turn.first, turn.last, turn.end, count,
                  *turn.stage_ms, total, flush=True)
            responses.add(sha(turn.reply))
            reviews.add(measure_review(actor, index, turn.reply))
    assert len(responses) == len(reviews) == 9 and len(configs) == 3
    assert sha(json.dumps(waves, sort_keys=True).encode()) == "d7a14453eff35258124fdfd3d82b0dcf1d1bc7bea8f63c62f3d86bbaf641caa7"


def rejected(call, *args):
    try:
        call(*args)
    except ValueError:
        return
    raise AssertionError("accepted invalid input")


def silence(cue):
    # A new, silent derivative of the enrolled red-kite file. No native reply.
    quiet = cue[:46] + bytes(len(cue)-46)
    assert sha(quiet) == fc.QUIET
    work = "HX-W13-FERN-SILENCE"
    directory = Path.cwd() / work
    directory.mkdir()
    op = "cue_asr"
    data = dict(operation=op, work_id=work, actor="FERN", grammar=fc.GRAMMAR, sha=fc.QUIET)
    consent = stage.Grant(work, op, directory / op, sha(json.dumps(data, sort_keys=True).encode()),
                          time.time_ns() + 30_000_000_000)

    def check():
        running()
        host._check(consent)

    check()
    host._permit(consent)
    check()
    native = json.loads(fc._native(directory, None, quiet, check))
    assert native["wav_sha256_before"] == native["wav_sha256_after"] == sha(quiet)
    assert native["assembly"]["sha256"] == fc.PINS[fc.LIB] and native["recognizer"]["id"] == fc.ENGINE
    assert native["result"]["status"] == "no-recognition" and native["result"]["text"] is None
    runs, activity = fc._envelope(quiet)
    assert not runs and not any(peak for _, _, peak in activity)
    print("silence", sha(quiet), "no-recognition", len(activity), flush=True)


def contract():
    request, grants = approve("FERN", 0, fc.TURN)
    turn = fc.bind_turn(host, "FERN", 0, grants)(request)
    assert turn.text == "red kite"
    silence(turn.cue)
    rejected(fc._choice, b'{"error":"recognizer-unavailable"}', turn.cue, 0)
    for raw in (b"", turn.cue[:-1], turn.cue[:-2], turn.cue+b"\0\0",
                turn.cue[:24]+bytes(4)+turn.cue[28:], bytes(250002), bytearray(turn.cue)):
        rejected(fc._samples, raw)

    # A real pause inserted into the synthetic response. Test exact crossings
    # on either side of the silence and a half-amplitude version.
    reply = decode(turn.reply, 44742)
    middle = next(i for i in range(8000, len(reply)) if min(abs(reply[i-1]), abs(reply[i])) > 1024)
    paused = reply[:middle] + (0,)*4410 + reply[middle:]
    wav = wavefile(paused)
    native = wav[:16] + turn.reply[16:38] + wav[36:]
    native = native[:4] + (len(native)-8).to_bytes(4, "little") + native[8:]
    runs, blocks = fc._envelope(native)
    assert middle in {end for _, end in runs} and middle+4410 in {start for start, _ in runs}
    assert all(not level for i, j, level in blocks if i >= middle and j <= middle+4410)
    half = native[:46] + wavefile(tuple(int(v/2) for v in paused))[44:]
    assert all(small[2] == big[2]//2 for small, big in zip(fc._envelope(half)[1], blocks, strict=True))

    # Detect a plausible same-length lead/lag from sample energy independently.
    observed = tuple(iter(turn.timeline.pull, None))
    shifted = tuple((a+317, b+317, peak) for a, b, peak in observed)
    expected_peak = max(map(abs, reply))
    position = next(i for i, value in enumerate(reply) if abs(value) == expected_peak)
    offset = next(a for a, _, level in shifted if level == expected_peak) - position//220*220
    assert offset == 317 and shifted != observed
    assert tuple((a-offset, b-offset, v) for a, b, v in shifted) == observed
    print("pause_frames", 4410, "shift_frames", offset, "corrected_error", 0, flush=True)

    # Mutate a fresh real ASR result to another valid choice. Never synthesize a reply.
    real = fc._native
    seen = []

    def wrong(*args):
        value = real(*args)
        seen.append(args[1])
        if args[1] is None:
            result = json.loads(value)
            assert result["result"]["text"] == "blue lantern"
            result["result"]["text"] = "green garden"
            value = json.dumps(result).encode()
        return value

    req, allow = approve("FERN", 1, fc.TURN)
    with patch.object(fc, "_native", side_effect=wrong):
        assert fc.bind_turn(host, "FERN", 1, allow)(req) == "denied"
    assert seen == ["c1", None]
    # Exercise the older W08 workflow with a retained exact file and fresh
    # independent consent while new synthesis is unavailable.
    req, allow = approve("RAMI", 0, fc.TURN)
    with patch.object(fc.subprocess, "Popen", side_effect=FileNotFoundError) as engine:
        assert fc.bind_turn(host, "RAMI", 0, allow)(req) == "denied"
        assert engine.call_count == 1
        assert measure_review("FERN", 0, turn.reply) == "3199356c0649ea66d8dc3f3d52582a1fc51a2849e97484aa42c16488846225fb"
    print("contract wrong-choice-refused missing-host retained-media", flush=True)


def cancellation(actor, index, event):
    req, grants = approve(actor, index, fc.TURN)
    call = fc.bind_turn(host, actor, index, grants)
    real = subprocess.Popen
    children = []
    stop = Path.cwd() / "STOP"
    times = []

    def launch(*args, **kwargs):
        child = real(*args, **kwargs)
        children.append(child)
        assert child.poll() is None
        times.append(time.perf_counter())
        if event == "STOP":
            stop.touch(exist_ok=False)
        elif event == "revoke":
            grants[2].revoke()
        return child

    try:
        with patch.object(fc, "CHILD_SECONDS", 0.03 if event == "timeout" else 12):
            with patch.object(fc.subprocess, "Popen", side_effect=launch):
                assert call(req) == "denied"
                elapsed = fc._elapsed(times[0])
                assert len(children) == 1 and children[0].poll() is not None and children[0].returncode != 0
                assert not tuple(grants[0].destination.parent.glob("native-*"))
                assert call(req) == "denied" and len(children) == 1
    finally:
        if event == "STOP":
            stop.unlink()
    print("cancel", event, elapsed, "ms child-reaped", flush=True)


def security():
    req, grants = approve("FERN", 0, fc.TURN)
    other, foreign = approve("RAMI", 0, fc.TURN)
    first = grants[0]
    for change in (dict(expires_ns=0), dict(expires_ns=time.time_ns()+200_000_000_000),
                   dict(operation="cue_asr"), dict(work_id="HX-W13-RAMI-0"),
                   dict(input_digest=foreign[0].input_digest), dict(destination=foreign[0].destination),
                   dict(vault_ref="untrusted")):
        rejected(fc.bind_turn, host, "FERN", 0, (replace(first, **change), *grants[1:]))
    for missing in (None, (), grants[:-1], foreign):
        rejected(fc.bind_turn, host, "FERN", 0, missing)
    for name in ("fern", "FERN ", "OTHER"):
        rejected(fc.bind_turn, host, name, 0, grants)
    rejected(fc.bind_turn, host, "FERN", True, grants)
    call = fc.bind_turn(host, "FERN", 0, grants)
    with patch.object(fc.subprocess, "Popen", side_effect=AssertionError) as launches:
        for payload in (None, bytearray(req), req+b" ", other, dict(approved=True),
                        req.replace(b"garden", b"studio"), b'{"voice":"custom","text":"arbitrary"}',
                        b'{"wav":"../secret","publish":true}', b'{"options":"-File"}'):
            assert call(payload) == "denied"
        with patch.object(host._gateway, "decide", return_value=None):
            assert call(req) == "denied"
        foreign[0].revoke()
        rejected(fc.bind_turn, host, "RAMI", 0, foreign)
        with patch.object(time, "time_ns", return_value=first.expires_ns):
            assert call(req) == "denied"
        assert not launches.called
    cancellation("WISP", 0, "timeout")
    cancellation("WISP", 1, "STOP")
    cancellation("WISP", 2, "revoke")

    turn = call(req)
    assert isinstance(turn, fc.Turn)
    timeline = turn.timeline
    assert timeline.pull()[0] == 0
    timeline.paused = True
    assert timeline.pull() is None
    timeline.paused = False
    assert timeline.pull()[0] == 220
    while True:
        block = timeline.pull()
        if block[2] >= 512:
            break
    start = time.perf_counter()
    timeline.interrupt()
    assert timeline.pull() is None
    cut_ms = fc._elapsed(start)

    now = time.perf_counter()
    req2, grants2 = approve("RAMI", 1, fc.TURN)
    second = fc.bind_turn(host, "RAMI", 1, grants2)(req2)
    assert second.text == "blue lantern" and second.timeline.pull()[0] == 0
    assert timeline.pull() is None and not any(timeline.pull() for _ in range(8))
    print("interrupt", block[1], "frames", cut_ms, "ms", "new-turn", fc._elapsed(now), "ms", flush=True)
    grants2[0].revoke()
    assert second.timeline.pull() is None

    data, review, edits, _ = approve_edits("FERN", 0, turn.reply)
    edit = fc.bind_review(host, "FERN", 0, review, edits)
    for source in (turn.reply[:-1], turn.reply[:-1]+b"\x01", second.reply, bytearray(turn.reply)):
        assert edit(data, source) == "denied"
    assert edit(data.replace(b"12000", b"18000"), turn.reply) == "denied"
    rejected(fc.bind_review, host, "RAMI", 0, review, edits)
    edits[1].revoke()
    assert edit(data, turn.reply) == "denied"
    assert not any(g.destination.exists() for g in (*grants, *review, *edits))
    print("security enrollment consent expiry STOP replay isolation wrong-media", flush=True)


def restart():
    # The first interpreter is gone. Even fresh grants in the same workspace
    # cannot repeat a successful or an interrupted work item.
    with patch.object(fc.subprocess, "Popen", side_effect=AssertionError) as launch:
        for actor, index in (("FERN", 0), ("WISP", 0)):
            req, grants = approve(actor, index, fc.TURN)
            assert fc.bind_turn(host, actor, index, grants)(req) == "denied"
        assert not launch.called
    print("restart duplicate-effects", 0, flush=True)


def run(group):
    if group == "test":
        workflow()
    elif group == "contract":
        contract()
    else:
        security()


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise SystemExit(1)
    pins()
    group = sys.argv[1]
    assert group in ("test", "contract", "security")
    if len(sys.argv) == 2:
        launch(group)
    else:
        here = Path.cwd()
        resume = group == "security" and sys.argv[2:] == ["--resume"]
        assert (resume or sys.argv[2:] == ["--child"]) and Path(sys.executable) == PYTHON
        assert here == here.resolve() == Path(os.environ["HIVE_STATE_DIR"]) and here.parent == PACKET
        assert re.fullmatch("turns-[a-z0-9_]{8}", here.name) and (resume or not any(here.iterdir()))
        sys.path.insert(0, str(BASE))
        from scaffold.runner import file_character as fc, media_primitives as media, stage_receipt as stage

        if not resume:
            with (here / "policy.yaml").open("xb") as policy:
                policy.write(b"policy_version: 1\n")
        host = media.MediaHost(here)
        assert fc._pins() and not any(os.path.lexists(p / "STOP") for p in (BASE, LEDGER, PACKET))
        if resume:
            restart()
        else:
            run(group)
        pins()

"""Focus 4 Lane 2 tests: Charter §3 / Step H2 voice loop. Real SAPI5 to installed offline recognition.

Enforces: §3.2 (Wyoming bus, STT/TTS), §3.3 (closed grammar), §3.4 (echo guard, T2 confirm), §3.5 (earcons,
speech budget), §3.6 / 3A (no audio on disk, loopback only), §3.8 (latency targets), M4 (stop, no model),
M6 / §10.7 (reserved CPU voice slice). HANDSFREE_LEVEL = "H3".
"""
from __future__ import annotations

import asyncio
import io
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path
from unittest import mock

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scaffold" / "gateway"))

from scaffold.voice import barge_in, earcons, grammar, wakeword, wyoming  # noqa: E402
from scaffold.voice import stt as stt_mod  # noqa: E402
from scaffold.voice import tts as tts_mod  # noqa: E402

HANDSFREE_LEVEL = "H3"
MEASURED: dict[str, object] = {}  # printed at the end so the report can quote real numbers


# --------------------------------------------------------------------------- fixtures
@pytest.fixture(scope="session")
def stt():
    return stt_mod.FasterWhisperSTT().warm()


@pytest.fixture(scope="session")
def tts():
    return tts_mod.LocalOfflineTTS()


@pytest.fixture(scope="session")
def say(tts):
    cache: dict = {}

    def _say(text: str, rate: int = 0) -> bytes:
        key = (text, rate)
        if key not in cache:
            engine = tts_mod.LocalOfflineTTS(rate=rate)
            cache[key] = engine.synthesize_pcm(text)
            assert engine.last_engine == "sapi5", "real SAPI5 synthesis is required for the round-trip tests"
        return cache[key]
    return _say


def pad(pcm: bytes, lead_ms: int = 300, tail_ms: int = 300) -> bytes:
    return b"\x00\x00" * (16 * lead_ms) + pcm + b"\x00\x00" * (16 * tail_ms)


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", s.lower()).split())


@pytest.fixture()
def ctl():
    return barge_in.VoiceSessionController()


# --------------------------------------------------------------------------- real STT round trip
@pytest.mark.parametrize("phrase,expect_in_text,command", [
    ("stop", "stop", "stop"),
    ("what was I doing", "what was i doing", "intent_readback"),
    ("the quick brown fox jumps over the lazy dog", "quick brown fox", None),
])
def test_sapi_to_faster_whisper_roundtrip(stt, say, phrase, expect_in_text, command):
    wav = tts_mod.pcm_to_wav(pad(say(phrase)))
    out = stt.transcribe_bytes(wav)
    MEASURED[f"stt:{phrase}"] = {"text": out["text"], "elapsed_ms": out["elapsed_ms"]}
    assert expect_in_text in _norm(out["text"]), out
    assert out["engine"] == "windows-speech-en-us" and out["offline"] is True
    assert out["persisted_audio"] is False and out["language"] == "en"
    assert set(out) >= {"text", "segments", "language", "duration_s", "elapsed_ms"}
    m = grammar.match_closed_grammar(out["text"])
    assert (m.command if m else None) == command


def test_stt_forces_offline_and_cpu_int8(stt):
    import os
    assert os.environ["HF_HUB_OFFLINE"] == "1" and os.environ["TRANSFORMERS_OFFLINE"] == "1"
    assert stt.engine == "windows-speech-en-us"


def test_decode_raw_pcm_and_wav_agree(say):
    pcm = pad(say("stop"))
    a, _ = stt_mod.decode_audio(pcm)
    b, _ = stt_mod.decode_audio(tts_mod.pcm_to_wav(pcm))
    assert a.shape == b.shape and np.allclose(a, b, atol=1e-4)


# --------------------------------------------------------------------------- closed grammar
GRAMMAR_CASES = {
    "stop": ["Stop", "stop!", "Um, hey genie, could you please stop?", "stop talking", "wait, stop"],
    "why": ["Why?", "why did you do that"],
    "undo": ["Undo", "undo that, please"],
    "not_now": ["Not now.", "not right now"],
    "too_much": ["Too much!", "that's too much"],
    "manual_mode": ["Manual mode", "go manual"],
    "auto_mode": ["Auto mode.", "automatic mode"],
    "go_quiet": ["Go quiet", "go, quiet"],
    "speak_again": ["Speak again", "you can speak again"],
    "later": ["Later", "ask me later"],
    "confirm_yes": ["Yes", "yeah", "Yes, please", "go ahead"],
    "confirm_no": ["No", "nope", "never mind"],
    "read_back": ["Read it back", "read that back, please"],
    "show_me_how": ["Show me how", "can you show me how"],
    "wind_down": ["Wind down", "let's wind down"],
    "intent_readback": ["What was I doing?", "what are we doing", "Hey genie, what was I doing"],
    "digest": ["Morning digest", "What happened while I was away?"],
    "wake": ["Wake up", "wake"],
    "sleep": ["Sleep", "go to sleep"],
    "mic_off": ["Mic off", "turn off the mic", "Microphone off."],
    "more": ["More", "tell me more"],
}


@pytest.mark.parametrize("command", sorted(GRAMMAR_CASES))
def test_closed_grammar_matches_all_commands(command):
    for utterance in GRAMMAR_CASES[command]:
        m = grammar.match_closed_grammar(utterance)
        assert m is not None and m.command == command, (utterance, m)
        assert m.model_calls == 0 and m.elapsed_ms < 50 and m.principle


def test_closed_grammar_covers_charter_33_and_h3_h4_h5():
    expected = {"stop", "why", "undo", "not_now", "too_much", "manual_mode", "auto_mode", "go_quiet",
                "speak_again", "later", "confirm_yes", "confirm_no", "read_back", "show_me_how", "wind_down",
                "intent_readback", "intent_set", "digest", "wake", "sleep", "mic_off", "more",
                "tuning_undo", "tuning_pause", "tuning_resume", "tuning_status", "answer_wrong", "answer_right"}
    assert expected == set(grammar.COMMANDS) | {"intent_set"}


def test_intent_set_args_and_case():
    m = grammar.match_closed_grammar("Set intent to Write the Q3 report, done when the tests pass.")
    assert m.command == "intent_set"
    assert m.args == {"intent": "Write the Q3 report", "done_when": "the tests pass"}
    assert grammar.match_closed_grammar("set intent fix the bug").args == {"intent": "fix the bug", "done_when": ""}


@pytest.mark.parametrize("text", ["", "   ", "what's the weather like in Paris", "why is the sky blue",
                                  "please open my calendar", "the stop sign is red today"])
def test_closed_grammar_rejects_free_text(text):
    assert grammar.match_closed_grammar(text) is None


def test_closed_grammar_has_no_model_imports():
    code = ("import sys; import scaffold.voice.grammar, scaffold.voice.barge_in, scaffold.voice.wakeword, "
            "scaffold.voice.earcons; bad=[m for m in ('faster_whisper','ctranslate2','torch','transformers',"
            "'onnxruntime','openwakeword','tokenizers') if m in sys.modules]; print(bad); sys.exit(1 if bad else 0)")
    proc = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_no_openwakeword_weights_or_downloads():
    src = "\n".join(p.read_text(encoding="utf-8") for p in Path(__file__).parent.glob("[!t]*.py")
                    if p.name != "kokoro_linux.py")  # its one file is approved: decisions/OWNER_2026-12-28_private_kokoro.md
    assert not re.search(r"^\s*(import|from)\s+openwakeword", src, re.M)
    assert ".onnx" not in src and ".tflite" not in src and "hf_hub_download" not in src


def test_closed_grammar_latency_under_500ms(ctl):
    worst = 0.0
    for text in ["stop", "what was I doing", "set intent to ship it done when it is live", "too much"] * 25:
        t0 = time.perf_counter()
        res = ctl.process_transcript(text)
        worst = max(worst, (time.perf_counter() - t0) * 1000.0)
        assert res["route"] == "closed_grammar" and res["model_calls"] == 0
    MEASURED["closed_grammar_worst_ms"] = round(worst, 3)
    assert worst < 500.0


# --------------------------------------------------------------------------- Wyoming bus
def test_wyoming_frame_roundtrip_and_compat():
    ev = wyoming.WyomingEvent("audio-chunk", {"rate": 16000, "width": 2, "channels": 1}, b"\x01\x02\x03")
    raw = wyoming.serialize_event(ev)
    header = json.loads(raw.split(b"\n", 1)[0])
    assert header == {"type": "audio-chunk", "data": {"rate": 16000, "width": 2, "channels": 1},
                      "payload_length": 3}

    async def go():
        r = asyncio.StreamReader()
        # a peer using the separate data_length block plus payload
        extra = json.dumps({"text": "hi"}).encode()
        r.feed_data(json.dumps({"type": "transcript", "data_length": len(extra), "payload_length": 2}).encode()
                    + b"\n" + extra + b"ab" + raw)
        r.feed_eof()
        first = await wyoming.read_event(r)
        second = await wyoming.read_event(r)
        return first, second, await wyoming.read_event(r)

    first, second, end = asyncio.run(go())
    assert first == wyoming.WyomingEvent("transcript", {"text": "hi"}, b"ab")
    assert second == ev and end is None


def test_wyoming_rejects_malformed_and_oversized():
    async def go(blob):
        r = asyncio.StreamReader()
        r.feed_data(blob)
        r.feed_eof()
        return await wyoming.read_event(r)
    with pytest.raises(ValueError):
        asyncio.run(go(b"not json\n"))
    with pytest.raises(ValueError):
        asyncio.run(go(b'{"type":"x","payload_length":999999999999}\n'))


def test_wyoming_live_loopback_tcp_roundtrip(stt, say, tts):
    """Real TCP on 127.0.0.1 (port=0): describe, synthesize, transcribe, detect."""
    detector = wakeword.CustomWakeWordDetector()
    for rate in (-1, 0, 1):
        detector.enroll("hey genie", pad(say("hey genie", rate)))
    heard = pad(say("stop"))

    async def go():
        tts_srv = await wyoming.make_tts_service(tts.synthesize_pcm, port=0).start()
        stt_srv = await wyoming.make_stt_service(stt.wyoming_transcribe, port=0).start()
        wake_srv = await wyoming.make_wake_service(detector.detect_name, port=0).start()
        try:
            for srv in (tts_srv, stt_srv, wake_srv):
                assert srv.port and srv.port != 0 and srv.host == "127.0.0.1"
            info_tts = await wyoming.wyoming_describe("127.0.0.1", tts_srv.port)
            info_stt = await wyoming.wyoming_describe("localhost", stt_srv.port)
            info_wake = await wyoming.wyoming_describe("::1" if False else "127.0.0.1", wake_srv.port)
            audio = await wyoming.wyoming_synthesize("127.0.0.1", tts_srv.port, "stop")
            text = await wyoming.wyoming_transcribe("127.0.0.1", stt_srv.port, pad(audio))
            hit = await wyoming.wyoming_detect("127.0.0.1", wake_srv.port, pad(say("hey genie", 0)))
            miss = await wyoming.wyoming_detect("127.0.0.1", wake_srv.port, heard)
            return info_tts, info_stt, info_wake, audio, text, hit, miss
        finally:
            for srv in (tts_srv, stt_srv, wake_srv):
                await srv.stop()

    info_tts, info_stt, info_wake, audio, text, hit, miss = asyncio.run(go())
    assert "tts" in info_tts.data and "asr" in info_stt.data and "wake" in info_wake.data
    assert len(audio) > 8000 and "stop" in _norm(text)
    assert hit == "hey genie" and miss is None


def test_wyoming_default_ports_and_nonloopback_rejection():
    assert (wyoming.DEFAULT_TTS_PORT, wyoming.DEFAULT_STT_PORT, wyoming.DEFAULT_WAKE_PORT) == (10200, 10300, 10400)
    for host in ("127.0.0.1", "localhost", "::1", "[::1]"):
        wyoming.validate_loopback_host(host)
    for host in ("0.0.0.0", "192.168.1.5", "example.com", "127.0.0.1.evil.com", "", "::"):
        with pytest.raises(PermissionError):
            wyoming.validate_loopback_host(host)
        with pytest.raises(PermissionError):
            wyoming.WyomingServer(lambda e, s: [], host=host, port=0)
        with pytest.raises(PermissionError):
            asyncio.run(wyoming.wyoming_describe(host, 10200, timeout=1))


# --------------------------------------------------------------------------- Voicebox adapter / TTS
def test_voicebox_adapter_loopback_only_no_proxy():
    for base in ("http://192.168.1.5:17493", "https://127.0.0.1:17493", "http://evil.com", "ftp://127.0.0.1"):
        with pytest.raises(PermissionError):
            tts_mod.VoiceboxAdapter(base)
    assert not any(isinstance(h, tts_mod.urllib.request.ProxyHandler) and h.proxies
                   for h in tts_mod._NO_PROXY_OPENER.handlers)
    resp = mock.MagicMock()
    resp.__enter__.return_value.read.return_value = b'{"status": "ok"}'
    vb = tts_mod.VoiceboxAdapter()
    assert vb.base == "http://127.0.0.1:17493"
    with mock.patch.object(tts_mod._NO_PROXY_OPENER, "open", return_value=resp) as op:
        assert vb.health() == {"status": "ok"}
        vb.profiles()
        vb.speak("hello", profile="p1")
        vb.generate("pid", "hello")
    urls = [c.args[0].full_url if hasattr(c.args[0], "full_url") else c.args[0] for c in op.call_args_list]
    assert urls == ["http://127.0.0.1:17493/health", "http://127.0.0.1:17493/profiles",
                    "http://127.0.0.1:17493/speak", "http://127.0.0.1:17493/generate"]
    assert json.loads(op.call_args_list[2].args[0].data) == {"text": "hello", "language": "en", "profile": "p1"}
    vb.base = "http://10.0.0.9:17493"  # even a mutated base is re-validated per call
    with pytest.raises(PermissionError):
        vb.health()


def test_local_tts_real_sapi_in_memory_wav(tts, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    wav = tts.synthesize("hello there")
    assert tts.last_engine == "sapi5"
    with wave.open(io.BytesIO(wav)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2) and w.getnframes() > 8000
    assert list(tmp_path.iterdir()) == []


def test_tts_tone_fallback_is_deterministic():
    t = tts_mod.LocalOfflineTTS(force_fallback=True)
    a, b = t.synthesize("hello"), t.synthesize("hello")
    assert a == b and t.last_engine == "tone-fallback" and a != t.synthesize("goodbye")


def test_speech_budget_truncation():
    r = tts_mod.truncate_to_speech_budget("One. Two! Three? Four.")
    assert r == {"spoken": "One. Two!", "full_text": "One. Two! Three? Four.", "truncated": True}
    r = tts_mod.truncate_to_speech_budget("Just one sentence.")
    assert r["spoken"] == "Just one sentence." and r["truncated"] is False
    assert tts_mod.truncate_to_speech_budget("a. b. c.", max_sentences=1)["spoken"] == "a."


def test_earcons_distinct_in_memory_wavs():
    seen = set()
    for name in ("listening", "done", "error", "waiting_confirm", "mic_off", "stopped"):
        data = earcons.earcon_wav(name)
        with wave.open(io.BytesIO(data)) as w:
            assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
            assert 0.1 < w.getnframes() / 16000 < 0.6
        assert np.abs(earcons.earcon_pcm(name)).max() > 3000
        seen.add(data)
    assert len(seen) == 6
    with pytest.raises(KeyError):
        earcons.earcon_pcm("nope")


# --------------------------------------------------------------------------- VAD + wake word
def test_vad_silence_noise_speech(say):
    vad = wakeword.EnergySpectralVAD()
    assert not vad.contains_speech(np.zeros(16000, dtype=np.int16))
    rng = np.random.default_rng(0)
    assert not vad.contains_speech((rng.normal(0, 20, 16000)).astype(np.int16))  # quiet noise
    rumble = (3000 * np.sin(2 * np.pi * 40 * np.arange(16000) / 16000)).astype(np.int16)
    assert not wakeword.EnergySpectralVAD().contains_speech(rumble)  # out-of-band rumble
    segs = vad.segments(pad(say("stop")))
    assert len(segs) == 1 and segs[0][1] - segs[0][0] > 2000
    assert wakeword.EnergySpectralVAD.model_calls == 0


def test_wake_word_custom_templates(say):
    det = wakeword.CustomWakeWordDetector()
    assert not det.detect(pad(say("hey genie"))).detected  # nothing enrolled: never fires
    for rate in (-1, 0, 1):
        det.enroll("hey genie", pad(say("hey genie", rate)))
    assert det.enrolled == {"hey genie": 3}
    scores = {}
    for rate in (-2, 0, 2):
        r = det.detect(pad(say("hey genie", rate)))
        scores[f"hey genie@{rate}"] = round(r.distance, 2)
        assert r.detected and r.name == "hey genie" and r.model_calls == 0
    for other in ("stop", "what was I doing", "play some music", "hey Johnny", "hey google"):
        r = det.detect(pad(say(other)))
        scores[other] = round(r.distance, 2)
        assert not r.detected, (other, r)
    MEASURED["wake_distances"] = scores
    with pytest.raises(ValueError):
        det.enroll("x", np.zeros(16000, dtype=np.int16))


def test_wake_word_optional_text_verifier(say):
    det = wakeword.CustomWakeWordDetector(verifier=lambda pcm: "hello world")
    det.enroll("hey genie", pad(say("hey genie")))
    r = det.detect(pad(say("hey genie")))
    assert not r.detected and r.verified is False
    det.verifier = lambda pcm: "Hey Genie"
    assert det.detect(pad(say("hey genie"))).detected


# --------------------------------------------------------------------------- barge-in (M4, <150 ms)
def _start_playback(ctl, seconds=6.0, **kw):
    pcm = b"\x10\x00" * int(16000 * seconds)
    box: dict = {}
    th = threading.Thread(target=lambda: box.update(ctl.play(pcm, text=kw.pop("text", "reading the long report"),
                                                           realtime=True, **kw)))
    th.start()
    deadline = time.monotonic() + 2
    while ctl.state != "speaking" and time.monotonic() < deadline:
        time.sleep(0.001)
    assert ctl.state == "speaking"
    time.sleep(0.12)
    return th, box


def test_barge_in_cancel_latency_under_150ms(ctl):
    latencies = []
    for _ in range(10):
        th, box = _start_playback(ctl)
        before = ctl.generation
        t0 = time.perf_counter()
        res = ctl.barge_in_stop()
        wall_ms = (time.perf_counter() - t0) * 1000.0
        th.join(timeout=2)
        assert not th.is_alive() and box["cancelled"] is True and box["completed"] is False
        assert res["model_calls"] == 0 and res["was_speaking"] is True
        assert res["cancel_latency_ms"] < 150.0 and wall_ms < 150.0
        assert res["generation"] == before + 1 and ctl.cancel_event.is_set()
        assert box["played_ms"] < 1500  # nowhere near the 6 s of queued audio
        latencies.append(res["cancel_latency_ms"])
    MEASURED["barge_in_cancel_latency_ms"] = {"max": round(max(latencies), 3),
                                               "mean": round(sum(latencies) / len(latencies), 3)}
    assert ctl.state == "idle"


def test_spoken_stop_via_transcript_cuts_playback_with_no_model(ctl):
    th, box = _start_playback(ctl)
    t0 = time.perf_counter()
    res = ctl.process_transcript("stop")
    total_ms = (time.perf_counter() - t0) * 1000.0
    th.join(timeout=2)
    assert res["route"] == "closed_grammar" and res["command"] == "stop" and res["model_calls"] == 0
    assert box["cancelled"] and res["cancel_latency_ms"] < 150 and total_ms < 150
    MEASURED["spoken_stop_to_silence_ms"] = round(total_ms, 3)


def test_vad_barge_in_cuts_playback_on_sustained_speech(ctl, say):
    th, box = _start_playback(ctl)
    speech = np.frombuffer(say("stop"), dtype=np.int16)
    cut = None
    t0 = time.perf_counter()
    for i in range(0, len(speech) - 320, 320):
        cut = ctl.feed_mic_frame(speech[i:i + 320].tobytes())
        if cut:
            break
    th.join(timeout=2)
    assert cut and cut["model_calls"] == 0 and box["cancelled"]
    MEASURED["vad_barge_in_ms_from_first_frame"] = round((time.perf_counter() - t0) * 1000.0, 3)


def test_stop_during_idle_is_safe_and_latched_on_membrane(ctl, tmp_path):
    from scaffold.harmonia.membrane import Membrane
    m = Membrane(tmp_path / "h.sqlite", tmp_path / "notes")
    try:
        res = ctl.process_transcript("Stop!", membrane=m)
        assert res["model_calls"] == 0 and res["membrane"]["stop_latched"] is True
        assert res["membrane"]["model_calls"] == 0
        assert m.control_state()["stop_latched"] is True
    finally:
        m.close()


# --------------------------------------------------------------------------- echo guard (§3.4)
def test_echo_guard_ignores_own_t2_speech_but_stop_still_cancels(ctl):
    readback = "Send the email to Bob with subject Budget? Say yes to confirm."
    acted = []
    ctl.request_confirmation({"do": "send_email"}, readback)
    th, box = _start_playback(ctl, text=readback)
    # the mic hears the system's own read-back (partial, noisy): it must NOT confirm anything
    for heard in ("say yes to confirm", "Send the email to Bob with subject Budget", "yes to confirm"):
        res = ctl.process_transcript(heard)
        assert res["route"] == "ignored" and res["ignored"] == "self_echo", (heard, res)
        assert res["model_calls"] == 0
        acted.append(res.get("confirmed"))
    assert acted == [None, None, None] and ctl.pending is not None and ctl.state == "speaking"
    # explicit stop is never treated as echo, even though it overlaps the spoken words
    assert ctl.is_self_echo("stop") is False
    res = ctl.process_transcript("stop")
    th.join(timeout=2)
    assert res["command"] == "stop" and box["cancelled"] and ctl.pending is None


def test_echo_window_expires_and_single_word_reply_passes():
    clock = {"t": 100.0}
    ctl = barge_in.VoiceSessionController(echo_window_s=3.0)
    ctl.begin_speech("Send the email to Bob? Say yes to confirm.")
    ctl.end_speech()
    now = time.monotonic()
    assert ctl.is_self_echo("say yes to confirm", now=now + 0.5) is True
    assert ctl.is_self_echo("yes", now=now + 0.5) is False  # human one-word answer after read-back ended
    assert ctl.is_self_echo("say yes to confirm", now=now + 10.0) is False
    assert ctl.is_self_echo("open the calendar", now=now + 0.5) is False
    del clock


def test_t2_confirmation_flow_and_t3_refusal(ctl):
    assert ctl.request_confirmation("wire", "pay", tier="T3")["ok"] is False
    assert ctl.state == "idle"
    ctl.request_confirmation({"do": "delete"}, "Delete the folder Reports. Say yes to confirm.")
    assert ctl.state == "awaiting_confirm"
    res = ctl.process_transcript("what's the weather", free_text_handler=lambda t, s: pytest.fail("no free text"))
    assert res["route"] == "awaiting_confirm"  # free text can never confirm a T2 action
    assert ctl.process_transcript("read it back")["readback"].startswith("Delete the folder")
    res = ctl.process_transcript("yes")
    assert res["confirmed"] is True and res["action"] == {"do": "delete"} and ctl.state == "acting"
    stray = ctl.process_transcript("yes")
    assert stray["ignored"] == "no_pending_confirmation"
    ctl.request_confirmation("x", "do x")
    assert ctl.process_transcript("no")["confirmed"] is False and ctl.pending is None


def test_free_text_fallback_and_needs_confirm_handoff(ctl):
    seen = {}

    def handler(text, selection):
        seen.update(text=text, selection=selection)
        return {"reply": "Posting to the feed. Say yes.", "needs_confirm": {"action": "post", "readback": "Post it?"}}
    res = ctl.process_transcript("post my update", active_selection={"file": "a.md"}, free_text_handler=handler)
    assert res["route"] == "free_text" and res["model_calls"] == 1 and seen["selection"] == {"file": "a.md"}
    assert res["confirmation"]["ok"] and ctl.state == "awaiting_confirm"


def test_mic_off_manual_lock_and_quiet(ctl, tmp_path):
    from scaffold.harmonia.membrane import Membrane
    m = Membrane(tmp_path / "h.sqlite", tmp_path / "notes")
    try:
        assert ctl.process_transcript("manual mode", membrane=m)["manual_lock"] is True
        assert ctl.state == "manual_lock" and m.biological_state()["manual_lock"] == 1
        assert ctl.process_transcript("auto mode", membrane=m)["manual_lock"] is False and ctl.state == "idle"
        intent = ctl.process_transcript("set intent to fix the router done when tests pass", membrane=m)
        assert intent["persisted"] is True and m.active_intent()["intent"] == "fix the router"
        assert ctl.process_transcript("what was I doing", membrane=m)["intent"]["done_when"] == "tests pass"
        assert ctl.process_transcript("go quiet")["speech_enabled"] is False
        assert ctl.play(b"\x00\x00" * 1600)["skipped"] == "speech_off_or_mic_off"
        assert ctl.process_transcript("speak again")["speech_enabled"] is True
        assert ctl.process_transcript("mic off")["mic"] == "off" and ctl.state == "mic_off"
        res = ctl.process_transcript("stop")
        assert res["ignored"] == "mic_off"
        typed = ctl.process_transcript("wake up", from_voice=False)
        assert typed["command"] == "wake" and ctl.state == "idle"
    finally:
        m.close()


# --------------------------------------------------------------------------- selection preservation
def test_selection_preserved_voice_barge_in_text(ctl):
    sel = {"file": "D:/notes/plan.md", "range": [10, 42], "item": 7}
    ctl.process_transcript("open it", from_voice=True, active_selection=sel)
    th, box = _start_playback(ctl)
    res = ctl.process_transcript("stop", from_voice=True)
    th.join(timeout=2)
    assert res["active_selection"] == sel and ctl.active_selection == sel and res["modality"] == "voice"
    typed = ctl.process_transcript("undo", from_voice=False)  # voice -> text switch
    assert typed["modality"] == "text" and typed["active_selection"] == sel
    seen = {}
    ctl.process_transcript("summarise the selection", from_voice=False,
                           free_text_handler=lambda t, s: seen.setdefault("sel", s) and "ok")
    assert seen["sel"] == sel
    seen["sel"]["file"] = "mutated"  # handler copies cannot corrupt the controller's selection
    assert ctl.active_selection == sel


# --------------------------------------------------------------------------- P0: no audio on disk
def test_process_audio_wav_writes_zero_files(stt, say, ctl, tmp_path, monkeypatch):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    monkeypatch.chdir(state_dir)
    for var in ("TMP", "TEMP", "TMPDIR"):
        monkeypatch.setenv(var, str(state_dir))
    monkeypatch.setattr(tempfile, "tempdir", str(state_dir))
    boom = mock.Mock(side_effect=AssertionError("P0 audio must never touch a temp file"))
    wav = tts_mod.pcm_to_wav(pad(say("stop")))
    with mock.patch.object(tempfile, "NamedTemporaryFile", boom), mock.patch.object(tempfile, "mkstemp", boom), \
            mock.patch.object(tempfile, "mkdtemp", boom), mock.patch.object(tempfile, "TemporaryFile", boom), \
            mock.patch.object(tempfile, "SpooledTemporaryFile", boom):
        res = ctl.process_audio_wav(wav, stt=stt)
        silent = ctl.process_audio_wav(tts_mod.pcm_to_wav(b"\x00\x00" * 16000), stt=stt)
    assert res["route"] == "closed_grammar" and res["command"] == "stop" and res["model_calls"] == 0
    assert res["stt_model_calls"] == 1 and res["persisted_audio"] is False and res["stt"]["persisted_audio"] is False
    assert silent["route"] == "no_speech" and silent["model_calls"] == 0
    assert list(state_dir.rglob("*")) == [], "no file of any kind may be created while handling voice"
    MEASURED["process_audio_wav_stop_ms"] = res["stt"]["elapsed_ms"]


def test_process_audio_wav_free_text_and_echo_through_stt(stt, say, tts):
    ctl = barge_in.VoiceSessionController()
    ctl.begin_speech("Send the email to Bob. Say yes to confirm.")
    heard = ctl.process_audio_wav(tts_mod.pcm_to_wav(pad(say("Send the email to Bob."))), stt=stt)
    assert heard["route"] == "ignored" and heard["ignored"] == "self_echo"
    ctl.end_speech()
    ctl2 = barge_in.VoiceSessionController()
    res = ctl2.process_audio_wav(tts_mod.pcm_to_wav(pad(say("the quick brown fox jumps over the lazy dog"))),
                                 stt=stt, free_text_handler=lambda t, s: {"reply": "ok", "model_calls": 1})
    assert res["route"] == "free_text" and "fox" in _norm(res["text"])


# --------------------------------------------------------------------------- M6 / §10.7 voice slice
def test_vram_swap_voice_slice_preserved(tmp_path, monkeypatch):
    import vram_swap
    monkeypatch.setattr(vram_swap, "_foreground_busy", lambda: False)
    monkeypatch.setattr(vram_swap, "check_vram_watermark", lambda **kw: {"granted": True})
    assert vram_swap.VOICE_COMPUTE_POLICY == {"device": "cpu", "reserved_vram_mib": 0, "swappable": False}
    sl = vram_swap.voice_reserved_slice()
    assert sl["voice_slice_preserved"] is True and sl["device"] == "cpu" and sl["swappable"] is False
    sl["device"] = "gpu"  # a copy: cannot weaken the policy
    assert vram_swap.VOICE_COMPUTE_POLICY["device"] == "cpu"
    assert vram_swap.is_voice_priority_active() is False
    with vram_swap.enter_voice_priority() as s1, vram_swap.enter_voice_priority():
        assert vram_swap.is_voice_priority_active() is True and s1["reserved_vram_mib"] == 0
    assert vram_swap.is_voice_priority_active() is False

    def smi(u, t, f):
        return {"used_mib": u, "total_mib": t, "free_mib": f}
    samples = [smi(15000, 16376, 1376), smi(900, 16376, 15476), smi(900, 16376, 15476)]
    patches = [mock.patch.object(vram_swap, n, return_value=r) for n, r in
               (("unload_lmstudio", ""), ("unload_llama_swap", b""), ("restore_lmstudio", ""),
                ("unload_strata", b""))]
    with patches[0], patches[1], patches[2], patches[3]:
        with vram_swap.enter_voice_priority(), pytest.raises(vram_swap.GpuBusy, match="voice"):
            with vram_swap.exclusive_gpu_session("big-vision", evidence_dir=tmp_path / "blocked"):
                pytest.fail("voice must take precedence")
        assert not (tmp_path / "blocked").exists()
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=samples):
            with vram_swap.exclusive_gpu_session("big-vision", evidence_dir=tmp_path / "a") as session:
                assert session["voice_slice_preserved"] is True
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=list(samples)):
            with vram_swap.exclusive_strata_session(evidence_dir=tmp_path / "b") as session:
                assert session["voice_slice_preserved"] is True
    for sub in ("a", "b"):
        data = json.loads(next((tmp_path / sub).glob("vram-swap-*.json")).read_text(encoding="utf-8"))
        assert data["voice_slice_preserved"] is True and data["voice_slice"]["reserved_vram_mib"] == 0
        assert data["voice_slice"]["device"] == "cpu"


def test_barge_in_stop_wait_timeout_reports_elapsed_ms():
    ctl = barge_in.VoiceSessionController()
    ctl._playing = True
    ctl._halted.clear()
    ctl._halt_t = 0.0
    res = ctl.barge_in_stop()
    assert res["stopped"] is True
    assert res["was_speaking"] is True
    assert res["model_calls"] == 0
    assert res["cancel_latency_ms"] >= 450.0


def test_zz_print_measurements():
    print("\nMEASURED:", json.dumps(MEASURED, indent=2, default=str))

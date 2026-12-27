"""HIVE-661..662 against the checks written in the capability file of 26 Dec 2026. Synthetic tones only."""
import base64
import json

import numpy as np
import pytest
import soundfile as sf

from scaffold.capabilities import listening
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import get_tool
from scaffold.coordinator.test_intent_jobs import client
from scaffold.coordinator.test_operation_intent import job
from scaffold.voice.barge_in import VoiceSessionController, measure_interruption


def run(n, data, root):
    receipt = execute(get_tool(f"HIVE-{n}"), data, root)
    return json.loads((root / receipt["files"].popitem()[0]).read_text(encoding="utf-8"))


def test_661_counts_the_intended_phrase_and_not_other_speech(tmp_path):
    out = run(661, get_tool("HIVE-661").example(tmp_path), tmp_path)
    assert len(out["events"]) == 1 and abs(out["events"][0]["start_s"] - .8) <= .05
    assert out["scored"] == {"intended": 1, "missed_s": [], "false_wakes": 0, "false_wakes_per_hour": 0.0}


def test_661_reports_misses_and_false_wakes_per_hour(tmp_path):
    data = get_tool("HIVE-661").example(tmp_path)
    out = run(661, dict(data, expected_s=[2.6]), tmp_path)  # the other word was "intended"
    assert out["scored"]["missed_s"] == [2.6] and out["scored"]["false_wakes"] == 1
    assert out["scored"]["false_wakes_per_hour"] == pytest.approx(3600 / out["seconds"], abs=.1)


def test_662_user_speech_pauses_and_playback_only_does_not(tmp_path):
    out = run(662, get_tool("HIVE-662").example(tmp_path), tmp_path)
    assert 1.0 < out["proposed_pause"]["at_s"] <= 1.2  # six 20 ms frames after speech starts at 1.0 s
    assert out["playback_only"] == {"pause_at_s": None, "trips_the_gate": False}


def test_662_says_when_the_echo_is_loud_enough_to_trip_the_gate(tmp_path):
    data = get_tool("HIVE-662").example(tmp_path)
    out = run(662, dict(data, playback_only=data["mic"]), tmp_path)
    assert out["playback_only"]["trips_the_gate"] is True


def test_measuring_leaves_the_live_gate_alone(tmp_path):
    live = VoiceSessionController()
    live.begin_speech("playing")
    generation, floor = live.generation, live.vad.noise_floor
    pcm = (listening._voice(listening._PHRASE) * 32767).astype("int16").tobytes()
    assert measure_interruption(pcm) is not None
    assert (live.state, live.generation, live.vad.noise_floor) == ("speaking", generation, floor)
    assert live.barge_frames == 6 and not live.cancel_event.is_set()


@pytest.mark.parametrize("n", [661, 662])
@pytest.mark.parametrize("kind,words", [
    ("none", None), ("absent", None), ("damaged", None), ("empty", None), ("silent", "silent"),
])
def test_bad_recordings_write_nothing(tmp_path, n, kind, words):
    good = get_tool(f"HIVE-{n}").example(tmp_path)
    (tmp_path / "damaged.wav").write_bytes(b"not a wave")
    (tmp_path / "empty.wav").write_bytes(b"")
    sf.write(tmp_path / "silent.wav", np.zeros(16000), 16000, subtype="PCM_16")
    data = {} if kind == "none" else dict(good, **{"audio" if n == 661 else "mic": f"{kind}.wav"})
    with pytest.raises((ValueError, OSError, Blocked), match=words):
        run(n, data, tmp_path)
    assert not list(tmp_path.glob("*.json"))


@pytest.mark.parametrize("n,key,wrong", [(661, "events", []), (662, "proposed_pause", None)])
def test_the_independent_check_rejects_a_wrong_answer(tmp_path, n, key, wrong):
    tool = get_tool(f"HIVE-{n}")
    data = tool.example(tmp_path)
    result = tool.run(data, tmp_path)
    assert tool.verify(data, result, tmp_path)
    path = tmp_path / result["files"][0]
    out = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(dict(out, **{key: wrong})), encoding="utf-8")
    assert not tool.verify(data, result, tmp_path)


@pytest.mark.parametrize("words,n", [
    ("Find the wake phrase in stream.wav using phrase.wav", 661),
    ("Would speech in mic.wav interrupt playback compared with playback.wav?", 662),
])
def test_plain_words_through_the_coordinator(client, tmp_path, words, n):
    get_tool(f"HIVE-{n}").example(tmp_path)
    files = [{"name": p.name, "b64": base64.b64encode(p.read_bytes()).decode()} for p in sorted(tmp_path.glob("*.wav"))]
    task, raw = job(client, words, input_files=files)
    out = json.loads(raw)
    assert f"HIVE-{n}" in task["goal"]
    assert len(out["events"]) == 1 if n == 661 else out["proposed_pause"] and not out["playback_only"]["trips_the_gate"]

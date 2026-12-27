"""HIVE-636..640 against the checks written in the capability file of 26 Dec 2026. Synthetic samples only."""
import base64
import json

import numpy as np
import pytest
import soundfile as sf

from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import get_tool
from scaffold.coordinator.test_intent_jobs import client
from scaffold.coordinator.test_operation_intent import job


def run(n, data, root):
    receipt = execute(get_tool(f"HIVE-{n}"), data, root)
    return json.loads((root / receipt["files"].popitem()[0]).read_text(encoding="utf-8"))


def example(n, root):
    return run(n, get_tool(f"HIVE-{n}").example(root), root)


def test_636_planted_120_ms_within_one_sample(tmp_path):
    out = example(636, tmp_path)
    assert abs(out["delay_ms"] - 120) <= out["sample_ms"] == 10


def test_636_refuses_unrelated_signals(tmp_path):
    rng = np.random.default_rng(3)
    s = {"rate_hz": 100, "motion": rng.normal(size=500).tolist(), "events": rng.normal(size=500).tolist()}
    with pytest.raises(Blocked, match="do not match"):
        run(636, {"signals": s}, tmp_path)


def test_637_three_ms_per_minute(tmp_path):
    ref = [0, 300, 600]
    out = run(637, {"signals": {"reference_s": ref, "device_s": [0.0, 300.015, 600.03]}}, tmp_path)
    assert out["drift_ms_per_minute"] == pytest.approx(3, abs=.001)


def test_637_constant_offset_is_no_drift(tmp_path):
    ref = [0, 300, 600]
    out = run(637, {"signals": {"reference_s": ref, "device_s": [t + .25 for t in ref]}}, tmp_path)
    assert out["drift_ms_per_minute"] == pytest.approx(0, abs=.001)
    assert out["offset_ms_at_first_tap"] == pytest.approx(250, abs=.001)


def test_638_sixty_hertz_within_one_bin_and_no_source_claim(tmp_path):
    out = example(638, tmp_path)
    assert abs(out["bands"][0]["hz"] - 60) <= out["bin_hz"] and "does not identify the source" in out["note"]


def test_638_plain_noise_has_no_band(tmp_path):
    sf.write(tmp_path / "hiss.wav", np.random.default_rng(4).normal(0, .01, 8000 * 8), 8000, subtype="PCM_16")
    assert run(638, {"audio": "hiss.wav"}, tmp_path)["bands"] == []


def test_639_shared_tone_beats_independent_noise(tmp_path):
    out = example(639, tmp_path)
    assert out["windows"] >= 8 and any(b["low_hz"] <= 12.5 <= b["high_hz"] for b in out["bands"])
    rng = np.random.default_rng(5)
    alone = {"rate_hz": 100, "a": rng.normal(size=2048).tolist(), "b": rng.normal(size=2048).tolist()}
    (tmp_path / "second").mkdir()
    assert run(639, {"signals": alone}, tmp_path / "second")["bands"] == []


def test_640_one_suspected_pair(tmp_path):
    out = example(640, tmp_path)
    assert len(out["peaks"]) == 3
    assert [(p["first_s"], p["second_s"]) for p in out["suspected_pairs"]] == [(.5, .55)]


def test_640_debounce_window_is_the_callers(tmp_path):
    signals = dict(get_tool("HIVE-640").example(tmp_path)["signals"], debounce_ms=20)
    assert run(640, {"signals": signals}, tmp_path)["suspected_pairs"] == []


@pytest.mark.parametrize("n", [636, 637, 639, 640])
@pytest.mark.parametrize("data", [
    {}, {"signals": {}}, {"signals": "absent.json"}, {"signals": "damaged.json"},
    {"signals": {"rate_hz": 100, "motion": [], "events": [], "reference_s": [], "device_s": [], "a": [], "b": [],
                 "envelope": []}},
    {"signals": {"rate_hz": 100, "motion": [0] * 300, "events": [0] * 300, "reference_s": [0] * 300,
                 "device_s": [0] * 300, "a": [0] * 300, "b": [0] * 300, "envelope": [0] * 300}},
    {"signals": {"rate_hz": 100, "motion": ["x"] * 300, "events": ["x"] * 300, "reference_s": ["x"] * 300,
                 "device_s": ["x"] * 300, "a": ["x"] * 300, "b": ["x"] * 300, "envelope": ["x"] * 300}},
], ids=["nothing", "empty-object", "absent", "damaged", "empty-lists", "silent", "not-numbers"])
def test_bad_signals_write_nothing(tmp_path, n, data):
    (tmp_path / "damaged.json").write_text('{"rate_hz": 1', encoding="utf-8")
    with pytest.raises((ValueError, OSError, Blocked)):
        run(n, data, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["damaged.json"]


@pytest.mark.parametrize("name,content,words", [
    (None, None, None), ("gone.wav", None, None), ("bad.wav", b"not a wave", None), ("empty.wav", b"", None),
    ("mute.wav", "silent", "silent"), ("short.wav", "short", "four seconds"),
])
def test_638_bad_recordings_write_nothing(tmp_path, name, content, words):
    if content == "silent":
        sf.write(tmp_path / name, np.zeros(8000 * 5), 8000, subtype="PCM_16")
    elif content == "short":
        sf.write(tmp_path / name, np.full(800, .1), 8000, subtype="PCM_16")
    elif content is not None:
        (tmp_path / name).write_bytes(content)
    with pytest.raises((ValueError, OSError, Blocked), match=words):
        run(638, {"audio": name} if name else {}, tmp_path)
    assert not list(tmp_path.glob("*.json"))


@pytest.mark.parametrize("n,key,wrong", [
    (636, "delay_samples", 0), (637, "drift_ms_per_minute", 0), (638, "bands", []), (639, "bands", []),
    (640, "suspected_pairs", []),
])
def test_the_independent_check_rejects_a_wrong_answer(tmp_path, n, key, wrong):
    tool = get_tool(f"HIVE-{n}")
    data = tool.example(tmp_path)
    result = tool.run(data, tmp_path)
    assert tool.verify(data, result, tmp_path)
    path = tmp_path / result["files"][0]
    out = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(dict(out, **{key: wrong})), encoding="utf-8")
    assert not tool.verify(data, result, tmp_path)


@pytest.mark.parametrize("words,n,key", [
    ("Measure the gesture response delay in these signals", 636, "delay_ms"),
    ("Estimate the clock drift from these sync taps", 637, "drift_ms_per_minute"),
    ("Find persistent interference in this idle recording", 638, "bands"),
    ("Find shared vibration in these sensor streams", 639, "bands"),
    ("Check these triggers for double hits", 640, "suspected_pairs"),
])
def test_plain_words_through_the_coordinator(client, tmp_path, words, n, key):
    data = get_tool(f"HIVE-{n}").example(tmp_path)
    if n == 638:
        name, raw = data["audio"], (tmp_path / data["audio"]).read_bytes()
    else:
        name, raw = "signals.json", json.dumps(data["signals"]).encode()
    task, out = job(client, words, input_files=[{"name": name, "b64": base64.b64encode(raw).decode()}])
    assert f"HIVE-{n}" in task["goal"] and json.loads(out)[key]

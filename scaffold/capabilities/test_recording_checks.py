"""HIVE-631..635 against the checks written in the capability file of 26 Dec 2026. Tiny synthetic clips only."""
import json

import pytest

from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.media_base import ffmpeg
from scaffold.capabilities.operations import get_tool
from scaffold.capabilities.recording_checks import _clip
from scaffold.coordinator.test_intent_jobs import client
from scaffold.coordinator.test_operation_intent import job


def run(n, data, root):
    receipt = execute(get_tool(f"HIVE-{n}"), data, root)
    return json.loads((root / receipt["files"].popitem()[0]).read_text(encoding="utf-8"))


def test_631_five_second_freeze_within_one_frame(tmp_path):
    frozen = run(631, get_tool("HIVE-631").example(tmp_path), tmp_path)["frozen"]
    assert len(frozen) == 1
    assert abs(frozen[0]["start"] - 2) <= .1001 and abs(frozen[0]["end"] - 7) <= .1001


def test_631_moving_feed_has_no_marker(tmp_path):
    _clip(tmp_path, "live.mkv", "testsrc2=size=160x90:rate=10", 5)
    assert run(631, {"video": "live.mkv"}, tmp_path)["frozen"] == []


def test_632_two_second_insert_alerts_and_the_approved_fade_does_not(tmp_path):
    out = run(632, get_tool("HIVE-632").example(tmp_path), tmp_path)
    assert [(r["start"], r["end"]) for r in out["alerts"]] == [(3.0, 5.0)]
    assert [r["approved"] for r in out["black"]] == [True, False]


def test_633_muted_section_while_the_other_mic_runs(tmp_path):
    out = run(633, get_tool("HIVE-633").example(tmp_path), tmp_path)
    host, guest = out["tracks"]
    assert [(g["start"], g["end"], g["other_tracks_active"]) for g in host["candidates"]] == [
        (pytest.approx(1, abs=.02), pytest.approx(2, abs=.02), ["guest.wav"])]
    assert guest["candidates"] == [] and out["label"].startswith("Candidates only")


def test_634_known_padding(tmp_path):
    out = run(634, get_tool("HIVE-634").example(tmp_path), tmp_path)
    for side, want in {"left": 20, "top": 14, "right": 20, "bottom": 16}.items():
        assert abs(out["padding"][side] - want) <= 2


def test_634_withholds_the_crop_when_the_picture_area_moves(tmp_path):
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10,pad=200:120:20:14:black", "-f", "lavfi", "-i",
           "testsrc2=size=80x60:rate=10,pad=200:120:0:0:black", "-filter_complex",
           "[0]trim=duration=2[a];[1]trim=duration=2[b];[a][b]concat=n=2:v=1:a=0",
           "-c:v", "ffv1", "-pix_fmt", "yuv420p", tmp_path / "moved.mkv")
    out = run(634, {"video": "moved.mkv"}, tmp_path)
    assert out["active"] is None and out["padding"] is None


BALL = "nullsrc=size=320x180:rate={r},geq=lum='if(lt(hypot(X-40-N*{s},Y-90),40),220,60)':cb=128:cr=128"


@pytest.mark.parametrize("graph,verdict", [
    (BALL.format(r=50, s=2) + ",tinterlace=mode=interleave_top", "interlaced"),
    (BALL.format(r=25, s=4), "progressive"),
    ("color=c=gray:size=320x180:rate=25", "uncertain"),
])
def test_635_separates_the_three_cases(tmp_path, graph, verdict):
    _clip(tmp_path, "legacy.mkv", graph, 2)
    out = run(635, {"video": "legacy.mkv"}, tmp_path)
    assert out["verdict"] == verdict and out["keep_for_review"] == (verdict == "uncertain")


@pytest.mark.parametrize("n", range(631, 636))
@pytest.mark.parametrize("kind", ["none", "absent", "damaged", "empty", "wrong-type"])
def test_bad_input_writes_nothing(tmp_path, n, kind):
    suffix = "wav" if n == 633 else "mkv"
    name = {"absent": f"gone.{suffix}", "damaged": f"bad.{suffix}", "empty": f"empty.{suffix}",
            "wrong-type": "note.txt"}.get(kind)
    (tmp_path / f"bad.{suffix}").write_bytes(b"not media" * 100)
    (tmp_path / f"empty.{suffix}").write_bytes(b"")
    (tmp_path / "note.txt").write_text("hello", encoding="utf-8")
    data = {} if name is None else {"tracks": [name]} if n == 633 else {"video": name}
    with pytest.raises((ValueError, OSError, Blocked)):
        run(n, data, tmp_path)
    assert not list(tmp_path.glob("*.json"))


@pytest.mark.parametrize("n,words", [(633, "silent from start to end"), (634, "frames are black")])
def test_silent_or_black_input_is_explained(tmp_path, n, words):
    if n == 633:
        ffmpeg("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "2", tmp_path / "mute.wav")
        data = {"tracks": ["mute.wav"]}
    else:
        data = {"video": _clip(tmp_path, "dark.mkv", "color=c=black:size=160x90:rate=10", 2)}
    with pytest.raises(Blocked, match=words):
        run(n, data, tmp_path)


@pytest.mark.parametrize("n,key,wrong", [
    (631, "frozen", []), (632, "black", []), (633, "tracks", []), (634, "active", None), (635, "verdict", "progressive"),
])
def test_the_independent_check_rejects_a_wrong_answer(tmp_path, n, key, wrong):
    tool = get_tool(f"HIVE-{n}")
    data = tool.example(tmp_path)
    result = tool.run(data, tmp_path)
    assert tool.verify(data, result, tmp_path)
    path = tmp_path / result["files"][0]
    out = json.loads(path.read_text(encoding="utf-8"))
    changes = {key: wrong, **({"alerts": []} if n == 632 else {})}
    path.write_text(json.dumps(dict(out, **changes)), encoding="utf-8")
    assert not tool.verify(data, result, tmp_path)


@pytest.mark.parametrize("words,n", [
    ("Find frozen stretches in this recording", 631),
    ("Log the blackouts in this recording", 632),
    ("Find microphone dropouts in these tracks", 633),
    ("Check the borders of this screen recording", 634),
    ("Is this capture interlaced or progressive?", 635),
])
def test_plain_words_through_the_coordinator(client, tmp_path, words, n):
    import base64
    data = get_tool(f"HIVE-{n}").example(tmp_path)
    names = data.get("tracks") or [data["video"]]
    files = [{"name": x, "b64": base64.b64encode((tmp_path / x).read_bytes()).decode()} for x in names]
    task, raw = job(client, words, input_files=files)
    out = json.loads(raw)
    assert f"HIVE-{n}" in task["goal"]
    assert {631: lambda: out["frozen"], 632: lambda: out["black"], 633: lambda: out["tracks"][0]["candidates"],
            634: lambda: out["active"], 635: lambda: out["verdict"] == "interlaced"}[n]()

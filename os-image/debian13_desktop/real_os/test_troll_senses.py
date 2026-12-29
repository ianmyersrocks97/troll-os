"""Trollie's camera, the parts that need no window: python -B -m pytest test_troll_senses.py. The windows: proof/…/troll-senses-proof.py."""
import json
import sys
import threading
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "overlay/usr/libexec/hexgenie")]
import senses_files
import troll_senses as ts


@pytest.mark.parametrize("said,word", [
    ("Trollie, turn on hand control", "on"), ("turn the camera on please", "on"), ("Use my hands.", "on"), ("turn on head and eye tracking", "on"),
    ("turn off the camera", "off"), ("stop the camera!", "off"), ("choose another camera", "choose"), ("which camera?", "choose"),
    ("turn on the lights", None), ("make a film about a camera", None), ("turn on hand control and delete my files", None)])
def test_phrases(said, word):
    assert ts.phrase(said) == word


def test_only_known_messages_come_out_of_the_camera_page():
    cams = [{"id": "a", "label": "Cam"}]
    for row in ({"ready": True}, {"problem": "busy"}, {"cameras": cams}, {"on": True, "id": "a", "cameras": cams}):
        assert ts.parse(json.dumps(row)) == row
    assert ts.parse('{"x":0.5,"y":1,"act":"move"}') == {"x": .5, "y": 1., "dy": 0., "act": "move"}
    assert ts.parse('{"problem":"<b>hi"}') == {"problem": "failed"}
    for bad in ("", "[]", "null", "{", '{"x":2,"y":0,"act":"move"}', '{"x":NaN,"y":0,"act":"move"}', '{"x":true,"y":0,"act":"move"}',
                '{"x":0,"y":0,"act":"approve"}', '{"x":0,"y":0,"act":"move","picture":"…"}', '{"x":0,"y":0,"act":"scroll","dy":1e9}',
                '{"on":false,"id":"a","cameras":[]}', '{"cameras":[{"id":1,"label":"a"}]}', '{"cameras":%s}' % json.dumps(cams * 17), "x" * 30000, None):
        assert ts.parse(bad) is None, bad


def test_two_cameras_of_one_make_have_two_names():
    assert ts.names([{"id": "1", "label": "C920"}, {"id": "2", "label": "C920"}, {"id": "3", "label": ""}]) == [("C920", "1"), ("C920 (2)", "2"), ("Camera", "3")]


def test_the_lock_screen_ends_a_recording():
    why, closed = [None], threading.Event()
    record = ts.private_record(lambda finished, closed, allowed, **kw: closed, lambda: why[0])
    seen = record(None, closed, None)
    assert not seen.is_set()
    why[0] = "locked"
    assert seen.is_set()
    why[0] = None
    closed.set()
    assert seen.is_set()


def test_every_reason_has_words_and_the_page_has_no_way_out():
    page = (HERE / "senses/senses.mjs").read_text("utf-8")
    for word in ("none", "chosen_gone", "busy", "gone", "refused", "tracking", "failed"):
        assert f"'{word}'" in page and word in ts.WORDS
    html = (HERE / "senses/index.html").read_text("utf-8")
    assert "default-src 'none'" in html and "connect-src 'self'" in html and "http" not in html.replace("http-equiv", "")
    assert not any(w in page for w in ("MediaRecorder", "toDataURL", "localStorage", "indexedDB", "https:"))


def test_the_reviewed_files_or_a_plain_stop(tmp_path, monkeypatch):
    monkeypatch.setenv("HX_SENSES", str(tmp_path))
    with pytest.raises(ValueError) as missing:
        senses_files.rows()
    assert "not on this PC" in str(missing.value)
    for name in json.loads((HERE / "senses/senses.lock.json").read_bytes())["files"]:
        (tmp_path / name).write_bytes(b"other")
    with pytest.raises(ValueError) as changed:
        senses_files.rows()
    assert "not the reviewed one" in str(changed.value)

"""Private audio lifecycle. Use disposable TestClient state and in-memory test recordings only."""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import io
import json
from pathlib import Path
import sys
import subprocess
import threading
import time
import wave

from fastapi.testclient import TestClient
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scaffold.coordinator import server

TOKEN = "unit-local-audio"
WORKER = "unit-local-worker"


def _client(tmp):
    page = tmp / "desk.html"
    page.write_text("<title>Audio</title>", encoding="utf-8")
    app = server.create_app(tmp / "state", token=TOKEN, hive_token=WORKER, html_path=page, use_dbos=False)
    return TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-HG-Token": TOKEN})


def _track():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", ""))
        out.writeframes(bytes(32000))
    return {"name": "owner-only.wav", "data_b64": base64.b64encode(buf.getvalue()).decode()}


def _inspect(path, _root):
    return {"sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


@pytest.mark.parametrize("directory_units", [229, 232])
def test_private_audio_names_reserve_sidecar_room_and_keep_long_source_extensions(tmp_path, monkeypatch, directory_units):
    from scaffold.audio_pipeline.library import private_audio_path
    from scaffold.audio_pipeline.narration import _select_output_audio_path
    with _client(tmp_path) as client:
        monkeypatch.setattr(server, "inspect_track", _inspect)
        res = client.post("/api/audio/upload", json={**_track(), "name": "recording" * 25 + ".WAV"})
        assert res.status_code == 200
        source = Path(res.json()["path"])
        assert source.is_file() and source.suffix == ".wav"
    # A narration directory nested under a long but valid workspace used to
    # let FFmpeg write a file that Python could neither see nor roll back.
    if sys.platform != "win32":
        return
    units = lambda name: len(str(name).encode("utf-16-le")) // 2
    out = tmp_path / ("x" * (directory_units - units(tmp_path) - 1))
    out.mkdir()
    assert units(out) == directory_units
    short = _select_output_audio_path(source, out, "wav", tmp_path)
    assert short.parent == out and short.suffix == ".wav"
    assert all(units(short.with_suffix(suffix)) < 260 for suffix in (".srt", ".vtt", ".captions.json"))
    assert short == private_audio_path(out / (source.stem + "_narration.wav"), captions=True)
    short.write_bytes(b"temporary")
    assert short.read_bytes() == b"temporary"
    short.unlink()
    with pytest.raises(ValueError, match="shorter"):
        private_audio_path(out / ("x" * 27) / "speech.wav", captions=True)


def test_audio_group_serialization_and_legacy_single_edits(tmp_path):
    from scaffold.audio_pipeline.edit_list import ReversibleEditList
    path = tmp_path / "source.wav"
    path.write_bytes(base64.b64decode(_track()["data_b64"]))
    edl = ReversibleEditList(path, tmp_path)
    group = [{"op": "trim", "start_s": .1, "end_s": .9}, {"op": "gain_db", "db": -3}]
    edl.add_group(group)
    assert edl.undo()["ops"] == group
    restored = ReversibleEditList.from_json(edl.to_json())
    assert restored.redo()["ops"] == group
    assert restored.preview_ops() == group
    doc = restored.to_dict()
    with pytest.raises(ValueError):
        ReversibleEditList.from_dict({**doc, "undo_groups": [True, 1]})
    doc.pop("undo_groups")
    doc.pop("redo_groups")
    legacy = ReversibleEditList.from_dict(doc)
    assert legacy.undo() == group[-1] and legacy.preview_ops() == group[:1]


@pytest.mark.parametrize("which", ["source", "mix"])
def test_decode_and_mix_keep_the_session_cancellation_callback(tmp_path, monkeypatch, which):
    import soundfile
    from scaffold.audio_pipeline import edit_list, library
    from scaffold.capabilities import process_lease
    source, alt = tmp_path / "source.wav", tmp_path / "mix.wav"
    for path in (source, alt):
        path.write_bytes(base64.b64decode(_track()["data_b64"]))
    edits = edit_list.ReversibleEditList(source, tmp_path)
    if which == "mix":
        edits.add_op({"op": "mix", "other_path": str(alt), "mix_db": 0})
    target = source if which == "source" else alt
    read = soundfile.read
    cancel = threading.Event()
    reaped = []

    def fallback(path, **kwargs):
        if Path(path) == target:
            raise RuntimeError("force the external decode path")
        return read(path, **kwargs)

    @contextmanager
    def decoder(cmd, *args, **kwargs):
        assert str(target) in cmd and cmd[0] == "test-ffmpeg"
        cancel.set()
        try:
            yield None
        finally:
            reaped.append(True)

    monkeypatch.setattr(soundfile, "read", fallback)
    monkeypatch.setattr(library, "find_ffmpeg_binary", lambda _: "test-ffmpeg")
    monkeypatch.setattr(process_lease, "launch", decoder)
    with pytest.raises(InterruptedError):
        edits.render(tmp_path / "output.wav", tmp_path, cancelled=cancel.is_set)
    assert reaped == [True] and not (tmp_path / "output.wav").exists()


@pytest.mark.parametrize("op", [{"op": "loop", "count": 64}, {"op": "speed", "rate": .25}])
def test_stack_expansion_limit_checked_before_allocation(tmp_path, monkeypatch, op):
    from scaffold.audio_pipeline import edit_list
    source = tmp_path / "source.wav"
    source.write_bytes(base64.b64decode(_track()["data_b64"]))
    edits = edit_list.ReversibleEditList(source, tmp_path, ops=[op])
    monkeypatch.setattr(edit_list, "MAX_AUDIO_BYTES", 16000 * 8 * 2)
    with pytest.raises(ValueError, match="expanded audio"):
        edits.render(tmp_path / "output.wav", tmp_path)


def test_real_undo_redo_and_explicit_empty_render_match_one_user_edit(tmp_path):
    source = io.BytesIO()
    pcm = (b"\x00\x08" * 40 + b"\x00\xf8" * 40) * 200
    with wave.open(source, "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", ""))
        stream.writeframes(pcm)
    with _client(tmp_path) as client:
        uploaded = client.post("/api/audio/upload", json={"name": "reversible.wav",
            "data_b64": base64.b64encode(source.getvalue()).decode()})
        assert uploaded.status_code == 200, uploaded.text
        track = uploaded.json()["track_id"]

        def edit(**fields):
            response = client.post("/api/audio/edl", json={"track_id": track, **fields})
            assert response.status_code == 200, response.text
            return response.json()

        def samples(reply):
            data = client.get(reply["output_url"])
            assert data.status_code == 200 and hashlib.sha256(data.content).hexdigest() == reply["render"]["sha256"]
            with wave.open(io.BytesIO(data.content)) as result:
                return result.readframes(result.getnframes())

        gesture = {"op": "trim", "start": 0.25, "end": 0.75, "gain": 0.5}
        added = edit(**gesture)
        assert [op["op"] for op in added["ops"]] == ["trim", "gain_db"]
        clean = edit(action="render", ops=[])
        assert clean["render"]["ops_applied"] == [] and samples(clean) == pcm
        trimmed = edit(action="render")
        assert trimmed["render"]["ops_applied"] == added["ops"]
        edited = samples(trimmed)
        assert len(edited) == 16000 and abs(int.from_bytes(edited[:2], "little", signed=True) - 1024) <= 1
        undo = edit(op="undo")
        assert undo["ops"] == [] and undo["undone"]["ops"] == added["ops"]
        assert samples(edit(action="render")) == pcm
        assert edit(action="redo")["ops"] == added["ops"]
        assert edit(action="undo")["ops"] == []
        assert samples(edit(op="render", ops=[])) == pcm
        edit(action="create", ops=[gesture, {"op": "gain_db", "db": -2}])
        assert edit(op="undo")["ops"] == added["ops"]
        assert edit(op="undo")["ops"] == []
        assert edit(op="redo")["ops"] == added["ops"]
        assert client.post("/api/audio/edl", json={"action": "render", "ops": None}).status_code == 400
        assert Path(uploaded.json()["path"]).read_bytes() == source.getvalue()


def test_audio_input_caps_before_parse_and_stop_ignores_body(tmp_path, monkeypatch):
    # Keep the synthetic request tiny. A malformed, over-limit stream must return 413 before parsing.
    monkeypatch.setattr(server, "_MAX_AUDIO_UPLOAD_JSON", 128)
    monkeypatch.setattr(server, "_MAX_AUDIO_EDIT_JSON", 128)
    monkeypatch.setattr(server, "_MAX_AUDIO_CONTROL_JSON", 128)
    with _client(tmp_path) as client:
        for path in ("audio/upload", "audio/edl", "audio/hum", "audio/narration", "voice/barge-in"):
            url = "/api/" + path
            assert client.post(url, content=b"{" * 129).status_code == 413
            assert client.post(url, content=iter([b"{" * 100, b"{" * 29])).status_code == 413
        assert client.post("/api/stop", content=b"{bad body").status_code == 200
        assert client.post("/api/system/clear-stop", content=iter([b"{" * 65536, b"x"])).status_code == 413
        assert client.get("/api/audio/status").json()["stopped"]
        assert not list(tmp_path.rglob("*.wav"))


@pytest.mark.parametrize("change", ["stop", "switch"])
def test_edit_ffmpeg_lease_cancelled_and_partial_output_retired(tmp_path, monkeypatch, change):
    from scaffold.audio_pipeline import edit_list
    from scaffold.capabilities import process_lease
    start, done = threading.Event(), threading.Event()
    monkeypatch.setattr(server, "inspect_track", _inspect)
    monkeypatch.setattr(edit_list, "find_ffmpeg_binary", lambda _: "test-ffmpeg")

    @contextmanager
    def hold(command, *_args, **_kw):
        assert command[0] == "test-ffmpeg"
        path = Path(command[-1])
        path.write_bytes(b"partial")
        start.set()

        class Child:
            def communicate(self, timeout):
                assert 0 < timeout <= .1
                time.sleep(.01)
                raise subprocess.TimeoutExpired("test-ffmpeg", timeout)

        try:
            yield Child()
        finally:
            done.set()

    monkeypatch.setattr(process_lease, "launch", hold)
    with _client(tmp_path) as client, ThreadPoolExecutor(max_workers=1) as pool:
        target = client.post("/api/profiles", json={"name": "Other", "kind": "adult"}).json()["profile"]["id"]
        uploaded = client.post("/api/audio/upload", json=_track())
        assert uploaded.status_code == 200, uploaded.text
        call = pool.submit(client.post, "/api/audio/edl", json={"action": "render", "output_path": "partial.wav"})
        assert start.wait(60)
        if change == "stop":
            assert client.post("/api/stop", json={}).status_code == 200
        else:
            assert client.post("/api/profiles/switch", json={"profile_id": target}).status_code == 200
        assert done.wait(5)
        assert call.result(timeout=20).status_code in (409, 423)
        assert not list(tmp_path.rglob("partial.wav")) and Path(uploaded.json()["path"]).is_file()
        assert "Audio export" not in client.get("/api/tasks").text


def _render(src, root, *, out_dir, cancelled, **options):
    assert src.is_relative_to(root) and out_dir.is_relative_to(root) and not cancelled()
    dest = out_dir / "result.wav"
    dest.write_bytes(src.read_bytes())
    return {"source_sha256": _inspect(src, root)["sha256"], "output_audio_path": str(dest),
            "output_sha256": _inspect(dest, root)["sha256"], "srt_path": None, "vtt_path": None,
            "segments": [], "transcript": ""}


def test_audio_workspaces_receipts_and_restart(tmp_path, monkeypatch):
    events = []
    monkeypatch.setattr(server.EventHub, "publish", lambda _, d: events.append(d))
    monkeypatch.setattr(server, "inspect_track", _inspect)
    monkeypatch.setattr(server, "process_narration", _render)
    data = _track()
    state = tmp_path / "state"
    legacy = state / "audio_workspace/uploads/old.wav"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(base64.b64decode(data["data_b64"]))
    with _client(tmp_path) as client:
        def post(name, payload=None):
            return client.post("/api/" + name, json=payload or {})
        first = client.get("/api/profiles").json()["active_profile"]["id"]
        other = post("profiles", {"name": "Another local profile", "kind": "adult"}).json()["profile"]["id"]
        upload = post("audio/upload", data)
        assert upload.status_code == 200, upload.text
        assert "no-store" in upload.headers["cache-control"]
        source = Path(upload.json()["path"])
        assert source.is_file() and source.parent != legacy.parent
        assert post("audio/narration", {"path": str(legacy), "caption": False}).status_code == 403
        assert post("audio/edl", {"action": "create", "edl_id": "mine"}).status_code == 200
        events.clear()
        reply = post("audio/narration", {"caption": False})
        assert reply.status_code == 200, reply.text
        tag = Path(reply.json()["output_audio_path"]).parent.name
        assert len(tag) == 13 and len(base64.b32decode(tag.upper() + "===")) == 8
        tid = reply.json()["task_id"]
        result = reply.json()["output_url"]
        assert result == "/api/audio/results/" + tid
        recorded = client.get(result)
        assert recorded.content == source.read_bytes() and recorded.headers["content-type"] == "audio/wav"
        assert "no-store" in recorded.headers["cache-control"]
        assert recorded.headers["x-content-sha256"] == reply.json()["output_sha256"]
        assert source.name not in recorded.headers["content-disposition"]
        assert client.get(result, headers={"X-HG-Token": WORKER}).status_code == 403
        assert "no-store" in reply.headers["cache-control"]
        assert not any(tid in json.dumps(e) or source.name in json.dumps(e) for e in events)
        assert {"type": "intent_tasks_changed"} in events
        detail = "/api/tasks/" + tid
        assert client.get(detail).json()["task"]["kind"] == "audio"
        assert client.get(detail, headers={"X-HG-Token": WORKER}).status_code == 404
        assert client.get("/api/comp/intent/jobs/" + tid + "/output").status_code == 404
        assert client.patch(detail, json={"goal": "photo mutation"}).status_code in (400, 403, 404)
        assert client.get(detail + "/outputs/result").status_code == 404
        for route, packet in (("files", data), ("tile", {"name": "Private audio as photo"}),
                              ("revoke", {}), ("batch/pause", {})):
            assert client.post(detail + "/" + route, json=packet).status_code in (403, 404), route
        assert client.get(detail).json()["task"]["state"] == "done"
        assert not any(tid in json.dumps(event) for event in events)
        assert post("profiles/switch", {"profile_id": other}).status_code == 200
        assert client.get(detail).status_code == 404
        assert client.get(result).status_code == 404
        assert tid not in client.get("/api/tasks").text and tid not in client.get("/api/snapshot").text
        for endpoint in ("audio/narration", "audio/hum", "audio/edl"):
            assert post(endpoint).status_code == 400
            assert post(endpoint, {"path": str(source)}).status_code == 403
        assert post("audio/edl", {"action": "undo", "edl_id": "mine"}).status_code == 400
        alternate = post("audio/upload", data)
        assert alternate.status_code == 200 and str(source) not in alternate.text
        assert Path(alternate.json()["path"]).parent != source.parent
        assert post("profiles/guest/enter").status_code == 200
        for endpoint in ("audio/upload", "audio/narration", "audio/hum", "audio/edl"):
            assert post(endpoint, data).status_code == 403
        assert client.get(detail).status_code == 404
        assert client.get(result).status_code == 403
        assert post("profiles/guest/exit").status_code == 200
        assert post("profiles/switch", {"profile_id": first}).status_code == 200
        assert post("audio/edl", {"action": "undo", "edl_id": "mine"}).status_code == 200
    with _client(tmp_path) as restarted:
        assert restarted.get(detail).status_code == 200
        assert restarted.get(result).content == source.read_bytes()
        destination = Path(reply.json()["output_audio_path"])
        destination.write_bytes(b"Changed after verification")
        assert restarted.get(result).status_code == 404
        assert restarted.get("/api/audio/results/not-a-task").status_code == 404
        assert restarted.post("/api/audio/narration", json={"path": str(source), "caption": False}).status_code == 200
        assert restarted.post("/api/audio/narration", json={"path": str(legacy)}).status_code == 403
        assert legacy.read_bytes() == base64.b64decode(data["data_b64"])


def test_audio_replacing_track_restarts_edits_and_blocks_stale_tabs(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "inspect_track", _inspect)
    with _client(tmp_path) as client:
        def post(endpoint, **request):
            return client.post("/api/audio/" + endpoint, json=request)

        first = post("upload", **_track()).json()
        old = first["track_id"]
        assert post("edl", track_id=old, op="trim", start=0.0, end=0.5).status_code == 200
        assert post("edl", track_id=old, edl_id="named", action="create").status_code == 200
        packet = _track()
        raw = base64.b64decode(packet["data_b64"])[:-2] + b"\x10\x00"
        packet["data_b64"] = base64.b64encode(raw).decode()
        second = post("upload", **packet).json()
        current = second["track_id"]
        assert old != current
        for op in ("edl", "hum", "narration"):
            assert post(op, track_id=old).status_code == 409
            assert post(op, track_id=current, path=first["path"]).status_code == 409
            assert post(op, track_id=False).status_code == 400
        assert post("edl", track_id=current, edl_id="named", op="undo").status_code == 409
        assert post("edl", track_id=current, op="undo").json()["ops"] == []
        rendered = post("edl", track_id=current, action="render", format="wav")
        assert rendered.status_code == 200, rendered.text
        out = rendered.json()
        assert out["render"]["source_sha256"] == hashlib.sha256(raw).hexdigest()
        assert out["task_id"] in out["output_url"]
        response = client.get(out["output_url"])
        assert response.status_code == 200 and response.content.startswith(b"RIFF")
        assert response.headers["x-content-type-options"] == "nosniff"
        assert hashlib.sha256(response.content).hexdigest() == out["render"]["sha256"]
        assert client.post("/api/stop", json={}).status_code == 200
        assert client.get(out["output_url"]).status_code == 423


def test_audio_status_binds_new_request_before_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "inspect_track", _inspect)
    with _client(tmp_path) as client:
        def status():
            response = client.get("/api/audio/status")
            assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
            result = response.json()
            assert set(result) == {"ok", "profile_generation", "stop_generation", "guest_active", "stopped",
                                   "can_mutate"}
            return result

        def epoch(state):
            return {k: state[k] for k in ("profile_generation", "stop_generation")}

        def upload(ticket):
            return client.post("/api/audio/upload", json={**_track(), **ticket})

        first = status()
        assert first["can_mutate"] and not first["stopped"] and not first["guest_active"]
        assert client.get("/api/audio/status", headers={"X-HG-Token": WORKER}).status_code == 403
        assert upload(epoch(first)).status_code == 200
        for key in epoch(first):
            for invalid in (True, False, -1, None, "0"):
                assert upload({key: invalid}).status_code == 400
        assert client.post("/api/profiles/guest/enter", json={}).status_code == 200
        guest = status()
        assert guest["guest_active"] and not guest["can_mutate"]
        assert upload(epoch(guest)).status_code == 403
        assert client.post("/api/profiles/guest/exit", json={}).status_code == 200
        live = status()
        assert live["can_mutate"] and live["profile_generation"] > first["profile_generation"]
        for path in ("upload", "edl", "hum", "narration"):
            assert client.post("/api/audio/" + path, json=epoch(first)).status_code == 409
        assert client.post("/api/stop", json={}).status_code == 200
        stopped = status()
        assert stopped["stopped"] and not stopped["can_mutate"]
        assert upload(epoch(stopped)).status_code == 423
        assert client.post("/api/system/clear-stop", json={}).status_code == 200
        again = status()
        assert again["can_mutate"] and again["stop_generation"] > live["stop_generation"]
        for path in ("upload", "edl", "hum", "narration"):
            assert client.post("/api/audio/" + path, json=epoch(live)).status_code == 409
        assert upload(epoch(again)).status_code == 200
        assert len(list(tmp_path.rglob("*-owner-only.wav"))) == 2


@pytest.mark.parametrize("change", ["switch", "stop"])
def test_interrupt_narration_without_private_artifacts(tmp_path, monkeypatch, change):
    start, done = threading.Event(), threading.Event()
    monkeypatch.setattr(server, "inspect_track", _inspect)
    def hold(src, root, *, out_dir, cancelled, **options):
        (out_dir / "partial.wav").write_bytes(b"incomplete")
        start.set()
        try:
            deadline = time.monotonic() + 30
            while not cancelled() and time.monotonic() < deadline:
                time.sleep(.02)
            assert cancelled(), "The active request never saw the changed session"
            raise InterruptedError()
        finally:
            done.set()
    monkeypatch.setattr(server, "process_narration", hold)
    with _client(tmp_path) as client, ThreadPoolExecutor(1) as pool:
        source = client.post("/api/audio/upload", json=_track()).json()["path"]
        target = client.post("/api/profiles", json={"name": "Second", "kind": "adult"}).json()["profile"]["id"]
        call = pool.submit(client.post, "/api/audio/narration", json={"path": source})
        assert start.wait(30)
        if change == "stop":
            assert client.post("/api/stop", json={}).status_code == 200
            assert client.post("/api/audio/upload", json=_track()).status_code == 423
        else:
            assert client.post("/api/profiles/switch", json={"profile_id": target}).status_code == 200
        assert done.wait(5)
        interrupted = call.result(timeout=20)
        assert interrupted.status_code == (423 if change == "stop" else 409)
        assert not list(tmp_path.rglob("partial.wav")) and Path(source).is_file()
        assert "Narration export" not in client.get("/api/tasks").text

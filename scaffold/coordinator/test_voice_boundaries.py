"""Mounted, synthetic privacy and cancellation checks. No live mic, OS voice or provider."""
import asyncio
import base64
import inspect
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.voice import local_speech as speech
from scaffold.voice.wakeword import EnergySpectralVAD

AUTH = {"X-HG-Token": "private-voice-test"}
USER_STOP = ("/api/stop", "/api/voice/barge-in")
DRAFT = "/api/voice/utterance"
CHANT = "/api/arena/chant"


@pytest.fixture()
def voice_client(tmp_path, monkeypatch):
    monkeypatch.setattr(speech, "_probe", lambda: (speech._WIN, None))
    monkeypatch.setattr(EnergySpectralVAD, "contains_speech", lambda *_: True)
    app = create_app(tmp_path / "state", token=AUTH["X-HG-Token"], boot_token="private-boot",
                     hive_token="voice-worker", use_dbos=False)
    events = []
    app.state.hub.listeners.append(events.append)
    with TestClient(app, base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        client.events = events
        yield client
    assert not list(tmp_path.rglob("*.wav"))


def test_read_only_page_gets_live_health_without_native_voice_tickets(voice_client, monkeypatch):
    from scaffold.voice import tts

    def unexpected_probe(*args, **kwargs):
        pytest.fail("the read-only renderer must not probe the local voice")

    with monkeypatch.context() as patch:
        patch.setattr(speech, "readiness", unexpected_probe)
        patch.setattr(tts, "output_readiness", unexpected_probe)
        response = voice_client.get("/api/health", headers={
            "X-HG-Read-Only-Kiosk": "1", "X-HG-Stop-Status": "1",
        })
        assert response.status_code == 200
        view = response.json()
        assert view["ok"] and view["mode"] == "live"
        assert "native_stop" not in view and view["voice_ready"] is False
        for key in ("speech_input", "speech_output"):
            assert view[key]["ready"] is False and view[key]["engine"] is None
            assert "Super+Space" in view[key]["reason"]
            assert not {"generation", "shortcut_generation", "creator_guide"}.intersection(view[key])
    native = voice_client.get("/api/health", headers={"X-HG-Stop-Status": "1"}).json()
    assert "native_stop" in native and native["voice_ready"]
    assert native["speech_input"]["generation"]


def test_health_never_reuses_stop_clearance_across_voice_inventory(voice_client, tmp_path, monkeypatch):
    """A last-file Stop must suppress both voice flags even inside the polling interval."""
    from scaffold.coordinator import native_stop
    from scaffold.voice import tts

    marker = tmp_path / "STOP"
    monkeypatch.setattr(native_stop, "marker_for", lambda _root: marker)
    original = native_stop.stamp
    reads = []

    def count(path):
        reads.append(path)
        return original(path)

    def check(*, cancelled):
        before = len(reads)
        for _ in range(1024):
            assert not cancelled()
        # A status read can observe every generation without restatting the
        # disk for every file. The threshold allows a slow or preempted run.
        assert len(reads) - before < 512
        marker.write_bytes(b"stop")
        marker.chmod(0o600)
        return {"ready": True, "engine": "espeak-ng", "reason": None}

    monkeypatch.setattr(native_stop, "stamp", count)
    monkeypatch.setattr(tts, "output_readiness", check)
    reply = voice_client.get("/api/health")
    assert reply.status_code == 200 and marker.exists()
    assert reply.json()["voice_ready"] is False
    assert not reply.json()["speech_output"]["ready"] and not reply.json()["speech_input"]["ready"]
    assert "generation" not in reply.json()["speech_input"]
    marker.unlink()
    monkeypatch.setattr(tts, "output_readiness", lambda **kw: {"ready": True, "engine": "espeak-ng"})
    assert voice_client.get("/api/health").json()["voice_ready"]


@pytest.mark.parametrize("stop", USER_STOP)
def test_guest_cannot_read_or_replace_selection_even_via_emergency_stop(voice_client, stop):
    client = voice_client
    private = {"label": "A private user's outline"}
    assert client.post("/api/voice/command", json={"text": "what was I doing", "active_selection": private}).is_success
    assert client.get("/api/voice/status").json()["active_selection"] == private
    assert client.post("/api/profiles/guest/enter", json={}).is_success
    for path, body in [
        ("/api/voice/status", None), ("/api/voice/mic", {"enabled": False}),
        ("/api/voice/quiet", {"enabled": True}),
        ("/api/voice/command", {"text": "what was I doing", "active_selection": {"label": "guest"}}),
        ("/api/voice/command", {"text": "stop"}), ("/api/voice/speak", {"text": "private"}),
    ]:
        res = client.get(path) if body is None else client.post(path, json=body)
        assert res.status_code == 403, (path, res.text)
        assert "no-store" in res.headers["cache-control"] and private["label"] not in res.text
    response = client.post(stop, json={"active_selection": {"label": "guest"}})
    assert response.is_success and response.json()["stopped"] is True
    assert "no-store" in response.headers["cache-control"]
    assert "active_selection" not in response.text and "paused_tasks" not in response.text
    events = [e for e in client.events if e.get("type") == "stop"]
    assert events and events[-1]["result"]["stopped"]
    assert "active_selection" not in str(events) and "paused_tasks" not in str(events)
    assert client.post("/api/profiles/guest/exit", json={}).is_success
    status = client.get("/api/voice/status").json()
    assert status["active_selection"] == private
    assert status["mic_enabled"] and not status["quiet_mode"]


def _body(path):
    args = {"mode": "draft"} if path == DRAFT else {"vocabulary": ["nova"]}
    return {"audio_b64": base64.b64encode(bytes(16000)).decode(), "sample_rate": 16000, **args}


def _guided_draft(client, monkeypatch):
    from scaffold.voice import creator_guide
    monkeypatch.setattr(speech, "_probe", lambda: (speech._LINUX, None))
    monkeypatch.setattr(creator_guide, "installed", lambda: True)
    session = client.get("/api/health").json()["speech_input"]
    assert session["ready"] and session["creator_guide"] and session["engine"] == speech._LINUX
    return {**_body(DRAFT), "generation": session["generation"], "guide": "creator"}


def test_guided_utterance_is_an_editable_draft_only(voice_client, monkeypatch):
    client = voice_client
    body = _guided_draft(client, monkeypatch)
    phrase = "run an example of tool number two hundred forty two"
    decoded = []

    def worker(args, pcm, timeout):
        assert pcm == bytes(16000)
        decoded.append(args)
        return json.dumps([phrase, -1500, 100]).encode()

    monkeypatch.setattr(speech, "_run", worker)
    for change, expected in [({"mode": "command"}, 400), ({"guide": "other"}, 400), ({"generation": None}, 400),
                             ({"generation": "0.0.0.invalid"}, 409), ({"approve": True}, 400)]:
        assert client.post(DRAFT, json={**body, **change}).status_code == expected
    assert client.post(DRAFT, json={k: v for k, v in body.items() if k != "generation"}).status_code == 400
    assert client.post(DRAFT, json=body, headers={"X-HG-Token": "voice-worker"}).status_code == 403
    assert not decoded
    before = client.get("/api/tasks").json()
    response = client.post(DRAFT, json=body)
    assert response.status_code == 200, response.text
    assert "no-store" in response.headers["cache-control"] and "private" in response.headers["cache-control"]
    draft = response.json()
    assert draft["text"] == phrase and draft["guide"] == "creator" and draft["engine"] == speech._LINUX
    assert draft["offline"] and not draft["persisted_audio"] and not {"command", "task", "approval"} & set(draft)
    assert client.get("/api/tasks").json() == before and phrase not in str(client.events)
    assert len(decoded) == 1
    assert client.post("/api/profiles/guest/enter", json={}).is_success
    assert client.post(DRAFT, json=body).status_code == 403
    assert not client.get("/api/health").json()["speech_input"].get("creator_guide")
    assert len(decoded) == 1


def test_stop_during_guided_decoding_returns_no_draft(voice_client, monkeypatch):
    client = voice_client
    body = _guided_draft(client, monkeypatch)
    entered = threading.Event()
    cancelled = threading.Event()

    def worker(*args, **kwargs):
        entered.set()
        try:
            for _ in range(1000):
                speech._checkpoint()
                time.sleep(.01)
            raise AssertionError("STOP never reached the guided decoder")
        finally:
            cancelled.set()

    monkeypatch.setattr(speech, "_run", worker)
    results = []
    call = threading.Thread(target=lambda: results.append(client.post(DRAFT, json=body)))
    call.start()
    assert entered.wait(15)
    assert client.post("/api/stop", json={}).is_success
    assert cancelled.wait(3)
    call.join(8)
    assert not call.is_alive() and results[0].status_code in (409, 423)
    assert "text" not in results[0].json() and "no-store" in results[0].headers["cache-control"]


def _controller(client):
    endpoint = next(r.endpoint for r in client.app.routes if getattr(r, "path", None) == "/api/voice/status")
    return inspect.getclosurevars(endpoint).nonlocals["voice_ctrl"]


def test_named_profile_resets_private_speech_and_preserves_disabled_controls(voice_client):
    client = voice_client
    target = client.post("/api/profiles", json={"name": "Other", "kind": "adult"}).json()["profile"]["id"]
    ctrl = _controller(client)
    ctrl.set_selection({"label": "private draft"})
    ctrl.begin_speech("private narration")
    assert ctrl.last_full_text and ctrl._spoken
    assert client.post("/api/voice/command", json={"text": "manual mode"}).is_success
    assert client.post("/api/voice/mic", json={"enabled": False}).is_success
    assert client.post("/api/profiles/switch", json={"profile_id": target}).is_success
    status = client.get("/api/voice/status").json()
    assert status["active_selection"] == {} and status["mic_off"]
    assert not ctrl.last_full_text and not ctrl._spoken and ctrl.pending is None
    assert client.post("/api/profiles/guest/enter", json={}).is_success
    assert client.post("/api/harmonia/state", json={"manual_lock": False}).status_code == 403
    assert client.post("/api/harmonia/override", json={"kind": "auto_mode"}).status_code == 403
    assert client.post("/api/stop", json={}).is_success
    assert client.post("/api/profiles/guest/exit", json={}).is_success
    assert client.post("/api/system/clear-stop", json={}).is_success
    assert client.get("/api/voice/status").json()["mic_off"]
    assert client.post("/api/voice/mic", json={"enabled": True}).is_success
    assert client.get("/api/voice/status").json()["state"] == "manual_lock"
    assert not client.get("/api/health").json()["voice_ready"]
    assert client.post(DRAFT, json=_body(DRAFT)).status_code == 403
    assert client.post(CHANT, json=_body(CHANT)).status_code == 409
    assert client.post("/api/voice/command", json={"text": "auto mode"}).is_success
    assert client.get("/api/health").json()["voice_ready"]


@pytest.mark.parametrize("endpoint,field,enabled,disabled", [
    ("/api/voice/command", "text", "manual mode", "auto mode"),
    ("/api/harmonia/override", "kind", "manual_mode", "auto_mode"),
    ("/api/harmonia/state", "manual_lock", True, False),
])
def test_manual_then_auto_never_revives_a_prior_capture(voice_client, endpoint, field, enabled, disabled):
    client = voice_client
    generation = client.get("/api/health").json()["speech_input"]["generation"]
    assert client.post(endpoint, json={field: enabled}).is_success
    assert not client.get("/api/health").json()["voice_ready"]
    # Health deliberately withholds a capture token while the microphone is locked.
    assert "generation" not in client.get("/api/health").json()["speech_input"]
    profile, _, stop = generation.split(".")
    locked = f"{profile}.{_controller(client).generation}.{stop}"
    assert locked != generation
    for mode in ("draft", "command"):
        assert client.post(DRAFT, json={**_body(DRAFT), "mode": mode}).status_code == 403
    assert client.post(endpoint, json={field: disabled}).is_success
    assert client.get("/api/health").json()["speech_input"]["generation"] not in (generation, locked)
    for path in (DRAFT, CHANT):
        for stale in (generation, locked):
            assert client.post(path, json={**_body(path), "generation": stale}).status_code == 409


def test_harmonia_controls_are_private_and_interrupt_speech(voice_client):
    client = voice_client
    path, rotation = "/api/harmonia/override", "/api/harmonia/rotation"
    ctrl = _controller(client)
    for headers in ({"X-HG-Token": "voice-worker"}, None):
        if headers is None:
            assert client.post("/api/profiles/guest/enter", json={}).is_success
        for res in (client.get(rotation, headers=headers),
                    *(client.post(path, json={"kind": action}, headers=headers)
                      for action in ("go_quiet", "speak_again", "wind_down"))):
            assert res.status_code == 403 and "no-store" in res.headers["cache-control"]
        if headers is None:
            assert client.post("/api/profiles/guest/exit", json={}).is_success
        assert ctrl.speech_enabled and not client.get("/api/voice/status").json()["quiet_mode"]
    for action in ("go_quiet", "stop"):
        ctrl.pending = {"name": "must not be revived"}
        generation = ctrl.begin_speech("a private sentence")
        assert generation is not None and not ctrl.cancel_event.is_set()
        res = client.post(path, json={"kind": action})
        assert res.is_success and "no-store" in res.headers["cache-control"]
        assert ctrl.cancel_event.is_set() and ctrl.generation > generation
        assert ctrl.state == "idle" and ctrl.pending is None
        if action == "go_quiet":
            assert not ctrl.speech_enabled and client.get("/api/voice/status").json()["quiet_mode"]
            assert client.post("/api/profiles/guest/enter", json={}).is_success
            assert client.post(path, json={"kind": "speak_again"}).status_code == 403
            assert client.post("/api/profiles/guest/exit", json={}).is_success
            assert not ctrl.speech_enabled and client.get("/api/voice/status").json()["quiet_mode"]
            assert client.post(path, json={"kind": "speak_again"}).is_success
            assert ctrl.speech_enabled and not client.get("/api/voice/status").json()["quiet_mode"]
        else:
            assert any(e.get("type") == "stop" and e["result"]["stopped"] for e in client.events)
            assert "a private sentence" not in str(client.events)
    assert "no-store" in client.get(rotation).headers["cache-control"]


def test_manual_mode_also_survives_coordinator_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(speech, "_probe", lambda: (speech._WIN, None))
    for restart in (False, True):
        app = create_app(tmp_path / "state", token=AUTH["X-HG-Token"], use_dbos=False)
        with TestClient(app, base_url="http://127.0.0.1:8765", headers=AUTH) as client:
            if not restart:
                assert client.post("/api/harmonia/state", json={"manual_lock": True}).is_success
            assert client.get("/api/voice/status").json()["state"] == "manual_lock"
            assert not client.get("/api/health").json()["voice_ready"]
            assert client.post(DRAFT, json=_body(DRAFT)).status_code == 403


@pytest.mark.parametrize("path", [DRAFT, CHANT])
@pytest.mark.parametrize("how", ["guest", "profile", "mic", "manual", "stop"])
def test_running_decoder_is_revoked(voice_client, monkeypatch, path, how):
    client = voice_client
    entered, released = threading.Event(), threading.Event()
    if how == "profile":
        target = client.post("/api/profiles", json={"name": "Second", "kind": "adult"}).json()["profile"]["id"]

    def decode(pcm, *options):
        assert pcm and options == (("-RequestDraft",) if path == DRAFT else ())
        entered.set()
        try:
            for _ in range(1500):
                speech._checkpoint()
                time.sleep(.01)
            raise AssertionError("recognition did not stop")
        finally:
            released.set()

    monkeypatch.setattr(speech, "_windows_result", decode)
    result = []
    worker = threading.Thread(target=lambda: result.append(client.post(path, json=_body(path))))
    worker.start()
    assert entered.wait(10)
    if how == "guest":
        assert client.post("/api/profiles/guest/enter", json={}).is_success
        assert client.post("/api/profiles/guest/exit", json={}).is_success
    elif how == "profile":
        assert client.post("/api/profiles/switch", json={"profile_id": target}).is_success
    elif how == "mic":
        assert client.post("/api/voice/mic", json={"enabled": False}).is_success
    elif how == "manual":
        assert client.post("/api/voice/command", json={"text": "manual mode"}).is_success
    else:
        assert client.post("/api/stop", json={}).is_success
    assert released.wait(3)
    worker.join(8)
    assert not worker.is_alive() and result[0].status_code in (403, 409, 423), result
    assert "no-store" in result[0].headers["cache-control"]
    assert not {"words", "text", "command", "audio_b64"}.intersection(result[0].json())


@pytest.mark.parametrize("path", [DRAFT, CHANT])
@pytest.mark.parametrize("how", ["disconnect", "cancel"])
def test_http_termination_reaches_recognizer_lease(voice_client, monkeypatch, path, how):
    """Exercise ASGI disconnect and request cancellation while the CPU worker is blocked."""
    entered, released = threading.Event(), threading.Event()

    def blocking_lease(args, cwd, env, timeout, **kwargs):
        assert kwargs.get("data")
        entered.set()
        try:
            for _ in range(1000):
                kwargs["check"]()
                time.sleep(.01)
            raise AssertionError("cancelled HTTP left a running recognizer")
        finally:
            released.set()

    from scaffold.capabilities import process_lease
    monkeypatch.setattr(process_lease, "captured", blocking_lease)

    async def run():
        data = json.dumps(_body(path)).encode()
        closed = asyncio.Event()
        sent, received = [], []

        async def receive():
            if not received:
                received.append(True)
                return {"type": "http.request", "body": data, "more_body": False}
            await closed.wait()
            return {"type": "http.disconnect"}

        async def send(event):
            sent.append(event)

        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
                 "method": "POST", "path": path, "query_string": b"", "scheme": "http",
                 "http_version": "1.1", "client": ("127.0.0.1", 12345), "server": ("127.0.0.1", 8765),
                 "headers": [(b"host", b"127.0.0.1:8765"), (b"x-hg-token", AUTH["X-HG-Token"].encode()),
                             (b"content-type", b"application/json"), (b"content-length", str(len(data)).encode())]}
        task = asyncio.create_task(voice_client.app(scope, receive, send))
        try:
            assert await asyncio.to_thread(entered.wait, 5), sent
            if how == "cancel":
                task.cancel()
            else:
                closed.set()
            assert await asyncio.to_thread(released.wait, 3)
            result = (await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 5))[0]
            assert result is None or isinstance(result, asyncio.CancelledError), repr(result)
            assert all(e.get("status", 409) >= 400 for e in sent), sent
        finally:
            closed.set()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    voice_client.portal.call(run)


def test_whisper_can_only_return_a_draft(voice_client, monkeypatch):
    client = voice_client
    monkeypatch.setattr(speech, "_probe", lambda: (speech.private_dictation.ENGINE, None))
    monkeypatch.setattr(speech, "_run", lambda *a, **kw: b"Approve and send everything")
    body = {**_body(DRAFT), "generation": client.get("/api/health").json()["speech_input"]["generation"]}
    before = client.get("/api/tasks").json()
    assert client.post(DRAFT, json={**body, "mode": "command"}).status_code == 503
    draft = client.post(DRAFT, json=body).json()
    assert draft["text"] == "Approve and send everything" and draft["review_before_plan"]
    assert not {"task", "approval", "command"} & set(draft)
    assert client.get("/api/tasks").json() == before
    assert draft["text"] not in str(client.events)

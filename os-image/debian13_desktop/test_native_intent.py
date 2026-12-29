"""The WebKit adapter can offer text, but it cannot plan, approve or supply a Coordinator route."""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import threading
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "rootfs_overlay/usr/libexec/hexgenie"))
import kiosk_intent as native
from kiosk_contract import COMMITTED_URI, COORD_SOCK, INTENT_HANDLER
from kiosk_host import dispatch_coord
from kiosk_intent import IntentError, NativeIntent, parse_prefill
from kiosk_intent_ui import activation
from kiosk_protocol import DocumentSession, ProtocolError, TokenStore
from test_kiosk_lifecycle import _Enum, rig  # Existing WebKit lifecycle fixture.

PLAN = "/api/comp/intent/plan"
CONFIRM = "/api/comp/intent/confirm"
JOB = "/api/comp/intent/jobs/genie-1"


def planned():
    graph = {"graph_id": "g", "nodes": [{"layer1_plain_english": "Summarize café notes"}]}
    steps = [graph["nodes"][0]["layer1_plain_english"]]
    digest = hashlib.sha256(json.dumps(graph, ensure_ascii=False, sort_keys=True,
                                       separators=(",", ":")).encode("utf-8")).hexdigest()
    payload = {"profile_id": "owner", "approval_channel": "keyboard_or_pointer", "plan_sha256": digest,
               "steps": steps[:], "graph_id": "g"}
    prop = {"source": "tool:comp_intent", "risk_tier": 2, "data_class": "P0", "id": "prop-1", "payload": payload}
    return {"status": "planned", "requires_approval": True, "data_class": "P0", "graph": graph, "steps": steps,
            "plan_sha256": digest, "t2_proposal": {"id": "prop-1", "decision": "awaiting_confirm", "proposal": prop}}


def job(state, tid="genie-1"):
    return {"ok": True, "task_id": tid, "message": "Local creation",
            "task": {"id": tid, "state": state, "run": {"state": state},
                     "profile_id": "owner", "plan_sha256": planned()["plan_sha256"],
                     "outputs": [{"name": "summary.txt", "bytes": 7}] if state == "done" else []}}


@pytest.fixture
def api(monkeypatch):
    state = SimpleNamespace(calls=[], token="session-a", uds=COORD_SOCK, profile="owner", guest=False, generation=1,
                            profiles=[{"id": "owner", "name": "Ian", "kind": "adult"},
                                      {"id": "member", "name": "Studio member", "kind": "adult"}],
                            replies={PLAN: (200, planned()), CONFIRM: (200, job("running")), JOB: (200, job("done"))})

    class Connection:
        def __init__(self, path, timeout):
            assert path == COORD_SOCK and timeout > 0

        def connect(self):
            self.sock = SimpleNamespace(shutdown=lambda how: setattr(state, "shutdown", how))

        def request(self, method, path, body, headers):
            assert headers["X-HG-Token"] == state.token
            assert "Origin" not in headers and "X-HG-Actor" not in headers
            state.calls.append((method, path, json.loads(body) if body else None))
            if path == "/api/profiles" and method == "GET":
                assert body is None
                active = next((p for p in state.profiles if p["id"] == state.profile), {"id": state.profile})
                self.response = (200, {"ok": True, "active_profile": active, "profiles": state.profiles,
                                       "guest_active": state.guest, "profile_generation": state.generation})
            else:
                self.response = state.replies[path]
                if callable(self.response):
                    self.response = self.response(*state.calls[-1])

        def getresponse(self):
            status, body = self.response
            return SimpleNamespace(status=status, read=lambda size: json.dumps(body).encode()[:size])

        def close(self):
            pass

    monkeypatch.setattr(native, "UnixHTTPConnection", Connection)
    state.client = NativeIntent()
    state.client._store = TokenStore("ready", lambda _: {"token": state.token, "uds": state.uds})
    return state


def writes(api):
    return [call for call in api.calls if call[0] == "POST"]


def test_genuine_device_event_required():
    gdk = SimpleNamespace(EventType=SimpleNamespace(BUTTON_RELEASE=1, TOUCH_END=2, KEY_PRESS=3),
                          KEY_Return=13, KEY_KP_Enter=41, KEY_space=32)
    event = SimpleNamespace(type=3, send_event=False, get_device=lambda: object(), get_button=lambda: (True, 1),
                            get_keyval=lambda: (True, 13))
    assert activation(None, gdk) is None
    assert activation(event, gdk) == "keyboard"
    event.get_keyval = lambda: (True, 55)
    assert activation(event, gdk) is None
    event.type = 1
    assert activation(event, gdk) == "pointer"
    event.get_button = lambda: (True, 2)
    assert activation(event, gdk) is None
    event.type = 2
    event.send_event = True
    assert activation(event, gdk) is None
    event.send_event = False
    event.get_device = lambda: None
    assert activation(event, gdk) is None


def test_renderer_and_gate_dispatch_cannot_submit_or_poll(api):
    doc = DocumentSession(COMMITTED_URI)
    cap = doc.mint(COMMITTED_URI)
    offer = {"v": 1, "cap": cap, "text": "make a rose"}
    assert parse_prefill(offer, doc, COMMITTED_URI) == offer["text"]
    for bad in (dict(offer, v=True), dict(offer, input_modality="keyboard"), dict(offer, path=PLAN),
                dict(offer, text=["unsafe"]), dict(offer, text="a\u202eb"), dict(offer, text="a" * 4097),
                dict(offer, cap="stale")):
        with pytest.raises((ProtocolError, IntentError)):
            parse_prefill(bad, doc, COMMITTED_URI)
    with pytest.raises(ProtocolError):
        parse_prefill(offer, doc, COMMITTED_URI + "#other")
    for method, path in (("POST", PLAN), ("POST", CONFIRM), ("GET", JOB), ("GET", JOB + "/output"),
                         ("POST", "/api/voice/utterance"), ("GET", "/api/circles"), ("POST", "/api/circles"),
                         ("POST", "/api/profiles"), ("POST", "/api/profiles/switch"),
                         ("POST", "/api/system/clear-stop")):
        msg = {"v": 1, "id": "x", "cap": cap, "method": method, "path": path, "body": None}
        result = dispatch_coord(doc, msg, lambda *_: pytest.fail("renderer crossed the native boundary"),
                                uri=COMMITTED_URI, top_frame=True)
        assert result["ok"] is False
    doc.revoke()
    with pytest.raises(ProtocolError):
        parse_prefill(offer, doc, COMMITTED_URI)
    assert not api.calls


def test_review_pinned_to_displayed_digest_and_one_use(api):
    c = api.client
    r = c.plan("summarize note: café")
    assert "Summarize café notes" in r.message
    assert writes(api) == [("POST", PLAN, {"text": "summarize note: café", "data_class": "P0"})]
    with pytest.raises(IntentError):
        c.confirm(r.review, "voice")
    with pytest.raises(IntentError):
        c.confirm(native.Review("prop-1", r.review.digest, r.review.steps), "pointer")
    assert c.confirm(r.review, "keyboard").pending_id == "genie-1"
    assert writes(api)[1] == ("POST", CONFIRM, {"input_modality": "keyboard", "proposal_id": "prop-1",
                                               "plan_sha256": r.review.digest})
    with pytest.raises(IntentError):
        c.confirm(r.review, "pointer")
    out = c.refresh_job()
    assert out.state == "done" and "summary.txt" in out.message
    with pytest.raises(IntentError):
        c.refresh_job()
    assert len(writes(api)) == 2


@pytest.mark.parametrize("event", ["slow", "twice", "switched", "stopped"])
def test_retry_only_a_slow_status_get_with_current_identity(api, event):
    c = api.client
    c.confirm(c.plan("summarize a note").review, "keyboard")
    api.replies["/api/health"] = (200, {"native_stop": {
        "hardware": False, "latched": event == "stopped", "profile_generation": api.generation,
        "stop_generation": 1, "control_generation": 1}})

    def slow(*_):
        if event == "switched":
            api.generation += 1
        if event != "twice":
            api.replies[JOB] = 200, job("done")
        raise TimeoutError()

    api.replies[JOB] = slow
    if event == "slow":
        assert c.refresh_job().state == "done"
    else:
        with pytest.raises(TimeoutError if event == "twice" else native.SessionChanged):
            c.refresh_job()
    assert [item[1] for item in writes(api)] == [PLAN, CONFIRM]
    assert sum(item[:2] == ("GET", JOB) for item in api.calls) == (2 if event in ("slow", "twice") else 1)


@pytest.mark.parametrize("which", [1, 2])
def test_status_retry_includes_only_its_profile_reads(api, monkeypatch, which):
    c = api.client
    c.confirm(c.plan("summarize a note").review, "keyboard")
    api.replies["/api/health"] = (200, {"native_stop": {
        "hardware": False, "latched": False, "profile_generation": api.generation,
        "stop_generation": 1, "control_generation": 1}})
    times = 0
    original = c.check

    def slow_profile():
        nonlocal times
        times += 1
        if times == which:
            raise TimeoutError()
        return original()

    monkeypatch.setattr(c, "check", slow_profile)
    assert c.refresh_job().state == "done"
    assert [item[1] for item in writes(api)] == [PLAN, CONFIRM]
    assert sum(item[:2] == ("GET", JOB) for item in api.calls) == which


def test_read_aloud_passage_is_data_and_still_needs_real_approval(api):
    c = api.client
    text = "Make a blue rose, then share it."
    assert c.read_aloud(text).review is None and not writes(api)
    c.speech_output = {"ready": True, "engine": "espeak-ng"}
    assert c.read_aloud("<script>").review is None and not writes(api)
    api.replies["/api/comp/intent/compose"] = 200, planned()
    result = c.read_aloud(text)
    assert result.review and writes(api) == [("POST", "/api/comp/intent/compose",
        {"data_class": "P0", "text": "HIVE-334", "arguments": {"text": text, "language": "en-us", "wpm": 150}})]
    with pytest.raises(native.IntentError):
        c.confirm(result.review, "voice")
    assert len(writes(api)) == 1
    assert c.confirm(result.review, "pointer").pending_id == "genie-1"


def test_changed_selection_retires_its_approval(api):
    c = api.client
    api.replies["/api/comp/intent/compose"] = 200, planned()
    reviews = []

    def stale(client):
        reviews.append(client._review)
        raise native.SessionChanged("File selection changed.")

    with pytest.raises(native.SessionChanged):
        c.plan("summarize a note", SimpleNamespace(contents=lambda _: [], check=stale))
    assert c._review is None and reviews[0] is not None
    with pytest.raises(IntentError):
        c.confirm(reviews[0], "keyboard")
    assert len(writes(api)) == 1


@pytest.mark.parametrize("change", ["token", "profile", "guest", "uds", "closed", "generation"])
def test_identity_change_or_close_cannot_transfer_approval(api, change):
    review = api.client.plan("a note").review
    if change == "closed":
        api.client.close()
    elif change == "generation":
        api.generation += 2
    else:
        setattr(api, change, True if change == "guest" else "other")
    with pytest.raises(IntentError):
        api.client.confirm(review, "pointer")
    assert len(writes(api)) == 1


@pytest.mark.parametrize("status", [401, 403, 423, 500])
def test_no_write_retry_after_guest_stop_or_server_error(api, status):
    review = api.client.plan("a note").review
    api.replies[CONFIRM] = status, {"detail": "should not leak"}
    with pytest.raises(IntentError) as e:
        api.client.confirm(review, "pointer")
    assert "should not leak" not in str(e.value)
    with pytest.raises(IntentError):
        api.client.confirm(review, "pointer")
    assert len(writes(api)) == 2


@pytest.mark.parametrize("mutate", [
    lambda p: p.update(data_class="P1"),
    lambda p: p.update(plan_sha256="0" * 64),
    lambda p: p.update(steps=["different"]),
    lambda p: p["graph"].update(other=True),
    lambda p: p["t2_proposal"]["proposal"].update(source="tool:other"),
    lambda p: p["t2_proposal"]["proposal"]["payload"].update(profile_id="guest"),
    lambda p: p["t2_proposal"]["proposal"]["payload"].update(approval_channel="voice"),
])
def test_bad_readback_refused(api, mutate):
    mutate(api.replies[PLAN][1])
    with pytest.raises(IntentError):
        api.client.plan("a note")
    assert len(writes(api)) == 1


def test_decline_or_batched_response_has_no_approve_button(api):
    api.replies[PLAN][1]["t2_proposal"]["decision"] = "batched"
    assert api.client.plan("a note").review is None
    api.replies[PLAN] = (200, {"status": "declined", "why_line": "No local engine"})
    assert api.client.plan("a note") == native.Outcome("No local engine")


@pytest.mark.parametrize("response", [{"ok": True, "proposal": {}}, job("done", "../output"), job("ambiguous"),
                                      {"ok": True, "task": {"id": "t", "state": "done", "run": {"state": "failed"}}}])
def test_approval_without_a_consistent_task_is_not_completion(api, response):
    review = api.client.plan("a note").review
    api.replies[CONFIRM] = (200, response)
    with pytest.raises(IntentError):
        api.client.confirm(review, "keyboard")


def test_job_refresh_refuses_mismatched_task(api):
    review = api.client.plan("a note").review
    api.client.confirm(review, "pointer")
    api.replies[JOB] = 200, job("done", "another")
    with pytest.raises(IntentError):
        api.client.refresh_job()


@pytest.mark.parametrize("state", ["failed", "cancelled"])
def test_unfinished_job_displays_true_result_instead_of_unknown(api, state):
    review = api.client.plan("a note").review
    row = job(state)
    row["ok"] = False
    row["task"]["run"]["error"] = "Aborted."
    api.replies[CONFIRM] = (200, row)
    result = api.client.confirm(review, "pointer")
    assert result.state == state and result.pending_id is None
    if state == "failed":
        assert "Aborted." in result.message
        row["message"] = "Aborted."   # the same words twice are shown once
        assert api.client.confirm(api.client.plan("a note").review, "pointer").message.count("Aborted.") == 1


def test_guided_recording_loses_permission_when_the_pack_disappears(api, monkeypatch):
    status = {"ready": True, "generation": "3.1.0", "engine": "debian-pocketsphinx-en-us",
              "creator_guide": True}
    api.replies["/api/health"] = 200, {"speech_input": status}

    def revoke(finished, closed, allowed):
        assert allowed()
        status["creator_guide"] = False
        assert not allowed()
        raise native.CaptureError("Capture no longer available.")

    monkeypatch.setattr(native, "record", revoke)
    assert api.client.dictate(threading.Event(), guided=True) == (None, "Capture no longer available.")
    assert not writes(api)


def test_alternative_shows_raw_words_and_never_plans(api, monkeypatch):
    engine = "debian-pocketsphinx-en-us"
    status = dict(ready=True, generation="3.1.0", engine=engine, creator_guide=True)
    api.replies["/api/health"] = 200, {"speech_input": status}
    monkeypatch.setattr(native, "record", lambda *_: bytes(4096))
    response = dict(ok=True, offline=True, persisted_audio=False, engine=engine,
                    text="create a game with a violent rose with a belt",
                    suggested_text="create a game with a violet rose with eight petals", review_before_plan=True)
    api.replies["/api/voice/utterance"] = 200, response
    text, note, choice = api.client.dictate(threading.Event())
    assert text == response["text"] and choice == response["suggested_text"] and choice in note
    from unittest.mock import MagicMock
    from kiosk_intent_ui import IntentDialog
    window = MagicMock(spec=IntentDialog)
    window._show.side_effect = lambda message: IntentDialog._show(window, message)
    window._version = window._selection = window._review = None
    window._can_guide = True
    window._stopped = window._poll_job = False
    window._speak, window._guided, window._recall = MagicMock(), MagicMock(), MagicMock()
    window.entry, window.readback, window._alternative = MagicMock(), MagicMock(), MagicMock()
    IntentDialog._dictated(window, (text, note, choice))
    window.entry.set_text.assert_called_once_with(text)
    window._alternative.show.assert_called_once()
    IntentDialog._use_alternative(window, "pointer")
    window.entry.set_text.assert_called_with(choice)
    assert window._suggested is None and window._review is None
    IntentDialog._dictated(window, (text, note, choice))
    window._show("Session changed")
    IntentDialog._use_alternative(window, "keyboard")
    window.entry.set_text.assert_called_with(text)
    status["creator_guide"] = False
    assert api.client.dictate(threading.Event())[0] == response["text"]
    assert all(path == "/api/voice/utterance" for _, path, _ in writes(api))


def test_guided_draft_requires_verified_guide_and_separate_review(api, monkeypatch):
    status = {"ready": True, "generation": "3.1.0", "engine": "debian-pocketsphinx-en-us"}
    api.replies["/api/health"] = 200, {"speech_input": status}
    captured = []

    def capture(finished, closed, allowed):
        assert allowed() and not closed.is_set()
        captured.append(finished)
        return b"\x00\x01" * 2048

    monkeypatch.setattr(native, "record", capture)
    assert api.client.dictate(threading.Event(), guided=True)[0] is None
    assert not captured and not writes(api)
    status["creator_guide"] = True
    response = {"ok": True, "persisted_audio": False, "offline": True, "guide": "creator",
                "engine": status["engine"], "text": "make a game with a blue rose"}
    api.replies["/api/voice/utterance"] = 200, response
    old_review = api.client.plan("a note").review
    finished = threading.Event()
    text, message = api.client.dictate(finished, guided=True)
    assert captured == [finished] and text == response["text"] and "Guided guess" in message
    assert writes(api)[-1] == ("POST", "/api/voice/utterance", {
        "mode": "draft", "generation": "3.1.0", "guide": "creator", "sample_rate": 16000,
        "audio_b64": base64.b64encode(b"\x00\x01" * 2048).decode(),
    })
    with pytest.raises(IntentError):
        api.client.confirm(old_review, "keyboard")
    for change in [{"engine": "other"}, {"guide": None}, {"offline": False}, {"persisted_audio": True}]:
        api.replies["/api/voice/utterance"] = 200, {**response, **change}
        assert api.client.dictate(threading.Event(), guided=True)[0] is None
    assert all(write[1] == "/api/voice/utterance" for write in writes(api)[1:])


def test_dictation_is_only_an_editable_draft(api, monkeypatch):
    api.replies["/api/health"] = 200, {"speech_input": {"ready": True, "generation": "3.1"}}
    api.replies["/api/voice/utterance"] = 200, {"ok": True, "persisted_audio": False, "offline": True,
                                               "text": "approve the plan"}
    old_review = api.client.plan("a note").review
    stop = threading.Event()

    def capture(finished, closed, allowed):
        assert finished is stop and not closed.is_set() and allowed()
        return b"\x00\x01" * 2048

    monkeypatch.setattr(native, "record", capture)
    assert api.client.dictate(stop)[0] == "approve the plan"
    assert writes(api)[1] == ("POST", "/api/voice/utterance",
                              {"mode": "draft", "generation": "3.1", "sample_rate": 16000,
                               "audio_b64": base64.b64encode(b"\x00\x01" * 2048).decode()})
    with pytest.raises(IntentError):
        api.client.confirm(old_review, "keyboard")
    assert len(writes(api)) == 2


@pytest.mark.parametrize("disabled", [None, {"ready": False}, {"ready": True}, {"ready": 1, "generation": "1.1"}])
def test_missing_speech_pack_or_permission_never_opens_microphone(api, monkeypatch, disabled):
    api.replies["/api/health"] = 200, {"speech_input": disabled}
    monkeypatch.setattr(native, "record", lambda *_: pytest.fail("opened a device"))
    assert api.client.dictate(threading.Event())[0] is None
    assert not writes(api)


@pytest.mark.parametrize("after", ["guest", "generation", "closed", "stop"])
def test_mic_discards_after_a_privacy_change(api, monkeypatch, after):
    api.replies["/api/health"] = 200, {"speech_input": {"ready": True, "generation": "1.0"}}

    def capture(finished, closed, allowed):
        if after == "closed":
            closed.set()
        elif after == "generation":
            api.generation += 1
        elif after == "guest":
            api.guest = True
        elif after == "stop":
            api.replies["/api/health"][1]["speech_input"]["ready"] = False
        if not allowed():
            raise native.CaptureError("cancelled")
        pytest.fail("recording survived a privacy change")

    monkeypatch.setattr(native, "record", capture)
    try:
        assert api.client.dictate(threading.Event())[0] is None
    except native.SessionChanged:
        pass
    assert not writes(api)


def test_bounded_pipewire_transport_only_reads_memory(monkeypatch):
    import kiosk_microphone as mic

    state = SimpleNamespace(terminated=False, waited=False, opened=False)
    flags = {}

    def child(command, **kwargs):
        assert command == ("/usr/bin/pw-record", "--channels=1", "--rate=16000", "--format=s16", "-")
        state.opened = True
        flags.update(kwargs)
        return SimpleNamespace(stdout=io.BytesIO(bytes(mic.MAX_BYTES * 2)), poll=lambda: None,
                               terminate=lambda: setattr(state, "terminated", True),
                               wait=lambda timeout: setattr(state, "waited", True))

    class SelectRead:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def register(self, stream, event):
            assert event == mic.selectors.EVENT_READ

        def select(self, timeout):
            return True

    monkeypatch.setattr(mic.subprocess, "Popen", child)
    monkeypatch.setattr(mic.selectors, "DefaultSelector", SelectRead)
    monkeypatch.setattr(mic.os.path, "lexists", lambda _: False)
    with pytest.raises(mic.CaptureError):
        mic.record(threading.Event(), threading.Event(), lambda: False)
    assert not state.opened
    data = mic.record(threading.Event(), threading.Event(), lambda: True)
    assert len(data) == mic.MAX_BYTES and state.terminated and state.waited
    assert len(mic.record(threading.Event(), threading.Event(), lambda: True, seconds=4)) == 128000
    with pytest.raises(mic.CaptureError):
        mic.record(threading.Event(), threading.Event(), lambda: True, seconds=16)
    assert flags["shell"] is False and flags["stdin"] == flags["stderr"] == mic.subprocess.DEVNULL
    assert flags["stdout"] == mic.subprocess.PIPE and flags["close_fds"] is True


def test_runtime_catalog_keeps_all_620_operational_rows():
    import payload_packager as pp

    source = (HERE.parents[1] / pp.CATALOG).read_bytes()
    assert pp.CATALOG in pp.REPO_FILES
    rows = list(csv.DictReader(io.StringIO(source.decode("utf-8-sig"))))
    projected = list(csv.DictReader(io.StringIO(pp.runtime_catalog(source).decode("utf-8"))))
    assert len(projected) == len(rows) == 620
    assert all({col: before[col] for col in pp.CATALOG_COLUMNS} == after for before, after in zip(rows, projected))
    assert all({"id", "input", "output", "minimum_proof", "family", "capability", "level"} <= set(r)
               for r in projected)
    with pytest.raises(ValueError):
        pp.runtime_catalog(source.replace(b"HIVE-001", b"HIVE-002", 1))
    assert pp.SUPPLEMENT in pp.REPO_FILES
    extra = (HERE.parents[1] / pp.SUPPLEMENT).read_bytes()
    projected = list(csv.DictReader(io.StringIO(
        pp.runtime_catalog(extra, pp.CATALOG_IDS[pp.SUPPLEMENT]).decode("utf-8"))))
    from scaffold.capabilities.operations import OPERATIONS
    assert len(projected) == 100
    assert all(row["review_flag"].startswith("NOT READY: ") == (row["id"] not in OPERATIONS) for row in projected)


def test_payload_includes_tracked_runtime_modules_and_excludes_tests(monkeypatch):
    import payload_packager as pp

    modules = ["creative/mesh.py", "capabilities/registry.py", "voice/local_speech.py"]
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tree:
        for rel in modules + ["creative/test_mesh.py", "capabilities/tests/fixture.py", "interface/genesis/art.glb"]:
            tree.addfile(tarfile.TarInfo("scaffold/" + rel))

    def head(root, *args):
        assert "HEAD" in args and ":(exclude,literal)scaffold/interface/genesis" in args
        return archive.getvalue()

    monkeypatch.setattr(pp, "git", head)
    kept = dict(pp.git_tree(HERE.parents[1], "scaffold", "", drop=("interface/genesis/", "launcher/")))
    assert sorted(kept) == sorted(modules)


def test_live_handler_opens_draft_once_and_revokes_on_recovery(rig, monkeypatch):
    opened = []
    dismiss = []

    class Dialog:
        def __init__(self, _gtk, _glib, _owner, text, current, closed):
            self.dialog = SimpleNamespace(destroy=closed)
            opened.append((text, current))
            dismiss.append(closed)

    monkeypatch.setattr(rig.mod, "IntentDialog", Dialog)
    view = rig.view
    view.load_uri(COMMITTED_URI)
    view.full_load()
    handler, = view.manager.signals["script-message-received::" + INTENT_HANDLER]

    def offer(cap):
        msg = json.dumps({"v": 1, "cap": cap, "text": "animate a rose"})
        handler(view.manager, SimpleNamespace(to_json=lambda _: msg))

    rig.win.fullscreen_changes.clear()
    offer("stale")
    assert not opened and not rig.win.fullscreen_changes
    old = rig.session.capability
    offer(old)
    offer(old)
    assert len(opened) == 1 and opened[0][0] == "animate a rose" and opened[0][1]()
    assert not rig.coord.calls and rig.win.fullscreen_changes == [False]
    view.emit("web-process-terminated", _Enum("crashed"))
    assert not opened[0][1]() and rig.win.fullscreen_changes == [False, True]
    view.full_load()
    offer(old)
    assert len(opened) == 1
    offer(rig.session.capability)
    assert len(opened) == 2 and not rig.coord.calls
    assert rig.win.fullscreen_changes == [False, True, False]
    assert view.focus_count == 0
    dismiss[-1]()
    assert view.focus_count == 1 and rig.win.fullscreen_changes[-1] is True
    offer(rig.session.capability)
    dismiss[-1](True)
    assert view.focus_count == 1  # the old document is being discarded


def test_dialog_init_error_restores_fullscreen(rig, monkeypatch):
    def failed(*args):
        raise RuntimeError("dialog unavailable")

    monkeypatch.setattr(rig.mod, "IntentDialog", failed)
    view = rig.view
    view.load_uri(COMMITTED_URI)
    view.full_load()
    rig.win.fullscreen_changes.clear()
    handler, = view.manager.signals["script-message-received::" + INTENT_HANDLER]
    msg = json.dumps({"v": 1, "cap": rig.session.capability, "text": "draw a flower"})
    handler(view.manager, SimpleNamespace(to_json=lambda _: msg))
    assert rig.win.fullscreen_changes == [False, True] and not rig.coord.calls


def test_code_answer_is_plain_local_and_profile_checked(monkeypatch):
    import kiosk_files
    raw = b"Code map   /   2 symbols\nCalled by   checkout <test>\n"
    tid = "genie-" + "a"*32
    task = {"kind": "intent", "profile_id": "owner", "id": tid, "state": "done",
            "plan_sha256": "a"*64, "summary": {"engine": "code_memory"},
            "outputs": [{"id": "result", "bytes": len(raw), "name": "code-map.txt",
                         "sha256": hashlib.sha256(raw).hexdigest(), "type": "text/plain"}]}
    result = native.Outcome("Ready", state="done", task_id=tid)
    calls = []
    intent = SimpleNamespace(_profile="owner", check=lambda: calls.append("check"))
    monkeypatch.setattr(kiosk_files, "_download", lambda i,r: calls.append(r.task) or raw)
    assert "Called by   checkout <test>" in NativeIntent._code_answer(intent, result, task).message
    assert calls == ["check", tid, "check"]
    calls.clear()
    assert NativeIntent._code_answer(intent, result, dict(task, summary={})) is result
    assert NativeIntent._code_answer(intent, result, dict(task, profile_id="other")) is result
    assert tid not in calls
    def switched():
        raise native.SessionChanged("switched")
    intent.check = switched
    with pytest.raises(native.SessionChanged):
        NativeIntent._code_answer(intent, result, task)


def test_close_disconnects_dictation_and_busy_is_distinct(api):
    client = api.client
    client._token = api.token
    api.replies[native._SPEECH] = (503, {"detail": "The local speech recognizer is busy. Try again shortly."})
    with pytest.raises(native.CaptureError, match="busy"):
        client._exchange(native._SPEECH, {"mode":"draft"})
    assert client._speech_socket is None
    def closing(*args):
        client.close()
        assert api.shutdown == native.socket.SHUT_RDWR
        return 409, {}
    api.replies[native._SPEECH] = closing
    with pytest.raises(native.SessionChanged):
        client._exchange(native._SPEECH, {"mode":"draft"})
    assert client._speech_socket is None

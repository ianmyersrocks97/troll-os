"""One typed draft per workstation engine. No service call or live GPU admission."""
from __future__ import annotations

import base64
import io
import os

from PIL import Image
import pytest

from scaffold.coordinator import engine_intent
from scaffold.coordinator.operation_intent import resolve_request
from scaffold.creative.design import ActionError
from scaffold.gateway import creator
from scaffold.voice import local_speech


SPOKEN = {
    "sdxl-base-1.0": "Use S D X L to draw a glass lighthouse",
    "juggernaut-xl": "Use Juggernaut X L to draw mountains",
    "ltx-2.5-22b-dev-int8": "Use L T X to make a video of a waterfall",
    "ace-step-1.5-turbo": "Use Ace Step to compose an original bright instrumental",
    "triposr": "Use Tripo S R on this photo",
    "voicebox-kokoro-82m": "Use Voice Box to read aloud The sky is blue",
    "tesseract-5.4-eng": "Use Tesseract on this image",
    "qwen3.5-4b": "Ask Qwen three point five what is in this image",
    "gemma-4-e4b-it-qat": "Ask Gemma four E four B to describe this photo",
    "gemma-4-26b-a4b-it-qat": "Ask Gemma four twenty six B what colors are here",
    "qwen3-reranker-0.6b": "Reranker question yellow fruit first passage a banana next passage an apple",
}


def _image():
    source = io.BytesIO()
    Image.new("RGB", (32, 24), "blue").save(source, "PNG")
    return {"input_files": [{"name": "photo.png", "b64": base64.b64encode(source.getvalue()).decode()}]}


@pytest.mark.parametrize("engine,phrase", [
    *SPOKEN.items(),
    ("triposr", "Turn this photo into a three dimensional model"),
    ("triposr", "Convert the photo to a three-dimensional mesh"),
    ("sdxl-base-1.0", "Use stable diffusion X L to draw water lilies"),
    ("qwen3.5-4b", "Ask Qwen 3.5 4 B what colors are here"),
    ("gemma-4-e4b-it-qat", "Ask Gemma 4 E 4 B to describe this picture"),
    ("gemma-4-26b-a4b-it-qat", "Ask Gemma 4 26 B what shape is the cup"),
    ("qwen3-reranker-0.6b", "Use the re ranker query fruit first passage apple next passage pear next passage cloud"),
])
def test_plain_engine_request(engine, phrase, monkeypatch):
    def not_called(*args, **kwargs):
        pytest.fail("A draft must not invoke any model.")

    monkeypatch.setattr(creator, "invoke", not_called)
    kind = creator.ENGINES[engine][0]
    body = _image() if kind in ("ocr", "vision", "mesh") else {}
    if os.name != "nt" and kind != "ocr":
        with pytest.raises(ActionError) as unavailable:
            resolve_request(phrase, body)
        assert creator.ERRORS["host"] in str(unavailable.value)
        return
    result = resolve_request(phrase, body)
    assert result["action"] == "engine" and result["params"]["engine"] == engine
    settings = result["params"]["settings"]
    if engine == "voicebox-kokoro-82m":
        assert settings["text"] == "The sky is blue"
    if kind == "rerank":
        if "yellow" in phrase:
            assert settings == {"query": "yellow fruit", "documents": ["a banana", "an apple"]}
        else:
            assert settings == {"query": "fruit", "documents": ["apple", "pear", "cloud"]}


@pytest.mark.parametrize("phrase", [
    "Reranker question fruit first passage apple",
    "Reranker question fruit next passage cloud first passage pear",
    "Reranker question first passage apple next passage cloud",
    "Reranker question fruit first passage next passage cloud",
    "Reranker question fruit first passage apple next passage",
    "Reranker question fruit first passage apple first passage pear next passage cloud",
    "Reranker question fruit first passage apple next passage pear | cloud",
    "Reranker question fruit first passage apple" + " next passage orange" * 16,
    "Ask Gemma four E four B what is on this screenshot",
    "Use Tripo S R on the photo then send it",
    "Use L T X with S D X L to make a movie",
    "Use Voice Box to read aloud hello and then delete it",
])
def test_incomplete_or_unsafe_spoken_input(phrase):
    with pytest.raises(ActionError):
        resolve_request(phrase, _image() if "photo" in phrase or "screenshot" in phrase else {})


def test_untouched_quoted_titles_and_extrusion():
    assert engine_intent.prepare('Explain "use S D X L" to me', {}) is None
    assert engine_intent.prepare("Do not turn this photo into a three dimensional model", _image()) is None
    assert engine_intent.prepare("Make a three dimensional extrusion 30mm wide and 5mm deep", _image()) is None


def test_draft_hints_only_apply_to_windows_requests(monkeypatch):
    calls = []

    def offline(command, data, *, timeout):
        assert timeout == 40 and data.startswith(b"RIFF")
        calls.append(command)
        if "-RequestDraft" in command:
            return b'{"text":"  a short phrase  ","review":false}'
        return b"  a short phrase  "

    monkeypatch.setattr(local_speech, "_probe", lambda: (local_speech._WIN, None))
    monkeypatch.setattr(local_speech, "_run", offline)
    for extra in ({}, {"request_draft": True}, {}):
        result = local_speech.transcribe_bytes(bytes(3200), **extra)
        assert result["text"] == "a short phrase" and result["persisted_audio"] is False
    normal = local_speech._windows()
    assert calls == [normal, normal + ["-RequestDraft"], normal]
    with pytest.raises(local_speech.SpeechUnavailable):
        local_speech.transcribe_bytes(bytes(3200), guided=True)
    assert len(calls) == 3


@pytest.mark.skipif(os.name != "nt", reason="Local image engines are workstation-only.")
def test_article_is_part_of_the_spoken_scene():
    plan = resolve_request("Use SDXL the mist over the harbor", {})
    assert plan["params"]["settings"]["prompt"] == "the mist over the harbor"


def test_only_editable_requests_enable_hints(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from scaffold.coordinator.server import create_app
    from scaffold.voice.wakeword import EnergySpectralVAD

    calls = []

    def offline(command, data, *, timeout):
        calls.append(command)
        return b"what was I doing" if "-RequestDraft" not in command else b'{"text":"Use S D X L to draw a tulip","review":true}'

    monkeypatch.setattr(local_speech, "_probe", lambda: (local_speech._WIN, None))
    monkeypatch.setattr(local_speech, "_run", offline)
    monkeypatch.setattr(EnergySpectralVAD, "contains_speech", lambda *args: True)
    monkeypatch.setattr(EnergySpectralVAD, "segments", lambda self, pcm: [(0, len(pcm))])
    app = create_app(tmp_path / "state", token="draft-test", boot_token="boot-test", use_dbos=False)
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-HG-Token": "draft-test"}) as client:
        route = "/api/voice/utterance"
        audio = {"audio_b64": base64.b64encode(bytes(16000)).decode(), "sample_rate": 16000}
        generation = client.get("/api/health").json()["speech_input"]["generation"]
        before = client.get("/api/tasks").json()
        draft = client.post(route, json={**audio, "mode": "draft", "generation": generation})
        assert draft.status_code == 200 and "no-store" in draft.headers["cache-control"]
        assert draft.json()["text"] == "Use S D X L to draw a tulip"
        assert draft.json()["persisted_audio"] is False and draft.json()["review_before_plan"] is True
        assert not {"approval", "task_id", "command"} & draft.json().keys()
        assert client.get("/api/tasks").json() == before
        assert client.post(route, json={**audio, "mode": "draft", "approve": True}).status_code == 400
        assert client.post(route, json=audio).status_code == 200
        normal = local_speech._windows()
        assert calls == [normal + ["-RequestDraft"], normal]
    assert not list(tmp_path.rglob("*.wav"))


@pytest.mark.parametrize("bad", [b"", b"plain", b"null", b"[]", b'{"text":"ok"}',
                                 b'{"text":23,"review":false}', b'{"text":"go","review":1}',
                                 b'{"text":"go","review":false,"approve":true}'])
def test_reject_malformed_draft_result(monkeypatch, bad):
    monkeypatch.setattr(local_speech, "_probe", lambda: (local_speech._WIN, None))
    monkeypatch.setattr(local_speech, "_run", lambda *args, **kwargs: bad)
    with pytest.raises(local_speech.SpeechUnavailable):
        local_speech.transcribe_bytes(bytes(3200), request_draft=True)


@pytest.mark.skipif(os.name != "nt", reason="Windows Speech uses Windows PowerShell")
def test_alternate_quantities_require_review_even_when_best_reading_drops_all_numbers():
    from pathlib import Path
    import subprocess

    # Exercise the recognizer's comparison code without opening a microphone or
    # relying on SAPI to produce a particular set of alternative transcripts.
    script = Path(local_speech.__file__).with_name("windows_recognize.ps1").read_text(encoding="utf-8")
    rules = script[script.index("function Get-GenieNumbers"):script.index("$recognizer.MaxAlternates = 8")]
    probe = r"""
    $ErrorActionPreference = 'Stop'
    function Test-Readings($best, $other) {
        return Test-GenieDraftReview ([pscustomobject]@{
            Text=$best; Confidence=0.9; Alternates=@([pscustomobject]@{Text=$other})
        })
    }
    if (-not (Test-Readings 'make a rose' 'make a rose with zero petals')) { throw 'lost zero' }
    if (-not (Test-Readings 'make a video' 'make a video for ten seconds')) { throw 'lost ten' }
    if (-not (Test-Readings 'ten petals' 'petals')) { throw 'gained ten' }
    if (-not (Test-Readings 'make a poster' 'never make a poster')) { throw 'negation' }
    if (Test-Readings 'ten petals' 'a flower with ten petals') { throw 'same quantity' }
    if (Test-Readings 'a paper rose' 'a paper flower') { throw 'no quantity' }
    """
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", rules + probe],
                   check=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)

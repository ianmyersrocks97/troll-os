"""Offline checks for the private, optional creation and restart probe."""
import hashlib
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "test_overlay/usr/libexec/hexgenie/test"))
import creation_proof as proof
import payload_packager as pack
import trixie_pins as pins


def test_checks_are_confined_to_a_disposable_guest(monkeypatch):
    monkeypatch.setattr(proof.os, "geteuid", lambda: 0, raising=False)
    for phase in ("create", "reopen", "anything"):
        with pytest.raises(ValueError, match="private proof only"):
            proof.run(phase)
    assert proof.LOCK == pins.LOCAL_LOCK_SHA
    assert {k: v[:2] for k, v in proof.SAMPLES.items()} == pack._SPEECH_SAMPLES
    assert proof.ID.fullmatch("genie-" + "a" * 32)
    assert not proof.ID.fullmatch("genie-..")


def test_optional_wavs_are_pinned_and_private(tmp_path, monkeypatch):
    monkeypatch.delenv("HX_GUIDED_TEST_SAMPLES", raising=False)
    assert list(pack.speech_samples()) == []
    monkeypatch.setenv("HX_GUIDED_TEST_SAMPLES", str(tmp_path))
    monkeypatch.delenv("HX_LOCAL_TOOLS", raising=False)
    with pytest.raises(ValueError, match="private"):
        list(pack.speech_samples())
    monkeypatch.setenv("HX_LOCAL_TOOLS", pins.LOCAL_TOOLS)
    monkeypatch.delenv("HX_BUILD_SLOT", raising=False)
    with pytest.raises(ValueError, match="isolated"):
        list(pack.speech_samples())
    monkeypatch.setattr(pack, "check_build_slot", lambda: None)
    monkeypatch.setattr(pack, "host_path", lambda _: tmp_path / "other")
    with pytest.raises(ValueError, match="D:"):
        list(pack.speech_samples())
    monkeypatch.setattr(pack, "host_path", lambda _: tmp_path)
    blob = b"synthetic test only"
    monkeypatch.setattr(pack, "_SPEECH_SAMPLES", {"example.wav": (len(blob), hashlib.sha256(blob).hexdigest())})
    with pytest.raises(ValueError, match="invalid"):
        list(pack.speech_samples())
    wav = tmp_path / "example.wav"
    wav.write_bytes(b"x" * len(blob))
    with pytest.raises(ValueError, match="digest"):
        list(pack.speech_samples())
    wav.write_bytes(blob)
    assert list(pack.speech_samples()) == [("usr/libexec/hexgenie/test/example.wav", blob)]


def test_speech_test_checks_the_whole_draft_and_refuses_commands(tmp_path, monkeypatch):
    data = b"synthetic"
    digest = hashlib.sha256(data).hexdigest()
    expected = "make a blue rose"
    (tmp_path / "ok.wav").write_bytes(data)
    (tmp_path / "other.wav").write_bytes(data)
    monkeypatch.setattr(proof, "ROOT", tmp_path)
    monkeypatch.setattr(proof, "SAMPLES", {"ok.wav": (len(data), digest, expected),
                                          "other.wav": (len(data), digest, None)})
    speech = {"ready": True, "engine": "debian-pocketsphinx-en-us", "creator_guide": True, "generation": "3.1.0"}
    reply = {"guide": "creator", "engine": speech["engine"], "persisted_audio": False,
             "offline": True, "text": expected}
    calls = []

    class Client:
        def call(self, method, url, body=None):
            if method == "GET":
                assert url == "/api/health"
                return 200, {"speech_input": speech}
            assert url == "/api/voice/utterance" and body["mode"] == "draft" and body["guide"] == "creator"
            calls.append(method)
            if len(calls) > 1:
                return 400, {"detail": "I couldn't match a guided request."}
            return 200, reply

    k = SimpleNamespace(Coord=Client)
    assert proof.speech_check(k, speech) == {"ok.wav": "exact editable draft", "other.wav": "refused"}
    for field, wrong in (("text", expected + " now"), ("command", "run"), ("persisted_audio", True)):
        calls.clear()
        with monkeypatch.context() as change:
            change.setitem(reply, field, wrong)
            with pytest.raises(ValueError, match="draft"):
                proof.speech_check(k, speech)
    (tmp_path / "ok.wav").write_bytes(b"x" * len(data))
    with pytest.raises(ValueError, match="sample"):
        proof.speech_check(k, speech)


@pytest.mark.parametrize("label", proof.CASES)
def test_corrupt_output_is_not_a_completed_creation(label):
    with pytest.raises((ValueError, OSError, EOFError, IndexError, proof.wave.Error, proof.zipfile.BadZipFile)):
        proof.check_bytes(label, b"not a valid result")


def test_digest_check_precedes_the_format_check(monkeypatch):
    task_id = "genie-" + "e" * 32
    info = {"name": proof.CASES["draw"][1], "bytes": 1, "sha256": "0" * 64}

    class Client:
        def call(self, method, url, binary=False):
            assert method == "GET"
            if binary:
                return 200, b"x"
            return 200, {"task": {"id": task_id, "state": "done", "outputs": [info]}}

    monkeypatch.setattr(proof, "check_bytes", lambda *args: pytest.fail("Unverified bytes."))
    with pytest.raises(ValueError, match="checksum"):
        proof.verify(SimpleNamespace(Coord=Client), "draw", task_id)

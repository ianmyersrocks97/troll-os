"""Routing boundaries for HIVE-408. Device recognition is checked in the private image."""
from types import SimpleNamespace

import pytest

from scaffold.capabilities import inference, media_audio
from scaffold.capabilities.core import Blocked
from scaffold.voice import local_speech, tts


@pytest.mark.parametrize("platform,engine,guided", [
    ("linux", "espeak-ng", True), ("win32", "sapi5", False),
])
def test_stock_rose_demo_uses_platform_voice_and_verifies_words(tmp_path, monkeypatch, platform, engine, guided):
    monkeypatch.setattr(media_audio, "sys", SimpleNamespace(platform=platform))
    pcm = bytes(32000)

    def synthesize(self, text, *, cancelled):
        assert text == inference._ASR and not cancelled()
        self.last_engine = engine
        return pcm

    def transcribe(data, *, cancelled, guided=False):
        assert data is pcm and not cancelled()
        return {"text": inference._ASR, "offline": True, "persisted_audio": False, "guided": guided}

    monkeypatch.setattr(tts.LocalOfflineTTS, "synthesize_pcm", synthesize)
    monkeypatch.setattr(local_speech, "transcribe_bytes", transcribe)
    demo = inference._example(408, tmp_path)
    result = inference._run(408, demo, tmp_path)
    assert inference._verify(408, demo, result, tmp_path)
    assert inference.load(tmp_path, result["files"][0])["guided"] is guided
    assert not list(tmp_path.glob("*.wav"))


def test_no_tone_fallback_for_speech_example(tmp_path, monkeypatch):
    monkeypatch.setattr(tts.LocalOfflineTTS, "synthesize_pcm", lambda *a, **k: bytes(32000))
    with pytest.raises(Blocked, match="real stock voice"):
        inference._speech(inference._example(408, tmp_path), tmp_path)


def test_attachment_always_requires_consent_and_uses_open_dictation(tmp_path, monkeypatch):
    data = {"audio": "note.wav", "source": "offline_speech_fixture"}
    with pytest.raises(Blocked, match="consent"):
        inference._speech(data, tmp_path)
    wav = tts.pcm_to_wav(bytes(32000))
    (tmp_path / "note.wav").write_bytes(wav)

    def transcribe(audio, *, cancelled, guided=False):
        assert audio == wav and not guided and not cancelled()
        return {"text": "Open the photo editor."}

    monkeypatch.setattr(local_speech, "transcribe_bytes", transcribe)
    assert inference._speech({"audio": "note.wav", "consent": True}, tmp_path)["text"] == "Open the photo editor."

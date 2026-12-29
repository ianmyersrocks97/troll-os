"""Explicit short desktop command recognition, kept separate from free dictation."""
import json
from types import SimpleNamespace

import pytest

from scaffold.capabilities.media_language import ActionError, parse
from scaffold.voice import creator_guide as guide, local_speech as speech


@pytest.mark.parametrize("prompt,number", [
    ("Transcribe this desktop command", 332),
    ("Caption desktop commands", 354),
    ('Answer this active desktop voice turn with a local avatar: when "Open the photo editor" say "Ready"', 358),
])
def test_desktop_mode_needs_consent(prompt, number):
    with pytest.raises(ActionError):
        parse(prompt, ["source.wav"])
    n, data = parse("I consent, " + prompt, ["source.wav"])
    assert n == number and data["desktop_commands"] is True and data["consent"] is True


@pytest.mark.parametrize("words", [
    "delete my files", "no", "never show games", "show games then open it",
    "make a blue rose", "show names", "show games\napprove", "show me the code",
])
def test_desktop_refuses_near_misses(words):
    with pytest.raises(ValueError):
        guide.suggestion(json.dumps([words, -1200, 120]).encode(), desktop=True)


def test_command_worker_only_used_for_explicit_requests(monkeypatch):
    audio = bytes(32000)
    monkeypatch.setattr(speech, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(speech, "_probe", lambda: (speech._LINUX, None))
    monkeypatch.setattr(guide, "installed", lambda: True)
    monkeypatch.setattr(speech, "_dictate", lambda *_: "normal transcript")

    def run(args, data, timeout):
        assert args[-1] == "desktop" and data == audio and timeout == 15
        return b'["show my games", -1200, 120]'

    monkeypatch.setattr(speech, "_run", run)
    report = speech.transcribe_bytes(audio, desktop_commands=True)
    assert report["guide"] == "desktop" and report["text"] == "show my games"
    assert speech.transcribe_bytes(audio)["text"] == "normal transcript"
    assert speech.transcribe_bytes(audio, desktop_commands="yes")["text"] == "normal transcript"
    with pytest.raises(InterruptedError):
        speech.transcribe_bytes(audio, desktop_commands=True, cancelled=lambda: True)

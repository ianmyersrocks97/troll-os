"""Linux private voice boundary checks with deterministic synthetic speech samples."""
from types import SimpleNamespace

import pytest

from scaffold.gateway import creator
from scaffold.voice import kokoro_linux as voice, local_speech

ENGINE = "voicebox-kokoro-82m"


def test_fixed_voice_and_input_limits():
    assert voice.validate({"text": "Good morning."}) == "Good morning."
    for bad in ({"text": "a", "voice": "file"}, {"text": "<file>"}, {"text": "[[file]]"},
                {"text": "a"*1001}, {"text": "a", "path": "wav"}):
        with pytest.raises(ValueError):
            voice.validate(bad)
    assert voice.tokens("h\u0259l\u02c8o\u028a") == [50, 83, 54, 156, 31]
    with pytest.raises(ValueError):
        voice.tokens("?" + chr(0))


def test_private_engine_receives_only_checked_script(monkeypatch, tmp_path):
    import numpy as np
    monkeypatch.setattr(creator, "os", SimpleNamespace(name="posix"))
    monkeypatch.setattr(creator, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(voice, "installed", lambda: False)
    assert creator.blocked_reason(ENGINE)
    monkeypatch.setattr(voice, "installed", lambda: True)
    calls = []
    def run(_, fields):
        ids = fields["input_ids"]
        assert ids[0,0] == ids[0,-1] == 0 and ids.shape[1] <= 512
        assert fields["style"].shape == (1, 256)
        return [np.linspace(-.1, .1, 2400)]
    def worker(cmd, data, timeout, cancelled):
        assert cmd == ["/usr/bin/python3", "-IB", "-m", "scaffold.voice.kokoro_linux"]
        assert timeout <= 180 and not cancelled()
        calls.append(data)
        return voice.render(data.decode(), SimpleNamespace(run=run), np.zeros((510,1,256)), lambda _: "hello")
    monkeypatch.setattr(local_speech, "_run", worker)
    result = creator.invoke(ENGINE, {"text":"Hello."}, tmp_path)
    assert creator.valid("speech", result, {})
    with pytest.raises(InterruptedError):
        creator.invoke(ENGINE, {"text":"Hello."}, tmp_path, stop=lambda: True)
    assert calls == [b"Hello."]

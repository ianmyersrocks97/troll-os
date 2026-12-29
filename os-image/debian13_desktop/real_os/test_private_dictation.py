"""Small deterministic checks. Real recordings are run separately against the packaged decoder."""
from pathlib import Path
import hashlib
import json
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2])]
import build
import install_dictation
from scaffold.voice import private_dictation as pack, local_speech as speech


def test_voice_identity_and_runtime_pins():
    pins = json.loads((HERE.parents[2] / "pins.yaml").read_bytes())
    model = pins["models"]["private-whisper-small-en"]
    assert (model["size_bytes"], model["sha256"]) == pack.FILES["model.bin"]
    assert model["revision"] in model["path"]
    wheel = pins["private_dictation_linux"]
    import ast
    client = HERE.parent / "rootfs_overlay/usr/libexec/hexgenie/kiosk_intent.py"
    assert next(ast.literal_eval(n.value) for n in ast.parse(client.read_bytes()).body
                if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "_PRIVATE_ENGINE") == pack.ENGINE
    assert wheel["url"].endswith("/" + pack.WHEEL)
    assert (wheel["size_bytes"], wheel["sha256"]) == pack.WHEEL_PIN


def test_owner_only(tmp_path):
    for state in ([], ["proof"], ["owner", "proof"]):
        for name in state:
            (tmp_path / name).touch()
        with pytest.raises(ValueError, match="owner"):
            build.stage_dictation(tmp_path)
        with pytest.raises(ValueError, match="owner"):
            build.stage_chat(tmp_path)
        with pytest.raises(ValueError, match="owner"):
            build.stage_kokoro(tmp_path)
        with pytest.raises(ValueError, match="owner"):
            install_dictation.install(tmp_path / "dictation")


def test_pin_checks_file_bytes(tmp_path):
    f = tmp_path / "file"
    pin = (4, hashlib.sha256(b"good").hexdigest())
    f.write_bytes(b"good")
    pack.checked(f, pin)
    for bad in (b"evil", b"short"):
        f.write_bytes(bad)
        with pytest.raises(ValueError):
            pack.checked(f, pin)


def test_missing_or_silent_and_full_length_pcm():
    import numpy as np
    for raw in (b"", b"x", bytes(960002)):
        with pytest.raises(ValueError):
            pack.features(raw)
    assert pack.features(bytes(16000)) is None
    tone = (5000 * np.sin(np.arange(480000) * .2)).astype("<i2")
    x = pack.features(tone.tobytes())
    assert x.shape == (1, 80, 3000) and np.isfinite(x).all() and x.dtype == np.float32


def test_owner_draft_keeps_guide_separate(monkeypatch):
    monkeypatch.setattr(speech, "readiness", lambda: dict(ready=True, engine=pack.ENGINE, creator_guide=True))
    monkeypatch.setattr(speech, "_linux_installed", lambda: True)
    monkeypatch.setattr(speech, "_guided", lambda *a, **kw: ("open gesture lab", False))
    def worker(args, data, timeout):
        assert args == ["/usr/bin/python3", "-IB", "-m", "scaffold.voice.private_dictation", "--desktop-draft"]
        assert data == bytes(32000) and timeout == pack.TIMEOUT
        return b"Please do not send that."
    monkeypatch.setattr(speech, "_run", worker)
    result = speech.transcribe_bytes(bytes(32000), request_draft=True)
    assert result["engine"] == pack.ENGINE and result["text"] == "Please do not send that."
    assert result["review_before_plan"] and result["offline"] and not result["persisted_audio"]
    assert "suggested_text" not in result
    guided = speech.transcribe_bytes(bytes(32000), guided=True)
    assert guided["engine"] == speech._LINUX and guided["guide"] == "creator"
    assert guided["text"] == "open gesture lab"
    monkeypatch.setattr(speech, "_run", lambda *a, **kw: b"")
    with pytest.raises(ValueError, match="clear request"):
        speech.transcribe_bytes(bytes(32000), request_draft=True)

    monkeypatch.setattr(speech, "_linux_installed", lambda: False)
    with pytest.raises(speech.SpeechUnavailable, match="Guided"):
        speech.transcribe_bytes(bytes(32000), guided=True)


def test_private_heart_pair_pins_and_build_boundary(monkeypatch, tmp_path):
    from scaffold.voice import kokoro_linux as voice
    pins = json.loads((HERE.parents[2] / "pins.yaml").read_bytes())["private_kokoro_linux"]
    assert pins["revision"] == voice.REVISION
    assert {n: (p["size_bytes"], p["sha256"]) for n, p in pins["files"].items()} == voice.FILES
    monkeypatch.setenv("HX_KOKORO_CACHE", str(tmp_path))
    for proof in (False, True):
        with pytest.raises(ValueError, match="Kokoro"):
            build.build(proof, owner=False)
    (tmp_path / "owner").touch()
    monkeypatch.setenv("HX_KOKORO_CACHE", "")
    with pytest.raises(ValueError, match="Kokoro"):
        build.stage_kokoro(tmp_path)
    assert not (tmp_path / "kokoro").exists()


def test_first_request_has_room_for_cold_usb_read():
    client = HERE.parent / "rootfs_overlay/usr/libexec/hexgenie/kiosk_intent.py"
    assert 40 < pack.TIMEOUT < 210
    assert "timeout=210 if path == _SPEECH" in client.read_text(encoding="utf8")


def test_steady_noise_and_short_request():
    import numpy as np
    noise = np.random.default_rng(42).normal(0, 400, 16000 * 15).astype("<i2")
    assert not pack.speech_in(noise.tobytes())
    assert not pack.speech_in(bytes(6400))
    assert not pack.speech_in((5000 * np.sin(np.arange(16000) * .2)).astype("<i2").tobytes())
    noise[16000:20800] *= 8
    assert pack.speech_in(noise.tobytes())
    assert not pack.draft_text("[Music]")
    assert not pack.draft_text("Thanks for watching.")
    assert pack.draft_text("Don't send 18 red roses.") == "Don't send 18 red roses."


def test_continuous_modulated_audio_and_silent_preflight(monkeypatch):
    import io
    import numpy as np
    from types import SimpleNamespace
    t = np.arange(16000) / 16000
    voice = 2000 * (np.sin(t*1500) + .6*np.sin(t*3100) + .4*np.sin(t*4700))
    assert pack.speech_in((voice * (1 + .3*np.cos(24*t))).astype("<i2").tobytes())
    assert not pack.draft_text("[Music] [Music]")
    assert not pack.draft_text("[BLANK_AUDIO].")
    monkeypatch.setattr(pack.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(bytes(16000))))
    monkeypatch.setattr(pack, "present", lambda: pytest.fail("silence touched model storage"))
    pack.main()


def test_spelling_context_only_for_editable_desktop_drafts(monkeypatch):
    monkeypatch.setattr(speech, "readiness", lambda: dict(ready=True, engine=pack.ENGINE))
    args = []
    monkeypatch.setattr(speech, "_run", lambda argv, *a, **kw: args.append(argv) or b"ordinary words")
    for draft in (False, True):
        result = speech.transcribe_bytes(bytes(32000), request_draft=draft)
        assert result["text"] == "ordinary words"
    assert "--desktop-draft" not in args[0]
    assert args[1] == [*args[0], "--desktop-draft"]

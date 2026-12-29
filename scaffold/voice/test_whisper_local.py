"""Whisper's checks and its judge. No model, program, microphone or sound here; the real run is troll-voice-proof.py core."""
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scaffold.voice import local_speech as speech, whisper_local as whisper

RATE = 16000


def talk(seconds=2.0, level=3000):
    """Speech-like only to the gate: a low tone that swells and fades like syllables."""
    t = np.arange(int(seconds * RATE)) / RATE
    return (level * np.sin(2 * np.pi * 220 * t) * np.clip(np.sin(2 * np.pi * 2 * t), 0, 1)).astype("<i2").tobytes()


def answer(text, logprob=-0.2, tokens=10):
    return (json.dumps({"no_speech": 0.0, "logprob": logprob, "tokens": tokens}) + "\n " + text + "\n").encode()


@pytest.fixture
def files(tmp_path, monkeypatch):
    import hashlib
    (tmp_path / "cpuinfo").write_text("flags\t\t: fpu avx2 fma f16c bmi2\n")
    table = {}
    for name in whisper.FILES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
        table[name] = (len(name), hashlib.sha256(name.encode()).hexdigest())
    monkeypatch.setattr(whisper, "FILES", table)
    monkeypatch.setattr(whisper, "_ROOT", tmp_path)
    monkeypatch.setattr(whisper, "_CPUINFO", tmp_path / "cpuinfo")
    monkeypatch.setattr(whisper, "_OWNER_UID", tmp_path.stat().st_uid)
    if os.name == "nt":  # Windows reports 0o777 folders. Owner and mode are tested on Linux.
        monkeypatch.setattr(whisper, "_signature", lambda: tuple(
            (n, (tmp_path / n).stat().st_mtime_ns, (tmp_path / n).stat().st_size) for n in table))
    whisper._intact.cache_clear(), whisper._processor.cache_clear()
    yield tmp_path
    whisper._intact.cache_clear(), whisper._processor.cache_clear()


def test_the_pins_are_the_ones_in_pins_yaml():
    pin = json.loads((Path(__file__).resolve().parents[2] / "pins.yaml").read_bytes())["whisper_linux"]
    assert whisper.FILES[whisper._PROGRAM][1] == pin["files"]["troll-listen"]
    assert whisper.FILES[whisper._MODEL] == (pin["model"]["bytes"], pin["model"]["sha256"])


def test_good_missing_damaged_and_never_there(files):
    assert whisper.problem() is None
    model = files / whisper._MODEL
    model.write_bytes(b"X" + model.read_bytes()[1:])
    os.utime(model, ns=(1, 1))
    assert "damaged" in whisper.problem()
    model.unlink()
    assert "missing" in whisper.problem() or "damaged" in whisper.problem()
    (files / whisper._PROGRAM).unlink()
    assert whisper.problem() == ""


def test_an_older_processor_is_told_so(files):
    (files / "cpuinfo").write_text("flags\t\t: fpu sse2 avx\n")
    assert "too old" in whisper.problem()


@pytest.mark.skipif(os.name != "posix", reason="POSIX ownership and links")
def test_a_writable_or_linked_file_is_refused(files):
    model = files / whisper._MODEL
    model.chmod(0o666)
    assert "damaged" in whisper.problem()
    model.chmod(0o644)
    assert whisper.problem() is None
    real = files / "real"
    model.rename(real)
    model.symlink_to(real)
    assert "damaged" in whisper.problem()


def test_silence_hiss_and_hum_never_reach_whisper():
    rng = np.random.default_rng(1)
    hum = 1500 * np.sin(2 * np.pi * 120 * np.arange(3 * RATE) / RATE)
    for sound in (np.zeros(3 * RATE), rng.normal(0, 900, 3 * RATE), rng.normal(0, 20, 3 * RATE), hum):
        with pytest.raises(ValueError, match="didn't hear"):
            whisper.listen(sound.astype("<i2").tobytes(), lambda *a, **k: pytest.fail("Whisper was started"))


@pytest.mark.parametrize("text", ["Thank you.", "you", "Thanks for watching!", "[BLANK_AUDIO]", "(music)", "♪ ♪", " ", "Bye."])
def test_words_nobody_said_are_not_a_draft(text):
    with pytest.raises(ValueError, match="didn't hear"):
        whisper.listen(talk(), lambda *a, **k: answer(text))


@pytest.mark.parametrize("text,facts", [
    ("Draw a rose.", dict(logprob=-2.0)), ("no " * 199, dict(tokens=200)), ("a b c d e f g h i j k l m n o p q r s t", {}),
    ("open the door and " * 9, dict(tokens=40))])
def test_unsure_or_repeated_words_are_not_a_draft(text, facts):
    with pytest.raises(ValueError, match="clear words"):
        whisper.listen(talk(8 if "door" in text else 2), lambda *a, **k: answer(text, **facts))


def test_trollie_hears_the_name_only_when_called():
    facts = {"logprob": -0.1, "tokens": 9}
    assert whisper.judge(facts, "Hey Trolley, go offline.", 2) == "Hey Trollie, go offline."
    assert whisper.judge(facts, "Trolly, open files.", 2) == "Trollie, open files."
    assert whisper.judge(facts, "Trolley buses in my town.", 2) == "Trolley buses in my town."


def test_real_words_come_back_as_whisper_wrote_them():
    calls = []
    got = whisper.listen(talk(), lambda args, data, timeout: calls.append((args, timeout)) or answer("Thank you for the rose, make 8 petals."))
    assert got == "Thank you for the rose, make 8 petals."
    assert calls[0][0][0].endswith("troll-listen") and calls[0][1] == whisper.TIMEOUT
    for bad in (b"", b"{}\nhi", b"nonsense", b"[]\nhi"):
        with pytest.raises(speech.SpeechUnavailable):
            whisper.listen(talk(), lambda *a, bad=bad, **k: bad)


@pytest.fixture
def linux(monkeypatch):
    from scaffold.voice import creator_guide
    monkeypatch.setattr(speech, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(speech, "_probe", lambda: (speech._LINUX, None))
    monkeypatch.setattr(creator_guide, "installed", lambda: True)
    monkeypatch.setattr(whisper, "problem", lambda: None)
    monkeypatch.setattr(speech, "_dictate", lambda engine, pcm: "sphinx words")
    monkeypatch.setattr(speech, "_draft_alternative", lambda pcm, raw: None)
    return monkeypatch


def test_free_dictation_uses_whisper_and_guided_does_not(linux):
    linux.setattr(whisper, "listen", lambda pcm, run: "Whisper words.")
    linux.setattr(speech, "_guided", lambda pcm, **k: ("draw a rose", False))
    assert speech.readiness()["engine"] == speech._WHISPER and speech.readiness()["creator_guide"] is True
    got = speech.transcribe_bytes(talk(), request_draft=True)
    assert (got["text"], got["engine"], got["review_before_plan"], got["persisted_audio"]) == ("Whisper words.", speech._WHISPER, True, False)
    assert "listener_note" not in got
    assert speech.transcribe_bytes(talk(), guided=True)["engine"] == speech._LINUX


def test_pocketsphinx_takes_over_and_says_so(linux):
    def fails(pcm, run):
        raise speech.SpeechUnavailable("x")

    linux.setattr(whisper, "listen", fails)
    got = speech.transcribe_bytes(talk(), request_draft=True)
    assert (got["text"], got["engine"]) == ("sphinx words", speech._LINUX) and "stopped working" in got["listener_note"]
    linux.setattr(whisper, "problem", lambda: "Whisper's files are damaged.")
    got = speech.transcribe_bytes(talk(), request_draft=True)
    assert (got["engine"], got["listener_note"]) == (speech._LINUX, "Whisper's files are damaged.")
    linux.setattr(whisper, "problem", lambda: "")
    assert "listener_note" not in speech.transcribe_bytes(talk(), request_draft=True)
    # Nothing heard is an answer, not a failure: the other listener must not guess instead.
    linux.setattr(whisper, "problem", lambda: None)
    linux.setattr(whisper, "listen", lambda pcm, run: whisper.judge({"logprob": 0, "tokens": 1}, "you", 1))
    with pytest.raises(ValueError, match="didn't hear"):
        speech.transcribe_bytes(talk(), request_draft=True)


def test_whisper_works_without_pocketsphinx_and_stop_is_not_a_failure(linux):
    linux.setattr(speech, "_probe", lambda: (None, "no pack"))
    linux.setattr(whisper, "listen", lambda pcm, run: "Words.")
    assert speech.readiness() == {"ready": True, "engine": speech._WHISPER, "reason": None}
    assert speech.transcribe_bytes(talk())["text"] == "Words."

    def stopped(pcm, run):
        raise InterruptedError("Stopped.")

    linux.setattr(whisper, "listen", stopped)
    with pytest.raises(InterruptedError):
        speech.transcribe_bytes(talk())
    assert speech._BUSY.acquire(blocking=False)
    speech._BUSY.release()

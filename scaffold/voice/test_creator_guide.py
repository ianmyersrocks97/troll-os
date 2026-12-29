"""Synthetic fixed-vocabulary suggestions. Never open a microphone, model or service."""
import hashlib
import json
from pathlib import Path
import stat
from types import SimpleNamespace

import pytest

from scaffold.voice import creator_guide as guide
from scaffold.voice import local_speech as speech


def _packet(text="create a blue rose", score=-1000, frames=100):
    return json.dumps([text, score, frames]).encode()


@pytest.mark.parametrize("phrase", [
    "make a three dimensional violet rose with five petals", "draw a yellow rose with thirty six petals",
    "please create a short game about a blue rose", "make a film of a white rose", "create a two d rose",
    "make some dark music at forty five beats per minute for two seconds",
    "create an instrumental at two hundred beats per minute for ninety seconds",
    "run an example of tool number six hundred and twenty", "show a demo of tool one",
    "show a demo of tool six hundred and twenty one", "run an example of tool seven hundred twenty",
    "open gesture lab", "please launch the gesture lab",
    "what is six times four", "please calculate forty two divided by two", "open settings",
])
def test_guided_patterns_return_only_expected_words(phrase):
    assert guide.suggestion(_packet(phrase, -1750)) == phrase


@pytest.mark.parametrize("payload", [
    b"", b"x" * 513, b"{}", b"undefined", b"null", b"\xff", b"[]", b"[[[", b"1", b"[1,2,true]",
    _packet(None), _packet(score=True), _packet(frames=False), _packet(score=0), _packet(score=-1751),
    _packet(frames=11), _packet(frames=1551), _packet("read aloud make some music"), _packet("approve"),
    _packet("create a blue rose and then send it"), _packet("make a purple road"), _packet("make a purple robe"),
    _packet("turn on the mic"), _packet("i do not want you to create a game with a rose"),
    _packet("do not make a red rose"), _packet("stop"), _packet("run an example of tool zero"),
    _packet("show a demo of tool seven hundred and twenty one"), _packet("create a rose with four petals"),
    _packet("never open gesture lab"), _packet("open gesture lab and start camera"),
    _packet("open settings and approve"), _packet("what is four times five then run it"),
    _packet("make a rose with thirty seven petals"), _packet("make a rose with fourteen fifteen petals"),
    _packet("make music at two hundred and one beats per minute"), _packet("make a loop for one seconds"),
    _packet("make a rose\napprove it"), _packet("make a rose with consent"), _packet("make an original speech"),
])
def test_reject_weak_malformed_negated_or_out_of_scope(payload):
    with pytest.raises(ValueError, match="guided request"):
        guide.suggestion(payload)


@pytest.mark.parametrize("problem", [
    None, "missing", "writable", "other_owner", "linked_parent", "not_link", "wrong_target", "foreign_link",
    "non_regular", "other_inode", "oversize", "wrong_digest",
])
def test_check_library_chain_without_loading_it(monkeypatch, problem):
    def lstat(path):
        link = path.name in guide._LIBRARIES
        folder = path == guide._LIB or path in guide._LIB.parents
        if problem == "missing":
            raise FileNotFoundError
        mode = stat.S_IFDIR if folder else stat.S_IFLNK if link else stat.S_IFREG
        if folder and problem == "linked_parent":
            mode = stat.S_IFLNK
        if link and problem == "not_link":
            mode = stat.S_IFREG
        if not (link or folder) and problem == "non_regular":
            mode = stat.S_IFIFO
        return SimpleNamespace(st_mode=mode | (0o777 if problem == "writable" or link else 0o755),
                               st_uid=int(problem == "other_owner" or link and problem == "foreign_link"),
                               st_size=5 << 20 if problem == "oversize" else 4,
                               st_nlink=2 if problem == "other_inode" else 1)

    with monkeypatch.context() as fake:
        fake.setattr(guide, "_LIBRARIES", {"lib.so.3": hashlib.sha256(b"good").hexdigest()})
        fake.setattr(Path, "lstat", lstat)
        fake.setattr(Path, "readlink", lambda p: Path("../bad" if problem == "wrong_target" else p.name + ".0.0"))
        fake.setattr(Path, "read_bytes", lambda _: b"evil" if problem == "wrong_digest" else b"good")
        allowed = guide.installed()
    assert allowed is (problem is None)


def test_only_verified_debian_pack_may_run_the_isolated_worker(monkeypatch):
    called = []
    pcm = b"\x01\x02" * 16000

    def run(args, data, timeout):
        called.append(args)
        assert data == pcm and timeout == 15
        assert args == ["/usr/bin/python3.13", "-ISB", str(Path(speech.__file__).with_name("creator_guide.py"))]
        return _packet()

    monkeypatch.setattr(speech, "_run", run)
    monkeypatch.setattr(speech, "_probe", lambda: (speech._WIN, None))
    monkeypatch.setattr(guide, "installed", lambda: True)
    with pytest.raises(speech.SpeechUnavailable):
        speech.transcribe_bytes(pcm, guided=True)
    assert "creator_guide" not in speech.readiness()
    monkeypatch.setattr(speech, "_probe", lambda: (speech._LINUX, None))
    monkeypatch.setattr(guide, "installed", lambda: False)
    with pytest.raises(speech.SpeechUnavailable):
        speech.transcribe_bytes(pcm, guided=True)
    assert not speech.readiness()["creator_guide"]
    monkeypatch.setattr(guide, "installed", lambda: True)
    with pytest.raises(InterruptedError):
        speech.transcribe_bytes(pcm, guided=True, cancelled=lambda: True)
    with pytest.raises(ValueError, match="15 seconds"):
        speech.transcribe_bytes(pcm * 15 + pcm[:2], guided=True)
    assert not called
    result = speech.transcribe_bytes(pcm, guided=True)
    assert result["review_before_plan"] is True
    assert result["text"] == "create a blue rose" and result["guide"] == "creator"
    assert result["offline"] and not result["persisted_audio"] and len(called) == 1
    monkeypatch.setattr(speech, "_dictate", lambda *_: "ordinary dictation")
    free = speech.transcribe_bytes(pcm)
    assert free["text"] == "ordinary dictation" and "guide" not in free and len(called) == 1


def test_draft_can_offer_an_editable_alternative_but_preserves_unrestricted_dictation(monkeypatch):
    monkeypatch.setattr(speech, "_probe", lambda: (speech._LINUX, None))
    monkeypatch.setattr(guide, "installed", lambda: True)
    words = "create a game with a violent rose with a belt"
    corrected = "create a game with a violet rose with eight petals"
    monkeypatch.setattr(speech, "_dictate", lambda *_: words)
    monkeypatch.setattr(speech, "_run", lambda *a, **kw: _packet(corrected))
    packet = speech.transcribe_bytes(bytes(32000), request_draft=True)
    assert packet["text"] == words and packet["suggested_text"] == corrected
    assert packet["review_before_plan"] and not packet["persisted_audio"]
    assert "suggested_text" not in speech.transcribe_bytes(bytes(32000))
    for suffix in (" then stop", " never", " but delete it", " and print", " and"):
        assert speech._draft_alternative(bytes(32000), corrected + suffix) is None
    monkeypatch.setattr(speech, "_run", lambda *a, **kw: _packet(corrected, -1751))
    assert speech._draft_alternative(bytes(32000), words) is None


@pytest.mark.parametrize("raw, proposed", [
    ("make a blue rose with twelve petals", "make a blue rose with twenty petals"),
    ("draw a violet rose with eight petals", "draw a violet rose with nine petals"),
    ("create a game with a blue rose", "create a game with a red rose"),
    ("draw a blue rose with twenty petals", "draw a blue rose with twenty one petals"),
    ("show an example of tool number 22", "show an example of tool number twenty"),
])
def test_alternative_preserves_recognized_quantities_and_colors(monkeypatch, raw, proposed):
    monkeypatch.setattr(speech, "_run", lambda *args, **kw: _packet(proposed))
    assert speech._draft_alternative(bytes(32000), raw) is None


def test_ffmpeg_loopback_requires_every_sample_to_match(monkeypatch):
    from scaffold.voice import system_voice
    pcm = bytes([1, 3]) * 14000 + bytes(4000)
    native = b"native 22050"
    calls = []
    def run(args, data, timeout):
        if args[0] == "/usr/bin/ffmpeg":
            assert data == native and args[-1] == "pipe:1" and "22050" in args and "16000" in args
            calls.append(args)
            return pcm
        return _packet("what is six times four", -4000)
    monkeypatch.setattr(speech, "_probe", lambda: (speech._LINUX, None))
    monkeypatch.setattr(guide, "installed", lambda: True)
    monkeypatch.setattr(speech, "_run", run)
    monkeypatch.setattr(system_voice, "espeak_pcm", lambda words: b"different")
    monkeypatch.setattr(system_voice, "_native_pcm", lambda words, wpm: native if wpm == 145 else None)
    report = speech.transcribe_bytes(pcm, guided=True)
    assert report["stock_loopback"] and report["review_before_plan"]
    assert report["text"] == "what is six times four"
    with pytest.raises(ValueError):
        speech.transcribe_bytes(b"\x02" + pcm[1:], guided=True)
    assert len(calls) == 2


def test_stock_loopback_requires_exact_pcm_and_safe_words(monkeypatch):
    from scaffold.voice import system_voice
    pcm = bytes([1, 3]) * 14000 + bytes(4000)
    monkeypatch.setattr(speech, "_probe", lambda: (speech._LINUX, None))
    monkeypatch.setattr(guide, "installed", lambda: True)
    monkeypatch.setattr(speech, "_run", lambda *a, **kw: _packet("open settings", -3500))
    monkeypatch.setattr(system_voice, "espeak_pcm", lambda words: pcm if words == "open settings" else None)
    monkeypatch.setattr(system_voice, "_native_pcm", lambda *a, **kw: bytes(100))
    packet = speech.transcribe_bytes(pcm, guided=True)
    assert packet["stock_loopback"] and packet["review_before_plan"]
    with pytest.raises(ValueError):
        speech.transcribe_bytes(b"\x02" + pcm[1:], guided=True)
    monkeypatch.setattr(speech, "_run", lambda *a, **kw: _packet("never open settings", -3500))
    monkeypatch.setattr(system_voice, "espeak_pcm", lambda words: pytest.fail("veto reached synthesis"))
    with pytest.raises(ValueError):
        speech.transcribe_bytes(pcm, guided=True)

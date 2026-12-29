"""Trollie's voice and Whisper's way into the private image. No window, sound, microphone, model or virtual PC here."""
import base64
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE / "overlay/usr/libexec/hexgenie"), str(HERE.parent / "rootfs_overlay/usr/libexec/hexgenie"),
                str(HERE.parents[2])]
import build
import install_whisper
import kiosk_intent
import troll_senses
import troll_voice_ui as voice
from scaffold.voice import whisper_local


class Label:
    text = ""

    def set_label(self, text):
        self.text = text

    def set_tooltip_text(self, text):
        pass


class Base:
    """The parts of the real dialog that with_voice reads."""
    def __init__(self):
        self.shown, self.drafts, self.worked, self.page = [], [], [], "desk"
        self._busy, self._recording, self._quiet, self._hear = False, None, None, Label()
        self._intent = SimpleNamespace(closed=threading.Event(), check=lambda: None)
        self._stack = SimpleNamespace(get_visible_child_name=lambda: self.page, set_visible_child_name=lambda n: setattr(self, "page", n))
        self._desk_text = SimpleNamespace(get_text=lambda: "You are offline.\n• The AI is private")

    def _idle(self, call, *args):
        call(*args)

    def _show(self, text):
        self.shown.append(text)

    def _work(self, action, done):
        self.worked.append(action)

    def _dictated(self, result):
        self.drafts.append(result)


def dialog(monkeypatch, blocked=lambda: None, base=Base):
    made = voice.with_voice(base, blocked)
    window = object.__new__(made)
    Base.__init__(window)
    return window


def finish():
    for thread in threading.enumerate():
        if thread.name == "troll-voice":
            thread.join(5)


def test_an_answer_is_cut_into_short_spoken_pieces():
    assert voice.pieces("You are offline.\n• The AI is private\n\n---") == ["You are offline. The AI is private."]
    long = voice.pieces("This is one whole sentence about the week. " * 40)
    assert len(long) > 4 and all(0 < len(p) <= 280 for p in long) and " ".join(long) == " ".join(("This is one whole sentence about the week. " * 40).split())
    assert voice.pieces("x" * 900) == ["x" * 280] and voice.pieces("") == voice.pieces(" \n•") == []
    assert not set("<>[]") & set("".join(voice.pieces("a <b> [[x]] c")))


@pytest.mark.parametrize("ends", ["finishes", "button", "closed", "locked", "new work"])
def test_it_speaks_once_and_everything_can_stop_it(monkeypatch, ends):
    why, playing, sent = [None], threading.Event(), []
    window = dialog(monkeypatch, lambda: why[0])

    class Player:
        def __init__(self, files):
            self.stopped = files.intent.closed.is_set

        def sound(self, data):
            assert data == b"RIFF"
            playing.set()
            if ends != "finishes":
                for _ in range(500):
                    if self.stopped():
                        return
                    threading.Event().wait(.01)
                pytest.fail("the voice went on")

    monkeypatch.setattr(voice.kiosk_playback, "Playback", Player)
    window._intent._exchange = lambda path, body: sent.append((path, body)) or {"spoken_audio": True, "audio_b64": base64.b64encode(b"RIFF").decode()}
    window._hear_it()
    assert playing.wait(5)
    if ends == "button":
        window._hear_it()
    elif ends == "closed":
        window._intent.closed.set()
    elif ends == "locked":
        why[0] = "locked"
    elif ends == "new work":
        window._work("dictate", None)
        assert window.worked == ["dictate"]
    finish()
    assert sent == [("/api/voice/speak", {"text": "You are offline. The AI is private.", "max_sentences": 10})]
    assert not window.shown and (ends == "closed" or window._quiet is None and window._hear.text == voice.HEAR)


def test_it_says_in_words_why_it_is_silent(monkeypatch):
    window = dialog(monkeypatch)
    for reply, says in (({"spoken_audio": False, "skipped": "quiet_mode"}, "Quiet mode"), ({"spoken_audio": False}, "could not"),
                        ({"spoken_audio": True, "audio_b64": "!"}, "could not")):
        window._intent._exchange = lambda path, body, reply=reply: reply
        window.page = "desk"
        window._hear_it()
        finish()
        assert says in window.shown[-1] and window._quiet is None
    window._recording = object()  # it never talks into a recording
    window._intent._exchange = lambda *a: pytest.fail("spoke")
    window._hear_it()
    finish()


def test_a_recording_is_thrown_away_when_the_screen_locks(monkeypatch):
    why = [None]
    window = dialog(monkeypatch, lambda: why[0])
    window._dictated(("Make a rose.", "Check it."))
    why[0] = "locked"
    window._dictated(("My secret.", "Check it."))
    assert window.drafts[0][0] == "Make a rose." and window.drafts[1][0] is None and "My secret" not in str(window.drafts[1])


def test_a_said_reason_becomes_one_note():
    import troll_desk
    made = troll_senses.with_senses(Base, None)
    for said, note in (("My microphone did not work.", "note my microphone did not work"),
                       ("I went back to Windows because of my printer.", "note of my printer")):
        window = object.__new__(made)
        Base.__init__(window)
        window._note_said = True
        window._dictated((said, "Check it."))
        assert troll_desk.match(window.drafts[0][0]) == note


def test_trollie_says_who_listened_and_why():
    quick, full = 32000, kiosk_intent.MAX_BYTES
    assert kiosk_intent.listener({"engine": "whisper-base.en"}, quick) == "Whisper heard this. "
    old = kiosk_intent.listener({"engine": "debian-pocketsphinx-en-us", "listener_note": "Whisper's files are damaged."}, quick)
    assert old == "Whisper's files are damaged. The older listener, PocketSphinx, heard this. "
    assert "15 seconds" in kiosk_intent.listener({"engine": "whisper-base.en"}, full)


@pytest.mark.parametrize("body,says", [(b'{"detail":"I heard no words."}', "I heard no words."), (b"<html>", "clear transcript"),
                                       (b'{"detail":["x"]}', "clear transcript"), (b'{"detail":"a\\u202eb"}', "clear transcript")])
def test_the_core_says_why_there_is_no_draft(monkeypatch, body, says):
    class Connection:
        sock = None
        def __init__(self, *a, **k): pass
        def connect(self): pass
        def request(self, *a, **k): pass
        def close(self): pass
        def getresponse(self):
            return SimpleNamespace(status=400, read=lambda n: body)

    monkeypatch.setattr(kiosk_intent, "UnixHTTPConnection", Connection)
    monkeypatch.setattr(kiosk_intent.os.path, "lexists", lambda p: False)
    window = object.__new__(kiosk_intent.NativeIntent)
    window.closed, window._token = threading.Event(), "t"
    window._speech_lock, window._speech_socket = threading.Lock(), None
    with pytest.raises(kiosk_intent.CaptureError, match=says):
        window._exchange("/api/voice/utterance", {"mode": "draft"})


@pytest.fixture
def folder(tmp_path, monkeypatch):
    import hashlib
    root = tmp_path / "repo"
    (root / "a/b/c").mkdir(parents=True)
    data = {"troll-listen": b"program", "LICENSE": b"MIT", "ggml-base.en.bin": b"model"}
    sha = {n: hashlib.sha256(raw).hexdigest() for n, raw in data.items()}
    (root / "pins.yaml").write_text(json.dumps({"whisper_linux": {
        "files": {n: sha[n] for n in ("troll-listen", "LICENSE")}, "model": {"file": "ggml-base.en.bin", "sha256": sha["ggml-base.en.bin"]}}}))
    source = tmp_path / "whisper"
    source.mkdir()
    for name, raw in data.items():
        (source / name).write_bytes(raw)
    (root / "a/b/c/install_whisper.py").write_text("x")
    monkeypatch.setattr(build, "HERE", root / "a/b/c")
    monkeypatch.setattr(whisper_local, "FILES", {n: (len(data[Path(n).name]), sha[Path(n).name]) for n in whisper_local.FILES})
    vol = tmp_path / "vol"
    vol.mkdir()
    return source, vol


def test_only_the_pinned_files_are_staged(folder):
    source, vol = folder
    build.stage_whisper(source, vol)
    assert sorted(p.name for p in (vol / "private-whisper").iterdir()) == ["LICENSE", "ggml-base.en.bin", "troll-listen"]
    (source / "troll-listen").write_bytes(b"changed")
    (vol / "private-whisper").rename(vol / "old")
    with pytest.raises(BaseException, match="pin mismatch"):
        build.stage_whisper(source, vol)


def test_the_product_image_never_gets_it_and_the_owner_image_may(monkeypatch):
    monkeypatch.delenv("HX_WHISPER_DIR", raising=False)
    monkeypatch.delenv("HX_LOCAL_TOOLS", raising=False)
    assert build.private_whisper(False) is build.private_whisper(True) is None
    assert build.private_whisper(False, True) is None   # then the approved small.en pack listens
    monkeypatch.setenv("HX_WHISPER_DIR", "/mnt/d/whisper")
    for proof, owner in ((False, False), (True, False), (False, True), (True, True)):   # nobody has approved it: decisions/ says nothing about it
        with pytest.raises(BaseException, match="not approved"):
            build.private_whisper(proof, owner)


def test_only_ians_own_sentence_lets_whisper_in(monkeypatch, tmp_path):
    pin = json.loads((HERE.parents[2] / "pins.yaml").read_bytes())["whisper_linux"]["model"]["sha256"]
    monkeypatch.setattr(build, "DECISIONS", tmp_path)
    monkeypatch.setenv("HX_WHISPER_DIR", "/mnt/d/whisper")
    monkeypatch.delenv("HX_LOCAL_TOOLS", raising=False)
    say = "I approve the model file with SHA-256 {} for these private images: {}."
    decision = tmp_path / "OWNER_2026-12-29_private_whisper.md"

    def allowed():
        out = []
        for name, proof, owner in (("ordinary", False, False), ("proof", True, False), ("owner", False, True), ("both", True, True)):
            with pytest.raises(BaseException) as no:             # an approved one is stopped by the next rule: no private speech build here
                build.private_whisper(proof, owner)
            if "not approved" not in str(no.value):
                assert "only in a private" in str(no.value)
                out.append(name)
        return out
    assert allowed() == []
    for modes, want in (("owner, proof", ["proof", "owner"]), ("owner", ["owner"]), ("proof", ["proof"])):
        decision.write_text("# Whisper\n\n" + say.format(pin, modes) + "\r\n", "utf-8")
        assert allowed() == want
    for text in (say.format("0" * 64, "owner, proof"), say.format(pin.upper(), "owner"), "Not yet: " + say.format(pin, "owner"), say.format(pin, "owner") + " But not now.",
                 say.format(pin, "public"), say.format(pin, "owner, public"), pin, "Whisper is approved for owner images."):
        decision.write_text(text, "utf-8")
        assert allowed() == [], text
    decision.rename(tmp_path / "NOTE.md")
    (tmp_path / "NOTE.md").write_text(say.format(pin, "owner"), "utf-8")
    assert allowed() == [], "only a decision of the owner"
    readme = (HERE.parent / "whisper/README.md").read_text("utf-8")
    assert "\n" + say.format(pin, "owner, proof") + "\n" in readme


def test_every_model_of_every_image_is_named():
    from scaffold.voice import kokoro_linux, private_dictation
    plain, proof, owner = build.models(False, None, None), build.models(False, "x", "x"), build.models(True, "x", None)
    assert {p.rsplit("/", 1)[1] for p in plain} == {"hand_landmarker.task", "face_landmarker.task"}
    assert {p.split("/")[-2] for p in proof} - {"senses"} == {"Qwen3-Reranker-0.6B", "whisper-base.en"}
    assert owner["usr/share/hexgenie/models/faster-whisper-small.en/model.bin"] == private_dictation.FILES["model.bin"][1]
    assert owner["usr/share/hexgenie/models/kokoro-en/model.onnx"] == kokoro_linux.FILES["model.onnx"][1]
    assert not any("whisper-base" in p for p in owner) and any(p.endswith(".gguf") for p in owner)
    from release.make_release import PRIVATE
    for path in (*proof, *owner, "usr/libexec/hexgenie/troll-listen", "usr/lib/hexgenie/private-dictation/x"):
        assert path in plain or any(("/" + path).startswith(p) for p in PRIVATE), "never in a release: " + path
    script = (HERE / "builder.sh").read_text("utf-8")
    for path, digest in owner.items():
        if path.endswith(".gguf"):
            assert digest in script and "/" + path.rsplit("/", 1)[0] in script


@pytest.mark.skipif(sys.platform != "linux", reason="Linux owners and modes")
def test_the_install_step_leaves_checked_read_only_files(folder, tmp_path):
    import os
    source, vol = folder
    build.stage_whisper(source, vol)
    root = tmp_path / "image"
    root.mkdir()
    keep = whisper_local._ROOT, whisper_local._OWNER_UID
    try:
        install_whisper.install(vol / "private-whisper", root, os.geteuid())
        assert whisper_local._signature()
    finally:
        whisper_local._ROOT, whisper_local._OWNER_UID = keep
        whisper_local._intact.cache_clear()
    assert (root / whisper_local._PROGRAM).stat().st_mode & 0o777 == 0o555
    assert (root / "usr/share/doc/troll-listen/copyright").read_bytes() == b"MIT"


def test_the_image_steps_are_in_place():
    script = (HERE / "builder.sh").read_text("utf-8")
    step = script[script.index("private-whisper ]"):]
    assert "/payload/proof || test -f /payload/owner" in step[:300] and "install_whisper.py" in step[:400]
    home = (HERE / "overlay/usr/libexec/hexgenie/troll-home.py").read_text("utf-8")
    assert "with_voice(troll_senses.with_senses(pages" in home


@pytest.mark.parametrize("private,steps_in", [(True, "whisper-small.en-cpu"), (False, "debian-pocketsphinx-en-us")])
def test_when_whisper_fails_the_best_listener_left_steps_in(monkeypatch, private, steps_in):
    from scaffold.voice import local_speech
    def fails(pcm, run):
        raise local_speech.SpeechUnavailable("it broke")
    monkeypatch.setattr(whisper_local, "listen", fails)
    monkeypatch.setattr(local_speech, "readiness", lambda: {"ready": True, "engine": "whisper-base.en", "reason": None, "creator_guide": False})
    monkeypatch.setattr(local_speech.private_dictation, "present", lambda: private)
    monkeypatch.setattr(local_speech, "_pcm", lambda audio, rate: bytes(32000))
    monkeypatch.setattr(local_speech, "_dictate", lambda engine, pcm, **k: "heard by " + engine)
    got = local_speech.transcribe_bytes(b"x", request_draft=True)
    assert got["engine"] == steps_in and got["text"] == "heard by " + steps_in
    assert got["review_before_plan"] is True and "stopped working" in got["listener_note"]

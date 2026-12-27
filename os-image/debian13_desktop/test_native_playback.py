"""Native local playback. No microphone, sound device, socket, application or subprocess."""
import io
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import wave

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "rootfs_overlay/usr/libexec/hexgenie"))
from kiosk_intent import IntentError, SessionChanged
import kiosk_playback as speaker


def wav(seconds=1, rate=16000, channels=1, width=2):
    data = io.BytesIO()
    with wave.open(data, "wb") as w:
        w.setparams((channels, width, rate, 0, "NONE", "none"))
        w.writeframes(b"\x07" * seconds * rate * channels * width)
    return data.getvalue()


class Files:
    def __init__(self):
        self.intent = SimpleNamespace(closed=threading.Event())
        self.item = SimpleNamespace(name="not-an-argument.wav", mime="audio/wav")
        self.reads = self.checks = 0

    def check(self):
        self.checks += 1

    def fetch(self, item):
        assert item is self.item
        self.reads += 1
        return wav()

    def select(self, items, modality):
        assert len(items) == 1 and modality in ("pointer", "keyboard")
        return SimpleNamespace(copies=((self.item.name, self.fetch(items[0])),))


@pytest.fixture
def device(monkeypatch):
    state = SimpleNamespace(opened=0, terminated=False, waited=False, sent=[], hardware=False)
    monkeypatch.setattr(speaker.os.path, "lexists", lambda _: state.hardware)

    class Child:
        def __init__(self, command, **opts):
            assert command[0] == "/usr/bin/pw-play" and command[-1] == "-"
            assert "--format=s16" in command and "--rate=16000" in command and "--channels=1" in command
            assert opts["shell"] is False and opts["close_fds"] and opts["stdin"] == speaker.subprocess.PIPE
            assert opts["stderr"] == opts["stdout"] == speaker.subprocess.DEVNULL
            assert set(opts["env"]) == {"LANG", "XDG_RUNTIME_DIR"}
            assert "not-an-argument" not in str(command)
            state.opened += 1
            self.returncode = None
            self.stdin = io.BytesIO()

        def poll(self):
            return self.returncode

        def communicate(self, input=None, timeout=0):
            assert timeout < 1
            state.sent.append(input)
            if len(state.sent) == 1:
                if hasattr(state, "midway"):
                    state.midway()
                raise speaker.subprocess.TimeoutExpired("test", timeout)
            self.returncode = 0

        def terminate(self):
            state.terminated = True
            self.returncode = -15

        def wait(self, timeout):
            assert timeout <= 1 and self.returncode is not None
            state.waited = True

    monkeypatch.setattr(speaker.subprocess, "Popen", Child)
    return state


@pytest.mark.parametrize("picking", [True, False])
def test_press_only_may_play_verified_task_or_copied_selected_wav(device, picking):
    files = Files()
    playback = speaker.Playback(files)
    assert playback.play(files.item, picking, "voice") == speaker._STOPPED
    assert files.reads == device.opened == 0
    assert playback.play(files.item, picking, "pointer") == "Playback complete."
    assert device.opened == files.reads == 1 and device.waited and not device.terminated
    assert device.sent == [wav()[44:], None] and files.checks >= 3


@pytest.mark.parametrize("action", ["stop", "close", "profile", "hardware"])
def test_playback_is_interruptible_and_reaped(device, action):
    files = Files()
    playback = speaker.Playback(files)

    def midway():
        if action == "close":
            files.intent.closed.set()
        elif action == "hardware":
            device.hardware = True
        elif action == "profile":
            def revoked():
                raise SessionChanged("Profile changed")
            files.check = revoked
        else:
            playback.stop()

    device.midway = midway
    if action == "profile":
        with pytest.raises(SessionChanged):
            playback.play(files.item, False, "pointer")
    else:
        assert playback.play(files.item, False, "keyboard") == speaker._STOPPED
    assert device.terminated and device.waited and device.sent == [wav()[44:]]


def test_reject_invalid_files_and_limit_long_audio(device):
    for invalid in (b"not a WAV", wav(width=1), wav(rate=4000), wav(channels=3), wav()[:-2]):
        with pytest.raises(IntentError):
            speaker._stream(invalid)
    raw, channels, rate, clipped = speaker._stream(wav(seconds=31, channels=2))
    assert channels == 2 and rate == 16000 and clipped and len(raw) == 30 * 16000 * 4
    files = Files()
    files.item.mime = "audio/mpeg"
    with pytest.raises(IntentError):
        speaker.Playback(files).play(files.item, False, "keyboard")
    assert device.opened == files.reads == 0

"""No microphones, models or real user data. Input here is deterministic synthetic audio."""
from __future__ import annotations

from pathlib import Path
import sys
import threading

import numpy as np
import pytest

from test_native_intent import api, writes  # existing isolated authenticated Coordinator
import kiosk_intent as native
from kiosk_microphone import CaptureError
from kiosk_shortcuts import Shortcuts, _features

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
REQUEST = "Make a blue rose with 21 petals"
KEY = "1.0.0"


def phrase(order=(0, 1, 2, 3), gain=1.0):
    # Changing vowel-like harmonic bands to exercise the feature and DTW paths.
    t = np.arange(3680) / 16000
    clips = []
    for index in order:
        low, high = ((160, 1600), (245, 980), (141, 2210), (314, 630))[index]
        clips.append(np.hanning(len(t)) * (
            4200 * np.sin(2 * np.pi * (low * t + 34 * t ** 2))
            + 3500 * np.sin(2 * np.pi * (high * t - 241 * t ** 2))
            + 800 * np.sin(2 * np.pi * 3 * low * t)))
    return (gain * np.concatenate(clips)).astype("<i2").tobytes()


def key(api, value=KEY):
    api.replies["/api/health"] = 200, {"speech_input": {"ready": False, "shortcut_generation": value}}


def mic(monkeypatch, samples):
    samples = iter(samples)

    def press(finished, closed, allowed, *, seconds):
        assert not finished.is_set() and not closed.is_set() and allowed()
        assert seconds == 4
        return next(samples)

    monkeypatch.setattr(native, "record", press)


def teach(api, monkeypatch):
    key(api)
    c = api.client
    mic(monkeypatch, [phrase(), phrase(gain=0.97)])
    assert c.shortcut(threading.Event(), REQUEST)[0] is None
    assert c.shortcuts.state() == (0, True)
    assert c.shortcut(threading.Event(), REQUEST)[0] is None
    assert c.shortcuts.state() == (1, False)
    return c


def test_shortcuts_are_ephemeral_drafts_only(api, monkeypatch):
    old = api.client.plan("Draft a note").review
    c = teach(api, monkeypatch)
    with pytest.raises(native.IntentError):
        c.confirm(old, "keyboard")
    mic(monkeypatch, [phrase((3, 2, 1, 0)), phrase(gain=0.99)])
    assert c.shortcut(threading.Event())[0] is None
    assert c.shortcut(threading.Event())[0] == REQUEST
    assert len(writes(api)) == 1 and not any(item[1] == native._SPEECH for item in api.calls)
    features = c.shortcuts._saved[REQUEST]
    c.close()
    assert c.shortcuts.state() == (0, False) and all(not f.any() for f in features)
    assert native.NativeIntent().shortcuts.state() == (0, False)


@pytest.mark.parametrize("event", ["profile", "mic-off", "stop-cleared", "guest", "token", "hardware"])
def test_revocation_forgets_all_features_immediately(api, monkeypatch, event):
    c = teach(api, monkeypatch)
    retained = c.shortcuts._saved[REQUEST]
    if event == "profile":
        api.generation += 1
    if event == "mic-off":
        key(api, None)
    if event == "stop-cleared":
        key(api, "1.0.2")
    if event == "guest":
        api.guest = True
    if event == "token":
        api.token = "session-b"
    if event == "hardware":
        monkeypatch.setattr(native.os.path, "lexists", lambda _: True)
    monkeypatch.setattr(native, "record", lambda *_a, **_kw: pytest.fail("opened microphone"))
    with pytest.raises(native.SessionChanged):
        c.shortcut(threading.Event())
    assert c.shortcuts.state() == (0, False) and not writes(api)
    assert all(not f.any() for f in retained)


def test_recording_revoked_while_matching_never_returns_text(api, monkeypatch):
    c = teach(api, monkeypatch)
    mic(monkeypatch, [phrase()])
    real = c.shortcuts.accept

    def stale(*args):
        result = real(*args)
        assert result[0] == REQUEST
        key(api, "1.0.2")
        return result

    monkeypatch.setattr(c.shortcuts, "accept", stale)
    with pytest.raises(native.SessionChanged):
        c.shortcut(threading.Event())
    assert c.shortcuts.state() == (0, False) and not writes(api)


def test_unusable_input_and_cancelled_enrollment_are_refused():
    for raw in (b"", b"\x00" * 32000, b"1" * 128001, phrase() + b"x", phrase((0,)),
                np.random.default_rng(7).integers(-4000, 4000, 16000, dtype="<i2").tobytes(),
                (np.sin(2 * np.pi * 440 * np.arange(16000) / 16000) * 5000).astype("<i2").tobytes()):
        with pytest.raises(CaptureError):
            _features(raw)
    s = Shortcuts()
    serial = s.serial
    s.accept(phrase(), REQUEST, KEY, serial)
    kept = s._pending[1]
    s.discard_pending()
    assert not kept.any() and s.state() == (0, False)
    with pytest.raises(CaptureError):
        s.accept(phrase(), REQUEST, KEY, serial)
    s.accept(phrase(), REQUEST, KEY, s.serial)
    with pytest.raises(CaptureError):
        s.accept(phrase((2, 0, 3, 1)), REQUEST, KEY, s.serial)
    assert s.state() == (0, False)


def test_duplicate_and_ambiguous_cues_fail_closed(api, monkeypatch):
    c = teach(api, monkeypatch)
    mic(monkeypatch, [phrase(), phrase(), phrase()])
    assert c.shortcut(threading.Event(), "Different request")[0] is None
    assert c.shortcuts.state() == (1, False)
    # Simulate two equally good candidates even though enrollment refused the duplicate.
    c.shortcuts._saved["Another request"] = tuple(a.copy() for a in c.shortcuts._saved[REQUEST])
    assert c.shortcut(threading.Event())[0] is None and not writes(api)
    c.shortcuts.clear()
    assert c.shortcuts.state() == (0, False)

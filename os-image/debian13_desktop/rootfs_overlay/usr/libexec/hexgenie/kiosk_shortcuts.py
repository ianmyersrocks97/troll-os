"""Explicit, dialog-local acoustic shortcuts. No text recognition, authorization or storage."""
from __future__ import annotations

import threading

from kiosk_microphone import CaptureError


SECONDS = 4
_CAPACITY = 4
# Both samples must independently match. Keep extra separation from nearby cues.
_MATCH = 6.0
_SEPARATION = 2.0
_UNCLEAR = "Use a clear, short phrase in a quiet room. Nothing was recorded for this shortcut."


def _features(pcm):
    import numpy as np
    from scaffold.voice.wakeword import EnergySpectralVAD, mfcc

    if type(pcm) is not bytes or len(pcm) % 2 or not 12800 <= len(pcm) <= SECONDS * 32000:
        raise CaptureError(_UNCLEAR)
    samples = EnergySpectralVAD().trim(pcm)
    if not 6400 <= len(samples) <= 41600:
        raise CaptureError(_UNCLEAR)
    voiced = EnergySpectralVAD().flags(samples)
    if sum(voiced) < max(13, len(voiced) * 0.42) or np.mean(abs(samples.astype(float)) >= 32760) > 0.02:
        raise CaptureError(_UNCLEAR)
    features = mfcc(samples)
    if (not np.isfinite(features).all() or np.linalg.norm(features.std(axis=0)) < 17
            or np.mean(abs(np.diff(features, axis=0))) < 0.7):
        features.fill(0)
        raise CaptureError(_UNCLEAR)
    return features


def _distance(a, b):
    from scaffold.voice.wakeword import dtw_distance

    if min(len(a), len(b)) < max(len(a), len(b)) * 0.68:
        return float("inf")
    return dtw_distance(a, b)


class Shortcuts:
    """Only the native dialog owns an instance. Keep two MFCC sequences per typed draft."""

    def __init__(self):
        self._lock = threading.RLock()
        self._saved = {}
        self._pending = None
        self._generation = None
        self._serial = 0

    @property
    def generation(self):
        with self._lock:
            return self._generation

    @property
    def serial(self):
        with self._lock:
            return self._serial

    def state(self):
        with self._lock:
            return len(self._saved), self._pending is not None

    def discard_pending(self):
        with self._lock:
            if self._pending:
                self._pending[1].fill(0)
                self._pending = None
                self._serial += 1
            if not self._saved:
                self._generation = None

    def clear(self):
        with self._lock:
            self.discard_pending()
            for pair in self._saved.values():
                for features in pair:
                    features.fill(0)
            self._saved.clear()
            self._generation = None
            self._serial += 1

    def accept(self, pcm, request, generation, serial):
        """Return a draft or instructions only. None as input means recall."""
        features = _features(pcm)
        try:
            with self._lock:
                if serial != self._serial or not generation or self._generation not in (None, generation):
                    raise CaptureError("Shortcut recording discarded. Reopen Trollie.")
                if request is None:
                    self.discard_pending()
                    scores = sorted((max(_distance(features, f) for f in pair), text)
                                    for text, pair in self._saved.items())
                    if (not scores or not scores[0][0] <= _MATCH
                            or len(scores) > 1 and scores[1][0] - scores[0][0] < _SEPARATION):
                        raise CaptureError("I couldn't match one shortcut confidently. Type your request or try again.")
                    return scores[0][1], "Shortcut matched. Check the editable request, then choose Review plan."

                if not request.strip() or request in self._saved or len(self._saved) >= _CAPACITY:
                    raise CaptureError("Use a new request or forget the saved shortcuts first.")
                if any(_distance(features, f) < _MATCH + _SEPARATION
                       for pair in self._saved.values() for f in pair):
                    raise CaptureError("This sounds like a saved shortcut. Try a different phrase.")
                if self._pending is None:
                    self._generation = generation
                    self._pending = request, features
                    features = None
                    return None, "Choose Repeat shortcut and say the same phrase again. Editing cancels enrollment."
                text, first = self._pending
                if request != text or not _distance(features, first) <= _MATCH:
                    self.discard_pending()
                    raise CaptureError("Those two samples did not match. Start again with a distinctive phrase.")
                self._saved[text] = (first, features)
                self._pending = features = None
                return None, "Shortcut saved until you close Trollie. Use shortcut recalls the draft for review."
        finally:
            if features is not None:
                features.fill(0)

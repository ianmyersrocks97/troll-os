"""Custom local VAD and wake-word detector. No pre-trained weights of any kind.

Charter §3.2 ("Train our own wake word": the official openWakeWord weights are CC BY-NC-SA 4.0, so none
are used, shipped or downloaded here), §3.6 / 3A (audio is P0: pure in-memory numpy, nothing persisted),
§3.7 (wake word + voice activity detection run on CPU, always loaded), M4 (no model in the VAD path).

* EnergySpectralVAD: RMS + zero-crossing rate + speech-band (80-4000 Hz) energy ratio, adaptive noise floor.
* CustomWakeWordDetector: user-enrolled MFCC templates matched by DTW. Templates live in memory only
  (P0); an optional text verifier (e.g. STT transcript check) can veto a spectral match.

Input everywhere: 16 kHz int16 mono PCM as bytes or an int16 numpy array.
HANDSFREE_LEVEL = "H3".
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional, Sequence, Union

import numpy as np

HANDSFREE_LEVEL = "H3"
SAMPLE_RATE = 16000
PCM = Union[bytes, bytearray, np.ndarray]
WAKE_PHRASES = ("hey genie", "genie")


def to_int16(pcm: PCM) -> np.ndarray:
    if isinstance(pcm, np.ndarray):
        return pcm.astype(np.int16, copy=False)
    return np.frombuffer(bytes(pcm)[: len(pcm) // 2 * 2], dtype=np.int16)


class EnergySpectralVAD:
    """Deterministic CPU voice-activity detector over 20 ms frames. Zero model calls (M4, §3.7)."""
    model_calls = 0

    def __init__(self, frame_ms: int = 20, min_rms: float = 120.0, noise_factor: float = 3.0,
                 band_ratio: float = 0.50, max_zcr: float = 0.50, hangover_frames: int = 12):
        self.frame = SAMPLE_RATE * frame_ms // 1000
        self.min_rms, self.noise_factor = min_rms, noise_factor
        self.band_ratio, self.max_zcr, self.hangover = band_ratio, max_zcr, hangover_frames
        self.noise_floor = 0.0
        freqs = np.fft.rfftfreq(self.frame, 1.0 / SAMPLE_RATE)
        self._band = (freqs >= 80) & (freqs <= 4000)
        self._window = np.hanning(self.frame)

    def frame_features(self, frame: np.ndarray) -> dict:
        x = frame.astype(np.float64)
        rms = float(np.sqrt(np.mean(x * x))) if x.size else 0.0
        zcr = float(np.mean(np.abs(np.diff(np.signbit(x).astype(np.int8))))) if x.size > 1 else 0.0
        spec = np.abs(np.fft.rfft(x * self._window[: x.size], n=self.frame)) ** 2
        ratio = float(spec[self._band].sum() / (spec.sum() + 1e-9))
        return {"rms": rms, "zcr": zcr, "band_ratio": ratio}

    def is_speech(self, frame: PCM) -> bool:
        f = self.frame_features(to_int16(frame))
        gate = max(self.min_rms, self.noise_floor * self.noise_factor)
        speech = f["rms"] >= gate and f["band_ratio"] >= self.band_ratio and f["zcr"] <= self.max_zcr
        if not speech:  # track the noise floor from non-speech frames only (slow attack)
            self.noise_floor = f["rms"] if self.noise_floor == 0.0 else 0.95 * self.noise_floor + 0.05 * f["rms"]
        return speech

    def flags(self, pcm: PCM) -> list[bool]:
        a = to_int16(pcm)
        return [self.is_speech(a[i:i + self.frame]) for i in range(0, len(a) - self.frame + 1, self.frame)]

    def segments(self, pcm: PCM) -> list[tuple[int, int]]:
        """Speech spans as (start_sample, end_sample), with a hangover so brief gaps do not split words."""
        out, start, quiet = [], None, 0
        for i, s in enumerate(self.flags(pcm)):
            if s:
                start, quiet = (i if start is None else start), 0
            elif start is not None:
                quiet += 1
                if quiet > self.hangover:
                    out.append((start * self.frame, (i - quiet + 1) * self.frame))
                    start, quiet = None, 0
        if start is not None:
            out.append((start * self.frame, (len(self.flags(pcm)) - quiet) * self.frame))
        return out

    def contains_speech(self, pcm: PCM, min_frames: int = 5) -> bool:
        return sum(self.flags(pcm)) >= min_frames

    def trim(self, pcm: PCM) -> np.ndarray:
        a = to_int16(pcm)
        segs = self.segments(a)
        return a[segs[0][0]:segs[-1][1]] if segs else a[:0]


# --------------------------------------------------------------------------- MFCC + DTW

def _mel_filterbank(n_filters: int = 26, n_fft: int = 512) -> np.ndarray:
    mel = lambda f: 2595.0 * np.log10(1.0 + f / 700.0)  # noqa: E731
    inv = lambda m: 700.0 * (10 ** (m / 2595.0) - 1.0)  # noqa: E731
    pts = inv(np.linspace(mel(100.0), mel(SAMPLE_RATE / 2 - 200.0), n_filters + 2))
    bins = np.floor((n_fft + 1) * pts / SAMPLE_RATE).astype(int)
    fb = np.zeros((n_filters, n_fft // 2 + 1))
    for i in range(1, n_filters + 1):
        l, c, r = bins[i - 1], bins[i], bins[i + 1]
        for k in range(l, c):
            fb[i - 1, k] = (k - l) / max(c - l, 1)
        for k in range(c, r):
            fb[i - 1, k] = (r - k) / max(r - c, 1)
    return fb


_FB = _mel_filterbank()
_N_MFCC = 13
_DCT = np.cos(np.pi / 26 * (np.arange(26) + 0.5)[None, :] * np.arange(_N_MFCC)[:, None])


def mfcc(pcm: PCM) -> np.ndarray:
    """(frames, 12) cepstral-mean-normalised MFCCs (c1..c12), 25 ms window / 10 ms hop. Pure numpy."""
    x = to_int16(pcm).astype(np.float64)
    if x.size < 400:
        return np.zeros((0, _N_MFCC - 1))
    x = np.append(x[0], x[1:] - 0.97 * x[:-1])
    n = 1 + (x.size - 400) // 160
    idx = np.arange(400)[None, :] + 160 * np.arange(n)[:, None]
    spec = np.abs(np.fft.rfft(x[idx] * np.hamming(400), n=512)) ** 2
    logmel = np.log(spec @ _FB.T + 1e-6)
    c = (logmel @ _DCT.T)[:, 1:]
    return c - c.mean(axis=0, keepdims=True)


def dtw_distance(a: np.ndarray, b: np.ndarray) -> float:
    """Length-normalised DTW distance between two MFCC sequences (Euclidean local cost)."""
    if len(a) == 0 or len(b) == 0:
        return float("inf")
    cost = np.sqrt(((a[:, None, :] - b[None, :, :]) ** 2).sum(-1))
    n, m = cost.shape
    acc = np.full((n + 1, m + 1), np.inf)
    acc[0, 0] = 0.0
    for i in range(1, n + 1):
        row, prev = acc[i], acc[i - 1]
        ci = cost[i - 1]
        for j in range(1, m + 1):
            row[j] = ci[j - 1] + min(prev[j], prev[j - 1], row[j - 1])
    return float(acc[n, m] / (n + m))


@dataclass
class WakeResult:
    detected: bool
    name: Optional[str]
    distance: float
    threshold: float
    verified: Optional[bool] = None
    model_calls: int = 0


class CustomWakeWordDetector:
    """User-enrolled wake phrases ("hey genie", "genie") via in-memory MFCC templates (P0, never persisted).

    `verifier(pcm) -> transcript` is an optional text/STT hook; when given, a spectral match must also
    contain the phrase's key word ("genie") in the transcript to count.
    """

    def __init__(self, threshold: float = 6.0, vad: Optional[EnergySpectralVAD] = None,
                 verifier: Optional[Callable[[np.ndarray], str]] = None):
        self.threshold = threshold
        self.vad = vad or EnergySpectralVAD()
        self.verifier = verifier
        self._templates: dict[str, list[np.ndarray]] = {}

    @property
    def enrolled(self) -> dict[str, int]:
        return {k: len(v) for k, v in self._templates.items()}

    def enroll(self, phrase: str, pcm: PCM) -> int:
        """Add a template for `phrase` from one spoken example. Returns the template count for it."""
        phrase = phrase.strip().lower()
        feats = mfcc(self.vad.trim(pcm))
        if len(feats) < 15:
            raise ValueError("enrollment audio has too little speech")
        self._templates.setdefault(phrase, []).append(feats)
        return len(self._templates[phrase])

    def clear(self) -> None:
        self._templates.clear()

    def score(self, pcm: PCM) -> tuple[Optional[str], float]:
        feats = mfcc(self.vad.trim(pcm))
        best: tuple[Optional[str], float] = (None, float("inf"))
        for phrase, temps in self._templates.items():
            for t in temps:
                if not 0.5 <= len(feats) / max(len(t), 1) <= 2.0:  # duration gate keeps DTW cheap + strict
                    continue
                d = dtw_distance(feats, t)
                if d < best[1]:
                    best = (phrase, d)
        return best

    def detect(self, pcm: PCM) -> WakeResult:
        name, dist = self.score(pcm)
        ok = name is not None and dist <= self.threshold
        verified = None
        if ok and self.verifier is not None:
            text = (self.verifier(self.vad.trim(pcm)) or "").lower()
            verified = "genie" in text
            ok = verified
        return WakeResult(ok, name if ok else None, dist, self.threshold, verified)

    def detect_name(self, pcm: bytes, rate: int = SAMPLE_RATE) -> Optional[str]:
        """Adapter for scaffold.voice.wyoming.make_wake_service."""
        return self.detect(pcm).name


def scan(detector: CustomWakeWordDetector, pcm: PCM) -> list[dict]:
    """Every activation in a finished recording, timed. Uses detect() unchanged on each speech span (HIVE-661)."""
    samples, found = to_int16(pcm), []
    for start, end in detector.vad.segments(samples):
        result = detector.detect(samples[start:end])
        if result.detected:
            found.append({"start_s": start / SAMPLE_RATE, "end_s": end / SAMPLE_RATE, "phrase": result.name,
                          "distance": round(result.distance, 3)})
    return found

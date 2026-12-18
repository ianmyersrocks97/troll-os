"""Procedural earcons: short distinct sounds, generated in memory (numpy + wave, no audio assets).

Charter §3.5 (earcons for listening, done, error, waiting on you), §3.6 / 3A (listening state is audible on
change, mic off is audible), M4 (stopped confirms a halt). No files read or written; no models.
HANDSFREE_LEVEL = "H3".
"""
from __future__ import annotations

import io
import wave

import numpy as np

HANDSFREE_LEVEL = "H3"
SAMPLE_RATE = 16000

# name -> list of (frequency_hz, seconds); gaps are encoded as frequency 0.
EARCONS: dict[str, list[tuple[float, float]]] = {
    "listening": [(660.0, 0.07), (880.0, 0.09)],                 # rising pair
    "done": [(660.0, 0.07), (880.0, 0.07), (1100.0, 0.12)],      # rising triad
    "error": [(300.0, 0.12), (0.0, 0.03), (220.0, 0.2)],         # low falling buzz
    "waiting_confirm": [(740.0, 0.08), (0.0, 0.05), (740.0, 0.08)],  # double pip
    "mic_off": [(880.0, 0.07), (587.0, 0.09), (392.0, 0.14)],    # falling triad
    "stopped": [(500.0, 0.05), (250.0, 0.12)],                    # short drop
}


def earcon_pcm(name: str) -> np.ndarray:
    if name not in EARCONS:
        raise KeyError(f"unknown earcon {name!r}; choose from {sorted(EARCONS)}")
    parts = []
    for freq, secs in EARCONS[name]:
        t = np.arange(int(SAMPLE_RATE * secs)) / SAMPLE_RATE
        env = np.minimum(1.0, np.minimum(t, secs - t) / 0.01).clip(0.0)
        wave_ = np.sin(2 * np.pi * freq * t) if freq else np.zeros_like(t)
        parts.append(0.35 * env * wave_)
    return (np.concatenate(parts) * 32767).astype(np.int16)


def earcon_wav(name: str) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(earcon_pcm(name).tobytes())
    return buf.getvalue()

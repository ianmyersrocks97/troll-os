"""An offline instrument for the CPU-only image. Original, deterministic stereo studies."""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from scaffold.coordinator.genie_actions import ActionError

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
RATE = 44100
MODES = {
    "gentle": (50, (0, 2, 4, 7, 9), (0, 4, 2, 1)),
    "dark": (43, (0, 3, 5, 7, 10), (0, 1, -2, -1)),
    "upbeat": (53, (0, 2, 4, 7, 11), (0, 2, 4, 1)),
    "dreamy": (48, (0, 2, 5, 7, 9), (0, 3, -1, 2)),
}


def compose(p, out: Path, stop):
    """Strike damped sine partials, a picked low voice and brushed percussion on a beat grid."""
    base, scale, progression = MODES[p["mood"]]
    length, beat = round(RATE * p["seconds"]), 60 / p["bpm"]
    rng = np.random.default_rng(311 * base + p["bpm"])
    mix = np.zeros((length, 2), np.float32)

    def voice(degree, start, duration, gain, pan, bass=False):
        at = int(RATE * start)
        count = min(length - at, round(duration * RATE))
        if count <= 0:
            return
        octave, index = divmod(degree, len(scale))
        hz = 440 * 2 ** ((base + scale[index] + 12 * octave - 69) / 12)
        time = np.arange(count) / RATE
        phase = 2 * np.pi * time * hz
        env = (1 - np.exp(-time * (90 if bass else 225))) * np.exp(-time * (3.1 if bass else 1.73))
        env *= np.minimum(1., (count - np.arange(count)) / (.04 * RATE))
        sample = np.sin(phase + (.4 if bass else .22) * np.sin(2.002 * phase) * np.exp(-time * 6.))
        sample += .22 * np.sin(2.004 * phase) * np.exp(-time * 2.)
        sample += .13 * np.sin(3.01 * phase) * np.exp(-time * 4.)
        if not bass:
            sample += .11 * np.sin(4.01 * phase) * np.exp(-time * 3.)
        mix[at:at+count] += ((gain * env * sample)[:, None] * np.sqrt([1.-pan, pan])).astype(np.float32)

    rhythm = [0, 3, 5, 7, 10, 14] if p["mood"] != "upbeat" else [0, 2, 3, 6, 8, 9, 11, 14]
    for bar in range(int(p["seconds"] / (4 * beat)) + 1):
        if stop():
            raise ActionError("Music stopped before export.")
        root = progression[bar % len(progression)]
        start = bar * 4 * beat
        voice(root - 5, start, 2.3 * beat, .4, .46, True)
        voice(root - 2, start + 2.5 * beat, 1.45 * beat, .25, .49, True)
        for tick, degree in zip(rhythm, rng.choice([0, 2, 3, 5, 6, 7, 9], len(rhythm))):
            note = root + int(degree) + 3
            voice(note, start + tick * beat / 4., min(2., beat * 3.), .22, float(rng.uniform(.21, .79)))
        if p["mood"] in ("upbeat", "dark"):
            for tick in (0, 2, 4, 6):
                at = int((start + tick * beat / 2) * RATE)
                count = min(int(RATE * .19), length - at)
                if count < 1:
                    continue
                time = np.arange(count) / RATE
                drum = (.32 * np.sin(2*np.pi*(48*time+.9*(1-np.exp(-48*time)))) * np.exp(-time*27)
                        if tick % 4 == 0 else .06 * rng.standard_normal(count) * np.exp(-time*40))
                mix[at:at+count] += drum[:, None]
    delay = round(beat * .75 * RATE)
    if delay < length:
        mix[delay:] += .17 * mix[:-delay, ::-1]
    fade = np.linspace(0., 1., min(length//6, RATE//4))[:, None]
    mix[-len(fade):] *= fade[::-1]
    peak = float(np.max(np.abs(mix)))
    if not np.isfinite(peak) or peak < .001:
        raise ActionError("The instrument returned no audio.")
    dest = out / "study.wav"
    with wave.open(str(dest), "wb") as track:
        track.setparams((2, 2, RATE, length, "NONE", "not compressed"))
        track.writeframes(np.rint(mix * (29000 / peak)).astype("<i2").tobytes())
    with wave.open(str(dest), "rb") as track:
        if track.getnframes() != length or track.getnchannels() != 2 or track.getframerate() != RATE:
            raise ActionError("The exported track failed verification.")
    return dest

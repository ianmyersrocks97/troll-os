"""HIVE-661..662: measure the existing wake-phrase gate and barge-in gate on supplied recordings.

Uses scaffold.voice.wakeword and barge_in on private objects. The live voice
session, its thresholds and its templates are not read or changed. Nothing opens
a microphone or speaker.
"""
from __future__ import annotations

import json

from .core import Blocked, Tool
from .media_audio import change_rate, sound
from .productivity_base import report

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
RATE = 16000


def _ask(condition, message):
    if not condition:
        raise Blocked(message)


def _pcm(root, name, what, *, quiet_ok=False):
    """16 kHz int16 mono, the only form the voice code takes."""
    import numpy as np
    _ask(isinstance(name, str), f"Attach {what}.")
    samples, rate = sound(root, name)
    mono = change_rate(samples.mean(axis=1), rate, RATE)
    _ask(quiet_ok or float(abs(mono).max()) > 1e-3, f"{what[0].upper() + what[1:]} is silent.")
    return (np.clip(mono, -1, 1) * 32767).astype("int16")


def _wake_run(d, root):
    from scaffold.voice.wakeword import CustomWakeWordDetector, scan
    names = d.get("examples")
    _ask(type(names) is list and 1 <= len(names) <= 8, "Attach one to eight recordings of the wake phrase.")
    threshold = d.get("threshold", 6.0)
    _ask(type(threshold) in (int, float) and 1 <= threshold <= 20, "Set threshold between 1 and 20.")
    detector = CustomWakeWordDetector(threshold=float(threshold))
    for name in names:
        clip = _pcm(root, name, "the wake phrase example")
        try:
            detector.enroll("wake phrase", clip)
        except ValueError:
            raise Blocked("The wake phrase example has too little speech.") from None
    stream = _pcm(root, d.get("audio"), "the recording")
    events, seconds = scan(detector, stream), len(stream) / RATE
    out = {"events": events, "threshold": float(threshold), "seconds": round(seconds, 3), "scored": None,
           "note": "Matches the sound of your examples only. The live wake word is not changed."}
    if "expected_s" in d:
        expected = d["expected_s"]
        _ask(type(expected) is list and len(expected) <= 1000 and all(type(t) in (int, float) and 0 <= t <= seconds
             for t in expected), "Give expected_s as the start times, in seconds, of the intended phrases.")
        hit = [t for t in expected if any(e["start_s"] - .5 <= t <= e["end_s"] for e in events)]
        false = [e for e in events if not any(e["start_s"] - .5 <= t <= e["end_s"] for t in expected)]
        out["scored"] = {"intended": len(expected), "missed_s": [t for t in expected if t not in hit],
                         "false_wakes": len(false), "false_wakes_per_hour": round(len(false) * 3600 / seconds, 2)}
    return {"files": [report(root, "wake-events", out)]}


def _pause_run(d, root):
    from scaffold.voice.barge_in import measure_interruption
    frames = d.get("barge_frames", 6)
    _ask(type(frames) is int and 1 <= frames <= 100, "Set barge_frames between 1 and 100.")
    heard = measure_interruption(_pcm(root, d.get("mic"), "the microphone recording").tobytes(),
                                 barge_frames=frames)
    echo = None
    if "playback_only" in d:
        pause = measure_interruption(_pcm(root, d["playback_only"], "the playback-only recording",
                                          quiet_ok=True).tobytes(),
                                     barge_frames=frames)
        echo = {"pause_at_s": pause, "trips_the_gate": pause is not None}
    return {"files": [report(root, "interruption", {
        "proposed_pause": None if heard is None else {"at_s": heard}, "barge_frames": frames, "playback_only": echo,
        "note": "A proposal only. The gate hears sound energy, not who is speaking; echo must be removed first."})]}


# --- independent checks: their own loudness and spectrum reading of the same files ---
def _read(result, root):
    return json.loads((root / result["files"][0]).read_text(encoding="utf-8"))


def _raw(root, name):
    import numpy as np
    import soundfile as sf
    samples, rate = sf.read(root / name, dtype="float64", always_2d=True)
    mono = samples.mean(axis=1)
    if rate != RATE:
        mono = np.interp(np.arange(int(len(mono) * RATE / rate)) / RATE, np.arange(len(mono)) / rate, mono)
    return mono * 32767


def _bursts(x):
    """(start, end) samples of loud stretches, joined over gaps up to a quarter second."""
    import numpy as np
    loud = np.sqrt((x[:len(x) // 320 * 320].reshape(-1, 320) ** 2).mean(axis=1)) > 200
    out = []
    for i in np.flatnonzero(loud):
        if out and i - out[-1][1] <= 12:
            out[-1][1] = i + 1
        else:
            out.append([i, i + 1])
    return [(int(a) * 320, int(b) * 320) for a, b in out]


def _shape(x):
    """A 40 step log spectrum picture of one burst, unit length."""
    import numpy as np
    parts = np.array([x[i:i + 512] * np.hanning(512) for i in np.linspace(0, len(x) - 512, 40).astype(int)])
    picture = np.log(np.abs(np.fft.rfft(parts, axis=1))[:, :128] + 100)
    picture -= picture.mean()
    return picture / (np.linalg.norm(picture) + 1e-12)


def _wake_check(d, result, root):
    out, stream = _read(result, root), _raw(root, d["audio"])
    examples = [_shape(x[a:b]) for x in (_raw(root, n) for n in d["examples"])
                for a, b in _bursts(x)[:1] if b - a >= 512]
    hit = []
    for a, b in _bursts(stream):
        events = [e for e in out["events"] if e["start_s"] < b / RATE and e["end_s"] > a / RATE]
        alike = max((float((_shape(stream[a:b]) * e).sum()) for e in examples), default=0) if b - a >= 512 else 0
        if alike > .97 and not events or events and alike < .3:
            return False
        hit += events
    if any(e not in hit or e["distance"] > out["threshold"] for e in out["events"]):
        return False
    if "expected_s" not in d:
        return out["scored"] is None
    spans = [(e["start_s"] - .5, e["end_s"]) for e in out["events"]]
    missed = [t for t in d["expected_s"] if not any(a <= t <= b for a, b in spans)]
    false = sum(not any(a <= t <= b for t in d["expected_s"]) for a, b in spans)
    return (out["scored"]["missed_s"] == missed and out["scored"]["false_wakes"] == false
            and abs(out["scored"]["false_wakes_per_hour"] - false * 3600 * RATE / len(stream)) < .5)


def _pause_check(d, result, root):
    import numpy as np
    out = _read(result, root)
    frames = d.get("barge_frames", 6)

    def agrees(name, at):
        x = _raw(root, name)
        rows = x[:len(x) // 320 * 320].reshape(-1, 320)
        rms = np.sqrt((rows ** 2).mean(axis=1))
        if at is not None:
            end = round(at / .02)
            return end >= frames and bool((rms[end - frames:end] >= 110).all())
        # no pause: no long stretch that is plainly loud, voiced-band sound
        flips = (np.diff(np.signbit(rows), axis=1) != 0).mean(axis=1)
        run = 0
        for loud in (rms >= 1500) & (flips > .02) & (flips < .25):
            run = run + 1 if loud else 0
            if run >= frames + 6:
                return False
        return True

    echo = out["playback_only"]
    if ("playback_only" in d) != (echo is not None):
        return False
    if echo and (echo["trips_the_gate"] != (echo["pause_at_s"] is not None)
                 or not agrees(d["playback_only"], echo["pause_at_s"])):
        return False
    return agrees(d["mic"], out["proposed_pause"] and out["proposed_pause"]["at_s"])


# --- examples: synthetic tones standing in for speech ---
def _voice(tones, seconds=.15):
    import numpy as np
    t = np.arange(int(RATE * seconds)) / RATE
    return np.concatenate([.3 * np.sin(2 * np.pi * f * t) + .1 * np.sin(2 * np.pi * 2.7 * f * t) for f in tones])


def _save(root, name, *parts):
    import numpy as np
    import soundfile as sf
    sf.write(root / name, np.concatenate(parts), RATE, subtype="PCM_16")
    return name


def _gap(seconds=.8):
    import numpy as np
    return np.zeros(int(RATE * seconds))


_PHRASE, _OTHER = (300, 900, 500, 1400), (2200, 250, 1800, 350)


def _wake_example(root):
    return {"examples": [_save(root, "phrase.wav", _gap(.2), _voice(_PHRASE), _gap(.2))],
            "audio": _save(root, "stream.wav", _gap(), _voice(_PHRASE), _gap(), _voice(_OTHER), _gap()),
            "expected_s": [.8]}


def _pause_example(root):
    return {"mic": _save(root, "mic.wav", _gap(1), _voice(_PHRASE), _gap()),
            "playback_only": _save(root, "playback.wav", _gap(1), .01 * _voice(_OTHER), _gap())}


TOOLS = [
    Tool(661, _wake_run, _wake_example, _wake_check, scope="bounded",
         limits="Matches one to eight supplied examples in a supplied recording of up to five minutes. No trained "
                "model; miss and false wake rates hold only for your recordings. The live wake word is unchanged.",
         aliases=("wake phrase gate",)),
    Tool(662, _pause_run, _pause_example, _pause_check, scope="bounded",
         limits="Replays a supplied recording through the live barge-in gate and proposes a pause. Echo removal is "
                "not included, and the gate cannot tell who is speaking. Live playback is unchanged.",
         aliases=("interruption handling",)),
]

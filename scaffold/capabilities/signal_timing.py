"""HIVE-636..640: timing questions about supplied sensor samples, answered with SciPy.

Input is {"signals": <object or attached JSON file>}, or {"audio": file} for 638.
Nothing is read from a sensor or microphone and nothing is changed.
"""
from __future__ import annotations

import json
import math

from .core import Blocked, Tool
from .media_audio import sound
from .productivity_base import load, report

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MAX_SAMPLES = 100_000


def _ask(condition, message):
    if not condition:
        raise Blocked(message)


def _signals(d, root):
    _ask(type(d) is dict and d.get("signals") not in (None, "", {}), "Give the signals to measure.")
    s = load(root, d["signals"]) if isinstance(d["signals"], str) else d["signals"]
    _ask(type(s) is dict, "The signals file must hold one object with named lists.")
    return s


def _series(s, name, least, *, moving=True):
    values = s.get(name)
    _ask(type(values) is list and least <= len(values) <= MAX_SAMPLES
         and all(type(v) in (int, float) and math.isfinite(v) for v in values),
         f"Give {name} as {least} to {MAX_SAMPLES} numbers.")
    _ask(not moving or max(values) > min(values), f"{name} is flat, so there is nothing to measure.")
    return values


def _number(s, name, low, high, default=None):
    value = s.get(name, default)
    _ask(type(value) in (int, float) and low <= value <= high, f"Give {name} between {low} and {high}.")
    return value


def _pair(s, first, second, least):
    a, b = _series(s, first, least), _series(s, second, least)
    _ask(len(a) == len(b), f"{first} and {second} must cover the same samples on one clock.")
    return a, b


def _out(root, name, data):
    return {"files": [report(root, name, data)]}


def _delay_run(d, root):
    import numpy as np
    from scipy.signal import correlate, correlation_lags
    s = _signals(d, root)
    rate = _number(s, "rate_hz", 1, 100_000)
    motion, events = _pair(s, "motion", "events", 8)
    a, b = np.array(motion, float), np.array(events, float)
    a, b = a - a.mean(), b - b.mean()
    lags = correlation_lags(len(b), len(a))
    score = correlate(b, a) / (np.linalg.norm(a) * np.linalg.norm(b))
    reach = int(_number(s, "max_delay_s", 0, 60, 1) * rate)
    keep = np.abs(lags) <= reach
    best = int(np.argmax(score[keep]))
    lag, peak = int(lags[keep][best]), float(score[keep][best])
    _ask(peak >= .3, "The two signals do not match well enough to name a delay.")
    return _out(root, "gesture-delay", {
        "delay_ms": lag * 1000 / rate, "delay_samples": lag, "match": round(peak, 3),
        "sample_ms": 1000 / rate, "note": "Positive means the events come after the motion."})


def _drift_run(d, root):
    from scipy.stats import linregress
    s = _signals(d, root)
    ref, dev = _series(s, "reference_s", 2), _series(s, "device_s", 2, moving=False)
    _ask(len(ref) == len(dev), "List the same taps for both clocks.")
    _ask(all(b > a for a, b in zip(ref, ref[1:])) and ref[-1] - ref[0] >= 1,
         "Reference taps must be in order and span at least one second.")
    offsets = [(b - a) * 1000 for a, b in zip(ref, dev)]
    fit = linregress(ref, offsets)
    return _out(root, "clock-drift", {
        "drift_ms_per_minute": round(float(fit.slope) * 60, 4),
        "offset_ms_at_first_tap": round(float(fit.intercept + fit.slope * ref[0]), 4),
        "largest_miss_ms": round(max(abs(o - fit.intercept - fit.slope * t) for t, o in zip(ref, offsets)), 4),
        "taps": len(ref)})


def _audio(d, root):
    samples, rate = sound(root, d.get("audio"))
    mono = samples.mean(axis=1)
    _ask(len(mono) >= 4 * rate, "Give at least four seconds of idle recording.")
    _ask(float(abs(mono).max()) > 1e-4, "The recording is silent, so there is no interference to find.")
    return mono, rate


def _interference_run(d, root):
    import numpy as np
    from scipy.signal import find_peaks, welch
    mono, rate = _audio(d, root)
    hz, power = welch(mono, rate, nperseg=rate)  # one-second windows: 1 Hz bins
    db = 10 * np.log10(power + 1e-20)
    floor = float(np.median(db))
    peaks, _ = find_peaks(db, height=floor + 15, distance=3)
    top = sorted(peaks, key=lambda i: -db[i])[:5]
    return _out(root, "interference", {
        "bands": [{"hz": float(hz[i]), "db_above_floor": round(float(db[i] - floor), 1)} for i in top],
        "bin_hz": float(hz[1]), "seconds": round(len(mono) / rate, 2),
        "note": "A peak shows a steady frequency. It does not identify the source."})


def _coherence_run(d, root):
    import numpy as np
    from scipy.signal import coherence
    s = _signals(d, root)
    rate = _number(s, "rate_hz", 1, 100_000)
    a, b = _pair(s, "a", "b", 256)
    size = min(256, len(a) // 8)
    hz, value = coherence(np.array(a, float), np.array(b, float), rate, nperseg=size)
    bands, open_band = [], False
    for f, c in zip(hz[1:], value[1:]):  # the constant bin says nothing about vibration
        if c >= .6:
            if not open_band:
                bands.append({"low_hz": float(f), "high_hz": float(f), "peak_coherence": 0.0, "peak_hz": 0.0})
            bands[-1]["high_hz"] = float(f)
            if c > bands[-1]["peak_coherence"]:
                bands[-1].update(peak_coherence=round(float(c), 4), peak_hz=float(f))
        open_band = bool(c >= .6)
    return _out(root, "shared-vibration", {
        "bands": bands, "window_samples": size, "windows": (len(a) - size) // (size - size // 2) + 1,
        "note": "Both streams move together in these bands. That does not show that one causes the other."})


def _trigger_run(d, root):
    import numpy as np
    from scipy.signal import find_peaks
    s = _signals(d, root)
    rate = _number(s, "rate_hz", 1, 100_000)
    envelope = np.array(_series(s, "envelope", 3), float)
    _ask(envelope.min() >= 0, "An envelope has no negative values.")
    debounce = _number(s, "debounce_ms", 1, 5000, 80)
    level = _number(s, "level", .05, .95, .3) * envelope.max()
    peaks, _ = find_peaks(np.r_[0, envelope, 0], height=level, prominence=level / 2)
    times = [float(i - 1) / rate for i in peaks]
    gaps = [(b - a) * 1000 for a, b in zip(times, times[1:])]
    return _out(root, "double-trigger", {
        "peaks": [{"time_s": t, "height": float(envelope[i - 1])} for t, i in zip(times, peaks)],
        "spacing_ms": [round(g, 3) for g in gaps],
        "suspected_pairs": [{"first_s": a, "second_s": b, "gap_ms": round(g, 3)}
                            for a, b, g in zip(times, times[1:], gaps) if g <= debounce],
        "debounce_ms": debounce, "level": float(level),
        "note": "A close second peak may be an echo, a bounce or a real second hit."})


# --- independent checks: plain NumPy on the same input, no SciPy ---
def _read(result, root):
    return json.loads((root / result["files"][0]).read_text(encoding="utf-8"))


def _again(d, root):
    s = d["signals"]
    return json.loads((root / s).read_text(encoding="utf-8-sig")) if isinstance(s, str) else s


def _delay_check(d, result, root):
    import numpy as np
    s, out = _again(d, root), _read(result, root)
    a, b = np.array(s["motion"], float), np.array(s["events"], float)
    a, b = a - a.mean(), b - b.mean()
    reach = min(int(s.get("max_delay_s", 1) * s["rate_hz"]), len(a) - 1)
    size = 2 * len(a)
    full = np.fft.irfft(np.conj(np.fft.rfft(a, size)) * np.fft.rfft(b, size), size)  # index k: b lags a by k
    best = max(range(-reach, reach + 1), key=lambda k: full[k])
    return (abs(out["delay_samples"] - best) <= 1
            and math.isclose(out["delay_ms"], out["delay_samples"] * 1000 / s["rate_hz"], abs_tol=1e-6))


def _drift_check(d, result, root):
    s, out = _again(d, root), _read(result, root)
    x, y = s["reference_s"], [(b - a) * 1000 for a, b in zip(s["reference_s"], s["device_s"])]
    mx, my = sum(x) / len(x), sum(y) / len(y)
    slope = sum((a - mx) * (b - my) for a, b in zip(x, y)) / sum((a - mx) ** 2 for a in x)
    return (out["taps"] == len(x) and math.isclose(out["drift_ms_per_minute"], slope * 60, abs_tol=1e-3)
            and math.isclose(out["offset_ms_at_first_tap"], my + slope * (x[0] - mx), abs_tol=1e-3))


def _interference_check(d, result, root):
    import numpy as np
    import soundfile as sf
    out = _read(result, root)
    samples, rate = sf.read(root / d["audio"], dtype="float64", always_2d=True)
    mono = samples.mean(axis=1)
    mono = mono[:len(mono) // rate * rate].reshape(-1, rate)
    mono = mono - mono.mean(axis=1, keepdims=True)
    power = (np.abs(np.fft.rfft(mono * np.hanning(rate), axis=1)) ** 2).mean(axis=0)
    db = 10 * np.log10(power + 1e-20)
    above = db - np.median(db)
    if not out["bands"]:
        return above[1:].max() < 20
    strongest = int(np.argmax(above[1:])) + 1
    return (any(abs(band["hz"] - strongest) <= 1 for band in out["bands"])
            and all(above[max(0, int(band["hz"]) - 1):int(band["hz"]) + 2].max() >= 10 for band in out["bands"]))


def _coherence_check(d, result, root):
    import numpy as np
    s, out = _again(d, root), _read(result, root)
    size = out["window_samples"]
    window = .5 - .5 * np.cos(2 * np.pi * np.arange(size) / size)

    def spectra(values):
        x = np.array(values, float)
        parts = np.array([x[i:i + size] for i in range(0, len(x) - size + 1, size - size // 2)])
        return np.fft.rfft((parts - parts.mean(axis=1, keepdims=True)) * window, axis=1)

    a, b = spectra(s["a"]), spectra(s["b"])
    mine = np.abs((np.conj(a) * b).mean(axis=0)) ** 2 / (
        (np.abs(a) ** 2).mean(axis=0) * (np.abs(b) ** 2).mean(axis=0) + 1e-30)
    hz = np.arange(len(mine)) * s["rate_hz"] / size
    inside = [any(r["low_hz"] <= f <= r["high_hz"] for r in out["bands"]) for f in hz]
    return (out["windows"] == len(a)
            and all(mine[int(round(r["peak_hz"] * size / s["rate_hz"]))] >= .55 for r in out["bands"])
            and all(inside[i] for i in range(1, len(mine)) if mine[i] >= .65))


def _trigger_check(d, result, root):
    s, out = _again(d, root), _read(result, root)
    env, rate = s["envelope"], s["rate_hz"]
    level = s.get("level", .3) * max(env)
    marks = [round(p["time_s"] * rate) for p in out["peaks"]]
    if any(env[i] < level or env[i] < max(env[max(0, i - 1):i + 2]) for i in marks):
        return False
    start, best = None, []
    for i, v in enumerate(env + [0]):
        if v >= level and start is None:
            start = i
        elif v < level and start is not None:
            run = env[start:i]
            best.append((start, i, max(run)))
            start = None
    # every stretch above the level holds a reported peak of its own height
    if not all(any(a <= m < b and env[m] == top for m in marks) for a, b, top in best):
        return False
    times = [m / rate for m in marks]
    want = [(a, b) for a, b in zip(times, times[1:]) if (b - a) * 1000 <= s.get("debounce_ms", 80) + 1e-9]
    return want == [(p["first_s"], p["second_s"]) for p in out["suspected_pairs"]]


# --- examples ---
def _pulse(n, start, width=5):
    return [1.0 if start <= i < start + width else 0.0 for i in range(n)]


def _delay_example(root):
    return {"signals": {"rate_hz": 100, "motion": _pulse(300, 50), "events": _pulse(300, 62)}}


def _drift_example(root):
    ref = [0, 150, 300, 450, 600]
    return {"signals": {"reference_s": ref, "device_s": [t + .2 + t * .00005 for t in ref]}}


def _interference_example(root):
    import numpy as np
    import soundfile as sf
    t = np.arange(8000 * 8) / 8000
    noise = np.random.default_rng(1).normal(0, .01, len(t))
    sf.write(root / "idle.wav", .2 * np.sin(2 * np.pi * 60 * t) + noise, 8000, subtype="PCM_16")
    return {"audio": "idle.wav"}


def _coherence_example(root):
    import numpy as np
    rng = np.random.default_rng(2)
    shared = np.sin(2 * np.pi * 12.5 * np.arange(2048) / 100)
    return {"signals": {"rate_hz": 100, "a": (shared + rng.normal(0, .5, 2048)).round(4).tolist(),
                        "b": (shared + rng.normal(0, .5, 2048)).round(4).tolist()}}


def _trigger_example(root):
    env = [0.0] * 400
    for i, height in ((50, 1.0), (55, .6), (250, .9)):  # 50 ms apart, then far away
        env[i] = height
    return {"signals": {"rate_hz": 100, "envelope": env, "debounce_ms": 80}}


_BOUND = f"Reads at most {MAX_SAMPLES} samples you supply. It reads no live sensor."

TOOLS = [
    Tool(636, _delay_run, _delay_example, _delay_check, scope="bounded",
         limits=_BOUND + " Both signals must share one clock and rate; accuracy is one sample.",
         aliases=("gesture response delay",)),
    Tool(637, _drift_run, _drift_example, _drift_check, scope="bounded",
         limits=_BOUND + " Fits one straight line through your taps; jumps are not separated from drift.",
         aliases=("clock drift estimate",)),
    Tool(638, _interference_run, _interference_example, _interference_check, scope="bounded",
         limits="Reads one supplied idle recording of 4 to 300 seconds. 1 Hz bins, up to five peaks at least 15 dB "
                "above the floor. It does not identify a source.", aliases=("persistent interference finder",)),
    Tool(639, _coherence_run, _coherence_example, _coherence_check, scope="bounded",
         limits=_BOUND + " Needs 256 or more samples of each stream. Coherence is not cause.",
         aliases=("shared vibration check",)),
    Tool(640, _trigger_run, _trigger_example, _trigger_check, scope="bounded",
         limits=_BOUND + " Takes an envelope, not raw audio. A suspected pair is not a proven echo.",
         aliases=("double trigger audit",)),
]

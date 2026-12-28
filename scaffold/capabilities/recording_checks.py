"""HIVE-631..635: look for faults in a supplied recording with FFmpeg's own detectors.

Each tool reads one finished file, writes one JSON report and changes nothing.
Nothing is captured from a camera, microphone, screen or OBS.
"""
from __future__ import annotations

from collections import Counter
from fractions import Fraction
import json

from .core import Blocked, Tool
from .media_base import _VIDEO, ffmpeg, local_input, probe_file, source
from .productivity_base import report

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MAX_SECONDS = 180
_PCM = (".wav", ".flac")


def _ask(condition, message):
    if not condition:
        raise Blocked(message)


def _setting(d, name, default, low, high):
    value = d.get(name, default)
    _ask(type(value) in (int, float) and low <= value <= high, f"Set {name} between {low} and {high}.")
    return value


def _video(root, name):
    path = source(root, name, _VIDEO)
    seconds, video, _ = probe_file(path)
    _ask(video and seconds <= MAX_SECONDS, f"Choose a video of at most {MAX_SECONDS} seconds.")
    width, height = int(video["width"]), int(video["height"])
    _ask(16 <= width and 16 <= height and width * height <= 1920 * 1920, "Choose a video from 16 px up to 1080p.")
    return path, {"seconds": seconds, "width": width, "height": height,
                  "fps": float(Fraction(video.get("avg_frame_rate", "0/1"))) or 25.0}


def _measure(path, filters, kind="v"):
    """One dict of detector metadata per frame that carries any, with its time."""
    printer = ("a" if kind == "a" else "") + "metadata=mode=print:file=-"
    text = ffmpeg(*local_input(path), "-map", f"0:{kind}:0", f"-{kind}f", f"{filters},{printer}",
                  "-f", "null", "-", timeout=180).decode("utf-8", "replace")
    frames = []
    for line in text.splitlines():
        if line.startswith("frame:"):
            frames.append({"time": float(line.rsplit("pts_time:", 1)[1])})
        elif "=" in line and frames:
            name, value = line.split("=", 1)
            frames[-1][name] = value
    return frames


def _intervals(frames, start_key, end_key, seconds):
    out = []
    for frame in frames:
        if start_key in frame:
            out.append([max(0.0, float(frame[start_key])), None])
        if end_key in frame and out and out[-1][1] is None:
            out[-1][1] = float(frame[end_key])
    return [{"start": round(a, 3), "end": round(seconds if b is None else b, 3)} for a, b in out]


def _out(root, name, data):
    return {"files": [report(root, name, data)]}


def _freeze_run(d, root):
    path, info = _video(root, d.get("video"))
    least = _setting(d, "min_seconds", 2, .2, 60)
    noise = _setting(d, "noise_db", -60, -90, -20)
    frames = _measure(path, f"freezedetect=n={noise}dB:d={least}")
    return _out(root, "frozen-feed", {
        "frozen": _intervals(frames, "lavfi.freezedetect.freeze_start", "lavfi.freezedetect.freeze_end",
                             info["seconds"]),
        "min_seconds": least, "analysis_frame_seconds": round(1 / info["fps"], 4),
        "note": "A still picture can be intended, such as a title card."})


def _black_run(d, root):
    path, info = _video(root, d.get("video"))
    least = _setting(d, "min_seconds", .5, .1, 60)
    allowed = d.get("approved", [])
    _ask(type(allowed) is list and len(allowed) <= 100 and all(
        type(a) is list and len(a) == 2 and all(type(x) in (int, float) for x in a) and 0 <= a[0] < a[1]
        for a in allowed), "List approved fades as [start, end] seconds.")
    slack = 1 / info["fps"]
    rows = _intervals(_measure(path, f"blackdetect=d={least}:pix_th=0.10:pic_th=0.98"),
                      "lavfi.black_start", "lavfi.black_end", info["seconds"])
    for row in rows:
        row["approved"] = any(a - slack <= row["start"] and row["end"] <= b + slack for a, b in allowed)
    return _out(root, "blackout-log", {"black": rows, "alerts": [r for r in rows if not r["approved"]],
                                       "min_seconds": least})


def _dropout_run(d, root):
    names = d.get("tracks")
    _ask(type(names) is list and 1 <= len(names) <= 8 and all(isinstance(n, str) for n in names)
         and len(set(names)) == len(names), "Give one to eight separate microphone tracks.")
    level = _setting(d, "level_db", -50, -90, -20)
    least = _setting(d, "min_seconds", .5, .1, 60)
    tracks = []
    for name in names:
        path = source(root, name, _PCM)
        seconds, _, audio = probe_file(path)
        _ask(audio and seconds <= 1800, "Each track must be a WAV or FLAC file of at most 30 minutes.")
        quiet = _intervals(_measure(path, f"silencedetect=n={level}dB:d={least}", "a"),
                           "lavfi.silence_start", "lavfi.silence_end", seconds)
        _ask(not (len(quiet) == 1 and quiet[0]["start"] < .05 and quiet[0]["end"] > seconds - .05),
             f"{name} is silent from start to end. Check that it is the right track.")
        tracks.append({"track": name, "seconds": round(seconds, 3), "candidates": quiet})
    for row in tracks:
        for gap in row["candidates"]:
            gap["other_tracks_active"] = sorted(
                other["track"] for other in tracks if other is not row and gap["start"] < other["seconds"]
                and not any(q["start"] <= gap["start"] + .05 and gap["end"] - .05 <= q["end"]
                            for q in other["candidates"]))
    return _out(root, "mic-dropouts", {"tracks": tracks, "level_db": level, "label":
                "Candidates only. Low level can be a pause, a mute or a fault."})


def _border_run(d, root):
    path, info = _video(root, d.get("video"))
    rate = min(2.0, 40 / info["seconds"])
    frames = _measure(path, f"fps={rate:.6f},cropdetect=limit=24:round=2:skip=0:reset=1")
    boxes = [tuple(int(f[f"lavfi.cropdetect.{k}"]) for k in "xywh") for f in frames if "lavfi.cropdetect.w" in f]
    _ask(boxes, "No picture area was found. The frames are black.")
    _ask(any(w > 0 and h > 0 for _, _, w, h in boxes), "No picture area was found. The frames are black.")
    common, count = Counter(boxes).most_common(1)[0]
    steady = all(w > 0 and h > 0 and all(abs(a - b) <= 2 for a, b in zip((x, y, w, h), common))
                 for x, y, w, h in boxes)
    x, y, w, h = common
    return _out(root, "capture-border", {
        "active": {"x": x, "y": y, "width": w, "height": h} if steady else None,
        "padding": {"left": x, "top": y, "right": info["width"] - x - w,
                    "bottom": info["height"] - y - h} if steady else None,
        "frames_sampled": len(boxes), "frames_agreeing": count,
        "note": "Proposal only, nothing is cropped." if steady
        else "The estimates vary between frames, so no crop is proposed."})


def _interlace_run(d, root):
    path, _ = _video(root, d.get("video"))
    seen = Counter(f.get("lavfi.idet.multiple.current_frame") for f in _measure(path, "idet"))
    counts = {k: seen[k] for k in ("tff", "bff", "progressive", "undetermined")}
    total = sum(counts.values())
    _ask(total >= 5, "The clip is too short to judge. Give at least five frames.")
    woven, plain = counts["tff"] + counts["bff"], counts["progressive"]
    verdict = ("interlaced" if woven >= .8 * total else
               "progressive" if plain >= .8 * total and woven <= .05 * total else "uncertain")
    return _out(root, "interlace-triage", {
        "verdict": verdict, "counts": counts, "frames": total, "keep_for_review": verdict == "uncertain",
        "note": "Still or flat footage cannot show field order."})


# --- independent checks: decode the raw pixels or samples and look again, without the detectors ---
def _read(result, root):
    return json.loads((root / result["files"][0]).read_text(encoding="utf-8"))


def _gray(path, width, height, before=""):
    import numpy as np
    raw = ffmpeg(*local_input(path), "-map", "0:v:0", "-vf", f"{before}scale={width}:{height}:flags=area,format=gray",
                 "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1", timeout=180)
    return np.frombuffer(raw, "uint8").reshape(-1, height, width)


def _runs(flags):
    """(first, last+1) of every run of true values."""
    import numpy as np
    edges = np.flatnonzero(np.diff(np.r_[False, flags, False].astype("int8")))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def _covered(a, b, rows, slack):
    return any(r["start"] - slack <= a and b <= r["end"] + slack for r in rows)


def _freeze_check(d, result, root):
    path, info = _video(root, d["video"])
    out, step, fps = _read(result, root), 1 / info["fps"], info["fps"]
    frames = _gray(path, 160, 90).astype("float32")
    moved = abs(frames[1:] - frames[:-1]).mean(axis=(1, 2)) / 255  # moved[i]: frame i to i+1
    for row in out["frozen"]:
        inside = moved[round(row["start"] * fps) + 1:max(0, round(row["end"] * fps) - 2)]
        if row["end"] - row["start"] < out["min_seconds"] - step or len(inside) and inside.max() > .004:
            return False
    return all(_covered(a * step, b * step, out["frozen"], 2 * step) for a, b in _runs(moved < .0002)
               if (b - a) * step >= out["min_seconds"] + 2 * step)


def _black_check(d, result, root):
    path, info = _video(root, d["video"])
    out, step, fps = _read(result, root), 1 / info["fps"], info["fps"]
    frames = _gray(path, 160, 90)
    for row in out["black"]:
        inside = frames[round(row["start"] * fps) + 1:max(0, round(row["end"] * fps) - 1)]
        if len(inside) and (inside <= 40).mean(axis=(1, 2)).min() < .95:
            return False
        if row["approved"] != _covered(row["start"], row["end"],
                                       [{"start": a, "end": b} for a, b in d.get("approved", [])], step):
            return False
    if out["alerts"] != [r for r in out["black"] if not r["approved"]]:
        return False
    return all(_covered(a * step, b * step, out["black"], 2 * step)
               for a, b in _runs((frames <= 10).mean(axis=(1, 2)) > .999)
               if (b - a) * step >= out["min_seconds"] + 2 * step)


def _dropout_check(d, result, root):
    import soundfile as sf
    out = _read(result, root)
    edge, least = 10 ** (out["level_db"] / 20), d.get("min_seconds", .5)
    if [row["track"] for row in out["tracks"]] != d["tracks"]:
        return False
    for row in out["tracks"]:
        samples, rate = sf.read(root / row["track"], dtype="float32", always_2d=True)
        peak = abs(samples).max(axis=1)
        for gap in row["candidates"]:
            inside = peak[int((gap["start"] + .02) * rate):int((gap["end"] - .02) * rate)]
            if len(inside) and inside.max() > edge * 1.05:
                return False
        if not all(_covered(a / rate, b / rate, row["candidates"], .05) for a, b in _runs(peak < edge * .9)
                   if (b - a) / rate >= least + .1):
            return False
    return True


def _border_check(d, result, root):
    import numpy as np
    path, info = _video(root, d["video"])
    out = _read(result, root)
    frames = _gray(path, info["width"], info["height"], f"fps={min(2.0, 40 / info['seconds']):.6f},")
    boxes = []
    for frame in frames:
        cols, rows = np.flatnonzero(frame.mean(axis=0) > 10), np.flatnonzero(frame.mean(axis=1) > 10)
        boxes.append((cols[0], rows[0], cols[-1] + 1 - cols[0], rows[-1] + 1 - rows[0])
                     if len(cols) and len(rows) else None)
    if out["active"] is None:
        return out["padding"] is None and (None in boxes or bool((np.ptp(np.array(boxes), axis=0) > 2).any()))
    want = [out["active"][k] for k in ("x", "y", "width", "height")]
    pad = out["padding"]
    return (pad["left"] + want[2] + pad["right"] == info["width"]
            and pad["top"] + want[3] + pad["bottom"] == info["height"]
            and all(box is not None and all(abs(int(a) - b) <= 4 for a, b in zip(box, want)) for box in boxes))


def _interlace_check(d, result, root):
    import numpy as np
    path, info = _video(root, d["video"])
    out, counts = _read(result, root), _read(result, root)["counts"]
    frames_total = int(probe_file(path, count=True)[1]["nb_read_frames"])
    every = max(1, frames_total // 40)  # about 40 full-size frames are enough to look for combing
    frames = _gray(path, info["width"], info["height"], f"select=not(mod(n\\,{every})),").astype("int32")
    woven, plain, total = counts["tff"] + counts["bff"], counts["progressive"], sum(counts.values())
    if total != frames_total or out["frames"] != total or out["keep_for_review"] != (out["verdict"] == "uncertain"):
        return False
    want = ("interlaced" if woven * 5 >= total * 4 else
            "progressive" if plain * 5 >= total * 4 and woven * 20 <= total else "uncertain")
    # Combing: a line that differs from the lines above and below it in the same direction.
    combed = ((frames[:, :-2] - frames[:, 1:-1]) * (frames[:, 2:] - frames[:, 1:-1]) > 400).mean(axis=(1, 2))
    return (out["verdict"] == want and (want != "interlaced" or combed.max() > .001)
            and (want != "progressive" or np.median(combed) < .02))


# --- examples ---
def _clip(root, name, graph, seconds):
    ffmpeg("-f", "lavfi", "-i", graph, "-t", seconds, "-c:v", "ffv1", "-pix_fmt", "yuv420p", root / name)
    return name


def _freeze_example(root):
    # Frame 20 repeats for five seconds, from 2.0 s to 7.0 s.
    return {"video": _clip(root, "camera.mkv", "testsrc2=size=160x90:rate=10,loop=loop=50:size=1:start=20,"
                           "setpts=N/10/TB", 10)}


def _black_example(root):
    graph = ("testsrc2=size=160x90:rate=10,drawbox=color=black:t=fill:"
             "enable='between(t,0,0.95)+between(t,3,4.95)'")
    return {"video": _clip(root, "program.mkv", graph, 7), "approved": [[0, 1]]}


def _tone(root, name, mute=None):
    import numpy as np
    import soundfile as sf
    t = np.arange(16000 * 4) / 16000
    wave = .3 * np.sin(2 * np.pi * 300 * t)
    if mute:
        wave[(t >= mute[0]) & (t < mute[1])] = 0
    sf.write(root / name, wave, 16000, subtype="PCM_16")
    return name


def _dropout_example(root):
    return {"tracks": [_tone(root, "host.wav", (1, 2)), _tone(root, "guest.wav")]}


def _border_example(root):
    return {"video": _clip(root, "screen.mkv", "testsrc2=size=160x90:rate=10,pad=200:120:20:14:black", 3)}


def _interlace_example(root):
    return {"video": _clip(root, "capture.mkv", "testsrc2=size=320x180:rate=50,tinterlace=mode=interleave_top", 2)}


_BOUND = f"Reads one supplied file, up to {MAX_SECONDS} seconds and 1080p. It never records or edits."

TOOLS = [
    Tool(631, _freeze_run, _freeze_example, _freeze_check, scope="bounded",
         limits=_BOUND + " Assumes a constant frame rate. A still picture may be intended.",
         aliases=("frozen feed markers",)),
    Tool(632, _black_run, _black_example, _black_check, scope="bounded",
         limits=_BOUND + " Approved fades are the times you list; none are guessed.", aliases=("blackout log",)),
    Tool(633, _dropout_run, _dropout_example, _dropout_check, scope="bounded",
         limits="Reads one to eight WAV or FLAC tracks that start together, up to 30 minutes each. Low level is only "
                "a candidate; it cannot tell a pause from a fault.", aliases=("microphone dropout candidates",)),
    Tool(634, _border_run, _border_example, _border_check, scope="bounded",
         limits=_BOUND + " Samples at most about 40 frames, finds black borders only and crops nothing.",
         aliases=("capture border audit",)),
    Tool(635, _interlace_run, _interlace_example, _interlace_check, scope="bounded",
         limits=_BOUND + " Uses FFmpeg idet, which needs motion: still footage comes back uncertain, "
                         "and fine one-pixel moving detail can be misread as interlaced.",
         aliases=("interlace triage",)),
]

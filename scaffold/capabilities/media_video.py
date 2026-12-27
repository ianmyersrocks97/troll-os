"""Bounded local video editing and rendering. FFmpeg stays behind the repository's process boundary."""
from __future__ import annotations

import json
import math
import re
import tempfile
from fractions import Fraction
from pathlib import Path

from .core import Blocked, confined
from .media_audio import RATE, placed_speech, speak, voice_windows, write_sound
from .media_base import (_AUDIO, _VIDEO, checkpoint, consent, digest, ffmpeg, items, local_input, number, probe_file,
                         read_json, rights, source, target, text, tools, write_json)
from .media_images import color, illustration, load, prompt_color, size

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    301: (("play a local 4k video", "preview a video"), "Headless 4K decode with actual frame counts, drops and a still. Display timing needs a physical screen."),
    302: (("convert a video", "transcode video", "change video codec"),
          "Local FFmpeg conversion up to 180 seconds and 4096 × 2160 px. Outputs MP4/H.264, WebM/VP9 or MKV/FFV1, first video and audio streams only."),
    303: (("trim and join video clips", "join video clips", "cut a video"),
          "Cuts or joins 1–8 clips up to 180 seconds total. Fits later clips to the first frame size and rate. One H.264 MP4 with optional stereo audio."),
    304: (("extract video frames", "save a video thumbnail"), "Frame-indexed extraction from constant-rate footage."),
    305: (("make a gif from a video", "turn a clip into a gif"),
          "One silent GIF from a section up to 20 seconds, 16–720 px wide at 2–25 fps. Maximum 32 million rendered pixels."),
    306: (("speed up a video", "retime video", "change video frame rate"),
          "One local clip up to 180 seconds, constant 0.5–2× speed, 1–60 fps output. H.264 MP4 with optional tempo-adjusted audio."),
    307: (("make a video timeline", "overlay two videos"), "Editable two-track picture-in-picture timeline with a timed overlay and base audio."),
    308: (("color grade a video", "adjust video colors"), "SDR brightness, contrast and saturation with measured clipping."),
    309: (("stabilize a shaky video", "stabilize footage"), "Translation-only stabilization for short shots with a stable background."),
    310: (("denoise a video", "remove video noise"), "Spatial and temporal filtering, with high-frequency noise measurement."),
    311: (("upscale video", "enlarge a video"), "Lanczos scaling, with temporal checks. No learned detail synthesis."),
    312: (("interpolate video frames", "smooth video motion"),
          "CPU motion interpolation of one moving clip, 32 px minimum per side, up to 48 million output pixels and "
          "180 s. Writes H.264 MP4 at a higher integer rate up to 60 fps, preserving the first audio stream if present."),
    313: (("synchronize cameras", "align camera recordings"), "Two cameras sharing a distinctive audio synchronization signal."),
    314: (("generate timestamped subtitles", "create timed captions"), "Aligns supplied lines to measured speech windows. A clear pause is required between lines."),
    315: (("animate a rose", "make a video from a prompt", "animate a landscape"),
          "Procedural flower, city and landscape studies. Renders original geometry without diffusion or GPU inference."),
    316: (("find video highlights", "extract a highlight clip"), "Selects the strongest scene change or loudness peak in footage up to 30 minutes."),
    317: (("make a vertical short", "edit a short-form video"), "One selected excerpt with a fitted title and a portrait or square crop."),
    318: (("dub a video", "add a translated voiceover"), "Requires consent and approved translated lines. Uses a stock voice. No automatic translation or impersonation."),
    319: (("produce a promotional video", "make a video promo"), "Assembles supplied shots and rights-confirmed headlines. No autonomous factual claims."),
    320: (("make an episodic video series", "apply a series style to episodes"), "Two to six supplied episodes with a shared visual identity and titles."),
}


def _clip(root, name, *, max_seconds=180):
    path = source(root, name, _VIDEO, 256 << 20)
    duration, video, audio = probe_file(path)
    if not video or duration > max_seconds:
        raise ValueError(f"Select a video up to {max_seconds} seconds long.")
    w = number(video.get("width"), 16, 4096, integer=True)
    h = number(video.get("height"), 16, 4096, integer=True)
    if w*h > 4096*2160:
        raise ValueError("Source exceeds the local 4K decode limit.")
    fps = float(Fraction(video.get("avg_frame_rate", "0/1")))
    number(fps, .5, 120)
    return path, {"width": w, "height": h, "seconds": duration, "fps": fps, "audio": bool(audio)}


def _encode(path, *, archive=False):
    if path.suffix == ".webm":
        return ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "6", "-c:a", "libopus",
                "-pix_fmt", "yuv420p", "-threads", "2", "-map_metadata", "-1", path]
    if archive:
        return ["-c:v", "ffv1", "-c:a", "flac", "-threads", "2", "-map_metadata", "-1", path]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-threads", "2", "-movflags", "+faststart", "-map_metadata", "-1", path]


def _raw(path, w=80, h=46, rate=5, *, duration=10):
    import numpy as np
    if max(w, h) > 4096 or w*h*rate*duration > 90_000_000:
        raise ValueError("This analysis exceeds the frame budget.")
    raw = ffmpeg(*local_input(path), "-t", duration, "-an", "-vf", f"fps={rate},scale={w}:{h}:flags=area,format=gray",
                 "-c:v", "rawvideo", "-threads", "1", "-f", "rawvideo", "pipe:1")
    if not raw or len(raw) % (w*h):
        raise ValueError("No complete frames could be decoded.")
    return np.frombuffer(raw, dtype=np.uint8).reshape(-1, h, w)


def _mono(path, seconds, rate=RATE):
    import numpy as np
    raw = ffmpeg(*local_input(path), "-t", number(seconds, .01, 1800), "-vn", "-ac", "1", "-ar", rate,
                 "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1")
    if not raw:
        raise ValueError("The recording needs an audio track.")
    return np.frombuffer(raw, dtype="<i2").astype("float32") / 32768


def _encode_frames(root, name, frames, fps, audio=None):
    """Render an isolated sequence of real frames and mux optional source audio."""
    output = target(root, name)
    with tempfile.TemporaryDirectory(dir=root, prefix="frames-") as folder:
        tmp = Path(folder)
        count = 0
        for index, frame in enumerate(frames):
            checkpoint()
            frame.convert("RGB").save(target(tmp, f"frame-{index:04}.png"))
            count += 1
        if not count:
            raise ValueError("The sequence has no frames to encode.")
        args = ["-protocol_whitelist", "file", "-framerate", fps, "-f", "image2", "-i", tmp/"frame-%04d.png"]
        if audio is not None:
            # Frame timing is authoritative. A fractional-frame soundtrack must
            # not cause the final declared pose to disappear from the export.
            args += [*local_input(audio), "-map", "0:v:0", "-map", "1:a:0", "-af", "apad", "-t", count/fps]
        ffmpeg(*args, *_encode(output))
    return output.name


def _snapshot(path, index, destination=None):
    args = [*local_input(path), "-vf", f"select=eq(n\\,{index})", "-frames:v", "1", "-an", "-threads", "1"]
    if destination is not None:
        ffmpeg(*args, "-f", "image2", "-update", "1", destination)
        return destination.name
    return ffmpeg(*args, "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1")


def _playback(root, path, info):
    first = _snapshot(path, 0, target(root, "preview.png"))
    progress = ffmpeg(*local_input(path), "-map", "0:v:0", "-progress", "pipe:1", "-f", "null", "-").decode("ascii", "replace")
    entries = dict(line.split("=", 1) for line in progress.splitlines() if "=" in line)
    if entries.get("progress") != "end" or int(entries.get("frame", "0")) < 1:
        raise ValueError("Could not finish video playback.")
    report = {"source": digest(path), "frames": int(entries["frame"]), "dropped": int(entries["drop_frames"]),
              "duplicates": int(entries["dup_frames"]), "size": [info["width"], info["height"]], "mode": "headless-decode"}
    write_json(target(root, "playback.json"), report)
    return {"files": [first, "playback.json"], **report}


def _window(row, info):
    start = number(row.get("start", 0), 0, info["seconds"])
    end = number(row.get("end", info["seconds"]), start+1/info["fps"], info["seconds"])
    return start, end


def _join(root, segments, filename):
    sources = []
    for part in items(segments, hi=8):
        path, info = _clip(root, part.get("video"))
        a, b = _window(part, info)
        sources.append((path, info, a, b))
    duration = sum(b-a for _, _, a, b in sources)
    if duration > 180:
        raise ValueError("The joined export exceeds three minutes.")
    w, h = [sources[0][1][k] // 2 * 2 for k in ("width", "height")]
    fps = round(sources[0][1]["fps"], 6)
    audio = any(info["audio"] for _, info, _, _ in sources)
    args, graph, streams = [], [], []
    for i, (path, info, start, end) in enumerate(sources):
        args += local_input(path)
        graph.append(f"[{i}:v:0]trim=start={start}:end={end},setpts=PTS-STARTPTS,"
                     f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                     f"setsar=1,fps={fps},format=yuv420p[v{i}]")
        streams.append(f"[v{i}]")
        if audio:
            if info["audio"]:
                graph.append(f"[{i}:a:0]atrim=start={start}:end={end},asetpts=PTS-STARTPTS,"
                             f"aresample=48000,aformat=channel_layouts=stereo,apad,atrim=duration={end-start}[a{i}]")
            else:
                graph.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={end-start}[a{i}]")
            streams.append(f"[a{i}]")
    graph.append("".join(streams)+f"concat=n={len(sources)}:v=1:a={int(audio)}[out]"+("[mixed]" if audio else ""))
    mapping = ["-map","[out]"] + (["-map","[mixed]"] if audio else [])
    ffmpeg(*args, "-filter_complex", ";".join(graph), *mapping, *_encode(target(root, filename)))
    return duration


def _timeline(data, root, first, info):
    path, over = _clip(root, data.get("overlay"))
    start = number(data.get("start", 0), 0, info["seconds"]-.05)
    scale = number(data.get("scale", .35), .1, .75)
    w = max(8, int(info["width"] * scale) // 2 * 2)
    h = max(8, int(info["height"] * scale) // 2 * 2)
    graph = (f"[1:v:0]scale={w}:{h}:force_original_aspect_ratio=decrease,setpts=PTS-STARTPTS+{start}/TB[inset];"
             f"[0:v:0][inset]overlay=W-w-4:4:eof_action=pass:enable='gte(t,{start})'[out]")
    destination = target(root, "timeline.mp4")
    ffmpeg(*local_input(first), *local_input(path), "-filter_complex", graph, "-map", "[out]", "-map", "0:a:0?", *_encode(destination))
    timeline = {"version": 1, "video": data["video"], "overlay": data["overlay"], "start": start, "scale": scale,
                "end": min(start + over["seconds"], info["seconds"]), "assets": [digest(first), digest(path)]}
    write_json(target(root, "timeline.json"), timeline)
    return {"files": [destination.name, "timeline.json"]}


def _jitter(frames):
    import numpy as np
    reference = np.fft.rfft2(frames[0].astype(float))
    h, w = frames[0].shape
    estimates = []
    for frame in frames:
        checkpoint()
        cross = reference * np.fft.rfft2(frame).conj()
        corr = np.fft.irfft2(cross / np.maximum(np.abs(cross), 1e-7), s=(h, w), axes=(-2,-1))
        y, x = np.unravel_index(corr.argmax(), corr.shape)
        estimates.append((int(y if y <= h/2 else y-h), int(x if x <= w/2 else x-w)))
    return estimates


def _stabilize(path, info, root):
    import numpy as np
    from PIL import Image
    h, w = info["height"], info["width"]
    if h*w*info["fps"]*info["seconds"] > 24_000_000 or info["seconds"] > 30:
        raise ValueError("Use a shorter stability sample within the 24-megapixel sequence budget.")
    payload = ffmpeg(*local_input(path), "-an", "-pix_fmt", "rgb24", "-t", info["seconds"],
                     "-frames:v", round(info["fps"]*info["seconds"])+1, "-threads", "1", "-f", "rawvideo", "pipe:1")
    frames = np.frombuffer(payload, dtype="uint8").reshape(-1, h, w, 3)
    offsets = _jitter(frames.mean(axis=3))
    dy = max(abs(y) for y, _ in offsets)
    dx = max(abs(x) for _, x in offsets)
    if dx > .16*w or dy > .16*h or not (dx or dy):
        raise ValueError("No correctable small translation was found. Use one shot with a fixed background.")
    crop = [dx, dy, w-2*dx, h-2*dy]
    stabilized = (Image.fromarray(frame[dy-y:h-dy-y, dx-x:w-dx-x]) for frame, (y,x) in zip(frames, offsets))
    name = _encode_frames(root, "stabilized.mp4", stabilized, info["fps"], path if info["audio"] else None)
    return {"files": [name], "crop": crop, "shifts_yx": [list(pair) for pair in offsets]}


def _sync(data, root, a, info):
    import numpy as np
    from scipy.signal import correlate, correlation_lags
    b, other = _clip(root, data.get("other"))
    if not info["audio"] or not other["audio"]:
        raise ValueError("A sync signal is required on both cameras.")
    sr = 8000
    one, two = (_mono(p, min(30, meta["seconds"]), sr) for p, meta in ((a, info), (b, other)))
    corr = correlate(two-two.mean(), one-one.mean(), mode="full", method="fft")
    idx = int(np.argmax(corr))
    confidence = float(corr[idx] / max(1e-9, np.linalg.norm(one)*np.linalg.norm(two)))
    if confidence < .20:
        raise ValueError("A matching synchronization signal was not detected.")
    offset = float(correlation_lags(len(two), len(one))[idx] / sr)
    starts = [max(0., -offset), max(0., offset)]
    span = min(info["seconds"]-starts[0], other["seconds"]-starts[1])
    if span < .25:
        raise ValueError("The recordings have no usable overlap.")
    h = min(info["height"], other["height"], 720)//2 * 2
    graph = [f"[{j}:v]trim=start={beg}:duration={span},setpts=PTS-STARTPTS,scale=-2:{h},setsar=1[v{j}]" for j,beg in enumerate(starts)]
    graph += ["[v0][v1]hstack=inputs=2:shortest=1[out]", f"[0:a]atrim=start={starts[0]}:duration={span},asetpts=PTS-STARTPTS[a]"]
    out = target(root, "synchronized.mp4")
    ffmpeg(*local_input(a), *local_input(b), "-filter_complex", ";".join(graph), "-map", "[out]", "-map", "[a]", *_encode(out))
    return {"files": [out.name], "offset_seconds": offset, "correlation": confidence, "overlap_seconds": span}


def _captions(root, segments, stem):
    from scaffold.audio_pipeline import render_srt, render_vtt
    records = [{"start_s": seg["start"], "end_s": seg["end"], "text": seg["text"]} for seg in segments]
    files = []
    for ext, render in (("srt", render_srt), ("vtt", render_vtt)):
        path = target(root, stem+"."+ext)
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(render(records))
        files.append(path.name)
    return files


def _align(data, root):
    consent(data)
    path = source(root, data.get("recording"), {**_AUDIO, **_VIDEO})
    length, _, audio = probe_file(path)
    if not audio or length > 300:
        raise ValueError("Supply up to five minutes of clear speech.")
    script = [text(value, 180) for value in items(data.get("lines"), hi=120)]
    windows = voice_windows(_mono(path, length), RATE, gap=number(data.get("gap", .3), .05, 2))
    if len(windows) < len(script):
        raise ValueError("Fewer speech windows than supplied lines. Choose a smaller pause threshold.")
    while len(windows) > len(script):
        checkpoint()
        index = min(range(len(windows)-1), key=lambda i: windows[i+1][0]-windows[i][1])
        windows[index:index+2] = [(windows[index][0], windows[index+1][1])]
    segments = [{"start": a/RATE, "end": b/RATE, "text": line} for (a,b),line in zip(windows,script)]
    return {"files": _captions(root, segments, "captions"), "segments": segments,
            "method": "owner-script-speech-windows"}


def _prompt_film(data, root):
    from PIL import Image
    prompt = text(data.get("prompt"))
    seed = number(data.get("seed", 0), 0, 2**31-1, integer=True)
    seconds = number(data.get("seconds", 2), 1, 8, integer=True)
    fps = number(data.get("fps", 12), 5, 24, integer=True)
    side = number(data.get("side", 320), 128, 768, integer=True)
    if side % 2:
        raise ValueError("Choose an even frame size.")
    botanical = bool(re.search(r"\b(rose|roses)\b", prompt, re.I))

    def frames():
        if botanical:
            from scaffold.creative.rose_studio import backdrop, draw_frame
            bg = backdrop(side)
            matches = re.search(r"\b(\d{1,2})\s+petals\b", prompt, re.I)
            params = {"petal_color": prompt_color(prompt), "petal_count": number(int(matches[1]) if matches else 15, 5, 36)}
        for idx in range(fps*seconds):
            phase = idx / (fps*seconds-1)
            if botanical:
                yield draw_frame(params, bg, opening=.12 + .88 * (phase**2 * (3-2*phase)),
                                 angle=-1.5 + .55*phase + (seed%31)*.02, fine=False)
            else:
                sky, art = illustration(prompt, (side, side), seed, phase)
                yield Image.alpha_composite(sky, art)
    name = _encode_frames(root, "study.mp4", frames(), fps)
    spec = {"prompt": prompt, "seed": seed, "fps": fps, "seconds": seconds, "engine": "rose_studio" if botanical else "illustration",
            "device": "CPU", "size": side}
    write_json(target(root, "motion.json"), spec)
    return {"files": [name, "motion.json"]}


def _highlight(data, root, path, info):
    import numpy as np
    method = data.get("criterion", "scene")
    duration = number(data.get("seconds", 1), .25, min(info["seconds"], 30))
    if method == "scene":
        fps = 4
        frames = _raw(path, 64, 36, fps, duration=info["seconds"]).astype("float32")
        values = np.mean(np.abs(np.diff(frames, axis=0)), axis=(1,2))
        if not len(values) or np.max(values) < 2:
            raise ValueError("No distinct scene change was detected.")
        at = (int(np.argmax(values))+1)/fps
    elif method == "loudness":
        sr = 8000
        mono = _mono(path, info["seconds"], sr)
        values = np.mean(mono[:len(mono)//800*800].reshape(-1,800)**2, axis=1)
        if not len(values) or np.max(values) < 1e-5:
            raise ValueError("No audible highlight was detected.")
        at = (int(np.argmax(values))+.5)/10
    else:
        raise ValueError("Choose scene or loudness.")
    start = min(max(0., at-duration/2), info["seconds"]-duration)
    name = target(root, "highlight.mp4")
    ffmpeg(*local_input(path), "-ss", start, "-t", duration, "-map", "0:v:0", "-map", "0:a:0?", *_encode(name))
    return {"files": [name.name], "start": start, "event": at, "seconds": duration, "criterion": method}



def _banner(root, path, output, title, pigment, *, canvas, start=0, duration):
    """Typeset in memory so owner text never enters a filtergraph, command line or path."""
    from PIL import Image, ImageDraw, ImageFont
    w, h = canvas
    if w*h > 1920*1080 or w % 2 or h % 2 or min(w,h) < 64:
        raise ValueError("Use even dimensions at least 64 pixels long up to two megapixels.")
    title = text(title, 96)
    img = Image.new("RGBA", canvas)
    d = ImageDraw.Draw(img)
    margin = max(4, round(w*.035))
    for pixels in range(max(10, min(w//7, h//9)), 6, -1):
        font = ImageFont.load_default(size=pixels)
        x0, y0, x1, y1 = d.textbbox((0, 0), title, font=font)
        if x1-x0 <= w-2*margin:
            break
    else:
        raise ValueError("Shorten the title or choose a larger video.")
    band = max(h//5, y1-y0+margin)
    d.rectangle((0, h-band, w, h), fill="#0b162bea")
    d.rectangle((0, h-band, w, h-band+max(2, h//48)), fill=color(pigment))
    d.text(((w-x1-x0)/2, h-(band+y1+y0)/2), title, font=font, fill="white")
    with tempfile.TemporaryDirectory(dir=root, prefix="title-") as folder:
        overlay = target(Path(folder), "title.png")
        img.save(overlay)
        graph = (f"[0:v:0]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1[fit];"
                 "[fit][1:v:0]overlay=0:0:format=auto,format=yuv420p[out]")
        ffmpeg("-ss", start, *local_input(path), *local_input(overlay), "-filter_complex", graph,
               "-map", "[out]", "-map", "0:a:0?", "-t", duration, *_encode(output))


def _short(data, root, path, info):
    a, b = _window(data, info)
    if b-a > 60:
        raise ValueError("Choose an excerpt of up to one minute.")
    title = text(data.get("title"), 96)
    canvas = size(data.get("size", [360,640]))
    if canvas[0] != canvas[1] and canvas[0]*16 != canvas[1]*9:
        raise ValueError("Use square or 9:16 portrait dimensions.")
    output = target(root, "short.mp4")
    _banner(root, path, output, title, data.get("color", "blue"), canvas=canvas, start=a, duration=b-a)
    cues = [{"start": 0, "end": b-a, "text": title}]
    return {"files": [output.name, *_captions(root, cues, "short")], "segments": cues}


def _dub(data, root, path, info):
    consent(data)
    if data.get("translation_approved") is not True:
        raise Blocked("Review and approve the translation before recording a dub.")
    language = text(data.get("language"), 12)
    track, segments = placed_speech(data.get("cues"), info["seconds"], language)
    output = target(root, "dub.mp4")
    with tempfile.TemporaryDirectory(dir=root, prefix="speech-") as folder:
        tmp = Path(folder)
        audio = tmp / write_sound(tmp, "dub.wav", track, RATE)
        ffmpeg(*local_input(path), *local_input(audio), "-map", "0:v:0", "-map", "1:a:0",
               "-t", info["seconds"], *_encode(output))
    return {"files": [output.name, *_captions(root, segments, "dub")], "segments": segments, "language": language}


def _promo(data, root):
    rights(data)
    title = text(data.get("headline"), 96)
    if title not in [text(line, 96) for line in items(data.get("approved_claims"))]:
        raise Blocked("The headline must be an approved claim.")
    shots = items(data.get("shots"), 2, 8)
    assets = [digest(source(root, row.get("video"), _VIDEO, 256 << 20)) for row in shots]
    output = target(root, "promo.mp4")
    with tempfile.TemporaryDirectory(dir=root, prefix="cuts-") as folder:
        cuts = Path(folder)/"cuts.mp4"
        length = _join(root, shots, cuts.relative_to(root).as_posix())
        _banner(root, cuts, output, title, data.get("color", "gold"), canvas=size(data.get("size", [640,360])), duration=length)
    brief = {"headline": title, "rights": data["rights"], "shots": shots, "sources": assets, "seconds": length}
    write_json(target(root, "brief.json"), brief)
    return {"files": [output.name, "brief.json"]}


def _series(data, root):
    rights(data)
    title = text(data.get("series"), 40)
    pigment = color(data.get("color"))
    canvas = size(data.get("size", [640,360]))
    assets = []
    for i, row in enumerate(items(data.get("episodes"), 2, 6), 1):
        video, info = _clip(root, row.get("video"), max_seconds=60)
        name = text(row.get("title"), 48)
        assets.append((video, {"index": i, "title": name, "source": digest(video), "seconds": info["seconds"],
                               "file": f"episode-{i:02}.mp4"}))
    if len({a["title"] for _,a in assets}) != len(assets):
        raise ValueError("Give each episode a unique title.")
    for video, item in assets:
        heading = f"{title} / {item['index']:02} / {item['title']}"
        _banner(root, video, target(root, item["file"]), heading, pigment, canvas=canvas, duration=item["seconds"])
    bible = {"series": title, "rights": data["rights"], "color": pigment, "size": list(canvas),
             "episodes": [a for _, a in assets]}
    write_json(target(root, "series.json"), bible)
    return {"files": [a["file"] for _,a in assets] + ["series.json"]}


def _noise(frames):
    import numpy as np
    f = frames.astype("float32")
    return float(np.mean(np.abs(4*f[:,1:-1,1:-1] - f[:,2:,1:-1] - f[:,:-2,1:-1] - f[:,1:-1,2:] - f[:,1:-1,:-2])))


def _deltas(frames):
    import numpy as np
    if len(frames) < 2:
        raise ValueError("Choose a video with at least two sampled frames.")
    return np.abs(np.diff(frames.astype("float32"), axis=0)).mean(axis=(1,2))


def _clip_stats(frames):
    return float(((frames <= 1) | (frames >= 254)).mean())


def _filter(n, data, root, path, info):
    """Every numeric filter argument is type and range checked before interpolation."""
    import numpy as np
    w, h, fps, seconds = (info[k] for k in ("width", "height", "fps", "seconds"))
    settings, extra = {}, []
    if n == 306:
        speed = number(data.get("speed", 1), .5, 2)
        rate = number(data.get("fps", round(fps)), 1, 60, integer=True)
        effect = f"setpts=(PTS-STARTPTS)/{speed},fps={rate}:round=near"
        if info["audio"]:
            extra += ["-af", f"atempo={speed},apad,atrim=duration={seconds/speed}"]
        extra += ["-t", seconds/speed]
        settings.update(speed=speed, fps=rate)
    elif n == 308:
        b = number(data.get("brightness", 0), -.4, .4)
        c = number(data.get("contrast", 1), .2, 2)
        s = number(data.get("saturation", 1), 0, 2)
        if (b,c,s) == (0,1,1):
            raise ValueError("Choose a non-neutral grade.")
        effect = f"eq=brightness={b}:contrast={c}:saturation={s}"
        extra += ["-colorspace", "bt709"]
    elif n == 310:
        strength = number(data.get("strength", 8), .1, 20)
        effect = f"hqdn3d={strength}:{strength*.75}:{strength*1.5}:{strength}"
    elif n == 311:
        scale = number(data.get("scale", 2), 2, 4, integer=True)
        if w*h*scale**2 > 3840*2160 or w*h*scale**2*fps*seconds > 360_000_000:
            raise ValueError("The upscale exceeds the local frame or total pixel limit.")
        effect = f"scale={w*scale}:{h*scale}:flags=lanczos"
    elif n == 312:
        rate = number(data.get("fps"), math.floor(fps)+1, 60, integer=True)
        if min(w,h) < 32 or seconds*rate*w*h > 48_000_000:
            raise ValueError("Use a short clip with at least 32 pixels per side.")
        # minterpolate can leave its final frame duration unset. FFmpeg 7 then
        # muxes 48 frames into a 47-frame video track. Establish the output
        # clock explicitly and materialize the duration of every frame.
        frames = max(1, round(seconds*rate))
        effect = (f"setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={3/fps},"
                  f"minterpolate=fps={rate}:mi_mode=mci,fps={rate}:start_time=0,"
                  f"trim=end_frame={frames},settb=1/{rate},setpts=N")
        extra += ["-r:v", rate, "-fps_mode:v", "cfr", "-video_track_timescale", rate*1000,
                  "-t", frames/rate]
        settings.update(fps=rate)
    else:
        raise ValueError("Unknown video filter.")
    names = {306: "retimed", 308: "grade", 310: "denoised", 311: "upscale", 312: "interpolated"}
    output = target(root, names[n]+".mp4")
    ffmpeg(*local_input(path), "-map", "0:v:0", "-map", "0:a:0?", "-vf", effect, *extra, *_encode(output))
    if n in (308,310,311,312):
        def sample(p, rate):
            return _raw(p, min(w, 400), min(h, 240), rate, duration=min(3, seconds))
        a, b = sample(path, min(fps, 12)), sample(output, min(rate, 60) if n == 312 else min(fps, 12))
        if n == 308:
            settings.update(clip_before=_clip_stats(a), clip_after=_clip_stats(b))
        if n == 310:
            settings.update(noise_before=_noise(a), noise_after=_noise(b))
        if n in (311,312):
            settings.update(delta_before=float(np.max(_deltas(a))), delta_after=float(np.max(_deltas(b))))
    return {"files": [output.name], **settings}


def _uniform_timing(path, count, rate):
    """Check presentation times and the final frame duration independently of average FPS."""
    if not 1 <= count <= 180*60 or type(rate) is not int or not 1 <= rate <= 60:
        return False
    packet = json.loads(ffmpeg(*local_input(path), "-select_streams", "v:0", "-show_entries",
                               "stream=time_base,duration_ts:frame=best_effort_timestamp", "-of", "json", probe=True))
    stream, = packet["streams"]
    stamps = packet["frames"]
    scale = Fraction(stream["time_base"])*rate
    return (len(stamps) == count and stream["duration_ts"]*scale == count
            and all(row["best_effort_timestamp"]*scale == i for i,row in enumerate(stamps)))


def run(n, data, root):
    if n == 303:
        length = _join(root, data.get("clips"), "joined.mp4")
        return {"files": ["joined.mp4"], "seconds": length}
    if n == 314:
        return _align(data, root)
    if n == 315:
        return _prompt_film(data, root)
    if n == 319:
        return _promo(data, root)
    if n == 320:
        return _series(data, root)
    path, info = _clip(root, data.get("video"), max_seconds=1800 if n == 316 else 180)
    if n == 301:
        return _playback(root, path, info)
    if n == 302:
        container = data.get("container", "mp4")
        codec = {"mp4": "h264", "webm": "vp9", "mkv": "ffv1"}.get(container)
        if not codec or data.get("codec", codec) != codec:
            raise ValueError("Use MP4/H.264, WebM/VP9 or MKV/FFV1.")
        output = target(root, f"converted.{container}")
        if container == "mkv" and info["width"]*info["height"]*info["seconds"]*info["fps"] > 80_000_000:
            raise ValueError("The lossless export exceeds the local storage budget.")
        ffmpeg(*local_input(path), "-map", "0:v:0", "-map", "0:a:0?", *_encode(output, archive=container == "mkv"))
        return {"files": [output.name], "codec": codec}
    if n == 304:
        fps = info["fps"]
        stamps = [number(t, 0, info["seconds"]-1/fps) for t in items(data.get("times"), hi=12)]
        indices = [round(t*fps) for t in stamps]
        files = [_snapshot(path, i, target(root, f"still-{j:02}.png")) for j,i in enumerate(indices, 1)]
        return {"files": files, "indices": indices, "times": [i/fps for i in indices]}
    if n == 305:
        a, b = _window(data, info)
        width = number(data.get("width", 320), 16, 720, integer=True)
        fps = number(data.get("fps", 8), 2, 25, integer=True)
        loops = number(data.get("loop", 0), 0, 250, integer=True)
        if b-a > 20 or width**2*info["height"]/info["width"]*(b-a)*fps > 32_000_000:
            raise ValueError("Choose a shorter or smaller GIF.")
        output = target(root, "animation.gif")
        effect = (f"trim=start={a}:end={b},setpts=PTS-STARTPTS,fps={fps},scale={width}:-1:flags=lanczos,"
                  "split[a][b];[a]palettegen[p];[b][p]paletteuse")
        ffmpeg(*local_input(path), "-an", "-vf", effect, "-loop", loops, output)
        return {"files": [output.name]}
    if n == 307:
        return _timeline(data, root, path, info)
    if n == 309:
        return _stabilize(path, info, root)
    if n == 313:
        return _sync(data, root, path, info)
    if n == 316:
        return _highlight(data, root, path, info)
    if n == 317:
        return _short(data, root, path, info)
    if n == 318:
        return _dub(data, root, path, info)
    return _filter(n, data, root, path, info)



def _caption_check(root, names, segments):
    """Parse the delivered SRT and WebVTT independently of the caption writer."""
    def stamp(token, sep):
        m = re.fullmatch(r"(\d+):([0-5]\d):([0-5]\d)"+re.escape(sep)+r"(\d{3})", token)
        hh, mm, ss, ms = map(int, m.groups())
        return hh*3600 + mm*60 + ss + ms/1000

    if len(names) != 2 or not segments:
        return False
    for name, sep in zip(names, (",", ".")):
        body = confined(root, name).read_text(encoding="utf-8").strip()
        if sep == ".":
            if not body.startswith("WEBVTT\n\n"):
                return False
            body = body[8:]
        blocks = body.split("\n\n")
        if len(blocks) != len(segments):
            return False
        previous = 0.
        for i, (block, row) in enumerate(zip(blocks, segments), 1):
            lines = block.splitlines()
            if sep == "," and lines.pop(0) != str(i):
                return False
            if len(lines) != 2 or lines[1] != row["text"]:
                return False
            a, b = [stamp(token, sep) for token in lines[0].split(" --> ")]
            if not previous <= a < b or max(abs(a-row["start"]), abs(b-row["end"])) > .001:
                return False
            previous = b
    return True


def _check_joins(root, clips, output, banner=False):
    """At each shot midpoint, compare decoded image content against the requested source."""
    from PIL import Image, ImageOps
    import numpy as np
    seconds, v, a = probe_file(output, count=True)
    fps = float(Fraction(v["avg_frame_rate"]))
    size_out = (v["width"], v["height"])
    position = 0
    base = None
    has_audio = False
    for row in clips:
        path, info = _clip(root, row["video"])
        begin, end = _window(row, info)
        has_audio |= info["audio"]
        canvas = (info["width"], info["height"])
        if not base:
            base = canvas
        idx = int((begin+end)*info["fps"]*.5)
        ref = Image.frombytes("RGB", canvas, _snapshot(path, idx))
        ref = ImageOps.pad(ref, base)
        ref = ImageOps.fit(ref, size_out)
        current = Image.frombytes("RGB", size_out, _snapshot(output, int((position+(end-begin)/2)*fps)))
        def rgb(img):
            return np.asarray(img.resize((20, 16)), dtype="float32")[:10 if banner else 16]
        if np.mean(np.abs(rgb(ref)-rgb(current))) > 24:
            return False
        position += end-begin
    return abs(seconds-position) < .06 + len(clips)/fps and has_audio == bool(a) and abs(int(v["nb_read_frames"])-position*fps) <= len(clips)


def _check_banner(output, canvas, expected_color):
    from PIL import ImageColor
    import numpy as np
    w, h = canvas
    first = np.frombuffer(_snapshot(output, 0), dtype="uint8").reshape(h,w,3)
    band = first[int(.56*h):, w//8:7*w//8].astype("float32")
    diffs = np.abs(band.mean(axis=1)-ImageColor.getrgb(color(expected_color))).mean(axis=1)
    lit = (band[int(.52*len(band)):] > 145).all(axis=2)
    return float(diffs.min()) < 65 and bool(lit.any())


def verify(n, data, result, root):
    import numpy as np
    from PIL import Image, ImageSequence
    names = result["files"]
    output = confined(root, names[0])
    if n == 314:
        segments = result["segments"]
        if not data["consent"] or not _caption_check(root, names, segments) or [s["text"] for s in segments] != data["lines"]:
            return False
        path = confined(root, data["recording"])
        speech = _mono(path, probe_file(path)[0])
        for row in segments:
            frame = speech[round(row["start"]*RATE):round(row["end"]*RATE)]
            if not len(frame) or np.max(np.abs(frame)) < .01:
                return False
        return ("reference_windows" not in data or len(segments) == len(data["reference_windows"]) and
                all(max(abs(seg["start"]-a), abs(seg["end"]-b)) <= .12 for seg, (a,b) in zip(segments, data["reference_windows"])))
    if n == 303:
        return _check_joins(root, data["clips"], output)
    if n == 319:
        manifest = read_json(confined(root, names[-1]))
        canvas = tuple(data.get("size", [640,360]))
        return (manifest["headline"] == data["headline"] in data["approved_claims"] and manifest["shots"] == data["shots"]
                and manifest["rights"] == data["rights"] and manifest["sources"] == [digest(confined(root, row["video"])) for row in data["shots"]]
                and _check_joins(root, data["shots"], output, banner=True) and _check_banner(output, canvas, data.get("color", "gold")))
    if n == 320:
        manifest = read_json(confined(root, names[-1]))
        canvas = tuple(data.get("size", [640,360]))
        if (manifest["series"] != data["series"] or manifest["color"] != color(data["color"])
                or manifest["rights"] != data["rights"] or len(names)-1 != len(manifest["episodes"]) or len(names)-1 != len(data["episodes"])):
            return False
        for i,(file,row,asked) in enumerate(zip(names, manifest["episodes"], data["episodes"]), 1):
            local = confined(root, file)
            original, info = _clip(root, asked["video"])
            seconds, video, audio = probe_file(local, count=True)
            if (row["source"] != digest(original) or row["title"] != asked["title"] or row["file"] != file or row["index"] != i
                    or abs(seconds-info["seconds"]) > max(.12, 1/info["fps"]) or video["width"] != canvas[0] or video["height"] != canvas[1]
                    or info["audio"] != bool(audio) or not _check_banner(local, canvas, data["color"]) or int(video["nb_read_frames"]) < 1):
                return False
        return True
    if n == 315:
        spec = read_json(confined(root,names[1]))
        secs, v, _ = probe_file(output, count=True)
        fps = data.get("fps", 12)
        deltas = _deltas(_raw(output, rate=fps))
        return (spec["device"] == "CPU" and spec["prompt"] == data["prompt"] and spec["seed"] == data.get("seed",0)
                and v["width"] == v["height"] == data.get("side",320) and abs(secs-data.get("seconds",2)) < .1
                and int(v["nb_read_frames"]) == data.get("seconds",2)*fps and .1 < deltas.mean() < 55 and deltas.max() < 100)
    path, info = _clip(root, data["video"], max_seconds=1800 if n == 316 else 180)
    w, h, fps, seconds = [info[k] for k in ("width","height","fps","seconds")]
    if n == 301:
        doc = read_json(confined(root, names[1]))
        frames = int(probe_file(path, count=True)[1]["nb_read_frames"])
        with Image.open(output) as image:
            return (image.size == (w,h) and image.convert("RGB").tobytes() == _snapshot(path, 0) and
                    doc["frames"] == result["frames"] == frames and doc["dropped"] == 0 and doc["duplicates"] == 0
                    and doc["source"] == digest(path))
    if n == 304:
        if len(names) != len(data["times"]) or len(result["indices"]) != len(names):
            return False
        for j, (name, requested) in enumerate(zip(names, data["times"])):
            index = round(requested*fps)
            with Image.open(confined(root, name)) as img:
                if (img.size != (w,h) or img.format != "PNG" or img.convert("RGB").tobytes() != _snapshot(path,index)
                        or result["indices"][j] != index or abs(result["times"][j]-requested) > .5001/fps):
                    return False
        return True
    if n == 305:
        with Image.open(output) as img:
            a, b = _window(data, info)
            rate = data.get("fps", 8)
            loop = img.info.get("loop")
            durations = [frame.info["duration"] for frame in ImageSequence.Iterator(img)]
            return (img.format == "GIF" and img.width == data.get("width",320) and loop == data.get("loop",0)
                    and abs(len(durations)-(b-a)*rate) <= 1 and len(durations) >= 2
                    and abs(sum(durations)/1000-(b-a)) <= 1/rate+.04)
    actual, v, audio = probe_file(output, count=True)
    canvas = (v["width"],v["height"])
    count = int(v["nb_read_frames"])
    rate = float(Fraction(v["avg_frame_rate"]))
    if not count or (n != 318 and bool(audio) != info["audio"]):
        return False
    if n == 302:
        container = data.get("container", "mp4")
        return (v["codec_name"] == result["codec"] == {"mp4":"h264", "mkv":"ffv1", "webm":"vp9"}[container]
                and output.suffix == "."+container and canvas == (w,h) and abs(actual-seconds) < .1+1/fps
                and _raw(output, rate=rate, duration=min(.5,seconds)).size > 0)
    if n == 306:
        target_secs = seconds/data.get("speed", 1)
        if audio and abs(float(audio["duration"])-float(v["duration"])) >= .09+1/rate:
            return False
        return (abs(actual-target_secs) < .1+1/rate and abs(rate-data.get("fps",round(fps))) < .005
                and abs(count-rate*target_secs) <= 1)
    if n == 307:
        doc = read_json(confined(root,names[1]))
        overlay, over = _clip(root,data["overlay"])
        if (doc["assets"] != [digest(path),digest(overlay)] or doc["start"] != data.get("start",0)
                or doc["scale"] != data.get("scale",.35) or abs(actual-seconds) > 1/fps+.03):
            return False
        idx = round((doc["start"]+doc["end"])*fps/2)
        changed = np.frombuffer(_snapshot(output,idx),dtype="uint8").reshape(h,w,3)
        original = np.frombuffer(_snapshot(path,idx),dtype="uint8").reshape(h,w,3)
        window = np.s_[:int(h*doc["scale"])+4, w-int(w*doc["scale"])-4:]
        return np.mean(np.abs(changed[window].astype(float)-original[window])) > 2
    if n == 308:
        before = _raw(path, min(w,400), min(h,240), min(fps,12), duration=min(3,seconds))
        after = _raw(output, min(w,400), min(h,240), min(fps,12), duration=min(3,seconds))
        return (v["color_space"] == "bt709" and _clip_stats(after) == result["clip_after"]
                and _clip_stats(before) == result["clip_before"] and _clip_stats(after) < .35 and canvas == (w,h)
                and not np.array_equal(after,before))
    if n == 309:
        dx, dy, wide, high = result["crop"]
        if canvas != (wide,high) or not (0 <= dx < .17*w and 0 <= dy < .17*h and wide+dx*2 == w and high+dy*2 == h):
            return False
        def drift(source, width, height):
            frames = _raw(source, width, height, fps, duration=seconds)
            return np.mean(np.linalg.norm(_jitter(frames), axis=1))
        return drift(output,wide,high) < drift(path,w,h)
    if n == 310:
        frames = [_raw(p, min(w,400), min(h,240), min(fps,12), duration=min(3,seconds)) for p in (path,output)]
        if not 0 < _noise(frames[1]) < _noise(frames[0]) or abs(frames[1].mean()-frames[0].mean()) > 15:
            return False
        if "reference" in data:
            img = load(root, data["reference"], pixels=4_000_000)
            reference = np.asarray(img.convert("L").resize((min(w,400), min(h,240))), dtype="float32")
            return np.mean((frames[1]-reference)**2) < np.mean((frames[0]-reference)**2)
        return True
    if n in (311,312):
        before = _raw(path, min(w,400), min(h,240), min(fps,12), duration=min(3,seconds))
        after = _raw(output, min(w,400), min(h,240), rate if n == 312 else min(fps,12), duration=min(3,seconds))
        if abs(actual-seconds) > .1+1/fps or np.max(_deltas(after)) > np.max(_deltas(before))*1.4+3:
            return False
        if n == 311:
            scale = data.get("scale",2)
            return (canvas == (w*scale,h*scale) and len(before) == len(after)
                    and np.mean(np.abs(before.astype(float)-after)) < 10)
        return (canvas == (w,h) and rate == data["fps"] == result["fps"]
                and count == max(1, round(rate*seconds)) and _uniform_timing(output, count, data["fps"])
                and np.count_nonzero(_deltas(after)>.25) > np.count_nonzero(_deltas(before)>.25))
    if n == 313:
        return (result["correlation"] > .2 and abs(actual-result["overlap_seconds"]) <= .1+1/fps
                and canvas[0] > canvas[1] and ("reference_offset" not in data or abs(result["offset_seconds"]-data["reference_offset"]) < .02))
    if n == 316:
        start, event, end = result["start"], result["event"], result["start"]+result["seconds"]
        return (0 <= start <= event <= end <= seconds+.001 and abs(actual-(end-start)) < .1+1/fps and
                ("reference_event" not in data or abs(event-data["reference_event"]) < .35))
    if n == 317:
        a, b = _window(data,info)
        return (canvas == tuple(data.get("size",[360,640])) and abs(actual-(b-a)) < .1+1/fps
                and _caption_check(root, names[1:], [{"start":0, "end":b-a, "text":data["title"]}])
                and _check_banner(output, canvas, data.get("color","blue")))
    if n == 318:
        cues = data["cues"]
        if not (data["consent"] and data["translation_approved"] and audio and result["language"] == data["language"]
                and abs(seconds-actual) < .1+1/fps and _caption_check(root,names[1:],cues)):
            return False
        track = _mono(output,actual)
        return all(np.max(abs(track[round(row["start"]*RATE):round(row["end"]*RATE)])) > .02 for row in cues)
    return False



def _fixture(root, name, *, pattern="testsrc2", audio=None, large=False):
    """Original deterministic test imagery and synchronization tone. No external media."""
    dims = "3840x2160:rate=2:duration=1" if large else "192x108:rate=12:duration=2"
    field = pattern + (":" if pattern.startswith("color=") else "=") + "size=" + dims
    args = ["-f","lavfi","-i",field]
    if audio:
        args += local_input(confined(root,audio))
    elif not large:
        args += ["-f","lavfi","-i","sine=frequency=330:sample_rate=16000:duration=2"]
    ffmpeg(*args, *_encode(target(root,name)))
    return name


def example(n, root):
    from PIL import Image
    import numpy as np
    if n == 301:
        return {"video": _fixture(root, "local.mp4", large=True)}
    if n == 309:
        rng = np.random.default_rng(153)
        base = rng.integers(0,256,(144,240,3),dtype="uint8")
        moves = [(0,0),(-4,2),(3,-1),(1,-4),(-2,3),(0,0)]*2
        samples = (Image.fromarray(base[12+y:132+y,24+x:216+x]) for x,y in moves)
        return {"video": _encode_frames(root,"shaky.mp4",samples,6)}
    if n == 310:
        rng = np.random.default_rng(738)
        gradient = np.broadcast_to(np.linspace(40.,220.,192),(108,192))
        Image.fromarray(gradient.astype("uint8")).save(target(root,"reference.png"))
        images = (Image.fromarray(np.clip(gradient + rng.normal(0, 12, gradient.shape),0,255).astype("uint8")) for _ in range(12))
        return {"video": _encode_frames(root,"noisy.mp4",images,6), "reference":"reference.png", "strength":16}
    if n == 313:
        lag = .25
        rng = np.random.default_rng(51)
        source_a = np.zeros(2*RATE)
        source_a[RATE//3:RATE] = rng.normal(0,.12, RATE-RATE//3)
        for index, signal in enumerate((source_a,np.roll(source_a,round(lag*RATE))), 1):
            wave = write_sound(root,f"camera-{index}.wav",signal,RATE)
            _fixture(root,f"camera-{index}.mp4",audio=wave)
        return {"video":"camera-1.mp4","other":"camera-2.mp4","reference_offset":lag}
    if n == 314:
        lines = ["First scene.", "Next scene."]
        pieces, reference = [], []
        for line in lines:
            voice, _ = speak(line)
            active = np.flatnonzero(np.abs(voice)>.02)
            clean = voice[active[0]:active[-1]+1]
            pieces.append(np.zeros(RATE//2))
            start = sum(map(len,pieces))/RATE
            pieces.append(clean)
            reference.append([start,start+len(clean)/RATE])
        wave = write_sound(root,"recording.wav",np.concatenate(pieces),RATE)
        return {"recording":wave, "consent":True, "lines":lines, "reference_windows":reference}
    if n == 315:
        return {"prompt":"Make a blue rose with 11 petals bloom.", "fps":8, "side":160, "seconds":1, "seed":42}
    if n == 316:
        frames = (Image.new("RGB",(192,108),"#153043" if i < 12 else "#fdd867") for i in range(24))
        return {"video":_encode_frames(root,"recording.mp4",frames,8), "criterion":"scene", "seconds":1, "reference_event":1.5}
    video = _fixture(root,"sample.mp4")
    row = {"video":video}
    if n in (303,307,319,320):
        other = _fixture(root,"other.mp4",pattern="color=c=teal")
        if n == 307:
            return {**row, "overlay":other, "start":.5, "scale":.5}
        clips = [{"video":video,"start":.25,"end":1.25}, {"video":other,"start":.5,"end":1.25}]
        if n == 303:
            return {"clips":clips}
        if n == 319:
            return {"headline":"Two viewpoints", "shots":clips, "rights":"owned",
                    "approved_claims":["Two viewpoints"], "color":"gold", "size":[320,180]}
        return {"series":"Studies", "color":"gold", "rights":"owned", "size":[320,180],
                "episodes":[{"video":video,"title":"Motion"},{"video":other,"title":"Stillness"}]}
    return {**row, **{
        302: {"container":"webm","codec":"vp9"},
        304: {"times":[0.,.51,1.25]},
        305: {"start":.25,"end":1.75,"fps":8,"width":160,"loop":2},
        306: {"speed":2,"fps":18},
        308: {"brightness":.03,"contrast":.94,"saturation":.9},
        311: {"scale":2},
        312: {"fps":24},
        317: {"title":"Motion study", "start":.25,"end":1.75,"size":[180,320]},
        318: {"language":"es","consent":True,"translation_approved":True, "cues":[{"start":.1,"end":1.9,"text":"Hola."}]},
    }[n]}


TOOLS = tools(SPECS, run, example, verify)

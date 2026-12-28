"""Inert, memory-only native previews. No shell, markup parser, URL loader or archive extraction."""
from __future__ import annotations

from dataclasses import dataclass
import io
import re
import wave


@dataclass(frozen=True)
class Preview:
    text: str
    image: tuple | None = None
    model: object | None = None


def _plain(data):
    partial = len(data) > 65536
    text = data[:65536].decode("utf-8-sig", errors="replace")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "\ufffd", text)
    return text + ("\n… Preview limited to 64 KiB." if partial else "")


def _image(data, mime):
    from PIL import Image

    fmt = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP", "image/gif": "GIF"}[mime]
    with Image.open(io.BytesIO(data), formats=(fmt,)) as im:
        if not (0 < im.width <= 16384 and 0 < im.height <= 16384 and im.width * im.height <= 16000000):
            raise ValueError("Image too large")
        label = f"{im.width} × {im.height} · {fmt}" + (" · first frame" if fmt == "GIF" else "")
        im.thumbnail((620, 340))
        return Preview(label, (im.width, im.height, im.convert("RGBA").tobytes()))


def _wave(data):
    import numpy as np

    with wave.open(io.BytesIO(data), "rb") as src:
        channels, rate, frames = src.getnchannels(), src.getframerate(), src.getnframes()
        if (src.getsampwidth() != 2 or channels not in (1, 2) or not 8000 <= rate <= 192000
                or not 0 < frames * channels * 2 <= len(data)):
            raise ValueError("Unsupported audio")
        samples = np.frombuffer(src.readframes(frames), dtype="<i2").reshape(frames, channels)
    width, height = min(frames, 620), 140
    # Reduce each channel before taking absolute values. Avoid a second full copy of a long recording.
    starts = np.arange(width) * frames // width
    high = np.maximum.reduceat(samples, starts, axis=0).max(axis=1).astype("i4")
    low = np.minimum.reduceat(samples, starts, axis=0).min(axis=1).astype("i4")
    amplitude = np.maximum(np.maximum(high, -low) * 68 // 32768, 1)
    pixels = np.zeros((height, width, 4), dtype="u1")
    pixels[np.abs(np.arange(height)[:, None] - height // 2) <= amplitude] = (60, 158, 208, 255)
    return Preview(f"{frames / rate:.2f} seconds · {rate:,} Hz · {channels} channel(s)",
                   (width, height, pixels.tobytes()))


def preview(files, result):
    data = files.fetch(result)
    try:
        if result.mime in ("text/plain", "text/calendar", "text/csv", "application/json"):
            view = Preview(_plain(data))
        elif result.mime.startswith("image/"):
            view = _image(data, result.mime)
        elif result.mime == "audio/wav":
            view = _wave(data)
        elif result.mime == "model/gltf-binary":
            from kiosk_model import read_geometry
            scene = read_geometry(data)
            view = Preview(f"{scene.triangles:,} triangles · Drag or use arrows to turn. Use + and − to zoom.",
                           model=scene)
        else:
            view = Preview("Verified file. This format is available to save without opening it in the kiosk.")
    except Exception:
        # Decoder failures should never prevent saving the already verified original.
        view = Preview("Trollie cannot safely preview this file. The verified original is available to save.")
    files.check()
    return view

"""Isolated Pillow 13.0.0 still-image worker for Focus 2 photo batches.

Enforces Charter §3B (offline local processing) and anti-ceremony rules (zero fixture
allowlists; accepts arbitrary user PNG/JPEG/WebP files up to 16 MiB / 20 MP, strips
all EXIF/GPS metadata on export, and verifies decoded output dimensions).
Works both in-process when Pillow is present and via isolated `-IB` host Python
subprocess when running inside the pinned DBOS 3.7.0 runtime venv.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

try:
    from PIL import Image, ImageOps  # type: ignore
    HAS_PIL = True
except ImportError:  # pragma: no cover - pinned DBOS venv lacks PIL
    Image = None  # type: ignore
    ImageOps = None  # type: ignore
    HAS_PIL = False

HANDSFREE_LEVEL = "H0"  # Focus 2 headless photo worker; H2 voice arrives in Focus 4

MAX_INPUT_BYTES = 16 * 1024 * 1024
MAX_INPUT_PIXELS = 20_000_000
MAX_OUTPUT_SIDE = 8192
MAX_OUTPUT_PIXELS = 40_000_000
VALID_FITS = ("long", "width", "height", "percent")
VALID_FORMATS = ("jpeg", "png", "webp")
HOST_PIL_PYTHON = Path(
    os.environ.get(
        "HEXGENIE_PIL_PYTHON",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python", "Python311", "python.exe"),
    )
)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_params(raw: Any) -> dict[str, Any]:
    """Validate Stage 1B photo parameters strictly (matches photo-ops.mjs readParams)."""
    if not isinstance(raw, dict):
        raise ValueError("Invalid photo settings")
    allowed_keys = {"fit", "size", "format", "quality", "enlarge", "crop"}
    unknown = set(raw) - allowed_keys
    if unknown:
        raise ValueError(f"Unknown photo setting(s): {sorted(unknown)}")
    fit = raw.get("fit")
    fmt = raw.get("format")
    if fit not in VALID_FITS or fmt not in VALID_FORMATS:
        raise ValueError("Invalid fit or format")
    size = raw.get("size")
    lo, hi = (1, 400) if fit == "percent" else (16, MAX_OUTPUT_SIDE)
    if type(size) is not int or not (lo <= size <= hi):
        raise ValueError("Photo size out of range")
    quality = raw.get("quality", 0.86)
    if isinstance(quality, bool) or not isinstance(quality, (int, float)) or not (0.5 <= float(quality) <= 1.0):
        raise ValueError("Photo quality out of range")
    enlarge = raw.get("enlarge", False)
    if type(enlarge) is not bool:
        raise ValueError("Photo enlarge must be boolean")
    crop = raw.get("crop")
    clean_crop = None
    if crop is not None:
        if not isinstance(crop, dict) or set(crop) != {"left", "top", "width", "height"}:
            raise ValueError("Invalid crop rect")
        clean_crop = {}
        for k in ("left", "top", "width", "height"):
            v = crop[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not (0.0 <= float(v) <= 1.0):
                raise ValueError("Invalid crop coordinate")
            clean_crop[k] = float(v)
        if (
            clean_crop["width"] <= 0
            or clean_crop["height"] <= 0
            or clean_crop["left"] + clean_crop["width"] > 1.0000001
            or clean_crop["top"] + clean_crop["height"] > 1.0000001
        ):
            raise ValueError("Crop rect out of bounds")
    return {
        "fit": fit,
        "size": size,
        "format": fmt,
        "quality": float(quality),
        "enlarge": enlarge,
        "crop": clean_crop,
    }


def _round_half_away(val: float) -> int:
    # Match JS Math.round for positive dimensions cleanly
    return int(val + 0.5)


def plan_dimensions(src_w: int, src_h: int, params: dict[str, Any]) -> dict[str, Any]:
    """Compute exact output dimensions and crop box (matches photo-ops.mjs plan)."""
    crop = params.get("crop")
    x, y, w, h = 0, 0, src_w, src_h
    if crop:
        x = min(src_w - 1, _round_half_away(crop["left"] * src_w))
        y = min(src_h - 1, _round_half_away(crop["top"] * src_h))
        w = max(1, min(src_w - x, _round_half_away(crop["width"] * src_w)))
        h = max(1, min(src_h - y, _round_half_away(crop["height"] * src_h)))

    fit, size = params["fit"], params["size"]
    if fit == "long":
        scale = size / max(w, h)
    elif fit == "width":
        scale = size / w
    elif fit == "height":
        scale = size / h
    else:
        scale = size / 100.0
    if scale > 1.0 and not params["enlarge"]:
        scale = 1.0
    out_w = max(1, _round_half_away(w * scale))
    out_h = max(1, _round_half_away(h * scale))
    if out_w > MAX_OUTPUT_SIDE or out_h > MAX_OUTPUT_SIDE or out_w * out_h > MAX_OUTPUT_PIXELS:
        raise ValueError("Planned output exceeds 40 MP / 8192 px safety limit")
    return {"width": out_w, "height": out_h, "crop": (x, y, x + w, y + h)}


def validate_still(raw_bytes: bytes, params: dict[str, Any]) -> None:
    """Check a complete, decodable source and the output geometry before a tile stores any bytes."""
    if not raw_bytes or len(raw_bytes) > MAX_INPUT_BYTES:
        raise ValueError("Input photo empty or exceeds 16 MiB limit")
    if not HAS_PIL:
        # The isolated worker uses the same decoder and bounds on a host without Pillow.
        resize_still(raw_bytes, params)
        return
    formats = ("PNG", "JPEG", "WEBP")
    try:
        with Image.open(io.BytesIO(raw_bytes), formats=formats) as im:
            if im.width * im.height > MAX_INPUT_PIXELS or getattr(im, "is_animated", False):
                raise ValueError("Choose a single still image up to 20 megapixels")
            # A decoder can recover a prefix even when the final block was never received.
            if ((im.format == "PNG" and not raw_bytes.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82"))
                    or (im.format == "JPEG" and b"\xff\xd9" not in raw_bytes[-16:])
                    or (im.format == "WEBP" and int.from_bytes(raw_bytes[4:8], "little") + 8 != len(raw_bytes))):
                raise ValueError("Incomplete photo")
            im.verify()
        with Image.open(io.BytesIO(raw_bytes), formats=formats) as im:
            im.load()
            size = ImageOps.exif_transpose(im).size
    except (Image.DecompressionBombError, OSError, SyntaxError, EOFError, ValueError) as exc:
        raise ValueError("Select complete JPEG, PNG or WebP still photos up to 20 megapixels") from exc
    plan_dimensions(*size, validate_params(params))


def _resize_in_process(raw_bytes: bytes, params: dict[str, Any]) -> dict[str, Any]:
    if not HAS_PIL:
        raise RuntimeError("Pillow is not installed in this Python environment")
    if len(raw_bytes) > MAX_INPUT_BYTES:
        raise ValueError("Input photo exceeds 16 MiB limit")
    clean = validate_params(params)

    with Image.open(io.BytesIO(raw_bytes), formats=("PNG", "JPEG", "WEBP")) as im:
        if getattr(im, "is_animated", False):
            raise ValueError("Animated images are unsupported")
        if im.width * im.height > MAX_INPUT_PIXELS:
            raise ValueError("Input photo exceeds 20 megapixels")
        transposed = ImageOps.exif_transpose(im).convert("RGBA")

    orig_w, orig_h = transposed.size
    geom = plan_dimensions(orig_w, orig_h, clean)
    cx0, cy0, cx1, cy1 = geom["crop"]
    if (cx0, cy0, cx1, cy1) != (0, 0, orig_w, orig_h):
        transposed = transposed.crop((cx0, cy0, cx1, cy1))

    target_w, target_h = geom["width"], geom["height"]
    if transposed.size != (target_w, target_h):
        resized = transposed.resize((target_w, target_h), Image.Resampling.LANCZOS)
    else:
        resized = transposed

    pil_fmt = {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP"}[clean["format"]]
    if pil_fmt == "JPEG":
        # Strip alpha by compositing cleanly onto white, zero EXIF/GPS saved.
        flat = Image.new("RGB", resized.size, "white")
        flat.paste(resized, mask=resized.getchannel("A"))
        save_img = flat
    else:
        save_img = resized

    buf = io.BytesIO()
    save_kwargs: dict[str, Any] = {"format": pil_fmt}
    if pil_fmt in ("JPEG", "WEBP"):
        save_kwargs["quality"] = max(50, min(100, round(clean["quality"] * 100)))
    # Never write exif/icc/info back to strip all metadata (M06 metadata:'strip-all').
    save_img.save(buf, **save_kwargs)
    out_bytes = buf.getvalue()

    with Image.open(io.BytesIO(out_bytes), formats=(pil_fmt,)) as verified:
        verified.load()
        if verified.size != (target_w, target_h):
            raise RuntimeError("Reopen verification failed dimension check")
        pixels_sha = sha256_hex(verified.convert("RGBA").tobytes())

    return {
        "ok": True,
        "output_b64": base64.b64encode(out_bytes).decode("ascii"),
        "width": target_w,
        "height": target_h,
        "original_width": orig_w,
        "original_height": orig_h,
        "bytes": len(out_bytes),
        "format": clean["format"],
        "mime": {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp"}[clean["format"]],
        "sha256": sha256_hex(out_bytes),
        "pixels_sha256": pixels_sha,
    }


def resize_still(raw_bytes: bytes, params: dict[str, Any]) -> dict[str, Any]:
    """Resize/crop/re-encode one still photo; delegates to isolated -IB host Python when PIL is absent."""
    if HAS_PIL:
        return _resize_in_process(raw_bytes, params)
    py_exe = HOST_PIL_PYTHON if HOST_PIL_PYTHON.is_file() else Path("python")
    payload = json.dumps(
        {"bytes_b64": base64.b64encode(raw_bytes).decode("ascii"), "params": params}
    )
    proc = subprocess.run(
        [str(py_exe), "-IB", str(Path(__file__).resolve()), "--stdio"],
        input=payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"pillow_worker subprocess failed ({proc.returncode}): {proc.stderr.strip()[:300]}")
    res = json.loads(proc.stdout)
    if not res.get("ok"):
        raise ValueError(res.get("error", "pillow_worker failed"))
    return res


def main(argv: list[str] | None = None) -> int:
    if argv and argv[0] == "--stdio":
        try:
            req = json.loads(sys.stdin.read())
            raw_bytes = base64.b64decode(req["bytes_b64"], validate=True)
            out = _resize_in_process(raw_bytes, req["params"])
        except Exception as exc:  # pragma: no cover - CLI error serialization
            print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))
            return 0
        print(json.dumps(out))
        return 0
    raise SystemExit("usage: pillow_worker.py --stdio")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

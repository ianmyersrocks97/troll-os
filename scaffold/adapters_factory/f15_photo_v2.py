"""Focus 15 Wave 1 — Lane 1: Photo Studio v2 (local non-destructive image pipeline).

Charter & governance metadata:
- HANDSFREE_LEVEL = "H1"
- CHARTER_SECTION = "Focus15-PhotoV2"
- DATA_CLASS_MAX = "P1"
- REGISTRY_ENTRY = "f15.photo_v2"

Security & license boundaries:
- 100% offline local processing; zero network calls, zero auto-downloaded weights.
- Reuses confine_path, sha256_file, validate_workspace_root, and UnsafeMediaPathError
  from scaffold.adapters_factory.media_3d (read-only import).
- Reuses is_protected from scaffold.v4_governance.retention and _is_link from
  scaffold.stage6 for hardlink/symlink/reparse-point/reserved-name/protected-root
  confinement on both reads and writes.
- Background removal strictly allowlists permissive models (u2net, isnet, birefnet)
  mapped via REMBG_MODEL_MAP to real upstream rembg model IDs (u2net, isnet-general-use,
  birefnet-general), blocks non-commercial bria* and unmapped models (DisallowedModelError),
  structurally prevents auto-downloads by pre-verifying the exact {rembg_id}.onnx regular
  weight file inside u2net_home (with optional SHA-256 pinning) before any subprocess call,
  sets REMBG_OFFLINE=1 / HF_HUB_OFFLINE=1 as advisory-only defense-in-depth env vars,
  invokes subprocesses with shell=False only, and fails closed honestly when the rembg CLI
  or exact offline weights are unavailable.
- Source files are never mutated; SHA-256 immutability is verified on every transform.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
from typing import Any, Callable
import unicodedata
import warnings

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, UnidentifiedImageError

from scaffold.adapters_factory.media_paths import (
    UnsafeMediaPathError,
    confine_path,
    sha256_file,
    validate_workspace_root,
)
from scaffold.stage6 import _is_link
from scaffold.v4_governance.retention import is_protected

HANDSFREE_LEVEL = "H1"
CHARTER_SECTION = "Focus15-PhotoV2"
DATA_CLASS_MAX = "P1"
REGISTRY_ENTRY = "f15.photo_v2"

ALLOWED_REMBG_MODELS: frozenset[str] = frozenset({"u2net", "isnet", "birefnet"})
REMBG_MODEL_MAP: dict[str, str] = {
    "u2net": "u2net",
    "isnet": "isnet-general-use",
    "isnet-general-use": "isnet-general-use",
    "birefnet": "birefnet-general",
    "birefnet-general": "birefnet-general",
}
BANNED_REMBG_MODELS: frozenset[str] = frozenset({
    "bria-rmbg",
    "bria-rmbg-1.4",
    "bria-rmbg-2.0",
})
ALLOWED_OPS: frozenset[str] = frozenset({
    "crop",
    "rotate",
    "exposure",
    "contrast",
    "saturation",
    "curves",
    "lut_1d",
    "lut_3d",
    "sharpen",
    "denoise",
    "strip_exif",
})

MAX_IMAGE_PIXELS = 40_000_000
MAX_PIPELINE_OPS = 64
DEFAULT_REMBG_TIMEOUT_SEC = 120

_EXIF_GPS_IFD_TAG = 0x8825  # 34853
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_DRIVE_ROOT_SEG_RE = re.compile(r"^[A-Za-z]:$")
_SHORT_NAME_83_RE = re.compile(r"~\d+")
_RESERVED_WIN_NAMES: frozenset[str] = frozenset({
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "CONIN$",
    "CONOUT$",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
    "COM\u00b9",
    "COM\u00b2",
    "COM\u00b3",
    "LPT\u00b9",
    "LPT\u00b2",
    "LPT\u00b3",
})
_EXT_TO_FORMAT: dict[str, str] = {
    ".png": "PNG",
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".webp": "WEBP",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".bmp": "BMP",
}
_EXIF_CAPABLE_FORMATS: frozenset[str] = frozenset({"JPEG", "TIFF", "WEBP", "PNG"})
_CURVE_CHANNELS: frozenset[str] = frozenset({"rgb", "r", "g", "b"})


class PhotoV2Error(ValueError):
    """Raised on invalid photo pipeline specs, unsafe paths, or decode/offline errors."""


class DisallowedModelError(PermissionError):
    """Raised when a requested rembg model is banned or outside ALLOWED_REMBG_MODELS."""


class ProtectedPhotoError(PermissionError):
    """Raised when a raw or resolved path touches a protected owner asset or root."""


# ---------------------------------------------------------------------------
# Path confinement (media_3d.confine_path + retention.is_protected + link/hardlink guards)
# ---------------------------------------------------------------------------

def _has_control_or_nul(raw: str) -> bool:
    return any(
        ord(ch) < 32 or ord(ch) == 127 or unicodedata.category(ch) == "Cc"
        for ch in raw
    )


def _has_bidi_or_zero_width(raw: str) -> bool:
    for ch in raw:
        cp = ord(ch)
        if (
            0x200B <= cp <= 0x200F
            or 0x202A <= cp <= 0x202E
            or 0x2066 <= cp <= 0x2069
            or cp == 0xFEFF
        ):
            return True
    return False


def _has_unc_or_device_prefix(raw: str) -> bool:
    norm = raw.replace("\\", "/")
    upper = norm.upper()
    return (
        upper.startswith(("//?/", "//./", "/??/"))
        or upper in ("//?", "//.", "/??")
        or norm.startswith("//")
        or "GLOBALROOT" in upper
    )


def _path_is_link(p: Path) -> bool:
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    try:
        if p.is_symlink() or os.path.islink(p):
            return True
    except OSError:
        return True
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    if bool(getattr(st, "st_file_attributes", 0) & reparse_attr):
        return True
    return _is_link(p)


def _reject_links_between(candidate: Path, stop_at: Path | None = None) -> None:
    stop_norm = os.path.normcase(str(stop_at)) if stop_at is not None else None
    for q in (candidate, *candidate.parents):
        if _path_is_link(q):
            raise PhotoV2Error(f"symlink/junction refused: {q}")
        if stop_norm is not None and os.path.normcase(str(q)) == stop_norm:
            break


def _extract_checked_segments(raw: str, root: Path) -> list[str]:
    raw_norm = raw.replace("\\", "/")
    root_norm = str(root).replace("\\", "/").rstrip("/")
    raw_cmp = os.path.normcase(raw_norm)
    root_cmp = os.path.normcase(root_norm)
    if raw_cmp == root_cmp:
        return []
    if raw_cmp.startswith(root_cmp + "/"):
        tail = raw_norm[len(root_norm) + 1 :]
        return [s for s in tail.split("/") if s != ""]
    return [s for s in raw_norm.split("/") if s != ""]


def _validate_filename_segments(segments: list[str], *, raw_for_err: str) -> None:
    for idx, seg in enumerate(segments):
        if not seg or seg == ".":
            continue
        if idx == 0 and _DRIVE_ROOT_SEG_RE.fullmatch(seg):
            continue
        if _has_bidi_or_zero_width(seg):
            raise PhotoV2Error(f"BiDi or zero-width character rejected: {seg!r}")
        if seg == ".." or seg.strip(" ") == "..":
            raise PhotoV2Error(f"path traversal rejected: {raw_for_err!r}")
        if seg.endswith(".") or seg.endswith(" "):
            raise PhotoV2Error(f"trailing dot or space rejected: {seg!r}")
        base_raw = seg.split(".", 1)[0].rstrip(" ").upper()
        base_nfkc = unicodedata.normalize("NFKC", base_raw).rstrip(" ").upper()
        if base_raw in _RESERVED_WIN_NAMES or base_nfkc in _RESERVED_WIN_NAMES:
            raise PhotoV2Error(f"Windows reserved device name rejected: {seg!r}")
        if _SHORT_NAME_83_RE.search(seg):
            raise PhotoV2Error(f"8.3 short-name pattern rejected: {seg!r}")


def _assert_not_hardlink_file(path: Path) -> None:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise PhotoV2Error(f"unable to lstat path {path}: {exc}") from exc
    if stat.S_ISLNK(st.st_mode) or _path_is_link(path):
        raise PhotoV2Error(f"symlink/junction refused: {path}")
    if stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
        raise PhotoV2Error(f"hardlinked file refused (st_nlink={st.st_nlink}): {path}")


def _confine_photo_path(
    path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    must_exist: bool = False,
    allow_dir: bool = False,
    write: bool = False,
) -> Path:
    if workspace_root is None:
        raise PhotoV2Error("workspace_root is required")
    raw_root_str = os.fspath(workspace_root)
    if (
        not isinstance(raw_root_str, str)
        or not raw_root_str.strip()
        or _has_control_or_nul(raw_root_str)
        or _has_bidi_or_zero_width(raw_root_str)
    ):
        raise PhotoV2Error("invalid workspace_root")
    if _has_unc_or_device_prefix(raw_root_str):
        raise PhotoV2Error(f"UNC/device workspace_root refused: {raw_root_str!r}")
    raw_root_path = Path(raw_root_str)
    if _path_is_link(raw_root_path):
        raise PhotoV2Error(f"symlink/junction workspace_root refused: {raw_root_path}")
    try:
        root = validate_workspace_root(workspace_root)
    except UnsafeMediaPathError as exc:
        raise PhotoV2Error(str(exc)) from exc

    if is_protected(raw_root_str) or is_protected(str(root)):
        raise ProtectedPhotoError(f"protected workspace_root refused: {root}")

    if path is None:
        raise PhotoV2Error("path is required")
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw.strip():
        raise PhotoV2Error("empty path rejected")
    if _has_control_or_nul(raw):
        raise PhotoV2Error(f"control or NUL character rejected in path: {raw!r}")
    if _has_bidi_or_zero_width(raw):
        raise PhotoV2Error(f"BiDi or zero-width character rejected in path: {raw!r}")
    if _has_unc_or_device_prefix(raw):
        raise PhotoV2Error(f"UNC/device path refused: {raw!r}")
    if is_protected(raw):
        raise ProtectedPhotoError(f"protected asset path refused: {raw!r}")

    has_drive_prefix = (
        len(raw) >= 3
        and raw[0].isascii()
        and raw[0].isalpha()
        and raw[1] == ":"
        and raw[2] in ("\\", "/")
    )
    colon_tail = raw[2:] if has_drive_prefix else raw
    if ":" in colon_tail:
        raise PhotoV2Error(f"alternate data stream or colon path rejected: {raw!r}")

    raw_segments = _extract_checked_segments(raw, root)
    _validate_filename_segments(raw_segments, raw_for_err=raw)

    raw_path = Path(raw)
    candidate = raw_path if raw_path.is_absolute() else (root / raw_path)
    if raw_path.is_absolute():
        _reject_links_between(candidate)
    else:
        _reject_links_between(candidate, stop_at=root)

    try:
        resolved = confine_path(
            raw,
            root,
            must_exist=must_exist,
            allow_dir=allow_dir,
        )
    except UnsafeMediaPathError as exc:
        raise PhotoV2Error(str(exc)) from exc

    rel_posix = resolved.relative_to(root).as_posix()
    if is_protected(str(resolved)) or is_protected(rel_posix):
        raise ProtectedPhotoError(f"protected asset path refused: {resolved}")

    if rel_posix != ".":
        _validate_filename_segments(list(resolved.relative_to(root).parts), raw_for_err=str(resolved))

    if _path_is_link(resolved):
        raise PhotoV2Error(f"symlink/junction resolved path refused: {resolved}")

    _assert_not_hardlink_file(resolved)
    if write and resolved.exists() and not allow_dir and not resolved.is_file():
        raise PhotoV2Error(f"destination is not a regular file: {resolved}")
    return resolved


def _is_same_target(src: Path, dst: Path) -> bool:
    if os.path.normcase(str(src.resolve(strict=False))) == os.path.normcase(
        str(dst.resolve(strict=False))
    ):
        return True
    if src.exists() and dst.exists():
        try:
            return os.path.samefile(src, dst)
        except OSError:
            return False
    return False


def _safe_read_bytes(path: Path) -> bytes:
    pre_st = os.lstat(path)
    if stat.S_ISLNK(pre_st.st_mode) or not stat.S_ISREG(pre_st.st_mode):
        raise PhotoV2Error(f"expected regular non-symlink file: {path}")
    if pre_st.st_nlink > 1:
        raise PhotoV2Error(f"hardlinked file refused (st_nlink={pre_st.st_nlink}): {path}")

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(str(path), flags)
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode):
            raise PhotoV2Error(f"TOCTOU violation: fd is not a regular file: {path}")
        if fst.st_nlink > 1:
            raise PhotoV2Error(f"hardlinked file refused during read (st_nlink={fst.st_nlink}): {path}")
        if pre_st.st_ino and fst.st_ino and (pre_st.st_ino != fst.st_ino or pre_st.st_dev != fst.st_dev):
            raise PhotoV2Error(f"TOCTOU swap detected on {path}")
        chunks: list[bytes] = []
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _safe_atomic_write_bytes(dst: Path, data: bytes, root: Path) -> None:
    parent = dst.parent
    parent.mkdir(parents=True, exist_ok=True)
    _reject_links_between(parent, stop_at=root)
    _assert_not_hardlink_file(dst)

    tmp_path = parent / f".{dst.name}.{secrets.token_hex(8)}.tmp"
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_BINARY", 0)
    )
    fd = os.open(str(tmp_path), flags, 0o600)
    try:
        view = memoryview(data)
        written = 0
        while written < len(view):
            n = os.write(fd, view[written:])
            if n <= 0:
                raise OSError("short write during atomic photo output")
            written += n
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        tmp_path.unlink(missing_ok=True)
        raise
    os.close(fd)

    try:
        _reject_links_between(dst, stop_at=root)
        _assert_not_hardlink_file(dst)
        os.replace(tmp_path, dst)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _open_image_checked(raw_bytes: bytes, *, load: bool = False) -> Image.Image:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(raw_bytes))
            width, height = img.size
            if width <= 0 or height <= 0:
                img.close()
                raise PhotoV2Error("image dimensions must be positive")
            if width * height > MAX_IMAGE_PIXELS:
                img.close()
                raise PhotoV2Error(
                    f"image pixel count {width * height} exceeds limit {MAX_IMAGE_PIXELS}"
                )
            if load:
                img.load()
            return img
    except PhotoV2Error:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise PhotoV2Error(f"decompression bomb limit exceeded: {exc}") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise PhotoV2Error(f"unable to decode image: {exc}") from exc


def _inspect_exif_flags(img: Image.Image) -> tuple[bool, bool, bytes | None]:
    raw_exif = img.info.get("exif")
    exif_bytes = bytes(raw_exif) if isinstance(raw_exif, (bytes, bytearray)) and raw_exif else None
    has_exif = bool(exif_bytes)
    has_gps = False
    try:
        exif = img.getexif()
    except (KeyError, ValueError, TypeError, OSError, AttributeError):
        exif = None
    if exif:
        if len(exif) > 0:
            has_exif = True
        if _EXIF_GPS_IFD_TAG in exif:
            has_gps = True
        else:
            try:
                gps_ifd = exif.get_ifd(_EXIF_GPS_IFD_TAG)
                if gps_ifd:
                    has_gps = True
            except (KeyError, ValueError, TypeError, OSError, AttributeError):
                pass
        if exif_bytes is None:
            try:
                serialized = exif.tobytes()
                if serialized:
                    exif_bytes = serialized
            except (ValueError, TypeError, OSError):
                pass
    return has_exif, has_gps, exif_bytes


# ---------------------------------------------------------------------------
# Numeric validators & pipeline validation
# ---------------------------------------------------------------------------

def _finite_float(val: Any, name: str, lo: float | None = None, hi: float | None = None) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise PhotoV2Error(f"{name} must be a finite number")
    num = float(val)
    if not math.isfinite(num):
        raise PhotoV2Error(f"{name} must be finite")
    if lo is not None and num < lo:
        raise PhotoV2Error(f"{name} must be >= {lo}, got {num}")
    if hi is not None and num > hi:
        raise PhotoV2Error(f"{name} must be <= {hi}, got {num}")
    return num


def _exact_int(val: Any, name: str, lo: int | None = None, hi: int | None = None) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise PhotoV2Error(f"{name} must be an integer")
    if lo is not None and val < lo:
        raise PhotoV2Error(f"{name} must be >= {lo}, got {val}")
    if hi is not None and val > hi:
        raise PhotoV2Error(f"{name} must be <= {hi}, got {val}")
    return val


def _check_keys(item: dict[str, Any], allowed: set[str], op_name: str) -> None:
    extra = set(item.keys()) - allowed
    if extra:
        raise PhotoV2Error(f"unknown key(s) for op {op_name!r}: {sorted(extra)}")


def validate_pipeline(ops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Strictly validate a non-destructive photo adjustment pipeline."""
    if not isinstance(ops, list):
        raise PhotoV2Error("ops must be a list of dicts")
    if len(ops) > MAX_PIPELINE_OPS:
        raise PhotoV2Error(f"pipeline exceeds max op count ({MAX_PIPELINE_OPS})")

    validated: list[dict[str, Any]] = []
    for idx, item in enumerate(ops):
        if not isinstance(item, dict):
            raise PhotoV2Error(f"op[{idx}] must be a dict")
        op_name = item.get("op")
        if not isinstance(op_name, str) or op_name not in ALLOWED_OPS:
            raise PhotoV2Error(f"unknown or disallowed op at index {idx}: {op_name!r}")

        if op_name == "crop":
            _check_keys(item, {"op", "box"}, op_name)
            box = item.get("box")
            if not isinstance(box, (list, tuple)) or len(box) != 4:
                raise PhotoV2Error("crop.box must be a 4-element list [left, top, right, bottom]")
            left = _exact_int(box[0], "crop.box[0]", lo=0)
            top = _exact_int(box[1], "crop.box[1]", lo=0)
            right = _exact_int(box[2], "crop.box[2]", lo=1)
            bottom = _exact_int(box[3], "crop.box[3]", lo=1)
            if right <= left or bottom <= top:
                raise PhotoV2Error("crop.box must satisfy left < right and top < bottom")
            validated.append({"op": "crop", "box": [left, top, right, bottom]})

        elif op_name == "rotate":
            _check_keys(item, {"op", "angle", "expand"}, op_name)
            angle = _finite_float(item.get("angle"), "rotate.angle", lo=-360.0, hi=360.0)
            expand = item.get("expand", True)
            if not isinstance(expand, bool):
                raise PhotoV2Error("rotate.expand must be a boolean")
            validated.append({"op": "rotate", "angle": angle, "expand": expand})

        elif op_name == "exposure":
            _check_keys(item, {"op", "stops", "factor"}, op_name)
            has_stops = "stops" in item
            has_factor = "factor" in item
            if has_stops == has_factor:
                raise PhotoV2Error("exposure requires exactly one of 'stops' or 'factor'")
            if has_stops:
                stops = _finite_float(item["stops"], "exposure.stops", lo=-2.0, hi=2.0)
                validated.append({"op": "exposure", "stops": stops})
            else:
                factor = _finite_float(item["factor"], "exposure.factor", lo=0.0, hi=4.0)
                validated.append({"op": "exposure", "factor": factor})

        elif op_name in ("contrast", "saturation"):
            _check_keys(item, {"op", "factor"}, op_name)
            factor = _finite_float(item.get("factor"), f"{op_name}.factor", lo=0.0, hi=4.0)
            validated.append({"op": op_name, "factor": factor})

        elif op_name == "curves":
            _check_keys(item, {"op", "points", "channel"}, op_name)
            points_raw = item.get("points")
            if not isinstance(points_raw, list) or not (2 <= len(points_raw) <= 64):
                raise PhotoV2Error("curves.points must be a list of 2..64 [x, y] pairs")
            points: list[list[float]] = []
            prev_x = -1.0
            for p_idx, pair in enumerate(points_raw):
                if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                    raise PhotoV2Error(f"curves.points[{p_idx}] must be an [x, y] pair")
                x = _finite_float(pair[0], f"curves.points[{p_idx}][0]", lo=0.0, hi=1.0)
                y = _finite_float(pair[1], f"curves.points[{p_idx}][1]", lo=0.0, hi=1.0)
                if x <= prev_x:
                    raise PhotoV2Error("curves.points x values must be strictly increasing")
                prev_x = x
                points.append([x, y])
            channel = item.get("channel", "rgb")
            if not isinstance(channel, str) or channel not in _CURVE_CHANNELS:
                raise PhotoV2Error(f"curves.channel must be one of {sorted(_CURVE_CHANNELS)}")
            validated.append({"op": "curves", "points": points, "channel": channel})

        elif op_name == "lut_1d":
            _check_keys(item, {"op", "table"}, op_name)
            table_raw = item.get("table")
            if not isinstance(table_raw, list) or not (2 <= len(table_raw) <= 256):
                raise PhotoV2Error("lut_1d.table must be a list of length 2..256")
            table = [
                _finite_float(v, f"lut_1d.table[{i}]", lo=0.0, hi=1.0)
                for i, v in enumerate(table_raw)
            ]
            validated.append({"op": "lut_1d", "table": table})

        elif op_name == "lut_3d":
            _check_keys(item, {"op", "size", "table"}, op_name)
            size = _exact_int(item.get("size"), "lut_3d.size", lo=2, hi=17)
            table_raw = item.get("table")
            expected = size ** 3
            if not isinstance(table_raw, list) or len(table_raw) != expected:
                raise PhotoV2Error(
                    f"lut_3d.table must be a list of size**3 ({expected}) [r, g, b] triples"
                )
            table3d: list[list[float]] = []
            for i, rgb in enumerate(table_raw):
                if not isinstance(rgb, (list, tuple)) or len(rgb) != 3:
                    raise PhotoV2Error(f"lut_3d.table[{i}] must be a 3-element [r, g, b] triple")
                table3d.append([
                    _finite_float(rgb[0], f"lut_3d.table[{i}][0]", lo=0.0, hi=1.0),
                    _finite_float(rgb[1], f"lut_3d.table[{i}][1]", lo=0.0, hi=1.0),
                    _finite_float(rgb[2], f"lut_3d.table[{i}][2]", lo=0.0, hi=1.0),
                ])
            validated.append({"op": "lut_3d", "size": size, "table": table3d})

        elif op_name == "sharpen":
            _check_keys(item, {"op", "amount"}, op_name)
            amount = _finite_float(item.get("amount", 1.0), "sharpen.amount", lo=0.0, hi=5.0)
            validated.append({"op": "sharpen", "amount": amount})

        elif op_name == "denoise":
            _check_keys(item, {"op", "size"}, op_name)
            size = _exact_int(item.get("size", 3), "denoise.size", lo=1, hi=7)
            if size % 2 == 0:
                raise PhotoV2Error("denoise.size must be an odd integer in {1, 3, 5, 7}")
            validated.append({"op": "denoise", "size": size})

        elif op_name == "strip_exif":
            _check_keys(item, {"op"}, op_name)
            validated.append({"op": "strip_exif"})

    return validated


# ---------------------------------------------------------------------------
# Image inspection & non-destructive pipeline execution
# ---------------------------------------------------------------------------

def inspect_photo(src_path: str | os.PathLike[str], workspace_root: str | os.PathLike[str]) -> dict[str, Any]:
    """Read-only Pillow inspection returning dimensions, format, mode, EXIF/GPS flags, and SHA-256."""
    src = _confine_photo_path(src_path, workspace_root, must_exist=True, allow_dir=False, write=False)
    raw_bytes = _safe_read_bytes(src)
    digest = sha256_file(src)
    if digest != hashlib.sha256(raw_bytes).hexdigest():
        raise PhotoV2Error("source changed during inspect (TOCTOU)")

    img = _open_image_checked(raw_bytes, load=False)
    try:
        has_exif, has_gps, _ = _inspect_exif_flags(img)
        return {
            "path": str(src),
            "sha256": digest,
            "width": int(img.width),
            "height": int(img.height),
            "format": img.format,
            "mode": img.mode,
            "has_exif": has_exif,
            "has_gps": has_gps,
            "byte_size": len(raw_bytes),
        }
    finally:
        img.close()


def _apply_lut_1d(rgb: Image.Image, table_256: np.ndarray, channel: str = "rgb") -> Image.Image:
    lut_list = table_256.tolist()
    if channel == "rgb":
        return rgb.point(lut_list * 3)
    r, g, b = rgb.split()
    if channel == "r":
        r = r.point(lut_list)
    elif channel == "g":
        g = g.point(lut_list)
    elif channel == "b":
        b = b.point(lut_list)
    return Image.merge("RGB", (r, g, b))


def _apply_lut_3d(rgb: Image.Image, size: int, table: list[list[float]]) -> Image.Image:
    """Trilinear interpolation over an S x S x S RGB cube (R fastest, G middle, B slowest)."""
    cube = np.asarray(table, dtype=np.float64).reshape((size, size, size, 3))
    arr = np.asarray(rgb, dtype=np.float64) / 255.0
    coords = np.clip(arr, 0.0, 1.0) * float(size - 1)

    i0 = np.clip(np.floor(coords).astype(np.int32), 0, size - 2)
    i1 = i0 + 1
    f = coords - i0

    r0, g0, b0 = i0[..., 0], i0[..., 1], i0[..., 2]
    r1, g1, b1 = i1[..., 0], i1[..., 1], i1[..., 2]
    fr = f[..., 0:1]
    fg = f[..., 1:2]
    fb = f[..., 2:3]

    c000 = cube[b0, g0, r0]
    c100 = cube[b0, g0, r1]
    c010 = cube[b0, g1, r0]
    c110 = cube[b0, g1, r1]
    c001 = cube[b1, g0, r0]
    c101 = cube[b1, g0, r1]
    c011 = cube[b1, g1, r0]
    c111 = cube[b1, g1, r1]

    c00 = c000 * (1.0 - fr) + c100 * fr
    c10 = c010 * (1.0 - fr) + c110 * fr
    c01 = c001 * (1.0 - fr) + c101 * fr
    c11 = c011 * (1.0 - fr) + c111 * fr

    c0 = c00 * (1.0 - fg) + c10 * fg
    c1 = c01 * (1.0 - fg) + c11 * fg

    out = c0 * (1.0 - fb) + c1 * fb
    out_u8 = np.clip(np.rint(out * 255.0), 0, 255).astype(np.uint8)
    return Image.fromarray(out_u8, mode="RGB")


def _extract_rgb_and_alpha(img: Image.Image) -> tuple[Image.Image, Image.Image | None]:
    has_alpha = img.mode in ("RGBA", "LA", "PA") or (
        img.mode == "P" and "transparency" in img.info
    )
    if has_alpha:
        rgba = img.convert("RGBA")
        r, g, b, a = rgba.split()
        return Image.merge("RGB", (r, g, b)), a
    return img.convert("RGB"), None


def _recombine_alpha(rgb: Image.Image, alpha: Image.Image | None) -> Image.Image:
    if alpha is None:
        return rgb
    r, g, b = rgb.split()
    return Image.merge("RGBA", (r, g, b, alpha))


def apply_photo_pipeline(
    src_path: str | os.PathLike[str],
    dst_path: str | os.PathLike[str],
    ops: list[dict[str, Any]],
    workspace_root: str | os.PathLike[str],
    *,
    strip_exif: bool = True,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Apply a validated non-destructive adjustment stack, preserving source immutability."""
    if not isinstance(strip_exif, bool):
        raise PhotoV2Error("strip_exif must be a boolean")
    if not isinstance(overwrite, bool):
        raise PhotoV2Error("overwrite must be a boolean")

    validated_ops = validate_pipeline(ops)
    root = validate_workspace_root(workspace_root)
    src = _confine_photo_path(src_path, root, must_exist=True, allow_dir=False, write=False)
    dst = _confine_photo_path(dst_path, root, must_exist=False, allow_dir=False, write=True)

    if _is_same_target(src, dst):
        raise PhotoV2Error("src_path and dst_path must differ (non-destructive pipeline)")

    dst_ext = dst.suffix.lower()
    if dst_ext not in _EXT_TO_FORMAT:
        raise PhotoV2Error(
            f"unsupported output format extension {dst_ext!r}; allowed: {sorted(_EXT_TO_FORMAT)}"
        )
    out_format = _EXT_TO_FORMAT[dst_ext]

    if dst.exists():
        if not overwrite:
            raise FileExistsError(f"destination already exists (pass overwrite=True): {dst}")
        _assert_not_hardlink_file(dst)

    src_bytes = _safe_read_bytes(src)
    source_sha_before = sha256_file(src)
    if source_sha_before != hashlib.sha256(src_bytes).hexdigest():
        raise PhotoV2Error("source changed during read (TOCTOU)")

    src_img = _open_image_checked(src_bytes, load=True)
    try:
        _, _, orig_exif_bytes = _inspect_exif_flags(src_img)
        rgb, alpha = _extract_rgb_and_alpha(src_img)
    finally:
        src_img.close()

    orig_rgb_ref = rgb.copy()
    effective_strip_exif = strip_exif or any(o["op"] == "strip_exif" for o in validated_ops)

    for op in validated_ops:
        name = op["op"]
        if name == "crop":
            left, top, right, bottom = op["box"]
            if right > rgb.width or bottom > rgb.height:
                raise PhotoV2Error(
                    f"crop box {op['box']} exceeds image bounds ({rgb.width}, {rgb.height})"
                )
            rgb = rgb.crop((left, top, right, bottom))
            if alpha is not None:
                alpha = alpha.crop((left, top, right, bottom))
        elif name == "rotate":
            angle = op["angle"]
            expand = op["expand"]
            rgb = rgb.rotate(angle, resample=Image.BICUBIC, expand=expand)
            if alpha is not None:
                alpha = alpha.rotate(angle, resample=Image.BICUBIC, expand=expand)
            if rgb.width * rgb.height > MAX_IMAGE_PIXELS:
                raise PhotoV2Error(
                    f"rotated image pixel count {rgb.width * rgb.height} exceeds limit {MAX_IMAGE_PIXELS}"
                )
        elif name == "exposure":
            factor = op["factor"] if "factor" in op else (2.0 ** op["stops"])
            rgb = ImageEnhance.Brightness(rgb).enhance(factor)
        elif name == "contrast":
            rgb = ImageEnhance.Contrast(rgb).enhance(op["factor"])
        elif name == "saturation":
            rgb = ImageEnhance.Color(rgb).enhance(op["factor"])
        elif name == "curves":
            xs = np.asarray([p[0] for p in op["points"]], dtype=np.float64)
            ys = np.asarray([p[1] for p in op["points"]], dtype=np.float64)
            grid = np.linspace(0.0, 1.0, 256)
            mapped = np.clip(np.rint(np.interp(grid, xs, ys) * 255.0), 0, 255).astype(np.uint8)
            rgb = _apply_lut_1d(rgb, mapped, channel=op["channel"])
        elif name == "lut_1d":
            table = np.asarray(op["table"], dtype=np.float64)
            tx = np.linspace(0.0, 1.0, len(table))
            grid = np.linspace(0.0, 1.0, 256)
            mapped = np.clip(np.rint(np.interp(grid, tx, table) * 255.0), 0, 255).astype(np.uint8)
            rgb = _apply_lut_1d(rgb, mapped, channel="rgb")
        elif name == "lut_3d":
            rgb = _apply_lut_3d(rgb, op["size"], op["table"])
        elif name == "sharpen":
            amount = op["amount"]
            if amount > 0.0:
                rgb = rgb.filter(
                    ImageFilter.UnsharpMask(
                        radius=1.0 + amount,
                        percent=int(round(100.0 * amount)),
                        threshold=2,
                    )
                )
        elif name == "denoise":
            size = op["size"]
            if size > 1:
                rgb = rgb.filter(ImageFilter.MedianFilter(size=size))
        elif name == "strip_exif":
            effective_strip_exif = True

    # Before/after pixel mean absolute diff (RGB channels, resized if dimensions changed).
    ref_cmp = orig_rgb_ref if orig_rgb_ref.size == rgb.size else orig_rgb_ref.resize(rgb.size, Image.BILINEAR)
    orig_arr = np.asarray(ref_cmp, dtype=np.float64)
    out_arr = np.asarray(rgb, dtype=np.float64)
    pixel_mean_abs_diff = float(np.mean(np.abs(out_arr - orig_arr)))

    combined = _recombine_alpha(rgb, alpha)
    if out_format == "JPEG" and combined.mode != "RGB":
        combined = combined.convert("RGB")

    # Build a clean pixel copy so no stray exif/info metadata carries over when stripping.
    clean_img = Image.frombytes(combined.mode, combined.size, combined.tobytes())
    buf = io.BytesIO()
    save_kwargs: dict[str, Any] = {}
    if not effective_strip_exif and orig_exif_bytes and out_format in _EXIF_CAPABLE_FORMATS:
        save_kwargs["exif"] = orig_exif_bytes
    if out_format == "JPEG":
        save_kwargs["quality"] = 95
    try:
        clean_img.save(buf, format=out_format, **save_kwargs)
    finally:
        clean_img.close()
        orig_rgb_ref.close()
        rgb.close()
        if alpha is not None:
            alpha.close()
        combined.close()

    out_bytes = buf.getvalue()
    _safe_atomic_write_bytes(dst, out_bytes, root)

    source_sha_after = sha256_file(src)
    if source_sha_after != source_sha_before:
        raise RuntimeError(
            f"source immutability violated: {source_sha_before} != {source_sha_after}"
        )
    output_sha = sha256_file(dst)

    return {
        "ok": True,
        "source_sha256": source_sha_before,
        "output_sha256": output_sha,
        "source_unchanged": True,
        "output_path": str(dst),
        "width": int(out_arr.shape[1]),
        "height": int(out_arr.shape[0]),
        "exif_stripped": effective_strip_exif,
        "ops_applied": [o["op"] for o in validated_ops],
        "pixel_mean_abs_diff": round(pixel_mean_abs_diff, 6),
        "bytes_out": len(out_bytes),
    }


# ---------------------------------------------------------------------------
# Offline background removal (rembg CLI wrapper with strict allowlist & pinning)
# ---------------------------------------------------------------------------

def _validate_u2net_home(u2net_home: str | os.PathLike[str]) -> Path:
    raw = os.fspath(u2net_home)
    if not isinstance(raw, str) or not raw.strip():
        raise PhotoV2Error("u2net_home must be a non-empty path string")
    if _has_control_or_nul(raw) or _has_bidi_or_zero_width(raw):
        raise PhotoV2Error(f"control or BiDi character rejected in u2net_home: {raw!r}")
    if _has_unc_or_device_prefix(raw):
        raise PhotoV2Error(f"UNC/device u2net_home refused: {raw!r}")
    if is_protected(raw):
        raise ProtectedPhotoError(f"protected u2net_home refused: {raw!r}")
    if ".." in Path(raw).parts or ".." in raw.replace("\\", "/").split("/"):
        raise PhotoV2Error(f"path traversal rejected in u2net_home: {raw!r}")
    home_path = Path(raw)
    if home_path.exists():
        _reject_links_between(home_path)
        resolved = home_path.resolve(strict=True)
        if is_protected(str(resolved)):
            raise ProtectedPhotoError(f"protected u2net_home refused: {resolved}")
        return resolved
    return home_path


def _find_weight_file(home_dir: Path, rembg_id: str) -> Path | None:
    """Locate ONLY the exact `{rembg_id}.onnx` regular file directly inside `home_dir`.

    Never prefix-matches (e.g. `u2net_human_seg.onnx` MUST NOT match `u2net`).
    Refuses symlinks, junctions/reparse points, hardlinks (st_nlink > 1),
    non-regular files, and paths escaping `home_dir`.
    """
    if not rembg_id or "/" in rembg_id or "\\" in rembg_id or ".." in rembg_id:
        raise PhotoV2Error(f"invalid rembg model id: {rembg_id!r}")
    exact_name = f"{rembg_id}.onnx"
    exact = home_dir / exact_name
    if _path_is_link(exact):
        raise PhotoV2Error(f"symlink/junction weight file refused: {exact}")
    try:
        st = os.lstat(exact)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise PhotoV2Error(f"unable to stat weight file {exact}: {exc}") from exc
    if stat.S_ISLNK(st.st_mode):
        raise PhotoV2Error(f"symlink/junction weight file refused: {exact}")
    if not stat.S_ISREG(st.st_mode):
        raise PhotoV2Error(f"weight path is not a regular file: {exact}")
    if st.st_nlink > 1:
        raise PhotoV2Error(f"hardlinked weight file refused (st_nlink={st.st_nlink}): {exact}")
    resolved_home = home_dir.resolve(strict=True)
    resolved = exact.resolve(strict=True)
    if not resolved.is_relative_to(resolved_home) or resolved.parent != resolved_home:
        raise PhotoV2Error(f"weight file escapes u2net_home: {exact}")
    if os.path.normcase(resolved.name) != os.path.normcase(exact_name):
        raise PhotoV2Error(f"weight file name mismatch: {resolved.name!r} != {exact_name!r}")
    return resolved


def validate_rembg_request(
    model: str,
    u2net_home: str | os.PathLike[str] | None = None,
    pinned_sha256: str | None = None,
    *,
    offline_env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Validate rembg model allowlist, exact offline weight presence, and optional hash pin.

    Note: `REMBG_OFFLINE=1` is advisory-only because upstream `rembg`/pooch may still
    attempt network downloads when a weight file is absent. Zero auto-download is
    structurally enforced by exact `{rembg_id}.onnx` pre-verification inside `u2net_home`
    (`exact_weight_precheck: True`, `rembg_offline_env_advisory: True`) before any
    external `rembg` subprocess can run.
    """
    model_norm = str(model).strip().lower() if isinstance(model, str) else ""
    if not model_norm or model_norm.startswith("bria") or model_norm in BANNED_REMBG_MODELS:
        raise DisallowedModelError(
            f"rembg model disallowed (non-commercial or banned license): {model!r}"
        )
    rembg_id = REMBG_MODEL_MAP.get(model_norm)
    if rembg_id is None:
        raise DisallowedModelError(
            f"rembg model {model!r} is not in ALLOWED_REMBG_MODELS ({sorted(ALLOWED_REMBG_MODELS)})"
        )

    if offline_env is not None:
        if not isinstance(offline_env, dict) or str(offline_env.get("REMBG_OFFLINE", "")) != "1":
            raise PhotoV2Error("REMBG_OFFLINE=1 must be enforced in environment")

    expected_sha: str | None = None
    if pinned_sha256 is not None:
        if not isinstance(pinned_sha256, str):
            raise PhotoV2Error("pinned_sha256 must be a 64-char lowercase hex SHA-256 string")
        expected_sha = pinned_sha256.strip().lower()
        if not _SHA256_HEX_RE.fullmatch(expected_sha):
            raise PhotoV2Error("pinned_sha256 must be a 64-char hex SHA-256 digest")

    policy_fields: dict[str, Any] = {
        "model": model_norm,
        "rembg_model_id": rembg_id,
        "expected_weight_file": f"{rembg_id}.onnx",
        "license_allowed": True,
        "auto_download": False,
        "rembg_offline": True,
        "rembg_offline_required": True,
        "exact_weight_precheck": True,
        "rembg_offline_env_advisory": True,
    }

    if u2net_home is None or not str(os.fspath(u2net_home)).strip():
        return {
            "ok": False,
            **policy_fields,
            "model_ready": False,
            "reason": "u2net_home_missing",
            "weight_path": None,
            "weight_sha256": None,
            "expected_sha256": expected_sha,
            "hash_verified": False,
            "env_required": {"REMBG_OFFLINE": "1", "HF_HUB_OFFLINE": "1"},
        }

    home_path = _validate_u2net_home(u2net_home)
    if not home_path.exists() or not home_path.is_dir():
        return {
            "ok": False,
            **policy_fields,
            "model_ready": False,
            "reason": "u2net_home_not_found",
            "weight_path": str(home_path),
            "weight_sha256": None,
            "expected_sha256": expected_sha,
            "hash_verified": False,
            "env_required": {
                "REMBG_OFFLINE": "1",
                "HF_HUB_OFFLINE": "1",
                "U2NET_HOME": str(home_path),
            },
        }

    weight_file = _find_weight_file(home_path, rembg_id)
    if weight_file is None:
        return {
            "ok": False,
            **policy_fields,
            "model_ready": False,
            "reason": "pinned_model_weights_missing",
            "weight_path": None,
            "weight_sha256": None,
            "expected_sha256": expected_sha,
            "hash_verified": False,
            "env_required": {
                "REMBG_OFFLINE": "1",
                "HF_HUB_OFFLINE": "1",
                "U2NET_HOME": str(home_path),
            },
        }

    actual_sha = sha256_file(weight_file)
    if expected_sha is not None and not hmac.compare_digest(actual_sha, expected_sha):
        return {
            "ok": False,
            **policy_fields,
            "model_ready": False,
            "reason": "weight_hash_mismatch",
            "weight_path": str(weight_file),
            "weight_sha256": actual_sha,
            "expected_sha256": expected_sha,
            "hash_verified": False,
            "env_required": {
                "REMBG_OFFLINE": "1",
                "HF_HUB_OFFLINE": "1",
                "U2NET_HOME": str(home_path),
            },
        }

    hash_verified = expected_sha is not None
    return {
        "ok": True,
        **policy_fields,
        "model_ready": True,
        "reason": "ready_hash_verified" if hash_verified else "ready",
        "weight_path": str(weight_file),
        "weight_sha256": actual_sha,
        "expected_sha256": expected_sha,
        "hash_verified": hash_verified,
        "env_required": {
            "REMBG_OFFLINE": "1",
            "HF_HUB_OFFLINE": "1",
            "U2NET_HOME": str(home_path),
        },
    }


def remove_background(
    src_path: str | os.PathLike[str],
    dst_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    model: str = "u2net",
    u2net_home: str | os.PathLike[str] | None = None,
    pinned_sha256: str | None = None,
    runner: Callable[..., Any] | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Run offline rembg CLI (or injected runner) with exact weight pre-verification and atomic write.

    Zero auto-download is structurally enforced by requiring the exact `{rembg_id}.onnx`
    regular file to exist inside `u2net_home` (and match `pinned_sha256` if supplied)
    before any `rembg` subprocess is invoked; `REMBG_OFFLINE=1` is advisory-only.
    """
    if not isinstance(overwrite, bool):
        raise PhotoV2Error("overwrite must be a boolean")

    # Validate model allowlist first so banned models always fail with DisallowedModelError.
    validation = validate_rembg_request(
        model,
        u2net_home=u2net_home,
        pinned_sha256=pinned_sha256,
    )

    root = validate_workspace_root(workspace_root)
    src = _confine_photo_path(src_path, root, must_exist=True, allow_dir=False, write=False)
    dst = _confine_photo_path(dst_path, root, must_exist=False, allow_dir=False, write=True)

    if _is_same_target(src, dst):
        raise PhotoV2Error("src_path and dst_path must differ")
    if dst.exists():
        if not overwrite:
            raise FileExistsError(f"destination already exists (pass overwrite=True): {dst}")
        _assert_not_hardlink_file(dst)

    source_sha_before = sha256_file(src)
    rembg_model_id = validation["rembg_model_id"]

    # Never mask a hash mismatch or missing exact weight file behind CLI presence.
    if validation["reason"] in ("weight_hash_mismatch", "pinned_model_weights_missing"):
        return {
            "ok": False,
            "available": False,
            "reason": validation["reason"],
            "model": validation["model"],
            "rembg_model_id": rembg_model_id,
            "license_allowed": True,
            "auto_download": False,
            "exact_weight_precheck": True,
            "rembg_offline_env_advisory": True,
            "source_unchanged": True,
            "source_sha256": source_sha_before,
            "model_ready": False,
        }

    found_bin = shutil.which("rembg")
    if runner is None and not found_bin:
        return {
            "ok": False,
            "available": False,
            "reason": "rembg_cli_not_installed",
            "model": validation["model"],
            "rembg_model_id": rembg_model_id,
            "license_allowed": True,
            "auto_download": False,
            "exact_weight_precheck": True,
            "rembg_offline_env_advisory": True,
            "source_unchanged": True,
            "source_sha256": source_sha_before,
        }

    # Structurally prevent upstream rembg from auto-downloading weights from GitHub:
    # require exact `{rembg_model_id}.onnx` to be verified in `u2net_home` before invoking rembg.
    if not validation["model_ready"]:
        return {
            "ok": False,
            "available": False,
            "reason": "pinned_model_weights_missing",
            "model": validation["model"],
            "rembg_model_id": rembg_model_id,
            "license_allowed": True,
            "auto_download": False,
            "exact_weight_precheck": True,
            "rembg_offline_env_advisory": True,
            "source_unchanged": True,
            "source_sha256": source_sha_before,
            "model_ready": False,
        }

    # Advisory defense-in-depth env vars; zero-download is enforced structurally above.
    env = dict(os.environ)
    env["REMBG_OFFLINE"] = "1"
    env["HF_HUB_OFFLINE"] = "1"
    env["U2NET_HOME"] = validation["env_required"]["U2NET_HOME"]

    dst.parent.mkdir(parents=True, exist_ok=True)
    _reject_links_between(dst.parent, stop_at=root)
    tmp_dst = dst.parent / f".{dst.name}.{secrets.token_hex(8)}.tmp{dst.suffix or '.png'}"
    rembg_bin = found_bin if found_bin else "rembg"
    cmd = [rembg_bin, "i", "-m", rembg_model_id, str(src), str(tmp_dst)]
    invoke = runner if runner is not None else subprocess.run

    try:
        proc = invoke(
            cmd,
            env=env,
            shell=False,
            capture_output=True,
            text=True,
            check=False,
            timeout=DEFAULT_REMBG_TIMEOUT_SEC,
        )
        rc = getattr(proc, "returncode", None)
        if rc != 0:
            tmp_dst.unlink(missing_ok=True)
            source_sha_after = sha256_file(src)
            if source_sha_after != source_sha_before:
                raise RuntimeError("source immutability violated during rembg invocation")
            stderr = str(getattr(proc, "stderr", "") or "").strip()[:500]
            return {
                "ok": False,
                "available": True,
                "reason": "rembg_failed",
                "returncode": rc,
                "stderr": stderr,
                "model": validation["model"],
                "rembg_model_id": rembg_model_id,
                "license_allowed": True,
                "auto_download": False,
                "rembg_offline": True,
                "exact_weight_precheck": True,
                "rembg_offline_env_advisory": True,
                "source_unchanged": True,
                "source_sha256": source_sha_before,
            }
        if not tmp_dst.exists() or _path_is_link(tmp_dst):
            tmp_dst.unlink(missing_ok=True)
            return {
                "ok": False,
                "available": True,
                "reason": "rembg_no_output",
                "model": validation["model"],
                "rembg_model_id": rembg_model_id,
                "license_allowed": True,
                "auto_download": False,
                "rembg_offline": True,
                "exact_weight_precheck": True,
                "rembg_offline_env_advisory": True,
                "source_unchanged": sha256_file(src) == source_sha_before,
                "source_sha256": source_sha_before,
            }
        _assert_not_hardlink_file(tmp_dst)
        _reject_links_between(dst, stop_at=root)
        _assert_not_hardlink_file(dst)
        os.replace(tmp_dst, dst)
    except BaseException:
        tmp_dst.unlink(missing_ok=True)
        raise

    source_sha_after = sha256_file(src)
    if source_sha_after != source_sha_before:
        raise RuntimeError(
            f"source immutability violated during remove_background: {source_sha_before} != {source_sha_after}"
        )
    output_sha = sha256_file(dst)
    return {
        "ok": True,
        "available": True,
        "model": validation["model"],
        "rembg_model_id": rembg_model_id,
        "license_allowed": True,
        "auto_download": False,
        "rembg_offline": True,
        "exact_weight_precheck": True,
        "rembg_offline_env_advisory": True,
        "hash_verified": validation["hash_verified"],
        "source_sha256": source_sha_before,
        "output_sha256": output_sha,
        "source_unchanged": True,
        "output_path": str(dst),
        "bytes_out": int(dst.stat().st_size),
    }


def photo_v2_status(workspace_root: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Return Photo Studio v2 availability, allowlist/banlist, and offline policy status."""
    pillow_available = True
    pillow_version = getattr(Image, "__version__", "unknown")
    info: dict[str, Any] = {
        "ok": True,
        "tool": "f15_photo_v2",
        "charter_section": CHARTER_SECTION,
        "handsfree_level": HANDSFREE_LEVEL,
        "data_class_max": DATA_CLASS_MAX,
        "registry_entry": REGISTRY_ENTRY,
        "pillow_available": pillow_available,
        "pillow_version": pillow_version,
        "rembg_cli_present": shutil.which("rembg") is not None,
        "allowed_models": sorted(ALLOWED_REMBG_MODELS),
        "rembg_model_map": dict(REMBG_MODEL_MAP),
        "banned_models": sorted(BANNED_REMBG_MODELS),
        "allowed_ops": sorted(ALLOWED_OPS),
        "auto_download": False,
        "rembg_offline_required": True,
        "exact_weight_precheck": True,
        "rembg_offline_env_advisory": True,
    }
    if workspace_root is not None:
        info["workspace_root"] = str(validate_workspace_root(workspace_root))
    return info


__all__ = [
    "ALLOWED_OPS",
    "ALLOWED_REMBG_MODELS",
    "BANNED_REMBG_MODELS",
    "CHARTER_SECTION",
    "DATA_CLASS_MAX",
    "DisallowedModelError",
    "HANDSFREE_LEVEL",
    "MAX_IMAGE_PIXELS",
    "PhotoV2Error",
    "ProtectedPhotoError",
    "REGISTRY_ENTRY",
    "REMBG_MODEL_MAP",
    "apply_photo_pipeline",
    "inspect_photo",
    "photo_v2_status",
    "remove_background",
    "validate_pipeline",
    "validate_rembg_request",
]

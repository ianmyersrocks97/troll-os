"""Shared bounds, file receipts, and process isolation for local media jobs."""
from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import tempfile
import time
from contextvars import ContextVar
from functools import partial
from pathlib import Path

from .core import Blocked, Tool, confined
from .execution import cancelled, stopped

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_OUTPUT_STAGE = ContextVar("media_output_stage", default=None)


def checkpoint():
    stopped(cancelled)


def source(root, name, extensions=(), max_bytes=64 * 1024 * 1024):
    checkpoint()
    path = confined(root, name)
    if extensions and path.suffix.lower() not in extensions:
        raise ValueError("Unsupported source format.")
    if not 0 < path.stat().st_size <= max_bytes:
        raise ValueError("Source is empty or exceeds this operation's size limit.")
    return path


def target(root, name):
    checkpoint()
    path = confined(root, name, must_exist=False)
    if path.exists():
        raise ValueError("An output already exists. Choose a fresh job folder.")
    stage = _OUTPUT_STAGE.get()
    if stage is not None and path.parent == stage.parent:
        path = confined(stage, name, must_exist=False)
        if path.exists():
            raise ValueError("Duplicate output name.")
    return path


def digest(path):
    checkpoint()
    result = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1 << 20):
            checkpoint()
            result.update(chunk)
    return result.hexdigest()


def number(value, lo, hi, *, integer=False):
    if type(value) not in (int, float) or (integer and type(value) is not int) or not lo <= value <= hi:
        raise ValueError(f"Expected a number in the range {lo} to {hi}.")
    return value


def text(value, maximum=240):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or any(ord(c) < 32 for c in value):
        raise ValueError(f"Supply plain text up to {maximum} characters.")
    return value.strip()


def items(value, lo=1, hi=12):
    if not isinstance(value, list) or not lo <= len(value) <= hi:
        raise ValueError(f"Supply {lo} to {hi} entries.")
    return value


def consent(data):
    if data.get("consent") is not True:
        raise Blocked("Use a recording you have permission to process and confirm consent.")


def rights(data):
    if data.get("rights") not in ("owned", "licensed", "public-domain"):
        raise Blocked("Confirm your assets are owned, licensed or public-domain.")


def write_json(path, document):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(document, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _run(n, operation, data, root):
    checkpoint()
    if not isinstance(data, dict) or not data:
        raise ValueError("Supply media inputs and settings.")
    try:
        if len(json.dumps(data, allow_nan=False, ensure_ascii=False).encode("utf-8")) > 1 << 20:
            raise ValueError("Supply no more than one MiB of media settings.")
        for flag in ("publish", "send", "upload", "stream", "network", "remote", "execute", "command",
                     "shell", "download", "gpu", "clone", "train", "impersonate"):
            if flag in data and data[flag] is not False:
                raise Blocked("This adapter only processes approved local media in the current job.")
        return _render(n, operation, data, Path(root).resolve(strict=True))
    except ImportError as exc:
        raise Blocked(f"Missing local media dependency {exc.name}.") from exc
    except (TypeError, AttributeError, IndexError, KeyError, ArithmeticError, RecursionError) as exc:
        raise ValueError("Check the media options, source names and their types.") from exc


def _render(n, operation, data, root):
    """Only publish a complete job. A late bad asset must never leave a partial batch."""
    with tempfile.TemporaryDirectory(dir=root, prefix=".media-") as folder:
        stage = Path(folder)
        token = _OUTPUT_STAGE.set(stage)
        try:
            result = operation(n, data, root)
            checkpoint()
        finally:
            _OUTPUT_STAGE.reset(token)
        files = result["files"]
        if not isinstance(files, list) or not files or len(set(files)) != len(files):
            raise ValueError("Missing or duplicated output.")
        result["sha256"] = {name: digest(source(stage, name, max_bytes=512 << 20)) for name in files}
        json.dumps(result, allow_nan=False)
        delivered = []
        try:
            for name in files:
                src = confined(stage, name)
                dst = target(root, name)
                if os.name == "nt":
                    src.rename(dst)  # Fails if occupied on Windows.
                else:
                    os.link(src, dst)  # Atomic create, no replacement.
                delivered.append(dst)
                checkpoint()
        except BaseException:
            for dst in delivered:
                dst.unlink(missing_ok=True)
            raise
        return result


def _verify(n, check, data, result, root):
    try:
        files = result["files"]
        if not files or len(set(files)) != len(files) or set(files) != set(result["sha256"]):
            return False
        if any(digest(source(root, f, max_bytes=512 << 20)) != result["sha256"][f] for f in files):
            return False
        return bool(check(n, data, result, Path(root)))
    except InterruptedError:
        raise
    except Exception:
        # Corrupt output must fail a proof whichever decoder rejected it.
        return False


def tools(specs, operation, example, check):
    return [
        Tool(n, partial(_run, n, operation), partial(example, n), partial(_verify, n, check),
             scope="bounded", limits=limits, aliases=aliases)
        for n, (aliases, limits) in specs.items()
    ]


def _media_process(command, *, timeout, payload=None):
    """Wait on a fixed media binary in short intervals, draining both pipes and reaping on STOP."""
    if not 0 < timeout <= 300:
        raise ValueError("A local media process needs a timeout of at most five minutes.")
    checkpoint()
    deadline = time.monotonic() + timeout
    with subprocess.Popen(command, shell=False, stdin=subprocess.PIPE if payload is not None else subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0) as process:
        try:
            while True:
                checkpoint()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, timeout)
                try:
                    output, errors = process.communicate(input=payload, timeout=min(remaining, .12))
                    break
                except subprocess.TimeoutExpired:
                    # communicate() retains its partial output and any pending stdin on retry.
                    payload = None
            checkpoint()
            return subprocess.CompletedProcess(command, process.returncode, output, errors)
        except BaseException:
            if process.poll() is None:
                process.kill()
            process.communicate()
            raise


def ffmpeg(*args, probe=False, timeout=60):
    """Only this code selects the executable and command options. Inputs use a local demuxer allowlist."""
    from scaffold.audio_pipeline.library import find_ffmpeg_binary
    name = "ffprobe" if probe else "ffmpeg"
    binary = find_ffmpeg_binary(name)
    if not binary:
        raise Blocked(f"{name} is unavailable on this device.")
    command = [binary, "-hide_banner", "-v", "error"]
    if not probe:
        command += ["-nostdin", "-n", "-filter_threads", "1", "-filter_complex_threads", "1"]
    try:
        result = _media_process(command + [str(a) for a in args], timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise Blocked(f"{name} exceeded the bounded local processing time.") from exc
    if result.returncode:
        raise ValueError(f"{name} could not decode the local source or render the requested format.")
    return result.stdout


_VIDEO = {".mp4": "mov", ".mov": "mov", ".m4v": "mov", ".webm": "matroska", ".mkv": "matroska", ".avi": "avi"}
_AUDIO = {".wav": "wav", ".ogg": "ogg", ".flac": "flac", ".mp3": "mp3", ".m4a": "mov", ".opus": "ogg"}
_DEMUXERS = {**_VIDEO, **_AUDIO, ".gif": "gif", ".png": "image2"}


def local_input(path):
    fmt = _DEMUXERS.get(path.suffix.lower())
    if fmt is None:
        raise ValueError("Unsupported local media type.")
    args = ["-protocol_whitelist", "file", "-f", fmt, "-threads", "1"]
    if fmt == "image2":
        args += ["-pattern_type", "none"]
    return [*args, "-i", path]


def probe_file(path, count=False):
    extra = ["-count_frames"] if count else []
    info = json.loads(ffmpeg(*extra, "-show_entries",
        "format=duration:stream=codec_name,codec_type,width,height,avg_frame_rate,nb_read_frames,sample_rate,channels,duration,color_space",
        "-of", "json", *local_input(path), probe=True))
    streams = info.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"), None)
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    duration = float(info.get("format", {}).get("duration", 0))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Media duration is unknown.")
    return duration, video, audio

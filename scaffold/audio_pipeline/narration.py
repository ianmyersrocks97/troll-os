"""Local narration cleanup, loudness leveling and offline, time-windowed captions.

Charter enforcement:
- 1A (Finite containers): Caption segment collection is strictly bounded.
- 3A (On-device state): P0 audio and transcripts stay on the device.
- 3B (Graceful degradation): 100% offline execution; zero remote API calls.
- 5A (Inspectable triggers): Emits structured provenance with source/output SHA-256,
  exact FFmpeg filter chain, and offline STT model identity.
- M1 (One door): Never plays audio directly or alters source recordings; outputs
  structured artifact paths and transcripts suitable for membrane delivery.
- D13 (GPL boundary): External FFmpeg runs only as a separate process without a shell.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

# Keep the offline environment contract for existing callers.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from scaffold.audio_pipeline.library import (
    DATA_CLASS_MAX,
    DEFAULT_SUBPROCESS_TIMEOUT,
    EXPORT_AUDIO_EXTS,
    HANDSFREE_LEVEL,
    check_cancelled as _live,
    find_ffmpeg_binary,
    private_audio_path,
    run_external_media_tool,
    same_resolved_path,
    sha256_file,
    utc_now_iso,
    validate_audio_path,
    validate_workspace_dir,
)

MAX_CAPTION_SEGMENTS = 2000
# Retired compatibility exports. A local path or cache name cannot admit a model.
WHISPER_MODEL_NAME = None
WHISPER_DEVICE = "cpu"
WHISPER_COMPUTE_TYPE = None
_WINDOW_SECONDS = 12

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "audio_pipeline.narration",
    "charter_subsections": ["1A", "3A", "3B", "5A", "M1"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "batch",
    "risk_tier": 1,
    "tools": {
        "ffmpeg": {
            "version": "9.0",
            "license": "GPL-3.0-or-later",
            "mode": "external-subprocess-only",
        },
        "local-speech": {
            "provider": "scaffold.voice.local_speech",
            "device": "cpu",
            "offline": True,
            "mode": "verified-system-recognizer",
        },
    },
}


def _media(command, cancelled):
    return run_external_media_tool(command, timeout=DEFAULT_SUBPROCESS_TIMEOUT, cancelled=cancelled)


def _captions(ffmpeg, path, backend, cancelled):
    """Decode short mono windows from the new export. No extra audio file or guessed word alignment."""
    import numpy as np
    from scaffold.voice import local_speech

    rate = local_speech.RATE
    offset = 0
    segments = []
    for _ in range(MAX_CAPTION_SEGMENTS):
        result = _media([ffmpeg, "-nostdin", "-v", "error", "-ss", f"{offset / rate:.6f}",
                         "-i", str(path), "-ac", "1", "-ar", str(rate), "-t", str(_WINDOW_SECONDS),
                         "-f", "s16le", "pipe:1"], cancelled)
        raw = result.stdout
        if result.returncode or len(raw) % 2 or len(raw) > 2 * _WINDOW_SECONDS * rate:
            raise RuntimeError("The local caption audio could not be decoded.")
        if not raw:
            break
        samples = np.frombuffer(raw, dtype="<i2")
        last = len(samples) < _WINDOW_SECONDS * rate
        # Prefer a pause near the end of the window. The following window
        # starts at exactly this sample, including on a non-integer boundary.
        if not last:
            ticks = np.abs(samples.astype("i4")).reshape(-1, rate // 10).max(axis=1)
            pauses = np.flatnonzero((ticks[-31:-1] < 256) & (ticks[-30:] < 256))
            if pauses.size:
                samples = samples[:(len(ticks) - 30 + int(pauses[-1])) * (rate // 10)]
        end = offset + len(samples)
        if len(samples) >= rate // 10 and np.abs(samples.astype("i4")).max() >= 64:
            item = local_speech.transcribe_bytes(samples.tobytes(), rate, cancelled=cancelled)
            if (item["engine"] != backend or item["offline"] is not True
                    or item["persisted_audio"] is not False):
                raise RuntimeError("The local speech engine changed. Review the recording again.")
            segments.append({"index": len(segments) + 1, "start_s": round(offset / rate, 3),
                             "end_s": round(end / rate, 3), "text": item["text"]})
        offset = end
        if last:
            break
    else:
        raise ValueError("For captions, divide this long recording into shorter clips.")
    if not segments:
        raise ValueError("No clear speech was found for captions.")
    return segments


def format_srt_timestamp(seconds: float) -> str:
    """Format seconds as SRT timestamp HH:MM:SS,mmm."""
    total_ms = max(0, int(round(float(seconds) * 1000.0)))
    ms = total_ms % 1000
    total_s = total_ms // 1000
    secs = total_s % 60
    total_m = total_s // 60
    mins = total_m % 60
    hours = total_m // 60
    return f"{hours:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def format_vtt_timestamp(seconds: float) -> str:
    """Format seconds as WebVTT timestamp HH:MM:SS.mmm."""
    total_ms = max(0, int(round(float(seconds) * 1000.0)))
    ms = total_ms % 1000
    total_s = total_ms // 1000
    secs = total_s % 60
    total_m = total_s // 60
    mins = total_m % 60
    hours = total_m // 60
    return f"{hours:02d}:{mins:02d}:{secs:02d}.{ms:03d}"


def render_srt(segments: list[dict[str, Any]]) -> str:
    """Render caption segments to a valid UTF-8 SubRip (.srt) document."""
    blocks: list[str] = []
    for idx, seg in enumerate(segments, start=1):
        start_ts = format_srt_timestamp(seg["start_s"])
        end_ts = format_srt_timestamp(max(seg["start_s"], seg["end_s"]))
        text = str(seg["text"]).strip()
        if not text:
            continue
        blocks.append(f"{idx}\n{start_ts} --> {end_ts}\n{text}\n")
    return "\n".join(blocks)


def render_vtt(segments: list[dict[str, Any]]) -> str:
    """Render caption segments to a valid UTF-8 WebVTT (.vtt) document."""
    lines: list[str] = ["WEBVTT", ""]
    for seg in segments:
        start_ts = format_vtt_timestamp(seg["start_s"])
        end_ts = format_vtt_timestamp(max(seg["start_s"], seg["end_s"]))
        text = str(seg["text"]).strip()
        if not text:
            continue
        lines.append(f"{start_ts} --> {end_ts}")
        lines.append(text)
        lines.append("")
    return "\n".join(lines)


def _select_output_audio_path(
    source_resolved: Path,
    out_dir_resolved: Path,
    fmt: str,
    workspace_root: Path,
) -> Path:
    stem = source_resolved.stem
    candidate = private_audio_path(out_dir_resolved / f"{stem}_narration.{fmt}", captions=True)
    if same_resolved_path(candidate, source_resolved):
        candidate = private_audio_path(out_dir_resolved / f"{stem}_narration_processed.{fmt}", captions=True)
    validated = validate_audio_path(
        candidate,
        workspace_root,
        must_exist=False,
        allowed_exts=EXPORT_AUDIO_EXTS,
    )
    if same_resolved_path(validated, source_resolved):
        raise ValueError(f"refusing to overwrite original narration audio: {source_resolved}")
    return validated


def process_narration(
    audio_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    out_dir: str | os.PathLike[str],
    clean: bool = True,
    level: bool = True,
    caption: bool = True,
    export_format: str = "wav",
    cancelled=None,
) -> dict[str, Any]:
    """Clean, loudness-level, and optionally caption a local narration recording.

    - Validates audio_path and out_dir strictly inside workspace_root.
    - Runs external FFmpeg 9.0 filter chain (highpass=f=80, afftdn=nf=-25 when
      clean=True; loudnorm=I=-16:TP=-1.5:LRA=11 when level=True) to a NEW file
      inside out_dir, leaving the original source file untouched.
    - When caption=True, use the installed, admitted recognizer and record
      approximate audio-window timings in the caption sidecars.
    """
    source_resolved = validate_audio_path(audio_path, workspace_root, must_exist=True)
    ws_root = Path(workspace_root).resolve(strict=True)
    out_dir_resolved = validate_workspace_dir(out_dir, ws_root, create=True)

    fmt = str(export_format).strip().lower().lstrip(".")
    if f".{fmt}" not in EXPORT_AUDIO_EXTS:
        raise ValueError(
            f"unsupported narration export_format '{export_format}'; "
            f"supported: {sorted(e.lstrip('.') for e in EXPORT_AUDIO_EXTS)}"
        )

    pre_source_sha = sha256_file(source_resolved)
    output_audio_path = _select_output_audio_path(source_resolved, out_dir_resolved, fmt, ws_root)

    ffmpeg_exe = find_ffmpeg_binary("ffmpeg")
    if not ffmpeg_exe:
        raise RuntimeError("external ffmpeg binary not found on host")
    backend = None
    if caption:
        from scaffold.voice import local_speech
        status = local_speech.readiness(cancelled=cancelled)
        if not status["ready"]:
            raise local_speech.SpeechUnavailable(status["reason"])
        backend = status["engine"]

    filters: list[str] = []
    if clean:
        filters.extend(["highpass=f=80", "afftdn=nf=-25"])
    if level:
        filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")

    cmd = [
        ffmpeg_exe,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(source_resolved),
    ]
    if filters:
        cmd.extend(["-af", ",".join(filters)])

    if fmt == "wav":
        cmd.extend(["-c:a", "pcm_s16le"])
    elif fmt == "flac":
        cmd.extend(["-c:a", "flac"])
    elif fmt == "mp3":
        cmd.extend(["-c:a", "libmp3lame", "-q:a", "2"])
    elif fmt == "ogg":
        cmd.extend(["-c:a", "libvorbis", "-q:a", "5"])

    cmd.append(str(output_audio_path))

    proc = _media(cmd, cancelled)
    if proc.returncode != 0 or not output_audio_path.is_file():
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(
            f"external ffmpeg narration processing failed ({proc.returncode}): {err}"
        )

    output_sha256 = sha256_file(output_audio_path)

    segments: list[dict[str, Any]] = []
    transcript = ""
    srt_path: Path | None = None
    vtt_path: Path | None = None
    captions_json_path: Path | None = None

    if caption:
        segments = _captions(ffmpeg_exe, output_audio_path, backend, cancelled)
        _live(cancelled)
        transcript = " ".join(s["text"] for s in segments).strip()

        base_stem = output_audio_path.stem
        srt_path = (out_dir_resolved / f"{base_stem}.srt").resolve(strict=False)
        vtt_path = (out_dir_resolved / f"{base_stem}.vtt").resolve(strict=False)
        captions_json_path = (out_dir_resolved / f"{base_stem}.captions.json").resolve(strict=False)

        for artifact_path in (srt_path, vtt_path, captions_json_path):
            if not artifact_path.is_relative_to(ws_root):
                raise PermissionError(
                    f"caption artifact path escapes workspace_root: {artifact_path}"
                )

        srt_path.write_text(render_srt(segments), encoding="utf-8")
        vtt_path.write_text(render_vtt(segments), encoding="utf-8")

    # Verify original recording SHA-256 is byte-for-byte unchanged
    post_source_sha = sha256_file(source_resolved)
    if post_source_sha != pre_source_sha:
        raise RuntimeError(
            "integrity violation: source narration audio SHA-256 changed during processing"
        )

    provenance = {
        "rule_id": "audio_pipeline.narration.process_narration",
        "why_plain": (
            f"Processed narration {source_resolved.name} locally via external FFmpeg "
            f"({', '.join(filters) if filters else 'copy'})"
            + (
                f" and local captions via {backend}. Review the transcript and approximate cue timing."
                if caption
                else "."
            )
        ),
        "signals": [
            {"name": "source_sha256", "value": post_source_sha},
            {"name": "output_sha256", "value": output_sha256},
            {"name": "filters", "value": filters},
            {"name": "caption_segments", "value": len(segments)},
            {
                "name": "offline_stt_model",
                "value": backend,
            },
        ],
        "ts": utc_now_iso(),
    }

    if caption and captions_json_path is not None:
        caption_payload = {
            "schema": "audio-narration-captions-v1",
            "source_path": str(source_resolved),
            "source_sha256": post_source_sha,
            "output_audio_path": str(output_audio_path),
            "output_sha256": output_sha256,
            "model": backend,
            "device": "cpu",
            "compute_type": "system-managed",
            "timing": "audio-window",
            "recognizer_persisted_audio": False,
            "offline": True,
            "transcript": transcript,
            "segments": segments,
            "data_class": DATA_CLASS_MAX,
            "handsfree_level": HANDSFREE_LEVEL,
            "provenance": provenance,
        }
        _live(cancelled)
        captions_json_path.write_text(
            json.dumps(caption_payload, indent=2),
            encoding="utf-8",
        )

    return {
        "source_path": str(source_resolved),
        "source_sha256": post_source_sha,
        "output_audio_path": str(output_audio_path),
        "output_sha256": output_sha256,
        "srt_path": str(srt_path) if srt_path is not None else None,
        "vtt_path": str(vtt_path) if vtt_path is not None else None,
        "captions_json_path": str(captions_json_path) if captions_json_path is not None else None,
        "segments": segments,
        "transcript": transcript,
        "clean": bool(clean),
        "level": bool(level),
        "caption": bool(caption),
        "export_format": fmt,
        "filters_applied": filters,
        "data_class": DATA_CLASS_MAX,
        "handsfree_level": HANDSFREE_LEVEL,
        "provenance": provenance,
    }

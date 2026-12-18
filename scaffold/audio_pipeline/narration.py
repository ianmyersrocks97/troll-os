"""Local narration clean, loudness-level, and offline faster-whisper captioning pipeline.

Charter enforcement:
- 1A (Finite containers): Caption segment collection is strictly bounded.
- 3A (On-device state): P0 narration audio and transcripts stay strictly local;
  forces HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1, and local_files_only=True.
- 3B (Graceful degradation): 100% offline execution; zero remote API calls.
- 5A (Inspectable triggers): Emits structured provenance with source/output SHA-256,
  exact FFmpeg filter chain, and offline STT model identity.
- M1 (One door): Never plays audio directly or alters source recordings; outputs
  structured artifact paths and transcripts suitable for membrane delivery.
- D13 (GPL boundary): External FFmpeg 9.0 runs strictly via subprocess.run(..., shell=False).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

# Force offline HuggingFace/Transformers behavior before any faster-whisper import
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from scaffold.audio_pipeline.library import (
    DATA_CLASS_MAX,
    DEFAULT_SUBPROCESS_TIMEOUT,
    EXPORT_AUDIO_EXTS,
    HANDSFREE_LEVEL,
    find_ffmpeg_binary,
    run_external_media_tool,
    same_resolved_path,
    sha256_file,
    utc_now_iso,
    validate_audio_path,
    validate_workspace_dir,
)

MAX_CAPTION_SEGMENTS = 2000
WHISPER_MODEL_NAME = "small.en"
WHISPER_DEVICE = "cpu"
WHISPER_COMPUTE_TYPE = "int8"

_WHISPER_MODEL_CACHE: Any = None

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
        "faster-whisper": {
            "version": "1.2.1",
            "model": WHISPER_MODEL_NAME,
            "device": WHISPER_DEVICE,
            "compute_type": WHISPER_COMPUTE_TYPE,
            "offline": True,
            "license": "MIT",
            "mode": "in-process-offline",
        },
    },
}


def _get_offline_whisper_model() -> Any:
    """Load and cache faster-whisper strictly offline on CPU int8."""
    global _WHISPER_MODEL_CACHE
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

    if _WHISPER_MODEL_CACHE is None:
        from faster_whisper import WhisperModel

        _WHISPER_MODEL_CACHE = WhisperModel(
            WHISPER_MODEL_NAME,
            device=WHISPER_DEVICE,
            compute_type=WHISPER_COMPUTE_TYPE,
            local_files_only=True,
        )
    return _WHISPER_MODEL_CACHE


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
    candidate = out_dir_resolved / f"{stem}_narration.{fmt}"
    if same_resolved_path(candidate, source_resolved):
        candidate = out_dir_resolved / f"{stem}_narration_processed.{fmt}"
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
) -> dict[str, Any]:
    """Clean, loudness-level, and optionally caption a local narration recording.

    - Validates audio_path and out_dir strictly inside workspace_root.
    - Runs external FFmpeg 9.0 filter chain (highpass=f=80, afftdn=nf=-25 when
      clean=True; loudnorm=I=-16:TP=-1.5:LRA=11 when level=True) to a NEW file
      inside out_dir, leaving the original source file untouched.
    - When caption=True, runs offline faster-whisper ('small.en', device='cpu',
      compute_type='int8', local_files_only=True) and writes valid .srt, .vtt,
      and .json caption artifacts inside out_dir.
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

    proc = run_external_media_tool(cmd, timeout=DEFAULT_SUBPROCESS_TIMEOUT)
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
        model = _get_offline_whisper_model()
        seg_iter, _info = model.transcribe(
            str(output_audio_path),
            language="en",
            beam_size=1,
        )
        for seg in seg_iter:
            if len(segments) >= MAX_CAPTION_SEGMENTS:
                break
            text = str(seg.text).strip()
            if not text:
                continue
            start_s = round(max(0.0, float(seg.start)), 3)
            end_s = round(max(start_s, float(seg.end)), 3)
            segments.append({
                "index": len(segments) + 1,
                "start_s": start_s,
                "end_s": end_s,
                "text": text,
            })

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
                f" and offline faster-whisper ({WHISPER_MODEL_NAME}) captioning."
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
                "value": f"faster-whisper:{WHISPER_MODEL_NAME}:{WHISPER_COMPUTE_TYPE}"
                if caption
                else None,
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
            "model": WHISPER_MODEL_NAME,
            "device": WHISPER_DEVICE,
            "compute_type": WHISPER_COMPUTE_TYPE,
            "offline": True,
            "transcript": transcript,
            "segments": segments,
            "data_class": DATA_CLASS_MAX,
            "handsfree_level": HANDSFREE_LEVEL,
            "provenance": provenance,
        }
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

"""Generalized local audio library, reversible edit lists, hum-to-note, and narration pipeline.

Charter enforcement:
- 1A (Finite containers): Bounded PlaybackQueue (max_items=100, END_OF_QUEUE marker),
  bounded edit lists, note lists, and caption segment collections.
- 3A (On-device state): P0 audio stays local. Captions require verified offline recognition.
- 3B (Graceful degradation): 100% offline; zero network calls; $0 spend.
- 5A (Inspectable triggers): Every operation emits structured provenance with SHA-256 hashes.
- M1 (One door): Never plays audio directly or overwrites originals; emits structured
  receipts for membrane delivery.
- D13 (GPL boundary): External FFmpeg/FFprobe 9.0 run strictly via subprocess.run(..., shell=False).
"""
from __future__ import annotations

from scaffold.audio_pipeline.edit_list import (
    MAX_EDIT_OPS,
    MAX_LOOP_COUNT,
    REGISTRY_ENTRY as EDIT_LIST_REGISTRY_ENTRY,
    SUPPORTED_OPS,
    ReversibleEditList,
)
from scaffold.audio_pipeline.hum_to_note import (
    REGISTRY_ENTRY as HUM_TO_NOTE_REGISTRY_ENTRY,
    analyze_hum,
)
from scaffold.audio_pipeline.library import (
    DATA_CLASS_MAX,
    END_OF_QUEUE_MARKER,
    EXPORT_AUDIO_EXTS,
    HANDSFREE_LEVEL,
    MAX_AUDIO_BYTES,
    MAX_QUEUE_ITEMS,
    REGISTRY_ENTRY as LIBRARY_REGISTRY_ENTRY,
    SUPPORTED_AUDIO_EXTS,
    PlaybackQueue,
    UnsafeAudioPathError,
    find_ffmpeg_binary,
    inspect_track,
    load_audio_samples,
    run_external_media_tool,
    sha256_file,
    validate_audio_path,
    validate_workspace_dir,
)
from scaffold.audio_pipeline.narration import (
    REGISTRY_ENTRY as NARRATION_REGISTRY_ENTRY,
    WHISPER_COMPUTE_TYPE,
    WHISPER_DEVICE,
    WHISPER_MODEL_NAME,
    format_srt_timestamp,
    format_vtt_timestamp,
    process_narration,
    render_srt,
    render_vtt,
)

REGISTRY_ENTRIES = (
    LIBRARY_REGISTRY_ENTRY,
    EDIT_LIST_REGISTRY_ENTRY,
    HUM_TO_NOTE_REGISTRY_ENTRY,
    NARRATION_REGISTRY_ENTRY,
)

__all__ = [
    "DATA_CLASS_MAX",
    "EDIT_LIST_REGISTRY_ENTRY",
    "END_OF_QUEUE_MARKER",
    "EXPORT_AUDIO_EXTS",
    "HANDSFREE_LEVEL",
    "HUM_TO_NOTE_REGISTRY_ENTRY",
    "LIBRARY_REGISTRY_ENTRY",
    "MAX_AUDIO_BYTES",
    "MAX_EDIT_OPS",
    "MAX_LOOP_COUNT",
    "MAX_QUEUE_ITEMS",
    "NARRATION_REGISTRY_ENTRY",
    "PlaybackQueue",
    "REGISTRY_ENTRIES",
    "ReversibleEditList",
    "SUPPORTED_AUDIO_EXTS",
    "SUPPORTED_OPS",
    "UnsafeAudioPathError",
    "WHISPER_COMPUTE_TYPE",
    "WHISPER_DEVICE",
    "WHISPER_MODEL_NAME",
    "analyze_hum",
    "find_ffmpeg_binary",
    "format_srt_timestamp",
    "format_vtt_timestamp",
    "inspect_track",
    "load_audio_samples",
    "process_narration",
    "render_srt",
    "render_vtt",
    "run_external_media_tool",
    "sha256_file",
    "validate_audio_path",
    "validate_workspace_dir",
]

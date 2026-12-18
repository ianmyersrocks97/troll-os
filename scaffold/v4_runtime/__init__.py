"""V4 runtime components: AG-UI 1.0 gateway, Patch Gate, Tiered Image Matcher,
Streaming Voice, and Offline Integrity Gate.

Charter references:
- §12 (Module metadata): HANDSFREE_LEVEL = "H3", DATA_CLASS_MAX = "P1".
"""
from __future__ import annotations

from scaffold.v4_runtime.agui_gateway import (
    AGUI_EVENT_TYPES,
    AGUI_PROTOCOL,
    ORB_STATES,
    SOURCE_EVENT_MAP,
    VALID_OUTCOMES,
    AgUiGateway,
    format_sse,
    map_source_event,
    validate_orb_state,
)
from scaffold.v4_runtime.image_matcher import (
    DECISIONS,
    NEUTRAL_BG_RGBA,
    POSITIVE_DECISIONS,
    ImageFingerprint,
    MatcherThresholds,
    MatchResult,
    TieredImageMatcher,
    calibrate_thresholds,
    cosine_similarity,
    evaluate_matcher,
    fingerprint_image,
    hamming_distance,
)
from scaffold.v4_runtime.offline_integrity_gate import (
    FORBIDDEN_CDN_HOSTS,
    LOOPBACK_HOSTS,
    SCANNABLE_EXTENSIONS,
    audit_offline_integrity,
    scan_file,
)
from scaffold.v4_runtime.patch_gate import (
    PATCH_GATE_SCHEMA_VERSION,
    PATCH_VERDICT_SCHEMA,
    validate_patch,
    write_gate_artifacts,
)
from scaffold.v4_runtime.voice_streaming import (
    DEFAULT_WHISPER_THREADS,
    MAX_SUPPORTED_PYAV_MAJOR,
    make_sherpa_kokoro_synth_fn,
    make_voicebox_synth_fn,
    safe_whisper_config,
    split_sentences,
    stream_synthesize,
)

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P1"

__all__ = [
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    # AG-UI 1.0
    "AGUI_PROTOCOL",
    "ORB_STATES",
    "VALID_OUTCOMES",
    "AGUI_EVENT_TYPES",
    "SOURCE_EVENT_MAP",
    "validate_orb_state",
    "map_source_event",
    "format_sse",
    "AgUiGateway",
    # Patch Gate
    "PATCH_GATE_SCHEMA_VERSION",
    "PATCH_VERDICT_SCHEMA",
    "validate_patch",
    "write_gate_artifacts",
    # Image Matcher
    "NEUTRAL_BG_RGBA",
    "DECISIONS",
    "POSITIVE_DECISIONS",
    "MatcherThresholds",
    "ImageFingerprint",
    "MatchResult",
    "fingerprint_image",
    "hamming_distance",
    "cosine_similarity",
    "TieredImageMatcher",
    "calibrate_thresholds",
    "evaluate_matcher",
    # Voice Streaming
    "DEFAULT_WHISPER_THREADS",
    "MAX_SUPPORTED_PYAV_MAJOR",
    "split_sentences",
    "stream_synthesize",
    "make_voicebox_synth_fn",
    "make_sherpa_kokoro_synth_fn",
    "safe_whisper_config",
    # Offline Integrity Gate
    "FORBIDDEN_CDN_HOSTS",
    "LOOPBACK_HOSTS",
    "SCANNABLE_EXTENSIONS",
    "scan_file",
    "audit_offline_integrity",
]

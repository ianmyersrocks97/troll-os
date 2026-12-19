"""V4 runtime components: AG-UI 1.0 gateway, Patch Gate, Tiered Image Matcher,
Streaming Voice, and Offline Integrity Gate.

Exports are loaded lazily (PEP 562) so pure-stdlib submodules (such as
composition_runner) import cleanly on offline Debian 13 Python 3.13 without numpy.

Charter references:
- §12 (Module metadata): HANDSFREE_LEVEL = "H3", DATA_CLASS_MAX = "P1".
"""
from __future__ import annotations

import importlib

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P1"

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    # AG-UI 1.0
    "AGUI_EVENT_TYPES": ("scaffold.v4_runtime.agui_gateway", "AGUI_EVENT_TYPES"),
    "AGUI_PROTOCOL": ("scaffold.v4_runtime.agui_gateway", "AGUI_PROTOCOL"),
    "ORB_STATES": ("scaffold.v4_runtime.agui_gateway", "ORB_STATES"),
    "SOURCE_EVENT_MAP": ("scaffold.v4_runtime.agui_gateway", "SOURCE_EVENT_MAP"),
    "VALID_OUTCOMES": ("scaffold.v4_runtime.agui_gateway", "VALID_OUTCOMES"),
    "AgUiGateway": ("scaffold.v4_runtime.agui_gateway", "AgUiGateway"),
    "format_sse": ("scaffold.v4_runtime.agui_gateway", "format_sse"),
    "map_source_event": ("scaffold.v4_runtime.agui_gateway", "map_source_event"),
    "validate_orb_state": ("scaffold.v4_runtime.agui_gateway", "validate_orb_state"),
    # Image Matcher
    "DECISIONS": ("scaffold.v4_runtime.image_matcher", "DECISIONS"),
    "NEUTRAL_BG_RGBA": ("scaffold.v4_runtime.image_matcher", "NEUTRAL_BG_RGBA"),
    "POSITIVE_DECISIONS": ("scaffold.v4_runtime.image_matcher", "POSITIVE_DECISIONS"),
    "ImageFingerprint": ("scaffold.v4_runtime.image_matcher", "ImageFingerprint"),
    "MatcherThresholds": ("scaffold.v4_runtime.image_matcher", "MatcherThresholds"),
    "MatchResult": ("scaffold.v4_runtime.image_matcher", "MatchResult"),
    "TieredImageMatcher": ("scaffold.v4_runtime.image_matcher", "TieredImageMatcher"),
    "calibrate_thresholds": ("scaffold.v4_runtime.image_matcher", "calibrate_thresholds"),
    "cosine_similarity": ("scaffold.v4_runtime.image_matcher", "cosine_similarity"),
    "evaluate_matcher": ("scaffold.v4_runtime.image_matcher", "evaluate_matcher"),
    "fingerprint_image": ("scaffold.v4_runtime.image_matcher", "fingerprint_image"),
    "hamming_distance": ("scaffold.v4_runtime.image_matcher", "hamming_distance"),
    # Offline Integrity Gate
    "FORBIDDEN_CDN_HOSTS": ("scaffold.v4_runtime.offline_integrity_gate", "FORBIDDEN_CDN_HOSTS"),
    "LOOPBACK_HOSTS": ("scaffold.v4_runtime.offline_integrity_gate", "LOOPBACK_HOSTS"),
    "SCANNABLE_EXTENSIONS": ("scaffold.v4_runtime.offline_integrity_gate", "SCANNABLE_EXTENSIONS"),
    "audit_offline_integrity": ("scaffold.v4_runtime.offline_integrity_gate", "audit_offline_integrity"),
    "scan_file": ("scaffold.v4_runtime.offline_integrity_gate", "scan_file"),
    # Patch Gate
    "PATCH_GATE_SCHEMA_VERSION": ("scaffold.v4_runtime.patch_gate", "PATCH_GATE_SCHEMA_VERSION"),
    "PATCH_VERDICT_SCHEMA": ("scaffold.v4_runtime.patch_gate", "PATCH_VERDICT_SCHEMA"),
    "validate_patch": ("scaffold.v4_runtime.patch_gate", "validate_patch"),
    "write_gate_artifacts": ("scaffold.v4_runtime.patch_gate", "write_gate_artifacts"),
    # Voice Streaming
    "DEFAULT_WHISPER_THREADS": ("scaffold.v4_runtime.voice_streaming", "DEFAULT_WHISPER_THREADS"),
    "MAX_SUPPORTED_PYAV_MAJOR": ("scaffold.v4_runtime.voice_streaming", "MAX_SUPPORTED_PYAV_MAJOR"),
    "make_sherpa_kokoro_synth_fn": ("scaffold.v4_runtime.voice_streaming", "make_sherpa_kokoro_synth_fn"),
    "make_voicebox_synth_fn": ("scaffold.v4_runtime.voice_streaming", "make_voicebox_synth_fn"),
    "safe_whisper_config": ("scaffold.v4_runtime.voice_streaming", "safe_whisper_config"),
    "split_sentences": ("scaffold.v4_runtime.voice_streaming", "split_sentences"),
    "stream_synthesize": ("scaffold.v4_runtime.voice_streaming", "stream_synthesize"),
    # Device Mesh (RT-X02/RT-X03/RT-X04)
    "DOMAIN_DEVICE_PAIR": ("scaffold.v4_runtime.device_mesh", "DOMAIN_DEVICE_PAIR"),
    "DOMAIN_TASK_PACKET": ("scaffold.v4_runtime.device_mesh", "DOMAIN_TASK_PACKET"),
    "DeviceMeshError": ("scaffold.v4_runtime.device_mesh", "DeviceMeshError"),
    "DeviceMeshStore": ("scaffold.v4_runtime.device_mesh", "DeviceMeshStore"),
    "DeviceRevokedError": ("scaffold.v4_runtime.device_mesh", "DeviceRevokedError"),
    "PairingError": ("scaffold.v4_runtime.device_mesh", "PairingError"),
    "StaleLeaseError": ("scaffold.v4_runtime.device_mesh", "StaleLeaseError"),
    "StopLatchedError": ("scaffold.v4_runtime.device_mesh", "StopLatchedError"),
    "sign_task_packet": ("scaffold.v4_runtime.device_mesh", "sign_task_packet"),
    "verify_task_packet": ("scaffold.v4_runtime.device_mesh", "verify_task_packet"),
}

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
    # Device Mesh
    "DOMAIN_DEVICE_PAIR",
    "DOMAIN_TASK_PACKET",
    "DeviceMeshError",
    "DeviceMeshStore",
    "DeviceRevokedError",
    "PairingError",
    "StaleLeaseError",
    "StopLatchedError",
    "sign_task_packet",
    "verify_task_packet",
]


def __getattr__(name: str):
    if name in _LAZY_EXPORTS:
        mod_name, attr = _LAZY_EXPORTS[name]
        mod = importlib.import_module(mod_name)
        val = getattr(mod, attr)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))

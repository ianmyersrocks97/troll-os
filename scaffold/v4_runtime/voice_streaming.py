"""Caller-side sentence-splitting streaming TTS and faster-whisper safety guard.

Charter references:
- v4 §4 3.2 (caller-side sentence-splitting streaming TTS with immediate barge-in
  cancellation and first-audio latency measurement; faster-whisper physical-core
  thread cap and PyAV < 19 compatibility guard).
- §3.6 / 3A (raw speech PCM is P0: strictly in-memory, zero disk writes, never leaves machine).
- §3.7 / M6 (CPU-only voice path, no VRAM reserved).
- §12 (Module metadata): HANDSFREE_LEVEL = "H3", DATA_CLASS_MAX = "P0".
"""
from __future__ import annotations

import importlib
import os
import re
import threading
import time
from typing import Any, Callable, Iterator, Optional

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

DEFAULT_WHISPER_THREADS = 4
MAX_SUPPORTED_PYAV_MAJOR = 18  # PyAV >= 19 triggers metadata_errors TypeError in faster-whisper

# Common abbreviations whose trailing period should NOT terminate a spoken sentence.
_ABBREVIATIONS: frozenset[str] = frozenset(
    {
        "mr",
        "mrs",
        "ms",
        "dr",
        "prof",
        "sr",
        "jr",
        "st",
        "mt",
        "vs",
        "etc",
        "inc",
        "ltd",
        "co",
        "corp",
        "fig",
        "no",
        "vol",
        "dept",
        "est",
        "approx",
        "jan",
        "feb",
        "mar",
        "apr",
        "jun",
        "jul",
        "aug",
        "sep",
        "sept",
        "oct",
        "nov",
        "dec",
    }
)

# Multi-period abbreviations like e.g., i.e., a.m., p.m., U.S., U.K.
_DOTTED_ABBR_RE = re.compile(r"^(?:[A-Za-z]\.){2,}$")
_DECIMAL_OR_VERSION_RE = re.compile(r"\d\.\d")
_TRAILING_WORD_BEFORE_DOT_RE = re.compile(r"([A-Za-z][A-Za-z.]*)\.$")


def split_sentences(text: str) -> list[str]:
    """Deterministically split text into speakable sentence chunks.

    Preserves common abbreviations (``Dr.``, ``Mr.``, ``e.g.``, ``i.e.``, ``U.S.``)
    and decimal / version numbers (``3.14``, ``v4.2``) while yielding clean chunks.
    """
    normalized = " ".join((text or "").split())
    if not normalized:
        return []

    tokens = normalized.split(" ")
    sentences: list[str] = []
    buf: list[str] = []

    for idx, tok in enumerate(tokens):
        buf.append(tok)
        stripped = tok.rstrip("\"'”’)]")
        if not stripped:
            continue

        last_ch = stripped[-1]
        if last_ch not in ".!?":
            continue

        # Keep ellipses attached unless followed by a capitalized new sentence
        if stripped.endswith("..."):
            next_tok = tokens[idx + 1] if idx + 1 < len(tokens) else ""
            if next_tok and not next_tok[0].isupper():
                continue
        elif last_ch == ".":
            # Decimal / version number inside token (e.g. "3.14" or "v4.2.")
            if _DECIMAL_OR_VERSION_RE.search(stripped) and not stripped.endswith("."):
                continue
            # Dotted abbreviations like e.g., i.e., U.S., a.m.
            if _DOTTED_ABBR_RE.match(stripped):
                continue
            m = _TRAILING_WORD_BEFORE_DOT_RE.search(stripped)
            if m:
                word = m.group(1)
                if word.lower() in _ABBREVIATIONS or len(word) == 1:
                    continue

        chunk = " ".join(buf).strip()
        if chunk:
            sentences.append(chunk)
        buf = []

    if buf:
        tail = " ".join(buf).strip()
        if tail:
            sentences.append(tail)

    return sentences


def stream_synthesize(
    text: str,
    synth_fn: Callable[[str], bytes],
    *,
    cancel_event: Optional[threading.Event] = None,
    max_sentences: Optional[int] = None,
) -> Iterator[tuple[int, str, bytes, float]]:
    """Stream synthesized PCM one sentence at a time with TTFA measurement and barge-in cancellation.

    Yields ``(index, sentence, pcm_bytes, ttfa_ms)`` where:
    - ``index`` is the 0-based chunk index.
    - ``sentence`` is the speakable sentence chunk.
    - ``pcm_bytes`` is the raw PCM bytes returned by ``synth_fn(sentence)``.
    - ``ttfa_ms`` is the measured Time-To-First-Audio in milliseconds (from call start
      until chunk 0 PCM is ready, reported consistently on chunk 0 and subsequent chunks).

    Compatible with ``LocalOfflineTTS.synthesize_pcm``, ``make_voicebox_synth_fn(...)``,
    and ``make_sherpa_kokoro_synth_fn(...)``.
    """
    if max_sentences is not None and max_sentences < 1:
        raise ValueError("max_sentences must be >= 1 when specified")

    t0 = time.perf_counter()
    sentences = split_sentences(text)
    if max_sentences is not None:
        sentences = sentences[:max_sentences]

    first_audio_ms: Optional[float] = None

    for idx, sentence in enumerate(sentences):
        if cancel_event is not None and cancel_event.is_set():
            return

        pcm = synth_fn(sentence)

        if cancel_event is not None and cancel_event.is_set():
            return

        if first_audio_ms is None:
            first_audio_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        yield (idx, sentence, bytes(pcm), first_audio_ms)


def make_voicebox_synth_fn(
    adapter: Any,
    *,
    profile: Optional[str] = None,
    language: str = "en",
    engine: Optional[str] = None,
) -> Callable[[str], bytes]:
    """Wrap ``VoiceboxAdapter`` as a ``synth_fn(sentence) -> bytes`` for ``stream_synthesize``."""
    from scaffold.voice.tts import wav_to_pcm

    def _synth(sentence: str) -> bytes:
        res = adapter.speak(sentence, profile=profile, language=language, engine=engine)
        if isinstance(res, (bytes, bytearray)):
            raw = bytes(res)
            return wav_to_pcm(raw) if raw[:4] == b"RIFF" else raw
        if isinstance(res, dict) and isinstance(res.get("pcm"), (bytes, bytearray)):
            return bytes(res["pcm"])
        raise TypeError(f"VoiceboxAdapter.speak returned non-audio payload: {type(res).__name__}")

    return _synth


def make_sherpa_kokoro_synth_fn(tts_engine: Any, *, sid: int = 0, speed: float = 1.0) -> Callable[[str], bytes]:
    """Wrap an optional ``sherpa_onnx.OfflineTts`` Kokoro instance as ``synth_fn(sentence) -> bytes``."""
    import numpy as np

    def _synth(sentence: str) -> bytes:
        audio = tts_engine.generate(sentence, sid=sid, speed=speed)
        samples = np.asarray(audio.samples, dtype=np.float32)
        clipped = np.clip(samples, -1.0, 1.0)
        return (clipped * 32767.0).astype(np.int16).tobytes()

    return _synth


def _parse_major_version(version_str: str) -> int:
    match = re.match(r"^\s*(\d+)", str(version_str or ""))
    if not match:
        raise RuntimeError(f"Unable to parse PyAV version string: {version_str!r}")
    return int(match.group(1))


def _detect_physical_cores() -> int:
    """Physical core count via psutil when available, else ``os.cpu_count()``.

    psutil is imported lazily: it is absent from the Debian 13 (trixie) lock, so importing
    ``scaffold.v4_runtime`` must never require it.
    """
    try:
        import psutil  # lazy: optional dependency

        detected = psutil.cpu_count(logical=False)
        if detected and detected > 0:
            return int(detected)
    except Exception:  # ImportError, or a psutil that fails on this platform
        pass
    return int(os.cpu_count() or 1)


def safe_whisper_config(
    requested_threads: Optional[int] = None,
    *,
    av_module: Optional[Any] = None,
    physical_cores: Optional[int] = None,
    model_name: str = "small.en",
) -> dict[str, Any]:
    """Build a hardened CPU configuration for ``faster-whisper``.

    Enforces:
    1. ``cpu_threads = min(requested_threads, physical_cores)`` via ``psutil.cpu_count(logical=False)`` (falls back to ``os.cpu_count()``).
    2. PyAV (``av``) major version ``< 19`` to prevent the ``metadata_errors`` TypeError.
    3. Strictly offline CPU int8 execution (``device="cpu"``, ``local_files_only=True``).
    """
    if physical_cores is not None:
        phys = int(physical_cores)
    else:
        phys = _detect_physical_cores()
    if phys < 1:
        phys = 1

    if requested_threads is None:
        req = min(DEFAULT_WHISPER_THREADS, phys)
    else:
        req = int(requested_threads)
        if req < 1:
            raise ValueError(f"requested_threads must be >= 1, got {requested_threads!r}")

    cpu_threads = min(req, phys)

    av_mod = av_module if av_module is not None else importlib.import_module("av")
    av_version = str(getattr(av_mod, "__version__", ""))
    av_major = _parse_major_version(av_version)
    if av_major > MAX_SUPPORTED_PYAV_MAJOR:
        raise RuntimeError(
            f"Incompatible PyAV version {av_version!r} (major={av_major} >= 19): "
            "faster-whisper requires PyAV < 19 to avoid the metadata_errors TypeError."
        )

    return {
        "model": model_name,
        "device": "cpu",
        "compute_type": "int8",
        "local_files_only": True,
        "offline": True,
        "cpu_threads": cpu_threads,
        "requested_threads": req,
        "physical_cores": phys,
        "av_version": av_version,
        "av_major": av_major,
    }


__all__ = [
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    "DEFAULT_WHISPER_THREADS",
    "MAX_SUPPORTED_PYAV_MAJOR",
    "split_sentences",
    "stream_synthesize",
    "make_voicebox_synth_fn",
    "make_sherpa_kokoro_synth_fn",
    "safe_whisper_config",
]

"""Compatibility API for local dictation and the Wyoming speech bus.

All recognition goes through the same verified OS adapter used by the native
draft editor. A local model name or file is never a source of admission.
"""
from __future__ import annotations

import io
import os
from typing import Optional

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import numpy as np  # noqa: E402

HANDSFREE_LEVEL = "H3"
MODEL_NAME = "system"
TARGET_RATE = 16000


def decode_audio(audio_bytes: bytes, sample_rate: int = TARGET_RATE) -> tuple[np.ndarray, int]:
    """WAV (RIFF) or raw int16 mono PCM -> float32 mono at 16 kHz. Entirely in memory (3A)."""
    data = bytes(audio_bytes)
    if data[:4] == b"RIFF":
        import soundfile as sf
        samples, rate = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
        mono = samples.mean(axis=1)
    else:
        mono = np.frombuffer(data[: len(data) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
        rate = sample_rate
    if rate != TARGET_RATE and mono.size:  # linear resample: good enough for speech-band STT input
        n = int(round(mono.size * TARGET_RATE / rate))
        mono = np.interp(np.linspace(0, mono.size - 1, n), np.arange(mono.size), mono).astype(np.float32)
    return np.ascontiguousarray(mono, dtype=np.float32), TARGET_RATE


class OfflineSTT:
    """Use the active, admitted offline engine without retaining caller audio."""

    def __init__(self, model: str = MODEL_NAME, cpu_threads: int = 4):
        if model != MODEL_NAME:
            raise ValueError("Only the installed, verified speech engine can be selected.")
        try:
            from scaffold.v4_runtime.voice_streaming import safe_whisper_config
        except ImportError:
            cpu_threads = max(1, min(int(cpu_threads), os.cpu_count() or int(cpu_threads)))
        else:
            cfg = safe_whisper_config(requested_threads=cpu_threads)
            cpu_threads = int(cfg["cpu_threads"])
        self.model_name, self.cpu_threads = model, cpu_threads
        self.engine = None

    @staticmethod
    def check_whisper_runtime(requested_threads: Optional[int] = None) -> dict:
        """Lazy runtime check enforcing cpu_threads <= physical_cores and PyAV < 19."""
        from scaffold.v4_runtime.voice_streaming import safe_whisper_config
        return safe_whisper_config(requested_threads=requested_threads)

    def _load(self):
        from . import local_speech
        status = local_speech.readiness()
        if not status["ready"]:
            raise local_speech.SpeechUnavailable(status["reason"])
        return status["engine"]

    def warm(self) -> "OfflineSTT":
        self.engine = self._load()
        return self

    def transcribe_bytes(self, audio_bytes: bytes, sample_rate: int = TARGET_RATE) -> dict:
        from . import local_speech
        result = local_speech.transcribe_bytes(audio_bytes, sample_rate)
        self.engine = result["engine"]
        return {**result, "language": "en", "timing": "audio-window",
                "segments": [{"start": 0.0, "end": result["duration_s"], "text": result["text"]}]}

    def wyoming_transcribe(self, pcm: bytes, rate: int) -> dict:
        """Adapter for scaffold.voice.wyoming.make_stt_service."""
        return self.transcribe_bytes(pcm, rate)


# Preserve existing import paths for callers of the old catalog.
FasterWhisperSTT = OfflineSTT

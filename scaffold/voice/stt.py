"""Offline speech-to-text: faster-whisper small.en on CPU, audio decoded strictly in memory.

Charter §3.2 (speech-to-text via faster-whisper), §3.6 / 3A (raw audio is P0: io.BytesIO + numpy only,
no temp audio files, never leaves the machine), §3.7 (STT runs on CPU, not a swappable GPU tenant),
M6 (voice never waits behind a hive job: device="cpu", no VRAM reserved).

HF_HUB_OFFLINE / TRANSFORMERS_OFFLINE are forced to 1 *before* faster_whisper is imported and the model
is loaded with local_files_only=True, so a missing cache is an error, never a download.
HANDSFREE_LEVEL = "H3".
"""
from __future__ import annotations

import io
import os
import threading
import time
from typing import Any, Optional

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import numpy as np  # noqa: E402

HANDSFREE_LEVEL = "H3"
MODEL_NAME = "small.en"
ENGINE = "faster-whisper-small.en"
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


class FasterWhisperSTT:
    """Lazy, thread-safe wrapper. One CPU int8 model instance per process."""

    def __init__(self, model: str = MODEL_NAME, cpu_threads: int = 4):
        try:
            from scaffold.v4_runtime.voice_streaming import safe_whisper_config
        except ImportError:
            cpu_threads = max(1, min(int(cpu_threads), os.cpu_count() or int(cpu_threads)))
        else:
            cfg = safe_whisper_config(requested_threads=cpu_threads)
            cpu_threads = int(cfg["cpu_threads"])
        self.model_name, self.cpu_threads = model, cpu_threads
        self._model: Optional[Any] = None
        self._lock = threading.Lock()

    @staticmethod
    def check_whisper_runtime(requested_threads: Optional[int] = None) -> dict:
        """Lazy runtime check enforcing cpu_threads <= physical_cores and PyAV < 19."""
        from scaffold.v4_runtime.voice_streaming import safe_whisper_config
        return safe_whisper_config(requested_threads=requested_threads)

    def _load(self):
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel
                self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8",
                                           local_files_only=True, cpu_threads=self.cpu_threads)
            return self._model

    def warm(self) -> "FasterWhisperSTT":
        self._load()
        return self

    def transcribe_bytes(self, audio_bytes: bytes, sample_rate: int = TARGET_RATE) -> dict:
        t0 = time.perf_counter()
        audio, _ = decode_audio(audio_bytes, sample_rate)
        model = self._load()
        if audio.size < 1600:  # <100 ms: nothing to transcribe
            return self._result("", [], "en", audio.size / TARGET_RATE, t0)
        segs, info = model.transcribe(audio, language="en", beam_size=1, vad_filter=False,
                                      condition_on_previous_text=False, temperature=0.0)
        segments = [{"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip()}
                    for s in segs]
        text = " ".join(s["text"] for s in segments).strip()
        return self._result(text, segments, info.language, audio.size / TARGET_RATE, t0)

    @staticmethod
    def _result(text, segments, language, duration_s, t0) -> dict:
        return {"text": text, "segments": segments, "language": language,
                "duration_s": round(float(duration_s), 3),
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "engine": ENGINE, "offline": True, "persisted_audio": False}

    def wyoming_transcribe(self, pcm: bytes, rate: int) -> dict:
        """Adapter for scaffold.voice.wyoming.make_stt_service."""
        return self.transcribe_bytes(pcm, rate)

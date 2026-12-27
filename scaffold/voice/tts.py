"""Speech output with the loopback Voicebox adapter and offline Windows or Debian voices.

Charter §3.2 (speech output stage, Voicebox as the local cloned-voice engine), §3.5 (speech budget:
default replies are one or two sentences, "more" expands), §3.6 / 3A (audio is P0: in memory, never
persisted unless the caller explicitly passes out_path, never leaves the machine), §3.7 / M6 (TTS runs on
CPU, no VRAM reserved, never a swappable tenant).

Every Voicebox call validates a loopback http base and uses a ProxyHandler({}) opener, so a system HTTP
proxy can never carry voice traffic off the machine. HANDSFREE_LEVEL = "H3".
"""
from __future__ import annotations

import hashlib
from functools import lru_cache
import io
import json
import re
import sys
import threading
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from typing import Any, Optional

import numpy as np

from scaffold.voice.local_speech import SpeechUnavailable, _cancel_scope, _checkpoint
from scaffold.voice.system_voice import espeak_pcm

HANDSFREE_LEVEL = "H3"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
VOICEBOX_BASE = "http://127.0.0.1:17493"
SAMPLE_RATE = 16000
SAPI_FORMAT_16K_16BIT_MONO = 18  # SAFT16kHz16BitMono
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PermissionError(f"refusing HTTP redirect on loopback Voicebox endpoint: {newurl!r}")


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def validate_voicebox_base(base: str = VOICEBOX_BASE) -> urllib.parse.ParseResult:
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme != "http" or (parsed.hostname or "").lower() not in LOOPBACK_HOSTS:
        raise PermissionError(f"refusing non-loopback or non-http Voicebox base: {base!r}")
    return parsed


class VoiceboxAdapter:
    """Strict loopback client for Voicebox /health, /profiles, /speak and /generate."""

    def __init__(self, base: str = VOICEBOX_BASE, timeout: float = 30.0):
        validate_voicebox_base(base)
        self.base, self.timeout = base.rstrip("/"), timeout

    def _call(self, method: str, path: str, body: Optional[dict] = None) -> Any:
        validate_voicebox_base(self.base)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data else {})
        with _NO_PROXY_OPENER.open(req, timeout=self.timeout) as resp:
            raw = resp.read()
        try:
            return json.loads(raw) if raw else None
        except ValueError:
            return raw

    def health(self) -> Any:
        return self._call("GET", "/health")

    def profiles(self) -> Any:
        return self._call("GET", "/profiles")

    def speak(self, text: str, profile: Optional[str] = None, *, language: str = "en",
              engine: Optional[str] = None, personality: Optional[bool] = None) -> Any:
        body = {"text": text, "language": language, "profile": profile, "engine": engine,
                "personality": personality}
        return self._call("POST", "/speak", {k: v for k, v in body.items() if v is not None})

    def generate(self, profile_id: str, text: str, *, language: str = "en",
                 engine: Optional[str] = None, personality: bool = False) -> Any:
        body = {"profile_id": profile_id, "text": text, "language": language, "personality": personality}
        if engine:
            body["engine"] = engine
        return self._call("POST", "/generate", body)


def truncate_to_speech_budget(text: str, max_sentences: int = 2) -> dict:
    """Charter §3.5: replies are one or two sentences by default; the full text stays available for "more"."""
    full = " ".join((text or "").split())
    sentences = [s for s in _SENTENCE_RE.split(full) if s]
    spoken = " ".join(sentences[:max_sentences]) if sentences else ""
    return {"spoken": spoken, "full_text": full, "truncated": len(sentences) > max_sentences}


def pcm_to_wav(pcm: bytes, rate: int = SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def wav_to_pcm(wav_bytes: bytes) -> bytes:
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        return w.readframes(w.getnframes())


def tone_fallback_pcm(text: str, rate: int = SAMPLE_RATE) -> bytes:
    """Deterministic placeholder speech (one tone per character) when COM/SAPI is unavailable."""
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    out = []
    for i, ch in enumerate(text[:200] or " "):
        f = 220.0 + 6.0 * (ord(ch) % 40) + digest[i % 32] % 20
        t = np.arange(int(rate * 0.07)) / rate
        env = np.minimum(1.0, np.minimum(t, t[-1] - t) / 0.01)
        out.append((0.3 * env * np.sin(2 * np.pi * f * t) * 32767).astype(np.int16))
    return np.concatenate(out).tobytes()


@lru_cache(maxsize=1)
def _sapi_installed():
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        try:
            return win32com.client.Dispatch("SAPI.SpVoice").GetVoices().Count > 0
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        return False


def output_readiness(*, cancelled=None):
    """Check for a real system voice without opening a microphone or playing sound."""
    from scaffold.voice.system_voice import available
    with _cancel_scope(cancelled):
        if sys.platform == "win32" and _sapi_installed():
            engine = "sapi5"
        elif sys.platform == "linux" and available():
            engine = "espeak-ng"
        else:
            engine = None
        return {"ready": bool(engine), "engine": engine,
                "reason": None if engine else "No verified system voice. Read the text instead."}


class LocalOfflineTTS:
    """Local 16 kHz, 16-bit mono speech. No disk writes unless out_path is given."""

    def __init__(self, rate: int = 0, force_fallback: bool = False):
        self.rate, self.force_fallback = rate, force_fallback
        self.last_engine: Optional[str] = None
        self._lock = threading.Lock()  # SAPI voice objects are apartment-threaded

    def _sapi_pcm(self, text: str) -> bytes:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        try:
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            stream = win32com.client.Dispatch("SAPI.SpMemoryStream")
            stream.Format.Type = SAPI_FORMAT_16K_16BIT_MONO
            voice.AudioOutputStream = stream
            voice.Rate = self.rate
            voice.Speak(text)
            data = bytes(stream.GetData())
        finally:
            pythoncom.CoUninitialize()
        return wav_to_pcm(data) if data[:4] == b"RIFF" else data

    def synthesize_pcm(self, text: str, *, cancelled=None) -> bytes:
        with _cancel_scope(cancelled), self._lock:
            self.last_engine = None
            _checkpoint()
            if not self.force_fallback and sys.platform == "linux":
                pcm = espeak_pcm(text, wpm=max(95, min(235, 150 + int(self.rate) * 18)), cancelled=cancelled)
                _checkpoint()
                self.last_engine = "espeak-ng"
                return pcm
            if not self.force_fallback:
                try:
                    pcm = self._sapi_pcm(text)
                    if pcm:
                        self.last_engine = "sapi5"
                        return pcm
                except InterruptedError:
                    raise
                except Exception:  # noqa: BLE001 - COM missing/blocked: deterministic tone fallback
                    pass
            self.last_engine = "tone-fallback"
            return tone_fallback_pcm(text)

    def synthesize(self, text: str, out_path: Optional[str] = None, *, cancelled=None) -> bytes:
        """16 kHz mono WAV bytes. Written to disk only if the caller explicitly passes out_path."""
        wav = pcm_to_wav(self.synthesize_pcm(text, cancelled=cancelled))
        if out_path:
            Path(out_path).write_bytes(wav)
        return wav

    def synthesize_sentences(self, text: str, *, cancel_event: Optional[threading.Event] = None) -> list[tuple[int, str, bytes, float]]:
        """Caller-side sentence-split synthesis via v4_runtime.voice_streaming (barge-in cancellable)."""
        from scaffold.v4_runtime.voice_streaming import stream_synthesize
        def sentence(chunk):
            pcm = self.synthesize_pcm(chunk)
            if not self.force_fallback and self.last_engine not in ("sapi5", "espeak-ng"):
                raise SpeechUnavailable("The installed speech voice is unavailable. Read the text instead.")
            return pcm

        return list(stream_synthesize(text, sentence, cancel_event=cancel_event))

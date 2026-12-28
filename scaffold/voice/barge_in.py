"""Voice session controller: barge-in, echo guard, closed-grammar-first routing, T2 confirmation.

Charter §3.2 (voice loop: closed grammar first, free text only after), §3.3 (always-available commands,
"stop" works mid-sentence), §3.4 (risk tiers; "the system must not act on its own speech output" = echo
guard; T2 read-back + spoken yes; T3 never voice-only), §3.5 (speech budget, "more"), §3.6 / 3A (audio is
P0: process_audio_wav keeps everything in memory), §3.8 ("Stop" to silence < 0.3 s; Step H2 target < 150 ms),
M4 (stop halts speech and the current action with NO model in the path), M5/5B overrides via the Membrane,
M6 (voice never waits behind a hive job), 1A/5A/5B/2B command routing.

Zero model imports in this module: the STT engine is imported lazily and only inside process_audio_wav.
Stop, barge-in, VAD, closed grammar and the echo guard all report model_calls == 0.
HANDSFREE_LEVEL = "H3".
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable, Optional

from . import grammar
from .wakeword import EnergySpectralVAD, to_int16

HANDSFREE_LEVEL = "H3"
STATES = ("idle", "listening", "thinking", "speaking", "acting", "awaiting_confirm", "manual_lock", "mic_off")
ECHO_OVERLAP = 0.70
ECHO_WINDOW_S = 3.0
_MEMBRANE_OVERRIDES = {"undo", "not_now", "too_much", "manual_mode", "auto_mode"}


class VoiceSessionController:
    def __init__(self, *, vad: Optional[EnergySpectralVAD] = None, echo_window_s: float = ECHO_WINDOW_S,
                 echo_overlap: float = ECHO_OVERLAP, barge_frames: int = 6,
                 command_handlers: Optional[dict[str, Callable[..., Any]]] = None):
        self._lock = threading.RLock()
        self._generation = 0
        self._cancel = threading.Event()
        self._halted = threading.Event()
        self._halted.set()
        self._playing = False
        self._halt_t = 0.0
        self.state = "idle"
        self._prior_state = "idle"
        self.modality = "voice"
        self.active_selection: dict[str, Any] = {}
        self.speech_enabled = True
        self.asleep = False
        self.pending: Optional[dict] = None
        self.last_full_text = ""
        self.echo_window_s, self.echo_overlap = echo_window_s, echo_overlap
        self._spoken: list[list] = []  # [text, started, ended|None]
        self.vad = vad or EnergySpectralVAD()
        self.barge_frames, self._speech_run = barge_frames, 0
        self.command_handlers = command_handlers or {}
        self.stt = None

    # ------------------------------------------------------------------ generation / state
    @property
    def generation(self) -> int:
        with self._lock:
            return self._generation

    @property
    def cancel_event(self) -> threading.Event:
        return self._cancel

    @property
    def manual_locked(self) -> bool:
        # Playback and mic-off temporarily take precedence in the displayed state.
        with self._lock:
            return self.state == "manual_lock" or self._prior_state == "manual_lock"

    def revoke_session(self, *, clear_private: bool = False) -> None:
        """Invalidate captures and pending replies without waiting for playback or touching storage."""
        with self._lock:
            self._cancel.set()
            self._generation += 1
            self.pending = None
            self._speech_run = 0
            if clear_private:
                self.active_selection = {}
                self.last_full_text = ""
                self._spoken.clear()
            if self.state != "mic_off":
                self._set_state("manual_lock" if self.manual_locked else "idle")

    def set_manual_lock(self, enabled: bool) -> None:
        with self._lock:
            if enabled:
                self._prior_state = "manual_lock"
                self.revoke_session()
            else:
                was_locked = self.manual_locked
                self._prior_state = "idle"
                if self.state == "manual_lock":
                    self._set_state("idle")
                if was_locked:
                    self.revoke_session()

    def _set_state(self, state: str) -> None:
        assert state in STATES, state
        self.state = state

    def set_selection(self, selection: dict) -> dict:
        with self._lock:
            self.active_selection = dict(selection)
            return dict(self.active_selection)

    # ------------------------------------------------------------------ speech / playback
    def begin_speech(self, text: str = "") -> Optional[int]:
        """Mark speech as started: records it for the echo guard. None when speech is switched off (2B)."""
        with self._lock:
            if not self.speech_enabled or self.state == "mic_off":
                return None
            self._cancel.clear()
            self._set_state("speaking")
            if text:
                self._spoken.append([text, time.monotonic(), None])
                self.last_full_text = text
            return self._generation

    def end_speech(self, gen: Optional[int] = None) -> None:
        with self._lock:
            now = time.monotonic()
            for rec in self._spoken:
                if rec[2] is None:
                    rec[2] = now
            if self.state == "speaking" and (gen is None or gen == self._generation):
                self._set_state(self._prior_state if self._prior_state in ("manual_lock",) else "idle")

    def play(self, pcm: bytes, *, text: str = "", rate: int = 16000, chunk_ms: int = 20,
             sink: Optional[Callable[[bytes], None]] = None, realtime: bool = True) -> dict:
        """The playback loop. Each chunk is gated on the cancel event; realtime sleeps via cancel.wait()."""
        gen = self.begin_speech(text)
        if gen is None:
            return {"completed": False, "skipped": "speech_off_or_mic_off", "played_ms": 0.0}
        step = max(2, rate * chunk_ms // 1000 * 2)
        with self._lock:
            self._playing = True
            self._halted.clear()
        played = 0
        cancelled = False
        try:
            for i in range(0, len(pcm), step):
                if self._cancel.is_set() or self.generation != gen:
                    cancelled = True
                    break
                chunk = pcm[i:i + step]
                if sink:
                    sink(chunk)
                played += len(chunk)
                if realtime and self._cancel.wait(len(chunk) / 2 / rate):
                    cancelled = True
                    break
        finally:
            with self._lock:
                self._playing = False
                if cancelled:
                    self._halt_t = time.perf_counter()
                self._halted.set()
            self.end_speech(gen)
        return {"completed": not cancelled, "cancelled": cancelled, "played_ms": played / 2 / rate * 1000.0,
                "generation": gen}

    # ------------------------------------------------------------------ barge-in (M4)
    def barge_in_stop(self, membrane: Any = None) -> dict:
        """Cut speech and the current action now. No model, no I/O before the cancel event is set."""
        t0 = time.perf_counter()
        with self._lock:
            was_speaking = self.state == "speaking" or self._playing
            playing = self._playing
            self._cancel.set()
            self._generation += 1
            gen = self._generation
            self.pending = None  # the stopped action must not be confirmable afterwards
            if self.state not in ("manual_lock", "mic_off"):
                self._set_state("manual_lock" if self.manual_locked else "idle")
            selection = dict(self.active_selection)  # preserved: stop never clears the selection
        if playing:
            if self._halted.wait(0.5):
                latency_ms = (max(self._halt_t, t0) - t0) * 1000.0
            else:
                latency_ms = (time.perf_counter() - t0) * 1000.0
        else:
            latency_ms = (time.perf_counter() - t0) * 1000.0
        out = {"ok": True, "stopped": True, "override": "stop", "was_speaking": was_speaking,
               "cancel_latency_ms": latency_ms, "model_calls": 0, "generation": gen,
               "active_selection": selection, "state": self.state}
        if membrane is not None:  # latch AFTER the audio is already cut; never on the latency path
            out["membrane"] = membrane.override("stop")
        return out

    def feed_mic_frame(self, frame: bytes, membrane: Any = None) -> Optional[dict]:
        """VAD barge-in: sustained speech energy while speaking cuts playback (model_calls == 0).

        The caller must feed an echo-cancelled / reference-subtracted frame, otherwise the system's own
        output would trip it; the text-level echo guard below protects the command path either way.
        """
        if self.state != "speaking":
            self._speech_run = 0
            return None
        self._speech_run = self._speech_run + 1 if self.vad.is_speech(to_int16(frame)) else 0
        if self._speech_run >= self.barge_frames:
            self._speech_run = 0
            return self.barge_in_stop(membrane)
        return None

    # ------------------------------------------------------------------ echo guard (§3.4)
    def is_self_echo(self, transcript: str, now: Optional[float] = None) -> bool:
        """True when the transcript is the system's own recent/active speech. Explicit "stop" is never echo."""
        m = grammar.match_closed_grammar(transcript)
        if m and m.command == "stop":
            return False
        now = time.monotonic() if now is None else now
        def echo_tokens(value):
            # The system recognizer can split "email" into "e mail". Fold
            # that spelling only in the echo comparison, never in commands.
            words = grammar.normalize(value).lower()
            return set(re.sub(r"\be mail\b", "email", words).split())

        toks = echo_tokens(transcript)
        if not toks:
            return False
        with self._lock:
            self._spoken = [r for r in self._spoken
                            if r[2] is None or now - r[2] <= self.echo_window_s]
            speaking_now = any(r[2] is None for r in self._spoken)
            if not speaking_now and len(toks) < 2:
                return False  # a one-word "yes" after the read-back ended is the human, not an echo
            for text, _, _ in self._spoken:
                spoken = echo_tokens(text)
                if spoken and len(toks & spoken) / len(toks) >= self.echo_overlap:
                    return True
        return False

    # ------------------------------------------------------------------ T2 confirmation
    def request_confirmation(self, action: Any, readback: str, tier: str = "T2") -> dict:
        if tier == "T3":
            return {"ok": False, "refused": "T3 is never voice-only (Charter §3.4, §11 item 4)", "model_calls": 0}
        with self._lock:
            self.pending = {"action": action, "readback": readback, "tier": tier,
                            "generation": self._generation}
            self._set_state("awaiting_confirm")
        return {"ok": True, "readback": readback, "tier": tier, "state": self.state}

    # ------------------------------------------------------------------ routing
    def process_transcript(self, text: str, *, from_voice: bool = True, active_selection: Optional[dict] = None,
                           membrane: Any = None, free_text_handler: Optional[Callable[..., Any]] = None) -> dict:
        t0 = time.perf_counter()
        with self._lock:
            self.modality = "voice" if from_voice else "text"
            if active_selection is not None:
                self.active_selection = dict(active_selection)
            base = {"text": text, "from_voice": from_voice, "modality": self.modality,
                    "active_selection": dict(self.active_selection), "model_calls": 0}
        if from_voice and self.state == "mic_off":
            return {**base, "route": "ignored", "ignored": "mic_off", "state": self.state}
        if from_voice and self.is_self_echo(text):
            return {**base, "route": "ignored", "ignored": "self_echo", "state": self.state,
                    "elapsed_ms": (time.perf_counter() - t0) * 1000.0}
        m = grammar.match_closed_grammar(text)
        if m is not None:
            res = self._dispatch(m, membrane)
            res = {**base, **res, "route": "closed_grammar", "command": m.command, "args": m.args,
                   "principle": m.principle, "grammar_ms": m.elapsed_ms, "model_calls": 0,
                   "state": self.state, "generation": self.generation,
                   "active_selection": dict(self.active_selection)}
            res["elapsed_ms"] = (time.perf_counter() - t0) * 1000.0
            return res
        if self.state == "awaiting_confirm":
            return {**base, "route": "awaiting_confirm", "ignored": "needs_yes_or_no",
                    "readback": (self.pending or {}).get("readback"), "state": self.state}
        if free_text_handler is None:
            return {**base, "route": "free_text", "handled": False, "state": self.state}
        with self._lock:
            self._set_state("thinking")
        out = free_text_handler(text, dict(self.active_selection))
        info = out if isinstance(out, dict) else {"reply": str(out)}
        reply = info.get("reply", "")
        res = {**base, "route": "free_text", "handled": True, "reply": reply,
               "model_calls": int(info.get("model_calls", 1)), "state": self.state}
        if info.get("needs_confirm"):
            nc = info["needs_confirm"]
            res["confirmation"] = self.request_confirmation(nc.get("action"), nc.get("readback", reply),
                                                            nc.get("tier", "T2"))
            res["state"] = self.state
        else:
            self._set_state("idle" if self.state == "thinking" else self.state)
            res["state"] = self.state
        res["elapsed_ms"] = (time.perf_counter() - t0) * 1000.0
        return res

    def _dispatch(self, m: "grammar.GrammarMatch", membrane: Any) -> dict:
        cmd = m.command
        if cmd == "stop":
            return self.barge_in_stop(membrane)
        if cmd in self.command_handlers:
            return {"handled_by": "command_handler", "result": self.command_handlers[cmd](m, self, membrane)}
        if cmd in ("confirm_yes", "confirm_no"):
            with self._lock:
                pending = self.pending
                if pending is None or self.state != "awaiting_confirm":
                    return {"ignored": "no_pending_confirmation"}  # a stray yes never executes anything
                self.pending = None
                self._set_state("acting" if cmd == "confirm_yes" else "idle")
            return {"confirmed": cmd == "confirm_yes", "action": pending["action"], "tier": pending["tier"]}
        if cmd == "read_back":
            return {"readback": (self.pending or {}).get("readback"), "speak": True}
        if cmd in _MEMBRANE_OVERRIDES:
            if cmd == "manual_mode":
                self.set_manual_lock(True)
            override = membrane.override(cmd) if membrane is not None else None
            if cmd == "auto_mode":  # Never unlock if the persisted change failed.
                self.set_manual_lock(False)
            return {"membrane": override, "manual_lock": self.manual_locked}
        if cmd == "why":
            return {"why": membrane.why() if membrane is not None else None, "speak": True}
        if cmd in ("go_quiet", "speak_again"):
            self.speech_enabled = cmd == "speak_again"
            if not self.speech_enabled:
                self.barge_in_stop()
            return {"speech_enabled": self.speech_enabled}
        if cmd == "mic_off":
            self.barge_in_stop()
            self._set_state("mic_off")
            return {"mic": "off", "earcon": "mic_off"}
        if cmd in ("sleep", "wake"):
            self.asleep = cmd == "sleep"
            if cmd == "wake" and self.state == "mic_off":
                self._set_state("idle")
            return {"asleep": self.asleep}
        if cmd == "intent_set":
            if membrane is None:
                return {"intent": m.args, "persisted": False}
            return {"intent": membrane.start_intent(m.args["intent"], m.args.get("done_when", "")),
                    "persisted": True}
        if cmd == "intent_readback":
            return {"intent": membrane.active_intent() if membrane is not None else None, "speak": True}
        if cmd == "more":
            return {"speak": True, "full_text": self.last_full_text}
        # later / show_me_how / wind_down / digest: routed to their Step H4/H5/H8 owners, no model here.
        return {"routed": cmd, "handled_by": None}

    # ------------------------------------------------------------------ audio in (3A: memory only)
    def process_audio_wav(self, wav_bytes: bytes, *, stt: Any = None, sample_rate: int = 16000,
                          on_transcript: Optional[Callable[[str], dict]] = None, **process_kwargs: Any) -> dict:
        """VAD -> admitted local recognizer -> transcript. No recording is written to disk."""
        import numpy as np
        from . import local_speech

        recognizer = local_speech if stt is None else stt
        if recognizer is local_speech:
            pcm = np.frombuffer(local_speech._pcm(wav_bytes, sample_rate), dtype="<i2")
            rate = local_speech.RATE
        else:
            # An explicitly injected recognizer can request the old normalization in a test.
            from .stt import decode_audio
            audio, rate = decode_audio(wav_bytes, sample_rate)
            pcm = (audio * 32767.0).clip(-32768, 32767).astype("int16")
        if not self.vad.contains_speech(pcm):
            return {"route": "no_speech", "model_calls": 0, "persisted_audio": False, "state": self.state}
        segs = self.vad.segments(pcm)
        pad = rate * 3 // 10  # keep ~300 ms of context around the word edges
        lo, hi = max(0, segs[0][0] - pad), min(len(pcm), segs[-1][1] + pad)
        tr = recognizer.transcribe_bytes(pcm[lo:hi].tobytes(), rate)
        res = (on_transcript(tr["text"]) if on_transcript is not None else
               self.process_transcript(tr["text"], from_voice=True, **process_kwargs))
        res["stt"] = {k: tr[k] for k in ("text", "elapsed_ms", "engine", "offline", "persisted_audio", "duration_s")}
        res["stt_model_calls"] = 1
        res["persisted_audio"] = False
        return res


def measure_interruption(pcm: bytes, *, barge_frames: int = 6) -> Optional[float]:
    """Seconds into a recording at which the live barge-in gate would pause playback, else None (HIVE-662).

    Runs feed_mic_frame on a private controller that is "speaking", so no live session is touched.
    """
    controller = VoiceSessionController(barge_frames=barge_frames)
    controller.begin_speech()
    size = controller.vad.frame * 2
    for i in range(len(pcm) // size):
        if controller.feed_mic_frame(pcm[i * size:(i + 1) * size]):
            return (i + 1) * controller.vad.frame / 16000
    return None

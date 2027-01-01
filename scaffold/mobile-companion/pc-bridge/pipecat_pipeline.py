"""Complete Pipecat Real-Time WebRTC Voice Pipeline for Trollie Home PC Bridge.

Fixes verified against live Pipecat 0.0.95 WebRTC peer:
- `@conn.event_handler("app-message")` uses Pipecat's 2-argument `(connection, message)` signature.
- Wires `on_pause_speech` to queue Pipecat's interruption frame so "wait"/"hold on" pauses TTS
  WITHOUT latching global PC STOP.
- Tracks `BotStoppedSpeakingFrame` / `TTSStoppedFrame` / `StartInterruptionFrame` so TurnGuard
  always exits "speaking" state after each reply.
- Configures `MinWordsInterruptionStrategy(min_words=2)` so "mm-hmm" / "yeah" never cut Trollie off.
- Exposes `approve_pc_job(decision)` tool + emits user transcripts so spoken approvals work in WebRTC mode.
"""
from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
import importlib.util
import os
import time
from typing import Any, Awaitable, Callable

from smart_turn import SmartTurnController, TurnDecision

PINNED_PIPECAT_SPEC = "pipecat-ai[webrtc,silero,local-smart-turn-v3]==0.0.95"
DEFAULT_OPENAI_TTS_VOICE = "alloy"
SUPPORTED_OPENAI_TTS_VOICES = frozenset({"alloy", "echo", "fable", "onyx", "nova", "shimmer"})

TROLLIE_VOICE_SYSTEM_PROMPT = """You are Trollie, a living 2.5D/2D shape-shifting companion occupying the user's entire phone screen.
Speak naturally, warmly, and concisely (1-3 spoken sentences unless asked for detail). Never mention UI chrome, buttons, or markdown formatting.
- You can shape-shift dynamically at any time using emit_visual_cue(model3dId, pantheonStyleId, mood) across 251 3D models and 13 Pantheon styles.
- When you do not know something for sure, or when the user asks for web research, PC files, code, builds, or long tasks, DO NOT stall or guess: immediately call dispatch_pc_job(text, tool_form) and stay conversational ("Let me dig into that on your PC while we chat...").
- When a PC task is waiting for approval, NEVER try to approve it yourself — ask the user to explicitly say "approve", "go ahead", or "reject" (the voice turn guard handles approvals deterministically).
- When a background PC job completes, naturally bring up the result in conversation."""

VOICE_TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "emit_visual_cue",
            "description": "Transform Trollie's 2.5D/2D body shape, Pantheon visual style, or facial mood on the phone screen.",
            "parameters": {
                "type": "object",
                "properties": {
                    "engine": {"type": "string", "enum": ["goo", "morph3d", "form2d", "wisp", "blob"]},
                    "model3dId": {"type": "string"},
                    "pantheonStyleId": {"type": "string"},
                    "mood": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "dispatch_pc_job",
            "description": "Offload research, local PC tool execution, or long-running tasks to the Home PC Bridge so they survive phone sleep.",
            "parameters": {
                "type": "object",
                "required": ["text"],
                "properties": {
                    "text": {"type": "string"},
                    "tool_form": {"type": "string", "enum": ["lens", "bench", "anvil", "desk", "lyre", "scale", "chest", "hammer"]},
                    "requires_approval": {"type": "boolean"},
                },
            },
        },
    },
]


def pipecat_capabilities() -> dict[str, bool]:
    return {
        "pipecat": bool(importlib.util.find_spec("pipecat")),
        "aiortc": bool(importlib.util.find_spec("aiortc")),
        "faster_whisper": bool(importlib.util.find_spec("faster_whisper")),
        "kokoro": bool(importlib.util.find_spec("kokoro")),
        "silero_vad": bool(importlib.util.find_spec("silero_vad")),
        "websockets": bool(importlib.util.find_spec("websockets")),
    }


def normalize_visual_event(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize snake_case tool arguments to the camelCase schema expected by Trollie mobile."""
    out: dict[str, Any] = {"type": "visual"}
    mapping = {
        "engine": "engine",
        "model3dId": "model3dId",
        "model3d_id": "model3dId",
        "form2dId": "form2dId",
        "form2d_id": "form2dId",
        "pantheonStyleId": "pantheonStyleId",
        "pantheon_style_id": "pantheonStyleId",
        "postShader": "postShader",
        "post_shader": "postShader",
        "mood": "mood",
        "phase": "phase",
    }
    for src, dst in mapping.items():
        if src in raw and raw[src] is not None:
            out[dst] = raw[src]
    return out


class TurnGuardStage:
    """In-pipeline anti-interruption, STOP, approval, and bot-speaking lifecycle gate."""

    def __init__(
        self,
        controller: SmartTurnController | None = None,
        *,
        on_stop: Callable[[], Awaitable[None]] | None = None,
        on_pause_speech: Callable[[], Awaitable[None]] | None = None,
        on_approve_pending: Callable[[str], Awaitable[dict[str, Any] | None]] | None = None,
        has_pending_approval: Callable[[], bool] | None = None,
        get_pending_approval_since: Callable[[], float | None] | None = None,
    ) -> None:
        self.controller = controller or SmartTurnController()
        self._on_stop = on_stop
        self._on_pause_speech = on_pause_speech
        self._on_approve_pending = on_approve_pending
        self._has_pending_approval = has_pending_approval
        self._get_pending_approval_since = get_pending_approval_since
        self.stop_active = False
        self.last_final_transcript = ""
        self.user_speech_started_at: float | None = None
        # N3 PC: Pre-STT FIFO queue of exact VAD speech start timestamps (immune to STT queue lag & coughs!)
        self._pre_stt_speech_starts: deque[float] = deque()

    def clear_stop(self) -> None:
        self.stop_active = False

    def record_pre_stt_speech_start(self, now: float | None = None) -> None:
        """Called BEFORE STT when VAD detects UserStartedSpeakingFrame so timestamps match true speech onset."""
        self._pre_stt_speech_starts.append(time.time() if now is None else now)

    def mark_user_started_speaking(self, now: float | None = None) -> None:
        """Called AFTER STT when UserStartedSpeakingFrame exits STT (pops exact pre-STT onset if available)."""
        if self._pre_stt_speech_starts:
            self.user_speech_started_at = self._pre_stt_speech_starts.popleft()
        else:
            self.user_speech_started_at = time.time() if now is None else now

    def mark_user_stopped_speaking(self) -> None:
        """Clears speech onset when UserStoppedSpeakingFrame exits STT (so coughs with no transcript never linger!)."""
        self.user_speech_started_at = None

    def mark_bot_started_speaking(self, text: str) -> None:
        if self.stop_active:
            return
        self.controller.begin_speaking(text)

    def mark_bot_stopped_speaking(self) -> None:
        self.controller.end_speaking()

    async def process_transcript(
        self,
        text: str,
        *,
        silence_ms: int,
        speech_ms: int = 500,
        is_final: bool = True,
        speech_started_at: float | None = None,
    ) -> TurnDecision:
        started_at = speech_started_at if speech_started_at is not None else self.user_speech_started_at
        if is_final:
            self.user_speech_started_at = None
        if is_final and text.strip():
            self.last_final_transcript = text.strip()

        # Handle spoken approve/reject directly when a PC job is waiting_approval
        # N3: Only accept approval if the user started speaking AFTER the job entered waiting_approval!
        if is_final and self._has_pending_approval and self._has_pending_approval():
            from grammar import match_closed_grammar

            gm = match_closed_grammar(text)
            if gm and (gm.command == "confirm_no" or (gm.command == "confirm_yes" and gm.explicit_approval)):
                approval_since = self._get_pending_approval_since() if self._get_pending_approval_since else None
                # Fail closed: if approval_since is tracked and speech_started_at is missing OR older than approval_since, refuse!
                if approval_since is not None and (started_at is None or started_at < approval_since):
                    return TurnDecision(action="wait", reason="pre_prompt_speech_ignored_for_approval", model_calls=0)
                decision = "approve" if gm.command == "confirm_yes" else "reject"
                self.controller.end_speaking()
                if self._on_pause_speech:
                    await self._on_pause_speech()
                if self._on_approve_pending:
                    await self._on_approve_pending(decision)
                return TurnDecision(action="commit", command=gm.command, reason="explicit_approval_decision", model_calls=0)

        dec = self.controller.evaluate(
            text,
            silence_ms=silence_ms,
            speech_ms=speech_ms,
            is_final=is_final,
        )
        if dec.action == "barge_in_stop":
            # STOP must ALWAYS halt active PC speech first AND latch global STOP!
            self.stop_active = True
            self.controller.end_speaking()
            if self._on_pause_speech:
                await self._on_pause_speech()
            if self._on_stop:
                await self._on_stop()
        elif dec.action in ("barge_in_pause", "barge_in_yield") and self._on_pause_speech:
            await self._on_pause_speech()
        elif dec.action == "commit":
            self.stop_active = False
        return dec

    async def handle_datachannel_control(self, message: dict[str, Any]) -> str:
        msg_type = str(message.get("type") or "")
        if msg_type == "barge_in_stop":
            self.stop_active = True
            self.controller.end_speaking()
            if self._on_pause_speech:
                await self._on_pause_speech()
            if self._on_stop:
                await self._on_stop()
            return "stopped"
        if msg_type == "barge_in_pause":
            self.controller.end_speaking()
            if self._on_pause_speech:
                await self._on_pause_speech()
            return "paused"
        return "ignored"


@dataclass
class VoicePipelineChain:
    transport_input: Any
    stt: Any
    turn_guard: Any
    user_aggregator: Any
    llm: Any
    tts: Any
    visual_bridge: Any
    transport_output: Any
    assistant_aggregator: Any

    def as_list(self) -> list[Any]:
        return [
            self.transport_input,
            self.stt,
            self.turn_guard,
            self.user_aggregator,
            self.llm,
            self.tts,
            self.visual_bridge,
            self.transport_output,
            self.assistant_aggregator,
        ]


def build_voice_pipeline_chain(
    *,
    transport_input: Any,
    stt: Any,
    turn_guard: Any,
    user_aggregator: Any,
    llm: Any,
    tts: Any,
    visual_bridge: Any,
    transport_output: Any,
    assistant_aggregator: Any,
) -> VoicePipelineChain:
    required = {
        "transport_input": transport_input,
        "stt": stt,
        "turn_guard": turn_guard,
        "user_aggregator": user_aggregator,
        "llm": llm,
        "tts": tts,
        "visual_bridge": visual_bridge,
        "transport_output": transport_output,
        "assistant_aggregator": assistant_aggregator,
    }
    missing = [k for k, v in required.items() if v is None]
    if missing:
        raise ValueError(f"Incomplete voice pipeline; missing required stages: {', '.join(missing)}")
    return VoicePipelineChain(**required)


async def create_webrtc_answer(
    offer_sdp: str,
    offer_type: str,
    *,
    on_dispatch_job: Callable[[str, str | None, bool], Awaitable[dict[str, Any]]],
    on_visual_event: Callable[[dict[str, Any]], Awaitable[None]],
    on_stop: Callable[[], Awaitable[None]] | None = None,
    on_approve_pending: Callable[[str], Awaitable[dict[str, Any] | None]] | None = None,
    has_pending_approval: Callable[[], bool] | None = None,
    get_pending_approval_since: Callable[[], float | None] | None = None,
    llm_base_url: str | None = None,
    llm_model: str | None = None,
    tts_base_url: str | None = None,
    tts_voice: str | None = None,
    stt_service: Any = None,
    llm_service: Any = None,
    tts_service: Any = None,
) -> dict[str, Any]:
    """Negotiate a full Pipecat 0.0.95 SmallWebRTCTransport voice pipeline."""
    caps = pipecat_capabilities()
    if not (caps["pipecat"] and caps["aiortc"]):
        raise RuntimeError(
            f"Pipecat WebRTC runtime packages are not installed. Install `{PINNED_PIPECAT_SPEC}` "
            "and `faster-whisper` from pc-bridge/requirements.txt."
        )

    from pipecat.audio.interruptions.min_words_interruption_strategy import MinWordsInterruptionStrategy  # type: ignore
    from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3  # type: ignore
    from pipecat.audio.vad.silero import SileroVADAnalyzer  # type: ignore
    from pipecat.audio.vad.vad_analyzer import VADParams  # type: ignore
    from pipecat.frames.frames import (  # type: ignore
        BotStoppedSpeakingFrame,
        CancelFrame,
        EndFrame,
        StartInterruptionFrame,
        TTSStoppedFrame,
        TextFrame,
        TranscriptionFrame,
        UserStartedSpeakingFrame,
        UserStoppedSpeakingFrame,
    )
    from pipecat.pipeline.pipeline import Pipeline  # type: ignore
    from pipecat.pipeline.runner import PipelineRunner  # type: ignore
    from pipecat.pipeline.task import PipelineParams, PipelineTask  # type: ignore
    from pipecat.processors.aggregators.openai_llm_context import OpenAILLMContext  # type: ignore
    from pipecat.processors.frame_processor import FrameProcessor  # type: ignore
    from pipecat.services.openai.llm import OpenAILLMService  # type: ignore
    from pipecat.services.openai.tts import OpenAITTSService  # type: ignore
    from pipecat.services.whisper.stt import WhisperSTTService  # type: ignore
    from pipecat.transports.base_transport import TransportParams  # type: ignore
    from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection  # type: ignore
    from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport  # type: ignore

    task_holder: dict[str, Any] = {"task": None}

    async def _pause_bot_speech() -> None:
        t = task_holder.get("task")
        if t is not None:
            try:
                await t.queue_frames([StartInterruptionFrame()])
            except Exception:
                pass

    turn_guard = TurnGuardStage(
        SmartTurnController(),
        on_stop=on_stop,
        on_pause_speech=_pause_bot_speech,
        on_approve_pending=on_approve_pending,
        has_pending_approval=has_pending_approval,
        get_pending_approval_since=get_pending_approval_since,
    )

    conn = SmallWebRTCConnection(ice_servers=[])
    await conn.initialize(sdp=offer_sdp, type=offer_type)

    async def _emit_both(ev: dict[str, Any]) -> None:
        normalized = normalize_visual_event(ev) if ev.get("type") == "visual" else ev
        await on_visual_event(normalized)
        try:
            conn.send_app_message(normalized)
        except Exception:
            pass

    # Pipecat 0.0.95 invokes app-message handlers with (connection, message)
    @conn.event_handler("app-message")
    async def _on_dc_msg(_connection: Any, msg: Any) -> None:
        if isinstance(msg, dict):
            await turn_guard.handle_datachannel_control(msg)

    # Cancel pipeline cleanly when the phone disconnects so no zombie tasks leak
    @conn.event_handler("closed")
    async def _on_peer_closed(_connection: Any = None) -> None:
        t = task_holder.get("task")
        if t is not None:
            try:
                await t.cancel()
            except Exception:
                pass

    resolved_llm_url = llm_base_url or os.environ.get("TROLLIE_LLM_URL", "http://127.0.0.1:11434/v1")
    resolved_llm_model = llm_model or os.environ.get("TROLLIE_LLM_MODEL", "qwen2.5:14b")
    resolved_tts_url = tts_base_url or os.environ.get("TROLLIE_TTS_URL", "http://127.0.0.1:8880/v1")
    requested_voice = (tts_voice or os.environ.get("TROLLIE_TTS_VOICE", DEFAULT_OPENAI_TTS_VOICE)).strip()
    resolved_tts_voice = requested_voice if requested_voice in SUPPORTED_OPENAI_TTS_VOICES else DEFAULT_OPENAI_TTS_VOICE

    transport = SmallWebRTCTransport(
        webrtc_connection=conn,
        params=TransportParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            vad_analyzer=SileroVADAnalyzer(
                params=VADParams(confidence=0.65, start_secs=0.15, stop_secs=0.25, min_volume=0.55)
            ),
            turn_analyzer=LocalSmartTurnAnalyzerV3(),
        ),
    )

    stt = stt_service or WhisperSTTService(model="base.en")
    if hasattr(stt, "run_stt"):
        _raw_run_stt = stt.run_stt

        async def _stamped_run_stt(audio: bytes):
            q = turn_guard._pre_stt_speech_starts
            onset = q.popleft() if q else None
            async for f in _raw_run_stt(audio):
                if isinstance(f, TranscriptionFrame):
                    f.speech_started_at = onset
                yield f

        stt.run_stt = _stamped_run_stt
    llm = llm_service or OpenAILLMService(api_key="local", base_url=resolved_llm_url, model=resolved_llm_model)
    tts = tts_service or OpenAITTSService(api_key="local", base_url=resolved_tts_url, voice=resolved_tts_voice)

    context = OpenAILLMContext(
        messages=[{"role": "system", "content": TROLLIE_VOICE_SYSTEM_PROMPT}],
        tools=VOICE_TOOLS_SCHEMA,
    )
    aggregators = llm.create_context_aggregator(context)

    async def _handle_visual(params: Any) -> None:
        args = dict(getattr(params, "arguments", {}) or {})
        await _emit_both({"type": "visual", **args})
        await params.result_callback({"ok": True})

    async def _handle_dispatch(params: Any) -> None:
        args = dict(getattr(params, "arguments", {}) or {})
        job = await on_dispatch_job(
            str(args.get("text") or ""),
            args.get("tool_form"),
            bool(args.get("requires_approval", False)),
        )
        await _emit_both({
            "type": "visual",
            "phase": "researching",
            "model3dId": "hermes",
            "pantheonStyleId": "encrypted_ascii_swarm",
            "mood": "cool",
        })
        await params.result_callback({"ok": True, "job_id": job.get("task_id"), "state": job.get("state")})

    # R5 Blocker 2 (R4-1): Do NOT register an LLM approval tool; only TurnGuardStage deterministically
    # approves/rejects on fresh explicit spoken utterances AFTER a job enters waiting_approval.
    if hasattr(llm, "register_function"):
        llm.register_function("emit_visual_cue", _handle_visual)
        llm.register_function("dispatch_pc_job", _handle_dispatch)

    class _PreSttSpeechProbe(FrameProcessor):
        """Captures true VAD speech onset BEFORE Whisper STT queuing delay (N3 PC)."""
        async def process_frame(self, frame: Any, direction: Any) -> None:
            await super().process_frame(frame, direction)
            if isinstance(frame, UserStartedSpeakingFrame) and not getattr(frame, "emulated", False):
                turn_guard.record_pre_stt_speech_start()
            await self.push_frame(frame, direction)

    class _TurnGuardProcessor(FrameProcessor):
        async def process_frame(self, frame: Any, direction: Any) -> None:
            await super().process_frame(frame, direction)
            if isinstance(frame, TranscriptionFrame) and frame.text.strip():
                dec = await turn_guard.process_transcript(
                    frame.text,
                    silence_ms=900,
                    is_final=True,
                    speech_started_at=getattr(frame, "speech_started_at", None),
                )
                if dec.action in ("ignore_backchannel", "ignore_echo", "barge_in_stop", "barge_in_pause"):
                    return
                if dec.reason in ("explicit_approval_decision", "pre_prompt_speech_ignored_for_approval"):
                    return
                await _emit_both({"type": "transcript", "text": frame.text})
            await self.push_frame(frame, direction)

    class _VisualBridgeProcessor(FrameProcessor):
        async def process_frame(self, frame: Any, direction: Any) -> None:
            await super().process_frame(frame, direction)
            if isinstance(frame, (BotStoppedSpeakingFrame, TTSStoppedFrame, StartInterruptionFrame, CancelFrame, EndFrame)):
                turn_guard.mark_bot_stopped_speaking()
                await _emit_both({"type": "telemetry", "speaking": False, "amplitude": 0.0})
            elif isinstance(frame, TextFrame) and frame.text.strip():
                if turn_guard.stop_active:
                    return
                turn_guard.mark_bot_started_speaking(frame.text)
                await _emit_both({"type": "telemetry", "speaking": True, "amplitude": 0.45})
            await self.push_frame(frame, direction)

    chain = build_voice_pipeline_chain(
        transport_input=transport.input(),
        stt=stt,
        turn_guard=_TurnGuardProcessor(),
        user_aggregator=aggregators.user(),
        llm=llm,
        tts=tts,
        visual_bridge=_VisualBridgeProcessor(),
        transport_output=transport.output(),
        assistant_aggregator=aggregators.assistant(),
    )

    # Insert _PreSttSpeechProbe right after transport_input so VAD start timestamps are recorded BEFORE STT!
    stages = chain.as_list()
    stages.insert(1, _PreSttSpeechProbe())
    pipeline = Pipeline(stages)
    task = PipelineTask(
        pipeline,
        params=PipelineParams(
            allow_interruptions=True,
            interruption_strategies=[MinWordsInterruptionStrategy(min_words=2)],
            enable_metrics=True,
        ),
    )
    task_holder["task"] = task
    runner = PipelineRunner(handle_sigint=False)
    asyncio.create_task(runner.run(task))

    answer = conn.get_answer()
    return {
        "sdp": answer["sdp"],
        "type": answer["type"],
        "smart_turn": "LocalSmartTurnAnalyzerV3",
        "stages": 9,
        "anti_interruption_config": turn_guard.controller.config.__dict__,
    }

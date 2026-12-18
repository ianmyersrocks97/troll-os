"""Wyoming voice bus: pure-Python wire framing + loopback-only TCP services/clients.

Charter §3.2 (Wyoming protocol as the voice bus), §3.6 / principle 3A (audio is P0: in memory only,
never leaves the machine), §3.7 (wake word / STT / TTS on CPU), Step H2 "Wyoming services on 127.0.0.1".
Wyoming has no authentication or encryption by design, so every bind AND every connect is refused
unless the host is loopback (127.0.0.1, localhost, ::1) and a non-loopback host raises PermissionError.

Wire format (wire-compatible with rhasspy/wyoming): one JSON header line terminated by "\\n"
    {"type": T, "data": {...}, "data_length": N?, "payload_length": M?}
followed by N bytes of extra JSON event data (merged over header "data") and M raw payload bytes.

HANDSFREE_LEVEL = "H3": no device contact is needed, and everything runs offline.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional

HANDSFREE_LEVEL = "H3"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_TTS_PORT = 10200
DEFAULT_STT_PORT = 10300
DEFAULT_WAKE_PORT = 10400
MAX_HEADER_BYTES = 1 << 16
MAX_BODY_BYTES = 1 << 26  # 64 MiB: a hostile header must not make us allocate unbounded memory
AUDIO_FORMAT = {"rate": 16000, "width": 2, "channels": 1}
CHUNK_BYTES = 3200  # 100 ms of 16 kHz int16 mono


def validate_loopback_host(host: str) -> str:
    """Charter §3.2: Wyoming has no auth/encryption, so refuse anything but loopback."""
    if not isinstance(host, str) or host.strip().strip("[]").lower() not in LOOPBACK_HOSTS:
        raise PermissionError(f"refusing non-loopback Wyoming host: {host!r}")
    return host.strip().strip("[]")


@dataclass
class WyomingEvent:
    type: str
    data: dict[str, Any] = field(default_factory=dict)
    payload: bytes = b""


def serialize_event(event: WyomingEvent) -> bytes:
    header: dict[str, Any] = {"type": event.type}
    if event.data:
        header["data"] = event.data
    if event.payload:
        header["payload_length"] = len(event.payload)
    return json.dumps(header, separators=(",", ":")).encode("utf-8") + b"\n" + event.payload


async def read_event(reader: asyncio.StreamReader) -> Optional[WyomingEvent]:
    """Next event, or None on clean EOF. Malformed framing raises ValueError."""
    line = await reader.readline()
    if not line:
        return None
    if len(line) > MAX_HEADER_BYTES:
        raise ValueError("wyoming header too large")
    try:
        header = json.loads(line)
        etype = header["type"]
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"malformed wyoming header: {line[:80]!r}") from exc
    if not isinstance(etype, str):
        raise ValueError("wyoming type must be a string")
    data = dict(header.get("data") or {})
    data_len = int(header.get("data_length") or 0)
    payload_len = int(header.get("payload_length") or 0)
    if data_len < 0 or payload_len < 0 or data_len + payload_len > MAX_BODY_BYTES:
        raise ValueError("wyoming body length out of range")
    if data_len:
        data.update(json.loads(await reader.readexactly(data_len)))
    payload = await reader.readexactly(payload_len) if payload_len else b""
    return WyomingEvent(etype, data, payload)


async def write_event(writer: asyncio.StreamWriter, event: WyomingEvent) -> None:
    writer.write(serialize_event(event))
    await writer.drain()


# --------------------------------------------------------------------------- server

# handler(event, session) -> list of reply events. `session` is a per-connection dict (in memory only).
Handler = Callable[[WyomingEvent, dict], Awaitable[list]]


class WyomingServer:
    """Loopback-only asyncio TCP server. port=0 binds an ephemeral port (read .port after start())."""

    def __init__(self, handler: Handler, *, host: str = "127.0.0.1", port: int = 0, name: str = "wyoming"):
        self.host = validate_loopback_host(host)
        self.requested_port = port
        self.handler = handler
        self.name = name
        self.port: Optional[int] = None
        self._server: Optional[asyncio.AbstractServer] = None

    async def start(self) -> "WyomingServer":
        self._server = await asyncio.start_server(self._serve, self.host, self.requested_port)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")
        session: dict = {}
        try:
            if peer and str(peer[0]).split("%")[0] not in LOOPBACK_HOSTS | {"::ffff:127.0.0.1"}:
                return  # defence in depth: never serve a non-loopback peer
            while True:
                event = await read_event(reader)
                if event is None:
                    break
                for reply in await self.handler(event, session):
                    await write_event(writer, reply)
        except (ValueError, asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:  # noqa: BLE001
                pass


def _info(kind: str, name: str) -> WyomingEvent:
    return WyomingEvent("info", {kind: [{"name": name, "installed": True, "local": True,
                                          "description": f"HexGenieOS local {kind} (loopback only)"}]})


def _audio_session(event: WyomingEvent, session: dict) -> bool:
    """Accumulate audio-start/chunk into session['audio'] (BytesIO-free bytearray, in memory). True on audio-stop."""
    if event.type == "audio-start":
        session["audio"] = bytearray()
        session["format"] = {k: event.data.get(k, v) for k, v in AUDIO_FORMAT.items()}
    elif event.type == "audio-chunk":
        session.setdefault("audio", bytearray()).extend(event.payload)
        session.setdefault("format", dict(AUDIO_FORMAT))
    elif event.type == "audio-stop":
        return True
    return False


def make_tts_service(synth: Callable[[str], bytes], *, host="127.0.0.1", port=DEFAULT_TTS_PORT) -> WyomingServer:
    """synth(text) -> raw 16 kHz int16 mono PCM bytes. Handles describe + synthesize."""
    async def handler(event: WyomingEvent, session: dict) -> list:
        if event.type == "describe":
            return [_info("tts", "hexgenie-local-tts")]
        if event.type == "synthesize":
            pcm = await asyncio.get_running_loop().run_in_executor(None, synth, str(event.data.get("text", "")))
            out = [WyomingEvent("audio-start", dict(AUDIO_FORMAT))]
            out += [WyomingEvent("audio-chunk", dict(AUDIO_FORMAT), pcm[i:i + CHUNK_BYTES])
                    for i in range(0, len(pcm), CHUNK_BYTES)]
            return out + [WyomingEvent("audio-stop")]
        return []
    return WyomingServer(handler, host=host, port=port, name="tts")


def make_stt_service(transcribe: Callable[[bytes, int], dict], *, host="127.0.0.1",
                     port=DEFAULT_STT_PORT) -> WyomingServer:
    """transcribe(pcm, rate) -> {"text": ...}. transcribe event + audio-start/chunk/stop -> transcript."""
    async def handler(event: WyomingEvent, session: dict) -> list:
        if event.type == "describe":
            return [_info("asr", "hexgenie-local-stt")]
        if event.type == "transcribe":
            session["language"] = event.data.get("language")
            return []
        if _audio_session(event, session):
            audio = bytes(session.pop("audio", b""))
            rate = int(session.get("format", AUDIO_FORMAT)["rate"])
            result = await asyncio.get_running_loop().run_in_executor(None, transcribe, audio, rate)
            return [WyomingEvent("transcript", {"text": result.get("text", "")})]
        return []
    return WyomingServer(handler, host=host, port=port, name="stt")


def make_wake_service(detect: Callable[[bytes, int], Optional[str]], *, host="127.0.0.1",
                      port=DEFAULT_WAKE_PORT) -> WyomingServer:
    """detect(pcm, rate) -> wake name or None. detect event + audio chunks -> detection / not-detected."""
    async def handler(event: WyomingEvent, session: dict) -> list:
        if event.type == "describe":
            return [_info("wake", "hexgenie-custom-wake")]
        if event.type == "detect":
            return []
        if _audio_session(event, session):
            audio = bytes(session.pop("audio", b""))
            rate = int(session.get("format", AUDIO_FORMAT)["rate"])
            name = await asyncio.get_running_loop().run_in_executor(None, detect, audio, rate)
            return [WyomingEvent("detection", {"name": name})] if name else [WyomingEvent("not-detected")]
        return []
    return WyomingServer(handler, host=host, port=port, name="wake")


# --------------------------------------------------------------------------- client

async def _open(host: str, port: int, timeout: float):
    validate_loopback_host(host)
    return await asyncio.wait_for(asyncio.open_connection(validate_loopback_host(host), port), timeout)


async def _roundtrip(host: str, port: int, events: list, until: tuple, timeout: float = 30.0) -> list:
    """Send events, collect replies until an event type in `until` arrives."""
    reader, writer = await _open(host, port, timeout)
    got: list = []
    try:
        for ev in events:
            await write_event(writer, ev)
        while True:
            ev = await asyncio.wait_for(read_event(reader), timeout)
            if ev is None:
                break
            got.append(ev)
            if ev.type in until:
                break
    finally:
        writer.close()
    return got


async def wyoming_describe(host: str, port: int, timeout: float = 10.0) -> WyomingEvent:
    return (await _roundtrip(host, port, [WyomingEvent("describe")], ("info",), timeout))[-1]


async def wyoming_synthesize(host: str, port: int, text: str, timeout: float = 30.0) -> bytes:
    """Returns the concatenated raw PCM of the audio-chunk payloads."""
    evs = await _roundtrip(host, port, [WyomingEvent("synthesize", {"text": text})], ("audio-stop",), timeout)
    return b"".join(e.payload for e in evs if e.type == "audio-chunk")


def _audio_events(pcm: bytes, rate: int) -> list:
    fmt = {"rate": rate, "width": 2, "channels": 1}
    return ([WyomingEvent("audio-start", fmt)]
            + [WyomingEvent("audio-chunk", fmt, pcm[i:i + CHUNK_BYTES]) for i in range(0, len(pcm), CHUNK_BYTES)]
            + [WyomingEvent("audio-stop")])


async def wyoming_transcribe(host: str, port: int, pcm: bytes, rate: int = 16000, timeout: float = 60.0) -> str:
    evs = await _roundtrip(host, port, [WyomingEvent("transcribe")] + _audio_events(pcm, rate),
                           ("transcript",), timeout)
    return evs[-1].data.get("text", "") if evs and evs[-1].type == "transcript" else ""


async def wyoming_detect(host: str, port: int, pcm: bytes, rate: int = 16000, timeout: float = 30.0) -> Optional[str]:
    evs = await _roundtrip(host, port, [WyomingEvent("detect")] + _audio_events(pcm, rate),
                           ("detection", "not-detected"), timeout)
    return evs[-1].data.get("name") if evs and evs[-1].type == "detection" else None

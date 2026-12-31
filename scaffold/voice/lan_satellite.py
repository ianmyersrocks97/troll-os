"""Authenticated LAN Voice Satellite Pairing & Routing Bridge (Phase 4 #22 TECHO5 Dot).

Charter §3.2 / §3.6 / A9 invariants:
- The underlying Wyoming voice bus (`scaffold/voice/wyoming.py`) stays STRICTLY on loopback
  `127.0.0.1` (unauthenticated Wyoming is never exposed to the LAN).
- Physical LAN/WireGuard satellites pair with a per-device shared secret and sign every frame
  with HMAC-SHA256 + finite timestamp + nonce (anti-replay window 30 s, nonce retention
  2 * window + 2 s, bounded per-satellite nonce cache).
- Explicit LAN/loopback CIDR allowlist (`127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`,
  `192.168.0.0/16`, `::1/128`, `fc00::/7`) — rejects Teredo, documentation/benchmark ranges,
  link-local, CGNAT, and WAN IPs identically across all Python versions.
- Raw audio stays P0 in RAM only (never persisted to disk).
- Voice STOP matches via `scaffold.voice.grammar.match_closed_grammar` + punctuation-stripped
  emergency phrases (`stop`, `halt`, `freeze`, `emergency stop`, `trollie stop`, `please stop`).
  Note: when `Offline Switch` is ON, LAN network ingress is closed (including LAN satellites);
  local/loopback voice and physical STOP remain active.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import math
import re
import time
from dataclasses import asdict, dataclass
from typing import Any

from scaffold.coordinator.desk_live_feed import DESK_CATALOG
from scaffold.voice.grammar import match_closed_grammar
from scaffold.voice.wyoming import WyomingEvent, validate_loopback_host

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

_SAT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,47}$")
_PUNCT_RE = re.compile(r"[^a-z0-9\s]+")
_EXTRA_STOP_PHRASES = frozenset({
    "stop", "stop all", "emergency stop", "halt", "freeze", "trollie stop", "please stop",
})
_LAN_NETS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "::1/128", "fc00::/7")
)
MAX_AUDIO_FRAME_BYTES = 1 << 20  # 1 MiB per utterance frame in RAM
REPLAY_WINDOW_S = 30.0
NONCE_RETENTION_S = REPLAY_WINDOW_S * 2 + 2.0
MAX_NONCES_PER_SATELLITE = 2048


def is_voice_stop_phrase(transcript: str) -> bool:
    """Return True if a spoken transcript (including STT punctuation) requests STOP."""
    raw = str(transcript or "").strip()
    if not raw:
        return False
    m = match_closed_grammar(raw)
    if m is not None and m.command == "stop":
        return True
    norm = " ".join(_PUNCT_RE.sub(" ", raw.lower()).split())
    return norm in _EXTRA_STOP_PHRASES


def validate_lan_peer_ip(peer_ip: str) -> str:
    """Allow ONLY explicit loopback, RFC 1918 IPv4, or IPv6 ULA (`fc00::/7`) peers."""
    try:
        addr = ipaddress.ip_address(str(peer_ip or "").strip())
    except ValueError as exc:
        raise ValueError(f"invalid satellite peer IP: {peer_ip!r}") from exc
    if addr.is_link_local or addr.is_multicast or addr.is_unspecified:
        raise PermissionError(f"satellite peer IP {addr} is forbidden (link-local/multicast/reserved)")
    if not any(addr in net for net in _LAN_NETS):
        raise PermissionError(f"Charter P0: WAN/public or non-LAN satellite IP {addr} is forbidden; RFC 1918/ULA/loopback only")
    return str(addr)


def sign_satellite_frame(
    *,
    satellite_id: str,
    secret: str,
    timestamp: float,
    nonce: str,
    payload_bytes: bytes,
) -> str:
    """Compute HMAC-SHA256 signature over `(satellite_id, timestamp, nonce, sha256(payload))`."""
    body_hash = hashlib.sha256(payload_bytes).hexdigest()
    msg = f"{satellite_id}|{int(round(timestamp))}|{nonce}|{body_hash}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class SatelliteRegistration:
    satellite_id: str
    room_label: str
    default_desk: str
    allowed_peer_ip: str
    wyoming_host: str = "127.0.0.1"
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class LanVoiceSatelliteHub:
    """Authenticated LAN/WireGuard edge gate bridging paired room satellites to loopback Wyoming."""

    def __init__(self, *, clock: Any = time.time, wyoming_host: str = "127.0.0.1") -> None:
        self._clock = clock
        self.wyoming_host = validate_loopback_host(wyoming_host)
        self._satellites: dict[str, tuple[SatelliteRegistration, bytes]] = {}
        self._seen_nonces: dict[str, dict[str, float]] = {}

    def pair_satellite(
        self,
        *,
        satellite_id: str,
        room_label: str,
        secret: str,
        allowed_peer_ip: str,
        default_desk: str = "omni_terminal",
        enabled: bool = True,
    ) -> SatelliteRegistration:
        sid = str(satellite_id or "").strip().lower()
        if not _SAT_ID_RE.fullmatch(sid):
            raise ValueError(f"invalid satellite_id: {satellite_id!r}")
        if not secret or len(secret) < 16:
            raise ValueError("satellite pairing secret must be at least 16 characters")
        if default_desk not in DESK_CATALOG:
            raise ValueError(f"unknown default_desk: {default_desk!r}")
        clean_ip = validate_lan_peer_ip(allowed_peer_ip)
        reg = SatelliteRegistration(
            satellite_id=sid,
            room_label=" ".join(str(room_label or sid).split())[:64],
            default_desk=default_desk,
            allowed_peer_ip=clean_ip,
            wyoming_host=self.wyoming_host,
            enabled=bool(enabled),
        )
        self._satellites[sid] = (reg, secret.encode("utf-8"))
        return reg

    def list_satellites(self) -> list[dict[str, Any]]:
        return [reg.to_dict() for reg, _ in self._satellites.values()]

    def _prune_nonces(self, sid: str, now: float) -> dict[str, float]:
        bucket = self._seen_nonces.setdefault(sid, {})
        cutoff = now - NONCE_RETENTION_S
        stale = [n for n, ts in bucket.items() if ts < cutoff]
        for n in stale:
            del bucket[n]
        return bucket

    def verify_and_wrap_audio(
        self,
        *,
        satellite_id: str,
        peer_ip: str,
        timestamp: Any,
        nonce: str,
        signature: str,
        pcm_audio: bytes,
        stopped: bool = False,
        offline_switch: bool = False,
    ) -> dict[str, Any]:
        """Authenticate an incoming satellite PCM frame and wrap it as a loopback WyomingEvent (RAM-only)."""
        clean_ip = validate_lan_peer_ip(peer_ip)
        if offline_switch and clean_ip not in ("127.0.0.1", "::1"):
            return {"ok": False, "status": 423, "error": "Offline Switch is ON; LAN satellites paused"}
        if not isinstance(pcm_audio, (bytes, bytearray)) or len(pcm_audio) == 0 or len(pcm_audio) > MAX_AUDIO_FRAME_BYTES:
            return {"ok": False, "status": 413, "error": "audio frame empty or exceeds 1 MiB RAM cap"}

        try:
            ts_val = float(timestamp)
            if not math.isfinite(ts_val) or abs(ts_val) > 1e12:
                raise ValueError("non-finite timestamp")
        except (TypeError, ValueError, OverflowError):
            return {"ok": False, "status": 400, "error": "invalid timestamp"}

        entry = self._satellites.get(satellite_id)
        if entry is None:
            return {"ok": False, "status": 401, "error": "unknown satellite_id"}
        reg, secret_bytes = entry
        if not reg.enabled:
            return {"ok": False, "status": 403, "error": "satellite disabled"}
        if clean_ip != reg.allowed_peer_ip:
            return {"ok": False, "status": 403, "error": "peer IP does not match paired satellite"}

        now = float(self._clock())
        if abs(now - ts_val) > REPLAY_WINDOW_S:
            return {"ok": False, "status": 401, "error": "timestamp outside replay window"}
        clean_nonce = str(nonce or "").strip()
        if not clean_nonce or len(clean_nonce) > 64:
            return {"ok": False, "status": 400, "error": "invalid nonce"}

        bucket = self._prune_nonces(satellite_id, now)
        if clean_nonce in bucket:
            return {"ok": False, "status": 409, "error": "replayed satellite frame"}
        if len(bucket) >= MAX_NONCES_PER_SATELLITE:
            return {"ok": False, "status": 429, "error": "satellite nonce rate cap exceeded"}

        expected = sign_satellite_frame(
            satellite_id=satellite_id,
            secret=secret_bytes.decode("utf-8"),
            timestamp=ts_val,
            nonce=clean_nonce,
            payload_bytes=bytes(pcm_audio),
        ).encode("utf-8")
        if not hmac.compare_digest(str(signature or "").encode("utf-8", errors="replace"), expected):
            return {"ok": False, "status": 401, "error": "invalid HMAC signature"}

        bucket[clean_nonce] = now
        ev = WyomingEvent(
            type="audio-chunk",
            data={
                "rate": 16000,
                "width": 2,
                "channels": 1,
                "satellite_id": reg.satellite_id,
                "room": reg.room_label,
                "default_desk": reg.default_desk,
                "stop_only_mode": bool(stopped),
            },
            payload=bytes(pcm_audio),
        )
        return {
            "ok": True,
            "status": 200,
            "wyoming_target": self.wyoming_host,
            "ram_only": True,
            "stop_only_mode": bool(stopped),
            "event": ev,
        }

    def route_transcript(
        self,
        *,
        satellite_id: str,
        transcript: str,
        risk_tier: int | None = None,
        stopped: bool = False,
    ) -> dict[str, Any]:
        """Route a transcribed satellite utterance enforcing Charter voice-STOP and A9 T2 escalation."""
        entry = self._satellites.get(satellite_id)
        if entry is None:
            return {"ok": False, "status": 401, "error": "unknown satellite_id"}
        reg, _ = entry
        if not reg.enabled:
            return {"ok": False, "status": 403, "error": "satellite disabled"}
        clean = " ".join(str(transcript or "").strip().split())
        if not clean:
            return {"ok": False, "status": 400, "error": "empty transcript"}

        # Charter voice-STOP guarantee: punctuated STT STOP phrases ALWAYS trigger STOP!
        if is_voice_stop_phrase(clean):
            return {
                "ok": True,
                "status": 200,
                "action": "latch_stop",
                "satellite_id": reg.satellite_id,
                "desk_id": reg.default_desk,
            }

        if stopped:
            return {"ok": False, "status": 423, "error": "STOP is latched; only STOP commands accepted"}

        # Fail closed on missing or non-integer/out-of-range risk_tier
        if isinstance(risk_tier, bool) or not isinstance(risk_tier, int) or risk_tier not in (0, 1, 2, 3):
            return {"ok": False, "status": 400, "error": "risk_tier must be an integer in 0..3"}

        if risk_tier >= 2:
            return {
                "ok": False,
                "status": 403,
                "verdict": "ESCALATE",
                "error": "A9: T2/T3 actions from a voice satellite require keyboard or pointer confirmation",
                "desk_id": reg.default_desk,
            }

        return {
            "ok": True,
            "status": 200,
            "action": "dispatch_intent",
            "satellite_id": reg.satellite_id,
            "room": reg.room_label,
            "desk_id": reg.default_desk,
            "risk_tier": risk_tier,
        }

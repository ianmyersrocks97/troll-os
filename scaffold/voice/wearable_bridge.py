"""Edge Voice + Vision Wearable Session Bridge (Phase 4 #21 VisionClaude pattern).

Charter P0 / Voice-STOP / Offline Switch / Sensor Kill-Switch invariants:
- Ephemeral RAM-only by default (`retention_s = 0`).
- Requires explicit per-sensor consent (`camera_enabled`, `mic_enabled`), paired RFC 1918/loopback
  device token, honors `offline_switch` (`423` for non-loopback peers), and halts instantaneously
  on `STOP` or `sensor_kill_switch`.
- Voice STOP phrases (`"Stop."`, `"STOP!"`, `"emergency stop"`, etc.) are checked right after
  token + IP authentication (before mic-consent check!) and immediately trigger `latch_stop`
  plus `kill_all_sensors()`.
- Local inference target is strictly loopback (rejecting backslashes and userinfo!).
"""
from __future__ import annotations

import hmac
import re
import time
import urllib.parse
from dataclasses import asdict, dataclass
from typing import Any

from scaffold.voice.lan_satellite import is_voice_stop_phrase, validate_lan_peer_ip

HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P0"

_DEV_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,47}$")
_LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})
_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_WEARABLE_FRAME_BYTES = 2 << 20  # 2 MiB max per edge frame


def validate_vision_endpoint(url: str) -> str:
    clean = str(url or "").strip()
    if "\\" in clean:
        raise ValueError(f"Charter P0: backslashes forbidden in wearable vision endpoint: {url!r}")
    parsed = urllib.parse.urlparse(clean)
    _ = parsed.port
    if parsed.username or parsed.password:
        raise ValueError(f"Charter P0: userinfo forbidden in wearable vision endpoint: {url!r}")
    if parsed.scheme not in ("http", "https") or (parsed.hostname or "").lower() not in _LOOPBACK:
        raise ValueError(f"Charter P0: wearable vision endpoint must be loopback only, got {url!r}")
    return clean.rstrip("/")


@dataclass
class WearableDevice:
    device_id: str
    label: str
    allowed_peer_ip: str
    camera_enabled: bool = False
    mic_enabled: bool = False
    retention_s: int = 0  # P0 default: strictly ephemeral RAM-only

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class EdgeWearableBridge:
    """P0-safe paired edge wearable (glasses/pendant) voice+vision intake for local VLMs."""

    def __init__(
        self,
        *,
        vision_endpoint: str = "http://127.0.0.1:8080/v1/chat/completions",
        vision_model: str = "qwen3.5-4b",
    ) -> None:
        self.vision_endpoint = validate_vision_endpoint(vision_endpoint)
        self.vision_model = str(vision_model).strip()
        self._devices: dict[str, tuple[WearableDevice, bytes]] = {}

    def pair_device(
        self,
        *,
        device_id: str,
        label: str,
        token: str,
        allowed_peer_ip: str,
        camera_enabled: bool = False,
        mic_enabled: bool = False,
    ) -> WearableDevice:
        did = str(device_id or "").strip().lower()
        if not _DEV_ID_RE.fullmatch(did):
            raise ValueError(f"invalid device_id: {device_id!r}")
        if not token or len(token) < 16:
            raise ValueError("wearable pairing token must be at least 16 characters")
        clean_ip = validate_lan_peer_ip(allowed_peer_ip)
        dev = WearableDevice(
            device_id=did,
            label=" ".join(str(label or did).split())[:64],
            allowed_peer_ip=clean_ip,
            camera_enabled=bool(camera_enabled),
            mic_enabled=bool(mic_enabled),
            retention_s=0,
        )
        self._devices[did] = (dev, token.encode("utf-8"))
        return dev

    def kill_all_sensors(self) -> int:
        """Instant sensor kill switch: disables camera and mic on all paired wearables."""
        count = 0
        for dev, _ in self._devices.values():
            if dev.camera_enabled or dev.mic_enabled:
                dev.camera_enabled = False
                dev.mic_enabled = False
                count += 1
        return count

    def submit_turn(
        self,
        *,
        device_id: str,
        token: str,
        peer_ip: str,
        transcript: str = "",
        image_bytes: bytes = b"",
        stopped: bool = False,
        sensor_kill_switch: bool = False,
        offline_switch: bool = False,
    ) -> dict[str, Any]:
        """Validate a wearable voice+vision turn and produce an ephemeral local VLM request packet."""
        clean_ip = validate_lan_peer_ip(peer_ip)
        if offline_switch and clean_ip not in ("127.0.0.1", "::1"):
            return {"ok": False, "status": 423, "error": "Offline Switch is ON; LAN wearables paused"}

        entry = self._devices.get(device_id)
        if entry is None:
            return {"ok": False, "status": 401, "error": "unknown wearable device_id"}
        dev, tok_bytes = entry
        if not hmac.compare_digest(str(token or "").encode("utf-8", errors="replace"), tok_bytes):
            return {"ok": False, "status": 401, "error": "invalid wearable token"}
        if clean_ip != dev.allowed_peer_ip:
            return {"ok": False, "status": 403, "error": "wearable peer IP mismatch"}

        clean_text = " ".join(str(transcript or "").split())[:1000]
        # Voice STOP always works after device auth+IP check, even if mic consent or STOP latch is set!
        if clean_text and is_voice_stop_phrase(clean_text):
            self.kill_all_sensors()
            return {
                "ok": True,
                "status": 200,
                "action": "latch_stop",
                "device_id": dev.device_id,
                "sensors_killed": True,
            }

        if stopped or sensor_kill_switch:
            self.kill_all_sensors()
            return {"ok": False, "status": 423, "error": "STOP or sensor kill switch active; wearable sensors halted"}

        if clean_text and not dev.mic_enabled:
            return {"ok": False, "status": 403, "error": "wearable microphone consent is off"}

        has_image = bool(image_bytes)
        if has_image:
            if not dev.camera_enabled:
                return {"ok": False, "status": 403, "error": "wearable camera consent is off"}
            if len(image_bytes) > MAX_WEARABLE_FRAME_BYTES:
                return {"ok": False, "status": 413, "error": "wearable image exceeds 2 MiB cap"}
            if not (image_bytes.startswith(_JPEG_MAGIC) or image_bytes.startswith(_PNG_MAGIC)):
                return {"ok": False, "status": 415, "error": "wearable image must be JPEG or PNG"}

        if not clean_text and not has_image:
            return {"ok": False, "status": 400, "error": "empty wearable turn"}

        return {
            "ok": True,
            "status": 200,
            "action": "vision_turn",
            "device_id": dev.device_id,
            "target_endpoint": self.vision_endpoint,
            "target_model": self.vision_model,
            "ephemeral_ram_only": dev.retention_s == 0,
            "has_image": has_image,
            "image_bytes_len": len(image_bytes),
            "transcript": clean_text,
            "received_at": round(time.time(), 3),
        }

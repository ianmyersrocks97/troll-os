"""Opt-in, disabled-by-default OD14 LAN & mDNS policy gate for HIVE v4 device mesh.

Charter §12 annotations:
- HANDSFREE_LEVEL = "H0" (pure policy & authorization gate; opens zero sockets)
- DATA_CLASS_MAX = "P1" (paired-device transport metadata only; never exposes model ports)
- Loopback-only by default (``lan_enabled=False``, ``mdns_enabled=False``).
- Wildcard binds (``0.0.0.0``, ``::``), public routable IPs, multicast, link-local, and model-server
  ports (``8080/8081/1234/11434/4000``) are unconditionally refused even when ``lan_enabled=True``.
- mDNS requires both ``lan_enabled=True`` AND a non-loopback private bind host, and never broadcasts
  hostnames, usernames, GPU/VRAM/RAM specs, OS info, or model names.
- Physical multi-device LAN/mDNS testing remains NOT_RUN (``hardware_tested=False``).
"""
from __future__ import annotations

import hashlib
import ipaddress
import os
import re
from dataclasses import dataclass
from typing import Any, Mapping

try:
    from scaffold.v4_runtime.device_mesh import DeviceMeshStore, StopLatchedError
except ImportError:  # pragma: no cover - direct script fallback
    from v4_runtime.device_mesh import DeviceMeshStore, StopLatchedError  # type: ignore

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"
HARDWARE_TESTED = False
HARDWARE_NOTE = "software LAN/mDNS policy verified offline; physical multi-device LAN/mDNS tests NOT_RUN"

MODEL_SERVER_PORTS = frozenset({8080, 8081, 1234, 11434, 4000})
UNTRUSTED_IDENTITY_HEADERS = frozenset(
    {
        "tailscale-user-login",
        "tailscale-user-name",
        "tailscale-user-profile-pic",
        "x-forwarded-user",
        "x-remote-user",
        "x-forwarded-for",
        "x-real-ip",
    }
)

_TAILSCALE_CGNAT = ipaddress.ip_network("100.64.0.0/10")
_RFC1918_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)
_ULA_V6 = ipaddress.ip_network("fc00::/7")
_PUBKEY_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_CTRL_OR_WS_RE = re.compile(r"[\x00-\x1f\x7f\s]")


@dataclass(frozen=True)
class MeshLanConfig:
    lan_enabled: bool = False
    bind_host: str = "127.0.0.1"
    mdns_enabled: bool = False
    port: int = 8765

    def __post_init__(self) -> None:
        if type(self.lan_enabled) is not bool:
            raise ValueError(f"lan_enabled must be bool (got {self.lan_enabled!r})")
        if type(self.mdns_enabled) is not bool:
            raise ValueError(f"mdns_enabled must be bool (got {self.mdns_enabled!r})")
        validate_mesh_bind_host(self.bind_host, lan_enabled=self.lan_enabled)
        _validate_port(self.port)


def _parse_bool_flag(raw: str | None, name: str, *, default: bool = False) -> bool:
    if raw is None:
        return default
    norm = raw.strip().lower()
    if norm == "":
        return default
    if norm in ("1", "true"):
        return True
    if norm in ("0", "false"):
        return False
    raise ValueError(f"{name} must be '0', '1', 'true', or 'false' (got {raw!r})")


def _is_private_lan_ip(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(addr, ipaddress.IPv4Address):
        return any(addr in net for net in _RFC1918_NETS) or (addr in _TAILSCALE_CGNAT)
    if addr.ipv4_mapped is not None:
        return _is_private_lan_ip(addr.ipv4_mapped)
    return addr in _ULA_V6


def _is_loopback_ip(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped.is_loopback
    return addr.is_loopback


def _is_loopback_host(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return _is_loopback_ip(ipaddress.ip_address(host))
    except ValueError:
        return False


def validate_mesh_bind_host(host: str, *, lan_enabled: bool = False) -> str:
    """Validate bind host under OD14: loopback by default; private RFC1918/Tailscale/ULA only if opted in."""
    if type(lan_enabled) is not bool:
        raise ValueError(f"lan_enabled must be bool (got {lan_enabled!r})")
    if not isinstance(host, str) or not host or _CTRL_OR_WS_RE.search(host):
        raise PermissionError(f"OD14: invalid mesh bind host {host!r}")
    if host.lower() == "localhost":
        return "localhost"
    try:
        addr = ipaddress.ip_address(host)
    except ValueError as exc:
        raise PermissionError(f"OD14: mesh bind host must be an IP literal or 'localhost' (got {host!r})") from exc
    if addr.is_unspecified or addr.is_multicast or addr.is_link_local:
        raise PermissionError(f"OD14: wildcard, multicast, or link-local bind host refused: {host!r}")
    if isinstance(addr, ipaddress.IPv4Address) and str(addr) == "255.255.255.255":
        raise PermissionError(f"OD14: broadcast bind host refused: {host!r}")
    # Check loopback BEFORE is_reserved (Python marks ::/8, which contains ::1, as reserved).
    if _is_loopback_ip(addr):
        return str(addr)
    if addr.is_reserved:
        raise PermissionError(f"OD14: reserved bind host refused: {host!r}")
    if not lan_enabled:
        raise PermissionError(f"OD14: non-loopback bind host {host!r} refused while HIVE_MESH_LAN_ENABLED is off")
    if not _is_private_lan_ip(addr):
        raise PermissionError(f"OD14: public/non-private bind host refused even when LAN enabled: {host!r}")
    return str(addr)


def _validate_port(port: Any) -> int:
    if isinstance(port, bool) or not isinstance(port, int):
        raise ValueError(f"HIVE_MESH_PORT must be an integer (got {port!r})")
    if port < 1024 or port > 65535:
        raise ValueError(f"HIVE_MESH_PORT must be in 1024..65535 (got {port})")
    if port in MODEL_SERVER_PORTS:
        raise PermissionError(f"OD14: refusing model-server port {port} for mesh listener")
    return port


def load_mesh_lan_config(
    env: Mapping[str, str] | None = None,
    *,
    default_port: int = 8765,
) -> MeshLanConfig:
    """Load and validate OD14 mesh LAN config from environment (defaults strictly to loopback-only)."""
    source = os.environ if env is None else env
    lan_enabled = _parse_bool_flag(source.get("HIVE_MESH_LAN_ENABLED"), "HIVE_MESH_LAN_ENABLED", default=False)
    mdns_enabled = _parse_bool_flag(source.get("HIVE_MESH_MDNS_ENABLED"), "HIVE_MESH_MDNS_ENABLED", default=False)
    if mdns_enabled and not lan_enabled:
        raise PermissionError("OD14: HIVE_MESH_MDNS_ENABLED requires HIVE_MESH_LAN_ENABLED=1")
    raw_host = source.get("HIVE_MESH_BIND_HOST")
    bind_host = validate_mesh_bind_host(
        "127.0.0.1" if raw_host is None or raw_host == "" else raw_host,
        lan_enabled=lan_enabled,
    )
    if mdns_enabled and _is_loopback_host(bind_host):
        raise PermissionError("OD14: HIVE_MESH_MDNS_ENABLED requires a non-loopback private bind host")
    raw_port = source.get("HIVE_MESH_PORT")
    if raw_port is None or raw_port.strip() == "":
        port_val = default_port
    else:
        try:
            port_val = int(raw_port.strip())
        except ValueError as exc:
            raise ValueError(f"HIVE_MESH_PORT must be an integer (got {raw_port!r})") from exc
    port = _validate_port(port_val)
    return MeshLanConfig(
        lan_enabled=lan_enabled,
        bind_host=bind_host,
        mdns_enabled=mdns_enabled,
        port=port,
    )


def build_mdns_txt_record(*, config: MeshLanConfig, coordinator_pubkey_hex: str) -> dict[str, str]:
    """Build a minimal privacy-preserving mDNS TXT record (no hostname, GPU, RAM, OS, or model info)."""
    if not config.lan_enabled or not config.mdns_enabled:
        raise PermissionError("OD14: mDNS advertisement disabled (requires lan_enabled and mdns_enabled)")
    validate_mesh_bind_host(config.bind_host, lan_enabled=config.lan_enabled)
    if _is_loopback_host(config.bind_host):
        raise PermissionError("OD14: mDNS advertisement refused on loopback bind host")
    _validate_port(config.port)
    if not isinstance(coordinator_pubkey_hex, str) or not _PUBKEY_HEX_RE.fullmatch(coordinator_pubkey_hex.strip().lower()):
        raise ValueError("coordinator_pubkey_hex must be a 64-character hex Ed25519 public key")
    key_bytes = bytes.fromhex(coordinator_pubkey_hex.strip().lower())
    mesh_fp = hashlib.sha256(b"hive.v4.mdns-fp\x00" + key_bytes).hexdigest()[:16]
    return {
        "proto": "hive-v4",
        "port": str(config.port),
        "auth": "ed25519-pair-required",
        "mesh_fp": mesh_fp,
    }


def authorize_lan_mesh_request(
    store: DeviceMeshStore,
    *,
    config: MeshLanConfig,
    peer_ip: str,
    target_port: int,
    method: str,
    path: str,
    body_bytes: bytes,
    device_id: str,
    nonce: str,
    ts: float,
    signature_hex: str,
    body_sha256: str | None = None,
    headers: Mapping[str, str] | None = None,
    now_ts: float | None = None,
    stop_latched: bool = False,
) -> dict[str, Any]:
    """Authorize a mesh request under OD14 LAN policy and Ed25519 paired-device verification."""
    if stop_latched:
        raise StopLatchedError("OD14: request refused while STOP is latched")
    if isinstance(target_port, bool) or not isinstance(target_port, int):
        raise ValueError(f"invalid target_port: {target_port!r}")
    if target_port in MODEL_SERVER_PORTS:
        raise PermissionError(f"OD14: refusing remote request targeting model-server port {target_port}")
    if target_port != config.port:
        raise PermissionError(f"OD14: target_port {target_port} does not match configured mesh port {config.port}")
    if not isinstance(peer_ip, str) or not peer_ip or _CTRL_OR_WS_RE.search(peer_ip):
        raise PermissionError(f"OD14: invalid peer_ip {peer_ip!r}")
    try:
        addr = ipaddress.ip_address(peer_ip)
    except ValueError as exc:
        raise PermissionError(f"OD14: invalid peer_ip {peer_ip!r}") from exc
    if addr.is_unspecified or addr.is_multicast or addr.is_link_local:
        raise PermissionError(f"OD14: disallowed peer_ip {peer_ip!r}")
    # Check loopback BEFORE is_reserved (Python marks ::/8, which contains ::1, as reserved).
    if not _is_loopback_ip(addr):
        if addr.is_reserved:
            raise PermissionError(f"OD14: reserved peer_ip refused: {peer_ip!r}")
        if not config.lan_enabled:
            raise PermissionError("OD14: LAN mesh access is disabled")
        if not _is_private_lan_ip(addr):
            raise PermissionError(f"OD14: public/non-private peer_ip refused: {peer_ip!r}")

    ignored_untrusted = sorted(
        str(k) for k in (headers or {}) if str(k).lower() in UNTRUSTED_IDENTITY_HEADERS
    )
    digest = body_sha256 if body_sha256 is not None else hashlib.sha256(body_bytes).hexdigest()
    req_envelope = {
        "device_id": device_id,
        "method": method,
        "path": path,
        "body_sha256": digest,
        "nonce": nonce,
        "ts": ts,
        "signature_hex": signature_hex,
    }
    verified = store.verify_device_request(
        req_envelope,
        body=body_bytes,
        headers=dict(headers) if headers is not None else None,
        target_port=target_port,
        now_ts=now_ts,
    )
    return {
        **verified,
        "peer_ip": str(addr),
        "lan_enabled": config.lan_enabled,
        "untrusted_identity_headers_ignored": ignored_untrusted,
        "hardware_tested": HARDWARE_TESTED,
        "hardware_note": HARDWARE_NOTE,
    }


def policy_snapshot(config: MeshLanConfig) -> dict[str, Any]:
    """Return a JSON-safe read-only snapshot of the active OD14 mesh LAN policy."""
    return {
        "lan_enabled": bool(config.lan_enabled),
        "mdns_enabled": bool(config.mdns_enabled),
        "bind_host": str(config.bind_host),
        "port": int(config.port),
        "blocked_model_ports": sorted(MODEL_SERVER_PORTS),
        "requires_ed25519_pairing": True,
        "wildcard_bind_allowed": False,
        "hardware_tested": HARDWARE_TESTED,
        "hardware_note": HARDWARE_NOTE,
    }


__all__ = [
    "DATA_CLASS_MAX",
    "HANDSFREE_LEVEL",
    "HARDWARE_NOTE",
    "HARDWARE_TESTED",
    "MODEL_SERVER_PORTS",
    "MeshLanConfig",
    "UNTRUSTED_IDENTITY_HEADERS",
    "authorize_lan_mesh_request",
    "build_mdns_txt_record",
    "load_mesh_lan_config",
    "policy_snapshot",
    "validate_mesh_bind_host",
]

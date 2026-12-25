"""Hardened, client-only signed mesh node agent (opens ZERO listening sockets).

Charter §12 annotations:
- HANDSFREE_LEVEL = "H0"
- DATA_CLASS_MAX = "P1"
- Replaces the raw blueprint's unauthenticated ``0.0.0.0``/mDNS ``hive_agent.py``.
- Outbound-only to validated loopback (default) or opt-in private RFC1918/Tailscale/ULA
  Coordinator URLs. Never follows HTTP redirects, never targets model-server ports
  (``8080/8081/1234/11434/4000``), and stores Ed25519 keys with strict ``0600`` / symlink
  and Windows junction refusal.
- Physical multi-device hardware remains NOT_RUN (``HARDWARE_TESTED = False``).
"""
from __future__ import annotations

import argparse
import os
import re
import secrets
import stat
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Sequence

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

try:
    from scaffold.v4_governance.trust_ladder import Ed25519Signer
    from scaffold.v4_runtime.device_mesh import (
        DEFAULT_REPORT_TTL_S,
        DOMAIN_DEVICE_PAIR,
        _reject_links,
        _require_nonempty_str,
        collect_local_host_report,
        sign_node_report,
    )
    from scaffold.v4_runtime.mesh_lan_gate import MODEL_SERVER_PORTS, validate_mesh_bind_host
    from scaffold.v4_runtime.node_capability import validate_report_payload
except ImportError:  # pragma: no cover - direct script fallback
    from v4_governance.trust_ladder import Ed25519Signer  # type: ignore
    from v4_runtime.device_mesh import (  # type: ignore
        DEFAULT_REPORT_TTL_S,
        DOMAIN_DEVICE_PAIR,
        _reject_links,
        _require_nonempty_str,
        collect_local_host_report,
        sign_node_report,
    )
    from v4_runtime.mesh_lan_gate import MODEL_SERVER_PORTS, validate_mesh_bind_host  # type: ignore
    from v4_runtime.node_capability import validate_report_payload  # type: ignore

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"
HARDWARE_TESTED = False
HARDWARE_NOTE = "software client protocol verified over local transport; physical multi-device hardware NOT_RUN"

_CTRL_OR_WS_RE = re.compile(r"[\x00-\x1f\x7f\s]")
_KEY_BYTES_LEN = 32
TransportFn = Callable[[str, str, dict[str, str], dict[str, Any] | None], tuple[int, dict[str, Any]]]


def validate_coordinator_url(url: str, *, allow_private_lan: bool = False) -> str:
    """Validate an outbound Coordinator URL under OD14 (no redirects, no model ports, no wildcards/public IPs)."""
    if type(allow_private_lan) is not bool:
        raise ValueError("allow_private_lan must be a boolean")
    if not isinstance(url, str) or not url or _CTRL_OR_WS_RE.search(url):
        raise ValueError("invalid coordinator URL (empty, non-string, or contains whitespace/control characters)")
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError as exc:
        raise ValueError("malformed coordinator URL") from exc
    if parts.scheme not in ("http", "https"):
        raise ValueError("coordinator URL scheme must be http or https")
    if parts.username is not None or parts.password is not None or "@" in (parts.netloc or ""):
        raise ValueError("coordinator URL must not include userinfo credentials")
    if parts.query or parts.fragment:
        raise ValueError("coordinator URL must not include query or fragment")
    if parts.path not in ("", "/"):
        raise ValueError("coordinator URL must not include a path")
    host = parts.hostname
    if not host:
        raise ValueError("coordinator URL missing hostname")
    try:
        validated_host = validate_mesh_bind_host(host, lan_enabled=allow_private_lan)
    except PermissionError as exc:
        raise PermissionError("OD14: coordinator host is not allowed under current LAN policy") from exc
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError("invalid port in coordinator URL") from exc
    effective_port = port if port is not None else (443 if parts.scheme == "https" else 80)
    if not (1 <= effective_port <= 65535):
        raise ValueError(f"port out of range: {effective_port}")
    if effective_port in MODEL_SERVER_PORTS:
        raise PermissionError(f"OD14: refusing model-server port {effective_port} as coordinator URL")
    host_fmt = f"[{validated_host}]" if ":" in validated_host else validated_host
    return f"{parts.scheme}://{host_fmt}:{effective_port}"


def _clean_token(token: str) -> str:
    if not isinstance(token, str) or not token or _CTRL_OR_WS_RE.search(token):
        raise ValueError("coordinator token must be a non-empty string without whitespace or control characters")
    try:
        token.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError("coordinator token must be pure ASCII") from exc
    return token


def _is_posix() -> bool:
    return os.name != "nt"


def _check_key_permissions(target: Path) -> None:
    if _is_posix():
        mode = stat.S_IMODE(target.stat().st_mode)
        if mode & 0o077 != 0:
            raise PermissionError(f"device key file permissions too open ({oct(mode)}); expected 0600")


def load_or_create_device_key(key_path: str | Path) -> tuple[Ed25519Signer, str]:
    """Load or atomically create a 32-byte raw Ed25519 private key (refusing symlinks & junctions)."""
    def _load_existing(p: Path) -> Ed25519PrivateKey:
        _reject_links(p)
        if not p.is_file():
            raise ValueError(f"device key path is not a regular file: {p}")
        _check_key_permissions(p)
        raw = p.read_bytes()
        if len(raw) != _KEY_BYTES_LEN:
            raise ValueError(f"device key file must be exactly {_KEY_BYTES_LEN} bytes (got {len(raw)})")
        return Ed25519PrivateKey.from_private_bytes(raw)

    target = _reject_links(key_path)
    if target.exists():
        priv = _load_existing(target)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        _reject_links(target.parent)
        priv = Ed25519PrivateKey.generate()
        seed = priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
        tmp = target.parent / f".{target.name}.{os.getpid()}.{secrets.token_hex(8)}.part"
        _reject_links(tmp)
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                if _is_posix():
                    os.fchmod(f.fileno(), 0o600)
                f.write(seed)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(tmp, target)
            except FileExistsError:
                priv = _load_existing(target)
        finally:
            tmp.unlink(missing_ok=True)
    signer = Ed25519Signer(priv)
    return signer, signer.verifier.public_bytes.hex()


class MeshNodeClient:
    """Outbound-only signed HIVE v4 mesh client (zero listening sockets)."""

    def __init__(
        self,
        base_url: str,
        *,
        token: str,
        device_id: str,
        key_path: str | Path,
        allow_private_lan: bool = False,
        transport: TransportFn | None = None,
        timeout_s: float = 10.0,
        gpu_reader: Callable[[], dict[str, Any] | None] | None = None,
        psutil_mod: Any = None,
    ) -> None:
        self.base_url = validate_coordinator_url(base_url, allow_private_lan=allow_private_lan)
        self._token = _clean_token(token)
        self.device_id = _require_nonempty_str(device_id, "device_id")
        self.key_path = Path(key_path)
        self._signer, self.pubkey_hex = load_or_create_device_key(self.key_path)
        self._transport = transport
        self._timeout_s = float(timeout_s)
        self._gpu_reader = gpu_reader
        self._psutil_mod = psutil_mod

    def _headers(self) -> dict[str, str]:
        return {"X-HG-Token": self._token, "Content-Type": "application/json"}

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
        hdrs = self._headers()
        if self._transport is not None:
            return self._transport(method, path, hdrs, body)
        import httpx

        with httpx.Client(
            base_url=self.base_url,
            timeout=self._timeout_s,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            resp = client.request(method, path, headers=hdrs, json=body)
            try:
                data = resp.json()
            except ValueError:
                data = {"detail": resp.text[:240]}
            return resp.status_code, data if isinstance(data, dict) else {"data": data}

    def pair_with_challenge(self, challenge_id: str, nonce: str) -> tuple[int, dict[str, Any]]:
        cid = _require_nonempty_str(challenge_id, "challenge_id")
        nc = _require_nonempty_str(nonce, "nonce")
        sig = self._signer.sign(
            DOMAIN_DEVICE_PAIR,
            {"challenge_id": cid, "device_id": self.device_id, "nonce": nc},
        )
        return self._request(
            "POST",
            "/api/v4/mesh/pair/confirm",
            {
                "challenge_id": cid,
                "device_id": self.device_id,
                "pubkey_hex": self.pubkey_hex,
                "signature_hex": sig,
            },
        )

    def submit_presence(
        self,
        *,
        report: dict[str, Any] | None = None,
        ttl_s: float = DEFAULT_REPORT_TTL_S,
        ts: float | None = None,
    ) -> tuple[int, dict[str, Any]]:
        if report is None:
            raw_rep = collect_local_host_report(gpu_reader=self._gpu_reader, psutil_mod=self._psutil_mod)
            raw_rep["device_id"] = self.device_id
            # Default paired role for outbound node clients is worker_node (not local_host).
            raw_rep["device_role"] = "worker_node"
        else:
            raw_rep = {**report, "device_id": self.device_id}
        norm_rep = validate_report_payload(raw_rep)
        env = sign_node_report(self._signer, device_id=self.device_id, report=norm_rep, ts=ts)
        return self._request("POST", "/api/v4/mesh/report", {"envelope": env, "ttl_s": ttl_s})

    def register_worker(self, worker_id: str, capabilities: Sequence[str]) -> tuple[int, dict[str, Any]]:
        wid = _require_nonempty_str(worker_id, "worker_id")
        if isinstance(capabilities, (str, bytes)) or not capabilities:
            raise ValueError("capabilities must be a non-empty sequence of strings")
        caps = [_require_nonempty_str(c, "capability") for c in capabilities]
        return self._request(
            "POST",
            "/api/v4/mesh/workers/register",
            {"worker_id": wid, "capabilities": caps, "device_id": self.device_id},
        )

    def heartbeat_job(
        self,
        job_id: str,
        worker_id: str,
        lease_token: str,
        *,
        extend_s: float = 30.0,
    ) -> tuple[int, dict[str, Any]]:
        return self._request(
            "POST",
            "/api/v4/mesh/jobs/heartbeat",
            {
                "job_id": _require_nonempty_str(job_id, "job_id"),
                "worker_id": _require_nonempty_str(worker_id, "worker_id"),
                "lease_token": _require_nonempty_str(lease_token, "lease_token"),
                "extend_s": extend_s,
            },
        )

    def complete_job(
        self,
        job_id: str,
        worker_id: str,
        lease_token: str,
        result_digest: str,
    ) -> tuple[int, dict[str, Any]]:
        return self._request(
            "POST",
            "/api/v4/mesh/jobs/complete",
            {
                "job_id": _require_nonempty_str(job_id, "job_id"),
                "worker_id": _require_nonempty_str(worker_id, "worker_id"),
                "lease_token": _require_nonempty_str(lease_token, "lease_token"),
                "result_digest": _require_nonempty_str(result_digest, "result_digest"),
            },
        )

    def run_cycle(
        self,
        *,
        report: dict[str, Any] | None = None,
        ttl_s: float = DEFAULT_REPORT_TTL_S,
        ts: float | None = None,
    ) -> dict[str, Any]:
        """Execute one bounded presence push, halting cleanly on STOP (409) or auth rejection (403)."""
        status, data = self.submit_presence(report=report, ttl_s=ttl_s, ts=ts)
        if status == 409:
            return {"ok": False, "stopped": True, "status_code": 409, "detail": data.get("detail")}
        if status == 403:
            return {"ok": False, "auth_rejected": True, "status_code": 403, "detail": data.get("detail")}
        return {
            "ok": 200 <= status < 300,
            "status_code": status,
            "data": data,
            "hardware_tested": HARDWARE_TESTED,
            "hardware_note": HARDWARE_NOTE,
        }


def main(argv: list[str] | None = None) -> int:
    import json

    ap = argparse.ArgumentParser(prog="python -m scaffold.v4_runtime.mesh_node_client")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_pub = sub.add_parser("pubkey")
    p_pub.add_argument("--key-path", required=True)

    p_rep = sub.add_parser("report")
    p_rep.add_argument("--url", required=True)
    p_rep.add_argument("--token-env", required=True)
    p_rep.add_argument("--device-id", required=True)
    p_rep.add_argument("--key-path", required=True)
    p_rep.add_argument("--allow-private-lan", action="store_true")
    p_rep.add_argument("--ttl-s", type=float, default=DEFAULT_REPORT_TTL_S)

    p_pair = sub.add_parser("pair")
    p_pair.add_argument("--url", required=True)
    p_pair.add_argument("--token-env", required=True)
    p_pair.add_argument("--device-id", required=True)
    p_pair.add_argument("--key-path", required=True)
    p_pair.add_argument("--challenge-id", required=True)
    p_pair.add_argument("--nonce", required=True)
    p_pair.add_argument("--allow-private-lan", action="store_true")

    args = ap.parse_args(argv)
    try:
        if args.cmd == "pubkey":
            _, pub_hex = load_or_create_device_key(args.key_path)
            print(json.dumps({"pubkey_hex": pub_hex, "hardware_tested": HARDWARE_TESTED}))
            return 0

        tok = os.environ.get(args.token_env) or ""
        client = MeshNodeClient(
            args.url,
            token=tok,
            device_id=args.device_id,
            key_path=args.key_path,
            allow_private_lan=bool(args.allow_private_lan),
        )
        if args.cmd == "pair":
            status, data = client.pair_with_challenge(args.challenge_id, args.nonce)
            print(json.dumps({"ok": 200 <= status < 300, "status_code": status, "data": data}))
            return 0 if 200 <= status < 300 else 1
        out = client.run_cycle(ttl_s=args.ttl_s)
        print(json.dumps(out))
        return 0 if out.get("ok") else 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}", "hardware_tested": HARDWARE_TESTED}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DATA_CLASS_MAX",
    "HANDSFREE_LEVEL",
    "HARDWARE_NOTE",
    "HARDWARE_TESTED",
    "MeshNodeClient",
    "load_or_create_device_key",
    "main",
    "validate_coordinator_url",
]

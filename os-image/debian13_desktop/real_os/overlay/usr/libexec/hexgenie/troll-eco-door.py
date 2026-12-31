#!/usr/bin/env python3
"""Socket-activated Unix-domain broker for /run/troll-eco/door.sock (stdlib only).

Reads /var/lib/hive-ecosystem read-only so hexgenie-coordinator.service keeps
PrivateNetwork=true and AppArmor deny network inet.
"""
from __future__ import annotations

import json
import os
import socket
import sys
from pathlib import Path
from typing import Any

ECO_ROOT = Path("/var/lib/hive-ecosystem")
PINS_FILE = Path("/usr/share/hexgenie/ecosystem-pins.json")
ALLOWED_VERBS = frozenset({"status", "tier_catalog", "nft_rules_preview", "backup_precheck"})
BOLTDB_PAUSE_SERVICES = ("filebrowser-quantum", "adguard-home")
MAX_REQUEST_BYTES = 16384
IDLE_TIMEOUT_SEC = 5.0
CLIENT_TIMEOUT_SEC = 2.0


_PERMISSIVE_LICENSES = frozenset({
    "mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "isc", "mpl-2.0", "zlib", "unlicense", "cc0-1.0",
})


def _copyleft_from_license(lic: Any) -> str:
    txt = str(lic or "").strip().lower()
    if "agpl" in txt:
        return "agpl"
    if "lgpl" in txt:
        return "lgpl"
    if "gpl" in txt:
        return "gpl"
    return "permissive" if txt in _PERMISSIVE_LICENSES else "unknown"


def handle_request(req: Any, *, eco_root: Path = ECO_ROOT, pins_file: Path = PINS_FILE) -> dict[str, Any]:
    if not isinstance(req, dict):
        return {"ok": False, "error": "request must be a JSON object"}
    verb = req.get("verb")
    if not isinstance(verb, str) or verb not in ALLOWED_VERBS:
        return {"ok": False, "error": f"verb {verb!r} is not in allowlist"}

    if verb == "status":
        tier_file = eco_root / "tier.json"
        if not tier_file.is_file():
            return {"ok": True, "provisioned": False, "tier": "disabled", "services": []}
        try:
            rec = json.loads(tier_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"ok": False, "error": "tier.json unreadable"}
        if not isinstance(rec, dict):
            return {"ok": False, "error": "tier.json invalid"}
        return {"ok": True, "provisioned": True, **rec}

    if verb == "backup_precheck":
        dumps_dir = eco_root / "dumps"
        dumps = sorted(p.name for p in dumps_dir.glob("*.sql*")) if dumps_dir.is_dir() else []
        return {
            "ok": True,
            "dumps_dir": str(dumps_dir),
            "dumps_present": dumps,
            "boltdb_pause_required": list(BOLTDB_PAUSE_SERVICES),
        }

    if verb == "nft_rules_preview":
        online = bool(req.get("online", False))
        enable_lan_https = bool(req.get("enable_lan_https", False))
        enable_dns_redirect = bool(req.get("enable_dns_redirect", False))
        enable_wireguard = bool(req.get("enable_wireguard", False))
        dns_port = int(req.get("dns_port", 5353)) if isinstance(req.get("dns_port", 5353), int) else 5353
        lines = [
            "flush set inet troll_firewall eco_tcp",
            "flush set inet troll_firewall eco_udp",
        ]
        if not online:
            return {"ok": True, "rules": "\n".join(lines) + "\n"}
        tcp_ports: list[int] = []
        udp_ports: list[int] = []
        if enable_lan_https:
            tcp_ports.extend([80, 443])
            udp_ports.append(443)
        if enable_dns_redirect:
            tcp_ports.append(dns_port)
            udp_ports.append(dns_port)
        if enable_wireguard:
            udp_ports.append(51820)
        if tcp_ports:
            lines.append("add element inet troll_firewall eco_tcp { " + ", ".join(map(str, sorted(set(tcp_ports)))) + " }")
        if udp_ports:
            lines.append("add element inet troll_firewall eco_udp { " + ", ".join(map(str, sorted(set(udp_ports)))) + " }")
        return {"ok": True, "rules": "\n".join(lines) + "\n"}

    # tier_catalog requires the installed ecosystem pins manifest.
    if not pins_file.is_file():
        return {"ok": False, "error": "ecosystem catalog manifest not installed"}
    try:
        pins = json.loads(pins_file.read_text(encoding="utf-8"))
        services = pins.get("services") or {}
        tier = str(req.get("tier") or "lite")
        mode = str(req.get("image_mode") or "public")
        order = {"disabled": 0, "lite": 1, "standard": 2, "full": 3}
        if tier not in order or mode not in ("public", "owner"):
            return {"ok": False, "error": "invalid tier or image_mode"}
        want = order[tier]
        offline: list[str] = []
        user_pull: list[str] = []
        for name, svc in services.items():
            if not isinstance(svc, dict):
                continue
            if order.get(str(svc.get("tier") or "full"), 3) > want:
                continue
            derived = _copyleft_from_license(svc.get("license"))
            if mode == "public" and derived != "permissive":
                user_pull.append(name)
            else:
                offline.append(name)
        return {
            "ok": True,
            "tier": tier,
            "image_mode": mode,
            "offline_included": sorted(offline),
            "user_pull_required": sorted(user_pull),
        }
    except (OSError, ValueError):
        return {"ok": False, "error": "ecosystem catalog unreadable"}


def _serve_conn(conn: socket.socket) -> None:
    conn.settimeout(CLIENT_TIMEOUT_SEC)
    chunks: list[bytes] = []
    total = 0
    while total < MAX_REQUEST_BYTES:
        chunk = conn.recv(min(4096, MAX_REQUEST_BYTES - total))
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
        if b"\n" in chunk:
            break
    raw = b"".join(chunks).split(b"\n", 1)[0].strip()
    if not raw:
        resp = {"ok": False, "error": "empty request"}
    else:
        try:
            resp = handle_request(json.loads(raw.decode("utf-8")))
        except (UnicodeDecodeError, ValueError):
            resp = {"ok": False, "error": "invalid JSON request"}
    conn.sendall((json.dumps(resp, separators=(",", ":")) + "\n").encode("utf-8"))


def main() -> int:
    try:
        listen_fds = int(os.environ.get("LISTEN_FDS") or "0")
    except ValueError:
        listen_fds = 0
    if listen_fds < 1:
        print("troll-eco-door: expected systemd socket activation (LISTEN_FDS >= 1)", file=sys.stderr)
        return 2
    with socket.socket(fileno=3) as srv:
        srv.settimeout(IDLE_TIMEOUT_SEC)
        while True:
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                return 0
            except OSError:
                return 0
            with conn:
                try:
                    _serve_conn(conn)
                except OSError:
                    continue


if __name__ == "__main__":
    raise SystemExit(main())

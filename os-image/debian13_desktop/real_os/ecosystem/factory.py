"""Single-OS Closed Home Ecosystem unit, Caddyfile, WireGuard, nftables, and OCI packaging factory.

Reconciled with Troll OS Debian 13 real_os invariants & Claude Code Opus 5.6 audit (2026-12-31):
- D13 Public vs Owner Split: copyleft class is derived directly from SPDX `license` (never
  trusting self-declared `copyleft_class`); AGPL/GPL never enter public images.
- Placeholder repeated-pattern digests are REFUSED by default (`allow_placeholder_digests=False`).
- Service names strictly validated (`^[a-z0-9][a-z0-9-]{0,47}$`) to prevent unit-line injection.
- `ConditionPathExists=!/run/troll-stop-keys/STOP` is emitted ONLY on `troll-ai-eco.slice` units,
  never on `troll-ecosystem.slice` core services (Home Assistant, Vaultwarden, Pocket ID).
- Per-service `mounts` list is required so containers persist their real data paths (`/config`,
  `/var/lib/postgresql/data`, `/app/data`, etc.) across `--rm` restarts.
- `render_caddyfile()` honors `image_mode` and `provisioned_services` so public images never
  expose hostnames for unprovisioned local ports.
"""
from __future__ import annotations

import hashlib
import json
import re
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from ops.ops_containers.podman_ops_factory import RESERVED_PORTS, validate_digest_pinned_image

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

DEFAULT_PINS_PATH = Path(__file__).with_name("ecosystem-pins.json")
TIERS = ("disabled", "lite", "standard", "full")
TIER_ORDER = {"disabled": 0, "lite": 1, "standard": 2, "full": 3}
ALLOWED_SLICES = frozenset({"troll-ecosystem.slice", "troll-ai-eco.slice"})
_SERVICE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
_MOUNT_SUB_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_DOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
_PRIVATE_KEY_RE = re.compile(rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----")
_PERMISSIVE_LICENSES = frozenset({
    "mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "isc", "mpl-2.0", "zlib", "unlicense", "cc0-1.0",
})


def validate_service_name(name: str) -> str:
    if not isinstance(name, str) or not _SERVICE_NAME_RE.fullmatch(name):
        raise ValueError(f"invalid service name (must match [a-z0-9-]+): {name!r}")
    return name


def derive_copyleft_class(license_str: str) -> str:
    """Derive copyleft class directly from SPDX license string (fail-closed on unknown licenses)."""
    low = str(license_str or "").strip().lower()
    if not low:
        raise ValueError("missing license field")
    if "agpl" in low:
        return "agpl"
    if "lgpl" in low:
        return "lgpl"
    if "gpl" in low:
        return "gpl"
    if low in _PERMISSIVE_LICENSES:
        return "permissive"
    raise ValueError(f"unrecognized license {license_str!r}; explicit counsel classification required")


def validate_real_digest(image_ref: str, *, label: str, allow_placeholder: bool = False) -> None:
    """Validate digest-pinned image ref and reject obvious repeated-pattern placeholder digests."""
    validate_digest_pinned_image(image_ref, label=label)
    hex_part = str(image_ref).rsplit("@sha256:", 1)[1].lower()
    is_placeholder = (
        len(set(hex_part)) <= 4
        or hex_part == hex_part[:2] * 32
        or hex_part == hex_part[:4] * 16
        or hex_part == hex_part[:8] * 8
    )
    if is_placeholder and not allow_placeholder:
        raise ValueError(f"{label}: placeholder/repeated-pattern sha256 digest is forbidden for real builds")


def validate_domain(domain: str) -> str:
    """Validate home domain and forbid RFC 6762 .local (avahi-daemon is masked)."""
    if not isinstance(domain, str):
        raise ValueError("domain must be a string")
    clean = domain.strip().lower().rstrip(".")
    if not _DOMAIN_RE.fullmatch(clean):
        raise ValueError(f"invalid domain: {domain!r}")
    if clean == "local" or clean.endswith(".local"):
        raise ValueError("'.local' is forbidden (avahi-daemon is masked); use RFC 8375 '*.home.arpa'")
    return clean


def _validate_mounts(name: str, mounts: Any) -> list[tuple[str, str]]:
    if not isinstance(mounts, list) or not mounts:
        raise ValueError(f"{name}: non-empty per-service mounts list is required")
    parsed: list[tuple[str, str]] = []
    for entry in mounts:
        if not isinstance(entry, str) or ":" not in entry:
            raise ValueError(f"{name}: mount entry must be 'subdir:/container/path', got {entry!r}")
        sub, cpath = entry.split(":", 1)
        if not _MOUNT_SUB_RE.fullmatch(sub) or not cpath.startswith("/") or ".." in cpath.split("/") or "\n" in cpath:
            raise ValueError(f"{name}: invalid mount entry {entry!r}")
        parsed.append((sub, cpath))
    return parsed


def load_ecosystem_pins(
    path: Path | None = None,
    *,
    as_of: str | None = None,
    image_mode: str = "public",
    allow_placeholder_digests: bool = False,
) -> dict[str, Any]:
    """Load and strictly validate ecosystem-pins.json (real digests, 7-day age, zero port collisions, D13 rules)."""
    if image_mode not in ("public", "owner"):
        raise ValueError(f"image_mode must be 'public' or 'owner', got {image_mode!r}")
    pins_path = path or DEFAULT_PINS_PATH
    data = json.loads(pins_path.read_text(encoding="utf-8"))
    if data.get("schema") != "trollos.ecosystem-pins.v1":
        raise ValueError("unexpected ecosystem-pins schema")
    if data.get("placeholder_digests_pending_real_pin") and not allow_placeholder_digests:
        raise ValueError("ecosystem-pins.json still has placeholder_digests_pending_real_pin=true; pin real digests first")
    min_days = int(data.get("min_release_age_days", 7))
    if min_days < 7:
        raise ValueError("min_release_age_days must be >= 7")
    now = datetime.fromisoformat(as_of.replace("Z", "+00:00")) if as_of else datetime.now(timezone.utc)
    validate_domain(data["default_domain"])

    seen_ports: set[int] = set()
    seen_subdomains: set[str] = set()
    services = data.get("services")
    if not isinstance(services, dict) or not services:
        raise ValueError("services must be a non-empty mapping")

    for name, svc in services.items():
        validate_service_name(name)
        if svc.get("tier") not in ("lite", "standard", "full"):
            raise ValueError(f"{name}: invalid tier {svc.get('tier')!r}")
        validate_real_digest(svc.get("image_ref"), label=f"{name}.image_ref", allow_placeholder=allow_placeholder_digests)
        rel = datetime.fromisoformat(str(svc.get("released_utc", "")).replace("Z", "+00:00"))
        if now - rel < timedelta(days=min_days):
            raise ValueError(f"{name}: release age below {min_days} days")
        if svc.get("slice") not in ALLOWED_SLICES:
            raise ValueError(f"{name}: invalid slice {svc.get('slice')!r}")
        _validate_mounts(name, svc.get("mounts"))

        derived_class = derive_copyleft_class(svc.get("license", ""))
        declared_class = svc.get("copyleft_class")
        if declared_class != derived_class:
            raise ValueError(f"{name}: copyleft_class {declared_class!r} disagrees with license {svc.get('license')!r} ({derived_class})")
        if derived_class in ("agpl", "gpl") and svc.get("allow_in_public_image"):
            raise ValueError(f"{name}: D13 forbids {derived_class.upper()} in public images")
        if derived_class in ("agpl", "gpl") and not svc.get("source_archive_required"):
            raise ValueError(f"{name}: GPL/AGPL distribution requires source_archive_required=true")

        port = svc.get("port")
        if port is not None:
            if not isinstance(port, int) or not 1024 <= port <= 65535:
                raise ValueError(f"{name}: port must be unprivileged 1024..65535")
            if port in RESERVED_PORTS or port in seen_ports:
                raise ValueError(f"{name}: port {port} collides with RESERVED_PORTS or another service")
            seen_ports.add(port)
        sub = svc.get("subdomain")
        if sub is not None:
            if not re.fullmatch(r"[a-z0-9-]{1,32}", sub) or sub in seen_subdomains:
                raise ValueError(f"{name}: invalid or duplicate subdomain {sub!r}")
            seen_subdomains.add(sub)
    return data


def services_for_tier(pins: dict[str, Any], tier: str, *, image_mode: str = "public", include_user_pull: bool = False) -> dict[str, dict[str, Any]]:
    """Return services enabled for `tier`, respecting D13 public-image vs owner-image packaging boundaries."""
    if tier not in TIER_ORDER:
        raise ValueError(f"unknown tier {tier!r}")
    rank = TIER_ORDER[tier]
    if rank == 0:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for name, svc in pins["services"].items():
        if TIER_ORDER[svc["tier"]] > rank:
            continue
        derived = derive_copyleft_class(svc.get("license", ""))
        if include_user_pull:
            out[name] = svc
        elif image_mode == "owner":
            if svc.get("allow_in_owner_image"):
                out[name] = svc
        else:
            if svc.get("allow_in_public_image") and derived == "permissive":
                out[name] = svc
    return out


def normalize_secret_specs(name: str, svc: dict[str, Any]) -> list[dict[str, str]]:
    """Normalize per-service secret descriptors (supports shared secrets across services)."""
    out: list[dict[str, str]] = []
    for item in svc.get("secrets") or ():
        if isinstance(item, dict):
            sec_name = str(item["secret_name"])
            target = str(item["target"])
            env_var = str(item["env"])
        else:
            sec_name = f"hxeco_{name.replace('-', '_')}_{item}"
            target = str(item)
            env_var = f"{str(item).upper()}_FILE"
        if not re.fullmatch(r"[a-z0-9_]{1,64}", sec_name) or not re.fullmatch(r"[a-z0-9_]{1,64}", target) or not re.fullmatch(r"[A-Z0-9_]{1,64}", env_var):
            raise ValueError(f"{name}: invalid secret spec {item!r}")
        out.append({"secret_name": sec_name, "target": target, "env": env_var})
    return out


def render_systemd_unit(name: str, svc: dict[str, Any]) -> str:
    """Render a hardened system systemd unit using User=hxeco + Delegate=yes + podman --cgroups=split --pull=never.

    Never emits NoNewPrivileges=yes (breaks newuidmap for rootless Podman) and never uses Quadlet.
    STOP condition is applied ONLY to `troll-ai-eco.slice` units so core infrastructure (`troll-ecosystem.slice`,
    including Home Assistant per locked owner ruling) can always restart during STOP.
    """
    validate_service_name(name)
    sl = svc["slice"]
    if sl not in ALLOWED_SLICES:
        raise ValueError(f"{name}: invalid slice {sl!r}")
    mounts = _validate_mounts(name, svc.get("mounts"))
    wanted_by = "troll-ai.target" if sl == "troll-ai-eco.slice" else "troll-ecosystem.target"
    args = [
        "/usr/bin/podman", "run", "--rm",
        f"--name=hxeco-{name}",
        "--cgroups=split",
        "--pull=never",
        "--network=hive-eco-net",
    ]
    for sub, cpath in mounts:
        args.append(f"--volume=/var/lib/hive-ecosystem/data/{name}/{sub}:{cpath}:Z")
    if svc.get("port") is not None:
        args.append(f"--publish=127.0.0.1:{svc['port']}:{svc['container_port']}")
    if svc.get("cpu_only"):
        args.append("--env=MACHINE_LEARNING_WORKERS=1")
    if svc.get("face_recognition_default") is False:
        args.append("--env=IMMICH_FACIAL_RECOGNITION_ENABLED=false")
    for spec in normalize_secret_specs(name, svc):
        args.append(f"--secret={spec['secret_name']},type=mount,target=/run/secrets/{spec['target']}")
        args.append(f"--env={spec['env']}=/run/secrets/{spec['target']}")
    args.append(svc["image_ref"])
    exec_line = " \\\n  ".join(args)

    stop_cond = "ConditionPathExists=!/run/troll-stop-keys/STOP\n" if sl == "troll-ai-eco.slice" else ""
    return (
        f"[Unit]\n"
        f"Description=Troll OS Home Ecosystem · {name}\n"
        f"After=network-online.target troll-ecosystem-network.service\n"
        f"ConditionPathExists=/state/hive-ecosystem/tier.json\n"
        f"{stop_cond}"
        f"\n"
        f"[Service]\n"
        f"Type=simple\n"
        f"User=hxeco\n"
        f"Group=hxeco\n"
        f"Delegate=yes\n"
        f"Slice={sl}\n"
        f"Environment=XDG_RUNTIME_DIR=/run/hxeco\n"
        f"ExecStart={exec_line}\n"
        f"ExecStop=/usr/bin/podman stop -t 15 hxeco-{name}\n"
        f"Restart=on-failure\n"
        f"RestartSec=5s\n"
        f"TimeoutStartSec=120\n"
        f"\n"
        f"[Install]\n"
        f"WantedBy={wanted_by}\n"
    )


def render_caddyfile(
    pins: dict[str, Any],
    tier: str,
    domain: str,
    *,
    image_mode: str = "public",
    include_user_pull: bool = False,
    provisioned_services: Iterable[str] | None = None,
) -> str:
    """Render a valid multi-line Caddyfile publishing ONLY actually provisioned services."""
    clean_domain = validate_domain(domain)
    svcs = services_for_tier(pins, tier, image_mode=image_mode, include_user_pull=include_user_pull)
    allowed = set(provisioned_services) if provisioned_services is not None else set(svcs.keys())
    lines = [
        "{",
        "    admin off",
        "    local_certs",
        "    skip_install_trust",
        "}",
        "",
    ]
    for name, svc in svcs.items():
        if name not in allowed:
            continue
        if svc.get("subdomain") and svc.get("port"):
            lines.extend([
                f"{svc['subdomain']}.{clean_domain} {{",
                f"    reverse_proxy 127.0.0.1:{svc['port']}",
                "}",
                "",
            ])
    return "\n".join(lines)


def render_nftables_update(*, online: bool, enable_lan_https: bool, enable_dns_redirect: bool, enable_wireguard: bool, dns_port: int = 5353) -> str:
    """Generate nftables set update commands for troll_firewall (flushed immediately when Offline Switch is ON)."""
    lines = [
        "flush set inet troll_firewall eco_tcp",
        "flush set inet troll_firewall eco_udp",
    ]
    if not online:
        return "\n".join(lines) + "\n"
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
    return "\n".join(lines) + "\n"


def render_wireguard_config(*, server_privkey_placeholder: str = "<LOAD_FROM_SECRET_FILE>", listen_port: int = 51820, subnet: str = "10.89.89.1/24") -> str:
    """Plain WireGuard v1 server config (zero third-party DERP/SaaS dependency; forward stays drop)."""
    return (
        "[Interface]\n"
        f"Address = {subnet}\n"
        f"ListenPort = {listen_port}\n"
        f"# PrivateKey loaded at runtime from 0600 /var/lib/hive-ecosystem/secrets/wg0.key ({server_privkey_placeholder})\n"
        "SaveConfig = false\n"
    )


def scan_oci_archive_for_secrets_and_hash(archive_path: Path) -> dict[str, Any]:
    """Stream-hash an OCI tar archive (no CRLF corruption!) and scan member payloads for embedded PEM private keys."""
    if not archive_path.is_file() or archive_path.is_symlink():
        raise ValueError(f"invalid OCI archive: {archive_path}")
    h = hashlib.sha256()
    size = 0
    with archive_path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
            size += len(chunk)
    private_key_hits: list[str] = []
    with tarfile.open(archive_path, mode="r:*") as tf:
        for member in tf.getmembers():
            if not member.isfile() or member.size <= 0 or member.size > 4 << 20:
                continue
            f = tf.extractfile(member)
            if f is None:
                continue
            blob = f.read(4 << 20)
            if _PRIVATE_KEY_RE.search(blob):
                private_key_hits.append(member.name)
    if private_key_hits:
        raise ValueError(f"private key found inside OCI archive {archive_path.name}: {private_key_hits[:5]}")
    return {"name": archive_path.name, "bytes": size, "sha256": h.hexdigest(), "private_key_hits": []}

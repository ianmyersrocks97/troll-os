"""First-boot / T2-gated provisioning scaffold for Troll OS Closed Home Ecosystem (Stages E1-E4).

NOTE (Scaffolding Gate):
- `dry_run_scaffold=True` renders units, Caddyfile, WireGuard template, rollback digest stamps,
  subuid/subgid entries, and secret files for offline validation and VM testing.
- `dry_run_scaffold=False` (live host provisioning) is intentionally REFUSED until VM runtime
  integration wires: real pinned digests, `podman secret create`, `hive-eco-net` creation,
  `/run/hxeco` runtime dir, `hxeco` data ownership, Caddy systemd unit, and port-53 nft redirect.
"""
from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from .factory import (
    load_ecosystem_pins,
    normalize_secret_specs,
    render_caddyfile,
    render_nftables_update,
    render_systemd_unit,
    render_wireguard_config,
    services_for_tier,
    validate_domain,
)

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"


def ensure_subid_entry(subid_path: Path, *, user: str = "hxeco", start: int = 500000000, count: int = 65536) -> bool:
    """Idempotently add `user:start:count` to /etc/subuid or /etc/subgid and reject overlapping UID ranges."""
    existing = subid_path.read_text(encoding="utf-8") if subid_path.is_file() else ""
    new_end = start + count
    for line in existing.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split(":")
        if parts[0] == user:
            return False
        if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
            ex_start, ex_count = int(parts[1]), int(parts[2])
            if not (new_end <= ex_start or start >= ex_start + ex_count):
                raise ValueError(f"subid range {user}:{start}:{count} overlaps existing entry {stripped!r}")
    entry = f"{user}:{start}:{count}\n"
    subid_path.parent.mkdir(parents=True, exist_ok=True)
    with subid_path.open("a", encoding="utf-8") as fh:
        if existing and not existing.endswith("\n"):
            fh.write("\n")
        fh.write(entry)
    return True


def _record_digest_stamp(app_data: Path, *, service: str, image_ref: str) -> None:
    """Record active image digest beside app data while preserving `previous_image_ref` for A/B rollback."""
    stamp_file = app_data / ".image-digest.json"
    prev: dict[str, Any] = {}
    if stamp_file.is_file():
        try:
            prev = json.loads(stamp_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prev = {}
    prev_ref = prev.get("image_ref")
    if prev_ref == image_ref:
        return  # unchanged digest -> preserve existing rollback baseline
    record = {
        "service": service,
        "image_ref": image_ref,
        "previous_image_ref": prev_ref,
        "recorded_at": int(time.time()),
    }
    stamp_file.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def provision_ecosystem(
    *,
    state_root: Path,
    etc_root: Path,
    tier: str,
    domain: str = "hive.home.arpa",
    image_mode: str = "public",
    luks_enabled: bool = True,
    allow_unlocked_vaultwarden: bool = False,
    enable_lan_https: bool = False,
    enable_dns_redirect: bool = False,
    enable_wireguard: bool = False,
    pins_path: Path | None = None,
    as_of: str | None = None,
    dry_run_scaffold: bool = True,
    allow_placeholder_digests: bool = False,
) -> dict[str, Any]:
    """Render ecosystem scaffold locally (live host execution gated until VM runtime plumbing lands)."""
    if not dry_run_scaffold:
        raise NotImplementedError(
            "Live host ecosystem provisioning is held pending VM runtime wiring "
            "(real digests, podman secret create, hive-eco-net, hxeco chown, Caddy service, and port-53 redirect)."
        )

    clean_domain = validate_domain(domain)
    pins = load_ecosystem_pins(
        pins_path,
        as_of=as_of,
        image_mode=image_mode,
        allow_placeholder_digests=allow_placeholder_digests,
    )
    svcs = services_for_tier(pins, tier, image_mode=image_mode, include_user_pull=(image_mode == "owner"))

    if "vaultwarden" in svcs and not luks_enabled and not allow_unlocked_vaultwarden:
        raise PermissionError(
            "Vaultwarden stores passwords on an unencrypted drive (LUKS is off). "
            "Confirm allow_unlocked_vaultwarden=True after reviewing the risk, or enable LUKS first."
        )

    eco_root = state_root / "hive-ecosystem"
    secrets_dir = eco_root / "secrets"
    data_dir = eco_root / "data"
    dumps_dir = eco_root / "dumps"
    units_dir = etc_root / "systemd" / "system"
    caddy_dir = etc_root / "caddy"
    wg_dir = etc_root / "wireguard"

    for d in (eco_root, data_dir, dumps_dir, units_dir, caddy_dir, wg_dir):
        d.mkdir(parents=True, exist_ok=True)
    secrets_dir.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(eco_root, 0o711)
        os.chmod(data_dir, 0o711)
        os.chmod(secrets_dir, 0o700)

    subuid_added = ensure_subid_entry(
        etc_root / "subuid", user="hxeco", start=pins["hxeco_subuid_start"], count=pins["hxeco_subuid_count"]
    )
    subgid_added = ensure_subid_entry(
        etc_root / "subgid", user="hxeco", start=pins["hxeco_subuid_start"], count=pins["hxeco_subuid_count"]
    )

    generated_units: list[str] = []
    created_secrets: list[str] = []
    pre_lan_admin_pending: list[str] = []
    user_pull_required: list[str] = []

    all_tier_svcs = services_for_tier(pins, tier, image_mode=image_mode, include_user_pull=True)
    for name, svc in all_tier_svcs.items():
        if name not in svcs:
            user_pull_required.append(name)
            continue
        app_data = data_dir / name
        app_data.mkdir(parents=True, exist_ok=True)
        for m in svc.get("mounts") or ():
            sub = m.split(":", 1)[0]
            (app_data / sub).mkdir(parents=True, exist_ok=True)
        _record_digest_stamp(app_data, service=name, image_ref=svc["image_ref"])
        for spec in normalize_secret_specs(name, svc):
            sec_file = secrets_dir / f"{spec['secret_name']}.secret"
            if not sec_file.exists():
                sec_file.write_text(secrets.token_hex(32), encoding="utf-8")
                if os.name != "nt":
                    os.chmod(sec_file, 0o600)
                created_secrets.append(sec_file.name)
        unit_file = units_dir / f"hxeco-{name}.service"
        unit_file.write_text(render_systemd_unit(name, svc), encoding="utf-8")
        generated_units.append(unit_file.name)
        if svc.get("pre_lan_admin_required"):
            pre_lan_admin_pending.append(name)

    # Render Caddyfile ONLY for actually provisioned services in the active image_mode!
    caddy_text = render_caddyfile(
        pins,
        tier,
        clean_domain,
        image_mode=image_mode,
        include_user_pull=False,
        provisioned_services=svcs.keys(),
    )
    (caddy_dir / "Caddyfile").write_text(caddy_text, encoding="utf-8")
    (wg_dir / "wg0.conf").write_text(render_wireguard_config(), encoding="utf-8")

    safe_lan_https = bool(enable_lan_https and not pre_lan_admin_pending)
    nft_rules = render_nftables_update(
        online=True,
        enable_lan_https=safe_lan_https,
        enable_dns_redirect=bool(enable_dns_redirect and not pre_lan_admin_pending),
        enable_wireguard=bool(enable_wireguard and not pre_lan_admin_pending),
    )

    tier_record = {
        "schema": "trollos.ecosystem-state.v1",
        "scaffold_only": True,
        "tier": tier,
        "domain": clean_domain,
        "image_mode": image_mode,
        "luks_enabled": luks_enabled,
        "provisioned_at": int(time.time()),
        "services": sorted(svcs.keys()),
        "user_pull_required": sorted(user_pull_required),
        "pre_lan_admin_pending": sorted(pre_lan_admin_pending),
        "lan_ingress_armed": safe_lan_https,
        "onboarding_order": [
            f"1. Install local Caddy Root CA on each phone/laptop (iOS: enable Full Trust) before passkeys.",
            f"2. Complete pre-LAN admin setup for: {', '.join(sorted(pre_lan_admin_pending)) or 'none'}.",
            f"3. Scan WireGuard QR in World Tree Mesh Room (if remote access enabled).",
            f"4. Enroll Pocket ID passkey at https://auth.{clean_domain}.",
        ],
    }
    (eco_root / "tier.json").write_text(json.dumps(tier_record, indent=2) + "\n", encoding="utf-8")
    return {
        "ok": True,
        "scaffold_only": True,
        "tier_record": tier_record,
        "generated_units": generated_units,
        "created_secrets": created_secrets,
        "subuid_added": subuid_added,
        "subgid_added": subgid_added,
        "nft_rules": nft_rules,
    }

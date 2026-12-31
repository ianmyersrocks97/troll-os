"""Tests for Troll OS Single-OS Closed Home Ecosystem packaging (Stages E1-E4, post-Claude-audit)."""
from __future__ import annotations

import importlib.util
import io
import json
import sys
import tarfile
from pathlib import Path

import pytest

REAL_OS_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = REAL_OS_ROOT.parent.parent.parent
AS_OF = "2026-12-31T12:00:00Z"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REAL_OS_ROOT) not in sys.path:
    sys.path.insert(0, str(REAL_OS_ROOT))

from ecosystem.factory import (
    DEFAULT_PINS_PATH,
    derive_copyleft_class,
    load_ecosystem_pins,
    render_caddyfile,
    render_nftables_update,
    render_systemd_unit,
    render_wireguard_config,
    scan_oci_archive_for_secrets_and_hash,
    services_for_tier,
    validate_domain,
    validate_real_digest,
)
from ecosystem.provisioner import ensure_subid_entry, provision_ecosystem


def _load_real_door():
    door_path = REAL_OS_ROOT / "overlay" / "usr" / "libexec" / "hexgenie" / "troll-eco-door.py"
    prev_dbc = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec = importlib.util.spec_from_file_location("troll_eco_door_real", door_path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.dont_write_bytecode = prev_dbc


def test_placeholder_digests_are_refused_by_default():
    with pytest.raises(ValueError, match="placeholder"):
        load_ecosystem_pins(DEFAULT_PINS_PATH, as_of=AS_OF, image_mode="public")
    with pytest.raises(ValueError, match="placeholder"):
        validate_real_digest("ghcr.io/a/b@sha256:" + "a" * 64, label="test")
    with pytest.raises(ValueError, match="placeholder"):
        validate_real_digest("ghcr.io/a/b@sha256:" + "12" * 32, label="test")
    # Real high-entropy digest passes
    validate_real_digest(
        "ghcr.io/a/b@sha256:81607c7eba625e3c5514d2f9d67e445e5420d75e1d130c14cf930ca12725deb9",
        label="test",
    )


def test_pins_validate_and_honor_owner_decisions():
    pins = load_ecosystem_pins(DEFAULT_PINS_PATH, as_of=AS_OF, image_mode="public", allow_placeholder_digests=True)
    svcs = pins["services"]
    assert pins["default_domain"] == "hive.home.arpa"
    assert pins["update_channel"]["primary"] == "signed_rauc_release"
    assert svcs["home-assistant"]["slice"] == "troll-ecosystem.slice"
    assert svcs["home-assistant"]["mounts"] == ["config:/config"]
    assert svcs["immich-postgres"]["mounts"] == ["pgdata:/var/lib/postgresql/data"]
    assert svcs["uptime-kuma"]["mounts"] == ["data:/app/data"]
    for ai_svc in ("node-red", "jellyfin", "immich-ml"):
        assert svcs[ai_svc]["slice"] == "troll-ai-eco.slice"
    assert svcs["immich-server"]["face_recognition_default"] is False
    assert svcs["audiobookshelf"]["license"] == "GPL-3.0"
    assert "bookstack" not in svcs


def test_d13_license_derived_guard_and_name_injection_blocked(tmp_path: Path):
    raw = json.loads(DEFAULT_PINS_PATH.read_text(encoding="utf-8"))
    # Spoofing Vaultwarden's copyleft_class as permissive while license is AGPL-3.0 must fail!
    spoof = json.loads(json.dumps(raw))
    spoof["services"]["vaultwarden"]["copyleft_class"] = "permissive"
    spoof["services"]["vaultwarden"]["allow_in_public_image"] = True
    p = tmp_path / "spoof.json"
    p.write_text(json.dumps(spoof), encoding="utf-8")
    with pytest.raises(ValueError, match="disagrees with license"):
        load_ecosystem_pins(p, as_of=AS_OF, allow_placeholder_digests=True)

    # Newline injection in service name must fail!
    pins = load_ecosystem_pins(DEFAULT_PINS_PATH, as_of=AS_OF, allow_placeholder_digests=True)
    with pytest.raises(ValueError, match="invalid service name"):
        render_systemd_unit("evil\nUser=root", pins["services"]["pocket-id"])

    assert derive_copyleft_class("AGPL-3.0") == "agpl"
    assert derive_copyleft_class("GPL-2.0") == "gpl"
    assert derive_copyleft_class("Apache-2.0") == "permissive"


def test_render_systemd_unit_stop_condition_mounts_and_shared_immich_secrets():
    pins = load_ecosystem_pins(DEFAULT_PINS_PATH, as_of=AS_OF, allow_placeholder_digests=True)
    # Core ecosystem services (Home Assistant, Vaultwarden) must NOT have STOP ConditionPathExists!
    ha_unit = render_systemd_unit("home-assistant", pins["services"]["home-assistant"])
    assert "ConditionPathExists=!/run/troll-stop-keys/STOP" not in ha_unit
    assert "--volume=/var/lib/hive-ecosystem/data/home-assistant/config:/config:Z" in ha_unit
    assert "NoNewPrivileges" not in ha_unit

    # AI-slice services MUST have STOP ConditionPathExists and WantedBy=troll-ai.target
    nr_unit = render_systemd_unit("node-red", pins["services"]["node-red"])
    assert "ConditionPathExists=!/run/troll-stop-keys/STOP" in nr_unit
    assert "Slice=troll-ai-eco.slice" in nr_unit
    assert "WantedBy=troll-ai.target" in nr_unit

    # Immich server & postgres share the exact same secret name with distinct env vars
    im_srv = render_systemd_unit("immich-server", pins["services"]["immich-server"])
    im_pg = render_systemd_unit("immich-postgres", pins["services"]["immich-postgres"])
    assert "--secret=hxeco_immich_db_password,type=mount,target=/run/secrets/db_password" in im_srv
    assert "--env=DB_PASSWORD_FILE=/run/secrets/db_password" in im_srv
    assert "--secret=hxeco_immich_db_password,type=mount,target=/run/secrets/db_password" in im_pg
    assert "--env=POSTGRES_PASSWORD_FILE=/run/secrets/db_password" in im_pg
    assert "--volume=/var/lib/hive-ecosystem/data/immich-postgres/pgdata:/var/lib/postgresql/data:Z" in im_pg


def test_render_caddyfile_does_not_publish_unprovisioned_public_services():
    pins = load_ecosystem_pins(DEFAULT_PINS_PATH, as_of=AS_OF, allow_placeholder_digests=True)
    pub_caddy = render_caddyfile(pins, "lite", "hive.home.arpa", image_mode="public", include_user_pull=False)
    assert "auth.hive.home.arpa" in pub_caddy
    assert "vault.hive.home.arpa" not in pub_caddy  # AGPL Vaultwarden not provisioned in public image!
    assert "dns.hive.home.arpa" not in pub_caddy

    owner_caddy = render_caddyfile(pins, "lite", "hive.home.arpa", image_mode="owner", include_user_pull=False)
    assert "vault.hive.home.arpa" in owner_caddy


def test_provision_ecosystem_scaffold_gate_luks_and_rollback_stamp(tmp_path: Path):
    state = tmp_path / "state"
    etc = tmp_path / "etc"

    # Live host provisioning refuses until VM runtime plumbing lands
    with pytest.raises(NotImplementedError, match="VM runtime wiring"):
        provision_ecosystem(
            state_root=state, etc_root=etc, tier="lite", dry_run_scaffold=False, allow_placeholder_digests=True, as_of=AS_OF
        )

    # Owner mode + unlocked drive + vaultwarden refused
    with pytest.raises(PermissionError, match="LUKS is off"):
        provision_ecosystem(
            state_root=state, etc_root=etc, tier="lite", image_mode="owner", luks_enabled=False,
            allow_placeholder_digests=True, as_of=AS_OF,
        )

    # Public scaffold lite: Vaultwarden NOT in Caddyfile, shared secrets created, rollback stamp preserved
    res = provision_ecosystem(
        state_root=state, etc_root=etc, tier="lite", image_mode="public", luks_enabled=True,
        enable_lan_https=True, allow_placeholder_digests=True, as_of=AS_OF,
    )
    assert res["ok"] is True
    assert res["scaffold_only"] is True
    caddy = (etc / "caddy" / "Caddyfile").read_text(encoding="utf-8")
    assert "vault.hive.home.arpa" not in caddy
    assert "auth.hive.home.arpa" in caddy

    # Overlapping subid range rejected
    with pytest.raises(ValueError, match="overlaps"):
        ensure_subid_entry(etc / "subuid", user="other", start=500001000, count=1000)


def test_real_shipped_troll_eco_door_py_and_overlay_wiring(tmp_path: Path):
    door = _load_real_door()
    installed_pins = REAL_OS_ROOT / "overlay" / "usr" / "share" / "hexgenie" / "ecosystem-pins.json"
    assert installed_pins.is_file()

    # Unhashable verb (list) must NOT raise TypeError!
    bad = door.handle_request({"verb": ["status"]}, eco_root=tmp_path, pins_file=installed_pins)
    assert bad["ok"] is False

    # tier_catalog works against the real installed manifest
    cat = door.handle_request({"verb": "tier_catalog", "tier": "lite", "image_mode": "public"}, eco_root=tmp_path, pins_file=installed_pins)
    assert cat["ok"] is True
    assert "pocket-id" in cat["offline_included"]
    assert "vaultwarden" in cat["user_pull_required"]

    # nft_rules_preview aligns with factory.render_nftables_update
    prev = door.handle_request(
        {"verb": "nft_rules_preview", "online": True, "enable_lan_https": True, "enable_dns_redirect": True, "enable_wireguard": True},
        eco_root=tmp_path,
        pins_file=installed_pins,
    )
    assert prev["rules"] == render_nftables_update(online=True, enable_lan_https=True, enable_dns_redirect=True, enable_wireguard=True)

    # Door service must NOT have RuntimeDirectory=troll-eco (deletes socket on idle exit!)
    door_svc = (REAL_OS_ROOT / "overlay" / "etc" / "systemd" / "system" / "troll-eco-door.service").read_text(encoding="utf-8")
    assert "RuntimeDirectory=" not in door_svc

    # builder.sh must enable troll-eco-door.socket in both MUST_BE_ON and systemctl enable
    builder_sh = (REAL_OS_ROOT / "builder.sh").read_text(encoding="utf-8")
    assert builder_sh.count("troll-eco-door.socket") >= 2

    # nftables.conf hxeco_egress must allow @dns4/@dns6 port 53 and restrict WAN to 80/443 (rejecting port 25)
    nft = (REAL_OS_ROOT / "overlay" / "etc" / "nftables.conf").read_text(encoding="utf-8")
    hx_block = nft.split("chain hxeco_egress {", 1)[1].split("\n  }\n", 1)[0]
    assert "ip daddr @dns4 meta l4proto { tcp, udp } th dport 53 accept" in hx_block
    assert "tcp dport { 80, 443 } accept" in hx_block
    assert "reject with icmpx admin-prohibited" in hx_block

    # troll-backup.py must NOT exclude immich-postgres/pgdata without a live dump job
    backup_src = (REAL_OS_ROOT / "overlay" / "usr" / "libexec" / "hexgenie" / "troll-backup.py").read_text(encoding="utf-8")
    assert "immich-postgres/pgdata" not in backup_src


def test_validate_domain_wireguard_and_oci_scan(tmp_path: Path):
    assert validate_domain("Hive.Home.ARPA.") == "hive.home.arpa"
    with pytest.raises(ValueError):
        validate_domain("hive.local")
    assert "ListenPort = 51820" in render_wireguard_config()

    dirty = tmp_path / "dirty.tar"
    with tarfile.open(dirty, "w") as tf:
        sec = b"-----BEGIN RSA PRIVATE KEY-----\nMIIE...\n-----END RSA PRIVATE KEY-----\n"
        info = tarfile.TarInfo("layer/id_rsa")
        info.size = len(sec)
        tf.addfile(info, io.BytesIO(sec))
    with pytest.raises(ValueError, match="private key found"):
        scan_oci_archive_for_secrets_and_hash(dirty)

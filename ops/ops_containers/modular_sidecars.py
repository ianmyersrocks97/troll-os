"""Digest-pinned rootless Podman bundle factory for Wave 2 modular sidecars (LocalAI, Open WebUI, Khoj).

Reuses podman_ops_factory invariants:
- Rootless Podman inside D:\\WSL\\hexgenie; never Docker Desktop, never touches MOM-Postiz.
- Strictly digest-pinned refs, >= 7-day release-age gate, os_image_allowed=False, d13_counsel_cleared=False.
- Strictly loopback binds inside 127.0.0.1:18710-18780; reserved ports include Wyoming 10200-10400.
- Enforces Ian's 25 Dec 2026 C: free-space floor (OWNER_C_FREE_FLOOR_GB = 25).
- Zero image pulls, zero live starts, zero secret env vars.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from ops.ops_containers import podman_ops_factory as base

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"
OWNER_C_FREE_FLOOR_GB = 25
MIN_RELEASE_AGE_DAYS = 7
MODULAR_PORT_MIN = 18710
MODULAR_PORT_MAX = 18780
WYOMING_PORTS = frozenset(range(10200, 10401))
RESERVED_PORTS = base.RESERVED_PORTS | WYOMING_PORTS
DEFAULT_MODULAR_PINS_PATH = Path(__file__).with_name("modular-pins.json")
SUPPORTED_MODULES = ("localai", "open_webui", "khoj")

_SAFE_ENV_BY_MODULE: dict[str, dict[str, str]] = {
    "localai": {
        "ADDRESS": "127.0.0.1:8080",
        "LOCALAI_MODELS_PATH": "/models",
        "LOCALAI_DISABLE_METRICS": "true",
    },
    "open_webui": {
        "OPENAI_API_BASE_URL": "http://127.0.0.1:8080/v1",
        "ENABLE_TELEMETRY": "false",
        "SCARF_NO_ANALYTICS": "true",
        "DO_NOT_TRACK": "true",
        "ENABLE_VERSION_UPDATE_CHECK": "false",
        "OFFLINE_MODE": "true",
        "WEBUI_AUTH": "true",
    },
    "khoj": {
        "KHOJ_TELEMETRY_DISABLE": "true",
        "POSTHOG_DISABLED": "true",
        "DO_NOT_TRACK": "true",
        "KHOJ_ALLOW_SIGNUP": "false",
        "KHOJ_NO_SSL": "true",
        "KHOJ_DOMAIN": "127.0.0.1",
    },
}


def check_c_drive_floor(min_free_gb: float = OWNER_C_FREE_FLOOR_GB, *, free_bytes: int | None = None) -> dict[str, Any]:
    """Check C: free space against Ian's 25 GB floor (never alters historical D23 doc)."""
    floor = float(min_free_gb)
    if floor <= 0:
        raise ValueError("min_free_gb must be positive")
    raw_free = shutil.disk_usage("C:\\").free if free_bytes is None else int(free_bytes)
    free_gb = raw_free / (1024 ** 3)
    return {
        "drive": "C:",
        "free_bytes": raw_free,
        "free_gb": round(free_gb, 2),
        "floor_gb": floor,
        "ok": free_gb >= floor,
        "headroom_gb": round(free_gb - floor, 2),
    }


def load_modular_pins(path: Path | None = None, *, as_of: str | None = None) -> dict[str, Any]:
    pin_file = Path(path) if path is not None else DEFAULT_MODULAR_PINS_PATH
    for anc in (pin_file, *pin_file.parents):
        if base._is_link_or_reparse(anc):
            raise ValueError(f"refusing symlink/reparse modular pin file path: {anc}")
    data = json.loads(pin_file.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("modular-pins.json schema_version must be 1")
    if data.get("runtime") != base.RUNTIME_ENGINE or data.get("wsl_distro") != base.WSL_DISTRO:
        raise ValueError("modular-pins.json runtime/wsl_distro mismatch")
    if data.get("containers_pulled") is not False or data.get("containers_tested_live") is not False:
        raise ValueError("modular-pins.json must remain unpulled/untested")
    if data.get("d13_counsel_cleared") is not False or data.get("root_pins_yaml_untouched") is not True:
        raise ValueError("modular-pins.json counsel/pins invariants violated")
    if data.get("owner_c_free_floor_gb") != OWNER_C_FREE_FLOOR_GB:
        raise ValueError(f"owner_c_free_floor_gb must be {OWNER_C_FREE_FLOOR_GB}")

    checked_dt = base._parse_utc_iso(data.get("checked_at"), "checked_at")
    if as_of is None:
        now_utc = datetime.now(timezone.utc)
        if checked_dt > now_utc + timedelta(minutes=5):
            raise ValueError("checked_at is in the future")
        ref_time = min(checked_dt, now_utc)
    else:
        ref_time = base._parse_utc_iso(as_of, "as_of")
    min_age = timedelta(days=MIN_RELEASE_AGE_DAYS)

    images = data.get("images")
    if not isinstance(images, dict) or any(k not in images for k in SUPPORTED_MODULES):
        raise ValueError(f"modular-pins.json must define all of {SUPPORTED_MODULES}")

    seen_ports: set[int] = set()
    for key, entry in sorted(images.items()):
        base.validate_digest_pinned_image(entry.get("ref"), f"images.{key}.ref")
        amd64 = entry.get("amd64_digest")
        if not isinstance(amd64, str) or not base._DIGEST_RE.fullmatch(amd64):
            raise ValueError(f"images.{key}.amd64_digest invalid")
        pub_dt = base._parse_utc_iso(entry.get("published_at"), f"images.{key}.published_at")
        age = ref_time - pub_dt
        if age < timedelta(0):
            raise ValueError(f"images.{key}.published_at is in the future")
        if age < min_age:
            raise ValueError(f"images.{key} fails {MIN_RELEASE_AGE_DAYS}-day release age gate")
        if entry.get("os_image_allowed") is not False:
            raise ValueError(f"images.{key}.os_image_allowed must remain false")
        if entry.get("runtime_status") != "PINNED_NOT_PULLED":
            raise ValueError(f"images.{key}.runtime_status must remain 'PINNED_NOT_PULLED'")
        if entry.get("legal_signoff") != "HOLD (D13 counsel)":
            raise ValueError(f"images.{key}.legal_signoff must remain 'HOLD (D13 counsel)'")
        port = entry.get("loopback_port")
        if type(port) is not int or not MODULAR_PORT_MIN <= port <= MODULAR_PORT_MAX:
            raise ValueError(f"images.{key}.loopback_port must be in [{MODULAR_PORT_MIN}, {MODULAR_PORT_MAX}]")
        if port in RESERVED_PORTS or port in seen_ports:
            raise ValueError(f"images.{key}.loopback_port {port} collides with reserved or duplicate port")
        seen_ports.add(port)
        if key == "localai":
            vol = str(entry.get("models_volume_host", ""))
            if not vol.upper().startswith("D:\\"):
                raise ValueError(f"localai models_volume_host must be on D:\\ (got {vol!r})")
    return data


def generate_sidecar_bundle(
    module_id: str,
    out_dir: str | Path | None = None,
    *,
    pins_path: Path | None = None,
    as_of: str | None = None,
) -> dict[str, Any]:
    if module_id not in SUPPORTED_MODULES:
        raise ValueError(f"unsupported module_id {module_id!r}; expected one of {SUPPORTED_MODULES}")
    pins = load_modular_pins(pins_path, as_of=as_of)
    entry = pins["images"][module_id]
    svc_name = module_id.replace("_", "-")
    volumes: list[str] = []
    if module_id == "localai":
        volumes.append("/mnt/d/Models/localai:/models:ro")
    compose = {
        "name": f"hive-mod-{svc_name}",
        "services": {
            svc_name: {
                "image": entry["ref"],
                "restart": "no",
                "read_only": False,
                "security_opt": ["no-new-privileges:true"],
                "cap_drop": ["ALL"],
                "ports": [f"127.0.0.1:{entry['loopback_port']}:{entry['container_port']}"],
                "environment": dict(_SAFE_ENV_BY_MODULE[module_id]),
                **({"volumes": volumes} if volumes else {}),
                "networks": ["internal_mod_net"],
            }
        },
        "networks": {
            "internal_mod_net": {"internal": True},
        },
    }
    compose_text = yaml.safe_dump(compose, sort_keys=False)
    manifest = {
        "schema_version": 1,
        "module_id": module_id,
        "runtime": base.RUNTIME_ENGINE,
        "wsl_distro": base.WSL_DISTRO,
        "owner_c_free_floor_gb": OWNER_C_FREE_FLOOR_GB,
        "image_ref": entry["ref"],
        "loopback_port": entry["loopback_port"],
        "os_image_allowed": False,
        "d13_counsel_cleared": False,
        "containers_pulled": False,
        "files_sha256": {
            "podman-compose.yml": base._sha256_text(compose_text),
        },
    }
    manifest_text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    bundle = {
        "module_id": module_id,
        "manifest": manifest,
        "files": {
            "podman-compose.yml": compose_text,
            "manifest.json": manifest_text,
        },
    }
    if out_dir is not None:
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=True)
        for name, text in bundle["files"].items():
            (dest / name).write_text(text, encoding="utf-8", newline="\n")
    return bundle


def validate_sidecar_bundle(bundle_dir: str | Path) -> list[str]:
    root = Path(bundle_dir)
    errors: list[str] = []
    manifest_path = root / "manifest.json"
    compose_path = root / "podman-compose.yml"
    if not manifest_path.is_file() or not compose_path.is_file():
        return ["missing manifest.json or podman-compose.yml"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    compose_text = compose_path.read_text(encoding="utf-8")
    if manifest.get("files_sha256", {}).get("podman-compose.yml") != base._sha256_text(compose_text):
        errors.append("compose sha256 mismatch")
    for flag, expected in (("os_image_allowed", False), ("d13_counsel_cleared", False), ("containers_pulled", False)):
        if manifest.get(flag) is not expected:
            errors.append(f"{flag} must remain {expected}")
    doc = yaml.safe_load(compose_text)
    svcs = doc.get("services") or {}
    if len(svcs) != 1:
        errors.append("sidecar bundle must contain exactly 1 service")
    for sname, svc in svcs.items():
        try:
            base.validate_digest_pinned_image(svc.get("image"), sname)
        except ValueError as exc:
            errors.append(str(exc))
        for p in svc.get("ports") or []:
            m = base._PORT_MAP_RE.fullmatch(str(p))
            if not m:
                errors.append(f"non-loopback port mapping: {p}")
            else:
                hp = int(m.group(1))
                if not MODULAR_PORT_MIN <= hp <= MODULAR_PORT_MAX or hp in RESERVED_PORTS:
                    errors.append(f"port {hp} outside approved modular range or reserved")
        for k in (svc.get("environment") or {}):
            if base._FORBIDDEN_ENV_KEY_RE.search(str(k)):
                errors.append(f"secret-like env var forbidden: {k}")
        for v in svc.get("volumes") or []:
            if str(v).lower().startswith(("/mnt/c/", "c:", "c:\\")):
                errors.append(f"C: drive volume forbidden: {v}")
    return errors

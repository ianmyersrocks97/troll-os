"""Digest-pinned rootless Podman bundle factory for Wave 2 modular sidecars (LocalAI, Open WebUI, Khoj).

Reuses podman_ops_factory invariants:
- Rootless Podman inside D:\\WSL\\hexgenie; never Docker Desktop, never touches MOM-Postiz.
- Strictly digest-pinned refs, >= 7-day release-age gate, os_image_allowed=False, d13_counsel_cleared=False.
- Strictly loopback binds inside 127.0.0.1:18710-18780; reserved ports include Wyoming 10200-10400.
- Dual networks: mod_edge_net (loopback publish) + mod_internal_net (internal-only service mesh / DB).
- Enforces Ian's 25 Dec 2026 C: free-space floor (OWNER_C_FREE_FLOOR_GB = 25) in generate paths.
- Byte-for-byte canonical bundle validation (matching audit_ops_bundle).
- Zero image pulls, zero live starts, zero inline secret env vars.
"""
from __future__ import annotations

import json
import shutil
import sys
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
REQUIRED_PIN_KEYS = (*SUPPORTED_MODULES, "khoj_pgvector")
INTERNAL_SERVICES = frozenset({"khoj-db"})

_SAFE_ENV_BY_MODULE: dict[str, dict[str, str]] = {
    "localai": {
        "ADDRESS": ":8080",
        "LOCALAI_MODELS_PATH": "/models",
        "LOCALAI_DISABLE_METRICS_ENDPOINT": "true",
    },
    "open_webui": {
        "OPENAI_API_BASE_URL": "http://localai:8080/v1",
        "OFFLINE_MODE": "true",
        "ENABLE_VERSION_UPDATE_CHECK": "false",
        "WEBUI_AUTH": "true",
        "ENABLE_SIGNUP": "false",
        "SCARF_NO_ANALYTICS": "true",
        "DO_NOT_TRACK": "true",
    },
    "khoj": {
        "KHOJ_TELEMETRY_DISABLE": "True",
        "KHOJ_NO_HTTPS": "True",
        "KHOJ_DEBUG": "False",
        "KHOJ_DOMAIN": "127.0.0.1",
        "KHOJ_ALLOWED_DOMAIN": "127.0.0.1",
        "KHOJ_ADMIN_EMAIL": "owner@localhost",
        "POSTGRES_DB": "khoj_db",
        "POSTGRES_USER": "khoj_app",
        "POSTGRES_HOST": "khoj-db",
        "POSTGRES_PORT": "5432",
    },
}

_KHOJ_ENTRY_SH = (
    "#!/bin/sh\n"
    "set -eu\n"
    "for f in /run/secrets/khoj_db_password /run/secrets/khoj_admin_password /run/secrets/khoj_django_secret_key; do\n"
    "  if [ ! -r \"$f\" ] || ! grep -q '[^[:space:]]' \"$f\"; then\n"
    "    echo \"missing or empty khoj secret: $f\" >&2\n"
    "    exit 1\n"
    "  fi\n"
    "done\n"
    "POSTGRES_PASSWORD=$(tr -d '\\r\\n' < /run/secrets/khoj_db_password)\n"
    "KHOJ_ADMIN_PASSWORD=$(tr -d '\\r\\n' < /run/secrets/khoj_admin_password)\n"
    "KHOJ_DJANGO_SECRET_KEY=$(tr -d '\\r\\n' < /run/secrets/khoj_django_secret_key)\n"
    "export POSTGRES_PASSWORD KHOJ_ADMIN_PASSWORD KHOJ_DJANGO_SECRET_KEY\n"
    "exec \"$@\"\n"
)


def check_c_drive_floor(min_free_gb: float = OWNER_C_FREE_FLOOR_GB, *, free_bytes: int | None = None) -> dict[str, Any]:
    """Check C: free space against Ian's 25 GB floor (never alters historical D23 doc)."""
    floor = float(min_free_gb)
    if floor <= 0:
        raise ValueError("min_free_gb must be positive")
    if free_bytes is None:
        if sys.platform != "win32":
            return {
                "drive": "C:",
                "free_bytes": None,
                "free_gb": None,
                "floor_gb": floor,
                "ok": False,
                "headroom_gb": None,
                "error": "non_windows_platform",
            }
        raw_free = shutil.disk_usage("C:\\").free
    else:
        raw_free = int(free_bytes)
    free_gb = raw_free / (1024 ** 3)
    return {
        "drive": "C:",
        "free_bytes": raw_free,
        "free_gb": round(free_gb, 2),
        "floor_gb": floor,
        "ok": free_gb >= floor,
        "headroom_gb": round(free_gb - floor, 2),
    }


def _require_c_floor(*, free_bytes: int | None = None) -> dict[str, Any]:
    floor = check_c_drive_floor(OWNER_C_FREE_FLOOR_GB, free_bytes=free_bytes)
    if not floor["ok"]:
        raise RuntimeError(
            f"C: free space {floor['free_gb']} GB is below {floor['floor_gb']} GB owner floor"
        )
    return floor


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
    if not isinstance(images, dict) or any(k not in images for k in REQUIRED_PIN_KEYS):
        raise ValueError(f"modular-pins.json must define all of {REQUIRED_PIN_KEYS}")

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
        if key == "khoj_pgvector":
            if port is not None:
                raise ValueError(f"internal image images.{key}.loopback_port must be null")
        else:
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


def _build_compose_doc(module_id: str, pins: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    entry = pins["images"][module_id]
    svc_name = module_id.replace("_", "-")
    extra_files: dict[str, str] = {}
    volumes_top: dict[str, Any] = {}
    secrets_top: dict[str, Any] = {}
    networks: dict[str, Any] = {
        "mod_edge_net": {"driver": "bridge"},
        "mod_internal_net": {"driver": "bridge", "internal": True},
    }
    services: dict[str, Any] = {}

    if module_id == "localai":
        volumes_top["localai_cfg"] = {}
        services[svc_name] = {
            "image": entry["ref"],
            "user": "10001:10001",
            "restart": "no",
            "read_only": False,
            "security_opt": ["no-new-privileges:true"],
            "cap_drop": ["ALL"],
            "ports": [f"127.0.0.1:{entry['loopback_port']}:{entry['container_port']}"],
            "environment": dict(_SAFE_ENV_BY_MODULE[module_id]),
            "volumes": ["/mnt/d/Models/localai:/models:ro", "localai_cfg:/configuration"],
            "networks": ["mod_edge_net", "mod_internal_net"],
            "mem_limit": "4096m",
            "cpus": "2.0",
            "pids_limit": 256,
            "healthcheck": {
                "test": ["CMD", "curl", "-fsS", "http://127.0.0.1:8080/readyz"],
                "interval": "30s",
                "timeout": "5s",
                "retries": 3,
                "start_period": "30s",
            },
        }
    elif module_id == "open_webui":
        volumes_top["open_webui_data"] = {}
        services[svc_name] = {
            "image": entry["ref"],
            "restart": "no",
            "read_only": False,
            "security_opt": ["no-new-privileges:true"],
            "cap_drop": ["ALL"],
            "ports": [f"127.0.0.1:{entry['loopback_port']}:{entry['container_port']}"],
            "environment": dict(_SAFE_ENV_BY_MODULE[module_id]),
            "volumes": ["open_webui_data:/app/backend/data"],
            "networks": ["mod_edge_net", "mod_internal_net"],
            "mem_limit": "2048m",
            "cpus": "1.5",
            "pids_limit": 256,
            "healthcheck": {
                "test": ["CMD", "curl", "-fsS", "http://127.0.0.1:8080/health"],
                "interval": "30s",
                "timeout": "5s",
                "retries": 3,
                "start_period": "45s",
            },
        }
    elif module_id == "khoj":
        pg_entry = pins["images"]["khoj_pgvector"]
        volumes_top["khoj_db_data"] = {}
        volumes_top["khoj_config"] = {}
        secrets_top = {
            "khoj_db_password": {"file": "${HEXGENIE_MOD_SECRETS_DIR}/khoj_db_password"},
            "khoj_admin_password": {"file": "${HEXGENIE_MOD_SECRETS_DIR}/khoj_admin_password"},
            "khoj_django_secret_key": {"file": "${HEXGENIE_MOD_SECRETS_DIR}/khoj_django_secret_key"},
        }
        extra_files["khoj/entrypoint-secrets.sh"] = _KHOJ_ENTRY_SH
        services["khoj-db"] = {
            "image": pg_entry["ref"],
            "user": "999:999",
            "restart": "no",
            "read_only": True,
            "security_opt": ["no-new-privileges:true"],
            "cap_drop": ["ALL"],
            "tmpfs": [
                "/tmp:rw,noexec,nosuid,size=128m",
                "/var/run/postgresql:rw,noexec,nosuid,size=32m",
            ],
            "volumes": ["khoj_db_data:/var/lib/postgresql/data"],
            "secrets": ["khoj_db_password"],
            "environment": {
                "POSTGRES_DB": "khoj_db",
                "POSTGRES_USER": "khoj_app",
                "POSTGRES_PASSWORD_FILE": "/run/secrets/khoj_db_password",
            },
            "networks": ["mod_internal_net"],
            "mem_limit": "768m",
            "cpus": "1.0",
            "pids_limit": 128,
            "healthcheck": {
                "test": ["CMD", "pg_isready", "-h", "127.0.0.1", "-U", "khoj_app", "-d", "khoj_db"],
                "interval": "15s",
                "timeout": "5s",
                "retries": 5,
                "start_period": "20s",
            },
        }
        services["khoj"] = {
            "image": entry["ref"],
            "restart": "no",
            "read_only": False,
            "security_opt": ["no-new-privileges:true"],
            "cap_drop": ["ALL"],
            "entrypoint": ["/bin/sh", "/usr/local/bin/hexgenie-khoj-entry.sh"],
            "command": ["python3", "src/khoj/main.py", "--host=0.0.0.0", "--port=42110", "--non-interactive"],
            "ports": [f"127.0.0.1:{entry['loopback_port']}:{entry['container_port']}"],
            "environment": dict(_SAFE_ENV_BY_MODULE[module_id]),
            "secrets": ["khoj_db_password", "khoj_admin_password", "khoj_django_secret_key"],
            "volumes": [
                "./khoj/entrypoint-secrets.sh:/usr/local/bin/hexgenie-khoj-entry.sh:ro",
                "khoj_config:/root/.khoj",
            ],
            "depends_on": {"khoj-db": {"condition": "service_healthy"}},
            "networks": ["mod_edge_net", "mod_internal_net"],
            "mem_limit": "2048m",
            "cpus": "1.5",
            "pids_limit": 256,
            "healthcheck": {
                "test": ["CMD", "curl", "-fsS", "http://127.0.0.1:42110/api/health"],
                "interval": "30s",
                "timeout": "5s",
                "retries": 3,
                "start_period": "60s",
            },
        }

    doc: dict[str, Any] = {
        "name": f"hive-mod-{svc_name}",
        "services": services,
        "networks": networks,
    }
    if volumes_top:
        doc["volumes"] = volumes_top
    if secrets_top:
        doc["secrets"] = secrets_top
    return doc, extra_files


def generate_sidecar_bundle(
    module_id: str,
    out_dir: str | Path | None = None,
    *,
    pins_path: Path | None = None,
    as_of: str | None = None,
    free_bytes: int | None = None,
) -> dict[str, Any]:
    if module_id not in SUPPORTED_MODULES:
        raise ValueError(f"unsupported module_id {module_id!r}; expected one of {SUPPORTED_MODULES}")
    _require_c_floor(free_bytes=free_bytes)
    pins = load_modular_pins(pins_path, as_of=as_of)
    entry = pins["images"][module_id]
    compose_doc, extra_files = _build_compose_doc(module_id, pins)
    compose_text = yaml.safe_dump(compose_doc, sort_keys=False)
    files: dict[str, str] = {"podman-compose.yml": compose_text, **extra_files}
    file_hashes = {k: base._sha256_text(v) for k, v in sorted(files.items())}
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
        "files_sha256": file_hashes,
    }
    files["manifest.json"] = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    bundle = {
        "module_id": module_id,
        "manifest": manifest,
        "files": files,
    }
    if out_dir is not None:
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="\n")
    return bundle


def _is_forbidden_volume(vol: str) -> bool:
    low = str(vol).strip().lower()
    if low.startswith(("/mnt/c/", "c:", "c:\\", "/:/")):
        return True
    src = low.split(":", 1)[0].strip()
    return src == "/"


def validate_sidecar_bundle(
    bundle_dir: str | Path,
    *,
    pins_path: Path | None = None,
    as_of: str | None = None,
) -> list[str]:
    root = Path(bundle_dir)
    errors: list[str] = []
    manifest_path = root / "manifest.json"
    compose_path = root / "podman-compose.yml"
    if not manifest_path.is_file() or not compose_path.is_file():
        return ["missing manifest.json or podman-compose.yml"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [f"invalid manifest.json: {exc}"]
    compose_text = compose_path.read_text(encoding="utf-8")
    if manifest.get("files_sha256", {}).get("podman-compose.yml") != base._sha256_text(compose_text):
        errors.append("compose sha256 mismatch")
    for flag, expected in (("os_image_allowed", False), ("d13_counsel_cleared", False), ("containers_pulled", False)):
        if manifest.get(flag) is not expected:
            errors.append(f"{flag} must remain {expected}")
    try:
        pins = load_modular_pins(pins_path, as_of=as_of)
    except (ValueError, OSError) as exc:
        return [*errors, f"modular-pins.json invalid: {exc}"]
    allowed_refs = {entry["ref"] for entry in pins["images"].values()}
    try:
        doc = yaml.load(compose_text, Loader=base._UniqueKeyLoader)
    except yaml.YAMLError as exc:
        return [*errors, f"invalid YAML: {exc}"]
    if not isinstance(doc, dict):
        return [*errors, "compose root must be a mapping"]

    networks = doc.get("networks")
    if not isinstance(networks, dict) or (networks.get("mod_internal_net") or {}).get("internal") is not True:
        errors.append("network mod_internal_net must have internal: true")

    svcs = doc.get("services") or {}
    if not isinstance(svcs, dict) or not svcs:
        errors.append("sidecar bundle must define non-empty services")
    for sname, svc in sorted(svcs.items()):
        if not isinstance(svc, dict):
            errors.append(f"service {sname!r} must be a mapping")
            continue
        img = svc.get("image")
        try:
            base.validate_digest_pinned_image(img, sname)
        except ValueError as exc:
            errors.append(str(exc))
        else:
            if img not in allowed_refs:
                errors.append(f"service {sname!r} image not in modular-pins.json: {img!r}")
        if svc.get("privileged") is True:
            errors.append(f"service {sname!r} must not set privileged: true")
        if svc.get("cap_add"):
            errors.append(f"service {sname!r} must not set cap_add")
        if svc.get("cap_drop") != ["ALL"]:
            errors.append(f"service {sname!r} cap_drop must be ['ALL']")
        sec_opt = svc.get("security_opt")
        if not isinstance(sec_opt, list) or "no-new-privileges:true" not in sec_opt:
            errors.append(f"service {sname!r} security_opt must include 'no-new-privileges:true'")
        if svc.get("network_mode") == "host":
            errors.append(f"service {sname!r} must not use network_mode: host")
        if svc.get("restart") != "no":
            errors.append(f"service {sname!r} restart must be 'no'")
        if "env_file" in svc:
            errors.append(f"service {sname!r} must not use env_file")
        user_val = str(svc.get("user", "")).strip()
        if user_val in ("0", "0:0", "root", "root:root"):
            errors.append(f"service {sname!r} must not run as root user {user_val!r}")
        for req_key in ("mem_limit", "cpus", "pids_limit", "healthcheck"):
            if not svc.get(req_key):
                errors.append(f"service {sname!r} missing required hardening key {req_key!r}")
        ports = svc.get("ports") or []
        if ports and sname in INTERNAL_SERVICES:
            errors.append(f"internal service {sname!r} must not publish ports")
        for p in ports:
            m = base._PORT_MAP_RE.fullmatch(str(p))
            if not m:
                errors.append(f"non-loopback port mapping: {p}")
            else:
                hp = int(m.group(1))
                if not MODULAR_PORT_MIN <= hp <= MODULAR_PORT_MAX or hp in RESERVED_PORTS:
                    errors.append(f"port {hp} outside approved modular range or reserved")
        env = svc.get("environment") or {}
        if isinstance(env, dict):
            for k in env:
                if base._FORBIDDEN_ENV_KEY_RE.search(str(k)) and not str(k).endswith("_FILE"):
                    errors.append(f"secret-like env var forbidden: {k}")
        for v in svc.get("volumes") or []:
            if _is_forbidden_volume(str(v)):
                errors.append(f"forbidden host volume mount: {v}")

    mod_id = manifest.get("module_id")
    if mod_id not in SUPPORTED_MODULES:
        errors.append(f"unknown module_id in manifest: {mod_id!r}")
    else:
        canonical = generate_sidecar_bundle(
            mod_id,
            pins_path=pins_path,
            as_of=as_of,
            free_bytes=100 * (1024 ** 3),
        )
        expected_files = canonical["files"]
        actual_bytes: dict[str, bytes] = {}
        for p in sorted(root.rglob("*")):
            if p.is_file():
                rel = p.relative_to(root).as_posix()
                actual_bytes[rel] = p.read_bytes()
        if sorted(actual_bytes.keys()) != sorted(expected_files.keys()):
            errors.append(
                f"bundle file set mismatch: got {sorted(actual_bytes.keys())}, expected {sorted(expected_files.keys())}"
            )
        for rel, want in expected_files.items():
            got = actual_bytes.get(rel)
            if got is not None and got != want.encode("utf-8"):
                errors.append(f"canonical byte mismatch for {rel}")
    return errors

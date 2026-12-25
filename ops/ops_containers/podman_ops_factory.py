"""Hardened, digest-pinned rootless Podman ops-container bundle factory (Wave 5).

Charter §12 annotations:
- HANDSFREE_LEVEL = "H0"
- DATA_CLASS_MAX = "P0"
- Runtime target: rootless Podman inside D:\\WSL\\hexgenie (D22); never Docker Desktop,
  never touches MOM-Postiz or .wslconfig.
- Single source of truth for container digests: ops/ops_containers/ops-pins.json
  (root pins.yaml stays frozen for historical S0-02/A2 hash locks).
- Single shared Postgres server with separate database and non-superuser role per app
  (AGENTS.md:29); DB, Valkey, wger-web, and Celery stay strictly on internal networks
  with zero published ports.
- Edge ports bind strictly to 127.0.0.1 on non-colliding ports (Actual 18610, wger 18650).
- Containers are NOT pulled or started here; D13 counsel sign-off remains HOLD.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

import yaml

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"
RUNTIME_ENGINE = "rootless_podman_wsl_hexgenie"
WSL_DISTRO = "hexgenie"
WSL_PATH = r"D:\WSL\hexgenie"
CONTAINERS_PULLED = False
CONTAINERS_TESTED_LIVE = False
D13_COUNSEL_CLEARED = False
MIN_RELEASE_AGE_DAYS = 7

DEFAULT_PINS_PATH = Path(__file__).with_name("ops-pins.json")
ALLOWED_PROFILES = ("actual", "actual_and_wger")
REQUIRED_IMAGE_KEYS = ("actual_server", "postgres", "wger_server", "valkey", "nginx")
EDGE_IMAGE_KEYS = frozenset({"actual_server", "nginx"})
INTERNAL_IMAGE_KEYS = frozenset({"postgres", "valkey", "wger_server"})
EDGE_SERVICES = frozenset({"actual", "wger-nginx"})
WGER_SERVICES = frozenset({"wger-web", "wger-celery-worker", "wger-celery-beat"})
INTERNAL_ONLY_NETWORKS = frozenset({"ops_db_net", "wger_internal_net"})

RESERVED_PORTS = frozenset({
    1234, 3000, 3773, 4000, 4007, 4318, 4456, 5440, 5600, 5678, 7233,
    8000, 8080, 8081, 8085, 8123, 8188, 8765, 8766, 8787, 8791,
    8796, 8797, 8798, 8799, 10102, 11434, 17493, 17494, 18887,
})

_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::[0-9]{1,5})?$")
_REPO_SEG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_CTRL_OR_WS_RE = re.compile(r"[\x00-\x1f\x7f\s]")
_PORT_MAP_RE = re.compile(r"^127\.0\.0\.1:([0-9]{1,5}):([0-9]{1,5})$")
_SECRET_FILE_RE = re.compile(r"^\$\{HEXGENIE_OPS_SECRETS_DIR\}/[a-z0-9][a-z0-9._-]{0,63}$")
_FORBIDDEN_TAG_RE = re.compile(
    r":(?:latest|stable|main-latest|main-stable|dev|main|rawhide|edge|nightly|alpine|[0-9]+-alpine|[0-9]+\.[0-9]+-alpine)\b",
    re.IGNORECASE,
)
_FORBIDDEN_ENV_KEY_RE = re.compile(r"(?:PASSWORD|SECRET|TOKEN|API_KEY|ENCRYPTION_KEY)", re.IGNORECASE)
_ENV_FILE_REF_RE = re.compile(r"(?:^|\W)(?:env_file|\.env(?:\.[a-z0-9_-]+)?)(?:\W|$)", re.IGNORECASE)
_WIN_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
)


class _UniqueKeyLoader(yaml.SafeLoader):
    """YAML SafeLoader that rejects duplicate mapping keys."""


def _construct_unique_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            present = key in mapping
        except TypeError as exc:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping", node.start_mark, f"unhashable key: {key!r}", key_node.start_mark
            ) from exc
        if present:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping", node.start_mark, f"duplicate key: {key!r}", key_node.start_mark
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_link_or_reparse(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return bool(getattr(st, "st_file_attributes", 0) & 0x0400)


def _validate_bundle_relpath(rel: Any) -> str:
    if not isinstance(rel, str) or not rel or _CTRL_OR_WS_RE.search(rel):
        raise ValueError(f"unsafe bundle path: {rel!r}")
    if ":" in rel or "\\" in rel or rel.startswith("/"):
        raise ValueError(f"unsafe bundle path: {rel!r}")
    for part in rel.split("/"):
        if not part or part in (".", "..") or part.endswith((".", " ")):
            raise ValueError(f"unsafe bundle path: {rel!r}")
        if part.split(".", 1)[0].upper() in _WIN_RESERVED_NAMES:
            raise ValueError(f"unsafe Windows reserved bundle path: {rel!r}")
    return rel


def validate_digest_pinned_image(ref: Any, label: str = "image") -> str:
    """Require strict host/repo@sha256:<64 hex> with zero tags."""
    if not isinstance(ref, str) or not ref or _CTRL_OR_WS_RE.search(ref):
        raise ValueError(f"{label} must be a non-empty digest-pinned image reference (got {ref!r})")
    if ref.count("@") != 1:
        raise ValueError(f"{label} must contain exactly one @sha256:<64 hex> pin (got {ref!r})")
    name_part, digest_part = ref.split("@", 1)
    if not _DIGEST_RE.fullmatch(digest_part):
        raise ValueError(f"{label} digest must match ^sha256:[0-9a-f]{{64}}$ (got {ref!r})")
    if "/" not in name_part:
        raise ValueError(f"{label} must include registry host and repository path (got {ref!r})")
    host, repo = name_part.split("/", 1)
    if not _HOST_RE.fullmatch(host) or ".." in host:
        raise ValueError(f"{label} has invalid registry host (got {ref!r})")
    if ":" in repo:
        raise ValueError(f"{label} refuses tag before @sha256 digest: {ref!r}")
    segs = repo.split("/")
    if not segs or any((not seg or seg in (".", "..") or not _REPO_SEG_RE.fullmatch(seg)) for seg in segs):
        raise ValueError(f"{label} has invalid repository path segment (got {ref!r})")
    return ref


def _parse_utc_iso(value: Any, label: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be an ISO-8601 UTC timestamp string")
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"{label} is not a valid ISO-8601 timestamp: {value!r}") from exc
    if dt.tzinfo is None:
        raise ValueError(f"{label} must include a timezone offset: {value!r}")
    return dt.astimezone(timezone.utc)


def load_ops_pins(path: Path | None = None, *, as_of: str | None = None) -> dict[str, Any]:
    """Load and validate ops/ops_containers/ops-pins.json including the 7-day release-age gate."""
    pin_file = Path(path) if path is not None else DEFAULT_PINS_PATH
    for anc in (pin_file, *pin_file.parents):
        if _is_link_or_reparse(anc):
            raise ValueError(f"refusing symlink/reparse pin file path: {anc}")
    data = json.loads(pin_file.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("ops-pins.json must be a JSON object")
    if data.get("schema_version") != 1:
        raise ValueError("ops-pins.json schema_version must be 1")
    if data.get("runtime") != RUNTIME_ENGINE:
        raise ValueError(f"ops-pins.json runtime must be {RUNTIME_ENGINE!r}")
    if data.get("wsl_distro") != WSL_DISTRO:
        raise ValueError(f"ops-pins.json wsl_distro must be {WSL_DISTRO!r}")
    if data.get("containers_pulled") is not False:
        raise ValueError("ops-pins.json containers_pulled must remain false")
    if data.get("containers_tested_live") is not False:
        raise ValueError("ops-pins.json containers_tested_live must remain false")
    if data.get("d13_counsel_cleared") is not False:
        raise ValueError("ops-pins.json d13_counsel_cleared must remain false")
    if data.get("root_pins_yaml_untouched") is not True:
        raise ValueError("ops-pins.json root_pins_yaml_untouched must be true")

    checked_dt = _parse_utc_iso(data.get("checked_at"), "checked_at")
    if as_of is None:
        now_utc = datetime.now(timezone.utc)
        if checked_dt > now_utc + timedelta(minutes=5):
            raise ValueError(f"checked_at is in the future relative to system UTC clock ({checked_dt.isoformat()})")
        ref_time = min(checked_dt, now_utc)
    else:
        ref_time = _parse_utc_iso(as_of, "as_of")
    min_age = timedelta(days=MIN_RELEASE_AGE_DAYS)

    images = data.get("images")
    if not isinstance(images, dict):
        raise ValueError("ops-pins.json images must be a mapping")
    missing = [k for k in REQUIRED_IMAGE_KEYS if k not in images]
    if missing:
        raise ValueError(f"ops-pins.json missing required image keys: {missing}")

    seen_ports: set[int] = set()
    for key, entry in sorted(images.items()):
        if not isinstance(entry, dict):
            raise ValueError(f"image entry {key!r} must be an object")
        validate_digest_pinned_image(entry.get("ref"), f"images.{key}.ref")
        amd64 = entry.get("amd64_digest")
        if not isinstance(amd64, str) or not _DIGEST_RE.fullmatch(amd64):
            raise ValueError(f"images.{key}.amd64_digest must match ^sha256:[0-9a-f]{{64}}$")
        pub_dt = _parse_utc_iso(entry.get("published_at"), f"images.{key}.published_at")
        age = ref_time - pub_dt
        if age < timedelta(0):
            raise ValueError(f"images.{key}.published_at is in the future relative to {ref_time.isoformat()}")
        if age < min_age:
            raise ValueError(
                f"images.{key} fails {MIN_RELEASE_AGE_DAYS}-day release age gate "
                f"(age={age.total_seconds() / 86400:.2f}d)"
            )
        if entry.get("os_image_allowed") is not False:
            raise ValueError(f"images.{key}.os_image_allowed must remain false")
        if entry.get("runtime_status") != "PINNED_NOT_PULLED":
            raise ValueError(f"images.{key}.runtime_status must remain 'PINNED_NOT_PULLED'")
        if entry.get("legal_signoff") != "HOLD (D13 counsel)":
            raise ValueError(f"images.{key}.legal_signoff must remain 'HOLD (D13 counsel)'")
        cport = entry.get("container_port")
        if type(cport) is not int or not 1 <= cport <= 65535:
            raise ValueError(f"images.{key}.container_port must be an int in [1, 65535]")
        port = entry.get("loopback_port")
        if key in EDGE_IMAGE_KEYS:
            if type(port) is not int or not 1024 <= port <= 65535:
                raise ValueError(f"images.{key}.loopback_port must be a non-null int in [1024, 65535]")
            if port in RESERVED_PORTS:
                raise ValueError(f"images.{key}.loopback_port {port} collides with a reserved host port")
            if port in seen_ports:
                raise ValueError(f"duplicate loopback_port {port} in ops-pins.json")
            seen_ports.add(port)
        elif key in INTERNAL_IMAGE_KEYS:
            if port is not None:
                raise ValueError(f"internal image images.{key}.loopback_port must be null (got {port!r})")
        elif port is not None:
            if type(port) is not int or not 1024 <= port <= 65535:
                raise ValueError(f"images.{key}.loopback_port must be an int in [1024, 65535] or null")
            if port in RESERVED_PORTS:
                raise ValueError(f"images.{key}.loopback_port {port} collides with a reserved host port")
            if port in seen_ports:
                raise ValueError(f"duplicate loopback_port {port} in ops-pins.json")
            seen_ports.add(port)
        osv = entry.get("osv")
        if not isinstance(osv, dict) or not isinstance(osv.get("status"), str) or not osv.get("status").strip():
            raise ValueError(f"images.{key}.osv must be an object with non-empty status string")
        osv_ids = osv.get("ids")
        if not isinstance(osv_ids, list) or not all(isinstance(x, str) for x in osv_ids):
            raise ValueError(f"images.{key}.osv.ids must be a list of strings")
        if key == "wger_server" and not {"PYSEC-2023-143", "PYSEC-2023-144"} <= set(osv_ids):
            raise ValueError("images.wger_server.osv.ids must retain PYSEC-2023-143 and PYSEC-2023-144")

    dispositions = data.get("dispositions")
    if not isinstance(dispositions, dict):
        raise ValueError("ops-pins.json dispositions must be an object")
    expected_disp = {
        "firefly_iii": "REJECTED_DUPLICATE",
        "bigcapital": "KEEP_EXTERNAL_EXISTING",
        "dolibarr": "HOLD_UNTIL_NEEDED",
        "twenty_crm": "HOLD_UNTIL_NEEDED",
        "erpnext": "HOLD_UNTIL_NEEDED",
        "mariadb": "DEFERRED_UNLESS_POSTGRES_FAILS_DOLIBARR",
    }
    for k, want in expected_disp.items():
        if dispositions.get(k) != want:
            raise ValueError(f"dispositions.{k} must be {want!r} (got {dispositions.get(k)!r})")

    return data


def _build_actual_service(img: Mapping[str, Any]) -> dict[str, Any]:
    port = int(img["loopback_port"])
    cport = int(img["container_port"])
    return {
        "image": img["ref"],
        "user": "1001:1001",
        "restart": "no",
        "read_only": True,
        "cap_drop": ["ALL"],
        "security_opt": ["no-new-privileges:true"],
        "tmpfs": ["/tmp:rw,noexec,nosuid,size=64m"],
        "ports": [f"127.0.0.1:{port}:{cport}"],
        "volumes": ["actual_data:/data"],
        "environment": {
            "ACTUAL_DATA_DIR": "/data",
            "ACTUAL_PORT": str(cport),
        },
        "networks": ["ops_edge_net"],
        "mem_limit": "512m",
        "cpus": "1.0",
        "pids_limit": 128,
        "healthcheck": {
            "test": [
                "CMD",
                "node",
                "-e",
                f"fetch('http://127.0.0.1:{cport}/').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))",
            ],
            "interval": "30s",
            "timeout": "5s",
            "retries": 3,
            "start_period": "20s",
        },
    }


def _build_compose_doc(profile: str, images: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    services: dict[str, Any] = {"actual": _build_actual_service(images["actual_server"])}
    networks: dict[str, Any] = {"ops_edge_net": {"driver": "bridge"}}
    volumes: dict[str, Any] = {"actual_data": {}}
    secrets: dict[str, Any] | None = None

    if profile == "actual_and_wger":
        wger_port = int(images["nginx"]["loopback_port"])
        services["postgres"] = {
            "image": images["postgres"]["ref"],
            "user": "70:70",
            "restart": "no",
            "read_only": True,
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "tmpfs": [
                "/tmp:rw,noexec,nosuid,size=128m",
                "/var/run/postgresql:rw,noexec,nosuid,size=32m",
            ],
            "volumes": [
                "pg_data:/var/lib/postgresql/data",
                "./postgres/init/01-init-apps.sh:/docker-entrypoint-initdb.d/01-init-apps.sh:ro",
            ],
            "secrets": ["postgres_admin_password", "wger_db_password"],
            "environment": {
                "POSTGRES_USER": "hexgenie_pgadmin",
                "POSTGRES_DB": "postgres",
                "POSTGRES_PASSWORD_FILE": "/run/secrets/postgres_admin_password",
                "POSTGRES_INITDB_ARGS": "--auth-host=scram-sha-256 --auth-local=scram-sha-256",
            },
            "networks": ["ops_db_net"],
            "mem_limit": "768m",
            "cpus": "1.0",
            "pids_limit": 128,
            "healthcheck": {
                "test": ["CMD", "pg_isready", "-h", "127.0.0.1", "-U", "hexgenie_pgadmin", "-d", "postgres"],
                "interval": "15s",
                "timeout": "5s",
                "retries": 5,
                "start_period": "20s",
            },
        }
        services["valkey"] = {
            "image": images["valkey"]["ref"],
            "restart": "no",
            "read_only": True,
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "entrypoint": ["tini", "--"],
            "command": [
                "valkey-server",
                "--save", "",
                "--appendonly", "no",
                "--maxmemory", "256mb",
                "--maxmemory-policy", "allkeys-lru",
            ],
            "tmpfs": ["/tmp:rw,noexec,nosuid,size=32m"],
            "networks": ["wger_internal_net"],
            "mem_limit": "320m",
            "cpus": "0.5",
            "pids_limit": 64,
            "healthcheck": {
                "test": ["CMD", "valkey-cli", "ping"],
                "interval": "15s",
                "timeout": "5s",
                "retries": 5,
                "start_period": "10s",
            },
        }
        wger_env = {
            "DJANGO_DB_ENGINE": "django.db.backends.postgresql",
            "DJANGO_DB_DATABASE": "wger_db",
            "DJANGO_DB_USER": "wger_app",
            "DJANGO_DB_HOST": "postgres",
            "DJANGO_DB_PORT": "5432",
            "DJANGO_CACHE_BACKEND": "django_redis.cache.RedisCache",
            "DJANGO_CACHE_CLIENT_CLASS": "django_redis.client.DefaultClient",
            "DJANGO_CACHE_LOCATION": "redis://valkey:6379/1",
            "USE_CELERY": "True",
            "CELERY_BROKER": "redis://valkey:6379/2",
            "CELERY_BACKEND": "redis://valkey:6379/2",
            "WGER_USE_GUNICORN": "True",
            "DJANGO_PERFORM_MIGRATIONS": "True",
            "DJANGO_DEBUG": "False",
            "ALLOW_REGISTRATION": "False",
            "ALLOW_GUEST_USERS": "False",
            "SYNC_EXERCISES_ON_STARTUP": "False",
            "SYNC_EXERCISE_IMAGES_ON_STARTUP": "False",
            "SYNC_INGREDIENTS_ON_STARTUP": "False",
            "SITE_URL": f"http://127.0.0.1:{wger_port}",
            "CSRF_TRUSTED_ORIGINS": f"http://127.0.0.1:{wger_port}",
        }
        wger_common_vols = [
            "./wger/entrypoint-secrets.sh:/usr/local/bin/hexgenie-wger-entry.sh:ro",
            "wger_static:/home/wger/static",
            "wger_media:/home/wger/media",
        ]
        services["wger-web"] = {
            "image": images["wger_server"]["ref"],
            "restart": "no",
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "entrypoint": ["/bin/sh", "/usr/local/bin/hexgenie-wger-entry.sh"],
            "command": ["/home/wger/entrypoint.sh"],
            "secrets": ["wger_db_password", "wger_secret_key"],
            "volumes": list(wger_common_vols),
            "environment": dict(wger_env),
            "depends_on": {
                "postgres": {"condition": "service_healthy"},
                "valkey": {"condition": "service_healthy"},
            },
            "networks": ["ops_db_net", "wger_internal_net"],
            "mem_limit": "1024m",
            "cpus": "1.5",
            "pids_limit": 192,
            "healthcheck": {
                "test": ["CMD", "wget", "--no-verbose", "--tries=1", "-O", "/dev/null", "http://127.0.0.1:8000/api/v2/version/"],
                "interval": "15s",
                "timeout": "5s",
                "retries": 5,
                "start_period": "180s",
            },
        }
        services["wger-celery-worker"] = {
            "image": images["wger_server"]["ref"],
            "restart": "no",
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "entrypoint": ["/bin/sh", "/usr/local/bin/hexgenie-wger-entry.sh"],
            "command": ["/start-worker"],
            "secrets": ["wger_db_password", "wger_secret_key"],
            "volumes": list(wger_common_vols),
            "environment": dict(wger_env),
            "depends_on": {"wger-web": {"condition": "service_healthy"}},
            "networks": ["ops_db_net", "wger_internal_net"],
            "mem_limit": "768m",
            "cpus": "1.0",
            "pids_limit": 128,
            "healthcheck": {
                "test": ["CMD", "celery", "-A", "wger", "inspect", "ping"],
                "interval": "30s",
                "timeout": "10s",
                "retries": 3,
                "start_period": "60s",
            },
        }
        services["wger-celery-beat"] = {
            "image": images["wger_server"]["ref"],
            "restart": "no",
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "entrypoint": ["/bin/sh", "/usr/local/bin/hexgenie-wger-entry.sh"],
            "command": ["/start-beat"],
            "secrets": ["wger_db_password", "wger_secret_key"],
            "volumes": list(wger_common_vols),
            "environment": dict(wger_env),
            "depends_on": {"wger-web": {"condition": "service_healthy"}},
            "networks": ["ops_db_net", "wger_internal_net"],
            "mem_limit": "384m",
            "cpus": "0.5",
            "pids_limit": 64,
            "healthcheck": {
                "test": ["CMD-SHELL", "test -r /proc/1/cmdline"],
                "interval": "30s",
                "timeout": "5s",
                "retries": 3,
                "start_period": "30s",
            },
        }
        services["wger-nginx"] = {
            "image": images["nginx"]["ref"],
            "user": "101:101",
            "restart": "no",
            "read_only": True,
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "entrypoint": ["nginx"],
            "command": ["-c", "/etc/nginx/hexgenie-wger.conf", "-g", "daemon off;"],
            "tmpfs": ["/tmp:rw,noexec,nosuid,size=64m"],
            "ports": [f"127.0.0.1:{wger_port}:8080"],
            "volumes": [
                "./wger/nginx.conf:/etc/nginx/hexgenie-wger.conf:ro",
                "wger_static:/wger/static:ro",
                "wger_media:/wger/media:ro",
            ],
            "depends_on": {"wger-web": {"condition": "service_healthy"}},
            "networks": ["ops_edge_net", "wger_internal_net"],
            "mem_limit": "128m",
            "cpus": "0.5",
            "pids_limit": 64,
            "healthcheck": {
                "test": ["CMD", "wget", "--no-verbose", "--tries=1", "-O", "/dev/null", "http://127.0.0.1:8080/api/v2/version/"],
                "interval": "15s",
                "timeout": "5s",
                "retries": 5,
                "start_period": "30s",
            },
        }
        networks["ops_db_net"] = {"driver": "bridge", "internal": True}
        networks["wger_internal_net"] = {"driver": "bridge", "internal": True}
        volumes.update({"pg_data": {}, "wger_static": {}, "wger_media": {}})
        secrets = {
            "postgres_admin_password": {"file": "${HEXGENIE_OPS_SECRETS_DIR}/postgres_admin_password"},
            "wger_db_password": {"file": "${HEXGENIE_OPS_SECRETS_DIR}/wger_db_password"},
            "wger_secret_key": {"file": "${HEXGENIE_OPS_SECRETS_DIR}/wger_secret_key"},
        }

    doc: dict[str, Any] = {"services": services, "networks": networks, "volumes": volumes}
    if secrets is not None:
        doc["secrets"] = secrets
    return doc


_PG_INIT_SQL_SH = (
    "#!/bin/sh\n"
    "set -eu\n"
    "PASS_FILE=/run/secrets/wger_db_password\n"
    "if [ ! -r \"$PASS_FILE\" ]; then\n"
    "  echo \"missing wger_db_password secret\" >&2\n"
    "  exit 1\n"
    "fi\n"
    "if ! grep -q '[^[:space:]]' \"$PASS_FILE\"; then\n"
    "  echo \"empty wger_db_password secret\" >&2\n"
    "  exit 1\n"
    "fi\n"
    "psql -v ON_ERROR_STOP=1 --username \"$POSTGRES_USER\" --dbname postgres <<'SQL'\n"
    "SELECT format(\n"
    "  'CREATE ROLE wger_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD %L',\n"
    "  translate(pg_read_file('/run/secrets/wger_db_password', 0, 4096), E'\\r\\n', '')\n"
    ")\n"
    "WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wger_app') \\gexec\n"
    "SELECT 'CREATE DATABASE wger_db OWNER wger_app'\n"
    "WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'wger_db') \\gexec\n"
    "REVOKE ALL ON DATABASE wger_db FROM PUBLIC;\n"
    "GRANT ALL PRIVILEGES ON DATABASE wger_db TO wger_app;\n"
    "SQL\n"
)

_WGER_ENTRY_SH = (
    "#!/bin/sh\n"
    "set -eu\n"
    "DB_PASS_FILE=/run/secrets/wger_db_password\n"
    "SECRET_FILE=/run/secrets/wger_secret_key\n"
    "if [ ! -r \"$DB_PASS_FILE\" ] || [ ! -r \"$SECRET_FILE\" ]; then\n"
    "  echo \"missing required wger secret files\" >&2\n"
    "  exit 1\n"
    "fi\n"
    "DJANGO_DB_PASSWORD=$(tr -d '\\r\\n' < \"$DB_PASS_FILE\")\n"
    "SECRET_KEY=$(tr -d '\\r\\n' < \"$SECRET_FILE\")\n"
    "if [ -z \"$DJANGO_DB_PASSWORD\" ] || [ -z \"$SECRET_KEY\" ]; then\n"
    "  echo \"empty required wger secret value\" >&2\n"
    "  exit 1\n"
    "fi\n"
    "export DJANGO_DB_PASSWORD SECRET_KEY\n"
    "exec \"$@\"\n"
)

_WGER_NGINX_CONF = (
    "worker_processes 1;\n"
    "pid /tmp/nginx.pid;\n"
    "error_log /dev/stderr warn;\n"
    "events {\n"
    "    worker_connections 256;\n"
    "}\n"
    "http {\n"
    "    include /etc/nginx/mime.types;\n"
    "    default_type application/octet-stream;\n"
    "    access_log off;\n"
    "    server_tokens off;\n"
    "    client_body_temp_path /tmp/client_temp;\n"
    "    proxy_temp_path /tmp/proxy_temp;\n"
    "    fastcgi_temp_path /tmp/fastcgi_temp;\n"
    "    uwsgi_temp_path /tmp/uwsgi_temp;\n"
    "    scgi_temp_path /tmp/scgi_temp;\n"
    "    add_header Cache-Control \"no-store\" always;\n"
    "    add_header X-Content-Type-Options \"nosniff\" always;\n"
    "    server {\n"
    "        listen 8080;\n"
    "        server_name 127.0.0.1 localhost;\n"
    "        client_max_body_size 16m;\n"
    "        location /static/ {\n"
    "            alias /wger/static/;\n"
    "        }\n"
    "        location /media/ {\n"
    "            alias /wger/media/;\n"
    "        }\n"
    "        location / {\n"
    "            proxy_pass http://wger-web:8000;\n"
    "            proxy_set_header Host $http_host;\n"
    "            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
    "            proxy_set_header X-Forwarded-Proto $scheme;\n"
    "            proxy_redirect off;\n"
    "        }\n"
    "    }\n"
    "}\n"
)


def _readme_text(profile: str) -> str:
    base = [
        "HexGenieOS Rootless Podman Ops Bundle (Wave 5)",
        "Runtime target: rootless Podman inside D:\\WSL\\hexgenie (D22). Never Docker Desktop.",
        "Do NOT touch the MOM-Postiz WSL distro or .wslconfig.",
        "Legal status: separate external process only; D13 counsel review remains HOLD.",
        "Runtime status: PINNED_NOT_PULLED (no image pulled, no container started).",
        "Security: loopback-only edge ports behind Coordinator routes (A6.2); zero dot-env files in repo.",
        "Actual Budget (127.0.0.1:18610): requires zero DB secrets; keep bank feeds off (D16).",
    ]
    if profile == "actual_and_wger":
        base.extend([
            "wger (127.0.0.1:18650): AGPL-3.0 external-only, forbidden in OS images.",
            "Before pulling/starting wger: complete image SBOM/Grype scans and review PYSEC-2023-143 / PYSEC-2023-144.",
            "PowerSync is omitted until explicitly needed. Historical workout scores remain untouched.",
            "Create external secret files outside this repo (folder mode 0700, file mode 0644):",
            "  # podman-compose bind-mounts file secrets as uid 0 inside the userns, so mode 0644 inside",
            "  # a 0700 directory lets container uid 70 (postgres) and uid 1000 (wger) read their mounts.",
            "  export HEXGENIE_OPS_SECRETS_DIR=\"$HOME/.config/hexgenie-ops/secrets\"",
            "  mkdir -p \"$HEXGENIE_OPS_SECRETS_DIR\" && chmod 700 \"$HEXGENIE_OPS_SECRETS_DIR\"",
            "  openssl rand -hex 24 > \"$HEXGENIE_OPS_SECRETS_DIR/postgres_admin_password\"",
            "  openssl rand -hex 24 > \"$HEXGENIE_OPS_SECRETS_DIR/wger_db_password\"",
            "  openssl rand -hex 32 > \"$HEXGENIE_OPS_SECRETS_DIR/wger_secret_key\"",
            "  chmod 644 \"$HEXGENIE_OPS_SECRETS_DIR\"/*",
            "First-boot warning: wger creates a default admin / adminadmin account on initial startup.",
            "Change that password immediately on first login (or via manage.py changepassword admin) before entering data.",
            "Set HEXGENIE_OPS_SECRETS_DIR in your shell only when launching Podman Compose.",
        ])
    return "\n".join(base) + "\n"


def generate_ops_bundle(
    *,
    profile: str = "actual",
    pins_path: Path | None = None,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Generate a deterministic, hardened, digest-pinned rootless Podman ops bundle."""
    if profile not in ALLOWED_PROFILES:
        raise ValueError(f"profile must be one of {ALLOWED_PROFILES} (got {profile!r})")
    pins = load_ops_pins(pins_path, as_of=as_of)
    images = pins["images"]
    compose_doc = _build_compose_doc(profile, images)
    compose_yaml = (
        "# Generated by ops/ops_containers/podman_ops_factory.py (rootless Podman in D:\\WSL\\hexgenie).\n"
        "# PINNED_NOT_PULLED; D13 counsel HOLD; loopback-only edge ports; internal DB/cache networks.\n"
        + yaml.safe_dump(compose_doc, sort_keys=False, default_flow_style=False)
    )

    files: dict[str, str] = {
        "podman-compose.ops.yml": compose_yaml,
        "secrets.README.txt": _readme_text(profile),
    }
    used_keys = ["actual_server"]
    if profile == "actual_and_wger":
        files["postgres/init/01-init-apps.sh"] = _PG_INIT_SQL_SH
        files["wger/entrypoint-secrets.sh"] = _WGER_ENTRY_SH
        files["wger/nginx.conf"] = _WGER_NGINX_CONF
        used_keys.extend(["postgres", "valkey", "wger_server", "nginx"])

    file_hashes = {k: _sha256_text(v) for k, v in sorted(files.items())}
    manifest = {
        "schema": "hexgenie.ops-containers.manifest.v1",
        "profile": profile,
        "runtime": RUNTIME_ENGINE,
        "wsl_distro": WSL_DISTRO,
        "wsl_path": WSL_PATH,
        "pinned_images": {k: images[k]["ref"] for k in sorted(used_keys)},
        "containers_pulled": CONTAINERS_PULLED,
        "containers_tested_live": CONTAINERS_TESTED_LIVE,
        "d13_counsel_cleared": D13_COUNSEL_CLEARED,
        "root_pins_yaml_untouched": True,
        "files_sha256": file_hashes,
    }
    files["manifest.json"] = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    return {"manifest": manifest, "files": files}


def _check_compose_yaml(compose_text: str, allowed_refs: set[str], postgres_ref: str) -> list[str]:
    errors: list[str] = []
    try:
        doc = yaml.load(compose_text, Loader=_UniqueKeyLoader)
    except yaml.YAMLError as exc:
        return [f"invalid YAML in podman-compose.ops.yml: {exc}"]
    if not isinstance(doc, dict):
        return ["podman-compose.ops.yml root must be a mapping"]

    services = doc.get("services")
    if not isinstance(services, dict) or not services:
        return ["podman-compose.ops.yml must define non-empty services"]
    networks = doc.get("networks")
    if not isinstance(networks, dict):
        return ["podman-compose.ops.yml must define networks"]

    for net_name in INTERNAL_ONLY_NETWORKS:
        if net_name in networks:
            net_cfg = networks[net_name]
            if not isinstance(net_cfg, dict) or net_cfg.get("internal") is not True:
                errors.append(f"network {net_name!r} must have internal: true")

    pg_count = 0
    seen_host_ports: set[int] = set()
    for svc_name, svc in sorted(services.items()):
        if not isinstance(svc, dict):
            errors.append(f"service {svc_name!r} must be a mapping")
            continue
        image = svc.get("image")
        try:
            validate_digest_pinned_image(image, f"services.{svc_name}.image")
        except ValueError as exc:
            errors.append(str(exc))
        else:
            if image not in allowed_refs:
                errors.append(f"services.{svc_name}.image not in ops-pins.json: {image!r}")
            low_img = image.lower()
            if "mariadb" in low_img or "mysql" in low_img:
                errors.append(f"services.{svc_name} uses deferred MariaDB/MySQL image: {image!r}")
            if image == postgres_ref or "postgres" in low_img.split("@", 1)[0]:
                pg_count += 1

        if svc.get("restart") != "no":
            errors.append(f"services.{svc_name}.restart must be 'no'")
        if svc.get("privileged") is True:
            errors.append(f"services.{svc_name} must not set privileged: true")
        if svc.get("cap_add"):
            errors.append(f"services.{svc_name} must not set cap_add")
        if svc.get("cap_drop") != ["ALL"]:
            errors.append(f"services.{svc_name}.cap_drop must be ['ALL']")
        sec_opt = svc.get("security_opt")
        if not isinstance(sec_opt, list) or "no-new-privileges:true" not in sec_opt:
            errors.append(f"services.{svc_name}.security_opt must include 'no-new-privileges:true'")
        if svc.get("network_mode") == "host":
            errors.append(f"services.{svc_name} must not use network_mode: host")
        if "env_file" in svc:
            errors.append(f"services.{svc_name} must not use env_file")
        for req_key in ("mem_limit", "cpus", "pids_limit", "healthcheck"):
            if not svc.get(req_key):
                errors.append(f"services.{svc_name} missing required hardening key {req_key!r}")

        if svc_name == "actual" and svc.get("user") != "1001:1001":
            errors.append("services.actual.user must be '1001:1001'")
        if svc_name == "postgres":
            if svc.get("user") != "70:70":
                errors.append("services.postgres.user must be '70:70'")
            hc_test = svc.get("healthcheck", {}).get("test") if isinstance(svc.get("healthcheck"), dict) else None
            if not (isinstance(hc_test, list) and "-h" in hc_test and "127.0.0.1" in hc_test):
                errors.append("services.postgres.healthcheck.test must include '-h' '127.0.0.1'")
        if svc_name == "wger-nginx" and svc.get("user") != "101:101":
            errors.append("services.wger-nginx.user must be '101:101'")
        if svc_name in WGER_SERVICES:
            wenv = svc.get("environment")
            if not isinstance(wenv, dict):
                errors.append(f"services.{svc_name}.environment must be a mapping")
            else:
                required_wger_env = {
                    "DJANGO_CACHE_CLIENT_CLASS": "django_redis.client.DefaultClient",
                    "USE_CELERY": "True",
                    "CELERY_BROKER": "redis://valkey:6379/2",
                    "CELERY_BACKEND": "redis://valkey:6379/2",
                    "WGER_USE_GUNICORN": "True",
                    "DJANGO_PERFORM_MIGRATIONS": "True",
                }
                for wk, wv in required_wger_env.items():
                    if wenv.get(wk) != wv:
                        errors.append(f"services.{svc_name}.environment.{wk} must be {wv!r}")
                for bad_k in ("CELERY_BROKER_URL", "CELERY_RESULT_BACKEND"):
                    if bad_k in wenv:
                        errors.append(f"services.{svc_name}.environment must not set ignored key {bad_k!r}")

        env = svc.get("environment")
        if isinstance(env, dict):
            for ek, ev in env.items():
                if _FORBIDDEN_ENV_KEY_RE.search(str(ek)) and not str(ek).endswith("_FILE"):
                    errors.append(f"services.{svc_name}.environment must not inline secret key {ek!r}")
                if str(ek).upper() == "ALLOW_REGISTRATION" and str(ev).lower() != "false":
                    errors.append(f"services.{svc_name} ALLOW_REGISTRATION must be False")
        elif isinstance(env, list):
            for item in env:
                k = str(item).split("=", 1)[0]
                if _FORBIDDEN_ENV_KEY_RE.search(k) and not k.endswith("_FILE"):
                    errors.append(f"services.{svc_name}.environment must not inline secret key {k!r}")

        ports = svc.get("ports")
        if ports:
            if svc_name not in EDGE_SERVICES:
                errors.append(f"internal service {svc_name!r} must not publish ports")
            if not isinstance(ports, list):
                errors.append(f"services.{svc_name}.ports must be a list")
            else:
                for p in ports:
                    m = _PORT_MAP_RE.fullmatch(str(p))
                    if not m:
                        errors.append(f"services.{svc_name} port must bind strictly to 127.0.0.1:HOST:CONTAINER (got {p!r})")
                        continue
                    hport = int(m.group(1))
                    if hport in RESERVED_PORTS:
                        errors.append(f"services.{svc_name} port {hport} collides with a reserved host port")
                    if hport in seen_host_ports:
                        errors.append(f"duplicate published host port {hport}")
                    seen_host_ports.add(hport)

    if pg_count > 1:
        errors.append(f"expected at most 1 shared Postgres server, found {pg_count}")

    secrets = doc.get("secrets")
    if secrets is not None:
        if not isinstance(secrets, dict):
            errors.append("top-level secrets must be a mapping")
        else:
            for sname, scfg in sorted(secrets.items()):
                fpath = scfg.get("file") if isinstance(scfg, dict) else None
                if not isinstance(fpath, str) or not _SECRET_FILE_RE.fullmatch(fpath):
                    errors.append(f"secret {sname!r} must reference ${{HEXGENIE_OPS_SECRETS_DIR}}/<file> (got {fpath!r})")

    return errors


def audit_ops_bundle(
    bundle: Mapping[str, Any],
    *,
    pins_path: Path | None = None,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Audit an ops bundle via line-level, structural YAML, and exact canonical regeneration checks."""
    errors: list[str] = []
    if not isinstance(bundle, Mapping):
        return {"ok": False, "errors": ["bundle must be a mapping"]}
    files = bundle.get("files")
    manifest = bundle.get("manifest")
    if not isinstance(files, Mapping) or not isinstance(manifest, Mapping):
        return {"ok": False, "errors": ["bundle missing files or manifest"]}
    if any(not isinstance(k, str) for k in files.keys()):
        return {"ok": False, "errors": ["bundle file keys must be strings"]}

    try:
        pins = load_ops_pins(pins_path, as_of=as_of)
    except (ValueError, OSError) as exc:
        return {"ok": False, "errors": [f"ops-pins.json invalid: {exc}"]}

    if manifest.get("runtime") != RUNTIME_ENGINE:
        errors.append(f"manifest.runtime must be {RUNTIME_ENGINE!r}")
    if manifest.get("containers_pulled") is not False:
        errors.append("manifest.containers_pulled must be false")
    if manifest.get("containers_tested_live") is not False:
        errors.append("manifest.containers_tested_live must be false")
    if manifest.get("d13_counsel_cleared") is not False:
        errors.append("manifest.d13_counsel_cleared must be false")
    if manifest.get("root_pins_yaml_untouched") is not True:
        errors.append("manifest.root_pins_yaml_untouched must be true")

    raw_manifest_file = files.get("manifest.json")
    if not isinstance(raw_manifest_file, str):
        errors.append("files['manifest.json'] missing or non-string")
    else:
        try:
            parsed_manifest = json.loads(raw_manifest_file)
        except (ValueError, RecursionError) as exc:
            errors.append(f"files['manifest.json'] invalid JSON: {exc}")
        else:
            if parsed_manifest != manifest:
                errors.append("files['manifest.json'] does not match manifest object")

    expected_hashes = manifest.get("files_sha256")
    if not isinstance(expected_hashes, Mapping):
        errors.append("manifest.files_sha256 missing")
    elif any(not isinstance(k, str) for k in expected_hashes.keys()):
        errors.append("manifest.files_sha256 keys must be strings")
    else:
        actual_keys = sorted(k for k in files.keys() if k != "manifest.json")
        if sorted(expected_hashes.keys()) != actual_keys:
            errors.append("manifest.files_sha256 key set mismatch")
        for k, exp in expected_hashes.items():
            raw_val = files.get(k)
            if not isinstance(raw_val, str):
                errors.append(f"file {k} must be a string")
                continue
            try:
                digest = _sha256_text(raw_val)
            except UnicodeEncodeError:
                errors.append(f"file {k} contains invalid UTF-8 / lone surrogate")
                continue
            if digest != exp:
                errors.append(f"sha256 mismatch for {k}")

    for rel, text in sorted(files.items()):
        try:
            _validate_bundle_relpath(rel)
        except ValueError as exc:
            errors.append(str(exc))
        body = str(text)
        if _FORBIDDEN_TAG_RE.search(body):
            errors.append(f"forbidden floating tag in {rel}")
        if "0.0.0.0" in body or "[::]" in body:
            errors.append(f"forbidden wildcard bind in {rel}")
        if _ENV_FILE_REF_RE.search(body):
            errors.append(f"forbidden env_file/.env reference in {rel}")
        if re.search(r"restart\s*:\s*[\"']?(?:always|unless-stopped)\b", body, re.IGNORECASE):
            errors.append(f"forbidden auto-restart policy in {rel}")

    compose_text = files.get("podman-compose.ops.yml")
    if not isinstance(compose_text, str):
        errors.append("podman-compose.ops.yml missing or non-string")
    else:
        allowed_refs = {entry["ref"] for entry in pins["images"].values()}
        errors.extend(_check_compose_yaml(compose_text, allowed_refs, pins["images"]["postgres"]["ref"]))

    # Canonical byte-for-byte regeneration check (closes duplicate keys, stripped lines, extra files).
    profile = manifest.get("profile")
    try:
        expected = generate_ops_bundle(profile=profile, pins_path=pins_path, as_of=as_of)  # type: ignore[arg-type]
    except (ValueError, TypeError) as exc:
        errors.append(f"canonical regeneration failed: {exc}")
    else:
        if set(files.keys()) != set(expected["files"].keys()):
            errors.append("bundle file set differs from canonical output")
        if manifest != expected["manifest"]:
            errors.append("manifest differs from canonical output")
        for k, exp_text in sorted(expected["files"].items()):
            if files.get(k) != exp_text:
                errors.append(f"file {k} differs from canonical output")

    return {"ok": len(errors) == 0, "errors": errors}


def write_ops_bundle(bundle: Mapping[str, Any], out_dir: str | Path, *, pins_path: Path | None = None, as_of: str | None = None) -> Path:
    """Audit and write bundle files deterministically to out_dir (refusing symlinks & junctions)."""
    check = audit_ops_bundle(bundle, pins_path=pins_path, as_of=as_of)
    if not check["ok"]:
        raise ValueError(f"refusing to write invalid ops bundle: {check['errors']}")
    root = Path(out_dir)
    for anc in (root, *root.parents):
        if _is_link_or_reparse(anc):
            raise ValueError(f"refusing symlink/reparse target: {anc}")
    root.mkdir(parents=True, exist_ok=True)
    root_real = root.resolve()
    for rel, content in sorted(bundle["files"].items()):
        _validate_bundle_relpath(rel)
        dest = (root_real / Path(rel)).resolve()
        if os.path.commonpath([str(dest), str(root_real)]) != str(root_real):
            raise ValueError(f"bundle path escapes output dir: {rel!r}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(str(content).replace("\r\n", "\n").encode("utf-8"))
    return root_real


def _scan_bundle_tree(root_real: Path) -> tuple[dict[str, str], set[str], list[str]]:
    files: dict[str, str] = {}
    seen_dirs: set[str] = set()
    errors: list[str] = []

    def _walk(cur: Path) -> None:
        with os.scandir(cur) as it:
            entries = sorted(it, key=lambda e: e.name)
        for entry in entries:
            p = Path(entry.path)
            rel = p.relative_to(root_real).as_posix()
            if _is_link_or_reparse(p):
                errors.append(f"refusing symlink/reparse entry: {rel}")
                return
            if entry.is_dir(follow_symlinks=False):
                seen_dirs.add(rel)
                _walk(p)
            elif entry.is_file(follow_symlinks=False):
                try:
                    files[rel] = p.read_bytes().decode("utf-8")
                except UnicodeDecodeError as exc:
                    errors.append(f"non-UTF-8 file {rel}: {exc}")
            else:
                errors.append(f"refusing non-regular entry: {rel}")

    _walk(root_real)
    return files, seen_dirs, errors


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="python -m ops.ops_containers.podman_ops_factory")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("generate")
    p_gen.add_argument("--profile", default="actual", choices=ALLOWED_PROFILES)
    p_gen.add_argument("--out", required=True)

    p_aud = sub.add_parser("audit")
    p_aud.add_argument("--dir", required=True)

    args = ap.parse_args(argv)
    try:
        if args.cmd == "generate":
            bundle = generate_ops_bundle(profile=args.profile)
            out_path = write_ops_bundle(bundle, args.out)
            print(json.dumps({
                "ok": True,
                "out": str(out_path),
                "profile": args.profile,
                "containers_pulled": CONTAINERS_PULLED,
                "d13_counsel_cleared": D13_COUNSEL_CLEARED,
            }))
            return 0

        root = Path(args.dir)
        for anc in (root, *root.parents):
            if _is_link_or_reparse(anc):
                print(json.dumps({"ok": False, "errors": [f"refusing symlink/reparse dir: {anc}"]}))
                return 1
        if not root.is_dir():
            print(json.dumps({"ok": False, "errors": [f"bundle dir not found: {root}"]}))
            return 1
        root_real = root.resolve()
        files, seen_dirs, scan_errors = _scan_bundle_tree(root_real)
        if scan_errors:
            print(json.dumps({"ok": False, "errors": scan_errors}))
            return 1
        raw_manifest = files.get("manifest.json")
        try:
            manifest = json.loads(raw_manifest) if isinstance(raw_manifest, str) else None
        except (ValueError, RecursionError) as exc:
            print(json.dumps({"ok": False, "errors": [f"invalid manifest.json: {exc}"]}))
            return 1
        res = audit_ops_bundle({"manifest": manifest, "files": files})
        expected_dirs: set[str] = set()
        for rel in files.keys():
            cur_parent = Path(rel).parent
            while str(cur_parent) not in ("", "."):
                expected_dirs.add(cur_parent.as_posix())
                cur_parent = cur_parent.parent
        extra_dirs = sorted(seen_dirs - expected_dirs)
        if extra_dirs:
            res["ok"] = False
            res["errors"].extend(f"unexpected directory in bundle: {d}" for d in extra_dirs)
        print(json.dumps(res))
        return 0 if res["ok"] else 1
    except (ValueError, PermissionError, OSError, RecursionError) as exc:
        print(json.dumps({"ok": False, "errors": [str(exc)]}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

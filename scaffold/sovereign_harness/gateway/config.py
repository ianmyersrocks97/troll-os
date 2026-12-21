"""Gateway configuration loading and validation (loopback-only, no inline secrets)."""
from __future__ import annotations

import ipaddress
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit

from inspectors.common import (
    API_ERROR, MODEL_MISMATCH, REFUSAL, STICKY_FALLBACK, UPSTREAM_ERROR,
)

LOOPBACK_NAMES = {"localhost"}
KNOWN_KINDS = {"anthropic", "openai"}
FALLBACK_TRIGGERS = {REFUSAL, STICKY_FALLBACK, MODEL_MISMATCH, UPSTREAM_ERROR, API_ERROR}
FORBIDDEN_SECRET_KEYS = {"api_key", "apikey", "key", "token", "secret", "password"}


class ConfigError(ValueError):
    pass


def is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    host = host.strip("[]").lower()
    if host in LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True)
class Upstream:
    name: str
    kind: str
    base_url: str
    api_key_env: str | None
    timeout_s: float = 120.0
    anthropic_version: str = "2023-06-01"
    model: str | None = None  # optional model override (used for local fallback)


@dataclass(frozen=True)
class GatewayConfig:
    host: str
    port: int
    upstreams: dict[str, Upstream]
    routes: dict[str, str]
    fallback_enabled: bool = False
    fallback_upstream: str | None = None
    fallback_on: frozenset = frozenset()
    telemetry_path: Path | None = None
    log_bodies: bool = False
    secrets_file: Path | None = None
    model_aliases: dict[str, list[str]] = field(default_factory=dict)
    max_request_bytes: int = 8 * 1024 * 1024
    token_env: str | None = None
    # HIVE (D16, $0): false refuses every non-loopback upstream before a credential is read.
    allow_remote_upstreams: bool = True

    def gateway_token(self) -> str | None:
        return os.environ.get(self.token_env) if self.token_env else None


def _require(raw: Mapping, key: str, typ: type | tuple, label: str) -> Any:
    if key not in raw:
        raise ConfigError(f"{label}.{key} is required")
    value = raw[key]
    if not isinstance(value, typ) or isinstance(value, bool) and typ is not bool:
        raise ConfigError(f"{label}.{key} has invalid type {type(value).__name__}")
    return value


def _validate_upstream(name: str, raw: Any) -> Upstream:
    label = f"upstreams.{name}"
    if not isinstance(raw, Mapping):
        raise ConfigError(f"{label} must be an object")
    leaked = FORBIDDEN_SECRET_KEYS & {k.lower() for k in raw}
    if leaked:
        raise ConfigError(f"{label} must not contain inline secrets ({sorted(leaked)}); "
                          "use api_key_env and environment / secrets file")
    kind = _require(raw, "kind", str, label)
    if kind not in KNOWN_KINDS:
        raise ConfigError(f"{label}.kind must be one of {sorted(KNOWN_KINDS)}")
    base_url = _require(raw, "base_url", str, label)
    parts = urlsplit(base_url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ConfigError(f"{label}.base_url must be an http(s) URL")
    if parts.username or parts.password:
        raise ConfigError(f"{label}.base_url must not embed credentials")
    if parts.scheme == "http" and not is_loopback_host(parts.hostname):
        raise ConfigError(f"{label}.base_url must use https for non-loopback hosts")
    key_env = raw.get("api_key_env")
    if key_env is not None and (not isinstance(key_env, str) or not key_env.isidentifier()):
        raise ConfigError(f"{label}.api_key_env must be an environment variable name or null")
    timeout = raw.get("timeout_s", 120)
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not 0 < timeout <= 3600:
        raise ConfigError(f"{label}.timeout_s must be in (0, 3600]")
    model = raw.get("model")
    if model is not None and not isinstance(model, str):
        raise ConfigError(f"{label}.model must be a string")
    return Upstream(name=name, kind=kind, base_url=base_url.rstrip("/"), api_key_env=key_env,
                    timeout_s=float(timeout),
                    anthropic_version=str(raw.get("anthropic_version", "2023-06-01")), model=model)


def _resolve_path(value: Any, base_dir: Path, label: str) -> Path | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ConfigError(f"{label} must be a non-empty string path or null")
    path = Path(value)
    return path if path.is_absolute() else (base_dir / path).resolve()


def validate_config(raw: Any, base_dir: Path) -> GatewayConfig:
    if not isinstance(raw, Mapping):
        raise ConfigError("config must be a JSON object")
    listen = raw.get("listen") or {}
    host = _require(listen, "host", str, "listen")
    if not is_loopback_host(host):
        raise ConfigError(f"listen.host must be a loopback address, got {host!r}")
    port = _require(listen, "port", int, "listen")
    if not 0 <= port <= 65535:
        raise ConfigError("listen.port must be 0-65535")

    ups_raw = _require(raw, "upstreams", Mapping, "config")
    upstreams = {name: _validate_upstream(name, u) for name, u in ups_raw.items()}
    routes_raw = _require(raw, "routes", Mapping, "config")
    routes: dict[str, str] = {}
    for path, target in routes_raw.items():
        if not isinstance(path, str) or not path.startswith("/v1/"):
            raise ConfigError(f"route {path!r} must start with /v1/")
        if target not in upstreams:
            raise ConfigError(f"route {path!r} targets unknown upstream {target!r}")
        routes[path] = target

    fb = raw.get("fallback") or {}
    if not isinstance(fb, Mapping):
        raise ConfigError("fallback must be an object")
    fb_enabled = bool(fb.get("enabled", False))
    fb_upstream = fb.get("upstream")
    fb_on = fb.get("on", [])
    if not isinstance(fb_on, list) or not set(fb_on) <= FALLBACK_TRIGGERS:
        raise ConfigError(f"fallback.on must be a subset of {sorted(FALLBACK_TRIGGERS)}")
    if fb_enabled:
        if fb_upstream not in upstreams:
            raise ConfigError("fallback.upstream must name a configured upstream")
        fb_host = urlsplit(upstreams[fb_upstream].base_url).hostname
        if not is_loopback_host(fb_host):
            raise ConfigError("fallback.upstream must be a loopback (local) endpoint")

    tel = raw.get("telemetry") or {}
    aliases = raw.get("model_aliases") or {}
    if not isinstance(aliases, Mapping) or not all(
            isinstance(v, list) and all(isinstance(x, str) for x in v) for v in aliases.values()):
        raise ConfigError("model_aliases must map model -> list of model strings")
    max_req = raw.get("max_request_bytes", 8 * 1024 * 1024)
    if not isinstance(max_req, int) or not 1024 <= max_req <= 64 * 1024 * 1024:
        raise ConfigError("max_request_bytes must be an int between 1 KiB and 64 MiB")
    auth = raw.get("auth") or {}
    token_env = auth.get("token_env") if isinstance(auth, Mapping) else None
    if token_env is not None and (not isinstance(token_env, str) or not token_env.isidentifier()):
        raise ConfigError("auth.token_env must be an environment variable name")
    if isinstance(auth, Mapping) and auth.get("required") and not os.environ.get(token_env or ""):
        raise ConfigError(f"auth.required is true but ${token_env} is not set")
    egress = raw.get("egress") or {}
    if not isinstance(egress, Mapping):
        raise ConfigError("egress must be an object")
    allow_remote = egress.get("allow_remote_upstreams", True)
    if not isinstance(allow_remote, bool):
        raise ConfigError("egress.allow_remote_upstreams must be a boolean")

    return GatewayConfig(
        host=host, port=port, upstreams=upstreams, routes=routes,
        fallback_enabled=fb_enabled, fallback_upstream=fb_upstream if fb_enabled else None,
        fallback_on=frozenset(fb_on),
        telemetry_path=_resolve_path(tel.get("path"), base_dir, "telemetry.path"),
        log_bodies=bool(tel.get("log_bodies", False)),
        secrets_file=_resolve_path(raw.get("secrets_file"), base_dir, "secrets_file"),
        model_aliases={k: list(v) for k, v in aliases.items()},
        max_request_bytes=max_req, token_env=token_env, allow_remote_upstreams=allow_remote,
    )


def load_config(path: str | Path) -> GatewayConfig:
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"invalid JSON in {path}: {exc}") from exc
    return validate_config(raw, path.resolve().parent)


def resolve_api_key(upstream: Upstream, secrets_file: Path | None) -> str | None:
    """Environment first, then the gitignored secrets file. Never logged."""
    if not upstream.api_key_env:
        return None
    value = os.environ.get(upstream.api_key_env)
    if value:
        return value.strip()
    if secrets_file and secrets_file.is_file():
        try:
            data = json.loads(secrets_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if isinstance(data, Mapping):
            secret = data.get(upstream.api_key_env)
            if isinstance(secret, str) and secret.strip():
                return secret.strip()
    return None

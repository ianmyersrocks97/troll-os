"""V4 App Forge: `apps.yaml` slices + a scoped MCP tool server per active orb app.

Charter §12 annotations:
- Context-Bloat Defense: the active app's MCPServer registers ONLY its declared 5-15 tools, so `tools/list`
  is exactly the slice; a call outside the slice is refused before it reaches the server.
- Transport split: stdio for single-client local tools (GCPU, git, filesystem: `transport: stdio` tools);
  streamable_http only on loopback (127.0.0.1 / ::1) with an explicit Origin allowlist and a bearer token
  read from an environment variable (never stored in apps.yaml). Checked with hmac.compare_digest.
  On Linux deployments, `streamable_http` over TCP is disabled / UDS-only (`AF_UNIX`).
- B11: `reload()` verifies optional detached `.sig`, validates against the current tool registry, and builds
  the new ScopedToolServer BEFORE atomically swapping state.
- Same server conventions as sandbox/fastmcp_bridge.py (async tools on the loop thread, structured results).
"""
from __future__ import annotations

import asyncio
import hmac
import ipaddress
import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Literal
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .a2ui_covers import CATALOGS
from .execution_engine import ExecutionEngine, _is_path_arg
from .tools_registry import (
    CONFIG_DIR,
    ConfigError,
    PolicyGate,
    StopLatch,
    Tool,
    ToolRegistry,
    check_policy,
    load_yaml_strict,
    plain_errors,
    sha256,
    verify_detached_sig,
)

HANDSFREE_LEVEL = "H0"  # tool surface only
DATA_CLASS_MAX = "P1"   # local tools; http transport is loopback-only (UDS/AF_UNIX only on Linux)

DEFAULT_APPS = CONFIG_DIR / "apps.yaml"
MIN_SLICE, MAX_SLICE = 5, 15


class Transport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["stdio", "streamable_http"]
    host: str | None = None
    port: int | None = Field(default=None, ge=1024, le=65535)
    path: str | None = Field(default=None, pattern=r"^/[a-z0-9/_-]{0,63}$")
    allowed_origins: list[str] | None = None
    token_env: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_]{2,63}$")

    @model_validator(mode="after")
    def _shape(self) -> "Transport":
        http_fields = (self.host, self.port, self.path, self.allowed_origins, self.token_env)
        if self.kind == "stdio":
            if any(v is not None for v in http_fields):
                raise ValueError("stdio apps take no host, port, path, origins or token")
            return self
        if any(v is None for v in http_fields):
            raise ValueError("streamable_http needs host, port, path, allowed_origins and token_env")
        try:
            if not ipaddress.ip_address(self.host).is_loopback:
                raise ValueError
        except ValueError:
            raise ValueError("streamable_http may only listen on loopback (127.0.0.1 or ::1)") from None
        if not self.allowed_origins:
            raise ValueError("list at least one allowed origin")
        for origin in self.allowed_origins:
            try:
                u = urlsplit(origin)
                ok = (
                    u.scheme in ("http", "https")
                    and u.port is not None
                    and not u.path
                    and not u.query
                    and not u.username
                    and ipaddress.ip_address(u.hostname or "").is_loopback
                )
            except ValueError:
                ok = False
            if not ok:
                raise ValueError(f"origin '{origin}' must be a loopback address with a port, like http://127.0.0.1:8796")
        return self


class App(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(min_length=3, max_length=200)
    transport: Transport
    tools: list[str] = Field(min_length=MIN_SLICE, max_length=MAX_SLICE)
    a2ui_catalogs: list[str] = Field(default_factory=list, max_length=8)


class AppsFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1]
    apps: dict[str, App] = Field(min_length=1)


def _validate_apps_against_tools(f: AppsFile, tools: dict[str, Tool], label: str = "apps.yaml") -> None:
    for name, app in f.apps.items():
        bad = f"{label} was not applied, the previous settings are still active. App '{name}': "
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,31}", name):
            raise ConfigError(bad + "app names are lowercase letters, digits and _")
        if len(set(app.tools)) != len(app.tools):
            raise ConfigError(bad + "a tool is listed twice")
        unknown = [t for t in app.tools if t not in tools]
        if unknown:
            raise ConfigError(bad + f"unknown tools {', '.join(unknown)}")
        if app.transport.kind == "streamable_http":
            single = [t for t in app.tools if tools[t].transport == "stdio"]
            if single:
                raise ConfigError(bad + f"stdio-only tools can't be shared over http: {', '.join(single)}")
        cats = [c for c in app.a2ui_catalogs if c not in CATALOGS]
        if cats:
            raise ConfigError(bad + f"unknown A2UI catalogs {', '.join(cats)}")


def parse_apps(raw: bytes, registry: ToolRegistry, label: str = "apps.yaml") -> AppsFile:
    data = load_yaml_strict(raw, label)
    try:
        f = AppsFile.model_validate(data)
    except ValidationError as e:
        raise ConfigError(plain_errors(label, e)) from None
    _validate_apps_against_tools(f, registry.tools, label)
    return f


class ScopedToolServer:
    """An MCPServer that only knows one app's slice. Calls run through the ExecutionEngine."""

    def __init__(
        self,
        app_id: str,
        app: App,
        engine: ExecutionEngine,
        *,
        policy_gate: PolicyGate | None = None,
        is_stopped: StopLatch | None = None,
    ):
        self.app_id, self.app, self.engine = app_id, app, engine
        self.policy_gate = policy_gate if policy_gate is not None else engine.policy_gate
        self.is_stopped = is_stopped if is_stopped is not None else engine.is_stopped
        self.slice = tuple(app.tools)
        self.server = MCPServer(f"hive-app-{app_id}", instructions=f"Tools for the {app_id} app only.")
        for tool_id in self.slice:
            self._register(tool_id)

    def _register(self, tool_id: str) -> None:
        desc = self.engine.registry.get(tool_id).description

        async def handler(args: dict[str, Any] | None = None) -> dict[str, Any]:
            # Runs on the loop thread like fastmcp_bridge; a blocking tool blocks this one local client.
            return self._dispatch(tool_id, args or {})

        self.server.tool(name=tool_id, description=desc)(handler)

    def _dispatch(self, tool_id: str, args: dict) -> dict[str, Any]:
        if tool_id not in self.slice:
            return {"ok": False, "why": f"'{tool_id}' is not part of the {self.app_id} app"}
        try:
            tool = self.engine.registry.get(tool_id)
        except ConfigError as e:
            return {"ok": False, "why": str(e)}
        targets = [str(v) for k, v in args.items() if _is_path_arg(k)]
        allowed, policy_why = check_policy(
            "mcp.dispatch",
            {
                "app_id": self.app_id,
                "tool_id": tool_id,
                "risk_tier": tool.risk_tier,
                "data_class_max": tool.data_class_max,
                "reversible": tool.reversible,
                "targets": targets,
            },
            policy_gate=self.policy_gate,
            is_stopped=self.is_stopped,
        )
        if not allowed:
            return {"ok": False, "why": policy_why}
        try:
            return self.engine.run(tool_id, args).public()
        except ConfigError as e:
            return {"ok": False, "why": str(e)}

    async def list_tools(self) -> list[str]:
        return [t.name for t in await self.server.list_tools()]

    async def call(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        if name not in self.slice:
            return {"ok": False, "why": f"'{name}' is not part of the {self.app_id} app"}
        result = await self.server.call_tool(name, {"args": dict(arguments or {})})
        if result.structured_content:
            return dict(result.structured_content)

        return json.loads(result.content[0].text)


class HttpAuthMiddleware:
    """Minimal ASGI middleware enforcing AppForge.check_request and returning HTTP 403 on failure."""

    def __init__(self, asgi_app: Callable, forge: "AppForge", app_id: str):
        self.asgi_app = asgi_app
        self.forge = forge
        self.app_id = app_id

    async def __call__(self, scope: dict[str, Any], receive: Callable, send: Callable) -> None:
        if scope.get("type") == "http":
            headers = {
                k.decode("latin-1"): v.decode("latin-1")
                for k, v in scope.get("headers", ())
            }
            ok, why = self.forge.check_request(self.app_id, headers)
            if not ok:
                payload = json.dumps({"ok": False, "why": why}).encode("utf-8")
                await send({
                    "type": "http.response.start",
                    "status": 403,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(payload)).encode("ascii")),
                    ],
                })
                await send({"type": "http.response.body", "body": payload, "more_body": False})
                return
        await self.asgi_app(scope, receive, send)


class AppForge:
    def __init__(
        self,
        registry: ToolRegistry,
        engine: ExecutionEngine | None = None,
        path: str | Path = DEFAULT_APPS,
        *,
        public_key: Ed25519PublicKey | None = None,
        policy_gate: PolicyGate | None = None,
        is_stopped: StopLatch | None = None,
    ):
        if public_key is not None and not isinstance(public_key, Ed25519PublicKey):
            raise ConfigError("public_key must be an Ed25519PublicKey")
        self.registry = registry
        self.engine = engine or ExecutionEngine(registry, policy_gate=policy_gate, is_stopped=is_stopped)
        self.path = Path(path)
        self.public_key = public_key
        self.policy_gate = policy_gate if policy_gate is not None else self.engine.policy_gate
        self.is_stopped = is_stopped if is_stopped is not None else self.engine.is_stopped
        raw = self.path.read_bytes()
        self._file = parse_apps(raw, registry, self.path.name)
        self.revision = sha256(raw)
        self.active: ScopedToolServer | None = None

    @property
    def apps(self) -> dict[str, App]:
        return dict(self._file.apps)

    def _build_server(self, app_id: str, app: App) -> ScopedToolServer:
        return ScopedToolServer(
            app_id,
            app,
            self.engine,
            policy_gate=self.policy_gate,
            is_stopped=self.is_stopped,
        )

    def activate(self, app_id: str) -> ScopedToolServer:
        if app_id not in self._file.apps:
            raise ConfigError(f"there is no app called '{app_id}'")
        self.active = self._build_server(app_id, self._file.apps[app_id])
        return self.active

    def validate_against_tools(self, tools: dict[str, Tool]) -> None:
        """Cross-validate the active apps.yaml definition against a candidate tool map."""
        _validate_apps_against_tools(self._file, tools, self.path.name)

    def rebuild_active(self) -> None:
        """Atomically rebuild the active ScopedToolServer against current registry state."""
        if self.active is None:
            return
        app_id = self.active.app_id
        if app_id not in self._file.apps:
            self.active = None
            return
        self.active = self._build_server(app_id, self._file.apps[app_id])

    def reload(self) -> tuple[bool, str]:
        ok, why = check_policy(
            "apps.reload",
            {"risk_tier": 1, "data_class_max": "P1", "reversible": True, "targets": [str(self.path)]},
            policy_gate=self.policy_gate,
            is_stopped=self.is_stopped,
        )
        if not ok:
            return False, why
        try:
            raw = self.path.read_bytes()
            rev = sha256(raw)
            if rev != self.revision:
                verify_detached_sig(self.path, raw, self.public_key)
            new = parse_apps(raw, self.registry, self.path.name)
            # Build the replacement server BEFORE swapping any state so failure is fully atomic.
            if self.active is not None:
                new_active = (
                    self._build_server(self.active.app_id, new.apps[self.active.app_id])
                    if self.active.app_id in new.apps
                    else None
                )
            else:
                new_active = None
        except (ConfigError, OSError) as e:
            return False, str(e) if isinstance(e, ConfigError) else f"{self.path.name} could not be read"
        except Exception as e:  # noqa: BLE001 - failed server construction leaves prior state intact
            return False, f"{self.path.name} was not applied, the previous settings are still active ({type(e).__name__})"
        self._file, self.revision, self.active = new, rev, new_active
        return True, f"applied revision {self.revision[:12]}"

    def transport(self, app_id: str) -> dict[str, Any]:
        if app_id not in self._file.apps:
            raise ConfigError(f"there is no app called '{app_id}'")
        t = self._file.apps[app_id].transport
        if t.kind == "stdio":
            return {"kind": "stdio", "clients": 1}
        addr = ipaddress.ip_address(t.host)
        host_url = f"[{t.host}]" if addr.version == 6 else t.host
        return {
            "kind": "streamable_http",
            "url": f"http://{host_url}:{t.port}{t.path}",
            "host": t.host,
            "port": t.port,
            "allowed_origins": list(t.allowed_origins),
            "auth": "bearer",
            "token_env": t.token_env,
        }

    def check_request(self, app_id: str, headers: dict[str, str]) -> tuple[bool, str]:
        """Origin + bearer check for a streamable_http request. Missing token env = refuse everything."""
        app = self._file.apps.get(app_id)
        if app is None:
            return False, "unknown app"
        t = app.transport
        if t.kind != "streamable_http":
            return False, "this app only talks over stdio"
        h = {k.lower(): v for k, v in headers.items()}
        if h.get("origin") not in t.allowed_origins:
            return False, "the request came from an origin that is not allowed"
        expected = os.environ.get(t.token_env or "")
        if not expected or len(expected) < 16:
            return False, f"no access token is set in {t.token_env}"
        auth = h.get("authorization", "")
        if not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:].encode(), expected.encode()):
            return False, "the access token is missing or wrong"
        return True, "allowed"

    def wrap_http_handler(
        self,
        app_id: str,
        handler: Callable[[dict[str, str], Any], dict[str, Any]],
    ) -> Callable[[dict[str, str], Any], dict[str, Any]]:
        """Minimal request middleware wrapper returning HTTP 403 on check_request failure."""
        def wrapped(headers: dict[str, str], body: Any = None) -> dict[str, Any]:
            ok, why = self.check_request(app_id, headers)
            if not ok:
                return {
                    "status": 403,
                    "headers": {"content-type": "application/json"},
                    "body": json.dumps({"ok": False, "why": why}),
                }
            return handler(headers, body)
        return wrapped

    def wrap_asgi(self, app_id: str, asgi_app: Callable) -> HttpAuthMiddleware:
        """Wrap an ASGI application with Origin + Bearer enforcement returning HTTP 403."""
        return HttpAuthMiddleware(asgi_app, self, app_id)


def run(coro):
    """Small sync helper for callers without a loop."""
    return asyncio.run(coro)

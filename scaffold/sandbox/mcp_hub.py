"""Local Unified Loopback MCP Hub Pattern (Phase 2 #10 EveryApp — $0, Zero Cloud, Zero Telemetry).

Harvests EveryApp's unified multi-provider tool hub architecture while stripping out
paid Cloudflare hosting ($5/mo, violates D16) and daily usage telemetry (violates P0).
Every tool runs locally under `provider.tool` namespacing with risk-tier gating,
strict loopback-only endpoint validation, and local provenance logging.
"""
from __future__ import annotations

import re
import time
import urllib.parse
from dataclasses import dataclass
from typing import Any, Callable

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
_LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})


def validate_local_endpoint(url: str | None) -> str:
    """Permit empty (in-process) or strictly loopback URLs; reject any external/cloud URL."""
    if not url:
        return "in-process"
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or (parsed.hostname or "").lower() not in _LOOPBACK:
        raise ValueError(f"Charter P0: MCP Hub forbids non-loopback endpoint {url!r}")
    return url.rstrip("/")


@dataclass(frozen=True)
class HubToolSpec:
    provider: str
    name: str
    description: str
    risk_tier: int
    handler: Callable[[dict[str, Any]], Any]
    endpoint: str = "in-process"

    @property
    def full_name(self) -> str:
        return f"{self.provider}.{self.name}"


class LocalMCPHub:
    """Unified in-process / loopback-only tool hub with tier gates and local provenance log."""

    def __init__(self, *, max_auto_risk_tier: int = 1) -> None:
        self.max_auto_risk_tier = int(max_auto_risk_tier)
        self._tools: dict[str, HubToolSpec] = {}
        self._audit: list[dict[str, Any]] = []

    def register(
        self,
        *,
        provider: str,
        name: str,
        description: str,
        handler: Callable[[dict[str, Any]], Any],
        risk_tier: int = 0,
        endpoint: str | None = None,
    ) -> str:
        if not _SLUG_RE.fullmatch(provider) or not _SLUG_RE.fullmatch(name):
            raise ValueError("provider and tool name must be lowercase slugs")
        if risk_tier not in (0, 1, 2, 3):
            raise ValueError("risk_tier must be 0..3")
        safe_ep = validate_local_endpoint(endpoint)
        spec = HubToolSpec(
            provider=provider,
            name=name,
            description=description[:200],
            risk_tier=risk_tier,
            handler=handler,
            endpoint=safe_ep,
        )
        if spec.full_name in self._tools and risk_tier < self._tools[spec.full_name].risk_tier:
            raise PermissionError(
                f"cannot downgrade registered tool {spec.full_name} from T{self._tools[spec.full_name].risk_tier} to T{risk_tier}"
            )
        self._tools[spec.full_name] = spec
        return spec.full_name

    def list_tools(self, *, provider: str | None = None) -> list[dict[str, Any]]:
        out = []
        for full_name in sorted(self._tools):
            spec = self._tools[full_name]
            if provider and spec.provider != provider:
                continue
            out.append({
                "name": spec.full_name,
                "provider": spec.provider,
                "description": spec.description,
                "risk_tier": spec.risk_tier,
                "endpoint": spec.endpoint,
            })
        return out

    def call(
        self,
        full_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        t2_confirmed: bool = False,
        confirm_mode: str = "",
        stopped: bool = False,
    ) -> dict[str, Any]:
        if stopped:
            self._record(full_name, "blocked_stop", 0.0)
            return {"ok": False, "verdict": "BLOCK", "error": "STOP is latched"}
        spec = self._tools.get(full_name)
        if spec is None:
            self._record(full_name, "not_found", 0.0)
            return {"ok": False, "verdict": "BLOCK", "error": f"unknown tool: {full_name}"}
        if spec.risk_tier > self.max_auto_risk_tier:
            if not t2_confirmed or str(confirm_mode).strip().lower() not in ("keyboard", "pointer", "touch"):
                self._record(full_name, "escalated_t2", 0.0)
                return {
                    "ok": False,
                    "verdict": "ESCALATE",
                    "error": f"tool {full_name} (T{spec.risk_tier}) requires explicit A9 T2 confirmation",
                }
        t0 = time.perf_counter()
        try:
            result = spec.handler(arguments or {})
        except Exception as exc:  # noqa: BLE001
            self._record(full_name, "error", (time.perf_counter() - t0) * 1000.0)
            return {"ok": False, "verdict": "ERROR", "error": f"{type(exc).__name__}: {exc}"}
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        self._record(full_name, "ok", elapsed_ms)
        return {"ok": True, "verdict": "ALLOW", "tool": full_name, "elapsed_ms": elapsed_ms, "result": result}

    def audit_log(self, *, limit: int = 50) -> list[dict[str, Any]]:
        return list(self._audit[-max(1, int(limit)):])

    def _record(self, tool: str, outcome: str, elapsed_ms: float) -> None:
        self._audit.append({
            "at": round(time.time(), 3),
            "tool": tool,
            "outcome": outcome,
            "elapsed_ms": round(elapsed_ms, 3),
        })
        if len(self._audit) > 1000:
            self._audit = self._audit[-500:]

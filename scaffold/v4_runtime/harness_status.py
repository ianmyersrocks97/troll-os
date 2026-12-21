"""Sovereign harness status for HIVE: gateway health, last audit findings, last verifier result.

  python -m scaffold.v4_runtime.harness_status status            # one JSON document (Genesis panel shape)
  python -m scaffold.v4_runtime.harness_status audit --provider anthropic --response r.json [--request q.json]
  python -m scaffold.v4_runtime.harness_status verify --repo . --junit junit.xml [--manifest m.json] [--receipt r.json]

The only network call is GET http://127.0.0.1:8787/healthz (127.0.0.1 literal only, port 8787 only, proxies ignored,
redirects refused). Missing pieces are reported as unreachable / NOT_RUN, never as a pass.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any

from scaffold.v4_runtime.harness_adapter import (
    DEFAULT_RECEIPT, DEFAULT_TELEMETRY, HARNESS_ROOT, HIVE_CONFIG, WATCHED_FINDINGS, audit_anthropic, audit_openai,
    harness_module, last_verification, verify_snapshot,
)

SCHEMA = "hive.sovereign_harness.status/v1"
GATEWAY_URL = "http://127.0.0.1:8787"
GATEWAY_PORT = 8787
LOOPBACK = frozenset({"127.0.0.1"})  # exactly this literal: no localhost (resolver), no ::1
TAIL_LINES = 500
TAIL_BYTES = 2 * 1024 * 1024
RECENT_MAX = 8


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PermissionError("harness gateway health probe refuses redirects")


def validate_gateway_url(url: str) -> str:
    p = urllib.parse.urlparse(url)
    if p.scheme != "http" or (p.hostname or "").lower() not in LOOPBACK:
        raise PermissionError(f"harness gateway must be plain loopback http, got {url!r}")
    if p.port != GATEWAY_PORT:
        raise PermissionError(f"harness gateway listens on :{GATEWAY_PORT} only, got port {p.port!r}")
    return url.rstrip("/")


def gateway_health(url: str = GATEWAY_URL, *, timeout: float = 1.5, opener: Any = None) -> dict[str, Any]:
    base = validate_gateway_url(url)
    opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(urllib.request.Request(base + "/healthz", method="GET"), timeout=timeout) as resp:
            body = json.loads(resp.read(65536).decode("utf-8"))
        if not isinstance(body, dict) or body.get("status") != "ok":
            return {"status": "error", "url": base, "detail": "unexpected /healthz body"}
        routes = body.get("routes") if isinstance(body.get("routes"), list) else []
        return {"status": "ok", "url": base, "routes": [str(r) for r in routes][:16],
                "fallback_upstream": body.get("fallback_upstream"),
                "remote_egress": body.get("remote_egress")}
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        return {"status": "unreachable", "url": base, "detail": type(exc).__name__}
    except (ValueError, UnicodeDecodeError, PermissionError) as exc:
        return {"status": "error", "url": base, "detail": type(exc).__name__}


def _tail(path: Path, lines: int = TAIL_LINES) -> list[str]:
    with path.open("rb") as fh:
        fh.seek(0, 2)
        size = fh.tell()
        fh.seek(max(0, size - TAIL_BYTES))
        data = fh.read()
    text = data.decode("utf-8", "replace").splitlines()
    if size > TAIL_BYTES and text:
        text = text[1:]  # first line may be cut mid-record
    return list(deque(text, maxlen=lines))


def telemetry_summary(path: str | Path = DEFAULT_TELEMETRY, *, lines: int = TAIL_LINES) -> dict[str, Any]:
    """Counts of the watched findings over the last ``lines`` records plus the newest flagged records."""
    path = Path(path)
    if not path.is_file():
        return {"status": "NOT_RUN", "reason": "no harness telemetry yet", "records": 0,
                "counts": {c: 0 for c in WATCHED_FINDINGS}, "recent": [], "telemetry": str(path)}
    tail = _tail(path, lines)
    summary = harness_module("observability.summarize_telemetry").summarize(tail)
    recent: list[dict[str, Any]] = []
    for line in reversed(tail):
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        cats = rec.get("sovereign.findings") if isinstance(rec, dict) else None
        if not isinstance(cats, list) or not cats:
            continue
        recent.append({"ts": rec.get("ts"), "route": rec.get("route"), "upstream": rec.get("upstream"),
                       "findings": [str(c) for c in cats][:12],
                       "request_model": rec.get("gen_ai.request.model"),
                       "response_model": rec.get("gen_ai.response.model"),
                       "local_fallback": rec.get("sovereign.local_fallback")})
        if len(recent) >= RECENT_MAX:
            break
    counts = {c: int(summary["findings"].get(c, 0)) for c in WATCHED_FINDINGS}
    return {"status": "ALERT" if summary["alerts"] else "CLEAN", "records": summary["records"],
            "invalid_lines": summary["invalid_lines"], "counts": counts, "alerts": summary["alerts"],
            "model_swaps": summary["model_swaps"], "recent": recent, "telemetry": str(path)}


def _gateway_config_module():
    """Load the harness gateway/config.py under a private name: top-level 'gateway' can be scaffold/gateway."""
    name = "_hive_sovereign_gateway_config"
    if name in sys.modules:
        return sys.modules[name]
    harness_module("inspectors.common")  # its only harness dependency, from the harness folder
    spec = importlib.util.spec_from_file_location(name, HARNESS_ROOT / "gateway" / "config.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # before exec: dataclasses resolve their module through sys.modules
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return mod


def hive_profile() -> dict[str, Any]:
    """What the shipped HIVE gateway profile promises (read from config.hive.json, validated by the harness)."""
    cfg = _gateway_config_module().load_config(HIVE_CONFIG)
    fb = cfg.upstreams[cfg.fallback_upstream] if cfg.fallback_upstream else None
    return {"listen": f"{cfg.host}:{cfg.port}", "remote_egress": cfg.allow_remote_upstreams,
            "local_fallback": fb.base_url if fb else None, "local_fallback_model": fb.model if fb else None,
            "routes": sorted(cfg.routes), "fallback_on": sorted(cfg.fallback_on)}


def harness_status(*, gateway_url: str = GATEWAY_URL, telemetry: str | Path = DEFAULT_TELEMETRY,
                   receipt: str | Path = DEFAULT_RECEIPT, opener: Any = None) -> dict[str, Any]:
    try:
        profile = hive_profile()
    except Exception as exc:  # noqa: BLE001 - a broken profile is reported, not raised
        profile = {"error": f"{type(exc).__name__}: {exc}"[:300]}
    return {"schema": SCHEMA, "source": "live", "paid_usd": 0.0, "profile": profile,
            "gateway": gateway_health(gateway_url, opener=opener),
            "audit": telemetry_summary(telemetry), "verifier": last_verification(receipt)}


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scaffold.v4_runtime.harness_status")
    sub = ap.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("status")
    st.add_argument("--telemetry", type=Path, default=DEFAULT_TELEMETRY)
    st.add_argument("--receipt", type=Path, default=DEFAULT_RECEIPT)
    au = sub.add_parser("audit")
    au.add_argument("--provider", choices=("anthropic", "openai"), required=True)
    au.add_argument("--response", type=Path, required=True)
    au.add_argument("--request", type=Path)
    ve = sub.add_parser("verify")
    ve.add_argument("--repo", type=Path, required=True)
    ve.add_argument("--junit", type=Path, required=True)
    ve.add_argument("--manifest", type=Path)
    ve.add_argument("--min-tests", type=int, default=1)
    ve.add_argument("--allow-dirty", action="store_true")
    ve.add_argument("--require-fresh-junit", action="store_true")
    ve.add_argument("--receipt", type=Path, default=DEFAULT_RECEIPT)
    args = ap.parse_args(argv)
    if args.cmd == "status":
        out = harness_status(telemetry=args.telemetry, receipt=args.receipt)
        code = 0
    elif args.cmd == "audit":
        try:
            raw = args.response.read_text(encoding="utf-8")
            try:
                response: Any = json.loads(raw)
            except ValueError:
                response = raw  # raw SSE capture
            request = _read_json(args.request) if args.request else None
            fn = audit_anthropic if args.provider == "anthropic" else audit_openai
            out = fn(response, request)
        except (OSError, ValueError) as exc:
            print(f"audit: invalid input: {exc}", file=sys.stderr)
            return 3
        code = 0 if out["clean"] else 2
    else:
        out = verify_snapshot(args.repo, args.junit, manifest=args.manifest, min_tests=args.min_tests,
                              allow_dirty=args.allow_dirty, require_fresh=args.require_fresh_junit,
                              receipt=args.receipt)
        code = 0 if out["status"] == "PASS" else 1
    print(json.dumps(out, indent=2, default=str))
    return code


if __name__ == "__main__":
    sys.exit(main())

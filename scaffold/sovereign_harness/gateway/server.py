#!/usr/bin/env python3
"""Loopback-only LLM gateway with safeguard telemetry and local fallback.

  python -m gateway.server [--config gateway/config.hive.json]

Routes /v1/messages (Anthropic-compatible) and /v1/chat/completions
(OpenAI-compatible) to configured upstreams, injects API keys from the
environment / gitignored secrets file, audits every response with the
inspectors, writes JSONL telemetry using OTel gen_ai.* attribute names, and
optionally retries on a local llama-server when a configured finding fires.

Non-streaming responses can fall back; streaming responses are passed through
and audited after the fact (telemetry only).
"""
from __future__ import annotations

import argparse
import dataclasses
import hmac
import json
import socket
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Mapping
from urllib import error as urlerror
from urllib import request as urlrequest
from urllib.parse import urlsplit

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gateway.config import (  # noqa: E402
    ConfigError, GatewayConfig, Upstream, is_loopback_host, load_config, resolve_api_key,
)
from gateway.translate import (  # noqa: E402
    TranslationError, anthropic_to_openai_request, openai_to_anthropic_response,
)
from inspectors.anthropic_audit import audit_response, parse_sse_stream  # noqa: E402
from inspectors.common import (  # noqa: E402
    FALLBACK_CREDIT_TOKEN, UPSTREAM_ERROR, AuditInputError, AuditReport, Finding,
)
from inspectors.openai_audit import audit_chat_completion, parse_openai_sse  # noqa: E402

RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504, 529}


def _http_status(code: int) -> int:
    return 502 if 300 <= code < 400 else code  # a redirect is never relayed to the client


def _http_error(code: int) -> str | None:
    if 300 <= code < 400:
        return f"HTTP {code} redirect refused"
    return f"HTTP {code}" if code in RETRYABLE_STATUS else None
MAX_RESPONSE_BYTES = 64 * 1024 * 1024
TOKEN_HEADER = "x-sovereign-gateway-token"
PASSTHROUGH_ANTHROPIC = ("anthropic-version", "anthropic-beta")


class MissingCredentialError(RuntimeError):
    pass


class RemoteEgressDisabledError(MissingCredentialError):
    """egress.allow_remote_upstreams is false: the remote upstream is never contacted."""


@dataclass
class UpstreamResult:
    status: int
    body: bytes
    headers: dict = field(default_factory=dict)
    error: str | None = None


class TelemetrySink:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._lock = threading.Lock()
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, record: Mapping) -> None:
        if not self.path:
            return
        line = json.dumps(record, sort_keys=True, default=str)
        with self._lock, self.path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def validate_request_body(kind: str, body: Any) -> str | None:
    """Return an error message for invalid client bodies, else None."""
    if not isinstance(body, dict):
        return "request body must be a JSON object"
    model = body.get("model")
    if not isinstance(model, str) or not model or len(model) > 256:
        return "model must be a non-empty string (<=256 chars)"
    msgs = body.get("messages")
    if not isinstance(msgs, list) or not msgs:
        return "messages must be a non-empty list"
    if "stream" in body and not isinstance(body["stream"], bool):
        return "stream must be a boolean"
    if kind == "anthropic":
        mt = body.get("max_tokens")
        if not isinstance(mt, int) or isinstance(mt, bool) or mt <= 0:
            return "max_tokens must be a positive integer"
    return None


class _NoRedirect(urlrequest.HTTPRedirectHandler):
    """A 3xx from an upstream is an upstream error, never a second request."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Gateway:
    def __init__(self, config: GatewayConfig) -> None:
        self.config = config
        self.telemetry = TelemetrySink(config.telemetry_path)

    # ----------------------------------------------------------- upstream I/O
    @staticmethod
    def _opener(upstream: Upstream):
        # No proxy env vars (HTTP_PROXY/HTTPS_PROXY) and no redirects, for every upstream.
        return urlrequest.build_opener(urlrequest.ProxyHandler({}), _NoRedirect())

    def _headers(self, upstream: Upstream, client_headers: Mapping[str, str]) -> dict:
        headers = {"content-type": "application/json", "user-agent": "sovereign-gateway/0.1"}
        key = resolve_api_key(upstream, self.config.secrets_file)
        if upstream.api_key_env and not key:
            raise MissingCredentialError(
                f"no credential for upstream '{upstream.name}' (set ${upstream.api_key_env})")
        if upstream.kind == "anthropic":
            headers["anthropic-version"] = upstream.anthropic_version
            for name in PASSTHROUGH_ANTHROPIC:
                if client_headers.get(name):
                    headers[name] = client_headers[name]
            if key:
                headers["x-api-key"] = key
        elif key:
            headers["authorization"] = f"Bearer {key}"
        return headers

    def _request(self, upstream: Upstream, path: str, payload: Mapping,
                 client_headers: Mapping[str, str]) -> urlrequest.Request:
        if (not self.config.allow_remote_upstreams
                and not is_loopback_host(urlsplit(upstream.base_url).hostname)):
            raise RemoteEgressDisabledError(
                f"remote upstream '{upstream.name}' disabled (egress.allow_remote_upstreams=false)")
        return urlrequest.Request(upstream.base_url + path,
                                  data=json.dumps(payload).encode("utf-8"),
                                  headers=self._headers(upstream, client_headers), method="POST")

    def call(self, upstream: Upstream, path: str, payload: Mapping,
             client_headers: Mapping[str, str]) -> UpstreamResult:
        try:
            req = self._request(upstream, path, payload, client_headers)
            with self._opener(upstream).open(req, timeout=upstream.timeout_s) as resp:
                body = resp.read(MAX_RESPONSE_BYTES + 1)
                if len(body) > MAX_RESPONSE_BYTES:
                    return UpstreamResult(502, b"", error="upstream response too large")
                return UpstreamResult(resp.status, body, dict(resp.headers.items()))
        except MissingCredentialError as exc:
            return UpstreamResult(503, _error_body(str(exc)), error=str(exc))
        except urlerror.HTTPError as exc:
            body = exc.read(MAX_RESPONSE_BYTES) if exc.fp else b""
            err = _http_error(exc.code)
            return UpstreamResult(_http_status(exc.code), body, {}, error=err)
        except (urlerror.URLError, TimeoutError, OSError) as exc:
            msg = f"upstream unreachable: {type(exc).__name__}"
            return UpstreamResult(502, _error_body(msg), error=msg)

    def open_stream(self, upstream: Upstream, path: str, payload: Mapping,
                    client_headers: Mapping[str, str]):
        req = self._request(upstream, path, payload, client_headers)
        return self._opener(upstream).open(req, timeout=upstream.timeout_s)

    # ------------------------------------------------------------------ audit
    def audit(self, kind: str, request: Mapping, result: UpstreamResult) -> AuditReport:
        requested = request.get("model") if isinstance(request.get("model"), str) else None
        if result.error:
            return AuditReport(kind, requested, None, None,
                               [Finding(UPSTREAM_ERROR, "warn", result.error)])
        try:
            obj = json.loads(result.body.decode("utf-8"))
            if kind == "anthropic":
                return audit_response(obj, request, model_aliases=self.config.model_aliases)
            return audit_chat_completion(obj, request, model_aliases=self.config.model_aliases)
        except (AuditInputError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return AuditReport(kind, requested, None, None, [Finding(
                UPSTREAM_ERROR, "warn", f"unparseable upstream response: {type(exc).__name__}")])

    def record(self, route: str, upstream: str, report: AuditReport, status: int,
               started: float, *, stream: bool, fallback: str | None) -> dict:
        credit = [f for f in report.findings if f.category == FALLBACK_CREDIT_TOKEN]
        refusal_cat = next((f.evidence.get("refusal_category") for f in report.findings
                            if f.category == "refusal"), None)
        rec = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "route": route,
            "upstream": upstream,
            "gen_ai.system": report.provider,
            "gen_ai.request.model": report.requested_model,
            "gen_ai.response.model": report.response_model,
            "gen_ai.response.finish_reasons": [report.stop_reason] if report.stop_reason else [],
            "sovereign.findings": sorted(report.categories()),
            "sovereign.refusal.category": refusal_cat,
            "sovereign.fallback_credit_token": (credit[0].evidence.get("token_fingerprints")
                                                if credit else None),
            "sovereign.local_fallback": fallback,
            "http.response.status_code": status,
            "stream": stream,
            "latency_ms": round((time.monotonic() - started) * 1000, 1),
        }
        self.telemetry.emit(rec)
        return rec

    # --------------------------------------------------------------- fallback
    def _local_fallback(self, primary: Upstream, route: str, request: Mapping) -> bytes | None:
        local = self.config.upstreams[self.config.fallback_upstream]
        try:
            if primary.kind == "anthropic" and local.kind == "openai":
                payload = anthropic_to_openai_request(request, local.model)
                res = self.call(local, "/v1/chat/completions", payload, {})
                if res.status != 200 or res.error:
                    return None
                translated = openai_to_anthropic_response(json.loads(res.body), local.model)
                return json.dumps(translated).encode("utf-8")
            payload = dict(request, stream=False)
            if local.model:
                payload["model"] = local.model
            res = self.call(local, route, payload, {})
            return res.body if res.status == 200 and not res.error else None
        except (TranslationError, json.JSONDecodeError, UnicodeDecodeError):
            return None

    def handle_buffered(self, route: str, upstream_name: str, request: Mapping,
                        client_headers: Mapping[str, str]) -> tuple[int, dict, bytes]:
        started = time.monotonic()
        primary = self.config.upstreams[upstream_name]
        result = self.call(primary, route, request, client_headers)
        report = self.audit(primary.kind, request, result)
        cats = report.categories()
        status, body, fallback = result.status, result.body, None
        cfg = self.config
        if (cfg.fallback_enabled and cats & cfg.fallback_on
                and upstream_name != cfg.fallback_upstream):
            local_body = self._local_fallback(primary, route, request)
            if local_body is not None:
                status, body, fallback = 200, local_body, cfg.fallback_upstream
        if result.error and fallback is None and not body:
            body = _error_body(result.error)
        headers = {"content-type": "application/json",
                   "x-sovereign-audit": ",".join(sorted(cats)) or "clean",
                   "x-sovereign-upstream": upstream_name}
        if fallback:
            headers["x-sovereign-fallback"] = fallback
        self.record(route, upstream_name, report, status, started, stream=False, fallback=fallback)
        return status, headers, body


def _error_body(message: str) -> bytes:
    return json.dumps({"type": "error",
                       "error": {"type": "gateway_error", "message": message}}).encode("utf-8")


class GatewayHandler(BaseHTTPRequestHandler):
    server_version = "sovereign-gateway/0.1"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    @property
    def gateway(self) -> Gateway:
        return self.server.gateway  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:  # never logs headers/bodies
        if not getattr(self.server, "quiet", False):
            sys.stderr.write(f"[gateway] {self.address_string()} {fmt % args}\n")

    def _send(self, status: int, body: bytes, headers: Mapping[str, str] | None = None) -> None:
        self.send_response(status)
        for k, v in (headers or {"content-type": "application/json"}).items():
            self.send_header(k, v)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _reject(self, status: int, message: str) -> None:
        self._send(status, _error_body(message))

    def _host_ok(self) -> bool:
        host = self.headers.get("Host", "")
        return is_loopback_host(urlsplit("//" + host).hostname)

    def _token_ok(self) -> bool:
        expected = self.gateway.config.gateway_token()
        if not expected:
            return True
        supplied = self.headers.get(TOKEN_HEADER, "")
        return hmac.compare_digest(supplied.encode(), expected.encode())

    def do_GET(self) -> None:  # noqa: N802
        if not self._host_ok():
            return self._reject(403, "non-loopback Host header rejected")
        if urlsplit(self.path).path == "/healthz":
            cfg = self.gateway.config
            body = json.dumps({"status": "ok", "routes": sorted(cfg.routes),
                               "fallback_upstream": cfg.fallback_upstream,
                               "remote_egress": cfg.allow_remote_upstreams})
            return self._send(200, body.encode("utf-8"))
        return self._reject(404, "not found")

    def do_POST(self) -> None:  # noqa: N802
        if not self._host_ok():
            return self._reject(403, "non-loopback Host header rejected")
        if not self._token_ok():
            return self._reject(401, f"missing or invalid {TOKEN_HEADER}")
        cfg = self.gateway.config
        route = urlsplit(self.path).path
        upstream_name = cfg.routes.get(route)
        if upstream_name is None:
            return self._reject(404, f"no route for {route}")
        length_hdr = self.headers.get("Content-Length")
        if length_hdr is None:
            return self._reject(411, "Content-Length required")
        try:
            length = int(length_hdr)
        except ValueError:
            return self._reject(400, "invalid Content-Length")
        if length < 0:
            return self._reject(400, "invalid Content-Length")
        if length > cfg.max_request_bytes:
            return self._reject(413, "request too large")
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self._reject(400, "request body must be valid UTF-8 JSON")
        kind = cfg.upstreams[upstream_name].kind
        problem = validate_request_body(kind, body)
        if problem:
            return self._reject(400, problem)
        client_headers = {k.lower(): v for k, v in self.headers.items()}
        if body.get("stream") is True:
            return self._stream(route, upstream_name, body, client_headers)
        status, headers, payload = self.gateway.handle_buffered(route, upstream_name, body,
                                                                client_headers)
        self._send(status, payload, headers)

    def _stream(self, route: str, upstream_name: str, body: dict,
                client_headers: Mapping[str, str]) -> None:
        gw = self.gateway
        upstream = gw.config.upstreams[upstream_name]
        started = time.monotonic()
        result: UpstreamResult | None = None
        try:
            resp = gw.open_stream(upstream, route, body, client_headers)
        except urlerror.HTTPError as exc:
            err = _http_error(exc.code)
            result = UpstreamResult(_http_status(exc.code), exc.read(MAX_RESPONSE_BYTES) if exc.fp else b"",
                                    error=err)
        except MissingCredentialError as exc:
            result = UpstreamResult(503, _error_body(str(exc)), error=str(exc))
        except (urlerror.URLError, OSError) as exc:
            msg = f"upstream unreachable: {type(exc).__name__}"
            result = UpstreamResult(502, _error_body(msg), error=msg)
        if result is not None:
            report = gw.audit(upstream.kind, body, result)
            gw.record(route, upstream_name, report, result.status, started, stream=True,
                      fallback=None)
            return self._send(result.status, result.body or _error_body("upstream error"))
        chunks: list[bytes] = []
        size = 0
        with resp:
            self.send_response(resp.status)
            self.send_header("content-type", resp.headers.get("content-type", "text/event-stream"))
            self.send_header("cache-control", "no-cache")
            self.send_header("x-sovereign-audit", "post-hoc")
            self.send_header("connection", "close")
            self.end_headers()
            while True:
                chunk = resp.read1(65536) if hasattr(resp, "read1") else resp.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
                if size < MAX_RESPONSE_BYTES:
                    chunks.append(chunk)
                    size += len(chunk)
        self.close_connection = True
        text = b"".join(chunks).decode("utf-8", "replace")
        try:
            if upstream.kind == "anthropic":
                report = audit_response(parse_sse_stream(text), body,
                                        model_aliases=gw.config.model_aliases)
            else:
                report = audit_chat_completion(parse_openai_sse(text), body,
                                               model_aliases=gw.config.model_aliases)
        except AuditInputError as exc:
            report = AuditReport(upstream.kind, body.get("model"), None, None, [Finding(
                UPSTREAM_ERROR, "warn", f"unparseable stream: {exc}")])
        gw.record(route, upstream_name, report, resp.status, started, stream=True, fallback=None)


class GatewayServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, config: GatewayConfig, *, quiet: bool = False) -> None:
        if not is_loopback_host(config.host):
            raise ConfigError(f"refusing to bind non-loopback host {config.host!r}")
        self.address_family = socket.AF_INET6 if ":" in config.host else socket.AF_INET
        self.gateway = Gateway(config)
        self.quiet = quiet
        super().__init__((config.host, config.port), GatewayHandler)


def main(argv: list[str] | None = None) -> int:
    default_cfg = Path(__file__).resolve().parent / "config.hive.json"  # HIVE default: remote egress off
    parser = argparse.ArgumentParser(description="Sovereign loopback LLM gateway")
    parser.add_argument("--config", type=Path, default=default_cfg)
    parser.add_argument("--port", type=int, help="override listen.port")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        if args.port is not None:
            if not 0 <= args.port <= 65535:
                raise ConfigError("--port must be 0-65535")
            config = dataclasses.replace(config, port=args.port)
        server = GatewayServer(config, quiet=args.quiet)
    except (ConfigError, OSError) as exc:
        print(f"gateway: {exc}", file=sys.stderr)
        return 2
    host, port = server.server_address[:2]
    print(f"sovereign gateway listening on http://{host}:{port} routes={sorted(config.routes)}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

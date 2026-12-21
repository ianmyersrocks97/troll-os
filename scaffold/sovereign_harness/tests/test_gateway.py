"""Gateway tests: loopback enforcement, key injection, auditing, telemetry, local fallback."""
from __future__ import annotations

import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from gateway.config import ConfigError, load_config, validate_config
from gateway.server import GatewayServer
from tests.conftest import REPO_ROOT, load_fixture

ANTHROPIC_REQ = {"model": "claude-opus-4-7", "max_tokens": 32,
                 "messages": [{"role": "user", "content": "ping"}]}
CLEAN = {"type": "message", "role": "assistant", "model": "claude-opus-4-7",
         "content": [{"type": "text", "text": "pong"}], "stop_reason": "end_turn",
         "usage": {"input_tokens": 3, "output_tokens": 1}}
LOCAL_OK = {"id": "x", "object": "chat.completion", "model": "local-fallback",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "local pong"},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2}}


class FakeUpstream:
    """Loopback stand-in for Anthropic / OpenAI / llama-server."""

    def __init__(self):
        self.responses: dict[str, tuple[int, bytes, str]] = {}
        self.received: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):  # noqa: N802
                body = self.rfile.read(int(self.headers["Content-Length"]))
                outer.received.append({"path": self.path, "headers": dict(self.headers),
                                       "body": json.loads(body)})
                status, payload, ctype = outer.responses.get(
                    self.path, (404, b'{"error":"none"}', "application/json"))
                self.send_response(status)
                self.send_header("content-type", ctype)
                self.send_header("content-length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def set(self, path, obj, status=200, ctype="application/json"):
        payload = obj.encode() if isinstance(obj, str) else json.dumps(obj).encode()
        self.responses[path] = (status, payload, ctype)

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def upstreams():
    primary, local = FakeUpstream(), FakeUpstream()
    yield primary, local
    primary.close()
    local.close()


def make_config(tmp_path, primary_url, local_url, fallback_on=("refusal", "upstream_error")):
    raw = {
        "listen": {"host": "127.0.0.1", "port": 0},
        "upstreams": {
            "anthropic": {"kind": "anthropic", "base_url": primary_url,
                          "api_key_env": "TEST_ANTHROPIC_KEY"},
            "openai": {"kind": "openai", "base_url": primary_url, "api_key_env": "TEST_OPENAI_KEY"},
            "local": {"kind": "openai", "base_url": local_url, "api_key_env": None,
                      "model": "local-fallback"},
        },
        "routes": {"/v1/messages": "anthropic", "/v1/chat/completions": "openai"},
        "fallback": {"enabled": True, "upstream": "local", "on": list(fallback_on)},
        "telemetry": {"path": "telemetry.jsonl"},
        "secrets_file": "keys.json",
    }
    return validate_config(raw, tmp_path)


@pytest.fixture
def gateway(tmp_path, upstreams, monkeypatch):
    monkeypatch.setenv("TEST_ANTHROPIC_KEY", "test-key-not-real")
    monkeypatch.setenv("TEST_OPENAI_KEY", "test-openai-not-real")
    primary, local = upstreams
    server = GatewayServer(make_config(tmp_path, primary.url, local.url), quiet=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server, primary, local, tmp_path / "telemetry.jsonl"
    server.shutdown()
    server.server_close()


def post(server, path, body, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    data = json.dumps(body).encode()
    conn.request("POST", path, body=data, headers={"content-type": "application/json",
                                                   **(headers or {})})
    resp = conn.getresponse()
    out = resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
    conn.close()
    return out


def telemetry(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# ------------------------------------------------------------------- config
def test_shipped_config_is_valid_and_loopback():
    cfg = load_config(REPO_ROOT / "gateway" / "config.json")
    assert cfg.host == "127.0.0.1" and cfg.upstreams["local"].base_url.endswith(":8081")


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "example.com", "::"])
def test_rejects_non_loopback_bind(tmp_path, host):
    raw = json.loads((REPO_ROOT / "gateway" / "config.json").read_text(encoding="utf-8"))
    raw["listen"]["host"] = host
    with pytest.raises(ConfigError):
        validate_config(raw, tmp_path)


@pytest.mark.parametrize("mutate", [
    lambda r: r["upstreams"]["anthropic"].__setitem__("api_key", "sk-inline"),
    lambda r: r["upstreams"]["anthropic"].__setitem__("base_url", "http://api.anthropic.com"),
    lambda r: r["upstreams"]["anthropic"].__setitem__("base_url", "https://u:p@api.anthropic.com"),
    lambda r: r["routes"].__setitem__("/v1/x", "missing"),
    lambda r: r["fallback"].__setitem__("on", ["everything"]),
    lambda r: r["upstreams"]["local"].__setitem__("base_url", "https://remote.example.com"),
])
def test_rejects_unsafe_config(tmp_path, mutate):
    raw = json.loads((REPO_ROOT / "gateway" / "config.json").read_text(encoding="utf-8"))
    mutate(raw)
    with pytest.raises(ConfigError):
        validate_config(raw, tmp_path)


# ------------------------------------------------------------------ proxying
def test_clean_request_proxied_with_server_side_key(gateway):
    server, primary, _, tel = gateway
    primary.set("/v1/messages", CLEAN)
    status, headers, body = post(server, "/v1/messages", ANTHROPIC_REQ,
                                 {"x-api-key": "client-supplied", "anthropic-beta": "b1"})
    assert status == 200 and json.loads(body)["content"][0]["text"] == "pong"
    assert headers["x-sovereign-audit"] == "clean"
    sent = {k.lower(): v for k, v in primary.received[0]["headers"].items()}
    assert sent["x-api-key"] == "test-key-not-real"  # client key stripped, server key injected
    assert sent["anthropic-beta"] == "b1"
    rec = telemetry(tel)[0]
    assert rec["gen_ai.request.model"] == rec["gen_ai.response.model"] == "claude-opus-4-7"
    assert "test-key-not-real" not in tel.read_text(encoding="utf-8")


def test_sticky_fallback_flagged_in_header_and_telemetry(gateway):
    server, primary, local, tel = gateway
    fx = load_fixture("sticky_fallback_iterations_only.json")
    primary.set("/v1/messages", fx["response"])
    status, headers, _ = post(server, "/v1/messages", fx["request"])
    assert status == 200
    assert "sticky_fallback" in headers["x-sovereign-audit"]
    assert "x-sovereign-fallback" not in headers  # sticky_fallback not in fallback.on here
    rec = telemetry(tel)[0]
    assert rec["gen_ai.request.model"] == "claude-opus-4-7"
    assert rec["gen_ai.response.model"] == "claude-sonnet-4-6"
    assert {"sticky_fallback", "model_mismatch"} <= set(rec["sovereign.findings"])
    assert not local.received


def test_refusal_triggers_local_fallback(gateway):
    server, primary, local, tel = gateway
    fx = load_fixture("refusal_billed_bio.json")
    primary.set("/v1/messages", fx["response"])
    local.set("/v1/chat/completions", LOCAL_OK)
    status, headers, body = post(server, "/v1/messages", fx["request"])
    msg = json.loads(body)
    assert status == 200 and headers["x-sovereign-fallback"] == "local"
    assert msg["type"] == "message" and msg["content"][0]["text"] == "local pong"
    assert local.received[0]["body"]["model"] == "local-fallback"
    rec = telemetry(tel)[0]
    assert rec["sovereign.local_fallback"] == "local"
    assert rec["sovereign.refusal.category"] == "bio"
    raw_token = fx["response"]["stop_details"]["fallback_credit_token"]
    assert raw_token not in tel.read_text(encoding="utf-8")


def test_upstream_5xx_falls_back_and_local_down_returns_error(gateway):
    server, primary, local, _ = gateway
    primary.set("/v1/messages", {"type": "error", "error": {"type": "overloaded_error"}}, 529)
    local.set("/v1/chat/completions", LOCAL_OK)
    status, headers, _ = post(server, "/v1/messages", ANTHROPIC_REQ)
    assert status == 200 and headers["x-sovereign-fallback"] == "local"
    local.set("/v1/chat/completions", {"error": "down"}, 500)
    status, headers, _ = post(server, "/v1/messages", ANTHROPIC_REQ)
    assert status == 529 and "upstream_error" in headers["x-sovereign-audit"]


def test_missing_key_uses_local_fallback(gateway, monkeypatch):
    server, primary, local, _ = gateway
    monkeypatch.delenv("TEST_ANTHROPIC_KEY")
    local.set("/v1/chat/completions", LOCAL_OK)
    status, headers, _ = post(server, "/v1/messages", ANTHROPIC_REQ)
    assert status == 200 and headers["x-sovereign-fallback"] == "local"
    assert not primary.received


def test_openai_route_audits_content_filter(gateway):
    server, primary, local, _ = gateway
    fx = load_fixture("openai_content_filter.json")
    primary.set("/v1/chat/completions", fx["response"])
    local.set("/v1/chat/completions", LOCAL_OK)
    status, headers, _ = post(server, "/v1/chat/completions", fx["request"])
    assert headers["x-sovereign-fallback"] == "local"
    assert local.received[0]["body"]["model"] == "local-fallback"


def test_streaming_passthrough_is_audited(gateway):
    server, primary, _, tel = gateway
    fx = load_fixture("refusal_billed_reasoning_extraction_sse.json")
    primary.set("/v1/messages", fx["response_sse"], ctype="text/event-stream")
    status, headers, body = post(server, "/v1/messages", fx["request"])
    assert status == 200 and b"message_start" in body
    assert headers["x-sovereign-audit"] == "post-hoc"
    rec = telemetry(tel)[0]
    assert rec["stream"] is True
    assert "billed_prestream_reasoning_extraction" in rec["sovereign.findings"]


# ---------------------------------------------------------- input validation
@pytest.mark.parametrize("body,code", [
    ({"model": "", "max_tokens": 1, "messages": [{"role": "user", "content": "x"}]}, 400),
    ({"model": "m", "messages": [{"role": "user", "content": "x"}]}, 400),
    ({"model": "m", "max_tokens": 1, "messages": []}, 400),
    ({"model": "m", "max_tokens": 1, "messages": [{}], "stream": "yes"}, 400),
    (["not", "an", "object"], 400),
])
def test_rejects_invalid_bodies(gateway, body, code):
    server, primary, _, _ = gateway
    status, _, _ = post(server, "/v1/messages", body)
    assert status == code and not primary.received


def test_rejects_foreign_host_header_and_unknown_route(gateway):
    server, primary, _, _ = gateway
    status, _, _ = post(server, "/v1/messages", ANTHROPIC_REQ, {"Host": "evil.example.com"})
    assert status == 403
    status, _, _ = post(server, "/v1/unknown", ANTHROPIC_REQ)
    assert status == 404
    assert not primary.received


def test_gateway_token_enforced_when_configured(tmp_path, upstreams, monkeypatch):
    primary, local = upstreams
    monkeypatch.setenv("TEST_ANTHROPIC_KEY", "k")
    monkeypatch.setenv("GW_TOKEN", "s3cret-local")
    cfg = make_config(tmp_path, primary.url, local.url)
    cfg = type(cfg)(**{**cfg.__dict__, "token_env": "GW_TOKEN"})
    server = GatewayServer(cfg, quiet=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        primary.set("/v1/messages", CLEAN)
        assert post(server, "/v1/messages", ANTHROPIC_REQ)[0] == 401
        ok = post(server, "/v1/messages", ANTHROPIC_REQ,
                  {"x-sovereign-gateway-token": "s3cret-local"})
        assert ok[0] == 200
    finally:
        server.shutdown()
        server.server_close()


def test_server_refuses_non_loopback_even_if_config_bypassed(tmp_path, upstreams):
    primary, local = upstreams
    cfg = make_config(tmp_path, primary.url, local.url)
    bad = type(cfg)(**{**cfg.__dict__, "host": "0.0.0.0"})
    with pytest.raises(ConfigError):
        GatewayServer(bad, quiet=True)

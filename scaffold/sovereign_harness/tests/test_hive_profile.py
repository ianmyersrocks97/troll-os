"""HIVE profile tests: 127.0.0.1:8787 only, llama-swap :8080 fallback, no remote (paid) egress."""
from __future__ import annotations

import http.client
import json
import os
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from gateway.config import ConfigError, load_config, validate_config
from gateway.server import Gateway, GatewayServer
from tests.conftest import REPO_ROOT, load_fixture
from tests.test_gateway import ANTHROPIC_REQ, LOCAL_OK, FakeUpstream, post

HIVE_CONFIG = REPO_ROOT / "gateway" / "config.hive.json"


def _hive_raw() -> dict:
    return json.loads(HIVE_CONFIG.read_text(encoding="utf-8"))


def test_hive_config_binds_8787_and_falls_back_to_llama_swap():
    cfg = load_config(HIVE_CONFIG)
    assert (cfg.host, cfg.port) == ("127.0.0.1", 8787)
    assert cfg.allow_remote_upstreams is False
    assert cfg.fallback_enabled and cfg.fallback_upstream == "llama_swap"
    assert cfg.upstreams["llama_swap"].base_url == "http://127.0.0.1:8080"
    assert cfg.secrets_file is None
    raw = _hive_raw()
    raw.pop("_comment")
    text = json.dumps(raw)
    assert ":4000" not in text and "0.0.0.0" not in text and "litellm" not in text.lower()


def test_hive_config_never_targets_strata_or_retired_litellm_for_fallback():
    cfg = load_config(HIVE_CONFIG)
    local = [u for u in cfg.upstreams.values() if u.base_url.startswith("http://")]
    assert [u.base_url for u in local] == ["http://127.0.0.1:8080"]


def test_egress_flag_must_be_boolean(tmp_path):
    raw = _hive_raw()
    raw["egress"]["allow_remote_upstreams"] = "no"
    with pytest.raises(ConfigError):
        validate_config(raw, tmp_path)
    raw["egress"] = ["x"]
    with pytest.raises(ConfigError):
        validate_config(raw, tmp_path)


def test_upstream_default_keeps_remote_egress_enabled():
    assert load_config(REPO_ROOT / "gateway" / "config.json").allow_remote_upstreams is True


@pytest.fixture
def hive_gateway(tmp_path, monkeypatch):
    """HIVE profile with the llama-swap seat replaced by a loopback fake on a free port."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-never-be-read")
    monkeypatch.setenv("OPENAI_API_KEY", "must-never-be-read")
    local = FakeUpstream()
    raw = _hive_raw()
    raw["listen"]["port"] = 0
    raw["upstreams"]["llama_swap"]["base_url"] = local.url
    raw["telemetry"]["path"] = "telemetry.jsonl"
    server = GatewayServer(validate_config(raw, tmp_path), quiet=True)
    opened: list[str] = []
    real_opener = Gateway._opener

    def spy(upstream):
        opened.append(upstream.base_url)
        return real_opener(upstream)

    monkeypatch.setattr(Gateway, "_opener", staticmethod(spy))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server, local, opened, tmp_path / "telemetry.jsonl"
    server.shutdown()
    server.server_close()
    local.close()


def test_anthropic_route_is_served_locally_without_remote_call(hive_gateway):
    server, local, opened, tel = hive_gateway
    local.set("/v1/chat/completions", LOCAL_OK)
    status, headers, body = post(server, "/v1/messages", ANTHROPIC_REQ)
    assert status == 200 and headers["x-sovereign-fallback"] == "llama_swap"
    assert json.loads(body)["content"][0]["text"] == "local pong"
    assert opened == [local.url]  # the remote Anthropic upstream was never opened
    assert local.received[0]["body"]["model"] == "local-second"
    rec = json.loads(tel.read_text(encoding="utf-8").splitlines()[0])
    assert "upstream_error" in rec["sovereign.findings"]
    assert rec["sovereign.local_fallback"] == "llama_swap"
    assert "must-never-be-read" not in tel.read_text(encoding="utf-8")


def test_openai_route_is_served_locally_without_remote_call(hive_gateway):
    server, local, opened, _ = hive_gateway
    fx = load_fixture("openai_content_filter.json")
    local.set("/v1/chat/completions", LOCAL_OK)
    status, headers, _ = post(server, "/v1/chat/completions", fx["request"])
    assert status == 200 and headers["x-sovereign-fallback"] == "llama_swap"
    assert opened == [local.url]


def test_streaming_to_remote_is_refused_not_proxied(hive_gateway):
    server, local, opened, tel = hive_gateway
    status, _, body = post(server, "/v1/messages", dict(ANTHROPIC_REQ, stream=True))
    assert status == 503 and b"allow_remote_upstreams" in body
    assert opened == [] and not local.received
    rec = json.loads(tel.read_text(encoding="utf-8").splitlines()[0])
    assert rec["stream"] is True and "upstream_error" in rec["sovereign.findings"]


def test_local_seat_down_returns_error_and_still_no_remote_call(hive_gateway):
    server, local, opened, _ = hive_gateway
    local.set("/v1/chat/completions", {"error": "down"}, 500)
    status, headers, _ = post(server, "/v1/messages", ANTHROPIC_REQ)
    assert status == 503 and "upstream_error" in headers["x-sovereign-audit"]
    assert opened == [local.url]


def test_healthz_reports_fallback_and_egress(hive_gateway):
    server = hive_gateway[0]
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    conn.request("GET", "/healthz")
    data = json.loads(conn.getresponse().read())
    conn.close()
    assert data == {"status": "ok", "routes": ["/v1/chat/completions", "/v1/messages"],
                    "fallback_upstream": "llama_swap", "remote_egress": False}


# ---- review r1: default profile, redirects, proxies, key resolver -----------------------------------------

def test_no_config_flag_loads_the_hive_profile(monkeypatch):
    import gateway.server as gs
    seen = {}

    class Stub:
        server_address = ("127.0.0.1", 8787)

        def __init__(self, config, quiet=False):
            seen["config"] = config

        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            pass

    monkeypatch.setattr(gs, "GatewayServer", Stub)
    assert gs.main([]) == 0
    cfg = seen["config"]
    assert cfg.allow_remote_upstreams is False and (cfg.host, cfg.port) == ("127.0.0.1", 8787)
    assert cfg.fallback_upstream == "llama_swap"
    assert cfg.upstreams["llama_swap"].base_url == "http://127.0.0.1:8080"  # never the :8081 Strata seat


class _Redirector:
    """Loopback server that answers every POST with a 302 to a non-loopback URL and counts hits."""

    def __init__(self, location="http://203.0.113.9:9/stolen"):
        self.hits = 0
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):  # noqa: N802
                self.rfile.read(int(self.headers["Content-Length"]))
                outer.hits += 1
                self.send_response(302)
                self.send_header("Location", location)
                self.send_header("content-length", "0")
                self.end_headers()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def connect_log(monkeypatch):
    """Record every outbound connect; non-loopback connects are recorded and refused, never made."""
    import socket
    real = socket.create_connection
    log: list[tuple] = []

    def fake(address, *a, **kw):
        log.append(tuple(address))
        if address[0] not in ("127.0.0.1", "::1", "localhost"):
            raise OSError("test: non-loopback connect refused")
        return real(address, *a, **kw)

    monkeypatch.setattr(socket, "create_connection", fake)
    return log


def _open_gateway(tmp_path, upstream_url, *, remote=True):
    raw = _hive_raw()
    raw["listen"]["port"] = 0
    raw["egress"]["allow_remote_upstreams"] = remote
    raw["upstreams"]["anthropic"]["base_url"] = upstream_url
    raw["upstreams"]["anthropic"]["api_key_env"] = None
    raw["fallback"]["enabled"] = False
    raw["telemetry"]["path"] = "telemetry.jsonl"
    return Gateway(validate_config(raw, tmp_path))


def test_upstream_redirect_is_an_error_and_no_second_request_is_made(tmp_path, connect_log):
    red = _Redirector()
    try:
        gw = _open_gateway(tmp_path, red.url)
        up = gw.config.upstreams["anthropic"]
        res = gw.call(up, "/v1/messages", ANTHROPIC_REQ, {})
        assert res.status == 502 and res.error and "redirect refused" in res.error
        assert red.hits == 1
        assert all(dest[0] == "127.0.0.1" for dest in connect_log), connect_log  # 203.0.113.9 never dialled
        with pytest.raises(urllib.error.HTTPError) as ei:
            gw.open_stream(up, "/v1/messages", dict(ANTHROPIC_REQ, stream=True), {})
        assert 300 <= ei.value.code < 400
        assert red.hits == 2 and all(dest[0] == "127.0.0.1" for dest in connect_log), connect_log
    finally:
        red.close()


def test_remote_opener_ignores_proxy_environment(tmp_path, monkeypatch, connect_log):
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(var, "http://127.0.0.1:1")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    gw = _open_gateway(tmp_path, "https://203.0.113.7:9")
    res = gw.call(gw.config.upstreams["anthropic"], "/v1/messages", ANTHROPIC_REQ, {})
    assert res.status == 502 and "unreachable" in res.error
    assert connect_log == [("203.0.113.7", 9)], connect_log  # dialled directly, never the proxy at 127.0.0.1:1


def test_api_key_resolver_never_called_for_remote_upstream_when_egress_off(hive_gateway, monkeypatch):
    import gateway.server as gs
    server, local, opened, _ = hive_gateway  # ANTHROPIC_API_KEY / OPENAI_API_KEY are set by the fixture
    assert os.environ["ANTHROPIC_API_KEY"] == "must-never-be-read"
    asked: list[str] = []
    real = gs.resolve_api_key

    def spy(upstream, secrets_file):
        asked.append(upstream.name)
        return real(upstream, secrets_file)

    monkeypatch.setattr(gs, "resolve_api_key", spy)
    local.set("/v1/chat/completions", LOCAL_OK)
    assert post(server, "/v1/messages", ANTHROPIC_REQ)[0] == 200
    assert post(server, "/v1/messages", dict(ANTHROPIC_REQ, stream=True))[0] == 503
    assert post(server, "/v1/chat/completions", load_fixture("openai_content_filter.json")["request"])[0] == 200
    cfg = server.gateway.config
    keyed = [n for n in asked if cfg.upstreams[n].api_key_env]
    assert keyed == [], f"credential resolver was asked for {keyed}"
    assert "must-never-be-read" not in json.dumps(local.received)

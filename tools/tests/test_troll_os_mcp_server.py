"""Unit tests for the local Troll OS MCP Server (`tools/troll_os_mcp_server.py`)."""
from __future__ import annotations

import asyncio
import http.server
import inspect
import json
import threading
from pathlib import Path

import pytest

from tools.troll_os_mcp_server import (
    TrollCoordinatorClient,
    TrollOSMCPToolkit,
    build_mcp_server,
    discover_coordinator,
    validate_loopback_url,
)


class _StubClient(TrollCoordinatorClient):
    def __init__(self, responses: dict[tuple[str, str], dict]):
        super().__init__(ready_paths=[])
        self._responses = responses
        self.calls: list[tuple[str, str, dict | None]] = []

    def connection(self):
        return {
            "base_url": "http://127.0.0.1:8765",
            "token": "test-tok",
            "port": 8765,
            "live": True,
            "ready_file": "stub/ready.json",
            "launch_url": "http://127.0.0.1:8765/?boot=abc",
        }

    def request(self, method: str, path: str, payload=None, *, timeout_s=None):
        self.calls.append((method.upper(), path, payload))
        return self._responses.get((method.upper(), path), {"ok": False, "status_code": 404, "error": "not mocked"})


def test_loopback_validation_rejects_non_loopback():
    assert validate_loopback_url("http://127.0.0.1:8765/") == "http://127.0.0.1:8765"
    assert validate_loopback_url("http://localhost:8080") == "http://localhost:8080"
    for bad in ("https://api.openai.com", "http://192.168.1.10:8765", "http://0.0.0.0:8765", "file:///etc/passwd"):
        with pytest.raises(ValueError, match="Charter P0"):
            validate_loopback_url(bad)


def test_discover_coordinator_rejects_external_ready_json(tmp_path: Path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"baseUrl": "https://evil.example", "token": "abc"}), encoding="utf-8")
    good = tmp_path / "good.json"
    good.write_text(json.dumps({"baseUrl": "http://127.0.0.1:59999", "token": "tok123", "port": 59999}), encoding="utf-8")

    found = discover_coordinator([bad, good])
    assert found is not None
    assert found["base_url"] == "http://127.0.0.1:59999"
    assert found["token"] == "tok123"


def test_mcp_server_does_not_expose_confirm_or_execute_tools(tmp_path: Path):
    stub = _StubClient({})
    tk = TrollOSMCPToolkit(client=stub, state_dir=tmp_path)
    server = build_mcp_server(tk)
    tools = asyncio.run(server.list_tools())
    names = {t.name for t in tools}
    assert "troll_plan_intent" in names
    assert "troll_propose_coding_escalation" in names
    assert "troll_confirm_intent" not in names
    assert "troll_execute_coding_escalation" not in names


def test_toolkit_status_plan_stop_and_blocked_approvals(tmp_path: Path):
    stub = _StubClient({
        ("GET", "/api/health"): {"ok": True, "status_code": 200, "data": {"ok": True, "mode": "live"}},
        ("GET", "/api/snapshot"): {
            "ok": True,
            "status_code": 200,
            "data": {"control_state": {"stop_latched": False, "offline_switch": False}, "active_profile": "default"},
        },
        ("POST", "/api/comp/intent/plan"): {
            "ok": True,
            "status_code": 200,
            "data": {
                "status": "planned",
                "requires_approval": True,
                "plan_sha256": "a" * 64,
                "steps": ["Draw a rose"],
                "why_line": "Will draw a rose locally.",
                "t2_proposal": {"id": "prop-123"},
            },
        },
        ("POST", "/api/stop"): {"ok": True, "status_code": 200, "data": {"ok": True, "stop_latched": True}},
    })
    tk = TrollOSMCPToolkit(client=stub, state_dir=tmp_path)

    st = tk.troll_status()
    assert st["ok"] is True
    assert st["coordinator"]["stop_latched"] is False

    plan = tk.troll_plan_intent("Draw a rose")
    assert plan["ok"] is True and plan["proposal_id"] == "prop-123" and plan["plan_sha256"] == "a" * 64

    # Both confirm/execute toolkit methods MUST fail closed (403) without calling Coordinator.
    calls_before = len(stub.calls)
    for res in (
        tk.troll_confirm_intent("prop-123", "a" * 64, input_modality="pointer"),
        tk.troll_confirm_intent("prop-123", "a" * 64, input_modality="voice"),
        tk.troll_execute_coding_escalation("esc-1", "b" * 64, confirm_mode="pointer"),
    ):
        assert res["ok"] is False
        assert res["status_code"] == 403
        assert res["status"] == "requires_human_ui_approval"
    assert len(stub.calls) == calls_before

    # Live app launch and live window focus are blocked over MCP (Charter M3); workspace_root arg is removed.
    assert "workspace_root" not in inspect.signature(tk.troll_launch_app).parameters
    live_launch = tk.troll_launch_app("obs", dry_run=False)
    assert live_launch["ok"] is False and live_launch["status_code"] == 403
    live_focus = tk.troll_focus_window("obs", dry_run=False)
    assert live_focus["ok"] is False and live_focus["status_code"] == 403

    stopped = tk.troll_stop("test halt")
    assert stopped["ok"] is True


def test_fail_closed_stop_and_offline_on_errors_or_missing_fields(tmp_path: Path):
    for resp in (
        {"ok": False, "status_code": 500, "error": "boom"},
        {"ok": False, "status_code": 0, "error": "down"},
        {"ok": True, "status_code": 200, "data": {}},
        {"ok": True, "status_code": 200, "data": {"control_state": {}}},
    ):
        tk = TrollOSMCPToolkit(client=_StubClient({("GET", "/api/snapshot"): resp}), state_dir=tmp_path)
        assert tk._is_stopped() is True
        assert tk._is_offline() is True
        assert tk.troll_launch_app("obs", dry_run=True)["status"] == "blocked_stop"
        assert tk.troll_focus_window("obs", dry_run=True)["status"] == "blocked_stop"


def test_toolkit_coding_escalation_routes_to_coordinator_and_respects_offline(tmp_path: Path):
    ws = tmp_path / "proj"
    ws.mkdir()
    (ws / "clean.py").write_text("x = 1\n", encoding="utf-8")
    stub = _StubClient({
        ("GET", "/api/snapshot"): {
            "ok": True,
            "status_code": 200,
            "data": {"control_state": {"stop_latched": False, "offline_switch": False}},
        },
        ("POST", "/api/comp/agents/escalate/propose"): {
            "ok": True,
            "status_code": 200,
            "data": {"ok": True, "status": "pending_approval", "card": {"proposal_id": "esc-coord-1"}},
        },
    })
    tk = TrollOSMCPToolkit(client=stub, state_dir=tmp_path)

    ok_prop = tk.troll_propose_coding_escalation("Add docstring", str(ws), ["clean.py"], provider="claude")
    assert ok_prop["ok"] is True and ok_prop["status"] == "pending_approval"
    assert ok_prop["card"]["proposal_id"] == "esc-coord-1"
    assert any(m == "POST" and p == "/api/comp/agents/escalate/propose" for m, p, _b in stub.calls)

    offline_stub = _StubClient({
        ("GET", "/api/snapshot"): {
            "ok": True,
            "status_code": 200,
            "data": {"control_state": {"stop_latched": False, "offline_switch": True}},
        }
    })
    tk_off = TrollOSMCPToolkit(client=offline_stub, state_dir=tmp_path)
    off_prop = tk_off.troll_propose_coding_escalation("Add docstring", str(ws), ["clean.py"], provider="claude")
    assert off_prop["ok"] is False and "Offline" in off_prop["error"]
    assert not any(p == "/api/comp/agents/escalate/propose" for _m, p, _b in offline_stub.calls)


def test_coordinator_client_verifies_identity_before_sending_token(tmp_path: Path):
    def _serve(handler_cls):
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        return srv, srv.server_address[1], th

    # 1. Rogue loopback listener must NEVER receive the Bearer token.
    rogue_auth_seen = []

    class RogueHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Authorization"):
                rogue_auth_seen.append(self.headers.get("Authorization"))
            body = json.dumps({"ok": True}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    rogue_srv, rogue_port, rogue_th = _serve(RogueHandler)
    try:
        ready = tmp_path / "rogue.json"
        ready.write_text(json.dumps({"baseUrl": f"http://127.0.0.1:{rogue_port}", "token": "secret-tok"}), encoding="utf-8")
        cli = TrollCoordinatorClient(ready_paths=[ready])
        res = cli.request("GET", "/api/snapshot")
        assert res["ok"] is False and "refused to send token" in res["error"]
        assert rogue_auth_seen == []
    finally:
        rogue_srv.shutdown()
        rogue_th.join(timeout=5)

    # 2. Genuine Coordinator 401 + no-store + exact detail passes identity check, then sends token.
    real_auth_seen = []

    class CoordHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            auth = self.headers.get("Authorization")
            if self.path == "/api/health" and not auth:
                body = json.dumps({"detail": "Invalid or missing coordinator token"}).encode("utf-8")
                self.send_response(401)
                self.send_header("Cache-Control", "no-store, private")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            real_auth_seen.append(auth)
            body = json.dumps({"ok": True, "mode": "live"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    real_srv, real_port, real_th = _serve(CoordHandler)
    try:
        ready = tmp_path / "real.json"
        ready.write_text(json.dumps({"baseUrl": f"http://127.0.0.1:{real_port}", "token": "secret-tok"}), encoding="utf-8")
        cli = TrollCoordinatorClient(ready_paths=[ready])
        res = cli.request("GET", "/api/health")
        assert res["ok"] is True and res["data"]["ok"] is True
        assert real_auth_seen == ["Bearer secret-tok"]
    finally:
        real_srv.shutdown()
        real_th.join(timeout=5)

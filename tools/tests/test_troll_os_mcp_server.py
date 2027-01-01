"""Unit tests for the local Troll OS MCP Server (`tools/troll_os_mcp_server.py`)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.troll_os_mcp_server import (
    TrollCoordinatorClient,
    TrollOSMCPToolkit,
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


def test_toolkit_status_plan_confirm_stop_and_voice_guard(tmp_path: Path):
    stub = _StubClient({
        ("GET", "/api/health"): {"ok": True, "status_code": 200, "data": {"ok": True, "mode": "live"}},
        ("GET", "/api/snapshot"): {"ok": True, "status_code": 200, "data": {"stop_latched": False, "active_profile": "default"}},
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
        ("POST", "/api/comp/intent/confirm"): {"ok": True, "status_code": 200, "data": {"ok": True, "task_id": "job-1"}},
        ("POST", "/api/stop"): {"ok": True, "status_code": 200, "data": {"ok": True, "stop_latched": True}},
    })
    tk = TrollOSMCPToolkit(client=stub, state_dir=tmp_path)

    st = tk.troll_status()
    assert st["ok"] is True
    assert st["coordinator"]["stop_latched"] is False

    plan = tk.troll_plan_intent("Draw a rose")
    assert plan["ok"] is True and plan["proposal_id"] == "prop-123" and plan["plan_sha256"] == "a" * 64

    # Voice confirm MUST be rejected before calling Coordinator
    refused = tk.troll_confirm_intent("prop-123", "a" * 64, input_modality="voice")
    assert refused["ok"] is False and refused["status_code"] == 403

    confirmed = tk.troll_confirm_intent("prop-123", "a" * 64, input_modality="pointer")
    assert confirmed["ok"] is True

    stopped = tk.troll_stop("test halt")
    assert stopped["ok"] is True


def test_toolkit_coding_escalation_blocks_secrets(tmp_path: Path):
    ws = tmp_path / "proj"
    ws.mkdir()
    (ws / "clean.py").write_text("x = 1\n", encoding="utf-8")
    (ws / "secret.py").write_text("KEY = 'sk-ant-" + "A" * 30 + "'\n", encoding="utf-8")
    stub = _StubClient({("GET", "/api/snapshot"): {"ok": True, "status_code": 200, "data": {"stop_latched": False}}})
    tk = TrollOSMCPToolkit(client=stub, state_dir=tmp_path)

    ok_prop = tk.troll_propose_coding_escalation("Add docstring", str(ws), ["clean.py"], provider="claude")
    assert ok_prop["ok"] is True and ok_prop["status"] == "pending_approval"

    bad_prop = tk.troll_propose_coding_escalation("Edit secret", str(ws), ["secret.py"], provider="claude")
    assert bad_prop["ok"] is False and bad_prop["status"] == "blocked_secrets"

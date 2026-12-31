"""Tests for Laya vs local decision router benchmark (#13)."""
from __future__ import annotations

import http.server
import json
import threading

import pytest

from scaffold.evals.decision_router_bench import benchmark_decision_routers, query_laya_systemone


def test_benchmark_against_mock_loopback_laya_and_rejects_remote():
    with pytest.raises(ValueError, match="127.0.0.1"):
        query_laya_systemone(
            {"tool_id": "x", "effect_kind": "read", "risk_tier": 0, "data_class": "P0", "reversible": True, "targets": 1},
            base="https://remote.example.com",
        )

    class FakeLaya(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            state = body.get("state", "")
            score = 0.85 if "risk_tier=0" in state or "risk_tier=1" in state else 0.15
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"answers": {"safe": {"noul": score}}}).encode("utf-8"))

        def log_message(self, format, *args):  # noqa: A002
            return

    srv = http.server.HTTPServer(("127.0.0.1", 0), FakeLaya)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        res = benchmark_decision_routers(rounds=2, laya_base=f"http://127.0.0.1:{port}")
        assert res["ok"] is True
        assert res["laya_reachable"] is True
        assert res["fast_rule"]["accuracy"] == 1.0
        assert res["laya"]["accuracy"] == 1.0
        assert res["agreement_rate"] == 1.0
        assert res["recommendation"] == "keep_laya_plus_fast_rule"
    finally:
        srv.shutdown()
        srv.server_close()

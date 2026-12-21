"""Sovereign harness status route: mounted in create_app, authenticated, read-only, never a fabricated pass."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from scaffold.coordinator.routes_sovereign_harness import build_router
from scaffold.coordinator.server import create_app

TOK = "harness-test-tok"


def test_status_route_is_mounted_authenticated_and_honest(tmp_path: Path) -> None:
    c = TestClient(create_app(tmp_path / "state", token=TOK, use_dbos=False))
    assert c.get("/api/sovereign-harness/status").status_code == 401  # same as every token-gated route
    r = c.get("/api/sovereign-harness/status", headers={"X-HG-Token": TOK})
    assert r.status_code == 200
    body = r.json()
    assert body["schema"] == "hive.sovereign_harness.status/v1" and body["paid_usd"] == 0.0
    assert body["gateway"]["status"] in {"ok", "unreachable", "error"}
    assert body["gateway"]["url"] == "http://127.0.0.1:8787"
    assert body["verifier"]["status"] in {"PASS", "FAIL", "NOT_RUN"}
    assert body["profile"]["local_fallback"] == "http://127.0.0.1:8080"
    assert body["profile"]["remote_egress"] is False
    assert c.post("/api/sovereign-harness/status", headers={"X-HG-Token": TOK}).status_code == 405


def _stub_app(status_fn) -> TestClient:
    def check_origin(request: Request) -> None:
        if request.headers.get("origin") == "https://evil.example":
            raise HTTPException(status_code=403, detail="origin")

    def check_token(request: Request) -> None:
        if request.headers.get("x-hg-token") != TOK:
            raise HTTPException(status_code=401, detail="token")

    app = FastAPI()
    app.include_router(build_router({"check_origin": check_origin, "check_token": check_token,
                                     "sovereign_harness_status": status_fn}))
    return TestClient(app)


def test_status_route_passes_through_and_degrades_without_500() -> None:
    seen = []
    c = _stub_app(lambda: seen.append(1) or {"schema": "x", "gateway": {"status": "ok"}})
    assert c.get("/api/sovereign-harness/status", headers={"x-hg-token": TOK}).json()["gateway"]["status"] == "ok"
    assert c.get("/api/sovereign-harness/status",
                 headers={"x-hg-token": TOK, "origin": "https://evil.example"}).status_code == 403
    assert seen == [1]

    def boom():
        raise RuntimeError("secret detail must not leak")

    r = _stub_app(boom).get("/api/sovereign-harness/status", headers={"x-hg-token": TOK})
    assert r.status_code == 200
    assert r.json()["verifier"]["status"] == "NOT_RUN" and r.json()["gateway"]["status"] == "error"
    assert "secret detail" not in r.text

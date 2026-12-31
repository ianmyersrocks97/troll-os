"""Tests for artifact-first annotation loop + routes_comp endpoints (Phase 1 #2)."""
from __future__ import annotations

import http.server
import json
import threading
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from scaffold.coordinator.routes_comp import build_router
from scaffold.learning.artifact_annotations import ArtifactAnnotationStore


def test_annotation_store_persistence_hints_and_non_pii_flight_record(tmp_path: Path, monkeypatch):
    recorded: list[tuple] = []

    def fake_record(tool, result, **kwargs):
        recorded.append((tool, result, kwargs))

    monkeypatch.setattr("scaffold.learning.artifact_annotations.flight_recorder.record", fake_record)

    store = ArtifactAnnotationStore(tmp_path / "profile_ian", artifact_server_url="")
    r1 = store.add(
        task_id="task-001",
        rating="needs_fix",
        desk_id="forge_3d",
        artifact_name="/secret/user/path/hero_mesh.glb",
        correction="Scale weapon down by 15% and keep rig centered",
        tags=["rig", "scale"],
        anchor="mesh#torso",
    )
    assert r1["ok"] is True
    assert r1["synced_to_artifact_server"] is False
    # Filename is basename-only
    assert r1["annotation"]["artifact_name"] == "hero_mesh.glb"

    r2 = store.add(
        task_id="task-001",
        rating="good",
        desk_id="forge_3d",
        correction="Looks clean now",
        tags=["rig"],
    )
    assert r2["ok"] is True

    listed = store.list_for_task("task-001")
    assert len(listed) == 2

    hints = store.recent_hints_for_desk("forge_3d")
    assert hints["total"] == 2
    assert hints["ratings"] == {"needs_fix": 1, "good": 1}
    assert hints["top_tags"][0] == "rig"
    assert len(hints["recent_corrections"]) == 1
    assert "Scale weapon down" in hints["recent_corrections"][0]["correction"]

    # Flight recorder received non-PII signals ONLY (no raw correction text or file paths)
    assert len(recorded) == 2
    assert recorded[0][0] == "artifact_annotation.forge_3d"
    assert recorded[0][1] == "check_failed"
    assert "Scale weapon" not in repr(recorded)
    assert "hero_mesh.glb" not in repr(recorded)


def test_annotation_store_loopback_artifact_server_bridge_and_p0_rejection(tmp_path: Path):
    # Non-loopback URL must be rejected per Charter P0
    bad_store = ArtifactAnnotationStore(tmp_path / "p1", artifact_server_url="https://evil.example.com")
    with pytest.raises(ValueError, match="loopback"):
        bad_store.add(task_id="task-002", rating="good", desk_id="code_forge")

    # Local loopback mock artifact-server succeeds
    received: list[dict] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            received.append({"path": self.path, "body": body})
            self.send_response(201)
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

        def log_message(self, format, *args):  # noqa: A002
            return

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        ok_store = ArtifactAnnotationStore(tmp_path / "p2", artifact_server_url=f"http://127.0.0.1:{port}")
        res = ok_store.add(
            task_id="task-003",
            rating="wrong_desk",
            desk_id="media_console",
            correction="Send beat stems to audio_studio instead",
            tags=["routing"],
        )
        assert res["synced_to_artifact_server"] is True
        assert len(received) == 1
        assert received[0]["path"] == "/api/artifacts/task-003/comments"
        assert received[0]["body"]["rating"] == "wrong_desk"
    finally:
        srv.shutdown()
        srv.server_close()


def test_routes_comp_artifact_annotation_endpoints_and_guards(tmp_path: Path):
    stopped = {"v": False}
    guest = {"v": False}
    ctx = {
        "state_root": str(tmp_path),
        "token": "test-tok",
        "check_origin": lambda req: None,
        "check_token": lambda req: None,
        "require_user_actor": lambda req, msg="": None,
        "active_profile_id": lambda: "ian",
        "is_stopped": lambda: stopped["v"],
        "is_guest": lambda: guest["v"],
        "actor_for": lambda req: "user",
    }
    app = FastAPI()
    app.include_router(build_router(ctx))
    client = TestClient(app)
    headers = {"Authorization": "Bearer test-tok"}

    # Mutating annotate succeeds
    resp = client.post(
        "/api/comp/artifacts/task-live-9/annotate",
        headers=headers,
        json={
            "rating": "needs_fix",
            "desk_id": "code_forge",
            "artifact_name": "plan.md",
            "correction": "Add rollback check",
            "tags": ["safety"],
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True
    assert data["annotation"]["desk_id"] == "code_forge"

    # Read back annotations + hints
    get_resp = client.get(
        "/api/comp/artifacts/task-live-9/annotations?desk_id=code_forge",
        headers=headers,
    )
    assert get_resp.status_code == 200
    gd = get_resp.json()
    assert len(gd["annotations"]) == 1
    assert gd["hints"]["ratings"]["needs_fix"] == 1

    # Invalid rating -> 400
    bad_resp = client.post(
        "/api/comp/artifacts/task-live-9/annotate",
        headers=headers,
        json={"rating": "bogus"},
    )
    assert bad_resp.status_code == 400

    # STOP latched -> 423
    stopped["v"] = True
    stop_resp = client.post(
        "/api/comp/artifacts/task-live-9/annotate",
        headers=headers,
        json={"rating": "good"},
    )
    assert stop_resp.status_code == 423
    stopped["v"] = False

    # Guest session -> 403 on both write and private read
    guest["v"] = True
    assert client.post("/api/comp/artifacts/task-live-9/annotate", headers=headers, json={"rating": "good"}).status_code == 403
    assert client.get("/api/comp/artifacts/task-live-9/annotations", headers=headers).status_code == 403

"""Tests for COMP-09 `/api/comp/*` coordinator routes (M3, STOP, guest, A9, A11, D16)."""
from __future__ import annotations

import contextlib
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from scaffold.coordinator.routes_comp import build_router
from scaffold.coordinator.server import create_app
from scaffold.durable.task_undo import TaskUndoJournal
from scaffold.exec_graph import graph as eg
from scaffold.v4_governance.resource_profiles import ResourceProfileController
from scaffold.v4_runtime.router import DirectRouter

USER = {"X-HG-Token": "comp-user-token-000000"}
HIVE = {"X-HG-Token": "comp-hive-token-000000"}


@pytest.fixture
def isolated_model_choice(monkeypatch):
    """The canned response in these tests must not depend on a live GPU swap."""
    monkeypatch.setattr(DirectRouter, "_local_choice", lambda self: contextlib.nullcontext(
        {"endpoint": "http://127.0.0.1:1234/v1", "model": "route-test-double"}))


@pytest.fixture
def client(tmp_path: Path):
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>comp</title>", encoding="utf-8")
    app = create_app(
        tmp_path / "state",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        c.state_dir = tmp_path / "state"
        yield c


SOURCE = "Replant the greenhouse before Friday."


def _assert_completed(c, response):
    import time

    body = response.json()
    url = "/api/comp/intent/jobs/" + body["task_id"]
    deadline = time.monotonic() + 12
    while body["task"]["state"] in ("queued", "running") and time.monotonic() < deadline:
        time.sleep(.02)
        body = c.get(url, headers=USER).json()
    assert body["ok"] and body["task"]["state"] == "done", body
    output = c.get(url + "/output", headers=USER)
    assert output.status_code == 200 and SOURCE.encode() in output.content
    assert b"p0ref:" not in output.content
    assert len(output.content) == body["task"]["outputs"][0]["bytes"]


def _sample_plan_json():
    return {
        "pantheon_id": "hephaestus",
        "mcp_server": "desk",
        "distilled_prompt": "Summarize a note",
        "deliverable_summary": "Summary {{title}}",
        "parameters": {"title": {"type": "string", "value": SOURCE, "default": SOURCE, "label": "Title"}},
        "nodes": [{
            "node_id": "n1",
            "depends_on": [],
            "layer1_plain_english": "Summarize {{title}}",
            "layer2_param_refs": ["title"],
            "layer3_execution": {
                "engine": "mcp_tool",
                "tool_name": "summarize_note",
                "command_template": "summarize_note(text={{title}})",
                "deterministic": True,
            },
        }],
    }


def _standalone_client(tmp_path: Path):
    from fastapi import FastAPI

    proposals = {}

    def _submit(tool_id, effect_kind, why_plain, *, data_class="P1", payload=None, rule_id=None):
        pid = f"prop-{len(proposals) + 1}"
        row = {"id": pid, "source": f"tool:{tool_id}", "effect_kind": effect_kind, "data_class": data_class,
               "payload": payload, "status": "awaiting_confirm"}
        proposals[pid] = row
        return row

    def _verify(pid, expected_tool_id, *, expected_digest=None, consume=True):
        row = proposals.get(pid)
        if not row or row["source"] != f"tool:{expected_tool_id}":
            raise PermissionError("proposal not found")
        if consume:
            row["status"] = "consumed"
        return row

    state = {"guest": False, "stopped": False, "actor": "user"}

    def _require_user(_req, msg):
        if state["actor"] != "user":
            from fastapi import HTTPException
            raise HTTPException(status_code=403, detail=msg)

    mock_router = DirectRouter(
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(_sample_plan_json())}}]})
        )
    )
    prof_ctrl = ResourceProfileController(
        voice_active_fn=lambda: False,
        held_lanes_fn=lambda: [],
        fullscreen_state_fn=lambda: False,
        snapshot_incumbent_fn=lambda: {"model": "m", "context_length": 4096, "parallel": 1},
        evict_fn=lambda: {"had_incumbent": True},
        restore_fn=lambda _s: "ok",
        telemetry_reader_fn=lambda: {"used_mib": 1000, "total_mib": 16303, "free_mib": 15303},
    )

    ws = tmp_path / "ws"
    ws.mkdir()
    ctx = {
        "state_root": tmp_path / "state",
        "comp_workspace_root": ws,
        "check_origin": lambda _req: None,
        "check_token": lambda _req: None,
        "require_user_actor": _require_user,
        "is_guest": lambda: state["guest"],
        "is_stopped": lambda: state["stopped"],
        "submit_t2_proposal": _submit,
        "verify_confirmed_t2_proposal": _verify,
        "intent_router": mock_router,
        "profile_controller": prof_ctrl,
    }
    app = FastAPI()
    app.include_router(build_router(ctx))
    return TestClient(app), state, ws, tmp_path / "state"


def test_mounted_routes_enforce_auth_guest_hive_actor_and_stop(client):
    assert client.get("/api/comp/profiles/status").status_code == 401
    assert client.get("/api/comp/apps", headers=USER).status_code == 200
    assert client.get("/api/comp/models/packs?ram_gib=64&vram_gib=16&free_disk_gib=100", headers=USER).status_code == 200

    # HIVE actor refused on M3 routes.
    assert client.post("/api/comp/profiles/switch", json={"profile": "play"}, headers=HIVE).status_code == 403
    assert client.post("/api/comp/byok/preview", json={"text": "hi", "data_class": "P1"}, headers=HIVE).status_code == 403

    # BYOK preview rejects api_key field automatically (400) and blocks P0.
    bad_key = client.post("/api/comp/byok/preview", json={"text": "hi", "api_key": "sk-secret"}, headers=USER)
    assert bad_key.status_code == 400
    p0 = client.post("/api/comp/byok/preview", json={"text": "private", "data_class": "P0"}, headers=USER)
    assert p0.status_code == 200 and p0.json()["would_be_sendable"] is False

    # Guest session seals private reads & mutations.
    assert client.post("/api/profiles/guest/enter", headers=USER).status_code == 200
    assert client.get("/api/comp/folders", headers=USER).status_code == 403
    assert client.post("/api/comp/folders/scan", headers=USER).status_code == 403
    assert client.post("/api/profiles/guest/exit", headers=USER).status_code == 200

    # STOP latch returns 423 on mutations.
    assert client.post("/api/stop", headers=USER).status_code == 200
    assert client.post("/api/comp/profiles/switch", json={"profile": "play"}, headers=USER).status_code == 423


def test_intent_plan_confirm_a9_profiles_folders_and_undo(tmp_path: Path):
    c, _state, ws, state_dir = _standalone_client(tmp_path)

    # Plan produces T2 proposal bound to plan_sha256; voice confirm is refused (A9), keyboard/pointer accepted.
    planned = c.post("/api/comp/intent/plan", json={"text": "summarize my notes " + SOURCE, "data_class": "P1"})
    assert planned.status_code == 200
    body = planned.json()
    assert body["status"] == "planned" and body["t2_proposal"]["id"] == "prop-1"
    plan_sha = body["plan_sha256"]
    assert len(plan_sha) == 64 and len(body["steps"]) == 1

    voice_refused = c.post(
        "/api/comp/intent/confirm",
        json={"proposal_id": "prop-1", "input_modality": "voice", "plan_sha256": plan_sha},
    )
    assert voice_refused.status_code == 403 and "A9" in voice_refused.json()["detail"]

    bad_sha = c.post(
        "/api/comp/intent/confirm",
        json={"proposal_id": "prop-1", "input_modality": "keyboard", "plan_sha256": "0" * 64},
    )
    assert bad_sha.status_code == 403 and "digest" in bad_sha.json()["detail"]

    ok_confirm = c.post(
        "/api/comp/intent/confirm",
        json={"proposal_id": "prop-1", "input_modality": "keyboard", "plan_sha256": plan_sha},
    )
    assert ok_confirm.status_code == 200 and ok_confirm.json()["ok"] is True
    assert ok_confirm.json()["plan_sha256"] == plan_sha
    _assert_completed(c, ok_confirm)

    # Profile switch desk -> play -> desk.
    assert c.post("/api/comp/profiles/switch", json={"profile": "play"}).status_code == 200
    assert c.get("/api/comp/profiles/status").json()["profile"] == "play"
    assert c.post("/api/comp/profiles/switch", json={"profile": "desk"}).status_code == 200

    # Folder add / scan / search / forget.
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "a.md").write_text("hello emeraldcomp9", encoding="utf-8")
    assert c.post("/api/comp/folders/add", json={"folder_path": str(notes)}).status_code == 200
    assert c.post("/api/comp/folders/scan").json()["indexed"] == 1
    assert len(c.get("/api/comp/folders/search?q=emeraldcomp9").json()["hits"]) == 1
    assert c.post("/api/comp/folders/forget", json={"folder_path": str(notes)}).json()["remaining_hits"] == 0

    # Undo route: 404 missing, 200 success, 409 conflict.
    assert c.post("/api/comp/undo/nonexistent").status_code == 404
    f = ws / "file.txt"
    f.write_text("v1", encoding="utf-8")
    j = TaskUndoJournal(state_dir / "comp_profiles" / "default" / "undo_journal", ws)
    j.snapshot_before("t-ok", [f])
    f.write_text("v2", encoding="utf-8")
    j.commit_after("t-ok")
    assert c.post("/api/comp/undo/t-ok").status_code == 200
    assert f.read_text(encoding="utf-8") == "v1"

    j.snapshot_before("t-conf", [f])
    f.write_text("v2", encoding="utf-8")
    j.commit_after("t-conf")
    f.write_text("v3-user", encoding="utf-8")
    resp_conf = c.post("/api/comp/undo/t-conf")
    assert resp_conf.status_code == 409
    detail = resp_conf.json()["detail"]
    assert detail["partial"] is False
    assert detail["restored"] == []
    assert detail["removed"] == []
    assert detail["rolled_back"] == []
    assert detail["rollback_errors"] == []
    assert detail["conflicts"][0]["rel_path"] == "file.txt"


def test_undo_route_returns_409_with_rollback_details_on_verify_window_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from scaffold.durable import task_undo as tu

    c, _state, ws, state_dir = _standalone_client(tmp_path)
    va = ws / "va.txt"
    vb = ws / "vb.txt"
    va.write_bytes(b"v1-va")
    vb.write_bytes(b"v1-vb")
    j = TaskUndoJournal(state_dir / "comp_profiles" / "default" / "undo_journal", ws)
    j.snapshot_before("t-verify-409", [va, vb])
    va.write_bytes(b"v2-va")
    vb.write_bytes(b"v2-vb")
    j.commit_after("t-verify-409")

    orig_atomic = tu._atomic_write_bytes
    triggered = {"done": False}

    def _corrupt_vb_before_verify(dest: Path, data: bytes, *, mode: int | None = None) -> None:
        orig_atomic(dest, data, mode=mode)
        if not triggered["done"] and Path(dest) == vb.resolve():
            triggered["done"] = True
            vb.write_bytes(b"v3-concurrent-vb")

    monkeypatch.setattr(tu, "_atomic_write_bytes", _corrupt_vb_before_verify)
    resp = c.post("/api/comp/undo/t-verify-409")
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert detail["partial"] is False
    assert detail["restored"] == []
    assert detail["removed"] == []
    assert detail["rolled_back"] == ["va.txt"]
    assert detail["rollback_errors"] == []
    assert detail["conflicts"][0]["rel_path"] == "vb.txt"
    assert va.read_bytes() == b"v2-va"
    assert vb.read_bytes() == b"v3-concurrent-vb"


def test_real_create_app_intent_a9_replay_and_profile_isolation(tmp_path: Path, monkeypatch, isolated_model_choice):
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>comp-e2e</title>", encoding="utf-8")
    post_hits = []

    def _fake_post_once(self, url, body):
        post_hits.append((url, body.get("model")))
        return {"choices": [{"message": {"content": json.dumps(_sample_plan_json())}}]}

    monkeypatch.setattr(DirectRouter, "_post_once", _fake_post_once)
    monkeypatch.setattr(
        DirectRouter,
        "_local_choice",
        lambda self: __import__("contextlib").nullcontext({"endpoint": self.endpoint, "model": self.model}),
    )
    app = create_app(
        tmp_path / "state",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        # Exercise real POST /api/comp/intent/plan through create_app's wired _get_v4_router.
        planned = c.post(
            "/api/comp/intent/plan",
            headers=USER,
            json={"text": "summarize my notes " + SOURCE, "data_class": "P1"},
        )
        assert planned.status_code == 200
        pbody = planned.json()
        assert pbody["status"] == "planned" and len(post_hits) == 1
        prop_id = pbody["t2_proposal"]["id"]
        plan_sha = pbody["plan_sha256"]
        assert len(plan_sha) == 64 and len(pbody["steps"]) == 1

        # Generic Harmonia confirm route MUST refuse approval_channel=keyboard_or_pointer (A9).
        generic = c.post(
            f"/api/harmonia/proposals/{prop_id}/confirm",
            headers=USER,
            json={"read_back_confirmed": True},
        )
        assert generic.status_code == 403 and "A9" in generic.json()["detail"]

        # /api/comp/intent/confirm refuses voice and wrong digest, accepts keyboard once, then refuses replay.
        assert c.post(
            "/api/comp/intent/confirm",
            headers=USER,
            json={"proposal_id": prop_id, "input_modality": "voice", "plan_sha256": plan_sha},
        ).status_code == 403
        assert c.post(
            "/api/comp/intent/confirm",
            headers=USER,
            json={"proposal_id": prop_id, "input_modality": "keyboard", "plan_sha256": "f" * 64},
        ).status_code == 403
        ok = c.post(
            "/api/comp/intent/confirm",
            headers=USER,
            json={"proposal_id": prop_id, "input_modality": "keyboard", "plan_sha256": plan_sha},
        )
        assert ok.status_code == 200 and ok.json()["proposal"]["decision"] == "consumed"
        _assert_completed(c, ok)
        replay = c.post(
            "/api/comp/intent/confirm",
            headers=USER,
            json={"proposal_id": prop_id, "input_modality": "keyboard", "plan_sha256": plan_sha},
        )
        assert replay.status_code == 403

        # Cross-profile folder isolation (and B5 exclusion of secret.md).
        notes = tmp_path / "pA_notes"
        notes.mkdir()
        (notes / "alpha_note.md").write_text("profileAonlytoken777", encoding="utf-8")
        (notes / "secret.md").write_text("excludedsecret888", encoding="utf-8")
        assert c.post("/api/comp/folders/add", headers=USER, json={"folder_path": str(notes)}).status_code == 200
        assert c.post("/api/comp/folders/scan", headers=USER).json()["indexed"] == 1
        assert len(c.get("/api/comp/folders/search?q=profileAonlytoken777", headers=USER).json()["hits"]) == 1
        assert c.get("/api/comp/folders/search?q=excludedsecret888", headers=USER).json()["hits"] == []

        # Create and switch to a second profile and verify isolation.
        created = c.post("/api/profiles", headers=USER, json={"name": "Second User", "kind": "adult"})
        assert created.status_code == 200
        second_id = created.json()["profile"]["id"]
        sw = c.post("/api/profiles/switch", headers=USER, json={"profile_id": second_id})
        assert sw.status_code == 200
        assert c.get("/api/comp/folders", headers=USER).json()["folders"] == []
        assert c.get("/api/comp/folders/search?q=profileAonlytoken777", headers=USER).json()["hits"] == []


def test_encrypted_plans_mid_plan_guest_switch_and_never_egress_label(tmp_path: Path, monkeypatch, isolated_model_choice):
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>comp-vault-e2e</title>", encoding="utf-8")
    plan_payload = _sample_plan_json()
    plan_payload["distilled_prompt"] = "Draft memo for Zebulon"
    monkeypatch.setattr(
        DirectRouter,
        "_post_once",
        lambda self, url, body: {"choices": [{"message": {"content": json.dumps(plan_payload)}}]},
    )
    monkeypatch.setattr(
        DirectRouter,
        "_local_choice",
        lambda self: __import__("contextlib").nullcontext({"endpoint": self.endpoint, "model": self.model}),
    )

    state_dir = tmp_path / "state_enc"
    app = create_app(
        state_dir,
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
        passphrase="vault-secret-pass-99",
        recovery_code="vault-rec-code-88",
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        # N2: P1 plan saved encrypted (no plaintext "Zebulon" anywhere under state_dir), deleted on consume.
        planned = c.post(
            "/api/comp/intent/plan",
            headers=USER,
            json={"text": "Draft memo for Zebulon " + SOURCE, "data_class": "P1"},
        )
        assert planned.status_code == 200
        body = planned.json()
        prop_id = body["t2_proposal"]["id"]
        plan_sha = body["plan_sha256"]

        enc_files = list(state_dir.rglob("*.enc"))
        json_plan_files = list(state_dir.rglob("plans/*.json"))
        assert len(enc_files) == 1 and json_plan_files == []
        for f in state_dir.rglob("*"):
            if f.is_file():
                assert b"Zebulon" not in f.read_bytes(), f"plaintext leaked in {f}"

        ok = c.post(
            "/api/comp/intent/confirm",
            headers=USER,
            json={"proposal_id": prop_id, "input_modality": "pointer", "plan_sha256": plan_sha},
        )
        assert ok.status_code == 200 and ok.json()["proposal"]["decision"] == "consumed"
        _assert_completed(c, ok)
        assert list(state_dir.rglob("*.enc")) == []

        # N4: speech and sensor-derived proposals preserve data_class="P0" in Harmonia.
        for dc_in in ("P0", "speech", "sensor-derived"):
            p = c.post(
                "/api/comp/intent/plan",
                headers=USER,
                json={"text": f"private {dc_in} note {SOURCE}", "data_class": dc_in},
            )
            assert p.status_code == 200
            assert p.json()["t2_proposal"]["proposal"]["data_class"] == "P0"
            assert SOURCE not in p.text
            confirmed = c.post("/api/comp/intent/confirm", headers=USER, json={
                "proposal_id": p.json()["t2_proposal"]["id"], "input_modality": "keyboard",
                "plan_sha256": p.json()["plan_sha256"]})
            assert confirmed.status_code == 200 and SOURCE not in confirmed.text
            _assert_completed(c, confirmed)

        # N3: guest entered mid-plan -> 409, no saved plan, no submitted proposal, no raw_dialogue leak.
        plans_before = len(list(state_dir.rglob("*.enc")))
        called_guest = [False]

        def _mid_plan_guest(self, url, body):
            if not called_guest[0]:
                called_guest[0] = True
                assert c.post("/api/profiles/guest/enter", headers=USER).status_code == 200
            return {"choices": [{"message": {"content": json.dumps(plan_payload)}}]}

        monkeypatch.setattr(DirectRouter, "_post_once", _mid_plan_guest)
        r_mid = c.post(
            "/api/comp/intent/plan",
            headers=USER,
            json={"text": "Owner secret Zebulon mid-plan", "data_class": "P1"},
        )
        assert r_mid.status_code == 409
        assert "Zebulon" not in r_mid.text
        assert len(list(state_dir.rglob("*.enc"))) == plans_before


def test_no_await_under_bound_profile_and_nonblocking_sensor_kill_and_ttl_sweep(tmp_path: Path, monkeypatch, isolated_model_choice):
    import ast
    import os
    import socket
    import threading
    import time
    import uvicorn
    from scaffold.docs_pipeline.folder_index import OptInFolderIndex

    # 1. Static guard: ZERO await expressions inside any `with _bound_profile(...):` block in routes_comp.py.
    rc_src = (Path(__file__).resolve().parent / "routes_comp.py").read_text(encoding="utf-8")
    tree = ast.parse(rc_src)
    for node in ast.walk(tree):
        if isinstance(node, (ast.With, ast.AsyncWith)):
            uses_bound = any(
                isinstance(item.context_expr, ast.Call)
                and isinstance(item.context_expr.func, ast.Name)
                and item.context_expr.func.id == "_bound_profile"
                for item in node.items
            )
            if uses_bound:
                for sub in ast.walk(node):
                    assert not isinstance(sub, ast.Await), f"await found inside _bound_profile at line {sub.lineno}"

    # 2. Live concurrent uvicorn test: sensor kill finishes fast while slow scan runs (no lock stall/deadlock).
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>comp-conc</title>", encoding="utf-8")
    state_dir = tmp_path / "state_conc"
    app = create_app(
        state_dir,
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    entered_scan = threading.Event()
    orig_scan = OptInFolderIndex.scan_once

    def _slow_scan(self, *, should_abort=None):
        entered_scan.set()
        time.sleep(0.8)
        return orig_scan(self, should_abort=should_abort)

    monkeypatch.setattr(OptInFolderIndex, "scan_once", _slow_scan)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    srv_thread = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    srv_thread.start()
    try:
        deadline = time.monotonic() + 15
        while not srv.started:
            assert time.monotonic() < deadline and srv_thread.is_alive()
            time.sleep(0.05)
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=base, headers=USER, timeout=10) as cli:
            assert cli.post("/api/v4/sensors/kill", json={}).status_code == 200
            scan_out = []
            t_scan = threading.Thread(
                target=lambda: scan_out.append(httpx.post(f"{base}/api/comp/folders/scan", headers=USER, timeout=10))
            )
            t_scan.start()
            assert entered_scan.wait(timeout=5)
            t0 = time.monotonic()
            kill_res = cli.post("/api/v4/sensors/kill", json={})
            kill_elapsed = time.monotonic() - t0
            t_scan.join(timeout=10)
            assert kill_res.status_code == 200
            assert kill_elapsed < 0.5, f"sensor kill stalled behind scan: {kill_elapsed:.2f}s"
            assert scan_out and scan_out[0].status_code == 200
    finally:
        srv.should_exit = True
        srv_thread.join(timeout=10)

    # 3. Mid-scan guest entry -> 409, mid-scan STOP -> 423, and abandoned plan TTL sweep.
    monkeypatch.setattr(OptInFolderIndex, "scan_once", orig_scan)
    monkeypatch.setattr(
        DirectRouter,
        "_post_once",
        lambda self, url, body: {"choices": [{"message": {"content": json.dumps(_sample_plan_json())}}]},
    )
    monkeypatch.setattr(
        DirectRouter,
        "_local_choice",
        lambda self: __import__("contextlib").nullcontext({"endpoint": self.endpoint, "model": self.model}),
    )
    app2 = create_app(
        tmp_path / "state_mid",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    with TestClient(app2, base_url="http://127.0.0.1:8765") as c:
        def _scan_then_guest(self, *, should_abort=None):
            assert c.post("/api/profiles/guest/enter", headers=USER).status_code == 200
            return {"indexed": 0}

        monkeypatch.setattr(OptInFolderIndex, "scan_once", _scan_then_guest)
        assert c.post("/api/comp/folders/scan", headers=USER).status_code == 409
        assert c.post("/api/profiles/guest/exit", headers=USER).status_code == 200

        def _scan_then_stop(self, *, should_abort=None):
            assert c.post("/api/stop", headers=USER).status_code == 200
            return {"indexed": 0}

        monkeypatch.setattr(OptInFolderIndex, "scan_once", _scan_then_stop)
        assert c.post("/api/comp/folders/scan", headers=USER).status_code == 423
        assert c.post("/api/system/clear-stop", headers=USER).status_code == 200

        # Nit 2: abandoned expired plan file is swept on next _save_plan().
        first = c.post("/api/comp/intent/plan", headers=USER, json={"text": "first " + SOURCE, "data_class": "P1"})
        assert first.status_code == 200
        plans_dirs = list((tmp_path / "state_mid" / "comp_profiles").glob("*/plans"))
        assert len(plans_dirs) == 1
        stale = plans_dirs[0] / "stale-abandoned.json"
        stale.write_text('{"old": true}', encoding="utf-8")
        old_ts = time.time() - 7200
        os.utime(stale, (old_ts, old_ts))
        second = c.post("/api/comp/intent/plan", headers=USER, json={"text": "second " + SOURCE, "data_class": "P1"})
        assert second.status_code == 200
        assert not stale.exists()


def test_real_unpatched_scan_plus_add_pause_resume_no_deadlock_and_delayed_forget_guard(tmp_path: Path):
    import socket
    import threading
    import time
    import uvicorn
    from scaffold.docs_pipeline.folder_index import OptInFolderIndex

    # 1. Real unpatched concurrency/deadlock test: 500 files scanned concurrently with add/pause/resume + kill/STOP.
    bulk = tmp_path / "bulk_docs"
    bulk.mkdir()
    for i in range(500):
        (bulk / f"note_{i:04d}.txt").write_text(f"bulk item {i} searchabletoken", encoding="utf-8")
    extra = tmp_path / "extra_dir"
    extra.mkdir()

    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>comp-deadlock</title>", encoding="utf-8")
    app = create_app(
        tmp_path / "state_deadlock",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    srv_thread = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    srv_thread.start()
    try:
        deadline = time.monotonic() + 15
        while not srv.started:
            assert time.monotonic() < deadline and srv_thread.is_alive()
            time.sleep(0.05)
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=base, headers=USER, timeout=15) as cli:
            assert cli.post("/api/comp/folders/add", json={"folder_path": str(bulk)}).status_code == 200
            assert cli.post("/api/v4/sensors/kill", json={}).status_code == 200

            workers = []
            results = {}

            def _req(name, path, body=None):
                r = httpx.post(f"{base}{path}", headers=USER, json=body, timeout=15)
                results[name] = r.status_code

            for name, path, body in (
                ("scan", "/api/comp/folders/scan", None),
                ("add", "/api/comp/folders/add", {"folder_path": str(extra)}),
                ("pause", "/api/comp/folders/pause", {"folder_path": str(extra)}),
                ("resume", "/api/comp/folders/resume", {"folder_path": str(extra)}),
            ):
                t = threading.Thread(target=_req, args=(name, path, body))
                workers.append(t)
                t.start()

            time.sleep(0.05)
            t_kill0 = time.monotonic()
            kill_r = cli.post("/api/v4/sensors/kill", json={})
            kill_dt = time.monotonic() - t_kill0
            t_stop0 = time.monotonic()
            stop_r = cli.post("/api/stop")
            stop_dt = time.monotonic() - t_stop0

            for t in workers:
                t.join(timeout=10)
                assert not t.is_alive(), "worker deadlocked during concurrent scan + add/pause/resume"

            assert kill_r.status_code == 200 and kill_dt < 0.5, f"kill stalled: {kill_dt:.2f}s"
            assert stop_r.status_code == 200 and stop_dt < 0.5, f"STOP stalled: {stop_dt:.2f}s"
            assert results.get("scan") in (200, 423)

            # 2. Delayed forget during guest entry must NOT delete consent (409, folder remains consented).
            assert cli.post("/api/system/clear-stop").status_code == 200
        state_root = tmp_path / "state_deadlock"
        db_paths = list((state_root / "comp_profiles").glob("*/folder_index.sqlite"))
        assert len(db_paths) == 1
        # Simulate delayed forget directly against OptInFolderIndex + commit_guard raising on guest.
        idx_direct = OptInFolderIndex(db_paths[0])
        try:
            def _guest_guard():
                import contextlib
                from fastapi import HTTPException

                @contextlib.contextmanager
                def _cm():
                    raise HTTPException(status_code=409, detail="guest entered")
                    yield  # pragma: no cover

                return _cm()

            with pytest.raises(Exception):
                idx_direct.forget_folder(bulk, actor="user", commit_guard=_guest_guard)
            assert any(f["folder_path"] == str(bulk.resolve()) for f in idx_direct.list_folders())
        finally:
            idx_direct.close()
    finally:
        srv.should_exit = True
        srv_thread.join(timeout=10)


def test_slow_path_io_does_not_freeze_stop_or_kill(tmp_path: Path, monkeypatch):
    import socket
    import threading
    import time
    import uvicorn
    from scaffold.docs_pipeline import folder_index as fi

    slow_add_dir = tmp_path / "slow_add"
    slow_add_dir.mkdir()
    slow_pause_dir = tmp_path / "slow_pause"
    slow_pause_dir.mkdir()

    release_io = threading.Event()
    in_add_io = threading.Event()
    in_pause_io = threading.Event()
    orig_validate = fi.OptInFolderIndex._validate_root
    orig_safe_canon = fi._safe_canonical

    def _slow_validate(self, folder_path):
        in_add_io.set()
        assert release_io.wait(timeout=10)
        return orig_validate(self, folder_path)

    def _slow_safe_canon(path):
        if Path(path).name == "slow_pause":
            in_pause_io.set()
            assert release_io.wait(timeout=10)
        return orig_safe_canon(path)

    monkeypatch.setattr(fi.OptInFolderIndex, "_validate_root", _slow_validate)
    monkeypatch.setattr(fi, "_safe_canonical", _slow_safe_canon)

    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>comp-io</title>", encoding="utf-8")
    app = create_app(
        tmp_path / "state_io",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    srv_thread = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    srv_thread.start()
    try:
        deadline = time.monotonic() + 15
        while not srv.started:
            assert time.monotonic() < deadline and srv_thread.is_alive()
            time.sleep(0.05)
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=base, headers=USER, timeout=10) as cli:
            assert cli.post("/api/v4/sensors/kill", json={}).status_code == 200
            out = {}
            t_add = threading.Thread(
                target=lambda: out.__setitem__(
                    "add", httpx.post(f"{base}/api/comp/folders/add", headers=USER, json={"folder_path": str(slow_add_dir)}, timeout=10).status_code
                )
            )
            t_pause = threading.Thread(
                target=lambda: out.__setitem__(
                    "pause", httpx.post(f"{base}/api/comp/folders/pause", headers=USER, json={"folder_path": str(slow_pause_dir)}, timeout=10).status_code
                )
            )
            t_add.start()
            t_pause.start()
            assert in_add_io.wait(timeout=5) and in_pause_io.wait(timeout=5)

            t0 = time.monotonic()
            r_kill = cli.post("/api/v4/sensors/kill", json={})
            kill_dt = time.monotonic() - t0
            t1 = time.monotonic()
            r_stop = cli.post("/api/stop")
            stop_dt = time.monotonic() - t1

            release_io.set()
            t_add.join(timeout=10)
            t_pause.join(timeout=10)
            assert r_kill.status_code == 200 and kill_dt < 0.4, f"kill stalled during path I/O: {kill_dt:.2f}s"
            assert r_stop.status_code == 200 and stop_dt < 0.4, f"STOP stalled during path I/O: {stop_dt:.2f}s"
            assert out.get("add") == 423
            assert out.get("pause") == 423
            assert cli.get("/api/comp/folders").json()["folders"] == []
    finally:
        srv.should_exit = True
        srv_thread.join(timeout=10)


def test_encrypted_scan_caches_vault_keys_and_stays_responsive(tmp_path: Path, monkeypatch):
    import socket
    import threading
    import time
    import uvicorn
    from scaffold.harmonia import schema as hschema

    bulk = tmp_path / "enc_bulk"
    bulk.mkdir()
    for i in range(100):
        (bulk / f"doc_{i:03d}.txt").write_text(f"encrypted memo {i} ambervault", encoding="utf-8")
    extra = tmp_path / "enc_extra"
    extra.mkdir()

    unlock_calls = []
    orig_unlock = hschema.unlock_vault

    def _spy_unlock(*args, **kwargs):
        unlock_calls.append(1)
        return orig_unlock(*args, **kwargs)

    monkeypatch.setattr(hschema, "unlock_vault", _spy_unlock)

    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>comp-enc-perf</title>", encoding="utf-8")
    app = create_app(
        tmp_path / "state_enc_perf",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
        passphrase="enc-perf-passphrase-42",
        recovery_code="enc-perf-recovery-99",
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    srv_thread = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    srv_thread.start()
    try:
        deadline = time.monotonic() + 15
        while not srv.started:
            assert time.monotonic() < deadline and srv_thread.is_alive()
            time.sleep(0.05)
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=base, headers=USER, timeout=20) as cli:
            # Measure baseline encrypted STOP latency (1 PBKDF2 open_membrane call inside /api/stop).
            t_base0 = time.monotonic()
            assert cli.post("/api/stop").status_code == 200
            baseline_stop_dt = time.monotonic() - t_base0
            assert cli.post("/api/system/clear-stop").status_code == 200

            assert cli.post("/api/comp/folders/add", json={"folder_path": str(bulk)}).status_code == 200
            assert cli.post("/api/v4/sensors/kill", json={}).status_code == 200

            # Full 100-file encrypted scan triggers ZERO additional unlock_vault PBKDF2 calls.
            unlocks_before_scan = len(unlock_calls)
            t_full0 = time.monotonic()
            full_scan = cli.post("/api/comp/folders/scan")
            full_scan_dt = time.monotonic() - t_full0
            assert full_scan.status_code == 200 and full_scan.json()["indexed"] == 100
            assert full_scan_dt < 5.0, f"encrypted 100-file scan slow: {full_scan_dt:.2f}s"
            assert len(unlock_calls) == unlocks_before_scan, (
                f"expected 0 PBKDF2 calls during 100-file scan, got {len(unlock_calls) - unlocks_before_scan}"
            )

            # Concurrent scan + add/pause/resume + kill + STOP stays responsive with no PBKDF2 storm.
            results = {}

            def _req(name, path, body=None):
                t0 = time.monotonic()
                r = httpx.post(f"{base}{path}", headers=USER, json=body, timeout=20)
                results[name] = (r.status_code, time.monotonic() - t0)

            threads = [
                threading.Thread(target=_req, args=(n, p, b))
                for n, p, b in (
                    ("scan", "/api/comp/folders/scan", None),
                    ("add", "/api/comp/folders/add", {"folder_path": str(extra)}),
                    ("pause", "/api/comp/folders/pause", {"folder_path": str(extra)}),
                    ("resume", "/api/comp/folders/resume", {"folder_path": str(extra)}),
                )
            ]
            for t in threads:
                t.start()
            time.sleep(0.05)
            t_kill0 = time.monotonic()
            r_kill = cli.post("/api/v4/sensors/kill", json={})
            kill_dt = time.monotonic() - t_kill0
            t_stop0 = time.monotonic()
            r_stop = cli.post("/api/stop")
            stop_dt = time.monotonic() - t_stop0
            for t in threads:
                t.join(timeout=15)
                assert not t.is_alive()

            assert r_kill.status_code == 200 and kill_dt < 0.5, f"encrypted kill stalled: {kill_dt:.2f}s"
            stop_cap = max(baseline_stop_dt + 0.35, 0.8)
            assert r_stop.status_code == 200 and stop_dt < stop_cap, (
                f"encrypted STOP stalled: {stop_dt:.2f}s (baseline {baseline_stop_dt:.2f}s)"
            )
            scan_code, scan_dt = results["scan"]
            assert scan_code in (200, 423) and scan_dt < 5.0, f"encrypted scan slow/failed: {scan_code} {scan_dt:.2f}s"
            assert len(unlock_calls) - unlocks_before_scan <= 1, (
                f"unexpected extra PBKDF2 derivations during scan+stop: {len(unlock_calls) - unlocks_before_scan}"
            )
    finally:
        srv.should_exit = True
        srv_thread.join(timeout=10)


def test_folder_semaphore_keeps_kill_responsive_under_pause_flood(tmp_path: Path, monkeypatch):
    import socket
    import threading
    import time
    import uvicorn
    from scaffold.docs_pipeline.folder_index import OptInFolderIndex

    target = tmp_path / "sem_dir"
    target.mkdir()
    entered_scan = threading.Event()
    orig_scan = OptInFolderIndex.scan_once

    def _slow_scan(self, *, should_abort=None):
        entered_scan.set()
        time.sleep(0.8)
        return orig_scan(self, should_abort=should_abort)

    monkeypatch.setattr(OptInFolderIndex, "scan_once", _slow_scan)

    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>comp-sem</title>", encoding="utf-8")
    app = create_app(
        tmp_path / "state_sem",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    srv_thread = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    srv_thread.start()
    try:
        deadline = time.monotonic() + 15
        while not srv.started:
            assert time.monotonic() < deadline and srv_thread.is_alive()
            time.sleep(0.05)
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=base, headers=USER, timeout=10) as cli:
            assert cli.post("/api/v4/sensors/kill", json={}).status_code == 200
            t_scan = threading.Thread(
                target=lambda: httpx.post(f"{base}/api/comp/folders/scan", headers=USER, timeout=10)
            )
            t_scan.start()
            assert entered_scan.wait(timeout=5)
            pause_threads = [
                threading.Thread(
                    target=lambda: httpx.post(f"{base}/api/comp/folders/pause", headers=USER, json={"folder_path": str(target)}, timeout=10)
                )
                for _ in range(25)
            ]
            for t in pause_threads:
                t.start()
            time.sleep(0.1)
            t0 = time.monotonic()
            r_kill = cli.post("/api/v4/sensors/kill", json={})
            kill_dt = time.monotonic() - t0
            t_scan.join(timeout=10)
            for t in pause_threads:
                t.join(timeout=10)
            assert r_kill.status_code == 200
            assert kill_dt < 0.5, f"kill stalled under 25 concurrent pause calls: {kill_dt:.2f}s"
    finally:
        srv.should_exit = True
        srv_thread.join(timeout=10)


def test_forget_5000_files_does_not_freeze_stop_or_kill(tmp_path: Path, monkeypatch):
    import contextlib
    import random
    import socket
    import sqlite3
    import threading
    import time
    import uvicorn
    from scaffold.docs_pipeline.folder_index import OptInFolderIndex

    folder_a = tmp_path / "bulk5k_a"
    folder_b = tmp_path / "bulk5k_b"
    folder_a.mkdir()
    folder_b.mkdir()
    canon_a = str(folder_a.resolve())
    canon_b = str(folder_b.resolve())

    rng = random.Random(7)
    vocab = [f"w{k}" for k in range(20_000)]

    def _doc(sentinel: str) -> str:
        words = [vocab[int((rng.random() ** 2) * 20_000)] for _ in range(499)]
        words.append(sentinel)
        return " ".join(words)

    entered_guard = threading.Event()
    guard_held: list[float] = []
    orig_forget = OptInFolderIndex.forget_folder

    def _instrumented_forget(self, folder_path, *, actor="user", commit_guard=None):
        if callable(commit_guard):
            def _wrapped_guard():
                inner = commit_guard()

                @contextlib.contextmanager
                def _cm():
                    with inner:
                        t0 = time.monotonic()
                        entered_guard.set()
                        try:
                            yield
                        finally:
                            guard_held.append(time.monotonic() - t0)

                return _cm()

            return orig_forget(self, folder_path, actor=actor, commit_guard=_wrapped_guard)
        return orig_forget(self, folder_path, actor=actor, commit_guard=commit_guard)

    monkeypatch.setattr(OptInFolderIndex, "forget_folder", _instrumented_forget)

    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>comp-forget-5k</title>", encoding="utf-8")
    state_dir = tmp_path / "state_forget_5k"
    app = create_app(
        state_dir,
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    srv_thread = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    srv_thread.start()
    try:
        deadline = time.monotonic() + 15
        while not srv.started:
            assert time.monotonic() < deadline and srv_thread.is_alive()
            time.sleep(0.05)
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=base, headers=USER, timeout=30) as cli:
            assert cli.post("/api/comp/folders/add", json={"folder_path": str(folder_a)}).status_code == 200
            assert cli.post("/api/comp/folders/add", json={"folder_path": str(folder_b)}).status_code == 200
            assert cli.post("/api/v4/sensors/kill", json={}).status_code == 200

            db_paths = list((state_dir / "comp_profiles").glob("*/folder_index.sqlite"))
            assert len(db_paths) == 1
            seed_conn = sqlite3.connect(str(db_paths[0]))
            try:
                with seed_conn:
                    for canon, sentinel in ((canon_a, "forget5katok"), (canon_b, "forget5kbtok")):
                        seed_conn.executemany(
                            "INSERT INTO indexed_files(file_path, folder_path, mtime_ns, size_bytes, sha256, data_class, untrusted_data) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            [(str(Path(canon) / f"f_{i:05d}.txt"), canon, i, 3500, f"{i:064x}", "P0", 1) for i in range(1, 1501)],
                        )
                        seed_conn.executemany(
                            "INSERT INTO indexed_fts(file_path, folder_path, content) VALUES (?, ?, ?)",
                            [(str(Path(canon) / f"f_{i:05d}.txt"), canon, _doc(sentinel)) for i in range(1, 1501)],
                        )
            finally:
                # Close seeding connection before forget so WAL checkpoint sees no busy reader.
                seed_conn.close()

            # 1. Forget 1,500 x 500-word docs concurrently with sensor kill (kill does not latch STOP).
            out_a = {}

            def _forget_a():
                t0 = time.monotonic()
                r = httpx.post(f"{base}/api/comp/folders/forget", headers=USER, json={"folder_path": str(folder_a)}, timeout=30)
                out_a["res"] = r
                out_a["dt"] = time.monotonic() - t0

            ta = threading.Thread(target=_forget_a)
            ta.start()
            assert entered_guard.wait(timeout=10), "forget_a never entered commit_guard"
            t_kill0 = time.monotonic()
            r_kill = cli.post("/api/v4/sensors/kill", json={})
            kill_dt = time.monotonic() - t_kill0
            ta.join(timeout=30)
            assert not ta.is_alive()
            assert r_kill.status_code == 200 and kill_dt < 0.5, f"kill froze during forget: {kill_dt:.2f}s"
            assert guard_held and guard_held[-1] < 0.4, f"commit_guard held too long: {guard_held}"
            assert out_a["res"].status_code == 200 and out_a["dt"] < 15.0, f"forget slow: {out_a['dt']:.2f}s"
            body_a = out_a["res"].json()
            assert body_a["removed_files"] == 1500 and body_a["remaining_hits"] == 0 and body_a["wal_checkpoint_busy"] == 0

            # 2. Forget second 1,500 x 500-word folder concurrently with STOP.
            entered_guard.clear()
            out_b = {}

            def _forget_b():
                t0 = time.monotonic()
                r = httpx.post(f"{base}/api/comp/folders/forget", headers=USER, json={"folder_path": str(folder_b)}, timeout=30)
                out_b["res"] = r
                out_b["dt"] = time.monotonic() - t0

            tb = threading.Thread(target=_forget_b)
            tb.start()
            assert entered_guard.wait(timeout=10), "forget_b never entered commit_guard"
            t_stop0 = time.monotonic()
            r_stop = cli.post("/api/stop")
            stop_dt = time.monotonic() - t_stop0
            tb.join(timeout=30)
            assert not tb.is_alive()
            assert r_stop.status_code == 200 and stop_dt < 0.5, f"STOP froze during forget: {stop_dt:.2f}s"
            assert len(guard_held) >= 2 and guard_held[-1] < 0.4, f"commit_guard held too long: {guard_held}"
            assert out_b["res"].status_code in (200, 423, 409)
    finally:
        srv.should_exit = True
        srv_thread.join(timeout=10)


def test_unforget_route_and_read_write_semaphore_isolation(tmp_path: Path, monkeypatch):
    import socket
    import threading
    import time
    import uvicorn
    from scaffold.docs_pipeline import folder_index as fi

    # 1. /api/comp/folders/unforget route: HIVE 403, guest 403, STOP 423, user restores forgotten single file.
    docs = tmp_path / "unforget_docs"
    docs.mkdir()
    keep_f = docs / "keep.txt"
    drop_f = docs / "drop.txt"
    keep_f.write_text("keepunforget111", encoding="utf-8")
    drop_f.write_text("dropunforget222", encoding="utf-8")

    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>comp-unforget</title>", encoding="utf-8")
    app = create_app(
        tmp_path / "state_unforget",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/comp/folders/add", headers=USER, json={"folder_path": str(docs)}).status_code == 200
        assert c.post("/api/comp/folders/scan", headers=USER).json()["indexed"] == 2
        assert c.post("/api/comp/folders/forget", headers=USER, json={"folder_path": str(drop_f)}).json()["remaining_hits"] == 0
        assert c.post("/api/comp/folders/scan", headers=USER).status_code == 200
        assert c.get("/api/comp/folders/search?q=dropunforget222", headers=USER).json()["hits"] == []

        assert c.post("/api/comp/folders/unforget", headers=HIVE, json={"folder_path": str(drop_f)}).status_code == 403
        assert c.post("/api/profiles/guest/enter", headers=USER).status_code == 200
        assert c.post("/api/comp/folders/unforget", headers=USER, json={"folder_path": str(drop_f)}).status_code == 403
        assert c.post("/api/profiles/guest/exit", headers=USER).status_code == 200
        assert c.post("/api/stop", headers=USER).status_code == 200
        assert c.post("/api/comp/folders/unforget", headers=USER, json={"folder_path": str(drop_f)}).status_code == 423
        assert c.post("/api/system/clear-stop", headers=USER).status_code == 200

        uf = c.post("/api/comp/folders/unforget", headers=USER, json={"folder_path": str(drop_f)})
        assert uf.status_code == 200 and uf.json()["unforgotten"] is True
        assert c.post("/api/comp/folders/scan", headers=USER).json()["indexed"] == 1
        assert len(c.get("/api/comp/folders/search?q=dropunforget222", headers=USER).json()["hits"]) == 1

        # N1 + N2: empty, whitespace, and NUL folder_path values return HTTP 400 on all 5 routes.
        for route in ("add", "pause", "resume", "unforget", "forget"):
            for bad in ("", "   ", "bad\x00path"):
                r_bad = c.post(f"/api/comp/folders/{route}", headers=USER, json={"folder_path": bad})
                assert r_bad.status_code == 400, f"{route} accepted {bad!r}: {r_bad.status_code} {r_bad.text}"

    # 2. M4: 25 slow pause calls fill all 4 folder_write_sem slots without blocking GET /folders or kill.
    slow_dir = tmp_path / "slow_sem_pause"
    slow_dir.mkdir()
    in_slow_pause = threading.Event()
    orig_safe_canon = fi._safe_canonical

    def _slow_safe_canon(path):
        if Path(path).name == "slow_sem_pause":
            in_slow_pause.set()
            time.sleep(0.8)
        return orig_safe_canon(path)

    monkeypatch.setattr(fi, "_safe_canonical", _slow_safe_canon)
    app2 = create_app(
        tmp_path / "state_rw_sem",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app2, log_level="error"))
    srv_thread = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    srv_thread.start()
    try:
        deadline = time.monotonic() + 15
        while not srv.started:
            assert time.monotonic() < deadline and srv_thread.is_alive()
            time.sleep(0.05)
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=base, headers=USER, timeout=10) as cli:
            assert cli.post("/api/v4/sensors/kill", json={}).status_code == 200
            pause_threads = [
                threading.Thread(
                    target=lambda: httpx.post(f"{base}/api/comp/folders/pause", headers=USER, json={"folder_path": str(slow_dir)}, timeout=10)
                )
                for _ in range(25)
            ]
            for t in pause_threads:
                t.start()
            assert in_slow_pause.wait(timeout=5)
            time.sleep(0.1)

            t_list0 = time.monotonic()
            r_list = cli.get("/api/comp/folders")
            list_dt = time.monotonic() - t_list0
            t_kill0 = time.monotonic()
            r_kill = cli.post("/api/v4/sensors/kill", json={})
            kill_dt = time.monotonic() - t_kill0

            for t in pause_threads:
                t.join(timeout=10)
            assert r_list.status_code == 200 and list_dt < 0.4, f"GET /folders blocked by write flood: {list_dt:.2f}s"
            assert r_kill.status_code == 200 and kill_dt < 0.4, f"kill blocked by write flood: {kill_dt:.2f}s"
    finally:
        srv.should_exit = True
        srv_thread.join(timeout=10)


def test_codex_hardening_private_read_binding_dry_run_voice_digest_and_isolated_lock(tmp_path: Path, monkeypatch):
    import socket
    import threading
    import time
    import uvicorn
    from scaffold.docs_pipeline.folder_index import OptInFolderIndex
    from scaffold.gateway.vram_swap import enter_voice_priority
    from scaffold.v4_forge import app_bridge

    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>comp-hardening</title>", encoding="utf-8")
    app = create_app(
        tmp_path / "state_hardening",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    docs = tmp_path / "private_owner_docs"
    docs.mkdir()
    (docs / "owner_note.txt").write_text("OwnerPrivateExcerpt991", encoding="utf-8")

    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/comp/folders/add", headers=USER, json={"folder_path": str(docs)}).status_code == 200
        assert c.post("/api/comp/folders/scan", headers=USER).json()["indexed"] == 1

        # B1: mid-read guest entry on GET /folders and GET /folders/search leaks zero private data.
        orig_list = OptInFolderIndex.list_folders
        orig_search = OptInFolderIndex.search

        def _list_then_guest(self):
            res = orig_list(self)
            assert c.post("/api/profiles/guest/enter", headers=USER).status_code == 200
            return res

        monkeypatch.setattr(OptInFolderIndex, "list_folders", _list_then_guest)
        r_list_mid = c.get("/api/comp/folders", headers=USER)
        assert r_list_mid.status_code in (403, 409)
        assert "private_owner_docs" not in r_list_mid.text
        monkeypatch.setattr(OptInFolderIndex, "list_folders", orig_list)
        assert c.post("/api/profiles/guest/exit", headers=USER).status_code == 200

        def _search_then_guest(self, query, *, limit=20):
            res = orig_search(self, query, limit=limit)
            assert c.post("/api/profiles/guest/enter", headers=USER).status_code == 200
            return res

        monkeypatch.setattr(OptInFolderIndex, "search", _search_then_guest)
        r_search_mid = c.get("/api/comp/folders/search?q=OwnerPrivateExcerpt991", headers=USER)
        assert r_search_mid.status_code in (403, 409)
        assert "OwnerPrivateExcerpt991" not in r_search_mid.text
        monkeypatch.setattr(OptInFolderIndex, "search", orig_search)
        assert c.post("/api/profiles/guest/exit", headers=USER).status_code == 200

        # B5: /apps/open rejects non-bool dry_run with 400 and rechecks live gates before launch.
        for bad_dry in (None, 0, "", [], "false"):
            r_bad_dry = c.post(
                "/api/comp/apps/open",
                headers=USER,
                json={"app_id": "vscode", "file_path": "a.txt", "dry_run": bad_dry},
            )
            assert r_bad_dry.status_code == 400, f"expected 400 for dry_run={bad_dry!r}, got {r_bad_dry.status_code}"

        launched = []

        def _prep_then_stop(*_args, **_kwargs):
            assert c.post("/api/stop", headers=USER).status_code == 200
            return {"ok": True, "app_id": "vscode", "argv": ["code", "a.txt"], "shell": False}

        monkeypatch.setattr(app_bridge, "prepare_open", _prep_then_stop)
        monkeypatch.setattr(app_bridge.subprocess, "Popen", lambda *a, **kw: launched.append((a, kw)))
        r_launch_stop = c.post(
            "/api/comp/apps/open",
            headers=USER,
            json={"app_id": "vscode", "file_path": "a.txt", "dry_run": False},
        )
        assert r_launch_stop.status_code == 423
        assert launched == []
        assert c.post("/api/system/clear-stop", headers=USER).status_code == 200

        # I2: /folders/scan returns 409 while voice priority is active.
        with enter_voice_priority():
            r_voice_scan = c.post("/api/comp/folders/scan", headers=USER)
            assert r_voice_scan.status_code == 409
            assert "voice_priority_active" in r_voice_scan.text
        assert c.post("/api/comp/folders/scan", headers=USER).status_code == 200

        # M2: non-ASCII or malformed plan_sha256 returns 400 (never 500).
        for bad_sha in ("\u00e9" * 64, "abc123", "A" * 64):
            r_bad_sha = c.post(
                "/api/comp/intent/confirm",
                headers=USER,
                json={"proposal_id": "prop-1", "input_modality": "keyboard", "plan_sha256": bad_sha},
            )
            assert r_bad_sha.status_code == 400, f"expected 400 for {bad_sha!r}, got {r_bad_sha.status_code}"

    # Claude Round 8 I1: slow first folder index open does not block GET /api/comp/profiles/status.
    orig_init = OptInFolderIndex.__init__
    entered_init = threading.Event()

    def _slow_init(self, *args, **kwargs):
        entered_init.set()
        time.sleep(0.8)
        return orig_init(self, *args, **kwargs)

    monkeypatch.setattr(OptInFolderIndex, "__init__", _slow_init)
    app_iso = create_app(
        tmp_path / "state_iso_lock",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app_iso, log_level="error"))
    srv_thread = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    srv_thread.start()
    try:
        deadline = time.monotonic() + 15
        while not srv.started:
            assert time.monotonic() < deadline and srv_thread.is_alive()
            time.sleep(0.05)
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=base, headers=USER, timeout=10) as cli:
            t_list = threading.Thread(target=lambda: httpx.get(f"{base}/api/comp/folders", headers=USER, timeout=10))
            t_list.start()
            assert entered_init.wait(timeout=5)
            t0 = time.monotonic()
            r_status = cli.get("/api/comp/profiles/status")
            status_dt = time.monotonic() - t0
            t_list.join(timeout=10)
            assert r_status.status_code == 200
            assert status_dt < 0.4, f"/profiles/status stalled behind folder index open: {status_dt:.2f}s"
    finally:
        srv.should_exit = True
        srv_thread.join(timeout=10)


def test_escalation_routes_offline_switch_fail_closed_timeout_and_real_cli_bridge(tmp_path: Path, monkeypatch):
    import subprocess
    from scaffold.gateway import cli_bridge

    # 1. Missing is_offline in standalone router context fails closed with 423.
    standalone_dir = tmp_path / "standalone"
    standalone_dir.mkdir()
    sc, _state, sws, _sdir = _standalone_client(standalone_dir)
    (sws / "a.py").write_text("x = 1\n", encoding="utf-8")
    r_fc = sc.post(
        "/api/comp/agents/escalate/propose",
        json={"objective": "Edit a.py", "allowed_paths": ["a.py"], "provider": "claude"},
    )
    assert r_fc.status_code == 423 and "Offline" in r_fc.json()["detail"]

    # 2. Mounted create_app client enforces real offline switch, timeout validation, and real cli_bridge.run_cli.
    html = tmp_path / "HexGenieOS_esc.html"
    html.write_text("<title>esc</title>", encoding="utf-8")
    ws = tmp_path / "esc_ws"
    ws.mkdir()
    (ws / "app.py").write_text("x = 1\n", encoding="utf-8")
    app = create_app(
        tmp_path / "state_esc",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    seen = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = argv
        seen["kwargs"] = kwargs
        (Path(kwargs["cwd"]) / "app.py").write_text("x = 2\n", encoding="utf-8")
        payload = json.dumps({
            "type": "result",
            "result": "Escalate OK",
            "usage": {"input_tokens": 5, "output_tokens": 4},
            "total_cost_usd": 0.0,
        })
        return subprocess.CompletedProcess(argv, 0, stdout=payload, stderr="")

    monkeypatch.setattr(cli_bridge, "resolve_executable", lambda _p: ["fake-claude"])
    monkeypatch.setattr(cli_bridge.subprocess, "run", fake_run)

    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        # Turn offline switch ON -> propose returns 423.
        assert c.post("/api/system/offline-switch", json={"enabled": True}, headers=USER).status_code == 200
        r_off_prop = c.post(
            "/api/comp/agents/escalate/propose",
            headers=USER,
            json={"objective": "Bump x", "workspace_root": str(ws), "allowed_paths": ["app.py"], "provider": "claude"},
        )
        assert r_off_prop.status_code == 423 and "Offline" in r_off_prop.json()["detail"]

        # Turn offline switch OFF -> propose succeeds.
        assert c.post("/api/system/offline-switch", json={"enabled": False}, headers=USER).status_code == 200
        r_prop = c.post(
            "/api/comp/agents/escalate/propose",
            headers=USER,
            json={"objective": "Bump x", "workspace_root": str(ws), "allowed_paths": ["app.py"], "provider": "claude"},
        )
        assert r_prop.status_code == 200
        card = r_prop.json()["card"]

        # Invalid timeout_s returns 400 without consuming proposal.
        for bad_to in (0, -1, "bad", 9999, True, 10**400):
            r_bad = c.post(
                "/api/comp/agents/escalate/confirm",
                headers=USER,
                json={
                    "proposal_id": card["proposal_id"],
                    "proposal_sha256": card["proposal_sha256"],
                    "confirm_mode": "pointer",
                    "timeout_s": bad_to,
                },
            )
            assert r_bad.status_code == 400, f"expected 400 for timeout_s={bad_to!r}"

        # Offline switch turned ON after propose -> confirm returns 423 without spawning.
        assert c.post("/api/system/offline-switch", json={"enabled": True}, headers=USER).status_code == 200
        r_off_conf = c.post(
            "/api/comp/agents/escalate/confirm",
            headers=USER,
            json={
                "proposal_id": card["proposal_id"],
                "proposal_sha256": card["proposal_sha256"],
                "confirm_mode": "pointer",
            },
        )
        assert r_off_conf.status_code == 423 and seen == {}

        # Turn offline switch OFF -> confirm executes through real cli_bridge.run_cli + real Harmonia membrane.
        assert c.post("/api/system/offline-switch", json={"enabled": False}, headers=USER).status_code == 200
        r_ok = c.post(
            "/api/comp/agents/escalate/confirm",
            headers=USER,
            json={
                "proposal_id": card["proposal_id"],
                "proposal_sha256": card["proposal_sha256"],
                "confirm_mode": "pointer",
            },
        )
        assert r_ok.status_code == 200, r_ok.text
        body = r_ok.json()
        assert body["ok"] is True
        assert body["output_text"] == "Escalate OK"
        assert body["cost_usd"] == 0.0
        assert body["touched_files"] == ["app.py"]
        assert body["deleted_files"] == []
        assert "--model" in seen["argv"]
        assert Path(seen["kwargs"]["cwd"]).resolve() != ws.resolve()
        assert (ws / "app.py").read_text(encoding="utf-8") == "x = 2\n"


def test_mcp_propose_coding_escalation_confirms_against_real_coordinator(tmp_path: Path, monkeypatch):
    import subprocess
    from scaffold.gateway import cli_bridge
    from tools.troll_os_mcp_server import TrollCoordinatorClient, TrollOSMCPToolkit

    html = tmp_path / "HexGenieOS_mcp_esc.html"
    html.write_text("<title>mcp</title>", encoding="utf-8")
    ws = tmp_path / "mcp_ws"
    ws.mkdir()
    (ws / "app.py").write_text("x = 1\n", encoding="utf-8")
    app = create_app(
        tmp_path / "state_mcp_esc",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )

    monkeypatch.setattr(cli_bridge, "resolve_executable", lambda _p: ["fake-claude"])
    monkeypatch.setattr(
        cli_bridge.subprocess,
        "run",
        lambda argv, **kw: (
            (Path(kw["cwd"]) / "app.py").write_text("x = 9\n", encoding="utf-8"),
            subprocess.CompletedProcess(
                argv, 0, stdout=json.dumps({"type": "result", "result": "MCP OK", "usage": {"input_tokens": 2, "output_tokens": 2}}), stderr=""
            ),
        )[1],
    )

    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        class _ClientAdapter(TrollCoordinatorClient):
            def request(self, method: str, path: str, payload=None, *, timeout_s=None):
                resp = c.request(method, path, json=payload, headers=USER)
                try:
                    data = resp.json()
                except ValueError:
                    data = {"raw": resp.text}
                if 200 <= resp.status_code < 300:
                    return {"ok": True, "status_code": resp.status_code, "data": data}
                return {"ok": False, "status_code": resp.status_code, "error": data.get("detail") if isinstance(data, dict) else resp.text, "data": data}

        tk = TrollOSMCPToolkit(client=_ClientAdapter(ready_paths=[]), state_dir=tmp_path)
        prop = tk.troll_propose_coding_escalation("Set x to 9", str(ws), ["app.py"], provider="claude")
        assert prop["ok"] is True and prop["status"] == "pending_approval", prop
        card = prop["card"]
        r_conf = c.post(
            "/api/comp/agents/escalate/confirm",
            headers=USER,
            json={"proposal_id": card["proposal_id"], "proposal_sha256": card["proposal_sha256"], "confirm_mode": "pointer"},
        )
        assert r_conf.status_code == 200, r_conf.text
        assert r_conf.json()["ok"] is True
        assert (ws / "app.py").read_text(encoding="utf-8") == "x = 9\n"

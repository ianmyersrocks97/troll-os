"""Focus 5 Wave 2 Coordinator integration tests across Sandbox, Harmonia HV4-06/07/10,
Recursive Learning, Tutor, Adapter Factory (19 skills, 204/620 catalog, CAD), Storyboard & Channels.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scaffold import hive_root  # noqa: E402

if str(hive_root.HIVE_SRC) not in sys.path:
    sys.path.insert(0, str(hive_root.HIVE_SRC))

from hive import encrypted_sqlite as ES  # noqa: E402
from scaffold.coordinator.server import create_app  # noqa: E402
from scaffold.harmonia import schema  # noqa: E402


@pytest.fixture(autouse=True)
def fast_kdf(monkeypatch):
    monkeypatch.setattr(schema, "KDF_ITERATIONS", 1000)
    monkeypatch.setattr(ES.create_vault, "__kwdefaults__", {"iterations": 1000})


def _hdrs(token: str) -> dict[str, str]:
    return {"X-HG-Token": token, "Origin": "http://127.0.0.1:8765"}


def _client(tmp_path: Path) -> TestClient:
    app = create_app(tmp_path, token="u-tok", hive_token="h-tok", use_dbos=False)
    return TestClient(app)


def test_focus5_m3_hive_actor_blocked_and_malformed_json_rejected(tmp_path: Path):
    client = _client(tmp_path)
    hive_h = _hdrs("h-tok")
    user_h = _hdrs("u-tok")

    routes = [
        ("GET", "/api/story/timeline", None),
        ("POST", "/api/learning/optimize", {}),
        ("POST", "/api/learning/rollback", {}),
        ("POST", "/api/sandbox/check", {"target": "ok.txt"}),
        ("GET", "/api/skills/list", None),
        ("GET", "/api/factory/catalog", None),
        ("POST", "/api/tutor/lesson", {"topic": "linear"}),
        ("POST", "/api/factory/mesh", {"kind": "box"}),
        ("POST", "/api/harmonia/coach/check", {"lane": "fitness", "prompt": "squat"}),
        ("POST", "/api/harmonia/ambient", {"action": "dim"}),
        ("POST", "/api/harmonia/audit", {}),
        ("POST", "/api/harmonia/maintenance/tick", {}),
        ("POST", "/api/harmonia/laya/advise", {"tool_id": "t", "effect_kind": "read", "targets": [], "risk_tier": 0, "data_class": "P1", "preview_plain": "read"}),
    ]
    for method, path, payload in routes:
        if method == "GET":
            res = client.get(path, headers=hive_h)
        else:
            res = client.post(path, headers=hive_h, json=payload)
        assert res.status_code == 403, f"expected M3 403 for HIVE on {method} {path}, got {res.status_code}"

    for method, path, _payload in routes:
        if method == "POST":
            bad = client.post(path, headers={**user_h, "Content-Type": "application/json"}, content=b"{not-json")
            assert bad.status_code == 400, f"expected 400 for malformed JSON on {path}, got {bad.status_code}"


def test_focus5_story_timeline_and_skills_and_catalog(tmp_path: Path):
    client = _client(tmp_path)
    user_h = _hdrs("u-tok")

    # Seed a task + Harmonia provenance entry first
    t_res = client.post("/api/tasks", headers=user_h, json={"goal": "Verify story scene", "mode": "do"})
    assert t_res.status_code == 200

    story = client.get("/api/story/timeline", headers=user_h)
    assert story.status_code == 200
    s_data = story.json()
    assert s_data["ok"] is True
    assert s_data["end_marker"] == "End of timeline."
    assert s_data["scene_count"] >= 1
    assert any(sc.get("why_plain") for sc in s_data["scenes"])

    skills = client.get("/api/skills/list", headers=user_h)
    assert skills.status_code == 200
    sk_data = skills.json()
    assert sk_data["ok"] is True
    assert sk_data["count"] == 19
    assert len(sk_data["skills"]) == 19
    assert sk_data["end_marker"] == "End of skills."

    cat = client.get("/api/factory/catalog", headers=user_h)
    assert cat.status_code == 200
    c_data = cat.json()
    assert c_data["ok"] is True
    assert c_data["count"] >= 160
    assert c_data["total"] == 720
    assert c_data["gate_passed"] is True
    from scaffold.capabilities.operations import OPERATIONS, unavailable
    assert c_data["blocked_count"] == sum(bool(unavailable(op)) for op in OPERATIONS.values()) > 0
    assert c_data["operation_count"] == len(OPERATIONS)
    assert c_data["verification"] == "binding_only"
    from scaffold.gateway.creator import ENGINES
    from scaffold.coordinator.tool_requests import REQUESTS
    assert {engine["id"] for engine in c_data["creator_engines"]} == set(ENGINES)
    pages = [client.get(f"/api/factory/catalog?offset={n}&limit=200", headers=user_h).json()
             for n in (0, 200, 400, 600)]
    assert all(not page["creator_engines"] for page in pages[1:])
    rows = [row for page in pages for row in page["items"]]
    assert len({row["id"] for row in rows}) == len(rows) == len(OPERATIONS)
    for row in rows:
        if row["availability"] == "blocked" or row["id"] not in REQUESTS:
            assert "prompt" not in row and "attachments" not in row
        else:
            phrase, files = REQUESTS[row["id"]]
            assert row["prompt"] == phrase and row["attachments"] == list(files)
    assert len(c_data["items"]) > 0


def test_focus5_learning_optimize_and_rollback(tmp_path: Path):
    client = _client(tmp_path)
    user_h = _hdrs("u-tok")

    # Unseen corrections (no optimization before this call)
    corrs = [
        {"domain": "dates", "input": "01/15/2022", "expected": "2022-01-15"},
        {"domain": "dates", "input": "March 3, 2023", "expected": "2023-03-03"},
        {"domain": "dates", "input": "04/22/2024", "expected": "2024-04-22"},
        {"domain": "dates", "input": "June 9, 2025", "expected": "2025-06-09"},
        {"domain": "dates", "input": "08/14/2021", "expected": "2021-08-14"},
        {"domain": "dates", "input": "November 27, 2020", "expected": "2020-11-27"},
        {"domain": "dates", "input": "09/05/2026", "expected": "2026-09-05"},
        {"domain": "dates", "input": "February 1, 2019", "expected": "2019-02-01"},
        {"domain": "dates", "input": "12/30/2023", "expected": "2023-12-30"},
    ]
    opt = client.post("/api/learning/optimize", headers=user_h, json={"corrections": corrs, "n_trials": 35})
    assert opt.status_code == 200
    o_data = opt.json()
    assert o_data["ok"] is True
    assert o_data["domain"] == "dates"
    assert o_data["decisions"]["dates"]["status"] == "promoted"
    assert o_data["incumbent"] is not None
    assert o_data["chain_valid"] is True
    promoted_genome = o_data["incumbent"]["genome"]

    rb = client.post("/api/learning/rollback", headers=user_h, json={"domain": "dates"})
    assert rb.status_code == 200
    r_data = rb.json()
    assert r_data["ok"] is True
    assert r_data["rolled_back"] is True
    assert r_data["incumbent"]["genome"] != promoted_genome   # really the version before
    assert r_data["chain_valid"] is True and "Undone" in r_data["message"]
    again = client.post("/api/learning/rollback", headers=user_h, json={}).json()
    assert again["rolled_back"] is False and "nothing to undo" in again["message"]


def test_focus5_sandbox_check_and_tutor_and_factory_mesh(tmp_path: Path):
    client = _client(tmp_path)
    user_h = _hdrs("u-tok")

    safe_sb = client.post("/api/sandbox/check", headers=user_h, json={"target": "ok.txt", "effect_kind": "read", "data_class": "P1"})
    assert safe_sb.status_code == 200
    assert safe_sb.json()["allowed"] is True
    assert safe_sb.json()["confined"] is True
    assert safe_sb.json()["toolhive"]["ok"] is True
    assert "installed" in safe_sb.json()["srt_win"]

    trav_sb = client.post("/api/sandbox/check", headers=user_h, json={"target": "../../etc/passwd", "effect_kind": "read", "data_class": "P1"})
    assert trav_sb.status_code == 200
    assert trav_sb.json()["allowed"] is False
    assert trav_sb.json()["confined"] is False
    assert trav_sb.json()["cedar"]["explicit_forbid"] is True

    p0_out = client.post("/api/sandbox/check", headers=user_h, json={"target": "", "effect_kind": "outbound", "data_class": "P0"})
    assert p0_out.status_code == 200
    assert p0_out.json()["allowed"] is False

    for bad_rt in (4, -1, True):
        rt_res = client.post("/api/sandbox/check", headers=user_h, json={"target": "ok.txt", "risk_tier": bad_rt})
        assert rt_res.status_code == 400, f"expected 400 for risk_tier={bad_rt!r}, got {rt_res.status_code}"

    tutor = client.post("/api/tutor/lesson", headers=user_h, json={"topic": "quadratic"})
    assert tutor.status_code == 200
    t_data = tutor.json()
    assert t_data["ok"] is True
    assert t_data["kind"] == "quadratic"
    assert len(t_data["walkthrough"]["steps"]) >= 2
    assert "unprompted_count" not in json.dumps(t_data).lower()
    assert "streak" not in json.dumps(t_data).lower()
    assert "xp" not in json.dumps(t_data).lower()

    box_res = client.post("/api/factory/mesh", headers=user_h, json={"kind": "box", "format": "stl"})
    assert box_res.status_code == 200
    assert box_res.json()["mesh"]["is_watertight"] is True
    exp_box = Path(box_res.json()["export"]["export_path"]).resolve()
    assert exp_box.is_file()
    assert exp_box.is_relative_to((tmp_path / "factory_workspace").resolve())

    cyl_res = client.post("/api/factory/mesh", headers=user_h, json={"kind": "cylinder", "format": "glb"})
    assert cyl_res.status_code == 200
    assert cyl_res.json()["mesh"]["is_watertight"] is True
    assert Path(cyl_res.json()["export"]["export_path"]).is_file()

    bad_mesh = client.post("/api/factory/mesh", headers=user_h, json={"kind": "spaceship", "format": "stl"})
    assert bad_mesh.status_code == 400

    unbounded_mesh = client.post(
        "/api/factory/mesh",
        headers=user_h,
        json={"kind": "sphere", "params": {"subdivisions": 99}},
    )
    assert unbounded_mesh.status_code == 400


def test_focus5_coach_ambient_audit_maintenance_and_laya(tmp_path: Path):
    client = _client(tmp_path)
    user_h = _hdrs("u-tok")

    ok_coach = client.post("/api/harmonia/coach/check", headers=user_h, json={"lane": "fitness", "prompt": "warm up before squat reps"})
    assert ok_coach.status_code == 200
    assert ok_coach.json()["allowed"] is True

    bad_coach = client.post("/api/harmonia/coach/check", headers=user_h, json={"lane": "finance", "prompt": "buy penny stocks now", "risk_tier": 3})
    assert bad_coach.status_code == 200
    assert bad_coach.json()["allowed"] is False

    # Regression: /api/story/timeline must succeed after provenance_log rows exist
    story_after = client.get("/api/story/timeline", headers=user_h)
    assert story_after.status_code == 200
    sa_data = story_after.json()
    assert sa_data["ok"] is True
    assert sa_data["end_marker"] == "End of timeline."
    assert sa_data["scene_count"] >= 1
    assert any(sc.get("source_kind") == "harmonia_provenance" for sc in sa_data["scenes"])

    dim = client.post("/api/harmonia/ambient", headers=user_h, json={"action": "dim"})
    assert dim.status_code == 200
    d_data = dim.json()
    assert d_data["apply_os"] is False
    assert d_data["state"]["brightness_pct"] == 45
    assert d_data["state"]["night_light_k"] == 2700

    undo = client.post("/api/harmonia/ambient", headers=user_h, json={"action": "undo"})
    assert undo.status_code == 200
    u_data = undo.json()
    assert u_data["state"]["brightness_pct"] == 100
    assert u_data["state"]["night_light_k"] == 6500

    audit = client.post("/api/harmonia/audit", headers=user_h, json={})
    assert audit.status_code == 200
    a_data = audit.json()
    assert a_data["ok"] is True
    assert a_data["passed"] == 14
    assert a_data["total"] == 14
    assert a_data["handsfree_level"] == "H3"

    tick = client.post("/api/harmonia/maintenance/tick", headers=user_h, json={"advance_ticks": 2})
    assert tick.status_code == 200
    assert tick.json()["ok"] is True
    assert any(ev["job"] == "wal_checkpoint" for ev in tick.json()["events"])

    # Unreachable Laya loopback port fails closed to ESCALATE
    laya = client.post(
        "/api/harmonia/laya/advise",
        headers=user_h,
        json={
            "base": "http://127.0.0.1:59999",
            "proposal": {
                "tool_id": "docs.ingest",
                "effect_kind": "read",
                "targets": [str(tmp_path / "doc.md")],
                "risk_tier": 0,
                "data_class": "P1",
                "preview_plain": "Read local doc",
            },
        },
    )
    assert laya.status_code == 200
    assert laya.json()["decision"]["verdict"] == "ESCALATE"

    bad_laya = client.post(
        "/api/harmonia/laya/advise",
        headers=user_h,
        json={
            "base": "https://evil.example:8791",
            "proposal": {
                "tool_id": "docs.ingest",
                "effect_kind": "read",
                "targets": [],
                "risk_tier": 0,
                "data_class": "P1",
                "preview_plain": "Read local doc",
            },
        },
    )
    assert bad_laya.status_code == 400


@pytest.mark.parametrize("reset,resume", [
    ("stop", "system/clear-stop"),
    ("profiles/guest/enter", "profiles/guest/exit"),
])
@pytest.mark.parametrize("path,body,feature", [
    ("tutor/lesson", {}, "scaffold.learning.tutor_engine"),
    ("learning/optimize", {}, "scaffold.learning.recursive_loop"),
    ("learning/rollback", {}, "scaffold.learning.recursive_loop"),
    ("audio/edl", {"action": "render"}, "scipy.signal"),
])
def test_late_feature_import_cannot_resume_after_reset(tmp_path, monkeypatch, reset, resume, path, body, feature):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace
    from scaffold.coordinator import server

    started, allow_finish = threading.Event(), threading.Event()

    def delayed(name):
        assert name == feature
        started.set()
        assert allow_finish.wait(30)
        # No attributes. The handler must discard the result without using it.
        return object()

    with _client(tmp_path) as client, ThreadPoolExecutor(1) as pool:
        monkeypatch.setattr(server, "importlib", SimpleNamespace(import_module=delayed))
        user = _hdrs("u-tok")
        assert client.post("/api/" + path, json=body, headers=_hdrs("h-tok")).status_code == 403
        assert not started.is_set()
        first = pool.submit(client.post, "/api/" + path, json=body, headers=user)
        try:
            assert started.wait(15)
            assert client.post("/api/" + reset, json={}, headers=user).status_code == 200
            assert client.post("/api/" + resume, json={}, headers=user).status_code == 200
        finally:
            allow_finish.set()
        reply = first.result(timeout=10)
        assert reply.status_code == 409
        assert reply.json() == {"detail": "Session changed during feature setup"}

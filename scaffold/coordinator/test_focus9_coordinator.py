"""Focus 9 Coordinator integration, lazy-import, and Debian 13 degraded-runtime verification."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
USER_TOKEN = "test-user-token-focus9"
HIVE_TOKEN = "test-hive-token-focus9"
USER_HDR = {"X-HG-Token": USER_TOKEN}
HIVE_HDR = {"X-HG-Token": HIVE_TOKEN}


def _make_client(tmp_path: Path) -> TestClient:
    from scaffold.coordinator.server import create_app

    app = create_app(
        tmp_path / "coord_state",
        token=USER_TOKEN,
        hive_token=HIVE_TOKEN,
        use_dbos=False,
    )
    return TestClient(app)


def test_import_server_pulls_no_focus9_lazy_modules():
    from scaffold import hive_root

    code = (
        "import sys; import scaffold.coordinator.server; "
        "bad = [m for m in sys.modules if m.startswith(("
        "'scaffold.v4_', 'scaffold.stage6', 'scaffold.learning.router_dataset', "
        "'scaffold.learning.learned_router', 'scaffold.gateway.model_fit_trial', "
        "'v4_', 'stage6'"
        "))]; "
        "print(bad); raise SystemExit(1 if bad else 0)"
    )
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO_ROOT), str(hive_root.HIVE_SRC)]))
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=120)
    assert proc.returncode == 0, f"Unexpected eager imports: stdout={proc.stdout} stderr={proc.stderr}"


def test_model_seats_open_without_starting_optional_engines(tmp_path):
    """Exercise the packaged app on an empty profile with no optional feature open."""
    from scaffold import hive_root

    code = """
import sys
from pathlib import Path
from fastapi.testclient import TestClient
from scaffold.coordinator.server import create_app

app = create_app(Path(sys.argv[1]), token='cold-user', hive_token='cold-worker', use_dbos=False)
with TestClient(app) as client:
    reply = client.get('/api/v4/models/seats', headers={'X-HG-Token': 'cold-user'})
    if reply.status_code != 200 or len(reply.json()['seats']) != 6:
        raise SystemExit('seat projection unavailable')
    heavy = ('sympy', 'scipy.signal', 'optuna', 'mcp.server.mcpserver')
    bad = [name for name in heavy if name in sys.modules]
    if bad:
        raise SystemExit('Unexpected eager imports: ' + ', '.join(bad))
"""
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO_ROOT), str(hive_root.HIVE_SRC)]))
    proc = subprocess.run([sys.executable, "-B", "-c", code, str(tmp_path / "cold")],
                          cwd=REPO_ROOT, capture_output=True, text=True, env=env, timeout=120)
    assert proc.returncode == 0, (proc.stdout, proc.stderr)


def test_focus9_modules_import_without_optional_wheels():
    from scaffold import hive_root

    code = "\n".join([
        "import sys",
        "for mod in ('sklearn', 'numpy', 'httpx', 'tenacity', 'psutil'):",
        "    sys.modules[mod] = None",
        "import scaffold.v4_governance.release_archive",
        "import scaffold.v4_governance.retention",
        "import scaffold.v4_governance.safe_mode",
        "import scaffold.v4_governance.provenance_invalidation",
        "import scaffold.learning.router_dataset",
        "import scaffold.learning.learned_router",
        "import scaffold.gateway.model_fit_trial",
        "import scaffold.v4_forge.skill_interop",
        "import scaffold.v4_forge.ruflo_adapter",
        "import scaffold.v4_runtime.composition_runner",
        "print('OK')",
    ])
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO_ROOT), str(hive_root.HIVE_SRC)]))
    proc = subprocess.run([sys.executable, "-c", code], cwd=str(REPO_ROOT), capture_output=True, text=True, env=env, timeout=120)
    assert proc.returncode == 0, f"Degraded import failed: stdout={proc.stdout} stderr={proc.stderr}"


def test_focus9_stage6_taskrecord_and_guest_isolation(tmp_path: Path):
    client = _make_client(tmp_path)

    r_prof = client.post("/api/profiles", json={"name": "Alice"}, headers=USER_HDR)
    assert r_prof.status_code == 200
    r_meals = client.post("/api/planning/meals", json={"household_size": 2}, headers=USER_HDR)
    assert r_meals.status_code == 200
    tasks_before = client.get("/api/tasks", headers=USER_HDR).json()["tasks"]
    stage6_before = [t for t in tasks_before if t.get("kind") == "stage6"]
    assert len(stage6_before) >= 2

    # Guest mode must NOT write any persistent TaskRecord.
    assert client.post("/api/profiles/guest/enter", json={}, headers=USER_HDR).status_code == 200
    r_cov = client.post(
        "/api/covers/import",
        json={
            "id": "guest-calm",
            "name": "Guest Calm",
            "version": "1.0.0",
            "palette": {"bg": "#111111", "surface": "#222222", "text": "#eeeeee", "accent": "#44aa88", "muted": "#888888"},
            "typography": {"family": "system-ui", "scale": 1.0},
            "orb_skin": "jelly",
            "motion_scale": 0.5,
            "layout_density": "comfortable",
            "attribution": {"author": "owner", "license": "MIT", "remixed_from": []},
        },
        headers=USER_HDR,
    )
    assert r_cov.status_code == 200, r_cov.text
    tasks_after_guest = client.get("/api/tasks", headers=USER_HDR).json()["tasks"]
    stage6_after_guest = [t for t in tasks_after_guest if t.get("kind") == "stage6"]
    assert len(stage6_after_guest) == len(stage6_before)

    assert client.post("/api/profiles/guest/exit", json={}, headers=USER_HDR).status_code == 200


def test_focus9_memory_forget_invalidates_derived_and_safemode_lifecycle(tmp_path: Path):
    client = _make_client(tmp_path)

    # Register derivation then forget source memory -> derived item marked stale.
    assert client.post(
        "/api/v4/provenance/register",
        json={"source_key": "proj_note_1", "project_id": "p1", "derived_id": "brief_1", "derived_kind": "brief"},
        headers=HIVE_HDR,
    ).status_code == 403
    r_reg = client.post(
        "/api/v4/provenance/register",
        json={"source_key": "proj_note_1", "project_id": "p1", "derived_id": "brief_1", "derived_kind": "brief"},
        headers=USER_HDR,
    )
    assert r_reg.status_code == 200
    r_rem = client.post(
        "/api/memory/remember",
        json={"key": "proj_note_1", "value": "sensitive plan detail", "project_id": "p1", "data_class": "P0"},
        headers=USER_HDR,
    )
    assert r_rem.status_code == 200
    r_forget = client.post(
        "/api/memory/forget",
        json={"key": "proj_note_1", "project_id": "p1", "reason": "user_forget"},
        headers=USER_HDR,
    )
    assert r_forget.status_code == 200
    inv = r_forget.json()["invalidated_derived"]
    assert inv["invalidated_count"] == 1
    assert "brief_1" in inv["derived_ids"]
    assert client.get("/api/v4/provenance/stale", headers=HIVE_HDR).status_code == 403
    stale = client.get("/api/v4/provenance/stale", headers=USER_HDR).json()["stale"]
    assert any(s["derived_id"] == "brief_1" for s in stale)

    # Safe mode drain on /api/stop and clear on /api/system/clear-stop (M3 guarded).
    assert client.post("/api/stop", json={}, headers=HIVE_HDR).status_code == 403
    r_stop = client.post("/api/stop", json={}, headers=USER_HDR)
    assert r_stop.status_code == 200
    assert r_stop.json()["safe_mode"]["active"] is True
    assert r_stop.json()["safe_mode"]["night_jobs_paused"] is True
    assert client.get("/api/v4/safe-mode", headers=USER_HDR).json()["active"] is True

    assert client.post("/api/system/clear-stop", json={}, headers=HIVE_HDR).status_code == 403
    assert client.post("/api/system/clear-stop", json={"grant_envelope": "bad"}, headers=USER_HDR).status_code == 400
    assert client.post("/api/system/clear-stop", json={"grant_envelope": {"payload": {}}}, headers=USER_HDR).status_code == 403
    assert client.get("/api/v4/safe-mode", headers=USER_HDR).json()["active"] is True
    r_clear = client.post("/api/system/clear-stop", json={}, headers=USER_HDR)
    assert r_clear.status_code == 200
    assert r_clear.json()["safe_mode"]["active"] is False


def test_focus9_router_override_evaluate_and_d10_refusal(tmp_path: Path):
    client = _make_client(tmp_path)

    # M3 checks
    assert client.post("/api/v4/router/override", json={"key": "alpha", "mode": "decline"}, headers=HIVE_HDR).status_code == 403
    assert client.post("/api/v4/router/override/undo", json={}, headers=HIVE_HDR).status_code == 403
    assert client.post("/api/v4/router/evaluate", json={"allow_calibration_fixture": True}, headers=HIVE_HDR).status_code == 403

    r_ov = client.post("/api/v4/router/override", json={"key": "alpha query", "mode": "decline"}, headers=USER_HDR)
    assert r_ov.status_code == 200
    assert r_ov.json()["user_overrides"].get("alpha query") == "decline"

    r_route = client.post("/api/v4/route", json={"text": "alpha query", "confidence": 0.99}, headers=USER_HDR)
    assert r_route.status_code == 200
    assert r_route.json()["mode"] == "declined"
    assert r_route.json().get("override_applied") is True

    assert client.get("/api/v4/route/why", headers=HIVE_HDR).status_code == 403
    assert client.get("/api/v4/route/why", headers=USER_HDR).status_code == 200
    assert client.get("/api/v4/router/shadow", headers=HIVE_HDR).status_code == 403
    r_shadow = client.get("/api/v4/router/shadow", headers=USER_HDR)
    assert r_shadow.status_code == 200
    assert "user_overrides" in r_shadow.json()

    r_undo = client.post("/api/v4/router/override/undo", json={}, headers=USER_HDR)
    assert r_undo.status_code == 200
    assert "alpha query" not in r_undo.json()["user_overrides"]

    # Without allow_calibration_fixture, synthetic calibration fixture is refused.
    r_eval_strict = client.post("/api/v4/router/evaluate", json={"allow_calibration_fixture": False}, headers=USER_HDR)
    assert r_eval_strict.status_code == 400

    # With allow_calibration_fixture but NO user-signed grant, D10 gate refuses promotion.
    r_eval_nogrant = client.post(
        "/api/v4/router/evaluate",
        json={"allow_calibration_fixture": True, "force_pure_python": True},
        headers=USER_HDR,
    )
    assert r_eval_nogrant.status_code == 200
    assert r_eval_nogrant.json()["gate"]["approved"] is False
    assert r_eval_nogrant.json()["provenance"] == "synthetic_calibration_fixture"
    assert r_eval_nogrant.json()["train_count"] < 120
    assert r_eval_nogrant.json()["eval_count"] > 0
    assert 0.0 <= r_eval_nogrant.json()["baseline_accuracy"] <= 1.0
    assert 0.0 <= r_eval_nogrant.json()["baseline_wrong_apply_rate"] <= 1.0


def test_focus9_retention_skills_composition_ruflo_and_seats(tmp_path: Path, monkeypatch):
    client = _make_client(tmp_path)

    import sqlite3
    import time

    # Protected asset refused 403; M3 enforced (including GET retention list and hold_days >= 30).
    assert client.get("/api/v4/retention", headers=HIVE_HDR).status_code == 403
    assert client.post("/api/v4/retention/hold", json={"item_id": "x", "reason": "r"}, headers=HIVE_HDR).status_code == 403
    assert client.post("/api/v4/retention/hold", json={"item_id": "apps/alarm/clock.py", "reason": "nope"}, headers=USER_HDR).status_code == 403
    assert client.post("/api/v4/retention/hold", json={"item_id": r"D:\apps\alarm\clock.py", "reason": "nope"}, headers=USER_HDR).status_code == 403
    assert client.post("/api/v4/retention/hold", json={"item_id": "MOM-Postiz", "reason": "nope"}, headers=USER_HDR).status_code == 403
    assert client.post("/api/v4/retention/hold", json={"item_id": "note-short", "reason": "r", "hold_days": 1}, headers=USER_HDR).status_code == 400

    t_before = time.time()
    r_hold = client.post(
        "/api/v4/retention/hold",
        json={"item_id": "note-f9-1", "kind": "note", "payload_ref": "note-f9-1", "reason": "old", "hold_days": 30, "now_utc": 1000.0},
        headers=USER_HDR,
    )
    assert r_hold.status_code == 200
    held_item = r_hold.json()["item"]
    assert held_item["state"] == "P07_HOLDING"
    # Caller now_utc must be ignored: server wall clock enforces real 30-day hold.
    assert held_item["hold_until_utc"] >= t_before + 29 * 86400

    # Cannot skip straight from P07_HOLDING to oblivion.
    assert client.post(
        "/api/v4/retention/oblivion",
        json={"item_id": "note-f9-1", "confirm_phrase": "CONFIRM OBLIVION"},
        headers=USER_HDR,
    ).status_code in (400, 403)

    # Advance ignores caller now_utc so HTTP callers cannot collapse the 30-day wait.
    r_adv = client.post("/api/v4/retention/advance", json={"now_utc": t_before + 31 * 86400}, headers=USER_HDR)
    assert r_adv.status_code == 200
    assert r_adv.json()["erased_count"] == 0
    assert r_adv.json()["moved_count"] == 0

    # Simulate elapsed 30-day hold directly in SQLite to exercise the HTTP oblivion gate.
    db_path = tmp_path / "coord_state" / "v4_retention.sqlite"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("UPDATE retention_items SET state='P08_OBLIVION_QUEUE' WHERE item_id='note-f9-1'")
        conn.commit()
    finally:
        conn.close()
    items = client.get("/api/v4/retention?state=P08_OBLIVION_QUEUE", headers=USER_HDR).json()["items"]
    assert any(i["item_id"] == "note-f9-1" for i in items)

    # Wrong phrase refused; exact CONFIRM OBLIVION accepted.
    assert client.post(
        "/api/v4/retention/oblivion",
        json={"item_id": "note-f9-1", "confirm_phrase": "yes"},
        headers=USER_HDR,
    ).status_code in (400, 403)
    r_ob = client.post(
        "/api/v4/retention/oblivion",
        json={"item_id": "note-f9-1", "confirm_phrase": "CONFIRM OBLIVION"},
        headers=USER_HDR,
    )
    assert r_ob.status_code == 200
    assert r_ob.json()["item"]["state"] == "CONFIRMED_ERASED"

    # Hold + Restore flow.
    assert client.post("/api/v4/retention/hold", json={"item_id": "note-f9-2", "reason": "temp"}, headers=USER_HDR).status_code == 200
    r_rest = client.post("/api/v4/retention/restore", json={"item_id": "note-f9-2"}, headers=USER_HDR)
    assert r_rest.status_code == 200
    assert r_rest.json()["item"]["state"] == "RESTORED"

    # Skill crystallize + AgentShield scan (M3 enforced).
    assert client.post("/api/v4/skills/crystallize", json={"skill_id": "s1", "name": "S1"}, headers=HIVE_HDR).status_code == 403
    assert client.post("/api/v4/skills/scan", json={"skill_dir": "v4_skills"}, headers=HIVE_HDR).status_code == 403
    r_crys = client.post(
        "/api/v4/skills/crystallize",
        json={
            "skill_id": "demo-resize",
            "name": "Demo Resize",
            "version": "1.0.0",
            "description": "Resize an image safely.",
            "how_it_works_steps": ["Read working copy", "Resize locally"],
            "capability_spec": {"risk_tier": 1, "handsfree_level": "H3"},
        },
        headers=USER_HDR,
    )
    assert r_crys.status_code == 200
    skill_dir = r_crys.json()["skill_dir"]
    r_scan = client.post("/api/v4/skills/scan", json={"skill_dir": skill_dir}, headers=USER_HDR)
    assert r_scan.status_code == 200
    assert r_scan.json()["report"]["passed"] is True

    # Scan outside state_root refused 403.
    assert client.post("/api/v4/skills/scan", json={"skill_dir": str(REPO_ROOT)}, headers=USER_HDR).status_code == 403

    # Composition runner: M3 enforced; locked authority rejects model member; det_verify checks actual==expected.
    assert client.post(
        "/api/v4/composition/run",
        json={"position": "research", "topology": "SOLO", "members": [{"id": "a", "kind": "rules", "executor": "det_echo"}]},
        headers=HIVE_HDR,
    ).status_code == 403
    r_lock = client.post(
        "/api/v4/composition/run",
        json={
            "position": "firewall",
            "topology": "SOLO",
            "members": [{"id": "m1", "kind": "model", "executor": "det_hyp"}],
        },
        headers=USER_HDR,
    )
    assert r_lock.status_code == 403, r_lock.text
    r_depth = client.post(
        "/api/v4/composition/run",
        json={
            "position": "research",
            "topology": "NESTED",
            "members": [
                {
                    "id": "n1",
                    "spec": {
                        "position": "sub1",
                        "topology": "NESTED",
                        "members": [
                            {
                                "id": "n2",
                                "spec": {
                                    "position": "sub2",
                                    "topology": "NESTED",
                                    "members": [
                                        {
                                            "id": "n3",
                                            "spec": {
                                                "position": "sub3",
                                                "topology": "SOLO",
                                                "members": [{"id": "m", "kind": "rules", "executor": "det_echo"}],
                                            },
                                        }
                                    ],
                                },
                            }
                        ],
                    },
                }
            ],
        },
        headers=USER_HDR,
    )
    assert r_depth.status_code == 400, r_depth.text
    r_ok = client.post(
        "/api/v4/composition/run",
        json={
            "position": "research",
            "topology": "PANEL",
            "members": [
                {"id": "a", "kind": "rules", "executor": "det_verify"},
                {"id": "b", "kind": "rules", "executor": "det_dream"},
            ],
        },
        headers=USER_HDR,
    )
    assert r_ok.status_code == 200, r_ok.text
    assert "DRM" in r_ok.json()["markers"]

    r_ver_fail = client.post(
        "/api/v4/composition/run",
        json={
            "position": "firewall",
            "topology": "RULES",
            "input": {"actual": 1, "expected": 2},
            "members": [{"id": "v", "kind": "rules", "executor": "det_verify"}],
        },
        headers=USER_HDR,
    )
    assert r_ver_fail.status_code == 200, r_ver_fail.text
    assert r_ver_fail.json()["members"][0]["verified"] is False
    assert r_ver_fail.json()["members"][0]["marker"] == "OBS"

    r_ver_ok = client.post(
        "/api/v4/composition/run",
        json={
            "position": "firewall",
            "topology": "RULES",
            "input": {"actual": 5, "expected": 5},
            "members": [{"id": "v", "kind": "rules", "executor": "det_verify"}],
        },
        headers=USER_HDR,
    )
    assert r_ver_ok.status_code == 200, r_ver_ok.text
    assert r_ver_ok.json()["members"][0]["verified"] is True
    assert r_ver_ok.json()["members"][0]["marker"] == "VER"

    # Ruflo check: M3 enforced; body allowed_tools & firewall_verdict ignored; apps.yaml allowlist used.
    from scaffold.v4_forge import ruflo_adapter
    monkeypatch.setattr(ruflo_adapter, "DEFAULT_INSTALL_DIR", tmp_path / "no_ruflo")
    assert client.post("/api/v4/ruflo/check", json={"tool": "status"}, headers=HIVE_HDR).status_code == 403
    assert client.post("/api/v4/ruflo/check", json={"tool": "any_tool", "allowed_tools": ["any_tool"]}, headers=USER_HDR).status_code == 403
    assert client.post("/api/v4/ruflo/check", json={"tool": "status", "memory_db_path": "D:/.swarm/memory.db"}, headers=USER_HDR).status_code == 403
    assert client.post("/api/v4/ruflo/check", json={"app_id": "no-such-app", "tool": "status"}, headers=USER_HDR).status_code == 400
    assert client.post("/api/v4/ruflo/check", json={"tool": "status", "memory_db_path": 123}, headers=USER_HDR).status_code == 400
    r_rf_app = client.post("/api/v4/ruflo/check", json={"app_id": "research", "tool": "file_list"}, headers=USER_HDR)
    assert r_rf_app.status_code == 200, r_rf_app.text
    assert r_rf_app.json()["ruflo"]["binary_present"] is False
    r_rf = client.post("/api/v4/ruflo/check", json={"tool": "status", "firewall_verdict": "BLOCK"}, headers=USER_HDR)
    assert r_rf.status_code == 200, r_rf.text
    assert r_rf.json()["ruflo"]["binary_present"] is False
    assert r_rf.json()["firewall_verdict"] == "ALLOW"
    assert r_rf.json()["effective_verdict"] == "ALLOW"

    # Model seats endpoint returns honest table & watermark.
    r_seats = client.get("/api/v4/models/seats", headers=USER_HDR)
    assert r_seats.status_code == 200
    seats = r_seats.json()["seats"]
    assert "evicted_on_demand" in seats
    assert seats["long_context_video"]["license_gate_status"] == "blocked_pending_artifact_review"
    assert r_seats.json()["watermark_mib"] == 2048

def test_model_panel_uses_current_license_rules_and_omits_local_paths(tmp_path, monkeypatch):
    from scaffold.v4_governance import vram_broker as broker

    secret = "not-a-public-model-path"
    timing = {"status": "MEASURED", "completion_tokens": 16, "tok_per_s": 49.09, "ttft_ms": 203.3,
              "elapsed_ms": 325.9, "max_tokens": 16, "path": secret}
    trial = {
        "baseline": [
            {k: secret for k in ("row_id", "workload", "status", "obs_dropped", "free_mib", "used_mib", "total_mib")},
            {"row_id": "idle/obs_off", "gpu_consumers": [secret], "note": secret, "status": "MEASURED",
             "workload": secret, "free_mib": 10, "used_mib": secret, "total_mib": 20},
            {"row_id": "shell/obs_off", "status": "MEASURED", "free_mib": 3000, "used_mib": 12200, "total_mib": 16303},
        ],
        "seats": {
            "daily_coexistence": {"endpoint": secret, "weight_paths": [secret], "model": secret,
                                  "measurements": {"short_probe": timing, "32k": {"status": "NOT_RUN", "reason": secret}}},
            "long_context_video": {"license_gate_status": "cleared", "target_dir": secret,
                                   "measurements": {"short_probe": timing},
                                   "status": "MEASURED", "drafter_license_cleared": True},
            "unrecognized": {"status": secret},
        },
    }
    monkeypatch.setattr(broker, "load_fit_table", lambda: trial)
    monkeypatch.setattr(broker, "sample_device_vram", lambda: None)
    with _make_client(tmp_path) as client:
        for unauthorized in ({}, {"X-HG-Token": "not-an-accepted-token"}):
            assert client.get("/api/v4/models/seats", headers=unauthorized).status_code == 401
        for hdr in (USER_HDR, HIVE_HDR):
            response = client.get("/api/v4/models/seats", headers=hdr)
            assert response.status_code == 200 and secret not in response.text
            body = response.json()
            assert body["vram"] is None and body["schema"] == "model_fit_table/1"
            baseline = {s["row_id"]: s for s in body["baseline"]}
            assert len(baseline) == 6 and baseline["idle/obs_off"]["status"] == "NOT_RUN"
            assert baseline["shell/obs_off"]["used_mib"] == 12200
            assert len(body["seats"]) == 6 and "unrecognized" not in body["seats"]
            qwen = body["seats"]["long_context_video"]
            assert qwen["license_gate_status"] == "blocked_pending_artifact_review"
            assert qwen["drafter_license_cleared"] is False and qwen["status"] == "NOT_RUN"
            daily = body["seats"]["daily_coexistence"]
            assert daily["status"] == "MEASURED" and daily["measurements"]["short_probe"]["tok_per_s"] == 49.09
            assert daily["measurements"]["32k"] == {"status": "NOT_RUN"}
        for field, value in (("completion_tokens", True), ("completion_tokens", 17), ("ttft_ms", -1),
                             ("ttft_ms", float("inf")), ("tok_per_s", 0), ("tok_per_s", secret),
                             ("elapsed_ms", None), ("elapsed_ms", 0), ("ttft_ms", 350),
                             ("tok_per_s", 150), ("max_tokens", True), ("max_tokens", 20)):
            with monkeypatch.context() as patch:
                patch.setitem(timing, field, value)
                got = client.get("/api/v4/models/seats", headers=USER_HDR).json()
                assert got["seats"]["daily_coexistence"]["status"] == "NOT_RUN"
        assert body["measurement_source"] == "saved_trial"
        full = dict(timing, context_tokens=32768, prompt_tokens=32752, max_tokens=16,
                    elapsed_ms=2000, tok_per_s=8)
        samples = trial["seats"]["daily_coexistence"]["measurements"]
        samples["32k"] = full
        samples["128k"] = full
        def read_samples():
            resp = client.get("/api/v4/models/seats", headers=USER_HDR)
            assert resp.status_code == 200 and secret not in resp.text
            return resp.json()["seats"]["daily_coexistence"]["measurements"]

        rows = read_samples()
        assert rows["32k"] == {k: v for k, v in full.items() if k != "path"}
        assert rows["128k"] == {"status": "NOT_RUN"}
        for field, wrong in (("context_tokens", 32768.0), ("prompt_tokens", 100), ("max_tokens", True),
                             ("ttft_ms", 2001), ("completion_tokens", 17), ("tok_per_s", 8000),
                             ("elapsed_ms", None), ("elapsed_ms", 300001), ("completion_tokens", False)):
            with monkeypatch.context() as patch:
                patch.setitem(full, field, wrong)
                assert read_samples()["32k"] == {"status": "NOT_RUN"}

        def unavailable():
            raise OSError(secret)

        for fail in (lambda: [secret], lambda: {"seats": {}, "baseline": None}, unavailable):
            monkeypatch.setattr(broker, "load_fit_table", fail)
            response = client.get("/api/v4/models/seats", headers=USER_HDR)
            assert response.status_code == 503 and secret not in response.text
            assert response.json() == {"detail": "Model results are unavailable."}

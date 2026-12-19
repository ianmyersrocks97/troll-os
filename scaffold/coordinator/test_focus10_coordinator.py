"""Focus 10 Coordinator integration, lazy-import, M3, guest-mode, and Debian 13 degraded-runtime tests."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
USER_TOKEN = "test-user-token-focus10"
HIVE_TOKEN = "test-hive-token-focus10"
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


def test_import_server_pulls_no_focus10_lazy_modules():
    from scaffold import hive_root

    code = (
        "import sys; import scaffold.coordinator.server; "
        "bad = [m for m in sys.modules if m.startswith(("
        "'scaffold.v4_governance.pantheon_projection', "
        "'scaffold.v4_governance.verifier_calibration', "
        "'scaffold.v4_governance.needs_you_and_sensors', "
        "'scaffold.stage6.onboarding', "
        "'scaffold.learning.trial_comparator', "
        "'scaffold.v4_', 'scaffold.stage6', 'v4_', 'stage6'"
        "))]; "
        "print(bad); raise SystemExit(1 if bad else 0)"
    )
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO_ROOT), str(hive_root.HIVE_SRC)]))
    proc = subprocess.run([sys.executable, "-c", code], cwd=str(REPO_ROOT), capture_output=True, text=True, env=env, timeout=120)
    assert proc.returncode == 0, f"Unexpected eager imports: stdout={proc.stdout} stderr={proc.stderr}"


def test_focus10_modules_import_without_optional_wheels():
    from scaffold import hive_root

    code = "\n".join([
        "import sys",
        "class _Block:",
        "    def __init__(self, names): self.names = set(names)",
        "    def find_spec(self, fullname, path, target=None):",
        "        root = fullname.split('.')[0]",
        "        if root in self.names: raise ImportError(f'blocked {fullname}')",
        "        return None",
        "sys.meta_path.insert(0, _Block(('sklearn', 'numpy', 'httpx', 'tenacity', 'psutil', 'optuna')))",
        "import scaffold.v4_governance.pantheon_projection",
        "import scaffold.v4_governance.verifier_calibration",
        "import scaffold.v4_governance.needs_you_and_sensors",
        "import scaffold.stage6.onboarding",
        "import scaffold.learning.trial_comparator",
        "import scaffold.learning as _learning",
        "assert callable(_learning.compare_against_null_arm)",
        "print('OK')",
    ])
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO_ROOT), str(hive_root.HIVE_SRC)]))
    proc = subprocess.run([sys.executable, "-c", code], cwd=str(REPO_ROOT), capture_output=True, text=True, env=env, timeout=120)
    assert proc.returncode == 0, f"Degraded import failed: stdout={proc.stdout} stderr={proc.stderr}"


def test_projection_route_validates_and_sanitizes(tmp_path: Path):
    client = _make_client(tmp_path)
    resp = client.get("/api/v4/projection", headers=USER_HDR)
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["validation"]["ok"] is True
    proj = body["projection"]
    assert proj["schema"] == "hive-public-projection-v1"
    reg = proj["registry"]
    assert len(reg["positions"]) == 21
    assert len(reg["places"]) == 14
    assert len(reg["domains"]) == 9
    assert len(reg["capabilities"]) == 26
    assert len(reg["system_areas"]) == 11
    assert len(reg["recipe_templates"]) == 10
    # Sanitized public projection is readable without leaking user-private paths.
    assert "coord_state" not in str(proj)


def test_calibration_routes_m3_validation_and_5pct_floor(tmp_path: Path):
    client = _make_client(tmp_path)

    # Empty list readable by user/worker.
    r0 = client.get("/api/v4/calibration", headers=USER_HDR)
    assert r0.status_code == 200 and r0.json()["verifiers"] == []

    # HIVE cannot mutate adjudications.
    assert client.post(
        "/api/v4/calibration/record",
        json={"verifier_id": "v-exact", "kind": "exact", "model_family": "deterministic"},
        headers=HIVE_HDR,
    ).status_code == 403

    # Register a non-exact verifier and verify same-family adjudication is refused (403).
    r_reg = client.post(
        "/api/v4/calibration/record",
        json={"verifier_id": "v-llm", "kind": "judge", "model_family": "family-a", "exact": False},
        headers=USER_HDR,
    )
    assert r_reg.status_code == 200
    r_same = client.post(
        "/api/v4/calibration/record",
        json={
            "verifier_id": "v-llm",
            "case_id": "c-same",
            "builder_family": "family-a",
            "verifier_verdict": True,
            "ground_truth": True,
        },
        headers=USER_HDR,
    )
    assert r_same.status_code == 403

    # Non-bool verdict/ground_truth rejected with 400 (never coerced).
    r_bad = client.post(
        "/api/v4/calibration/record",
        json={
            "verifier_id": "v-llm",
            "case_id": "c-bad",
            "builder_family": "family-b",
            "verifier_verdict": 1,
            "ground_truth": True,
        },
        headers=USER_HDR,
    )
    assert r_bad.status_code == 400

    # Partial registration (kind without model_family) or empty payload -> 400.
    assert client.post(
        "/api/v4/calibration/record",
        json={"verifier_id": "v-bad", "kind": "exact"},
        headers=USER_HDR,
    ).status_code == 400
    assert client.post(
        "/api/v4/calibration/record",
        json={"verifier_id": "v-bad"},
        headers=USER_HDR,
    ).status_code == 400

    # Record 59 independent accepts with 0 false accepts -> stage_5pct_passed True.
    for i in range(59):
        rr = client.post(
            "/api/v4/calibration/record",
            json={
                "verifier_id": "v-llm",
                "case_id": f"case-{i:03d}",
                "builder_family": "family-b",
                "verifier_verdict": True,
                "ground_truth": True,
            },
            headers=USER_HDR,
        )
        assert rr.status_code == 200
    rep = rr.json()["report"]
    assert rep["n_accepts"] == 59
    assert rep["stage_5pct_passed"] is True
    assert rep["stage_1pct_passed"] is False

    # GET /api/v4/calibration returns merged report fields expected by focus10-panels.mjs.
    listed = client.get("/api/v4/calibration", headers=USER_HDR).json()["verifiers"]
    assert len(listed) == 1
    row = listed[0]
    assert row["verifier_id"] == "v-llm"
    assert row["n_accepts"] == 59
    assert row["stage_5pct_passed"] is True
    assert isinstance(row["upper_error_bound"], float)


def test_trials_compare_routes_m3_and_enforcement(tmp_path: Path):
    client = _make_client(tmp_path)

    assert client.post(
        "/api/v4/trials/compare",
        json={"mode": "mode_activity", "activity": "dream", "output_markers": ["DRM"], "target_binding": "duty"},
        headers=HIVE_HDR,
    ).status_code == 403

    # Regression blocks promotion in null_arm mode.
    r_null = client.post(
        "/api/v4/trials/compare",
        json={
            "mode": "null_arm",
            "candidate_runs": [
                {"case_id": "a", "passed": True, "cost_usd": 0.0, "latency_s": 1.0},
                {"case_id": "b", "passed": False, "cost_usd": 0.0, "latency_s": 1.0},
            ],
            "null_arm_runs": [
                {"case_id": "a", "passed": True, "cost_usd": 0.0, "latency_s": 1.0},
                {"case_id": "b", "passed": True, "cost_usd": 0.0, "latency_s": 1.0},
            ],
        },
        headers=USER_HDR,
    )
    assert r_null.status_code == 200
    assert r_null.json()["promote_allowed"] is False
    assert "regressions_present" in r_null.json()["reasons"]

    # bool min_cases rejected with 400.
    assert client.post(
        "/api/v4/trials/compare",
        json={
            "mode": "null_arm",
            "min_cases": True,
            "candidate_runs": [{"case_id": "a", "passed": True}],
            "null_arm_runs": [{"case_id": "a", "passed": True}],
        },
        headers=USER_HDR,
    ).status_code == 400

    # Topologies ranking + DRM containment check.
    r_topo = client.post(
        "/api/v4/trials/compare",
        json={
            "mode": "topologies",
            "topology_runs": {
                "single": [{"case_id": "a", "passed": True, "markers": ["VER"]}],
                "dream_leak": [{"case_id": "a", "passed": False, "markers": ["DRM", "VER"]}],
            },
        },
        headers=USER_HDR,
    )
    assert r_topo.status_code == 200
    assert r_topo.json()["winner"] == "single"
    assert r_topo.json()["drm_contained"] is False

    # T53 refuses dream -> duty binding with 403.
    r_t53 = client.post(
        "/api/v4/trials/compare",
        json={
            "mode": "mode_activity",
            "activity": "dream",
            "output_markers": ["DRM"],
            "verified": False,
            "target_binding": "duty",
        },
        headers=USER_HDR,
    )
    assert r_t53.status_code == 403

    assert client.post(
        "/api/v4/trials/compare",
        json={"mode": "unknown"},
        headers=USER_HDR,
    ).status_code == 400


def test_onboarding_m3_edition_parity_and_guest_refusal(tmp_path: Path):
    client = _make_client(tmp_path)

    # All 4 onboarding routes are M3 user-only.
    assert client.get("/api/v4/onboarding", headers=HIVE_HDR).status_code == 403
    assert client.post("/api/v4/onboarding/complete", json={"act_id": "intro"}, headers=HIVE_HDR).status_code == 403
    assert client.post("/api/v4/onboarding/pack", json={"pack": "greek"}, headers=HIVE_HDR).status_code == 403
    assert client.post("/api/v4/onboarding/edition", json={"edition": "edition.pantheon"}, headers=HIVE_HDR).status_code == 403

    r_init = client.get("/api/v4/onboarding", headers=USER_HDR)
    assert r_init.status_code == 200
    assert r_init.json()["total_acts"] == 12
    assert r_init.json()["completed_count"] == 0

    r_done = client.post(
        "/api/v4/onboarding/complete",
        json={"act_id": "intro", "preferences": {"calm": True}},
        headers=USER_HDR,
    )
    assert r_done.status_code == 200
    assert r_done.json()["completed_count"] == 1

    r_pack = client.post("/api/v4/onboarding/pack", json={"pack": "greek"}, headers=USER_HDR)
    assert r_pack.status_code == 200
    assert r_pack.json()["pack"] == "greek"
    assert r_pack.json()["completed_count"] == 1

    # Preview query param validates pack and renders acts without changing stored pack.
    r_prev = client.get("/api/v4/onboarding?pack=starship", headers=USER_HDR)
    assert r_prev.status_code == 200
    assert r_prev.json()["pack"] == "greek"
    assert r_prev.json()["pack_preview"] == "starship"
    assert client.get("/api/v4/onboarding?pack=invalid", headers=USER_HDR).status_code == 400

    # T55 edition switch deletes zero records.
    r_ed = client.post("/api/v4/onboarding/edition", json={"edition": "edition.pantheon"}, headers=USER_HDR)
    assert r_ed.status_code == 200
    assert r_ed.json()["records_deleted"] == 0
    assert r_ed.json()["completed_count"] == 1
    assert r_ed.json()["edition"] == "edition.pantheon"

    # Bad types rejected with 400.
    assert client.post("/api/v4/onboarding/complete", json={"act_id": 123}, headers=USER_HDR).status_code == 400
    assert client.post("/api/v4/onboarding/complete", json={"act_id": "intro", "preferences": ["bad"]}, headers=USER_HDR).status_code == 400
    assert client.post("/api/v4/onboarding/pack", json={"pack": 42}, headers=USER_HDR).status_code == 400
    assert client.post("/api/v4/onboarding/edition", json={"edition": 42}, headers=USER_HDR).status_code == 400

    # Guest mode fails closed on all mutating onboarding routes.
    assert client.post("/api/profiles/guest/enter", json={}, headers=USER_HDR).status_code == 200
    assert client.post("/api/v4/onboarding/complete", json={"act_id": "first_quest"}, headers=USER_HDR).status_code == 403
    assert client.post("/api/v4/onboarding/pack", json={"pack": "plain"}, headers=USER_HDR).status_code == 403
    assert client.post("/api/v4/onboarding/edition", json={"edition": "edition.butler"}, headers=USER_HDR).status_code == 403
    assert client.post("/api/profiles/guest/exit", json={}, headers=USER_HDR).status_code == 200

    after = client.get("/api/v4/onboarding", headers=USER_HDR).json()
    assert after["completed_count"] == 1
    assert after["pack"] == "greek"
    assert after["edition"] == "edition.pantheon"


def test_needs_you_quiet_hours_and_m3_gates(tmp_path: Path):
    client = _make_client(tmp_path)

    # M3: HIVE cannot read digest, resolve items, or change quiet hours, but CAN enqueue.
    assert client.get("/api/v4/needs-you/digest", headers=HIVE_HDR).status_code == 403
    assert client.post("/api/v4/needs-you/resolve", json={"item_id": "q1", "decision": "ack"}, headers=HIVE_HDR).status_code == 403
    assert client.post("/api/v4/needs-you/quiet-hours", json={"start_hour": 21, "end_hour": 6}, headers=HIVE_HDR).status_code == 403

    # Refuses acting default and malformed body types.
    assert client.post(
        "/api/v4/needs-you/enqueue",
        json={"item_id": "bad1", "mission_id": "m1", "question": "Run it?", "default_action": "execute"},
        headers=HIVE_HDR,
    ).status_code == 400
    assert client.post(
        "/api/v4/needs-you/enqueue",
        json={"item_id": "bad2", "mission_id": "m1", "question": "Run it?", "urgent": 1},
        headers=HIVE_HDR,
    ).status_code == 400
    assert client.post(
        "/api/v4/needs-you/enqueue",
        json={"item_id": "bad3", "mission_id": "m1", "question": "Run it?", "expires_in_s": -5},
        headers=HIVE_HDR,
    ).status_code == 400
    assert client.post(
        "/api/v4/needs-you/quiet-hours",
        json={"start_hour": True, "end_hour": 7},
        headers=USER_HDR,
    ).status_code == 400
    assert client.post(
        "/api/v4/needs-you/quiet-hours",
        json={"start_hour": 24, "end_hour": 7},
        headers=USER_HDR,
    ).status_code == 400

    # HIVE enqueues 5 valid items; digest caps at 3 with deferred_count == 2.
    for i in range(5):
        rr = client.post(
            "/api/v4/needs-you/enqueue",
            json={
                "item_id": f"ny-{i}",
                "mission_id": "mission-alpha",
                "question": f"Approve option {i}?",
                "default_action": "defer",
                "expires_in_s": 3600,
                "urgent": (i == 4),
            },
            headers=HIVE_HDR,
        )
        assert rr.status_code == 200

    digest = client.get("/api/v4/needs-you/digest", headers=USER_HDR).json()
    assert digest["ok"] is True
    assert len(digest["items"]) == 3
    assert digest["total_pending"] == 5
    assert digest["deferred_count"] == 2
    assert digest["end_marker"] == "End of return digest."
    assert digest["items"][0]["item_id"] == "ny-4"

    # Quiet hours persist.
    qh = client.post("/api/v4/needs-you/quiet-hours", json={"start_hour": 21, "end_hour": 6}, headers=USER_HDR)
    assert qh.status_code == 200
    assert qh.json()["start_hour"] == 21 and qh.json()["end_hour"] == 6

    # Resolve removes item from pending digest.
    res = client.post(
        "/api/v4/needs-you/resolve",
        json={"item_id": "ny-4", "decision": "ack"},
        headers=USER_HDR,
    )
    assert res.status_code == 200
    assert res.json()["digest"]["total_pending"] == 4


def test_sensors_m3_toggle_kill_and_all_stop_paths(tmp_path: Path):
    client = _make_client(tmp_path)

    # All sensor endpoints are M3 user-only.
    assert client.get("/api/v4/sensors", headers=HIVE_HDR).status_code == 403
    assert client.post("/api/v4/sensors/toggle", json={"kind": "microphone", "enabled": True}, headers=HIVE_HDR).status_code == 403
    assert client.post("/api/v4/sensors/kill", json={}, headers=HIVE_HDR).status_code == 403

    # Default state: all 4 sensors off, audit passes.
    s0 = client.get("/api/v4/sensors", headers=USER_HDR).json()
    assert s0["ok"] is True
    assert s0["indicator_visible"] is False
    assert all(not v["enabled"] for v in s0["sensors"].values())
    assert s0["audit"]["pass"] is True

    # Non-bool enabled or retention_window_s rejected with 400.
    assert client.post("/api/v4/sensors/toggle", json={"kind": "microphone", "enabled": 1}, headers=USER_HDR).status_code == 400
    assert client.post("/api/v4/sensors/toggle", json={"kind": "microphone", "enabled": True, "retention_window_s": True}, headers=USER_HDR).status_code == 400
    assert client.post("/api/v4/sensors/toggle", json={"kind": "microphone", "enabled": True, "retention_window_s": 999}, headers=USER_HDR).status_code == 400

    # Toggle microphone on -> indicator visible.
    s1 = client.post("/api/v4/sensors/toggle", json={"kind": "microphone", "enabled": True, "retention_window_s": 0}, headers=USER_HDR).json()
    assert s1["sensors"]["microphone"]["enabled"] is True
    assert s1["indicator_visible"] is True

    # POST /api/stop kills all sensors immediately.
    stop_res = client.post("/api/stop", headers=USER_HDR)
    assert stop_res.status_code == 200
    stop_body = stop_res.json()
    assert stop_body["sensors"]["killed"] is True
    assert stop_body["sensors"]["indicator_visible"] is False
    assert all(not v["enabled"] for v in stop_body["sensors"]["sensors"].values())
    assert client.get("/api/v4/sensors", headers=USER_HDR).json()["audit"]["pass"] is True

    # Toggle back on and verify Harmonia stop override kills sensors.
    assert client.post("/api/v4/sensors/toggle", json={"kind": "camera", "enabled": True}, headers=USER_HDR).json()["indicator_visible"] is True
    assert client.post("/api/harmonia/override", json={"kind": "stop"}, headers=USER_HDR).status_code == 200
    assert client.get("/api/v4/sensors", headers=USER_HDR).json()["indicator_visible"] is False

    # Toggle back on and verify voice stop + barge-in kill sensors.
    assert client.post("/api/v4/sensors/toggle", json={"kind": "hand_pose", "enabled": True}, headers=USER_HDR).json()["indicator_visible"] is True
    assert client.post("/api/voice/command", json={"text": "stop"}, headers=USER_HDR).status_code == 200
    assert client.get("/api/v4/sensors", headers=USER_HDR).json()["indicator_visible"] is False

    assert client.post("/api/v4/sensors/toggle", json={"kind": "room_sensor", "enabled": True}, headers=USER_HDR).json()["indicator_visible"] is True
    assert client.post("/api/voice/barge-in", json={}, headers=USER_HDR).status_code == 200
    assert client.get("/api/v4/sensors", headers=USER_HDR).json()["indicator_visible"] is False


def test_b1_auto_episodes_on_router_override_and_undo(tmp_path: Path):
    client = _make_client(tmp_path)

    r_set = client.post(
        "/api/v4/router/override",
        json={"key": "summarize notes", "mode": "zero-model"},
        headers=USER_HDR,
    )
    assert r_set.status_code == 200
    assert isinstance(r_set.json().get("episode_id"), int)

    r_undo = client.post("/api/v4/router/override/undo", json={}, headers=USER_HDR)
    assert r_undo.status_code == 200
    assert r_undo.json()["undone"] is True
    assert isinstance(r_undo.json().get("episode_id"), int)

    # Undoing again with empty history does not log a spurious episode.
    r_undo2 = client.post("/api/v4/router/override/undo", json={}, headers=USER_HDR)
    assert r_undo2.status_code == 200
    assert r_undo2.json()["undone"] is False
    assert "episode_id" not in r_undo2.json()

    rep = client.get("/api/v4/episodes/report", headers=USER_HDR).json()
    assert rep["ok"] is True
    assert rep["b16_gate"]["basis"]["episodes"] == 2


def test_f9_f10_routes_all_pass_against_coordinator(tmp_path: Path):
    sys.path.insert(0, str(REPO_ROOT / "os-image" / "debian13_desktop" / "guest"))
    import focus6_journeys

    client = _make_client(tmp_path)
    for name, method, path, body, req_keys, req_types in focus6_journeys.F9_F10_ROUTES:
        resp = client.request(method, path, json=body, headers=USER_HDR)
        assert resp.status_code == 200, f"{name} ({method} {path}) returned {resp.status_code}: {resp.text}"
        data = resp.json()
        assert data.get("ok") is True, f"{name}: ok != True ({data})"
        for k in req_keys:
            assert k in data, f"{name}: missing key {k} in {sorted(data)}"
        for k, t in req_types.items():
            assert isinstance(data.get(k), t), f"{name}: key {k} expected {t}, got {type(data.get(k))}"


def test_corrupt_sensor_state_stop_recovery_and_503(tmp_path: Path):
    client = _make_client(tmp_path)
    sensors_path = tmp_path / "coord_state" / "v4_sensors.json"
    sensors_path.parent.mkdir(parents=True, exist_ok=True)

    # Bad JSON, wrong shapes, unknown kinds, missing enabled, and non-UTF8 bytes all yield 503 (never 500 or 400).
    for payload in (
        b"{bad",
        b'{"sensors": null}',
        b'{"sensors": {"camera": {}}}',
        b'{"sensors": {"bogus": {"enabled": false}}}',
        b"\xff\xfe",
    ):
        sensors_path.write_bytes(payload)
        assert client.get("/api/v4/sensors", headers=USER_HDR).status_code == 503, payload
        assert client.post(
            "/api/v4/sensors/toggle",
            json={"kind": "camera", "enabled": True},
            headers=USER_HDR,
        ).status_code == 503, payload
        assert client.post(
            "/api/v4/sensors/toggle",
            json={"kind": "microphone", "enabled": True},
            headers=USER_HDR,
        ).status_code == 503, payload

    # All 4 stop paths return 200 and atomically recover v4_sensors.json to all-off.
    for path, body in (
        ("/api/stop", None),
        ("/api/harmonia/override", {"kind": "stop"}),
        ("/api/voice/command", {"text": "stop"}),
        ("/api/voice/barge-in", {}),
    ):
        sensors_path.write_text("{bad", encoding="utf-8")
        resp = client.post(path, json=body, headers=USER_HDR)
        assert resp.status_code == 200, f"{path} failed on corrupt sensors: {resp.text}"
        s = client.get("/api/v4/sensors", headers=USER_HDR)
        assert s.status_code == 200 and s.json()["indicator_visible"] is False
        assert s.json()["audit"]["pass"] is True

    # Direct kill switch recovers corrupt file and rejects non-string reason with 400.
    sensors_path.write_text("{bad", encoding="utf-8")
    assert client.post("/api/v4/sensors/kill", json={"reason": 123}, headers=USER_HDR).status_code == 400
    rk = client.post("/api/v4/sensors/kill", json={"reason": "x" * 500}, headers=USER_HDR)
    assert rk.status_code == 200
    assert rk.json()["killed"] is True and rk.json()["recovered_from_corrupt"] is True
    assert rk.json()["audit"]["pass"] is True


def test_overflow_nan_and_guest_zero_write(tmp_path: Path):
    client = _make_client(tmp_path)

    # expires_in_s = 10**400 (OverflowError) returns 400 (never 500), even for HIVE.
    raw_enqueue = '{"item_id":"ov1","mission_id":"m1","question":"Q?","expires_in_s":' + ("9" * 400) + "}"
    r_ov = client.post(
        "/api/v4/needs-you/enqueue",
        content=raw_enqueue,
        headers={**HIVE_HDR, "Content-Type": "application/json"},
    )
    assert r_ov.status_code == 400

    # NaN / Infinity in trials/compare returns 400 (never 500 during JSON encode).
    for bad_lit in ("NaN", "Infinity"):
        raw_cmp = (
            '{"mode":"null_arm",'
            '"candidate_runs":[{"case_id":"a","passed":true,"cost_usd":' + bad_lit + "}],"
            '"null_arm_runs":[{"case_id":"a","passed":true,"cost_usd":0.0}]}'
        )
        r_cmp = client.post(
            "/api/v4/trials/compare",
            content=raw_cmp,
            headers={**USER_HDR, "Content-Type": "application/json"},
        )
        assert r_cmp.status_code == 400, f"{bad_lit} returned {r_cmp.status_code}: {r_cmp.text}"

    # Guest mode onboarding/complete on a fresh state dir refuses with 403 and writes ZERO DB file.
    ob_db = tmp_path / "coord_state" / "stage6_onboarding.sqlite"
    assert not ob_db.exists()
    assert client.post("/api/profiles/guest/enter", json={}, headers=USER_HDR).status_code == 200
    assert client.post("/api/v4/onboarding/complete", json={"act_id": "intro"}, headers=USER_HDR).status_code == 403
    assert not ob_db.exists()
    assert client.post("/api/profiles/guest/exit", json={}, headers=USER_HDR).status_code == 200

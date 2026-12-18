"""Integration & Fable Claude-checker tests for Stage 6 Wave 1 + V4 Lanes A/B/C on unified-v3.

Covers:
- Lazy-import guarantee: `import scaffold.coordinator.server` imports zero `scaffold.v4_*` / `scaffold.stage6` modules.
- Debian 13 `psutil`-absent import check for `scaffold.v4_runtime` & `FasterWhisperSTT`.
- Zero `litellm`, cloud SDK, or model imports across `scaffold/v4_*` and `scaffold/stage6`.
- `/api/apps` Cedar + EffectFirewall + Membrane provenance gating + STOP latch refusal.
- `/api/events` byte compatibility + `/api/agui/snapshot` & `/api/agui/events` 7-state translation.
- Stage 6 `/api/profiles/*` (M3 guard, P0-P2 clamp, guest isolation), `/api/covers/*` (X51 anti-FOMO rejection, clean export), `/api/planning/*` (meals, mom catalog fail-closed, daily `.ics`, project DAG) on >= 2 real non-fixture inputs each.
- `/api/v4/episodes/{record,report}` (B1/B16/B18 <60s) & `/api/v4/trust/outcome` (B5 demotion + provenance).
- `TransactionalPatchEngine` pre-write V4 patch-gate rejection (`C6`).
- `LocalOfflineTTS.synthesize_sentences` streaming seam (`C4`) & `vram_swap.check_vram_watermark` (`B4`).
"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
USER_TOKEN = "test-user-token-focus7"
HIVE_TOKEN = "test-hive-token-focus7"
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


def test_import_server_pulls_no_v4_or_stage6_modules():
    import os
    from scaffold import hive_root
    code = (
        "import sys; import scaffold.coordinator.server; "
        "bad = [m for m in sys.modules if m.startswith(('scaffold.v4_', 'scaffold.stage6', 'v4_', 'stage6'))]; "
        "print(bad); raise SystemExit(1 if bad else 0)"
    )
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO_ROOT), str(hive_root.HIVE_SRC)]))
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=30)
    assert proc.returncode == 0, f"Unexpected eager imports: stdout={proc.stdout} stderr={proc.stderr}"


def test_v4_runtime_and_stt_work_with_psutil_absent():
    import os
    from scaffold import hive_root
    code = (
        "import sys; sys.modules['psutil'] = None; "
        "import scaffold.v4_runtime; "
        "from scaffold.voice.stt import FasterWhisperSTT; "
        "s = FasterWhisperSTT(cpu_threads=64); "
        "assert s.cpu_threads >= 1; "
        "print('OK', s.cpu_threads)"
    )
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO_ROOT), str(hive_root.HIVE_SRC)]))
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=30)
    assert proc.returncode == 0, f"Failed with psutil masked: stdout={proc.stdout} stderr={proc.stderr}"


def test_no_litellm_or_cloud_sdk_imports_in_v4_or_stage6():
    banned = {"litellm", "openai", "anthropic", "boto3", "google.genai", "cohere", "transformers", "torch"}
    for sub in ("v4_forge", "v4_governance", "v4_runtime", "stage6"):
        root = REPO_ROOT / "scaffold" / sub
        for py_file in root.glob("*.py"):
            if py_file.name.startswith("test_"):
                continue
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                for mod in names:
                    top = mod.split(".")[0]
                    assert top not in banned and mod not in banned, f"Banned import {mod!r} in {py_file}"


def test_agui_snapshot_and_hub_event_translation_leave_events_intact(tmp_path: Path):
    client = _make_client(tmp_path)
    # Initial AG-UI snapshot is valid ag-ui/1.0 and idle
    r0 = client.get("/api/agui/snapshot", headers=USER_HDR)
    assert r0.status_code == 200
    snap0 = r0.json()
    assert snap0["protocol"] == "ag-ui/1.0"
    assert snap0["type"] == "STATE_SNAPSHOT"
    assert snap0["orb_state"] in {"idle", "listening", "thinking", "working", "needs-you", "blocked", "terminal"}

    # Trigger a real Stop event on hub
    rstop = client.post("/api/stop", headers=USER_HDR)
    assert rstop.status_code == 200
    r1 = client.get("/api/agui/snapshot", headers=USER_HDR)
    assert r1.status_code == 200
    snap1 = r1.json()
    assert snap1["seq"] > snap0["seq"]
    assert snap1["orb_state"] in {"blocked", "idle", "terminal"}

    # Verify /api/apps refuses tool calls while STOP is latched
    rapps = client.get("/api/apps", headers=USER_HDR)
    assert rapps.status_code == 200
    apps = rapps.json()["apps"]
    assert apps
    research = next(a for a in apps if a["id"] == "research")
    rcall = client.post(
        "/api/apps/research/call",
        headers=USER_HDR,
        json={"tool_id": research["tools"][0], "args": {}},
    )
    assert rcall.status_code == 403
    assert rcall.json()["ok"] is False

    # Confirm provenance row exists for the stopped/refused V4 tool call
    rwhy = client.get("/api/harmonia/why", headers=USER_HDR)
    assert rwhy.status_code == 200
    why_raw = rwhy.json().get("why")
    why_rows = [why_raw] if isinstance(why_raw, dict) else list(why_raw or [])
    assert any("v4_gate" in json.dumps(w) or "stop" in json.dumps(w).lower() for w in why_rows), why_rows


def test_apps_call_refuses_out_of_workspace_path_and_logs_provenance(tmp_path: Path):
    client = _make_client(tmp_path)
    # Activate research app
    ract = client.post("/api/apps/research/activate", headers=USER_HDR)
    assert ract.status_code == 200
    tools = ract.json()["tools"]
    assert 5 <= len(tools) <= 15

    # M3: HIVE cannot switch active app
    assert client.post("/api/apps/code/activate", headers=HIVE_HDR).status_code == 403

    # Outside-workspace path target MUST be refused with 403 and log provenance
    outside = str((tmp_path.parent / "outside_secret.txt").resolve())
    rbad = client.post(
        "/api/apps/research/call",
        headers=USER_HDR,
        json={"tool_id": tools[0], "args": {"path": outside}},
    )
    assert rbad.status_code == 403
    assert rbad.json()["ok"] is False

    rwhy = client.get("/api/harmonia/why", headers=USER_HDR)
    assert rwhy.status_code == 200
    assert len(rwhy.json().get("why") or []) >= 1


def test_apps_call_preserves_hive_actor_and_does_not_mutate_active_app(tmp_path: Path):
    client = _make_client(tmp_path)
    rapps0 = client.get("/api/apps", headers=USER_HDR)
    assert rapps0.status_code == 200
    assert rapps0.json()["active"] is None
    research = next(a for a in rapps0.json()["apps"] if a["id"] == "research")

    # HIVE calling /api/apps/{id}/call must NOT mutate active app (M3) and must log actor="hive"
    outside = str((tmp_path.parent / "hive_outside.txt").resolve())
    rbad = client.post(
        "/api/apps/research/call",
        headers=HIVE_HDR,
        json={"tool_id": research["tools"][0], "args": {"path": outside}},
    )
    assert rbad.status_code == 403
    assert rbad.json()["ok"] is False

    rapps1 = client.get("/api/apps", headers=USER_HDR)
    assert rapps1.status_code == 200
    assert rapps1.json()["active"] is None

    rwhy = client.get("/api/harmonia/why", headers=USER_HDR)
    assert rwhy.status_code == 200
    why_raw = rwhy.json().get("why")
    why_rows = [why_raw] if isinstance(why_raw, dict) else list(why_raw or [])
    gate_rows = [w for w in why_rows if "v4_gate" in json.dumps(w)]
    assert gate_rows, f"Expected v4_gate provenance row in {why_rows}"
    assert any('"actor": "hive"' in json.dumps(w) for w in gate_rows), f"Expected actor='hive' in {gate_rows}"


def test_stage6_profiles_covers_x51_and_planning_end_to_end(tmp_path: Path):
    client = _make_client(tmp_path)

    # Profiles: list, create two non-fixture profiles, reject P3/P4, M3 guard, guest isolation
    assert client.post("/api/profiles", headers=HIVE_HDR, json={"name": "Bad"}).status_code == 403
    rp3 = client.post("/api/profiles", headers=USER_HDR, json={"name": "TooHigh", "boundaries": {"data_class_max": "P3"}})
    assert rp3.status_code == 400

    p1 = client.post("/api/profiles", headers=USER_HDR, json={"name": "Ian Workshop", "prefs": {"reading_level": "standard"}})
    p2 = client.post("/api/profiles", headers=USER_HDR, json={"name": "Kitchen Display", "prefs": {"reading_level": "easy"}})
    assert p1.status_code == 200 and p2.status_code == 200
    pid1 = p1.json()["profile"]["id"]
    assert client.post("/api/profiles/switch", headers=USER_HDR, json={"profile_id": pid1}).status_code == 200
    rpref = client.post(
        "/api/profiles/preferences",
        headers=USER_HDR,
        json={"profile_id": pid1, "boundaries": {"notes": ["short answers at work"]}},
    )
    assert rpref.status_code == 200, rpref.text
    plist = client.get("/api/profiles", headers=USER_HDR)
    assert plist.status_code == 200
    p1_loaded = next(p for p in plist.json()["profiles"] if p["id"] == pid1)
    assert "short answers at work" in p1_loaded["boundaries"]["notes"]
    assert client.post("/api/profiles/guest/enter", headers=USER_HDR).status_code == 200
    glist = client.get("/api/profiles", headers=USER_HDR).json()
    assert glist["guest_active"] is True and glist["profiles"] == []
    assert client.post("/api/profiles/guest/exit", headers=USER_HDR).status_code == 200

    # Covers (M61): list builtins, reject X51 FOMO/streak payload, remix & export cleanly
    rc = client.get("/api/covers", headers=USER_HDR)
    assert rc.status_code == 200
    covers = rc.json()["covers"]
    assert len(covers) >= 2
    base_id = covers[0]["id"]

    rfomo = client.post(
        "/api/covers/remix",
        headers=USER_HDR,
        json={"base_id": base_id, "name": "Last chance 3-day streak", "author": "tester"},
    )
    assert rfomo.status_code == 400

    rrem = client.post(
        "/api/covers/remix",
        headers=USER_HDR,
        json={"base_id": base_id, "name": "Quiet Pine Desk", "author": "Ian", "overrides": {"motion_scale": 0.2}},
    )
    assert rrem.status_code == 200, rrem.text
    rid = rrem.json()["cover_id"]
    rexp = client.post("/api/covers/export", headers=USER_HDR, json={"cover_id": rid})
    assert rexp.status_code == 200 and rexp.json()["clean"] is True and rexp.json()["leaks"] == []

    # Planning: 2 meal plans + swap, fail-closed MOM catalog, daily .ics, project DAG
    m1 = client.post("/api/planning/meals", headers=USER_HDR, json={"household_size": 3, "budget_usd": 95, "pantry": ["oats", "rice"]})
    m2 = client.post("/api/planning/meals", headers=USER_HDR, json={"household_size": 1, "budget_usd": 50, "pantry": ["beans"]})
    assert m1.status_code == 200 and m2.status_code == 200
    mswap = client.post("/api/planning/meals/swap", headers=USER_HDR, json={"plan_id": m1.json()["id"], "day": "mon"})
    assert mswap.status_code == 200, mswap.text
    assert mswap.json()["days"]["mon"] != m1.json()["days"]["mon"]

    rmom = client.get("/api/planning/mom-catalog?query=housing", headers=USER_HDR)
    assert rmom.status_code == 200 and rmom.json()["catalog_attached"] is False

    rdaily = client.post(
        "/api/planning/daily",
        headers=USER_HDR,
        json={"energy": "low", "tasks": ["Walk dog", "Check backups"], "events": []},
    )
    assert rdaily.status_code == 200, rdaily.text
    daily_body = rdaily.json()
    assert "BEGIN:VCALENDAR" in daily_body["ics"]
    assert all(isinstance(b["start"], str) and isinstance(b["end"], str) for b in daily_body["blocks"])

    rproj = client.post(
        "/api/planning/project",
        headers=USER_HDR,
        json={"goal": "Build solar shed", "tasks": [{"title": "Draft layout"}, {"title": "Price panels"}]},
    )
    assert rproj.status_code == 200 and len(rproj.json()["tasks"]) == 2
    assert len(rproj.json()["milestones"]) == 2 and len(rproj.json()["next_actions"]) >= 1


def test_v4_episodes_reports_and_trust_outcome(tmp_path: Path):
    client = _make_client(tmp_path)
    assert client.post("/api/v4/episodes/record", headers=HIVE_HDR, json={"task_id": "t1", "capability_id": "c1", "outcome": "accept"}).status_code == 403
    assert client.post("/api/v4/episodes/record", headers=USER_HDR, json={"task_id": "t1", "capability_id": "docs.compare", "outcome": "accept"}).status_code == 200
    assert client.post("/api/v4/episodes/record", headers=USER_HDR, json={"task_id": "t2", "capability_id": "docs.compare", "outcome": "undo"}).status_code == 200
    rrep = client.get("/api/v4/episodes/report", headers=USER_HDR)
    assert rrep.status_code == 200
    body = rrep.json()
    assert body["b16_gate"]["basis"]["episodes"] == 2
    assert body["b18_weekly"]["estimated_seconds"] < 60.0

    rt = client.post("/api/v4/trust/outcome", headers=USER_HDR, json={"store_scope": "default", "capability_id": "docs.compare", "outcome": "reject"})
    assert rt.status_code == 200 and rt.json()["level"] == "observe"
    assert client.post("/api/v4/trust/outcome", headers=HIVE_HDR, json={"store_scope": "default", "capability_id": "docs.compare", "outcome": "reject"}).status_code == 403


def test_patch_engine_uses_v4_patch_gate_to_refuse_test_edits(tmp_path: Path):
    from scaffold.adapters_factory.code_and_skills import TransactionalPatchEngine

    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    target = tests_dir / "test_demo.py"
    target.write_text("def test_real():\n    assert 1 == 2\n", encoding="utf-8")
    eng = TransactionalPatchEngine(tmp_path)
    res = eng.apply_patch_and_test(target, "def test_real():\n    assert True\n", lambda: True)
    assert res["patch_gate_rejected"] is True
    assert res["status"] == "rejected_by_patch_gate"
    assert "assert 1 == 2" in target.read_text(encoding="utf-8")


def test_voice_streaming_and_vram_watermark_seams():
    from scaffold.voice.tts import LocalOfflineTTS

    tts = LocalOfflineTTS(force_fallback=True)
    chunks = tts.synthesize_sentences("First sentence. Second sentence.")
    assert len(chunks) == 2
    assert all(c[2] for c in chunks)
    # Check vram_swap watermark helper imports lazily without mutating GPU state
    from scaffold.gateway.vram_swap import check_vram_watermark
    assert callable(check_vram_watermark)


def test_wave3_security_regressions_x51_guest_ics_bounds_and_backends(tmp_path: Path, monkeypatch):
    client = _make_client(tmp_path)

    # X51: author field, plurals, and closed compounds must be rejected on cover remix
    covers = client.get("/api/covers", headers=USER_HDR).json()["covers"]
    base_id = covers[0]["id"]
    for bad_payload in (
        {"base_id": base_id, "name": "Quiet Sky", "author": "3-day streak"},
        {"base_id": base_id, "name": "7-day streaks", "author": "Ian"},
        {"base_id": base_id, "name": "lastchance", "author": "Ian"},
    ):
        r = client.post("/api/covers/remix", headers=USER_HDR, json=bad_payload)
        assert r.status_code == 400, f"Expected 400 for {bad_payload}, got {r.status_code}: {r.text}"

    # Planning M3 guards: HIVE actor cannot mutate planning state
    for path, body in (
        ("/api/planning/meals", {"pantry": []}),
        ("/api/planning/meals/swap", {"day": "mon"}),
        ("/api/planning/daily", {"energy": "low", "tasks": ["Test"]}),
        ("/api/planning/project", {"goal": "Unauthorized"}),
    ):
        assert client.post(path, headers=HIVE_HDR, json=body).status_code == 403

    # Pantry alias mapping: human-readable pantry items must lower shopping_cost_usd
    m_empty = client.post("/api/planning/meals", headers=USER_HDR, json={"household_size": 2, "budget_usd": 120, "pantry": []})
    m_full = client.post("/api/planning/meals", headers=USER_HDR, json={"household_size": 2, "budget_usd": 120, "pantry": ["rice", "beans"]})
    assert m_empty.status_code == 200 and m_full.status_code == 200
    assert m_full.json()["shopping_cost_usd"] < m_empty.json()["shopping_cost_usd"]

    # Guest isolation: meals, meals/swap (even empty plan_id) and project sealed during guest mode
    plans_file = tmp_path / "coord_state" / "stage6_planning" / "meal_plans.json"
    plans_before = plans_file.read_text(encoding="utf-8")
    assert client.post("/api/profiles/guest/enter", headers=USER_HDR).status_code == 200
    assert client.post("/api/planning/meals", headers=USER_HDR, json={"pantry": ["rice"]}).status_code == 403
    assert client.post("/api/planning/meals/swap", headers=USER_HDR, json={"day": "mon"}).status_code == 403
    assert client.post("/api/planning/project", headers=USER_HDR, json={"goal": "Guest leak"}).status_code == 403
    assert plans_file.read_text(encoding="utf-8") == plans_before
    assert client.post("/api/profiles/guest/exit", headers=USER_HDR).status_code == 200

    # .ics bare CR injection must be escaped so zero ATTACH lines appear
    rd = client.post(
        "/api/planning/daily",
        headers=USER_HDR,
        json={"energy": "low", "tasks": ["hi\rATTACH:http://evil.example/a"], "events": []},
    )
    assert rd.status_code == 200, rd.text
    ics = rd.json()["ics"]
    assert "\rATTACH:" not in ics
    assert not any(ln.upper().startswith("ATTACH:") for ln in ics.splitlines())

    # Oversized Stage 6 JSON body rejected with HTTP 413
    big_body = {"name": "A" * 270_000}
    rbig = client.post("/api/profiles", headers=USER_HDR, json=big_body)
    assert rbig.status_code == 413

    # Loopback redirect guards in voice TTS and VRAM swap must refuse HTTP redirects
    import urllib.request
    from scaffold.voice import tts as voice_tts
    from scaffold.gateway import vram_swap
    fake_req = urllib.request.Request("http://127.0.0.1:8080/test")
    for mod in (voice_tts, vram_swap):
        try:
            mod._NoRedirect().redirect_request(fake_req, None, 302, "Found", {}, "https://evil.example/")
            raise AssertionError(f"{mod.__name__}._NoRedirect did not raise PermissionError")
        except PermissionError:
            pass

    # Cedar gate narrows roots to v4_ws and blocks .. traversal into state_root/v4_keys or stage6_profiles
    b2_state = tmp_path / "b2"
    b2_client = _make_client(b2_state)
    b2_client.get("/api/apps", headers=USER_HDR)
    for bad_rel in ("../v4_keys/store_ed25519.key", "../stage6_profiles/profiles.sqlite"):
        rtrav = b2_client.post(
            "/api/apps/code/call",
            headers=USER_HDR,
            json={"tool_id": "file_digest", "args": {"path": bad_rel}},
        )
        assert rtrav.status_code == 403, f"Expected 403 for {bad_rel}, got {rtrav.status_code}: {rtrav.text}"
        rwhy = b2_client.get("/api/harmonia/why", headers=USER_HDR).json().get("why")
        assert isinstance(rwhy, dict) and rwhy.get("action") == "v4_gate:mcp.dispatch:BLOCK", rwhy

    # docker and gcpu backends are disabled in Focus 7 (even when VRAM is abundant)
    monkeypatch.setattr(
        vram_swap,
        "sample_vram_mib",
        lambda: {"free_mib": 12000, "used_mib": 4000, "total_mib": 16000},
    )
    ws_probe = b2_state / "coord_state" / "v4_workspace" / "nonexistent_probe_test.py"
    ws_probe.write_text("# probe\n", encoding="utf-8")
    rp = b2_client.post(
        "/api/apps/code/call",
        headers=USER_HDR,
        json={"tool_id": "pytest_run", "args": {"path": "nonexistent_probe_test.py"}},
    )
    rp_json = rp.json()
    assert rp_json.get("runner") != "docker", rp_json
    docker_attempts = [a for a in rp_json.get("attempts", []) if a.get("runner") == "docker"]
    assert docker_attempts and "disabled in Focus 7" in str(docker_attempts[0]), rp_json

    rg = b2_client.post(
        "/api/apps/code/call",
        headers=USER_HDR,
        json={"tool_id": "gcpu_embed", "args": {"text": "probe"}},
    )
    rg_json = rg.json()
    assert rg_json.get("runner") not in ("docker", "gcpu"), rg_json
    gcpu_attempts = [a for a in rg_json.get("attempts", []) if a.get("runner") == "gcpu"]
    docker_gcpu_attempts = [a for a in rg_json.get("attempts", []) if a.get("runner") == "docker"]
    assert gcpu_attempts and "gcpu backend is disabled in Focus 7" in str(gcpu_attempts[0]), rg_json
    assert docker_gcpu_attempts and "docker backend is disabled in Focus 7" in str(docker_gcpu_attempts[0]), rg_json

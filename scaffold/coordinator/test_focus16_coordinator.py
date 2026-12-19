"""Focus 16 Wave 2 Coordinator integration tests (/api/f16/{game,3d})."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient

from scaffold.adapters_factory import media_3d
from scaffold.coordinator.server import create_app


def _make_client(tmp_path: Path, token: str = "f16-test-tok") -> tuple[TestClient, Path]:
    app = create_app(tmp_path / "state", token=token, use_dbos=False)
    ws = tmp_path / "state" / "f13_workspace"
    ws.mkdir(parents=True, exist_ok=True)
    return TestClient(app), ws


def test_f16_routers_mounted_and_end_to_end(tmp_path: Path) -> None:
    c, ws = _make_client(tmp_path)
    tok = {"X-HG-Token": "f16-test-tok"}

    # Unauthenticated rejected
    assert c.get("/api/f16/game/status").status_code in (401, 403)
    assert c.get("/api/f16/3d/status").status_code in (401, 403)

    # Status routes return 200 with honest metadata
    rg = c.get("/api/f16/game/status", headers=tok)
    assert rg.status_code == 200 and rg.json()["ok"] is True
    assert rg.json()["tool"] == "f16_game"
    assert rg.json()["playtest_ready"] is True

    r3 = c.get("/api/f16/3d/status", headers=tok)
    assert r3.status_code == 200 and r3.json()["ok"] is True
    assert r3.json()["tool"] == "f16_3d"
    assert r3.json()["four_d_anyone"]["weights_license_cleared"] is False
    assert r3.json()["triposr"]["auto_download"] is False

    # Game validate + playtest + HTML export + Godot & Unity text-only exports
    rv = c.post("/api/f16/game/validate", json={"sample": True, "genre": "platformer"}, headers=tok)
    assert rv.status_code == 200 and rv.json()["ok"] is True
    proj = rv.json()["project"]

    rp = c.post("/api/f16/game/playtest", json={"project": proj, "seed": 42, "max_ticks": 400}, headers=tok)
    assert rp.status_code == 200 and rp.json()["ok"] is True
    assert rp.json()["capability"] == "HIVE-398"
    assert rp.json()["reachable"] is True and rp.json()["collision_invariants_ok"] is True

    rh = c.post("/api/f16/game/export/html", json={"project": proj, "output_dir": "out_html"}, headers=tok)
    assert rh.status_code == 200 and rh.json()["ok"] is True
    assert "default-src 'none'" in rh.json()["csp"]
    assert Path(rh.json()["html_path"]).is_file()

    # Title propagation on sample HTML export and X51 confusable rejection
    rt = c.post(
        "/api/f16/game/export/html",
        json={"genre": "platformer", "title": "Harbor Run", "output_dir": "titled_html"},
        headers=tok,
    )
    assert rt.status_code == 200 and rt.json()["ok"] is True
    titled_html = Path(rt.json()["html_path"]).read_text(encoding="utf-8")
    assert "<title>Harbor Run</title>" in titled_html
    assert "<h1>Harbor Run</h1>" in titled_html

    rx = c.post(
        "/api/f16/game/export/html",
        json={"genre": "platformer", "title": "l\u043eotbox", "output_dir": "blocked_html"},
        headers=tok,
    )
    assert rx.status_code == 403

    r_bad_title = c.post(
        "/api/f16/game/export/html",
        json={"genre": "platformer", "title": 123, "output_dir": "bad_title_html"},
        headers=tok,
    )
    assert r_bad_title.status_code == 400

    for eng in ("godot", "unity"):
        re_eng = c.post(
            "/api/f16/game/export/engine",
            json={"project": proj, "engine": eng, "output_dir": f"out_{eng}"},
            headers=tok,
        )
        assert re_eng.status_code == 200 and re_eng.json()["ok"] is True
        assert re_eng.json()["binary_files_emitted"] == 0

    # 3D mesh watertight validation + LOD chain + rig plan (real trimesh cube)
    cube_path = ws / "cube.stl"
    media_3d.trimesh.creation.box(extents=[2.0, 2.0, 2.0]).export(str(cube_path))
    cube_sha = media_3d.sha256_file(cube_path)

    rm = c.post("/api/f16/3d/validate-mesh", json={"path": "cube.stl"}, headers=tok)
    assert rm.status_code == 200 and rm.json()["is_watertight"] is True
    assert rm.json()["manifold_valid"] is True

    rl = c.post("/api/f16/3d/lod", json={"src_path": "cube.stl", "dst_dir": "lods"}, headers=tok)
    assert rl.status_code == 200 and rl.json()["source_unchanged"] is True
    assert len(rl.json()["levels"]) == 3
    assert media_3d.sha256_file(cube_path) == cube_sha

    rr = c.post("/api/f16/3d/rig-plan", json={"mesh_path": "cube.stl", "rig_preset": "biped"}, headers=tok)
    assert rr.status_code == 200 and rr.json()["ok"] is True

    # Caller models_dir override refused (403) on TripoSR
    r_ov = c.post(
        "/api/f16/3d/triposr/reconstruct",
        json={"image_path": "cube.stl", "output_dir": "tripo_out", "models_dir": "C:/Windows"},
        headers=tok,
    )
    assert r_ov.status_code == 403

    # 4DAnyone ALWAYS refused 403 even if caller claims weights_license_cleared=True
    r_4d = c.post(
        "/api/f16/3d/4danyone/run",
        json={"video_path": "clip.mp4", "output_dir": "out4d", "weights_license_cleared": True},
        headers=tok,
    )
    assert r_4d.status_code == 403

    # media_3d.py SHA-256 must remain untouched (pinned in image_audit.py)
    m3d_path = Path(__file__).resolve().parent.parent / "adapters_factory" / "media_3d.py"
    assert media_3d.sha256_file(m3d_path) == "82bd3fee20bfbb3d5d584a83eedfcd4658395dfb0bdec58908c306c17d35b99d"


def test_f16_real_server_stop_guest_and_m3_enforcement(tmp_path: Path) -> None:
    c, ws = _make_client(tmp_path)
    tok = {"X-HG-Token": "f16-test-tok"}
    cube_path = ws / "cube.stl"
    media_3d.trimesh.creation.box(extents=[1.0, 1.0, 1.0]).export(str(cube_path))

    # M3 non-user actor refused (403)
    hive_hdrs = {**tok, "X-HG-Actor": "hive"}
    assert c.post("/api/f16/game/playtest", json={"genre": "platformer"}, headers=hive_hdrs).status_code == 403
    assert c.post("/api/f16/game/export/html", json={"genre": "platformer"}, headers=hive_hdrs).status_code == 403
    assert c.post("/api/f16/3d/lod", json={"src_path": "cube.stl", "dst_dir": "m3_lods"}, headers=hive_hdrs).status_code == 403
    assert c.post("/api/f16/3d/rig-plan", json={"mesh_path": "cube.stl", "rig_preset": "turntable"}, headers=hive_hdrs).status_code == 403

    # Guest mode refused (403)
    assert c.post("/api/profiles/guest/enter", json={}, headers=tok).status_code == 200
    assert c.post("/api/f16/game/export/engine", json={"engine": "godot"}, headers=tok).status_code == 403
    assert c.post("/api/f16/3d/lod", json={"src_path": "cube.stl", "dst_dir": "g_lods"}, headers=tok).status_code == 403
    assert c.post("/api/profiles/guest/exit", json={}, headers=tok).status_code == 200

    # STOP latch refuses mutations with 423
    assert c.post("/api/stop", json={}, headers=tok).status_code == 200
    assert c.post("/api/f16/game/playtest", json={"genre": "platformer"}, headers=tok).status_code == 423
    assert c.post("/api/f16/game/export/html", json={"genre": "platformer"}, headers=tok).status_code == 423
    assert c.post("/api/f16/3d/lod", json={"src_path": "cube.stl", "dst_dir": "s_lods"}, headers=tok).status_code == 423


def test_f16_live_routes_match_guest_journey_schema(tmp_path: Path) -> None:
    journeys_path = (
        Path(__file__).resolve().parents[2]
        / "os-image"
        / "debian13_desktop"
        / "guest"
        / "focus6_journeys.py"
    )
    spec = importlib.util.spec_from_file_location("focus6_journeys_f16_parity", journeys_path)
    assert spec is not None and spec.loader is not None
    journeys = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(journeys)

    c, _ = _make_client(tmp_path)
    tok = {"X-HG-Token": "f16-test-tok"}
    for name, method, path, body, req_keys, req_types in journeys.F16_ROUTES:
        resp = c.request(method, path, json=body, headers=tok)
        assert resp.status_code == 200, f"{name}: HTTP {resp.status_code} {resp.text}"
        data = resp.json()
        assert data.get("ok") is True, f"{name}: ok={data.get('ok')!r}"
        missing = [k for k in req_keys if k not in data]
        assert not missing, f"{name}: missing keys {missing} in {sorted(data)}"
        bad_types = [
            f"{k}:{type(data[k]).__name__}"
            for k, expected in req_types.items()
            if k in data and not isinstance(data[k], expected)
        ]
        assert not bad_types, f"{name}: bad types {bad_types}"

"""Focus 15 Wave 2 Coordinator integration tests (/api/f15/{photo,video,mediagen})."""
from __future__ import annotations

import hashlib
from pathlib import Path
from fastapi.testclient import TestClient
from PIL import Image

from scaffold.adapters_factory import media_3d
from scaffold.coordinator.server import create_app


def _make_client(tmp_path: Path, token: str = "f15-test-tok") -> tuple[TestClient, Path]:
    app = create_app(tmp_path / "state", token=token, use_dbos=False)
    ws = tmp_path / "state" / "f13_workspace"
    ws.mkdir(parents=True, exist_ok=True)
    return TestClient(app), ws


def test_f15_routers_mounted_and_authenticated(tmp_path: Path) -> None:
    c, ws = _make_client(tmp_path)
    tok = {"X-HG-Token": "f15-test-tok"}

    # Unauthenticated rejected
    assert c.get("/api/f15/photo/status").status_code in (401, 403)
    assert c.get("/api/f15/video/status").status_code in (401, 403)
    assert c.get("/api/f15/mediagen/status").status_code in (401, 403)

    # Authenticated GET statuses return 200 with honest fields
    r_p = c.get("/api/f15/photo/status", headers=tok)
    assert r_p.status_code == 200 and r_p.json()["ok"] is True
    assert r_p.json()["auto_download"] is False

    r_v = c.get("/api/f15/video/status", headers=tok)
    assert r_v.status_code == 200 and r_v.json()["ok"] is True
    assert "BLOCKED" in r_v.json()["broadcast_status"]

    r_m = c.get("/api/f15/mediagen/status", headers=tok)
    assert r_m.status_code == 200 and r_m.json()["ok"] is True

    # Real photo inspect + pipeline roundtrip
    src = ws / "in.png"
    Image.new("RGB", (32, 24), (80, 120, 180)).save(src)
    before = media_3d.sha256_file(src)
    r_insp = c.post("/api/f15/photo/inspect", json={"path": "in.png"}, headers=tok)
    assert r_insp.status_code == 200 and r_insp.json()["width"] == 32
    r_pipe = c.post(
        "/api/f15/photo/pipeline",
        json={"src_path": "in.png", "dst_path": "out.png", "ops": [{"op": "exposure", "factor": 1.2}]},
        headers=tok,
    )
    assert r_pipe.status_code == 200 and r_pipe.json()["source_unchanged"] is True
    assert media_3d.sha256_file(src) == before

    # Banned CC BY-NC model refused
    r_ban = c.post(
        "/api/f15/photo/remove-bg",
        json={"src_path": "in.png", "dst_path": "bg.png", "model": "bria-rmbg-2.0"},
        headers=tok,
    )
    assert r_ban.status_code == 403

    # Broadcast always blocked 403
    r_bc = c.post("/api/f15/video/broadcast", json={"action": "stream"}, headers=tok)
    assert r_bc.status_code == 403 and "BLOCKED" in str(r_bc.json())

    # MediaGen bridge-spec reports 0 coordinator sockets
    r_br = c.get("/api/f15/mediagen/bridge-spec", headers=tok)
    assert r_br.status_code == 200 and r_br.json()["coordinator_sockets_required"] == 0

    # Likeness prompt without consent fails 403; with consent + offline_svg succeeds 200
    r_nc = c.post(
        "/api/f15/mediagen/generate",
        json={"prompt": "portrait of a real person smiling", "backend": "offline_svg", "output_dir": "gen"},
        headers=tok,
    )
    assert r_nc.status_code == 403
    chash = hashlib.sha256(b"signed-consent-f15").hexdigest()
    assert (
        c.post(
            "/api/f15/mediagen/consent/register",
            json={"subject_id": "subj-1", "consent_sha256": chash, "signer_label": "alice", "scope": "image_likeness"},
            headers=tok,
        ).status_code
        == 200
    )
    r_ok = c.post(
        "/api/f15/mediagen/generate",
        json={
            "prompt": "portrait of a real person smiling",
            "backend": "offline_svg",
            "output_dir": "gen",
            "subject_id": "subj-1",
            "consent_sha256": chash,
            "consent_scope": "image_likeness",
        },
        headers=tok,
    )
    assert r_ok.status_code == 200 and r_ok.json()["paid_usd"] == 0.0

    # media_3d.py SHA-256 must remain untouched (pinned in image_audit.py)
    m3d_path = Path(__file__).resolve().parent.parent / "adapters_factory" / "media_3d.py"
    assert media_3d.sha256_file(m3d_path) == "82bd3fee20bfbb3d5d584a83eedfcd4658395dfb0bdec58908c306c17d35b99d"


def test_f15_real_server_stop_guest_and_m3_enforcement(tmp_path: Path) -> None:
    c, ws = _make_client(tmp_path)
    tok = {"X-HG-Token": "f15-test-tok"}
    src = ws / "in.png"
    Image.new("RGB", (16, 16), (40, 80, 120)).save(src)
    chash = hashlib.sha256(b"real-server-consent").hexdigest()

    # M3 non-user actor refused (403) on mutations and sensitive reads
    hive_hdrs = {**tok, "X-HG-Actor": "hive"}
    assert c.post("/api/f15/photo/pipeline", json={"src_path": "in.png", "dst_path": "m3.png", "ops": []}, headers=hive_hdrs).status_code == 403
    assert c.post("/api/f15/video/edl/validate", json={"edl": {}}, headers=hive_hdrs).status_code == 403
    assert c.post("/api/f15/mediagen/consent/register", json={"subject_id": "s1", "consent_sha256": chash, "signer_label": "u", "scope": "image_likeness"}, headers=hive_hdrs).status_code == 403
    assert c.get("/api/f15/mediagen/consents", headers=hive_hdrs).status_code == 403

    # Guest mode refused (403) on mutations and sensitive reads
    assert c.post("/api/profiles/guest/enter", json={}, headers=tok).status_code == 200
    assert c.post("/api/f15/photo/pipeline", json={"src_path": "in.png", "dst_path": "g.png", "ops": []}, headers=tok).status_code == 403
    assert c.post("/api/f15/mediagen/generate", json={"prompt": "mountains", "backend": "offline_svg", "output_dir": "g"}, headers=tok).status_code == 403
    assert c.get("/api/f15/mediagen/consents", headers=tok).status_code == 403
    assert c.post("/api/profiles/guest/exit", json={}, headers=tok).status_code == 200

    # Global STOP latch refuses mutations with 423
    assert c.post("/api/stop", json={}, headers=tok).status_code == 200
    assert c.post("/api/f15/photo/pipeline", json={"src_path": "in.png", "dst_path": "s.png", "ops": []}, headers=tok).status_code == 423
    assert c.post("/api/f15/video/proxy", json={"src_path": "in.png", "dst_path": "p.mp4"}, headers=tok).status_code == 423
    assert c.post("/api/f15/mediagen/generate", json={"prompt": "mountains", "backend": "offline_svg", "output_dir": "s"}, headers=tok).status_code == 423


def test_f15_live_routes_match_guest_journey_schema(tmp_path: Path) -> None:
    import importlib.util

    journeys_path = (
        Path(__file__).resolve().parents[2]
        / "os-image"
        / "debian13_desktop"
        / "guest"
        / "focus6_journeys.py"
    )
    spec = importlib.util.spec_from_file_location("focus6_journeys_f15_parity", journeys_path)
    assert spec is not None and spec.loader is not None
    journeys = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(journeys)

    c, _ = _make_client(tmp_path)
    tok = {"X-HG-Token": "f15-test-tok"}
    for name, method, path, body, req_keys, req_types in journeys.F15_ROUTES:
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

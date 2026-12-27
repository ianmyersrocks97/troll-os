"""Tests for COMP-13 (/arena half): authenticated manifest-backed hashed asset serving."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from scaffold.coordinator.routes_arena import build_router


def _make_client(tmp_path: Path):
    assets_dir = tmp_path / "assets"
    assets_dir.mkdir()
    blob = b"glb-binary-sample-bytes"
    digest = hashlib.sha256(blob).hexdigest()
    fname = f"{digest}.glb"
    (assets_dir / fname).write_bytes(blob)
    manifest_path = assets_dir / "arena-assets.manifest.json"
    manifest_path.write_text(
        json.dumps({
            "schema": "hexgenie.arena_assets.v1",
            "assets": {digest: {"filename": fname, "content_type": "model/gltf-binary", "bytes": len(blob)}},
        }),
        encoding="utf-8",
    )

    def check_token(req):
        if req.headers.get("X-HG-Token") not in ("user-tok", "hive-tok"):
            raise HTTPException(status_code=401, detail="missing token")

    def require_user(req, msg):
        if req.headers.get("X-HG-Token") != "user-tok":
            raise HTTPException(status_code=403, detail=msg)

    app = FastAPI()
    app.include_router(build_router({
        "check_origin": lambda _r: None,
        "check_token": check_token,
        "require_user_actor": require_user,
        "is_guest": lambda: False,
        "is_stopped": lambda: False,
        "read_json": lambda _r, **_k: None,
        "publish": lambda _e: None,
        "voice_ctrl": None,
        "voice_stop": lambda: None,
        "arena_assets_dir": assets_dir,
        "arena_assets_manifest": manifest_path,
    }))
    return TestClient(app), assets_dir, digest, blob


def test_serves_manifest_asset_with_immutable_cache_and_enforces_auth(tmp_path: Path):
    c, assets_dir, digest, blob = _make_client(tmp_path)

    # Auth & actor gates.
    assert c.get(f"/api/arena/assets/{digest}").status_code == 401
    assert c.get(f"/api/arena/assets/{digest}", headers={"X-HG-Token": "hive-tok"}).status_code == 403

    # Valid user fetch returns exact bytes + immutable private cache header.
    ok = c.get(f"/api/arena/assets/{digest}", headers={"X-HG-Token": "user-tok"})
    assert ok.status_code == 200 and ok.content == blob
    assert ok.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert ok.headers["content-type"].startswith("model/gltf-binary")

    # Unmanifested valid hash -> 404.
    other = "0" * 64
    assert c.get(f"/api/arena/assets/{other}", headers={"X-HG-Token": "user-tok"}).status_code == 404

    # Invalid digest format / traversal -> 400.
    for bad in ("not-a-hash", "ABCDEF" + "0" * 58, "../secret"):
        r = c.get(f"/api/arena/assets/{bad}", headers={"X-HG-Token": "user-tok"})
        assert r.status_code in (400, 404)

    # Tampered file on disk -> 500 integrity failure.
    (assets_dir / f"{digest}.glb").write_bytes(b"corrupted")
    assert c.get(f"/api/arena/assets/{digest}", headers={"X-HG-Token": "user-tok"}).status_code == 500


def test_missing_auth_guards_fail_closed_and_create_app_serves_hashed_assets(tmp_path: Path):
    from scaffold.coordinator.server import create_app

    # Standalone router without check_origin/check_token fails closed with 503.
    bare_app = FastAPI()
    bare_app.include_router(build_router({
        "require_user_actor": lambda _r, _m: None,
        "is_guest": lambda: False,
        "is_stopped": lambda: False,
        "read_json": lambda _r, **_k: None,
        "publish": lambda _e: None,
        "voice_ctrl": None,
        "voice_stop": lambda: None,
    }))
    assert TestClient(bare_app).get(f"/api/arena/assets/{'a' * 64}").status_code == 503

    # Full create_app wiring serves arena-assets alongside html_path.
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>arena-e2e</title>", encoding="utf-8")
    assets_dir = tmp_path / "arena-assets"
    assets_dir.mkdir()
    blob = b"real-create-app-arena-asset"
    digest = hashlib.sha256(blob).hexdigest()
    fname = f"{digest}.glb"
    (assets_dir / fname).write_bytes(blob)
    (assets_dir / "arena-assets.manifest.json").write_text(
        json.dumps({"schema": "hexgenie.arena_assets.v1", "assets": {digest: {"filename": fname, "content_type": "model/gltf-binary", "bytes": len(blob)}}}),
        encoding="utf-8",
    )
    app = create_app(tmp_path / "state", token="u-tok-arena", hive_token="h-tok-arena", html_path=html, use_dbos=False)
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert c.get(f"/api/arena/assets/{digest}").status_code == 401
        assert c.get(f"/api/arena/assets/{digest}", headers={"X-HG-Token": "h-tok-arena"}).status_code == 403
        assert c.get(f"/api/arena/assets/{digest}", headers={"X-HG-Token": "u-tok-arena", "Origin": "http://evil.example"}).status_code == 403
        ok = c.get(f"/api/arena/assets/{digest}", headers={"X-HG-Token": "u-tok-arena"})
        assert ok.status_code == 200 and ok.content == blob


def test_symlink_manifest_and_assets_dir_refused_before_resolve(tmp_path: Path, monkeypatch):
    import stat as _stat

    c, assets_dir, digest, _blob = _make_client(tmp_path)
    orig_lstat = os.lstat

    def _fake_lstat_manifest(p, *args, **kwargs):
        st = orig_lstat(p, *args, **kwargs)
        if Path(p).name == "arena-assets.manifest.json":
            class _SymStat:
                st_mode = _stat.S_IFLNK | 0o777
                st_file_attributes = 0
            return _SymStat()
        return st

    monkeypatch.setattr(os, "lstat", _fake_lstat_manifest)
    r_man = c.get(f"/api/arena/assets/{digest}", headers={"X-HG-Token": "user-tok"})
    assert r_man.status_code == 403

    def _fake_lstat_dir(p, *args, **kwargs):
        st = orig_lstat(p, *args, **kwargs)
        if Path(p) == assets_dir:
            class _DirLinkStat:
                st_mode = _stat.S_IFLNK | 0o777
                st_file_attributes = 0
            return _DirLinkStat()
        return st

    monkeypatch.setattr(os, "lstat", _fake_lstat_dir)
    r_dir = c.get(f"/api/arena/assets/{digest}", headers={"X-HG-Token": "user-tok"})
    assert r_dir.status_code == 403

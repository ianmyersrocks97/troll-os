"""Tests for Focus 16 Wave 1 — Lane 3: Local 3D Pipeline and FastAPI routes."""
from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import types

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image
import pytest
import trimesh

from scaffold.adapters_factory import f16_3d_pipeline as p3d
from scaffold.adapters_factory.f15_photo_v2 import ProtectedPhotoError
from scaffold.adapters_factory.f16_3d_pipeline import (
    ALLOW_4DANYONE_EXECUTION,
    CHARTER_SECTION,
    DATA_CLASS_MAX,
    FOUR_D_ANYONE_CODE_LICENSE,
    FOUR_D_ANYONE_PINNED_COMMIT,
    FourDAnyoneConnector,
    HANDSFREE_LEVEL,
    MAX_LOD_LEVELS,
    MAX_MANIFEST_DEPTH,
    MAX_MESH_FILE_BYTES,
    OfflineWeightsMissingError,
    Pipeline3DError,
    REGISTRY_ENTRY,
    SIMFOUNDRY_LICENSE,
    SIMFOUNDRY_PINNED_COMMIT,
    SUPPORTED_MESH_EXTS,
    SimFoundryConnector,
    TRIPOSR_LICENSE,
    TRIPOSR_PINNED_COMMIT,
    TripoSRConnector,
    VALID_RIG_PRESETS,
    WeightsLicenseGateError,
    build_rig_plan,
    generate_lod_chain,
    pipeline3d_status,
    validate_mesh_watertight,
)
from scaffold.adapters_factory.media_3d import BLENDER_REQUIRED_FLAGS, sha256_file
from scaffold.coordinator import routes_f16_3d

PINNED_MEDIA_3D_SHA256 = "82bd3fee20bfbb3d5d584a83eedfcd4658395dfb0bdec58908c306c17d35b99d"


def _save_box_stl(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    mesh = trimesh.creation.box(extents=[2.0, 3.0, 4.0])
    mesh.export(str(path))
    return path


def _save_open_box_stl(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    mesh = trimesh.creation.box(extents=[2.0, 3.0, 4.0])
    mask = np.arange(len(mesh.faces)) != 0
    mesh.update_faces(mask)
    mesh.export(str(path))
    return path


def _save_sphere_stl(path: Path, subdivisions: int = 3) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    mesh = trimesh.creation.icosphere(subdivisions=subdivisions, radius=1.5)
    mesh.export(str(path))
    return path


def _save_png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.fromarray(np.full((16, 16, 3), 128, dtype=np.uint8), mode="RGB")
    img.save(path)
    img.close()
    return path


def _make_test_app(
    workspace_root: Path,
    *,
    token: str = "secret-tok",
    origin: str = "http://localhost:8765",
    stopped: bool = False,
    guest: bool = False,
    triposr_models_dir: Path | None = None,
) -> tuple[FastAPI, dict[str, bool]]:
    state = {"stopped": stopped, "guest": guest}

    def check_origin(request: Request) -> None:
        if request.headers.get("origin") != origin:
            raise HTTPException(status_code=403, detail="invalid origin")

    def check_token(request: Request) -> None:
        if request.headers.get("x-token") != token:
            raise HTTPException(status_code=401, detail="invalid token")

    def require_user_actor(request: Request, detail: str) -> None:
        if request.headers.get("x-actor", "user") != "user":
            raise HTTPException(status_code=403, detail=detail)

    ctx: dict[str, object] = {
        "workspace_root": lambda: workspace_root,
        "check_origin": check_origin,
        "check_token": check_token,
        "require_user_actor": require_user_actor,
        "is_guest": lambda: state["guest"],
        "is_stopped": lambda: state["stopped"],
    }
    if triposr_models_dir is not None:
        ctx["triposr_models_dir"] = triposr_models_dir

    app = FastAPI()
    app.include_router(routes_f16_3d.build_router(ctx))
    return app, state


def _headers(*, token: str = "secret-tok", origin: str = "http://localhost:8765", actor: str = "user") -> dict[str, str]:
    return {"origin": origin, "x-token": token, "x-actor": actor}


# ---------------------------------------------------------------------------
# Integrity & non-test forbidden literal guard
# ---------------------------------------------------------------------------

def test_media_3d_sha256_pinned() -> None:
    media_3d_path = Path(__file__).with_name("media_3d.py")
    assert sha256_file(media_3d_path) == PINNED_MEDIA_3D_SHA256


def test_no_forbidden_literals_in_f16_modules() -> None:
    forbidden = (
        "AG" + "PL",
        "Aff" + "ero",
        "mel" + "low",
        "-----BEGIN " + "PRIVATE KEY-----",
        "-----BEGIN RSA " + "PRIVATE KEY-----",
    )
    repo_root = Path(__file__).resolve().parents[2]
    targets = [
        repo_root / "scaffold" / "adapters_factory" / "f16_3d_pipeline.py",
        repo_root / "scaffold" / "coordinator" / "routes_f16_3d.py",
    ]
    for path in targets:
        text = path.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in text, f"Forbidden literal found in {path.name}: {token!r}"


# ---------------------------------------------------------------------------
# Mesh watertightness validation
# ---------------------------------------------------------------------------

def test_validate_mesh_watertight_box(tmp_path: Path) -> None:
    box_path = _save_box_stl(tmp_path / "box.stl")
    res = validate_mesh_watertight(box_path, tmp_path)
    assert res["ok"] is True
    assert res["path"] == str(box_path.resolve())
    assert res["sha256"] == sha256_file(box_path)
    assert res["vertices"] == 8
    assert res["faces"] == 12
    assert res["is_watertight"] is True
    assert res["is_winding_consistent"] is True
    assert res["euler_number"] == 2
    assert res["degenerate_faces"] == 0
    assert res["volume"] == pytest.approx(24.0, rel=1e-5)
    assert res["extents"] == pytest.approx([2.0, 3.0, 4.0], rel=1e-5)
    assert res["manifold_valid"] is True
    assert isinstance(res["manifold_status"], str)


def test_validate_mesh_watertight_broken_open_mesh(tmp_path: Path) -> None:
    open_path = _save_open_box_stl(tmp_path / "open_box.stl")
    res = validate_mesh_watertight(open_path, tmp_path)
    assert res["ok"] is True
    assert res["faces"] == 11
    assert res["is_watertight"] is False
    assert res["volume"] is None
    assert res["manifold_valid"] is False
    assert res["manifold_status"]


def test_validate_mesh_rejects_bad_extension(tmp_path: Path) -> None:
    bad = tmp_path / "bad.txt"
    bad.write_text("not a mesh", encoding="utf-8")
    with pytest.raises(Pipeline3DError, match="unsupported mesh extension"):
        validate_mesh_watertight(bad, tmp_path)


# ---------------------------------------------------------------------------
# LOD chain generation
# ---------------------------------------------------------------------------

def test_generate_lod_chain_default_sphere_monotonic(tmp_path: Path) -> None:
    src = _save_sphere_stl(tmp_path / "sphere.stl", subdivisions=3)
    src_sha = sha256_file(src)
    dst_dir = tmp_path / "lods"

    res = generate_lod_chain(src, dst_dir, tmp_path)
    assert res["ok"] is True
    assert res["source_sha256"] == src_sha
    assert res["source_unchanged"] is True
    assert sha256_file(src) == src_sha
    assert len(res["levels"]) == 3

    face_counts = [lvl["faces"] for lvl in res["levels"]]
    assert face_counts[0] == 1280
    assert face_counts[0] >= face_counts[1] >= face_counts[2]
    assert face_counts[2] < face_counts[0]

    for idx, lvl in enumerate(res["levels"]):
        assert lvl["level"] == idx
        out_p = Path(lvl["path"])
        assert out_p.is_file()
        assert lvl["sha256"] == sha256_file(out_p)
        reloaded = trimesh.load(str(out_p), force="mesh")
        assert len(reloaded.faces) == lvl["faces"]


@pytest.mark.parametrize("ext", [".stl", ".obj", ".glb", ".ply"])
def test_generate_lod_chain_export_formats(tmp_path: Path, ext: str) -> None:
    src = _save_box_stl(tmp_path / "box.stl")
    res = generate_lod_chain(src, tmp_path / f"out_{ext.lstrip('.')}", tmp_path, ratios=[1.0, 0.5], export_ext=ext)
    assert res["ok"] is True
    assert res["source_unchanged"] is True
    assert len(res["levels"]) == 2
    assert res["levels"][0]["faces"] >= res["levels"][1]["faces"]
    for lvl in res["levels"]:
        p = Path(lvl["path"])
        assert p.suffix == ext
        assert p.is_file() and p.stat().st_size > 0


@pytest.mark.parametrize(
    "bad_ratios",
    [
        [],
        [1.0, 0.8, 0.6, 0.4, 0.2, 0.1],
        [True],
        [False, 0.5],
        [0.05],
        [0.0],
        [-0.25],
        [1.01],
        [float("nan")],
        [float("inf")],
        ["0.5"],
        "0.5",
    ],
)
def test_generate_lod_chain_rejects_invalid_ratios(tmp_path: Path, bad_ratios: object) -> None:
    src = _save_box_stl(tmp_path / "box.stl")
    with pytest.raises(Pipeline3DError):
        generate_lod_chain(src, tmp_path / "lods", tmp_path, ratios=bad_ratios)  # type: ignore[arg-type]


def test_generate_lod_chain_rejects_unsupported_export_ext(tmp_path: Path) -> None:
    src = _save_box_stl(tmp_path / "box.stl")
    with pytest.raises(Pipeline3DError, match="unsupported export_ext"):
        generate_lod_chain(src, tmp_path / "lods", tmp_path, export_ext=".exe")


def test_generate_lod_chain_use_blender_delegates_to_media_3d(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = _save_box_stl(tmp_path / "box.stl")
    dst_dir = tmp_path / "blods"
    calls: list[dict[str, object]] = []

    def fake_run_blender(script_body: str, payload: dict[str, object], **kwargs: object) -> dict[str, object]:
        calls.append({"script": script_body, "payload": payload})
        outputs = []
        for lvl in payload["levels"]:  # type: ignore[index]
            out_p = Path(lvl["out_path"])
            out_p.parent.mkdir(parents=True, exist_ok=True)
            trimesh.creation.box().export(str(out_p))
            outputs.append({
                "level": lvl["level"],
                "target_ratio": lvl["ratio"],
                "path": str(out_p),
                "vertices": 8,
                "faces": 12,
            })
        return {"outputs": outputs}

    monkeypatch.setattr(p3d, "_run_blender_script", fake_run_blender)
    res = generate_lod_chain(src, dst_dir, tmp_path, ratios=[1.0, 0.5], use_blender=True)
    assert res["ok"] is True
    assert res["decimation_methods"] == ["blender_decimate"]
    assert len(calls) == 1
    assert len(res["levels"]) == 2


# ---------------------------------------------------------------------------
# Rig plan builder
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("preset", VALID_RIG_PRESETS)
def test_build_rig_plan_all_presets(tmp_path: Path, preset: str) -> None:
    src = _save_box_stl(tmp_path / "prop.stl")
    plan = build_rig_plan(src, preset, tmp_path)
    assert plan["ok"] is True
    assert plan["rig_preset"] == preset
    assert plan["executed"] is False
    assert plan["bone_count"] == len(plan["bones"]) > 0
    assert plan["bones"][0]["parent"] is None
    for flag in BLENDER_REQUIRED_FLAGS:
        assert flag in plan["blender_command_preview"]

    bmin = np.asarray(plan["bounds"][0], dtype=np.float64)
    bmax = np.asarray(plan["bounds"][1], dtype=np.float64)
    for bone in plan["bones"]:
        for key in ("head", "tail"):
            pt = np.asarray(bone[key], dtype=np.float64)
            assert np.all(pt >= bmin - 1e-5)
            assert np.all(pt <= bmax + 1e-5)


def test_build_rig_plan_rejects_invalid_preset(tmp_path: Path) -> None:
    src = _save_box_stl(tmp_path / "prop.stl")
    with pytest.raises(Pipeline3DError, match="invalid rig_preset"):
        build_rig_plan(src, "dragon", tmp_path)


# ---------------------------------------------------------------------------
# Path confinement hardening
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bad_rel",
    [
        "../outside.stl",
        r"sub\..\..\outside.stl",
        r"\\server\share\mesh.stl",
        r"\\?\C:\temp\mesh.stl",
        "box.stl:ads",
        "CON.stl",
        "NUL.obj",
        "COM1.ply",
        "LPT\u00b9.stl",
        "box.stl.",
        "box.stl ",
        "MESH~1.STL",
        "box\u202e.stl",
        "box\u200b.stl",
    ],
)
def test_path_confinement_rejections(tmp_path: Path, bad_rel: str) -> None:
    with pytest.raises(Pipeline3DError):
        validate_mesh_watertight(bad_rel, tmp_path)


def test_hardlink_read_and_write_refused(tmp_path: Path) -> None:
    src = _save_box_stl(tmp_path / "orig.stl")
    hl = tmp_path / "hardlink.stl"
    os.link(src, hl)

    with pytest.raises(Pipeline3DError, match="hardlink"):
        validate_mesh_watertight(hl, tmp_path)

    plain = _save_box_stl(tmp_path / "plain.stl")
    dst_dir = tmp_path / "out_hl"
    dst_dir.mkdir()
    target = dst_dir / "plain_lod0.stl"
    target.write_bytes(b"seed")
    sibling = tmp_path / "sibling.stl"
    os.link(target, sibling)

    with pytest.raises(Pipeline3DError, match="hardlink"):
        generate_lod_chain(plain, dst_dir, tmp_path, ratios=[1.0])


def test_junction_refused(tmp_path: Path) -> None:
    real_dir = tmp_path / "real_ext"
    real_dir.mkdir()
    _save_box_stl(real_dir / "box.stl")
    workspace = tmp_path / "ws"
    workspace.mkdir()
    junction = workspace / "junc"

    proc = subprocess.run(
        ["cmd.exe", "/c", "mklink", "/J", str(junction), str(real_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        pytest.skip(f"mklink /J unavailable: {proc.stderr.strip()}")
    try:
        with pytest.raises(Pipeline3DError, match="symlink/junction"):
            validate_mesh_watertight(junction / "box.stl", workspace)
    finally:
        if junction.exists():
            os.rmdir(junction)


def test_protected_root_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = _save_box_stl(tmp_path / "box.stl")
    monkeypatch.setattr(
        "scaffold.adapters_factory.f15_photo_v2.is_protected",
        lambda p: "protected_asset" in str(p),
    )
    protected = tmp_path / "protected_asset.stl"
    protected.write_bytes(src.read_bytes())
    with pytest.raises(ProtectedPhotoError):
        validate_mesh_watertight(protected, tmp_path)


# ---------------------------------------------------------------------------
# TripoSR connector
# ---------------------------------------------------------------------------

def test_triposr_missing_weights_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    img = _save_png(tmp_path / "in.png")
    empty_models = tmp_path / "models_empty"
    empty_models.mkdir()
    entered = []

    @contextlib.contextmanager
    def fake_session(name: str):
        entered.append(name)
        yield {"target_model": name}

    monkeypatch.setattr(p3d.vram_swap, "exclusive_gpu_session", fake_session)
    connector = TripoSRConnector(root=tmp_path / "triposr_fake")
    with pytest.raises(OfflineWeightsMissingError):
        connector.reconstruct(img, tmp_path / "out", tmp_path, models_dir=empty_models)
    assert entered == []


def test_triposr_reconstruct_single_vram_session_and_offline_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    img = _save_png(tmp_path / "subject.png")
    img_sha = sha256_file(img)
    models_dir = tmp_path / "triposr_models"
    models_dir.mkdir()
    weight = models_dir / "model.safetensors"
    weight.write_bytes(b"fake-safetensors-weights")
    weight_sha = sha256_file(weight)

    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-must-not-leak")
    monkeypatch.setenv("ARBITRARY_SECRET_TOKEN", "top-secret-must-not-leak")

    entered: list[str] = []
    recorded_calls: list[dict[str, object]] = []

    @contextlib.contextmanager
    def fake_session(name: str):
        entered.append(name)
        yield {"target_model": name}

    def fake_runner(cmd: list[str], **kwargs: object) -> types.SimpleNamespace:
        recorded_calls.append({"cmd": cmd, "kwargs": kwargs})
        return types.SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(p3d.vram_swap, "exclusive_gpu_session", fake_session)
    connector = TripoSRConnector(root=tmp_path / "triposr_root")
    res = connector.reconstruct(
        img,
        tmp_path / "out_tripo",
        tmp_path,
        models_dir=models_dir,
        expected_sha256=weight_sha,
        runner=fake_runner,
    )

    assert res["ok"] is True
    assert res["auto_download"] is False
    assert res["shell"] is False
    assert res["source_unchanged"] is True
    assert res["image_sha256"] == img_sha
    assert res["weight_sha256"] == weight_sha
    assert sha256_file(img) == img_sha
    assert entered == ["triposr-reconstruct"]
    assert len(recorded_calls) == 1

    cmd = recorded_calls[0]["cmd"]
    assert "--no-remove-bg" in cmd  # type: ignore[operator]
    kwargs = recorded_calls[0]["kwargs"]
    assert kwargs["shell"] is False  # type: ignore[index]
    env = kwargs["env"]  # type: ignore[index]
    assert "NVIDIA_API_KEY" not in env  # type: ignore[operator]
    assert "ARBITRARY_SECRET_TOKEN" not in env  # type: ignore[operator]
    assert env["HF_HUB_OFFLINE"] == "1"  # type: ignore[index]
    assert env["TRANSFORMERS_OFFLINE"] == "1"  # type: ignore[index]
    assert Path(env["TORCH_HOME"]) == models_dir.resolve()  # type: ignore[index]
    assert Path(env["U2NET_HOME"]) == models_dir.resolve()  # type: ignore[index]
    allowed_keys = {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "TEMP",
        "TMP",
        "HOME",
        "USERPROFILE",
        "HF_HUB_OFFLINE",
        "TRANSFORMERS_OFFLINE",
        "TORCH_HOME",
        "U2NET_HOME",
        "HF_HOME",
    }
    assert set(env.keys()).issubset(allowed_keys)  # type: ignore[attr-defined]


def test_triposr_ignores_hardlinked_weights(tmp_path: Path) -> None:
    models_dir = tmp_path / "models_hl"
    models_dir.mkdir()
    w = models_dir / "model.safetensors"
    w.write_bytes(b"weights")
    os.link(w, tmp_path / "other.safetensors")
    info = TripoSRConnector(root=tmp_path / "fake").inspect_installation(models_dir=models_dir)
    assert info["weights_present"] is False


@pytest.mark.parametrize("ext", [".ckpt", ".pt", ".pth", ".bin", ".pkl"])
def test_triposr_rejects_banned_pickle_weight_formats(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    ext: str,
) -> None:
    img = _save_png(tmp_path / "subject.png")
    models_dir = tmp_path / f"models_banned_{ext.lstrip('.')}"
    models_dir.mkdir()
    (models_dir / f"model{ext}").write_bytes(b"pickle-bytes")
    entered: list[str] = []

    @contextlib.contextmanager
    def fake_session(name: str):
        entered.append(name)
        yield {"target_model": name}

    monkeypatch.setattr(p3d.vram_swap, "exclusive_gpu_session", fake_session)
    connector = TripoSRConnector(root=tmp_path / "triposr_root")
    with pytest.raises(WeightsLicenseGateError, match="AGENTS.md"):
        connector.reconstruct(
            img,
            tmp_path / "out_banned",
            tmp_path,
            models_dir=models_dir,
            expected_sha256="a" * 64,
        )
    assert entered == []


def test_triposr_rejects_missing_malformed_or_mismatched_sha256(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    img = _save_png(tmp_path / "subject.png")
    models_dir = tmp_path / "models_sha"
    models_dir.mkdir()
    weight = models_dir / "model.safetensors"
    weight.write_bytes(b"safetensors-data")
    real_sha = sha256_file(weight)
    wrong_sha = ("0" if real_sha[0] != "0" else "1") + real_sha[1:]

    entered: list[str] = []

    @contextlib.contextmanager
    def fake_session(name: str):
        entered.append(name)
        yield {"target_model": name}

    monkeypatch.setattr(p3d.vram_swap, "exclusive_gpu_session", fake_session)
    connector = TripoSRConnector(root=tmp_path / "triposr_root")

    with pytest.raises(Pipeline3DError, match="expected_sha256"):
        connector.reconstruct(img, tmp_path / "out1", tmp_path, models_dir=models_dir)
    with pytest.raises(Pipeline3DError, match="expected_sha256"):
        connector.reconstruct(
            img,
            tmp_path / "out2",
            tmp_path,
            models_dir=models_dir,
            expected_sha256=real_sha.upper(),
        )
    with pytest.raises(Pipeline3DError, match="expected_sha256"):
        connector.reconstruct(
            img,
            tmp_path / "out3",
            tmp_path,
            models_dir=models_dir,
            expected_sha256="deadbeef",
        )
    with pytest.raises(WeightsLicenseGateError, match="SHA-256 mismatch"):
        connector.reconstruct(
            img,
            tmp_path / "out4",
            tmp_path,
            models_dir=models_dir,
            expected_sha256=wrong_sha,
        )
    assert entered == []


# ---------------------------------------------------------------------------
# Wave 3 Rev 1 security regressions (I1, I3, B1, B2, I4, M5)
# ---------------------------------------------------------------------------

def _write_minimal_gltf_and_bin(
    gltf_path: Path,
    *,
    buffer_uri: str,
    bin_path: Path | None = None,
    image_uri: str | None = None,
) -> Path:
    verts = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
    idxs = np.array([0, 1, 2], dtype=np.uint16)
    v_bytes = verts.tobytes()
    i_bytes = idxs.tobytes()
    buf_bytes = v_bytes + i_bytes
    if bin_path is not None:
        bin_path.parent.mkdir(parents=True, exist_ok=True)
        bin_path.write_bytes(buf_bytes)

    doc: dict[str, object] = {
        "asset": {"version": "2.0"},
        "buffers": [{"uri": buffer_uri, "byteLength": len(buf_bytes)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(v_bytes), "target": 34962},
            {"buffer": 0, "byteOffset": len(v_bytes), "byteLength": len(i_bytes), "target": 34963},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": 3,
                "type": "VEC3",
                "min": [0.0, 0.0, 0.0],
                "max": [1.0, 1.0, 0.0],
            },
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    if image_uri is not None:
        doc["images"] = [{"uri": image_uri}]
    gltf_path.parent.mkdir(parents=True, exist_ok=True)
    gltf_path.write_text(json.dumps(doc), encoding="utf-8")
    return gltf_path


def _write_hostile_glb(glb_path: Path, doc: dict[str, object]) -> Path:
    json_bytes = json.dumps(doc).encode("utf-8")
    pad = (4 - (len(json_bytes) % 4)) % 4
    json_bytes += b" " * pad
    total_len = 12 + 8 + len(json_bytes)
    header = struct.pack("<5I", 0x46546C67, 2, total_len, len(json_bytes), 0x4E4F534A)
    glb_path.parent.mkdir(parents=True, exist_ok=True)
    glb_path.write_bytes(header + json_bytes)
    return glb_path


def test_i3_oversized_mesh_rejected_before_trimesh_load(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    box = _save_box_stl(tmp_path / "big.stl")
    monkeypatch.setattr(p3d, "MAX_MESH_FILE_BYTES", 32)

    def fail_if_called(*args: object, **kwargs: object) -> None:
        raise AssertionError("trimesh.load must not be called for oversized mesh")

    monkeypatch.setattr(p3d.trimesh, "load", fail_if_called)
    with pytest.raises(Pipeline3DError, match="byte limit"):
        validate_mesh_watertight(box, tmp_path)


def test_i3_oversized_gltf_sidecar_rejected_before_trimesh_load(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "ws"
    gltf = _write_minimal_gltf_and_bin(
        ws / "big_sidecar.gltf",
        buffer_uri="big.bin",
        bin_path=ws / "big.bin",
    )
    gltf_size = gltf.stat().st_size
    monkeypatch.setattr(p3d, "MAX_MESH_FILE_BYTES", gltf_size + 10)
    (ws / "big.bin").write_bytes(b"\x00" * (gltf_size + 50))

    def fail_if_called(*args: object, **kwargs: object) -> None:
        raise AssertionError("trimesh.load must not be called for oversized sidecar")

    monkeypatch.setattr(p3d.trimesh, "load", fail_if_called)
    with pytest.raises(Pipeline3DError, match="byte limit"):
        validate_mesh_watertight(gltf, ws)


def test_i1_gltf_hardlinked_sidecar_refused(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"\x00" * 48)
    hl_bin = ws / "hl.bin"
    os.link(outside, hl_bin)
    gltf = _write_minimal_gltf_and_bin(ws / "hl.gltf", buffer_uri="hl.bin", bin_path=None)

    with pytest.raises(Pipeline3DError, match="hardlink"):
        validate_mesh_watertight(gltf, ws)


@pytest.mark.parametrize(
    "bad_uri",
    [
        "../outside.bin",
        "file:///C:/Windows/win.ini",
        "https://evil.example/evil.bin",
        r"C:\Windows\System32\drivers\etc\hosts",
        r"\\server\share\evil.bin",
        "sub/../../outside.bin",
        "foo%2e%2e/outside.bin",
    ],
)
def test_i1_gltf_and_glb_reject_external_uris(tmp_path: Path, bad_uri: str) -> None:
    ws = tmp_path / "ws"
    gltf = _write_minimal_gltf_and_bin(ws / "bad.gltf", buffer_uri=bad_uri, bin_path=None)
    with pytest.raises(Pipeline3DError):
        validate_mesh_watertight(gltf, ws)

    glb = _write_hostile_glb(
        ws / "bad.glb",
        {"asset": {"version": "2.0"}, "images": [{"uri": bad_uri}]},
    )
    with pytest.raises(Pipeline3DError):
        validate_mesh_watertight(glb, ws)


def test_i1_gltf_data_uri_exceeding_cap_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "ws"
    payload = base64.b64encode(b"\x01" * 2048).decode("ascii")
    data_uri = f"data:application/octet-stream;base64,{payload}"
    gltf = _write_minimal_gltf_and_bin(ws / "data.gltf", buffer_uri=data_uri, bin_path=None)
    monkeypatch.setattr(p3d, "MAX_MESH_FILE_BYTES", len(gltf.read_bytes()) - 10)
    with pytest.raises(Pipeline3DError, match="byte limit"):
        validate_mesh_watertight(gltf, ws)


def test_i1_obj_strips_mtllib_and_never_reads_external_mtl(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    outside_mtl = tmp_path / "secret.mtl"
    outside_mtl.write_text("newmtl s\nmap_Kd secret.png\n", encoding="utf-8")
    obj = ws / "tri.obj"
    obj.write_text(
        "mtllib ../secret.mtl\n"
        "usemtl s\n"
        "v 0 0 0\n"
        "v 1 0 0\n"
        "v 0 1 0\n"
        "f 1 2 3\n",
        encoding="utf-8",
    )
    res = validate_mesh_watertight(obj, ws)
    assert res["ok"] is True
    assert res["vertices"] == 3
    assert res["faces"] == 1

    # Confirm the sanitized OBJ helper drops mtllib/usemtl completely.
    stripped = p3d._strip_obj_material_directives(obj.read_bytes()).decode("utf-8")
    assert "mtllib" not in stripped.lower()
    assert "usemtl" not in stripped.lower()


def test_b1_hostile_gltf_with_outside_image_refused_for_blender(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    outside_png = tmp_path / "secret_marker.png"
    _save_png(outside_png)
    outside_marker = b"SECRET_EXTERNAL_PNG_BYTES_MARKER"
    outside_png.write_bytes(outside_png.read_bytes() + outside_marker)

    tex_gltf = _write_minimal_gltf_and_bin(
        ws / "tex.gltf",
        buffer_uri="tex.bin",
        bin_path=ws / "tex.bin",
        image_uri="../secret_marker.png",
    )
    with pytest.raises(Pipeline3DError):
        generate_lod_chain(tex_gltf, ws / "out_b1", ws, ratios=[1.0], export_ext=".glb", use_blender=True)


def test_b1_blender_receives_only_staged_sanitized_stl_and_cleans_up(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "ws"
    ok_gltf = _write_minimal_gltf_and_bin(ws / "ok.gltf", buffer_uri="ok.bin", bin_path=ws / "ok.bin")
    dst_dir = ws / "b1_out"
    seen: list[dict[str, object]] = []

    def fake_run_blender(script_body: str, payload: dict[str, object], **kwargs: object) -> dict[str, object]:
        staged_path = Path(str(payload["src_path"]))
        assert staged_path.is_file()
        assert staged_path.suffix == ".stl"
        assert "_blender_sanitized_in_" in staged_path.name
        assert staged_path != ok_gltf
        assert staged_path.is_relative_to(dst_dir.resolve())
        seen.append({"payload": payload, "staged_path": staged_path})
        outputs = []
        for lvl in payload["levels"]:  # type: ignore[index]
            out_p = Path(lvl["out_path"])
            out_p.parent.mkdir(parents=True, exist_ok=True)
            trimesh.load(str(staged_path), force="mesh").export(str(out_p))
            outputs.append({
                "level": lvl["level"],
                "target_ratio": lvl["ratio"],
                "path": str(out_p),
                "vertices": 3,
                "faces": 1,
            })
        return {"outputs": outputs}

    monkeypatch.setattr(p3d, "_run_blender_script", fake_run_blender)
    res = generate_lod_chain(ok_gltf, dst_dir, ws, ratios=[1.0], export_ext=".glb", use_blender=True)
    assert res["ok"] is True
    assert res["source_unchanged"] is True
    assert len(seen) == 1
    assert seen[0]["payload"]["src_ext"] == ".stl"  # type: ignore[index]
    assert not Path(seen[0]["staged_path"]).exists()  # type: ignore[arg-type]

    # Direct check of the staging helper itself (works even when Blender binary is absent).
    mesh = trimesh.creation.box()
    staged = p3d._stage_sanitized_stl_for_blender(mesh, dst_dir, ws.resolve())
    try:
        assert staged.is_file() and staged.suffix == ".stl"
        assert staged.is_relative_to(dst_dir.resolve())
        reloaded = trimesh.load(str(staged), force="mesh")
        assert len(reloaded.faces) == 12
    finally:
        staged.unlink(missing_ok=True)


def test_m5_simfoundry_rejects_deep_nesting_without_recursion_error() -> None:
    nested: dict[str, object] = {"leaf": "ok"}
    for _ in range(500):
        nested = {"child": nested}
    manifest = {
        "objects": [{"name": "cube", "mass": 1.0}],
        "extra": nested,
    }
    assert MAX_MANIFEST_DEPTH == 16
    with pytest.raises(Pipeline3DError, match="MAX_MANIFEST_DEPTH"):
        SimFoundryConnector().validate_scene_manifest(manifest)


@pytest.mark.parametrize(
    "bad_mesh_path",
    [
        "C:/Windows/foo.obj",
        r"C:\Windows\foo.obj",
        "C:foo.obj",
        "/etc/passwd",
        r"\\server\share\a.stl",
        "assets/a.stl:ads",
        "assets/a\u202e.stl",
        "assets/a\u200b.stl",
        "assets/a\x00.stl",
        "file:///a.stl",
        "assets/%2e%2e/a.stl",
        "assets/a.stl?x=1",
    ],
)
def test_m5_simfoundry_rejects_unsafe_mesh_paths(bad_mesh_path: str) -> None:
    manifest = {"objects": [{"name": "cube", "mass": 1.0, "mesh_path": bad_mesh_path}]}
    with pytest.raises(Pipeline3DError):
        SimFoundryConnector().validate_scene_manifest(manifest)


def test_routes_f16_3d_triposr_banned_pickle_returns_403(tmp_path: Path) -> None:
    img = _save_png(tmp_path / "in.png")
    models_dir = tmp_path / "srv_models_ckpt"
    models_dir.mkdir()
    (models_dir / "model.ckpt").write_bytes(b"pickle")
    app, _ = _make_test_app(tmp_path, triposr_models_dir=models_dir)
    client = TestClient(app)

    resp = client.post(
        "/api/f16/3d/triposr/reconstruct",
        json={"image_path": str(img), "output_dir": str(tmp_path / "t_out"), "expected_sha256": "a" * 64},
        headers=_headers(),
    )
    assert resp.status_code == 403
    assert "AGENTS.md" in resp.json()["detail"]


def test_routes_f16_3d_triposr_forwards_expected_sha256(tmp_path: Path) -> None:
    img = _save_png(tmp_path / "in.png")
    models_dir = tmp_path / "srv_models_st"
    models_dir.mkdir()
    weight = models_dir / "model.safetensors"
    weight.write_bytes(b"safetensors")
    wrong_sha = "0" * 64
    app, _ = _make_test_app(tmp_path, triposr_models_dir=models_dir)
    client = TestClient(app)

    resp_missing_sha = client.post(
        "/api/f16/3d/triposr/reconstruct",
        json={"image_path": str(img), "output_dir": str(tmp_path / "t_out")},
        headers=_headers(),
    )
    assert resp_missing_sha.status_code == 400

    resp_wrong_sha = client.post(
        "/api/f16/3d/triposr/reconstruct",
        json={"image_path": str(img), "output_dir": str(tmp_path / "t_out"), "expected_sha256": wrong_sha},
        headers=_headers(),
    )
    assert resp_wrong_sha.status_code == 403
    assert "SHA-256 mismatch" in resp_wrong_sha.json()["detail"]


# ---------------------------------------------------------------------------
# SimFoundry connector
# ---------------------------------------------------------------------------

def test_simfoundry_validate_manifest_valid() -> None:
    conn = SimFoundryConnector()
    res = conn.validate_scene_manifest({
        "gravity": [0.0, 0.0, -9.81],
        "timestep": 0.004,
        "objects": [
            {
                "name": "cube_1",
                "mass": 2.5,
                "friction": 0.6,
                "restitution": 0.2,
                "pose": {"position": [0.0, 0.0, 1.0], "orientation": [0.0, 0.0, 0.0, 1.0]},
                "mesh_path": "assets/cube.stl",
            }
        ],
    })
    assert res["ok"] is True
    assert res["object_count"] == 1
    assert res["network_calls"] == 0
    assert res["shell"] is False
    assert res["license"] == SIMFOUNDRY_LICENSE
    assert res["pinned_commit"] == SIMFOUNDRY_PINNED_COMMIT


@pytest.mark.parametrize(
    "bad_manifest",
    [
        {"objects": []},
        {"objects": [{"name": "a", "mass": -1.0}]},
        {"objects": [{"name": "a", "mass": 0.0}]},
        {"objects": [{"name": "a", "mass": True}]},
        {"objects": [{"name": "a", "mass": 1.0, "mesh_path": "https://evil.example/a.stl"}]},
        {"objects": [{"name": "a", "mass": 1.0, "mesh_path": "http://127.0.0.1/a.stl"}]},
        {"objects": [{"name": "a", "mass": 1.0, "mesh_path": "s3://bucket/a.stl"}]},
        {"objects": [{"name": "a", "mass": 1.0, "mesh_path": "../escape.stl"}]},
        {"objects": [{"name": "a", "mass": 1.0, "friction": -0.1}]},
        {"objects": [{"name": "a", "mass": 1.0, "restitution": 1.5}]},
        {"objects": [{"name": "a", "mass": 1.0}, {"name": "a", "mass": 2.0}]},
        {"objects": [{"name": "a", "mass": 1.0, "pose": [0, 0, 0, 0, 0, 0, 0]}]},
        {"objects": [{"name": f"o{i}", "mass": 1.0} for i in range(129)]},
    ],
)
def test_simfoundry_validate_manifest_rejections(bad_manifest: dict[str, object]) -> None:
    with pytest.raises(Pipeline3DError):
        SimFoundryConnector().validate_scene_manifest(bad_manifest)


# ---------------------------------------------------------------------------
# 4DAnyone license gate
# ---------------------------------------------------------------------------

def test_four_d_anyone_license_gate_always_blocks(tmp_path: Path) -> None:
    assert ALLOW_4DANYONE_EXECUTION is False
    conn = FourDAnyoneConnector()
    info = conn.inspect_installation()
    assert info["code_license"] == FOUR_D_ANYONE_CODE_LICENSE == "Apache-2.0"
    assert info["pinned_commit"] == FOUR_D_ANYONE_PINNED_COMMIT == "f7da3ae"
    assert info["weights_license_cleared"] is False
    assert info["available"] is False
    joined = "\n".join(info["license_block_reasons"])
    for marker in ("GVHMR", "Sapiens2", "SAM 3D Body", "SMPL-X", "DNA-Rendering"):
        assert marker in joined

    with pytest.raises(WeightsLicenseGateError):
        conn.run(tmp_path / "v.mp4", tmp_path / "out", tmp_path, weights_license_cleared=False)
    with pytest.raises(WeightsLicenseGateError):
        conn.run(tmp_path / "v.mp4", tmp_path / "out", tmp_path, weights_license_cleared=True)


# ---------------------------------------------------------------------------
# Status & FastAPI routes
# ---------------------------------------------------------------------------

def test_pipeline3d_status_metadata(tmp_path: Path) -> None:
    st = pipeline3d_status(tmp_path)
    assert st["ok"] is True
    assert st["tool"] == "f16_3d"
    assert st["trimesh_available"] is True
    assert st["manifold3d_available"] is True
    assert st["supported_mesh_exts"] == list(SUPPORTED_MESH_EXTS)
    assert st["rig_presets"] == list(VALID_RIG_PRESETS)
    assert st["paid_usd"] == 0.0
    assert st["charter_section"] == CHARTER_SECTION
    assert st["handsfree_level"] == HANDSFREE_LEVEL
    assert st["data_class_max"] == DATA_CLASS_MAX
    assert st["registry_entry"] == REGISTRY_ENTRY
    assert st["triposr"]["license"] == TRIPOSR_LICENSE
    assert st["triposr"]["pinned_commit"] == TRIPOSR_PINNED_COMMIT
    assert st["simfoundry"]["license"] == SIMFOUNDRY_LICENSE
    assert st["four_d_anyone"]["weights_license_cleared"] is False


def test_routes_f16_3d_auth_and_guards(tmp_path: Path) -> None:
    box = _save_box_stl(tmp_path / "box.stl")
    sphere = _save_sphere_stl(tmp_path / "sphere.stl", subdivisions=2)
    img = _save_png(tmp_path / "in.png")
    empty_models = tmp_path / "srv_models"
    empty_models.mkdir()

    app, state = _make_test_app(tmp_path, triposr_models_dir=empty_models)
    client = TestClient(app)

    # Auth enforcement
    assert client.get("/api/f16/3d/status").status_code == 403
    assert client.get("/api/f16/3d/status", headers=_headers(token="wrong")).status_code == 401
    r_status = client.get("/api/f16/3d/status", headers=_headers())
    assert r_status.status_code == 200
    assert r_status.json()["paid_usd"] == 0.0

    # Read-only validate-mesh
    r_val = client.post("/api/f16/3d/validate-mesh", json={"path": str(box)}, headers=_headers())
    assert r_val.status_code == 200
    assert r_val.json()["is_watertight"] is True
    assert client.post("/api/f16/3d/validate-mesh", json={"path": "../bad.stl"}, headers=_headers()).status_code == 400

    # Mutating route success
    r_lod = client.post(
        "/api/f16/3d/lod",
        json={"src_path": str(sphere), "dst_dir": str(tmp_path / "api_lods"), "ratios": [1.0, 0.5]},
        headers=_headers(),
    )
    assert r_lod.status_code == 200
    assert r_lod.json()["source_unchanged"] is True

    r_rig = client.post(
        "/api/f16/3d/rig-plan",
        json={"mesh_path": str(box), "rig_preset": "turntable"},
        headers=_headers(),
    )
    assert r_rig.status_code == 200
    assert r_rig.json()["executed"] is False

    # TripoSR: caller models_dir override refused (403); missing server weights -> 404
    r_override = client.post(
        "/api/f16/3d/triposr/reconstruct",
        json={"image_path": str(img), "output_dir": str(tmp_path / "t_out"), "models_dir": str(tmp_path)},
        headers=_headers(),
    )
    assert r_override.status_code == 403
    r_missing = client.post(
        "/api/f16/3d/triposr/reconstruct",
        json={"image_path": str(img), "output_dir": str(tmp_path / "t_out")},
        headers=_headers(),
    )
    assert r_missing.status_code == 404

    # 4DAnyone: ALWAYS 403 even if caller claims weights_license_cleared=True
    r_4d = client.post(
        "/api/f16/3d/4danyone/run",
        json={"video_path": "a.mp4", "output_dir": "out", "weights_license_cleared": True},
        headers=_headers(),
    )
    assert r_4d.status_code == 403

    # M3 non-user actor refused (403)
    assert client.post(
        "/api/f16/3d/rig-plan",
        json={"mesh_path": str(box), "rig_preset": "biped"},
        headers=_headers(actor="agent"),
    ).status_code == 403

    # Guest mode refused (403)
    state["guest"] = True
    assert client.post(
        "/api/f16/3d/rig-plan",
        json={"mesh_path": str(box), "rig_preset": "biped"},
        headers=_headers(),
    ).status_code == 403
    state["guest"] = False

    # STOP latched refused (423)
    state["stopped"] = True
    assert client.post(
        "/api/f16/3d/lod",
        json={"src_path": str(sphere), "dst_dir": str(tmp_path / "stopped_lods")},
        headers=_headers(),
    ).status_code == 423
    assert client.post(
        "/api/f16/3d/rig-plan",
        json={"mesh_path": str(box), "rig_preset": "biped"},
        headers=_headers(),
    ).status_code == 423
    assert client.post(
        "/api/f16/3d/triposr/reconstruct",
        json={"image_path": str(img), "output_dir": str(tmp_path / "t_out")},
        headers=_headers(),
    ).status_code == 423
    assert client.post(
        "/api/f16/3d/4danyone/run",
        json={"video_path": "a.mp4", "output_dir": "out"},
        headers=_headers(),
    ).status_code == 423

"""Tests for Focus 15 Wave 1 — Lane 1: Photo Studio v2 and FastAPI routes."""
from __future__ import annotations

import asyncio
import hashlib
import os
from pathlib import Path
import threading
import types

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image
import pytest

from scaffold.adapters_factory import f15_photo_v2 as photo
from scaffold.adapters_factory.f15_photo_v2 import (
    ALLOWED_OPS,
    ALLOWED_REMBG_MODELS,
    BANNED_REMBG_MODELS,
    CHARTER_SECTION,
    DATA_CLASS_MAX,
    HANDSFREE_LEVEL,
    REGISTRY_ENTRY,
    REMBG_MODEL_MAP,
    DisallowedModelError,
    PhotoV2Error,
    ProtectedPhotoError,
    apply_photo_pipeline,
    inspect_photo,
    photo_v2_status,
    remove_background,
    validate_pipeline,
    validate_rembg_request,
)
from scaffold.adapters_factory.media_3d import sha256_file
from scaffold.coordinator import routes_f15_photo


def _make_rgb_image(path: Path, size: tuple[int, int] = (32, 24), *, with_exif_gps: bool = False) -> Path:
    arr = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    for y in range(size[1]):
        for x in range(size[0]):
            arr[y, x, 0] = (x * 7) % 256
            arr[y, x, 1] = (y * 9) % 256
            arr[y, x, 2] = ((x + y) * 5) % 256
    img = Image.fromarray(arr, mode="RGB")
    save_kwargs = {}
    if with_exif_gps:
        exif = Image.Exif()
        exif[0x010F] = "HexTestCam"
        exif[0x0110] = "ModelX"
        exif[0x8825] = {
            1: "N",
            2: (37.0, 46.0, 29.0),
            3: "W",
            4: (122.0, 25.0, 10.0),
        }
        save_kwargs["exif"] = exif.tobytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, **save_kwargs)
    img.close()
    return path


def _make_identity_lut_3d(size: int = 3) -> list[list[float]]:
    table: list[list[float]] = []
    denom = float(size - 1)
    for b in range(size):
        for g in range(size):
            for r in range(size):
                table.append([r / denom, g / denom, b / denom])
    return table


def _make_test_app(
    workspace_root: Path,
    *,
    token: str = "secret-tok",
    origin: str = "http://localhost:8765",
    stopped: bool = False,
    guest: bool = False,
    state_dir: Path | None = None,
    rembg_models_dir: Path | None = None,
) -> tuple[FastAPI, dict[str, bool]]:
    state = {"stopped": stopped, "guest": guest}

    def check_origin(request: Request) -> None:
        req_origin = request.headers.get("origin")
        if req_origin != origin:
            raise HTTPException(status_code=403, detail="invalid origin")

    def check_token(request: Request) -> None:
        auth = request.headers.get("x-token")
        if auth != token:
            raise HTTPException(status_code=401, detail="invalid token")

    def require_user_actor(request: Request, detail: str) -> None:
        actor = request.headers.get("x-actor", "user")
        if actor != "user":
            raise HTTPException(status_code=403, detail=detail)

    ctx: dict[str, object] = {
        "workspace_root": lambda: workspace_root,
        "check_origin": check_origin,
        "check_token": check_token,
        "require_user_actor": require_user_actor,
        "is_guest": lambda: state["guest"],
        "is_stopped": lambda: state["stopped"],
    }
    if state_dir is not None:
        ctx["state_dir"] = state_dir
    if rembg_models_dir is not None:
        ctx["rembg_models_dir"] = rembg_models_dir
    app = FastAPI()
    app.include_router(routes_f15_photo.build_router(ctx))
    return app, state


def _headers(actor: str = "user", token: str = "secret-tok", origin: str = "http://localhost:8765") -> dict[str, str]:
    return {"origin": origin, "x-token": token, "x-actor": actor}


# ---------------------------------------------------------------------------
# Metadata & status
# ---------------------------------------------------------------------------

def test_constants_and_status(tmp_path: Path) -> None:
    assert HANDSFREE_LEVEL == "H1"
    assert CHARTER_SECTION == "Focus15-PhotoV2"
    assert DATA_CLASS_MAX == "P1"
    assert REGISTRY_ENTRY == "f15.photo_v2"
    assert {"u2net", "isnet", "birefnet"} == ALLOWED_REMBG_MODELS
    assert REMBG_MODEL_MAP == {
        "u2net": "u2net",
        "isnet": "isnet-general-use",
        "isnet-general-use": "isnet-general-use",
        "birefnet": "birefnet-general",
        "birefnet-general": "birefnet-general",
    }
    assert {"bria-rmbg", "bria-rmbg-1.4", "bria-rmbg-2.0"} == BANNED_REMBG_MODELS
    assert "strip_exif" in ALLOWED_OPS and "lut_3d" in ALLOWED_OPS

    status = photo_v2_status(tmp_path)
    assert status["ok"] is True
    assert status["tool"] == "f15_photo_v2"
    assert status["pillow_available"] is True
    assert status["auto_download"] is False
    assert status["rembg_offline_required"] is True
    assert status["exact_weight_precheck"] is True
    assert status["rembg_offline_env_advisory"] is True
    assert status["allowed_models"] == sorted(ALLOWED_REMBG_MODELS)
    assert status["rembg_model_map"] == REMBG_MODEL_MAP
    assert status["banned_models"] == sorted(BANNED_REMBG_MODELS)


# ---------------------------------------------------------------------------
# Inspection, EXIF/GPS detection & stripping, decompression bomb limit
# ---------------------------------------------------------------------------

def test_inspect_photo_detects_exif_and_gps(tmp_path: Path) -> None:
    src = _make_rgb_image(tmp_path / "photo_gps.jpg", (40, 30), with_exif_gps=True)
    plain = _make_rgb_image(tmp_path / "plain.png", (20, 10), with_exif_gps=False)

    info_gps = inspect_photo("photo_gps.jpg", tmp_path)
    assert info_gps["width"] == 40
    assert info_gps["height"] == 30
    assert info_gps["format"] == "JPEG"
    assert info_gps["mode"] == "RGB"
    assert info_gps["has_exif"] is True
    assert info_gps["has_gps"] is True
    assert info_gps["byte_size"] == src.stat().st_size
    assert info_gps["sha256"] == sha256_file(src)

    info_plain = inspect_photo("plain.png", tmp_path)
    assert info_plain["has_exif"] is False
    assert info_plain["has_gps"] is False
    assert info_plain["byte_size"] == plain.stat().st_size


def test_inspect_photo_enforces_pixel_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _make_rgb_image(tmp_path / "big.png", (10, 10))
    monkeypatch.setattr(photo, "MAX_IMAGE_PIXELS", 50)
    with pytest.raises(PhotoV2Error, match="exceeds limit"):
        inspect_photo("big.png", tmp_path)


def test_strip_exif_default_removes_gps(tmp_path: Path) -> None:
    src = _make_rgb_image(tmp_path / "in.jpg", (32, 24), with_exif_gps=True)
    before_sha = sha256_file(src)
    receipt = apply_photo_pipeline("in.jpg", "out.jpg", [], tmp_path)
    assert receipt["ok"] is True
    assert receipt["exif_stripped"] is True
    assert receipt["source_unchanged"] is True
    assert receipt["source_sha256"] == before_sha
    assert sha256_file(src) == before_sha

    out_info = inspect_photo("out.jpg", tmp_path)
    assert out_info["has_exif"] is False
    assert out_info["has_gps"] is False


# ---------------------------------------------------------------------------
# Pipeline validation & full adjustment stack
# ---------------------------------------------------------------------------

def test_validate_pipeline_rejects_bad_ops_keys_and_bounds() -> None:
    with pytest.raises(PhotoV2Error):
        validate_pipeline("not-a-list")  # type: ignore[arg-type]
    with pytest.raises(PhotoV2Error, match="unknown or disallowed op"):
        validate_pipeline([{"op": "shell_exec", "cmd": "whoami"}])
    with pytest.raises(PhotoV2Error, match="unknown key"):
        validate_pipeline([{"op": "contrast", "factor": 1.2, "extra": True}])
    with pytest.raises(PhotoV2Error, match="finite"):
        validate_pipeline([{"op": "contrast", "factor": float("nan")}])
    with pytest.raises(PhotoV2Error, match="finite"):
        validate_pipeline([{"op": "rotate", "angle": float("inf")}])
    with pytest.raises(PhotoV2Error):
        validate_pipeline([{"op": "exposure", "stops": 3.0}])
    with pytest.raises(PhotoV2Error):
        validate_pipeline([{"op": "exposure", "stops": 0.5, "factor": 1.5}])
    with pytest.raises(PhotoV2Error):
        validate_pipeline([{"op": "curves", "points": [[0.0, 0.0], [0.5, 0.5], [0.4, 0.8]]}])
    with pytest.raises(PhotoV2Error):
        validate_pipeline([{"op": "lut_1d", "table": [0.5]}])
    with pytest.raises(PhotoV2Error):
        validate_pipeline([{"op": "lut_1d", "table": [0.0, 1.2]}])
    with pytest.raises(PhotoV2Error):
        validate_pipeline([{"op": "lut_3d", "size": 2, "table": [[0.0, 0.0, 0.0]]}])
    with pytest.raises(PhotoV2Error):
        validate_pipeline([{"op": "lut_3d", "size": 18, "table": []}])
    with pytest.raises(PhotoV2Error):
        validate_pipeline([{"op": "denoise", "size": 4}])
    with pytest.raises(PhotoV2Error):
        validate_pipeline([{"op": "crop", "box": [10, 10, 5, 20]}])
    with pytest.raises(PhotoV2Error):
        validate_pipeline([{"op": "contrast", "factor": True}])  # type: ignore[dict-item]


def test_full_adjustment_stack_and_source_immutability(tmp_path: Path) -> None:
    src = _make_rgb_image(tmp_path / "src.png", (64, 48), with_exif_gps=True)
    before_sha = sha256_file(src)

    lut_1d = [min(1.0, (i / 15.0) ** 0.9) for i in range(16)]
    lut_3d = _make_identity_lut_3d(3)
    ops = [
        {"op": "crop", "box": [4, 4, 60, 44]},
        {"op": "rotate", "angle": 15.0, "expand": True},
        {"op": "exposure", "stops": 0.25},
        {"op": "contrast", "factor": 1.15},
        {"op": "saturation", "factor": 1.2},
        {"op": "curves", "points": [[0.0, 0.0], [0.5, 0.58], [1.0, 1.0]]},
        {"op": "lut_1d", "table": lut_1d},
        {"op": "lut_3d", "size": 3, "table": lut_3d},
        {"op": "sharpen", "amount": 1.0},
        {"op": "denoise", "size": 3},
        {"op": "strip_exif"},
    ]
    receipt = apply_photo_pipeline("src.png", "out.png", ops, tmp_path)
    assert receipt["ok"] is True
    assert receipt["source_sha256"] == before_sha
    assert receipt["source_unchanged"] is True
    assert sha256_file(src) == before_sha
    assert receipt["output_sha256"] == sha256_file(tmp_path / "out.png")
    assert receipt["exif_stripped"] is True
    assert receipt["ops_applied"] == [o["op"] for o in ops]
    assert receipt["pixel_mean_abs_diff"] > 0.0
    assert receipt["bytes_out"] > 0
    assert receipt["width"] > 0 and receipt["height"] > 0


def test_lut_3d_identity_preserves_pixels(tmp_path: Path) -> None:
    _make_rgb_image(tmp_path / "src.png", (16, 16))
    receipt = apply_photo_pipeline(
        "src.png",
        "out.png",
        [{"op": "lut_3d", "size": 4, "table": _make_identity_lut_3d(4)}],
        tmp_path,
    )
    assert receipt["ok"] is True
    assert receipt["pixel_mean_abs_diff"] == 0.0


def test_src_eq_dst_and_overwrite_rules(tmp_path: Path) -> None:
    _make_rgb_image(tmp_path / "same.png", (16, 16))
    with pytest.raises(PhotoV2Error, match="must differ"):
        apply_photo_pipeline("same.png", "same.png", [], tmp_path)

    apply_photo_pipeline("same.png", "dst.png", [], tmp_path)
    with pytest.raises(FileExistsError):
        apply_photo_pipeline("same.png", "dst.png", [], tmp_path, overwrite=False)

    receipt = apply_photo_pipeline(
        "same.png",
        "dst.png",
        [{"op": "contrast", "factor": 1.3}],
        tmp_path,
        overwrite=True,
    )
    assert receipt["ok"] is True


# ---------------------------------------------------------------------------
# Path confinement: traversal, reserved names, trailing dots/spaces, protected, hardlink, symlink
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bad_path",
    [
        "../outside.png",
        "sub/../../outside.png",
        "CON.png",
        "NUL",
        "COM1.jpg",
        "bad.png.",
        "bad.png ",
        "dir /file.png",
        "file.png:ads",
    ],
)
def test_path_confinement_refusals(tmp_path: Path, bad_path: str) -> None:
    _make_rgb_image(tmp_path / "ok.png", (16, 16))
    with pytest.raises(PhotoV2Error):
        apply_photo_pipeline("ok.png", bad_path, [], tmp_path)


def test_protected_asset_refused(tmp_path: Path) -> None:
    _make_rgb_image(tmp_path / "ok.png", (16, 16))
    with pytest.raises(ProtectedPhotoError):
        apply_photo_pipeline("ok.png", "b2/secret.png", [], tmp_path)
    with pytest.raises(ProtectedPhotoError):
        apply_photo_pipeline("ok.png", "mom inc/photo.png", [], tmp_path)


def test_hardlink_refused(tmp_path: Path) -> None:
    _make_rgb_image(tmp_path / "orig.png", (16, 16))
    target = tmp_path / "linked.png"
    os.link(tmp_path / "orig.png", target)
    assert target.stat().st_nlink == 2

    with pytest.raises(PhotoV2Error, match="hardlink"):
        inspect_photo("linked.png", tmp_path)
    with pytest.raises(PhotoV2Error, match="hardlink"):
        apply_photo_pipeline("orig.png", "linked.png", [], tmp_path, overwrite=True)


def test_symlink_refused(tmp_path: Path) -> None:
    outside = tmp_path.parent / f"{tmp_path.name}_outside"
    outside.mkdir(exist_ok=True)
    outside_img = _make_rgb_image(outside / "secret.png", (8, 8))
    ws = tmp_path / "ws"
    ws.mkdir()
    _make_rgb_image(ws / "ok.png", (8, 8))
    link = ws / "escape.png"
    try:
        os.symlink(outside_img, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation requires elevated privilege on this host")
    with pytest.raises(PhotoV2Error):
        inspect_photo("escape.png", ws)
    with pytest.raises(PhotoV2Error):
        apply_photo_pipeline("ok.png", "escape.png", [], ws, overwrite=True)


# ---------------------------------------------------------------------------
# Background removal validation, offline enforcement, pinning, CLI absence, mock runner
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bad_model",
    ["bria-rmbg", "bria-rmbg-1.4", "bria-rmbg-2.0", "bria-custom", "u2net_human_seg", "unknown-x"],
)
def test_validate_rembg_refuses_banned_and_unknown_models(bad_model: str) -> None:
    with pytest.raises(DisallowedModelError):
        validate_rembg_request(bad_model)


def test_validate_rembg_offline_env_and_pinning(tmp_path: Path) -> None:
    with pytest.raises(PhotoV2Error, match="REMBG_OFFLINE=1"):
        validate_rembg_request("u2net", offline_env={"REMBG_OFFLINE": "0"})
    with pytest.raises(PhotoV2Error, match="REMBG_OFFLINE=1"):
        validate_rembg_request("u2net", offline_env={})

    missing_home = validate_rembg_request("u2net", u2net_home=None)
    assert missing_home["ok"] is False
    assert missing_home["model_ready"] is False
    assert missing_home["reason"] == "u2net_home_missing"
    assert missing_home["auto_download"] is False
    assert missing_home["rembg_model_id"] == "u2net"
    assert missing_home["rembg_offline_required"] is True
    assert missing_home["exact_weight_precheck"] is True
    assert missing_home["rembg_offline_env_advisory"] is True

    models_dir = tmp_path / "models"
    models_dir.mkdir()
    weight = models_dir / "u2net.onnx"
    weight.write_bytes(b"fake-offline-weight-bytes")
    good_sha = hashlib.sha256(b"fake-offline-weight-bytes").hexdigest()
    bad_sha = "0" * 64

    mismatch = validate_rembg_request("u2net", u2net_home=models_dir, pinned_sha256=bad_sha)
    assert mismatch["ok"] is False
    assert mismatch["model_ready"] is False
    assert mismatch["hash_verified"] is False
    assert mismatch["reason"] == "weight_hash_mismatch"

    matched = validate_rembg_request(
        "u2net",
        u2net_home=models_dir,
        pinned_sha256=good_sha,
        offline_env={"REMBG_OFFLINE": "1"},
    )
    assert matched["ok"] is True
    assert matched["model_ready"] is True
    assert matched["hash_verified"] is True
    assert matched["auto_download"] is False
    assert matched["rembg_model_id"] == "u2net"
    assert matched["rembg_offline_required"] is True
    assert matched["exact_weight_precheck"] is True
    assert matched["rembg_offline_env_advisory"] is True


def test_remove_background_missing_cli_fails_closed_honestly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    src = _make_rgb_image(tmp_path / "in.png", (16, 16))
    before = sha256_file(src)
    monkeypatch.setattr(photo.shutil, "which", lambda _name: None)

    res = remove_background("in.png", "out.png", tmp_path, model="u2net")
    assert res["ok"] is False
    assert res["available"] is False
    assert res["reason"] == "rembg_cli_not_installed"
    assert res["rembg_model_id"] == "u2net"
    assert res["license_allowed"] is True
    assert res["auto_download"] is False
    assert res["source_unchanged"] is True
    assert sha256_file(src) == before
    assert not (tmp_path / "out.png").exists()


def test_remove_background_mock_runner_contract(tmp_path: Path) -> None:
    src = _make_rgb_image(tmp_path / "in.png", (16, 16))
    before = sha256_file(src)
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    weight = models_dir / "isnet-general-use.onnx"
    weight.write_bytes(b"isnet-weights")
    pin = hashlib.sha256(b"isnet-weights").hexdigest()

    captured: dict[str, object] = {}

    def fake_runner(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        out_path = Path(cmd[-1])
        img = Image.new("RGBA", (16, 16), (10, 20, 30, 0))
        img.save(out_path, format="PNG")
        img.close()
        return types.SimpleNamespace(returncode=0, stderr="")

    res = remove_background(
        "in.png",
        "cutout.png",
        tmp_path,
        model="isnet",
        u2net_home=models_dir,
        pinned_sha256=pin,
        runner=fake_runner,
    )
    assert res["ok"] is True
    assert res["available"] is True
    assert res["model"] == "isnet"
    assert res["rembg_model_id"] == "isnet-general-use"
    assert res["hash_verified"] is True
    assert res["rembg_offline"] is True
    assert res["auto_download"] is False
    assert res["exact_weight_precheck"] is True
    assert res["rembg_offline_env_advisory"] is True
    assert res["source_unchanged"] is True
    assert sha256_file(src) == before
    assert (tmp_path / "cutout.png").exists()

    kwargs = captured["kwargs"]
    assert isinstance(kwargs, dict)
    assert kwargs["shell"] is False
    assert kwargs["env"]["REMBG_OFFLINE"] == "1"
    assert kwargs["env"]["HF_HUB_OFFLINE"] == "1"
    assert kwargs["env"]["U2NET_HOME"] == str(models_dir.resolve())
    cmd = captured["cmd"]
    assert isinstance(cmd, list)
    assert cmd[1:4] == ["i", "-m", "isnet-general-use"]


def test_b4_prefix_weight_u2net_human_seg_rejected_and_never_invokes_rembg(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B4 regression: directory containing only u2net_human_seg.onnx MUST NOT satisfy u2net."""
    src = _make_rgb_image(tmp_path / "in.png", (16, 16))
    before = sha256_file(src)
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    (models_dir / "u2net_human_seg.onnx").write_bytes(b"wrong-prefix-weights")

    val = validate_rembg_request("u2net", u2net_home=models_dir)
    assert val["ok"] is False
    assert val["model_ready"] is False
    assert val["reason"] == "pinned_model_weights_missing"
    assert val["model"] == "u2net"
    assert val["rembg_model_id"] == "u2net"
    assert val["auto_download"] is False
    assert val["exact_weight_precheck"] is True
    assert val["rembg_offline_env_advisory"] is True
    assert val["rembg_offline_required"] is True

    # Even if rembg CLI is installed, subprocess.run MUST NEVER be called when exact weight is absent.
    subproc_called = False

    def fail_if_subproc(*_a, **_kw):
        nonlocal subproc_called
        subproc_called = True
        raise AssertionError("rembg subprocess must not be called without exact u2net.onnx")

    monkeypatch.setattr(photo.shutil, "which", lambda _name: "/usr/bin/rembg")
    monkeypatch.setattr(photo.subprocess, "run", fail_if_subproc)

    res = remove_background("in.png", "out.png", tmp_path, model="u2net", u2net_home=models_dir)
    assert res["ok"] is False
    assert res["available"] is False
    assert res["reason"] == "pinned_model_weights_missing"
    assert res["model"] == "u2net"
    assert res["rembg_model_id"] == "u2net"
    assert res["license_allowed"] is True
    assert res["auto_download"] is False
    assert res["source_unchanged"] is True
    assert subproc_called is False
    assert sha256_file(src) == before
    assert not (tmp_path / "out.png").exists()

    # Also verify missing u2net_home fails closed with pinned_model_weights_missing without calling rembg.
    res_no_home = remove_background("in.png", "out2.png", tmp_path, model="u2net", u2net_home=None)
    assert res_no_home["ok"] is False
    assert res_no_home["available"] is False
    assert res_no_home["reason"] == "pinned_model_weights_missing"
    assert res_no_home["rembg_model_id"] == "u2net"
    assert res_no_home["auto_download"] is False
    assert res_no_home["source_unchanged"] is True
    assert subproc_called is False


@pytest.mark.parametrize(
    ("alias", "canonical_id", "stale_filename"),
    [
        ("isnet", "isnet-general-use", "isnet.onnx"),
        ("isnet-general-use", "isnet-general-use", "isnet.onnx"),
        ("birefnet", "birefnet-general", "birefnet.onnx"),
        ("birefnet-general", "birefnet-general", "birefnet.onnx"),
    ],
)
def test_b4_real_rembg_model_id_mapping_and_exact_onnx_required(
    tmp_path: Path,
    alias: str,
    canonical_id: str,
    stale_filename: str,
) -> None:
    """B4 regression: isnet->isnet-general-use and birefnet->birefnet-general require exact .onnx and pass -m <id>."""
    _make_rgb_image(tmp_path / "in.png", (16, 16))
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    # Placing only the old alias filename (isnet.onnx / birefnet.onnx) MUST NOT match.
    (models_dir / stale_filename).write_bytes(b"wrong-alias-file")

    called = False

    def recording_runner(cmd, **kwargs):
        nonlocal called
        called = True
        out_path = Path(cmd[-1])
        img = Image.new("RGBA", (16, 16), (1, 2, 3, 0))
        img.save(out_path, format="PNG")
        img.close()
        return types.SimpleNamespace(returncode=0, stderr="")

    missing = remove_background(
        "in.png",
        "out_missing.png",
        tmp_path,
        model=alias,
        u2net_home=models_dir,
        runner=recording_runner,
    )
    assert missing["ok"] is False
    assert missing["available"] is False
    assert missing["reason"] == "pinned_model_weights_missing"
    assert missing["model"] == alias
    assert missing["rembg_model_id"] == canonical_id
    assert called is False

    # Now provide the exact canonical `{canonical_id}.onnx` weight file.
    exact_weight = models_dir / f"{canonical_id}.onnx"
    exact_weight.write_bytes(b"real-canonical-onnx")
    captured_cmd: list[str] = []

    def capture_runner(cmd, **kwargs):
        captured_cmd.extend(cmd)
        out_path = Path(cmd[-1])
        img = Image.new("RGBA", (16, 16), (1, 2, 3, 0))
        img.save(out_path, format="PNG")
        img.close()
        return types.SimpleNamespace(returncode=0, stderr="")

    ok_res = remove_background(
        "in.png",
        "out_ok.png",
        tmp_path,
        model=alias,
        u2net_home=models_dir,
        runner=capture_runner,
    )
    assert ok_res["ok"] is True
    assert ok_res["model"] == alias
    assert ok_res["rembg_model_id"] == canonical_id
    assert captured_cmd[1:4] == ["i", "-m", canonical_id]


def test_b4_hardlinked_weight_file_refused(tmp_path: Path) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    real_w = tmp_path / "outside_weight.onnx"
    real_w.write_bytes(b"weight-bytes")
    linked_w = models_dir / "u2net.onnx"
    os.link(real_w, linked_w)
    with pytest.raises(PhotoV2Error, match="hardlink"):
        validate_rembg_request("u2net", u2net_home=models_dir)


def test_remove_background_hash_mismatch_blocks_runner(tmp_path: Path) -> None:
    _make_rgb_image(tmp_path / "in.png", (16, 16))
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    (models_dir / "u2net.onnx").write_bytes(b"tampered")
    called = False

    def should_not_run(*_a, **_kw):
        nonlocal called
        called = True
        return types.SimpleNamespace(returncode=0, stderr="")

    res = remove_background(
        "in.png",
        "out.png",
        tmp_path,
        model="u2net",
        u2net_home=models_dir,
        pinned_sha256="a" * 64,
        runner=should_not_run,
    )
    assert res["ok"] is False
    assert res["reason"] == "weight_hash_mismatch"
    assert called is False


# ---------------------------------------------------------------------------
# FastAPI TestClient route tests (all 4 endpoints + auth/STOP/guest/M3)
# ---------------------------------------------------------------------------

def test_routes_auth_guards_and_happy_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _make_rgb_image(tmp_path / "sample.jpg", (32, 24), with_exif_gps=True)
    app, state = _make_test_app(tmp_path)
    client = TestClient(app)

    # 1. GET /status
    assert client.get("/api/f15/photo/status").status_code == 403
    assert client.get("/api/f15/photo/status", headers=_headers(token="wrong")).status_code == 401
    r_status = client.get("/api/f15/photo/status", headers=_headers())
    assert r_status.status_code == 200
    assert r_status.json()["tool"] == "f15_photo_v2"

    # 2. POST /inspect
    assert client.post("/api/f15/photo/inspect", json={"path": "sample.jpg"}).status_code == 403
    r_inspect = client.post(
        "/api/f15/photo/inspect",
        json={"path": "sample.jpg"},
        headers=_headers(),
    )
    assert r_inspect.status_code == 200
    body = r_inspect.json()
    assert body["has_exif"] is True
    assert body["has_gps"] is True

    # 3. POST /pipeline guards: STOP 423, guest 403, M3 actor 403
    state["stopped"] = True
    assert client.post(
        "/api/f15/photo/pipeline",
        json={"src_path": "sample.jpg", "dst_path": "out.png", "ops": []},
        headers=_headers(),
    ).status_code == 423
    state["stopped"] = False

    state["guest"] = True
    assert client.post(
        "/api/f15/photo/pipeline",
        json={"src_path": "sample.jpg", "dst_path": "out.png", "ops": []},
        headers=_headers(),
    ).status_code == 403
    state["guest"] = False

    assert client.post(
        "/api/f15/photo/pipeline",
        json={"src_path": "sample.jpg", "dst_path": "out.png", "ops": []},
        headers=_headers(actor="agent"),
    ).status_code == 403

    # Happy path POST /pipeline
    r_pipe = client.post(
        "/api/f15/photo/pipeline",
        json={
            "src_path": "sample.jpg",
            "dst_path": "out.png",
            "ops": [{"op": "contrast", "factor": 1.25}],
            "strip_exif": True,
        },
        headers=_headers(),
    )
    assert r_pipe.status_code == 200
    pjson = r_pipe.json()
    assert pjson["ok"] is True
    assert pjson["source_unchanged"] is True
    assert pjson["exif_stripped"] is True

    # src == dst -> 400; protected -> 403
    assert client.post(
        "/api/f15/photo/pipeline",
        json={"src_path": "sample.jpg", "dst_path": "sample.jpg", "ops": []},
        headers=_headers(),
    ).status_code == 400
    assert client.post(
        "/api/f15/photo/pipeline",
        json={"src_path": "sample.jpg", "dst_path": "b2/out.png", "ops": []},
        headers=_headers(),
    ).status_code == 403

    # 4. POST /remove-bg guards & banned model 403
    state["stopped"] = True
    assert client.post(
        "/api/f15/photo/remove-bg",
        json={"src_path": "sample.jpg", "dst_path": "bg.png"},
        headers=_headers(),
    ).status_code == 423
    state["stopped"] = False

    state["guest"] = True
    assert client.post(
        "/api/f15/photo/remove-bg",
        json={"src_path": "sample.jpg", "dst_path": "bg.png"},
        headers=_headers(),
    ).status_code == 403
    state["guest"] = False

    assert client.post(
        "/api/f15/photo/remove-bg",
        json={"src_path": "sample.jpg", "dst_path": "bg.png"},
        headers=_headers(actor="agent"),
    ).status_code == 403

    for bad_model in ("bria-rmbg", "bria-rmbg-2.0", "nope-model"):
        r_bad = client.post(
            "/api/f15/photo/remove-bg",
            json={"src_path": "sample.jpg", "dst_path": "bg.png", "model": bad_model},
            headers=_headers(),
        )
        assert r_bad.status_code == 403

    # Missing CLI returns 200 with honest ok: False, available: False
    monkeypatch.setattr(photo.shutil, "which", lambda _name: None)
    r_missing = client.post(
        "/api/f15/photo/remove-bg",
        json={"src_path": "sample.jpg", "dst_path": "bg.png", "model": "u2net"},
        headers=_headers(),
    )
    assert r_missing.status_code == 200
    mjson = r_missing.json()
    assert mjson["ok"] is False
    assert mjson["available"] is False
    assert mjson["reason"] == "rembg_cli_not_installed"


def test_i8_route_rejects_caller_u2net_home_zero_existence_oracle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """I8 regression: caller-supplied u2net_home is rejected with 403 regardless of host path existence."""
    _make_rgb_image(tmp_path / "sample.jpg", (24, 24))
    existing_dir = tmp_path / "exists_on_host"
    existing_dir.mkdir()
    missing_dir = tmp_path / "definitely_missing_on_host"
    state_dir = tmp_path / "state"
    state_dir.mkdir()

    app, _ = _make_test_app(tmp_path, state_dir=state_dir)
    client = TestClient(app)

    called = False

    def should_not_be_called(*_a, **_kw):
        nonlocal called
        called = True
        return {"ok": True}

    monkeypatch.setattr(routes_f15_photo, "remove_background", should_not_be_called)

    # Identical 403 + identical detail for existing path, non-existent path, empty string, and None.
    details: set[str] = set()
    for candidate in (str(existing_dir), str(missing_dir), "", None):
        resp = client.post(
            "/api/f15/photo/remove-bg",
            json={
                "src_path": "sample.jpg",
                "dst_path": "bg.png",
                "model": "u2net",
                "u2net_home": candidate,
            },
            headers=_headers(),
        )
        assert resp.status_code == 403
        detail = resp.json()["detail"]
        assert detail == "u2net_home is server-configured and cannot be overridden by caller"
        details.add(detail)
    assert len(details) == 1
    assert called is False


def test_i8_route_uses_server_configured_models_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """I8 regression: server resolves models_dir strictly from ctx['rembg_models_dir'] or state_dir/rembg_models."""
    _make_rgb_image(tmp_path / "sample.jpg", (24, 24))
    state_dir = tmp_path / "state"
    custom_models = tmp_path / "custom_rembg_models"
    seen_homes: list[Path | None] = []

    def capture_remove_bg(_src, _dst, _root, *, model="u2net", u2net_home=None, pinned_sha256=None):
        seen_homes.append(u2net_home)
        return {"ok": False, "available": False, "reason": "pinned_model_weights_missing", "model": model}

    monkeypatch.setattr(routes_f15_photo, "remove_background", capture_remove_bg)

    # 1. Falls back to state_dir / "rembg_models" when rembg_models_dir is not explicitly set.
    app_state, _ = _make_test_app(tmp_path, state_dir=state_dir)
    r1 = TestClient(app_state).post(
        "/api/f15/photo/remove-bg",
        json={"src_path": "sample.jpg", "dst_path": "bg1.png", "model": "u2net"},
        headers=_headers(),
    )
    assert r1.status_code == 200
    assert seen_homes[-1] == state_dir / "rembg_models"

    # 2. Uses explicit ctx["rembg_models_dir"] when configured.
    app_explicit, _ = _make_test_app(tmp_path, state_dir=state_dir, rembg_models_dir=custom_models)
    r2 = TestClient(app_explicit).post(
        "/api/f15/photo/remove-bg",
        json={"src_path": "sample.jpg", "dst_path": "bg2.png", "model": "isnet"},
        headers=_headers(),
    )
    assert r2.status_code == 200
    assert seen_homes[-1] == custom_models


def test_i3_async_routes_offload_to_thread_and_do_not_block_stop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """I3 regression: /inspect, /pipeline, and /remove-bg use asyncio.to_thread and never block /api/stop."""
    import httpx

    _make_rgb_image(tmp_path / "sample.jpg", (24, 24))
    state_dir = tmp_path / "state"
    app, _ = _make_test_app(tmp_path, state_dir=state_dir)

    stop_reached = threading.Event()
    pipeline_started = threading.Event()
    pipeline_thread_id: list[int] = []
    loop_thread_id: list[int] = []
    to_thread_funcs: list[str] = []

    real_to_thread = asyncio.to_thread

    async def spy_to_thread(func, /, *args, **kwargs):
        to_thread_funcs.append(getattr(func, "__name__", repr(func)))
        return await real_to_thread(func, *args, **kwargs)

    monkeypatch.setattr(routes_f15_photo.asyncio, "to_thread", spy_to_thread)

    # First verify all 3 routes dispatch via asyncio.to_thread under normal execution.
    monkeypatch.setattr(photo.shutil, "which", lambda _name: None)
    client = TestClient(app)
    assert client.post("/api/f15/photo/inspect", json={"path": "sample.jpg"}, headers=_headers()).status_code == 200
    assert (
        client.post(
            "/api/f15/photo/pipeline",
            json={"src_path": "sample.jpg", "dst_path": "p1.png", "ops": []},
            headers=_headers(),
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/f15/photo/remove-bg",
            json={"src_path": "sample.jpg", "dst_path": "bg1.png", "model": "u2net"},
            headers=_headers(),
        ).status_code
        == 200
    )
    assert to_thread_funcs == ["inspect_photo", "apply_photo_pipeline", "remove_background"]

    # Now prove concurrency: a blocking pipeline worker MUST NOT block an async /api/stop handler.
    @app.post("/api/stop")
    async def mock_stop() -> dict[str, bool]:
        stop_reached.set()
        return {"stopped": True}

    def slow_pipeline(*_args, **_kwargs):
        pipeline_thread_id.append(threading.get_ident())
        pipeline_started.set()
        # Wait until /api/stop runs on the event loop; if the event loop were blocked, this would time out.
        assert stop_reached.wait(timeout=3.0), "event loop was blocked: /api/stop never ran!"
        return {"ok": True, "source_unchanged": True}

    monkeypatch.setattr(routes_f15_photo, "apply_photo_pipeline", slow_pipeline)

    async def _run_concurrent() -> None:
        loop_thread_id.append(threading.get_ident())
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as aclient:
            pipe_task = asyncio.create_task(
                aclient.post(
                    "/api/f15/photo/pipeline",
                    json={"src_path": "sample.jpg", "dst_path": "p2.png", "ops": []},
                    headers=_headers(),
                )
            )
            # Yield until the worker thread enters slow_pipeline.
            for _ in range(100):
                if pipeline_started.is_set():
                    break
                await asyncio.sleep(0.01)
            assert pipeline_started.is_set()
            stop_resp = await aclient.post("/api/stop")
            assert stop_resp.status_code == 200
            assert stop_resp.json() == {"stopped": True}
            pipe_resp = await pipe_task
            assert pipe_resp.status_code == 200
            assert pipe_resp.json()["ok"] is True

    asyncio.run(_run_concurrent())
    assert len(pipeline_thread_id) == 1
    assert pipeline_thread_id[0] != loop_thread_id[0]

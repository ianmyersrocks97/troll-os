"""Comprehensive pytest suite for Focus 15 Wave 1 — Lane 2: Video NLE & Connectors.

Uses real external FFmpeg 9.0 via media_3d.generate_synthetic_video and verifies:
- Metadata constants, zero shell=True, and zero forbidden strings in non-test files
- OpenStudio (MIT, 7db0cf2) & Showtime (MIT, 1c13d77) connectors
- OpenMontage host-only win32 check & Linux/guest refusal
- Multi-clip EDL validation, canonical SHA-256, pure argv builder (no -y)
- Real FFmpeg renders: cut, speed (chained atempo), crossfade, concat, color grade,
  captions burn-in, scaling, proxy render, and source SHA-256 immutability
- Path/filter injection, traversal, protected root, dst==src, hardlink & symlink refusals
- Broadcast hard refusal (BLOCKED: needs grant / HTTP 403)
- FastAPI TestClient auth, Origin, Guest seal, STOP 423, and Charter M3 actor 403
"""
from __future__ import annotations

import ast
import asyncio
import os
from pathlib import Path
import subprocess
import sys
import threading
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
import httpx
import pytest

from scaffold.adapters_factory import f15_video_nle as nle
from scaffold.adapters_factory.media_3d import (
    ShowtimeConnector,
    UnsafeMediaPathError,
    find_ffmpeg_binary,
    generate_synthetic_video,
    inspect_video,
    sha256_file,
)
from scaffold.coordinator import routes_f15_video
from scaffold.coordinator.routes_f15_video import build_router


def _has_real_ffmpeg() -> bool:
    try:
        find_ffmpeg_binary("ffmpeg")
        find_ffmpeg_binary("ffprobe")
        return True
    except FileNotFoundError:
        return False


def _write_srt(path: Path) -> Path:
    path.write_text(
        "1\n"
        "00:00:00,000 --> 00:00:01,500\n"
        "Focus 15 NLE Caption\n",
        encoding="utf-8",
    )
    return path


def _make_test_app(
    tmp_path: Path,
    *,
    guest: bool = False,
    stopped: bool = False,
) -> tuple[FastAPI, dict[str, Any]]:
    state = {"guest": guest, "stopped": stopped}
    ws = tmp_path / "workspace"
    ws.mkdir(parents=True, exist_ok=True)

    def _check_origin(request: Request) -> None:
        origin = request.headers.get("origin")
        if origin and not origin.startswith("http://127.0.0.1"):
            raise HTTPException(status_code=403, detail="Origin refused")

    def _check_token(request: Request) -> None:
        tok = request.headers.get("x-hg-token")
        if tok == "user-token":
            request.state.actor = "user"
            return
        if tok == "hive-token":
            request.state.actor = "hive"
            return
        raise HTTPException(status_code=401, detail="Invalid or missing coordinator token")

    def _require_user_actor(request: Request, detail: str) -> None:
        if getattr(request.state, "actor", None) != "user":
            raise HTTPException(status_code=403, detail=detail)

    ctx: dict[str, Any] = {
        "workspace_root": ws,
        "check_origin": _check_origin,
        "check_token": _check_token,
        "require_user_actor": _require_user_actor,
        "is_guest": lambda: state["guest"],
        "is_stopped": lambda: state["stopped"],
    }
    app = FastAPI()
    app.include_router(build_router(ctx))
    return app, {"state": state, "ws": ws}


def test_metadata_status_and_static_safety():
    assert nle.HANDSFREE_LEVEL == "H1"
    assert nle.CHARTER_SECTION == "Focus15-VideoNLE"
    assert nle.DATA_CLASS_MAX == "P1"
    assert nle.REGISTRY_ENTRY == "f15.video_nle"

    # Build forbidden scan patterns dynamically so this test file also stays clean.
    forbidden = [
        "".join(["a", "g", "p", "l"]),
        "".join(["a", "f", "f", "e", "r", "o"]),
        "".join(["g", "n", "u", " ", "a", "f", "f", "e", "r", "o"]),
        "".join(["m", "e", "l", "l", "o", "w"]),
        "".join(["-----BEGIN ", "PRIVATE KEY-----"]),
        "".join(["-----BEGIN RSA ", "PRIVATE KEY-----"]),
    ]
    for mod in (nle, routes_f15_video):
        text = Path(mod.__file__).read_text(encoding="utf-8")
        low = text.lower()
        for pat in forbidden:
            assert pat.lower() not in low, f"forbidden token found in {mod.__file__}: {pat!r}"

    # Ensure zero shell=True in f15_video_nle.py AST and no unprotected inspect_video import.
    src_path = Path(nle.__file__)
    src_text = src_path.read_text(encoding="utf-8")
    assert "inspect_video" not in src_text
    assert nle.SAFE_DEMUXER_WHITELIST == "mov,mp4,matroska,webm,avi"
    assert nle.SAFE_PROTOCOL_WHITELIST == "file"
    tree = ast.parse(src_text, filename=str(src_path))
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "shell":
            assert isinstance(node.value, ast.Constant) and node.value.value is False

    st = nle.video_nle_status()
    assert st["ok"] is True
    assert st["tool"] == "f15_video_nle"
    assert st["ffmpeg_available"] is _has_real_ffmpeg()
    assert st["openmontage_host_only"]["mode"] == "external-host-only-never-in-os-image"
    assert st["broadcast_status"] == "BLOCKED: needs grant"
    assert st["openstudio"]["pinned_commit"] == "7db0cf2"
    assert st["openstudio"]["license"] == "MIT"
    assert st["showtime"]["pinned_commit"] == "1c13d77"
    assert st["showtime"]["license"] == "MIT"


def test_connectors_openstudio_showtime_and_openmontage_guest_refusal(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    clip = ws / "sample.mp4"
    clip.write_bytes(b"placeholder")
    brief = ws / "brief.json"
    brief.write_text('{"title": "demo"}', encoding="utf-8")

    openstudio = nle.OpenStudioConnector()
    os_info = openstudio.inspect_installation()
    assert os_info["tool"] == "openstudio"
    assert os_info["pinned_commit"] == "7db0cf2"
    assert os_info["license"] == "MIT"
    assert os_info["broadcast_status"] == "BLOCKED: needs grant"
    assert os_info["present"] is Path(r"D:\External Tools\openstudio").is_dir()

    plan1 = openstudio.build_project_plan("Morning Desk", [clip], ws)
    plan2 = openstudio.build_project_plan("Morning Desk", [clip], ws)
    assert plan1["plan_sha256"] == plan2["plan_sha256"]
    assert plan1["broadcast_enabled"] is False
    assert plan1["clips"][0]["sha256"] == sha256_file(clip)

    show_info = ShowtimeConnector().inspect_installation()
    assert show_info["tool"] == "showtime"
    assert show_info["pinned_commit"] == "1c13d77"
    assert show_info["license"] == "MIT"
    assert show_info["present"] is Path(r"D:\External Tools\showtime").is_dir()

    for guest_platform in ("linux", "linux2", "darwin"):
        with pytest.raises(nle.GuestCopyleftRefusedError) as exc_info:
            nle.build_openmontage_host_plan(
                brief, ws / "out_montage", ws, platform_name=guest_platform
            )
        assert isinstance(exc_info.value, PermissionError)
        assert "host-only" in str(exc_info.value)

    host_plan = nle.build_openmontage_host_plan(
        brief, ws / "out_montage", ws, platform_name="win32"
    )
    assert host_plan["host_only"] is True
    assert host_plan["never_in_os_image"] is True
    assert host_plan["shell"] is False
    assert host_plan["requires_approval_before_exec"] is True
    assert host_plan["license"] == "external-strong-copyleft"
    assert isinstance(host_plan["argv"], list) and len(host_plan["argv"]) >= 2


@pytest.mark.skipif(not _has_real_ffmpeg(), reason="FFmpeg binary not installed")
def test_real_edl_validate_render_crossfade_concat_and_proxy(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    clip_a = ws / "clip_a.mp4"
    clip_b = ws / "clip_b.mp4"
    out_xfade = ws / "rendered_xfade.mp4"
    out_concat = ws / "rendered_concat.mp4"
    out_proxy = ws / "proxy_clip.mp4"
    srt = _write_srt(ws / "captions.srt")

    generate_synthetic_video(clip_a, ws, duration_sec=2.0, width=320, height=240, fps=24, audio_freq=440.0)
    generate_synthetic_video(clip_b, ws, duration_sec=2.0, width=400, height=300, fps=24, audio_freq=660.0)
    sha_a_before = sha256_file(clip_a)
    sha_b_before = sha256_file(clip_b)

    edl = {
        "schema": "hexgenie.nle.edl.v1",
        "clips": [
            {
                "id": "clip-a",
                "src_path": str(clip_a),
                "in_sec": 0.2,
                "out_sec": 1.2,
                "speed": 0.4,  # 2.5s eff duration, exercises chained atempo=0.5, atempo=0.8
                "track": 0,
                "transition_out": {"kind": "crossfade", "duration_sec": 0.3},
            },
            {
                "id": "clip-b",
                "src_path": str(clip_b),
                "in_sec": 0.0,
                "out_sec": 2.0,
                "speed": 2.5,  # 0.8s eff duration, exercises chained atempo=2.0, atempo=1.25
                "track": 1,
                "transition_out": {"kind": "none", "duration_sec": 0.0},
            },
        ],
        "color_grade": {"brightness": 0.05, "contrast": 1.1, "saturation": 1.2, "gamma": 1.05},
        "captions_srt_path": str(srt),
        "output_fps": 24,
        "output_size": [320, 240],
    }

    val1 = nle.validate_edl(edl, ws)
    val2 = nle.validate_edl(edl, ws)
    assert val1["ok"] is True
    assert val1["edl_sha256"] == val2["edl_sha256"]
    assert val1["clip_count"] == 2
    assert val1["estimated_duration_sec"] == pytest.approx(3.0, abs=1e-4)

    argv = nle.build_ffmpeg_edl_argv(val1, out_xfade, ffmpeg_bin="ffmpeg", proxy=False)
    assert "-y" not in argv
    assert "-n" in argv
    # Strictly enforce protocol & demuxer whitelists immediately before EVERY -i input.
    input_indices = [idx for idx, tok in enumerate(argv) if tok == "-i"]
    assert len(input_indices) == 2
    for idx in input_indices:
        assert idx >= 4
        assert argv[idx - 4 : idx] == [
            "-protocol_whitelist",
            nle.SAFE_PROTOCOL_WHITELIST,
            "-format_whitelist",
            nle.SAFE_DEMUXER_WHITELIST,
        ]
    fc = argv[argv.index("-filter_complex") + 1]
    for token in ("trim=", "setpts=", "atrim=", "asetpts=", "atempo=0.500000", "atempo=2.000000", "xfade=", "acrossfade=", "eq=", "scale=320:240", "subtitles=filename="):
        assert token in fc, f"missing {token!r} in filter_complex: {fc}"

    res = nle.render_edl(edl, out_xfade, ws)
    assert res["ok"] is True
    assert res["edl_sha256"] == val1["edl_sha256"]
    assert res["sources_unchanged"] is True
    assert res["clip_count"] == 2
    assert res["ffmpeg_returncode"] == 0
    assert res["proxy"] is False
    assert res["bytes_out"] > 0
    assert out_xfade.is_file()
    assert res["output_sha256"] == sha256_file(out_xfade)
    assert sha256_file(clip_a) == sha_a_before
    assert sha256_file(clip_b) == sha_b_before

    meta_out = inspect_video(out_xfade, ws)
    assert meta_out["width"] == 320
    assert meta_out["height"] == 240
    assert meta_out["has_audio"] is True
    assert meta_out["duration_sec"] == pytest.approx(3.0, abs=0.4)

    # Non-overwrite safety & explicit overwrite=True.
    with pytest.raises(FileExistsError):
        nle.render_edl(edl, out_xfade, ws, overwrite=False)
    res_ow = nle.render_edl(edl, out_xfade, ws, overwrite=True)
    assert res_ow["ok"] is True and res_ow["sources_unchanged"] is True

    # Concat transition path (no crossfade).
    edl_concat = {
        "schema": "hexgenie.nle.edl.v1",
        "clips": [
            {"id": "c1", "src_path": str(clip_a), "in_sec": 0.0, "out_sec": 0.8, "speed": 1.0, "transition_out": {"kind": "none", "duration_sec": 0}},
            {"id": "c2", "src_path": str(clip_b), "in_sec": 0.0, "out_sec": 0.8, "speed": 1.0},
        ],
    }
    val_concat = nle.validate_edl(edl_concat, ws)
    argv_concat = nle.build_ffmpeg_edl_argv(val_concat, out_concat)
    assert "concat=n=2:v=1:a=0" in argv_concat[argv_concat.index("-filter_complex") + 1]
    res_concat = nle.render_edl(edl_concat, out_concat, ws)
    assert res_concat["ok"] is True and res_concat["sources_unchanged"] is True

    # Proxy render (caps to max_width=160, max_height=120).
    proxy_res = nle.render_proxy(clip_b, out_proxy, ws, max_width=160, max_height=120)
    assert proxy_res["ok"] is True
    assert proxy_res["proxy"] is True
    assert proxy_res["sources_unchanged"] is True
    assert proxy_res["clip_count"] == 1
    assert proxy_res["ffmpeg_returncode"] == 0
    assert proxy_res["target_size"] == [160, 120]
    proxy_meta = inspect_video(out_proxy, ws)
    assert proxy_meta["width"] == 160
    assert proxy_meta["height"] == 120
    assert sha256_file(clip_b) == sha_b_before


def test_validation_filter_injection_and_path_refusals(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    src = ws / "in.mp4"
    src.write_bytes(b"00")
    ext_srt = outside / "ext.srt"
    ext_srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n", encoding="utf-8")

    base_clip = {"id": "c0", "src_path": str(src), "in_sec": 0.0, "out_sec": 1.0, "speed": 1.0}

    # Caption filter-injection chars rejected in validate_edl AND build_ffmpeg_edl_argv.
    for bad_cap in (
        str(ws / "bad;semi.srt"),
        str(ws / "bad'quote.srt"),
        str(ws / "bad\nline.srt"),
        str(ws / "bad\x07ctrl.srt"),
        str(ws / "bad$var.srt"),
        str(ws / "bad|pipe.srt"),
    ):
        with pytest.raises(nle.VideoNleError):
            nle.validate_edl(
                {"schema": nle.EDL_SCHEMA, "clips": [base_clip], "captions_srt_path": bad_cap},
                ws,
                check_files_exist=False,
            )
        with pytest.raises(nle.VideoNleError):
            nle.build_ffmpeg_edl_argv(
                {"clips": [base_clip], "captions_srt_path": bad_cap, "workspace_root": str(ws)},
                ws / "out.mp4",
            )

    # Non-confined caption path rejected.
    with pytest.raises((UnsafeMediaPathError, nle.VideoNleError)):
        nle.validate_edl(
            {"schema": nle.EDL_SCHEMA, "clips": [base_clip], "captions_srt_path": str(ext_srt)},
            ws,
        )

    # dst == src rejected.
    with pytest.raises(nle.VideoNleError):
        nle.validate_edl(
            {"schema": nle.EDL_SCHEMA, "clips": [base_clip], "output_path": str(src)},
            ws,
        )
    with pytest.raises(nle.VideoNleError):
        nle.render_edl({"schema": nle.EDL_SCHEMA, "clips": [base_clip]}, src, ws, overwrite=True)
    with pytest.raises(nle.VideoNleError):
        nle.render_proxy(src, src, ws, overwrite=True)

    # Traversal and outside root rejected.
    with pytest.raises((UnsafeMediaPathError, nle.VideoNleError)):
        nle.validate_edl(
            {"schema": nle.EDL_SCHEMA, "clips": [{**base_clip, "src_path": "../escape.mp4"}]},
            ws,
            check_files_exist=False,
        )
    with pytest.raises((UnsafeMediaPathError, nle.VideoNleError)):
        nle.render_edl(
            {"schema": nle.EDL_SCHEMA, "clips": [base_clip]},
            outside / "escape.mp4",
            ws,
        )

    # Protected owner assets refused.
    for prot in (ws / "MOM Inc" / "video.mp4", ws / "owner-inputs-v2" / "clip.mp4", ws / "b2" / "clip.mp4"):
        with pytest.raises(PermissionError):
            nle.validate_edl(
                {"schema": nle.EDL_SCHEMA, "clips": [{**base_clip, "src_path": str(prot)}]},
                ws,
                check_files_exist=False,
            )

    # Hardlink write refused (st_nlink > 1).
    real_target = ws / "target_orig.mp4"
    real_target.write_bytes(b"orig")
    hard_dst = ws / "hardlink_dst.mp4"
    os.link(real_target, hard_dst)
    assert os.lstat(hard_dst).st_nlink > 1
    with pytest.raises(nle.VideoNleError, match="hardlink"):
        nle.render_edl({"schema": nle.EDL_SCHEMA, "clips": [base_clip]}, hard_dst, ws, overwrite=True)

    # Symlink write refused (if supported by OS permissions).
    sym_dst = ws / "symlink_dst.mp4"
    try:
        os.symlink(real_target, sym_dst)
    except (OSError, NotImplementedError):
        pass
    else:
        with pytest.raises(nle.VideoNleError, match="symlink"):
            nle.render_edl({"schema": nle.EDL_SCHEMA, "clips": [base_clip]}, sym_dst, ws, overwrite=True)

    # Schema and numeric range checks.
    bad_edls = [
        {"schema": "wrong", "clips": [base_clip]},
        {"schema": nle.EDL_SCHEMA, "clips": []},
        {"schema": nle.EDL_SCHEMA, "clips": [{**base_clip, "id": f"c{i}"} for i in range(65)]},
        {"schema": nle.EDL_SCHEMA, "clips": [base_clip, base_clip]},  # duplicate id
        {"schema": nle.EDL_SCHEMA, "clips": [{**base_clip, "in_sec": 2.0, "out_sec": 1.0}]},
        {"schema": nle.EDL_SCHEMA, "clips": [{**base_clip, "speed": 0.1}]},
        {"schema": nle.EDL_SCHEMA, "clips": [{**base_clip, "speed": 5.0}]},
        {"schema": nle.EDL_SCHEMA, "clips": [{**base_clip, "track": 8}]},
        {"schema": nle.EDL_SCHEMA, "clips": [base_clip], "output_size": [321, 240]},
        {"schema": nle.EDL_SCHEMA, "clips": [base_clip], "output_size": [32, 32]},
        {"schema": nle.EDL_SCHEMA, "clips": [base_clip], "color_grade": {"gamma": 0.1}},
        {"schema": nle.EDL_SCHEMA, "clips": [base_clip], "color_grade": {"bogus": 1.0}},
        {
            "schema": nle.EDL_SCHEMA,
            "clips": [
                {**base_clip, "id": "a", "transition_out": {"kind": "crossfade", "duration_sec": 1.5}},
                {**base_clip, "id": "b"},
            ],
        },
    ]
    for bad in bad_edls:
        with pytest.raises(nle.VideoNleError):
            nle.validate_edl(bad, ws, check_files_exist=False)


def test_refuse_broadcast_direct():
    with pytest.raises(nle.BroadcastBlockedError) as exc1:
        nle.refuse_broadcast()
    assert isinstance(exc1.value, PermissionError)
    assert "BLOCKED: needs grant" in str(exc1.value)
    assert "HIVE-341-360" in str(exc1.value)

    with pytest.raises(nle.BroadcastBlockedError) as exc2:
        nle.refuse_broadcast("rtmp_push", "rtmp://example.invalid/live")
    assert "BLOCKED: needs grant" in str(exc2.value)


@pytest.mark.skipif(not _has_real_ffmpeg(), reason="FFmpeg binary not installed")
def test_routes_auth_guest_stop_m3_and_broadcast(tmp_path: Path):
    app, info = _make_test_app(tmp_path)
    ws: Path = info["ws"]
    state: dict[str, Any] = info["state"]
    src = ws / "route_src.mp4"
    generate_synthetic_video(src, ws, duration_sec=1.2, width=320, height=240, fps=24)

    edl = {
        "schema": nle.EDL_SCHEMA,
        "clips": [{"id": "r0", "src_path": str(src), "in_sec": 0.0, "out_sec": 1.0, "speed": 1.0}],
    }
    user_hdr = {"x-hg-token": "user-token", "origin": "http://127.0.0.1:8787"}
    hive_hdr = {"x-hg-token": "hive-token", "origin": "http://127.0.0.1:8787"}
    bad_origin_hdr = {"x-hg-token": "user-token", "origin": "https://evil.example"}

    client = TestClient(app)

    # Auth & Origin checks.
    assert client.get("/api/f15/video/status").status_code == 401
    assert client.get("/api/f15/video/status", headers=bad_origin_hdr).status_code == 403

    r_status = client.get("/api/f15/video/status", headers=user_hdr)
    assert r_status.status_code == 200
    assert r_status.json()["ok"] is True
    assert r_status.json()["broadcast_status"] == "BLOCKED: needs grant"

    # Broadcast always 403 even for authenticated user, guest, stopped, or malformed body.
    r_bc = client.post("/api/f15/video/broadcast", headers=user_hdr, json={"action": "stream", "target": "live"})
    assert r_bc.status_code == 403
    assert r_bc.json()["status"] == "BLOCKED"
    assert "BLOCKED: needs grant" in r_bc.json()["reason"]
    assert client.post("/api/f15/video/broadcast", headers=user_hdr, content=b"{bad-json").status_code == 403
    assert client.post("/api/f15/video/broadcast").status_code == 401

    # Validate endpoint: user ok, M3 hive 403, guest 403.
    assert client.post("/api/f15/video/edl/validate", headers=user_hdr, json={"edl": edl}).status_code == 200
    assert client.post("/api/f15/video/edl/validate", headers=hive_hdr, json={"edl": edl}).status_code == 403
    state["guest"] = True
    assert client.post("/api/f15/video/edl/validate", headers=user_hdr, json={"edl": edl}).status_code == 403
    assert client.post("/api/f15/video/edl/render", headers=user_hdr, json={"edl": edl, "dst_path": "out.mp4"}).status_code == 403
    assert client.post("/api/f15/video/proxy", headers=user_hdr, json={"src_path": str(src), "dst_path": "p.mp4"}).status_code == 403
    state["guest"] = False

    # STOP latch -> 423 on mutations.
    state["stopped"] = True
    assert client.post("/api/f15/video/edl/render", headers=user_hdr, json={"edl": edl, "dst_path": "out.mp4"}).status_code == 423
    assert client.post("/api/f15/video/proxy", headers=user_hdr, json={"src_path": str(src), "dst_path": "p.mp4"}).status_code == 423
    state["stopped"] = False

    # M3 actor -> 403 on mutations.
    assert client.post("/api/f15/video/edl/render", headers=hive_hdr, json={"edl": edl, "dst_path": "out.mp4"}).status_code == 403
    assert client.post("/api/f15/video/proxy", headers=hive_hdr, json={"src_path": str(src), "dst_path": "p.mp4"}).status_code == 403

    # Real render & proxy via HTTP API.
    r_render = client.post("/api/f15/video/edl/render", headers=user_hdr, json={"edl": edl, "dst_path": "api_out.mp4"})
    assert r_render.status_code == 200
    assert r_render.json()["ok"] is True
    assert r_render.json()["sources_unchanged"] is True
    assert (ws / "api_out.mp4").is_file()

    # Non-overwrite conflict -> 409.
    assert client.post("/api/f15/video/edl/render", headers=user_hdr, json={"edl": edl, "dst_path": "api_out.mp4"}).status_code == 409

    r_proxy = client.post(
        "/api/f15/video/proxy",
        headers=user_hdr,
        json={"src_path": str(src), "dst_path": "api_proxy.mp4", "max_width": 160, "max_height": 120},
    )
    assert r_proxy.status_code == 200
    assert r_proxy.json()["proxy"] is True
    assert r_proxy.json()["sources_unchanged"] is True
    assert (ws / "api_proxy.mp4").is_file()


@pytest.mark.skipif(not _has_real_ffmpeg(), reason="FFmpeg binary not installed")
def test_ffconcat_disguised_playlist_exfiltration_refused(tmp_path: Path):
    """I1 regression: disguised cat.mp4 ffconcat playlists are refused by probe, render, proxy, and ffmpeg."""
    ws = tmp_path / "ws"
    outside = tmp_path / "outside"
    ws.mkdir()
    outside.mkdir()

    outside_target = outside / "secret_outside.mp4"
    inside_target = ws / "secret_inside.mp4"
    legit_clip = ws / "legit.mp4"
    generate_synthetic_video(outside_target, outside, duration_sec=1.0, width=160, height=120, fps=24)
    generate_synthetic_video(inside_target, ws, duration_sec=1.0, width=160, height=120, fps=24)
    generate_synthetic_video(legit_clip, ws, duration_sec=1.0, width=160, height=120, fps=24)

    cat_outside = ws / "cat.mp4"
    cat_outside.write_text(
        f"ffconcat version 1.0\nfile '{outside_target.as_posix()}'\n",
        encoding="utf-8",
    )
    cat_inside = ws / "cat_inside.mp4"
    cat_inside.write_text(
        "ffconcat version 1.0\nfile 'secret_inside.mp4'\n",
        encoding="utf-8",
    )

    for disguised in (cat_outside, cat_inside):
        with pytest.raises(nle.VideoNleError, match="(?i)whitelist"):
            nle._probe_video_safe(disguised, ws)

        edl_single = {
            "schema": nle.EDL_SCHEMA,
            "clips": [{"id": "evil", "src_path": str(disguised), "in_sec": 0.0, "out_sec": 0.5, "speed": 1.0}],
        }
        out_single = ws / f"out_{disguised.stem}.mp4"
        with pytest.raises(nle.VideoNleError, match="(?i)whitelist"):
            nle.render_edl(edl_single, out_single, ws)
        assert not out_single.exists()

        out_proxy = ws / f"proxy_{disguised.stem}.mp4"
        with pytest.raises(nle.VideoNleError, match="(?i)whitelist"):
            nle.render_proxy(disguised, out_proxy, ws)
        assert not out_proxy.exists()

        # Also prove FFmpeg itself rejects a multi-clip argv when clip #1 is disguised ffconcat
        # (proving whitelists are applied strictly BEFORE EVERY -i, not only input #0).
        edl_multi = nle.validate_edl(
            {
                "schema": nle.EDL_SCHEMA,
                "clips": [
                    {"id": "ok0", "src_path": str(legit_clip), "in_sec": 0.0, "out_sec": 0.5, "speed": 1.0},
                    {"id": "evil1", "src_path": str(disguised), "in_sec": 0.0, "out_sec": 0.5, "speed": 1.0},
                ],
            },
            ws,
        )
        out_direct = ws / f"direct_{disguised.stem}.mp4"
        argv = nle.build_ffmpeg_edl_argv(
            edl_multi,
            out_direct,
            ffmpeg_bin=str(find_ffmpeg_binary("ffmpeg")),
            clip_has_audio=[True, True],
        )
        proc = subprocess.run(argv, shell=False, capture_output=True, text=True, timeout=30, check=False)
        assert proc.returncode != 0
        assert "whitelist" in (proc.stderr or "").lower()
        assert not out_direct.exists()


def test_hardlink_reserved_83_bidi_ads_and_junction_refusals(tmp_path: Path):
    """I2 regression: hardlinks on reads/captions/writes, reserved names, 8.3, BiDi, ADS, and junctions refused."""
    ws = tmp_path / "ws"
    outside = tmp_path / "outside"
    ws.mkdir()
    outside.mkdir()

    legit_src = ws / "legit.mp4"
    legit_src.write_bytes(b"00")
    legit_srt = _write_srt(ws / "legit.srt")

    # 1. Hardlinked source clip refused on validate_edl, render_edl, render_proxy, _probe_video_safe,
    #    build_ffmpeg_edl_argv, and OpenStudioConnector.build_project_plan.
    orig_clip = ws / "orig_clip.mp4"
    orig_clip.write_bytes(b"00")
    hard_clip = ws / "hard_clip.mp4"
    os.link(orig_clip, hard_clip)
    assert os.lstat(hard_clip).st_nlink > 1

    hard_clip_edl = {
        "schema": nle.EDL_SCHEMA,
        "clips": [{"id": "hc0", "src_path": str(hard_clip), "in_sec": 0.0, "out_sec": 1.0, "speed": 1.0}],
    }
    with pytest.raises(nle.VideoNleError, match="hardlink"):
        nle.validate_edl(hard_clip_edl, ws)
    with pytest.raises(nle.VideoNleError, match="hardlink"):
        nle.render_edl(hard_clip_edl, ws / "out_hc.mp4", ws)
    with pytest.raises(nle.VideoNleError, match="hardlink"):
        nle.render_proxy(hard_clip, ws / "out_hc_proxy.mp4", ws)
    with pytest.raises(nle.VideoNleError, match="hardlink"):
        nle._probe_video_safe(hard_clip, ws)
    with pytest.raises(nle.VideoNleError, match="hardlink"):
        nle.build_ffmpeg_edl_argv(
            {"clips": hard_clip_edl["clips"], "workspace_root": str(ws)},
            ws / "out_hc_argv.mp4",
        )
    with pytest.raises(nle.VideoNleError, match="hardlink"):
        nle.OpenStudioConnector().build_project_plan("Demo", [hard_clip], ws)

    # 2. Hardlinked .srt caption file refused on validate_edl, render_edl, and build_ffmpeg_edl_argv.
    orig_srt = _write_srt(ws / "orig_cap.srt")
    hard_srt = ws / "hard_cap.srt"
    os.link(orig_srt, hard_srt)
    assert os.lstat(hard_srt).st_nlink > 1

    base_clip = {"id": "c0", "src_path": str(legit_src), "in_sec": 0.0, "out_sec": 1.0, "speed": 1.0}
    hard_srt_edl = {
        "schema": nle.EDL_SCHEMA,
        "clips": [base_clip],
        "captions_srt_path": str(hard_srt),
    }
    with pytest.raises(nle.VideoNleError, match="hardlink"):
        nle.validate_edl(hard_srt_edl, ws)
    with pytest.raises(nle.VideoNleError, match="hardlink"):
        nle.render_edl(hard_srt_edl, ws / "out_hs.mp4", ws)
    with pytest.raises(nle.VideoNleError, match="hardlink"):
        nle.build_ffmpeg_edl_argv(
            {"clips": [base_clip], "captions_srt_path": str(hard_srt), "workspace_root": str(ws)},
            ws / "out_hs_argv.mp4",
        )

    # 3. Windows reserved device names (with/without extension, superscript variants) refused everywhere.
    reserved_video_names = [
        "CON.mp4",
        str(ws / "CON.mp4"),
        "PRN.mp4",
        "AUX.mp4",
        "NUL.mp4",
        "COM1.mp4",
        "LPT9.mp4",
        "COM\u00b9.mp4",
        "LPT\u00b2.mp4",
        "con .mp4",
    ]
    for bad_v in reserved_video_names:
        with pytest.raises(nle.VideoNleError):
            nle.validate_edl(
                {"schema": nle.EDL_SCHEMA, "clips": [{**base_clip, "src_path": bad_v}]},
                ws,
                check_files_exist=False,
            )
        with pytest.raises(nle.VideoNleError):
            nle.validate_edl(
                {"schema": nle.EDL_SCHEMA, "clips": [base_clip], "output_path": bad_v},
                ws,
                check_files_exist=False,
            )
        with pytest.raises(nle.VideoNleError):
            nle.render_edl({"schema": nle.EDL_SCHEMA, "clips": [base_clip]}, bad_v, ws)

    for bad_cap in ("CON.srt", "AUX.srt", "LPT\u00b3.srt", "PROGRA~1/cap.srt", "cap.srt:stream"):
        with pytest.raises(nle.VideoNleError):
            nle.validate_edl(
                {"schema": nle.EDL_SCHEMA, "clips": [base_clip], "captions_srt_path": bad_cap},
                ws,
                check_files_exist=False,
            )

    # 4. 8.3 short-name components, trailing dots/spaces, ADS/colons, BiDi/zero-width, UNC/device prefixes.
    unsafe_paths = [
        "PROGRA~1/out.mp4",
        str(ws / "PROGRA~1" / "out.mp4"),
        "CLIP~1.mp4",
        "trail.mp4.",
        "trail.mp4 ",
        "dir./out.mp4",
        "dir /out.mp4",
        "clip.mp4:Zone.Identifier",
        str(ws / "clip.mp4:$DATA"),
        "clip\u202e4pm.mp4",
        "clip\u200b.mp4",
        "clip\ufeff.mp4",
        r"\\?\C:\Windows\System32\clip.mp4",
        r"\\.\CON.mp4",
        r"\\server\share\clip.mp4",
        "clip\x00.mp4",
    ]
    for bad_p in unsafe_paths:
        with pytest.raises((nle.VideoNleError, UnsafeMediaPathError)):
            nle.validate_edl(
                {"schema": nle.EDL_SCHEMA, "clips": [{**base_clip, "src_path": bad_p}]},
                ws,
                check_files_exist=False,
            )
        with pytest.raises((nle.VideoNleError, UnsafeMediaPathError)):
            nle.render_edl({"schema": nle.EDL_SCHEMA, "clips": [base_clip]}, bad_p, ws)
        with pytest.raises((nle.VideoNleError, UnsafeMediaPathError)):
            nle.render_proxy(legit_src, bad_p, ws)

    # 5. Valid caption file still passes validate_edl cleanly.
    ok_val = nle.validate_edl(
        {"schema": nle.EDL_SCHEMA, "clips": [base_clip], "captions_srt_path": str(legit_srt)},
        ws,
    )
    assert ok_val["ok"] is True

    # 6. Windows directory junction inside workspace pointing outside is refused on reads and writes.
    if sys.platform == "win32":
        junc_dir = ws / "junc_escape"
        outside_clip = outside / "junc_clip.mp4"
        outside_clip.write_bytes(b"00")
        mk = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(junc_dir), str(outside)],
            shell=False,
            capture_output=True,
            text=True,
            check=False,
        )
        if mk.returncode == 0 and junc_dir.exists():
            try:
                with pytest.raises((nle.VideoNleError, UnsafeMediaPathError)):
                    nle.validate_edl(
                        {"schema": nle.EDL_SCHEMA, "clips": [{**base_clip, "src_path": str(junc_dir / "junc_clip.mp4")}]},
                        ws,
                    )
                with pytest.raises((nle.VideoNleError, UnsafeMediaPathError)):
                    nle.render_edl(
                        {"schema": nle.EDL_SCHEMA, "clips": [base_clip]},
                        junc_dir / "escape_out.mp4",
                        ws,
                    )
            finally:
                subprocess.run(["cmd", "/c", "rmdir", str(junc_dir)], shell=False, capture_output=True, check=False)


def test_routes_broadcast_all_verbs_and_nonblocking_to_thread(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """I3 + Minor regression: /broadcast refuses all HTTP verbs with 403 BLOCKED; routes run via asyncio.to_thread."""
    app, info = _make_test_app(tmp_path)
    ws: Path = info["ws"]
    src = ws / "nb_src.mp4"
    src.write_bytes(b"00")

    user_hdr = {"x-hg-token": "user-token", "origin": "http://127.0.0.1:8787"}
    client = TestClient(app)

    # Every HTTP verb on /api/f15/video/broadcast returns 403 BLOCKED (never 405).
    for method in ("GET", "POST", "PUT", "DELETE", "PATCH"):
        resp = client.request(method, "/api/f15/video/broadcast", headers=user_hdr)
        assert resp.status_code == 403, f"{method} /broadcast returned {resp.status_code}"
        body = resp.json()
        assert body["status"] == "BLOCKED"
        assert "BLOCKED: needs grant" in body["reason"]
        # Unauthenticated requests still fail auth with 401.
        unauth = client.request(method, "/api/f15/video/broadcast")
        assert unauth.status_code == 401

    # Add a /api/stop endpoint on the same FastAPI app to prove long renders never block the event loop.
    stop_called = threading.Event()

    @app.post("/api/stop")
    async def api_stop() -> dict[str, Any]:
        stop_called.set()
        return {"ok": True, "stopped": True}

    render_started = threading.Event()
    loop_thread_id = threading.get_ident()
    observed_threads: dict[str, int] = {}

    def _slow_render_edl(edl: dict[str, Any], dst_path: Any, workspace_root: Any, **kwargs: Any) -> dict[str, Any]:
        observed_threads["render_edl"] = threading.get_ident()
        render_started.set()
        # Wait for /api/stop to run concurrently on the event loop; would deadlock if event loop were blocked!
        assert stop_called.wait(timeout=3.0), "render_edl blocked event loop so /api/stop could not run"
        return {"ok": True, "stub": "render_edl"}

    def _stub_validate_edl(edl: dict[str, Any], workspace_root: Any, **kwargs: Any) -> dict[str, Any]:
        observed_threads["validate_edl"] = threading.get_ident()
        return {"ok": True, "stub": "validate_edl"}

    def _stub_render_proxy(src_path: Any, dst_path: Any, workspace_root: Any, **kwargs: Any) -> dict[str, Any]:
        observed_threads["render_proxy"] = threading.get_ident()
        return {"ok": True, "stub": "render_proxy"}

    monkeypatch.setattr(routes_f15_video, "render_edl", _slow_render_edl)
    monkeypatch.setattr(routes_f15_video, "validate_edl", _stub_validate_edl)
    monkeypatch.setattr(routes_f15_video, "render_proxy", _stub_render_proxy)

    edl = {
        "schema": nle.EDL_SCHEMA,
        "clips": [{"id": "c0", "src_path": str(src), "in_sec": 0.0, "out_sec": 1.0, "speed": 1.0}],
    }

    async def _exercise_nonblocking() -> None:
        nonlocal loop_thread_id
        loop_thread_id = threading.get_ident()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as ac:
            render_task = asyncio.create_task(
                ac.post("/api/f15/video/edl/render", headers=user_hdr, json={"edl": edl, "dst_path": "out.mp4"})
            )
            # Yield until render_edl is running inside its worker thread.
            for _ in range(100):
                if render_started.is_set():
                    break
                await asyncio.sleep(0.01)
            assert render_started.is_set(), "render_edl worker thread did not start"

            # /api/stop must complete while render_edl is still blocked in the worker thread!
            stop_resp = await ac.post("/api/stop")
            assert stop_resp.status_code == 200
            assert stop_resp.json()["stopped"] is True

            render_resp = await render_task
            assert render_resp.status_code == 200
            assert render_resp.json()["stub"] == "render_edl"

            val_resp = await ac.post("/api/f15/video/edl/validate", headers=user_hdr, json={"edl": edl})
            assert val_resp.status_code == 200
            proxy_resp = await ac.post(
                "/api/f15/video/proxy",
                headers=user_hdr,
                json={"src_path": str(src), "dst_path": "p.mp4"},
            )
            assert proxy_resp.status_code == 200

    asyncio.run(_exercise_nonblocking())
    for name in ("render_edl", "validate_edl", "render_proxy"):
        assert name in observed_threads
        assert observed_threads[name] != loop_thread_id, f"{name} ran on event-loop thread instead of to_thread"


def test_caption_content_validation_rejects_non_caption_directives(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    src = ws / "clip.mp4"
    src.write_bytes(b"00")
    for name, body in (
        ("evil_ffconcat.srt", "ffconcat version 1.0\nfile 'secret.mp4'\n"),
        ("evil_dash.srt", "<MPD xmlns='urn:mpeg:dash:schema:mpd:2011'></MPD>"),
        ("evil_hls.vtt", "#EXTM3U\nhttp://127.0.0.1:9999/x.ts\n"),
        ("bad_vtt.vtt", "1\n00:00:00,000 --> 00:00:01,000\nhi\n"),
        ("bad_srt.srt", "plain text with no cue timestamps\n"),
    ):
        cap = ws / name
        cap.write_text(body, encoding="utf-8")
        edl = nle.validate_edl(
            {
                "schema": nle.EDL_SCHEMA,
                "clips": [{"id": "c0", "src_path": str(src), "in_sec": 0.0, "out_sec": 1.0, "speed": 1.0}],
                "captions_srt_path": str(cap),
            },
            ws,
        )
        with pytest.raises(nle.VideoNleError):
            nle.build_ffmpeg_edl_argv(edl, ws / "out.mp4", clip_has_audio=[False])

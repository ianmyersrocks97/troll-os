"""Tests for COMP-06 declarative App Bridge (fixed argv, shell=False, disable-scripts, M3)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from scaffold.v4_forge.app_bridge import detect_apps, load_bridge_config, open_in_app, prepare_open


def test_detect_apps_installed_vs_missing_and_no_agpl():
    cfg = load_bridge_config()
    assert all("AGPL" not in str(v.get("spdx", "")).upper() for v in cfg.values())

    found = detect_apps(which_fn=lambda name: "/usr/bin/blender" if name == "blender" else None)
    assert found["blender"]["installed"] is True and found["blender"]["status"] == "installed"
    assert found["gimp"]["installed"] is False and found["gimp"]["status"] == "not installed"


def test_blend_open_disables_autoexec_and_uses_fixed_argv_no_shell(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    blend = ws / "scene.blend"
    blend.write_bytes(b"BLENDER")

    called = []

    def fake_runner(argv, *, shell):
        called.append((argv, shell))

    res = open_in_app(
        "blender",
        blend,
        ws,
        actor="user",
        dry_run=False,
        runner=fake_runner,
        which_fn=lambda name: "/usr/bin/blender" if name == "blender" else None,
    )
    assert res["ok"] is True and res["launched"] is True and res["shell"] is False
    assert called[0][1] is False
    assert "--disable-autoexec" in called[0][0]
    assert called[0][0][-1] == str(blend.resolve())


def test_refuses_risky_without_disable_scripts_and_bad_actor_and_traversal(tmp_path: Path, monkeypatch):
    from scaffold.v4_forge import app_bridge as ab

    ws = tmp_path / "ws"
    ws.mkdir()
    blend = ws / "scene.blend"
    blend.write_bytes(b"BLENDER")

    with pytest.raises(PermissionError, match="M3"):
        prepare_open("blender", blend, ws, actor="hive", which_fn=lambda _n: "/usr/bin/blender")

    bad_cfg = {
        "unsafe_blender": {
            "executables": ["blender"],
            "allowed_extensions": [".blend"],
            "embedded_script_risk": True,
            "disable_scripts_args": [],
        }
    }
    with pytest.raises(PermissionError, match="disable_scripts_args"):
        prepare_open("unsafe_blender", blend, ws, actor="user", apps=bad_cfg, which_fn=lambda _n: "/usr/bin/blender")

    # Godot projects are refused because no reviewed safe read-only flag is configured.
    godot_file = ws / "project.godot"
    godot_file.write_text("[application]\n", encoding="utf-8")
    with pytest.raises(PermissionError, match="disable_scripts_args"):
        prepare_open("godot", godot_file, ws, actor="user", which_fn=lambda _n: "/usr/bin/godot")

    # VSCodium must not include --disable-workspace-trust and must refuse .cmd/.bat launchers.
    cfg = load_bridge_config()
    assert "--disable-workspace-trust" not in cfg["vscodium"]["disable_scripts_args"]
    assert "codium.cmd" not in cfg["vscodium"]["executables"]
    py_file = ws / "a&b.py"
    py_file.write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(PermissionError, match="batch/script"):
        prepare_open("vscodium", py_file, ws, actor="user", which_fn=lambda _n: "C:\\VSCodium\\codium.cmd")

    # When both codium.CMD and VSCodium.exe exist, _locate skips the batch shim and picks VSCodium.exe.
    picked = prepare_open(
        "vscodium",
        py_file,
        ws,
        actor="user",
        which_fn=lambda n: "C:\\VSCodium\\codium.CMD" if n == "codium" else ("C:\\VSCodium\\VSCodium.exe" if n == "VSCodium.exe" else None),
    )
    assert picked["ok"] is True and picked["argv"][0].endswith("VSCodium.exe")

    # Unreviewed disable_scripts_args rejected even when non-empty.
    tampered_cfg = {
        "blender": {
            "executables": ["blender"],
            "allowed_extensions": [".blend"],
            "embedded_script_risk": True,
            "disable_scripts_args": ["--bogus-flag"],
        }
    }
    with pytest.raises(PermissionError, match="reviewed disable_scripts_args"):
        prepare_open("blender", blend, ws, actor="user", apps=tampered_cfg, which_fn=lambda _n: "/usr/bin/blender")

    # FFmpeg does not support bare direct open.
    vid = ws / "clip.mp4"
    vid.write_bytes(b"mp4")
    with pytest.raises(ValueError, match="direct file open"):
        prepare_open("ffmpeg", vid, ws, actor="user", which_fn=lambda _n: "/usr/bin/ffmpeg")

    with pytest.raises(PermissionError):
        prepare_open("blender", "../evil.blend", ws, actor="user", which_fn=lambda _n: "/usr/bin/blender")

    with pytest.raises(KeyError):
        prepare_open("unknown_app", blend, ws, actor="user", which_fn=lambda _n: "/usr/bin/x")

    # Unconditional link/reparse check on all hosts.
    monkeypatch.setattr(ab, "_is_link", lambda p: Path(p) == blend)
    with pytest.raises(PermissionError, match="symlink/junction"):
        prepare_open("blender", blend, ws, actor="user", which_fn=lambda _n: "/usr/bin/blender")


def test_symlink_refused(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    outside = tmp_path / "outside.blend"
    outside.write_bytes(b"BLENDER")
    link = ws / "sym.blend"
    try:
        os.symlink(outside, link)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable on this host: {exc}")
    with pytest.raises(PermissionError):
        prepare_open("blender", link, ws, actor="user", which_fn=lambda _n: "/usr/bin/blender")


def test_browsers_refuse_script_capable_extensions_and_editors_keep_html(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    pdf = ws / "doc.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    html = ws / "page.html"
    html.write_text("<script>alert(1)</script>", encoding="utf-8")
    htm = ws / "page.htm"
    htm.write_text("<p>hi</p>", encoding="utf-8")
    svg = ws / "pic.svg"
    svg.write_text("<svg></svg>", encoding="utf-8")

    cfg = load_bridge_config()
    for browser in ("chrome", "edge"):
        assert cfg[browser]["allowed_extensions"] == [".pdf"]
        ok_pdf = prepare_open(browser, pdf, ws, actor="user", which_fn=lambda _n: f"/usr/bin/{browser}")
        assert ok_pdf["ok"] is True
        for f in (html, htm, svg):
            with pytest.raises(ValueError, match="not allowed"):
                prepare_open(browser, f, ws, actor="user", which_fn=lambda _n: f"/usr/bin/{browser}")
        # Even if YAML were tampered to re-add .html/.htm/.svg, _SCRIPT_RISK_EXTS fails closed.
        tampered = {
            browser: {
                "executables": [browser],
                "allowed_extensions": [".html", ".htm", ".svg", ".pdf"],
                "embedded_script_risk": False,
                "disable_scripts_args": [],
            }
        }
        for f in (html, htm, svg):
            with pytest.raises(PermissionError, match="reviewed disable_scripts_args"):
                prepare_open(browser, f, ws, actor="user", apps=tampered, which_fn=lambda _n: f"/usr/bin/{browser}")

    # VSCodium / VS Code retain reviewed --disable-extensions for .html.
    for editor in ("vscodium", "vscode"):
        res = prepare_open(editor, html, ws, actor="user", which_fn=lambda _n: f"/usr/bin/{editor}")
        assert res["ok"] is True and "--disable-extensions" in res["argv"]

"""Unit tests for Focus 16 Wave 1 Lane 1: scaffold.game_forge."""
from __future__ import annotations

from collections import deque
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

import scaffold.game_forge as game_forge
from scaffold.game_forge.engine_exporters import (
    ALLOWED_ENGINE_EXTS,
    export_engine_project,
)
from scaffold.game_forge.html_exporter import (
    STRICT_GAME_CSP,
    build_html_game,
    export_html_game,
)
from scaffold.game_forge.opengame_adapter import (
    OPENGAME_LICENSE,
    OPENGAME_PINNED_COMMIT,
    OPENGAME_ROOT,
    OpenGameAdapter,
)
from scaffold.game_forge.project_schema import (
    CalmDesignError,
    GameForgeError,
    MAX_ENTITIES,
    MAX_GRID_H,
    MAX_GRID_W,
    MAX_LEVELS,
    ProtectedGamePathError,
    UnsafeGamePathError,
    VALID_GENRES,
    X51_BLOCKLIST,
    confine_game_path,
    default_sample_project,
    validate_game_project,
    write_text_atomic_confined,
)


def _is_reachable(level: dict, grid_w: int, grid_h: int) -> bool:
    blocked = {tuple(p) for p in level["walls"]} | {tuple(p) for p in level["hazards"]}
    start = tuple(level["spawn"])
    goal = tuple(level["goal"])
    queue = deque([start])
    seen = {start}
    while queue:
        x, y = queue.popleft()
        if (x, y) == goal:
            return True
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < grid_w and 0 <= ny < grid_h and (nx, ny) not in blocked:
                if (nx, ny) not in seen:
                    seen.add((nx, ny))
                    queue.append((nx, ny))
    return False


# ---------------------------------------------------------------------------
# Package & default genre schema tests
# ---------------------------------------------------------------------------

def test_lazy_exports_and_metadata() -> None:
    assert game_forge.CHARTER_SECTION == "HIVE-361..400"
    assert game_forge.HANDSFREE_LEVEL == "H0"
    assert game_forge.DATA_CLASS_MAX == "P1"
    assert game_forge.REGISTRY_ENTRY == "scaffold.game_forge"
    assert game_forge.STRICT_GAME_CSP == STRICT_GAME_CSP
    assert game_forge.OpenGameAdapter is OpenGameAdapter
    assert callable(game_forge.validate_game_project)


@pytest.mark.parametrize("genre", VALID_GENRES)
def test_default_sample_projects_valid_and_reachable(genre: str) -> None:
    project = default_sample_project(genre)
    revalidated = validate_game_project(project)
    assert revalidated == project
    assert project["genre"] == genre
    assert 1 <= len(project["levels"]) <= MAX_LEVELS
    for level in project["levels"]:
        assert _is_reachable(level, project["grid_w"], project["grid_h"])


def test_default_sample_project_rejects_invalid_genre() -> None:
    with pytest.raises(GameForgeError):
        default_sample_project("battle-royale")


# ---------------------------------------------------------------------------
# Schema validation rejection tests
# ---------------------------------------------------------------------------

def test_schema_rejections() -> None:
    base = default_sample_project("puzzle")

    with pytest.raises(GameForgeError):
        validate_game_project("not-a-dict")  # type: ignore[arg-type]

    for bad_title in ("", "   ", "A" * 81, "Line1\nLine2", "Null\x00Byte"):
        p = dict(base, title=bad_title)
        with pytest.raises(GameForgeError):
            validate_game_project(p)

    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, genre="shooter"))

    # Bool masquerading as int.
    for key in ("grid_w", "grid_h"):
        with pytest.raises(GameForgeError):
            validate_game_project(dict(base, **{key: True}))
        with pytest.raises(GameForgeError):
            validate_game_project(dict(base, **{key: 3}))
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, grid_w=MAX_GRID_W + 1))
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, grid_h=MAX_GRID_H + 1))

    lvl = dict(base["levels"][0])
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=[dict(lvl, spawn=[True, 1])]))
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=[dict(lvl, par_ticks=False)]))
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=[dict(lvl, par_ticks=9)]))
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=[dict(lvl, par_ticks=5001)]))

    # Level count bounds and duplicate IDs.
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=[]))
    many_levels = [dict(lvl, id=f"lvl-{i}") for i in range(MAX_LEVELS + 1)]
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=many_levels))
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=[dict(lvl, id="dup"), dict(lvl, id="dup")]))

    # Out-of-bounds coordinates.
    for bad_coord in ([-1, 0], [0, -1], [base["grid_w"], 0], [0, base["grid_h"]]):
        with pytest.raises(GameForgeError):
            validate_game_project(dict(base, levels=[dict(lvl, spawn=bad_coord)]))
        with pytest.raises(GameForgeError):
            validate_game_project(dict(base, levels=[dict(lvl, walls=[bad_coord])]))

    # spawn == hazard / spawn == wall / goal == hazard / goal == wall.
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=[dict(lvl, hazards=[lvl["spawn"]])]))
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=[dict(lvl, walls=[lvl["spawn"]])]))
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=[dict(lvl, hazards=[lvl["goal"]])]))
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=[dict(lvl, walls=[lvl["goal"]])]))

    # Entity cap (> MAX_ENTITIES including duplicate wall entries).
    huge = dict(base, grid_w=32, grid_h=32)
    many_walls = [[x % 32, (x // 32) % 32] for x in range(MAX_ENTITIES)]
    with pytest.raises(GameForgeError):
        validate_game_project(
            dict(
                huge,
                levels=[
                    dict(
                        id="full",
                        name="Crowded",
                        spawn=[31, 31],
                        goal=[30, 31],
                        walls=many_walls,
                        hazards=[],
                        collectibles=[],
                        par_ticks=50,
                    )
                ],
            )
        )
    dup_walls = [[0, 0]] * (MAX_ENTITIES + 1)
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=[dict(lvl, walls=dup_walls)]))

    # Palette & controls validation.
    for bad_hex in ("red", "#fff", "#12345678", "#12345g", "url(x)"):
        with pytest.raises(GameForgeError):
            validate_game_project(dict(base, palette={"bg": bad_hex}))
    for bad_key in ("", "Space Bar", "x);alert(1)//", "ArrowDiagonal"):
        with pytest.raises(GameForgeError):
            validate_game_project(dict(base, controls={"up": bad_key}))


# ---------------------------------------------------------------------------
# X51 calm-design blocklist tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("term", X51_BLOCKLIST)
def test_x51_blocklist_terms_rejected_in_title(term: str) -> None:
    project = default_sample_project("arcade")
    project["title"] = f"Calm {term} adventure"
    with pytest.raises(CalmDesignError):
        validate_game_project(project)


@pytest.mark.parametrize(
    "variant",
    [
        "\uff47\uff41\uff43\uff48\uff41",  # NFKC fullwidth "gacha"
        "l\u200boot\u200bbox",  # zero-width spaces
        "g\u0301a\u0300cha",  # combining diacritical marks
        "l-o-o-t-b-o-x",  # hyphen-separated
        "daily__login--reward",  # separator variants
        "pay.to.win",
        "f\u200d-\u200co-\u2060m-o",
        "BATTLE_PASS",
        "f o m o",
        "s t r e a k",
        "l o o t b o x",
        "l\u043eotbox",  # Cyrillic о
        "g\u0430ch\u0430",  # Cyrillic а
        "\u0455treak",  # Cyrillic ѕ
        "f\u03bfm\u03bf",  # Greek ο
        "F\u200bOMO Str\u00e9ak",  # f16-h02 zero-width + combining/precomposed accent
    ],
)
def test_x51_obfuscated_variants_rejected(variant: str) -> None:
    project = default_sample_project("topdown")
    project["notes"] = f"Includes {variant} mechanic"
    with pytest.raises(CalmDesignError):
        validate_game_project(project)

    project2 = default_sample_project("topdown")
    project2["levels"][0]["name"] = variant
    with pytest.raises(CalmDesignError):
        validate_game_project(project2)

    project3 = default_sample_project("topdown")
    project3["description"] = variant
    with pytest.raises(CalmDesignError):
        validate_game_project(project3)


@pytest.mark.parametrize("innocent", ["Info Mode", "Saga Chat", "Forest Reaktor"])
def test_x51_innocent_titles_pass(innocent: str) -> None:
    project = default_sample_project("platformer")
    project["title"] = innocent
    validated = validate_game_project(project)
    assert validated["title"] == innocent


def test_bidi_and_zero_width_rejected_in_text_fields() -> None:
    base = default_sample_project("puzzle")
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, title="Meadow\u202eHop"))
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, description="Quiet\u202egarden"))
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, notes="Draft\u200bnote"))
    lvl_bad_name = dict(base["levels"][0], name="Stage\u202eOne")
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=[lvl_bad_name]))
    lvl_bad_id = dict(base["levels"][0], id="lvl\u202e1")
    with pytest.raises(GameForgeError):
        validate_game_project(dict(base, levels=[lvl_bad_id]))
    # X51 check still runs before BiDi/zero-width rejection.
    with pytest.raises(CalmDesignError):
        validate_game_project(dict(base, title="F\u200bOMO Str\u00e9ak"))


# ---------------------------------------------------------------------------
# HTML exporter tests
# ---------------------------------------------------------------------------

def test_html_exporter_csp_offline_and_xss_safe(tmp_path: Path) -> None:
    project = default_sample_project("platformer")
    xss_payload = "</script><script>alert(1)</script>"
    project["title"] = xss_payload
    project["levels"][0]["name"] = 'Level "A" </script> & <img src=x onerror=alert(1)>'

    html_str, manifest = build_html_game(project)

    expected_meta = f'<meta http-equiv="Content-Security-Policy" content="{STRICT_GAME_CSP}">'
    assert "base-uri 'none'; form-action 'none'" in STRICT_GAME_CSP
    assert expected_meta in html_str

    # Zero external URLs or dangerous DOM/network/eval primitives.
    for forbidden in (
        "http://",
        "https://",
        "//cdn",
        "ws://",
        "wss://",
        "fetch(",
        "XMLHttpRequest",
        "WebSocket",
        "EventSource",
        "eval(",
        "new Function",
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "import(",
    ):
        assert forbidden not in html_str, f"forbidden token found in HTML: {forbidden!r}"

    assert "textContent" in html_str
    assert "aria-label=" in html_str

    # XSS payload cannot break out of <title> or <script id="game-data">.
    assert xss_payload not in html_str
    assert "<script>alert(1)</script>" not in html_str
    m = re.search(
        r'<script id="game-data" type="application/json">(.*?)</script>',
        html_str,
        flags=re.DOTALL,
    )
    assert m is not None
    data_blob = m.group(1)
    assert "</script>" not in data_blob.lower()
    assert "<" not in data_blob and ">" not in data_blob
    decoded = json.loads(data_blob)
    assert decoded["title"] == xss_payload

    # Valid offline PWA manifest.
    assert manifest["name"] == xss_payload
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == "./"
    assert manifest["icons"] == []
    assert manifest["background_color"] == project["palette"]["bg"]
    assert manifest["theme_color"] == project["palette"]["accent"]

    # Export to confined directory.
    res = export_html_game(project, tmp_path / "dist", tmp_path, filename="game.html")
    assert res["ok"] is True
    assert res["exporter"] == "html"
    assert res["csp"] == STRICT_GAME_CSP
    assert res["paid_usd"] == 0.0
    html_path = Path(res["html_path"])
    manifest_path = Path(res["manifest_path"])
    assert html_path.name == "game.html"
    assert manifest_path.name == "game.manifest.json"
    assert html_path.read_text(encoding="utf-8") == html_str
    assert json.loads(manifest_path.read_text(encoding="utf-8")) == manifest
    for item in res["files"]:
        raw_bytes = Path(item["path"]).read_bytes()
        assert item["bytes"] == len(raw_bytes)
        assert item["sha256"] == hashlib.sha256(raw_bytes).hexdigest()


def test_html_exporter_rejects_unsafe_filenames(tmp_path: Path) -> None:
    project = default_sample_project("puzzle")
    for bad_name in (
        "../evil.html",
        "sub/index.html",
        "game.txt",
        "CON.html",
        "a.html:ads",
        " .html",
        " foo.html",
        ".html",
    ):
        with pytest.raises((GameForgeError, UnsafeGamePathError)):
            export_html_game(project, tmp_path / "out", tmp_path, filename=bad_name)


# ---------------------------------------------------------------------------
# Godot 4 & Unity engine exporter tests
# ---------------------------------------------------------------------------

def test_godot_and_unity_text_exports_and_injection_safety(tmp_path: Path) -> None:
    project = default_sample_project("arcade")
    cs_injection = '"; System.Diagnostics.Process.Start("calc");//'
    project["title"] = cs_injection

    # Godot 4 export.
    g_res = export_engine_project(project, "godot", tmp_path / "godot_out", tmp_path)
    assert g_res["ok"] is True
    assert g_res["exporter"] == "godot"
    assert g_res["binary_files_emitted"] == 0
    g_rels = {f["rel_path"] for f in g_res["files"]}
    assert g_rels == {"project.godot", "scenes/main.tscn", "scripts/player.gd", "data/project.json"}
    for entry in g_res["files"]:
        p = tmp_path / "godot_out" / entry["rel_path"]
        assert p.suffix.lower() in ALLOWED_ENGINE_EXTS
        raw_bytes = p.read_bytes()
        text = raw_bytes.decode("utf-8")
        assert entry["bytes"] == len(raw_bytes)
        assert entry["sha256"] == hashlib.sha256(raw_bytes).hexdigest()
        assert "OS.execute" not in text
        if p.suffix.lower() in {".gd", ".godot", ".tscn"}:
            # Quotes inside the title must remain escaped inside string literals.
            assert json.dumps(cs_injection, ensure_ascii=True) in text
            assert f'"{cs_injection}"' not in text

    # Unity export.
    u_res = export_engine_project(project, "unity", tmp_path / "unity_out", tmp_path)
    assert u_res["ok"] is True
    assert u_res["exporter"] == "unity"
    assert u_res["binary_files_emitted"] == 0
    u_rels = {f["rel_path"] for f in u_res["files"]}
    assert u_rels == {
        "Packages/manifest.json",
        "Assets/Scripts/PlayerController.cs",
        "Assets/Scenes/Main.unity",
        "Assets/Resources/project.json",
    }
    manifest = json.loads(
        (tmp_path / "unity_out" / "Packages" / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest == {"dependencies": {}}
    cs_text = (tmp_path / "unity_out" / "Assets" / "Scripts" / "PlayerController.cs").read_text(
        encoding="utf-8"
    )
    assert json.dumps(cs_injection, ensure_ascii=True) in cs_text
    assert f'GameTitle = "{cs_injection}"' not in cs_text
    assert "http://" not in cs_text and "https://" not in cs_text
    unity_scene = (tmp_path / "unity_out" / "Assets" / "Scenes" / "Main.unity").read_text(
        encoding="utf-8"
    )
    assert json.dumps(cs_injection, ensure_ascii=True) in unity_scene

    # Newline GDScript injection payload is rejected cleanly.
    gd_inj = default_sample_project("arcade")
    gd_inj["title"] = '\nfunc _ready(): OS.execute("calc", [])'
    with pytest.raises(GameForgeError):
        export_engine_project(gd_inj, "godot", tmp_path / "bad_gd", tmp_path)

    with pytest.raises(GameForgeError):
        export_engine_project(project, "unreal", tmp_path / "bad_eng", tmp_path)


# ---------------------------------------------------------------------------
# Path confinement tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bad_path",
    [
        "../escape.html",
        "sub/../../escape.html",
        "CON.html",
        "PRN.html",
        "AUX.html",
        "NUL.html",
        "COM1.html",
        "LPT9.html",
        "COM\u00b9.html",
        "PROGRA~1/a.html",
        "a.html:stream",
        "a\u202ehtml",
        "a\u200bb.html",
        "\ufeffindex.html",
        "game.html.",
        "game.html ",
        "dir./game.html",
        r"\\server\share\a.html",
        r"\\?\D:\a.html",
    ],
)
def test_confine_game_path_rejects_unsafe_paths(tmp_path: Path, bad_path: str) -> None:
    with pytest.raises(UnsafeGamePathError):
        confine_game_path(bad_path, tmp_path)


def test_confine_game_path_rejects_protected_assets(tmp_path: Path) -> None:
    mom_dir = tmp_path / "MOM Inc."
    mom_dir.mkdir()
    with pytest.raises(ProtectedGamePathError):
        confine_game_path("MOM Inc./game.html", tmp_path)
    with pytest.raises(ProtectedGamePathError):
        confine_game_path("game.html", mom_dir)


def test_confine_and_atomic_write_reject_hardlink(tmp_path: Path) -> None:
    original = tmp_path / "orig.html"
    original.write_text("orig", encoding="utf-8")
    linked = tmp_path / "hardlink.html"
    try:
        os.link(original, linked)
    except OSError as exc:
        pytest.skip(f"hardlink unsupported in test environment: {exc}")

    with pytest.raises(UnsafeGamePathError):
        confine_game_path(linked, tmp_path, must_exist=True)
    with pytest.raises(UnsafeGamePathError):
        write_text_atomic_confined(linked, "overwrite", workspace_root=tmp_path)


def test_confine_game_path_rejects_junction_or_symlink(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    ws = tmp_path / "ws"
    ws.mkdir()
    link_dir = ws / "linked"

    if sys.platform == "win32":
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_dir), str(outside)],
            capture_output=True,
            text=True,
            shell=False,
        )
        if proc.returncode != 0:
            pytest.skip(f"mklink /J unavailable: {proc.stderr}")
    else:
        link_dir.symlink_to(outside, target_is_directory=True)

    try:
        with pytest.raises(UnsafeGamePathError):
            confine_game_path(link_dir / "game.html", ws)
        with pytest.raises(UnsafeGamePathError):
            export_html_game(default_sample_project("puzzle"), link_dir, ws)
    finally:
        if sys.platform == "win32":
            subprocess.run(["cmd", "/c", "rmdir", str(link_dir)], capture_output=True, shell=False)
        else:
            link_dir.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# OpenGame adapter tests
# ---------------------------------------------------------------------------

def test_opengame_adapter_missing_dir_fallback(tmp_path: Path) -> None:
    missing = tmp_path / "absent-opengame"
    info = OpenGameAdapter(missing).inspect_installation()
    assert info["available"] is False
    assert info["root"] == str(missing)
    assert info["license"] == OPENGAME_LICENSE
    assert info["pinned_commit"] == OPENGAME_PINNED_COMMIT
    assert info["packages"] == []
    assert info["package_count"] == 0
    assert info["network_calls"] == 0
    assert info["subprocess_shell"] is False


def test_opengame_adapter_host_discovery() -> None:
    info = OpenGameAdapter().inspect_installation()
    assert info["license"] == "Apache-2.0"
    assert info["pinned_commit"] == "7fb78d3"
    assert info["network_calls"] == 0
    assert info["subprocess_shell"] is False
    if OPENGAME_ROOT.exists():
        assert info["available"] is True
        assert info["license_file_present"] is True
        assert info["package_name"] == "@opengame/opengame"
        assert info["package_version"] == "0.6.0"
        assert "cli" in info["packages"]
        assert info["package_count"] >= 1
    else:
        assert info["available"] is False

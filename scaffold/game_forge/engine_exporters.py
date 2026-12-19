"""Text-only Godot 4 and Unity project scaffold exporters (zero binaries)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .project_schema import (
    GameForgeError,
    confine_game_path,
    validate_game_project,
    write_text_atomic_confined,
)

SUPPORTED_ENGINES: tuple[str, ...] = ("godot", "unity")
ALLOWED_ENGINE_EXTS: frozenset[str] = frozenset(
    {".godot", ".tscn", ".gd", ".json", ".cs", ".unity"}
)


def _quote_literal(value: str) -> str:
    """Return an ASCII double-quoted string literal safe across GD, C#, INI, TSCN, and YAML."""
    return json.dumps(value, ensure_ascii=True)


def _build_godot_files(project: dict[str, Any]) -> list[tuple[str, str]]:
    title_lit = _quote_literal(project["title"])
    genre_lit = _quote_literal(project["genre"])
    grid_w = project["grid_w"]
    grid_h = project["grid_h"]

    project_godot = (
        "; Engine configuration file.\n"
        "; Generated locally by scaffold.game_forge (text-only scaffold).\n\n"
        "config_version=5\n\n"
        "[application]\n\n"
        f"config/name={title_lit}\n"
        'run/main_scene="res://scenes/main.tscn"\n'
        'config/features=PackedStringArray("4.2")\n\n'
        "[display]\n\n"
        "window/size/viewport_width=960\n"
        "window/size/viewport_height=600\n"
    )

    main_tscn = (
        "[gd_scene load_steps=2 format=3]\n\n"
        '[ext_resource type="Script" path="res://scripts/player.gd" id="1_player"]\n\n'
        '[node name="Main" type="Node2D"]\n\n'
        '[node name="Title" type="Label" parent="."]\n'
        f"text = {title_lit}\n\n"
        '[node name="Player" type="CharacterBody2D" parent="."]\n'
        'script = ExtResource("1_player")\n'
    )

    player_gd = (
        "extends CharacterBody2D\n"
        "# Generated locally by scaffold.game_forge (calm offline scaffold).\n\n"
        f"const GAME_TITLE := {title_lit}\n"
        f"const GAME_GENRE := {genre_lit}\n"
        f"const GRID_W := {grid_w}\n"
        f"const GRID_H := {grid_h}\n"
        'const PROJECT_DATA_PATH := "res://data/project.json"\n\n'
        "@export var move_speed: float = 140.0\n"
        "var project_data: Dictionary = {}\n\n"
        "func _ready() -> void:\n"
        "    if FileAccess.file_exists(PROJECT_DATA_PATH):\n"
        "        var raw := FileAccess.get_file_as_string(PROJECT_DATA_PATH)\n"
        "        var parsed: Variant = JSON.parse_string(raw)\n"
        "        if typeof(parsed) == TYPE_DICTIONARY:\n"
        "            project_data = parsed\n\n"
        "func _physics_process(_delta: float) -> void:\n"
        '    var dir := Input.get_vector("ui_left", "ui_right", "ui_up", "ui_down")\n'
        "    velocity = dir * move_speed\n"
        "    move_and_slide()\n"
    )

    project_json = json.dumps(project, indent=2, ensure_ascii=True, sort_keys=True) + "\n"

    return [
        ("project.godot", project_godot),
        ("scenes/main.tscn", main_tscn),
        ("scripts/player.gd", player_gd),
        ("data/project.json", project_json),
    ]


def _build_unity_files(project: dict[str, Any]) -> list[tuple[str, str]]:
    title_lit = _quote_literal(project["title"])
    genre_lit = _quote_literal(project["genre"])
    grid_w = project["grid_w"]
    grid_h = project["grid_h"]

    manifest_json = json.dumps({"dependencies": {}}, indent=2, ensure_ascii=True) + "\n"

    player_cs = (
        "// Generated locally by scaffold.game_forge (calm offline scaffold).\n"
        "using UnityEngine;\n\n"
        "namespace GameForge\n"
        "{\n"
        "    public class PlayerController : MonoBehaviour\n"
        "    {\n"
        f"        public const string GameTitle = {title_lit};\n"
        f"        public const string GameGenre = {genre_lit};\n"
        f"        public const int GridWidth = {grid_w};\n"
        f"        public const int GridHeight = {grid_h};\n\n"
        "        [SerializeField] private float moveSpeed = 4.0f;\n\n"
        "        private void Update()\n"
        "        {\n"
        '            float dx = Input.GetAxisRaw("Horizontal");\n'
        '            float dy = Input.GetAxisRaw("Vertical");\n'
        "            Vector3 step = new Vector3(dx, dy, 0f).normalized * (moveSpeed * Time.deltaTime);\n"
        "            transform.position += step;\n"
        "        }\n"
        "    }\n"
        "}\n"
    )

    main_unity = (
        "%YAML 1.1\n"
        "%TAG !u! tag:unity3d.com,2011:\n"
        "--- !u!29 &1\n"
        "OcclusionCullingSettings:\n"
        "  m_ObjectHideFlags: 0\n"
        "  serializedVersion: 2\n"
        "--- !u!1 &100\n"
        "GameObject:\n"
        "  m_ObjectHideFlags: 0\n"
        "  m_CorrespondingSourceObject: {fileID: 0}\n"
        "  m_PrefabInstance: {fileID: 0}\n"
        "  m_PrefabAsset: {fileID: 0}\n"
        "  serializedVersion: 6\n"
        "  m_Component:\n"
        "  - component: {fileID: 101}\n"
        "  m_Layer: 0\n"
        f"  m_Name: {title_lit}\n"
        "  m_TagString: Untagged\n"
        "  m_IsActive: 1\n"
        "--- !u!4 &101\n"
        "Transform:\n"
        "  m_ObjectHideFlags: 0\n"
        "  m_GameObject: {fileID: 100}\n"
        "  m_LocalRotation: {x: 0, y: 0, z: 0, w: 1}\n"
        "  m_LocalPosition: {x: 0, y: 0, z: 0}\n"
        "  m_LocalScale: {x: 1, y: 1, z: 1}\n"
    )

    project_json = json.dumps(project, indent=2, ensure_ascii=True, sort_keys=True) + "\n"

    return [
        ("Packages/manifest.json", manifest_json),
        ("Assets/Scripts/PlayerController.cs", player_cs),
        ("Assets/Scenes/Main.unity", main_unity),
        ("Assets/Resources/project.json", project_json),
    ]


def export_engine_project(
    project: dict[str, Any],
    engine: str,
    output_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Export structured text-only Godot 4 or Unity project files under workspace_root."""
    if not isinstance(engine, str) or engine not in SUPPORTED_ENGINES:
        raise GameForgeError(f"engine must be one of {SUPPORTED_ENGINES!r}, got {engine!r}")

    validated = validate_game_project(project)
    out_dir = confine_game_path(output_dir, workspace_root, must_exist=False, allow_dir=True)

    planned = (
        _build_godot_files(validated)
        if engine == "godot"
        else _build_unity_files(validated)
    )

    file_entries: list[dict[str, Any]] = []
    for rel_path, content in planned:
        ext = Path(rel_path).suffix.lower()
        if ext not in ALLOWED_ENGINE_EXTS:
            raise GameForgeError(f"disallowed output extension {ext!r} for {rel_path!r}")
        if "\x00" in content:
            raise GameForgeError(f"NUL byte rejected in generated text file {rel_path!r}")
        # Confirm UTF-8 serializability before writing.
        content.encode("utf-8")

        dst = confine_game_path(
            out_dir / rel_path,
            workspace_root,
            must_exist=False,
            allow_dir=False,
        )
        info = write_text_atomic_confined(dst, content, workspace_root=workspace_root)
        file_entries.append({
            "rel_path": rel_path.replace("\\", "/"),
            "bytes": info["bytes"],
            "sha256": info["sha256"],
        })

    return {
        "ok": True,
        "exporter": engine,
        "output_dir": str(out_dir),
        "binary_files_emitted": 0,
        "files": file_entries,
        "paid_usd": 0.0,
    }

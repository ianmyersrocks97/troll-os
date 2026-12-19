"""Focus 16 Wave 1 Lane 1: Local offline game forge (HIVE-361..400).

Pure-stdlib, side-effect-free package exporting calm-design validated game
projects to standalone offline HTML5 (strict CSP) and structured text-only
Godot 4 / Unity project scaffolds, plus a read-only OpenGame discovery adapter.
"""
from __future__ import annotations

from typing import Any

CHARTER_SECTION = "HIVE-361..400"
HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"
REGISTRY_ENTRY = "scaffold.game_forge"

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "VALID_GENRES": (".project_schema", "VALID_GENRES"),
    "VALID_EXPORTERS": (".project_schema", "VALID_EXPORTERS"),
    "MAX_GRID_W": (".project_schema", "MAX_GRID_W"),
    "MAX_GRID_H": (".project_schema", "MAX_GRID_H"),
    "MAX_ENTITIES": (".project_schema", "MAX_ENTITIES"),
    "MAX_LEVELS": (".project_schema", "MAX_LEVELS"),
    "DEFAULT_PALETTE": (".project_schema", "DEFAULT_PALETTE"),
    "DEFAULT_CONTROLS": (".project_schema", "DEFAULT_CONTROLS"),
    "X51_BLOCKLIST": (".project_schema", "X51_BLOCKLIST"),
    "GameForgeError": (".project_schema", "GameForgeError"),
    "ProtectedGamePathError": (".project_schema", "ProtectedGamePathError"),
    "UnsafeGamePathError": (".project_schema", "UnsafeGamePathError"),
    "CalmDesignError": (".project_schema", "CalmDesignError"),
    "validate_game_project": (".project_schema", "validate_game_project"),
    "default_sample_project": (".project_schema", "default_sample_project"),
    "confine_game_path": (".project_schema", "confine_game_path"),
    "write_text_atomic_confined": (".project_schema", "write_text_atomic_confined"),
    "STRICT_GAME_CSP": (".html_exporter", "STRICT_GAME_CSP"),
    "build_html_game": (".html_exporter", "build_html_game"),
    "export_html_game": (".html_exporter", "export_html_game"),
    "ALLOWED_ENGINE_EXTS": (".engine_exporters", "ALLOWED_ENGINE_EXTS"),
    "SUPPORTED_ENGINES": (".engine_exporters", "SUPPORTED_ENGINES"),
    "export_engine_project": (".engine_exporters", "export_engine_project"),
    "OPENGAME_ROOT": (".opengame_adapter", "OPENGAME_ROOT"),
    "OPENGAME_LICENSE": (".opengame_adapter", "OPENGAME_LICENSE"),
    "OPENGAME_PINNED_COMMIT": (".opengame_adapter", "OPENGAME_PINNED_COMMIT"),
    "OpenGameAdapter": (".opengame_adapter", "OpenGameAdapter"),
}

__all__ = [
    "CHARTER_SECTION",
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    "REGISTRY_ENTRY",
    *_LAZY_EXPORTS.keys(),
]


def __getattr__(name: str) -> Any:
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    from importlib import import_module

    module = import_module(module_name, __name__)
    value = getattr(module, attr_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted([*globals().keys(), *_LAZY_EXPORTS.keys()])

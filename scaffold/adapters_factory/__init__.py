"""HIVE Adapters Factory (Charter §12): 3D/Media, Code/Skills, Story/Handoff, Utility Suite & Catalog Registry.

Charter enforcement (Charter §12):
- §3A / §3B: 100% local on-device execution by default; offline-safe; $0 paid spend.
- §5.1 / §10.2 / §12: Every submodule declares HANDSFREE_LEVEL, DATA_CLASS_MAX,
  CHARTER_SECTION, and a validated REGISTRY_ENTRY.
- Parallel safety: Strictly avoids importing scaffold.sandbox, scaffold.learning,
  or scaffold.harmonia_channels.
"""
from __future__ import annotations

from importlib import import_module

CHARTER_SECTION = "§12"
HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P1"

_MODULES = ("media_3d", "code_and_skills", "story_and_handoff", "utility_suite", "catalog_registry")


def __getattr__(name: str):
    """Keep optional media dependencies out of catalog lookup and document jobs."""
    if name == "REGISTRY_ENTRIES":
        value = tuple(import_module(f".{item}", __name__).REGISTRY_ENTRY for item in _MODULES)
    elif name in _MODULES:
        value = import_module(f".{name}", __name__)
    else:
        raise AttributeError(name)
    globals()[name] = value
    return value


__all__ = [
    "CHARTER_SECTION",
    "DATA_CLASS_MAX",
    "HANDSFREE_LEVEL",
    "REGISTRY_ENTRIES",
    "catalog_registry",
    "code_and_skills",
    "media_3d",
    "story_and_handoff",
    "utility_suite",
]

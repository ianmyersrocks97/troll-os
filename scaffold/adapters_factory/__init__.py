"""HIVE Adapters Factory (Charter §12): 3D/Media, Code/Skills, Story/Handoff, Utility Suite & Catalog Registry.

Charter enforcement (Charter §12):
- §3A / §3B: 100% local on-device execution by default; offline-safe; $0 paid spend.
- §5.1 / §10.2 / §12: Every submodule declares HANDSFREE_LEVEL, DATA_CLASS_MAX,
  CHARTER_SECTION, and a validated REGISTRY_ENTRY.
- Parallel safety: Strictly avoids importing scaffold.sandbox, scaffold.learning,
  or scaffold.harmonia_channels.
"""
from __future__ import annotations

from scaffold.adapters_factory import (
    catalog_registry,
    code_and_skills,
    media_3d,
    story_and_handoff,
    utility_suite,
)

CHARTER_SECTION = "§12"
HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P1"

REGISTRY_ENTRIES = (
    media_3d.REGISTRY_ENTRY,
    code_and_skills.REGISTRY_ENTRY,
    story_and_handoff.REGISTRY_ENTRY,
    utility_suite.REGISTRY_ENTRY,
    catalog_registry.REGISTRY_ENTRY,
)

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

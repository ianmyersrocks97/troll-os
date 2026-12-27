"""Local system, resource, policy and edge operations for the shared HIVE capability registry."""
from __future__ import annotations

from . import platform_contracts, platform_edge, platform_edge_voice, platform_policy, platform_resources, platform_system

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

TOOLS = [
    *platform_system.TOOLS,
    *platform_contracts.TOOLS,
    *platform_resources.TOOLS,
    *platform_policy.TOOLS,
    *platform_edge_voice.TOOLS,
    *platform_edge.TOOLS,
]

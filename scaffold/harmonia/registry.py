"""Charter §10.2 & §12 capability registry validator and Focus 2 / H1 entries.

Enforces Charter §10.2 (data_class_max, emits_provenance, handsfree_level,
interruption_class, risk_tier on every registry entry) and §12 deliverables.
"""
from __future__ import annotations

from typing import Any

from .egress import VALID_DATA_CLASSES
from .membrane import VALID_INTERRUPTIONS, VALID_RISK_TIERS

HANDSFREE_LEVEL = "H0"  # Step H1 local registry validator; H2 voice enters in Focus 4

VALID_HANDSFREE_LEVELS = frozenset({"H0", "H1", "H2", "H3"})
REQUIRED_REGISTRY_FIELDS: tuple[str, ...] = (
    "id",
    "role_id",
    "data_class_max",
    "emits_provenance",
    "handsfree_level",
    "interruption_class",
    "risk_tier",
)


def validate_registry_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Validate one Charter §10.2 capability registry entry."""
    if not isinstance(entry, dict):
        raise ValueError("registry entry must be a dict")
    for field in REQUIRED_REGISTRY_FIELDS:
        if field not in entry:
            raise ValueError(f"10.2: registry entry missing {field!r}")
    if entry["data_class_max"] not in VALID_DATA_CLASSES:
        raise ValueError(f"10.2: invalid data_class_max {entry['data_class_max']!r}")
    if type(entry["emits_provenance"]) is not bool or not entry["emits_provenance"]:
        raise ValueError("10.2: emits_provenance must be True")
    if entry["handsfree_level"] not in VALID_HANDSFREE_LEVELS:
        raise ValueError(f"10.2: invalid handsfree_level {entry['handsfree_level']!r}")
    if entry["interruption_class"] not in VALID_INTERRUPTIONS:
        raise ValueError(f"10.2: invalid interruption_class {entry['interruption_class']!r}")
    if type(entry["risk_tier"]) is not int or entry["risk_tier"] not in VALID_RISK_TIERS:
        raise ValueError(f"10.2: invalid risk_tier {entry['risk_tier']!r}")
    return dict(entry)


def default_registry_entries() -> list[dict[str, Any]]:
    """Return validated registry entries for Step H1 + Focus 2 deliverables."""
    entries = [
        {
            "id": "harmonia.membrane",
            "role_id": "plan",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "timely",
            "risk_tier": 0,
            "note": "Step H1 spine; closed-grammar overrides typed/button today, H3 after H2 voice",
        },
        {
            "id": "coordinator.photo_batch",
            "role_id": "image",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "batch",
            "risk_tier": 1,
            "note": "DBOS 3.7.0 durable photo batch over HIVE SQLite Store (writes working copies)",
        },
        {
            "id": "coordinator.forge_tile",
            "role_id": "craft",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "timely",
            "risk_tier": 1,
            "note": "Reusable recipe tile saved from TaskRecord",
        },
        {
            "id": "genesis.touch_boards",
            "role_id": "craft",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "timely",
            "risk_tier": 0,
            "note": "Six owner physics boards; touch/pointer surface with zero LLM dependency",
        },
        {
            "id": "gateway.cli_bridge",
            "role_id": "plan",
            "data_class_max": "P2",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "batch",
            "risk_tier": 2,
            "note": "Remote $0 free/Class-A CLI bridge strictly capped at P2 (Charter §10.3)",
        },
        {
            "id": "harmonia.firewall",
            "role_id": "guard",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "timely",
            "risk_tier": 0,
            "note": "HV4-04 deterministic effect firewall (ALLOW/MODIFY/ESCALATE/BLOCK); no model in path",
        },
        {
            "id": "harmonia.graceful_exit",
            "role_id": "archive",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "timely",
            "risk_tier": 2,
            "note": "HV4-11 T2 export to stock SQLite + Markdown + SHA-256 manifest; Offline Switch lives in egress",
        },
        {
            "id": "harmonia.guild_pack",
            "role_id": "plan",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "batch",
            "risk_tier": 0,
            "note": "HV4-08 Guild role pack (opt-in via RoleRegistry.load_pack) + derived rank label",
        },
        {
            "id": "docs.pipeline",
            "role_id": "archive",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "batch",
            "risk_tier": 1,
            "note": "Focus 3 docs pipeline registry slot; registration only, no pipeline code in this lane",
        },
    ]
    return [validate_registry_entry(e) for e in entries]

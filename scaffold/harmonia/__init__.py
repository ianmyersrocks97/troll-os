"""HexGenieOS Harmonia interface spine (Step H1).

Enforces Charter subsections 1A-5B and Membrane rules M1-M7 locally in SQLite,
Markdown, and JSON with zero telemetry, analytics, or cloud SDKs.
"""
from .egress import DEFAULT_REMOTE_MAX_CLASS, VALID_DATA_CLASSES, check_egress, normalize_data_class
from .contracts import ActionProposal, ControlState, FirewallDecision, LedgerSplit, RewardPolicy
from .export import graceful_exit_export
from .firewall import EffectFirewall
from .membrane import Membrane, derive_rank, validate_proposal
from .mocks import MockActivityWatch, MockHomeAssistant, MockWearable, make_mock_hive_proposal
from .registry import REQUIRED_REGISTRY_FIELDS, default_registry_entries, validate_registry_entry
from .schema import init_db

__all__ = [
    "ActionProposal",
    "ControlState",
    "EffectFirewall",
    "FirewallDecision",
    "LedgerSplit",
    "RewardPolicy",
    "derive_rank",
    "graceful_exit_export",
    "DEFAULT_REMOTE_MAX_CLASS",
    "Membrane",
    "MockActivityWatch",
    "MockHomeAssistant",
    "MockWearable",
    "REQUIRED_REGISTRY_FIELDS",
    "VALID_DATA_CLASSES",
    "check_egress",
    "default_registry_entries",
    "init_db",
    "make_mock_hive_proposal",
    "normalize_data_class",
    "validate_proposal",
    "validate_registry_entry",
]

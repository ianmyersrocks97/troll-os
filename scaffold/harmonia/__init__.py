"""HexGenieOS Harmonia interface spine (Step H1) + Focus 4 Lane 1 (Steps H3/H4/H5, HV4-05) + Focus 5 (HV4-06/07/10).

Enforces Charter subsections 1A-5B and Membrane rules M1-M7 locally in SQLite,
Markdown, and JSON with zero telemetry, analytics, or cloud SDKs.
"""
from .egress import DEFAULT_REMOTE_MAX_CLASS, VALID_DATA_CLASSES, check_egress, normalize_data_class
from .contracts import ActionProposal, CoachArchetype, ControlState, FirewallDecision, LedgerSplit, RewardPolicy
from .export import graceful_exit_export
from .firewall import EffectFirewall
from .membrane import QUIET_MODE_RULE, Membrane, derive_rank, validate_proposal
from .mocks import MockActivityWatch, MockHomeAssistant, MockWearable, make_mock_hive_proposal
from .laya_gate import LAYA_BASE, LAYA_COMMIT, LayaGate, validate_laya_base
from .maintenance_scheduler import DEFAULT_CYCLES, MaintenanceScheduler, validate_cycles
from .registry import (
    REQUIRED_REGISTRY_FIELDS,
    check_coach_lane,
    default_coach_archetypes,
    default_registry_entries,
    rollback_coach_corpus,
    validate_registry_entry,
)
from .schema import init_db
from .state_engine import (
    FATIGUE_RULE,
    RECORDED_DAY_REPLAY_FIXTURE,
    ActivityWatchAdapter,
    StateEngineConfig,
    compute_fatigue_score,
    compute_solar_phase,
    evaluate_tick,
    replay_activity_day,
    rotation_for_state,
    signals_from_events,
)
from .wind_down import WIND_DOWN_RULE, defer_wind_down, read_latest_snapshot, run_wind_down

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

__all__ = [
    "FATIGUE_RULE",
    "QUIET_MODE_RULE",
    "RECORDED_DAY_REPLAY_FIXTURE",
    "WIND_DOWN_RULE",
    "ActivityWatchAdapter",
    "StateEngineConfig",
    "compute_fatigue_score",
    "compute_solar_phase",
    "defer_wind_down",
    "evaluate_tick",
    "read_latest_snapshot",
    "replay_activity_day",
    "rotation_for_state",
    "run_wind_down",
    "signals_from_events",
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
    "CoachArchetype",
    "DEFAULT_CYCLES",
    "LAYA_BASE",
    "LAYA_COMMIT",
    "LayaGate",
    "MaintenanceScheduler",
    "check_coach_lane",
    "default_coach_archetypes",
    "rollback_coach_corpus",
    "validate_cycles",
    "validate_laya_base",
]

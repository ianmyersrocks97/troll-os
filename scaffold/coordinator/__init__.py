"""HexGenieOS thin local HIVE Coordinator backed by HIVE SQLite Store + DBOS Transact + Harmonia Membrane.

Enforces Charter M1-M5, M7, 1A, 2B, 3A, 3B, 4B, 5A, 5B and D-PANTHEON-ROSTER.
Zero telemetry, analytics, cloud SDKs, or paid spend.
"""
from .role_registry import LAUNCH_ROLES, PRESENTERS, RoleRegistry
from .task_store import MODES, TaskStore

__all__ = [
    "LAUNCH_ROLES",
    "MODES",
    "PRESENTERS",
    "RoleRegistry",
    "TaskStore",
]

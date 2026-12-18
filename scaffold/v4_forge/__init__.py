"""V4 Protocol & App Forge: declarative tools/apps/preferences, unified executor, A2UI covers.

HANDSFREE_LEVEL / DATA_CLASS_MAX: the strictest of the submodules below.
"""
from .a2ui_covers import CoverError, CoverRegistry, validate_cover, validate_surface
from .apps_forge import AppForge, HttpAuthMiddleware, ScopedToolServer
from .execution_engine import (
    BackendUnavailable,
    ExecutionEngine,
    Outcome,
    RunResult,
    ScratchAdmission,
    admit_payload,
    sign_admit,
)
from .preferences_store import PreferencesStore, sign_edit, sign_file, sign_undo, sign_unlock
from .tools_registry import (
    VALID_DATA_CLASSES,
    ConfigError,
    ToolRegistry,
    check_policy,
    main,
    sign_config_file,
)

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

__all__ = [
    "AppForge",
    "BackendUnavailable",
    "ConfigError",
    "CoverError",
    "CoverRegistry",
    "ExecutionEngine",
    "HttpAuthMiddleware",
    "Outcome",
    "PreferencesStore",
    "RunResult",
    "ScopedToolServer",
    "ScratchAdmission",
    "ToolRegistry",
    "VALID_DATA_CLASSES",
    "admit_payload",
    "check_policy",
    "main",
    "sign_admit",
    "sign_config_file",
    "sign_edit",
    "sign_file",
    "sign_undo",
    "sign_unlock",
    "validate_cover",
    "validate_surface",
]

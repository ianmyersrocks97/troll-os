"""Focus 5 sandbox (HV4-04 completion): Cedar M1-M7 policy, Job Object runner, gated MCP tool bridge.

Charter §12: deterministic rules only, zero model calls, zero network egress, provenance on every call.
"""
from .cedar_policy import DEFAULT_POLICIES, CedarDecision, evaluate_cedar_policy, gate_action
from .runner import (
    FORCED_ENV,
    SandboxPolicy,
    SandboxResult,
    confine_path,
    run_sandboxed,
    srt_settings,
    srt_win_status,
    verify_srt,
    verify_toolhive,
    write_srt_settings,
)

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

__all__ = [
    "DEFAULT_POLICIES",
    "FORCED_ENV",
    "CedarDecision",
    "SandboxPolicy",
    "SandboxResult",
    "SandboxedToolServer",
    "confine_path",
    "evaluate_cedar_policy",
    "gate_action",
    "run_sandboxed",
    "srt_settings",
    "srt_win_status",
    "verify_srt",
    "verify_toolhive",
    "write_srt_settings",
]


def __getattr__(name: str):
    # Importing the coordinator's policy checks must not start the optional MCP stack.
    if name == "SandboxedToolServer":
        from .fastmcp_bridge import SandboxedToolServer

        globals()[name] = SandboxedToolServer
        return SandboxedToolServer
    raise AttributeError(name)

"""Index real HIVE operations without calling an engine or generating a fixture.

Each symbol is the registered callable itself. Missing packages and duplicate
claims fail visibly, and the CSV remains the only source of names and levels.
"""
from __future__ import annotations

import importlib
import re
from types import MappingProxyType

from . import libraries
from .core import Tool

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

# Only repository modules can register code. Neither client input nor CSV
# contents are used as a module path, Python expression or executable name.
_PACKS = (
    "office_tools", "productivity", "development", "web_tools", "app_tools",
    "media", "geometry", "interactive", "inference", "knowledge", "devices", "platform_tools",
    "work_graph", "record_recovery", "code_history",
    "planning", "run_history", "onnx_tuning", "router_checks",
    "recording_checks", "signal_timing", "listening",
    "room_scan", "visual_measure", "mesh_props", "pdf_structure", "web_replay",
    "camera_calibration", "font_grid", "plane_geometry", "table_reader", "kept_text", "kept_images", "kept_specialists",
)


def _collect():
    registered, missing = {}, {}
    for name in _PACKS:
        try:
            module = importlib.import_module(f"{__package__}.{name}")
            if not isinstance(getattr(module, "TOOLS", None), (list, tuple)) or not module.TOOLS:
                missing[name] = "missing operation definitions"
                continue
        except ImportError as exc:
            # A device can lack an optional package. Keep unrelated tools usable.
            missing[name] = exc.name or "dependency"
            continue
        for tool in module.TOOLS:
            if not isinstance(tool, Tool) or tool.id in registered:
                raise ValueError(f"Invalid or duplicate HIVE operation in {name}")
            registered[tool.id] = tool
    return MappingProxyType(dict(sorted(registered.items()))), MappingProxyType(missing)


OPERATIONS, MISSING_PACKS = _collect()


def get_tool(hive_id: str) -> Tool:
    if type(hive_id) is not str or not re.fullmatch(r"HIVE-[0-9]{3}", hive_id) or hive_id not in OPERATIONS:
        raise ValueError("Select a HIVE operation installed on this device.")
    return OPERATIONS[hive_id]


def reference(tool: Tool) -> str:
    return f"{__name__}:run_{tool.number:03d}"


# Resolve module:symbol via normal importlib/getattr, including in the offline
# image. Partial applications are specific to a row and dispatch to its code.
for _entry in OPERATIONS.values():
    globals()[reference(_entry).split(":")[1]] = _entry.run



# These integrations have a handler but cannot acquire its required external
# session from an ordinary local job. Keep them discoverable with the reason.
_UNAVAILABLE = frozenset({189, 206, 273, 341, 345, 364, 366, 612, 613})


def example_requirement(tool: Tool) -> str | None:
    """Some live operations need evidence from the owner even for a demonstration."""
    if tool.number in (414, 416):
        choice = "quantization" if tool.number == 414 else "expert placement"
        return (f"Select a JSON file with matched {choice} measurements. "
                "No measured pair is bundled with this installation.")
    return None


def unavailable(tool: Tool) -> str | None:
    from scaffold.scout.connected import missing
    if reason := libraries.missing(tool.number) or missing(tool.id):
        return reason
    if tool.number in _UNAVAILABLE:
        return tool.limits
    if tool.number == 232:
        from .platform_wsl import blocked_reason
        return blocked_reason()
    if 401 <= tool.number <= 420 or tool.number == 525:
        from .inference import blocked_reason
        return blocked_reason(419 if tool.number == 525 else tool.number)
    return None

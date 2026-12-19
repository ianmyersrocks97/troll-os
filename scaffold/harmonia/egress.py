"""Harmonia data-class tagging and fail-closed egress gate.

Enforces Charter M2 (body-and-mind P0 data stays home), §3A (on-device state),
§5.1 (data classes P0/P1/P2; untagged requests default to P0), and §10.3
(free/remote routes capped at P2). Zero telemetry or network access.
"""
from __future__ import annotations

import os
from typing import Any, Callable

HANDSFREE_LEVEL = "H0"  # Step H1 spine only; H2 voice layer arrives in Focus 4

VALID_DATA_CLASSES: tuple[str, ...] = ("P0", "P1", "P2")
DEFAULT_REMOTE_MAX_CLASS = "P2"
_CAP_ALLOWS: dict[str, tuple[str, ...]] = {"P0": (), "P1": ("P1", "P2"), "P2": ("P2",)}


def normalize_data_class(data_class: str | None) -> str:
    """Normalize a data-class tag; untagged (None/blank) defaults strictly to P0 (§5.1)."""
    if data_class is None:
        return "P0"
    if not isinstance(data_class, str):
        raise ValueError(f"invalid data_class type: {type(data_class).__name__}")
    cleaned = data_class.strip().upper()
    if not cleaned:
        return "P0"
    if cleaned not in VALID_DATA_CLASSES:
        raise ValueError(f"unknown data_class {data_class!r}; expected one of {VALID_DATA_CLASSES}")
    return cleaned


def is_offline_switch_active(*, offline_switch: bool = False, membrane: Any = None) -> bool:
    """Return True if HV4-11 Offline Switch is active via flag, Membrane control_state, or env."""
    if offline_switch:
        return True
    if membrane is not None and hasattr(membrane, "control_state"):
        if bool(membrane.control_state().get("offline_switch", False)):
            return True
    return os.environ.get("HIVE_OFFLINE_SWITCH", "").strip().lower() in ("1", "true", "yes", "on")


def check_egress(
    route_name: str,
    data_class: str | None = None,
    *,
    is_local: bool,
    route_max_class: str = DEFAULT_REMOTE_MAX_CLASS,
    opted_in_p1: bool = False,
    membrane: Any = None,
    provenance_hook: Callable[[dict[str, Any]], Any] | None = None,
    offline_switch: bool = False,
    profile_boundaries: dict[str, Any] | None = None,
) -> str:
    """Validate whether a route may carry the tagged data class.

    Fail-closed rules (Charter M2, §5.1, §10.3):
      - Untagged (None/empty) is treated as P0.
      - Local routes (loopback/on-device) may process P0, P1, and P2.
      - Remote routes NEVER accept P0.
      - Remote routes only accept P1 when explicitly opted in, route_max_class == 'P1', AND a provenance recorder is attached.
      - Remote routes with route_max_class == 'P2' allow P2 only.
      - offline_switch=True (HV4-11) blocks every non-local route outright.
      - profile_boundaries (Rank 1 / 5.1): the active profile's data_class_max caps the route
        cap (stricter wins; a permissive profile never raises it) and allow_remote=False
        blocks every non-local route.
    """
    if is_offline_switch_active(offline_switch=offline_switch, membrane=membrane) and not is_local:
        # HV4-11: Offline Switch refuses every remote route for all data classes, P2 included.
        raise PermissionError("3B/HV4-11: Offline Switch active; all remote routes blocked")
    normalized = normalize_data_class(data_class)
    cap = normalize_data_class(route_max_class)

    if profile_boundaries:
        if profile_boundaries.get("allow_remote") is False and not is_local:
            raise PermissionError(
                f"Rank 1 / 5.1: active profile boundary allow_remote=False blocks remote route {route_name!r}"
            )
        prof_cap = profile_boundaries.get("data_class_max")
        if prof_cap is not None and not is_local:
            prof_cap = normalize_data_class(prof_cap)
            # Same cap semantics as route_max_class: P0 carries nothing remote, P2 carries P2 only,
            # P1 carries P1+P2. The route's own cap is checked below as well, so stricter wins and a
            # permissive profile never weakens a stricter route cap.
            if normalized not in _CAP_ALLOWS[prof_cap]:
                raise PermissionError(
                    f"Rank 1 / 5.1: active profile boundary caps egress at {prof_cap} "
                    f"({normalized} data on route {route_name!r})"
                )

    if is_local:
        return normalized

    if normalized == "P0":
        raise PermissionError(
            f"M2/5.1: P0 or untagged data may never leave the machine (route={route_name!r})"
        )

    if normalized == "P1":
        if not opted_in_p1:
            raise PermissionError(
                f"5.1: P1 personal work requires explicit per-route opt-in before leaving machine (route={route_name!r})"
            )
        if cap != "P1":
            raise PermissionError(
                f"10.3: remote route {route_name!r} has cap {cap!r}; remote P1 egress requires route_max_class='P1'"
            )
        if membrane is not None:
            membrane.record_egress_provenance(route_name, normalized)
        elif callable(provenance_hook):
            provenance_hook({
                "route": route_name,
                "data_class": normalized,
                "rule_id": "egress.p1_opt_in",
                "opted_in_p1": True,
            })
        else:
            raise PermissionError(
                f"5.1: remote P1 egress on route {route_name!r} requires a Membrane or provenance recorder"
            )
        return normalized

    # normalized == "P2": allowed on remote routes unless route itself is capped strictly at P0
    if cap == "P0":
        raise PermissionError(f"5.1: route {route_name!r} has data_class_max=P0")
    return normalized

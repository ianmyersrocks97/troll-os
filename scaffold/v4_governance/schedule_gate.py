"""Spec v4 §7.1 & §9 U07: Work-order schedule dependency DAG and fail-closed start gate.

Encodes the canonical 25-node Spec v4 §7.1 work-order DAG (W00..W15) and enforces:
- X01: Guard/halt/leases (W00 -> W01 -> W02 -> W03a) before guarded MOM anchor (W09b).
- X02: Thin selector & deterministic route (W05a + W06a) before side-task execution (W10).
- X03: Portable packet (W02b) & body adapter (W05a) before delegation (W11 / W14).
- General DAG rule: no work order may be ``implemented_verified`` or ``active_production``
  if any direct or transitive prerequisite is ``planned``, ``blocked``, or ``unknown``.
- Strictly read-only local evidence inspection that never fabricates ``implemented_verified``.
"""
from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Any

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[2]

VALID_STATUSES = (
    "unknown",
    "planned",
    "blocked",
    "in_progress",
    "partial",
    "implemented_verified",
    "active_production",
)
UNMET_STATUSES = frozenset({"unknown", "planned", "blocked"})
ACTIVE_OR_COMPLETE_STATUSES = frozenset({
    "in_progress",
    "partial",
    "implemented_verified",
    "active_production",
})
COMPLETED_STATUSES = frozenset({"implemented_verified", "active_production"})
MET_PREREQ_STATUSES = frozenset({"partial", "implemented_verified", "active_production"})

# Canonical Spec v4 §7.1 25-node dependency graph (verified acyclic at import time).
WORK_ORDER_DAG: dict[str, dict[str, Any]] = {
    "W00": {
        "title": "Baseline snapshot & governance freeze",
        "depends_on": (),
        "invariants": ("X01",),
        "hardware_deferred": False,
        "evidence_candidates": ("scaffold/scripts/baseline_snapshot.py",),
        "test_candidates": ("scaffold/test_hive_root.py",),
    },
    "W01": {
        "title": "Slot registry, scoped IDs & seat aliases (T51)",
        "depends_on": ("W00",),
        "invariants": ("X01",),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/config/pantheon_slots.yaml",
            "scaffold/v4_governance/pantheon_projection.py",
        ),
        "test_candidates": ("scaffold/v4_governance/test_pantheon_projection.py",),
    },
    "W02": {
        "title": "Durable SQLite ledger, retention & provenance core",
        "depends_on": ("W01",),
        "invariants": ("X01",),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/v4_governance/sqlite_ledger.py",
            "scaffold/v4_governance/retention.py",
            "scaffold/v4_governance/provenance_invalidation.py",
        ),
        "test_candidates": (
            "scaffold/v4_governance/test_v4_governance.py",
            "scaffold/v4_governance/test_retention_safemode.py",
        ),
    },
    "W02b": {
        "title": "Portable continuity packet & transfer contract",
        "depends_on": ("W02",),
        "invariants": ("X03",),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/transport/check_linux_transfer.py",
            "scaffold/transport/exec_core.py",
            "scaffold/adapters_factory/story_and_handoff.py",
        ),
        "test_candidates": (
            "scaffold/transport/test_exec_core.py",
            "scaffold/adapters_factory/test_adapters_factory.py",
        ),
    },
    "W03a": {
        "title": "Guard, halt latch, permission gate & leases",
        "depends_on": ("W02",),
        "invariants": ("X01",),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/v4_governance/trust_ladder.py",
            "scaffold/sandbox/cedar_policy.py",
        ),
        "test_candidates": (
            "scaffold/v4_governance/test_v4_governance.py",
            "scaffold/sandbox/test_sandbox.py",
        ),
    },
    "W03b": {
        "title": "Verifier calibration, trials & composite checks",
        "depends_on": ("W02", "W03a"),
        "invariants": (),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/v4_governance/verifier_calibration.py",
            "scaffold/durable/composite_verification.py",
        ),
        "test_candidates": (
            "scaffold/v4_governance/test_verifier_and_trials.py",
            "scaffold/durable/test_composite_verification.py",
        ),
    },
    "W04a": {
        "title": "VRAM resource broker & protected-app limits",
        "depends_on": ("W03a",),
        "invariants": (),
        "hardware_deferred": False,
        "evidence_candidates": ("scaffold/v4_governance/vram_broker.py",),
        "test_candidates": (
            "scaffold/v4_governance/test_v4_governance.py",
            "scaffold/gateway/test_vram_swap.py",
        ),
    },
    "W04b": {
        "title": "Safe mode, recovery & release archive",
        "depends_on": ("W03a", "W04a"),
        "invariants": (),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/v4_governance/safe_mode.py",
            "scaffold/v4_governance/release_archive.py",
        ),
        "test_candidates": (
            "scaffold/v4_governance/test_retention_safemode.py",
            "scaffold/v4_governance/test_release_archive.py",
        ),
    },
    "W05a": {
        "title": "Body adapter & thin selector interface",
        "depends_on": ("W02", "W03a"),
        "invariants": ("X02", "X03"),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/v4_runtime/router.py",
            "scaffold/harmonia_channels/body_signals.py",
        ),
        "test_candidates": (
            "scaffold/v4_runtime/test_v4_router.py",
            "scaffold/harmonia_channels/test_harmonia_channels.py",
        ),
    },
    "W05b": {
        "title": "Episode memory, reports & sandboxed learning",
        "depends_on": ("W02", "W03b", "W05a"),
        "invariants": (),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/v4_governance/episodes_and_reports.py",
            "scaffold/learning/recursive_loop.py",
        ),
        "test_candidates": (
            "scaffold/v4_governance/test_v4_governance.py",
            "scaffold/learning/test_learning_and_tutor.py",
        ),
    },
    "W06a": {
        "title": "Deterministic route table & thin selector routing",
        "depends_on": ("W03a", "W05a"),
        "invariants": ("X02",),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/v4_runtime/router.py",
            "scaffold/v4_runtime/composition_runner.py",
        ),
        "test_candidates": (
            "scaffold/v4_runtime/test_v4_router.py",
            "scaffold/v4_runtime/test_composition_runner.py",
        ),
    },
    "W06b": {
        "title": "Model discovery, doctor inventory & readiness gate",
        "depends_on": ("W03b", "W04a", "W06a"),
        "invariants": (),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/v4_governance/doctor_inventory.py",
            "scaffold/gateway/launch_gateway.py",
        ),
        "test_candidates": (
            "scaffold/v4_governance/test_v4_governance.py",
            "scaffold/gateway/test_model_fit_trial.py",
        ),
    },
    "W07a": {
        "title": "Dynamic YAML pack loader, slot editor & 12-act onboarding",
        "depends_on": ("W01", "W03a"),
        "invariants": (),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/stage6/pack_and_slots.py",
            "scaffold/stage6/onboarding.py",
        ),
        "test_candidates": (
            "scaffold/stage6/test_pack_and_slots.py",
            "scaffold/stage6/test_onboarding.py",
        ),
    },
    "W07b": {
        "title": "Windows operations, portable installer, repair, uninstall",
        "depends_on": ("W03a", "W07a"),
        "invariants": (),
        "hardware_deferred": False,
        "evidence_candidates": ("scaffold/v4_governance/windows_ops.py",),
        "test_candidates": ("scaffold/v4_runtime/test_device_mesh_and_winops.py",),
    },
    "W07c": {
        "title": "Public projection exporter & edition parity (T54/T55)",
        "depends_on": ("W01", "W07a"),
        "invariants": (),
        "hardware_deferred": False,
        "evidence_candidates": ("scaffold/v4_governance/pantheon_projection.py",),
        "test_candidates": ("scaffold/v4_governance/test_pantheon_projection.py",),
    },
    "W08a": {
        "title": "Sandboxed tool registry & policy execution engine",
        "depends_on": ("W03a", "W06a"),
        "invariants": (),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/v4_forge/execution_engine.py",
            "scaffold/sandbox/runner.py",
        ),
        "test_candidates": (
            "scaffold/v4_forge/test_v4_forge.py",
            "scaffold/sandbox/test_sandbox.py",
        ),
    },
    "W09a": {
        "title": "Local audio & voice pipeline",
        "depends_on": ("W04a", "W05a", "W08a"),
        "invariants": (),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/voice/stt.py",
            "scaffold/voice/tts.py",
            "scaffold/audio_pipeline/narration.py",
        ),
        "test_candidates": (
            "scaffold/voice/test_voice_loop.py",
            "scaffold/audio_pipeline/test_audio_pipeline.py",
        ),
    },
    "W09b": {
        "title": "Guarded MOM household anchor hardware",
        "depends_on": ("W03a", "W04b", "W09a"),
        "invariants": ("X01",),
        "hardware_deferred": True,
        "hardware_tested": False,
        "evidence_candidates": (),
        "test_candidates": (),
    },
    "W09c": {
        "title": "Needs-you queue, sensors & quiet hours",
        "depends_on": ("W03a", "W04b"),
        "invariants": (),
        "hardware_deferred": False,
        "evidence_candidates": ("scaffold/v4_governance/needs_you_and_sensors.py",),
        "test_candidates": ("scaffold/v4_governance/test_needs_you_and_sensors.py",),
    },
    "W10": {
        "title": "Side-task runner & non-blocking questions",
        "depends_on": ("W05a", "W06a", "W08a"),
        "invariants": ("X02",),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/coordinator/task_store.py",
            "scaffold/v4_runtime/composition_runner.py",
        ),
        "test_candidates": (
            "scaffold/coordinator/test_coordinator.py",
            "scaffold/v4_runtime/test_composition_runner.py",
        ),
    },
    "W11": {
        "title": "Bounded multi-brain delegation & handoff",
        "depends_on": ("W02b", "W03b", "W05a", "W06a"),
        "invariants": ("X03",),
        "hardware_deferred": False,
        "require_all_modules": True,
        "evidence_candidates": (
            "scaffold/adapters_factory/story_and_handoff.py",
            "scaffold/v4_runtime/device_mesh.py",
        ),
        "test_candidates": (
            "scaffold/adapters_factory/test_adapters_factory.py",
            "scaffold/v4_runtime/test_device_mesh_and_winops.py",
        ),
    },
    "W12": {
        "title": "Pantheon World Mapper & visual layout surface",
        "depends_on": ("W07a", "W07b"),
        "invariants": (),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/stage6/pack_and_slots.py",
            "scaffold/workspace/genie_surface.py",
        ),
        "test_candidates": (
            "scaffold/stage6/test_pack_and_slots.py",
            "scaffold/workspace/test_genie.py",
        ),
    },
    "W13": {
        "title": "Embodied persona & hardware presence",
        "depends_on": ("W07b", "W09a", "W12"),
        "invariants": (),
        "hardware_deferred": True,
        "hardware_tested": False,
        "evidence_candidates": (),
        "test_candidates": (),
    },
    "W14": {
        "title": "Companion & edge device delegation hardware",
        "depends_on": ("W02b", "W05a", "W09b", "W11"),
        "invariants": ("X03",),
        "hardware_deferred": True,
        "hardware_tested": False,
        "hardware_note": "software-only foundation (hardware_tested=False; physical Pixel 10 pairing deferred per D-PHONE)",
        "evidence_candidates": ("scaffold/v4_runtime/device_mesh.py",),
        "test_candidates": ("scaffold/v4_runtime/test_device_mesh_and_winops.py",),
    },
    "W15": {
        "title": "Workspace integration, overnight runner & release",
        "depends_on": ("W04b", "W07c", "W10", "W11", "W12"),
        "invariants": (),
        "hardware_deferred": False,
        "evidence_candidates": (
            "scaffold/workspace/genie.py",
            "scaffold/launcher/desktop_launcher.py",
        ),
        "test_candidates": (
            "scaffold/workspace/test_genie.py",
            "scaffold/launcher/test_desktop_launcher.py",
        ),
    },
}


class ScheduleOrderViolation(ValueError):
    """Fail-closed exception raised when a work order's prerequisites are unmet."""

    def __init__(
        self,
        work_order_id: str,
        unmet_prerequisites: list[dict[str, str]],
        violated_invariants: list[str] | None = None,
    ) -> None:
        self.work_order_id = work_order_id
        self.unmet_prerequisites = list(unmet_prerequisites)
        self.violated_invariants = list(violated_invariants or [])
        summary = ", ".join(
            f"{item['prerequisite']}={item['status']}" for item in self.unmet_prerequisites
        )
        inv = f" [invariants: {', '.join(self.violated_invariants)}]" if self.violated_invariants else ""
        super().__init__(
            f"cannot start {work_order_id}: unmet prerequisites ({summary}){inv}"
        )


def topological_order(dag: dict[str, dict[str, Any]] | None = None) -> tuple[str, ...]:
    """Return a deterministic topological ordering of the DAG; raise ValueError on cycle or unknown edge."""
    graph = WORK_ORDER_DAG if dag is None else dag
    in_degree: dict[str, int] = {wo: 0 for wo in graph}
    dependents: dict[str, list[str]] = {wo: [] for wo in graph}

    for wo, meta in graph.items():
        for dep in meta["depends_on"]:
            if dep not in graph:
                raise ValueError(f"work order {wo!r} depends on unknown node {dep!r}")
            dependents[dep].append(wo)
            in_degree[wo] += 1

    ready: deque[str] = deque(sorted(wo for wo, deg in in_degree.items() if deg == 0))
    order: list[str] = []
    while ready:
        node = ready.popleft()
        order.append(node)
        for nxt in sorted(dependents[node]):
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                ready.append(nxt)

    if len(order) != len(graph):
        remaining = sorted(set(graph) - set(order))
        raise ValueError(f"cycle detected in WORK_ORDER_DAG involving: {remaining}")
    return tuple(order)


def verify_dag_acyclic(dag: dict[str, dict[str, Any]] | None = None) -> bool:
    """Verify the work-order DAG is finite, closed, and strictly acyclic."""
    topological_order(dag)
    return True


def transitive_prerequisites(work_order_id: str, dag: dict[str, dict[str, Any]] | None = None) -> tuple[str, ...]:
    """Return all direct and transitive prerequisites of work_order_id in topological order."""
    graph = WORK_ORDER_DAG if dag is None else dag
    if work_order_id not in graph:
        raise ValueError(f"unknown work_order_id: {work_order_id!r}")
    seen: set[str] = set()
    stack = list(graph[work_order_id]["depends_on"])
    while stack:
        dep = stack.pop()
        if dep not in seen:
            seen.add(dep)
            stack.extend(graph[dep]["depends_on"])
    topo = topological_order(graph)
    return tuple(wo for wo in topo if wo in seen)


def _normalize_statuses(statuses: dict[str, str]) -> dict[str, str]:
    if not isinstance(statuses, dict):
        raise ValueError("statuses must be a dict mapping work_order_id to status")
    for wo, st in statuses.items():
        if wo not in WORK_ORDER_DAG:
            raise ValueError(f"unknown work_order_id in statuses: {wo!r}")
        if not isinstance(st, str) or st not in VALID_STATUSES:
            raise ValueError(f"invalid status {st!r} for {wo!r}; expected one of {VALID_STATUSES}")
    return {wo: statuses.get(wo, "unknown") for wo in WORK_ORDER_DAG}


def inspect_repo_statuses(repo_root: str | Path | None = None) -> tuple[dict[str, str], dict[str, list[str]]]:
    """Strictly read-only inspection of local code AND test evidence.

    Never fabricates ``implemented_verified`` or ``active_production``:
    - Requires BOTH module evidence AND test file evidence to report ``partial``
      (software-foundation only; hardware-deferred work orders such as W14 remain
      explicitly ``hardware_tested=False`` even when their software protocol exists).
    - Missing module or test evidence -> ``planned``.
    """
    root = DEFAULT_REPO_ROOT if repo_root is None else Path(repo_root)
    statuses: dict[str, str] = {}
    evidence_map: dict[str, list[str]] = {}

    for wo in TOPOLOGICAL_WORK_ORDERS:
        meta = WORK_ORDER_DAG[wo]
        module_candidates = meta["evidence_candidates"]
        test_candidates = meta.get("test_candidates", ())
        found_modules: list[str] = []
        found_tests: list[str] = []
        if root.is_dir():
            for rel in module_candidates:
                if (root / rel).is_file():
                    found_modules.append(rel)
            for rel in test_candidates:
                if (root / rel).is_file():
                    found_tests.append(rel)
        evidence_map[wo] = found_modules + found_tests
        require_all_modules = bool(meta.get("require_all_modules", False))
        modules_ok = bool(module_candidates) and (
            len(found_modules) == len(module_candidates)
            if require_all_modules
            else bool(found_modules)
        )
        tests_ok = bool(test_candidates) and bool(found_tests)
        if modules_ok and tests_ok:
            statuses[wo] = "partial"
        else:
            statuses[wo] = "planned"
    return statuses, evidence_map


def _check_named_invariants(resolved: dict[str, str]) -> tuple[dict[str, bool], list[dict[str, Any]]]:
    violations: list[dict[str, Any]] = []

    # X01: W00 -> W01 -> W02 -> W03a must be met before W09b (guard before anchor).
    x01_ok = True
    if resolved["W09b"] in ACTIVE_OR_COMPLETE_STATUSES:
        for prereq in ("W00", "W01", "W02", "W03a"):
            if resolved[prereq] in UNMET_STATUSES:
                x01_ok = False
                violations.append(
                    {
                        "rule": "X01_guard_before_anchor",
                        "work_order": "W09b",
                        "work_order_status": resolved["W09b"],
                        "prerequisite": prereq,
                        "prerequisite_status": resolved[prereq],
                        "message": f"X01 violated: W09b is {resolved['W09b']} while {prereq} is {resolved[prereq]}",
                    }
                )

    # X02: W05a + W06a (thin selector / deterministic route) before W10 (side task).
    x02_ok = True
    if resolved["W10"] in ACTIVE_OR_COMPLETE_STATUSES:
        for prereq in ("W05a", "W06a"):
            if resolved[prereq] in UNMET_STATUSES:
                x02_ok = False
                violations.append(
                    {
                        "rule": "X02_thin_selector_before_side_task",
                        "work_order": "W10",
                        "work_order_status": resolved["W10"],
                        "prerequisite": prereq,
                        "prerequisite_status": resolved[prereq],
                        "message": f"X02 violated: W10 is {resolved['W10']} while {prereq} is {resolved[prereq]}",
                    }
                )

    # X03: W02b (portable packet) + W05a (body adapter) before W11 / W14 (delegation).
    x03_ok = True
    for target in ("W11", "W14"):
        if resolved[target] in ACTIVE_OR_COMPLETE_STATUSES:
            for prereq in ("W02b", "W05a"):
                if resolved[prereq] in UNMET_STATUSES:
                    x03_ok = False
                    violations.append(
                        {
                            "rule": "X03_packet_body_before_delegation",
                            "work_order": target,
                            "work_order_status": resolved[target],
                            "prerequisite": prereq,
                            "prerequisite_status": resolved[prereq],
                            "message": f"X03 violated: {target} is {resolved[target]} while {prereq} is {resolved[prereq]}",
                        }
                    )

    invariants = {
        "X01_guard_before_anchor": x01_ok,
        "X02_thin_selector_before_side_task": x02_ok,
        "X03_packet_body_before_delegation": x03_ok,
    }
    return invariants, violations


def evaluate_schedule_gate(
    statuses: dict[str, str] | None = None,
    repo_root: Path | str | None = None,
) -> dict[str, Any]:
    """Evaluate Spec v4 §7.1 schedule dependency order and X01/X02/X03 invariants."""
    evidence_map: dict[str, list[str]]
    if statuses is None:
        resolved, evidence_map = inspect_repo_statuses(repo_root)
    else:
        resolved = _normalize_statuses(statuses)
        evidence_map = {wo: [] for wo in WORK_ORDER_DAG}

    invariants, violations = _check_named_invariants(resolved)

    # General DAG rule: no work order may be implemented_verified or active_production
    # if any direct or transitive prerequisite is planned, blocked, or unknown.
    for wo in TOPOLOGICAL_WORK_ORDERS:
        wo_status = resolved[wo]
        if wo_status not in COMPLETED_STATUSES:
            continue
        for dep in transitive_prerequisites(wo):
            dep_status = resolved[dep]
            if dep_status in UNMET_STATUSES:
                violations.append(
                    {
                        "rule": "DAG_prerequisite_order",
                        "work_order": wo,
                        "work_order_status": wo_status,
                        "prerequisite": dep,
                        "prerequisite_status": dep_status,
                        "message": f"{wo} cannot be {wo_status} while prerequisite {dep} is {dep_status}",
                    }
                )

    work_orders = [
        {
            "id": wo,
            "title": WORK_ORDER_DAG[wo]["title"],
            "status": resolved[wo],
            "depends_on": list(WORK_ORDER_DAG[wo]["depends_on"]),
            "hardware_deferred": WORK_ORDER_DAG[wo]["hardware_deferred"],
            "hardware_tested": WORK_ORDER_DAG[wo].get(
                "hardware_tested",
                False if WORK_ORDER_DAG[wo]["hardware_deferred"] else None,
            ),
            "hardware_note": WORK_ORDER_DAG[wo].get("hardware_note"),
            "invariants": list(WORK_ORDER_DAG[wo]["invariants"]),
            "evidence_paths": list(evidence_map[wo]),
        }
        for wo in TOPOLOGICAL_WORK_ORDERS
    ]

    dependency_order_ok = (len(violations) == 0) and all(invariants.values())
    return {
        "ok": True,
        "work_orders": work_orders,
        "violations": violations,
        "dependency_order_ok": dependency_order_ok,
        "invariants": invariants,
    }


def assert_can_start(
    work_order_id: str,
    statuses: dict[str, str],
    *,
    require_verified: bool = False,
) -> dict[str, Any]:
    """Fail-closed gate raising ScheduleOrderViolation if any prerequisite is unmet.

    When ``require_verified=False`` (default), prerequisites at ``partial`` or higher satisfy
    software-foundation development readiness and ``software_foundation_only`` is returned as
    ``True`` whenever any prerequisite is ``partial``. When ``require_verified=True``, every
    direct and transitive prerequisite must be ``implemented_verified`` or ``active_production``.
    """
    if not isinstance(work_order_id, str) or work_order_id not in WORK_ORDER_DAG:
        raise ValueError(f"unknown work_order_id: {work_order_id!r}")
    resolved = _normalize_statuses(statuses)

    allowed_statuses = COMPLETED_STATUSES if require_verified else MET_PREREQ_STATUSES
    all_prereqs = transitive_prerequisites(work_order_id)
    unmet: list[dict[str, str]] = []
    partial_prereqs: list[str] = []
    for dep in all_prereqs:
        st = resolved[dep]
        if st not in allowed_statuses:
            unmet.append({"prerequisite": dep, "status": st})
        elif st == "partial":
            partial_prereqs.append(dep)

    if unmet:
        unmet_ids = {item["prerequisite"] for item in unmet}
        violated_invs: list[str] = []
        if work_order_id == "W09b" and (unmet_ids & {"W00", "W01", "W02", "W03a"}):
            violated_invs.append("X01_guard_before_anchor")
        if work_order_id == "W10" and (unmet_ids & {"W05a", "W06a"}):
            violated_invs.append("X02_thin_selector_before_side_task")
        if work_order_id in ("W11", "W14") and (unmet_ids & {"W02b", "W05a"}):
            violated_invs.append("X03_packet_body_before_delegation")
        raise ScheduleOrderViolation(work_order_id, unmet, violated_invs)

    return {
        "ok": True,
        "can_start": True,
        "work_order_id": work_order_id,
        "require_verified": bool(require_verified),
        "software_foundation_only": bool(partial_prereqs),
        "partial_prerequisites": partial_prereqs,
        "direct_prerequisites": list(WORK_ORDER_DAG[work_order_id]["depends_on"]),
        "transitive_prerequisites": list(all_prereqs),
    }


# Verify canonical DAG acyclicity on module import.
TOPOLOGICAL_WORK_ORDERS: tuple[str, ...] = topological_order(WORK_ORDER_DAG)

__all__ = [
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    "VALID_STATUSES",
    "UNMET_STATUSES",
    "COMPLETED_STATUSES",
    "MET_PREREQ_STATUSES",
    "WORK_ORDER_DAG",
    "TOPOLOGICAL_WORK_ORDERS",
    "ScheduleOrderViolation",
    "topological_order",
    "verify_dag_acyclic",
    "transitive_prerequisites",
    "inspect_repo_statuses",
    "evaluate_schedule_gate",
    "assert_can_start",
]

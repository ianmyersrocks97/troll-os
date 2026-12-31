"""Quota- & latency-aware local Multi-Model Build -> Test -> Review Loop (Phase 2 #4 OpenFactory).

Combines Phase 1's affected-test selector (`selective_tests.py`) and offline static security
auditor (`security_audit.py`) with strict role separation (`builder_model != reviewer_model`),
wall-clock / round budgets, and Reforge Gate safety (never auto-approves immutable zones or
bypasses the full test suite / R3 user grant).
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from scaffold.evals.selective_tests import select_affected_tests
from scaffold.skills.security_audit import audit_file

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"


@dataclass(frozen=True)
class LoopBudget:
    max_rounds: int = 3
    max_total_ms: float = 120_000.0
    require_distinct_reviewer: bool = True


@dataclass
class RoundOutcome:
    round_num: int
    builder_model: str
    reviewer_model: str
    changed_files: list[str]
    selected_tests: list[str]
    tests_ok: bool
    audit_blocking_count: int
    review_approved: bool
    review_notes: str
    immutable_zone_touches: list[str]
    elapsed_ms: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def run_build_review_loop(
    *,
    objective: str,
    repo_root: Path,
    builder_model: str,
    reviewer_model: str,
    builder_fn: Callable[[int, str], dict[str, Any]],
    test_runner_fn: Callable[[list[str]], dict[str, Any]],
    reviewer_fn: Callable[[dict[str, Any]], dict[str, Any]],
    budget: LoopBudget | None = None,
    scan_subdirs: list[str] | None = None,
) -> dict[str, Any]:
    """Run iterative build -> selective_test -> security_audit -> independent_review rounds."""
    b = budget or LoopBudget()
    if b.require_distinct_reviewer and builder_model.strip().lower() == reviewer_model.strip().lower():
        raise ValueError("builder_model and reviewer_model must be distinct for independent review")

    repo_root = Path(repo_root).resolve()
    t_start = time.perf_counter()
    rounds: list[dict[str, Any]] = []
    feedback = ""
    status = "max_rounds_reached"
    requires_human_review = False

    for r_num in range(1, max(1, b.max_rounds) + 1):
        if (time.perf_counter() - t_start) * 1000.0 > b.max_total_ms:
            status = "latency_budget_exceeded"
            break

        r_t0 = time.perf_counter()
        build_res = builder_fn(r_num, feedback)
        changed = list(build_res.get("changed_files") or ())

        # 1. Early-feedback affected-test selection + immutable zone check
        sel = select_affected_tests(changed, repo_root=repo_root, scan_subdirs=scan_subdirs)
        immutable_hits = sel["immutable_zone_touches"]
        if immutable_hits:
            requires_human_review = True

        # 2. Run targeted tests
        test_res = test_runner_fn(sel["selected_tests"])
        tests_ok = bool(test_res.get("ok", False))

        # 3. Offline static security audit on changed files
        audit_hits: list[dict[str, Any]] = []
        for rel in sel["changed_files"]:
            fp = repo_root / rel
            if fp.is_file():
                for f in audit_file(fp, root=repo_root):
                    if f.severity in ("critical", "high"):
                        audit_hits.append(f.to_dict())

        # 4. Independent reviewer pass
        rev_res = reviewer_fn({
            "round": r_num,
            "objective": objective,
            "changed_files": sel["changed_files"],
            "tests_ok": tests_ok,
            "test_summary": test_res.get("summary", ""),
            "audit_blocking": audit_hits,
            "immutable_zone_touches": immutable_hits,
        })
        approved = bool(rev_res.get("approved", False)) and tests_ok and len(audit_hits) == 0
        notes = str(rev_res.get("notes") or "")

        r_elapsed = round((time.perf_counter() - r_t0) * 1000.0, 2)
        outcome = RoundOutcome(
            round_num=r_num,
            builder_model=builder_model,
            reviewer_model=reviewer_model,
            changed_files=sel["changed_files"],
            selected_tests=sel["selected_tests"],
            tests_ok=tests_ok,
            audit_blocking_count=len(audit_hits),
            review_approved=approved,
            review_notes=notes,
            immutable_zone_touches=immutable_hits,
            elapsed_ms=r_elapsed,
        )
        rounds.append(outcome.to_dict())

        if approved:
            status = "human_review_required" if requires_human_review else "ready_for_full_suite_and_r3"
            break

        # Build feedback for next iteration
        reasons: list[str] = []
        if not tests_ok:
            reasons.append(f"Targeted tests failed: {test_res.get('summary', 'failed')}")
        if audit_hits:
            reasons.append(f"Security audit blocking hits: {[h['rule_id'] for h in audit_hits]}")
        if notes:
            reasons.append(f"Reviewer notes: {notes}")
        feedback = " | ".join(reasons) or "Address review findings"

    return {
        "ok": status == "ready_for_full_suite_and_r3",
        "status": status,
        "rounds_executed": len(rounds),
        "total_elapsed_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
        "requires_human_review": requires_human_review,
        # Hard Charter invariants (never bypassed):
        "full_suite_still_required": True,
        "r3_grant_still_required": True,
        "rounds": rounds,
    }

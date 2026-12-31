"""Tests for multi-model Build -> Test -> Review loop (#4 OpenFactory)."""
from __future__ import annotations

from pathlib import Path

import pytest

from scaffold.learning.build_review_loop import LoopBudget, run_build_review_loop


def test_build_review_loop_iterates_fixes_security_hit_and_converges(tmp_path: Path):
    pkg = tmp_path / "app"
    pkg.mkdir()
    (pkg / "mod.py").write_text("def f(): return 1\n", encoding="utf-8")
    (pkg / "test_mod.py").write_text("from app.mod import f\ndef test_f(): assert f() == 1\n", encoding="utf-8")

    # Distinct reviewer model is enforced
    with pytest.raises(ValueError, match="distinct"):
        run_build_review_loop(
            objective="test",
            repo_root=tmp_path,
            builder_model="qwen-coder",
            reviewer_model="qwen-coder",
            builder_fn=lambda r, fb: {"changed_files": []},
            test_runner_fn=lambda ts: {"ok": True},
            reviewer_fn=lambda ctx: {"approved": True},
        )

    def builder(round_num: int, feedback: str) -> dict:
        if round_num == 1:
            # Round 1 introduces an eval() security violation
            (pkg / "mod.py").write_text("def f(x): return eval(x)\n", encoding="utf-8")
        else:
            # Round 2 fixes it after seeing security audit feedback
            assert "PY-DYNAMIC-EXEC" in feedback
            (pkg / "mod.py").write_text("def f(x): return int(x)\n", encoding="utf-8")
        return {"changed_files": ["app/mod.py"]}

    res = run_build_review_loop(
        objective="Parse int safely",
        repo_root=tmp_path,
        builder_model="local-qwen-coder",
        reviewer_model="local-gpt-oss-20b",
        builder_fn=builder,
        test_runner_fn=lambda ts: {"ok": True, "summary": f"ran {len(ts)}"},
        reviewer_fn=lambda ctx: {"approved": len(ctx["audit_blocking"]) == 0, "notes": "looks clean" if not ctx["audit_blocking"] else "remove eval"},
        budget=LoopBudget(max_rounds=3),
    )
    assert res["ok"] is True
    assert res["status"] == "ready_for_full_suite_and_r3"
    assert res["rounds_executed"] == 2
    assert res["rounds"][0]["audit_blocking_count"] == 1
    assert res["rounds"][1]["audit_blocking_count"] == 0
    assert res["full_suite_still_required"] is True
    assert res["r3_grant_still_required"] is True


def test_build_review_loop_never_auto_approves_immutable_zones(tmp_path: Path):
    gov = tmp_path / "scaffold" / "v4_governance"
    gov.mkdir(parents=True)
    (gov / "reforge_gate.py").write_text("# immutable\n", encoding="utf-8")

    res = run_build_review_loop(
        objective="touch gate",
        repo_root=tmp_path,
        builder_model="local-a",
        reviewer_model="local-b",
        builder_fn=lambda r, fb: {"changed_files": ["scaffold/v4_governance/reforge_gate.py"]},
        test_runner_fn=lambda ts: {"ok": True},
        reviewer_fn=lambda ctx: {"approved": True},
    )
    assert res["ok"] is False
    assert res["status"] == "human_review_required"
    assert res["requires_human_review"] is True

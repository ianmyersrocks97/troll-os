"""Tests for Bounded Formal Invariant Model Checker & Lean 4 Exporter (#40)."""
from __future__ import annotations

from scaffold.evals.formal_invariants import export_lean4_spec, verify_all_charter_invariants


def test_formal_charter_invariants_pass_exhaustively_and_export_lean4():
    report = verify_all_charter_invariants()
    assert report["ok"] is True
    assert report["total_invariants"] == 4
    assert report["total_states_checked"] >= 60
    assert all(r["passed"] and r["counterexample"] is None for r in report["results"])

    lean_src = export_lean4_spec()
    assert "namespace TrollOS.Charter" in lean_src
    assert "theorem a9_voice_never_confirms_t2" in lean_src
    assert "theorem p0_never_egresses" in lean_src
    assert "theorem home_assistant_core_slice_survives_stop" in lean_src

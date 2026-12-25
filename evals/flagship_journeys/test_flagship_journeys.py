"""Tests for COMP-15 flagship journeys runner (honest labels, zero U-matrix edits)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from evals.flagship_journeys.runner import run_all_journeys

REPO_ROOT = Path(__file__).resolve().parents[2]
U_MATRIX = REPO_ROOT / "docs" / "genesis-1217" / "v2" / "level_a_u_matrix.md"


def test_five_flagship_journeys_emit_honest_evidence_and_do_not_edit_u_matrix(tmp_path: Path):
    before = hashlib.sha256(U_MATRIX.read_bytes()).hexdigest() if U_MATRIX.exists() else None
    report = run_all_journeys(tmp_path / "run", include_live_local_model=True)
    after = hashlib.sha256(U_MATRIX.read_bytes()).hexdigest() if U_MATRIX.exists() else None
    assert before == after
    assert report["u_matrix_modified"] is False

    by_id = {j["journey_id"]: j for j in report["journeys"]}
    assert set(by_id) >= {
        "J1_docs_compare_claims",
        "J2_plan_daily_ics",
        "J3_audio_edl_undo",
        "J4_code_patch_undo",
        "J5_intent_graph_plan_mocked",
        "J_live_local_model",
    }
    for jid in ("J1_docs_compare_claims", "J2_plan_daily_ics", "J3_audio_edl_undo", "J4_code_patch_undo"):
        assert by_id[jid]["status"] == "PASS", by_id[jid]
        assert by_id[jid]["model_mode"] == "zero_model"
        assert isinstance(by_id[jid]["not_run_steps"], list)
        assert Path(by_id[jid]["evidence_path"]).is_file()
        assert json.loads(Path(by_id[jid]["evidence_path"]).read_text(encoding="utf-8"))["ok"] is True

    assert by_id["J5_intent_graph_plan_mocked"]["status"] == "PASS"
    assert by_id["J5_intent_graph_plan_mocked"]["model_mode"] == "mocked_model"
    assert "graph_crystallization_and_reuse" in by_id["J5_intent_graph_plan_mocked"]["not_run_steps"]
    assert by_id["J_live_local_model"]["status"] == "NOT_RUN"
    assert by_id["J_live_local_model"]["model_mode"] == "live_local_model"

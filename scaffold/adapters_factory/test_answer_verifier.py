"""Unit tests for deterministic zero-model P0 Answer Verifier (W1-1)."""
from __future__ import annotations

from pathlib import Path

import pytest

from scaffold.adapters_factory import answer_verifier as av
from scaffold.adapters_factory.ops_contacts import LocalPersonalOpsStore
from scaffold.adapters_factory.ops_finance import LocalFinanceStore


def test_verify_finance_claims_exact_mismatch_month_and_unverifiable(tmp_path: Path):
    fin = LocalFinanceStore(tmp_path / "fin.sqlite", clock=lambda: 1796083200.0)
    fin.upsert_envelope("p1", envelope_id="food", name="Groceries", monthly_cap_cents=50000)
    fin.import_csv(
        "p1",
        "date,description,amount,envelope_id\n"
        "2026-12-01,Paycheck,1000.00,\n"
        "2026-12-02,Market,-100.10,food\n"
        "2026-12-03,Bakery,-0.20,food\n"
        "2026-11-10,Old,-40.00,food\n",
        account_name="Checking",
    )

    ok = av.verify_finance_claims(
        fin,
        "p1",
        {
            "envelopes": [{"envelope_id": "food", "monthly_cap_cents": 50000, "spent_cents": 10030, "remaining_cents": 39970}],
            "reconciliation": {"account_name": "Checking", "opening_cents": 0, "closing_cents": 85970, "expected_balanced": True},
            "tx_count": 4,
            "total_amount_cents": 85970,
        },
        month="2026-12",
    )
    assert ok["verified"] is True and ok["status"] == "VERIFIED" and ok["model_calls"] == 0 and ok["data_class"] == "P0"

    # 1-cent mismatch fails closed.
    bad = av.verify_finance_claims(
        fin,
        "p1",
        {"envelopes": [{"envelope_id": "food", "spent_cents": 10031}]},
        month="2026-12",
    )
    assert bad["verified"] is False and bad["status"] == "MISMATCH" and bad["mismatches"][0]["delta"] == 1

    # Wrong month fails closed.
    wrong_month = av.verify_finance_claims(
        fin,
        "p1",
        {"envelopes": [{"envelope_id": "food", "spent_cents": 10030}]},
        month="2026-11",
    )
    assert wrong_month["verified"] is False and wrong_month["status"] == "MISMATCH"

    # Missing envelope & empty claims are UNVERIFIABLE (never fabricated VERIFIED).
    missing = av.verify_finance_claims(fin, "p1", {"envelopes": [{"envelope_id": "missing", "spent_cents": 0}]}, month="2026-12")
    assert missing["verified"] is False and missing["status"] == "UNVERIFIABLE"
    empty = av.verify_finance_claims(fin, "p1", {}, month="2026-12")
    assert empty["verified"] is False and empty["status"] == "UNVERIFIABLE"
    no_metrics = av.verify_finance_claims(fin, "p1", {"envelopes": [{"envelope_id": "food"}]}, month="2026-12")
    assert no_metrics["verified"] is False and no_metrics["status"] == "UNVERIFIABLE"

    # B4: all five exact bypass cases must be rejected or flagged (never VERIFIED).
    with pytest.raises(ValueError, match="integer"):
        av.verify_finance_claims(fin, "p1", {"tx_count": 2.9}, month="2026-12")
    with pytest.raises(ValueError, match="unknown keys"):
        av.verify_finance_claims(fin, "p1", {"tx_count": 4, "net_worth_cents": 999}, month="2026-12")
    with pytest.raises(ValueError, match="unknown keys"):
        av.verify_finance_claims(fin, "p1", {"envelopes": [{"envelope_id": "food", "spent_cents": 10030, "spent": 999}]}, month="2026-12")
    unbal_null = av.verify_finance_claims(
        fin,
        "p1",
        {"tx_count": 4, "reconciliation": {"account_name": "Checking", "opening_cents": 0, "closing_cents": 1, "expected_balanced": None}},
        month="2026-12",
    )
    assert unbal_null["verified"] is False and unbal_null["status"] == "MISMATCH"
    with pytest.raises(ValueError, match="boolean"):
        av.verify_finance_claims(
            fin,
            "p1",
            {"reconciliation": {"account_name": "Checking", "opening_cents": 0, "closing_cents": 85970, "expected_balanced": "false"}},
            month="2026-12",
        )
    # Verify check did not write a reconciliation row.
    assert fin.export_profile("p1")["reconciliations"] == []


def test_verify_personal_ops_and_decimal_sum_claims(tmp_path: Path):
    pers = LocalPersonalOpsStore(tmp_path / "personal.sqlite")
    pers.upsert_contact("p1", contact_id="c1", display_name="Ada", follow_up_date="2026-12-28")
    pers.upsert_contact("p1", contact_id="c2", display_name="Grace", follow_up_date="2027-01-20")
    pers.log_workout("p1", entry_id="w1", logged_date="2026-12-25", movement="squat", reps=10, sets=3)

    res_ok = av.verify_personal_ops_claims(
        pers, "p1", {"contacts_count": 2, "workouts_count": 1, "due_before": {"date": "2026-12-31", "expected_count": 1}}
    )
    assert res_ok["verified"] is True and res_ok["status"] == "VERIFIED" and res_ok["model_calls"] == 0

    res_bad = av.verify_personal_ops_claims(pers, "p1", {"contacts_count": 3})
    assert res_bad["verified"] is False and res_bad["status"] == "MISMATCH"

    sum_ok = av.verify_sum_claim(["0.10", "0.20"], "0.30")
    assert sum_ok["verified"] is True and sum_ok["status"] == "VERIFIED"
    sum_bad = av.verify_sum_claim(["0.10", "0.20"], "0.31")
    assert sum_bad["verified"] is False and sum_bad["status"] == "MISMATCH" and sum_bad["mismatches"][0]["delta"] == 1
    assert av.verify_sum_claim([], "0.00")["status"] == "UNVERIFIABLE"
    with pytest.raises(ValueError):
        av.verify_sum_claim(["$1.00"], "1.00")

    # B4 leftovers: blank due_before.date rejected, and count is NOT capped at 200.
    for blank in ("", "   "):
        with pytest.raises(ValueError):
            av.verify_personal_ops_claims(pers, "p1", {"due_before": {"date": blank, "expected_count": 2}})
    pers_big = LocalPersonalOpsStore(tmp_path / "personal_big.sqlite")
    for idx in range(205):
        pers_big.upsert_contact("p1", contact_id=f"c_{idx}", display_name=f"Person {idx}", follow_up_date="2026-12-20")
    capped_bad = av.verify_personal_ops_claims(
        pers_big, "p1", {"due_before": {"date": "2026-12-31", "expected_count": 200}}
    )
    assert capped_bad["verified"] is False and capped_bad["status"] == "MISMATCH"
    capped_ok = av.verify_personal_ops_claims(
        pers_big, "p1", {"due_before": {"date": "2026-12-31", "expected_count": 205}}
    )
    assert capped_ok["verified"] is True and capped_ok["status"] == "VERIFIED"

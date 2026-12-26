"""Deterministic zero-model Answer Verifier for local P0 finance and personal ops claims.

Wave 1 (W1-1):
- HANDSFREE_LEVEL = "H0"
- DATA_CLASS_MAX = "P0"
- NETWORK_ALLOWED = False
- Zero model calls, zero float math (exact integer cents + Decimal), strictly read-only.
- Fail-closed: empty claims or missing envelopes/accounts return verified=False, status="UNVERIFIABLE".
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from scaffold.adapters_factory.ops_contacts import LocalPersonalOpsStore
from scaffold.adapters_factory.ops_finance import (
    LocalFinanceStore,
    parse_dollar_amount_to_cents,
    parse_exact_cents,
)

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"
NETWORK_ALLOWED = False

_FINANCE_KEYS = frozenset({"envelopes", "reconciliation", "tx_count", "total_amount_cents"})
_ENVELOPE_METRIC_KEYS = ("monthly_cap_cents", "spent_cents", "remaining_cents", "net_cents")
_ENVELOPE_ITEM_KEYS = frozenset({"envelope_id", *_ENVELOPE_METRIC_KEYS})
_RECON_KEYS = frozenset({
    "account_name",
    "opening_cents",
    "closing_cents",
    "expected_balanced",
    "expected_difference_cents",
})
_PERSONAL_KEYS = frozenset({"contacts_count", "workouts_count", "due_before"})
_DUE_BEFORE_KEYS = frozenset({"date", "expected_count"})


def _reject_unknown_keys(mapping: Mapping[str, Any], allowed: frozenset[str], label: str) -> None:
    unknown = sorted(str(k) for k in mapping.keys() if k not in allowed)
    if unknown:
        raise ValueError(f"unknown keys in {label}: {unknown}")


def _result(checks: list[dict[str, Any]], mismatches: list[dict[str, Any]], *, unverifiable: list[dict[str, Any]]) -> dict[str, Any]:
    if mismatches:
        status = "MISMATCH"
        verified = False
    elif unverifiable or not checks:
        status = "UNVERIFIABLE"
        verified = False
    else:
        status = "VERIFIED"
        verified = True
    return {
        "verified": verified,
        "status": status,
        "checks": checks,
        "mismatches": mismatches,
        "unverifiable": unverifiable,
        "model_calls": 0,
        "data_class": DATA_CLASS_MAX,
        "network_allowed": NETWORK_ALLOWED,
    }


def _check_int(
    checks: list[dict[str, Any]],
    mismatches: list[dict[str, Any]],
    field: str,
    expected_raw: Any,
    actual: int,
) -> None:
    expected = parse_exact_cents(expected_raw, field)
    ok = expected == actual
    rec = {"field": field, "expected": expected, "actual": actual, "ok": ok}
    checks.append(rec)
    if not ok:
        mismatches.append({**rec, "delta": expected - actual})


def verify_finance_claims(
    store: LocalFinanceStore,
    profile: str,
    claims: Mapping[str, Any],
    *,
    month: str | None = None,
) -> dict[str, Any]:
    """Verify claimed finance numbers against LocalFinanceStore without mutating SQLite."""
    if not isinstance(claims, Mapping):
        raise ValueError("claims must be a mapping")
    _reject_unknown_keys(claims, _FINANCE_KEYS, "claims")
    checks: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []
    unverifiable: list[dict[str, Any]] = []

    if "envelopes" in claims and claims["envelopes"] is not None:
        env_claims = claims["envelopes"]
        if not isinstance(env_claims, Sequence) or isinstance(env_claims, (str, bytes)):
            raise ValueError("claims.envelopes must be a sequence of objects")
        summary_by_id = {row["envelope_id"]: row for row in store.envelope_summary(profile, month=month)}
        for idx, item in enumerate(env_claims):
            if not isinstance(item, Mapping) or "envelope_id" not in item:
                raise ValueError(f"claims.envelopes[{idx}] must include envelope_id")
            _reject_unknown_keys(item, _ENVELOPE_ITEM_KEYS, f"claims.envelopes[{idx}]")
            eid = str(item["envelope_id"])
            actual_env = summary_by_id.get(eid)
            if actual_env is None:
                unverifiable.append({"field": f"envelopes[{eid}]", "reason": "envelope_not_found"})
                continue
            env_checked = 0
            for key in _ENVELOPE_METRIC_KEYS:
                if key in item and item[key] is not None:
                    _check_int(checks, mismatches, f"envelopes[{eid}].{key}", item[key], int(actual_env[key]))
                    env_checked += 1
            if env_checked == 0:
                unverifiable.append({"field": f"envelopes[{eid}]", "reason": "no_checkable_fields"})

    export_data: dict[str, Any] | None = None

    def _exported() -> dict[str, Any]:
        nonlocal export_data
        if export_data is None:
            export_data = store.export_profile(profile)
        return export_data

    if "reconciliation" in claims and claims["reconciliation"] is not None:
        rec_claim = claims["reconciliation"]
        if not isinstance(rec_claim, Mapping):
            raise ValueError("claims.reconciliation must be a mapping")
        _reject_unknown_keys(rec_claim, _RECON_KEYS, "claims.reconciliation")
        acct_name = str(rec_claim.get("account_name", "")).strip()
        if not acct_name:
            raise ValueError("claims.reconciliation.account_name is required")
        opening = parse_exact_cents(rec_claim.get("opening_cents"), "reconciliation.opening_cents")
        closing = parse_exact_cents(rec_claim.get("closing_cents"), "reconciliation.closing_cents")
        norm_acct = " ".join(acct_name.casefold().split())
        txs = [
            tx for tx in _exported()["transactions"]
            if " ".join(str(tx.get("account_name", "")).casefold().split()) == norm_acct
        ]
        if not txs:
            unverifiable.append({"field": f"reconciliation[{acct_name}]", "reason": "account_has_no_transactions"})
        else:
            computed = opening + sum(int(tx["amount_cents"]) for tx in txs)
            diff = closing - computed
            balanced = diff == 0
            raw_bal = rec_claim.get("expected_balanced")
            raw_diff = rec_claim.get("expected_difference_cents")
            if raw_bal is not None:
                if type(raw_bal) is not bool:
                    raise ValueError("reconciliation.expected_balanced must be a boolean")
                ok = raw_bal == balanced
                rec = {
                    "field": f"reconciliation[{acct_name}].balanced",
                    "expected": raw_bal,
                    "actual": balanced,
                    "ok": ok,
                }
                checks.append(rec)
                if not ok:
                    mismatches.append(rec)
            if raw_diff is not None:
                _check_int(checks, mismatches, f"reconciliation[{acct_name}].difference_cents",
                           raw_diff, diff)
            if raw_bal is None and raw_diff is None:
                ok = balanced
                rec = {
                    "field": f"reconciliation[{acct_name}].balanced",
                    "expected": True,
                    "actual": balanced,
                    "difference_cents": diff,
                    "ok": ok,
                }
                checks.append(rec)
                if not ok:
                    mismatches.append(rec)

    if "tx_count" in claims and claims["tx_count"] is not None:
        raw_cnt = claims["tx_count"]
        if type(raw_cnt) is not int or raw_cnt < 0:
            raise ValueError("claims.tx_count must be a non-negative integer")
        exp_cnt = raw_cnt
        actual_cnt = len(_exported()["transactions"])
        ok = exp_cnt == actual_cnt
        rec = {"field": "tx_count", "expected": exp_cnt, "actual": actual_cnt, "ok": ok}
        checks.append(rec)
        if not ok:
            mismatches.append(rec)

    if "total_amount_cents" in claims and claims["total_amount_cents"] is not None:
        actual_total = sum(int(tx["amount_cents"]) for tx in _exported()["transactions"])
        _check_int(checks, mismatches, "total_amount_cents", claims["total_amount_cents"], actual_total)

    return _result(checks, mismatches, unverifiable=unverifiable)


def verify_personal_ops_claims(
    store: LocalPersonalOpsStore,
    profile: str,
    claims: Mapping[str, Any],
) -> dict[str, Any]:
    """Verify claimed contact and private workout counts against LocalPersonalOpsStore."""
    if not isinstance(claims, Mapping):
        raise ValueError("claims must be a mapping")
    _reject_unknown_keys(claims, _PERSONAL_KEYS, "claims")
    checks: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []
    unverifiable: list[dict[str, Any]] = []

    counts = store.summary_counts(profile)
    for claim_key, actual_key in (("contacts_count", "contacts"), ("workouts_count", "workouts")):
        if claim_key in claims and claims[claim_key] is not None:
            raw = claims[claim_key]
            if type(raw) is not int or raw < 0:
                raise ValueError(f"claims.{claim_key} must be a non-negative integer")
            actual = int(counts[actual_key])
            ok = raw == actual
            rec = {"field": claim_key, "expected": raw, "actual": actual, "ok": ok}
            checks.append(rec)
            if not ok:
                mismatches.append(rec)

    if "due_before" in claims and claims["due_before"] is not None:
        db = claims["due_before"]
        if not isinstance(db, Mapping) or "date" not in db or "expected_count" not in db:
            raise ValueError("claims.due_before requires date and expected_count")
        _reject_unknown_keys(db, _DUE_BEFORE_KEYS, "claims.due_before")
        exp_due = db["expected_count"]
        if type(exp_due) is not int or exp_due < 0:
            raise ValueError("claims.due_before.expected_count must be a non-negative integer")
        raw_date = db["date"]
        if not isinstance(raw_date, str) or not raw_date.strip():
            raise ValueError("claims.due_before.date must be a non-empty YYYY-MM-DD string")
        clean_date = raw_date.strip()
        actual_due = store.count_contacts_due_before(profile, clean_date)
        ok = exp_due == actual_due
        rec = {"field": f"due_before[{clean_date}]", "expected": exp_due, "actual": actual_due, "ok": ok}
        checks.append(rec)
        if not ok:
            mismatches.append(rec)

    return _result(checks, mismatches, unverifiable=unverifiable)


def verify_sum_claim(line_items_dollars: Sequence[str], claimed_total_dollars: str) -> dict[str, Any]:
    """Verify a claimed dollar sum exactly using integer cents (Decimal parser, zero floats)."""
    if not isinstance(line_items_dollars, Sequence) or isinstance(line_items_dollars, (str, bytes)):
        raise ValueError("line_items_dollars must be a sequence of decimal dollar strings")
    if not line_items_dollars:
        return _result([], [], unverifiable=[{"field": "sum", "reason": "no_line_items"}])
    computed_cents = sum(
        parse_dollar_amount_to_cents(item, f"line_items[{i}]") for i, item in enumerate(line_items_dollars)
    )
    claimed_cents = parse_dollar_amount_to_cents(claimed_total_dollars, "claimed_total_dollars")
    checks: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []
    ok = computed_cents == claimed_cents
    rec = {"field": "sum_cents", "expected": claimed_cents, "actual": computed_cents, "ok": ok}
    checks.append(rec)
    if not ok:
        mismatches.append({**rec, "delta": claimed_cents - computed_cents})
    return _result(checks, mismatches, unverifiable=[])

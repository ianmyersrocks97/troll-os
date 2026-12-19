"""Focus 12 Wave 1 Lane 4 tests: MS3 Compounding Cycle & Multi-Arm Trial Harness."""
from __future__ import annotations

import hashlib
import os
import random
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scaffold.learning import compounding_harness as ch  # noqa: E402
from scaffold.learning.compounding_harness import (  # noqa: E402
    CompoundingCase,
    CompoundingGrantError,
    CompoundingHarnessStore,
    CompoundingRefused,
    CompoundingTamperError,
    DATA_CLASS_MAX,
    DEFAULT_DB_NAME,
    DOMAIN_COMPOUNDING_PROMOTE,
    DOMAIN_COMPOUNDING_RECEIPT,
    HANDSFREE_LEVEL,
    SealedSplitError,
    SealedUnseenHoldout,
    TransformRecipe,
    VERDICT_COMPLETED_NO_GAIN,
    VERDICT_PROMOTE_PROPOSED,
    VERDICT_REJECTED_REGRESSION,
    builtin_unseen_date_normalization_cases,
    case_split_hash,
    evaluate_multi_arm_holdout,
    learn_recipe_from_dev,
    sign_compounding_grant,
    split_unseen_cases,
)
from scaffold.v4_governance.sqlite_ledger import LedgerUnavailableError  # noqa: E402
from scaffold.v4_governance.trust_ladder import (  # noqa: E402
    DOMAIN_EPISODE,
    DOMAIN_STORE_WRITE,
    DOMAIN_USER_GRANT,
    Ed25519Signer,
    StoreWriteRejected,
)


def _new_signer() -> Ed25519Signer:
    return Ed25519Signer(Ed25519PrivateKey.generate())


@pytest.fixture
def store(tmp_path: Path) -> CompoundingHarnessStore:
    return CompoundingHarnessStore(tmp_path / DEFAULT_DB_NAME)


# --------------------------------------------------------------------------- sealed split & tamper
def test_deterministic_group_split_zero_leakage():
    cases = builtin_unseen_date_normalization_cases()
    dev_a, holdout_a = split_unseen_cases("date_norm", cases)

    shuffled = list(cases)
    random.Random(42).shuffle(shuffled)
    dev_b, holdout_b = split_unseen_cases("date_norm", shuffled)

    assert dev_a == dev_b
    assert holdout_a.seal_sha256 == holdout_b.seal_sha256
    assert len(dev_a) > 0 and len(holdout_a) > 0
    assert len(dev_a) + len(holdout_a) == len(cases)

    # Zero source_group leakage across dev and unseen_holdout.
    dev_group_hashes = {
        hashlib.sha256(f"date_norm\x00{c.source_group}".encode("utf-8")).hexdigest()
        for c in dev_a
    }
    assert dev_group_hashes.isdisjoint(holdout_a.source_group_hashes())

    # Exact split hash formula check.
    expected_h = hashlib.sha256(b"date_norm\x00invoice-2025\x00dt-01").hexdigest()
    assert case_split_hash("date_norm", "invoice-2025", "dt-01") == expected_h


def test_split_rejects_single_group_and_duplicate_case_ids():
    single_grp = [
        ("c1", "a", "a", "only-group"),
        ("c2", "b", "b", "only-group"),
    ]
    with pytest.raises(ValueError, match="distinct source_groups"):
        split_unseen_cases("d1", single_grp)

    dup_ids = [
        ("c1", "a", "a", "g1"),
        ("c1", "b", "b", "g2"),
    ]
    with pytest.raises(ValueError, match="duplicate case_id"):
        split_unseen_cases("d1", dup_ids)


def test_sealed_holdout_tamper_detection_raises_permission_error():
    _, holdout = split_unseen_cases("date_norm", builtin_unseen_date_normalization_cases())
    assert holdout.verify_seal() == holdout.seal_sha256

    # Tamper with internal _cases tuple.
    tampered = SealedUnseenHoldout(
        "date_norm",
        [
            CompoundingCase("c1", "01/02/2025", "2025-01-02", "g1"),
            CompoundingCase("c2", "03/04/2025", "2025-03-04", "g2"),
        ],
    )
    object.__setattr__(
        tampered,
        "_cases",
        (CompoundingCase("c1", "01/02/2025", "HACKED", "g1"),),
    )
    with pytest.raises(PermissionError, match="sealed_holdout_tampered"):
        tampered.verify_seal()
    with pytest.raises(PermissionError, match="sealed_holdout_tampered"):
        tampered.evaluate_recipe(TransformRecipe())
    with pytest.raises(PermissionError, match="sealed_holdout_tampered"):
        evaluate_multi_arm_holdout(tampered)

    # Tamper with seal digest itself.
    _, holdout2 = split_unseen_cases("date_norm", builtin_unseen_date_normalization_cases())
    object.__setattr__(holdout2, "seal_sha256", "0" * 64)
    with pytest.raises(PermissionError, match="sealed_holdout_tampered"):
        evaluate_multi_arm_holdout(holdout2)

    # Tamper with domain.
    _, holdout3 = split_unseen_cases("date_norm", builtin_unseen_date_normalization_cases())
    object.__setattr__(holdout3, "domain", "evil_domain")
    with pytest.raises(PermissionError, match="sealed_holdout_tampered"):
        holdout3.evaluate_recipe(TransformRecipe())


# --------------------------------------------------------------------------- MS3 verdicts
def test_positive_unseen_reuse_gain_proposes_promotion_without_auto_promoting(store: CompoundingHarnessStore):
    cases = builtin_unseen_date_normalization_cases()
    res = store.run_compounding_cycle("date_normalization", cases)

    assert res["ok"] is True
    assert res["verdict"] == VERDICT_PROMOTE_PROPOSED
    assert res["promoted"] is False  # NEVER auto-promotes!
    assert res["model_calls"] == 0
    assert res["candidate_pass_rate"] == 1.0
    assert res["candidate_pass_rate"] > res["null_pass_rate"]
    assert res["candidate_pass_rate"] > res["incumbent_pass_rate"]
    assert res["unseen_reuse_gain"] > 0.0
    assert res["drm_origin_preserved"] is False
    assert len(res["holdout_seal_sha256"]) == 64
    assert len(res["receipt_sha256"]) == 64
    assert res["null_comparison"]["regressions"] == []
    assert res["incumbent_comparison"]["regressions"] == []

    st = store.status()
    assert st["ok"] is True
    assert st["summary"] == {
        "total_trials": 1,
        "promote_proposed": 1,
        "completed_no_gain": 0,
        "rejected_regression": 0,
        "promoted": 0,
        "model_calls": 0,
    }


def test_valid_no_gain_completes_ms3_honestly(store: CompoundingHarnessStore):
    cases = builtin_unseen_date_normalization_cases()
    strong_recipe = TransformRecipe(
        params={"strip": True, "collapse_ws": True, "date": "mdy"},
        recipe_id="date_iso_v1",
    )

    # Candidate ties already-strong incumbent -> valid COMPLETED_NO_GAIN (incumbent retained).
    res = store.run_compounding_cycle(
        "date_normalization",
        cases,
        incumbent_recipe=strong_recipe,
        candidate_recipe=strong_recipe,
    )
    assert res["verdict"] == VERDICT_COMPLETED_NO_GAIN
    assert res["promoted"] is False
    assert res["candidate_pass_rate"] == res["incumbent_pass_rate"] == 1.0
    assert res["unseen_reuse_gain"] == 0.0
    assert res["model_calls"] == 0
    assert "no_gain_over_incumbent" in res["reasons"]

    # Identity candidate vs identity incumbent -> also COMPLETED_NO_GAIN.
    res_idle = store.run_compounding_cycle(
        "date_normalization",
        cases,
        incumbent_recipe=TransformRecipe(recipe_id="inc-id"),
        candidate_recipe=TransformRecipe(recipe_id="cand-id"),
    )
    assert res_idle["verdict"] == VERDICT_COMPLETED_NO_GAIN
    assert res_idle["unseen_reuse_gain"] == 0.0

    # Positive gain over null/incumbent with zero regressions, but still below min_pass_rate=1.0 -> COMPLETED_NO_GAIN.
    partial = TransformRecipe(params={"strip": True}, recipe_id="strip_only")
    res_partial = store.run_compounding_cycle(
        "date_normalization",
        cases,
        incumbent_recipe=TransformRecipe(recipe_id="inc-id"),
        candidate_recipe=partial,
        min_pass_rate=0.99,
    )
    assert res_partial["verdict"] == VERDICT_COMPLETED_NO_GAIN
    assert "below_min_pass_rate" in res_partial["reasons"]


def test_regression_rejected_pass_cost_and_latency(store: CompoundingHarnessStore):
    cases = builtin_unseen_date_normalization_cases()
    strong_incumbent = TransformRecipe(
        params={"strip": True, "collapse_ws": True, "date": "mdy"},
        recipe_id="inc_strong",
    )

    # 1) Pass-rate / per-case regression vs null & incumbent (digits_only breaks ISO dates).
    broken_cand = TransformRecipe(params={"digits_only": True}, recipe_id="broken_digits")
    r_pass = store.run_compounding_cycle(
        "date_normalization",
        cases,
        incumbent_recipe=strong_incumbent,
        candidate_recipe=broken_cand,
    )
    assert r_pass["verdict"] == VERDICT_REJECTED_REGRESSION
    assert r_pass["promoted"] is False
    assert r_pass["candidate_pass_rate"] < r_pass["incumbent_pass_rate"]
    assert any("regressions_present" in r for r in r_pass["reasons"])

    # 2) Cost regression blocks promotion even when pass rate improves!
    costly_cand = TransformRecipe(
        params={"strip": True, "collapse_ws": True, "date": "mdy"},
        recipe_id="costly_cand",
        cost_usd=0.02,
    )
    r_cost = store.run_compounding_cycle(
        "date_normalization",
        cases,
        incumbent_recipe=TransformRecipe(recipe_id="inc-id"),
        candidate_recipe=costly_cand,
    )
    assert r_cost["verdict"] == VERDICT_REJECTED_REGRESSION
    assert "cost_regression_vs_null" in r_cost["reasons"]

    # 3) Latency regression blocks promotion even when pass rate improves!
    slow_cand = TransformRecipe(
        params={"strip": True, "collapse_ws": True, "date": "mdy"},
        recipe_id="slow_cand",
        latency_s=0.25,
    )
    r_lat = store.run_compounding_cycle(
        "date_normalization",
        cases,
        incumbent_recipe=TransformRecipe(recipe_id="inc-id"),
        candidate_recipe=slow_cand,
    )
    assert r_lat["verdict"] == VERDICT_REJECTED_REGRESSION
    assert "latency_regression_vs_null" in r_lat["reasons"]


# --------------------------------------------------------------------------- T53 DRM boundary
def test_t53_dream_to_duty_refused_and_drm_marker_preserved(store: CompoundingHarnessStore):
    cases = builtin_unseen_date_normalization_cases()
    user = _new_signer()

    res = store.run_compounding_cycle(
        "date_normalization",
        cases,
        origin_mode="dream",
        target_mode="duty",
    )
    assert res["verdict"] == VERDICT_REJECTED_REGRESSION
    assert res["drm_origin_preserved"] is True
    assert "DRM" in res["markers"]
    assert "t53_dream_cannot_bind_duty" in res["reasons"]
    assert res["promoted"] is False

    # Even with a validly signed user grant, promotion MUST be refused.
    grant = sign_compounding_grant(
        user, trial_id=res["trial_id"], receipt_sha256=res["receipt_sha256"]
    )
    with pytest.raises(PermissionError):
        store.promote_trial(res["trial_id"], grant, user_verifier=user.verifier)

    # DRM marker on a non-dream activity targeting duty is also blocked and DRM preserved.
    res_marked = store.run_compounding_cycle(
        "date_normalization",
        cases,
        origin_mode="practice",
        target_mode="duty",
        origin_markers=["drm"],
    )
    assert res_marked["verdict"] == VERDICT_REJECTED_REGRESSION
    assert res_marked["drm_origin_preserved"] is True
    assert "DRM" in res_marked["markers"]

    # Dream targeting non-duty ("practice") is allowed and preserves DRM marker.
    res_practice = store.run_compounding_cycle(
        "date_normalization",
        cases,
        origin_mode="dream",
        target_mode="practice",
    )
    assert res_practice["verdict"] == VERDICT_PROMOTE_PROPOSED
    assert res_practice["drm_origin_preserved"] is True
    assert "DRM" in res_practice["markers"]

    # Unverified experiment targeting duty fails T53.
    res_unver = store.run_compounding_cycle(
        "date_normalization",
        cases,
        origin_mode="experiment",
        target_mode="duty",
        verified=False,
    )
    assert res_unver["verdict"] == VERDICT_REJECTED_REGRESSION
    assert "t53_experiment_requires_verified" in res_unver["reasons"]


# --------------------------------------------------------------------------- D10 Ed25519 grants
def test_d10_ed25519_grant_promote_and_refusals(store: CompoundingHarnessStore):
    user = _new_signer()
    store_key = _new_signer()
    attacker = _new_signer()
    cases = builtin_unseen_date_normalization_cases()

    trial = store.run_compounding_cycle("date_normalization", cases)
    assert trial["verdict"] == VERDICT_PROMOTE_PROPOSED
    assert trial["promoted"] is False
    tid = trial["trial_id"]
    rsha = trial["receipt_sha256"]
    now = 1_800_000_000.0

    # 1) Same key for user_verifier and store_verifier refused.
    valid_grant = sign_compounding_grant(
        user, trial_id=tid, receipt_sha256=rsha, issued_at=now, ttl_s=300.0
    )
    with pytest.raises(ValueError, match="distinct key"):
        store.promote_trial(
            tid,
            valid_grant,
            user_verifier=user.verifier,
            store_verifier=user.verifier,
            now_ts=now + 10.0,
        )

    # 2) Forged / attacker-signed grant refused.
    forged = sign_compounding_grant(
        attacker, trial_id=tid, receipt_sha256=rsha, issued_at=now, ttl_s=300.0
    )
    with pytest.raises(CompoundingGrantError):
        store.promote_trial(
            tid, forged, user_verifier=user.verifier, store_verifier=store_key.verifier, now_ts=now + 10.0
        )

    # 3) Store-key-signed grant refused.
    store_signed = sign_compounding_grant(
        store_key, trial_id=tid, receipt_sha256=rsha, issued_at=now, ttl_s=300.0
    )
    with pytest.raises(CompoundingGrantError, match="store-key"):
        store.promote_trial(
            tid,
            store_signed,
            user_verifier=user.verifier,
            store_verifier=store_key.verifier,
            now_ts=now + 10.0,
        )

    # 4) Wrong domain signature refused (replaying DOMAIN_USER_GRANT / DOMAIN_STORE_WRITE / DOMAIN_EPISODE).
    for wrong_domain in (DOMAIN_USER_GRANT, DOMAIN_STORE_WRITE, DOMAIN_EPISODE):
        payload = {
            "op": "compounding_promote",
            "trial_id": tid,
            "receipt_sha256": rsha,
            "issued_at": now,
            "expires_at": now + 300.0,
        }
        wrong_dom_grant = {**payload, "sig_hex": user.sign(wrong_domain, payload)}
        with pytest.raises(CompoundingGrantError):
            store.promote_trial(tid, wrong_dom_grant, user_verifier=user.verifier, now_ts=now + 10.0)

    # 5) Expired grant refused.
    expired = sign_compounding_grant(
        user, trial_id=tid, receipt_sha256=rsha, issued_at=now - 600.0, expires_at=now - 1.0
    )
    with pytest.raises(CompoundingGrantError, match="expired"):
        store.promote_trial(tid, expired, user_verifier=user.verifier, now_ts=now)

    # 6) Mismatched receipt_sha256 or trial_id refused.
    bad_hash = sign_compounding_grant(
        user, trial_id=tid, receipt_sha256="f" * 64, issued_at=now, ttl_s=300.0
    )
    with pytest.raises(CompoundingGrantError, match="receipt_sha256"):
        store.promote_trial(tid, bad_hash, user_verifier=user.verifier, now_ts=now + 10.0)

    # 7) Uppercase non-canonical sig_hex refused.
    upper_grant = {**valid_grant, "sig_hex": valid_grant["sig_hex"].upper()}
    with pytest.raises(CompoundingGrantError, match="canonical"):
        store.promote_trial(tid, upper_grant, user_verifier=user.verifier, now_ts=now + 10.0)

    # 8) Valid user-signed grant succeeds!
    promoted = store.promote_trial(
        tid,
        valid_grant,
        user_verifier=user.verifier,
        store_verifier=store_key.verifier,
        now_ts=now + 10.0,
    )
    assert promoted["ok"] is True
    assert promoted["promoted"] is True
    assert promoted["trial_id"] == tid
    assert promoted["receipt_sha256"] == rsha

    # 9) Replaying the same grant (or a fresh grant on the already-promoted trial) is refused!
    with pytest.raises(CompoundingGrantError, match="replay"):
        store.promote_trial(
            tid, valid_grant, user_verifier=user.verifier, now_ts=now + 20.0
        )
    fresh_grant = sign_compounding_grant(
        user, trial_id=tid, receipt_sha256=rsha, issued_at=now + 20.0, ttl_s=300.0
    )
    with pytest.raises(CompoundingGrantError, match="already promoted"):
        store.promote_trial(
            tid, fresh_grant, user_verifier=user.verifier, now_ts=now + 25.0
        )

    # 10) Promoting a COMPLETED_NO_GAIN trial is refused even with a valid user signature!
    no_gain = store.run_compounding_cycle(
        "date_normalization",
        cases,
        incumbent_recipe=TransformRecipe(recipe_id="id1"),
        candidate_recipe=TransformRecipe(recipe_id="id2"),
    )
    assert no_gain["verdict"] == VERDICT_COMPLETED_NO_GAIN
    ng_grant = sign_compounding_grant(
        user, trial_id=no_gain["trial_id"], receipt_sha256=no_gain["receipt_sha256"], issued_at=now
    )
    with pytest.raises(CompoundingRefused, match="PROMOTE_PROPOSED"):
        store.promote_trial(no_gain["trial_id"], ng_grant, user_verifier=user.verifier, now_ts=now + 5.0)


def test_grant_edge_cases_and_unknown_trial(store: CompoundingHarnessStore):
    user = _new_signer()
    trial = store.run_compounding_cycle("date_normalization", builtin_unseen_date_normalization_cases())
    tid, rsha = trial["trial_id"], trial["receipt_sha256"]
    now = 1_800_000_000.0

    # Future issued_at beyond clock skew refused.
    future_g = sign_compounding_grant(
        user, trial_id=tid, receipt_sha256=rsha, issued_at=now + 120.0, ttl_s=300.0
    )
    with pytest.raises(CompoundingGrantError, match="future"):
        store.promote_trial(tid, future_g, user_verifier=user.verifier, now_ts=now)

    # Excessive TTL > MAX_GRANT_TTL_S refused.
    long_g = sign_compounding_grant(
        user, trial_id=tid, receipt_sha256=rsha, issued_at=now, ttl_s=100_000.0
    )
    with pytest.raises(CompoundingGrantError, match="TTL"):
        store.promote_trial(tid, long_g, user_verifier=user.verifier, now_ts=now + 5.0)

    # Non-dict, missing/extra fields, wrong op refused.
    with pytest.raises(CompoundingGrantError, match="JSON object"):
        store.promote_trial(tid, "not-a-dict", user_verifier=user.verifier, now_ts=now)
    valid_g = sign_compounding_grant(user, trial_id=tid, receipt_sha256=rsha, issued_at=now)
    with pytest.raises(CompoundingGrantError, match="unexpected fields"):
        store.promote_trial(tid, {**valid_g, "extra": 1}, user_verifier=user.verifier, now_ts=now + 1.0)
    missing_g = {k: v for k, v in valid_g.items() if k != "expires_at"}
    with pytest.raises(CompoundingGrantError, match="missing required"):
        store.promote_trial(tid, missing_g, user_verifier=user.verifier, now_ts=now + 1.0)

    # Unknown trial_id raises KeyError on promote_trial and replay_trial.
    with pytest.raises(KeyError):
        store.promote_trial("cmp-missing", valid_g, user_verifier=user.verifier, now_ts=now)
    with pytest.raises(KeyError):
        store.replay_trial("cmp-missing")
    assert store.get_trial("cmp-missing") is None


def test_recipe_validation_roundtrip_and_dev_learner():
    rec = TransformRecipe(
        params={"strip": True, "collapse_ws": True, "case": "lower", "underscore": True},
        lookup={"NYC": "New York"},
        recipe_id="slugify",
    )
    assert rec.apply("  NYC   Express  ") == "new_york_express"
    restored = TransformRecipe.from_json(rec.to_json())
    assert restored == rec and restored.sha256 == rec.sha256

    # Reject unknown params, bad types, negative/bool cost or latency.
    with pytest.raises(ValueError, match="unknown recipe parameter"):
        TransformRecipe(params={"eval_code": True})
    with pytest.raises(ValueError, match="cost_usd"):
        TransformRecipe(cost_usd=-0.01)
    with pytest.raises(ValueError, match="cost_usd"):
        TransformRecipe(cost_usd=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="latency_s"):
        TransformRecipe(latency_s=float("inf"))

    # Dev learner deterministically learns date normalization strictly from dev cases.
    dev, holdout = split_unseen_cases("date_norm", builtin_unseen_date_normalization_cases())
    learned = learn_recipe_from_dev(dev)
    assert learned.params["date"] == "mdy"
    runs = holdout.evaluate_recipe(learned)
    assert all(r["passed"] for r in runs)


# --------------------------------------------------------------------------- M3 actor & guest mode
def test_m3_actor_and_guest_mode_guards(tmp_path: Path):
    user = _new_signer()
    cases = builtin_unseen_date_normalization_cases()
    store = CompoundingHarnessStore(tmp_path / DEFAULT_DB_NAME)

    with pytest.raises(PermissionError, match="M3"):
        store.run_compounding_cycle("date_normalization", cases, actor="agent")
    with pytest.raises(PermissionError, match="guest_mode"):
        store.run_compounding_cycle("date_normalization", cases, guest_mode=True)

    trial = store.run_compounding_cycle("date_normalization", cases)
    grant = sign_compounding_grant(
        user, trial_id=trial["trial_id"], receipt_sha256=trial["receipt_sha256"]
    )
    with pytest.raises(PermissionError, match="M3"):
        store.promote_trial(trial["trial_id"], grant, user_verifier=user.verifier, actor="assistant")
    with pytest.raises(PermissionError, match="guest_mode"):
        store.promote_trial(trial["trial_id"], grant, user_verifier=user.verifier, guest_mode=True)

    guest_store = CompoundingHarnessStore(tmp_path / "guest.sqlite", guest_mode=True)
    with pytest.raises(PermissionError, match="guest_mode"):
        guest_store.run_compounding_cycle("date_normalization", cases)


# --------------------------------------------------------------------------- replay & SQLite WAL reload
def test_receipt_replay_integrity_and_tamper_detection(tmp_path: Path):
    db_path = tmp_path / DEFAULT_DB_NAME
    user = _new_signer()
    store = CompoundingHarnessStore(db_path)

    # Confirm WAL mode is active on SQLite.
    conn = sqlite3.connect(str(db_path))
    try:
        assert str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower() == "wal"
    finally:
        conn.close()

    t1 = store.run_compounding_cycle("date_normalization", builtin_unseen_date_normalization_cases())
    t2 = store.run_compounding_cycle(
        "date_normalization",
        builtin_unseen_date_normalization_cases(),
        incumbent_recipe=TransformRecipe(recipe_id="id"),
        candidate_recipe=TransformRecipe(recipe_id="id"),
    )

    rep1 = store.replay_trial(t1["trial_id"])
    assert rep1["replay_verified"] is True
    assert rep1["stored_receipt_sha256"] == rep1["recomputed_receipt_sha256"] == t1["receipt_sha256"]

    # Promote t1, then reload a brand-new store instance from disk and verify persistence.
    g1 = sign_compounding_grant(user, trial_id=t1["trial_id"], receipt_sha256=t1["receipt_sha256"])
    store.promote_trial(t1["trial_id"], g1, user_verifier=user.verifier)

    reloaded = CompoundingHarnessStore(db_path)
    st = reloaded.status()
    assert st["ok"] is True
    assert st["summary"] == {
        "total_trials": 2,
        "promote_proposed": 1,
        "completed_no_gain": 1,
        "rejected_regression": 0,
        "promoted": 1,
        "model_calls": 0,
    }
    assert reloaded.replay_trial(t1["trial_id"])["replay_verified"] is True
    assert reloaded.replay_trial(t2["trial_id"])["replay_verified"] is True

    # Replaying g1 after reload is still blocked.
    with pytest.raises(CompoundingGrantError):
        reloaded.promote_trial(t1["trial_id"], g1, user_verifier=user.verifier)

    # Tamper directly with SQLite row t2: flip verdict to PROMOTE_PROPOSED -> replay, get_trial,
    # and promote_trial all fail closed with CompoundingTamperError!
    c2 = sqlite3.connect(str(db_path))
    try:
        c2.execute(
            "UPDATE compounding_trials SET verdict='PROMOTE_PROPOSED' WHERE trial_id=?",
            (t2["trial_id"],),
        )
        c2.commit()
    finally:
        c2.close()

    with pytest.raises(CompoundingTamperError, match="integrity mismatch"):
        reloaded.replay_trial(t2["trial_id"])
    with pytest.raises(CompoundingTamperError, match="integrity mismatch"):
        reloaded.get_trial(t2["trial_id"])

    g2 = sign_compounding_grant(user, trial_id=t2["trial_id"], receipt_sha256=t2["receipt_sha256"])
    with pytest.raises(CompoundingTamperError, match="integrity mismatch"):
        reloaded.promote_trial(t2["trial_id"], g2, user_verifier=user.verifier)


def test_db_tamper_recomputed_sha256_blocked_by_receipt_mac(tmp_path: Path):
    """Important #4: DB writer flipping verdict + recomputing receipt_sha256 cannot forge receipt_mac."""
    db_path = tmp_path / DEFAULT_DB_NAME
    key_path = Path(f"{db_path}.receipt_key")
    user = _new_signer()
    store = CompoundingHarnessStore(db_path)

    assert key_path.exists()
    t = store.run_compounding_cycle(
        "date_normalization",
        builtin_unseen_date_normalization_cases(),
        incumbent_recipe=TransformRecipe(recipe_id="inc_id"),
        candidate_recipe=TransformRecipe(recipe_id="cand_id"),
    )
    assert t["verdict"] == VERDICT_COMPLETED_NO_GAIN
    assert len(t["receipt_mac"]) == 64

    # Attacker with SQLite write access flips COMPLETED_NO_GAIN -> PROMOTE_PROPOSED AND
    # recomputes receipt_sha256 over the forged row, but lacks the sibling .receipt_key secret.
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(
            "UPDATE compounding_trials SET verdict=? WHERE trial_id=?",
            (VERDICT_PROMOTE_PROPOSED, t["trial_id"]),
        )
        row = conn.execute(
            "SELECT * FROM compounding_trials WHERE trial_id=?",
            (t["trial_id"],),
        ).fetchone()
        forged_payload = CompoundingHarnessStore._row_to_receipt_payload(row)
        forged_sha = ch._compute_receipt_sha256(forged_payload)
        conn.execute(
            "UPDATE compounding_trials SET receipt_sha256=? WHERE trial_id=?",
            (forged_sha, t["trial_id"]),
        )
        conn.commit()
    finally:
        conn.close()

    reloaded = CompoundingHarnessStore(db_path)
    with pytest.raises(CompoundingTamperError, match="receipt_mac"):
        reloaded.replay_trial(t["trial_id"])
    with pytest.raises(CompoundingTamperError, match="receipt_mac"):
        reloaded.get_trial(t["trial_id"])
    with pytest.raises(CompoundingTamperError, match="receipt_mac"):
        reloaded.status()

    forged_grant = sign_compounding_grant(
        user, trial_id=t["trial_id"], receipt_sha256=forged_sha
    )
    with pytest.raises(CompoundingTamperError, match="receipt_mac"):
        reloaded.promote_trial(t["trial_id"], forged_grant, user_verifier=user.verifier)

    # Blank / missing receipt_mac is also refused fail-closed.
    conn2 = sqlite3.connect(str(db_path))
    try:
        conn2.execute(
            "UPDATE compounding_trials SET receipt_mac='' WHERE trial_id=?",
            (t["trial_id"],),
        )
        conn2.commit()
    finally:
        conn2.close()
    with pytest.raises(CompoundingTamperError, match="receipt_mac"):
        reloaded.replay_trial(t["trial_id"])

    # Deleting the sibling .receipt_key on a non-empty DB fails closed rather than minting a new key.
    key_path.unlink()
    keyless = CompoundingHarnessStore(db_path)
    assert not key_path.exists()
    with pytest.raises(CompoundingTamperError, match="receipt key is missing"):
        keyless.replay_trial(t["trial_id"])


def test_sealed_split_rejects_content_leakage_and_whitespace_case_ids():
    """Important #5a/b: case_id whitespace normalization and cross-split content fingerprint checks."""
    # "x" and "x " must be refused as invalid / duplicate.
    with pytest.raises(SealedSplitError, match="whitespace"):
        split_unseen_cases(
            "d1",
            [
                ("x", "01/02/2025", "2025-01-02", "g1"),
                ("x ", "03/04/2025", "2025-03-04", "g2"),
            ],
        )
    with pytest.raises(SealedSplitError, match="whitespace"):
        CompoundingCase(" x", "a", "b", "g1")
    with pytest.raises(SealedSplitError, match="whitespace"):
        CompoundingCase("x", "a", "b", "g1 ")
    with pytest.raises(SealedSplitError, match="non-empty"):
        CompoundingCase("   ", "a", "b", "g1")

    # Identical (input, expected) under two different group names across train vs unseen -> SealedSplitError!
    leaked_pair = [
        ("c1", "Feb 14, 2025", "2025-02-14", "group-alpha"),
        ("c2", "Feb 14, 2025", "2025-02-14", "group-beta"),
    ]
    with pytest.raises(SealedSplitError, match="content_leakage"):
        split_unseen_cases("date_norm", leaked_pair)

    # Whitespace / casing variant of the same (input, expected) across different groups -> SealedSplitError!
    leaked_variant = [
        ("c1", "  feb   14, 2025 ", "2025-02-14", "group-alpha"),
        ("c2", "Feb 14, 2025", "2025-02-14", "group-beta"),
        ("c3", "03/07/2025", "2025-03-07", "group-gamma"),
        ("c4", "05-09-2025", "2025-05-09", "group-delta"),
    ]
    with pytest.raises(SealedSplitError, match="content_leakage"):
        split_unseen_cases("date_norm", leaked_variant)


def test_unseen_memorization_and_synthetic_twin_generalization_guard(store: CompoundingHarnessStore):
    """Important #5c: lookup-table memorizers of built-in unseen cases cannot score 1.0 or earn PROMOTE_PROPOSED."""
    cases = builtin_unseen_date_normalization_cases()
    _, holdout = split_unseen_cases("date_normalization", cases)

    # Build a lookup-table memorizer covering every non-ISO built-in date prompt.
    memorizer = TransformRecipe(
        params={"strip": True, "collapse_ws": True},
        lookup={
            "01/22/2025": "2025-01-22",
            "03/07/2025": "2025-03-07",
            "05-09-2025": "2025-05-09",
            "06/30/2025": "2025-06-30",
            "2025/07/18": "2025-07-18",
            "Feb": "2025-02-14",
            "14,": "",
            "March": "2025-03-19",
            "19,": "",
            "Apr.": "2025-04-02",
            "2nd,": "",
            "May": "2025-05-27",
            "27,": "",
            "Jul": "2025-07-04",
            "4th,": "",
            "August": "2025-08-25",
            "25,": "",
            "2025": "",
        },
        recipe_id="memorizer_table",
    )

    # Even though it memorizes static unseen prompts, it MUST fail to score 1.0 or earn PROMOTE_PROPOSED.
    res = store.run_compounding_cycle(
        "date_normalization",
        cases,
        candidate_recipe=memorizer,
    )
    assert res["verdict"] == VERDICT_REJECTED_REGRESSION
    assert res["verdict"] != VERDICT_PROMOTE_PROPOSED
    assert res["candidate_pass_rate"] < 1.0
    assert any(
        r.startswith("memorization_") or r.startswith("unseen_generalization_")
        for r in res["reasons"]
    )

    # Case-ID lookup targeting is also rejected.
    case_id_cheater = TransformRecipe(
        params={"strip": True, "collapse_ws": True, "date": "mdy"},
        lookup={f"dt-{i:02d}": "2025-01-01" for i in range(1, 17)},
        recipe_id="case_id_cheater",
    )
    res_cid = evaluate_multi_arm_holdout(holdout, candidate_recipe=case_id_cheater)
    assert res_cid["verdict"] == VERDICT_REJECTED_REGRESSION
    assert "memorization_case_id_lookup" in res_cid["reasons"]

    # Non-date custom suite: exact unseen prompt lookup table is also rejected and cannot score 1.0.
    custom_cases = [
        ("k1", "alpha_raw", "ALPHA_RAW", "grp-a"),
        ("k2", "beta_raw", "BETA_RAW", "grp-b"),
        ("k3", "gamma_raw", "GAMMA_RAW", "grp-c"),
        ("k4", "delta_raw", "DELTA_RAW", "grp-d"),
    ]
    custom_memorizer = TransformRecipe(
        lookup={
            "alpha_raw": "ALPHA_RAW",
            "beta_raw": "BETA_RAW",
            "gamma_raw": "GAMMA_RAW",
            "delta_raw": "DELTA_RAW",
        },
        recipe_id="custom_mem",
    )
    res_custom = store.run_compounding_cycle("upper_norm", custom_cases, candidate_recipe=custom_memorizer)
    assert res_custom["verdict"] == VERDICT_REJECTED_REGRESSION
    assert res_custom["candidate_pass_rate"] < 1.0

    # Genuine generalizable recipe still passes static holdout AND synthetic twins with 1.0.
    genuine = TransformRecipe(
        params={"strip": True, "collapse_ws": True, "date": "mdy"},
        recipe_id="genuine_date_norm",
    )
    res_ok = store.run_compounding_cycle("date_normalization", cases, candidate_recipe=genuine)
    assert res_ok["verdict"] == VERDICT_PROMOTE_PROPOSED
    assert res_ok["candidate_pass_rate"] == 1.0


@pytest.mark.parametrize(
    "bad_recipe_id",
    [
        {"a": 1},
        ["r1"],
        123,
        True,
        None,
        "",
        "   ",
    ],
)
def test_strict_recipe_id_type_validation(store: CompoundingHarnessStore, bad_recipe_id):
    """Nit #2: recipe_id must be a non-empty str (no str() coercion of dicts/lists/ints/bools)."""
    with pytest.raises(ValueError, match="recipe_id"):
        TransformRecipe.coerce({"recipe_id": bad_recipe_id})
    with pytest.raises(ValueError, match="recipe_id"):
        TransformRecipe(recipe_id=bad_recipe_id)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="recipe_id"):
        store.run_compounding_cycle(
            "date_normalization",
            builtin_unseen_date_normalization_cases(),
            candidate_recipe={"recipe_id": bad_recipe_id},
        )


# --------------------------------------------------------------------------- symlink / junction / UNC refusal
@pytest.mark.parametrize(
    "bad_path",
    [
        r"\\server\share\v4_compounding.sqlite",
        "//server/share/v4_compounding.sqlite",
        "/mnt/c/v4_compounding.sqlite",
        r"\\wsl$\Debian\tmp\v4_compounding.sqlite",
    ],
)
def test_unc_and_container_paths_refused(bad_path: str):
    with pytest.raises(LedgerUnavailableError):
        CompoundingHarnessStore(bad_path)


def test_directory_target_and_symlink_or_junction_refused(tmp_path: Path):
    # Directory target refused.
    d = tmp_path / "is_a_dir"
    d.mkdir()
    with pytest.raises(ValueError, match="directory"):
        CompoundingHarnessStore(d)

    real_dir = tmp_path / "real_state"
    real_dir.mkdir()

    # Windows directory junction (works without admin privileges on Windows).
    if sys.platform == "win32":
        junc = tmp_path / "junc_state"
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(junc), str(real_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        try:
            with pytest.raises(PermissionError, match="symlink/junction"):
                CompoundingHarnessStore(junc / DEFAULT_DB_NAME)
        finally:
            subprocess.run(["cmd", "/c", "rmdir", str(junc)], capture_output=True, check=False)

    # POSIX / Developer-Mode symlink check (skip only if OS denies symlink creation).
    sym_dir = tmp_path / "sym_state"
    try:
        os.symlink(str(real_dir), str(sym_dir), target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
    else:
        try:
            with pytest.raises(PermissionError, match="symlink/junction"):
                CompoundingHarnessStore(sym_dir / DEFAULT_DB_NAME)
        finally:
            sym_dir.unlink()


# --------------------------------------------------------------------------- hygiene & zero heavy deps
def test_constants_and_zero_heavy_deps_import():
    assert (HANDSFREE_LEVEL, DATA_CLASS_MAX) == ("H0", "P0")
    assert DOMAIN_COMPOUNDING_PROMOTE == b"hive.v4.compounding-promote\x00"
    assert DOMAIN_COMPOUNDING_RECEIPT == b"hive.v4.compounding-receipt-v1\x00"
    assert DOMAIN_COMPOUNDING_RECEIPT != DOMAIN_COMPOUNDING_PROMOTE

    src = Path(ch.__file__).read_text(encoding="utf-8")
    low = src.lower()
    for bad in ("ag" + "pl", "aff" + "ero", "mel" + "low", "import numpy", "import scipy", "sklearn", "optuna"):
        assert bad not in low
    for unsafe in ("eval(", "exec(", "import pickle", "pickle.loads"):
        assert unsafe not in src

    # Subprocess import with numpy/scipy/sklearn/optuna completely blocked on sys.meta_path.
    code = (
        "import sys, tempfile\n"
        "from pathlib import Path\n"
        "class Blocker:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in ('numpy', 'scipy', 'sklearn', 'optuna'):\n"
        "            raise ImportError(name)\n"
        "sys.meta_path.insert(0, Blocker())\n"
        f"sys.path.insert(0, {str(_REPO_ROOT)!r})\n"
        "from scaffold.learning.compounding_harness import (\n"
        "    CompoundingHarnessStore, builtin_unseen_date_normalization_cases, VERDICT_PROMOTE_PROPOSED\n"
        ")\n"
        "with tempfile.TemporaryDirectory() as td:\n"
        "    st = CompoundingHarnessStore(Path(td) / 'v4_compounding.sqlite')\n"
        "    r = st.run_compounding_cycle('date_normalization', builtin_unseen_date_normalization_cases())\n"
        "    assert r['verdict'] == VERDICT_PROMOTE_PROPOSED and r['model_calls'] == 0\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr

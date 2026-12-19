"""Focus 10 Lane 2: verifier calibration (W04b) + trial comparator (W09a/T40/T53)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scaffold.learning import trial_comparator as tc  # noqa: E402
from scaffold.v4_governance import verifier_calibration as vc  # noqa: E402
from scaffold.v4_governance.verifier_calibration import VerifierCalibrationStore, clopper_pearson_upper  # noqa: E402


# ---- Clopper-Pearson -------------------------------------------------------------------
def test_floors_exact():
    assert clopper_pearson_upper(0, 58) > 0.05
    assert clopper_pearson_upper(0, 59) <= 0.05
    assert clopper_pearson_upper(0, 298) > 0.01
    assert clopper_pearson_upper(0, 299) <= 0.01
    assert (vc.STAGE_5PCT_FLOOR, vc.STAGE_1PCT_FLOOR) == (59, 299)


def test_edges_and_nonzero_errors():
    assert clopper_pearson_upper(0, 0) == 1.0
    assert clopper_pearson_upper(5, 5) == 1.0
    # known value: 1 error in 10 at 95% one-sided -> 0.3942
    assert abs(clopper_pearson_upper(1, 10) - 0.3942) < 1e-3
    # 2 of 20 one-sided 95% -> ~0.2826
    assert abs(clopper_pearson_upper(2, 20) - 0.2826) < 1e-3
    assert clopper_pearson_upper(1, 100) < clopper_pearson_upper(2, 100)
    assert clopper_pearson_upper(3, 50, confidence=0.99) > clopper_pearson_upper(3, 50)


@pytest.mark.parametrize("args,kw", [((-1, 5), {}), ((1, -5), {}), ((6, 5), {}), ((1.0, 5), {}),
                                     ((1, 5.0), {}), ((True, 5), {}), ((1, True), {}),
                                     ((1, 5), {"confidence": 0.0}), ((1, 5), {"confidence": 1.0}),
                                     ((1, 5), {"confidence": 1.5})])
def test_invalid_inputs(args, kw):
    with pytest.raises(ValueError):
        clopper_pearson_upper(*args, **kw)


# ---- store -----------------------------------------------------------------------------
@pytest.fixture
def store(tmp_path):
    s = VerifierCalibrationStore(tmp_path / "cal.db")
    s.register_verifier("v1", kind="model", model_family="Codex", exact=False)
    return s


def _rec(s, i, *, verdict=True, truth=True, builder="claude", vid="v1"):
    return s.record_adjudication(vid, case_id=f"c{i}", builder_family=builder,
                                 verifier_verdict=verdict, ground_truth=truth, ts_utc=1.0)


def test_independence_enforced(store):
    with pytest.raises(PermissionError, match="verifier_not_independent"):
        _rec(store, 1, builder="  CODEX ")
    with pytest.raises(PermissionError, match="verifier_not_independent"):
        _rec(store, 2, builder="   ")
    assert store.calibration_report("v1")["n_total"] == 0
    # exact verifiers skip the model-family gate
    store.register_verifier("tests", kind="pytest", model_family="none", exact=True)
    _rec(store, 3, builder="none", vid="tests")


def test_unregistered_and_duplicate(store):
    with pytest.raises(KeyError):
        _rec(store, 1, vid="nope")
    _rec(store, 1)
    with pytest.raises(ValueError, match="duplicate_case_adjudication"):
        _rec(store, 1, verdict=False)
    assert store.calibration_report("v1")["n_total"] == 1


def test_report_stages_and_false_accepts(store):
    for i in range(59):
        _rec(store, i)
    _rec(store, 100, verdict=False, truth=True)   # reject, not an accept
    _rec(store, 101, verdict=False, truth=False)
    r = store.calibration_report("v1")
    assert (r["n_total"], r["n_accepts"], r["n_false_accepts"]) == (61, 59, 0)
    assert r["stage_5pct_passed"] and not r["stage_1pct_passed"] and r["independent_family_ok"]
    _rec(store, 200, verdict=True, truth=False)
    r = store.calibration_report("v1")
    assert r["n_false_accepts"] == 1 and not r["stage_5pct_passed"]


def test_1pct_stage(store):
    for i in range(299):
        _rec(store, i)
    assert store.calibration_report("v1")["stage_1pct_passed"]


def test_receipt_deterministic_and_persistent(tmp_path):
    p = tmp_path / "x.db"
    s = VerifierCalibrationStore(p)
    s.register_verifier("v1", kind="model", model_family="grok", exact=False)
    for i in range(5):
        _rec(s, i, builder="claude")
    a = s.calibration_report("v1")
    s2 = VerifierCalibrationStore(p)  # reopen
    b = s2.calibration_report("v1")
    assert a == b and len(a["receipt_sha256"]) == 64
    assert s2.list_verifiers() == [{"verifier_id": "v1", "kind": "model", "model_family": "grok", "exact": False}]
    _rec(s2, 99, builder="claude")
    assert s2.calibration_report("v1")["receipt_sha256"] != a["receipt_sha256"]


def test_rejects_container_path():
    with pytest.raises(Exception):
        VerifierCalibrationStore("//server/share/x.db")


def test_reregister_same_family_invalidates_stage_and_non_bool_rejected(store):
    for i in range(59):
        _rec(store, i, builder="claude")
    assert store.calibration_report("v1")["stage_5pct_passed"] is True
    store.register_verifier("v1", kind="model", model_family="claude", exact=False)
    rep = store.calibration_report("v1")
    assert rep["independent_family_ok"] is False
    assert rep["stage_5pct_passed"] is False
    assert rep["stage_1pct_passed"] is False
    with pytest.raises(ValueError, match="bool"):
        store.record_adjudication("v1", case_id="nb1", builder_family="other",
                                  verifier_verdict=1, ground_truth=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="bool"):
        store.record_adjudication("v1", case_id="nb2", builder_family="other",
                                  verifier_verdict=True, ground_truth=0)  # type: ignore[arg-type]


# ---- null-arm comparator ---------------------------------------------------------------
def _runs(passed, cost=0.0):
    return [{"case_id": f"c{i}", "passed": p, "cost_usd": cost} for i, p in enumerate(passed)]


def test_null_arm_win_tie_regression():
    win = tc.compare_against_null_arm(_runs([True, True, False]), _runs([True, False, False]))
    assert win["promote_allowed"] and win["improvements"] == ["c1"] and win["regressions"] == []
    assert win["delta_pass_rate"] > 0
    tie = tc.compare_against_null_arm(_runs([True, False]), _runs([True, False]))
    assert tie["promote_allowed"] and tie["delta_pass_rate"] == 0
    reg = tc.compare_against_null_arm(_runs([True, False, True]), _runs([False, True, False]))
    assert not reg["promote_allowed"] and reg["regressions"] == ["c1"] and "regressions_present" in reg["reasons"]
    loose = tc.compare_against_null_arm(_runs([True, True, False]), _runs([False, True, True]),
                                        require_zero_regressions=False)
    assert loose["promote_allowed"] and loose["regressions"] == ["c2"]
    below = tc.compare_against_null_arm(_runs([False, False]), _runs([True, True]), require_zero_regressions=False)
    assert not below["promote_allowed"]


def test_null_arm_deltas_and_hash():
    c = [{"case_id": "a", "passed": True, "cost_usd": 0.3, "latency_s": 4.0}]
    n = [{"case_id": "a", "passed": True, "cost_usd": 0.1, "latency_s": 1.0}]
    r1, r2 = tc.compare_against_null_arm(c, n), tc.compare_against_null_arm(c, n)
    assert abs(r1["mean_cost_delta_usd"] - 0.2) < 1e-12 and r1["mean_latency_delta_s"] == 3.0
    assert r1["decision_sha256"] == r2["decision_sha256"]


def test_null_arm_rejections():
    with pytest.raises(ValueError):
        tc.compare_against_null_arm(_runs([True]), [{"case_id": "other", "passed": True}])
    with pytest.raises(ValueError):
        tc.compare_against_null_arm(_runs([True]) * 2, _runs([True]) * 2)
    with pytest.raises(ValueError):
        tc.compare_against_null_arm(_runs([True]), _runs([True]), min_cases=2)
    with pytest.raises(ValueError):
        tc.compare_against_null_arm([], [])


# ---- topologies ------------------------------------------------------------------------
def test_topology_ranking_and_drm():
    runs = {
        "b": [{"case_id": "1", "passed": True, "cost_usd": 1.0, "markers": ["ver"]}],
        "a": [{"case_id": "1", "passed": True, "cost_usd": 1.0, "markers": ["VER"]}],
        "cheap": [{"case_id": "1", "passed": True, "cost_usd": 0.1, "markers": ["VER"]}],
        "weak": [{"case_id": "1", "passed": False}],
        "unver": [{"case_id": "1", "passed": True, "cost_usd": 0.0}],
    }
    r = tc.compare_topologies(runs)
    assert [s["topology"] for s in r["summary"]] == ["cheap", "a", "b", "unver", "weak"]
    assert r["winner"] == "cheap" and r["drm_contained"] is True
    runs["leak"] = [{"case_id": "1", "passed": True, "markers": ["DRM", "VER"]}]
    assert tc.compare_topologies(runs)["drm_contained"] is False
    with pytest.raises(ValueError):
        tc.compare_topologies({})
    with pytest.raises(ValueError):
        tc.compare_topologies({"x": []})
    with pytest.raises(ValueError, match="duplicate case_id"):
        tc.compare_topologies({"dup": [{"case_id": "1", "passed": True}, {"case_id": "1", "passed": False}]})
    for bad in (float("nan"), float("inf"), float("-inf"), 10**400, True):
        with pytest.raises(ValueError):
            tc.compare_against_null_arm(
                [{"case_id": "1", "passed": True, "cost_usd": bad}],
                [{"case_id": "1", "passed": True, "cost_usd": 0.0}],
            )
        with pytest.raises(ValueError):
            tc.compare_against_null_arm(
                [{"case_id": "1", "passed": True, "latency_s": bad}],
                [{"case_id": "1", "passed": True, "latency_s": 0.0}],
            )


# ---- T53 -------------------------------------------------------------------------------
def test_t53():
    with pytest.raises(PermissionError, match="t53_dream_cannot_bind_duty"):
        tc.enforce_mode_activity("dream", output_markers=[])
    with pytest.raises(PermissionError, match="t53_dream_cannot_bind_duty"):
        tc.enforce_mode_activity("practice", output_markers=["drm"])
    with pytest.raises(PermissionError, match="t53_experiment_requires_verified"):
        tc.enforce_mode_activity("experiment", output_markers=[])
    assert tc.enforce_mode_activity("experiment", output_markers=["x"], verified=True)["allowed"]
    d = tc.enforce_mode_activity("dream", output_markers=["note"], target_binding="practice")
    assert d["markers"] == ["DRM", "NOTE"] and d["dream_preserved"]
    d = tc.enforce_mode_activity("practice", output_markers=["b", "a", "A"], target_binding="experiment")
    assert d["markers"] == ["A", "B"] and not d["dream_preserved"]
    with pytest.raises(ValueError):
        tc.enforce_mode_activity("nap", output_markers=[])
    with pytest.raises(ValueError):
        tc.enforce_mode_activity("duty", output_markers=[], target_binding="nap")
    with pytest.raises(ValueError, match="verified must be bool"):
        tc.enforce_mode_activity("experiment", output_markers=[], verified="false")  # type: ignore[arg-type]


# ---- hygiene ---------------------------------------------------------------------------
def test_constants_and_no_forbidden_text():
    for m in (vc, tc):
        assert (m.HANDSFREE_LEVEL, m.DATA_CLASS_MAX) == ("H0", "P0")
        src = Path(m.__file__).read_text(encoding="utf-8").lower()
        for bad in ("ag" + "pl", "aff" + "ero", "mel" + "low", "import numpy", "import scipy", "sklearn"):
            assert bad not in src


def test_degraded_import_without_numpy_sklearn():
    code = (
        "import sys\n"
        "class B:\n"
        "    def find_spec(self, n, p=None, t=None):\n"
        "        if n.split('.')[0] in ('numpy','scipy','sklearn'): raise ImportError(n)\n"
        "sys.meta_path.insert(0, B())\n"
        f"sys.path.insert(0, {str(_REPO_ROOT)!r})\n"
        "from scaffold.v4_governance import verifier_calibration as v\n"
        "from scaffold.learning import trial_comparator as t\n"
        "assert v.clopper_pearson_upper(0, 59) <= 0.05\n"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr

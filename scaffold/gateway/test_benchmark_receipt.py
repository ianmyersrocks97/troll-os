"""Tests for Focus 14 matched-model benchmark receipt schema (baseline vs BasinKV vs DFlash2)."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.gateway import benchmark_receipt as br  # noqa: E402


def _good_arm(arm: str = "baseline", **overrides):
    base = dict(
        arm=arm,
        model_id="Qwen/Qwen4-35B-A3B",
        quantization="UD-IQ4_XS",
        context_tokens=16384,
        engine="betelgeuse-v0.10.0",
        vram_floor_mib=2048,
        paid_usd=0.0,
        prefill_tok_s=1800.0,
        sustained_decode_tok_s=58.4,
        ttft_ms=420.5,
        peak_vram_mib=13200.0,
        peak_ram_mib=24100.0,
        prompt_tokens=16000,
        cached_read_tokens=0,
        generated_tokens=256,
        phase_energy_j={"cpu_j": 12.4, "gpu_j": 88.2, "dram_j": None, "soc_j": None},
    )
    if arm in ("dflash2_sequential", "dflash2_batched_optin"):
        base.setdefault("draft_acceptance_rate", 0.72)
    base.update(overrides)
    return br.build_arm_receipt(**base)


def test_matched_baseline_vs_basinkv_and_separate_prefill_decode():
    b = _good_arm("baseline", prefill_tok_s=1600.0, sustained_decode_tok_s=50.0, peak_vram_mib=14100.0)
    c = _good_arm("basinkv", prefill_tok_s=2000.0, sustained_decode_tok_s=62.5, peak_vram_mib=12600.0)
    assert b["status"] == "PASS" and c["status"] == "PASS"
    assert b["metrics"]["prefill_tok_s"] != b["metrics"]["sustained_decode_tok_s"]
    assert b["phase_energy_j"] == {"cpu_j": 12.4, "gpu_j": 88.2, "dram_j": None, "soc_j": None}
    assert b["paid_usd"] == 0.0

    cmp = br.compare_matched_arms(b, c)
    assert cmp["status"] == "PASS"
    assert cmp["decode_speedup_ratio"] == pytest.approx(1.25)
    assert cmp["prefill_speedup_ratio"] == pytest.approx(1.25)
    assert cmp["peak_vram_delta_mib"] == pytest.approx(-1500.0)
    assert cmp["non_bitwise_warning"] is False


def test_missing_or_malformed_metrics_produce_not_run_never_zero():
    for bad in (None, float("nan"), float("inf"), -1.0, 0.0, True, "fast"):
        rec = _good_arm("baseline", sustained_decode_tok_s=bad)
        assert rec["status"] == "NOT_RUN"
        assert "sustained_decode_tok_s" in rec["reason"]
        assert rec["metrics"]["sustained_decode_tok_s"] is None

    # Explicit not_run_reason zeroes out nothing and leaves every metric None
    nr = br.build_arm_receipt(
        arm="baseline",
        model_id="Qwen/Qwen4-35B-A3B",
        quantization="UD-IQ4_XS",
        context_tokens=4096,
        engine="betelgeuse-v0.10.0",
        not_run_reason="weights not admitted on disk",
    )
    assert nr["status"] == "NOT_RUN"
    assert all(nr["metrics"][k] is None for k in br.REQUIRED_METRIC_KEYS)

    # Comparing any NOT_RUN arm stays NOT_RUN with null ratios
    cmp = br.compare_matched_arms(nr, _good_arm("basinkv", context_tokens=4096))
    assert cmp["status"] == "NOT_RUN"
    assert cmp["decode_speedup_ratio"] is None


def test_dflash2_requires_draft_acceptance_and_marks_batched_non_bitwise():
    missing_acc = br.build_arm_receipt(
        arm="dflash2_sequential",
        model_id="Qwen/Qwen4-35B-A3B",
        quantization="UD-IQ4_XS",
        context_tokens=16384,
        engine="betelgeuse-v0.10.0",
        prefill_tok_s=1500.0,
        sustained_decode_tok_s=95.0,
        ttft_ms=300.0,
        peak_vram_mib=13500.0,
        peak_ram_mib=24000.0,
    )
    assert missing_acc["status"] == "NOT_RUN"
    assert "draft_acceptance_rate" in missing_acc["reason"]

    bad_acc = _good_arm("dflash2_sequential", draft_acceptance_rate=1.5)
    assert bad_acc["status"] == "NOT_RUN"

    batched = _good_arm("dflash2_batched_optin", draft_acceptance_rate=0.81, sustained_decode_tok_s=140.0)
    assert batched["status"] == "PASS"
    assert batched["non_bitwise_trajectory"] is True
    cmp = br.compare_matched_arms(_good_arm("baseline"), batched)
    assert cmp["non_bitwise_warning"] is True

    # Forged non_bitwise_trajectory=False on dflash2_batched_optin still warns True on BOTH PASS and NOT_RUN
    forged_batched = {**batched, "non_bitwise_trajectory": False}
    assert br.compare_matched_arms(_good_arm("baseline"), forged_batched)["non_bitwise_warning"] is True
    forged_batched_nr = {**forged_batched, "status": "NOT_RUN", "reason": "unmeasured"}
    assert br.compare_matched_arms(_good_arm("baseline"), forged_batched_nr)["non_bitwise_warning"] is True

    # Tiny non-zero ratios are preserved instead of rounded to 0.0
    tiny_cand = _good_arm("basinkv", sustained_decode_tok_s=1e-6)
    huge_base = _good_arm("baseline", sustained_decode_tok_s=100.0)
    tiny_cmp = br.compare_matched_arms(huge_base, tiny_cand)
    assert tiny_cmp["decode_speedup_ratio"] > 0.0

    # Extreme overflow ratios refused instead of emitting non-JSON inf
    tiny_base = _good_arm("baseline", sustained_decode_tok_s=1e-300)
    huge_cand = _good_arm("basinkv", sustained_decode_tok_s=1e300)
    with pytest.raises(ValueError, match="non-finite"):
        br.compare_matched_arms(tiny_base, huge_cand)


def test_refuses_mismatched_model_quant_context_paid_spend_and_weak_vram_floor():
    with pytest.raises(PermissionError, match="D16"):
        _good_arm("baseline", paid_usd=0.01)
    with pytest.raises(PermissionError, match="D16"):
        _good_arm("baseline", paid_usd=10**400)
    with pytest.raises(ValueError, match="2048"):
        _good_arm("baseline", vram_floor_mib=1280)
    with pytest.raises(ValueError, match="not_run_reason"):
        _good_arm("baseline", not_run_reason="   ")

    b = _good_arm("baseline", quantization="UD-IQ4_XS")
    # Self-comparison refused
    with pytest.raises(ValueError, match="identical arm"):
        br.compare_matched_arms(b, _good_arm("baseline", quantization="UD-IQ4_XS"))

    # Forged PASS with zero/invalid metrics, paid_usd > 0, or weak VRAM floor refused (I7)
    forged_zero = {**b, "metrics": {**b["metrics"], "sustained_decode_tok_s": 0.0}}
    with pytest.raises(ValueError, match="forged PASS"):
        br.compare_matched_arms(forged_zero, _good_arm("basinkv"))
    forged_paid = {**_good_arm("basinkv"), "paid_usd": 5.0}
    with pytest.raises(PermissionError, match="D16"):
        br.compare_matched_arms(b, forged_paid)
    forged_floor = {**_good_arm("basinkv"), "vram_floor_mib": 1280}
    with pytest.raises(ValueError, match="VRAM floor"):
        br.compare_matched_arms(b, forged_floor)

    c_quant = _good_arm("basinkv", quantization="IQ3_XXS")
    with pytest.raises(ValueError, match="quantization"):
        br.compare_matched_arms(b, c_quant)

    c_ctx = _good_arm("basinkv", context_tokens=32768)
    with pytest.raises(ValueError, match="context_tokens"):
        br.compare_matched_arms(b, c_ctx)

    c_mod = _good_arm("basinkv", model_id="Other/Model")
    with pytest.raises(ValueError, match="model_id"):
        br.compare_matched_arms(b, c_mod)

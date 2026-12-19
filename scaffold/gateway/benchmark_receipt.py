"""Focus 14 matched-model benchmark receipt schema (baseline vs BasinKV vs DFlash2).

Charter §12 & Governance Invariants:
- HANDSFREE_LEVEL = "H0", DATA_CLASS_MAX = "P0".
- Prefill tok/s and sustained decode tok/s are strictly separate fields and never conflated.
- Missing, null, NaN, Inf, or negative measurements produce ``status="NOT_RUN"`` with an
  explicit reason — never fabricated ``0`` or ``PASS``.
- Enforces D16 ($0 paid spend: ``paid_usd == 0.0``) and the repository hard VRAM floor
  (``vram_floor_mib >= 2048``; never weakened to 1280 MiB).
- Matched comparisons refuse mismatched ``model_id``, ``quantization``, or ``context_tokens``.
- Optional OpenJarvis-aligned per-rail energy breakdown (``cpu_j``, ``gpu_j``, ``dram_j``,
  ``soc_j``) stays ``None`` unless genuinely measured.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

SCHEMA_VERSION = "hive.benchmark_receipt.v1"
MIN_VRAM_FLOOR_MIB = 2048
VALID_ARMS = frozenset({"baseline", "basinkv", "dflash2_sequential", "dflash2_batched_optin"})
VALID_STATUSES = frozenset({"PASS", "FAIL", "BLOCKED", "NOT_RUN"})
REQUIRED_METRIC_KEYS = (
    "prefill_tok_s",
    "sustained_decode_tok_s",
    "ttft_ms",
    "peak_vram_mib",
    "peak_ram_mib",
)
ENERGY_RAIL_KEYS = ("cpu_j", "gpu_j", "dram_j", "soc_j")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _finite_nonneg(value: Any, *, strictly_positive: bool = False) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        fval = float(value)
    except (OverflowError, ValueError):
        return None
    if not math.isfinite(fval):
        return None
    if strictly_positive and fval <= 0.0:
        return None
    if not strictly_positive and fval < 0.0:
        return None
    return fval


def _nonneg_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _sanitize_energy_rails(raw: Any) -> dict[str, float | None]:
    out: dict[str, float | None] = {k: None for k in ENERGY_RAIL_KEYS}
    if not isinstance(raw, dict):
        return out
    for k in ENERGY_RAIL_KEYS:
        out[k] = _finite_nonneg(raw.get(k), strictly_positive=False)
    return out


def build_arm_receipt(
    *,
    arm: str,
    model_id: str,
    quantization: str,
    context_tokens: int,
    engine: str,
    vram_floor_mib: int = MIN_VRAM_FLOOR_MIB,
    paid_usd: float = 0.0,
    prefill_tok_s: float | None = None,
    sustained_decode_tok_s: float | None = None,
    ttft_ms: float | None = None,
    peak_vram_mib: float | None = None,
    peak_ram_mib: float | None = None,
    draft_acceptance_rate: float | None = None,
    prompt_tokens: int | None = None,
    cached_read_tokens: int | None = None,
    generated_tokens: int | None = None,
    phase_energy_j: dict[str, Any] | None = None,
    quality_note: str = "",
    not_run_reason: str | None = None,
    non_bitwise_trajectory: bool = False,
) -> dict[str, Any]:
    """Construct a validated single-arm benchmark receipt.

    Any missing or invalid core measurement forces ``status="NOT_RUN"`` instead of
    fabricating zero or PASS.
    """
    if arm not in VALID_ARMS:
        raise ValueError(f"unsupported arm {arm!r}; expected one of {sorted(VALID_ARMS)}")
    if not isinstance(model_id, str) or not model_id.strip():
        raise ValueError("model_id must be a non-empty string")
    if not isinstance(quantization, str) or not quantization.strip():
        raise ValueError("quantization must be a non-empty string")
    if isinstance(context_tokens, bool) or not isinstance(context_tokens, int) or context_tokens < 1:
        raise ValueError(f"context_tokens must be a positive int, got {context_tokens!r}")
    if not isinstance(engine, str) or not engine.strip():
        raise ValueError("engine must be a non-empty string")
    if isinstance(vram_floor_mib, bool) or not isinstance(vram_floor_mib, int) or vram_floor_mib < MIN_VRAM_FLOOR_MIB:
        raise ValueError(
            f"vram_floor_mib must be >= {MIN_VRAM_FLOOR_MIB} (C11 hard watermark), got {vram_floor_mib!r}"
        )

    paid = _finite_nonneg(paid_usd, strictly_positive=False)
    if paid is None or paid > 0.0:
        raise PermissionError(f"D16: paid_usd must be 0.0 for local benchmarks, got {paid_usd!r}")

    parsed = {
        "prefill_tok_s": _finite_nonneg(prefill_tok_s, strictly_positive=True),
        "sustained_decode_tok_s": _finite_nonneg(sustained_decode_tok_s, strictly_positive=True),
        "ttft_ms": _finite_nonneg(ttft_ms, strictly_positive=True),
        "peak_vram_mib": _finite_nonneg(peak_vram_mib, strictly_positive=True),
        "peak_ram_mib": _finite_nonneg(peak_ram_mib, strictly_positive=True),
    }

    missing = [k for k in REQUIRED_METRIC_KEYS if parsed[k] is None]

    parsed_draft_acc: float | None = None
    draft_invalid = False
    if draft_acceptance_rate is not None:
        v = _finite_nonneg(draft_acceptance_rate, strictly_positive=False)
        if v is None or v > 1.0:
            draft_invalid = True
        else:
            parsed_draft_acc = v

    if arm in ("dflash2_sequential", "dflash2_batched_optin") and parsed_draft_acc is None:
        missing.append("draft_acceptance_rate")

    if not_run_reason is not None:
        if not isinstance(not_run_reason, str) or not not_run_reason.strip():
            raise ValueError("not_run_reason must be a non-empty string when provided")
        status = "NOT_RUN"
        reason = not_run_reason.strip()
        metrics_out = {k: None for k in REQUIRED_METRIC_KEYS}
        parsed_draft_acc = None
    elif missing or draft_invalid:
        status = "NOT_RUN"
        parts = []
        if missing:
            parts.append("missing/invalid metrics: " + ", ".join(missing))
        if draft_invalid:
            parts.append("draft_acceptance_rate must be a finite float in [0.0, 1.0]")
        reason = "; ".join(parts)
        metrics_out = {k: parsed[k] for k in REQUIRED_METRIC_KEYS}
    else:
        status = "PASS"
        reason = ""
        metrics_out = {
            k: (round(parsed[k], 4) if parsed[k] >= 1e-4 else parsed[k])
            for k in REQUIRED_METRIC_KEYS
            if parsed[k] is not None
        }

    is_non_bitwise = bool(non_bitwise_trajectory) or (arm == "dflash2_batched_optin")

    return {
        "schema_version": SCHEMA_VERSION,
        "recorded_utc": _utc_now(),
        "status": status,
        "reason": reason,
        "arm": arm,
        "engine": engine.strip(),
        "model_id": model_id.strip(),
        "quantization": quantization.strip(),
        "context_tokens": context_tokens,
        "vram_floor_mib": vram_floor_mib,
        "non_bitwise_trajectory": is_non_bitwise,
        "metrics": {
            **metrics_out,
            "draft_acceptance_rate": round(parsed_draft_acc, 4) if parsed_draft_acc is not None else None,
        },
        "tokens": {
            "prompt_tokens": _nonneg_int(prompt_tokens),
            "cached_read_tokens": _nonneg_int(cached_read_tokens),
            "generated_tokens": _nonneg_int(generated_tokens),
        },
        "phase_energy_j": _sanitize_energy_rails(phase_energy_j),
        "paid_usd": 0.0,
        "quality_note": str(quality_note or ""),
    }


def _validate_arm_receipt_dict(rec: Any, label: str) -> dict[str, Any]:
    """Re-validate an arm receipt dict before comparison (refuses forged PASS/zero/paid/weak-floor inputs)."""
    if not isinstance(rec, dict) or rec.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"{label} must be a valid {SCHEMA_VERSION} arm receipt")
    arm = rec.get("arm")
    if arm not in VALID_ARMS:
        raise ValueError(f"{label} has unsupported arm: {arm!r}")
    for key in ("model_id", "quantization", "engine"):
        val = rec.get(key)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"{label} missing valid {key}")
    ctx = rec.get("context_tokens")
    if isinstance(ctx, bool) or not isinstance(ctx, int) or ctx < 1:
        raise ValueError(f"{label} has invalid context_tokens: {ctx!r}")
    floor = rec.get("vram_floor_mib")
    if isinstance(floor, bool) or not isinstance(floor, int) or floor < MIN_VRAM_FLOOR_MIB:
        raise ValueError(f"{label} violates minimum VRAM floor ({MIN_VRAM_FLOOR_MIB} MiB): {floor!r}")
    paid = _finite_nonneg(rec.get("paid_usd"), strictly_positive=False)
    if paid is None or paid > 0.0:
        raise PermissionError(f"D16: {label} paid_usd must be 0.0, got {rec.get('paid_usd')!r}")
    status = rec.get("status")
    if status not in VALID_STATUSES:
        raise ValueError(f"{label} has invalid status: {status!r}")
    metrics = rec.get("metrics")
    if not isinstance(metrics, dict):
        raise ValueError(f"{label} missing metrics dict")
    if status == "PASS":
        for k in REQUIRED_METRIC_KEYS:
            if _finite_nonneg(metrics.get(k), strictly_positive=True) is None:
                raise ValueError(f"{label} forged PASS with invalid metric {k}={metrics.get(k)!r}")
        if arm in ("dflash2_sequential", "dflash2_batched_optin"):
            acc = _finite_nonneg(metrics.get("draft_acceptance_rate"), strictly_positive=False)
            if acc is None or acc > 1.0:
                raise ValueError(f"{label} forged PASS with invalid draft_acceptance_rate")
    return rec


def compare_matched_arms(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
) -> dict[str, Any]:
    """Compare two benchmark arm receipts only when model_id, quantization, and context match."""
    baseline = _validate_arm_receipt_dict(baseline, "baseline")
    candidate = _validate_arm_receipt_dict(candidate, "candidate")

    if baseline["arm"] == candidate["arm"]:
        raise ValueError(f"cannot compare identical arm {baseline['arm']!r} against itself")
    if baseline["model_id"] != candidate["model_id"]:
        raise ValueError(
            f"mismatched model_id: baseline={baseline['model_id']!r} vs candidate={candidate['model_id']!r}"
        )
    if baseline["quantization"] != candidate["quantization"]:
        raise ValueError(
            f"mismatched quantization: baseline={baseline['quantization']!r} vs candidate={candidate['quantization']!r}"
        )
    if baseline["context_tokens"] != candidate["context_tokens"]:
        raise ValueError(
            f"mismatched context_tokens: baseline={baseline['context_tokens']} vs candidate={candidate['context_tokens']}"
        )

    # Derive non-bitwise warning authoritatively from arm identity on BOTH NOT_RUN and PASS branches.
    non_bitwise_warn = (candidate["arm"] == "dflash2_batched_optin") or bool(
        candidate.get("non_bitwise_trajectory")
    )

    if baseline.get("status") != "PASS" or candidate.get("status") != "PASS":
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "NOT_RUN",
            "reason": (
                f"unmeasured arm(s): baseline={baseline.get('status')} "
                f"({baseline.get('reason')}), candidate={candidate.get('status')} ({candidate.get('reason')})"
            ),
            "model_id": baseline["model_id"],
            "quantization": baseline["quantization"],
            "context_tokens": baseline["context_tokens"],
            "baseline_arm": baseline["arm"],
            "candidate_arm": candidate["arm"],
            "decode_speedup_ratio": None,
            "prefill_speedup_ratio": None,
            "ttft_delta_ms": None,
            "peak_vram_delta_mib": None,
            "non_bitwise_warning": non_bitwise_warn,
            "paid_usd": 0.0,
        }

    bm = baseline["metrics"]
    cm = candidate["metrics"]
    decode_ratio = cm["sustained_decode_tok_s"] / bm["sustained_decode_tok_s"]
    prefill_ratio = cm["prefill_tok_s"] / bm["prefill_tok_s"]
    ttft_delta = cm["ttft_ms"] - bm["ttft_ms"]
    vram_delta = cm["peak_vram_mib"] - bm["peak_vram_mib"]
    if not all(math.isfinite(v) for v in (decode_ratio, prefill_ratio, ttft_delta, vram_delta)):
        raise ValueError("non-finite comparison ratio/delta computed from extreme metrics")

    def _fmt(v: float) -> float:
        return round(v, 4) if (v == 0.0 or abs(v) >= 1e-4) else v

    return {
        "schema_version": SCHEMA_VERSION,
        "status": "PASS",
        "reason": "",
        "model_id": baseline["model_id"],
        "quantization": baseline["quantization"],
        "context_tokens": baseline["context_tokens"],
        "baseline_arm": baseline["arm"],
        "candidate_arm": candidate["arm"],
        "decode_speedup_ratio": _fmt(decode_ratio),
        "prefill_speedup_ratio": _fmt(prefill_ratio),
        "ttft_delta_ms": _fmt(ttft_delta),
        "peak_vram_delta_mib": _fmt(vram_delta),
        "non_bitwise_warning": non_bitwise_warn,
        "paid_usd": 0.0,
    }

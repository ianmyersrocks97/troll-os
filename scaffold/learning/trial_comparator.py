"""W09a/T40 null-arm comparator, topology ranking, T53 mode-activity binding. Pure stdlib."""
from __future__ import annotations

import hashlib
import json
import math

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"
VALID_ACTIVITIES = ("duty", "practice", "experiment", "dream", "stress", "training")


def _norm_runs(runs: list[dict], label: str) -> dict[str, dict]:
    if not isinstance(runs, list):
        raise ValueError(f"{label}: runs must be a list")
    out: dict[str, dict] = {}
    for r in runs:
        cid = r.get("case_id") if isinstance(r, dict) else None
        if not isinstance(cid, str) or not cid:
            raise ValueError(f"{label}: run needs a str case_id")
        if cid in out:
            raise ValueError(f"{label}: duplicate case_id {cid}")
        if not isinstance(r.get("passed"), bool):
            raise ValueError(f"{label}: passed must be bool for {cid}")
        parsed: dict[str, float] = {}
        for field in ("cost_usd", "latency_s"):
            raw = r.get(field, 0.0)
            if isinstance(raw, bool):
                raise ValueError(f"{label}: {field} must be finite number for {cid}")
            try:
                val = float(raw)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"{label}: {field} must be finite number for {cid}") from exc
            if not math.isfinite(val):
                raise ValueError(f"{label}: {field} must be finite for {cid}")
            parsed[field] = val
        out[cid] = {"passed": r["passed"], "cost_usd": parsed["cost_usd"],
                    "latency_s": parsed["latency_s"],
                    "markers": sorted({str(m).upper() for m in r.get("markers", [])})}
    return out


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def compare_against_null_arm(candidate_runs: list[dict], null_arm_runs: list[dict], *,
                             min_cases: int = 1, require_zero_regressions: bool = True) -> dict:
    cand, null = _norm_runs(candidate_runs, "candidate"), _norm_runs(null_arm_runs, "null_arm")
    if set(cand) != set(null):
        raise ValueError("case_id sets differ between candidate and null arm")
    if len(cand) < min_cases or not cand:
        raise ValueError(f"need at least {max(min_cases, 1)} cases, got {len(cand)}")
    ids = sorted(cand)
    n = len(ids)
    cpr = sum(cand[i]["passed"] for i in ids) / n
    npr = sum(null[i]["passed"] for i in ids) / n
    regressions = [i for i in ids if null[i]["passed"] and not cand[i]["passed"]]
    improvements = [i for i in ids if cand[i]["passed"] and not null[i]["passed"]]
    reasons = []
    if require_zero_regressions and regressions:
        reasons.append("regressions_present")
    if cpr < npr:
        reasons.append("candidate_pass_rate_below_null")
    res = {
        "n_cases": n, "candidate_pass_rate": cpr, "null_pass_rate": npr, "delta_pass_rate": cpr - npr,
        "regressions": regressions, "improvements": improvements,
        "mean_cost_delta_usd": _mean([cand[i]["cost_usd"] for i in ids]) - _mean([null[i]["cost_usd"] for i in ids]),
        "mean_latency_delta_s": _mean([cand[i]["latency_s"] for i in ids]) - _mean([null[i]["latency_s"] for i in ids]),
        "promote_allowed": not reasons, "reasons": reasons,
    }
    canon = json.dumps(res, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    res["decision_sha256"] = hashlib.sha256(canon.encode("utf-8")).hexdigest()
    return res


def compare_topologies(topology_runs: dict[str, list[dict]]) -> dict:
    if not topology_runs:
        raise ValueError("no topologies")
    stats, drm_contained = [], True
    for name, runs in topology_runs.items():
        if not runs:
            raise ValueError(f"topology {name} has no runs")
        norm = list(_norm_runs(runs, name).values())
        n = len(norm)
        ver = sum("VER" in r["markers"] for r in norm)
        if any("DRM" in r["markers"] and "VER" in r["markers"] for r in norm):
            drm_contained = False
        stats.append({"topology": name, "n_runs": n,
                      "pass_rate": sum(r["passed"] for r in norm) / n, "verified_rate": ver / n,
                      "mean_cost_usd": _mean([r["cost_usd"] for r in norm])})
    stats.sort(key=lambda s: (-s["pass_rate"], -s["verified_rate"], s["mean_cost_usd"], s["topology"]))
    for i, s in enumerate(stats, 1):
        s["rank"] = i
    return {"summary": stats, "winner": stats[0]["topology"], "drm_contained": drm_contained}


def enforce_mode_activity(activity: str, *, output_markers: list[str], verified: bool = False,
                          target_binding: str = "duty") -> dict:
    if activity not in VALID_ACTIVITIES:
        raise ValueError(f"invalid activity: {activity!r}")
    if target_binding not in VALID_ACTIVITIES:
        raise ValueError(f"invalid target_binding: {target_binding!r}")
    if not isinstance(verified, bool):
        raise ValueError("verified must be bool")
    markers = sorted({str(m).upper() for m in output_markers})
    if target_binding == "duty":
        if activity == "dream" or "DRM" in markers:
            raise PermissionError("t53_dream_cannot_bind_duty")
        if activity == "experiment" and verified is not True:
            raise PermissionError("t53_experiment_requires_verified")
    return {"allowed": True, "activity": activity, "target_binding": target_binding,
            "markers": markers if "DRM" in markers or activity != "dream" else sorted(set(markers) | {"DRM"}),
            "verified": verified, "dream_preserved": "DRM" in markers or activity == "dream"}

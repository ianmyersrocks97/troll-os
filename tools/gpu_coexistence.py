"""Measure whether the active local model leaves room for each media path. Never evict it."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scaffold.adapters_factory.f15_mediagen import Wan2GPConnector
from scaffold.adapters_factory.f16_3d_pipeline import TripoSRConnector
from scaffold.adapters_factory.media_3d import ComfyUIConnector
from scaffold.gateway import model_fit_trial as fit, vram_swap as swap
from scaffold.harmonia_channels.motion_session import fast_sam_3d_body_status
from scaffold.v4_governance.vram_broker import sample_device_vram
from tools.local_report import save_new


def residents():
    result = {}
    for server, name in fit._DEFAULT_ENDPOINTS.items():
        loaded = fit.resident_models(name)
        # Nothing from the server response goes into evidence except known seat names and counts.
        result[server] = None if loaded is None else {
            "count": len(loaded),
            "seats": sorted(fit._seat_hint(key) or "other" for key in loaded),
        }
    return result


def tools_available():
    comfy = ComfyUIConnector().probe_health()
    wan = Wan2GPConnector().inspect_installation()
    body = fast_sam_3d_body_status()
    tripo = TripoSRConnector().inspect_installation()
    # Use the existing connector/reservation defaults, never measured or inferred peak usage.
    return {
        "comfyui": {"need_mib": 8000, "reachable": comfy["reachable"],
                    "reason": "needs_approved_workflow" if comfy["reachable"] else "loopback_unavailable"},
        "wan2gp": {"need_mib": None, "host_available": bool(wan["present"] and wan["allowed_on_platform"]),
                   "reason": "external_job_plan_only" if wan["allowed_on_platform"] else "not_a_windows_host"},
        "fast_sam_3d_body": {"need_mib": None, "weights_cleared": body["weights_license_cleared"],
                             "reason": "weights_not_cleared" if not body["weights_license_cleared"] else "no_live_job"},
        "triposr": {"need_mib": 10000, "weights_present": tripo["weights_present"],
                    "reason": "requires_admitted_hash" if tripo["available"] else "offline_install_incomplete"},
    }


def probe():
    with swap.tenant_lock():
        before = residents()
        tools = tools_available()
        start = sample_device_vram()
        for row in tools.values():
            need = row["need_mib"]
            row.update(generation="NOT_RUN", headroom="NOT_RUN")
            if need is not None and start is not None:
                decision = swap.check_vram_watermark(need_mib=need, sample=start)
                row.update(headroom="PASS" if decision["granted"] else "BLOCKED",
                           gate=decision["reason"], reserve_mib=decision["watermark_mib"])
        end = sample_device_vram()
        after = residents()
    return {
        "schema": "hexgenie.gpu.headroom.v1", "checked": datetime.now(timezone.utc).isoformat(),
        "vram_before": start, "vram_after": end, "residents_before": before, "residents_after": after,
        "same_reported_seats": before == after if any(before.values()) else None,
        "tools": tools, "voice_policy": swap.voice_reserved_slice(),
        "swap": "NOT_RUN", "model_loads": 0, "paid_usd": 0,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="create a new JSON evidence file")
    args = parser.parse_args(argv)
    try:
        doc = probe()
        if args.out:
            save_new(doc, args.out)
    except (swap.GpuBusy, OSError, ValueError) as exc:
        print(f"GPU check blocked ({type(exc).__name__})", file=sys.stderr)
        return 2
    print(json.dumps(doc, indent=2, sort_keys=True))
    return 0 if doc["vram_before"] and doc["vram_after"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

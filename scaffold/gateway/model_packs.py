"""Hardware-matched local Model Pack manifests & honest admission selector (COMP-07 / A15).

Zero download, fetch, or network code: this module strictly reads local manifests
(model_packs.json, pins.yaml, hardware_profile.json) and canonical MODEL_SEATS to report
accurate pack recommendations and per-seat availability/blockers.

Explicitly detects the A15 admission discrepancy where hardware_profile.json marks
Ornith / Antidoom `admitted: false` while MODEL_SEATS lists Ornith under a cleared seat.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from scaffold.gateway.model_fit_trial import MODEL_SEATS

HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P2"

_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PACKS_PATH = _REPO_ROOT / "scaffold" / "config" / "model_packs.json"
DEFAULT_PINS_PATH = _REPO_ROOT / "pins.yaml"
DEFAULT_HW_PROFILE_PATH = _REPO_ROOT / "scaffold" / "config" / "hardware_profile.json"
ALLOWED_LICENSES = frozenset({"apache-2.0", "mit"})
_SHA256_RE = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")


def _path_basename(raw_path: str) -> str:
    parts = [p for p in re.split(r"[/\\]+", raw_path.strip()) if p]
    return parts[-1] if parts else ""


def _is_valid_sha256(value: Any) -> bool:
    return isinstance(value, str) and bool(_SHA256_RE.fullmatch(value.strip().lower()))


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _norm(value: str) -> str:
    return value.strip().lower().replace("_", "-")


_EXACT_PIN_ALIASES: dict[str, frozenset[str]] = {
    "incumbent": frozenset({"gpt-oss-20b", "openai/gpt-oss-20b", "gpt-oss-20b-mxfp4"}),
    "qwen4-35b-a3b-nvfp4-basalt": frozenset({"qwen4-35b-a3b", "qwen4-35b-a3b-nvfp4-basalt"}),
}


def _strip_model_ext(value: str) -> str:
    low = _norm(value)
    for ext in (".gguf", ".basalt", ".safetensors"):
        if low.endswith(ext):
            low = low[: -len(ext)]
    return low


def _match_pin(model_name: str, pins_models: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None]:
    low = _strip_model_ext(model_name)
    for key, entry in pins_models.items():
        if not isinstance(entry, dict):
            continue
        k_norm = _norm(key)
        candidates: set[str] = {k_norm}
        candidates.update(_EXACT_PIN_ALIASES.get(k_norm, ()))
        for field in ("model_id", "filename", "alias", "model"):
            val = entry.get(field)
            if isinstance(val, str) and val.strip():
                candidates.add(_strip_model_ext(val))
        p_val = entry.get("path")
        if isinstance(p_val, str) and p_val.strip():
            candidates.add(_strip_model_ext(_path_basename(p_val)))
        if low in candidates:
            return key, entry
    return None, None


def _match_hw_files(model_name: str, hw_files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    low = _strip_model_ext(model_name)
    hits = []
    for row in hw_files:
        if not isinstance(row, dict):
            continue
        stem = _strip_model_ext(_path_basename(str(row.get("path", ""))))
        if stem == low or any(stem == f"{low}{suf}" for suf in ("-q4-k-m", "-mxfp4", "-bf16")):
            hits.append(row)
    return hits


def evaluate_model_availability(
    model_name: str,
    seat_id: str,
    *,
    seats: dict[str, dict[str, Any]] = MODEL_SEATS,
    pins_models: dict[str, Any] | None = None,
    hw_files: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Check one model against MODEL_SEATS, pins.yaml, and hardware_profile.json."""
    seat = seats.get(seat_id, {})
    pins_models = pins_models or {}
    hw_files = hw_files or []

    seat_license_cleared = seat.get("license_gate_status") == "cleared"
    pin_key, pin = _match_pin(model_name, pins_models)
    hw_hits = _match_hw_files(model_name, hw_files)

    has_hash = bool(pin and _is_valid_sha256(pin.get("sha256") or pin.get("digest")))
    pin_license = str(pin.get("license", "")).strip().lower() if pin else ""
    pin_license_ok = pin_license in ALLOWED_LICENSES
    pin_admitted = bool(pin and pin.get("status") == "ADMITTED")

    hw_denied = any(h.get("admitted") is False for h in hw_hits)
    hw_admitted = any(h.get("admitted") is True for h in hw_hits)

    reasons: list[str] = []
    if hw_denied and seat_license_cleared:
        reasons.append("admission_discrepancy")
    elif hw_denied:
        reasons.append("not_admitted")
    if not seat_license_cleared:
        reasons.append("license_not_cleared")
    if pin is None or not has_hash:
        reasons.append("missing_hash_pin")
    elif not pin_license_ok:
        reasons.append("license_not_cleared")
    if pin is not None and not pin_admitted:
        reasons.append("not_admitted")

    available = not reasons and pin_admitted and has_hash and pin_license_ok and seat_license_cleared
    return {
        "model": model_name,
        "seat_id": seat_id,
        "available": available,
        "pin_key": pin_key,
        "has_hash_pin": has_hash,
        "pin_license": pin_license or None,
        "pin_status": pin.get("status") if pin else None,
        "hardware_profile_admitted": (False if hw_denied else (True if hw_admitted else None)),
        "seat_license_gate_status": seat.get("license_gate_status"),
        "reasons": reasons,
    }


def detect_admission_discrepancies(
    *,
    seats: dict[str, dict[str, Any]] = MODEL_SEATS,
    pins_models: dict[str, Any] | None = None,
    hw_files: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Surface mismatches such as Ornith/Antidoom admitted:false vs cleared MODEL_SEATS entries."""
    findings: list[dict[str, Any]] = []
    pins_models = pins_models or {}
    hw_files = hw_files or []
    for seat_id, seat in seats.items():
        if seat.get("license_gate_status") != "cleared":
            continue
        for model_name in seat.get("models", ()):
            status = evaluate_model_availability(
                model_name, seat_id, seats=seats, pins_models=pins_models, hw_files=hw_files
            )
            if "admission_discrepancy" in status["reasons"]:
                findings.append(status)
    return findings


def load_packs_manifest(path: Path = DEFAULT_PACKS_PATH) -> dict[str, Any]:
    return _load_json(path)


def select_pack(
    hardware: dict[str, Any],
    *,
    packs_path: Path = DEFAULT_PACKS_PATH,
    pins_path: Path = DEFAULT_PINS_PATH,
    hw_profile_path: Path = DEFAULT_HW_PROFILE_PATH,
    seats: dict[str, dict[str, Any]] = MODEL_SEATS,
) -> dict[str, Any]:
    """Recommend the best pack for the given live hardware dict and report honest seat availability.

    `hardware` keys: ram_gib, vram_gib, free_disk_gib (required to evaluate disk headroom live;
    static hardware_profile.json disk numbers are never used as live availability).
    """
    manifest = load_packs_manifest(packs_path)
    pins_doc = _load_json(pins_path) if pins_path.exists() else {}
    hw_doc = _load_json(hw_profile_path) if hw_profile_path.exists() else {}
    pins_models = pins_doc.get("models") if isinstance(pins_doc.get("models"), dict) else {}
    hw_files = (hw_doc.get("existing_models") or {}).get("files") or []

    ram_gib = float(hardware.get("ram_gib") or 0.0)
    vram_gib = float(hardware.get("vram_gib") or 0.0)
    free_disk_gib = hardware.get("free_disk_gib")
    disk_live_known = isinstance(free_disk_gib, (int, float)) and not isinstance(free_disk_gib, bool)

    evaluated_packs: dict[str, dict[str, Any]] = {}
    for pack_id, pack in manifest.get("packs", {}).items():
        seat_statuses = []
        for sid in pack.get("seats", []):
            seat = seats.get(sid)
            if seat is None:
                seat_statuses.append({
                    "seat_id": sid,
                    "model": None,
                    "available": False,
                    "reasons": ["unknown_seat"],
                })
                continue
            for m in seat.get("models", ()):
                seat_statuses.append(
                    evaluate_model_availability(m, sid, seats=seats, pins_models=pins_models, hw_files=hw_files)
                )

        fits_ram = ram_gib >= float(pack.get("min_ram_gib", 0))
        fits_vram = vram_gib >= float(pack.get("min_vram_gib", 0))
        fits_disk = (float(free_disk_gib) >= float(pack.get("min_disk_gib", 0))) if disk_live_known else None
        evaluated_packs[pack_id] = {
            "pack_id": pack_id,
            "label": pack.get("label"),
            "requires_byok_grant": bool(pack.get("requires_byok_grant", False)),
            "fits_ram": fits_ram,
            "fits_vram": fits_vram,
            "fits_disk": fits_disk,
            "eligible": fits_ram and fits_vram and (fits_disk is not False),
            "available_models": [s["model"] for s in seat_statuses if s["available"]],
            "unavailable_models": [s for s in seat_statuses if not s["available"]],
            "seats": seat_statuses,
        }

    # Prefer local packs over BYOK-required packs; pick creator over light when hardware fits.
    order = ("creator_16gb_rtx", "light_8gb_cpu", "cloud_byok_hybrid")
    recommended = next(
        (pid for pid in order if pid in evaluated_packs and evaluated_packs[pid]["eligible"]),
        None,
    )
    return {
        "recommended_pack": recommended,
        "disk_live_probed": disk_live_known,
        "disk_policy_note": manifest.get("disk_policy_note"),
        "admission_discrepancies": detect_admission_discrepancies(
            seats=seats, pins_models=pins_models, hw_files=hw_files
        ),
        "packs": evaluated_packs,
    }

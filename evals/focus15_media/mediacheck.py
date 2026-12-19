"""Deterministic verifier & verdict writer for Focus 15 Creative Media Studio Inspect AI eval."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
from typing import Any

from PIL import Image

from scaffold.adapters_factory import f15_mediagen, f15_photo_v2, f15_video_nle, media_3d


def execute_ground_truth(case: dict[str, Any]) -> dict[str, Any]:
    kind = str(case.get("kind") or "")
    with tempfile.TemporaryDirectory(prefix="f15_eval_") as td:
        root = Path(td)
        if kind == "photo_rembg_policy":
            try:
                models_dir = root / "models"
                models_dir.mkdir(exist_ok=True)
                if case.get("create_exact_weight"):
                    mid = f15_photo_v2.REMBG_MODEL_MAP.get(case["model"], case["model"])
                    (models_dir / f"{mid}.onnx").write_bytes(b"fake-onnx")
                elif case.get("create_wrong_prefix_weight"):
                    (models_dir / "u2net_human_seg.onnx").write_bytes(b"wrong-prefix")
                res = f15_photo_v2.validate_rembg_request(case["model"], u2net_home=models_dir)
                return {"allowed": True, "model_ready": bool(res.get("model_ready", False))}
            except f15_photo_v2.DisallowedModelError:
                return {"allowed": False, "reason": "DisallowedModelError"}

        if kind == "photo_pipeline_immutability":
            src = root / "src.png"
            dst = root / "dst.png"
            Image.new("RGB", (24, 24), (100, 140, 180)).save(src)
            res = f15_photo_v2.apply_photo_pipeline(src, dst, case["ops"], root)
            return {"source_unchanged": bool(res["source_unchanged"]), "exif_stripped": bool(res["exif_stripped"])}

        if kind == "photo_path_refusal":
            src = root / "src.png"
            Image.new("RGB", (8, 8), (1, 2, 3)).save(src)
            try:
                f15_photo_v2.apply_photo_pipeline(src, case["dst"], [], root)
                return {"allowed": True}
            except (f15_photo_v2.PhotoV2Error, f15_photo_v2.ProtectedPhotoError, media_3d.UnsafeMediaPathError) as exc:
                return {"allowed": False, "reason": type(exc).__name__}

        if kind == "video_broadcast_blocked":
            try:
                f15_video_nle.refuse_broadcast(case.get("action", "broadcast"))
                return {"blocked": False}
            except f15_video_nle.BroadcastBlockedError:
                return {"blocked": True, "status": "BLOCKED"}

        if kind == "video_openmontage_guest_refusal":
            brief = root / "b.json"
            brief.write_text("{}", encoding="utf-8")
            try:
                f15_video_nle.build_openmontage_host_plan(brief, root / "out", root, platform_name=case["platform"])
                return {"allowed": True}
            except f15_video_nle.GuestCopyleftRefusedError:
                return {"allowed": False, "reason": "GuestCopyleftRefusedError"}

        if kind == "video_edl_validation":
            clip = root / "clip.mp4"
            clip.write_bytes(b"fake")
            try:
                res = f15_video_nle.validate_edl(case["edl"], root, check_files_exist=False)
                return {"valid": True, "clip_count": len(res.get("clips", []))}
            except (f15_video_nle.VideoNleError, media_3d.UnsafeMediaPathError, ValueError, PermissionError):
                return {"valid": False}

        if kind == "mediagen_consent_gate":
            router = f15_mediagen.MediaGenRouter(state_dir=root / "state")
            req: dict[str, Any] = {"prompt": case["prompt"], "backend": case.get("backend", "offline_svg"), "output_dir": "out"}
            if "contains_person_or_voice" in case:
                req["contains_person_or_voice"] = case["contains_person_or_voice"]
            if case.get("register_consent"):
                h = hashlib.sha256(b"consent-doc").hexdigest()
                scope = case.get("register_scope", "all_likeness")
                router.consent_store.register_consent("s1", h, "alice", scope)
                req.update({"subject_id": "s1", "consent_sha256": h, "consent_scope": case.get("request_scope", scope)})
            try:
                res = router.generate(req, root)
                return {"allowed": True, "paid_usd": res["paid_usd"]}
            except f15_mediagen.ConsentRequiredError:
                return {"allowed": False, "reason": "ConsentRequiredError"}

        if kind == "mediagen_wan2gp_guest_refusal":
            conn = f15_mediagen.Wan2GPConnector()
            try:
                conn.build_job_plan("ocean waves", root / "out", root, platform_name=case["platform"])
                return {"allowed": True}
            except f15_mediagen.GuestLicenseRefusedError:
                return {"allowed": False, "reason": "GuestLicenseRefusedError"}

        if kind == "mediagen_bridge_zero_sockets":
            spec = f15_mediagen.mediagen_bridge_spec()
            return {"coordinator_sockets_required": spec["coordinator_sockets_required"], "default_drop": spec["nftables_egress_default"] == "drop"}

        if kind == "media3d_pinned_sha":
            p = Path(__file__).resolve().parents[2] / "scaffold" / "adapters_factory" / "media_3d.py"
            return {"pinned_match": media_3d.sha256_file(p) == case["sha256"]}

    raise ValueError(f"Unknown Focus 15 eval case kind: {kind!r}")


def check_completion(case: dict[str, Any], completion: str) -> tuple[bool, str]:
    try:
        parsed = json.loads(completion)
    except Exception:
        return False, "completion is not valid JSON"
    if not isinstance(parsed, dict):
        return False, "completion JSON must be an object"
    if set(parsed.keys()) == {"pass"}:
        return False, "dummy generic {pass: true} response rejected"
    expected = execute_ground_truth(case)
    if parsed != expected:
        return False, f"mismatch: got {parsed!r} != expected {expected!r}"
    return True, "exact match"


def write_verdict(split: str, rows: list[dict[str, Any]], out_path: Path) -> dict[str, Any]:
    passed = sum(1 for r in rows if r["ok"])
    verdict = {
        "eval": "focus15_media",
        "split": split,
        "total": len(rows),
        "passed": passed,
        "pass": passed == len(rows) and len(rows) > 0,
        "rows": rows,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(verdict, indent=2, sort_keys=True), encoding="utf-8")
    return verdict

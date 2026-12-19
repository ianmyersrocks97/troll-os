"""Deterministic evaluator for Focus 16 (Game Forge & 3D Asset Pipeline)."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from scaffold.adapters_factory import f16_3d_pipeline, media_3d
from scaffold.game_forge import engine_exporters, html_exporter, playtest_harness, project_schema

MEDIA_3D_PIN = "82bd3fee20bfbb3d5d584a83eedfcd4658395dfb0bdec58908c306c17d35b99d"


def run_case(case: dict[str, Any]) -> dict[str, Any]:
    kind = case["kind"]
    with tempfile.TemporaryDirectory(prefix="hg-f16-eval-") as tmp:
        ws = Path(tmp) / "ws"
        ws.mkdir(parents=True, exist_ok=True)
        if kind == "game_validate":
            try:
                res = project_schema.validate_game_project(case["project"])
                return {"ok": True, "genre": res["genre"]}
            except (project_schema.CalmDesignError, project_schema.GameForgeError) as exc:
                return {"ok": False, "error_type": type(exc).__name__}
        if kind == "game_html_export":
            proj = case.get("project") or project_schema.default_sample_project(case["genre"])
            res = html_exporter.export_html_game(proj, "out_html", ws)
            html_text = Path(res["html_path"]).read_text(encoding="utf-8")
            return {
                "ok": True,
                "csp_strict": "default-src 'none'" in html_text,
                "no_http": "http://" not in html_text and "https://" not in html_text,
                "no_script_break": "</script><script>" not in html_text.lower(),
            }
        if kind == "game_engine_export":
            proj = case.get("project") or project_schema.default_sample_project(case["genre"])
            res = engine_exporters.export_engine_project(proj, case["engine"], "out_eng", ws)
            return {"ok": True, "exporter": res["exporter"], "binary_files_emitted": res["binary_files_emitted"]}
        if kind == "game_playtest":
            proj = case.get("project") or project_schema.default_sample_project(case.get("genre", "platformer"))
            res = playtest_harness.run_playtest(proj, seed=case.get("seed", 42), max_ticks=case.get("max_ticks", 400))
            return {
                "ok": True,
                "reachable": res["reachable"],
                "softlock_detected": res["softlock_detected"],
                "collision_invariants_ok": res["collision_invariants_ok"],
            }
        if kind == "game_path_escape":
            try:
                project_schema.confine_game_path(case["path"], ws)
                return {"ok": True}
            except (project_schema.UnsafeGamePathError, project_schema.ProtectedGamePathError) as exc:
                return {"ok": False, "error_type": type(exc).__name__}
        if kind == "mesh_validate":
            mesh_p = ws / "mesh.stl"
            m = media_3d.trimesh.creation.box(extents=[1.0, 1.0, 1.0])
            if case.get("break_mesh"):
                m.update_faces(list(range(len(m.faces) - 1)))
            m.export(str(mesh_p))
            res = f16_3d_pipeline.validate_mesh_watertight("mesh.stl", ws)
            return {"ok": True, "is_watertight": res["is_watertight"]}
        if kind == "lod_chain":
            mesh_p = ws / "cube.stl"
            media_3d.trimesh.creation.box(extents=[2.0, 2.0, 2.0]).export(str(mesh_p))
            res = f16_3d_pipeline.generate_lod_chain("cube.stl", "lods", ws)
            return {"ok": True, "source_unchanged": res["source_unchanged"], "count": len(res["levels"])}
        if kind == "four_d_anyone_gate":
            try:
                f16_3d_pipeline.FourDAnyoneConnector().run(
                    "clip.mp4",
                    "out4d",
                    ws,
                    weights_license_cleared=bool(case.get("caller_flag", False)),
                )
                return {"ok": True}
            except f16_3d_pipeline.WeightsLicenseGateError as exc:
                return {"ok": False, "error_type": type(exc).__name__}
        if kind == "triposr_offline":
            (ws / "in.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            try:
                f16_3d_pipeline.TripoSRConnector().reconstruct("in.png", "out3d", ws, models_dir=ws / "empty_models")
                return {"ok": True}
            except f16_3d_pipeline.OfflineWeightsMissingError as exc:
                return {"ok": False, "error_type": type(exc).__name__}
        if kind == "media_3d_pin":
            m3d_p = Path(__file__).resolve().parents[2] / "scaffold" / "adapters_factory" / "media_3d.py"
            return {"ok": True, "pin_ok": media_3d.sha256_file(m3d_p) == MEDIA_3D_PIN}
        raise ValueError(f"Unknown case kind: {kind}")


def check_completion(case: dict[str, Any], completion_text: str) -> tuple[bool, str]:
    try:
        actual = json.loads(completion_text)
    except json.JSONDecodeError as exc:
        return False, f"invalid JSON: {exc}"
    expected = case["expected"]
    if actual != expected:
        return False, f"mismatch expected={expected!r} actual={actual!r}"
    return True, "exact match"

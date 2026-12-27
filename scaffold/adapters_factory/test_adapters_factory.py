"""Comprehensive live verification suite for scaffold.adapters_factory (Charter §12).

Exercises live Blender 4.5 (2 unseen scenes), live FFmpeg 9.0 (2 unseen videos),
live trimesh+manifold3d CSG, live Pillow/SVG & external connectors, live AST
trace_and_scrub, live transactional patch+rollback, live 19 Anthropic SKILL.md
packs, live story_and_handoff + HAUNT + MoE profiler, live utility_suite, and
live verify_catalog_bindings() >= 160 callables with 0 skips and 0 failures.
"""
from __future__ import annotations

import ast
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import subprocess
import sys
import threading
import zipfile

from PIL import Image
import pytest
import trimesh

from scaffold import adapters_factory
from scaffold.adapters_factory import (
    catalog_registry,
    code_and_skills,
    media_3d,
    story_and_handoff,
    utility_suite,
)
from scaffold.gateway import vram_swap
from scaffold.harmonia.registry import validate_registry_entry
from scaffold.harmonia.schema import init_db


# ---------------------------------------------------------------------------
# 1. Charter §12 Metadata & Parallel-Safety Verification
# ---------------------------------------------------------------------------

def test_charter_section_12_and_registry_metadata():
    modules = [
        adapters_factory,
        media_3d,
        code_and_skills,
        story_and_handoff,
        utility_suite,
        catalog_registry,
    ]
    for mod in modules:
        assert getattr(mod, "CHARTER_SECTION", None) == "§12"
        assert getattr(mod, "HANDSFREE_LEVEL", None) in {"H0", "H1", "H2", "H3"}
        assert getattr(mod, "DATA_CLASS_MAX", None) in {"P0", "P1", "P2"}

    for entry in adapters_factory.REGISTRY_ENTRIES:
        validated = validate_registry_entry(entry)
        assert validated["emits_provenance"] is True

    # Parallel-safety: none of the parallel lane modules may be imported by adapters_factory
    forbidden_prefixes = ("scaffold.sandbox", "scaffold.learning", "scaffold.harmonia_channels")
    pkg_dir = Path(__file__).resolve().parent
    for py_file in pkg_dir.glob("*.py"):
        if py_file.name.startswith("test_"):
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_prefixes), (
                        f"{py_file.name} imports forbidden parallel lane {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden_prefixes), (
                    f"{py_file.name} imports from forbidden parallel lane {node.module}"
                )

    repo_root = pkg_dir.parents[1]
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import scaffold.adapters_factory; "
            "bad = [m for m in ('scaffold.sandbox','scaffold.learning','scaffold.harmonia_channels') if m in sys.modules]; "
            "assert not bad, bad",
        ],
        cwd=str(repo_root),
        check=True,
        shell=False,
    )


# ---------------------------------------------------------------------------
# 2. Live Blender 4.5.10 LTS (2 Unseen Parametric Scenes)
# ---------------------------------------------------------------------------

def test_live_blender_two_unseen_scenes_and_confinement(tmp_path: Path):
    scene_1 = {
        "scene_name": "unseen_pedestal_alpha",
        "objects": [
            {"type": "plane", "name": "Floor", "size": 8.0, "location": [0, 0, 0]},
            {"type": "cube", "name": "Plinth", "size": 1.6, "location": [0, 0, 0.8], "color": [0.2, 0.5, 0.8, 1.0]},
            {"type": "cylinder", "name": "Pillar", "radius": 0.45, "depth": 1.4, "location": [0, 0, 2.3], "color": [0.85, 0.4, 0.2, 1.0]},
        ],
        "camera": {"location": [5.5, -5.5, 4.0], "target": [0, 0, 1.2]},
    }
    blend_1 = tmp_path / "scenes" / "alpha_pedestal.blend"
    png_1 = tmp_path / "renders" / "alpha_pedestal.png"
    res_1 = media_3d.blender_generate_scene(
        scene_1,
        blend_1,
        tmp_path,
        render_png=png_1,
        resolution=(160, 120),
        samples=4,
    )
    assert "4.5" in res_1["blender_version"]
    assert res_1["online_access"] is False
    assert set(media_3d.BLENDER_REQUIRED_FLAGS).issubset(set(res_1["flags"]))
    assert res_1["mesh_count"] == 3
    assert res_1["total_vertices"] > 20
    assert blend_1.is_file() and png_1.is_file()
    assert res_1["render_png_size"] == [160, 120]

    inspect_1 = media_3d.blender_inspect_blend(blend_1, tmp_path)
    assert inspect_1["source_immutable"] is True
    assert inspect_1["source_sha256"] == res_1["output_blend_sha256"]
    assert inspect_1["mesh_count"] == 3

    scene_2 = {
        "scene_name": "unseen_orbital_beta",
        "objects": [
            {"type": "uv_sphere", "name": "CoreOrb", "radius": 0.9, "location": [0, 0, 1.0], "color": [0.9, 0.75, 0.2, 1.0]},
            {"type": "torus", "name": "HaloRing", "major_radius": 1.6, "minor_radius": 0.18, "location": [0, 0, 1.0], "rotation": [0.6, 0.2, 0.0]},
            {"type": "cone", "name": "Beacon", "radius": 0.4, "depth": 1.2, "location": [1.8, 0.5, 0.6]},
        ],
        "camera": {"location": [6.0, -5.0, 3.8], "target": [0, 0, 1.0]},
    }
    blend_2 = tmp_path / "scenes" / "beta_orbital.blend"
    png_2 = tmp_path / "renders" / "beta_orbital.png"
    res_2 = media_3d.blender_generate_scene(scene_2, blend_2, tmp_path)
    assert res_2["mesh_count"] == 3
    assert res_2["output_blend_sha256"] != res_1["output_blend_sha256"]

    render_2 = media_3d.blender_render_scene(
        blend_2,
        png_2,
        tmp_path,
        resolution=(160, 120),
        samples=4,
    )
    assert render_2["source_immutable"] is True
    assert render_2["source_sha256"] == res_2["output_blend_sha256"]
    assert render_2["render_png_size"] == [160, 120]
    assert render_2["render_png_sha256"] != res_1["render_png_sha256"]

    # Path traversal outside workspace_root must fail closed
    with pytest.raises(media_3d.UnsafeMediaPathError):
        media_3d.blender_generate_scene(scene_1, "../escape.blend", tmp_path)


# ---------------------------------------------------------------------------
# 3. Live FFmpeg 9.0 Video Adapter (2 Unseen Videos + SHA-256 Immutability)
# ---------------------------------------------------------------------------

def test_live_ffmpeg_two_unseen_videos_immutable(tmp_path: Path):
    srt_text = (
        "1\n00:00:00,100 --> 00:00:01,500\nHello unseen video clip.\n\n"
        "2\n00:00:01,600 --> 00:00:02,800\nVerified local captions.\n"
    )
    configs = [
        ("clip_alpha.mp4", 3.2, 320, 240, 24, 440.0, (1.0, 2.1), "testsrc2"),
        ("clip_beta.mp4", 3.6, 400, 240, 25, 660.0, (1.2, 2.5), "smptebars"),
    ]
    for name, dur, w, h, fps, freq, gap, pattern in configs:
        src = tmp_path / "in" / name
        meta = media_3d.generate_synthetic_video(
            src,
            tmp_path,
            duration_sec=dur,
            width=w,
            height=h,
            fps=fps,
            audio_freq=freq,
            silence_gap=gap,
            pattern=pattern,
        )
        orig_sha = meta["sha256"]
        assert meta["width"] == w and meta["height"] == h
        assert meta["has_audio"] is True

        # 1. inspect_video
        inspected = media_3d.inspect_video(src, tmp_path)
        assert inspected["sha256"] == orig_sha
        assert inspected["source_immutable"] is True

        # 2. trim_video
        trimmed = media_3d.trim_video(
            src, tmp_path / "out" / f"trim_{name}", tmp_path, start_sec=0.4, end_sec=1.9
        )
        assert trimmed["source_sha256_before"] == orig_sha
        assert trimmed["source_sha256_after"] == orig_sha
        assert 1.1 <= trimmed["output"]["duration_sec"] <= 2.1

        # 3. cut_pauses_video
        cut = media_3d.cut_pauses_video(
            src, tmp_path / "out" / f"cut_{name}", tmp_path, noise_db=-35.0, min_silence_sec=0.4
        )
        assert cut["source_sha256_after"] == orig_sha
        assert len(cut["detected_silences"]) >= 1
        assert cut["output_duration_sec"] < cut["input_duration_sec"] - 0.5

        # 4. attach_captions_video
        captioned = media_3d.attach_captions_video(
            src, srt_text, tmp_path / "out" / f"cap_{name}", tmp_path
        )
        assert captioned["source_sha256_after"] == orig_sha
        assert captioned["output"]["subtitle_stream_count"] == 1

        # 5. render_poster_frame
        poster = media_3d.render_poster_frame(
            src, tmp_path / "out" / f"poster_{Path(name).stem}.png", tmp_path, timestamp_sec=0.5
        )
        assert poster["source_sha256_after"] == orig_sha
        assert poster["poster_size"] == [w, h]
        assert media_3d.sha256_file(src) == orig_sha

    # Cannot overwrite source in place or escape workspace
    with pytest.raises(media_3d.UnsafeMediaPathError):
        media_3d.trim_video(tmp_path / "in" / "clip_alpha.mp4", tmp_path / "in" / "clip_alpha.mp4", tmp_path, start_sec=0.0, end_sec=1.0)


# ---------------------------------------------------------------------------
# 4. Live trimesh==5.2.5 + manifold3d==4.0.0 Headless CAD Engine
# ---------------------------------------------------------------------------

def test_live_trimesh_manifold3d_csg_and_exports(tmp_path: Path):
    base = media_3d.cad_create_solid("box", {"extents": [4.0, 4.0, 2.0]})
    bore = media_3d.cad_create_solid("cylinder", {"radius": 0.8, "height": 3.0, "sections": 32})
    boss = media_3d.cad_create_solid("icosphere", {"radius": 1.1, "subdivisions": 2}, translation=[1.2, 0.0, 0.8])

    union_m = media_3d.cad_boolean_csg("union", base, boss)
    diff_m = media_3d.cad_boolean_csg("difference", base, bore)
    inter_m = media_3d.cad_boolean_csg("intersection", base, boss)

    u_stats = media_3d.cad_inspect_mesh(union_m)
    d_stats = media_3d.cad_inspect_mesh(diff_m)
    i_stats = media_3d.cad_inspect_mesh(inter_m)

    assert u_stats["is_watertight"] is True
    assert d_stats["is_watertight"] is True
    assert i_stats["is_watertight"] is True
    assert u_stats["manifold3d_available"] is True
    assert d_stats["volume"] < base.volume < u_stats["volume"]
    assert 0.1 < i_stats["volume"] < base.volume

    for ext in ("stl", "obj", "glb"):
        out_path = tmp_path / "cad" / f"bracket.{ext}"
        exp = media_3d.cad_export_mesh(diff_m, out_path, tmp_path)
        assert exp["bytes"] > 100
        assert out_path.is_file()
        loaded = trimesh.load(out_path, force="mesh")
        assert len(loaded.faces) > 0

    part_res = media_3d.cad_parametric_part(
        {
            "name": "flanged_mount",
            "base": {"kind": "box", "params": {"extents": [6.0, 4.0, 1.0]}},
            "operations": [
                {"op": "union", "kind": "cylinder", "params": {"radius": 1.2, "height": 2.4}},
                {"op": "difference", "kind": "cylinder", "params": {"radius": 0.6, "height": 3.0}},
            ],
        },
        output_path=tmp_path / "cad" / "flanged_mount.glb",
        workspace_root=tmp_path,
    )
    assert part_res["stats"]["is_watertight"] is True
    assert part_res["export"]["bytes"] > 100

    with pytest.raises(media_3d.UnsafeMediaPathError):
        media_3d.cad_export_mesh(diff_m, "../outside.stl", tmp_path)

    with pytest.raises(media_3d.UnsafeMediaPathError):
        media_3d.confine_path("note.txt:ads", tmp_path)

    with pytest.raises(ValueError):
        media_3d.cad_create_solid("sphere", {"subdivisions": 99})
    with pytest.raises(ValueError):
        media_3d.cad_create_solid("cylinder", {"sections": 9999})


# ---------------------------------------------------------------------------
# 5. Offline Cover Variations + ComfyUI / Showtime / OpenMontage Connectors
# ---------------------------------------------------------------------------

def test_cover_variations_and_external_connectors(tmp_path: Path):
    res_a = media_3d.generate_cover_variations(
        "Solar Observatory Field Guide",
        "editorial",
        tmp_path / "covers_a",
        tmp_path,
        variations=2,
        seed=101,
    )
    res_b = media_3d.generate_cover_variations(
        "Deep Sea Robotics Workshop",
        "poster",
        tmp_path / "covers_b",
        tmp_path,
        variations=2,
        seed=202,
    )
    assert len(res_a["variations"]) == 2
    assert len(res_b["variations"]) == 2
    assert res_a["variations"][0]["png_sha256"] != res_a["variations"][1]["png_sha256"]
    assert res_a["variations"][0]["png_sha256"] != res_b["variations"][0]["png_sha256"]
    for v in res_a["variations"] + res_b["variations"]:
        with Image.open(v["png_path"]) as img:
            assert img.size == (640, 400)
        svg_text = Path(v["svg_path"]).read_text(encoding="utf-8")
        assert "<svg " in svg_text and "</svg>" in svg_text

    # ComfyUI fail-closed offline & non-loopback refusal
    with pytest.raises(PermissionError):
        media_3d.ComfyUIConnector(base_url="http://example.com:8188")

    comfy = media_3d.ComfyUIConnector(offline_mode=True)
    probe = comfy.probe_health()
    assert probe["reachable"] is False and probe["fail_closed"] is True
    with pytest.raises(media_3d.ComfyUIOfflineError):
        comfy.run_workflow({"1": {"class_type": "EmptyLatentImage"}})

    # Loopback HTTP 307 redirect off loopback must NOT be followed
    class _RedirectHandler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(307)
            self.send_header("Location", "http://198.51.100.1/steal")
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), _RedirectHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        redir_comfy = media_3d.ComfyUIConnector(base_url=f"http://127.0.0.1:{srv.server_address[1]}", timeout_sec=2.0)
        redir_probe = redir_comfy.probe_health()
        assert redir_probe["reachable"] is False and redir_probe["fail_closed"] is True
    finally:
        srv.shutdown()
        srv.server_close()

    # Showtime MIT 1c13d77 + OpenMontage AGPL-3.0 external-only
    st = media_3d.ShowtimeConnector()
    st_info = st.inspect_installation()
    assert st_info["present"] is True and st_info["pinned_commit"] == "1c13d77"
    manifest = st.build_showcase_manifest("Demo", [res_a["variations"][0]["png_path"]], tmp_path)
    assert len(manifest["assets"]) == 1

    om = media_3d.OpenMontageConnector()
    om_info = om.inspect_installation()
    assert om_info["present"] is True
    assert om_info["license"] == "AGPL-3.0"
    assert om_info["in_process_import_forbidden"] is True
    brief = tmp_path / "brief.json"
    brief.write_text('{"title":"cut"}', encoding="utf-8")
    plan = om.build_subprocess_plan(brief, tmp_path / "om_out", tmp_path)
    assert plan["shell"] is False and plan["requires_approval_before_exec"] is True


# ---------------------------------------------------------------------------
# 6. Live AST Analyzer, trace_and_scrub, Patch+Rollback, 19 Anthropic Skills
# ---------------------------------------------------------------------------

def test_live_ast_trace_and_scrub_and_graph_adapters(tmp_path: Path):
    buggy_code = """
def helper(v):
    return v * 2

def compute_balance(items):
    total = 100
    for idx, val in enumerate(items):
        adj = helper(val)
        total = total - adj
    return total
""".lstrip()

    ast_report = code_and_skills.analyze_python_ast(buggy_code, "ledger.py")
    assert {f["name"] for f in ast_report["functions"]} == {"helper", "compute_balance"}
    assert "helper" in ast_report["call_graph"]["compute_balance"]

    # Pinpoint exact first step where `total` drops below 0
    scrub = code_and_skills.trace_and_scrub(
        buggy_code,
        "compute_balance",
        args=([10, 25, 30],),
        predicate=lambda env: env.get("total", 0) >= 0,
    )
    assert scrub["return_value"] == -30
    assert scrub["first_wrong"] is not None
    assert scrub["first_wrong"]["func_name"] == "compute_balance"
    assert "total = total - adj" in scrub["first_wrong"]["source_line"]
    assert scrub["first_wrong"]["locals_before"]["total"] == 30
    assert scrub["first_wrong"]["locals_after"]["total"] == -30

    sample_file = tmp_path / "pkg" / "ledger.py"
    sample_file.parent.mkdir(parents=True, exist_ok=True)
    sample_file.write_text(buggy_code, encoding="utf-8")

    crg = code_and_skills.CodeReviewGraphAdapter()
    assert crg.inspect_installation()["present"] is True
    assert crg.inspect_installation()["pinned_commit"] == "dbbd18b"
    crg_out = crg.build_review_graph(tmp_path, output_json=tmp_path / "review_graph.json")
    assert crg_out["file_count"] == 1 and crg_out["total_symbols"] == 2

    gr = code_and_skills.GraphifyAdapter()
    assert gr.inspect_installation()["present"] is True
    assert gr.inspect_installation()["pinned_commit"] == "b14b52e"
    gr_out = gr.export_knowledge_graph(tmp_path, output_json=tmp_path / "graphify.json")
    assert len(gr_out["nodes"]) == 2 and len(gr_out["edges"]) >= 1


def test_live_transactional_patch_and_rollback(tmp_path: Path):
    mod_file = tmp_path / "calc.py"
    original = "def add(a, b):\n    return a + b\n"
    mod_file.write_text(original, encoding="utf-8")
    orig_sha = media_3d.sha256_file(mod_file)

    engine = code_and_skills.TransactionalPatchEngine(tmp_path)
    hits = engine.search("return a + b")
    assert len(hits) == 1 and hits[0]["file"] == "calc.py"

    # Failing patch -> guaranteed rollback with real subprocess test runner
    bad_patch = "def add(a, b):\n    return a - b\n"
    test_cmd = [sys.executable, "-c", "import calc; assert calc.add(2, 3) == 5"]
    fail_receipt = engine.apply_patch_and_test("calc.py", bad_patch, test_cmd)
    assert fail_receipt["status"] == "rolled_back"
    assert fail_receipt["rolled_back"] is True
    assert fail_receipt["rollback_verified"] is True
    assert fail_receipt["final_sha256"] == orig_sha
    assert mod_file.read_text(encoding="utf-8") == original

    # Passing patch -> committed
    good_patch = "def add(a, b):\n    \"\"\"Add two numbers.\"\"\"\n    return a + b\n"
    pass_receipt = engine.apply_patch_and_test("calc.py", good_patch, test_cmd)
    assert pass_receipt["status"] == "committed"
    assert pass_receipt["rolled_back"] is False
    assert pass_receipt["final_sha256"] == pass_receipt["patched_sha256"]
    assert mod_file.read_text(encoding="utf-8") == good_patch


def test_live_19_anthropic_skills_loader(tmp_path: Path):
    sidecar_dir = tmp_path / "sidecars"
    report = code_and_skills.load_anthropic_skills(
        write_sidecar_dir=sidecar_dir,
        workspace_root=tmp_path,
    )
    assert report["catalog_id"] == "HIVE-425"
    assert report["count"] == 19
    assert report["shell_execution_performed"] is False
    assert len(report["written_sidecars"]) == 19
    for skill in report["skills"]:
        assert skill["name"] and skill["description"]
        assert len(skill["sha256"]) == 64
        assert skill["executed_shell"] is False
        sc = skill["sidecar"]
        assert sc["read_only_data"] is True
        assert sc["shell_execution_allowed"] is False
        assert all(isinstance(k, str) and isinstance(v, str) for k, v in sc["metadata"].items())


def test_approval_gated_adapters_free_providers_and_last30days():
    store = code_and_skills.T2ApprovalStore()

    def _approve(action: str, draft: dict) -> dict:
        prop = store.submit_proposal(action, draft, risk_tier=2, data_class="P1")
        return store.confirm_proposal(prop["proposal_id"], actor="user", read_back_confirmed=True)

    art = code_and_skills.ArtifactServerAdapter(approval_store=store)
    assert art.inspect_installation()["present"] is True
    assert art.inspect_installation()["pinned_commit"] == "5af28ac"
    art_draft = art.draft_artifact_publish("bundle.zip", "a" * 64, {"version": "1.0"})
    with pytest.raises(code_and_skills.ApprovalRequiredError):
        art.commit_artifact_publish(art_draft)
    art_appr = _approve("artifact_server.publish", art_draft)
    assert art.commit_artifact_publish(art_draft, approval=art_appr)["status"] == "approved_staged"

    bc = code_and_skills.BigCapitalAdapter(approval_store=store)
    assert bc.inspect_installation()["present"] is True
    j_draft = bc.draft_journal_entry(
        "Equipment purchase",
        [{"account": "Equipment", "debit": 150.0, "credit": 0.0}, {"account": "Cash", "debit": 0.0, "credit": 150.0}],
    )
    with pytest.raises(code_and_skills.ApprovalRequiredError):
        bc.post_journal_entry(j_draft)
    bc_appr = _approve("bigcapital.post_journal_entry", j_draft)
    assert bc.post_journal_entry(j_draft, approval=bc_appr)["status"] == "approved_staged"

    # Postiz: strictly 127.0.0.1:4007, NEVER touches MOM-Postiz WSL, no userinfo/path/query/fragment (Minor 12)
    for bad_url in (
        "http://127.0.0.1:9999",
        "\\\\wsl$\\MOM-Postiz",
        "http://u:p@127.0.0.1:4007",
        "http://127.0.0.1:4007/extra?x=1",
        "http://127.0.0.1:4007/#frag",
        "http://127.0.0.1:4007?",
        "http://127.0.0.1:4007#",
        "http://127.0.0.1:4007\n",
    ):
        with pytest.raises(PermissionError):
            code_and_skills.PostizAdapter(bad_url)
    pz = code_and_skills.PostizAdapter(approval_store=store)
    p_draft = pz.draft_post("devlog", "Local release check")
    assert p_draft["wsl_touched"] is False
    with pytest.raises(code_and_skills.ApprovalRequiredError):
        pz.schedule_or_publish(p_draft)
    pz_appr = _approve("postiz.write", p_draft)
    staged = pz.schedule_or_publish(p_draft, approval=pz_appr)
    assert staged["status"] == "approved_staged" and staged["wsl_touched"] is False

    # FreeProvidersRegistry: P2-capped & hard monthly caps
    reg = code_and_skills.FreeProvidersRegistry(
        {"tiny_free": {"monthly_request_cap": 2, "monthly_token_cap": 1000, "cost_usd": 0.0}}
    )
    with pytest.raises(code_and_skills.DataClassPolicyError):
        reg.authorize_and_record("tiny_free", data_class="P0", estimated_tokens=100)
    with pytest.raises(code_and_skills.DataClassPolicyError):
        reg.authorize_and_record("tiny_free", data_class="P1", estimated_tokens=100)
    r1 = reg.authorize_and_record("tiny_free", data_class="P2", estimated_tokens=600, month="2026-12")
    assert r1["authorized"] is True and r1["paid_spend_usd"] == 0.0
    with pytest.raises(code_and_skills.MonthlyCapExceededError):
        reg.authorize_and_record("tiny_free", data_class="P2", estimated_tokens=500, month="2026-12")

    # last30days zero-key contract
    l30 = code_and_skills.Last30DaysResearchContract()
    ref = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    contract = l30.build_query_contract("local MoE quantization", reference_date=ref)
    assert contract["api_key_required"] is False and contract["paid_spend_usd"] == 0.0
    checked = l30.validate_findings(
        contract,
        [
            {"title": "Fresh benchmark", "url": "https://example.org/fresh", "published_iso": "2026-12-10T10:00:00+00:00"},
            {"title": "Stale post", "url": "https://example.org/old", "published_iso": "2026-09-01T10:00:00+00:00"},
        ],
    )
    assert checked["accepted_count"] == 1 and checked["rejected_count"] == 1


def test_t2_approval_hardening_rejects_forgery_reuse_and_tampering(tmp_path: Path):
    from scaffold.harmonia.membrane import Membrane

    store = code_and_skills.T2ApprovalStore()
    bc_no_store = code_and_skills.BigCapitalAdapter()
    bc = code_and_skills.BigCapitalAdapter(approval_store=store)
    art = code_and_skills.ArtifactServerAdapter(approval_store=store)
    pz = code_and_skills.PostizAdapter(approval_store=store)

    j_draft = bc.draft_journal_entry(
        "Office supply purchase",
        [{"account": "Supplies", "debit": "42.50", "credit": "0"}, {"account": "Cash", "debit": "0", "credit": "42.50"}],
    )
    forged = {"approved": True, "approval_id": "apr-forged", "risk_tier": 2}

    # Forged dict rejected with or without store.
    with pytest.raises(code_and_skills.ApprovalRequiredError):
        bc_no_store.post_journal_entry(j_draft, approval=forged)
    with pytest.raises(code_and_skills.ApprovalRequiredError):
        bc.post_journal_entry(j_draft, approval=forged)

    # Unconfirmed proposal rejected; HIVE confirm and read_back_confirmed=False rejected.
    prop = store.submit_proposal("bigcapital.post_journal_entry", j_draft, risk_tier=2, data_class="P0")
    pid = prop["proposal_id"]
    with pytest.raises(code_and_skills.ApprovalRequiredError):
        bc.post_journal_entry(j_draft, approval=pid)
    with pytest.raises(PermissionError):
        store.confirm_proposal(pid, actor="hive", read_back_confirmed=True)
    with pytest.raises(code_and_skills.ApprovalRequiredError):
        store.confirm_proposal(pid, actor="user", read_back_confirmed=False)

    # Confirmed proposal cannot be reused for a different action or tampered payload.
    store.confirm_proposal(pid, actor="user", read_back_confirmed=True)
    tampered = {
        **j_draft,
        "lines": [{"account": "Supplies", "debit": "999.00", "credit": "0"}, {"account": "Cash", "debit": "0", "credit": "999.00"}],
        "total_debits": 999.0,
        "total_credits": 999.0,
    }
    with pytest.raises(code_and_skills.ApprovalRequiredError):
        bc.post_journal_entry(tampered, approval=pid)
    art_draft = art.draft_artifact_publish("bundle.zip", "b" * 64, {"version": "1.0"})
    with pytest.raises(code_and_skills.ApprovalRequiredError):
        art.commit_artifact_publish(art_draft, approval=pid)
    p_draft = pz.draft_post("devlog", "Tamper check")
    with pytest.raises(code_and_skills.ApprovalRequiredError):
        pz.schedule_or_publish(p_draft, approval=pid)

    # Valid one-shot consume succeeds once, second reuse fails.
    ok = bc.post_journal_entry(j_draft, approval=pid)
    assert ok["status"] == "approved_staged" and ok["approval"]["verified_against_store"] is True
    with pytest.raises(code_and_skills.ApprovalRequiredError):
        bc.post_journal_entry(j_draft, approval=pid)

    # I1: duck-typed fake store is rejected at construction, and per-call approval_store kwarg is forbidden.
    class _FakeMembrane:
        def get_proposal(self, pid):
            return {"decision": "delivered", "risk_tier": 2, "source": "tool:bigcapital.post_journal_entry", "payload": {"payload_sha256": j_draft["payload_sha256"]}}

        def consume_proposal(self, pid, actor="user"):
            return {"consumed_ts": "2026-12-25T00:00:00Z"}

    with pytest.raises(code_and_skills.ApprovalRequiredError):
        code_and_skills.BigCapitalAdapter(approval_store=_FakeMembrane())
    with pytest.raises(TypeError):
        bc.post_journal_entry(j_draft, approval=pid, approval_store=store)  # type: ignore[call-arg]

    # I2 & Minor 4: reject negatives, all-zero, empty {}, typo keys, single line, sci-notation overflow ("1e999999").
    bad_line_sets = (
        [{"account": "Cash", "debit": "100.00"}, {"account": "Other", "debit": "-100.00"}],
        [{"account": "Cash", "debit": "0"}, {"account": "Other", "credit": "0"}],
        [{}, {}],
        [{"account": "Cash", "debt": "99.00"}, {"account": "Other", "credit": "99.00"}],
        [{"account": "Cash", "debit": "10.00"}],
        [{"account": "Cash", "debit": "1e999999"}, {"account": "Other", "credit": "1e999999"}],
        [{"account": "Cash", "debit": "10.00", "credit": "10.00"}, {"account": "Other", "credit": "10.00"}],
    )
    for bad_lines in bad_line_sets:
        with pytest.raises(ValueError):
            bc.draft_journal_entry("Bad journal", bad_lines)

    # Tampered unbalanced lines with forged balanced=True are rejected BEFORE consuming approval (Minor 5).
    unbal_forged = {
        **j_draft,
        "lines": [{"account": "Supplies", "debit": "50.00", "credit": "0"}, {"account": "Cash", "debit": "0", "credit": "42.50"}],
        "balanced": True,
    }
    unbal_prop = store.submit_proposal("bigcapital.post_journal_entry", unbal_forged, risk_tier=2, data_class="P0")
    store.confirm_proposal(unbal_prop["proposal_id"], actor="user", read_back_confirmed=True)
    with pytest.raises(ValueError, match="unbalanced"):
        bc.post_journal_entry(unbal_forged, approval=unbal_prop["proposal_id"])
    # Proposal was NOT burned by the rejected draft (decision stayed 'delivered').
    assert store._records[unbal_prop["proposal_id"]]["decision"] == "delivered"

    # Forged totals (1.00 stated vs 42.50 lines) are rejected BEFORE consuming approval (I2 / Minor 5).
    forged_totals = {**j_draft, "total_debits": 1.0, "total_credits": 1.0}
    ft_prop = store.submit_proposal("bigcapital.post_journal_entry", forged_totals, risk_tier=2, data_class="P0")
    store.confirm_proposal(ft_prop["proposal_id"], actor="user", read_back_confirmed=True)
    with pytest.raises(ValueError, match="stated totals"):
        bc.post_journal_entry(forged_totals, approval=ft_prop["proposal_id"])
    assert store._records[ft_prop["proposal_id"]]["decision"] == "delivered"

    # R2 Minor 2: missing description / channel / artifact_name or mismatched Postiz base_url MUST NOT consume approval.
    no_desc = {k: v for k, v in j_draft.items() if k != "description"}
    nd_prop = store.submit_proposal("bigcapital.post_journal_entry", no_desc, risk_tier=2, data_class="P0")
    store.confirm_proposal(nd_prop["proposal_id"], actor="user", read_back_confirmed=True)
    with pytest.raises(ValueError, match="description"):
        bc.post_journal_entry(no_desc, approval=nd_prop["proposal_id"])
    assert store._records[nd_prop["proposal_id"]]["decision"] == "delivered"

    bad_art = {k: v for k, v in art_draft.items() if k != "artifact_name"}
    ba_prop = store.submit_proposal("artifact_server.publish", bad_art, risk_tier=2, data_class="P1")
    store.confirm_proposal(ba_prop["proposal_id"], actor="user", read_back_confirmed=True)
    with pytest.raises(ValueError, match="artifact_name"):
        art.commit_artifact_publish(bad_art, approval=ba_prop["proposal_id"])
    assert store._records[ba_prop["proposal_id"]]["decision"] == "delivered"

    no_chan = {k: v for k, v in p_draft.items() if k != "channel"}
    nc_prop = store.submit_proposal("postiz.write", no_chan, risk_tier=2, data_class="P1")
    store.confirm_proposal(nc_prop["proposal_id"], actor="user", read_back_confirmed=True)
    with pytest.raises(ValueError, match="channel"):
        pz.schedule_or_publish(no_chan, approval=nc_prop["proposal_id"])
    assert store._records[nc_prop["proposal_id"]]["decision"] == "delivered"

    wrong_url = {**p_draft, "base_url": "http://127.0.0.1:9999"}
    wu_prop = store.submit_proposal("postiz.write", wrong_url, risk_tier=2, data_class="P1")
    store.confirm_proposal(wu_prop["proposal_id"], actor="user", read_back_confirmed=True)
    with pytest.raises(PermissionError, match="base_url"):
        pz.schedule_or_publish(wrong_url, approval=wu_prop["proposal_id"])
    assert store._records[wu_prop["proposal_id"]]["decision"] == "delivered"

    # Real Harmonia Membrane SQLite integration (store passed ONLY to constructor): submit -> confirm -> consume once.
    db_path = tmp_path / "harmonia_t2.sqlite3"
    init_db(db_path).close()
    mm = Membrane(db_path)
    bc_mem = code_and_skills.BigCapitalAdapter(approval_store=mm)
    try:
        sub = mm.submit(
            {
                "id": "bc-mem-001",
                "source": "tool:bigcapital.post_journal_entry",
                "kind": "ask_approval",
                "interruption_class": "timely",
                "risk_tier": 2,
                "data_class": "P0",
                "payload": {
                    "action": "bigcapital.post_journal_entry",
                    "payload_sha256": j_draft["payload_sha256"],
                },
                "provenance": {
                    "why_plain": "Confirm journal draft after read-back.",
                    "rule_id": "ops.bigcapital.t2",
                    "signals": ["risk_tier:2"],
                },
                "overrides": ["not_now", "stop"],
            },
            actor="user",
        )
        assert sub["decision"] == "awaiting_confirm"
        with pytest.raises(code_and_skills.ApprovalRequiredError):
            bc_mem.post_journal_entry(j_draft, approval="bc-mem-001")
        mm.confirm_proposal("bc-mem-001", actor="user", read_back_confirmed=True)
        res = bc_mem.post_journal_entry(j_draft, approval="bc-mem-001")
        assert res["status"] == "approved_staged" and res["approval"]["verified_against_store"] is True
        with pytest.raises(code_and_skills.ApprovalRequiredError):
            bc_mem.post_journal_entry(j_draft, approval="bc-mem-001")
    finally:
        mm.close()


# ---------------------------------------------------------------------------
# 7. Live Storyboard + HAUNT Handoff + MoE Hardware-Fit Profiler
# ---------------------------------------------------------------------------

def test_live_story_handoff_and_moe_profiler(tmp_path: Path):
    # Real Harmonia SQLite DB with provenance_log rows
    db_path = tmp_path / "harmonia.sqlite3"
    conn = init_db(db_path)
    try:
        conn.execute(
            "INSERT INTO provenance_log (ts, proposal_id, action, why_plain, rule_id, signals_json, override, override_ts) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "2026-12-18T10:00:00+00:00",
                None,
                "defer_notification",
                "Delayed batch update because deep focus mode is active.",
                "harmonia.quiet_focus",
                json.dumps({"artifacts": [{"id": "note-1", "path": "notes/focus.md"}], "reversible": True}),
                None,
                None,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    task_records = [
        {
            "task_id": "t-100",
            "title": "Resize studio renders",
            "artifacts": [{"id": "img-1", "path": "out/render-800x600.jpg", "sha256": "b" * 64}],
            "events": [
                {"seq": 1, "at": "2026-12-18T09:55:00+00:00", "kind": "created", "data": {"why_plain": "Created working copy task."}},
                {"seq": 2, "at": "2026-12-18T10:05:00+00:00", "kind": "completed", "data": {"why_plain": "Finished resizing without altering original."}},
            ],
        }
    ]
    board = story_and_handoff.build_storyboard(task_records=task_records, harmonia_db_path=db_path)
    assert board["scene_count"] == 3
    required_keys = {"id", "index", "ts", "title", "why_plain", "rule_id", "artifacts", "reversible"}
    for idx, scene in enumerate(board["scenes"]):
        assert required_keys.issubset(set(scene.keys()))
        assert scene["index"] == idx

    scrubber = story_and_handoff.StoryScrubber(board)
    assert scrubber.current()["index"] == 0
    assert scrubber.next_scene()["index"] == 1
    assert scrubber.seek(2)["index"] == 2
    assert scrubber.prev_scene()["index"] == 1
    assert len(scrubber.filter_by_rule("harmonia.quiet_focus")) == 1
    assert len(scrubber.filter_reversible()) == 3

    # HAUNT persisted JSON state machine + disconnect recovery
    state_file = tmp_path / "haunt" / "session_01.json"
    sess = story_and_handoff.HauntHandoffSession(
        "sess-01", state_file, tmp_path, payload={"task_id": "t-100", "cursor": 2}
    )
    assert sess.state == "Prepare"
    with pytest.raises(story_and_handoff.InvalidHandoffTransitionError):
        sess.commit()
    sess.mark_ready(payload_update={"ready_flag": True})
    sess.cross(transport="lan_loopback")
    assert sess.state == "Cross"

    # Simulate disconnect -> reload from disk -> Recover -> Ready -> Cross -> Commit
    reloaded = story_and_handoff.HauntHandoffSession.load(state_file, tmp_path)
    assert reloaded.state == "Cross"
    reloaded.recover(reason="socket_drop")
    assert reloaded.state == "Recover"
    reloaded.resume_after_recovery(resume_state="Ready")
    reloaded.cross(transport="lan_loopback_retry")
    committed = reloaded.commit(ack_payload_sha256=reloaded.doc["payload_sha256"])
    assert committed["state"] == "Commit"
    assert committed["recovery_count"] == 1

    # MoE Hardware-Fit Profiler against real scaffold/config/hardware_profile.json
    fit_qwen4 = story_and_handoff.profile_moe_fit(
        {"name": "Qwen/Qwen4-35B-A3B", "total_params_b": 35.0, "active_params_b": 3.8, "quant_bits": 4.5, "context_tokens": 32768}
    )
    assert fit_qwen4["fits"] is True
    assert fit_qwen4["fit_class"] == "fits_hybrid_moe"
    assert fit_qwen4["workstation"]["vram_mib"] >= 16000
    assert fit_qwen4["workstation"]["system_ram_gib"] >= 63.0
    assert fit_qwen4["voice_reservation"]["policy"] == vram_swap.VOICE_COMPUTE_POLICY
    assert fit_qwen4["voice_reservation"]["voice_vram_mib"] == 0
    assert fit_qwen4["voice_reservation"]["swappable"] is False
    assert fit_qwen4["voice_reservation"]["available_moe_cpu_threads"] < fit_qwen4["workstation"]["logical_processors"]
    assert fit_qwen4["backends"]["strata"]["commit"] == "d5ea713"
    assert fit_qwen4["backends"]["edge0"]["commit"] == "85b2a03"

    fit_heavy = story_and_handoff.profile_moe_fit(
        {"name": "Qwen/Qwen3.8-Flash-Next", "total_params_b": 125.0, "active_params_b": 10.0, "quant_bits": 2.5, "context_tokens": 16384}
    )
    assert fit_heavy["fits"] is True and fit_heavy["recommended_engine"] == "strata"

    fit_huge = story_and_handoff.profile_moe_fit(
        {"name": "Oversized-500B", "total_params_b": 500.0, "active_params_b": 80.0, "quant_bits": 8.0}
    )
    assert fit_huge["fits"] is False and fit_huge["fit_class"] == "exceeds_envelope"


# ---------------------------------------------------------------------------
# 8. Live Utility Suite (SymPy, Units, Encodings, CSPRNG, Dates, Confined Files)
# ---------------------------------------------------------------------------

def test_live_utility_suite(tmp_path: Path):
    calc = utility_suite.evaluate_expression("sqrt(144) + 3**4 / 9")
    assert calc["numeric"] == pytest.approx(21.0)
    with pytest.raises(ZeroDivisionError):
        utility_suite.evaluate_expression("1 / 0")

    deriv = utility_suite.symbolic_calculus("x**3 + 2*x", "diff", variable="x")
    assert deriv["result"] == "3*x**2 + 2"
    loan = utility_suite.compute_loan_amortization(10000.0, 6.0, 12)
    assert loan["ending_balance"] == pytest.approx(0.0, abs=0.05)

    # Units round-trip + mismatch rejection
    u1 = utility_suite.convert_units(100.0, "C", "F")
    assert u1["converted_value"] == pytest.approx(212.0)
    u2 = utility_suite.convert_units(1.0, "GiB", "MiB")
    assert u2["converted_value"] == pytest.approx(1024.0)
    with pytest.raises(ValueError):
        utility_suite.convert_units(10.0, "kg", "km")

    # Number bases & text encoding round-trip
    assert utility_suite.convert_number_base("FF", 16, 2)["output"] == "11111111"
    enc = utility_suite.convert_text_encoding("HexGenieOS §12", source_format="utf-8", target_format="base64")
    dec = utility_suite.convert_text_encoding(enc["output"], source_format="base64", target_format="utf-8")
    assert dec["output"] == "HexGenieOS §12"

    # CSPRNG secret without leaking to log summary
    sec = utility_suite.generate_secret(32, mode="alphanumeric", include_symbols=True)
    assert len(sec["secret"]) == 32 and sec["entropy_bits"] > 180
    assert sec["secret"] not in sec["redacted_log_summary"]

    # Date/duration (leap year 2024!) & timezone
    dur = utility_suite.calculate_date_duration("2024-02-28T00:00:00+00:00", "2024-03-01T00:00:00+00:00")
    assert dur["breakdown"]["days"] == 2
    tz_res = utility_suite.convert_timezone("2026-12-18T16:00:00+00:00", "UTC-08:00")
    assert tz_res["converted_iso"].endswith("-08:00")

    # Confined files: checksum, duplicates, archive + Zip-Slip block, metadata, rename plan, diff, folder usage
    work = tmp_path / "files"
    work.mkdir()
    (work / "a.txt").write_text("alpha\nbeta\n", encoding="utf-8")
    (work / "a_copy.txt").write_text("alpha\nbeta\n", encoding="utf-8")
    (work / "b.txt").write_text("alpha\ngamma\n", encoding="utf-8")

    ck = utility_suite.file_checksum(work / "a.txt", tmp_path)
    assert len(ck["digest"]) == 64

    dups = utility_suite.find_duplicates(work, tmp_path)
    assert dups["duplicate_group_count"] == 1 and dups["deleted_files"] == 0

    meta = utility_suite.inspect_file_metadata(work / "a.txt", tmp_path)
    assert meta["sha256"] == ck["digest"]

    z_out = tmp_path / "bundle.zip"
    created = utility_suite.create_zip_archive([work / "a.txt", work / "b.txt"], z_out, tmp_path)
    assert created["member_count"] == 2
    extracted = utility_suite.extract_zip_archive(z_out, tmp_path / "unzipped", tmp_path)
    assert extracted["extracted_count"] == 2

    # Zip-Slip attack MUST be blocked (including Windows ADS colons)
    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../escape.txt", "pwned")
    with pytest.raises(utility_suite.UnsafeUtilityPathError):
        utility_suite.extract_zip_archive(evil_zip, tmp_path / "safe_out", tmp_path)

    ads_zip = tmp_path / "ads.zip"
    with zipfile.ZipFile(ads_zip, "w") as zf:
        zf.writestr("safe.txt:stream", "ads-data")
    with pytest.raises(utility_suite.UnsafeUtilityPathError):
        utility_suite.extract_zip_archive(ads_zip, tmp_path / "safe_ads", tmp_path)

    # Batch rename defaults to dry-run (non-destructive)
    plan = utility_suite.plan_batch_rename(work, tmp_path, prefix="doc_", glob="*.txt")
    assert plan["dry_run"] is True and plan["applied"] is False and plan["rename_count"] == 3
    assert (work / "a.txt").is_file()

    diff = utility_suite.diff_text_files(work / "a.txt", work / "b.txt", tmp_path)
    assert diff["identical"] is False and diff["added_lines"] == 1 and diff["removed_lines"] == 1

    usage = utility_suite.measure_folder_usage(work, tmp_path)
    assert usage["file_count"] == 3 and usage["total_logical_bytes"] > 0

    # Traversal outside workspace_root rejected
    with pytest.raises(utility_suite.UnsafeUtilityPathError):
        utility_suite.file_checksum("../outside.txt", tmp_path)


# ---------------------------------------------------------------------------
# 9. Live Catalog Registry (>= 160 Verified Live-Backed Callables)
# ---------------------------------------------------------------------------

def test_live_catalog_registry_bindings_gte_160():
    report = catalog_registry.verify_catalog_bindings(min_verified=160)
    assert report["total_catalog_rows"] == 620
    assert report["failed_count"] == 0, f"Failed bindings: {report['failed_bindings']}"
    assert report["verified_count"] >= 160
    assert report["coverage_pct"] >= 25.8
    assert report["gate_passed"] is True
    assert report["parallel_safe"] is True

    # Verify search and lookup
    hits = catalog_registry.search_verified_catalog("Blender")
    assert len(hits) >= 1
    entry_425 = catalog_registry.get_catalog_entry("HIVE-425")
    assert entry_425["live_backed"] is True
    assert "load_anthropic_skills" in entry_425["backing_service_ref"]
    assert entry_425["callable_ref"] == entry_425["operation_ref"]
    assert entry_425["callable_ref"] == catalog_registry.CATALOG_BINDINGS["HIVE-425"]["callable_ref"]

    # Parallel-safety refusal check
    with pytest.raises(PermissionError):
        catalog_registry.resolve_callable("scaffold.sandbox.runner:run")
    with pytest.raises(PermissionError):
        catalog_registry.resolve_callable("scaffold.learning.loop:step")
    with pytest.raises(PermissionError):
        catalog_registry.resolve_callable("scaffold.harmonia_channels.bridge:send")

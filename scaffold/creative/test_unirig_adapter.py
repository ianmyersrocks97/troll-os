"""Tests for UniRig-only trial adapter & rig sanity gate (#31)."""
from __future__ import annotations

from pathlib import Path

import pytest

from scaffold.creative.unirig_adapter import (
    build_unirig_trial_plan,
    probe_unirig_install,
    stage_relative_mesh,
    validate_rig_against_mesh_bounds,
)


def test_unirig_rejects_dropped_skintokens_and_builds_plan(tmp_path: Path):
    with pytest.raises(ValueError, match="permanently dropped"):
        build_unirig_trial_plan(input_mesh=tmp_path / "hero.glb", output_dir=tmp_path / "out", engine="SkinTokens")

    fake_unirig = tmp_path / "UniRig"
    (fake_unirig / "launch").mkdir(parents=True)
    (fake_unirig / "run.py").write_text("# stub\n", encoding="utf-8")
    (fake_unirig / "LICENSE").write_text("MIT\n", encoding="utf-8")

    probe = probe_unirig_install(fake_unirig)
    assert probe["installed"] is True
    assert probe["ready_for_live_trial"] is False  # No checkpoints downloaded yet

    plan = build_unirig_trial_plan(
        input_mesh=tmp_path / "hero.glb",
        output_dir=tmp_path / "out",
        unirig_root=fake_unirig,
    )
    assert plan["ok"] is True
    assert plan["dry_run"] is True
    assert plan["requires_gpu_lease"] is True
    assert [s["stage"] for s in plan["steps"]] == ["extract_mesh", "skeleton", "extract_skeleton", "skinning", "merge"]
    assert any(a.startswith("--time=") for a in plan["steps"][0]["argv"])
    assert any(a.startswith("--time=") for a in plan["steps"][2]["argv"])
    assert any("hero_skeleton.fbx" in a for a in plan["steps"][2]["argv"])
    assert any("quick_inference_unirig_skin.yaml" in a for a in plan["steps"][3]["argv"])
    assert any("--data_name=raw_data.npz" in a for a in plan["steps"][3]["argv"])


def test_rig_sanity_gate_accepts_good_rig_and_catches_oob_or_crushed_head():
    bbox_min = (-0.5, 0.0, -0.3)
    bbox_max = (0.5, 1.8, 0.3)
    good_bones = [
        {"name": f"J_Bip_Bone_{i}", "pos": (0.0, 0.1 + i * 0.08, 0.0)} for i in range(16)
    ] + [
        {"name": "J_Bip_C_Neck", "pos": (0.0, 1.48, 0.0)},
        {"name": "J_Bip_C_Head", "pos": (0.0, 1.66, 0.0)},
    ]
    ok_rep = validate_rig_against_mesh_bounds(bones=good_bones, mesh_bbox_min=bbox_min, mesh_bbox_max=bbox_max)
    assert ok_rep.ok is True
    assert ok_rep.recommendation == "accept_unirig_trial"

    # Floating bone outside body + crushed head must trigger fallback to pantheon_3d baseline
    bad_bones = [
        {"name": f"J_Bip_Bone_{i}", "pos": (0.0, 0.5, 0.0)} for i in range(16)
    ] + [
        {"name": "J_Bip_C_Neck", "pos": (0.0, 1.60, 0.0)},
        {"name": "J_Bip_C_Head", "pos": (0.0, 1.61, 0.0)},
        {"name": "J_Floating_Cape", "pos": (2.5, 1.0, 0.0)},
    ]
    bad_rep = validate_rig_against_mesh_bounds(bones=bad_bones, mesh_bbox_min=bbox_min, mesh_bbox_max=bbox_max)
    assert bad_rep.ok is False
    assert "J_Floating_Cape" in bad_rep.out_of_bounds_bones
    assert bad_rep.recommendation == "fallback_to_pantheon_3d_baseline"


def test_stage_relative_mesh_isolates_copy(tmp_path: Path):
    src = tmp_path / "source" / "hero.glb"
    src.parent.mkdir()
    src.write_bytes(b"glb-bytes-v1")
    out = tmp_path / "trial_out"
    staged = stage_relative_mesh(src, out)
    assert staged == (out / "hero.glb").resolve()
    assert staged.read_bytes() == b"glb-bytes-v1"
    # Updating source & re-staging unlinks & replaces cleanly
    src.write_bytes(b"glb-bytes-v2")
    staged2 = stage_relative_mesh(src, out)
    assert staged2.read_bytes() == b"glb-bytes-v2"

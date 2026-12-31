"""Tests for AAA Rendering Pipeline Prompt Pack (#33)."""
from __future__ import annotations

import pytest

from scaffold.game_forge.aaa_render_prompts import build_aaa_render_prompt, list_render_profiles


def test_aaa_render_prompt_pack_builds_budgeted_spec():
    profiles = list_render_profiles()
    assert "threejs_sandbox_60fps" in profiles
    assert "godot4_forward_plus" in profiles

    spec = build_aaa_render_prompt(
        scene_brief="World Tree sunlit atelier with glowing craft workbench",
        profile="threejs_sandbox_60fps",
        mood="golden hour sanctuary",
    )
    assert spec["budget"]["target_fps"] == 60
    assert spec["budget"]["max_draw_calls"] == 180
    assert "ACESFilmicToneMapping" in spec["prompt"]
    assert "InstancedMesh" in spec["prompt"]
    assert "Verification Checklist" in spec["prompt"]

    with pytest.raises(ValueError, match="unknown render profile"):
        build_aaa_render_prompt(scene_brief="test", profile="bogus")
    with pytest.raises(ValueError, match="scene_brief"):
        build_aaa_render_prompt(scene_brief="   ")

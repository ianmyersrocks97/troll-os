"""AAA Rendering Pipeline Prompt Pack & Frame-Budget Guardrails for Game Forge (Phase 2 #33).

Provides structured, engine-aware local prompt packs (Three.js/WebGL2, Godot 4, Unreal/GLTF)
with explicit 60 FPS RTX 5070 Ti / browser frame budgets, PBR material rules, lighting &
tone-mapping defaults, LOD tiers, and post-processing constraints.
"""
from __future__ import annotations

from typing import Any

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

RENDER_PROFILES: dict[str, dict[str, Any]] = {
    "threejs_sandbox_60fps": {
        "engine": "Three.js / WebGL2",
        "target_fps": 60,
        "frame_budget_ms": 16.6,
        "max_draw_calls": 180,
        "max_triangles_visible": 450_000,
        "max_vram_textures_mb": 512,
        "shadow_map_size": 1024,
        "tone_mapping": "ACESFilmicToneMapping",
        "color_space": "SRGBColorSpace",
        "rules": [
            "Use PBR MeshStandardMaterial with packed ORM (Occlusion/Roughness/Metallic) textures.",
            "Keep shadow-casting directional lights to 1 hero key light; bake or use hemisphere/ambient fill.",
            "Instance repeating props (InstancedMesh) and cap dynamic point lights to <= 4 active.",
            "Use 3-tier LODs for hero foliage/architecture and dispose geometries/textures on desk switch.",
            "Prefer subtle bloom + SSAO toggleable via quality tier; never stall main thread during asset upload.",
        ],
    },
    "godot4_forward_plus": {
        "engine": "Godot 4 Forward+",
        "target_fps": 60,
        "frame_budget_ms": 16.6,
        "max_draw_calls": 600,
        "max_triangles_visible": 1_500_000,
        "max_vram_textures_mb": 2048,
        "shadow_map_size": 2048,
        "tone_mapping": "AgX / ACES",
        "color_space": "Linear -> sRGB",
        "rules": [
            "Author glTF 2.0 assets with consistent real-world scale (1 unit = 1 meter, Y-up, -Z forward).",
            "Enable SDFGI or LightmapGI for interiors; avoid overlapping real-time shadow OmniLights.",
            "Use VRAM-compressed BasisU/BC7 textures and automatic mesh LOD generation on import.",
            "Configure volumetric fog and SSAO with half-resolution passes for consistent 16.6 ms frame pacing.",
        ],
    },
    "mobile_webgl_lite": {
        "engine": "WebGL2 Mobile / Integrated GPU",
        "target_fps": 60,
        "frame_budget_ms": 16.6,
        "max_draw_calls": 60,
        "max_triangles_visible": 120_000,
        "max_vram_textures_mb": 128,
        "shadow_map_size": 512,
        "tone_mapping": "ACESFilmicToneMapping",
        "color_space": "SRGBColorSpace",
        "rules": [
            "Single texture atlas per biome; avoid alpha-tested overdraw and disable screen-space reflections.",
            "Use baked lightmaps or vertex-lit hemisphere shading instead of per-fragment shadow cascades.",
            "Cap pixelRatio at min(window.devicePixelRatio, 1.5) to protect thermal headroom.",
        ],
    },
}


def list_render_profiles() -> list[str]:
    return sorted(RENDER_PROFILES.keys())


def build_aaa_render_prompt(
    *,
    scene_brief: str,
    profile: str = "threejs_sandbox_60fps",
    mood: str = "warm dusk studio",
    include_checklist: bool = True,
) -> dict[str, Any]:
    """Build a structured local rendering specification prompt with explicit GPU/FPS budgets."""
    if profile not in RENDER_PROFILES:
        raise ValueError(f"unknown render profile {profile!r}; available: {list_render_profiles()}")
    clean_brief = " ".join(str(scene_brief or "").split()).strip()
    if not clean_brief:
        raise ValueError("scene_brief must be non-empty")
    cfg = RENDER_PROFILES[profile]

    lines = [
        f"## AAA Rendering Pipeline Specification ({cfg['engine']})",
        f"- **Scene Brief:** {clean_brief}",
        f"- **Lighting & Mood:** {mood}",
        f"- **Performance Budget:** {cfg['target_fps']} FPS ({cfg['frame_budget_ms']} ms/frame), "
        f"<= {cfg['max_draw_calls']} draw calls, <= {cfg['max_triangles_visible']:,} visible triangles, "
        f"<= {cfg['max_vram_textures_mb']} MB texture VRAM",
        f"- **Color & Tone Mapping:** {cfg['color_space']} + {cfg['tone_mapping']} (shadow map {cfg['shadow_map_size']}px)",
        "",
        "### Pipeline Rules",
        *[f"- {r}" for r in cfg["rules"]],
    ]
    if include_checklist:
        lines.extend([
            "",
            "### Verification Checklist",
            "- [ ] Verified real-world scale, outward normals, and watertight hero geometry.",
            "- [ ] Measured 1% low FPS >= 55 FPS and zero shader-compile stutter during camera sweep.",
            "- [ ] Confirmed clean GPU resource disposal when switching scenes/desks.",
        ])

    return {
        "profile": profile,
        "engine": cfg["engine"],
        "budget": {
            "target_fps": cfg["target_fps"],
            "frame_budget_ms": cfg["frame_budget_ms"],
            "max_draw_calls": cfg["max_draw_calls"],
            "max_triangles_visible": cfg["max_triangles_visible"],
            "max_vram_textures_mb": cfg["max_vram_textures_mb"],
        },
        "prompt": "\n".join(lines) + "\n",
    }

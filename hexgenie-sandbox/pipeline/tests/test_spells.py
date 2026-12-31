from __future__ import annotations

import json
import shutil
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from path_safety import PathSafetyError
from validate_spells import (
    PARTICLE_CAP,
    classify_license,
    extract_spells,
    load_json_under_root,
    validate_compat_reference,
    validate_factory,
    validate_schema_document,
    validate_spell,
    validate_spell_document,
)

PIPELINE_DIR = Path(__file__).resolve().parents[1]
SANDBOX_ROOT = PIPELINE_DIR.parent
SPELLS_DIR = SANDBOX_ROOT / "assets" / "spells"
PYTHON = sys.executable
SCHEMA = json.loads((SPELLS_DIR / "schema.json").read_text(encoding="utf-8"))
COMPAT = json.loads((SPELLS_DIR / "compat_reference.json").read_text(encoding="utf-8"))
GRIMOIRE = json.loads((SPELLS_DIR / "starter_grimoire.json").read_text(encoding="utf-8"))


def _first_spell() -> dict:
    return deepcopy(GRIMOIRE["spells"][0])


def test_schema_document_is_draft_2020_12():
    errors = validate_schema_document(SCHEMA)
    assert errors == [], errors
    assert "2020-12" in SCHEMA["$schema"]
    assert SCHEMA["$defs"]["vfx_threejs"]["properties"]["max_particles"]["maximum"] == 400
    assert set(SCHEMA["$defs"]["voxel_op"]["properties"]["action"]["enum"]) == {
        "NONE",
        "CARVE_SPHERE",
        "CARVE_CYLINDER",
        "PLACE_BLOCK",
        "MELT",
        "FREEZE",
    }


def test_compat_reference_license_gate_shape():
    errors = validate_compat_reference(COMPAT)
    assert errors == [], errors
    names = [item["name"] for item in COMPAT["reference_ecosystems"]]
    assert names == [
        "Hytale_Modding_Ecosystem",
        "Luanti_Minetest",
        "Ars_Nouveau_Hexcasting_Grammar",
    ]
    assert COMPAT["license_policy"]["allow_direct_translation"][0] == "MIT"
    assert "GPL-3.0" in COMPAT["license_policy"]["isolate_behind_cli_or_port"]
    assert set(COMPAT["license_policy"]["block_import"]) >= {"All-Rights-Reserved", "Proprietary", "Unknown"}


def test_starter_grimoire_validates_all_sixteen_spells():
    result = validate_factory(SANDBOX_ROOT)
    assert result["valid"] is True, result["errors"]
    spells = extract_spells(GRIMOIRE)
    assert len(spells) == 16
    ids = [spell["spell_id"] for _, spell in spells]
    assert "fire_beam_t5_solar_torrent" in ids
    tiers = {spell["composition"]["tier"] for _, spell in spells}
    assert tiers == {1, 2, 3, 4, 5}
    compounds = {spell["composition"]["compound_state"] for _, spell in spells}
    for state in ("LAVA", "COLD_AIR", "HOT_AIR", "ELECTRIC_AIR", "PLASMA", "PERMAFROST"):
        assert state in compounds
    solar = next(spell for _, spell in spells if spell["spell_id"] == "fire_beam_t5_solar_torrent")
    assert solar["grammar_tokens"] == ["FIRE", "BEAM", "T5_SUSTAINED"]
    assert solar["composition"]["compound_state"] == "HOT_PLASMA"
    assert solar["vfx_threejs"]["max_particles"] == 250
    assert solar["voxel_op"]["action"] == "CARVE_CYLINDER"
    for _, spell in spells:
        assert validate_spell(spell, SCHEMA, prefix=spell["spell_id"]) == []
        assert spell["vfx_threejs"]["max_particles"] <= PARTICLE_CAP


def test_schema_conformance_rejects_missing_required_fields():
    broken = _first_spell()
    del broken["triggers"]
    errors = validate_spell(broken, SCHEMA, prefix="broken")
    assert errors
    assert any("triggers" in err for err in errors)


@pytest.mark.parametrize(
    ("spdx", "expected"),
    [
        ("MIT", "ALLOW"),
        ("Apache-2.0", "ALLOW"),
        ("GPL-3.0", "ISOLATE"),
        ("AGPL-3.0", "ISOLATE"),
        ("Proprietary", "BLOCK"),
        ("Unknown", "BLOCK"),
        ("All-Rights-Reserved", "BLOCK"),
        ("", "BLOCK"),
        ("Made-Up-License", "BLOCK"),
    ],
)
def test_classify_license_policy(spdx, expected):
    assert classify_license(spdx, COMPAT) == expected


def test_particle_cap_enforcement_rejects_over_400():
    spell = _first_spell()
    spell["vfx_threejs"]["max_particles"] = 401
    errors = validate_spell(spell, SCHEMA, prefix="capped")
    assert errors
    assert any("max_particles" in err for err in errors)


def test_invalid_grammar_token_rejected():
    spell = _first_spell()
    spell["grammar_tokens"] = ["WIND", "SPHERE", "BANANA"]
    errors = validate_spell(spell, SCHEMA, prefix="bad_token")
    assert errors
    assert any("BANANA" in err or "grammar_tokens" in err for err in errors)


def test_invalid_voxel_op_rejected():
    spell = _first_spell()
    spell["voxel_op"]["action"] = "EXPLODE"
    errors = validate_spell(spell, SCHEMA, prefix="bad_voxel")
    assert errors
    assert any("voxel_op" in err or "EXPLODE" in err for err in errors)


def test_invalid_hex_color_and_tier_rejected():
    spell = _first_spell()
    spell["vfx_threejs"]["primary_color"] = "orange"
    spell["composition"]["tier"] = 9
    errors = validate_spell(spell, SCHEMA, prefix="bad_style")
    assert any("primary_color" in err or "hex" in err.lower() or "orange" in err for err in errors)
    assert any("tier" in err for err in errors)


def test_path_traversal_rejected(tmp_path):
    with pytest.raises(PathSafetyError):
        load_json_under_root("../secrets.json", SANDBOX_ROOT)
    with pytest.raises(PathSafetyError):
        load_json_under_root("assets/spells/../../outside.json", SANDBOX_ROOT)
    escaped = SANDBOX_ROOT / "assets" / "spells" / ".." / ".." / "pipeline" / "validate_spells.py"
    with pytest.raises(PathSafetyError):
        load_json_under_root(escaped, SPELLS_DIR)


def test_cli_pass_and_optional_file(tmp_path):
    proc = subprocess.run(
        [PYTHON, str(PIPELINE_DIR / "validate_spells.py")],
        cwd=str(SANDBOX_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "PASS" in proc.stdout

    # Test --file inside an isolated temporary sandbox copy (never mutates live assets/spells/)
    sandbox_copy = tmp_path / "sandbox"
    spells_copy = sandbox_copy / "assets" / "spells"
    shutil.copytree(SPELLS_DIR, spells_copy)
    extra = spells_copy / "one_spell.json"
    extra.write_text(json.dumps(_first_spell()), encoding="utf-8")
    extra_proc = subprocess.run(
        [
            PYTHON,
            str(PIPELINE_DIR / "validate_spells.py"),
            "--sandbox-root",
            str(sandbox_copy),
            "--file",
            str(extra),
        ],
        cwd=str(sandbox_copy),
        capture_output=True,
        text=True,
        check=False,
    )
    assert extra_proc.returncode == 0, extra_proc.stdout + extra_proc.stderr


def test_cli_path_traversal_exits_nonzero():
    proc = subprocess.run(
        [PYTHON, str(PIPELINE_DIR / "validate_spells.py"), "--file", "../outside.json"],
        cwd=str(SANDBOX_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    combined = proc.stdout + proc.stderr
    assert "FAIL" in combined or "traversal" in combined.lower() or "escape" in combined.lower()


def test_cli_license_classification():
    mit = subprocess.run(
        [PYTHON, str(PIPELINE_DIR / "validate_spells.py"), "--license", "MIT"],
        cwd=str(SANDBOX_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    gpl = subprocess.run(
        [PYTHON, str(PIPELINE_DIR / "validate_spells.py"), "--license", "GPL-3.0"],
        cwd=str(SANDBOX_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    blocked = subprocess.run(
        [PYTHON, str(PIPELINE_DIR / "validate_spells.py"), "--license", "Proprietary"],
        cwd=str(SANDBOX_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert mit.returncode == 0 and mit.stdout.strip() == "ALLOW"
    assert gpl.returncode == 3 and gpl.stdout.strip() == "ISOLATE"
    assert blocked.returncode == 1 and blocked.stdout.strip() == "BLOCK"


def test_validate_spell_document_rejects_collection_with_bad_spell():
    document = deepcopy(GRIMOIRE)
    document["spells"][0]["grammar_tokens"].append("NOT_A_TOKEN")
    errors = validate_spell_document(document, SCHEMA, source="mutated")
    assert errors


def test_structural_and_kinetic_profile_extension_validates_and_rejects_bad_bounds():
    carbine = _first_spell()
    carbine["spell_id"] = "conjure_tactical_carbine"
    carbine["structural_class"] = "manufactured_rigid"
    carbine["structural_profile"] = {
        "rig_template": "firearm_rotary_v1",
        "silhouette_lock": 0.95,
        "seam_hardness": 0.95,
        "allow_style_stepped_fps": False,
    }
    carbine["kinetic_profile"] = {
        "idle": {"type": "micro_hover_stabilized", "amplitude": 0.01},
        "fire": {
            "recoil_curve": "rotary_continuous",
            "slide_blowback_dist": 0.05,
            "muzzle_flash_primitive": "elemental_burst_short",
            "eject_casings": True,
            "rotary_rpm": 1800,
            "fire_rate_hz": 12.0,
        },
    }
    carbine["style_overrides"] = {
        "stepped_clay": {"max_wobble_displacement": 0.002},
        "braided_cord": {"stitch_gauge_multiplier": 2.5},
    }
    carbine["composite_parts"] = [
        {
            "part_id": "secondary_flame_emitter",
            "role": "secondary_emitter",
            "attach_socket": "bone_barrel_tip",
            "structural_class": "elemental_fluid",
            "structural_profile": {
                "rig_template": "procedural_flame_cone",
                "silhouette_lock": 0.1,
                "seam_hardness": 0.0,
                "allow_style_stepped_fps": True,
            },
            "kinetic_profile": {
                "active": {
                    "advection_speed": 4.2,
                    "curl_noise_frequency": 2.6,
                    "flicker_frequencies": [11.0, 17.3],
                    "tip_pinch_off": True,
                }
            },
            "primary_color": "#38BDF8",
            "core_color": "#E0F2FE",
        }
    ]
    assert validate_spell(carbine, SCHEMA, prefix="carbine") == []

    broken = deepcopy(carbine)
    broken["structural_profile"]["silhouette_lock"] = 1.5
    errors = validate_spell(broken, SCHEMA, prefix="bad_lock")
    assert any("silhouette_lock" in err for err in errors)

#!/usr/bin/env python3
"""Validate native HexGenieOS spell schema, license gate, and starter grimoire."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

PIPELINE_DIR = Path(__file__).resolve().parent
SANDBOX_ROOT = PIPELINE_DIR.parent
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from path_safety import PathSafetyError, reject_cli_path, resolve_under_root

try:
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError
except ImportError as exc:  # pragma: no cover
    raise SystemExit(f"jsonschema is required in the pinned interpreter: {exc}") from exc

SPELLS_DIR = SANDBOX_ROOT / "assets" / "spells"
SCHEMA_PATH = SPELLS_DIR / "schema.json"
COMPAT_PATH = SPELLS_DIR / "compat_reference.json"
GRIMOIRE_PATH = SPELLS_DIR / "starter_grimoire.json"

ELEMENT_TOKENS = frozenset({"FIRE", "WATER", "ICE", "EARTH", "WIND", "LIGHTNING", "FORCE"})
FORM_TOKENS = frozenset({"BOLT", "SPHERE", "BLOCK", "BEAM", "WAVE", "ZONE", "COAT", "SUMMON"})
TIER_TOKENS = frozenset({"T1_SNAP", "T2_PIERCE", "T3_CHAIN", "T4_BURST", "T5_DOMAIN", "T5_SUSTAINED"})
UTILITY_TOKENS = frozenset(
    {
        "PROTECT_SHIELD",
        "PROTECT_WALL",
        "PROTECT_DOME",
        "PROTECT_ARMOR",
        "PROTECT_REFLECT",
        "MOVE_DASH",
        "MOVE_BLINK",
        "MOVE_LAUNCH",
        "MOVE_GLIDE",
        "MOVE_TETHER",
        "ILLUSION_CLONE",
        "ILLUSION_CLOAK",
        "ILLUSION_FLASH",
        "ILLUSION_DOMAIN",
        "ILLUSION_MIMIC",
    }
)
VALID_GRAMMAR_TOKENS = ELEMENT_TOKENS | FORM_TOKENS | TIER_TOKENS | UTILITY_TOKENS
VOXEL_ACTIONS = frozenset({"NONE", "CARVE_SPHERE", "CARVE_CYLINDER", "PLACE_BLOCK", "MELT", "FREEZE"})
STRUCTURAL_CLASSES = frozenset({"manufactured_rigid", "elemental_fluid", "organic_elastic", "arcane_construct"})
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
PARTICLE_CAP = 400
REQUIRED_ECOSYSTEMS = (
    "Hytale_Modding_Ecosystem",
    "Luanti_Minetest",
    "Ars_Nouveau_Hexcasting_Grammar",
)
BLOCKED_LICENSES = frozenset({"All-Rights-Reserved", "Proprietary", "Unknown"})


class SpellValidationError(ValueError):
    """Raised when a spell document fails semantic or schema checks."""


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def load_json_under_root(path: Path | str, root: Path) -> Any:
    resolved = reject_cli_path(str(path), root, must_exist=True)
    if resolved.is_symlink() or any(parent.is_symlink() for parent in resolved.parents if parent != root.resolve()):
        target = resolved.resolve()
        if not str(target).startswith(str(Path(root).resolve())):
            raise PathSafetyError(f"symlink escape rejected: {path}")
    try:
        return json.loads(resolved.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SpellValidationError(f"{resolved.name}: invalid JSON ({exc})") from exc


def classify_license(spdx: str, compat: dict[str, Any] | None = None) -> str:
    if not isinstance(spdx, str) or not spdx.strip():
        return "BLOCK"
    token = spdx.strip()
    policy = (compat or {}).get("license_policy") if isinstance(compat, dict) else None
    if not isinstance(policy, dict):
        policy = {
            "allow_direct_translation": ["MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "CC0-1.0", "Unlicense"],
            "isolate_behind_cli_or_port": ["GPL-2.0", "GPL-3.0", "AGPL-3.0", "LGPL-3.0"],
            "block_import": ["All-Rights-Reserved", "Proprietary", "Unknown"],
        }
    blocked = {str(item) for item in policy.get("block_import") or []} | BLOCKED_LICENSES
    isolated = {str(item) for item in policy.get("isolate_behind_cli_or_port") or []}
    allowed = {str(item) for item in policy.get("allow_direct_translation") or []}
    if token in blocked or token not in allowed | isolated:
        return "BLOCK"
    if token in isolated:
        return "ISOLATE"
    return "ALLOW"


def validate_schema_document(schema: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(schema, dict):
        return ["schema.json: root must be an object"]
    draft = str(schema.get("$schema") or "")
    if "draft/2020-12" not in draft and "draft-2020-12" not in draft:
        errors.append("schema.json: $schema must declare JSON Schema Draft 2020-12")
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        errors.append(f"schema.json: invalid Draft 2020-12 schema ({exc.message})")
        return errors
    required = set(schema.get("required") or [])
    expected = {
        "spell_id",
        "display_name",
        "local_aliases",
        "grammar_tokens",
        "triggers",
        "composition",
        "mechanics",
        "vfx_threejs",
        "voxel_op",
    }
    missing = sorted(expected - required)
    if missing:
        errors.append(f"schema.json: missing required spell fields {missing}")
    defs = schema.get("$defs") if isinstance(schema.get("$defs"), dict) else {}
    vfx = defs.get("vfx_threejs") if isinstance(defs.get("vfx_threejs"), dict) else {}
    particles = ((vfx.get("properties") or {}).get("max_particles") or {})
    if particles.get("maximum") != PARTICLE_CAP:
        errors.append("schema.json: vfx_threejs.max_particles maximum must be 400")
    voxel = defs.get("voxel_op") if isinstance(defs.get("voxel_op"), dict) else {}
    actions = set(((voxel.get("properties") or {}).get("action") or {}).get("enum") or [])
    if actions != VOXEL_ACTIONS:
        errors.append("schema.json: voxel_op.action enum must match allowed voxel actions")
    composition = defs.get("composition") if isinstance(defs.get("composition"), dict) else {}
    tier = ((composition.get("properties") or {}).get("tier") or {})
    if tier.get("minimum") != 1 or tier.get("maximum") != 5:
        errors.append("schema.json: composition.tier must be constrained to 1..5")
    triggers = defs.get("triggers") if isinstance(defs.get("triggers"), dict) else {}
    trigger_required = set(triggers.get("required") or [])
    for field in ("voice_phrases", "mediapipe_sequence", "aim_source"):
        if field not in trigger_required:
            errors.append(f"schema.json: triggers.{field} must be required")
    return errors


def validate_compat_reference(compat: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(compat, dict):
        return ["compat_reference.json: root must be an object"]
    if compat.get("schema_version") != "1.0.0":
        errors.append("compat_reference.json: schema_version must be 1.0.0")
    if compat.get("engine_target") != "HexGenieOS_ThreeJS_r187":
        errors.append("compat_reference.json: engine_target mismatch")
    if compat.get("spell_schema_path") != "./spells/schema.json":
        errors.append("compat_reference.json: spell_schema_path mismatch")
    ecosystems = compat.get("reference_ecosystems")
    if not isinstance(ecosystems, list):
        errors.append("compat_reference.json: reference_ecosystems must be an array")
        names: set[str] = set()
    else:
        names = {item.get("name") for item in ecosystems if isinstance(item, dict)}
    for required in REQUIRED_ECOSYSTEMS:
        if required not in names:
            errors.append(f"compat_reference.json: missing ecosystem {required}")
    policy = compat.get("license_policy")
    if not isinstance(policy, dict):
        errors.append("compat_reference.json: license_policy missing")
        return errors
    for key in ("allow_direct_translation", "isolate_behind_cli_or_port", "block_import"):
        if not isinstance(policy.get(key), list) or not policy.get(key):
            errors.append(f"compat_reference.json: license_policy.{key} must be a non-empty array")
    blocked = set(policy.get("block_import") or [])
    for token in BLOCKED_LICENSES:
        if token not in blocked:
            errors.append(f"compat_reference.json: block_import must include {token}")
    directive = compat.get("agent_directive")
    if not isinstance(directive, str) or "license_policy" not in directive:
        errors.append("compat_reference.json: agent_directive missing license_policy instruction")
    for sample, expected in (("MIT", "ALLOW"), ("GPL-3.0", "ISOLATE"), ("Proprietary", "BLOCK"), ("Unknown", "BLOCK")):
        got = classify_license(sample, compat)
        if got != expected:
            errors.append(f"compat_reference.json: classify_license({sample}) -> {got}, expected {expected}")
    return errors


def _schema_errors(spell: dict[str, Any], schema: dict[str, Any], prefix: str) -> list[str]:
    validator = Draft202012Validator(schema)
    problems: list[str] = []
    for error in sorted(validator.iter_errors(spell), key=lambda item: list(item.path)):
        path = ".".join(str(part) for part in error.path) or "<root>"
        problems.append(f"{prefix}.{path}: {error.message}")
    return problems


def validate_spell(spell: Any, schema: dict[str, Any], *, prefix: str = "spell") -> list[str]:
    errors: list[str] = []
    if not isinstance(spell, dict):
        return [f"{prefix}: spell must be an object"]
    errors.extend(_schema_errors(spell, schema, prefix))
    tokens = spell.get("grammar_tokens")
    if isinstance(tokens, list):
        for index, token in enumerate(tokens):
            if token not in VALID_GRAMMAR_TOKENS:
                errors.append(f"{prefix}.grammar_tokens[{index}]: invalid grammar token {token!r}")
    composition = spell.get("composition") if isinstance(spell.get("composition"), dict) else {}
    tier = composition.get("tier")
    if not _is_int(tier) or tier < 1 or tier > 5:
        errors.append(f"{prefix}.composition.tier: must be an integer in 1..5")
    vfx = spell.get("vfx_threejs") if isinstance(spell.get("vfx_threejs"), dict) else {}
    for color_key in ("primary_color", "core_color"):
        color = vfx.get(color_key)
        if not isinstance(color, str) or not HEX_COLOR_RE.match(color):
            errors.append(f"{prefix}.vfx_threejs.{color_key}: invalid hex color {color!r}")
    particles = vfx.get("max_particles")
    if not _is_int(particles) or particles > PARTICLE_CAP or particles < 0:
        errors.append(f"{prefix}.vfx_threejs.max_particles: must be an integer <= {PARTICLE_CAP}")
    voxel = spell.get("voxel_op") if isinstance(spell.get("voxel_op"), dict) else {}
    action = voxel.get("action")
    if action not in VOXEL_ACTIONS:
        errors.append(f"{prefix}.voxel_op.action: invalid action {action!r}")
    if "structural_class" in spell and spell["structural_class"] not in STRUCTURAL_CLASSES:
        errors.append(f"{prefix}.structural_class: invalid structural_class {spell['structural_class']!r}")
    if "structural_profile" in spell and isinstance(spell["structural_profile"], dict):
        sp = spell["structural_profile"]
        for bound_key in ("silhouette_lock", "seam_hardness"):
            val = sp.get(bound_key)
            if not isinstance(val, (int, float)) or isinstance(val, bool) or val < 0 or val > 1:
                errors.append(f"{prefix}.structural_profile.{bound_key}: must be a number in 0..1")
    if "composite_parts" in spell and isinstance(spell["composite_parts"], list):
        for idx, part in enumerate(spell["composite_parts"]):
            if not isinstance(part, dict):
                continue
            if part.get("structural_class") not in STRUCTURAL_CLASSES:
                errors.append(f"{prefix}.composite_parts[{idx}].structural_class: invalid class {part.get('structural_class')!r}")
            for color_key in ("primary_color", "core_color"):
                if color_key in part and (not isinstance(part[color_key], str) or not HEX_COLOR_RE.match(part[color_key])):
                    errors.append(f"{prefix}.composite_parts[{idx}].{color_key}: invalid hex color {part[color_key]!r}")
    # Deduplicate while preserving order.
    seen: set[str] = set()
    unique: list[str] = []
    for item in errors:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def extract_spells(document: Any) -> list[tuple[str, Any]]:
    if isinstance(document, list):
        return [(f"spells[{index}]", item) for index, item in enumerate(document)]
    if isinstance(document, dict) and isinstance(document.get("spells"), list):
        labeled: list[tuple[str, Any]] = []
        for index, item in enumerate(document["spells"]):
            spell_id = item.get("spell_id") if isinstance(item, dict) else None
            labeled.append((str(spell_id or f"spells[{index}]"), item))
        return labeled
    if isinstance(document, dict) and "spell_id" in document:
        return [(str(document.get("spell_id") or "spell"), document)]
    raise SpellValidationError("spell file must be a spell object, a spell array, or a grimoire with spells[]")


def validate_spell_document(document: Any, schema: dict[str, Any], *, source: str) -> list[str]:
    errors: list[str] = []
    try:
        spells = extract_spells(document)
    except SpellValidationError as exc:
        return [f"{source}: {exc}"]
    if not spells:
        return [f"{source}: no spells found"]
    ids: list[str] = []
    for prefix, spell in spells:
        errors.extend(validate_spell(spell, schema, prefix=f"{source}:{prefix}"))
        if isinstance(spell, dict) and isinstance(spell.get("spell_id"), str):
            ids.append(spell["spell_id"])
    duplicates = sorted({spell_id for spell_id in ids if ids.count(spell_id) > 1})
    if duplicates:
        errors.append(f"{source}: duplicate spell_id values {duplicates}")
    return errors


def validate_grimoire_coverage(document: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(document, dict) or not isinstance(document.get("spells"), list):
        return ["starter_grimoire.json: expected object with spells[]"]
    spells = [item for item in document["spells"] if isinstance(item, dict)]
    if len(spells) != 16:
        errors.append(f"starter_grimoire.json: expected 16 spells, found {len(spells)}")
    ids = {item.get("spell_id") for item in spells}
    if "fire_beam_t5_solar_torrent" not in ids:
        errors.append("starter_grimoire.json: missing fire_beam_t5_solar_torrent")
    tiers = {item.get("composition", {}).get("tier") for item in spells if isinstance(item.get("composition"), dict)}
    missing_tiers = sorted({1, 2, 3, 4, 5} - {tier for tier in tiers if _is_int(tier)})
    if missing_tiers:
        errors.append(f"starter_grimoire.json: missing tiers {missing_tiers}")
    compounds = {
        item.get("composition", {}).get("compound_state")
        for item in spells
        if isinstance(item.get("composition"), dict)
    }
    for state in ("LAVA", "COLD_AIR", "HOT_AIR", "ELECTRIC_AIR", "PLASMA", "PERMAFROST"):
        if state not in compounds:
            errors.append(f"starter_grimoire.json: missing compound_state {state}")
    return errors


def validate_factory(
    sandbox_root: Path,
    *,
    extra_file: str | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    checked: list[str] = []
    root = Path(sandbox_root).resolve()
    spells_root = resolve_under_root(root, Path("assets") / "spells", must_exist=True)

    schema_path = resolve_under_root(spells_root, "schema.json", must_exist=True)
    compat_path = resolve_under_root(spells_root, "compat_reference.json", must_exist=True)
    grimoire_path = resolve_under_root(spells_root, "starter_grimoire.json", must_exist=True)

    schema = load_json_under_root(schema_path, root)
    compat = load_json_under_root(compat_path, root)
    grimoire = load_json_under_root(grimoire_path, root)
    checked.extend(["schema.json", "compat_reference.json", "starter_grimoire.json"])

    errors.extend(validate_schema_document(schema))
    errors.extend(validate_compat_reference(compat))
    if isinstance(schema, dict):
        errors.extend(validate_spell_document(grimoire, schema, source="starter_grimoire.json"))
        errors.extend(validate_grimoire_coverage(grimoire))

    if extra_file:
        extra_path = reject_cli_path(extra_file, root, must_exist=True)
        extra_doc = load_json_under_root(extra_path, root)
        checked.append(str(extra_path.relative_to(root)).replace("\\", "/"))
        if isinstance(schema, dict):
            errors.extend(validate_spell_document(extra_doc, schema, source=extra_path.name))

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "checked": checked,
        "spell_count": len(extract_spells(grimoire)) if isinstance(grimoire, (dict, list)) else 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate HexGenieOS native spells and license gate")
    parser.add_argument("--sandbox-root", default=str(SANDBOX_ROOT))
    parser.add_argument("--file", default=None, help="Optional extra spell JSON file under the sandbox root")
    parser.add_argument("--license", default=None, help="Classify an SPDX license string and exit")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        sandbox_root = Path(args.sandbox_root).resolve()
        if args.license is not None:
            compat = load_json_under_root(sandbox_root / "assets" / "spells" / "compat_reference.json", sandbox_root)
            verdict = classify_license(args.license, compat if isinstance(compat, dict) else None)
            sys.stdout.write(f"{verdict}\n")
            if verdict == "ALLOW":
                return 0
            if verdict == "ISOLATE":
                return 3
            return 1
        result = validate_factory(sandbox_root, extra_file=args.file)
    except (PathSafetyError, SpellValidationError, OSError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"FAIL validate_spells: {exc}\n")
        return 2

    if args.json:
        sys.stdout.write(json.dumps(result, indent=2) + "\n")
    else:
        sys.stdout.write(("PASS" if result["valid"] else "FAIL") + "\n")
        sys.stdout.write(f"checked: {', '.join(result['checked'])}\n")
        sys.stdout.write(f"spells: {result['spell_count']}\n")
        for error in result["errors"]:
            sys.stderr.write(f"ERROR {error}\n")
        if result["valid"]:
            sys.stdout.write("SUMMARY PASS schema, compat_reference, starter_grimoire\n")
        else:
            sys.stdout.write(f"SUMMARY FAIL {len(result['errors'])} error(s)\n")
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Validate Effekseer recipes and write honest sidecar metadata.

Does not fabricate .efkefc binaries. If a pinned local Effekseer CLI is not
installed, compile status is BLOCKED / NOT_RUN.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import math
import re
import sys
from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parents[1]
SANDBOX_ROOT = PIPELINE_DIR.parent
RECIPE_DIR = Path(__file__).resolve().parent / "recipes"
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from path_safety import (PathSafetyError, ensure_parent_dir, local_path, reject_cli_path,
                         resolve_under_root, safe_write_path)

REQUIRED_IDS = (
    "street_shockwave_slam",
    "elemental_fireball",
    "cosmic_flight_dash",
    "kaiju_atomic_beam",
)
ALLOWED_BONES = {"Root", "Hips", "Spine", "Chest", "Head", "LeftHand", "RightHand"}
BINARY_STATUS = "awaiting_pinned_effekseer_cli"


def load_recipe(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"recipe must be an object: {path}")
    return data


def validate_recipe(recipe: dict, expected_id: str | None = None) -> list[str]:
    errors: list[str] = []
    if not isinstance(recipe, dict):
        return ["expected recipe object"]
    ability_id = recipe.get("ability_id")
    if (ability_id not in REQUIRED_IDS or recipe.get("id") != ability_id
            or expected_id is not None and ability_id != expected_id):
        errors.append("recipe id mismatch")
    if recipe.get("effect_path") != f"/assets/vfx/{ability_id}.efkefc":
        errors.append("invalid effect_path")
    if str(recipe.get("attachBone")) not in ALLOWED_BONES:
        errors.append("invalid attachBone")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(recipe.get("fallbackColor"))):
        errors.append("invalid fallbackColor")
    if not isinstance(recipe.get("fallbackKind"), str) or not recipe["fallbackKind"].strip():
        errors.append("invalid fallbackKind")
    duration = recipe.get("durationMs")
    if type(duration) is not int or not 200 <= duration <= 30000:
        errors.append("invalid durationMs")
    emitter = recipe.get("emitter")
    if not isinstance(emitter, dict):
        return errors + ["missing emitter"]
    if not isinstance(emitter.get("kind"), str) or not emitter["kind"].strip():
        errors.append("invalid emitter kind")
    if type(emitter.get("count")) is not int or emitter["count"] <= 0:
        errors.append("invalid emitter count")
    for obj, field in ((recipe, "scale"), (emitter, "lifetimeSec"), (emitter, "radius")):
        v = obj.get(field)
        if type(v) not in (int, float) or not 0 < v < math.inf:
            errors.append(f"invalid {field}")
    return errors


def match_ability(recipe: dict, ability: dict) -> list[str]:
    errors = validate_recipe(recipe, ability["id"])
    if errors:
        return errors
    vfx = ability["vfx"]
    expected = {key: vfx.get(key) for key in ("attachBone", "scale", "fallbackKind", "fallbackColor")}
    expected.update(effect_path=vfx.get("path"), durationMs=ability.get("durationMs"))
    return [f"recipe mismatch: {key}" for key, value in expected.items() if recipe[key] != value]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def find_pinned_cli() -> dict:
    env_path = os.environ.get("HEXGENIE_EFFEKSEER_CLI", "").strip()
    env_digest = os.environ.get("HEXGENIE_EFFEKSEER_CLI_SHA256", "").strip().lower()
    pin_file = resolve_under_root(PIPELINE_DIR / "effekseer", "pin.json")
    raw = env_path
    expected_digest = ""
    source = None
    if env_path:
        if not env_digest or len(env_digest) != 64:
            return {
                "status": "NOT_RUN",
                "compile": "BLOCKED",
                "reason": "HEXGENIE_EFFEKSEER_CLI requires matching 64-hex HEXGENIE_EFFEKSEER_CLI_SHA256 digest",
                "cli_path": None,
                "source": "env:HEXGENIE_EFFEKSEER_CLI",
            }
        expected_digest = env_digest
        source = "env:HEXGENIE_EFFEKSEER_CLI"
    elif pin_file.is_file():
        pin = load_recipe(pin_file)
        raw = str(pin.get("cli_path") or "").strip()
        digest = str(pin.get("sha256") or "").strip().lower()
        if raw and len(digest) == 64:
            expected_digest = digest
            source = "pin.json"
    if not raw or not re.fullmatch(r"[a-f0-9]{64}", expected_digest):
        return {
            "status": "NOT_RUN",
            "compile": "BLOCKED",
            "reason": "no pinned local Effekseer CLI",
            "cli_path": None,
        }
    try:
        pinned = local_path(raw)
        if not pinned.is_absolute():
            pinned = pin_file.parent / pinned
        if pinned.absolute() != pinned.resolve():
            raise PathSafetyError("pinned CLI must not traverse links")
    except (PathSafetyError, OSError, RuntimeError) as exc:
        return {"status": "NOT_RUN", "compile": "BLOCKED", "reason": str(exc), "cli_path": None}
    if not pinned.is_file():
        return {
            "status": "NOT_RUN",
            "compile": "BLOCKED",
            "reason": f"pinned CLI missing: {pinned}",
            "cli_path": str(pinned),
            "source": source,
        }
    actual_digest = _sha256_file(pinned)
    if actual_digest != expected_digest:
        return {
            "status": "NOT_RUN",
            "compile": "BLOCKED",
            "reason": f"pinned CLI sha256 mismatch (expected {expected_digest[:12]}..., got {actual_digest[:12]}...)",
            "cli_path": str(pinned),
            "source": source,
        }
    return {
        "status": "PINNED_VERIFIED",
        "compile": "NOT_RUN",
        "reason": "CLI digest verified; this sidecar baker does not execute external compile commands",
        "cli_path": str(pinned),
        "sha256": actual_digest,
        "source": source,
    }


def write_sidecars(output_dir: Path, recipes: list[dict], cli_info: dict) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    all_present = True
    effects_meta: list[dict] = []
    for recipe in recipes:
        errors = validate_recipe(recipe)
        if errors:
            raise ValueError(", ".join(errors))
        ability_id = recipe["ability_id"]
        binary_path = safe_write_path(output_dir, f"{ability_id}.efkefc")
        binary_present = binary_path.is_file() and not binary_path.is_symlink()
        if not binary_present:
            all_present = False
        effect_status = "present_unverified" if binary_present else BINARY_STATUS
        sidecar = {
            "id": ability_id,
            "effect_path": recipe["effect_path"],
            "recipe": recipe,
            "binary_status": effect_status,
            "binary_present": binary_present,
            "compile": cli_info.get("compile", "BLOCKED"),
            "cli_status": cli_info.get("status", "NOT_RUN"),
        }
        dest = safe_write_path(output_dir, f"{ability_id}.efkefc.meta.json")
        ensure_parent_dir(dest)
        dest.write_text(json.dumps(sidecar, indent=2) + "\n", encoding="utf-8")
        effects_meta.append(
            {
                "id": ability_id,
                "sidecar": f"/assets/vfx/{ability_id}.efkefc.meta.json",
                "effect_path": recipe["effect_path"],
                "binary_status": effect_status,
                "binary_present": binary_present,
            }
        )
    catalog = {
        "version": "1.0.0",
        "generator": "hexgenie-effekseer-sidecar",
        "binary_status": "present_unverified" if all_present else BINARY_STATUS,
        "cli": cli_info,
        "effects": effects_meta,
    }
    catalog_path = safe_write_path(output_dir, "catalog.json")
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    return catalog


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate VFX recipes and write honest sidecars")
    parser.add_argument("--recipe-dir", default=str(RECIPE_DIR))
    parser.add_argument("--output-dir", default=str(SANDBOX_ROOT / "assets" / "vfx"))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        recipe_dir = reject_cli_path(args.recipe_dir, SANDBOX_ROOT, must_exist=True)
        output_dir = reject_cli_path(args.output_dir, SANDBOX_ROOT)
        recipes = []
        errors: list[str] = []
        manifest = load_recipe(resolve_under_root(SANDBOX_ROOT, "assets/manifests/abilities.json"))
        abilities = manifest["abilities"]
        if sorted(a["id"] for a in abilities) != sorted(REQUIRED_IDS):
            raise ValueError("starter manifest and recipe index differ")
        for ability in abilities:
            ability_id = ability["id"]
            path = resolve_under_root(recipe_dir, f"{ability_id}.json")
            if not path.is_file():
                errors.append(f"missing recipe: {path.name}")
                continue
            recipe = load_recipe(path)
            errors.extend(match_ability(recipe, ability))
            recipes.append(recipe)
        if errors:
            sys.stderr.write("recipe validation failed:\n- " + "\n- ".join(errors) + "\n")
            return 2
        cli_info = find_pinned_cli()
        catalog = write_sidecars(output_dir, recipes, cli_info)
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        sys.stderr.write(f"build_vfx failed: {exc}\n")
        return 2
    sys.stdout.write(
        json.dumps(
            {
                "ok": True,
                "binary_status": catalog["binary_status"],
                "cli": cli_info,
                "effects": [item["id"] for item in catalog["effects"]],
            }
        )
        + "\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

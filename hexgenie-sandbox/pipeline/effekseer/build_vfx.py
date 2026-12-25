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
import sys
from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parents[1]
SANDBOX_ROOT = PIPELINE_DIR.parent
RECIPE_DIR = Path(__file__).resolve().parent / "recipes"
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from path_safety import PathSafetyError, ensure_parent_dir, reject_cli_path, safe_write_path, validate_asset_url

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
    ability_id = str(recipe.get("ability_id") or recipe.get("id") or "")
    if expected_id and ability_id != expected_id:
        errors.append(f"recipe id mismatch: {ability_id} != {expected_id}")
    if ability_id not in REQUIRED_IDS:
        errors.append(f"unknown ability_id: {ability_id}")
    try:
        validate_asset_url(str(recipe.get("effect_path") or ""))
    except PathSafetyError as exc:
        errors.append(str(exc))
    if recipe.get("attachBone") not in ALLOWED_BONES:
        errors.append(f"invalid attachBone: {recipe.get('attachBone')}")
    try:
        scale = float(recipe.get("scale"))
        if scale <= 0:
            errors.append("scale must be > 0")
    except (TypeError, ValueError):
        errors.append("scale must be a number > 0")
    color = str(recipe.get("fallbackColor") or "")
    if len(color) != 7 or not color.startswith("#"):
        errors.append(f"fallbackColor must be #RRGGBB: {color}")
    if not str(recipe.get("fallbackKind") or "").strip():
        errors.append("fallbackKind is required")
    return errors


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def find_pinned_cli() -> dict:
    env_path = os.environ.get("HEXGENIE_EFFEKSEER_CLI", "").strip()
    env_digest = os.environ.get("HEXGENIE_EFFEKSEER_CLI_SHA256", "").strip().lower()
    pin_file = Path(__file__).resolve().parent / "pin.json"
    pinned = None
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
        pinned = Path(env_path)
        expected_digest = env_digest
        source = "env:HEXGENIE_EFFEKSEER_CLI"
    elif pin_file.is_file():
        pin = json.loads(pin_file.read_text(encoding="utf-8"))
        raw = str(pin.get("cli_path") or "").strip()
        digest = str(pin.get("sha256") or "").strip().lower()
        if raw and len(digest) == 64:
            pinned = Path(raw)
            expected_digest = digest
            source = "pin.json"
    if pinned is None:
        return {
            "status": "NOT_RUN",
            "compile": "BLOCKED",
            "reason": "no pinned local Effekseer CLI",
            "cli_path": None,
        }
    if ".." in pinned.parts:
        return {"status": "NOT_RUN", "compile": "BLOCKED", "reason": "pinned CLI path traversal", "cli_path": None}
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
        ability_id = recipe["ability_id"]
        binary_path = output_dir / f"{ability_id}.efkefc"
        binary_present = binary_path.is_file() and not binary_path.is_symlink()
        if not binary_present:
            all_present = False
        effect_status = "compiled" if binary_present else BINARY_STATUS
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
        "binary_status": "compiled" if all_present else BINARY_STATUS,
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
        for ability_id in REQUIRED_IDS:
            path = recipe_dir / f"{ability_id}.json"
            if not path.is_file():
                errors.append(f"missing recipe: {path.name}")
                continue
            recipe = load_recipe(path)
            errors.extend(validate_recipe(recipe, ability_id))
            recipes.append(recipe)
        if errors:
            sys.stderr.write("recipe validation failed:\n- " + "\n- ".join(errors) + "\n")
            return 2
        cli_info = find_pinned_cli()
        catalog = write_sidecars(output_dir, recipes, cli_info)
    except (PathSafetyError, ValueError, OSError, json.JSONDecodeError) as exc:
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

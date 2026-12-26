#!/usr/bin/env python3
"""Validate assets/manifests/abilities.json against docs/ABILITY_SCHEMA.md."""

from __future__ import annotations

import argparse
import json
import re
import math
import sys
from pathlib import Path

from PIL import Image

PIPELINE_DIR = Path(__file__).resolve().parent
SANDBOX_ROOT = PIPELINE_DIR.parent
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from path_safety import PathSafetyError, asset_url_to_fs, reject_cli_path, resolve_under_root
from effekseer.build_vfx import BINARY_STATUS, match_ability
from kimodo.gltf_bake import verify_glb

ABILITY_ID_RE = re.compile(r"^[a-z0-9_]{3,64}$")
GESTURE_RE = re.compile(r"^[A-Z0-9_]{3,64}$")
HOTKEY_RE = re.compile(r"^[1-9]$")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
BONES = {"Root", "Hips", "Spine", "Chest", "Head", "LeftHand", "RightHand"}
HITBOXES = {
    "ground_sphere",
    "projectile_sphere",
    "sweeping_capsule",
    "sweeping_cylinder",
    "cone_blast",
}
SHADER_UNIFORMS = {"uTime": "float", "uResolution": "vec2", "uIntensity": "float",
                   "uOrigin": "vec2", "uProgress": "float", "uColor": "vec3"}
FOLDERS = {"animation.clip": "animations", "vfx.path": "vfx", "ultimateShader.shaderPath": "shaders"}


def _err(errors: list[str], message: str) -> None:
    errors.append(message)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value) -> bool:
    return type(value) in (int, float) and -math.inf < value < math.inf


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def inspect_glb(path: Path, duration_sec=None) -> list[str]:
    try:
        verify_glb(path.read_bytes(), duration_sec)
        return []
    except (ValueError, OSError) as exc:
        return [f"{path.name}: {exc}"]


def inspect_png(path: Path, expected: tuple[int, int] | None = None) -> list[str]:
    try:
        with Image.open(path, formats=["PNG"]) as image:
            if (expected and image.size != expected) or image.mode != "RGBA":
                return [f"{path.name}: unexpected PNG dimensions or mode"]
            image.verify()
        with Image.open(path, formats=["PNG"]) as image:
            image.load()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        return [f"{path.name}: invalid PNG ({exc})"]
    return []


def inspect_atlas(path: Path, required_keys: set[str], image_url=None) -> list[str]:
    problems = []
    try:
        atlas = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        return [f"{path.name}: invalid JSON ({exc})"]
    frames = atlas.get("frames") if isinstance(atlas, dict) else None
    if not isinstance(frames, dict):
        return [f"{path.name}: missing frames object"]
    meta = atlas.get("meta")
    if (not isinstance(meta, dict) or meta.get("size") != {"w": 256, "h": 64}
            or meta.get("image") != (image_url or f"/assets/sprites/{path.stem}.png")
            or meta.get("generator") != "hexgenie-openfx-local" or meta.get("format") != "RGBA8888"):
        problems.append(f"{path.name}: invalid atlas metadata or image binding")
    for key in required_keys - frames.keys():
        problems.append(f"{path.name}: missing sprite key {key}")
    occupied = set()
    for key, entry in frames.items():
        frame = entry.get("frame") if isinstance(entry, dict) else None
        if (not isinstance(frame, dict) or not all(_is_int(frame.get(k)) for k in ("x","y","w","h"))
                or frame["w"] != 64 or frame["h"] != 64 or frame["y"] != 0
                or frame["x"] not in range(0, 256, 64) or frame["x"] in occupied
                or entry.get("pivot") != {"x": 0.5, "y": 0.5}):
            problems.append(f"{path.name}: invalid frame or pivot for {key}")
        else:
            occupied.add(frame["x"])
    return problems


def inspect_shader(path: Path) -> list[str]:
    source = re.sub(r"//[^\n]*|/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
    problems = []
    if not re.search(r"\bvoid\s+main\s*\(\s*(?:void)?\s*\)\s*\{", source):
        problems.append(f"{path.name}: missing main")
    for name, kind in SHADER_UNIFORMS.items():
        declaration = rf"\buniform\s+{kind}\s+{name}\s*;"
        body, count = re.subn(declaration, "", source)
        if count != 1 or not re.search(rf"\b{name}\b", body):
            problems.append(f"{path.name}: missing, mistyped or unused uniform {name}")
    return problems


def inspect_vfx(path, ability, errors, warnings, status):
    ability_id = ability.get("id")
    sidecar = resolve_under_root(path.parent, path.name + ".meta.json")
    binary = path.is_file()
    record = {
        "ability_id": ability_id, "binary_present": binary, "sidecar_present": sidecar.is_file(),
        "binary_status": "present_unverified" if binary else BINARY_STATUS,
        "vfx_binary_status": "present_unverified" if binary else "missing",
    }
    status["vfx"].append(record)
    if binary:
        warnings.append(f"{ability_id}: unverified Effekseer binary, compile provenance unavailable")
        if not path.stat().st_size:
            errors.append(f"{ability_id}: empty binary")
    if not sidecar.is_file():
        if not binary:
            errors.append(f"{ability_id}: missing VFX binary and sidecar")
        return
    meta = json.loads(sidecar.read_text(encoding="utf-8"))
    if (not isinstance(meta, dict) or meta.get("id") != ability_id
            or meta.get("effect_path") != ability["vfx"]["path"]
            or meta.get("binary_present") is not binary
            or meta.get("binary_status") != record["binary_status"]):
        errors.append(f"{ability_id}: inconsistent VFX sidecar")
        return
    issues = match_ability(meta.get("recipe"), ability)
    if issues:
        errors.extend(f"{ability_id}: {issue}" for issue in issues)
    elif not binary:
        record["vfx_binary_status"] = "placeholder_fallback"
        warnings.append(f"{ability_id}: .efkefc absent, using procedural fallback")


def validate_manifest(manifest: dict, sandbox_root: Path) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    status: dict = {"vfx": []}

    if not isinstance(manifest, dict):
        return {"valid": False, "errors": ["Manifest must be a JSON object"], "warnings": [], "status": status}
    if manifest.get("version") != "1.0.0":
        _err(errors, "version must be 1.0.0")
    metadata = manifest.get("metadata")
    if not isinstance(metadata, dict):
        _err(errors, "metadata object required")
    else:
        if metadata.get("schema") != "docs/ABILITY_SCHEMA.md":
            _err(errors, "metadata.schema must be docs/ABILITY_SCHEMA.md")
        if metadata.get("targetEngine") != "Three.js r187 WebGL2":
            _err(errors, "invalid metadata.targetEngine")
        tiers = metadata.get("escalationTiers")
        if tiers != [1, 2, 3, 4] or not all(_is_int(v) for v in tiers):
            _err(errors, "metadata.escalationTiers must be [1, 2, 3, 4]")

    abilities = manifest.get("abilities")
    if not isinstance(abilities, list) or not abilities:
        return {"valid": False, "errors": errors + ["abilities must be a non-empty array"], "warnings": warnings, "status": status}

    seen_ids: set[str] = set()
    seen_hotkeys: set[str] = set()

    for idx, ability in enumerate(abilities):
        prefix = f"abilities[{idx}]"
        if not isinstance(ability, dict):
            _err(errors, f"{prefix} must be an object")
            continue
        ability_id = _text(ability.get("id") or "")
        if not ABILITY_ID_RE.fullmatch(ability_id):
            _err(errors, f"{prefix}.id invalid: {ability_id}")
        elif ability_id in seen_ids:
            _err(errors, f"duplicate ability id: {ability_id}")
        else:
            seen_ids.add(ability_id)

        name = ability.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 80:
            _err(errors, f"{prefix}.name must be non-empty and <= 80 chars")
        if not _is_int(ability.get("tier")) or ability.get("tier") not in (1, 2, 3, 4):
            _err(errors, f"{prefix}.tier must be 1..4")
        hotkey = _text(ability.get("hotkey") or "")
        if not HOTKEY_RE.fullmatch(hotkey):
            _err(errors, f"{prefix}.hotkey must be 1-9")
        elif hotkey in seen_hotkeys:
            _err(errors, f"duplicate hotkey: {hotkey}")
        else:
            seen_hotkeys.add(hotkey)
        gesture = _text(ability.get("gesture") or "")
        if not GESTURE_RE.fullmatch(gesture):
            _err(errors, f"{prefix}.gesture invalid: {gesture}")
        cooldown = ability.get("cooldownMs")
        if not _is_int(cooldown) or cooldown < 250 or cooldown > 120000:
            _err(errors, f"{prefix}.cooldownMs must be integer 250..120000")
        duration = ability.get("durationMs")
        if not _is_int(duration) or duration < 200 or duration > 30000:
            _err(errors, f"{prefix}.durationMs must be integer 200..30000")

        animation = ability.get("animation") if isinstance(ability.get("animation"), dict) else None
        vfx = ability.get("vfx") if isinstance(ability.get("vfx"), dict) else None
        shader = ability.get("ultimateShader") if isinstance(ability.get("ultimateShader"), dict) else None
        hud = ability.get("hud") if isinstance(ability.get("hud"), dict) else None
        combat = ability.get("combat") if isinstance(ability.get("combat"), dict) else None
        if animation is None:
            _err(errors, f"{prefix}.animation object required")
        if vfx is None:
            _err(errors, f"{prefix}.vfx object required")
        if shader is None:
            _err(errors, f"{prefix}.ultimateShader object required")
        if hud is None:
            _err(errors, f"{prefix}.hud object required")
        if combat is None:
            _err(errors, f"{prefix}.combat object required")

        asset_urls: list[tuple[str, str]] = []
        if animation is not None:
            clip = animation.get("clip")
            asset_urls.append(("animation.clip", clip))
            blend = animation.get("blendInMs")
            if not _is_int(blend) or blend < 0 or blend > 2000:
                _err(errors, f"{prefix}.animation.blendInMs must be integer 0..2000")
            if not isinstance(animation.get("loop"), bool):
                _err(errors, f"{prefix}.animation.loop must be boolean")
        if vfx is not None:
            if vfx.get("type") != "effekseer":
                _err(errors, f"{prefix}.vfx.type must be effekseer")
            asset_urls.append(("vfx.path", vfx.get("path")))
            if not _is_number(vfx.get("scale")) or vfx.get("scale") <= 0:
                _err(errors, f"{prefix}.vfx.scale must be > 0")
            if _text(vfx.get("attachBone")) not in BONES:
                _err(errors, f"{prefix}.vfx.attachBone invalid")
            if not COLOR_RE.fullmatch(_text(vfx.get("fallbackColor") or "")):
                _err(errors, f"{prefix}.vfx.fallbackColor must be #RRGGBB")
            if not _text(vfx.get("fallbackKind") or "").strip():
                _err(errors, f"{prefix}.vfx.fallbackKind required")
        if shader is not None:
            if not isinstance(shader.get("enabled"), bool):
                _err(errors, f"{prefix}.ultimateShader.enabled must be boolean")
            if not _text(shader.get("shaderId") or "").strip():
                _err(errors, f"{prefix}.ultimateShader.shaderId required")
            asset_urls.append(("ultimateShader.shaderPath", shader.get("shaderPath")))
            if not isinstance(shader.get("halfRes"), bool):
                _err(errors, f"{prefix}.ultimateShader.halfRes must be boolean")
            if not _is_number(shader.get("intensity")) or shader.get("intensity") <= 0:
                _err(errors, f"{prefix}.ultimateShader.intensity must be > 0")
        if hud is not None:
            for field in ("iconSheet", "iconAtlas", "hitSparkSheet", "hitSparkAtlas"):
                asset_urls.append((f"hud.{field}", hud.get(field)))
            if not _text(hud.get("iconKey") or "").strip():
                _err(errors, f"{prefix}.hud.iconKey required")
            if not _text(hud.get("hitSparkKey") or "").strip():
                _err(errors, f"{prefix}.hud.hitSparkKey required")
            if not COLOR_RE.fullmatch(_text(hud.get("accentColor") or "")):
                _err(errors, f"{prefix}.hud.accentColor must be #RRGGBB")
        if combat is not None:
            if _text(combat.get("hitboxType")) not in HITBOXES:
                _err(errors, f"{prefix}.combat.hitboxType invalid")
            if not _is_number(combat.get("range")) or combat.get("range") <= 0:
                _err(errors, f"{prefix}.combat.range must be > 0")
            if not _is_number(combat.get("radius")) or combat.get("radius") <= 0:
                _err(errors, f"{prefix}.combat.radius must be > 0")
            if not _is_number(combat.get("damagePerTick")) or combat.get("damagePerTick") < 0:
                _err(errors, f"{prefix}.combat.damagePerTick must be >= 0")
            tick = combat.get("tickIntervalMs")
            if not _is_int(tick) or tick < 50:
                _err(errors, f"{prefix}.combat.tickIntervalMs must be integer >= 50")

        resolved: dict[str, Path] = {}
        for field, url in asset_urls:
            try:
                path = asset_url_to_fs(sandbox_root, url)
                folder = FOLDERS.get(field, "sprites")
                if not url.startswith(f"/assets/{folder}/") or url.count("/") != 3:
                    raise PathSafetyError(f"expected a file under /assets/{folder}/")
                resolved[field] = path
            except PathSafetyError as exc:
                _err(errors, f"{prefix}.{field}: {exc}")

        clip_path = resolved.get("animation.clip")
        if clip_path is not None:
            if clip_path.suffix.lower() != ".glb":
                _err(errors, f"{prefix}.animation.clip must be .glb")
            elif not clip_path.is_file():
                _err(errors, f"missing animation clip: {clip_path}")
            else:
                seconds = duration / 1000 if _is_int(duration) and 200 <= duration <= 30000 else None
                errors.extend(inspect_glb(clip_path, seconds))

        shader_path = resolved.get("ultimateShader.shaderPath")
        if shader_path is not None:
            if shader_path.suffix.lower() != ".glsl":
                _err(errors, f"{prefix}.ultimateShader.shaderPath must be .glsl")
            elif not shader_path.is_file():
                _err(errors, f"missing shader: {shader_path}")
            else:
                try:
                    errors.extend(inspect_shader(shader_path))
                except (OSError, ValueError) as exc:
                    errors.append(f"{shader_path.name}: {exc}")

        for field, expected_suffix, kind in (
            ("hud.iconSheet", ".png", "png"),
            ("hud.hitSparkSheet", ".png", "png"),
            ("hud.iconAtlas", ".json", "atlas"),
            ("hud.hitSparkAtlas", ".json", "atlas"),
        ):
            path = resolved.get(field)
            if path is None:
                continue
            if path.suffix.lower() != expected_suffix:
                _err(errors, f"{prefix}.{field} must be {expected_suffix}")
            elif not path.is_file():
                _err(errors, f"missing asset: {path}")
            elif kind == "png":
                errors.extend(inspect_png(path, (256, 64)))
            else:
                kind = "icon" if field == "hud.iconAtlas" else "hitSpark"
                errors.extend(inspect_atlas(path, {_text(hud.get(kind + "Key"))}, hud.get(kind + "Sheet")))

        vfx_path = resolved.get("vfx.path")
        if vfx_path is not None:
            if vfx_path.suffix != ".efkefc":
                _err(errors, f"{prefix}.vfx.path must be .efkefc")
            else:
                try:
                    inspect_vfx(vfx_path, ability, errors, warnings, status)
                except (ValueError, OSError) as exc:
                    errors.append(f"{prefix}.vfx: {exc}")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings, "status": status}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate HexGenie AbilityManifest and baked assets")
    parser.add_argument("--sandbox-root", default=str(SANDBOX_ROOT))
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        sandbox_root = reject_cli_path(args.sandbox_root, SANDBOX_ROOT, must_exist=True)
        manifest_path = (
            reject_cli_path(args.manifest, sandbox_root, must_exist=True)
            if args.manifest
            else asset_url_to_fs(sandbox_root, "/assets/manifests/abilities.json")
        )
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        result = validate_manifest(manifest, sandbox_root)
    except (ValueError, OSError) as exc:
        sys.stderr.write(f"validate_manifest failed: {exc}\n")
        return 2

    if args.json:
        sys.stdout.write(json.dumps(result, indent=2) + "\n")
    else:
        sys.stdout.write(("PASS" if result["valid"] else "FAIL") + "\n")
        for warning in result["warnings"]:
            sys.stdout.write(f"WARN {warning}\n")
        for error in result["errors"]:
            sys.stderr.write(f"ERROR {error}\n")
        for record in result["status"].get("vfx", []):
            sys.stdout.write(
                f"VFX {record['ability_id']}: binary={record['binary_present']} "
                f"sidecar={record['sidecar_present']} status={record['vfx_binary_status']}\n"
            )
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Validate assets/manifests/abilities.json against docs/ABILITY_SCHEMA.md."""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from pathlib import Path

from PIL import Image

PIPELINE_DIR = Path(__file__).resolve().parent
SANDBOX_ROOT = PIPELINE_DIR.parent
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from path_safety import PathSafetyError, asset_url_to_fs, reject_cli_path, validate_asset_url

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
SHADER_UNIFORMS = ("uTime", "uResolution", "uIntensity", "uOrigin", "uProgress", "uColor")
GLB_MAGIC = 0x46546C67


def _err(errors: list[str], message: str) -> None:
    errors.append(message)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def inspect_glb(path: Path) -> list[str]:
    problems: list[str] = []
    data = path.read_bytes()
    if len(data) < 20:
        return [f"{path.name}: GLB too small"]
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != GLB_MAGIC:
        problems.append(f"{path.name}: bad glTF magic")
    if version != 2:
        problems.append(f"{path.name}: glTF version {version} != 2")
    if length != len(data):
        problems.append(f"{path.name}: header length {length} != file size {len(data)}")
    if len(data) >= 20:
        json_len, json_type = struct.unpack_from("<II", data, 12)
        if json_type != 0x4E4F534A:
            problems.append(f"{path.name}: missing JSON chunk")
        json_start = 20
        json_end = json_start + json_len
        if json_end > len(data):
            problems.append(f"{path.name}: JSON chunk overruns file")
        else:
            try:
                gltf = json.loads(data[json_start:json_end].decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                problems.append(f"{path.name}: JSON chunk invalid ({exc})")
                gltf = None
            if isinstance(gltf, dict):
                for key in ("nodes", "scenes", "animations", "accessors", "bufferViews", "buffers"):
                    if key not in gltf:
                        problems.append(f"{path.name}: missing glTF.{key}")
                names = [node.get("name") for node in gltf.get("nodes") or []]
                for bone in ("Root", "Hips", "Spine", "Chest", "Head", "LeftHand", "RightHand"):
                    if bone not in names:
                        problems.append(f"{path.name}: missing bone node {bone}")
    return problems


def inspect_png(path: Path, expected: tuple[int, int] | None = None) -> list[str]:
    problems: list[str] = []
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        return [f"{path.name}: not a PNG"]
    with Image.open(path) as image:
        image.load()
        if expected and image.size != expected:
            problems.append(f"{path.name}: size {image.size} != {expected}")
        if image.mode not in {"RGBA", "RGB", "P"}:
            problems.append(f"{path.name}: unexpected mode {image.mode}")
    return problems


def inspect_atlas(path: Path, required_keys: set[str]) -> list[str]:
    problems: list[str] = []
    try:
        atlas = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"{path.name}: invalid JSON ({exc})"]
    frames = atlas.get("frames") if isinstance(atlas, dict) else None
    if not isinstance(frames, dict):
        return [f"{path.name}: missing frames object"]
    meta = atlas.get("meta") if isinstance(atlas.get("meta"), dict) else {}
    size = meta.get("size") if isinstance(meta.get("size"), dict) else {}
    for key in sorted(required_keys):
        entry = frames.get(key)
        if not isinstance(entry, dict) or not isinstance(entry.get("frame"), dict):
            problems.append(f"{path.name}: missing sprite key {key}")
            continue
        frame = entry["frame"]
        for field in ("x", "y", "w", "h"):
            if not _is_int(frame.get(field)):
                problems.append(f"{path.name}: {key}.frame.{field} must be int")
        if size.get("w") and frame.get("x", 0) + frame.get("w", 0) > size["w"]:
            problems.append(f"{path.name}: {key} exceeds atlas width")
        if size.get("h") and frame.get("y", 0) + frame.get("h", 0) > size["h"]:
            problems.append(f"{path.name}: {key} exceeds atlas height")
    return problems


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
        if metadata.get("escalationTiers") != [1, 2, 3, 4]:
            _err(errors, "metadata.escalationTiers must be [1, 2, 3, 4]")

    abilities = manifest.get("abilities")
    if not isinstance(abilities, list) or not abilities:
        return {"valid": False, "errors": errors + ["abilities must be a non-empty array"], "warnings": warnings, "status": status}

    seen_ids: set[str] = set()
    seen_hotkeys: set[str] = set()
    icon_keys: set[str] = set()
    spark_keys: set[str] = set()

    for idx, ability in enumerate(abilities):
        prefix = f"abilities[{idx}]"
        if not isinstance(ability, dict):
            _err(errors, f"{prefix} must be an object")
            continue
        ability_id = str(ability.get("id") or "")
        if not ABILITY_ID_RE.match(ability_id):
            _err(errors, f"{prefix}.id invalid: {ability_id}")
        elif ability_id in seen_ids:
            _err(errors, f"duplicate ability id: {ability_id}")
        else:
            seen_ids.add(ability_id)

        name = ability.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 80:
            _err(errors, f"{prefix}.name must be non-empty and <= 80 chars")
        if ability.get("tier") not in (1, 2, 3, 4):
            _err(errors, f"{prefix}.tier must be 1..4")
        hotkey = str(ability.get("hotkey") or "")
        if not HOTKEY_RE.match(hotkey):
            _err(errors, f"{prefix}.hotkey must be 1-9")
        elif hotkey in seen_hotkeys:
            _err(errors, f"duplicate hotkey: {hotkey}")
        else:
            seen_hotkeys.add(hotkey)
        gesture = str(ability.get("gesture") or "")
        if not GESTURE_RE.match(gesture):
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
        if animation:
            clip = animation.get("clip")
            asset_urls.append(("animation.clip", clip))
            blend = animation.get("blendInMs")
            if not _is_int(blend) or blend < 0 or blend > 2000:
                _err(errors, f"{prefix}.animation.blendInMs must be integer 0..2000")
            if not isinstance(animation.get("loop"), bool):
                _err(errors, f"{prefix}.animation.loop must be boolean")
        if vfx:
            if vfx.get("type") != "effekseer":
                _err(errors, f"{prefix}.vfx.type must be effekseer")
            asset_urls.append(("vfx.path", vfx.get("path")))
            if not _is_number(vfx.get("scale")) or float(vfx.get("scale")) <= 0:
                _err(errors, f"{prefix}.vfx.scale must be > 0")
            if vfx.get("attachBone") not in BONES:
                _err(errors, f"{prefix}.vfx.attachBone invalid")
            if not COLOR_RE.match(str(vfx.get("fallbackColor") or "")):
                _err(errors, f"{prefix}.vfx.fallbackColor must be #RRGGBB")
            if not str(vfx.get("fallbackKind") or "").strip():
                _err(errors, f"{prefix}.vfx.fallbackKind required")
        if shader:
            if not isinstance(shader.get("enabled"), bool):
                _err(errors, f"{prefix}.ultimateShader.enabled must be boolean")
            if not str(shader.get("shaderId") or "").strip():
                _err(errors, f"{prefix}.ultimateShader.shaderId required")
            asset_urls.append(("ultimateShader.shaderPath", shader.get("shaderPath")))
            if not isinstance(shader.get("halfRes"), bool):
                _err(errors, f"{prefix}.ultimateShader.halfRes must be boolean")
            if not _is_number(shader.get("intensity")) or float(shader.get("intensity")) <= 0:
                _err(errors, f"{prefix}.ultimateShader.intensity must be > 0")
        if hud:
            for field in ("iconSheet", "iconAtlas", "hitSparkSheet", "hitSparkAtlas"):
                asset_urls.append((f"hud.{field}", hud.get(field)))
            if not str(hud.get("iconKey") or "").strip():
                _err(errors, f"{prefix}.hud.iconKey required")
            else:
                icon_keys.add(str(hud.get("iconKey")))
            if not str(hud.get("hitSparkKey") or "").strip():
                _err(errors, f"{prefix}.hud.hitSparkKey required")
            else:
                spark_keys.add(str(hud.get("hitSparkKey")))
            if not COLOR_RE.match(str(hud.get("accentColor") or "")):
                _err(errors, f"{prefix}.hud.accentColor must be #RRGGBB")
        if combat:
            if combat.get("hitboxType") not in HITBOXES:
                _err(errors, f"{prefix}.combat.hitboxType invalid")
            if not _is_number(combat.get("range")) or float(combat.get("range")) <= 0:
                _err(errors, f"{prefix}.combat.range must be > 0")
            if not _is_number(combat.get("radius")) or float(combat.get("radius")) <= 0:
                _err(errors, f"{prefix}.combat.radius must be > 0")
            if not _is_number(combat.get("damagePerTick")) or float(combat.get("damagePerTick")) < 0:
                _err(errors, f"{prefix}.combat.damagePerTick must be >= 0")
            tick = combat.get("tickIntervalMs")
            if not _is_int(tick) or tick < 50:
                _err(errors, f"{prefix}.combat.tickIntervalMs must be integer >= 50")

        resolved: dict[str, Path] = {}
        for field, url in asset_urls:
            try:
                safe = validate_asset_url(str(url or ""))
                resolved[field] = asset_url_to_fs(sandbox_root, safe)
            except PathSafetyError as exc:
                _err(errors, f"{prefix}.{field}: {exc}")

        clip_path = resolved.get("animation.clip")
        if clip_path is not None:
            if clip_path.suffix.lower() != ".glb":
                _err(errors, f"{prefix}.animation.clip must be .glb")
            elif not clip_path.is_file():
                _err(errors, f"missing animation clip: {clip_path}")
            else:
                errors.extend(inspect_glb(clip_path))

        shader_path = resolved.get("ultimateShader.shaderPath")
        if shader_path is not None:
            if shader_path.suffix.lower() != ".glsl":
                _err(errors, f"{prefix}.ultimateShader.shaderPath must be .glsl")
            elif not shader_path.is_file():
                _err(errors, f"missing shader: {shader_path}")
            else:
                text = shader_path.read_text(encoding="utf-8")
                for uniform in SHADER_UNIFORMS:
                    if f"uniform" not in text or uniform not in text:
                        _err(errors, f"{shader_path.name}: missing uniform {uniform}")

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

        vfx_path = resolved.get("vfx.path")
        if vfx_path is not None:
            if vfx_path.suffix.lower() != ".efkefc":
                _err(errors, f"{prefix}.vfx.path must be .efkefc")
            sidecar = vfx_path.with_name(vfx_path.name + ".meta.json")
            binary_present = vfx_path.is_file()
            sidecar_present = sidecar.is_file()
            record = {
                "ability_id": ability_id,
                "binary_present": binary_present,
                "sidecar_present": sidecar_present,
                "binary_status": "present" if binary_present else "awaiting_pinned_effekseer_cli",
            }
            status["vfx"].append(record)
            if not binary_present and not sidecar_present:
                _err(errors, f"missing VFX binary and sidecar for {ability_id}")
            elif not binary_present:
                warnings.append(
                    f"{ability_id}: .efkefc binary absent; sidecar records awaiting_pinned_effekseer_cli"
                )

    icon_atlas = sandbox_root / "assets" / "sprites" / "ability_icons.json"
    spark_atlas = sandbox_root / "assets" / "sprites" / "hit_sparks.json"
    if icon_atlas.is_file():
        errors.extend(inspect_atlas(icon_atlas, icon_keys))
    if spark_atlas.is_file():
        errors.extend(inspect_atlas(spark_atlas, spark_keys))

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings, "status": status}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate HexGenie AbilityManifest and baked assets")
    parser.add_argument("--sandbox-root", default=str(SANDBOX_ROOT))
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        sandbox_root = Path(args.sandbox_root).resolve()
        manifest_path = (
            reject_cli_path(args.manifest, sandbox_root, must_exist=True)
            if args.manifest
            else sandbox_root / "assets" / "manifests" / "abilities.json"
        )
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        result = validate_manifest(manifest, sandbox_root)
    except (PathSafetyError, OSError, json.JSONDecodeError) as exc:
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
                f"sidecar={record['sidecar_present']} status={record['binary_status']}\n"
            )
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

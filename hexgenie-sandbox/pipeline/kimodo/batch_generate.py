#!/usr/bin/env python3
"""Bake starter ability animation clips.

Default and supported production path is the deterministic procedural glTF
baker. `--backend kimodo` stays on HOLD unless an explicit sandbox override
and a local pinned manifest are both present. This script never downloads
Kimodo weights, adapters, or packages.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parents[1]
SANDBOX_ROOT = PIPELINE_DIR.parent
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from path_safety import PathSafetyError, ensure_parent_dir, reject_cli_path, safe_write_path
from vram_guard import VramBudgetError, VramGuard
from kimodo.gltf_bake import bake_glb, clip_tracks_for

HOLD_MESSAGE = (
    "HOLD: nvidia/Kimodo-SOMA-RP and ubaada/kimodo-qwen-adapter are blocked "
    "until sandbox audit + D13 license clearance. Refusing --backend kimodo. "
    "Use --backend procedural or --bake-procedural. No downloads were attempted."
)

CLIP_JOBS = (
    ("street_shockwave_slam", "street_shockwave_slam.glb", 1200),
    ("elemental_fireball", "elemental_fireball.glb", 1600),
    ("cosmic_flight_dash", "cosmic_flight_dash.glb", 2200),
    ("kaiju_atomic_beam", "titan_beam_charge.glb", 3200),
)


class KimodoHoldError(RuntimeError):
    """Raised when the Kimodo backend is requested without a cleared sandbox pin."""


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"JSON object required: {path}")
    return data


def enforce_kimodo_hold(sandbox_override: bool, pinned_manifest: Path | None) -> None:
    if not sandbox_override or pinned_manifest is None:
        raise KimodoHoldError(HOLD_MESSAGE)
    if not pinned_manifest.is_file():
        raise KimodoHoldError(HOLD_MESSAGE + " Pinned manifest is missing.")
    pin = load_json(pinned_manifest)
    required = ("kimodo_commit", "adapter_commit", "weights_sha256")
    missing = [key for key in required if not str(pin.get(key) or "").strip()]
    if missing:
        raise KimodoHoldError(
            "HOLD: pinned manifest is incomplete (" + ", ".join(missing) + "). No downloads were attempted."
        )
    raise KimodoHoldError(
        "HOLD: sandbox override and pinned manifest were supplied, but Kimodo "
        "code review is still NOT_RUN and D13 clearance is NOT_GRANTED. "
        "Refusing to import or execute Kimodo. No downloads were attempted."
    )


def bake_procedural(output_dir: Path, required_mib: int = 0) -> list[Path]:
    guard = VramGuard()
    try:
        guard.require_budget(required_mib)
    finally:
        guard.close()

    written: list[Path] = []
    output_dir.mkdir(parents=True, exist_ok=True)
    for _ability_id, filename, duration_ms in CLIP_JOBS:
        stem = Path(filename).stem
        duration_sec = duration_ms / 1000.0
        payload = bake_glb(stem, duration_sec, clip_tracks_for(stem, duration_sec))
        dest = safe_write_path(output_dir, filename)
        ensure_parent_dir(dest)
        dest.write_bytes(payload)
        written.append(dest)
    return written


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="HexGenie ability animation baker")
    parser.add_argument("--backend", choices=("procedural", "kimodo"), default="procedural")
    parser.add_argument("--bake-procedural", action="store_true", help="Alias for --backend procedural")
    parser.add_argument("--sandbox-override", action="store_true")
    parser.add_argument("--pinned-manifest", default=None)
    parser.add_argument("--output-dir", default=str(SANDBOX_ROOT / "assets" / "animations"))
    parser.add_argument("--required-mib", type=int, default=0)
    parser.add_argument("--prompts", default=str(Path(__file__).resolve().parent / "prompts.json"))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        prompts_path = reject_cli_path(args.prompts, SANDBOX_ROOT, must_exist=True)
        prompts = load_json(prompts_path)
        clips = prompts.get("clips")
        if not isinstance(clips, list) or len(clips) != len(CLIP_JOBS):
            raise ValueError("expected one prompt per starter clip")
        for clip, job in zip(clips, CLIP_JOBS):
            fields = ("ability_id", "clip_file", "duration_ms")
            if not isinstance(clip, dict) or tuple(clip.get(k) for k in fields) != job:
                raise ValueError(f"invalid prompt binding for {job[0]}")
        output_dir = reject_cli_path(args.output_dir, SANDBOX_ROOT)
        pinned = None
        if args.pinned_manifest:
            pinned = reject_cli_path(args.pinned_manifest, SANDBOX_ROOT, must_exist=False)
        if args.backend == "kimodo":
            enforce_kimodo_hold(bool(args.sandbox_override), pinned)
        written = bake_procedural(output_dir, required_mib=args.required_mib)
    except KimodoHoldError as exc:
        sys.stderr.write(str(exc) + "\n")
        return 4
    except (PathSafetyError, VramBudgetError, ValueError, OSError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"batch_generate failed: {exc}\n")
        return 2
    sys.stdout.write(json.dumps({"ok": True, "backend": "procedural", "written": [str(p) for p in written]}) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

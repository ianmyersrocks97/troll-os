#!/usr/bin/env python3
"""Deterministic local OpenFX sprite baker using Pillow."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

PIPELINE_DIR = Path(__file__).resolve().parents[1]
SANDBOX_ROOT = PIPELINE_DIR.parent
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from path_safety import PathSafetyError, ensure_parent_dir, reject_cli_path, safe_write_path

TILE = 64
SHEET_W = 256
SHEET_H = 64

ICON_KEYS = ("shockwave_slam_01", "elemental_fireball_01", "cosmic_dash_01", "atomic_beam_01")
SPARK_KEYS = ("impact_street_01", "impact_fire_01", "impact_cosmic_01", "impact_kaiju_01")


def _new_tile(bg: tuple[int, int, int, int]) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGBA", (TILE, TILE), bg)
    return image, ImageDraw.Draw(image)


def draw_icon_shockwave() -> Image.Image:
    image, draw = _new_tile((28, 18, 8, 255))
    draw.rectangle((2, 2, 61, 61), outline=(245, 158, 11, 255))
    draw.ellipse((10, 28, 54, 54), outline=(251, 191, 36, 255), width=3)
    draw.ellipse((20, 34, 44, 50), outline=(253, 230, 138, 255), width=2)
    draw.polygon([(32, 8), (40, 26), (24, 26)], fill=(245, 158, 11, 255))
    draw.rectangle((28, 24, 36, 40), fill=(180, 83, 9, 255))
    return image


def draw_icon_fireball() -> Image.Image:
    image, draw = _new_tile((36, 10, 6, 255))
    draw.rectangle((2, 2, 61, 61), outline=(255, 87, 34, 255))
    draw.ellipse((14, 16, 50, 52), fill=(234, 88, 12, 255))
    draw.ellipse((22, 24, 42, 44), fill=(253, 224, 71, 255))
    draw.polygon([(32, 6), (38, 20), (26, 20)], fill=(254, 215, 170, 255))
    draw.polygon([(48, 18), (58, 22), (46, 28)], fill=(251, 146, 60, 255))
    return image


def draw_icon_cosmic() -> Image.Image:
    image, draw = _new_tile((6, 16, 32, 255))
    draw.rectangle((2, 2, 61, 61), outline=(56, 189, 248, 255))
    draw.polygon([(8, 40), (40, 18), (56, 24), (22, 48)], fill=(14, 165, 233, 255))
    draw.polygon([(18, 36), (44, 20), (50, 24), (24, 40)], fill=(224, 242, 254, 255))
    draw.ellipse((42, 12, 54, 24), fill=(125, 211, 252, 255))
    draw.line((10, 50, 28, 44), fill=(186, 230, 253, 255), width=2)
    return image


def draw_icon_beam() -> Image.Image:
    image, draw = _new_tile((18, 8, 32, 255))
    draw.rectangle((2, 2, 61, 61), outline=(168, 85, 247, 255))
    draw.rectangle((28, 8, 36, 56), fill=(216, 180, 254, 255))
    draw.rectangle((30, 8, 34, 56), fill=(255, 255, 255, 255))
    draw.polygon([(32, 4), (44, 16), (20, 16)], fill=(192, 132, 252, 255))
    draw.ellipse((22, 46, 42, 58), outline=(168, 85, 247, 255), width=2)
    return image


def draw_spark_street() -> Image.Image:
    image, draw = _new_tile((0, 0, 0, 0))
    cx, cy = 32, 32
    for i, reach in enumerate((26, 18, 26, 18, 26, 18, 26, 18)):
        ang = i * math.pi / 4
        dx = int(round(reach * math.cos(ang)))
        dy = int(round(reach * math.sin(ang)))
        draw.line((cx, cy, cx + dx, cy + dy), fill=(245, 158, 11, 255), width=3)
    draw.ellipse((24, 24, 40, 40), fill=(253, 230, 138, 255))
    return image


def draw_spark_fire() -> Image.Image:
    image, draw = _new_tile((0, 0, 0, 0))
    draw.ellipse((12, 14, 52, 54), fill=(234, 88, 12, 220))
    draw.ellipse((20, 22, 44, 46), fill=(253, 224, 71, 255))
    draw.polygon([(32, 6), (40, 22), (24, 22)], fill=(254, 215, 170, 255))
    draw.polygon([(10, 30), (22, 26), (20, 38)], fill=(251, 146, 60, 255))
    draw.polygon([(54, 30), (42, 26), (44, 38)], fill=(251, 146, 60, 255))
    return image


def draw_spark_cosmic() -> Image.Image:
    image, draw = _new_tile((0, 0, 0, 0))
    draw.regular_polygon((32, 32, 24), 4, rotation=45, fill=(56, 189, 248, 230))
    draw.regular_polygon((32, 32, 12), 4, rotation=0, fill=(224, 242, 254, 255))
    draw.line((6, 32, 58, 32), fill=(125, 211, 252, 255), width=2)
    draw.line((32, 6, 32, 58), fill=(125, 211, 252, 255), width=2)
    return image


def draw_spark_kaiju() -> Image.Image:
    image, draw = _new_tile((0, 0, 0, 0))
    draw.ellipse((8, 8, 56, 56), outline=(168, 85, 247, 255), width=3)
    draw.ellipse((18, 18, 46, 46), outline=(216, 180, 254, 255), width=2)
    draw.rectangle((29, 4, 35, 60), fill=(255, 255, 255, 255))
    draw.rectangle((4, 29, 60, 35), fill=(192, 132, 252, 255))
    return image


ICON_DRAWERS = (draw_icon_shockwave, draw_icon_fireball, draw_icon_cosmic, draw_icon_beam)
SPARK_DRAWERS = (draw_spark_street, draw_spark_fire, draw_spark_cosmic, draw_spark_kaiju)


def _sheet(drawers) -> Image.Image:
    sheet = Image.new("RGBA", (SHEET_W, SHEET_H), (0, 0, 0, 0))
    for index, drawer in enumerate(drawers):
        sheet.paste(drawer(), (index * TILE, 0))
    return sheet


def _atlas(image_url: str, keys: tuple[str, ...]) -> dict:
    frames = {}
    for index, key in enumerate(keys):
        frames[key] = {
            "frame": {"x": index * TILE, "y": 0, "w": TILE, "h": TILE},
            "pivot": {"x": 0.5, "y": 0.5},
        }
    return {
        "meta": {
            "image": image_url,
            "size": {"w": SHEET_W, "h": SHEET_H},
            "format": "RGBA8888",
            "generator": "hexgenie-openfx-local",
        },
        "frames": frames,
    }


def export_sprites(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    jobs = (
        ("ability_icons.png", "ability_icons.json", "/assets/sprites/ability_icons.png", ICON_KEYS, ICON_DRAWERS),
        ("hit_sparks.png", "hit_sparks.json", "/assets/sprites/hit_sparks.png", SPARK_KEYS, SPARK_DRAWERS),
    )
    for png_name, json_name, image_url, keys, drawers in jobs:
        png_path = safe_write_path(output_dir, png_name)
        json_path = safe_write_path(output_dir, json_name)
        ensure_parent_dir(png_path)
        _sheet(drawers).save(png_path, format="PNG", optimize=False)
        json_path.write_text(json.dumps(_atlas(image_url, keys), indent=2) + "\n", encoding="utf-8")
        written.extend([png_path, json_path])
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bake OpenFX sprite sheets and atlases")
    parser.add_argument("--output-dir", default=str(SANDBOX_ROOT / "assets" / "sprites"))
    args = parser.parse_args(argv)
    try:
        output_dir = reject_cli_path(args.output_dir, SANDBOX_ROOT)
        written = export_sprites(output_dir)
    except (PathSafetyError, OSError, ValueError) as exc:
        sys.stderr.write(f"export_sprites failed: {exc}\n")
        return 2
    sys.stdout.write(json.dumps({"ok": True, "written": [str(p) for p in written]}) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

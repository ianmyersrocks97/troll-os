"""Draw the Troll OS wallpaper, login logo and icon from Trollie's own symbol frames in this repository.

  python make_art.py     # needs Pillow; run only when the art changes, then commit the PNG files
"""
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
SHARE = HERE / "overlay/usr/share"
FORMS = HERE.parents[2] / "scaffold/interface/genesis/genie-forms.json"
INK = {c: i / 9 for i, c in enumerate(" .:-=+*#%@")}
VIOLET, GOLD, NIGHT = (178, 120, 255), (255, 205, 120), (13, 9, 24)


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def figure(draw, rows, x, y, cell, font):
    """One symbol per cell. Light symbols are violet, the densest are gold."""
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            if ch != " ":
                t = INK.get(ch, 0.5)
                ink = mix(mix(NIGHT, VIOLET, 0.35 + t * 0.65), GOLD, max(0, t - 0.7) * 2)
                draw.text((x + c * cell, y + r * cell * 1.8), ch, font=font, fill=ink)


def crop(rows):
    rows = [r for r in rows if r.strip()]
    left = min(len(r) - len(r.lstrip()) for r in rows)
    return [r[left:].rstrip() for r in rows]


def main():
    forms = json.loads(FORMS.read_text("utf8"))
    rows = crop(next(f for f in forms if f["id"] == "genie-joy")["frames"][0])
    wide = max(map(len, rows))
    rnd = random.Random(27)

    wall = Image.new("RGB", (1920, 1080), NIGHT)
    d = ImageDraw.Draw(wall)
    font = ImageFont.load_default(15)
    for y in range(0, 1080, 20):
        for x in range(0, 1920, 12):
            if rnd.random() < 0.10 + 0.25 * y / 1080:
                d.text((x, y), rnd.choice(".:-=+*"), font=font, fill=mix(NIGHT, VIOLET, 0.06 + 0.16 * y / 1080))
    cell = 10
    figure(d, rows, 960 - wide * cell // 2, 540 - int(len(rows) * cell * 0.9), cell, ImageFont.load_default(17))
    wall.quantize(48, dither=Image.Dither.NONE).save(SHARE / "troll-os/wallpaper.png", optimize=True)

    icon = Image.new("RGBA", (256, 256), NIGHT + (255,))
    small = 240 / max(wide, len(rows) * 1.8)
    figure(ImageDraw.Draw(icon), rows, 128 - wide * small / 2, 128 - len(rows) * small * 0.9, small,
           ImageFont.load_default(small * 2.4))
    icon.save(SHARE / "icons/hicolor/256x256/apps/troll-os.png", optimize=True)

    logo = Image.new("RGBA", (300, 64), (0, 0, 0, 0))
    logo.alpha_composite(icon.resize((60, 60), Image.LANCZOS), (2, 2))
    ImageDraw.Draw(logo).text((76, 10), "Troll OS", font=ImageFont.load_default(40), fill=(240, 232, 255))
    logo.save(SHARE / "troll-os/login-logo.png", optimize=True)


if __name__ == "__main__":
    main()

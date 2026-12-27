"""Local image capabilities. Originals are read-only. Generated graphics use named procedural templates."""
from __future__ import annotations

import math
import random
import re
import xml.etree.ElementTree as ET

from .core import confined
from .media_base import checkpoint, digest, items, number, read_json, rights, source, target, text, tools, write_json

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    241: (("catalog photographs", "organize photos", "make a photo contact sheet"),
          "Index 1–12 local PNG, JPEG or WebP stills with supplied tags and dimensions. Exports a PNG contact sheet and JSON catalog."),
    242: (("resize a photo", "crop and rotate an image", "resize my image"),
          "One PNG, JPEG or WebP still up to 20 megapixels. Crop, rotate by quarter-turns, then optionally resize to 16–4096 px. PNG output."),
    243: (("convert images", "batch convert photos", "convert pictures to png"),
          "Batch of 1–12 PNG, JPEG or WebP stills, up to 16 MiB and 20 megapixels each. Choose one of those output formats. JPEG flattens transparency onto white."),
    244: (("adjust photo colors", "brighten my image", "correct image contrast"),
          "One local still up to 20 megapixels. Brightness, contrast and saturation factors from 0 to 4. Exports an 8-bit PNG with alpha."),
    245: (("develop a raw photo", "demosaic bayer data"), "Headerless 16-bit little-endian RGGB sensor data with an explicit profile."),
    246: (("correct lens distortion", "correct photo perspective"), "Supplied radial and perspective coefficients, with no automatic camera calibration."),
    247: (("remove image background", "segment foreground", "cut out a photo"), "Color-distance segmentation for near-solid backgrounds."),
    248: (("restore a damaged photo", "repair photo scratches"), "Repairs marked defects from neighboring pixels and produces a comparison sheet."),
    249: (("upscale an image", "learned image enlargement"), "CPU 2× subpixel regression learned from the supplied image, no pretrained detail synthesis."),
    250: (("design a vector logo", "make svg icons", "create an icon set"), "Editable SVG geometry for a choice of geometric symbols."),
    251: (("draw a digital illustration", "illustrate a landscape"), "Layered procedural scenery and flower studies. Artistic review remains manual."),
    252: (("design a poster", "make a print layout"), "One headline, one local photograph and a configurable bleed."),
    253: (("generate an image from text", "paint a rose from a prompt"), "Seeded graphic illustrations of flowers, hills or a city with named colors. No diffusion model."),
    254: (("inpaint a masked image", "fill a photo mask from a prompt"), "Seeded texture synthesis for spots and stripes inside an explicit mask."),
    255: (("stitch a panorama", "join overlapping photos"), "Horizontal translations between two aligned photographs of equal height."),
    256: (("describe an image", "write alt text", "make an accessible image description"), "Grounds color, foreground coverage and placement. Subject names must be supplied."),
    257: (("style product photos", "make consistent product pictures"), "A fixed product canvas, margin and background. Review the contact sheet for artistic fit."),
    258: (("make character color variations", "recolor character references"), "Palette studies preserve the reference silhouette, pose and alpha."),
    259: (("make a brand kit", "build brand assets"), "Vector mark, color tokens and a print-ready raster layout from a rights-confirmed brief."),
    260: (("build an image pipeline", "repeat an image workflow"), "CPU-only versioned image recipe with deterministic replay and dimensions, contrast and clipping checks."),
}

IMAGE_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}
COLORS = {"blue": "#1979cf", "purple": "#8650b1", "green": "#177b65", "red": "#cc3544",
          "gold": "#e6a530", "orange": "#e57635", "pink": "#e55b99", "black": "#172239", "white": "#faf9ed"}


def color(value):
    value = text(value, 12).lower()
    value = COLORS.get(value, value)
    if not re.fullmatch("#[0-9a-f]{6}", value):
        raise ValueError("Use a named palette color or a six-digit hex color.")
    return value


def size(value):
    w, h = items(value, 2, 2)
    return tuple(number(v, 16, 4096, integer=True) for v in (w, h))


def load(root, name, *, pixels=20_000_000):
    from PIL import Image, ImageOps
    path = source(root, name, IMAGE_FORMATS, 16 << 20)
    with Image.open(path, formats=("PNG", "JPEG", "WEBP")) as im:
        if im.width * im.height > pixels or max(im.size) > 12000 or getattr(im, "is_animated", False):
            raise ValueError("Use a single still image within the local pixel limit.")
        result = ImageOps.exif_transpose(im).convert("RGBA")
        result.info.clear()
        return result


def save(root, name, image):
    path = target(root, name)
    fmt = IMAGE_FORMATS[path.suffix]
    if fmt == "JPEG":
        flat = image.convert("RGBA")
        canvas = flat.convert("RGB")
        canvas.paste("white", (0, 0, *image.size), flat.getchannel("A").point(lambda a: 255 - a))
        image = canvas
    with path.open("xb") as stream:
        image.save(stream, format=fmt, **({"quality": 94} if fmt != "PNG" else {}))
    return name


def sheet(images, cell=(192, 136)):
    from PIL import Image, ImageOps
    cols = min(len(images), 4)
    w, h = cell
    output = Image.new("RGB", (cols * w, math.ceil(len(images) / cols) * h), "#e5e8e9")
    for i, im in enumerate(images):
        cell_im = ImageOps.contain(im.convert("RGBA"), (w - 8, h - 8))
        output.paste(cell_im, (i % cols * w + (w - cell_im.width) // 2, i // cols * h + (h - cell_im.height) // 2), cell_im)
    return output


def fitted(img, canvas, margin, bg):
    from PIL import Image, ImageOps
    w, h = canvas
    margin = number(margin, 0, min(canvas) // 3, integer=True)
    result = Image.new("RGB", (w, h), color(bg))
    inset = ImageOps.contain(img, (w - margin * 2, h - margin * 2))
    result.paste(inset, ((w - inset.width) // 2, (h - inset.height) // 2), inset)
    return result


def _batch(n, data, root):
    from PIL import Image
    paths = items(data.get("images"))
    files, thumbs, catalog = [], [], []
    tags = data.get("tags", {})
    if not isinstance(tags, dict):
        raise ValueError("Tags must be grouped by image name.")
    suffix = {"png": "png", "webp": "webp", "jpeg": "jpg"}.get(data.get("format", "png"))
    if not suffix:
        raise ValueError("Use PNG, WebP or JPEG.")
    for i, path in enumerate(paths):
        im = load(root, path)
        if n == 241:
            row_tags = [text(tag, 48) for tag in items(tags.get(path, []), 0, 32)]
            catalog.append({"source": path, "dimensions": list(im.size), "tags": row_tags, "sha256": digest(source(root, path))})
        elif n == 243:
            files.append(save(root, f"converted-{i + 1}.{suffix}", im))
        else:
            im = fitted(im, size(data.get("size")), data.get("margin", 8), data.get("background", "white"))
            files.append(save(root, f"product-{i + 1}.png", im))
        if n != 243:
            im.thumbnail((192, 136), Image.Resampling.LANCZOS)
            thumbs.append(im)
    if n != 243:
        files.append(save(root, "contact-sheet.png", sheet(thumbs)))
    if n == 241:
        catalog_file = target(root, "catalog.json")
        write_json(catalog_file, catalog)
        files.append(catalog_file.name)
        requested = data.get("find")
        return {"files": files, "matches": [row["source"] for row in catalog if requested is None or requested in row["tags"]]}
    return {"files": files}


def _develop(data, root):
    import numpy as np
    from PIL import Image
    from scipy.ndimage import convolve
    w, h = size(data.get("size"))
    if w % 2 or h % 2 or w * h > 6_000_000:
        raise ValueError("RGGB requires even dimensions up to six megapixels.")
    raw = source(root, data.get("image"), (".raw", ".rggb"))
    if raw.stat().st_size != 2 * w * h:
        raise ValueError("Bayer sensor dimensions do not match the source.")
    black = number(data.get("black", 0), 0, 65534)
    white = number(data.get("white", 65535), black + 1, 65535)
    gains = [number(g, .1, 8) for g in items(data.get("gains", [1, 1, 1]), 3, 3)]
    sensor = (np.fromfile(raw, dtype="<u2").reshape(h, w).astype(np.float32) - black) / (white - black)
    kernel = np.outer([1, 2, 1], [1, 2, 1])
    channels = []
    for gain, offsets in zip(gains, [((0, 0),), ((0, 1), (1, 0)), ((1, 1),)]):
        checkpoint()
        mask = np.zeros_like(sensor)
        for y, x in offsets:
            mask[y::2, x::2] = 1
        linear = gain * convolve(sensor * mask, kernel) / convolve(mask, kernel)
        linear[mask != 0] = gain * sensor[mask != 0]
        channels.append(np.clip(linear, 0, 1))
    rgb = np.stack(channels, axis=-1)
    pixels = np.where(rgb <= .0031308, rgb * 12.92, 1.055 * rgb ** (1 / 2.4) - .055)
    photo = Image.fromarray(np.rint(255 * pixels).astype("uint8"))
    profile = {"sensor": "RGGB16LE", "transfer": "sRGB", "gains": gains, "black": black, "white": white,
               "clipped_channels": int(np.count_nonzero((rgb <= 0) | (rgb >= 1)))}
    write_json(target(root, "development.json"), profile)
    return {"files": [save(root, "developed.png", photo), "development.json"]}


def _correct(im, data):
    import numpy as np
    from PIL import Image
    from scipy.ndimage import map_coordinates
    k = number(data.get("radial", 0), -.6, .6)
    px, py = [number(v, -.25, .25) for v in items(data.get("perspective", [0, 0]), 2, 2)]
    if k == px == py == 0:
        raise ValueError("Supply a radial or a perspective correction.")
    w, h = im.size
    if min(w, h) < 2:
        raise ValueError("Lens correction needs at least two pixels on each axis.")
    y, x = np.ogrid[-1:1:complex(h), -1:1:complex(w)]
    scale = (1 + k * (x * x + y * y)) / (1 + px * x + py * y)
    coords = np.stack(((scale * y + 1) * (h - 1) / 2, (scale * x + 1) * (w - 1) / 2))
    source_pixels = np.asarray(im)
    corrected = [map_coordinates(source_pixels[:, :, channel], coords, order=1, mode="nearest") for channel in range(4)]
    return Image.fromarray(np.stack(corrected, axis=2))


def _upscale(im):
    """Fit four 3×3 linear predictors to a self-supervised 2× training pair from the supplied image."""
    import numpy as np
    from PIL import Image
    if min(im.size) < 12 or max(im.size) > 1024:
        raise ValueError("Choose a training image with sides of 12 to 1024 pixels.")
    rgb = np.asarray(im.convert("RGB"), dtype=np.float32) / 255
    h, w, _ = rgb.shape
    paired = rgb[:h // 2 * 2, :w // 2 * 2].reshape(h // 2, 2, w // 2, 2, 3).transpose(0, 2, 4, 1, 3)
    low = paired.mean(axis=(3, 4))

    def patches(image):
        padded = np.pad(image, ((1, 1), (1, 1), (0, 0)), mode="edge")
        return np.lib.stride_tricks.sliding_window_view(padded, (3, 3), axis=(0, 1)).reshape(-1, 9)

    features, target_pixels = patches(low), paired.reshape(-1, 4)
    holdout = np.arange(len(features)) % 7 == 0
    x, y = features[~holdout], target_pixels[~holdout]
    weights = np.linalg.solve(x.T @ x + .01 * np.eye(9), x.T @ y)
    checkpoint()
    error = features[holdout] @ weights - target_pixels[holdout]
    result = (patches(rgb) @ weights).reshape(h, w, 3, 2, 2).transpose(0, 3, 1, 4, 2).reshape(h * 2, w * 2, 3)
    enlarged = Image.fromarray(np.rint(result.clip(0, 1) * 255).astype("uint8"))
    enlarged.putalpha(im.getchannel("A").resize(enlarged.size, Image.Resampling.BILINEAR))
    return enlarged, {"kernel": weights.tolist(), "held_out_rmse": float(np.sqrt((error ** 2).mean())), "scale": 2}


def _stitch(left, right):
    import numpy as np
    from PIL import Image
    w, h = left.size
    if h != right.height or min(w, right.width) < 24:
        raise ValueError("Use aligned, equal-height frames at least 24 pixels wide.")
    a, b = np.asarray(left.convert("RGB"), dtype=np.float32), np.asarray(right.convert("RGB"), dtype=np.float32)
    rows = np.linspace(0, h - 1, min(h, 18), dtype=int)
    scores = {}
    limit = min(w, right.width)
    for overlap in range(max(8, limit // 10), limit):
        if overlap % 32 == 0:
            checkpoint()
        cols = np.linspace(0, overlap - 1, min(overlap, 24), dtype=int)
        delta = a[rows[:, None], w - overlap + cols] - b[rows[:, None], cols]
        scores[overlap] = float(np.mean(abs(delta)))
    overlap = min(scores, key=scores.get)
    error = float(np.mean(abs(a[:, -overlap:] - b[:, :overlap])))
    if error > 18 or sum(abs(s - scores[overlap]) < .01 for s in scores.values()) > 1:
        raise ValueError("No unique low-error horizontal overlap was found.")
    out = Image.new("RGB", (w + right.width - overlap, h))
    out.paste(left)
    out.paste(right, (w - overlap, 0))
    weight = np.linspace(0, 1, overlap)[None, :, None]
    seam = ((1 - weight) * a[:, -overlap:] + weight * b[:, :overlap]).round().astype("uint8")
    out.paste(Image.fromarray(seam), (w - overlap, 0))
    return out, overlap, error


def _segmentation(im, data):
    import numpy as np
    from PIL import ImageColor
    pixels = np.asarray(im.convert("RGB"), dtype=np.float32)
    key = ImageColor.getrgb(color(data.get("background", "white"))) if "background" in data else pixels[0, 0]
    distance = np.sqrt(((pixels - key) ** 2).sum(axis=2))
    return (distance > number(data.get("threshold", 34), 1, 390)) & (np.asarray(im.getchannel("A")) > 0)


def _alt(im, data):
    import numpy as np
    pixels = np.asarray(im.convert("RGB"))
    mask = _segmentation(im, data)
    subject = text(data.get("subject", "Foreground"), 64)
    if not mask.any():
        return "Uniform image with no distinct foreground at this threshold."
    row, col = np.nonzero(mask)
    x = ("left", "center", "right")[min(2, int(3 * col.mean() / im.width))]
    y = ("upper", "middle", "lower")[min(2, int(3 * row.mean() / im.height))]
    r, g, b = pixels[mask].mean(axis=0)
    tint = "neutral" if max(r, g, b) - min(r, g, b) < 20 else ("red", "green", "blue")[int(np.argmax([r, g, b]))]
    return f"{subject} in the {y} {x}, predominantly {tint}, covering about {round(mask.mean() * 100)}% of the image."


def _repair(n, im, data, root):
    import numpy as np
    from PIL import Image
    from scipy.ndimage import distance_transform_edt
    mask_image = load(root, data.get("mask"), pixels=4_000_000)
    if mask_image.size != im.size:
        raise ValueError("The mask must match the original dimensions.")
    mask = np.asarray(mask_image.convert("L")) > 127
    if not mask.any() or mask.all():
        raise ValueError("Choose a mask with a visible boundary.")
    pixels = np.array(im)
    if n == 248:
        nearest = distance_transform_edt(mask, return_distances=False, return_indices=True)
        pixels[mask] = pixels[tuple(nearest[:, mask])]
    else:
        prompt = text(data.get("prompt")).lower()
        seed = number(data.get("seed", 0), 0, 2 ** 31 - 1, integer=True)
        rng = np.random.default_rng(seed)
        offset = rng.integers(-10, 11, (2, int(mask.sum())))
        y, x = np.nonzero(mask)
        samples = pixels[(y + offset[0]) % im.height, (x + offset[1]) % im.width].astype(float)
        from PIL import ImageColor
        hue = ImageColor.getrgb(prompt_color(prompt))
        if re.search(r"\b(stripe|stripes|striped)\b", prompt):
            pattern = ((x + y + seed) % 12 < 6)
        elif re.search(r"\b(spots|dots|speckles)\b", prompt):
            pattern = rng.random(len(x)) < .38
        else:
            raise ValueError("Choose a color and a spots or stripes texture.")
        samples[:, :3] = .38 * samples[:, :3] + .62 * np.where(pattern[:, None], hue, (250, 242, 211))
        samples[:, 3] = 255
        pixels[mask] = samples.round().astype("uint8")
    result = Image.fromarray(pixels)
    return {"files": [save(root, "restored.png" if n == 248 else "inpainted.png", result),
                      save(root, "comparison.png", sheet([im, result]))]}


def prompt_color(prompt):
    words = set(re.findall("[a-z]+", prompt.lower()))
    return next((code for name, code in COLORS.items() if name in words), COLORS["blue"])


def illustration(prompt, canvas, seed, phase=0.):
    """Two editable RGBA layers. Phase is a real drawing parameter for short motion studies."""
    from PIL import Image, ImageDraw
    w, h = canvas
    rng = random.Random(seed)
    pigment = prompt_color(prompt)
    sky = Image.new("RGBA", canvas, "#e5f0ee")
    d = ImageDraw.Draw(sky)
    for y in range(h):
        if y % 128 == 0:
            checkpoint()
        t = y / h
        d.line((0, y, w, y), fill=(round(154 + 96*t), round(203 + 38*t), round(216 - 9*t), 255))
    sx, sy, r = w * (.75 - .38 * phase), h * (.28 - .07 * math.sin(phase * math.pi)), min(w, h) * .1
    d.ellipse((sx-r, sy-r, sx+r, sy+r), fill="#fff4c7")
    for i in range(9):
        x, y = (rng.randrange(w) + phase * w * .14) % w, rng.uniform(.05, .48) * h
        d.ellipse((x - w*.06, y, x + w*.08, y + h*.025), fill="#f5f1df")
    art = Image.new("RGBA", canvas)
    d = ImageDraw.Draw(art)
    words = set(re.findall("[a-z]+", prompt.lower()))
    if words & {"rose", "flower", "blossom", "garden", "flowers"}:
        cx, cy = w * (.50 + .045 * math.sin(phase * math.tau)), h * .395
        reach = min(w, h)
        d.line([(w * .5, h), (cx, cy)], fill="#1e643f", width=max(2, round(w*.022)))
        d.polygon([(cx, .85*h), (.2*w, .64*h), (.36*w, .63*h), (cx, .75*h)], fill="#23795b")
        d.polygon([(cx, .79*h), (.82*w, .58*h), (.64*w, .57*h), (cx, .68*h)], fill="#418c57")
        petals = min(32, max(5, int(next(iter(re.findall(r"\b(\d{1,2})\s+petals", prompt.lower())), 16))))
        for i in range(petals):
            a = i * 2.39996 + (seed % 12) / 10
            radius = reach * (.29 - i / petals * .21) * (.78 + .22 * math.cos(phase * math.tau))
            points = []
            for j in range(49):
                b = j * math.tau / 48
                along, across = radius * (.52 + .48 * math.cos(b)), radius * .4 * math.sin(b)
                points.append((cx + along * math.cos(a) - across * math.sin(a), cy + along * math.sin(a) + across * math.cos(a)))
            d.polygon(points, fill=pigment, outline="#173858", width=max(1, round(reach / 220)))
        r = .036 * reach
        d.ellipse((cx-r, cy-r, cx+r, cy+r), fill="#ffd469", outline="#713e23")
    elif words & {"hills", "mountain", "mountains", "landscape", "valley", "forest"}:
        for i, shade in enumerate(["#7cae9d", pigment, "#153d3b"]):
            heights = [(x, h * (.56 + .15*i + .12*math.sin(5*x/w + 2*i + phase*(i+1))))
                       for x in range(0, w + 2, max(1, w // 120))]
            d.polygon([(0,h), *heights, (w,heights[-1][1]), (w,h)], fill=shade)
    elif words & {"city", "skyline", "town"}:
        for i in range(15):
            x, top = i*w/14, rng.uniform(.32, .78) * h
            d.rectangle((x, top, x + w/14, h), fill=pigment if i%2 else "#1a3a54")
            for j in range(8):
                y = top + h*(j+1)*.052
                if rng.random() > .45:
                    d.rectangle((x+w*.015, y, x+w*.045, y+h*.015), fill="#f9d273")
    else:
        raise ValueError("Choose a rose, flower, hills or city for the procedural illustration.")
    return sky, art


def layout(canvas, title, photo, background, bleed):
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    w, h = canvas
    bleed = number(bleed, 0, 128, integer=True)
    if min(canvas) < 96:
        raise ValueError("Poster dimensions must be at least 96 pixels.")
    bg = color(background)
    result = Image.new("RGB", (w + 2 * bleed, h + 2 * bleed), bg)
    pad = max(8, min(w, h) // 15)
    artwork = ImageOps.fit(photo.convert("RGBA"), (w - pad * 2, round(.60*h)))
    result.paste(artwork, (bleed+pad, bleed+pad), artwork)
    frame = ImageDraw.Draw(result)
    y = bleed+pad+artwork.height+pad
    for px in range(max(12, min(160, h//7)), 8, -1):
        font = ImageFont.load_default(size=px)
        box = frame.textbbox((0, 0), title, font=font)
        if box[2] - box[0] <= w-2*pad and box[3]-box[1] <= h+bleed-pad-y:
            break
    else:
        raise ValueError("The headline will not fit within the poster's safe area.")
    ink = "white" if sum(result.getpixel((0, 0))) < 395 else "#14222b"
    frame.text((bleed+pad-box[0], y-box[1]), title, font=font, fill=ink)
    return result, [bleed+pad, y, bleed+pad+box[2]-box[0], y+box[3]-box[1]]


def vector_icons(root, data):
    symbols = {"diamond": "M50 6 L94 50 L50 94 L6 50 Z",
               "leaf": "M15 85 Q-5 20 89 9 Q75 104 15 85 Z M15 85 L65 32",
               "star": "M50 3 L63 36 L98 38 L71 59 L79 94 L50 74 L21 94 L29 59 L2 38 L37 36 Z"}
    choices = items(data.get("icons"), hi=12)
    paths = [symbols.get(text(k)) for k in choices]
    if not all(paths):
        raise ValueError("Choose diamond, leaf or star symbols.")
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", viewBox=f"0 0 {100*len(paths)} 100")
    ET.SubElement(svg, "title").text = text(data.get("title", "Symbols"), 72)
    for i, path in enumerate(paths):
        group = ET.SubElement(svg, "g", id=f"icon-{i+1}", transform=f"translate({i*100} 0)")
        ET.SubElement(group, "path", d=path, fill=color(data.get("color", "blue")), stroke="#102335")
    file = target(root, "symbols.svg")
    with file.open("xb") as stream:
        ET.ElementTree(svg).write(stream, encoding="utf-8", xml_declaration=True)
    return file.name


def _recipe(im, recipe):
    from PIL import ImageEnhance, ImageStat
    if not isinstance(recipe, dict) or recipe.get("version") != 1:
        raise ValueError("Supply a version 1 production recipe.")
    q = size(recipe.get("size"))
    base = fitted(im, q, recipe.get("margin", 4), recipe.get("background", "white"))
    edited = ImageEnhance.Contrast(base).enhance(number(recipe.get("contrast", 1), .2, 3))
    stats = ImageStat.Stat(edited.convert("L"))
    hist = edited.convert("L").histogram()
    clipping = (hist[0] + hist[255]) / (edited.width * edited.height)
    if stats.stddev[0] < number(recipe.get("min_contrast", 0), 0, 127) or clipping > number(recipe.get("max_clip", 1), 0, 1):
        raise ValueError("The image did not meet the supplied contrast or clipping threshold.")
    return edited, {"contrast": stats.stddev[0], "clipped": clipping, "device": "CPU"}


def run(n, data, root):
    from PIL import Image, ImageEnhance, ImageOps
    if n in (241, 243, 257):
        return _batch(n, data, root)
    if n == 245:
        return _develop(data, root)
    if n == 250:
        return {"files": [vector_icons(root, data)]}
    if n in (251, 253):
        prompt = text(data.get("prompt"))
        seed = number(data.get("seed", 0), 0, 2**31-1, integer=True)
        background, subject = illustration(prompt, size(data.get("size", [640, 480])), seed)
        output = Image.alpha_composite(background, subject)
        files = [save(root, "illustration.png", output)]
        if n == 251:
            files += [save(root, "background.png", background), save(root, "subject.png", subject)]
        spec = {"engine": "procedural-illustration-v1", "prompt": prompt, "seed": seed, "size": list(output.size),
                "review": ["readable silhouette", "recognizable subject", "palette match"]}
        write_json(target(root, "illustration.json"), spec)
        return {"files": [*files, "illustration.json"]}
    if n == 259:
        rights(data)
    im = load(root, data.get("image"), pixels=4_000_000 if n in (246, 247, 248, 254, 255, 256) else 20_000_000)
    if n == 242:
        crop = items(data.get("crop", [0, 0, im.width, im.height]), 4, 4)
        left, top, right, bottom = [number(v, 0, max(im.size), integer=True) for v in crop]
        if not (left < right <= im.width and top < bottom <= im.height):
            raise ValueError("Crop rectangle must fit inside the original.")
        angle = number(data.get("rotate", 0), -270, 270, integer=True)
        if angle % 90:
            raise ValueError("Choose a quarter-turn rotation.")
        im = im.crop(tuple(crop)).rotate(angle, expand=True)
        if "size" in data:
            im = im.resize(size(data["size"]), Image.Resampling.LANCZOS)
        elif "long_edge" in data:
            im = ImageOps.contain(im, (number(data["long_edge"], 16, 4096, integer=True),) * 2)
        return {"files": [save(root, "edited.png", im)], "size": list(im.size)}
    if n == 244:
        for key, enhancer in (("brightness", ImageEnhance.Brightness), ("contrast", ImageEnhance.Contrast), ("color", ImageEnhance.Color)):
            im = enhancer(im).enhance(number(data.get(key, 1.), 0, 4))
        return {"files": [save(root, "adjusted.png", im)]}
    if n == 246:
        return {"files": [save(root, "corrected.png", _correct(im, data))]}
    if n == 247:
        import numpy as np
        mask = _segmentation(im, data)
        if not mask.any() or mask.all():
            raise ValueError("Choose a different background threshold.")
        im.putalpha(Image.fromarray((mask * 255).astype(np.uint8)))
        return {"files": [save(root, "foreground.png", im)]}
    if n in (248, 254):
        return _repair(n, im, data, root)
    if n == 249:
        if data.get("scale", 2) != 2:
            raise ValueError("This local predictor supports scale 2.")
        enlarged, metrics = _upscale(im)
        write_json(target(root, "predictor.json"), metrics)
        return {"files": [save(root, "upscaled.png", enlarged), "predictor.json"]}
    if n in (252, 259):
        title = text(data.get("title"), 80)
        bg = color(data.get("color", "blue"))
        poster, bounds = layout(size(data.get("size")), title, im, bg, data.get("bleed", 0))
        files = [save(root, "poster.png", poster)]
        if n == 259:
            files.append(vector_icons(root, data))
            write_json(target(root, "brand.json"), {"title": title, "primary": bg, "rights": data["rights"], "source": digest(source(root, data["image"]))})
            files.append("brand.json")
        return {"files": files, "text_box": bounds}
    if n == 255:
        right = load(root, data.get("right"), pixels=4_000_000)
        panorama, overlap, error = _stitch(im, right)
        return {"files": [save(root, "panorama.png", panorama)], "overlap": overlap, "seam_error": error}
    if n == 256:
        alt = _alt(im, data)
        with target(root, "alt.txt").open("x", encoding="utf-8") as stream:
            stream.write(alt)
        return {"files": ["alt.txt"], "description": alt}
    if n == 258:
        palette = [color(c) for c in items(data.get("palette"), 2, 8)]
        if len(set(palette)) != len(palette):
            raise ValueError("Choose distinct colors for each variation.")
        gray = im.convert("L")
        files = []
        for i, tone in enumerate(palette):
            variant = ImageOps.colorize(gray, black="#171925", mid=tone, white="#fff5dc")
            variant.putalpha(im.getchannel("A"))
            files.append(save(root, f"study-{i+1}.png", variant))
        return {"files": files, "palette": palette}
    if n == 260:
        recipe = data.get("recipe")
        image, qa = _recipe(im, recipe)
        write_json(target(root, "recipe.json"), recipe)
        return {"files": [save(root, "production.png", image), "recipe.json"], "quality": qa}
    raise ValueError("Unknown image tool.")


def verify(n, data, result, root):
    """Reopen artifacts. Validate dimensions, reference geometry and preservation separately from transport hashes."""
    import numpy as np
    from PIL import Image
    files = result["files"]
    if n in (241, 243, 257):
        count = len(data["images"])
        if n == 241:
            catalog = read_json(confined(root, files[1]))
            matches = [r["source"] for r in catalog if data.get("find") is None or data["find"] in r["tags"]]
            return (len(catalog) == count and result["matches"] == matches and load(root, files[0]).width == min(count, 4)*192
                    and all(row["source"] == name and row["dimensions"] == list(load(root, name).size)
                            and row["sha256"] == digest(source(root, name)) and row["tags"] == data.get("tags", {}).get(name, [])
                            for row, name in zip(catalog, data["images"])))
        if len(files) != count + int(n == 257):
            return False
        for name, original in zip(files, data["images"]):
            with Image.open(confined(root, name)) as im:
                im.load()
                if n == 243:
                    if im.format != data.get("format", "png").upper() or im.size != load(root, original).size:
                        return False
                elif im.size != tuple(data["size"]) or (data.get("margin", 8) and
                        "#%02x%02x%02x" % im.getpixel((0, 0)) != color(data.get("background", "white"))):
                    return False
        return n == 243 or load(root, files[-1]).height == math.ceil(count / 4) * 136
    if n in (250, 259):
        tree = ET.parse(confined(root, "symbols.svg")).getroot()
        paths = tree.findall(".//{http://www.w3.org/2000/svg}path")
        if (len(paths) != len(data["icons"]) or len(tree.findall("{http://www.w3.org/2000/svg}g")) != len(paths)
                or not all(p.get("fill") == color(data.get("color", "blue")) and re.fullmatch("[MLQZ0-9 .-]+", p.get("d", "")) for p in paths)):
            return False
        if n == 250:
            return True
        manifest = read_json(confined(root, "brand.json"))
        if (manifest["primary"] != paths[0].get("fill") or manifest["title"] != data["title"].strip()
                or manifest["source"] != digest(source(root, data["image"])) or manifest["rights"] != data["rights"]):
            return False
    if n == 256:
        alt = confined(root, "alt.txt").read_text(encoding="utf-8")
        photo = load(root, data["image"])
        return 10 < len(alt) < 200 and alt == result["description"] == _alt(photo, data)
    output = load(root, files[0])
    if n in (251, 253):
        spec = read_json(confined(root, files[-1]))
        if (output.size != tuple(data.get("size", [640, 480])) or spec["prompt"] != data["prompt"].strip()
                or spec["seed"] != data.get("seed", 0) or np.asarray(output.convert("L")).std() < 3):
            return False
        if n == 251:
            rebuilt = Image.alpha_composite(load(root, files[1]), load(root, files[2]))
            return output.tobytes() == rebuilt.tobytes()
        return spec.get("engine") == "procedural-illustration-v1" and bool(spec.get("review"))
    if n == 245:
        profile = read_json(confined(root, files[1]))
        if output.size != tuple(data["size"]) or profile["sensor"] != "RGGB16LE" or profile["transfer"] != "sRGB":
            return False
        raw = np.fromfile(source(root, data["image"]), dtype="<u2").reshape(output.height, output.width)
        for y, x, c in ((0, 0, 0), (0, 1, 1), (1, 1, 2)):
            fraction = (float(raw[y, x]) - profile["black"]) / (profile["white"] - profile["black"])
            linear = min(1., max(0., fraction * profile["gains"][c]))
            expected = 12.92 * linear if linear <= .0031308 else 1.055 * linear**(1/2.4) - .055
            if abs(output.getpixel((x, y))[c] - expected * 255) > 1:
                return False
        return 0 <= profile["clipped_channels"] <= raw.size * 3
    original = load(root, data["image"])
    if n == 242:
        l, t, r, b = data.get("crop", [0, 0, original.width, original.height])
        expected = (r-l, b-t)
        if data.get("rotate", 0) % 180:
            expected = expected[::-1]
        if "size" in data:
            expected = tuple(data["size"])
        elif "long_edge" in data:
            expected = tuple(round(side * data["long_edge"] / max(expected)) for side in expected)
        return output.size == expected and list(expected) == result["size"]
    if n in (252, 259):
        bleed = data.get("bleed", 0)
        bounds = result["text_box"]
        if output.size != tuple(v+2*bleed for v in data["size"]):
            return False
        return (bleed < bounds[0] < bounds[2] < output.width-bleed and bleed < bounds[1] < bounds[3] < output.height-bleed
                and np.asarray(output.crop(tuple(bounds)).convert("L")).std() > 2)
    if n == 249:
        model = read_json(confined(root, files[1]))
        down = output.resize(original.size, Image.Resampling.BOX)
        mae = np.abs(np.asarray(down, dtype=float) - np.asarray(original)).mean()
        return output.size == tuple(2 * v for v in original.size) and np.shape(model["kernel"]) == (9, 4) and 0 <= model["held_out_rmse"] < .5 and mae < 65
    if n == 255:
        right = load(root, data["right"])
        offset = original.width - result["overlap"]
        return (output.size == (offset + right.width, original.height) and 0 <= result["seam_error"] <= 18
                and output.convert("RGB").crop((0, 0, offset, original.height)).tobytes() == original.convert("RGB").crop((0, 0, offset, original.height)).tobytes()
                and output.convert("RGB").crop((original.width, 0, output.width, output.height)).tobytes() ==
                right.convert("RGB").crop((result["overlap"], 0, right.width, right.height)).tobytes())
    if n == 260:
        recipe = read_json(confined(root, files[1]))
        replay, qa = _recipe(original, recipe)
        return recipe == data["recipe"] and replay.tobytes() == output.convert("RGB").tobytes() and qa == result["quality"]
    if output.size != original.size:
        return False
    if n == 244:
        # A grayscale image can be unchanged even after a non-neutral saturation setting.
        # Rebuild the expected RGBA pixels and check every channel, including transparent RGB.
        from PIL import ImageEnhance
        expected = ImageEnhance.Brightness(original).enhance(number(data.get("brightness",1),0,4))
        checkpoint()
        expected = ImageEnhance.Contrast(expected).enhance(number(data.get("contrast",1),0,4))
        checkpoint()
        expected = ImageEnhance.Color(expected).enhance(number(data.get("color",1),0,4))
        for top in range(0, original.height, 128):
            checkpoint()
            box = (0, top, original.width, min(top+128, original.height))
            if expected.crop(box).tobytes() != output.crop(box).tobytes():
                return False
        return True
    a, b = np.asarray(original), np.asarray(output)
    if n == 246:
        px, py = data.get("perspective", (0, 0))
        for x, y in ((.1, .8), (.2, .2), (.5, .5), (.7, .3), (.9, .9)):
            ix, iy = round(x*(original.width-1)), round(y*(original.height-1))
            u, v = 2*ix/(original.width-1)-1, 2*iy/(original.height-1)-1
            s = (1+data.get("radial", 0)*(u*u+v*v))/(1+px*u+py*v)
            xx = min(original.width-1, max(0, (u*s+1)*(original.width-1)/2))
            yy = min(original.height-1, max(0, (v*s+1)*(original.height-1)/2))
            neighbors = a[int(yy):math.ceil(yy)+1, int(xx):math.ceil(xx)+1].reshape(-1, 4)
            if np.any(b[iy, ix] < neighbors.min(axis=0)) or np.any(b[iy, ix] > neighbors.max(axis=0)):
                return False
        return True
    if n == 247:
        predicted = b[..., 3] > 0
        truth = (np.asarray(load(root, data["reference_mask"]).convert("L")) > 127
                 if "reference_mask" in data else _segmentation(original, data))
        return (np.count_nonzero(predicted & truth) / max(1, np.count_nonzero(predicted | truth)) >= .95
                and np.array_equal(a[..., :3], b[..., :3]))
    if n in (248, 254):
        mask = np.asarray(load(root, data["mask"]).convert("L")) > 127
        if not np.array_equal(a[~mask], b[~mask]) or not np.any(a[mask] != b[mask]) or load(root, files[1]).size != (384,136):
            return False
        if "reference" in data:
            clean = np.asarray(load(root, data["reference"]), dtype=float)
            return abs(clean[mask]-b[mask]).mean() < abs(clean[mask]-a[mask]).mean()
        return True
    if n == 258:
        return (len(files) == len(data["palette"]) == len(set(result["sha256"].values()))
                and all(load(root, name).getchannel("A").tobytes() == original.getchannel("A").tobytes() for name in files))
    return False


def example(n, root):
    """Small generated test cards with known object masks, overlap and undamaged reference pixels."""
    import numpy as np
    from PIL import Image, ImageDraw
    if n == 245:
        tile = np.array([[39000, 22000], [22000, 12000]], dtype="<u2")
        target(root, "frame.raw").write_bytes(np.tile(tile, (24, 32)).tobytes())
        return {"image": "frame.raw", "size": [64, 48], "black": 400, "white": 64000, "gains": [1, 1.2, 1.4]}
    if n in (251, 253):
        return {"prompt": "A blue rose with 21 petals" if n == 253 else "Green valley hills", "size": [320, 224], "seed": 17}
    if n == 250:
        return {"icons": ["leaf", "diamond", "star"], "color": "green", "title": "Grove"}
    x, y = np.meshgrid(np.arange(192), np.arange(96))
    pattern = np.stack((26+x, 20+2*y, 110+53*np.sin(x/7)*np.cos(y/8)), axis=-1).astype("uint8")
    whole = Image.fromarray(pattern)
    original = whole.crop((0, 0, 128, 96))
    if n in (247, 256, 258):
        original = Image.new("RGBA", original.size, "white" if n != 258 else (0,0,0,0))
        ImageDraw.Draw(original).ellipse((18, 10, 108, 86), fill="#1979cf")
    if n == 247:
        gold = Image.new("L", original.size)
        ImageDraw.Draw(gold).ellipse((18, 10, 108, 86), fill=255)
        save(root, "truth.png", gold)
    if n in (248, 254):
        mask = Image.new("L", original.size)
        ImageDraw.Draw(mask).rectangle((55, 12, 58 if n == 248 else 96, 79), fill=255)
        save(root, "mask.png", mask)
        if n == 248:
            save(root, "clean.png", original)
            original.paste("white", mask=mask)
    save(root, "source.png", original)
    if n in (241, 243, 255, 257):
        save(root, "other.png", whole.crop((64, 0, 192, 96)))
    inputs = {"image": "source.png"}
    if n in (241, 243, 257):
        inputs = {"images": ["source.png", "other.png"]}
    inputs.update({
        241: {"tags": {"source.png": ["grove"], "other.png": ["landscape"]}, "find": "grove"},
        242: {"crop": [12, 8, 116, 88], "rotate": 90, "size": [40, 52]},
        243: {"format": "webp"},
        244: {"brightness": 1.16, "contrast": 1.12, "color": .88},
        246: {"radial": -.16, "perspective": [.15, -.04]},
        247: {"background": "#ffffff", "threshold": 24, "reference_mask": "truth.png"},
        248: {"mask": "mask.png", "reference": "clean.png"},
        249: {"scale": 2},
        252: {"title": "Orchard", "size": [300, 420], "color": "blue", "bleed": 10},
        254: {"prompt": "gold stripes", "mask": "mask.png", "seed": 12},
        255: {"right": "other.png"},
        256: {"subject": "Circle"},
        257: {"size": [160, 160], "margin": 12, "background": "#e9ecff"},
        258: {"palette": ["red", "gold", "green"]},
        259: {"title": "Grove", "icons": ["leaf"], "color": "green", "size": [256, 384], "rights": "owned"},
        260: {"recipe": {"version": 1, "size": [160, 160], "contrast": 1.15, "min_contrast": 12, "max_clip": .8}},
    }[n])
    return inputs


TOOLS = tools(SPECS, run, example, verify)

"""HIVE-651..655: measurements on supplied still masks and renders.

Positions are pixels from the top-left corner. A mask is the opaque part of a
transparent image; on an opaque image it is whatever differs in brightness
(light or dark) from most of the border. No screen or camera is captured.
"""
from __future__ import annotations

import math

from .core import Blocked, Tool
from .media_base import checkpoint, items, number, read_json, target, write_json
from .media_images import load, save

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MAX_PIXELS = 1_000_000
MAX_LOBES, MAX_CORNERS = 64, 20_000


def _pixels(root, name):
    import numpy as np
    try:
        return np.asarray(load(root, name, pixels=MAX_PIXELS), float)
    except OSError:
        raise ValueError("The image file is missing or damaged.") from None


def _luma(rgba):
    return rgba[..., :3] @ (0.299, 0.587, 0.114)


def _mask(root, name, foreground=None):
    import numpy as np
    rgba = _pixels(root, name)
    if foreground not in (None, "light", "dark"):
        raise ValueError("Foreground must be light or dark.")
    if foreground is None and (rgba[..., 3] < 255).any():
        mask = rgba[..., 3] > 127
    else:
        light = _luma(rgba) > 127
        border = np.concatenate([light[0], light[-1], light[:, 0], light[:, -1]])
        mask = light if (foreground or ("dark" if border.mean() > 0.5 else "light")) == "light" else ~light
    if not mask.any() or mask.all():
        raise Blocked("The mask is empty or covers the whole image, so there is no shape to measure.")
    checkpoint()
    return mask


def _report(root, name, data):
    write_json(target(root, name), data)
    return name


# --- 651 detached islands ---
def _islands_run(d, root):
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    mask = _mask(root, d.get("image"), d.get("foreground"))
    labels, count = ndimage.label(mask, np.ones((3, 3)))
    if count > 2000:
        raise Blocked("More than 2000 separate pieces. This looks like noise, not a silhouette.")
    sizes = np.bincount(labels.ravel())[1:]
    boxes = ndimage.find_objects(labels)
    order = np.argsort(-sizes, kind="stable")
    parts = [{"pixels": int(sizes[i]), "left": boxes[i][1].start, "top": boxes[i][0].start,
              "right": boxes[i][1].stop, "bottom": boxes[i][0].stop} for i in order]
    view = np.zeros((*mask.shape, 3), "uint8")
    view[mask] = (230, 60, 60)
    view[labels == order[0] + 1] = (255, 255, 255)
    return {"files": [_report(root, "islands.json", {"components": count, "main": parts[0], "detached": parts[1:]}),
                      save(root, "islands.png", Image.fromarray(view))]}


# --- 652 cutouts ---
def _euler(mask):
    """Pieces (touching at corners counts) minus enclosed holes (edge contact only)."""
    import numpy as np
    from scipy import ndimage
    pieces = ndimage.label(mask, np.ones((3, 3)))[1]
    holes = ndimage.label(~np.pad(mask, 1))[1] - 1
    return pieces, holes


def _cutout_run(d, root):
    pieces, holes = _euler(_mask(root, d.get("image"), d.get("foreground")))
    if "reference" in d:
        other = _euler(_mask(root, d["reference"], d.get("foreground")))
        wanted = other[0] - other[1]
    elif "reference_euler" in d:
        wanted = number(d["reference_euler"], -100_000, 100_000, integer=True)
    else:
        raise ValueError("Give a reference mask image, or reference_euler.")
    found = pieces - holes
    return {"files": [_report(root, "cutouts.json", {
        "euler": found, "reference_euler": wanted, "pieces": pieces, "holes": holes,
        "matches": found == wanted, "difference": found - wanted})]}


# --- 653 hit polygons ---
def _loops(mask):
    """Closed pixel-edge outlines. A point is inside under the even-odd rule exactly when its pixel is set."""
    import numpy as np
    padded, after = np.pad(mask, 1), {}
    for dy, dx, start, end in ((-1, 0, (0, 0), (1, 0)), (0, 1, (1, 0), (1, 1)),
                               (1, 0, (1, 1), (0, 1)), (0, -1, (0, 1), (0, 0))):
        edge = mask & ~padded[1 + dy:padded.shape[0] - 1 + dy, 1 + dx:padded.shape[1] - 1 + dx]
        for y, x in np.argwhere(edge).tolist():
            after.setdefault((x + start[0], y + start[1]), []).append((x + end[0], y + end[1]))
    loops = []
    while after:
        first = point = next(iter(after))
        ring = []
        while True:
            ring.append(point)
            nxt = after[point].pop()
            if not after[point]:
                del after[point]
            point = nxt
            if point == first:
                break
        loops.append([list(b) for a, b, c in zip(ring[-1:] + ring[:-1], ring, ring[1:] + ring[:1])
                      if (b[0] - a[0]) * (c[1] - b[1]) != (b[1] - a[1]) * (c[0] - b[0])])
    return loops


def _inside(polygons, x, y):
    hit = False
    for ring in polygons:
        for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
            if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                hit = not hit
    return hit


def _hit_run(d, root):
    from scipy import ndimage
    mask = _mask(root, d.get("image"), d.get("foreground"))
    labels, count = ndimage.label(mask)
    if count > MAX_LOBES:
        raise Blocked(f"More than {MAX_LOBES} separate shapes. A menu mask should have a few solid lobes.")
    lobes = []
    for number_, box in enumerate(ndimage.find_objects(labels), 1):
        checkpoint()
        lobes.append({"lobe": number_, "polygons": [
            [[x + box[1].start, y + box[0].start] for x, y in ring] for ring in _loops(labels[box] == number_)]})
    if sum(len(r) for lobe in lobes for r in lobe["polygons"]) > MAX_CORNERS:
        raise Blocked("The outlines are too detailed for pointer testing. Use a smaller or smoother mask.")
    points = d.get("points", [])
    if type(points) is not list or len(points) > 1000 or any(type(p) is not list or len(p) != 2 for p in points):
        raise ValueError("Test points are a list of up to 1000 [x, y] pixel positions.")
    tested = []
    for x, y in points:
        number(x, -1e6, 1e6), number(y, -1e6, 1e6)
        tested.append({"point": [x, y], "lobe": next(
            (lobe["lobe"] for lobe in lobes if _inside(lobe["polygons"], x, y)), None)})
    return {"files": [_report(root, "hit-polygons.json", {
        "width": mask.shape[1], "height": mask.shape[0], "rule": "even-odd", "lobes": lobes, "tested": tested})]}


# --- 654 glow falloff ---
def _line(d, width, height):
    line = d.get("line")
    if type(line) is not list or len(line) != 2 or any(type(p) is not list or len(p) != 2 for p in line):
        raise ValueError("Give the line as [[x0, y0], [x1, y1]] in pixels.")
    (x0, y0), (x1, y1) = line
    for x, y in line:
        number(x, 0, width - 1), number(y, 0, height - 1)
    if math.hypot(x1 - x0, y1 - y0) < 2:
        raise ValueError("The line must be at least two pixels long.")
    return x0, y0, x1, y1


def _glow_run(d, root):
    import numpy as np
    from scipy.ndimage import map_coordinates
    rgba = _pixels(root, d.get("image"))
    x0, y0, x1, y1 = _line(d, rgba.shape[1], rgba.shape[0])
    length = math.hypot(x1 - x0, y1 - y0)
    step = np.linspace(0, 1, int(round(length)) + 1)
    profile = map_coordinates(_luma(rgba) * rgba[..., 3] / 255,
                              [y0 + step * (y1 - y0), x0 + step * (x1 - x0)], order=1, mode="nearest")
    low, high = float(profile.min()), float(profile.max())
    if high - low < 8:
        raise Blocked("The brightness barely changes along this line, so there is no edge to measure.")
    reverse = profile[0] < profile[-1]
    walk = profile[::-1] if reverse else profile
    peak, spacing, crossings = int(walk.argmax()), length / (len(walk) - 1), {}
    for percent in (90, 50, 10):
        level = low + (high - low) * percent / 100
        below = np.flatnonzero(walk[peak:] < level)
        if not len(below):
            raise Blocked("The glow does not fall off before the line ends. Draw it from the bright centre outward.")
        i = peak + int(below[0])
        t = (i - 1 + (walk[i - 1] - level) / (walk[i - 1] - walk[i])) * spacing
        at = length - t if reverse else t
        crossings[str(percent)] = {"distance": float(at), "x": float(x0 + (x1 - x0) * at / length),
                                   "y": float(y0 + (y1 - y0) * at / length)}
    return {"files": [_report(root, "glow-profile.json", {
        "line": d["line"], "low": low, "high": high, "crossings": crossings,
        "edge_width_pixels": abs(crossings["10"]["distance"] - crossings["90"]["distance"]),
        "brightness": profile.tolist()})]}


# --- 655 deformation ---
def _orb_run(d, root):
    import numpy as np
    frames, shape = [], None
    for name in items(d.get("frames"), 2, 64):
        mask = _mask(root, name, d.get("foreground"))
        if shape not in (None, mask.shape):
            raise ValueError("Every mask frame must have the same width and height.")
        shape = mask.shape
        y, x = np.nonzero(mask)
        # 1/12 is the spread of one square pixel, so a single row is not a perfect line
        spread = np.linalg.eigvalsh(np.cov(np.vstack((x, y)), bias=True) + np.eye(2) / 12)
        frames.append({"frame": name, "area": len(x), "centroid": [float(x.mean()), float(y.mean())],
                       "eccentricity": float(math.sqrt(max(0.0, 1 - spread[0] / spread[1])))})
    rounds = [f["eccentricity"] for f in frames]
    return {"files": [_report(root, "orb-shape.json", {
        "frames": frames, "eccentricity_range": max(rounds) - min(rounds),
        "area_ratio": max(f["area"] for f in frames) / min(f["area"] for f in frames),
        "centroid_travel": max(math.dist(f["centroid"], frames[0]["centroid"]) for f in frames)})]}


# --- independent checks: pixel graphs, bit quads, rasterising and hand sampling ---
def _again(root, name, foreground=None):
    import numpy as np
    from PIL import Image, ImageOps
    with Image.open(root / name) as image:
        rgba = np.asarray(ImageOps.exif_transpose(image).convert("RGBA"), int)
    if foreground is None and rgba[..., 3].min() < 255:
        return rgba[..., 3] >= 128
    light = 299 * rgba[..., 0] + 587 * rgba[..., 1] + 114 * rgba[..., 2] > 127_000
    ring = np.r_[light[0], light[-1], light[:, 0], light[:, -1]]
    want = foreground or ("dark" if 2 * ring.sum() > ring.size else "light")
    return light if want == "light" else ~light


def _piece_sizes(mask):
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    ids = np.full(mask.shape, -1)
    ids[mask] = np.arange(mask.sum())
    a, b = [], []
    for first, second in ((ids[:, :-1], ids[:, 1:]), (ids[:-1], ids[1:]),
                          (ids[:-1, :-1], ids[1:, 1:]), (ids[:-1, 1:], ids[1:, :-1])):
        both = (first >= 0) & (second >= 0)
        a.extend(first[both].tolist())
        b.extend(second[both].tolist())
    n = int(mask.sum())
    part = connected_components(coo_matrix((np.ones(len(a)), (a, b)), shape=(n, n)), directed=False)[1]
    return sorted(np.bincount(part).tolist(), reverse=True)


def _islands_check(d, result, root):
    out = read_json(root / "islands.json")
    sizes = [out["main"]["pixels"], *(p["pixels"] for p in out["detached"])]
    return sizes == _piece_sizes(_again(root, d["image"], d.get("foreground"))) and out["components"] == len(sizes)


def _quads(mask):
    """Gray's 2 by 2 pattern count of the Euler number with corner contact joined."""
    import numpy as np
    m = np.pad(mask, 1).astype(int)
    a, b, c, e = m[:-1, :-1], m[:-1, 1:], m[1:, :-1], m[1:, 1:]
    total = a + b + c + e
    diagonal = (total == 2) & (a == e)
    return int((total == 1).sum() - (total == 3).sum() - 2 * diagonal.sum()) // 4


def _cutout_check(d, result, root):
    out = read_json(root / "cutouts.json")
    wanted = (_quads(_again(root, d["reference"], d.get("foreground"))) if "reference" in d
              else d["reference_euler"])
    return (out["euler"] == _quads(_again(root, d["image"], d.get("foreground"))) == out["pieces"] - out["holes"]
            and out["reference_euler"] == wanted and out["matches"] == (out["euler"] == wanted))


def _hit_check(d, result, root):
    import numpy as np
    out, mask = read_json(root / "hit-polygons.json"), _again(root, d["image"], d.get("foreground"))
    covered = np.zeros(mask.shape, int)
    for lobe in out["lobes"]:
        toggled = np.zeros((mask.shape[0], mask.shape[1] + 1), bool)
        for ring in lobe["polygons"]:
            for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
                if ax == bx:
                    toggled[min(ay, by):max(ay, by), ax:] ^= True
                elif ay != by:
                    return False
        covered += toggled[:, :-1]
    if not np.array_equal(covered, mask.astype(int)):
        return False
    for row in out["tested"]:
        x, y = (math.floor(v) for v in row["point"])
        # points on an outline are a tie; only clear pixel interiors are judged
        if row["point"][0] % 1 and row["point"][1] % 1:
            on = 0 <= y < mask.shape[0] and 0 <= x < mask.shape[1] and mask[y, x]
            if bool(on) != (row["lobe"] is not None):
                return False
    return [row["point"] for row in out["tested"]] == d.get("points", [])


def _glow_check(d, result, root):
    import numpy as np
    from PIL import Image, ImageOps
    out = read_json(root / "glow-profile.json")
    with Image.open(root / d["image"]) as image:
        rgba = np.asarray(ImageOps.exif_transpose(image).convert("RGBA"), float)
    grey = (rgba[..., 0] * .299 + rgba[..., 1] * .587 + rgba[..., 2] * .114) * rgba[..., 3] / 255
    (x0, y0), (x1, y1) = d["line"]

    def sample(x, y):
        i, j = min(int(x), grey.shape[1] - 2), min(int(y), grey.shape[0] - 2)
        i, j = max(i, 0), max(j, 0)
        fx, fy = x - i, y - j
        right, down = min(i + 1, grey.shape[1] - 1), min(j + 1, grey.shape[0] - 1)
        return ((grey[j, i] * (1 - fx) + grey[j, right] * fx) * (1 - fy)
                + (grey[down, i] * (1 - fx) + grey[down, right] * fx) * fy)

    n = len(out["brightness"])
    mine = [sample(x0 + (x1 - x0) * k / (n - 1), y0 + (y1 - y0) * k / (n - 1)) for k in range(n)]
    if not np.allclose(mine, out["brightness"], atol=1e-6):
        return False
    pixel = math.hypot(x1 - x0, y1 - y0) / (n - 1)
    for percent, row in out["crossings"].items():
        level = min(mine) + (max(mine) - min(mine)) * int(percent) / 100
        at = np.interp(row["distance"], np.arange(n) * pixel, mine)
        if abs(at - level) > 1e-6:
            return False
    ten, ninety = out["crossings"]["10"]["distance"], out["crossings"]["90"]["distance"]
    return math.isclose(out["edge_width_pixels"], abs(ten - ninety))


def _orb_check(d, result, root):
    import numpy as np
    out = read_json(root / "orb-shape.json")
    if [f["frame"] for f in out["frames"]] != d["frames"]:
        return False
    for row in out["frames"]:
        mask = _again(root, row["frame"], d.get("foreground"))
        cols, rows = mask.sum(0), mask.sum(1)
        x, y, area = np.arange(len(cols)), np.arange(len(rows)), int(cols.sum())
        cx, cy = float(cols @ x) / area, float(rows @ y) / area
        xx = float(cols @ (x - cx) ** 2) / area + 1 / 12
        yy = float(rows @ (y - cy) ** 2) / area + 1 / 12
        xy = float((y - cy) @ mask @ (x - cx)) / area
        gap, mid = math.hypot((xx - yy) / 2, xy), (xx + yy) / 2
        round_ = math.sqrt(max(0.0, 1 - (mid - gap) / (mid + gap)))
        if not (row["area"] == area and np.allclose(row["centroid"], (cx, cy))
                and math.isclose(row["eccentricity"], round_, abs_tol=1e-6)):
            return False
    return True


# --- examples ---
def _draw(root, name, paint, size=(64, 48)):
    from PIL import Image, ImageDraw
    image = Image.new("L", size, 0)
    paint(ImageDraw.Draw(image))
    image.save(root / name)
    return name


def _islands_example(root):
    def paint(draw):
        draw.ellipse((5, 5, 35, 40), fill=255)
        draw.rectangle((50, 8, 53, 11), fill=255)
    return {"image": _draw(root, "silhouette.png", paint)}


def _cutout_example(root):
    def ring(draw):
        draw.ellipse((10, 4, 50, 44), fill=255)
        draw.ellipse((22, 16, 38, 32), fill=0)
    return {"image": _draw(root, "icon.png", lambda d: d.ellipse((10, 4, 50, 44), fill=255)),
            "reference": _draw(root, "reference.png", ring)}


def _hit_example(root):
    def paint(draw):
        draw.rectangle((4, 10, 23, 37), fill=255)
        draw.rectangle((40, 10, 59, 37), fill=255)
    return {"image": _draw(root, "lobes.png", paint), "points": [[10.5, 20.5], [31.5, 20.5], [50.5, 20.5]]}


def _glow_example(root):
    def paint(draw):
        for x in range(64):
            draw.line((x, 0, x, 47), fill=max(0, 255 - 5 * x))
    return {"image": _draw(root, "aura.png", paint), "line": [[0, 24], [63, 24]]}


def _orb_example(root):
    return {"frames": [_draw(root, f"orb{i}.png", lambda d, box=box: d.ellipse(box, fill=255))
                       for i, box in enumerate(((10, 10, 30, 30), (6, 10, 46, 30)), 1)]}


_BOUND = f"Reads supplied PNG, JPEG or WEBP stills of at most {MAX_PIXELS:,} pixels, on the CPU."

TOOLS = [
    Tool(651, _islands_run, _islands_example, _islands_check, scope="bounded",
         limits=_BOUND + " Pieces touching at a corner count as joined.", aliases=("detached glyph islands",)),
    Tool(652, _cutout_run, _cutout_example, _cutout_check, scope="bounded",
         limits=_BOUND + " Compares one number (pieces minus holes), so two changes can cancel out.",
         aliases=("missing cutout detection",)),
    Tool(653, _hit_run, _hit_example, _hit_check, scope="bounded",
         limits=_BOUND + f" Pixel-edge outlines, up to {MAX_LOBES} shapes and {MAX_CORNERS:,} corners, not smoothed.",
         aliases=("menu hit boundaries",)),
    Tool(654, _glow_run, _glow_example, _glow_check, scope="bounded",
         limits=_BOUND + " One straight line at one sample per pixel; screen gamma is not corrected.",
         aliases=("glow falloff measurement",)),
    Tool(655, _orb_run, _orb_example, _orb_check, scope="bounded",
         limits=_BOUND + " 2 to 64 same-sized masks; the whole foreground is treated as one shape.",
         aliases=("orb deformation score",)),
]

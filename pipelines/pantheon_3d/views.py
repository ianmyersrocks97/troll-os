"""Do the pictures of one creature show the same creature? Measured on the outlines the mesher's own cutter sees, in body heights, y up from the lowest paw.

The mesher believes every picture. An ear or a tail that stands elsewhere in the next one is built twice (the ice wolf, 27 December). numpy, scipy and Pillow.
"""
import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

# How far two pictures may differ, in body heights: wide enough for a painter's hand, narrower than the wolf whose ears came out doubled.
EARS, TAIL, LEGS, EVEN, ALIKE, LOOSE = .06, .1, .09, .82, .78, 1.
FADE = 65.                                               # see fade()


def outline(mask):
    """The animal alone: True where it is, cut to its box; the lowest row is the ground."""
    m = np.asarray(mask.convert("L") if isinstance(mask, Image.Image) else mask)
    m = m > 204 if m.dtype != bool else m
    rows, columns = np.flatnonzero(m.sum(1) > 1), np.flatnonzero(m.sum(0) > 1)
    if len(rows) < 50 or len(columns) < 20:
        raise ValueError("there is hardly anything in the picture")
    return m[rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1]


def edges(m):
    """For every column how high its highest and its lowest point are."""
    tall, seen = len(m), m.any(0)
    return np.where(seen, tall - m.argmax(0), 0) / tall, np.where(seen, m[::-1].argmax(0), tall) / tall


def tips(top, tall, least=.045):
    """The points that stand out upwards by at least `least`: [(column, height, how far it stands out)], highest first."""
    found = []
    for x in np.flatnonzero((top >= np.roll(top, 1)) & (top > np.roll(top, -1))):
        out = []
        for side in (top[:x][::-1], top[x + 1:]):
            higher = np.flatnonzero(side > top[x])
            out.append(top[x] - (side[:higher[0]] if len(higher) else side).min() if len(side) else 0)
        stands = min(out) if not (top > top[x]).any() or min(out) > 0 else 0
        if stands >= least:
            found.append((int(x), float(top[x]), float(stands)))
    return sorted(found, key=lambda f: -f[1])


def loose(mask):
    """How much of the picture hangs in the air beside the animal, in thousandths of its size: a crystal under a tail, half an ear."""
    pieces, n = ndimage.label(np.asarray(mask.convert("L")) > 204)
    sizes = np.sort(np.bincount(pieces.ravel())[1:])[::-1]
    return float(sizes[1:].sum() / sizes[0] * 1000) if n > 1 else 0.


def runs(row):
    """[(start, end)] of the filled pieces of one row."""
    step = np.flatnonzero(np.diff(np.r_[0, row.astype(int), 0]))
    return list(zip(step[::2], step[1::2]))


def side(mask):
    """An animal that looks to the left edge."""
    m = outline(mask)
    tall, wide = m.shape
    top, low = edges(m)
    head = top[:round(min(wide * .45, tall * .75))]
    ears = tips(head, tall)[:2]
    ears = [e for e in ears if abs(e[0] - ears[0][0]) < .2 * tall]                                 # further off it is a horn, a crest or a crystal
    foot = np.flatnonzero(low < .08)
    behind = foot.max() + round(.03 * tall)
    tail = low[behind:]
    double = [any(b[0] - a[1] > .04 * tall for a, b in zip(r, r[1:])) for r in map(runs, m[:, behind:].T)]
    return {"ears": [e[0] / tall for e in ears], "ear_tips": ears, "tail_low": float(tail.min()) if len(tail) > .1 * tall else None, "tail_reach": len(tail) / tall, "tails": 1 + (sum(double) > .05 * tall), "far": wide / tall}


def ends(mask):
    """The same from the front or from behind."""
    m = outline(mask)
    tall, wide = m.shape
    top, low = edges(m)
    stand = runs(m[-round(.05 * tall)])
    middle = (stand[0][0] + stand[-1][1]) / 2
    high = [(x - 1, *rest) for x, *rest in tips(np.pad(top, 1), tall)]      # an ear may be the widest part of it all
    pairs = [(a, b) for a in high for b in high if a[0] < middle < b[0] and abs(a[1] - b[1]) < .08 and min(b[0] - middle, middle - a[0]) > .04 * tall]
    out = {"legs": float(stand[-1][1] - stand[0][0]) / tall, "middle": float(middle), "ears": None, "far": wide / tall}
    if pairs:
        a, b = max(pairs, key=lambda p: p[0][2] + p[1][2])
        out |= {"ears": (b[0] - a[0]) / tall, "ear_height": (a[1] + b[1]) / 2, "turned": float(abs((a[0] + b[0]) / 2 - middle) / tall)}
    between = low[max(0, round(middle - .05 * tall)):round(middle + .05 * tall)]
    out["middle_low"] = float(between.min())
    square = np.zeros((tall, 2 * tall), bool)              # the middle of its feet in the middle, so that two of them can be laid on each other
    x0 = tall - round(middle)
    square[:, max(0, x0):x0 + wide] = m[:, max(0, -x0):]
    out["shape"] = square
    out["even"] = same(square, square[:, ::-1])
    return out


def same(a, b):
    """How much two outlines cover each other, 0 to 1. b is brought to the height of a."""
    if a.shape != b.shape:
        b = np.asarray(Image.fromarray(b).resize(a.shape[::-1], Image.NEAREST))
    return float((a & b).sum() / (a | b).sum())


def animal(left, front, back=None):
    """What is wrong with these pictures of one animal: {what: how bad, more than 1 is refused}. back may still be missing."""
    a, b = side(left), ends(front)
    bad = {"the side picture shows both ears, one before the other, as if the head were turned": abs(a["ears"][0] - a["ears"][-1]) / EARS if a["ears"] else 0,
           "the front picture is not straight from the front: something stands out on one side": (1 - b["even"]) / (1 - EVEN),
           "the side picture shows two tails": 2 * (a["tails"] > 1),
           "the head is turned in the front picture": b.get("turned", 0) / EARS}
    pictures = {"side": left, "front": front, **({"back": back} if back is not None else {})}
    bad |= {f"something hangs loose in the air in the {name} picture": loose(m) / LOOSE for name, m in pictures.items()}
    if back is None:
        return bad
    c = ends(back)
    hangs = a["tail_low"]
    bad |= {"the back picture is not straight from behind: something stands out on one side": (1 - c["even"]) / (1 - EVEN),
            "the head is turned in the back picture": c.get("turned", 0) / EARS,
            "ears are missing in one picture": 2. if (b["ears"] is None) != (c["ears"] is None) or bool(a["ears"]) != (b["ears"] is not None) else 0,
            "the ears stand wider apart in one of front and back": abs(b["ears"] - c["ears"]) / EARS if b["ears"] and c["ears"] else 0,
            "the ears are higher in one of front and back": abs(b["ear_height"] - c["ear_height"]) / EARS if b["ears"] and c["ears"] else 0,
            "the legs stand wider apart in one of front and back": abs(b["legs"] - c["legs"]) / LEGS,
            "the outline from behind is not the one from the front": (1 - same(b["shape"], c["shape"][:, ::-1])) / (1 - ALIKE)}
    if hangs is None:
        bad["a tail hangs down in the back picture and there is none in the side picture"] = max(0, .3 - c["middle_low"]) / .15
    else:                                                # a tail held up is hidden by the rump, or ends above the fork of the legs: nothing to compare
        bad["the tail hangs lower or higher from behind than from the side"] = max(hangs - c["middle_low"], c["middle_low"] - hangs if hangs < .3 else 0) / TAIL
        bad["the tail hangs lower from the front than from the side"] = (hangs - b["middle_low"]) / TAIL
    return bad


def wrong(bad):
    return [f"{what} ({much:.1f} times what is allowed)" for what, much in sorted(bad.items(), key=lambda x: -x[1]) if much > 1]


def cost(bad):
    return sum(max(0, v - 1) * 10 + max(v, 0) for v in bad.values())


def side_cost(left):
    """Which of several side pictures to go on with: ears that lie one behind the other, and a tail free of the legs. From behind the painter lets every tail hang to about a
    tenth of the height, whatever it is told (forty pictures, 27 December), so a side picture with such a tail finds its match."""
    a = side(left)
    return (abs(a["ears"][0] - a["ears"][-1]) / EARS if a["ears"] else 0) + (3 if a["tail_low"] is None else abs(a["tail_low"] - .13) / TAIL + max(0, .25 - a["tail_reach"]) * 10) + 5 * (a["tails"] - 1)


def head_box(mask, view, size):
    """x, y, width, height of a square round the head."""
    x0, y0, tall = box_of(mask)
    if view == "left":
        ears = side(mask)["ear_tips"]
        wide = (max(e[0] for e in ears) if ears else .3 * tall) + .25 * tall
        x = x0 - .05 * tall
    else:
        a = ends(mask)
        wide = max(.5 * tall, (a["ears"] or 0) * tall + .25 * tall)
        x = x0 + a["middle"] - wide / 2
    x, y = max(0, round(x)), max(0, round(y0 - .05 * tall))
    wide = min(round(wide), size[0] - x, size[1] - y)
    return x, y, wide, wide


def box_of(mask):
    """x, y, height of the animal in its picture."""
    m = np.asarray(mask.convert("L")) > 204
    rows, columns = np.flatnonzero(m.sum(1) > 1), np.flatnonzero(m.sum(0) > 1)
    return int(columns[0]), int(rows[0]), int(rows[-1] + 1 - rows[0])


def one_ear(picture, mask):
    """The side picture with the far ear taken away, when it shows next to the near one: painters turn an animal's head a little towards us, and no words stop them.
    From exactly the side the near ear covers it. The far ear stands nearer to the nose and is the lesser of the two; grey background takes its place."""
    x0, y0, tall = box_of(mask)
    ears = side(mask)["ear_tips"]
    if len(ears) < 2 or abs(ears[0][0] - ears[1][0]) < .02 * tall:
        return picture, False
    far, near = sorted(ears)[:2]
    top = tall - edges(outline(mask))[0] * tall          # rows from the top of the box
    between = far[0] + int(np.argmax(top[far[0]:near[0] + 1]))
    step, start = max(3, round(.01 * tall)), far[0]
    while start > step and (top[start - step] - top[start] > 3.2 * step or top[start] - top[far[0]] < .05 * tall):      # down the front of the ear, which is steep, to the forehead
        start -= step
    rise = np.clip((top[max(0, start - 8 * step)] - top[start]) / (8 * step), 0, 1) * .6    # flatter towards the top: how the forehead goes on
    slope = (between - near[0]) / max(1, top[between] - top[near[0]])        # the front edge of the near ear, straight on down
    v = np.asarray(picture.convert("RGB")).astype(float)
    yy, xx = np.mgrid[:v.shape[0], :v.shape[1]].astype(float)
    x, y = xx - x0, yy - y0
    edge = near[0] + slope * (y - top[near[0]])
    away = (x > start - 2 * step) & (x < edge - 1) & (y < top[start] - rise * (x - start)) & (y > -.03 * tall)
    grey = v[:, max(0, x0 + start - 8 * step - 6):max(1, x0 + start - 8 * step)].mean(1, keepdims=True)       # left of the ear in the same row
    free = (np.asarray(mask.convert("L")) < 20)[:, max(0, x0 + start - 8 * step - 6):max(1, x0 + start - 8 * step)].all(1)
    if free.any():
        first = np.flatnonzero(free)[np.flatnonzero(free) <= y0 + top[start]]
        grey[np.arange(len(grey)) > first.max()] = grey[first.max()] if len(first) else grey[0]
    grey = ndimage.gaussian_filter1d(grey, .02 * tall, axis=0)
    soft = np.asarray(Image.fromarray((away * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(1)))[..., None] / 255
    return Image.fromarray((v * (1 - soft) + grey * soft).clip(0, 255).astype("uint8")), True


def tail_box(mask):
    """x, y, width, height round the tail and the legs beside it, seen from behind; its middle is where a tail should end that ends at the knees."""
    x0, y0, tall = box_of(mask)
    wide, high = round(.44 * tall), round(.58 * tall)
    return max(0, round(x0 + ends(mask)["middle"] - wide / 2)), y0 + round(.45 * tall), wide, high


def inner(mask):
    """The outline without its rim, 3 % of the height wide."""
    m = np.asarray(mask.convert("L")) > 204
    return Image.fromarray(((ndimage.distance_transform_edt(m) > .03 * box_of(mask)[2]) * 255).astype("uint8"))


def patch(picture, box, painted, mask=None):
    """picture with only the box (x, y, width, height) taken from the repainted cut-out: soft edge, and the light of the old picture along it. Every other pixel stays.
    With the outline of the creature as mask, the background round it stays as well, so nothing new grows out of it."""
    x, y, w, h = box
    old = np.asarray(picture.convert("RGB").crop((x, y, x + w, y + h))).astype(float)
    new = np.asarray(painted.convert("RGB").resize((w, h), Image.LANCZOS)).astype(float)
    f = max(4, min(w, h) // 16)
    rim, inner = np.ones((h, w), bool), np.zeros((h, w), "uint8")
    rim[2 * f:h - 2 * f, 2 * f:w - 2 * f] = False
    inner[f:h - f, f:w - f] = 255
    new += np.median((old - new)[rim], 0)
    soft = np.asarray(Image.fromarray(inner).filter(ImageFilter.GaussianBlur(f / 3)))[..., None] / 255
    if mask is not None:
        near = Image.fromarray(ndimage.binary_dilation(np.asarray(mask.convert("L").crop((x, y, x + w, y + h))) > 100, iterations=3).astype("uint8") * 255)
        soft = soft * np.asarray(near.filter(ImageFilter.GaussianBlur(1.5)))[..., None] / 255
    out = picture.convert("RGB")
    out.paste(Image.fromarray((old * (1 - soft) + new * soft).clip(0, 255).astype("uint8")), (x, y))
    return out


def parts(mask):
    """Where the parts of a standing person are that painters get wrong, front or back view, arms held out: {"hand 1", "hand 2", "shoulder 1", "shoulder 2", "neck"} -> x, y, width, height.
    1 is on the left of the picture. ponytail: a hat, wings or a wide cape can hide a hand or a neck from this; what does not look like one is left out."""
    m = np.asarray(mask.convert("L")) > 204
    x0, y0, tall = box_of(mask)
    wide = [m[y0 + round(f * tall)].sum() for f in np.arange(.1, .24, .01)]
    neck = y0 + round((.1 + .01 * int(np.argmin(wide))) * tall)
    row = np.flatnonzero(m[neck])
    middle, half = (row[0] + row[-1]) / 2, max(np.ptp(row) / 2, .03 * tall)
    out = {"neck": (middle - 1.6 * half, neck - .08 * tall, 3.2 * half, .13 * tall)}
    arms = m[y0 + round(.3 * tall):y0 + round(.75 * tall)]
    columns = np.flatnonzero(arms.sum(0) > 1)
    for n, end, way in ((1, columns[0], 1), (2, columns[-1], -1)):
        near = np.flatnonzero(arms[:, min(end, end + way * round(.09 * tall)):max(end, end + way * round(.09 * tall))].any(1))
        if np.ptp(near) < .2 * tall:                     # else a cape or a wing reaches further than the hand
            centre, size = y0 + round(.3 * tall) + (near[0] + near[-1]) / 2, .17 * tall
            out[f"hand {n}"] = (end - .02 * tall if n == 1 else end + .02 * tall - size, centre - size / 2, size, size)
        shoulder = neck + .03 * tall
        out[f"shoulder {n}"] = (middle - way * .01 * tall - (.17 * tall if n == 1 else 0), shoulder, .17 * tall, .19 * tall)
    high, width = m.shape
    fit = {}
    for name, (x, y, w, h) in out.items():
        x, y = max(0, round(x)), max(0, round(y))
        fit[name] = (x, y, min(round(w), width - x), min(round(h), high - y))
    return fit


def plain(picture):
    """The outline of whatever stands on a painter's plain grey background, without the cutter and so without the card. The shadow at the feet may be in it: good enough for parts()."""
    v = np.asarray(picture.convert("RGB")).astype(float)
    side = max(4, v.shape[1] // 40)
    ground = ndimage.gaussian_filter1d(np.median(np.concatenate([v[:, :side], v[:, -side:]], 1), 1), 12, axis=0)[:, None]
    pieces, n = ndimage.label(ndimage.binary_opening(np.abs(v - ground).max(2) > 26, iterations=2))
    if not n:
        raise ValueError("there is nothing in the picture")
    return Image.fromarray(((pieces == np.bincount(pieces.ravel())[1:].argmax() + 1) * 255).astype("uint8"))


def lab(picture):
    """CIE Lab of a picture: lightness apart from colour, so that a shadow is no other colour."""
    v = np.asarray(picture.convert("RGB")).astype(float) / 255
    v = np.where(v > .04045, ((v + .055) / 1.055) ** 2.4, v / 12.92) @ np.array([[.4124, .2126, .0193], [.3576, .7152, .1192], [.1805, .0722, .9505]]) / (.9505, 1, 1.089)
    f = np.where(v > .008856, np.cbrt(v), 7.787 * v + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def fade(picture, mask, reach=14, least=16, sudden=.42):
    """How much of a part is a colour that runs into another one without an edge, in thousandths of it: cloth sprayed onto skin. 80 shoulders of 20 gods: the two on Vulcan's back
    that look so have 91 and 96, all others less than 45. ponytail: gold on fair skin is too near in colour to be seen (Bastet, 5); such a part has to be named in the order's "wrong"."""
    colour = np.stack([ndimage.gaussian_filter(c, 1.2) for c in np.moveaxis(lab(picture), -1, 0)[1:]], -1)
    wide = np.stack([ndimage.gaussian_filter(colour[..., k], 6) for k in (0, 1)], -1)
    slope = [np.stack([ndimage.sobel(wide[..., k], a) for k in (0, 1)], -1) for a in (0, 1)]
    best = np.argmax(slope[0] ** 2 + slope[1] ** 2, -1)[..., None]
    y, x = (np.take_along_axis(g, best, -1)[..., 0] for g in slope)
    n = np.hypot(x, y) + 1e-9
    rows, columns = np.mgrid[:y.shape[0], :y.shape[1]]
    along = np.stack([np.stack([ndimage.map_coordinates(colour[..., c], [rows + y / n * s, columns + x / n * s], order=1, mode="nearest") for c in (0, 1)], -1) for s in range(-reach, reach + 1, 2)])
    step = np.linalg.norm(np.diff(along, axis=0), axis=-1)
    total = np.linalg.norm(along[-1] - along[0], axis=-1)
    inside = ndimage.binary_erosion(np.asarray(mask.convert("L")) > 204, iterations=reach + 2)
    soft = inside & (total > least) & ((step[:-1] + step[1:]).max(0) < sudden * total) & (step.sum(0) < 1.35 * total)
    pieces, n = ndimage.label(ndimage.binary_opening(soft))
    return float(np.bincount(pieces.ravel())[1:].max() / soft.size * 1000) if n else 0.


def _cut(picture, box):
    x, y, w, h = box
    return picture.convert("RGB").crop((x, y, x + w, y + h))


def new_hem(before, after, box, long=60, most=.12):
    """How long the longest edge is, in pixels, that a repainted part has and the old one had not; 0 when it is too short for a hem, or when so much changed colour that more than a hem was painted."""
    a, b, body = _cut(before, box), _cut(after, box), _cut(plain(before), box)
    a, b = lab(a), lab(b)
    steep = [np.sqrt(sum(ndimage.gaussian_gradient_magnitude(p[..., k], 1.) ** 2 for k in range(3))) for p in (a, b)]
    new = (steep[1] > 4) & ~ndimage.binary_dilation(steep[0] > 3, iterations=3) & ndimage.binary_erosion(np.asarray(body.convert("L")) > 204, iterations=6)
    pieces, n = ndimage.label(ndimage.binary_dilation(new))
    longest = int(np.bincount(pieces.ravel(), new.ravel())[1:].max()) if n else 0
    return longest if longest >= long and (np.linalg.norm((b - a)[..., 1:], axis=-1) > 12).mean() <= most else 0


def kept(before, after, box=None):
    """How much of its outline a repainted part has kept, 0 to 1."""
    a, b = (np.asarray((_cut(plain(p), box) if box else plain(p)).convert("L")) > 204 for p in (before, after))
    return round(float((a & b).sum() / max(1, (a | b).sum())), 3)


def new_colour(before, after, box, name, least=.02):
    """How much of a part has turned to the colour of that name, 0 to 1; 0 when it is hardly anything, or less than half of what changed."""
    a, b, body = lab(_cut(before, box)), lab(_cut(after, box)), np.asarray(_cut(plain(before), box).convert("L")) > 204
    changed = (np.linalg.norm(b - a, axis=-1) > 15) & body
    right = changed & np.isin(_named(b.reshape(-1, 3)), (name,)).reshape(changed.shape)
    share = float(right.mean())
    return round(share, 3) if share >= least and right.sum() * 2 > changed.sum() else 0


def one_metal(before, after):
    """Whether a thing of coloured metal lost its grey parts: 0 when it did not, else more the less its colour changed as a whole (1 / Lab distance). Highlights on metal are grey as well, so the
    share is compared with that of the old picture: of six sistrums the three that a person takes for bronze all over have .38 to .56 of it, the three with grey left .81 to .97."""
    body = ndimage.binary_erosion(np.asarray(plain(before).convert("L")) > 204, iterations=2)
    a, b = lab(before)[body], lab(after.resize(before.size))[body]
    grey = [float((np.hypot(p[:, 1], p[:, 2])[p[:, 0] > 40] < 8).mean()) for p in (a, b)]
    return round(1 / (1 + float(np.linalg.norm(np.median(b, 0) - np.median(a, 0)))), 4) if grey[1] < .7 * grey[0] else 0


def _named(colours):
    """A word a painter knows for every Lab colour of a list."""
    light, a, b = colours.T
    turn = np.degrees(np.arctan2(b, a)) % 360
    hue = np.array(["red", "orange", "yellow", "green", "blue", "purple", "red"], object)[np.searchsorted([40, 84, 100, 190, 290, 335], turn, "right")]
    dark = np.array([{"orange": "brown", "yellow": "olive"}.get(h, f"dark {h}") for h in hue], object)
    grey = np.where(light > 64, "white", np.where(light > 28, "grey", "black"))
    return np.where(np.hypot(a, b) < np.where(light > 65, 14, 9), grey, np.where(light < 45, dark, hue))


def colour_name(picture):
    """The colour of a part in one word, from its lighter quarter: a neck stands in the shadow of the chin."""
    every = lab(picture).reshape(-1, 3)
    return str(_named(np.median(every[every[:, 0] >= np.percentile(every[:, 0], 75)], 0)[None])[0])

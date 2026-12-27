"""Eyes, nose and mouth of an animal's head, for face_marks.by_hand(): the painter puts coloured dots on a photograph of the head, and this finds them.

MediaPipe knows human faces only. numpy, scipy and Pillow; the painting itself is in make_god.py.
"""
import numpy as np
from PIL import Image
from scipy import ndimage

WORDS = ("Put five small flat round stickers on this face: one pure bright green sticker in the middle of each eye, one pure bright magenta sticker on the tip of the nose, one pure bright blue sticker on each of the "
         "two corners of the mouth. Keep the face, the head, their place and size, the light and the background exactly as they are.")
# What follows from the distance between the eyes: the middle of the four heads marked by hand (anubis, thoth, ganesh, cerberus). Shares of that distance, down from the eyes.
WIDE, TALL, BROW, DEPTH, CHIN, SIDE = .12, .085, -.205, .08, .42, .835
AGREE = .03                                              # how far apart the same dot may be in several pictures, in parts of the picture
MOVED = 16                                               # how much the picture beside the dots may change, of 255


class NoFace(ValueError):
    pass


def spots(before, after):
    """{"eyes": [...], "nose": [...], "mouth": [...]}: the middles of the dots in parts of the picture, left to right. before: the photograph, after: the same with dots."""
    size = before.size
    a, b = (np.asarray(p.convert("RGB").resize(size, Image.LANCZOS)).astype(int) for p in (before, after))
    new = np.abs(a - b).max(2) > 50
    r, g, u = b.transpose(2, 0, 1)
    out, dots = {}, np.zeros(new.shape, bool)
    for name, colour in (("eyes", (g > 140) & (g > 1.6 * r) & (g > 1.6 * u)), ("nose", (r > 150) & (u > 100) & (r > 1.9 * g) & (u > 1.5 * g)), ("mouth", (u > 140) & (u > 1.8 * r) & (u > 1.5 * g))):
        pieces, n = ndimage.label(ndimage.binary_opening(colour & new, iterations=2))
        found = []
        for i, where in enumerate(ndimage.find_objects(pieces), 1):
            high, wide = (s.stop - s.start for s in where)
            if .008 * size[0] < min(high, wide) and max(high, wide) < min(.12 * size[0], 2.2 * min(high, wide)) and (pieces[where] == i).mean() > .55:
                y, x = ndimage.center_of_mass(pieces == i)
                found.append((x / size[0], y / size[1]))
                dots |= pieces == i
        out[name] = sorted(found)
    out["moved"] = float(np.median(np.abs(a - b).mean(2)[~ndimage.binary_dilation(dots, iterations=round(.02 * size[0]))])) if dots.any() else 0.
    return out


def one(before, after):
    """The five places of one painted picture, or NoFace with what is wrong with them."""
    s = spots(before, after)
    if s["moved"] > MOVED:
        raise NoFace(f"the painter changed the picture beside the dots, by {s['moved']:.0f} of 255")
    if [len(s[k]) for k in ("eyes", "nose", "mouth")] != [2, 1, 2]:
        raise NoFace(f"{len(s['eyes'])} dots for the eyes, {len(s['nose'])} for the nose and {len(s['mouth'])} for the mouth, not 2, 1 and 2")
    (ax, ay), (bx, by) = s["eyes"]
    (nx, ny), ((cx, cy), (dx, dy)) = s["nose"][0], s["mouth"]
    apart, eye = bx - ax, (ay + by) / 2
    for fine, what in ((.06 < apart < .6, "the eyes are too near or too far from each other"), (abs(ay - by) < .15 * apart, "the eyes are not level"), (ax < .5 < bx and abs((ax + bx) / 2 - .5) < .08, "the eyes are not either side of the middle"),
                       (eye < ny and eye < min(cy, dy), "the nose or the mouth is above the eyes"), (abs(cy - dy) < .25 * apart and abs((cx + dx) / 2 - (ax + bx) / 2) < .2 * apart, "the mouth is not in the middle under the eyes")):
        if not fine:
            raise NoFace(what)
    return np.array([(ax, ay), (bx, by), (nx, ny), (cx, cy), (dx, dy)])


def marks(before, pictures):
    """face_by_hand from several dotted pictures of the same head: the middle one of each place. NoFace when fewer than two can be read, or when they disagree."""
    read, why = [], []
    for p in pictures:
        try:
            read.append(one(before, p))
        except NoFace as e:
            why.append(str(e))
    if len(read) < 2:
        raise NoFace(f"no face in {len(why)} of {len(pictures)} dotted pictures: " + "; ".join(why))
    if (far := float(np.ptp(np.array(read), 0).max() if len(read) == 2 else np.abs(np.array(read) - np.median(read, 0)).max())) > AGREE:
        raise NoFace(f"the dotted pictures disagree by {far:.3f} of the picture")
    (ax, ay), (bx, by), _, (cx, cy), (dx, dy) = np.median(read, 0)
    apart, middle, eye, mouth = bx - ax, (ax + bx) / 2, (ay + by) / 2, (cy + dy) / 2
    return {k: [round(float(n), 4) for n in v] if isinstance(v, tuple) else round(float(v), 4) for k, v in {
        "middle": middle, "eye": (apart / 2, eye, WIDE * apart, TALL * apart), "brow": eye + BROW * apart, "nose": eye + DEPTH * apart,
        "mouth": (mouth, (dx - cx) / 2 * .93), "chin": mouth + CHIN * apart, "side": SIDE * apart}.items()}

"""Eyes and mouth of an animal's head, for faces.by_hand(): the painter fills them with green on a photograph of the head, and this finds the green.

MediaPipe knows human faces only. numpy, scipy and Pillow; the painting itself is in make_god.py. One thing to a picture: five stickers of three colours in one picture came out
wrong on all four heads tried (27 December 2026), a filled eye was right in 18 pictures of 18.
"""
import numpy as np
from PIL import Image
from scipy import ndimage

KEEP = " Keep the shape of the face, the head, its place and size, everything else, the light and the background exactly as they are."
WORDS = {"eyes": "Colour both eyes of this animal, the whole opening between the lids of each eye, with one flat pure bright green, like two green lamps." + KEEP,
         "mouth": "This animal wears lipstick: its lips along the closed mouth, from one corner of the mouth to the other, are flat pure bright green." + KEEP}
NOSE = {"nose": "Paint the nose of this animal: the whole bare tip of the nose with both nostrils is one flat pure bright green, like a green ball." + KEEP}      # four-legged ones only: their muzzle comes towards us
# What follows from the distance between the eyes: the middle of the four heads marked by hand (anubis, thoth, ganesh, cerberus). Shares of that distance.
BROW, DEPTH, CHIN, SIDE = -.205, .08, .42, .835
LIPS = .7                                                # the painter's lips reach further out than the mouth that opens
AGREE = .03                                              # how far apart the same place may be in several pictures, in parts of the picture
MOVED = 16                                               # how much the picture beside the green may change, of 255


class NoFace(ValueError):
    pass


def green(before, after):
    """[(size, x, y, half its width, half its height)] of what turned green, largest first, in parts of the picture. NoFace when the rest of the picture changed too."""
    size = before.size
    a, b = (np.asarray(p.convert("RGB").resize(size, Image.LANCZOS)).astype(int) for p in (before, after))
    r, g, u = b.transpose(2, 0, 1)
    new = ndimage.binary_opening((g > 90) & (g > 1.4 * r) & (g > 1.4 * u) & (np.abs(a - b).max(2) > 40), iterations=2)
    if (moved := float(np.median(np.abs(a - b).mean(2)[~new]))) > MOVED:
        raise NoFace(f"the painter changed the rest of the picture by {moved:.0f} of 255")
    pieces, out = ndimage.label(new)[0], []
    for i, where in enumerate(ndimage.find_objects(pieces), 1):
        y, x = np.nonzero(pieces[where] == i)
        high, wide = (s.stop - s.start for s in where)
        out.append((len(x) / new.size, (x.mean() + where[1].start) / size[0], (y.mean() + where[0].start) / size[1], wide / 2 / size[0], high / 2 / size[1]))
    return sorted(out, reverse=True)


def two_eyes(before, after):
    """x, y, x, y, half width, half height of the two eyes."""
    found = green(before, after)
    if len(found) < 2 or found[1][0] < found[0][0] / 2 or len(found) > 2 and found[2][0] > found[1][0] / 4:
        raise NoFace(f"{len(found)} green places, not two eyes alike")
    (_, ax, ay, aw, ah), (_, bx, by, bw, bh) = sorted(found[:2], key=lambda f: f[1])
    apart, wide = bx - ax, (aw + bw) / 2
    for fine, what in ((.06 < apart < .6, "the eyes are too near or too far from each other"), (abs(ay - by) < .15 * apart, "the eyes are not level"),
                       (ax < .5 < bx and abs((ax + bx) / 2 - .5) < .08, "the eyes are not either side of the middle"), (.06 * apart < wide < .35 * apart, "the eyes are too small or too large")):
        if not fine:
            raise NoFace(what)
    return ax, ay, bx, by, wide, (ah + bh) / 2


def one_mouth(before, after):
    """x, y, half width of the mouth, or of the nose."""
    found = green(before, after)
    if not found or len(found) > 1 and found[1][0] > found[0][0] / 4:
        raise NoFace(f"{len(found)} green places, not one")
    return found[0][1:4]


def middle_of(read, before, pictures, what):
    """The middle reading of several pictures. NoFace when fewer than two can be read, or when they disagree about a place."""
    good, why = [], []
    for p in pictures:
        try:
            good.append(read(before, p))
        except NoFace as e:
            why.append(str(e))
    if len(good) < 2:
        raise NoFace(f"no {what} in {len(why)} of {len(pictures)} pictures: " + "; ".join(why))
    good = np.array(good)
    middle = np.median(good, 0)
    far = float((np.ptp(good, 0) if len(good) == 2 else np.abs(good - middle).max(0)).max())
    if far > AGREE:
        raise NoFace(f"the pictures disagree about the {what} by {far:.3f} of the picture")
    return middle.tolist()


def marks(before, eyes, mouth):
    """face_by_hand from several pictures of the same head with green eyes, and several with a green mouth."""
    ax, ay, bx, by, wide, tall = middle_of(two_eyes, before, eyes, "eyes")
    x, y, lips = middle_of(one_mouth, before, mouth, "mouth")
    apart, middle, eye = bx - ax, (ax + bx) / 2, (ay + by) / 2
    if y < eye + .3 * apart or abs(x - middle) > .2 * apart:
        raise NoFace("the mouth is not in the middle under the eyes")
    return {k: [round(n, 4) for n in v] if isinstance(v, tuple) else round(v, 4) for k, v in {
        "middle": middle, "eye": (apart / 2, eye, wide, tall), "brow": eye + BROW * apart, "nose": eye + DEPTH * apart,
        "mouth": (y, LIPS * lips), "chin": y + CHIN * apart, "side": SIDE * apart}.items()}


def fitted(picture, seen, raw):
    """The approved picture of a head moved and stretched so its eyes and mouth lie on those of the mesh's head, and the mesh's marks with the eyes
    and lips as large as they are in that picture. seen, raw: marks() of the two. NoFace when the heads are too unlike for one to go on the other."""
    apart, below = (raw["eye"][0] / seen["eye"][0], (raw["mouth"][0] - raw["eye"][1]) / (seen["mouth"][0] - seen["eye"][1]))
    if not (.7 < apart < 1.4 and .7 < below < 1.4 and .75 < apart / below < 1.33):
        raise NoFace(f"the picture's face would have to be stretched {apart:.2f} by {below:.2f}")
    w, h = picture.size
    moved = picture.transform((w, h), Image.AFFINE, (1 / apart, 0, (seen["middle"] - raw["middle"] / apart) * w, 0, 1 / below, (seen["eye"][1] - raw["eye"][1] / below) * h),
                              Image.BICUBIC, fillcolor=picture.getpixel((8, 8)))
    return moved, {**raw, "eye": [*raw["eye"][:2], round(seen["eye"][2] * apart, 4), round(seen["eye"][3] * below, 4)], "mouth": [raw["mouth"][0], round(seen["mouth"][1] * apart, 4)]}


def nose_too(picture, marks, was, now):
    """A fitted() picture stretched between eyes and mouth so its nose lies on the mesh's as well. was, now: how high the nose is in the two, in parts of the picture."""
    eye, mouth = marks["eye"][1], marks["mouth"][0]
    if not all(eye + .2 * (mouth - eye) < n < mouth for n in (was, now)) or not .5 < (now - eye) / (was - eye) < 2:
        raise NoFace("the noses are too far from each other")
    v = np.asarray(picture)
    rows = np.interp(np.arange(len(v)), np.array([0, eye, now, mouth, 1]) * len(v), np.array([0, eye, was, mouth, 1]) * len(v))
    low = np.clip(rows.astype(int), 0, len(v) - 2)
    part = (rows - low)[:, None, None]
    return Image.fromarray((v[low] * (1 - part) + v[low + 1] * part).round().astype("uint8"))

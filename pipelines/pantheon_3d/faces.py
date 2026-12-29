"""Give a finished god a moving face: finer triangles around it, lips that part, a mouth behind them, and the shapes below. numpy only.

The generated heads are one closed skin with painted eyes and lips, so every shape slides that skin along its own surface: the picture on it
moves with it. Places come from faces.json (MediaPipe's 478 points). Lengths are in eye spans: from the middle of one eye to the other.
"""
import numpy as np

SHAPES = ("blink", "wide", "browUpL", "browUpR", "browDown", "browSad", "smile", "frown", "open")
EYES = {"R": ((33, 246, 161, 160, 159, 158, 157, 173, 133), (33, 7, 163, 144, 145, 153, 154, 155, 133)),
        "L": ((362, 398, 384, 385, 386, 387, 388, 466, 263), (362, 382, 381, 380, 374, 373, 390, 249, 263))}   # upper lid, lower lid
BROWS = {"R": (70, 63, 105, 66, 107), "L": (300, 293, 334, 296, 336)}                                            # outer end to inner end
LIPS = ((78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308), (78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308))
CORNERS, NOSE, CHIN, SIDES = (61, 291), 1, 152, (234, 454)


def ease(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def bump(d):
    return np.exp(-.5 * d * d)


def by_hand(k):
    """The same 478 places from a few measures. Only those faces.py reads are real; the rest sit on the nose."""
    middle = k.get("middle", .5)
    m = np.tile([middle, k["nose"]], (478, 1)).astype(float)
    away, eye_y, wide, tall = k["eye"]
    across = np.linspace(-1, 1, 9)
    for side, way in (("R", -1), ("L", 1)):              # his right eye is on the left of the picture
        for lid, up in zip(EYES[side], (-1, 1)):
            m[list(lid)] = np.stack([middle + way * away + wide * across, eye_y - k.get("slant", 0) * way * wide * across + up * tall * np.sqrt(1 - across ** 2)], 1)
        m[list(BROWS[side])] = np.stack([middle + way * (away + wide * np.linspace(1.3, -1.2, 5)), k["brow"] + .15 * wide * np.linspace(1, -1, 5) ** 2], 1)
    for lip in LIPS:
        m[list(lip)] = np.stack([middle + k["mouth"][1] * np.linspace(-1, 1, 11), np.full(11, k["mouth"][0])], 1)
    corner_x, corner_y = k.get("corners", (k["mouth"][1] * 1.08, k["mouth"][0]))
    for i, x in zip(CORNERS, (-1, 1)):
        m[i] = middle + x * corner_x, corner_y
    m[NOSE], m[CHIN] = (middle, k["nose"]), (middle, k["chin"])
    for i, x in zip(SIDES, (-1, 1)):
        m[i] = middle + x * k["side"], eye_y
    return m


class Face:
    def __init__(self, marks, rows, head):
        """marks: 478 (x, y) in metres; rows: the skin's numbers; head: how much each point follows the head bone."""
        m = self.m = np.array(marks)
        self.eye = {s: m[[up[0], up[-1]]].mean(0) for s, (up, _) in EYES.items()}
        self.span = float(np.linalg.norm(self.eye["L"] - self.eye["R"]))
        self.lips = (m[list(LIPS[0])] + m[list(LIPS[1])]) / 2
        self.lips = self.lips[np.argsort(self.lips[:, 0])]
        self.mouth, self.half = self.lips[:, 0].mean(), np.ptp(self.lips[:, 0]) / 2
        p = rows["POSITION"]
        near = (head > .5) & (np.abs(p[:, 0] - m[NOSE, 0]) < .12 * self.span) & (np.abs(p[:, 1] - m[NOSE, 1]) < .2 * self.span)
        self.front = float(p[near, 2].max())             # the tip of the nose

    def sample(self, rows, head):
        """Take the front of the finer skin as the surface everything slides on."""
        self.skin = rows["POSITION"][(head > .5) & (rows["NORMAL"][:, 2] > .15) & self.inside(rows["POSITION"], 1.2)]

    def inside(self, p, grow=1.0):
        """Points on the front of the face: an oval around the marks, not deeper than the temples."""
        low, high = self.m.min(0), self.m.max(0)
        c, r = (low + high) / 2, (high - low) / 2 * grow + .1 * self.span
        return ((((p[:, :2] - c) / r) ** 2).sum(1) < 1.21) & (p[:, 2] > self.front - 1.25 * self.span)

    def lip(self, x):
        return np.interp(x, self.lips[:, 0], self.lips[:, 1])

    def depth(self, xy):
        """How far forward the skin is at these places, smoothed so that a lump in it does not travel to its neighbours."""
        out = np.empty(len(xy))
        for i in range(0, len(xy), 512):
            d = ((xy[i:i + 512, None] - self.skin[None, :, :2]) ** 2).sum(2)
            k = np.argpartition(d, 39, axis=1)[:, :40]
            w = np.exp(-np.take_along_axis(d, k, 1) / (2 * (.09 * self.span) ** 2)) + 1e-9
            out[i:i + 512] = (self.skin[k, 2] * w).sum(1) / w.sum(1)
        return out

    def moves(self, p, lower):
        """Shape -> how far each point travels. lower marks points that hang on the lower lip's side of the cut."""
        s, (x, y) = self.span, p[:, :2].T
        flat = {n: np.zeros((len(p), 2)) for n in SHAPES}
        for side, (up, low) in EYES.items():
            lids = [self.m[list(k)][np.argsort(self.m[list(k), 0])] for k in (up, low)]
            left, right = lids[0][0, 0], lids[0][-1, 0]
            top, bottom = (np.interp(x, k[:, 0], k[:, 1]) for k in lids)
            gap, reach = np.maximum(top - bottom, 0), .34 * s
            across = ease((x - left + .1 * s) / (.14 * s)) * ease((right + .1 * s - x) / (.14 * s))
            above = 1 - ease((y - top) / reach)
            up_here = np.where(y >= top, gap * above, np.where(y > bottom, y - bottom, 0)) * across
            flat["blink"][:, 1] -= .93 * up_here
            sample = np.linspace(left, right, 9)
            opening = (np.interp(sample, lids[0][:, 0], lids[0][:, 1]) - np.interp(sample, lids[1][:, 0], lids[1][:, 1])).max()
            squint = max(1, .16 * s / max(opening, .02 * s))             # eyes drawn nearly shut still open far enough to see
            flat["wide"][:, 1] += .42 * squint * up_here - .12 * np.where(y < bottom, gap * (1 - ease((bottom - y) / (.2 * s))), gap * np.clip((top - y) / np.maximum(gap, 1e-6), 0, 1)) * (y < top) * across
            brow = self.m[list(BROWS[side])]
            order = np.argsort(brow[:, 0])
            line = np.interp(x, brow[order, 0], brow[order, 1]) - .04 * s
            inner, outer = brow[-1, 0], brow[0, 0]
            t = np.clip((x - outer) / (inner - outer), -.4, 1.4)          # 0 at the temple, 1 beside the nose
            ends = ease((t + .4) / .4) * ease((1.4 - t) / .4)
            clear = ease((y - top) / np.maximum(line - top, .06 * s))     # the lid stays where it is
            hill = np.where(y > line, bump((y - line) / (.24 * s)), 1) * clear * ends
            flat["browUp" + side][:, 1] += .19 * s * hill * (.75 + .25 * np.sin(np.pi * np.clip(t, 0, 1)))
            flat["browDown"][:, 1] -= .15 * s * hill * (.25 + .75 * np.clip(t, 0, 1))
            flat["browDown"][:, 0] += .07 * s * hill * np.clip(t, 0, 1) * np.sign(inner - outer) * (t < 1.0)
            flat["browSad"][:, 1] += s * hill * (.2 * np.clip(t, 0, 1) ** 1.5 - .06 * (1 - np.clip(t, 0, 1)))
        for k, way in zip(CORNERS, (-1, 1)):                                                  # his right corner, his left corner
            cx, cy = self.m[k]
            d = np.hypot((x - cx) / (.3 * s), (y - cy) / (.27 * s))
            flat["smile"] += bump(d)[:, None] * (way * .13 * s, .17 * s)
            flat["frown"] += bump(d)[:, None] * (way * .03 * s, -.17 * s)
            cheek = bump(np.hypot((x - self.eye["R" if way < 0 else "L"][0]) / (.3 * s), (y - (self.eye["R"][1] + cy) / 2 - .05 * s) / (.2 * s)))
            flat["smile"][:, 1] += .07 * s * cheek
        middle = bump((x - self.mouth) / (.2 * s)) * bump((y - self.lip(x)) / (.22 * s))
        flat["smile"][:, 1] -= .03 * s * middle
        flat["frown"][:, 1] += .05 * s * middle

        drop, u = self.lip(x) - y, (x - self.mouth) / self.half
        rim = np.sqrt(np.clip(1 - u * u, 0, 1))                                               # the lower lip: an arc between the corners
        jaw = bump((x - self.mouth) / (1.0 * s))
        chin = self.lip(self.mouth) - self.m[CHIN, 1]
        down = (rim + (jaw - rim) * ease(drop / (.55 * chin))) * (1 - ease((drop - chin) / (1.1 * s)))
        flat["open"][:, 1] = np.where(lower, -.36 * s * down, .05 * s * rim * bump(drop / (.14 * s)))

        mask = ease((p[:, 2] - (self.front - 1.25 * s)) / (.45 * s))
        moved = {}
        for n, d in flat.items():
            d = d * mask[:, None]
            far = np.zeros((len(p), 3))
            far[:, :2] = d
            on = np.abs(d).max(1) > 1e-5
            if n != "open":                              # the skin slides over the skull; the jaw swings as one piece
                far[on, 2] = np.clip(self.depth(p[on, :2] + d[on]) - self.depth(p[on, :2]), -.12 * s, .12 * s) * mask[on]
            else:
                far[:, 2] = .12 * d[:, 1] * lower
            if n == "smile":
                far[:, 2] += .035 * s * mask * bump(np.hypot((np.abs(x - self.mouth) - .5 * s) / (.22 * s), (y - self.eye["R"][1] + .5 * s) / (.2 * s)))
            moved[n] = far * min(1, .048 / max(np.linalg.norm(far, axis=1).max(), 1e-9))   # metres: the biggest heads would tear past 5 cm
        return moved


def split(rows, faces, where):
    """Cut edges at the share `where(a, b)` gives for their two end places (nan: leave). Both sides of a seam get the same cut."""
    p = rows["POSITION"]
    edges = np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1)
    edges = np.unique(edges, axis=0)
    swap = np.array([tuple(a) > tuple(b) for a, b in zip(p[edges[:, 0]].tolist(), p[edges[:, 1]].tolist())])
    edges[swap] = edges[swap][:, ::-1]
    t = where(p[edges[:, 0]], p[edges[:, 1]])
    cut = np.isfinite(t)
    edges, t = edges[cut], t[cut][:, None]
    new = {k: np.concatenate([v, v[edges[:, 0]] * (1 - t) + v[edges[:, 1]] * t]).astype("f8") for k, v in rows.items()}
    ids = {}
    for i, (a, b) in enumerate(edges.tolist()):
        ids[a, b] = ids[b, a] = len(p) + i
    out = []
    for a, b, c in faces.tolist():
        mid = [ids.get(e) for e in ((a, b), (b, c), (c, a))]
        n = sum(m is not None for m in mid)
        if n == 0:
            out.append((a, b, c))
            continue
        while (mid[0] is None) if n == 1 else (mid[2] is not None) if n == 2 else False:   # turn it until the cuts are where the cases below want them
            a, b, c, mid = b, c, a, [mid[1], mid[2], mid[0]]
        if n == 1:
            out += [(a, mid[0], c), (mid[0], b, c)]
        elif n == 2:
            d1, d2 = (np.linalg.norm(new["POSITION"][i] - new["POSITION"][j]) for i, j in ((a, mid[1]), (mid[0], c)))
            out += [(mid[0], b, mid[1])] + ([(a, mid[0], mid[1]), (a, mid[1], c)] if d1 < d2 else [(a, mid[0], c), (mid[0], mid[1], c)])
        else:
            out += [(a, mid[0], mid[2]), (mid[0], b, mid[1]), (mid[2], mid[1], c), (mid[0], mid[1], mid[2])]
    return new, np.array(out)


def build(marks, rows, faces, head_joint, fine, arched=False):
    """rows: POSITION, NORMAL, TEXCOORD_0 and WEIGHTS (one column per bone). fine: longest edge near the eyes and mouth, in eye spans.
    Returns the finer skin, its triangles, shape -> movement, and the mouth behind the lips (points, triangles, first tooth triangle)."""
    face = Face(marks, rows, rows["WEIGHTS"][:, head_joint])
    s = face.span
    spots = np.array([face.eye["L"], face.eye["R"], (face.mouth, face.lip(face.mouth))])

    def too_long(a, b):
        mid = (a + b) / 2
        busy = np.min(np.linalg.norm(mid[:, None, :2] - spots[None], axis=2), axis=1) / s
        most = fine * s * (1 + 1.6 * ease((busy - .45) / .5))
        return np.where(face.inside(mid) & (np.linalg.norm(a - b, axis=1) > most), .5, np.nan)

    for _ in range(5):
        count = len(faces)
        rows, faces = split(rows, faces, too_long)
        if len(faces) == count:
            break

    # Chin and jaw belong to the skull: some of them were partly tied to the neck, and slid over the teeth when he turned his head.
    p, low, high = rows["POSITION"], face.m.min(0), face.m.max(0)
    away = np.sqrt((((p[:, :2] - (low + high) / 2) / ((high - low) / 2)) ** 2).sum(1))
    firm = ((1 - ease((away - 1.02) / np.where(p[:, 1] < face.m[CHIN, 1] + .1 * s, .75, .3))) * ease((p[:, 2] - (face.front - 1.25 * s)) / (.4 * s)))[:, None]
    rows["WEIGHTS"] = rows["WEIGHTS"] * (1 - firm) + firm * np.eye(rows["WEIGHTS"].shape[1])[head_joint]
    face.sample(rows, rows["WEIGHTS"][:, head_joint])
    ends = face.lips[0, 0], face.lips[-1, 0]

    def on_lips(a, b):
        fa, fb = a[:, 1] - face.lip(a[:, 0]), b[:, 1] - face.lip(b[:, 0])
        lo, hi = np.zeros(len(a)), np.ones(len(a))
        for _ in range(30):                              # the line has corners: search for the crossing
            mid = (lo + hi) / 2
            x, y = (a[:, :2] + (b[:, :2] - a[:, :2]) * mid[:, None]).T
            same = (y - face.lip(x) > 0) == (fa > 0)
            lo, hi = np.where(same, mid, lo), np.where(same, hi, mid)
        x = a[:, 0] + (b[:, 0] - a[:, 0]) * lo
        ok = ((fa > 0) != (fb > 0)) & (x > ends[0]) & (x < ends[1]) & (np.minimum(a[:, 2], b[:, 2]) > face.front - .6 * s)
        return np.where(ok, np.clip(lo, .001, .999), np.nan)

    before = len(rows["POSITION"])
    rows, faces = split(rows, faces, on_lips)
    p = rows["POSITION"]
    line = np.arange(before, len(p))                     # the points on the lip line; the triangles below it get their own copies
    off = p[:, 1] - face.lip(p[:, 0])
    off[line] = 0
    below = off[faces].sum(1) < 0                        # decided by the corners that are not on the line itself
    copy = np.arange(len(p))
    copy[line] = len(p) + np.arange(len(line))
    faces = np.where(below[:, None], copy[faces], faces)
    rows = {k: np.concatenate([v, v[line]]) for k, v in rows.items()}
    p = rows["POSITION"]
    lower = p[:, 1] < face.lip(p[:, 0])
    lower[line], lower[len(p) - len(line):] = False, True
    length = np.linalg.norm(rows["NORMAL"], axis=1, keepdims=True)
    rows["NORMAL"] = rows["NORMAL"] / np.maximum(length, 1e-9)
    follow = rows["WEIGHTS"][:, head_joint] * face.inside(p, 1.6)
    # A beard hangs below the marks: let the jaw carry it even where the neck bone has a share.
    moves = {n: d * follow[:, None] for n, d in face.moves(p, lower).items()}

    # Behind the lips: a dark hollow and the upper teeth, on one even curve that stays under the skin with the lips closed or open.
    xs = np.linspace(ends[0], ends[1], 9)
    skin = p[face.inside(p, 1.2) & (rows["WEIGHTS"][:, head_joint] > .5)]

    if arched:                                           # a muzzle ends just below its mouth: there the hollow has to go behind the throat
        throat = p[(rows["NORMAL"][:, 2] > .15) & (p[:, 2] > face.front - 2.5 * s)]

    def under(points, by, deep=False):
        """Push a row of points back, as one, until each is `by` behind the skin in front of it. deep: also behind the skin of the throat."""
        points = np.array(points)
        for q in points:
            if deep:
                near = throat[np.argsort(((throat[:, :2] - q[:2]) ** 2).sum(1))[:6]]
                points[:, 2] -= max(0, q[2] - (near[:, 2].min() - by * s))
            near = skin[(np.abs(skin[:, 0] - q[0]) < .1 * s) & (np.abs(skin[:, 1] - q[1]) < .1 * s) & (skin[:, 2] > face.front - .7 * s)]
            if len(near):
                points[:, 2] -= max(0, q[2] - (near[:, 2].min() - by * s))
        return points

    curve = np.polyval(np.polyfit(xs - face.mouth, face.depth(np.stack([xs, face.lip(xs)], 1)), 2), xs - face.mouth)
    hollow = np.concatenate([under([(face.mouth + (x - face.mouth) * wide, face.lip(face.mouth) + dy * s, z) for x, z in zip(xs, curve)], .1, arched)
                             for dy, wide in ((.12, 1), (0, 1), (-.16, 1), (-.3, .9), (-.42, .7))])
    drop = .14 * np.sqrt(1 - np.linspace(-1, 1, 9) ** 2) if arched else np.full(9, .14)      # straight across, the end teeth can hang out of a small mouth like fangs
    teeth = np.concatenate([under([(face.mouth + (x - face.mouth) * (.66 if arched else .84), face.lip(x) + (.07 - d) * s, z) for x, z, d in zip(xs, curve, row)], .03) for row in (0 * drop, drop)])
    teeth[:, 2] = np.tile(teeth.reshape(2, 9, 3)[:, :, 2].min(0), 2)
    hollow[:, 2] = np.minimum(hollow[:, 2], np.tile(teeth[:9, 2], 5) - .05 * s)
    if arched:                                           # between a row at the lips and one behind the throat the sheet would cut through the chin
        depth = hollow[:, 2].reshape(5, 9)
        depth[2:4] = np.minimum(depth[2:4], depth[3:5])
        depth[2] = np.minimum(depth[2], depth[3])
    grid = lambda r: [t for j in range(r - 1) for i in range(8) for a in [j * 9 + i] for t in ((a, a + 9, a + 10), (a, a + 10, a + 1))]
    return rows, faces, moves, (hollow, grid(5), teeth, grid(2))

"""Joints and weights of a four-legged animal, found on its own mesh: no marks (Blender axes: Z up, facing -Y; its left is +X). numpy + scipy.

find(points, faces) fills the body with small cubes and reads them: four paws on the floor, the thick trunk, each leg climbed from its paw to the
trunk, the neck and the tail where they leave it. A body that does not read as one animal on four legs raises NotAnAnimal with the reason.
"""
import math
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage
from scipy.optimize import least_squares
from scipy.sparse import coo_array
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import ConvexHull, QhullError, cKDTree
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parent / "blender"))
from skeleton import step, to_segment                                              # noqa: E402

PARENTS = {"C_Hips": None, "C_Spine": "C_Hips", "C_Spine2": "C_Spine", "C_Chest": "C_Spine2", "C_Neck": "C_Chest", "C_Head": "C_Neck",
           "C_Tail1": "C_Hips", "C_Tail2": "C_Tail1", "C_Tail3": "C_Tail2", "C_Tail4": "C_Tail3"}
for _s in "LR":
    PARENTS |= {f"{_s}_Shoulder": "C_Chest", f"{_s}_UpperArm": f"{_s}_Shoulder", f"{_s}_Forearm": f"{_s}_UpperArm", f"{_s}_ForePaw": f"{_s}_Forearm",
                f"{_s}_Thigh": "C_Hips", f"{_s}_Shin": f"{_s}_Thigh", f"{_s}_Hock": f"{_s}_Shin", f"{_s}_HindPaw": f"{_s}_Hock"}
NAMES = list(PARENTS)
CUBES = 144                                 # to the body's height
TILT = 12                                   # degrees a body may lean and still be put on its feet


class NotAnAnimal(ValueError):
    pass


def settled(points, faces):
    """The turn that puts the body on the floor as it would come to rest there: a picture taken from a little above gives a body whose hind paws hang in the air."""
    tri = points[faces]
    area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    middle = (tri.mean(1) * area[:, None]).sum(0) / area.sum()
    try:
        hull = ConvexHull(points)
    except (QhullError, ValueError) as e:                # flat, a line, too few points, or not numbers
        raise NotAnAnimal("the surface has no volume") from e
    down = hull.equations[:, 2] < -math.cos(math.radians(TILT))
    for normal, (a, b, c) in zip(hull.equations[down, :3], points[hull.simplices[down]]):
        t, u = np.linalg.solve(np.stack([b - a, c - a], 1)[:2], (middle - a)[:2])
        if t >= 0 and u >= 0 and t + u <= 1:            # the side of its hull it stands on: the one under its middle
            axis = np.cross(normal, [0, 0, -1])
            angle = np.linalg.norm(axis)
            return Rotation.from_rotvec(axis * (math.asin(angle) / angle if angle else 0)).as_matrix()
    return np.eye(3)                                    # further off than TILT: not ours to put right


class Solid:
    """The filled body. at() gives the middles of cubes in body heights."""

    def __init__(self, points, faces):
        self.low, self.size = points.min(0) - 3 / CUBES, 1 / CUBES
        shape = np.ceil((points.max(0) - self.low) * CUBES).astype(int) + 3
        skin = np.zeros(shape, bool)
        tri = points[faces]
        longest = np.max(np.linalg.norm(tri - np.roll(tri, 1, 1), axis=2), 1)
        steps = np.maximum(1, np.ceil(longest * CUBES * 1.6)).astype(int)
        for n in np.unique(steps):                      # every triangle dotted finer than the cubes
            i, j = np.array([(i, j) for i in range(n + 1) for j in range(n + 1 - i)]).T / n
            for part in np.array_split(tri[steps == n], 1 + (steps == n).sum() * len(i) // 3_000_000):
                dots = part[:, 0, None] * (1 - i - j)[:, None] + part[:, 1, None] * i[:, None] + part[:, 2, None] * j[:, None]
                skin[tuple(((dots.reshape(-1, 3) - self.low) * CUBES).astype(int).T)] = True
        self.full = ndimage.binary_fill_holes(skin)
        if self.full.sum() < 1.25 * skin.sum():           # the surface has cracks: a cube is inside when two of the three slices through it say so
            votes = np.zeros(shape, np.int8)
            for axis in range(3):
                flat = ndimage.generate_binary_structure(3, 1) & (np.arange(3).reshape([3 if a == axis else 1 for a in range(3)]) == 1)
                votes += ndimage.binary_fill_holes(skin, flat)
            self.full = skin | ndimage.binary_opening(votes >= 2)
        if self.full.sum() < 1.25 * skin.sum():
            raise NotAnAnimal("the surface has open holes: it cannot be filled")
        parts, n = ndimage.label(ndimage.binary_dilation(self.full, np.ones((3, 3, 3))))     # parts a hair apart belong together
        parts *= self.full
        sizes = ndimage.sum_labels(self.full, parts, np.arange(1, n + 1))
        if n > 1 and np.sort(sizes)[-2] > .02 * sizes.sum():
            raise NotAnAnimal(f"a loose piece of {np.sort(sizes)[-2] / sizes.sum():.0%} of the body lies apart from it")
        self.full = parts == 1 + np.argmax(sizes)

    def at(self, index):
        return self.low + (np.asarray(index) + .5) * self.size


def hangs_down(solid, pieces):
    """Which of five pieces on the floor is a tail: the one far outside the other four. None when no piece is."""
    where = np.array([solid.at(q)[:, :2].mean(0) for q in pieces])
    for i in range(5):
        four = np.delete(where, i, 0)
        if np.linalg.norm(where[i] - four.mean(0)) > 1.3 * np.linalg.norm(four - four.mean(0), axis=1).max():
            return i


def on_the_floor(solid):
    """The pieces that stand on the floor when the body is cut above it: ([(cubes, 3)] one per paw, the same five at the highest cut that keeps a hanging
    tail apart, or None). Toes are apart low down and legs together high up, so the cut that gives four over the longest stretch of heights is the one."""
    counts, cuts = [], []
    for k in range(5, CUBES // 4):
        parts, n = ndimage.label(solid.full[:, :, :k + 3], np.ones((3, 3, 3)))
        down = np.setdiff1d(np.unique(parts[:, :, :3 + round(.05 * CUBES)]), 0)
        sizes = ndimage.sum_labels(parts > 0, parts, down) if len(down) else np.zeros(0)
        keep = down[sizes > .12 * sizes.max()] if len(down) else down      # a loose crumb is no paw
        counts.append(len(keep)); cuts.append((parts, keep))
    tails = {}
    for k in np.flatnonzero(np.array(counts) == 5):
        pieces = [np.argwhere(cuts[k][0] == i) for i in cuts[k][1]]
        i = hangs_down(solid, pieces)
        if i is not None:
            tails[k] = pieces[:i] + pieces[i + 1:] + [pieces[i]]
    if len(tails) >= .04 * CUBES:
        return tails[list(tails)[len(tails) // 3]][:4], tails[max(tails)]
    good = np.array(counts) == 4
    if good.sum() < .04 * CUBES:
        most = int(np.bincount([c for c in counts if c]).argmax()) if any(counts) else 0
        raise NotAnAnimal(f"{most} feet on the floor, not four" if most else "nothing stands on the floor")
    parts, keep = cuts[np.flatnonzero(good)[len(np.flatnonzero(good)) // 3]]
    return [np.argwhere(parts == i) for i in keep], None


def part_tail(solid, pieces, trunk):
    """Open a slit between a hanging tail and the legs it touches, so that the tail holds on to the rump alone."""
    ways = Ways(solid)
    legs, tail = (ways.far(ways.id[tuple(np.concatenate(q).T)]) for q in (pieces[:4], pieces[4:]))
    leg, hers = np.zeros((2, *solid.full.shape), bool)
    leg[tuple(ways.cubes[legs <= tail].T)] = hers[tuple(ways.cubes[tail < legs].T)] = True
    under = np.zeros_like(leg)
    under[:, :, :int(np.argwhere(trunk)[:, 2].mean())] = True           # above the middle of the trunk it is rump
    solid.full &= ~(hers & under & ~trunk & ndimage.binary_dilation(leg, np.ones((3, 3, 3))))


def trunk_of(solid):
    """The thick middle of the body: what a ball of just over half its greatest thickness can reach."""
    deep = ndimage.distance_transform_edt(solid.full)
    ball = .55 * deep.max()
    thick = ndimage.distance_transform_edt(deep < ball) < ball
    parts, n = ndimage.label(thick)
    return parts == 1 + np.argmax(ndimage.sum_labels(thick, parts, np.arange(1, n + 1)))


def heading(solid, trunk):
    """Degrees to turn the body about Z so its long axis lies along Y, the end nearest the mesher's front view (-Y) in front."""
    xy = solid.at(np.argwhere(trunk))[:, :2]
    spread, axes = np.linalg.eigh(np.cov(xy.T))
    if spread[1] < 1.35 * spread[0]:
        raise NotAnAnimal(f"the body is round seen from above (length to width {math.sqrt(spread[1] / spread[0]):.2f}): no telling where its front is")
    x, y = axes[:, 1] * (1 if axes[1, 1] < 0 else -1)
    return math.degrees(math.atan2(-x, -y))


def turned(points, degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return points @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]])


class Ways:
    """Shortest ways through the inside of the body."""

    def __init__(self, solid):
        self.cubes = np.argwhere(solid.full)
        self.where = solid.at(self.cubes)
        self.id = np.full(solid.full.shape, -1)
        self.id[tuple(self.cubes.T)] = np.arange(len(self.cubes))
        rows, cols, far = [], [], []
        for d in np.ndindex(3, 3, 3):
            d = np.array(d) - 1
            if tuple(d) > (0, 0, 0):
                to = self.id[tuple((self.cubes + d).T)]
                rows.append(np.flatnonzero(to >= 0)); cols.append(to[to >= 0]); far.append(np.full(len(rows[-1]), np.linalg.norm(d) / CUBES))
        self.graph = coo_array((np.concatenate(far), (np.concatenate(rows), np.concatenate(cols))), (len(self.cubes),) * 2).tocsr()

    def ids(self, mask):
        return self.id[mask & (self.id >= 0)]

    def far(self, start, inside=None):
        graph = self.graph
        if inside is not None:                          # only through these cubes
            keep = coo_array((np.ones(inside.sum()), (np.flatnonzero(inside),) * 2), graph.shape).tocsr()
            graph = keep @ graph @ keep
        return dijkstra(graph, directed=False, indices=start, min_only=True)

    def path(self, far, step=.012):
        """The middle line of a limb: (distance, middle) of every slice of cubes equally far from its start."""
        ok = np.isfinite(far)
        band = (far[ok] / step).astype(int)
        n = np.bincount(band)
        line = np.stack([np.bincount(band, self.where[ok, i]) / np.maximum(n, 1) for i in range(3)], 1)
        line = ndimage.gaussian_filter1d(line[n > 0], 1, axis=0, mode="nearest")
        return (np.flatnonzero(n) + .5) * step, line

    def share(self, far, what, step=.012):
        """What part of each slice of path() is `what`."""
        ok = np.isfinite(far)
        band = (far[ok] / step).astype(int)
        n = np.bincount(band)
        return (np.bincount(band, what[ok]) / np.maximum(n, 1))[n > 0]


LOW = .18                                   # wrist and ankle, in parts of the height of shoulder or hip
ELBOW, HOCK, STIFLE = .46, .39, .66         # where a leg usually bends, in parts of the way from wrist or ankle up to the body; the mesh may say otherwise


def parts_of(line):
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    return along / along[-1]


def bends(line, usual, ways):
    """Where a middle line bends, in parts of its length: where straight bones through these points stay closest to it. usual: the usual places, a mild
    preference that decides on a straight leg. ways: +1 this joint points back (+Y), -1 forward."""
    along = parts_of(line)
    some = np.flatnonzero((along > .15) & (along < .85))
    best = None
    for picks in ([(i,) for i in some] if len(usual) == 1 else [(i, j) for i in some for j in some if along[j] - along[i] > .14]):
        at = [0, *picks, len(line) - 1]
        miss = 0
        for a, b in zip(at, at[1:]):
            d = line[b] - line[a]
            t = np.clip((line[a:b] - line[a]) @ d / (d @ d), 0, 1)
            miss += ((line[a:b] - line[a] - t[:, None] * d) ** 2).sum()
        cost = miss / len(line) / .006 ** 2 + sum(((along[i] - u) / .06) ** 2 for i, u in zip(picks, usual))
        for k, way in enumerate(ways):                  # a knee that would bend the wrong way
            a, m, b = (line[at[k + n]] for n in range(3))
            t = (m - a) @ (b - a) / ((b - a) @ (b - a))
            cost += (max(0, -way * (m - a - t * (b - a))[1]) / .01) ** 2
        if best is None or cost < best[0]:
            best = cost, picks
    return along[list(best[1])]


def sharpen(line, bent):
    """(indices, places) of the joints at these parts of the line."""
    picks = [int(np.argmin(abs(parts_of(line) - b))) for b in bent]
    at = [0, *picks, len(line) - 1]

    def off(joints):                                    # slices cut every corner short: move the joints out to where the straight parts meet
        full = np.concatenate([line[:1], joints.reshape(-1, 3), line[-1:]])
        rows = [(joints - line[list(picks)].ravel()) * .5]
        for k, (a, b) in enumerate(zip(at, at[1:])):
            d, q = full[k + 1] - full[k], line[a + 1:b] - full[k]
            rows.append((q - np.outer(q @ d / (d @ d), d)).ravel())
        return np.concatenate(rows)
    return picks, least_squares(off, line[list(picks)].ravel()).x.reshape(-1, 3)


def thickest(deep, solid, start, step, stop):
    """Follow the middle of the body along Y from cube `start` to y index `stop`: the deepest point of each slice near the last one."""
    out, (i, j, k) = {}, start
    r = round(.03 * CUBES)
    while True:
        near = deep[max(i - r, 0):i + r + 1, j, max(k - r, 0):k + r + 1]
        a, b = np.unravel_index(np.argmax(near), near.shape)
        if near[a, b] <= 0:
            break
        i, k = max(i - r, 0) + a, max(k - r, 0) + b
        out[j] = solid.at((i, j, k))
        if j == stop:
            break
        j += step
    return out


def find(points, faces, again=False):
    """The animal's joints. points: (n, 3), Z up, any size. -> dict: at {bone: place}, points (turned to face -Y, feet on 0, height 1), turn (degrees), height,
    and, for weights(), what every cube of the body belongs to."""
    points = np.asarray(points, float)
    lean = settled(points, faces) if again is False else np.eye(3)
    points = points @ lean.T
    height = np.ptp(points[:, 2])
    points = (points - [*(points.min(0) + points.max(0))[:2] / 2, points[:, 2].min()]) / height
    solid = Solid(points, faces)
    on_the_floor(solid)
    turn = heading(solid, trunk_of(solid)) if again is False else again
    points = turned(points, turn)
    solid = Solid(points, faces)
    (paws, hanging), trunk = on_the_floor(solid), trunk_of(solid)
    if hanging:
        part_tail(solid, hanging, trunk)
    ways = Ways(solid)
    in_trunk = trunk[tuple(ways.cubes.T)]
    # who is who
    where = np.array([solid.at(q).mean(0) for q in paws])
    order = np.argsort(where[:, 1])
    if where[order[2], 1] - where[order[1], 1] < .08:
        raise NotAnAnimal("front and hind paws do not stand apart")
    names = {}
    for end, pair in (("front", order[:2]), ("hind", order[2:])):
        left, right = sorted(pair, key=lambda i: -where[i, 0])
        if where[left, 0] - where[right, 0] < .06:
            raise NotAnAnimal(f"the {end} paws do not stand beside each other")
        names["L", end], names["R", end] = left, right
    fars = {}
    for leg, i in names.items():
        q = paws[i]
        fars[leg] = ways.far(ways.id[tuple(q[q[:, 2] <= q[:, 2].min() + 1].T)])
    legs = list(names)
    table = np.stack([fars[leg] for leg in legs])
    nearest = np.argmin(table, 0)
    # climb each leg until the slices are body: trunk, or as near to another paw
    climb, toes = {}, []
    for n, leg in enumerate(legs):
        dist, line = ways.path(fars[leg])
        body = np.flatnonzero(ways.share(fars[leg], in_trunk | (nearest != n)) > .3)
        end = body[0] if len(body) else len(line) - 1
        if line[:end + 1, 2].max() < .15:
            raise NotAnAnimal(f"the {leg[1]} {'left' if leg[0] == 'L' else 'right'} leg joins the body right above the floor")
        climb[leg] = dist[:end + 1], line[:end + 1]
        up = np.flatnonzero(line[:, 2] > .13)[0]
        foot = paws[names[leg]]
        toes.append(np.mean(solid.at(foot[foot[:, 2] <= foot[:, 2].min() + round(.03 * CUBES)]), 0)[1] - line[up, 1])
    if np.mean(toes) > .02 and np.sum(np.array(toes) > 0) >= 3 and again is False:
        return find(points * height, faces, again=180.0) | {"turn": turn + 180, "lean": lean}           # paws point forward: this one was given back to front
    if np.mean(toes) > -.01 and abs(turn) > 60 and again is False:
        raise NotAnAnimal(f"the body stands {abs(turn):.0f} degrees off its front view and its paws do not say where the front is")
    # the middle of the body, from hips to shoulders
    deep = ndimage.distance_transform_edt(solid.full)
    ends = {}
    for end in ("front", "hind"):
        tops = [climb[s, end][1] for s in "LR"]
        ends[end] = np.mean([t[np.flatnonzero(t[:, 2] > t[:, 2].max() - .03)[0]] for t in tops], 0)
    start = np.array(np.unravel_index(np.argmax(np.where(trunk, deep, 0)), deep.shape))
    j = {end: int((ends[end][1] - solid.low[1]) * CUBES) for end in ends}
    line = thickest(deep, solid, start, -1, min(j["front"], start[1])) | thickest(deep, solid, start, 1, max(j["hind"], start[1]))
    if not {j["front"], j["hind"]} <= set(line):
        raise NotAnAnimal("the body has no thick middle from hips to shoulders")
    back = np.array([line[k] for k in range(j["front"], j["hind"] + 1)])
    back[:, [0, 2]] = ndimage.gaussian_filter1d(back[:, [0, 2]], 4, axis=0, mode="nearest")
    if len(back) < .15 * CUBES:
        raise NotAnAnimal("shoulders and hips are in the same place")
    at, far_at, entry = {}, {}, {}
    along = lambda t: np.array([np.interp(t, np.linspace(0, 1, len(back)), back[::-1, i]) for i in range(3)])         # 0 hips, 1 shoulders
    at["C_Hips"], at["C_Spine"], at["C_Spine2"], at["C_Chest"] = along(0), along(.3), along(.6), along(.88)
    limbs, bent = {}, {}
    for (s, end), (dist, line) in climb.items():
        spine = back[0 if end == "front" else -1]
        top = np.flatnonzero(line[:, 2] > line[:, 2].max() - .03)[0]
        joint = line[top].copy()
        inward = np.linalg.norm(line[-1, :2] - joint[:2])
        joint[2] = line[:, 2].max() if inward > .06 else max(joint[2], spine[2])       # legs set on from outside keep their own top; others go up into the body
        low = np.flatnonzero(line[:, 2] > LOW * joint[2])[0]
        limb = np.concatenate([line[low:top], joint[None]])
        if len(limb) < 8:
            raise NotAnAnimal(f"the {end} legs are too short to bend")
        limbs[s, end] = limb, np.concatenate([dist[low:top], [dist[top] + np.linalg.norm(joint - line[top])]])
        bent[s, end] = bends(limb, (ELBOW,), (1,)) if end == "front" else bends(limb, (HOCK, STIFLE), (1, -1))
    for (s, end), (limb, reach) in limbs.items():
        dist, joint, spine = climb[s, end][0], limb[-1], back[0 if end == "front" else -1]
        picks, places = sharpen(limb, (bent["L", end] + bent["R", end]) / 2)            # left and right are the same animal
        bones = ("UpperArm", "Forearm", "ForePaw") if end == "front" else ("Thigh", "Shin", "Hock", "HindPaw")
        for bone, i, place in zip(bones, (len(limb) - 1, *picks[::-1], 0), (joint, *places[::-1], limb[0])):
            at[f"{s}_{bone}"], far_at[f"{s}_{bone}"] = place, reach[i]
        entry[s, end] = dist[-1]
        if end == "front":
            blade = spine + [0, .04, 0]
            blade[0] += .6 * (joint[0] - spine[0])
            blade[2] += .5 * deep[tuple(((spine - solid.low) * CUBES).astype(int))] / CUBES
            at[f"{s}_Shoulder"] = blade
    # what is no leg: neck and head on one end, a tail on the other
    limb = np.zeros(len(ways.cubes), bool)
    for n, leg in enumerate(legs):
        limb |= (nearest == n) & (fars[leg] < entry[leg])
    chest, rump = back[0], back[-1]
    girth = {}
    cube = lambda place: ways.id[tuple(((place - solid.low) * CUBES).astype(int))]
    to_chest, to_rump = ways.far([cube(chest)]), ways.far([cube(rump)])
    for name, centre, bone in (("neck", chest, "C_Chest"), ("tail", rump, "C_Hips")):
        r = deep[tuple(((centre - solid.low) * CUBES).astype(int))] / CUBES
        girth[name] = r
        outside = np.zeros(solid.full.shape, bool)
        d = ways.where - centre
        ahead = d[:, 1] < .6 * r if name == "neck" else (d[:, 1] > 0) & (to_rump < to_chest)
        outside[tuple(ways.cubes[(np.linalg.norm(d, axis=1) > 1.08 * r) & ahead & ~limb].T)] = True
        parts, n = ndimage.label(outside)
        sizes = ndimage.sum_labels(outside, parts, np.arange(1, n + 1)) if n else np.zeros(0)
        label = parts[tuple(ways.cubes.T)]
        reach = np.zeros(n)
        for i in np.flatnonzero(sizes > 20):
            piece = d[label == i + 1]
            away = np.linalg.norm(piece, axis=1)
            if name == "neck" or abs(piece[away < away.min() + .03, 0].mean()) < .75 * r:       # a tail comes out of the middle, a haunch does not
                reach[i] = away.max()
        girth[name + " part"] = None
        if name == "neck":
            if not n or sizes.max() < .02 * len(ways.cubes):
                raise NotAnAnimal("no neck or head in front of the shoulders")
            mine = label == 1 + np.argmax(sizes)
        else:
            if not n or reach.max() < r + .1:           # a stump or no tail: its bones stay small, inside the rump
                for i in range(4):
                    at[f"C_Tail{i + 1}"] = rump + [0, r * (.5 + .12 * i), 0]
                continue
            mine = np.isin(label, 1 + np.flatnonzero(reach > .8 * reach.max()))
        far = np.where(mine, to_chest if name == "neck" else to_rump, np.inf)
        dist, line = ways.path(far)
        size = np.bincount((far[mine] / .012).astype(int)); size = size[size > 0]
        way = line[int(.3 * len(line))] - centre
        root = centre + .85 * r * way / np.linalg.norm(way)        # where the neck or tail comes out of the round of the body
        if name == "neck":
            a, b = 1, max(3, int(np.searchsorted(dist, dist[0] + .6 * (dist[-1] - dist[0]))))
            widest = a + int(np.argmax(size[a:]))
            thin = int(np.argmin(size[:widest + 1])) if widest > 2 else 0
            if not (thin and size[thin] < .75 * size[widest]):        # a neck as thick as the head: the head starts where it usually does
                thin = int(np.searchsorted(dist, dist[0] + .3 * (dist[-1] - dist[0])))
            at["C_Neck"], at["C_Head"], far_at["C_Neck"], far_at["C_Head"] = root, line[thin], dist[0], dist[thin]
        else:
            cuts = np.linspace(0, .8, 4)
            for i, c in enumerate(cuts):
                t = dist[0] + c * (dist[-1] - dist[0])
                at[f"C_Tail{i + 1}"] = root if i == 0 else np.array([np.interp(t, dist, line[:, q]) for q in range(3)])
                far_at[f"C_Tail{i + 1}"] = t
        girth[name + " part"] = far
    return {"at": at, "points": points, "lean": lean, "turn": turn, "height": float(height), "solid": solid, "ways": ways, "legs": legs, "nearest": nearest, "fars": fars,
            "entry": entry, "far_at": far_at, "back": back, "neck": girth["neck part"], "tail": girth["tail part"], "limb": limb, "trunk": in_trunk,
            "tips": {leg: solid.at(paws[i][paws[i][:, 2] <= paws[i][:, 2].min() + 3]) for leg, i in names.items()}}


def weights(found, faces):
    """(vertices, bones in the order of NAMES), rows sum to 1, at most four bones each. Every point takes the bones of the piece of body it lies on, by its
    way through the inside of the body and not through the air: so a paw never holds on to the paw beside it, nor a shin to a folded thigh."""
    p, at, solid, ways, far_at = (found[k] for k in ("points", "at", "solid", "ways", "far_at"))
    apart, close = cKDTree(ways.where).query(p)
    apart = apart > .04                                 # a crumb in the air hangs on the body, not on a leg
    w = {n: np.zeros(len(p)) for n in NAMES}
    # body: along the spine; a spike or crystal on it moves as one piece with the spot it grows from
    y = p[:, 1].copy()
    core = ndimage.binary_dilation(found["trunk"][ways.id] & (ways.id >= 0), iterations=2)
    loose = np.ones(len(ways.cubes), bool)
    for part in (found["neck"], found["tail"]):
        if part is not None:
            loose &= ~np.isfinite(part)
    loose &= ~found["limb"] & ~core[tuple(ways.cubes.T)]
    grid = np.zeros(solid.full.shape, bool)
    grid[tuple(ways.cubes[loose].T)] = True
    parts, n = ndimage.label(grid)
    touch = ndimage.binary_dilation(core, iterations=2) & grid
    label = parts[tuple(ways.cubes.T)]
    for i in range(1, n + 1):
        root = touch & (parts == i)
        if root.any():
            y[label[close] == i] = solid.at(np.argwhere(root))[:, 1].mean()
    spine = ["C_Hips", "C_Spine", "C_Spine2", "C_Chest"]
    level = np.stack([np.ones(len(p))] + [step(at[b][1] + .05, at[b][1] - .05, y) for b in spine[1:]] + [np.zeros(len(p))])
    for i, b in enumerate(spine):
        w[b] = np.maximum(level[i] - level[i + 1], 0)

    def claim(share, parts):
        for b in NAMES:
            w[b] = w[b] * (1 - share)
        for b, part in parts.items():
            w[b] += share * part

    def chain(far, bones, soft):
        """Which bone of a row each distance belongs to; far_at says where each begins."""
        level = [np.ones(len(far))] + [step(far_at[b] - soft, far_at[b] + soft, far) for b in bones[1:]] + [np.zeros(len(far))]
        return {b: level[i] - level[i + 1] for i, b in enumerate(bones)}

    for part, bones in ((found["neck"], ["C_Neck", "C_Head"]), (found["tail"], [f"C_Tail{i}" for i in range(1, 5)])):
        if part is not None:
            far = part[close]
            has = np.isfinite(far)
            far = np.where(has, far, 0)
            claim(has * step(far_at[bones[0]] - .02, far_at[bones[0]] + .08, far), chain(far, bones, .035))
    for s, sign in (("L", 1), ("R", -1)):               # over the shoulder blade the skin slides with it a little
        d = to_segment(p, at[f"{s}_Shoulder"], at[f"{s}_UpperArm"])
        claim(.5 * (1 - step(.05, .13, d)) * step(0, .6, sign * (p[:, 0] - at["C_Chest"][0]) / abs(at[f"{s}_UpperArm"][0] - at["C_Chest"][0])), {f"{s}_Shoulder": 1})
    own = np.array([leg[0] for leg in found["legs"]])[found["nearest"][close]]
    for n, (s, end) in enumerate(found["legs"]):
        bones = [f"{s}_{b}" for b in (("ForePaw", "Forearm", "UpperArm") if end == "front" else ("HindPaw", "Hock", "Shin", "Thigh"))]
        far = np.where(found["nearest"][close] == n, found["fars"][s, end][close], np.inf)
        far = np.where(np.isfinite(far), far, 99.)
        top = at[bones[-1]]
        end_at, joint_at = found["entry"][s, end], far_at[bones[-1]]
        middle = at["C_Chest" if end == "front" else "C_Hips"][0]
        side = step(.15, .75, (p[:, 0] - middle) / (top[0] - middle))
        low = far < end_at - .06                        # clear of the body: all leg
        until = end_at - .06 + side * max(joint_at - end_at + .02, 0)      # on its outer side a thigh is thigh up to the joint, inside it gives way to the belly
        share = (1 - step(until, max(joint_at, end_at) + .06, far)) * np.where(low, 1, side) * ~apart
        # a row of paw, shank ... in reach order: each bone begins where the one below it ends
        starts = [far_at[b] for b in bones[:-1]]
        level = [np.ones(len(p))] + [step(a - w, a + w, far) for a, w in zip(starts, (.025, .055, .055))] + [np.zeros(len(p))]
        claim(share, {b: level[i] - level[i + 1] for i, b in enumerate(bones)})
    table = np.stack([w[n] for n in NAMES], 1)
    # soften over the surface; points that share a place are one point, so seams and hair cracks do not open
    long = np.linalg.norm(p[faces[:, 0]] - p[faces[:, 1]], axis=1).mean()
    pairs = cKDTree(p).query_pairs(min(.006, .25 * long), output_type="ndarray")
    _, same = connected_components(coo_array((np.ones(len(pairs)), pairs.T), (len(p),) * 2), directed=False)
    edges = np.unique(np.sort(same[np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])], 1), axis=0)
    size = same.max() + 1
    first = np.zeros(size, int)
    first[same] = np.arange(len(p))
    table, own = table[first], own[first]
    rows = np.concatenate([edges[:, 0], edges[:, 1]]), np.concatenate([edges[:, 1], edges[:, 0]])
    around = coo_array((np.ones(len(rows[0])), rows), (size, size)).tocsr()
    count = np.maximum(around.sum(1), 1)[:, None]
    whole = (table > .9999).any(1) & np.isin(np.argmax(table, 1), [i for i, b in enumerate(NAMES) if b.endswith("Paw")])
    paw = table[whole]                                  # a paw is one stiff piece, or it would creep on the floor
    for _ in range(int(np.clip((.03 / long) ** 2, 1, 12))):      # as wide on a fine mesh as on a coarse one
        table = .5 * table + .5 * (around @ table) / count
        for s in "LR":                                  # and never across: a leg holds only what is nearest to one of its own side's paws
            table[np.ix_(own != s, [i for i, b in enumerate(NAMES) if b[0] == s])] = 0
        table /= table.sum(1, keepdims=True)
        table[whole] = paw
    small = np.sort(table, 1)[:, -4][:, None]
    table = np.where(table >= small, table, 0)
    table = np.where(table > .004, table, 0)
    return (table / table.sum(1, keepdims=True))[same]

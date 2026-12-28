"""Finger joints for a finished pack, and a fist round what the god holds. numpy only.

add({"full": glb, "lean": glb}) -> (the same packs with finger bones, a record of what was found). Nobody marks anything: the fingers are found on
the skin of the full pack by how far each point is from the wrist, and laid on the lean one. The usual names: J_Bip_R_Thumb1..3, Index, Middle, Ring,
Little. Where fingers have grown together the hand is a mitten, thumb and Middle1..3 for the rest. A hand that cannot be read stays as it was.
The bones rest in the grip (the hand with the item) or slightly curled (the other), so no clip but GIVE and TAKE needs to say anything about them.
"""
import heapq
import json
import math

import numpy as np

import walk
from finish import values


def unit(v):
    return v / np.linalg.norm(v)


def ease(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


class Unreadable(Exception):
    """This hand stays as it was; the text says why."""


def surface(points, triangles, near):
    """The welded, finer skin around a hand: (points, triangles, rows of the corners it was made from)."""
    _, first, same = np.unique(np.round(points, 5), axis=0, return_index=True, return_inverse=True)
    t = same.reshape(-1)[triangles[near[triangles].any(1)]]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 2] != t[:, 0])]
    used, t = np.unique(t, return_inverse=True)
    t, p = t.reshape(-1, 3), points[first[used]]
    for _ in range(2):
        e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
        e, at = np.unique(e, axis=0, return_inverse=True)
        a, b, c = at.reshape(3, -1) + len(p)
        p = np.concatenate([p, p[e].mean(1)])
        t = np.concatenate([np.stack(k, 1) for k in ((t[:, 0], a, c), (a, t[:, 1], b), (c, b, t[:, 2]), (a, b, c))])
    return p, t


def links(p, t):
    e = np.unique(np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1), axis=0)
    out = [[] for _ in p]
    for a, b, d in zip(*e.T.tolist(), np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1).tolist()):
        out[a].append((b, d))
        out[b].append((a, d))
    return out


def travel(p, near, start):
    """How far each point is from the wrist along the skin; inf where it does not hang on the hand. start: {point: distance}."""
    far, heap = np.full(len(p), np.inf), [(d, i) for i, d in start.items()]
    for d, i in heap:
        far[i] = d
    heapq.heapify(heap)
    while heap:
        d, i = heapq.heappop(heap)
        if d > far[i]:
            continue
        for j, step in near[i]:
            if d + step < far[j]:
                far[j] = d + step
                heapq.heappush(heap, (d + step, j))
    return far


def branches(far, near, least):
    """Fingers are what hangs together above a level and is apart from the rest. From the tips down: when two pieces meet and both are longer than
    `least`, that is a fork. Returns [(tip, where it joins the others, its points)], the last one is what is left at the wrist."""
    top, piece, out = {}, np.full(len(far), -1), []
    parent = {}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    members = {}
    for i in np.argsort(-far):
        i = int(i)
        if not np.isfinite(far[i]):
            continue
        parent[i], top[i], members[i] = i, i, [i]
        for r in sorted({find(j) for j, _ in near[i] if j in parent} - {i}, key=lambda r: far[top[r]]):
            me = find(i)
            short, long_ = sorted((me, r), key=lambda k: far[top[k]])
            if far[top[short]] - far[i] > least:
                out += [(top[short], float(far[i]), members[short])]
                members[short] = []                      # what lies below the fork belongs to neither finger
                out += [(top[long_], float(far[i]), list(members[long_]))]
            parent[short] = long_
            members[long_] += members[short]
    # a finger is listed at each of its forks: the first one up from the tip is where it is free
    free = {}
    for tip, at, points in out:
        if tip not in free or at > free[tip][0]:
            free[tip] = (at, points)
    deepest = {}
    for tip, at, _ in out:
        deepest[tip] = min(deepest.get(tip, 9), at)
    return [(tip, at, np.array(points), deepest[tip]) for tip, (at, points) in free.items()]


FORK = .012                                              # metres: a bump shorter than this is no finger
NAMES = ("Index", "Middle", "Ring", "Little")
RELAXED = (14, 24, 14)                                   # degrees at the three joints of a hand that does nothing
LIMIT = (88, 105, 75)                                    # as far as each joint of a finger goes
TWIST, BEND = 120, 60                                    # degrees: how far forearm and wrist may turn to meet a shaft
SKIN = .0015                                             # fingertips are soft: this deep into a shaft counts as touching it


def about(axis, degrees):
    a = math.radians(degrees)
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * k @ k


def degrees(m):
    return math.degrees(math.acos(np.clip((np.trace(m) - 1) / 2, -1, 1)))


class Hand:
    """One hand read from the skin, in metres from its wrist joint: f runs to the fingertips, n out of the palm, g across it to the thumb."""

    def __init__(self, points, triangles, held, along, side):
        """points from the wrist; held: how much each follows the hand bone; along: from elbow to wrist."""
        self.side = side
        p, t = surface(points, triangles, held > .5)
        if len(p) < 300:
            raise Unreadable("too little skin follows this hand")
        near, s = links(p, t), p @ along
        ring = np.flatnonzero((s < .012) & (np.linalg.norm(p - np.outer(s, along), axis=1) < .06))
        far = travel(p, near, {int(i): float(s[i]) for i in ring})
        on = np.isfinite(far)
        if on.sum() < 300:
            raise Unreadable("the hand does not hang on its wrist")
        longest = far[on].max()
        found = [b for b in branches(far, near, FORK) if far[b[0]] > .45 * longest]
        if len(found) < 2:
            raise Unreadable("no thumb stands apart from the fingers")
        found.sort(key=lambda b: far[b[0]])
        thumb, fingers = found[0], found[1:]
        if thumb[1] > min(b[1] for b in fingers) + 1e-6 or longest - thumb[1] < .04:
            raise Unreadable("the shortest finger is not the one that parts lowest: no thumb to be sure of")
        self.p, self.far, self.near = p, far, near
        area = np.linalg.norm(np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]), axis=1)
        self.area = np.zeros(len(p))
        np.add.at(self.area, t.ravel(), np.repeat(area, 3))
        self.area *= on
        is_thumb = np.zeros(len(p), bool)
        is_thumb[thumb[2]] = True
        rest = on & ~is_thumb
        self.five = len(fingers) == 4
        knuckle = min([.52 * longest] + ([min(b[1] for b in fingers) - .006] if self.five else []))
        band = rest & (abs(far - knuckle) < .012)
        self.f = unit(self.middle(band))
        q = p[band] - self.middle(band)
        q -= np.outer(q @ self.f, self.f)
        lateral = np.linalg.eigh((q * self.area[band, None]).T @ q)[1][:, -1]
        toward = self.middle(is_thumb) - self.middle(band)
        lateral = unit(lateral - self.f * (lateral @ self.f))
        self.g = lateral * np.sign(lateral @ toward)
        self.n = np.cross(self.f, self.g) if side == "L" else np.cross(self.g, self.f)
        # joints
        across = p @ self.g
        low, high = np.quantile(across[band], (.03, .97))
        self.width = high - low
        self.at, self.parent, share = {}, {}, {}
        if self.five:
            fingers.sort(key=lambda b: -(p[b[2]] @ self.g).mean())
            lines = [(n, b, high - (i + .5) / 4 * (high - low)) for i, (n, b) in enumerate(zip(NAMES, fingers))]
        else:
            lines = [("Middle", None, (low + high) / 2)]
        owner = np.zeros((len(p), len(lines)))
        if self.five:
            step_ = (high - low) / 4
            for i, (_, b, x) in enumerate(lines):
                base = b[2][far[b[2]] < b[1] + .012]
                lean = np.clip((far - knuckle) / max(b[1] - knuckle, .004), 0, 1)
                owner[:, i] = np.exp(-((across - (x + lean * (across[base].mean() - x))) / (.38 * step_)) ** 2) + 1e-12
            owner /= owner.sum(1, keepdims=True)
            for i, (_, b, _) in enumerate(lines):
                owner[b[2]] = np.eye(4)[i]
        else:
            owner[:] = 1
        self.fork, self.knuckle, self.tips = thumb[1], knuckle, {}
        turned = np.zeros(len(p))
        for i, (name, b, x) in enumerate(lines):
            mine = rest & (owner[:, i] > .5)
            end = far[mine].max()
            if end - knuckle < .03:
                raise Unreadable(f"the {name} finger is only {end - knuckle:.3f} m long")
            stops = [knuckle, knuckle + .47 * (end - knuckle), knuckle + .77 * (end - knuckle)]
            level = [ease((far - a + w) / (2 * w)) for a, w in zip(stops, (.010, .007, .006))] + [np.zeros(len(p))]
            for k, a in enumerate(stops):
                spot = self.middle(mine & (abs(far - a) < .005))
                if k == 0:
                    spot += self.g * (x - spot @ self.g)
                bone = f"{name}{k + 1}"
                self.at[bone], self.parent[bone] = spot, f"{name}{k}" if k else "Hand"
                share[bone] = owner[:, i] * (level[k] - level[k + 1]) * rest
            self.tips[name] = self.middle(mine & (far > end - .006))
            turned += level[0] * owner[:, i] * rest
        end = far[thumb[2]].max()
        half = (self.fork + end) / 2
        mcp, ip = (self.middle(is_thumb & (abs(far - a) < .006)) for a in (self.fork + .006, half))
        self.at |= {"Thumb1": .35 * mcp, "Thumb2": mcp, "Thumb3": ip}
        self.parent |= {"Thumb1": "Hand", "Thumb2": "Thumb1", "Thumb3": "Thumb2"}
        self.tips["Thumb"] = self.middle(is_thumb & (far > end - .006))
        line = self.at["Thumb2"] - self.at["Thumb1"]
        t_ = np.clip((p - self.at["Thumb1"]) @ line / (line @ line), 0, 1)
        away = np.linalg.norm(p - self.at["Thumb1"] - np.outer(t_, line), axis=1)
        thick = np.linalg.norm(p[is_thumb & (abs(far - self.fork - .006) < .006)] - mcp, axis=1).mean()
        base = np.where(is_thumb, 1, ease(t_ / .8) * (1 - ease((away - 1.1 * thick) / (1.2 * thick))) * (1 - turned)) * on
        two, three = (ease((far - a + .007) / .014) * is_thumb for a in (self.fork + .008, half))
        share |= {"Thumb1": base * (1 - two), "Thumb2": base * two * (1 - three), "Thumb3": base * three}
        self.bones = list(self.at)
        self.share = np.stack([share[b] for b in self.bones], 1)
        for _ in range(3):                               # soften over the skin
            e = self.edges = np.array([(i, j) for i, row in enumerate(near) for j, _ in row]) if not hasattr(self, "edges") else self.edges
            total, count = np.zeros_like(self.share), np.bincount(e[:, 0], minlength=len(p))[:, None]
            np.add.at(total, e[:, 0], self.share[e[:, 1]])
            self.share = .5 * self.share + .5 * total / np.maximum(count, 1)
        self.is_thumb, self.rest = is_thumb, rest
        self.curl = np.cross(self.f, self.n)             # turning about this closes a finger
        self.bent = {}
        for name in self.tips:
            if name != "Thumb":
                chain = [self.at[f"{name}{k}"] for k in (1, 2, 3)] + [self.tips[name]]
                ways = [math.degrees(math.atan2((b - a) @ self.n, (b - a) @ self.f)) for a, b in zip(chain, chain[1:])]
                self.bent[name] = [ways[0], ways[1] - ways[0], ways[2] - ways[1]]      # what the mesh is already closed by

    def middle(self, which):
        if not which.any() or not self.area[which].sum():
            raise Unreadable("a finger has a hole in it")
        return np.average(self.p[which], axis=0, weights=self.area[which])

    def shares(self, points):
        """The finger bones' part of these points of the same hand, drawn on another mesh."""
        out = np.empty((len(points), len(self.bones)))
        for i, q in enumerate(points):
            d = np.linalg.norm(self.p - q, axis=1)
            k = np.argsort(d)[:4]
            w = 1 / (d[k] + 1e-5) ** 2
            out[i] = w @ self.share[k] / w.sum()
        return out

    def moved(self, turns, points=None, share=None):
        """The skin with these bone turns, in the hand's own axes."""
        points, share = (self.p, self.share) if points is None else (points, share)
        whole, place = {"Hand": np.eye(3)}, {"Hand": np.zeros(3)}
        out = points * (1 - share.sum(1))[:, None]
        for i, b in enumerate(self.bones):
            up = self.parent[b]
            place[b] = place[up] + whole[up] @ (self.at[b] - self.at.get(up, np.zeros(3)))
            whole[b] = whole[up] @ turns.get(b, np.eye(3))
            out += share[:, i, None] * ((points - self.at[b]) @ whole[b].T + place[b])
        return out

    def closed(self, name, angles):
        return {f"{name}{k + 1}": about(self.curl, a) for k, a in enumerate(angles)}

    def curled(self, target):
        """Every finger closed to these angles, counting what the mesh is already closed by; never opened."""
        turns = {}
        for name, bent in self.bent.items():
            turns |= self.closed(name, [min(max(t - max(b, 0), 0), t) for t, b in zip(target, bent)])
        return turns

    def grip(self, radius):
        """(bone turns, middle of the shaft, facts) of a fist round a shaft along g. Each joint closes until its part of the finger touches."""
        own = self.share.argmax(1)
        palm = np.isfinite(self.far) & (self.share.sum(1) < .3) & (abs(self.p @ self.g - self.at.get("Middle1") @ self.g) < .5 * self.width)
        along = self.at["Middle1"] @ self.f - radius * math.tan(math.radians(30))      # in the crook of palm and fingers when these bend by 60 degrees
        q = self.p[palm]
        off = q @ self.f - along
        under = abs(off) < radius
        if not under.any():
            raise Unreadable("the shaft would miss the palm")
        depth = ((q[under] @ self.n) + np.sqrt(radius ** 2 - off[under] ** 2)).max() - SKIN
        centre = along * self.f + depth * self.n + self.g * (self.at["Middle1"] @ self.g)
        gap = lambda skin: np.linalg.norm((skin - centre) - np.outer((skin - centre) @ self.g, self.g), axis=1) - radius
        turns = {}
        for name, bent in self.bent.items():
            angles = [0., 0., 0.]
            for k in range(3):
                part = np.isin(own, [self.bones.index(f"{name}{j + 1}") for j in range(k, 3 if k == 2 else k + 1)]) & (self.share.max(1) > .5)
                for a in np.arange(0, LIMIT[k] - max(bent[k], 0) + 2, 2.):
                    angles[k] = a
                    if gap(self.moved(self.closed(name, angles), self.p[part], self.share[part])).min() < -SKIN:
                        angles[k] = max(a - 1, 0)
                        break
            # then all three together: every part near the shaft, none inside it
            mine = np.isin(own, [self.bones.index(f"{name}{j + 1}") for j in range(3)]) & (self.share.max(1) > .5)
            rows, share, part = self.p[mine], self.share[mine], own[mine]
            parts = [part == b for b in np.unique(part)]

            def loose(x):
                d = gap(self.moved(self.closed(name, x), rows, share))
                return 1e6 * min(d.min() + SKIN, 0) ** 2 + 100 * sum(max(d[k].min(), 0) for k in parts) + .002 * abs(x[1] - x[0]) + .004 * abs(x[2] - .6 * x[1])
            room = np.array([top - max(b, 0) for top, b in zip(LIMIT, bent)])
            tight = -np.clip(bent, 0, 30)                # a hand modelled half closed opens a little round a thick shaft
            rng, x = np.random.default_rng(7), np.array(angles)
            best = loose(x)
            for i in range(500):
                y = np.clip(x + rng.normal(size=3) * 18 * (1 - i / 520), tight, np.maximum(room, 0))
                if (c := loose(y)) < best:
                    x, best = y, c
            turns |= self.closed(name, x)
        # the thumb comes from the other side: look for the turn that lays it on the shaft, clear of the fingers
        mine = np.isin(own, [self.bones.index(f"Thumb{k}") for k in (1, 2, 3)]) & (self.share.max(1) > .4)
        rows, share = self.p[mine], self.share[mine]
        pad = own[mine] == self.bones.index("Thumb3")
        fist = self.moved(turns)[self.rest & (self.share.sum(1) > .5)][::3]
        straight = unit(self.tips["Thumb"] - self.at["Thumb2"])
        rng = np.random.default_rng(7)

        def lay(x):
            base = x[:3]
            size = np.linalg.norm(base)
            made = {"Thumb1": about(base / size, size) if size > 1e-6 else np.eye(3)}
            bend = unit(np.cross(straight, centre + self.g * ((self.at["Thumb2"] - centre) @ self.g) - self.at["Thumb2"]))
            return {**made, "Thumb2": about(bend, x[3]), "Thumb3": about(bend, x[4])}

        def cost(x):
            skin = self.moved(lay(x), rows, share)
            d = gap(skin)
            tip = skin[pad]
            way = unit((tip.mean(0) - centre) - self.g * ((tip.mean(0) - centre) @ self.g))
            crowd = np.linalg.norm(tip[::4, None] - fist[None], axis=2).min()
            return (4e4 * np.minimum(d + SKIN / 2, 0).min() ** 2 * 10 + 300 * max(d[pad].min(), 0) + 60 * max(np.quantile(d[pad], .3), 0) + 1.2 * (1 - way @ self.n) + 1.0 * abs(way @ self.f + .2)
                    + 200 * max(.004 - crowd, 0) + 8 * abs((tip.mean(0) - self.at["Middle1"]) @ self.g) / self.width * .3 + .0002 * (np.linalg.norm(x[:3]) ** 2 / 9 + x[3] ** 2 / 25 + x[4] ** 2 / 25))
        low, high = np.array([-55, -55, -55, -10, -5.]), np.array([55, 55, 55, 60, 75.])
        ends, size = [], np.array([25, 25, 25, 20, 20.])
        across = np.cross(self.g, self.n)                # turning about this brings the thumb in front of the palm
        for start in (0 * self.f, 45 * across, 40 * across + 25 * self.curl, 40 * across - 25 * self.curl):
            x = np.append(start, (15, 20))
            best = cost(x)
            for i in range(700):
                y = np.clip(x + rng.normal(size=5) * size * (1 - i / 720), low, high)
                if np.linalg.norm(y[:3]) <= 60 and (c := cost(y)) < best:
                    x, best = y, c
            ends.append((best, x))
        turns |= lay(min(ends, key=lambda e: e[0])[1])
        return turns, centre, self.fit(turns, centre, radius)

    def fit(self, turns, centre, radius, points=None, share=None):
        """How the closed hand lies on the shaft, in millimetres: how deep the skin goes in, and how far each finger's nearest skin stays off."""
        points, share = (self.p, self.share) if points is None else (points, share)
        skin = self.moved(turns, points, share)
        d = np.linalg.norm((skin - centre) - np.outer((skin - centre) @ self.g, self.g), axis=1) - radius
        own, most = share.argmax(1), share.max(1) > .4
        out = {}
        for name in self.tips:
            part = most & np.isin(own, [self.bones.index(f"{name}{k}") for k in (1, 2, 3)])
            if part.any():
                out[name] = round(1000 * float(d[part].min()), 1)
        palm = np.isfinite(self.far) & (self.share.sum(1) < .3) if points is self.p else share.sum(1) < .3
        out["Palm"] = round(1000 * float(d[palm].min()), 1)
        return {"deepest_mm": round(float(max(0, -min(out.values()))), 1), "nearest_mm": out}


OPEN, HELD = (0, 0, 0), (40, 46, 26)
# How a hand takes and gives something with weight. The times are read off Handcraft's own clips (github.com/kevintngo/handcraft @ af2c578e, MIT, (c) 2026 Kevin Ngo), frames at 60 a second:
FRAME = .55 * .8 / 60                                    # one of them in a clip's seconds. The room plays GIVE and TAKE at .8, and has the parcel in the air for .33 s: at Handcraft's own pace it would fly through shut fingers, so all of it is .55 as long
SHUTS = {"Little": (43, 25), "Ring": (45, 21), "Middle": (44, 28), "Index": (46, 30), "Thumb": (52, 26)}      # Case, "Lift a case handle": when each finger begins to close and how long it takes
OPENS = {"Thumb": (111, 30), "Little": (114, 34), "Ring": (119, 33), "Middle": (122, 31), "Index": (124, 28)}      # OfferRing, "Offer a ring": the thumb clears first
LAG = (5, 13)                                            # shut until the load comes on, a light thing and a heavy one: Cup, "Cup a ball", 74 to 79; Case, 76 to 89
YIELD = 16, 40                                           # Case: from grip until the wrist has given in most, and until it has settled
GIVES = (3, 15)                                          # degrees the wrist gives in at most, Cup and Case; Case then stays at .45 of it
RISES = 7, 31, 9                                         # OfferRing: frames after the thumb lets go until the wrist begins to come up, until it is highest, and degrees for a heavy thing
FIRM = 3                                                 # degrees tighter before the lift: ours, Handcraft presses the fingertips flat instead
WEIGHT = .5                                              # 0 a feather, 1 as much as he can carry in one hand
ENDS = 1.6                                               # seconds of GIVE and TAKE; he lifts from .2 to .6 when he gives, and from 1 to 1.3 when he has taken
REACH = .24
THIN, SLIM, THICK = .008, .028, .042                                 # metres: the radius of what a fist can close round


class File:
    """A GLB taken apart: its document and the bytes of each view, so that numbers can be swapped."""

    def __init__(self, glb):
        size = int.from_bytes(glb[12:16], "little")
        self.doc, blob = json.loads(glb[20:20 + size]), glb[28 + size:]
        self.views = [blob[v.get("byteOffset", 0):][:v["byteLength"]] for v in self.doc["bufferViews"]]
        self.index = {n.get("name", "").removeprefix("J_Bip_"): i for i, n in enumerate(self.doc["nodes"])}

    def read(self, i):
        a = self.doc["accessors"][i]
        view = {**self.doc["bufferViews"][a["bufferView"]], "byteOffset": 0}
        return np.array(values({"accessors": [{**a, "bufferView": 0}], "bufferViews": [view]}, self.views[a["bufferView"]], 0))

    def write(self, rows, kind, code="<f4", target=None):
        a = np.asarray(rows, code)
        self.views.append(a.tobytes())
        self.doc["bufferViews"].append({"buffer": 0, "byteLength": len(self.views[-1]), **({"target": target} if target else {})})
        self.doc["accessors"].append({"bufferView": len(self.views) - 1, "componentType": {"f": 5126, "u": 5121}[a.dtype.kind], "count": len(a), "type": kind,
                                      **({"min": np.atleast_1d(a.min(0)).tolist(), "max": np.atleast_1d(a.max(0)).tolist()} if kind == "SCALAR" and a.dtype.kind == "f" else {})})
        return len(self.doc["accessors"]) - 1

    def bytes(self):
        """Only what is still used goes back into the file."""
        doc = self.doc
        prims = [p for m in doc["meshes"] for p in m["primitives"]]
        used = sorted({p["indices"] for p in prims} | {i for p in prims for d in (p["attributes"], *p.get("targets", ())) for i in d.values()}
                      | {s["inverseBindMatrices"] for s in doc["skins"]} | {s[k] for a in doc["animations"] for s in a["samplers"] for k in ("input", "output")})
        new = {i: k for k, i in enumerate(used)}
        for p in prims:
            p["indices"] = new[p["indices"]]
            for d in (p["attributes"], *p.get("targets", ())):
                d.update({k: new[i] for k, i in d.items()})
        for s in doc["skins"]:
            s["inverseBindMatrices"] = new[s["inverseBindMatrices"]]
        for a in doc["animations"]:
            for s in a["samplers"]:
                s["input"], s["output"] = new[s["input"]], new[s["output"]]
        doc["accessors"] = [doc["accessors"][i] for i in used]
        holders = [h for a in doc["accessors"] for h in ((a["sparse"]["indices"], a["sparse"]["values"]) if "sparse" in a else ()) + ((a,) if "bufferView" in a else ())] + doc["images"]
        keep = sorted({h["bufferView"] for h in holders})
        at, parts, views = 0, [], []
        for i in keep:
            data = self.views[i]
            views.append({**doc["bufferViews"][i], "byteOffset": at, "byteLength": len(data)})
            parts.append(data + b"\0" * (-len(data) % 4))
            at += len(parts[-1])
        for h in holders:
            h["bufferView"] = keep.index(h["bufferView"])
        doc["bufferViews"], doc["buffers"] = views, [{"byteLength": at}]
        text = json.dumps(doc, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        return b"glTF" + (2).to_bytes(4, "little") + (28 + len(text) + at).to_bytes(4, "little") + len(text).to_bytes(4, "little") + b"JSON" + text + at.to_bytes(4, "little") + b"BIN\0" + b"".join(parts)

    def track(self, clip, node, path):
        """(times, rows) of one channel, or None."""
        for c in clip["channels"]:
            if c["target"] == {"node": node, "path": path}:
                s = clip["samplers"][c["sampler"]]
                return self.read(s["input"])[:, 0], self.read(s["output"])
        return None

    def set_track(self, clip, node, path, clock, rows):
        """clock: the accessor with the times."""
        clip["channels"] = [c for c in clip["channels"] if c["target"] != {"node": node, "path": path}]
        clip["channels"].append({"sampler": len(clip["samplers"]), "target": {"node": node, "path": path}})
        clip["samplers"].append({"input": clock, "output": self.write(rows, "VEC4" if path == "rotation" else "VEC3"), "interpolation": "LINEAR"})

    def tidy(self):
        for clip in self.doc["animations"]:              # samplers nobody plays any more
            on = sorted({c["sampler"] for c in clip["channels"]})
            for c in clip["channels"]:
                c["sampler"] = on.index(c["sampler"])
            clip["samplers"] = [clip["samplers"][i] for i in on]


def between(track, t, still):
    """A channel read at time t; still: what the bone does without one."""
    if track is None:
        return np.asarray(still, float)
    times, rows = track
    i = int(np.clip(np.searchsorted(times, t, "right") - 1, 0, max(len(times) - 2, 0)))
    if len(times) == 1:
        return rows[0]
    k, a, b = np.clip((t - times[i]) / (times[i + 1] - times[i]), 0, 1), rows[i], rows[i + 1]
    out = a * (1 - k) + b * k * (-1 if len(a) == 4 and a @ b < 0 else 1)
    return out / np.linalg.norm(out) if len(a) == 4 else out


def smooth(rows):
    """Quaternions with neighbours on the same side."""
    rows = [np.array(walk.quat(m)) for m in rows]
    for i in range(1, len(rows)):
        if rows[i - 1] @ rows[i] < 0:
            rows[i] = -rows[i]
    return rows


def meet(axis, along, shaft):
    """How forearm and wrist turn so that `axis`, across the fist, lies along the shaft: (twist about the forearm in degrees, the wrist's own bend, what
    is left in degrees). All in the forearm's axes."""
    flat = [v - along * (v @ along) for v in (axis, shaft)]
    firm = float(ease((min(map(np.linalg.norm, flat)) - .1) / .25))      # a shaft that runs along the forearm gives no direction to twist to
    twist = math.degrees(math.atan2(np.cross(*flat) @ along, flat[0] @ flat[1])) if firm else 0
    twist = float(np.clip(twist, -TWIST, TWIST)) * firm
    now = about(along, twist) @ axis
    whole = walk.swing(now, shaft)
    far = degrees(whole)
    if far > BEND:
        whole = about(unit(np.cross(now, shaft)), BEND)
    return twist, whole, max(0, far - BEND)


def shaft(file, item, height):
    """(radius, middle x, middle z, height) of the item where the fist is, or up to a forearm above or below it when it is too broad there, like the
    crown of a trident; metres of the god. None when there is nothing to close round."""
    p = file.doc["meshes"][item["mesh"]]["primitives"][0]
    q = file.read(p["attributes"]["POSITION"]) * item.get("scale", (1, 1, 1))
    t = file.read(p["indices"]).astype(int).reshape(-1, 3)
    corners, tall = q[t], q[:, 1].max()
    found = [(*cut, float(height + off)) for off in np.arange(-REACH, REACH + .01, .02) if .05 < height + off < tall - .05 and (cut := slice_(corners, height + off))]
    return min(found, key=lambda c: abs(c[3] - height) + 8 * max(0, c[0] - SLIM), default=None)      # not far for a little, but far for a much better hold


def slice_(corners, height):
    cut = []
    for level in np.linspace(height - .04, height + .04, 9):
        above = corners[:, :, 1] > level
        for a, b in ((0, 1), (1, 2), (2, 0)):
            on = above[:, a] != above[:, b]
            k = ((level - corners[on, a, 1]) / (corners[on, b, 1] - corners[on, a, 1]))[:, None]
            cut.append((corners[on, a] * (1 - k) + corners[on, b] * k)[:, [0, 2]])
    cut = np.concatenate(cut)
    if len(cut) < 12:
        return None
    low, high = np.quantile(cut, (.02, .98), axis=0)
    radius, (x, z) = float((high - low).mean() / 2), (low + high) / 2
    return None if radius > THICK else (radius, float(x), float(z))


def add(packs, weight=WEIGHT):
    """weight: how heavy what he gives and takes is, 0 to 1."""
    files = {k: File(v) for k, v in packs.items()}
    main = files["full"]
    doc, names = main.doc, main.index
    root = doc["nodes"][doc["scenes"][0]["nodes"][0]]
    free = root["extras"]["free"]
    holds = "L" if free == "R" else "R"
    item_at = next(i for i, n in enumerate(doc["nodes"]) if "item" in n.get("extras", {}))
    record = {"hands": {}}
    skin = doc["meshes"][0]["primitives"][0]
    points, joints, weights = (main.read(skin["attributes"][k]) for k in ("POSITION", "JOINTS_0", "WEIGHTS_0"))
    triangles = main.read(skin["indices"]).astype(int).reshape(-1, 3)
    slots = [doc["nodes"][j].get("name", "").removeprefix("J_Bip_") for j in doc["skins"][0]["joints"]]
    wrist = {s: -main.read(doc["skins"][0]["inverseBindMatrices"])[slots.index(f"{s}_Hand")][12:15] for s in "LR"}
    hands, rests = {}, {}
    for s in "LR":
        along = unit(np.array(doc["nodes"][names[f"{s}_Hand"]]["translation"]))
        held, arm = (((joints == slots.index(f"{s}_{b}")) * weights).sum(1) for b in ("Hand", "LowerArm"))
        held += arm * ((points - wrist[s]) @ along > 0)  # a thumb may still hang half on the forearm
        try:
            hands[s] = Hand(points - wrist[s], triangles, held, along, s)
            rests[s] = hands[s].curled(RELAXED)
            record["hands"][s] = {"fingers": "five" if hands[s].five else "mitten", "bones": len(hands[s].bones), "does": "rests, slightly curled"}
        except Unreadable as e:
            record["hands"][s] = {"fingers": "none", "why": str(e)}
    fist = None
    if holds in hands:
        hand, node = hands[holds], doc["nodes"][item_at]
        stands = node["extras"].get("stands")
        turned, spot = walk.rot(node.get("rotation", (0, 0, 0, 1))), np.array(node.get("translation", (0, 0, 0)), float)
        height = stands or float((turned.T @ (unit(np.array(doc["nodes"][names[f"{holds}_Hand"]]["translation"])) * .1 - spot))[1])
        found = shaft(main, node, height)
        if found:
            try:
                rests[holds], centre, facts = hand.grip(max(found[0], THIN))
                was, height = height, found[3]
                fist = {"height": height, "shaft": found, "centre": centre, "was": was, "stands": bool(stands)}
                record["hands"][holds] |= {"does": "closed round the item", "shaft_radius_mm": round(1000 * found[0], 1), **facts}
            except Unreadable as e:
                record["hands"][holds]["does"] = f"rests, slightly curled: {e}"
        else:
            record["hands"][holds]["does"] = "slightly curled under an item that lies on it"
    out = {}
    for quality, file in files.items():
        for s, hand in hands.items():
            bones_into(file, s, hand, rests[s], wrist[s])
        if fist:
            record.setdefault("shaft_gave_in_deg", {}).update(turn_the_arm(file, holds, hands[holds], fist, item_at))
        if free in hands:
            hand_over(file, free, hands[free], rests[free], weight)
        file.tidy()
        out[quality] = file.bytes()
    record["bones_added"] = sum(len(h.bones) for h in hands.values())
    return out, record


def bones_into(file, s, hand, rest, wrist):
    doc = file.doc
    skin, p = doc["skins"][0], doc["meshes"][0]["primitives"][0]["attributes"]
    points, joints, weights = (file.read(p[k]) for k in ("POSITION", "JOINTS_0", "WEIGHTS_0"))
    at = skin["joints"].index(file.index[f"{s}_Hand"])
    inverse, first = file.read(skin["inverseBindMatrices"]), len(skin["joints"])
    if len(points) != len(joints):
        raise ValueError("the skin has holes")
    for b in hand.bones:
        up = hand.parent[b]
        doc["nodes"].append({"name": f"J_Bip_{s}_{b}", "translation": (hand.at[b] - hand.at.get(up, np.zeros(3))).tolist(), "rotation": list(walk.quat(rest.get(b, np.eye(3))))})
        file.index[f"{s}_{b}"] = len(doc["nodes"]) - 1
        doc["nodes"][file.index[f"{s}_{up}"]].setdefault("children", []).append(len(doc["nodes"]) - 1)
        skin["joints"].append(len(doc["nodes"]) - 1)
    places = np.tile(np.eye(4), (len(hand.bones), 1, 1))
    places[:, 3, :3] = [-(wrist + hand.at[b]) for b in hand.bones]
    skin["inverseBindMatrices"] = file.write(np.concatenate([inverse, places.reshape(-1, 16)]), "MAT4")
    full = np.zeros((len(points), first + len(hand.bones)))
    np.add.at(full, (np.arange(len(points))[:, None], joints.astype(int)), weights)
    mine = np.flatnonzero(full[:, at] > .02)
    arm = skin["joints"].index(file.index[f"{s}_LowerArm"])
    share = hand.shares(points[mine] - wrist)            # what a finger moves, neither palm nor forearm moves as well
    full[mine, first:] = share * full[mine][:, [at, arm]].sum(1)[:, None]
    full[np.ix_(mine, [at, arm])] *= 1 - share.sum(1)[:, None]
    best = np.argsort(-full, axis=1)[:, :4]
    part = np.take_along_axis(full, best, 1)
    part = np.where(part > 1e-4, part, 0)
    p["JOINTS_0"] = file.write(np.where(part > 0, best, 0), "VEC4", "u1", 34962)
    p["WEIGHTS_0"] = file.write(part / part.sum(1, keepdims=True), "VEC4", "<f4", 34962)


def turn_the_arm(file, s, hand, fist, item_at):
    """In every clip the forearm rolls and the wrist bends until the fist stands across the shaft; the shaft keeps the direction it had, but for what a
    wrist cannot do. Returns how far it had to give in, per clip."""
    doc, index = file.doc, file.index
    lower, wrist, item = index[f"{s}_LowerArm"], index[f"{s}_Hand"], doc["nodes"][item_at]
    parent = {c: i for i, n in enumerate(doc["nodes"]) for c in n.get("children", [])}
    along = unit(np.array(doc["nodes"][wrist]["translation"]))
    chain = [lower]
    while chain[-1] in parent:
        chain.append(parent[chain[-1]])
    chain = [i for i in chain[::-1] if doc["nodes"][i].get("name", "").startswith("J_Bip_")]
    radius, x, z, _ = fist["shaft"]
    grip = np.array((x, fist["height"], z))
    still = [np.array(item.get("rotation", (0, 0, 0, 1)), float), np.array(item.get("translation", (0, 0, 0)), float)]
    worst = {}

    def one(clip, t):
        """(forearm, wrist, item's turn, item's place, degrees left over) at this moment."""
        local = {i: walk.rot(between(clip and tracks[i], t, doc["nodes"][i].get("rotation", (0, 0, 0, 1)))) for i in (*chain, wrist)}
        lay = walk.rot(between(clip and tracks["item"], t, still[0]))
        if fist["stands"]:
            above = np.eye(3)
            for i in chain:
                above = above @ local[i]
            way = above.T @ lay[:, 1]
        else:
            way = local[wrist] @ lay[:, 1]
        twist, bend, left = meet(local[wrist] @ hand.g, along, way)
        whole = bend @ about(along, twist) @ local[wrist]
        place, give = None, walk.swing(way, whole @ hand.g) if left else np.eye(3)
        if fist["stands"]:
            lay = above @ give @ above.T @ lay
        else:
            lay_old, lay = lay, whole.T @ give @ local[wrist] @ lay
            # thrown, or turned about another point: as far as the point he held it by before moves
            gone = lay_old @ (0, fist["was"], 0) + between(clip and tracks["place"], t, still[1]) - walk.rot(still[0]) @ (0, fist["was"], 0) - still[1]
            place = fist["centre"] + whole.T @ local[wrist] @ gone - lay @ grip
        return local[lower] @ about(along, twist / 2), about(along, -twist / 2) @ whole, lay, place, left
    if fist["stands"]:
        item["extras"] |= {"stands": fist["height"], "palm": [round(float(v), 5) for v in fist["centre"]], "core": [round(x, 5), round(z, 5)]}
    else:
        neutral = next(c for c in doc["animations"] if c["name"] == "NEUTRAL")
        tracks = {i: file.track(neutral, i, "rotation") for i in (*chain, wrist)} | {"item": None, "place": None}
        _, _, lay, place, _ = one(neutral, 0)
        rest = {"rotation": list(walk.quat(lay)), "translation": place.tolist()}
    for clip in doc["animations"]:
        if clip["name"] == "BREATHE":                    # small turns on top of any pose
            continue
        tracks = {i: file.track(clip, i, "rotation") for i in (*chain, wrist)} | {"item": file.track(clip, item_at, "rotation"), "place": file.track(clip, item_at, "translation")}
        times = np.unique(np.concatenate([t[0] for t in tracks.values() if t is not None]).astype("f4"))
        rows = [one(clip, t) for t in times]
        clock = file.write(times[:, None], "SCALAR")
        file.set_track(clip, lower, "rotation", clock, smooth([r[0] for r in rows]))
        file.set_track(clip, wrist, "rotation", clock, smooth([r[1] for r in rows]))
        if tracks["item"] is not None or max(r[4] for r in rows) > .5:
            file.set_track(clip, item_at, "rotation", clock, smooth([r[2] for r in rows]))
            if not fist["stands"]:
                file.set_track(clip, item_at, "translation", clock, [r[3] for r in rows])
        worst[clip["name"]] = round(max(r[4] for r in rows), 1)
    if not fist["stands"]:
        item.update(rest)
    return worst


def carried(clip, weight):
    """(finger -> how far shut at time t, extra degrees at time t, degrees the wrist hangs down at time t, when the arm may lift). The fingers shut and tighten, then the load comes on."""
    first, last = min(a for a, _ in SHUTS.values()), max(a + n for a, n in SHUTS.values())
    lag = (LAG[0] + (LAG[1] - LAG[0]) * weight) * FRAME
    give = clip == "GIVE"
    # Giving, he has it in his palm already and is half shut: quicker than Case. Taking, he shuts on the parcel when it has come (staging.mjs: .83) and bears it before his arm lifts.
    span = .2 if give else (last - first) * FRAME
    shut = .2 if give else .98
    loads = shut + lag
    lift = loads if give else loads + YIELD[0] * FRAME   # giving, the thing leaves its place with the arm; taking, the other hand lets go of it first
    begins = {n: (shut - span + (a - first) / (last - first) * span, k / (last - first) * span) for n, (a, k) in SHUTS.items()}
    top = GIVES[0] + (GIVES[1] - GIVES[0]) * weight
    clear = min(a for a, _ in OPENS.values())
    away, opens = .5, .4                                 # the parcel leaves the giver's palm (staging.mjs); his fingers begin to let go before that

    def fingers(name, t):
        a, k = begins[name]
        on = float(ease((t - a) / k))
        if give:
            b, m = OPENS[name]
            return on * (1 - float(ease((t - opens - (b - clear) * FRAME) / (m * FRAME))))
        return on * (1 - float(ease((t - 1.25) / .35)))

    def firm(t):
        return FIRM * float(ease((t - shut) / max(lag, .01)) * (1 - ease((t - (opens - .05 if give else 1.2)) / .1)))

    def hangs(t):
        down = top * float(ease((t - loads) / (YIELD[0] * FRAME)) * (1 - .55 * ease((t - loads - YIELD[0] * FRAME) / ((YIELD[1] - YIELD[0]) * FRAME))))
        if not give:
            return down * (1 - float(ease((t - 1.2) / .4)))
        start, high, up = away + RISES[0] * FRAME, away + RISES[1] * FRAME, RISES[2] * weight
        return down * (1 - float(ease((t - start) / (high - start)))) - up * float(ease((t - start) / (high - start)) * (1 - ease((t - high) / (ENDS - high))))
    return fingers, firm, hangs, lift


def hand_over(file, s, hand, rest, weight):
    """The free hand takes, holds and gives something that weighs: see carried()."""
    index, nodes = file.index, file.doc["nodes"]
    try:                                                 # the thumb as it lies on something a fist can just close round; the fingers stay further open than that
        thumb = {b: m for b, m in hand.grip(SLIM)[0].items() if b.startswith("Thumb")}
    except Unreadable:
        thumb = {}
    arm = [index[f"{s}_{b}"] for b in ("UpperArm", "LowerArm")]
    wrist = index[f"{s}_Hand"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    chain = [arm[1]]
    while chain[0] in parent:
        chain.insert(0, parent[chain[0]])
    for clip in file.doc["animations"]:
        if clip["name"] not in ("GIVE", "TAKE"):
            continue
        shut, firm, hangs, lift = carried(clip["name"], weight)
        tracks = {i: file.track(clip, i, "rotation") for i in (*chain, wrist)}
        times = np.unique(np.round(np.concatenate([np.arange(0, ENDS, 1 / 30), [lift, ENDS], *(t[0] for t in tracks.values() if t is not None)]), 4))
        times = times[np.append(np.diff(times) > .008, True) | (times == round(lift, 4))]
        clock = file.write(times[:, None], "SCALAR")
        # the arm waits until the hand is firm and bears the thing, and is up in time all the same
        waits, up, was = (.2, .6, .6) if clip["name"] == "GIVE" else (1, 1.38, 1.3)
        late = lambda t: float(np.interp(t, (0, waits, max(lift, waits), up, ENDS), (0, waits, waits, was, ENDS)))
        turn = lambda i, t: walk.rot(between(tracks[i], late(t) if i in arm else t, nodes[i].get("rotation", (0, 0, 0, 1))))
        wrists = []
        for t in times:
            above = np.eye(3)
            for i in chain:
                above = above @ turn(i, t)
            own = turn(wrist, t)
            level = np.cross(above @ own @ hand.f, (0, -1, 0))      # about this the fingertips sink; a hand that hangs has nowhere to sink to
            far = np.linalg.norm(level)
            wrists.append(above.T @ about(level / far, hangs(t) * far) @ above @ own if far > 1e-6 else own)
        for i in arm:
            file.set_track(clip, i, "rotation", clock, smooth([turn(i, t) for t in times]))
        file.set_track(clip, wrist, "rotation", clock, smooth(wrists))
        begins, ends = (.25, .4) if clip["name"] == "GIVE" else (0, .34)      # from how he stands to an open hand: giving, only while the fingers are shut
        idle = [1 - float(ease((t - begins) / (ends - begins))) + float(ease((t - 1.2) / .4)) for t in times]
        for name, bent in hand.bent.items():
            on = [shut(name, t) for t in times]
            for k, b in enumerate(bent):
                bone = f"{name}{k + 1}"
                lying = rest.get(bone, np.eye(3)) @ hand.f
                lying = math.degrees(math.atan2(lying @ hand.n, lying @ hand.f))
                file.set_track(clip, index[f"{s}_{bone}"], "rotation", clock, smooth([
                    about(hand.curl, (lying * i + max(OPEN[k] - b, -25) * (1 - i)) * (1 - o) + max(HELD[k] - b + firm(t), -25) * o) for t, i, o in zip(times, idle, on)]))
        for bone, whole in thumb.items():
            v = walk.quat(whole)
            size = 2 * math.degrees(math.atan2(np.linalg.norm(v[:3]), v[3]))
            if size > .1:
                file.set_track(clip, index[f"{s}_{bone}"], "rotation", clock, smooth([about(unit(np.array(v[:3])), size * shut("Thumb", t)) for t in times]))

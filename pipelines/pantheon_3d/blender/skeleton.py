"""One humanoid skeleton and geometric skin weights for a standing A-pose body (Blender axes: Z up, facing -Y; the god's left is +X).

Joints are marked by eye on each god's front view (gods.json "joints", in body heights: x from the middle, z from the floor) and take their
depth from the mesh. Arms and legs hold what is close around them; everything else, capes, wings and bags included, follows the torso.
"""
import numpy as np
try:
    from mathutils import Vector
except ImportError:                             # outside Blender only step() and to_segment() are of use
    Vector = None

PARENTS = {"C_Hips": None, "C_Spine": "C_Hips", "C_Chest": "C_Spine", "C_UpperChest": "C_Chest", "C_Neck": "C_UpperChest", "C_Head": "C_Neck"}
for _s in "LR":
    PARENTS |= {f"{_s}_Shoulder": "C_UpperChest", f"{_s}_UpperArm": f"{_s}_Shoulder", f"{_s}_LowerArm": f"{_s}_UpperArm", f"{_s}_Hand": f"{_s}_LowerArm",
                f"{_s}_UpperLeg": "C_Hips", f"{_s}_LowerLeg": f"{_s}_UpperLeg", f"{_s}_Foot": f"{_s}_LowerLeg", f"{_s}_ToeBase": f"{_s}_Foot"}
NAMES = list(PARENTS)


def step(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def middle(tree, x, z, thickest):
    """(depth, half thickness) of the first solid part met from the front."""
    y, front = -9.0, None
    for _ in range(12):
        hit, normal, _, _ = tree.ray_cast(Vector((x, y, z)), Vector((0, 1, 0)))
        if hit is None:
            break
        if front is None:
            front = hit.y
        elif normal.y > 0:
            half = min(hit.y - front, thickest) / 2
            return front + half, half
        y = hit.y + 1e-4
    if front is None:
        raise SystemExit(f"no body at x={x:.2f} z={z:.2f}: check the joints in gods.json")
    return front + thickest / 2, thickest / 2


def onto_arm(tree, x, z, h):
    """The height nearest z where x is in the middle of the arm. Marks borrowed from another god can miss a raised or lowered arm by a hair."""
    steps = np.arange(-20, 21) * .004                   # 8 % of the height either way
    solid = [tree.ray_cast(Vector((x * h, -9, (z + d) * h)), Vector((0, 1, 0)))[0] is not None for d in steps]
    if not any(solid):
        return z
    i = j = min(np.flatnonzero(solid), key=lambda k: abs(k - 20))
    while i and solid[i - 1]:
        i -= 1
    while j < 40 and solid[j + 1]:
        j += 1
    return z if i == 0 or j == 40 else z + (steps[i] + steps[j]) / 2      # no edge in sight: a cape or the body is there too, keep the mark


def onto_leg(tree, x, z, h):
    """The same for a leg: x in the middle of his own ankle, not where the lender stands (Bastet's feet are closer together than Gaia's)."""
    steps = np.arange(-30, 31) * .002                   # 6 % of the height either way
    solid = [tree.ray_cast(Vector(((x + s) * h, -9, z * h)), Vector((0, 1, 0)))[0] is not None for s in steps]
    if not any(solid):
        return x
    i = j = min(np.flatnonzero(solid), key=lambda k: abs(k - 30))
    while i and solid[i - 1]:
        i -= 1
    while j < 60 and solid[j + 1]:
        j += 1
    return x if i == 0 or j == 60 else x + (steps[i] + steps[j]) / 2      # one skirt or one block of stone: keep the mark


def place_joints(tree, marks, h):
    """{bone: position} and the arm radius for each side, in metres."""
    at, radius = {}, {}
    hip_z = marks["hip"][1] + .035
    column = {"C_Hips": hip_z, "C_Neck": marks["neck"], "C_Head": marks["head"]}
    column |= {n: hip_z + (marks["neck"] - hip_z) * k for n, k in (("C_Spine", .22), ("C_Chest", .48), ("C_UpperChest", .74))}
    for n, z in column.items():
        at[n] = np.array([0, middle(tree, 0, z * h, .2 * h)[0], z * h])
    if marks.get("snout"):                          # a trunk, beak or muzzle is what the ray meets first: the head sits over the ribs, not inside it
        at["C_UpperChest"][1] = at["C_Head"][1] = at["C_Chest"][1]
    at["C_Neck"][1] = at["C_UpperChest"][1] * .6 + at["C_Head"][1] * .4      # a beard or collar hides the neck's own depth
    for s, sign in (("L", 1), ("R", -1)):
        aside = sign * onto_leg(tree, sign * marks["ankle"][0], marks["ankle"][1], h) - marks["ankle"][0] if marks.get("borrowed") else 0
        for bone, mark, thickest in (("UpperArm", "shoulder", .12), ("LowerArm", "elbow", .11), ("Hand", "wrist", .07), ("UpperLeg", "hip", .18), ("LowerLeg", "knee", .16),
                                     ("Foot", "ankle", .1), ("ToeBase", "toe", .3)):
            x, z = marks[mark]
            x += aside * {"ankle": 1, "toe": 1, "knee": .5}.get(mark, 0)      # a knee is hidden by cloth: half way with the ankle
            if marks.get("borrowed") and mark in ("elbow", "wrist"):
                z = onto_arm(tree, sign * x, z, h)
            y, half = middle(tree, sign * x * h, z * h, thickest * h)
            at[f"{s}_{bone}"] = np.array([sign * x * h, y, z * h])
        at[f"{s}_ToeBase"][1] = at[f"{s}_Foot"][1] - .055 * h
        at[f"{s}_UpperArm"][1] = at[f"{s}_UpperArm"][1] * .35 + at[f"{s}_LowerArm"][1] * .65      # capes hide the shoulder's own depth
        at[f"{s}_Shoulder"] = at["C_Neck"] * .75 + at[f"{s}_UpperArm"] * .25
        a, b, c = (at[f"{s}_{n}"] for n in ("UpperArm", "LowerArm", "Hand"))
        halves = [middle(tree, *((p + q) / 2)[[0, 2]], .13 * h)[1] for p, q in ((a, b), (b, c))]
        radius[s] = np.clip(np.array(halves) * 1.2, .036 * h, .085 * h) * marks.get("arm_reach", 1)
    return at, radius


def to_segment(p, a, b):
    d = b - a
    t = np.clip(((p - a) @ d) / (d @ d), 0, 1)
    return np.linalg.norm(p - (a + t[:, None] * d), axis=1)


def weights(p, edges, at, radius, h, marks={}):
    """(vertices, bones), rows sum to 1, at most four bones each."""
    w = {n: np.zeros(len(p)) for n in NAMES}
    x, y, z = p.T
    # torso: which stretch of the spine a point is level with; neck and head only close to their own axis, so wings stay on the back
    spine = NAMES[:6]
    level = np.stack([np.ones(len(p))] + [step(at[n][2] - .022 * h, at[n][2] + .022 * h, z) for n in spine[1:]] + [np.zeros(len(p))])
    ahead = y - at["C_Head"][1]
    if marks.get("snout"):
        ahead = np.where(ahead < 0, .4 * ahead, ahead)
    wide = h * marks.get("head_reach", 1)           # big ears, a broad hat
    near = 1 - step(.11 * wide, .15 * wide, np.hypot(x - at["C_Head"][0], ahead))
    level[4:6] *= near
    for i, n in enumerate(spine):
        w[n] = np.maximum(level[i] - level[i + 1], 0)
    for s, sign in (("L", 1), ("R", -1)):          # collar
        a, b = at[f"{s}_Shoulder"], at[f"{s}_UpperArm"]
        take = .6 * step(.3, 1, sign * x / abs(b[0])) * (1 - step(.06 * h, .11 * h, to_segment(p, a, b)))
        for n in spine:
            w[f"{s}_Shoulder"] += w[n] * take
            w[n] = w[n] * (1 - take)

    def claim(share, parts):
        for n in NAMES:
            w[n] = w[n] * (1 - share)
        for n, part in parts.items():
            w[n] += share * part

    # legs: skirts follow the thigh in front, much less behind; between the legs both pull
    share, parts = {}, {}
    # a shoe belongs to one leg only, cloth between the knees to both
    split = step(-1, 1, x / (abs(at["L_LowerLeg"][0]) * (1 - .7 * step(-.02 * h, .015 * h, at["L_Foot"][2] - z))))
    for s in "LR":
        hip, knee, ankle = (at[f"{s}_{n}"] for n in ("UpperLeg", "LowerLeg", "Foot"))
        d = np.minimum(to_segment(p, hip, knee), to_segment(p, knee, ankle))
        d = np.where(z < ankle[2] + .04 * h, np.minimum(d, abs(x - ankle[0])), d)       # long boots and heels
        calf = step(0, .06 * h, knee[2] - z) * .03 * h
        outer = .15 * h - .05 * h * step(.03 * h + calf, .08 * h + calf, y - np.interp(z, [ankle[2], knee[2], hip[2]], [ankle[1], knee[1], hip[1]]))
        bulk = marks.get("leg_reach", 1)          # stone legs are thicker than any cloth
        share[s] = (1 - step(.075 * h * bulk, outer * bulk, d)) * step(-.02 * h, .09 * h, hip[2] - z)
    for s, side in (("L", split), ("R", 1 - split)):
        hip, knee, ankle, toe = (at[f"{s}_{n}"] for n in ("UpperLeg", "LowerLeg", "Foot", "ToeBase"))
        low = step(-.03 * h, .03 * h, knee[2] - z)
        foot = step(-.02 * h, .015 * h, ankle[2] - z)
        tip = step(-.012 * h, .012 * h, toe[1] - y) * foot
        for n, part in {"UpperLeg": 1 - low, "LowerLeg": low * (1 - foot), "Foot": low * foot * (1 - tip), "ToeBase": low * foot * tip}.items():
            parts[f"{s}_{n}"] = side * part
    claim(np.maximum(share["L"], share["R"]), parts)
    # arms
    for s, sign in (("L", 1), ("R", -1)):
        a, b, c = (at[f"{s}_{n}"] for n in ("UpperArm", "LowerArm", "Hand"))
        tip = c + (c - b) * .8
        d = np.minimum(to_segment(p, a, b) / radius[s][0], to_segment(p, b, tip) / np.where(((p - c) @ (c - b)) > 0, .06 * h * marks.get("hand_reach", 1), radius[s][1]))
        axis = (b - a) / np.linalg.norm(b - a)
        out = step(-.015 * h, .05 * h, (p - a) @ axis) * step(.75, 1.05, sign * x / abs(a[0]))
        if "gap" in marks:                          # arms that hang close to the body: only what is outside this line is arm
            edge_x, edge_z = np.array(sorted(marks["gap"], key=lambda q: q[1])).T
            out *= np.where(z > edge_z[-1] * h, 1, step(-.003 * h, .003 * h, sign * x - np.interp(z, edge_z * h, edge_x * h)))
        whole = (c - a) / np.linalg.norm(c - a)
        low = step(-.022 * h, .022 * h, (p - b) @ whole)
        hand = step(-.012 * h, .012 * h, (p - c) @ whole)
        behind = 1 - step(1.5, 2.1, (y - np.interp(z, [c[2], b[2], a[2]], [c[1], b[1], a[1]])) / radius[s][0])      # a cape is not the arm
        claim((1 - step(1.7, 2.3, d)) * out * behind, {f"{s}_UpperArm": 1 - low, f"{s}_LowerArm": low * (1 - hand), f"{s}_Hand": low * hand})

    table = np.stack([w[n] for n in NAMES], 1)
    count = np.zeros(len(p))
    np.add.at(count, edges.ravel(), 1)
    for _ in range(8):                              # soften over the surface
        total = np.zeros_like(table)
        np.add.at(total, edges[:, 0], table[edges[:, 1]])
        np.add.at(total, edges[:, 1], table[edges[:, 0]])
        table = np.where(count[:, None] > 0, .5 * table + .5 * total / np.maximum(count, 1)[:, None], table)
    small = np.sort(table, 1)[:, -4][:, None]
    table = np.where(table >= small, table, 0)
    return table / table.sum(1, keepdims=True)

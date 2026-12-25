"""Put a baked walk on a god's own 22-bone skeleton and keep its feet where it puts them. numpy only, no model.

walk_motionbricks.json (made by bake_walk.py) holds the walk NVIDIA's model generated from our key poses, in body-independent numbers.
"""
import json
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
KEYS = 33                                   # keys per stride in the clip
SIDES = (("L", 1), ("R", -1))
LIFT = .12                                  # the least a foot rises, in leg lengths


def unit(v):
    return v / np.linalg.norm(v)


def quat(m):
    w = math.sqrt(max(0, 1 + np.trace(m))) / 2
    if w > 1e-3:
        return (float((m[2, 1] - m[1, 2]) / 4 / w), float((m[0, 2] - m[2, 0]) / 4 / w), float((m[1, 0] - m[0, 1]) / 4 / w), float(w))
    v = np.linalg.eigh(m + m.T)[1][:, -1]
    return (*map(float, v), 0.0)


def rot(q):
    x, y, z, w = np.asarray(q, float) / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def swing(a, b):
    """The smallest rotation that turns direction a into direction b."""
    a, b = unit(a), unit(b)
    v, c = np.cross(a, b), float(a @ b)
    if c < -1 + 1e-9:                                                # straight back: half a turn about any axis across it
        across = unit(np.cross(a, np.eye(3)[np.argmin(abs(a))]))
        return 2 * np.outer(across, across) - np.eye(3)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


def skeleton(doc):
    """{bone: (parent bone, offset from it)} of a god file; every bone rests unrotated."""
    nodes = doc["nodes"]
    name = lambda i: nodes[i].get("name", "").removeprefix("J_Bip_")
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    return {name(i): (name(parent[i]) if nodes[parent[i]].get("name", "").startswith("J_Bip_") else None, np.array(n.get("translation", (0, 0, 0)), float))
            for i, n in enumerate(nodes) if n.get("name", "").startswith("J_Bip_")}


def fk(bones, local, hips=None):
    """World rotation and place of every bone; local is {bone: matrix}, hips replaces the hips' own place."""
    turned, at = {}, {}

    def go(b):
        if b in turned:
            return
        parent, offset = bones[b]
        if parent is None:
            turned[b], at[b] = local.get(b, np.eye(3)), offset if hips is None else np.asarray(hips, float)
        else:
            go(parent)
            turned[b], at[b] = turned[parent] @ local.get(b, np.eye(3)), at[parent] + turned[parent] @ offset
    for b in bones:
        go(b)
    return turned, at


def resample(frames, t):
    """A looping per-frame array read at stride phases t (0..1)."""
    a = np.asarray(frames, float)
    x = np.asarray(t) % 1 * len(a)
    i, f = x.astype(int) % len(a), (x % 1).reshape((-1,) + (1,) * (a.ndim - 1))
    return a[i] * (1 - f) + a[(i + 1) % len(a)] * f


def footfall(z, stride):
    """One foot over a looping stride -> (planted flags, forward places, 0..1 rise). Planted, it goes back at exactly walking pace;
    lifted, it comes forward the way the walk brings its own foot from furthest back to furthest front, spread over the whole swing."""
    n = len(z)
    on, length = int(np.argmax(z)), n // 2                           # down for half the stride: longer, and he reaches out from under his robe
    k = (np.arange(n) - on) % n
    planted, duty = k <= length, length / n
    front = float(np.mean(z)) + stride * duty / 2
    through = np.clip((k - length) / (n - length), 0, 1)
    behind = int(np.argmin(z))
    own = np.maximum.accumulate(z[(behind + np.arange((on - behind) % n + 1)) % n])
    if own[-1] - own[0] < 1e-6:
        raise ValueError("this walk never moves its foot")
    came = np.interp(through, np.linspace(0, 1, len(own)), (own - own[0]) / (own[-1] - own[0]))
    return planted, front - stride * np.where(planted, k / n, duty * (1 - came)), np.where(planted, 0, np.sin(np.pi * through))


def clip(doc, rest, holds, stride):
    """(times, rows of quaternions, hip offsets) for Pack.clip. rest: the god's standing angles as matrices via rot(turn(...)).
    stride: metres per pair of steps."""
    walk = json.loads((HERE / "walk_motionbricks.json").read_text("utf8"))["motionbricks"]
    bones = skeleton(doc)
    times = np.linspace(0, 1, KEYS)
    n = KEYS - 1
    phase = times[:-1]
    take = {k: resample(v, phase) for k, v in walk.items()}
    leg = {s: np.linalg.norm(bones[f"{s}_LowerLeg"][1]) + np.linalg.norm(bones[f"{s}_Foot"][1]) for s in "LR"}
    size = (leg["L"] + leg["R"]) / 2                                  # the walk's lengths are in leg lengths
    stand_turn, stand_at = fk(bones, rest)
    floor = min(stand_at["L_Foot"][1], stand_at["R_Foot"][1])
    paths, planted = {}, {}
    for s, sign in SIDES:
        z = take[f"{s}_ankle"][:, 2] * size
        planted[s], forward, arc = footfall(z, stride)
        lift = arc * max(np.ptp(take[f"{s}_ankle"][:, 1]), LIFT) * size  # as high as this walk lifts it, and never a shuffle
        # step half way between his hip sockets and his standing feet
        forward += (bones[f"{s}_UpperLeg"][1][2] + stand_at[f"{s}_Foot"][2] - bones["C_Hips"][1][2]) / 2 - z.mean()
        x = stand_at[f"{s}_Foot"][0] * .7 + bones[f"{s}_UpperLeg"][1][0] * .3      # feet a little under the hips
        paths[s] = np.stack([np.full(n, x), floor + lift, bones["C_Hips"][1][2] + forward], 1)
    # hips: the walk's own bob and sway, lowered wherever a leg could not reach its foot
    bob = (take["hips"][:, 1] - take["hips"][:, 1].max()) * size
    sway = (take["hips"][:, 0] - take["hips"][:, 0].mean()) * size
    base = bones["C_Hips"][1]
    # upright on legs that stand slanted he would walk squatting, so he rises as far as they let him
    height = min(floor + .992 * leg[s] - bones[f"{s}_UpperLeg"][1][1] for s in "LR") + bob
    for s, _ in SIDES:
        socket = np.array([rot(q) @ bones[f"{s}_UpperLeg"][1] for q in take["pelvis"]])        # it tips and turns with the pelvis
        flat = np.hypot(paths[s][:, 0] - base[0] - sway - socket[:, 0], paths[s][:, 2] - base[2] - socket[:, 2])
        height = np.minimum(height, paths[s][:, 1] + np.sqrt(np.maximum((.997 * leg[s]) ** 2 - flat ** 2, 0)) - socket[:, 1])
    for _ in range(3):                                                # round off the kinks without rising above a limit
        height = np.minimum(height, (np.roll(height, 1) + 2 * height + np.roll(height, -1)) / 4)
    hips = np.stack([base[0] + sway, height, np.full(n, base[2])], 1)
    arm_mean = {k: unit(np.mean(walk[k], 0)) for k in ("L_upper", "R_upper", "L_lower", "R_lower")}
    rows = []
    for f in range(n):
        world = {"C_Hips": rot(take["pelvis"][f])}
        chest = rot(take["chest"][f])
        half = rot(np.add(quat(world["C_Hips"].T @ chest), (0, 0, 0, 1)))       # half way from pelvis to chest
        world["C_Spine"] = world["C_Hips"] @ half
        world["C_Chest"] = world["C_UpperChest"] = chest
        world["C_Head"] = rot(take["head"][f])
        world["C_Neck"] = rot(np.add(quat(chest), quat(world["C_Head"]) if np.dot(quat(chest), quat(world["C_Head"])) >= 0 else np.negative(quat(world["C_Head"]))))
        local = {"C_Hips": world["C_Hips"]}
        for b, p in (("C_Spine", "C_Hips"), ("C_Chest", "C_Spine"), ("C_Neck", "C_Chest"), ("C_Head", "C_Neck")):
            local[b] = world[p].T @ world[b]
        for s, sign in SIDES:
            upper, lower = take[f"{s}_upper"][f], take[f"{s}_lower"][f]
            if s == holds:                                            # the item stays steady: only a trace of the swing
                move = swing(arm_mean[f"{s}_upper"], upper)
                local[f"{s}_UpperArm"] = rot(np.add(quat(move), (0, 0, 0, 7))) @ rest.get(f"{s}_UpperArm", np.eye(3))
                local[f"{s}_LowerArm"] = rest.get(f"{s}_LowerArm", np.eye(3))
                local[f"{s}_Hand"] = rest.get(f"{s}_Hand", np.eye(3))
            else:                                                     # the hand-made walk's arm posture, moved as this walk moves it
                a = rot_xyz(0, 0, -24 * sign)
                b = a @ rot_xyz(-18, 0, 0)
                move = swing(arm_mean[f"{s}_upper"], upper)
                bend = swing(arm_mean[f"{s}_lower"], lower)
                local[f"{s}_UpperArm"] = move @ a
                local[f"{s}_LowerArm"] = (move @ a).T @ bend @ b
                local[f"{s}_Hand"] = np.eye(3)
        turned, at = fk(bones, local, hips[f])
        for s, _ in SIDES:
            thigh, shin = bones[f"{s}_LowerLeg"][1], bones[f"{s}_Foot"][1]
            a, b = np.linalg.norm(thigh), np.linalg.norm(shin)
            socket = at[f"{s}_UpperLeg"]
            to = paths[s][f] - socket
            d = min(max(np.linalg.norm(to), abs(a - b) + 1e-4), a + b - 1e-4)
            along = unit(to)
            pole = np.array((0, 0, 1.0))
            pole = unit(pole - along * (pole @ along))
            c = np.clip((a * a + d * d - b * b) / (2 * a * d), -1, 1)
            knee = socket + a * (c * along + math.sqrt(1 - c * c) * pole)
            upper = swing(stand_turn[f"{s}_UpperLeg"] @ thigh, knee - socket) @ stand_turn[f"{s}_UpperLeg"]
            lower = swing(upper @ shin, socket + along * d - knee) @ upper
            flat = np.eye(3) if planted[s][f] else rot(take[f"{s}_foot"][f])
            local[f"{s}_UpperLeg"] = turned["C_Hips"].T @ upper
            local[f"{s}_LowerLeg"] = upper.T @ lower
            local[f"{s}_Foot"] = lower.T @ flat @ stand_turn[f"{s}_Foot"]
        rows.append({b: quat(m) for b, m in local.items()})
    rows.append(rows[0])
    for bone in rows[0]:                                              # neighbouring keys on the same side of the quaternion
        for f in range(1, len(rows)):
            if np.dot(rows[f - 1][bone], rows[f][bone]) < 0:
                rows[f] = {**rows[f], bone: tuple(-v for v in rows[f][bone])}
    offsets = [tuple(float(v) for v in h - base) for h in hips]
    return [float(t) for t in times], rows, offsets + offsets[:1]


def rot_xyz(x=0, y=0, z=0):
    """three.js Euler XYZ degrees as a matrix."""
    c, s = [math.cos(math.radians(v)) for v in (x, y, z)], [math.sin(math.radians(v)) for v in (x, y, z)]
    return (np.array([[1, 0, 0], [0, c[0], -s[0]], [0, s[0], c[0]]]) @ np.array([[c[1], 0, s[1]], [0, 1, 0], [-s[1], 0, c[1]]])
            @ np.array([[c[2], -s[2], 0], [s[2], c[2], 0], [0, 0, 1]]))

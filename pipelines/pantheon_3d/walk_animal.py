"""A walk and a stand for the four-legged skeleton of skeleton_animal.py, written by formula. numpy only.

Axes as in a .glb: Y up, facing +Z, its left is +X. Bones rest unrotated.
A walk has four beats, left hind, left front, right hind, right front, and each paw is down for most of the stride, so two or three always are.
"""
import math

import numpy as np

from skeleton_animal import PARENTS
from walk import fk, footfall, quat, rot_xyz, swing, unit

KEYS = 49                                   # keys per stride
DOWN = .65                                  # the part of a stride a paw is down
BEAT = {("L", "hind"): 0, ("L", "front"): .25, ("R", "hind"): .5, ("R", "front"): .75}
LIMB = {"front": ("UpperArm", "Forearm", None, "ForePaw", -1), "hind": ("Thigh", "Shin", "Hock", "HindPaw", 1)}      # and which way its knee or elbow points along Z
SINK = .1                                   # how far the body may come down to let every paw reach, in leg lengths


def bones_of(at):
    """{bone: (parent, offset)} in .glb axes from the finder's places (Z up, facing -Y)."""
    place = {b: np.array([v[0], v[2], -v[1]]) for b, v in at.items()}
    return {b: (parent, place[b] - (place[parent] if parent else 0)) for b, parent in PARENTS.items()}


def tilt(degrees):
    return rot_xyz(degrees, 0, 0)


def solve(bones, body, hips, targets, heel, shank):
    """One moment: {bone: matrix} with every paw on its target. body: turns of spine, neck, tail and blades; heel: {leg: degrees the paw is tipped, toes down};
    shank: the same for the bone from hock to paw."""
    rest = fk(bones, {})[1]
    local = dict(body)
    turned, at = fk(bones, local, hips)
    for (s, end), (upper, lower, hock, paw, way) in LIMB_OF.items():
        u, l, p = f"{s}_{upper}", f"{s}_{lower}", f"{s}_{paw}"
        tip = tilt(heel[s, end])
        goal = targets[s, end]
        joint = p
        if hock:                                        # the hock leans as it is told, the two bones above it do the rest
            joint = f"{s}_{hock}"
            lean = tilt(shank[s, end])
            goal = goal - lean @ bones[p][1]
        a, b = bones[l][1], bones[joint][1]
        la, lb = np.linalg.norm(a), np.linalg.norm(b)
        socket = at[u]
        to = goal - socket
        far = np.linalg.norm(to)
        d = min(max(far, abs(la - lb) + 1e-4), (la + lb) * .9995)
        along = to / far
        own = rest[l] - rest[u] - unit(rest[joint] - rest[u]) * ((rest[l] - rest[u]) @ unit(rest[joint] - rest[u]))        # the way it bends standing
        pole = np.array([.35 * own[0] / la, 0, way * max(.12, way * own[2] / la)])
        pole = unit(pole - along * (pole @ along))
        c = np.clip((la * la + d * d - lb * lb) / (2 * la * d), -1, 1)
        knee = socket + la * (c * along + math.sqrt(1 - c * c) * pole)
        base = turned[PARENTS[u]]
        up = swing(base @ a, knee - socket) @ base
        down = swing(up @ b, socket + along * d - knee) @ up
        local[u], local[l] = base.T @ up, up.T @ down
        if hock:
            local[joint] = down.T @ lean
            local[p] = lean.T @ tip
        else:
            local[p] = down.T @ tip
    return local


LIMB_OF = {(s, end): LIMB[end] for s in "LR" for end in LIMB}


def legs_of(bones):
    """{leg: (rest place of the wrist or ankle, of the shoulder or hip, length it can stretch to between shoulder and wrist, hip and hock)}."""
    rest = fk(bones, {})[1]
    out = {}
    for (s, end), (upper, lower, hock, paw, _) in LIMB_OF.items():
        out[s, end] = rest[f"{s}_{paw}"], rest[f"{s}_{upper}"], np.linalg.norm(bones[f"{s}_{lower}"][1]) + np.linalg.norm(bones[f"{s}_{hock or paw}"][1])
    return out


def pack(rows, hips, base):
    """Quaternion rows that never flip sign between keys, and the hips' offsets; the first key again at the end."""
    out = [{b: quat(m) for b, m in row.items()} for row in rows]
    for bone in out[0]:
        for f in range(1, len(out)):
            if np.dot(out[f - 1][bone], out[f][bone]) < 0:
                out[f][bone] = tuple(-v for v in out[f][bone])
    return out + out[:1], [tuple(float(v) for v in h - base) for h in hips] + [tuple(float(v) for v in hips[0] - base)]


def room(bones, bodies, hips, targets, shanks):
    """How far the hips must come down at each key so that every leg reaches its paw."""
    legs = legs_of(bones)
    drop = np.zeros(len(hips))
    for f in range(len(hips)):
        at = fk(bones, bodies[f], hips[f])[1]
        for leg, (_, _, length) in legs.items():
            upper, hock, paw = f"{leg[0]}_{LIMB[leg[1]][0]}", LIMB[leg[1]][2], f"{leg[0]}_{LIMB[leg[1]][3]}"
            goal = targets[leg][f] - (tilt(shanks[leg][f]) @ bones[paw][1] if hock else 0)
            flat = np.hypot(*(goal - at[upper])[[0, 2]])
            top = goal[1] + math.sqrt(max((.985 * length) ** 2 - flat ** 2, 0))
            drop[f] = max(drop[f], at[upper][1] - top) if flat < .985 * length else 9
    return drop


def walk(bones, stride=None):
    """(times 0..1, rows of quaternions, hip offsets, stride). The animal walks on the spot; move it on by `stride` per loop and its paws stay put.
    stride: in the bones' own units; left out, the longest easy one these legs can do."""
    legs = legs_of(bones)
    floor = min(v[0][1] for v in legs.values())
    tall = np.mean([v[1][1] for v in legs.values()])                  # shoulder and hip height
    tries = [stride] if stride else [1.15 * tall * .94 ** k for k in range(24)]
    n = KEYS - 1
    t = np.arange(n) / n
    base = bones["C_Hips"][1]
    wave = lambda beat, times=1: np.sin(2 * math.pi * (times * t - beat))
    for stride in tries:
        targets, heels, shanks = {}, {}, {}
        for leg, (paw, socket, length) in legs.items():
            if leg[1] == "hind":
                length += np.linalg.norm(bones[f"{leg[0]}_HindPaw"][1]) * .8
            down, ahead, rise = footfall(np.cos(2 * math.pi * (t - BEAT[leg])), stride, DOWN)
            ahead = ahead - (ahead.max() + ahead.min()) / 2
            # a leg swings about a spot nearer below its joint than where it stands, but a long low one keeps its reach or it would fold flat
            out = paw[2] - socket[2]
            keep = .3 if leg[1] == "front" else .65
            fold = math.sqrt(max((.86 * length) ** 2 - (socket[1] - paw[1]) ** 2, 0))
            middle = socket[2] + math.copysign(min(abs(out), max(keep * abs(out), fold)), out)
            x = .8 * paw[0] + .2 * socket[0]
            targets[leg] = np.stack([np.full(n, x), paw[1] + .13 * tall * rise, middle + ahead], 1)
            k = (np.arange(n) - np.argmax(np.cos(2 * math.pi * (t - BEAT[leg])))) % n / n
            through = np.clip((k - DOWN) / (1 - DOWN), 0, 1)
            heels[leg] = 38 * np.sin(math.pi * through) ** 2 * (1 - .8 * through)      # toes trail as the paw leaves and are level again before it lands
            shanks[leg] = -20 * ahead / (stride * DOWN / 2) + .3 * heels[leg]                # over a planted paw the hock goes forward with the body
        bodies = []
        for f in range(n):
            roll, yaw = 1.6 * wave(.4)[f], 2.6 * wave(.15)[f]                          # hips and chest turn against each other, once a stride
            nod = 1.8 * wave(.1, 2)[f]                                                 # the head goes down on each front paw, twice a stride
            body = {"C_Hips": rot_xyz(0, yaw, roll), "C_Spine": rot_xyz(0, -yaw * .7, -roll * .6), "C_Spine2": rot_xyz(0, -yaw * .7, -roll * .6), "C_Chest": rot_xyz(0, -yaw * .4, -roll * .4),
                    "C_Neck": rot_xyz(nod, yaw * .5, 0), "C_Head": rot_xyz(-nod * .5, yaw * .3, 0)}
            for i in range(1, 5):
                body[f"C_Tail{i}"] = rot_xyz(1.5 * wave(.1 + .1 * i, 2)[f], 5 * wave(.15 + .12 * i)[f], 0)       # each joint later than the one before
            for s in "LR":
                body[f"{s}_Shoulder"] = tilt(-14 * (targets[s, "front"][f, 2] - targets[s, "front"][:, 2].mean()) / (stride * DOWN / 2))
            bodies.append(body)
        hips = np.stack([base[0] + .012 * tall * wave(.0), base[1] + .012 * tall * wave(.2, 2) - .012 * tall, np.full(n, base[2])], 1)
        drop = room(bones, bodies, hips, targets, shanks)
        if drop.max() <= SINK * tall:
            break
    else:
        raise ValueError("these legs cannot reach a step")
    for _ in range(40):                                                # one smooth sinking that is never less than any leg needs
        drop = np.maximum(drop, (np.roll(drop, 1) + np.roll(drop, -1) + 2 * drop) / 4)
    hips[:, 1] -= drop
    rows = [solve(bones, bodies[f], hips[f], {leg: v[f] for leg, v in targets.items()}, {leg: v[f] for leg, v in heels.items()}, {leg: v[f] for leg, v in shanks.items()}) for f in range(n)]
    rows, offsets = pack(rows, hips, base)
    return [float(v) for v in np.linspace(0, 1, KEYS)], rows, offsets, float(stride)


def stand(bones):
    """(times 0..1, rows, hip offsets): it stands on all four and breathes; the tail and head move a little. Its paws do not."""
    legs = legs_of(bones)
    tall = np.mean([v[1][1] for v in legs.values()])
    base, n = bones["C_Hips"][1], 24
    t = np.arange(n) / n
    wave = lambda beat, times=1: np.sin(2 * math.pi * (times * t - beat))
    targets = {leg: v[0] for leg, v in legs.items()}
    level = {leg: 0.0 for leg in legs}
    bodies = [{"C_Hips": np.eye(3), "C_Spine": tilt(-.5 * wave(0)[f]), "C_Spine2": tilt(-.5 * wave(0)[f]), "C_Chest": tilt(.8 * wave(.05)[f]), "C_Neck": tilt(1.2 * wave(.1)[f]),
               "C_Head": rot_xyz(-.8 * wave(.12)[f], 1.5 * wave(.3)[f], 0), **{f"C_Tail{i}": rot_xyz(0, 3 * wave(.1 * i)[f], 0) for i in range(1, 5)}} for f in range(n)]
    hips = np.stack([np.full(n, base[0]), base[1] + .004 * tall * (wave(0) - 1), np.full(n, base[2])], 1)
    drop = room(bones, bodies, hips, {leg: [v] * n for leg, v in targets.items()}, {leg: [0] * n for leg in legs})
    hips[:, 1] -= drop.max()
    rows, offsets = pack([solve(bones, bodies[f], hips[f], targets, level, level) for f in range(n)], hips, base)
    return [float(v) for v in np.linspace(0, 1, n + 1)], rows, offsets

"""Measure the four-legged finder and walk on bodies we already have.

  python animal_proof.py joints            finder against animal_marks.json (joints set by eye), and which bodies are refused and why
  python animal_proof.py walk <out dir>    weights and walk of every body found, measured on the skin; writes <name>.npz for animal_film.py
"""
import json
import sys
from pathlib import Path

import numpy as np

import skeleton_animal as A
import walk as W
import walk_animal as G

HERE = Path(__file__).resolve().parent
BODIES = HERE.parents[1] / "scaffold/interface/genesis/arena/bodies"
TRIED = ("foe-m-hound", "coach-hound", "coach-ram", "coach-grazer", "coach-timber", "coach-stomper", "coach-strider", "coach-crawler", "coach-dragon", "coach-drifter")


def body(name):
    """(points with Z up, faces, colours or None) of a one-mesh .glb."""
    data = (BODIES / f"{name}.glb").read_bytes()
    size = int.from_bytes(data[12:16], "little")
    doc, blob = json.loads(data[20:20 + size]), data[28 + size:]

    def read(i):
        a = doc["accessors"][i]
        v, kind = doc["bufferViews"][a["bufferView"]], {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}[a["componentType"]]
        width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
        step = v.get("byteStride", width * np.dtype(kind).itemsize)
        raw = np.frombuffer(blob, "u1", step * (a["count"] - 1) + width * np.dtype(kind).itemsize, v.get("byteOffset", 0) + a.get("byteOffset", 0))
        rows = np.lib.stride_tricks.as_strided(raw, (a["count"], width * np.dtype(kind).itemsize), (step, 1))
        return np.ascontiguousarray(rows).view(kind).reshape(-1, width)
    assert len(doc["meshes"]) == 1 and len(doc["meshes"][0]["primitives"]) == 1
    prim = doc["meshes"][0]["primitives"][0]
    p = read(prim["attributes"]["POSITION"]).astype(float)
    return np.stack([p[:, 0], -p[:, 2], p[:, 1]], 1), read(prim["indices"]).reshape(-1, 3).astype(int)


def marks(name):
    """{bone: place} set by eye, turned to face -Y like the finder's."""
    entry = json.loads((HERE / "animal_marks.json").read_text("utf8")).get(name)
    if not entry:
        return {}
    on = {"-Y": 0, "+X": -90, "+Y": 180}[entry["faces"]]
    return {b: A.turned(np.array(p, float), on) for b, p in entry["marks"].items() if p}, entry["yaw"] + on


def joints():
    total, passed = {}, 0
    for name in TRIED:
        points, faces = body(name)
        try:
            found = A.find(points, faces)
        except A.NotAnAnimal as why:
            print(f"{name:15} refused: {why}")
            continue
        passed += 1
        seen, yaw = marks(name)
        seen = {b: A.turned(p, found["turn"] - yaw) for b, p in seen.items()}        # the eye's turn and the finder's differ by a hair
        miss = {b: float(np.linalg.norm(found["at"][b] - p)) * 100 for b, p in seen.items()}
        total[name] = miss
        worst = sorted(miss, key=miss.get)[::-1]
        print(f"{name:15} found, turned {found['turn']:.0f}: joints off by {np.mean(list(miss.values())):.1f} % of its height on average, middle one {np.median(list(miss.values())):.1f}; "
              f"{sum(v <= 3 for v in miss.values())} of {len(miss)} within 3 %; worst " + ", ".join(f"{b} {miss[b]:.1f}" for b in worst[:6]))
    print(f"{passed} of {len(TRIED)} bodies found, {len(TRIED) - passed} refused")
    return total


def played(bones, clip, moments):
    """World turn and place of every bone at moments 0..1, read between the keys as a player does: turns blended and made whole again."""
    times, rows, offsets = clip[:3]
    out = []
    for m in moments:
        q = {b: np.array([np.interp(m, times, [r[b][i] for r in rows]) for i in range(4)]) for b in rows[0]}
        hips = bones["C_Hips"][1] + [np.interp(m, times, [o[i] for o in offsets]) for i in range(3)]
        out.append(W.fk(bones, {b: W.rot(v) for b, v in q.items()}, hips))
    return out


def skinned(points, table, bones, pose):
    """The skin in one pose. points in .glb axes."""
    turned, at = pose
    rest = W.fk(bones, {})[1]
    return sum(table[:, i, None] * ((points - rest[b]) @ turned[b].T + at[b]) for i, b in enumerate(A.NAMES))


def measure(points, faces, found, table):
    """Numbers of the walk in body heights: a body one metre high slides that many metres."""
    bones = G.bones_of(found["at"])
    skin = np.stack([points[:, 0], points[:, 2], -points[:, 1]], 1)
    clip = G.walk(bones)
    count, stride = 240, clip[3]
    poses = played(bones, clip, np.arange(count) / count)
    shapes = np.array([skinned(skin, table, bones, p) for p in poses])
    shapes[..., 2] += stride * (np.arange(count) / count)[:, None]                     # as it walks on over the floor
    own = {leg: table[:, A.NAMES.index(f"{leg[0]}_{G.LIMB[leg[1]][3]}")] for leg in G.BEAT}
    slide, down = {}, np.zeros(count, int)
    for leg, beat in G.BEAT.items():
        sole = (own[leg] > .999) & (skin[:, 1] < skin[own[leg] > .999, 1].min() + .02)
        when = (np.arange(count) / count - beat) % 1
        planted = np.flatnonzero(when < G.DOWN - 1 / count)
        planted = planted[np.argsort(when[planted])]
        spots = shapes[planted][:, sole].copy()
        spots[..., 2] += stride * (np.diff(planted, prepend=planted[0]) < 0).cumsum()[:, None]          # past the end of the loop
        slide[leg] = float(np.linalg.norm(np.ptp(spots, 0), axis=1).max())
        level = skin[sole, 1].min()
        down += shapes[:, sole, 1].min(1) < level + .004
    ends = max(abs(np.array(clip[1][0][b]) - clip[1][-1][b]).max() for b in clip[1][0])
    lift = {leg: float(np.ptp([p[1][f"{leg[0]}_{G.LIMB[leg[1]][3]}"][1] for p in poses])) for leg in G.BEAT}
    return clip, bones, {"slide": max(slide.values()), "under": float(-shapes[..., 1].min()), "fewest down": int(down.min()), "most down": int(down.max()), "ends differ": float(ends), "stride": stride,
                         "lift": min(lift.values())}


def walking(out):
    out.mkdir(parents=True, exist_ok=True)
    for name in TRIED:
        points, faces = body(name)
        try:
            found = A.find(points, faces)
        except A.NotAnAnimal:
            continue
        table = A.weights(found, faces)
        clip, bones, m = measure(found["points"], faces, found, table)
        crossed = max(float(table[found["points"][:, 0] * sign > .3 * abs(found["at"][f"{s}_ForePaw"][0])][:, [i for i, b in enumerate(A.NAMES) if b[0] == other]].sum(1).max())
                      for s, other, sign in (("L", "R", 1), ("R", "L", -1)))
        print(f"{name:15} rows sum to 1 within {abs(table.sum(1) - 1).max():.0e}, most bones on a point {(table > 0).sum(1).max()}, share of a leg on the other side {crossed:.3f}")
        print(f"{'':15} at one metre high: a planted paw slides {m['slide'] * 100:.2f} cm, deepest point under the floor {m['under'] * 100:.2f} cm, paws down {m['fewest down']} to {m['most down']}, "
              f"stride {m['stride'] * 100:.0f} cm, paws lift {m['lift'] * 100:.1f} cm, first and last key differ by {m['ends differ']:.0e}")
        breathing = G.stand(bones)
        frames = {}
        skin = np.stack([found["points"][:, 0], found["points"][:, 2], -found["points"][:, 1]], 1)
        for clip_name, c, k in (("walk", clip, 36), ("stand", breathing, 36)):
            shapes = np.array([skinned(skin, table, bones, p) for p in played(bones, c, np.arange(k) / k)])
            frames[clip_name] = np.stack([shapes[..., 0], -shapes[..., 2], shapes[..., 1]], -1).astype("f4")
        np.savez_compressed(out / f"{name}.npz", faces=faces, rest=found["points"].astype("f4"), stride=m["stride"], strongest=np.argmax(table, 1), table=table.astype("f4"),
                            names=A.NAMES, joints=np.array([found["at"][b] for b in A.NAMES]), **frames)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    walking(Path(sys.argv[2])) if sys.argv[1:2] == ["walk"] else joints()

"""python -m pytest test_walk.py   (numpy; reads the packs on disk). A foot stays put while it is down, the stride loops, robes hang, legs are apart."""
import json

import numpy as np
import pytest

import pack_home
import walk

WALKERS = [g for g, me in pack_home.GODS.items() if "tail" not in me]


def walk_clip(data):
    """The WALK clip of a packed god read at 240 moments: (doc, {(bone, path): rows}, first and last keys of every track)."""
    size = int.from_bytes(data[12:16], "little")
    doc, blob = json.loads(data[20:20 + size]), data[28 + size:]

    def read(i):
        a = doc["accessors"][i]
        width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
        return np.frombuffer(blob, "<f4", a["count"] * width, doc["bufferViews"][a["bufferView"]].get("byteOffset", 0)).reshape(-1, width)
    anim = next(a for a in doc["animations"] if a["name"] == "WALK")
    clock, tracks, ends = np.arange(240) / 240, {}, []
    for c in anim["channels"]:
        s = anim["samplers"][c["sampler"]]
        times, keys = read(s["input"])[:, 0], read(s["output"])
        name = doc["nodes"][c["target"]["node"]]["name"].removeprefix("J_Bip_")
        tracks[name, c["target"]["path"]] = np.stack([np.interp(clock, times, keys[:, i]) for i in range(keys.shape[1])], 1)
        ends.append((keys[0], keys[-1]))
    return doc, tracks, ends


@pytest.mark.parametrize("file", [g + end for g in WALKERS for end in ("", "-lean")])
def test_feet_stay_and_the_stride_loops(file):
    doc, tracks, ends = walk_clip((pack_home.ROOM / f"{file}.glb").read_bytes())
    for first, last in ends:
        assert np.array_equal(first, last)
    bones = walk.skeleton(doc)
    feet = np.array([[walk.fk(bones, {b: walk.rot(v[f]) for (b, p), v in tracks.items() if p == "rotation"}, tracks["C_Hips", "translation"][f])[1][s + "_Foot"]
                      for s in "LR"] for f in range(240)])
    for foot in range(2):
        strike = np.argmax(feet[:, foot, 2])
        down = (strike + np.arange(8, 112)) % 240            # the half stride after his heel strikes, less a key at either end
        floor = feet[down, foot, 2] + pack_home.STRIDE * np.arange(8, 112) / 240        # where it is on the floor as he walks on
        assert np.ptp(floor) < .012, f"{file}: a foot slides {np.ptp(floor) * 100:.1f} cm"
        assert np.ptp(feet[down, foot, 1]) < .006, f"{file}: a planted foot rises {np.ptp(feet[down, foot, 1]) * 100:.1f} cm"
        assert np.ptp(feet[:, foot, 1]) > .06, f"{file} shuffles"
        swing = feet[(strike + np.arange(124, 241, 13)) % 240, foot, 2]           # the lifted half, in nine equal parts
        assert np.diff(swing).min() > 0 and np.diff(swing).max() < .3 * np.ptp(swing), f"{file}: a lifted foot hangs back, then snaps forward"


def test_the_smallest_turn_also_turns_right_round():
    for a, b in ((0, 1, 0), (0, -1, 0)), ((1, 0, 0), (-1, 0, 0)), ((0, 1, 0), (0, 0, 1)), ((0, 1, 0), (0, 1, 0)):
        m = walk.swing(np.array(a, float), np.array(b, float))
        assert np.allclose(m @ a, b) and np.allclose(m @ m.T, np.eye(3)) and np.isclose(np.linalg.det(m), 1)


def test_a_robe_hangs_from_the_hips():
    bones = ["C_Hips"] + [f"{s}_{p}" for s in "LR" for p in ("UpperLeg", "LowerLeg", "Foot", "ToeBase")]
    points = np.array([(0, .05, 0), (0, .5, 0), (0, 1.0, 0)])
    row = np.zeros((3, 9)); row[:, 2] = 1                      # all on the left shin
    out = pack_home.hung(row, points, bones, .1, .5)
    assert np.allclose(out.sum(1), 1) and np.allclose(out[0], row[0])
    assert np.allclose(out[1, :2], .5) and out[1, 2] == 0


def test_each_leg_moves_only_its_own_side():
    bones = ["C_Hips"] + [f"{s}_{p}" for s in "LR" for p in ("UpperLeg", "LowerLeg", "Foot", "ToeBase")]
    points = np.array([(.05, .02, 0), (-.05, .02, 0), (0, .5, 0), (.2, .5, 0), (0, 1.0, 0)])
    row = np.zeros((5, 9)); row[:4, 7] = .8; row[:4, 0] = .2; row[4, 0] = 1             # everything on the right foot, some on the hips
    out = pack_home.own_legs(row, points, bones, {"L_LowerLeg": (.1, .5, 0)})
    assert np.allclose(out.sum(1), 1) and np.allclose(out[:, 0], row[:, 0])
    assert np.allclose(out[:, 3], (.8, 0, .4, .8, 0))


@pytest.mark.parametrize("file", [g + end for g in WALKERS for end in ("", "-lean")])
def test_no_foot_has_points_of_the_other(file):
    doc, blob = pack_home.read_glb(pack_home.ROOM / f"{file}.glb")
    where = doc["meshes"][0]["primitives"][0]["attributes"]
    points, joints, weights = (np.array(pack_home.values(doc, blob, where[k])) for k in ("POSITION", "JOINTS_0", "WEIGHTS_0"))
    names = np.array([doc["nodes"][j]["name"].removeprefix("J_Bip_")[:2] for j in doc["skins"][0]["joints"]])[joints.astype(int)]
    knee = walk.fk(walk.skeleton(doc), {})[1]["L_LowerLeg"][0]
    low = points[:, 1] < .05 * points[:, 1].max()
    for mine, other in ((points[:, 0] > .31 * knee, "R_"), (points[:, 0] < -.31 * knee, "L_")):
        assert (low & mine).any() and (weights * (names == other))[low & mine].sum() < 1e-3

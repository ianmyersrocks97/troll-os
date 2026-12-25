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


def test_ganesh_and_brigid_are_hung_and_cut():
    for god in "ganesh", "brigid":
        me = pack_home.GODS[god]
        assert me["part"] <= me["robe"][0], "a cut above the hem would open his robe"


def test_a_robe_hangs_from_the_hips():
    bones = ["C_Hips"] + [f"{s}_{p}" for s in "LR" for p in ("UpperLeg", "LowerLeg", "Foot", "ToeBase")]
    points = np.array([(0, .05, 0), (0, .5, 0), (0, 1.0, 0)])
    row = np.zeros((3, 9)); row[:, 2] = 1                      # all on the left shin
    out = pack_home.hung(row, points, bones, .1, .5)
    assert np.allclose(out.sum(1), 1) and np.allclose(out[0], row[0])
    assert np.allclose(out[1, :2], .5) and out[1, 2] == 0


def test_joined_legs_are_cut():
    bones = [f"{s}_{p}" for s in "LR" for p in ("UpperLeg", "LowerLeg", "Foot", "ToeBase")]
    points = np.array([(1, 0, 0), (.1, 0, 0), (-.1, 0, 0), (-1, 0, 0), (0, 1.0, 0)])
    row = np.zeros((5, 8)); row[:, 1] = (1, .6, .4, 0, .5); row[:, 5] = 1 - row[:, 1]
    out, left = pack_home.parted(row, points, np.array([(0, 1, 2), (0, 1, 4), (2, 3, 4)]), bones, .5)
    assert left.tolist() == [[0, 1, 4], [2, 3, 4]] and np.allclose(out.sum(1), 1)
    assert out[1, 1] == 1 and out[2, 5] == 1 and out[4, 1] == .5
    row[4] = 0                                                 # low, but on the hips alone: neither leg's
    points[4, 1] = .1
    out, left = pack_home.parted(row, points, np.array([(0, 1, 4), (2, 3, 4)]), bones, .5)
    assert len(left) == 2 and not out[4].any()

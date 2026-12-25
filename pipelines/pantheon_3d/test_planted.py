"""python -m pytest test_planted.py   (numpy; reads the packs on disk). A planted god's foot stays put while it is down, and his walk loops."""
import json

import numpy as np
import pytest

import pack_home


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


def rotation(q):
    x, y, z, w = q / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


@pytest.mark.parametrize("file", [g + end for g, me in pack_home.GODS.items() if me.get("planted") for end in ("", "-lean")])
def test_planted_feet_stay_and_the_stride_loops(file):
    doc, tracks, ends = walk_clip((pack_home.ROOM / f"{file}.glb").read_bytes())
    for first, last in ends:
        assert np.array_equal(first, last)
    feet = np.array([[pack_home.fk(doc, {b: rotation(v[f]) for (b, p), v in tracks.items() if p == "rotation"}, tracks["C_Hips", "translation"][f])[1][s + "_Foot"]
                      for s in "LR"] for f in range(240)])
    for foot, strike in enumerate((.25, .75)):               # each is down for the half stride after its heel strikes
        since = (np.arange(240) / 240 - strike) % 1
        down = np.flatnonzero(since < .5)[np.argsort(since[since < .5])]
        floor = feet[down, foot, 2] + pack_home.STRIDE * since[down]        # where it is on the floor as he walks on
        assert np.ptp(floor) < .01, f"{file}: a foot slides {np.ptp(floor) * 100:.1f} cm"
        assert np.ptp(feet[down, foot, 1]) < .01

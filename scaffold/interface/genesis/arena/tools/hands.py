"""Player hands from Handcraft (github.com/kevintngo/handcraft @ af2c578e, MIT, (c) 2026 Kevin Ngo): python hands.py <handcraft>/library out.glb
Keeps both skinned hands as four parts (plate, joint, metal, glow) and ten finger clips at 20 frames a second."""
import json, struct, sys
from pathlib import Path
import numpy as np

PARTS = {"plate": ("Porcelain", "Frost"), "joint": ("Lining", "Crease", "Sole"), "metal": ("Titanium", "Bronze"), "glow": ("Signal",)}
CLIPS, STEP = ("Rest", "Gather", "Ripple", "Fidget", "Stretch", "Catch", "Handle", "Dial", "Token", "Toss"), 3
TYPE, KIND = {"SCALAR": 1, "VEC3": 3, "VEC4": 4, "MAT4": 16}, {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}


def load(path):
    b = path.read_bytes(); n = struct.unpack("<I", b[12:16])[0]; j = json.loads(b[20:20 + n]); data = b[28 + n:]

    def read(i):
        a = j["accessors"][i]; v = j["bufferViews"][a["bufferView"]]; w = TYPE[a["type"]]; d = np.dtype(KIND[a["componentType"]])
        assert v.get("byteStride", w * d.itemsize) == w * d.itemsize
        return np.frombuffer(data, d, a["count"] * w, v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(a["count"], w)
    return j, read


def main(library, out):
    j, read = load(library / "neutral.glb"); motion, frames = load(library / "hands.glb")
    accessors, views, blob = [], [], bytearray()

    def put(a, kind, target=None, bounds=False):
        while len(blob) % 4: blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": a.nbytes, **({"target": target} if target else {})}); blob.extend(a.tobytes())
        accessors.append({"bufferView": len(views) - 1, "componentType": next(k for k, v in KIND.items() if np.dtype(v) == a.dtype), "count": len(a), "type": kind,
                          **({"min": a.min(0).tolist(), "max": a.max(0).tolist()} if bounds else {})})
        return len(accessors) - 1

    names = [m["name"] for m in j["materials"]]; meshes = []
    for mesh in j["meshes"]:
        prims = []
        for n, (part, wanted) in enumerate(PARTS.items()):
            at, no, jo, we, ix, base = [], [], [], [], [], 0
            for p in mesh["primitives"]:
                if names[p["material"]] not in wanted: continue
                a = p["attributes"]; at.append(read(a["POSITION"])); no.append(read(a["NORMAL"])); jo.append(read(a["JOINTS_0"])); we.append(read(a["WEIGHTS_0"]))
                ix.append(read(p["indices"]).astype("<u2") + base); base += len(at[-1])
            assert base < 65536

            prims.append({"material": n, "indices": put(np.concatenate(ix).astype("<u2"), "SCALAR", 34963),
                          "attributes": {"POSITION": put(np.concatenate(at), "VEC3", 34962, True), "NORMAL": put(np.concatenate(no), "VEC3", 34962),
                                         "JOINTS_0": put(np.concatenate(jo), "VEC4", 34962), "WEIGHTS_0": put(np.concatenate(we), "VEC4", 34962)}})
        meshes.append({"name": mesh["name"], "primitives": prims})
    skins = [{**s, "inverseBindMatrices": put(read(s["inverseBindMatrices"]), "MAT4")} for s in j["skins"]]
    nodes = {n["name"]: i for i, n in enumerate(j["nodes"])}; animations = []
    for a in motion["animations"]:
        if a["name"][:-2] not in CLIPS or a["name"][-2:] not in ("_l", "_r"): continue
        channels, samplers, clock = [], [], None
        for c in a["channels"]:
            s = a["samplers"][c["sampler"]]; q = frames(s["output"])[::STEP].copy(); t = (np.arange(len(q), dtype="<f4") * STEP / 60)[:, None].astype("<f4")
            clock = put(t, "SCALAR", None, True) if clock is None else clock
            samplers.append({"input": clock, "output": put(q, "VEC4"), "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": nodes[motion["nodes"][c["target"]["node"]]["name"]], "path": "rotation"}})
        animations.append({"name": a["name"], "channels": channels, "samplers": samplers})
    assert len(animations) == 2 * len(CLIPS)
    while len(blob) % 4: blob.append(0)
    doc = {"asset": {"version": "2.0", "generator": "hands.py", "copyright": "(c) 2026 Kevin Ngo, MIT License, github.com/kevintngo/handcraft"}, "scene": 0, "scenes": [{"nodes": [0, nodes["Shell_l"], nodes["Shell_r"]]}],
           "nodes": [{k: v for k, v in n.items() if k != "extras"} for n in j["nodes"]], "meshes": meshes, "skins": skins, "materials": [{"name": p} for p in PARTS],
           "animations": animations, "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    text = json.dumps(doc, separators=(",", ":")).encode(); text += b" " * (-len(text) % 4)
    out.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(blob)) + struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(blob), b"BIN\0") + blob)
    print(out, out.stat().st_size)


main(Path(sys.argv[1]), Path(sys.argv[2]))

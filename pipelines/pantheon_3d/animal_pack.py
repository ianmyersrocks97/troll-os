"""The mesh of a four-legged animal -> a .glb with its skeleton, weights, STAND and WALK. numpy, scipy (requirements-animal.lock), Pillow.

build(data, name, colour) refuses with NotAnAnimal what skeleton_animal.find() does not read as one. Not a Home Room pack: no expressions, no item, no gestures.
"""
import io
import json
import math
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

import animal_face
import skeleton_animal as A
import walk_animal as G
from skeleton_animal import NotAnAnimal  # noqa: F401  (make_god catches it here)

HERE = Path(__file__).resolve().parent
HEIGHT = 1.0                                # metres from the floor to the highest point; an order says no size
KIND = {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}
WIDE = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
BLINKS = ((0, 0), (1.3, 0), (1.38, 1), (1.44, 1), (1.6, 0), (4, 0))      # seconds of STAND, how far shut
GAIT = 1.15                                 # seconds a stride takes at one metre high; a bigger animal walks slower, by the root


def read(data):
    size = int.from_bytes(data[12:16], "little")
    return json.loads(data[20:20 + size]), data[28 + size:]


def values(doc, blob, i):
    a = doc["accessors"][i]
    v, kind = doc["bufferViews"][a["bufferView"]], np.dtype(KIND[a["componentType"]])
    row = WIDE[a["type"]] * kind.itemsize
    step = v.get("byteStride", row)
    raw = np.frombuffer(blob, "u1", step * (a["count"] - 1) + row, v.get("byteOffset", 0) + a.get("byteOffset", 0))
    rows = np.lib.stride_tricks.as_strided(raw, (a["count"], row), (step, 1))
    return np.ascontiguousarray(rows).view(kind).reshape(-1, WIDE[a["type"]])


def body(data):
    """(points with Z up, faces, first primitive, doc, blob) of a one-mesh .glb."""
    doc, blob = read(data)
    if len(doc["meshes"]) != 1 or len(doc["meshes"][0]["primitives"]) != 1:
        raise ValueError("one mesh with one material is needed")
    prim = doc["meshes"][0]["primitives"][0]
    p = values(doc, blob, prim["attributes"]["POSITION"]).astype(float)
    return np.stack([p[:, 0], -p[:, 2], p[:, 1]], 1), values(doc, blob, prim["indices"]).reshape(-1, 3).astype(int), prim, doc, blob


class Glb:
    def __init__(self):
        self.doc, self.blob = {"asset": {"version": "2.0", "generator": "HIVE animal_pack"}, "accessors": [], "bufferViews": []}, bytearray()

    def view(self, data, **more):
        self.blob += b"\0" * (-len(self.blob) % 4)
        self.doc["bufferViews"].append({"buffer": 0, "byteOffset": len(self.blob), "byteLength": len(data), **more})
        self.blob += data
        return len(self.doc["bufferViews"]) - 1

    def add(self, table, kind, limits=False, **more):
        table = np.asarray(table)
        code = {"f4": 5126, "u4": 5125, "u2": 5123, "u1": 5121}[table.dtype.str[1:]]
        row = {"bufferView": self.view(table.tobytes(), **more), "componentType": code, "count": len(table), "type": kind}
        if limits:
            flat = table.reshape(len(table), -1)
            row |= {"min": flat.min(0).tolist(), "max": flat.max(0).tolist()}
        self.doc["accessors"].append(row)
        return len(self.doc["accessors"]) - 1

    def bytes(self):
        self.blob += b"\0" * (-len(self.blob) % 4)
        self.doc["buffers"] = [{"byteLength": len(self.blob)}]
        text = json.dumps(self.doc, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        return b"glTF" + b"".join(int(n).to_bytes(4, "little") for n in (2, 28 + len(text) + len(self.blob), len(text))) + b"JSON" + text + len(self.blob).to_bytes(4, "little") + b"BIN\0" + self.blob


def build(data, name, colour, height=HEIGHT, face=None):
    """-> (the .glb, facts). face: (approved picture of the face, window on the head, marks), see animal_face.py; without it the mesh keeps its own face and does not blink."""
    points, faces, prim, old, blob = body(data)
    found = A.find(points, faces)
    table = A.weights(found, faces)
    bones = G.bones_of(found["at"])
    walk, stand = G.walk(bones), G.stand(bones)
    glb = Glb()
    doc = glb.doc
    up = lambda p: np.stack([p[:, 0], p[:, 2], -p[:, 1]], 1)
    rows = {"POSITION": up(found["points"]) * height, "WEIGHTS": table}
    if "NORMAL" in prim["attributes"]:
        n = values(old, blob, prim["attributes"]["NORMAL"]).astype(float)
        rows["NORMAL"] = up(A.turned(np.stack([n[:, 0], -n[:, 2], n[:, 1]], 1) @ found["lean"].T, found["turn"]))
    if "TEXCOORD_0" in prim["attributes"]:
        rows["TEXCOORD_0"] = values(old, blob, prim["attributes"]["TEXCOORD_0"])
    pictures = []
    for image in old.get("images", []):
        v = old["bufferViews"][image["bufferView"]]
        pictures.append(Image.open(io.BytesIO(blob[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]])).convert("RGB"))
    shut = None
    if face:
        picture, frame, marks = face
        m = old["materials"][prim["material"]]
        which = {k: old["textures"][t["index"]]["source"] for k, t in (("colour", m["pbrMetallicRoughness"]["baseColorTexture"]), ("bumps", m.get("normalTexture")), ("shade", m.get("occlusionTexture"))) if t}
        for k, p in animal_face.painted({k: pictures[i] for k, i in which.items()}, rows["POSITION"], faces, rows["TEXCOORD_0"], picture, frame, marks).items():
            pictures[which[k]] = p
        rows, faces, shut = animal_face.blink(rows, faces, A.NAMES.index("C_Head"), frame, marks)
    skin = {"POSITION": glb.add(rows["POSITION"].astype("<f4"), "VEC3", True, target=34962)}
    if "NORMAL" in rows:
        skin["NORMAL"] = glb.add(rows["NORMAL"].astype("<f4"), "VEC3", target=34962)
    if "TEXCOORD_0" in rows:
        skin["TEXCOORD_0"] = glb.add(rows["TEXCOORD_0"].astype("<f4"), "VEC2", target=34962)
    slots = np.argsort(-rows["WEIGHTS"], 1)[:, :4]
    share = np.take_along_axis(rows["WEIGHTS"], slots, 1)
    skin["JOINTS_0"] = glb.add(np.where(share > 0, slots, 0).astype("u1"), "VEC4", target=34962)
    skin["WEIGHTS_0"] = glb.add((share / share.sum(1, keepdims=True)).astype("<f4"), "VEC4", target=34962)
    used = json.loads(json.dumps(old["materials"][prim["material"]])) if "material" in prim else {}
    # The generator calls fur metal, which then renders nearly black; no animal is made of metal.
    used.setdefault("pbrMetallicRoughness", {})["metallicFactor"] = 0
    doc["materials"] = [used]
    doc |= {k: old[k] for k in ("textures", "samplers") if old.get(k)}
    for image in pictures:
        out = io.BytesIO()
        image.save(out, "JPEG", quality=90)
        doc.setdefault("images", []).append({"bufferView": glb.view(out.getvalue()), "mimeType": "image/jpeg"})
    doc["meshes"] = [{"name": name, "primitives": [{"attributes": skin, "indices": glb.add(faces.ravel().astype("<u4"), "SCALAR", target=34963), "material": 0}]}]
    if shut is not None:
        doc["meshes"][0] |= {"weights": [0], "extras": {"targetNames": ["blink"]}}
        doc["meshes"][0]["primitives"][0]["targets"] = [{"POSITION": glb.add(shut.astype("<f4"), "VEC3", True, target=34962)}]
    at = {b: np.array([v[0], v[2], -v[1]]) * height for b, v in found["at"].items()}
    first = 2                                   # nodes: the animal, its skin, then the bones
    speed = GAIT * math.sqrt(height)
    doc["nodes"] = [{"name": name, "children": [1, first], "extras": {"kind": "animal", "colour": colour, "height": height, "stride": walk[3] * height, "strideSeconds": speed}}, {"name": f"{name}_skin", "mesh": 0, "skin": 0}]
    for b, (parent, offset) in bones.items():
        kids = [first + A.NAMES.index(c) for c in A.NAMES if A.PARENTS[c] == b]
        doc["nodes"].append({"name": b, "translation": (offset * height).tolist(), **({"children": kids} if kids else {})})
    inverse = np.tile(np.eye(4), (len(A.NAMES), 1, 1))
    inverse[:, 3, :3] = [-at[b] for b in A.NAMES]                 # rows here are columns there
    doc["skins"] = [{"joints": [first + i for i in range(len(A.NAMES))], "skeleton": first, "inverseBindMatrices": glb.add(inverse.astype("<f4").reshape(-1, 16), "MAT4")}]
    doc["animations"] = []
    for clip, (times, rows, hips), seconds in (("STAND", stand, 4.0), ("WALK", walk[:3], speed)):
        when = glb.add((np.array(times) * seconds).astype("<f4"), "SCALAR", True)
        samplers, channels = [], []
        for b in rows[0]:
            samplers.append({"input": when, "output": glb.add(np.array([r[b] for r in rows], "<f4"), "VEC4")})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": first + A.NAMES.index(b), "path": "rotation"}})
        samplers.append({"input": when, "output": glb.add(((bones["C_Hips"][1] + np.array(hips)) * height).astype("<f4"), "VEC3")})
        channels.append({"sampler": len(samplers) - 1, "target": {"node": first, "path": "translation"}})
        if shut is not None and clip == "STAND":
            when = glb.add(np.array(BLINKS, "<f4")[:, 0].copy(), "SCALAR", True)
            samplers.append({"input": when, "output": glb.add(np.array(BLINKS, "<f4")[:, 1].copy(), "SCALAR")})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": 1, "path": "weights"}})
        doc["animations"].append({"name": clip, "samplers": samplers, "channels": channels})
    doc["scenes"], doc["scene"] = [{"nodes": [0]}], 0
    facts = {"triangles": len(faces), "bones": len(A.NAMES), "turned_degrees": round(found["turn"], 1), "height_m": height, "stride_m": round(walk[3] * height, 3), "stride_seconds": round(speed, 2), "blink": shut is not None,
             "joints": {b: [round(float(x), 3) for x in v] for b, v in found["at"].items()}}
    return glb.bytes(), facts


def photograph(glb, shots, film=False, head=False):
    """Stills from all sides, and a walk from the side, three-quarter and behind when film; only the head from in front, with head.json, when head. -> [front, side, back, face, lifted paw] that were made."""
    from finish import blender
    done = subprocess.run([str(blender()), "--background", "--factory-startup", "--python-exit-code", "1", "-P", str(HERE / "blender/animal_shots.py"), "--", str(glb), str(shots), *(["film"] if film else ["head"] if head else [])],
                          capture_output=True, text=True, errors="replace")
    if done.returncode:
        raise RuntimeError(f"Blender failed: {(done.stdout + done.stderr)[-1500:]}")
    return [p for p in (Path(shots) / f"{n}.png" for n in ("front", "side", "back", "face", "lifted")) if p.exists()]

"""Finish every generated god and item in Blender, verify the exported files, and write output/pantheon_glb/pantheon_manifest.json.

  python finish.py [--god athena] [--only-verify]      (standard library only; no GPU)

Verification reads the .glb bytes itself, so it does not trust what Blender reported.
"""
import argparse
import hashlib
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK, OUT = HERE / "work", HERE.parents[1] / "output/pantheon_glb"
GODS = json.loads((HERE / "gods.json").read_text(encoding="utf8"))
PINS = json.loads((HERE / "pins.json").read_text(encoding="utf8"))
HUMANOID = [f"J_Bip_{s}" for s in ("C_Hips", "C_Spine", "C_Head", *(f"{side}_{part}" for side in "LR" for part in
            ("UpperArm", "LowerArm", "Hand", "UpperLeg", "LowerLeg", "Foot")))]
TYPES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
FORMATS = {5121: ("B", 1), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}


def read_glb(path):
    data = path.read_bytes()
    magic, version, length = struct.unpack_from("<4sII", data)
    assert magic == b"glTF" and version == 2 and length == len(data), "not a complete GLB 2.0 file"
    size, kind = struct.unpack_from("<I4s", data, 12)
    assert kind == b"JSON", "first chunk is not JSON"
    return json.loads(data[20:20 + size]), data[28 + size:]


def values(doc, blob, index):
    a = doc["accessors"][index]
    view = doc["bufferViews"][a["bufferView"]]
    code, width = FORMATS[a["componentType"]]
    n = TYPES[a["type"]]
    start, step = view.get("byteOffset", 0) + a.get("byteOffset", 0), view.get("byteStride", n * width)
    top = {"B": 255, "H": 65535}.get(code, 1) if a.get("normalized") else 1
    return [tuple(x / top for x in struct.unpack_from(f"<{n}{code}", blob, start + i * step)) for i in range(a["count"])]


def picture_size(b):
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", b[16:24])
    i = 2
    while i < len(b):
        marker, size = b[i + 1], struct.unpack(">H", b[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2):
            return struct.unpack(">HH", b[i + 5:i + 9])[::-1]
        i += 2 + size
    raise AssertionError("unreadable texture")


def misplaced(doc, blob, joints, spots, slots, weights, height):
    """Names alone prove nothing: check where each bone sits, and that the part of the body it moves is really there. +X is the god's left."""
    inverse = values(doc, blob, doc["skins"][0]["inverseBindMatrices"])
    at = {n: [-sum(m[4 * i + k] * m[12 + k] for k in range(3)) for i in range(3)] for n, m in zip(joints, inverse)}
    moved = {n: [0, 0, 0, 0] for n in joints}
    for spot, js, ws in zip(spots, slots, weights):
        for j, w in zip(js, ws):
            total = moved[joints[int(j)]]
            for i in range(3):
                total[i] += w * spot[i]
            total[3] += w
    flesh = {n: [t[i] / t[3] for i in range(3)] for n, t in moved.items() if t[3]}
    wrong = []
    bands = {"C_Hips": (.42, .62), "C_Head": (.75, .97), "UpperArm": (.65, .85), "LowerArm": (.5, .75), "Hand": (.4, .65), "UpperLeg": (.4, .58), "LowerLeg": (.18, .38), "Foot": (.02, .15)}
    for name in HUMANOID:
        band = next((b for k, b in bands.items() if name.endswith(k)), None)
        if band and not band[0] < at[name][1] / height < band[1]:
            wrong.append(f"{name} at {at[name][1] / height:.2f} of the height")
        side = {"L": 1, "R": -1}.get(name[6])
        if side and (at[name][0] * side <= 0 or flesh[name][0] * side <= 0):
            wrong.append(f"{name} on the wrong side")
        if abs(flesh[name][1] - at[name][1]) > .25 * height:
            wrong.append(f"{name} moves a far-away part")
    return wrong


def verify(path, rigged):
    """Return measured facts; raises AssertionError with the reason when a rule is broken."""
    doc, blob = read_glb(path)
    prims = [p for m in doc["meshes"] for p in m["primitives"]]
    tris = sum(doc["accessors"][p["indices"]]["count"] // 3 for p in prims)
    assert 0 < tris < 40000, f"{tris} triangles"
    material = doc["materials"][prims[0]["material"]]
    pbr = material["pbrMetallicRoughness"]
    for label, holder, key in (("base colour", pbr, "baseColorTexture"), ("metal/rough", pbr, "metallicRoughnessTexture"), ("normal", material, "normalTexture")):
        assert key in holder, f"no {label} texture"
    sizes = []
    for image in doc["images"]:
        v = doc["bufferViews"][image["bufferView"]]
        at = v.get("byteOffset", 0)
        sizes.append(picture_size(blob[at:at + v["byteLength"]]))
    assert max(max(s) for s in sizes) <= 2048, f"texture sizes {sizes}"
    spots = [v for p in prims for v in values(doc, blob, p["attributes"]["POSITION"])]
    low = [min(v[i] for v in spots) for i in range(3)]
    high = [max(v[i] for v in spots) for i in range(3)]
    assert abs(low[1]) < .005, f"feet at Y={low[1]:.3f}"
    facts = {"triangles": tris, "vertices": len(spots), "texture_px": max(max(s) for s in sizes), "height_m": round(high[1] - low[1], 3), "bones": 0,
             "bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    if rigged:
        assert doc.get("skins"), "no skeleton"
        joints = [doc["nodes"][j].get("name", "") for j in doc["skins"][0]["joints"]]
        lost = [b for b in HUMANOID if b not in joints]
        assert not lost, f"missing bones {lost}"
        weights = [w for p in prims for w in values(doc, blob, p["attributes"]["WEIGHTS_0"])]
        bad = sum(abs(sum(w) - 1) > .02 for w in weights)
        assert not bad, f"{bad} vertices without full weights"
        slots = [j for p in prims for j in values(doc, blob, p["attributes"]["JOINTS_0"])]
        used = {int(j) for js, ws in zip(slots, weights) for j, w in zip(js, ws) if w > .05}
        idle = [b for b in HUMANOID if joints.index(b) not in used]
        assert not idle, f"bones that move nothing: {idle}"
        wrong = misplaced(doc, blob, joints, spots, slots, weights, high[1])
        assert not wrong, f"bones not where their names say: {wrong}"
        facts["bones"] = len(joints)
    return facts


def blender():
    return sorted(Path("C:/Program Files/Blender Foundation").glob("*/blender.exe"))[-1]


def build(mesh, name, height, shots, *extra):
    done = subprocess.run([str(x) for x in (blender(), "--background", "--factory-startup", "--python-exit-code", 1, "-P", HERE / "blender/optimize_glb.py", "--",
                                            mesh, name, height, OUT, shots, *[e for e in extra if e and e.exists()])], capture_output=True, text=True, errors="replace")
    if done.returncode or not (OUT / f"{name}.glb").exists():
        sys.exit(f"{name}: Blender failed\n{(done.stdout + done.stderr)[-3000:]}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--god", action="append", choices=GODS)
    p.add_argument("--only-verify", action="store_true")
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rows, failed = {}, 0
    for god, spec in GODS.items():
        folder = WORK / god
        jobs = [(f"god_{god}", folder / "mesh.glb", spec.get("height", 1.8), folder / "shots", (HERE / "gods.json", folder / "face.png"), True)]
        jobs += [(f"item_{god}_{n}", folder / "items" / f"{n}.glb", i["length"], folder / "items" / n, (), False) for n, i in spec["items"].items()]
        for name, mesh, height, shots, extra, rigged in jobs:
            if not a.only_verify and mesh.exists() and (not a.god or god in a.god):
                raw = folder / "raw_face.png"
                if rigged and not raw.exists():         # the unpainted face, which `generate_gods.py face` lines its picture up with
                    build(mesh, name, height, shots)
                    shutil.copy(shots / "face.png", raw)
                build(mesh, name, height, shots, *extra)
            for file in (f"{name}.glb", f"{name}_light.glb"):
                if not (OUT / file).exists():
                    rows[file] = {"status": "NOT_RUN"}
                    continue
                try:
                    rows[file] = {"status": "PASS", "system": spec["system"], **verify(OUT / file, rigged)}
                except (AssertionError, KeyError, struct.error) as e:
                    rows[file] = {"status": "FAIL", "reason": f"{type(e).__name__}: {e}"}
                    failed += 1
    manifest = {"generator": {"mesh": "Pixal3D multi-view int8 (ComfyUI " + PINS["comfyui"]["tag"] + ")", "references": "FLUX.2 Klein 4B, 4 steps", "rig": "one 22-bone skeleton, joints marked per god in gods.json, geometric weights (blender/skeleton.py)",
                              "models": [{k: m[k] for k in ("repo", "revision", "file", "sha256", "licence")} for m in PINS["models"]],
                              "seed": 7, "seed_exceptions": {"loki views": 11, "hephaestus views": 11, "thoth views": 11, "pele views": 11, "golem left and back": 11, "odin left and back": 11}, "steps": [12, 20, 12, 12], "cfg": [7.5, 7.5, 7.5, 1.0]}, "files": rows}
    (OUT / "pantheon_manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf8")
    for file, r in rows.items():
        print(f"{r['status']:8}{file:36}{r.get('triangles', ''):>7} tris {r.get('bones', ''):>3} bones {r.get('bytes', 0) / 1e6:5.1f} MB  {r.get('reason', '')}")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()

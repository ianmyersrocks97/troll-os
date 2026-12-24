"""Runs INSIDE Blender: one JSON request per stdin line, one marked JSON answer per stdout line. Ends when stdin closes."""
import json
import math
import sys

import bpy

MARK = "@@HIVE@@"


def mesh(name, verts, faces, color):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.polygons.foreach_set("use_smooth", [True] * len(faces))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = False
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = 0.6
    me.materials.append(mat)
    return ob


def grid(verts, faces, nu, nv, point):
    base = len(verts)
    for a in range(nu + 1):
        for b in range(nv + 1):
            verts.append(point(a / nu, 2 * b / nv - 1))
    w = nv + 1
    faces += [(base + a * w + b, base + a * w + b + 1, base + (a + 1) * w + b + 1, base + (a + 1) * w + b)
              for a in range(nu) for b in range(nv)]


def petals(r):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    n, golden = r["count"], math.radians(r["golden_angle"])
    verts, faces = [], []
    for i in range(n):
        t = i / max(1, n - 1)  # 0 = tight centre, 1 = open outer petal
        r0, height, half = 0.05 + 0.20 * t, 0.62 + 0.10 * math.sin(math.pi * t) - 0.10 * t, 2.3 - 1.35 * t

        def point(u, v, i=i, t=t, r0=r0, height=height, half=half):
            ang = i * golden + v * half * (0.30 + 0.70 * math.sin(math.pi * min(1, 0.12 + 0.62 * u)))
            up = u * (1 - 0.22 * v ** 4 * u)
            rad = r0 * (0.25 + 0.75 * math.sin(math.pi / 2 * min(1, 2.2 * u))) + 0.34 * t * up ** 2 + 0.10 * t * up ** 6
            rad += 0.012 * v + 0.02 * t * u * math.sin(5 * v + i)
            return rad * math.cos(ang), rad * math.sin(ang), height * up - 0.13 * t * up ** 6
        grid(verts, faces, 14, 16, point)
    mesh("Petals", verts, faces, (0.8, 0.8, 0.8))
    verts, faces = [], []
    bend = lambda u: 0.22 * math.sin(1.5 * u)  # noqa: E731
    grid(verts, faces, 24, 12, lambda u, v: (0.028 * math.cos(math.pi * v) + bend(u), 0.028 * math.sin(math.pi * v), 0.03 - 1.9 * u))
    for side, u0 in ((1, 0.42), (-1, 0.62)):
        grid(verts, faces, 12, 6, lambda u, v, side=side, u0=u0: (
            bend(u0) + side * 0.62 * u, 0.17 * v * math.sin(math.pi * u ** 0.8), 0.03 - 1.9 * u0 + 0.34 * u - 0.30 * u * u + 0.05 * abs(v)))
    for k in range(5):
        a = k * math.tau / 5
        grid(verts, faces, 8, 4, lambda u, v, a=a: (
            (0.03 + 0.30 * u) * math.cos(a + 0.45 * v * (1 - u)), (0.03 + 0.30 * u) * math.sin(a + 0.45 * v * (1 - u)), 0.0 + 0.16 * u * u - 0.05 * u))
    mesh("Stem", verts, faces, (0.05, 0.22, 0.06))
    bpy.ops.wm.save_as_mainfile(filepath=r["out"], compress=False)


def material(r):
    bpy.ops.wm.open_mainfile(filepath=r["src"], load_ui=False)
    b = bpy.data.objects[r["target"]].data.materials[0].node_tree.nodes["Principled BSDF"]
    srgb = [int(r["base_color"][i:i + 2], 16) / 255 for i in (1, 3, 5)]
    b.inputs["Base Color"].default_value = (*[c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb], 1)
    b.inputs["Roughness"].default_value = r["roughness"]
    b.inputs["Sheen Weight"].default_value = 0.25
    b.inputs["Sheen Tint"].default_value = b.inputs["Base Color"].default_value  # white sheen turns red petals pink
    bpy.ops.wm.save_as_mainfile(filepath=r["out"], compress=False)


def glb(r):
    bpy.ops.wm.open_mainfile(filepath=r["src"], load_ui=False)
    bpy.ops.export_scene.gltf(filepath=r["out"], export_format="GLB")


OPS = {"petals": petals, "material": material, "glb": glb}
bpy.context.preferences.filepaths.save_version = 0
for line in sys.stdin:
    try:
        req = json.loads(line)
        OPS[req["op"]](req)
        answer = {"ok": True}
    except Exception as exc:
        answer = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:500]}
    print(f"\n{MARK}{json.dumps(answer)}", flush=True)

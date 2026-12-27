"""Film the skins animal_proof.py wrote: walking over a ruled floor, from the side and three-quarter, plus stills.

  blender -b --factory-startup -P animal_film.py -- <dir with .npz> <out dir> <name> ...
The floor lines are a tenth of its height apart, every fifth one dark: a planted paw must keep its place between them.
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

src, out, *names = sys.argv[sys.argv.index("--") + 1:]
LOOPS, SIZE = 3, 720


def material(name, colour):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*colour, 1)
    return m


def mesh(name, points, faces, colours, which=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(np.asarray(points).tolist(), [], np.asarray(faces).tolist())
    for i, c in enumerate(colours):
        me.materials.append(material(f"{name}{i}", c))
    if which is not None:
        me.polygons.foreach_set("material_index", np.asarray(which, np.int32))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


for name in names:
    data = np.load(Path(src) / f"{name}.npz")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "BLENDER_WORKBENCH"
    s.render.resolution_x = s.render.resolution_y = SIZE
    shade = s.display.shading
    shade.light, shade.color_type, shade.show_cavity, shade.show_shadows = "STUDIO", "MATERIAL", True, False
    s.world = bpy.data.worlds.new("w")
    shade.background_type, s.world.color = "WORLD", (.62, .66, .72)
    stride = float(data["stride"])
    left = np.array([str(n)[0] for n in data["names"]])
    side = left[data["strongest"]][data["faces"]]                  # its left legs blue, its right ones orange, the body grey
    which = np.where((side == "L").sum(1) > 1, 1, np.where((side == "R").sum(1) > 1, 2, 0))
    skin = mesh("skin", data["rest"], data["faces"], ((.62, .6, .56), (.2, .42, .75), (.85, .42, .15)), which)
    front, back, wide = -LOOPS * stride - 1.6, 1.6, 1.1
    mesh("floor", [(-wide, front, 0), (wide, front, 0), (wide, back, 0), (-wide, back, 0)], [(0, 1, 2, 3)], ((.8, .8, .78),))
    bars, quads, dark = [], [], []
    for i in range(math.ceil(front * 10), int(back * 10) + 1):
        y, w = i / 10, .006 if i % 5 else .012
        quads.append([len(bars) + k for k in range(4)])
        bars += [(-wide, y - w / 2, .001), (wide, y - w / 2, .001), (wide, y + w / 2, .001), (-wide, y + w / 2, .001)]
        dark.append(int(i % 5 == 0))
    mesh("lines", bars, quads, ((.5, .55, .6), (.12, .14, .2)), dark)
    cam = bpy.data.cameras.new("c")
    cam.type = "ORTHO"
    eye = bpy.data.objects.new("c", cam)
    s.collection.objects.link(eye)
    s.camera = eye
    span = max(np.ptp(data["rest"], 0).max(), 1) * 1.18
    cam.ortho_scale = span

    def shoot(points, y, look, path, wide=1.0):
        skin.data.vertices.foreach_set("co", (points + [0, y, 0]).ravel().astype("f4"))
        skin.data.update()
        look = Vector(look).normalized()
        cam.ortho_scale = span * wide
        eye.location = Vector((0, y, .46)) + look * 8
        eye.rotation_euler = look.to_track_quat("Z", "Y").to_euler()
        s.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)

    frames = Path(src) / "frames" / name
    walk = data["walk"].astype(float)
    n = len(walk)
    for f in range(n * LOOPS):
        for view, look in (("side", (1, 0, .12)), ("quarter", (.75, -1, .38))):
            shoot(walk[f % n], -stride * f / n, look, frames / f"{view}-{f:03}.png")
    rest = data["rest"].astype(float)
    lifted = int(np.argmax(walk[:, data["strongest"] == list(data["names"]).index("L_ForePaw"), 2].min(1)))
    for shot, points, look in (("side", rest, (1, 0, .05)), ("front", rest, (0, -1, .05)), ("back", rest, (0, 1, .05)), ("below", rest, (0, -.01, -1)),
                               ("lifted", walk[lifted], (.9, -.7, .2)), ("walk", walk[int(.35 * n)], (1, 0, .12)), ("walk2", walk[int(.85 * n)], (-1, 0, .12)), ("above", walk[int(.35 * n)], (.3, .1, 1))):
        bpy.data.objects["floor"].hide_render = bpy.data.objects["lines"].hide_render = shot == "below"
        shoot(points, 0, look, frames / f"still-{shot}.png")

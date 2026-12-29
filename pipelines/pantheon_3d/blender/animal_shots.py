"""Photograph a finished animal: blender -b --factory-startup -P animal_shots.py -- <animal.glb> <out dir> [film|head]

front, side, back, quarter, below and face standing as built; lifted and stand from its clips. film: frames/<view>-NNN.png of a walk over a ruled floor.
head: only head.png, the head from straight in front, and head.json, where that window is (x, height, width) in metres and the body's own middle.
A bare mesh without bones gets the first ones only, so a refused one can be looked at too.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

source, out, *film = sys.argv[sys.argv.index("--") + 1:]
out = Path(out).resolve()
out.mkdir(parents=True, exist_ok=True)
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
bpy.ops.import_scene.gltf(filepath=str(Path(source).resolve()))
s = bpy.context.scene
body = max((o for o in bpy.data.objects if o.type == "MESH"), key=lambda o: len(o.data.vertices))
rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
for o in list(bpy.data.objects):
    if o.type == "MESH" and o is not body:              # the ball the importer draws bones with
        bpy.data.objects.remove(o)


def play(name):
    """Seconds of the clip, now on the rig."""
    for t in rig.animation_data.nla_tracks:
        t.mute = True
    clip = next(a for a in bpy.data.actions if a.name.split("_")[0] == name)
    rig.animation_data.action = clip
    if hasattr(rig.animation_data, "action_slot") and clip.slots:
        rig.animation_data.action_slot = clip.slots[0]
    return clip.frame_range[1]


def skin():
    bpy.context.view_layer.update()
    ob = body.evaluated_get(bpy.context.evaluated_depsgraph_get())
    p = np.array([v.co for v in ob.data.vertices])
    m = np.array(ob.matrix_world)
    return p @ m[:3, :3].T + m[:3, 3]


if rig:
    rig.data.pose_position = "REST"
rest = skin()
low, high = rest.min(0), rest.max(0)
h = high[2] - low[2]
middle = (low + high) / 2
s.render.engine = "BLENDER_EEVEE_NEXT"
s.eevee.taa_render_samples = 16
s.view_settings.view_transform = "Standard"
s.world = bpy.data.worlds.new("w")
s.world.use_nodes = True
s.world.node_tree.nodes["Background"].inputs[0].default_value = (.3, .3, .33, 1)
for angle, power in ((-40, 2.2), (60, 1.2), (180, 1.5)):
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy, sun.rotation_euler = power, (math.radians(55), 0, math.radians(angle))
    s.collection.objects.link(sun)
eye = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
s.collection.objects.link(eye)
s.camera, eye.data.type = eye, "ORTHO"
span = max(high - low) * 1.12


def shoot(path, look, centre=middle, wide=span, size=(1000, 1000)):
    look = Vector(look).normalized()
    eye.location = Vector(centre) + look * 6 * h
    eye.rotation_euler = look.to_track_quat("Z", "Y").to_euler()
    eye.data.ortho_scale = wide
    s.render.resolution_x, s.render.resolution_y = size
    s.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


if rig:
    group = body.vertex_groups["C_Head"].index
    head = rest[[any(g.group == group and g.weight > .5 for g in v.groups) for v in body.data.vertices]]
    around = (head.min(0) + head.max(0)) / 2
if film == ["head"]:
    wide = float(np.ptp(head, 0)[[0, 2]].max() * 1.15)
    shoot(out / "head.png", (0, -1, 0), around, wide, (1024, 1024))
    (out / "head.json").write_text(json.dumps({"frame": [float(around[0]), float(around[2]), wide], "middle": float(middle[0]), "height": float(high[2])}))
    sys.exit()
for name, look in (("front", (0, -1, .03)), ("side", (1, 0, .03)), ("back", (0, 1, .03)), ("quarter", (.7, -1, .3)), ("behind", (.6, 1, .4)), ("below", (0, -.01, -1))):
    shoot(out / f"{name}.png", look)
if rig:
    shoot(out / "face.png", (0, -1, .05), around, np.ptp(head, 0)[[0, 2]].max() * 1.15)
    shoot(out / "face_side.png", (.8, -1, .15), around, np.ptp(head, 0).max() * 1.2)
    if keys := body.data.shape_keys:
        keys.animation_data_clear()
        keys.key_blocks["blink"].value = 1
        shoot(out / "face_blink.png", (0, -1, .05), around, np.ptp(head, 0)[[0, 2]].max() * 1.15)
        shoot(out / "face_blink_side.png", (.8, -1, .15), around, np.ptp(head, 0).max() * 1.2)
        keys.key_blocks["blink"].value = 0
    rig.data.pose_position = "POSE"
    last = play("WALK")
    s.frame_set(round(last * .97))                      # its left hind paw leaves at .65 and is down at 1; the left front one is in the air at .07
    paw = rig.pose.bones["L_ForePaw"]
    best = max(range(round(last) + 1), key=lambda f: (s.frame_set(f), (rig.matrix_world @ paw.head).z)[1])
    s.frame_set(best)
    shoot(out / "lifted.png", (.9, -.7, .2))
    shoot(out / "lifted_paw.png", (.9, -.7, .2), rig.matrix_world @ paw.head, .55 * h)
    play("STAND")
    s.frame_set(20)
    shoot(out / "stand.png", (.9, -.7, .2))
if film == ["film"] and rig:
    last, root = play("WALK"), rig
    while root.parent:
        root = root.parent
    stride = float(root["stride"])
    loops, per, home = 4, 28, root.location.copy()
    line = bpy.data.materials.new("line")
    line.diffuse_color = (.1, .1, .12, 1)
    line.use_nodes = True
    line.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (.12, .13, .2, 1)
    for i in range(-10, int((loops * stride / h + 2) * 5)):       # bars a fifth of its height apart: a paw that is down keeps its place between them
        me = bpy.data.meshes.new("bar")
        y, w = low[1] + h - i * h / 5, .006 * h
        me.from_pydata([(-h, y - w, -.002 * h), (h, y - w, -.002 * h), (h, y + w, -.002 * h), (-h, y + w, -.002 * h)], [], [(0, 1, 2, 3)])
        me.materials.append(line)
        s.collection.objects.link(bpy.data.objects.new("bar", me))
    (out / "frames").mkdir(exist_ok=True)
    for f in range(loops * per):
        on = f / per
        s.frame_set(int(on % 1 * last), subframe=(on % 1 * last) % 1)
        root.location = home + Vector((0, -stride * on, 0))
        for view, look in (("side", (1, 0, .1)), ("quarter", (.75, -1, .35)), ("behind", (.15, 1, .3))):
            shoot(out / "frames" / f"{view}-{f:03}.png", look, middle + np.array([0, -stride * on, 0]), span, (640, 640))

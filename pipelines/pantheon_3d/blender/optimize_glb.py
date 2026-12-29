"""blender --background --factory-startup -P optimize_glb.py -- <mesh.glb> <name> <height m> <glb folder> <preview folder> [gods.json] [face.png]

Floor at Y=0, centred, facing +Z, fixed height, repaired metal and cloth colours, optional sharpened face, optional skeleton and weights.
Writes <name>.glb and <name>_light.glb, previews (plus a posed one when rigged) and <preview folder>/facts.json.
"""
import json
import math
import os
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skeleton  # noqa: E402

source, name, height, out, shots, *extra = sys.argv[sys.argv.index("--") + 1:]
height, out, shots = float(height), Path(out).resolve(), Path(shots).resolve()
rig_file = next((e for e in extra if e.endswith(".json")), None)
face_file = next((e for e in extra if e.endswith(".png")), None)
out.mkdir(parents=True, exist_ok=True)
shots.mkdir(parents=True, exist_ok=True)
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
bpy.ops.import_scene.gltf(filepath=str(Path(source).resolve()))
body = next(o for o in bpy.data.objects if o.type == "MESH")
bpy.context.view_layer.objects.active = body
body.select_set(True)
bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for o in list(bpy.data.objects):
    if o is not body:
        bpy.data.objects.remove(o)
body.name = body.data.name = name


def points():
    return np.array([v.co for v in body.data.vertices])


def triangles():
    body.data.calc_loop_triangles()
    return len(body.data.loop_triangles)


p = points()
low, high = p.min(0), p.max(0)
scale = height / (high[2] - low[2])
shift = np.array([(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2]])
place = lambda q: (q - shift) * scale
body.data.vertices.foreach_set("co", place(p).ravel())
body.data.update()

# ---------------------------------------------------------------- textures
shader = next(n for n in body.data.materials[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def image_of(socket):
    node = shader.inputs[socket].links[0].from_node
    while node.type != "TEX_IMAGE":
        node = next(i for i in node.inputs if i.links).links[0].from_node
    return node.image


def pixels(image):
    return np.array(image.pixels[:], dtype=np.float32).reshape(-1, 4)


def store(image, data):
    image.pixels[:] = data.ravel()
    image.update()
    image.pack()


me = json.loads(Path(rig_file).read_text(encoding="utf8"))[name.removeprefix("god_")] if rig_file else {}
colour, packed, bumps = image_of("Base Color"), image_of("Metallic"), image_of("Normal")
c, m, bump = pixels(colour), pixels(packed), pixels(bumps)
r, g, b = c[:, 0], c[:, 1], c[:, 2]
# The generator calls dark cloth and skin metal, which renders them near black. Keep metal only where the colour is gold. ("no_gold": brown skin and lava look the same to this rule.)
metal_before = float(m[:, 2].mean())
gold = ("no_gold" not in me) & (r > .3) & (r >= g) & (g > .62 * r) & (b < .55 * g)
own = bool(os.environ.get("PANTHEON_OWN_COLOURS"))      # a god the hive makes keeps the colours that were asked for, and silver
silver = own & (c[:, :3].min(1) > .35) & (c[:, :3].max(1) - c[:, :3].min(1) < .1)
m[:, 2] = np.where(gold | silver, m[:, 2], 0)
store(packed, m)
# It also washes the boards' violet cloth out to slate blue: pull blue-violet texels back at the same brightness.
top, bottom = c[:, :3].max(1), c[:, :3].min(1)
# Bright texels are left alone: that is Hera's skin, not cloth.
cloth = (g <= bottom + .02) & (b > .82 * r) & (b > 1.12 * g) & (top < .5) & (not own)
c[cloth, :3] = np.stack([.68 * top, .4 * top, 1.08 * top], 1)[cloth].clip(0, 1) * .8 + c[cloth, :3] * .2

# Hera's violet-blue skin bakes to sky blue (green above red): bring it back.
sky = (b >= top - 1e-6) & (g > r) & (b - r > .12) & (top > .25) & (not own)
c[sky, :3] = (np.array([.62, .53, 1.0]) * top[:, None])[sky]

if "violet_skin" in me:                     # [least brightness, least blue for its red]: lilac skin bakes to grey and sky patches, and the two rules above then split it: one even lilac instead, where those two hold
    top, bottom = c[:, :3].max(1), c[:, :3].min(1)
    hide = ~gold & ((c[:, 2] > me["violet_skin"][1] * c[:, 0]) | (c[:, 1] > .95 * c[:, 0])) & (top > me["violet_skin"][0]) & ~((bottom > .72) & (top - bottom < .12))
    k = np.clip((top - .35) / .2, 0, 1)[:, None]
    lilac = (np.array([.68, .42, 1.0]) * (1 - k) + np.array([.74, .6, 1.0]) * k) * top[:, None]
    c[hide, :3] = (.85 * lilac + .15 * c[:, :3])[hide]


def head_box():
    """Square window on the head, seen from the front: (centre x, centre z, size). generate_gods.head_crop frames the picture the same way."""
    return 0.0, height * .885, height * .26


def texels(t, uv, size):
    """(rows, columns, places on the model) of the picture dots a triangle covers, one dot of margin included."""
    corners = np.array([body.data.vertices[i].co for i in t.vertices])
    w = np.array([uv[i].uv for i in t.loops]) * size - .5
    x0, y0 = np.floor(w.min(0)).astype(int) - 1
    x1, y1 = np.ceil(w.max(0)).astype(int) + 1
    gx, gy = np.meshgrid(np.arange(max(x0, 0), min(x1, size - 1) + 1), np.arange(max(y0, 0), min(y1, size - 1) + 1))
    area = (w[1, 0] - w[0, 0]) * (w[2, 1] - w[0, 1]) - (w[2, 0] - w[0, 0]) * (w[1, 1] - w[0, 1])
    if abs(area) < 1e-9 or not gx.size:
        return np.empty(0, int), np.empty(0, int), np.empty((0, 3))
    k1 = ((gx - w[0, 0]) * (w[2, 1] - w[0, 1]) - (w[2, 0] - w[0, 0]) * (gy - w[0, 1])) / area
    k2 = ((w[1, 0] - w[0, 0]) * (gy - w[0, 1]) - (gx - w[0, 0]) * (w[1, 1] - w[0, 1])) / area
    edge = 1.2 / math.sqrt(abs(area))
    inside = (k1 >= -edge) & (k2 >= -edge) & (k1 + k2 <= 1 + edge)
    return gy[inside], gx[inside], np.stack([1 - k1 - k2, k1, k2], -1)[inside] @ corners


def mend_cloth():
    """The generator sometimes bakes skin where the board shows a closed dress: inside this box, reddish dots become the dress colour.
    Behind, only below the waist: long hair hangs above it."""
    (low, high), side, dye = me["cloth"]["z"], me["cloth"]["x"], np.array(me["cloth"]["colour"])
    size = colour.size[0]
    tex, uv = c.reshape(size, size, 4), body.data.uv_layers.active.data
    body.data.calc_loop_triangles()
    for t in body.data.loop_triangles:
        rows, cols, spot = texels(t, uv, size)
        on = (t.normal.y < -.1 or spot[:, 2] < .5 * height) & (spot[:, 2] > low * height) & (spot[:, 2] < high * height) & (abs(spot[:, 0]) < side * height)
        rows, cols = rows[on], cols[on]
        old = tex[rows, cols, :3]
        skin = old[:, 0] > 1.4 * old[:, 2]
        tex[rows[skin], cols[skin], :3] = dye * (.7 + .6 * old[skin].max(1, keepdims=True))


def soft(mask, reach=3):
    """A yes/no picture with its edge run out over a few dots."""
    out = mask.astype(np.float32)
    for axis in (0, 1):
        out = sum(np.roll(out, k, axis) for k in range(-reach, reach + 1)) / (2 * reach + 1)
    return out


def facing(mesh):
    """How squarely each point looks at the camera, taken over all triangles that meet at its place: seams and flat facets do not show in it."""
    spots = points()
    _, place = np.unique(spots.round(5), axis=0, return_inverse=True)
    place, whole = place.ravel(), np.zeros((len(spots), 3))
    for t in mesh.loop_triangles:
        for i in t.vertices:
            whole[place[i]] += np.array(t.normal) * t.area
    return (-whole[:, 1] / np.maximum(np.linalg.norm(whole, axis=1), 1e-12))[place]


def paint_face():
    """Project the sharpened face picture onto the texels that face the camera and are not hidden."""
    picture = bpy.data.images.load(str(Path(face_file).resolve()))
    pw, ph = picture.size
    pic = pixels(picture).reshape(ph, pw, 4)
    backdrop = pic[-8, 8, :3].copy()
    size = colour.size[0]
    tex = c.reshape(size, size, 4)
    cx, cz, span = head_box()
    mesh = body.data
    mesh.calc_loop_triangles()
    uv = mesh.uv_layers.active.data
    tree = BVHTree.FromPolygons([v.co[:] for v in mesh.vertices], [t.vertices[:] for t in mesh.loop_triangles])
    painted = 0
    relief = bump.reshape(size, size, 4)
    if own:                                 # orange fur has the colour of gold, but the generator did not call it metal
        metal, front, first, flat = soft((gold & (m[:, 2] > .5)).reshape(size, size)), facing(mesh), tex.copy(), relief.copy()
    for t in mesh.loop_triangles:
        corners = np.array([mesh.vertices[i].co for i in t.vertices])
        middle = corners.mean(0)
        dx, dz = (middle[0] - cx) / span, (middle[2] - cz) / span
        if t.normal.y > -.2 or max(abs(dx), abs(dz)) > .5:
            continue
        hit = tree.ray_cast(Vector((middle[0], -5, middle[2])), Vector((0, 1, 0)))
        if hit[0] is None or abs(hit[0].y - middle[1]) > .004:
            continue
        rows, cols, spot = texels(t, uv, size)
        px = (((spot[:, 0] - cx) / span + .5) * pw).clip(0, pw - 1).astype(int)
        py = (((spot[:, 2] - cz) / span + .5) * ph).clip(0, ph - 1).astype(int)
        far = np.hypot((spot[:, 0] - cx) / span, (spot[:, 2] - cz) / span * .85)
        mix = np.clip((.44 - far) / .12, 0, 1) * np.clip((-t.normal.y - .25) / .3, 0, 1)
        mix = mix * (abs(pic[py, px, :3] - backdrop).max(-1) > .045)        # never paint the picture's background on the model
        if own:                             # from the untouched picture each time: a dot two triangles share is painted once
            share = np.linalg.lstsq(np.vstack([corners.T, np.ones(3)]), np.vstack([spot.T, np.ones(len(spot))]), rcond=None)[0]
            mix = np.clip((.44 - far) / .16, 0, 1) * np.clip((front[list(t.vertices)] @ share - .25) / .3, 0, 1) * (abs(pic[py, px, :3] - backdrop).max(-1) > .045) * (1 - metal[rows, cols])
            tex[rows, cols], relief[rows, cols] = first[rows, cols], flat[rows, cols]
        else:
            mix = mix * ~gold[rows * size + cols]
        tex[rows, cols, :3] = tex[rows, cols, :3] * (1 - mix[:, None]) + pic[py, px, :3] * mix[:, None]
        if own:                             # the smeared face is pressed into the bump map as well
            relief[rows, cols, :3] = relief[rows, cols, :3] * (1 - mix[:, None]) + np.array([.5, .5, 1]) * mix[:, None]
        painted += len(rows)
    bpy.data.images.remove(picture)
    return painted


if "cloth" in me:
    mend_cloth()
face_texels = paint_face() if face_file else 0
store(colour, c)
if own and face_file:                       # skin painted over grey smears is no longer metal
    m[silver & ~((c[:, :3].min(1) > .35) & (c[:, :3].max(1) - c[:, :3].min(1) < .1)), 2] = 0
    store(packed, m)
    store(bumps, bump)

# ---------------------------------------------------------------- skeleton
armature, bones = None, []
if rig_file:
    marks = me["joints"]
    mesh = body.data
    mesh.calc_loop_triangles()
    spots = points()
    solid = BVHTree.FromPolygons([tuple(v) for v in spots], [t.vertices[:] for t in mesh.loop_triangles])
    joints, radius = skeleton.place_joints(solid, marks, height)
    bones = [f"J_Bip_{n}" for n in skeleton.NAMES]
    armature = bpy.data.objects.new(f"{name}_rig", bpy.data.armatures.new(f"{name}_rig"))
    bpy.context.scene.collection.objects.link(armature)
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.mode_set(mode="EDIT")
    for part, parent in skeleton.PARENTS.items():
        # Every bone has the same rest direction, so one rotation clip plays on every god whatever their proportions.
        bone = armature.data.edit_bones.new(f"J_Bip_{part}")
        bone.head, bone.tail = joints[part], joints[part] + np.array([0, 0, .05])
        if parent:
            bone.parent = armature.data.edit_bones[f"J_Bip_{parent}"]
    bpy.ops.object.mode_set(mode="OBJECT")
    # Texture seams split the mesh into separate vertices at the same place: weigh each place once, or the seams crack open when it moves.
    _, first, place_of = np.unique(spots.round(5), axis=0, return_index=True, return_inverse=True)
    place_of = place_of.ravel()
    table = skeleton.weights(spots[first], place_of[np.array([e.vertices[:] for e in mesh.edges])], joints, radius, height, marks)[place_of]
    for label, column in zip(bones, table.T):
        group = body.vertex_groups.new(name=label)
        for i in np.where(column > .004)[0]:
            group.add([int(i)], float(column[i]), "REPLACE")
    body.parent = armature
    body.modifiers.new("skin", "ARMATURE").object = armature


def export(file):
    bpy.ops.object.select_all(action="DESELECT")
    for o in filter(None, (body, armature)):
        o.select_set(True)
    path = out / file
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_image_format="JPEG", export_image_quality=88,
                              export_yup=True, export_animations=False, export_influence_nb=4)
    return {"path": str(path), "triangles": triangles(), "bytes": path.stat().st_size}


q = points()
facts = {"name": name, "size_m": (q.max(0) - q.min(0)).round(3).tolist(), "bones": len(bones), "bone_names": bones,
         "texture": list(colour.size), "metal_before_after": [round(metal_before, 2), round(float(m[:, 2].mean()), 3)], "face_texels": face_texels,
         "files": [export(f"{name}.glb")]}

# ---------------------------------------------------------------- previews
scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE_NEXT"
scene.view_settings.view_transform = "Standard"
scene.world = bpy.data.worlds.new("w")
scene.world.use_nodes = True
background = scene.world.node_tree.nodes["Background"].inputs[0]
background.default_value = (.3, .3, .33, 1)
suns = []
for angle, power in ((-40, 3.0), (60, 1.5), (180, 2.0)):
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = power
    sun.rotation_euler = (math.radians(55), 0, math.radians(angle))
    scene.collection.objects.link(sun)
    suns.append(sun)
camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
scene.collection.objects.link(camera)
scene.camera = camera
camera.data.type = "ORTHO"


def shoot(file, angle=0, centre=(0, height / 2), span=None, size=(700, 1000)):
    a = math.radians(angle)
    camera.location = (centre[0] * math.cos(a) + 5 * math.sin(a), centre[0] * math.sin(a) - 5 * math.cos(a), centre[1])
    camera.rotation_euler = (math.pi / 2, 0, a)
    camera.data.ortho_scale = span or max(height, max(facts["size_m"][:2]) * size[1] / size[0]) * 1.12
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.filepath = str(shots / file)
    bpy.ops.render.render(write_still=True)


for label, angle in (("front", 0), ("quarter", 35), ("left", 90), ("back", 180)):
    shoot(f"{label}.png", angle)
if height > 1.3 and not name.startswith("item_"):
    cx, cz, span = head_box()
    shoot("face.png", 0, (cx, cz), span, (1024, 1024))
if armature:
    pose = armature.pose.bones

    def turn(part, axis, degrees):
        bone = next((x for x in pose if x.name.endswith(part)), None)
        if bone:
            rest = bone.bone.matrix_local.to_3x3()
            bone.matrix_basis = (rest.inverted() @ Matrix.Rotation(math.radians(degrees), 3, axis) @ rest).to_4x4()

    for part, axis, degrees in (("L_UpperArm", "Y", -75), ("L_LowerArm", "Y", -35), ("R_UpperArm", "Y", -35), ("R_LowerArm", "X", -80), ("L_UpperLeg", "X", -45),
                                ("L_LowerLeg", "X", 60), ("C_Head", "Z", 30), ("C_Spine", "Z", 10)):
        turn(part, axis, degrees)
    bpy.context.view_layer.update()
    shoot("posed.png", 20)
    for bone in pose:
        bone.matrix_basis = Matrix()

shrink = body.modifiers.new("light", "DECIMATE")
shrink.ratio = min(1, 4000 / triangles())
if armature:                                # a face cannot move once it is forty triangles: only the rest of him is thinned out
    spots, shares = points(), np.zeros(len(body.data.vertices))
    skull = body.vertex_groups["J_Bip_C_Head"].index
    for v in body.data.vertices:
        shares[v.index] = sum(g.weight for g in v.groups if g.group == skull)
    middle = spots[shares > .5].mean(0)
    face = (shares > .3) & (spots[:, 1] < middle[1]) & (abs(spots[:, 0]) < .05 * height)
    rest = body.vertex_groups.new(name="rest")
    rest.add([int(i) for i in np.where(~face)[0]], 1.0, "REPLACE")
    shrink.vertex_group = "rest"
    shrink.ratio = min(1, 5000 / triangles())
    body.modifiers.move(1, 0)
bpy.context.view_layer.objects.active = body
bpy.ops.object.modifier_apply(modifier="light")
for v in body.data.vertices:                # thinning out pushed a corner of Amun's sole 8 mm into the floor
    spot = body.matrix_world @ v.co
    if spot.z < 0:
        v.co = body.matrix_world.inverted() @ Vector((spot.x, spot.y, 0))
if armature:
    body.vertex_groups.remove(body.vertex_groups["rest"])
for image in bpy.data.images:
    if image.size[0] > 1024:
        image.scale(1024, 1024)
facts["files"].append(export(f"{name}_light.glb"))
(shots / "facts.json").write_text(json.dumps(facts, indent=1))
print("FACTS " + json.dumps({k: v for k, v in facts.items() if k != "bone_names"}))

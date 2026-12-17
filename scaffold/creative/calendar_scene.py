"""Run inside factory Blender only. Original geometry, standard bundled Bfont, no external assets."""
import math
from pathlib import Path
import sys
import bpy
from mathutils import Vector

mode, directory = sys.argv[sys.argv.index("--")+1:]
out = Path(directory)
target = out / "deadline.blend"
if not out.is_dir() or out.resolve() != out or out.parent != Path(__file__).resolve().parents[2]/"artifacts":
    raise ValueError("unapproved output")

if mode == "create":
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 5
    scene.cycles.max_bounces = 3
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 1600, 900
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.fps = 24
    scene.frame_end = 288
    scene.world = bpy.data.worlds.new("Studio sky")
    scene.world.color = (.24, .26, .33)
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene["source_job"] = "wo-4964c78a7db1130a"

    def material(name, color, metal=0):
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        node = mat.node_tree.nodes.get("Principled BSDF")
        node.inputs["Base Color"].default_value = (*color, 1)
        node.inputs["Metallic"].default_value = metal
        node.inputs["Roughness"].default_value = .38 if metal else .75
        return mat

    ink = material("Midnight", (.008,.021,.048))
    desk = material("Blue ceramic", (.016,.054,.093))
    turquoise = material("Mint", (.045,.8,.59))
    peach = material("Apricot", (1,.39,.16))
    paper = material("Ivory", (.97,.93,.8))
    brass = material("Brass", (.98,.57,.14), .72)
    gray = material("Fog", (.43,.59,.68))

    def tile(name, coords, dimensions, mat, bevel=.08):
        bpy.ops.mesh.primitive_cube_add(size=1, location=coords)
        obj = bpy.context.object
        obj.name = name
        obj.dimensions = dimensions
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        mod = obj.modifiers.new("Soft edges", "BEVEL")
        mod.width, mod.segments = bevel, 5
        obj.data.materials.append(mat)
        return obj

    def label(body, coords, size, mat, tracking=1):
        bpy.ops.object.text_add(location=coords)
        text = bpy.context.object.data
        text.body = body
        text.align_x = text.align_y = "CENTER"
        text.size = size
        text.space_character = tracking
        text.extrude = .008
        text.bevel_depth = .003
        text.materials.append(mat)

    tile("Desktop", (0,0,-.35), (40,35,.7), desk)
    label("NOTES    /    TEST  01", (0,3.92,.02), .3, turquoise, 1.3)
    label("Review deadline", (0,3.16,.02), .91, paper)
    # Close-ups show one complete calendar, without cropped labels from the wide shot.
    wide = set(scene.objects) - {bpy.data.objects["Desktop"]}
    calendars = []
    for x, day, color, caption in ((-3.38,"07",peach,"BEFORE"), (3.38,"08",turquoise,"AFTER")):
        before = set(scene.objects)
        tile("Calendar back", (x,-.12,.18), (4.98,4.47,.34), ink, .16)
        for level in range(3):
            tile("Folio", (x,-.17+level*.055,.385+level*.068), (4.7,4.22,.078), paper, .032)
        tile("Month tab", (x,1.41,.593), (4.72,1.18,.12), color, .051)
        for dx in (-1.68,1.68):
            bpy.ops.mesh.primitive_torus_add(major_radius=.34, minor_radius=.073, major_segments=48,
                minor_segments=12, location=(x+dx,1.96,.57), rotation=(0,math.pi/2,0))
            ring = bpy.context.object
            ring.data.materials.append(brass)
            bpy.ops.object.shade_smooth()
        label("AUG  2027", (x,1.39,.665), .48, ink, 1.2)
        label(day, (x,-.6,.58), 2.64, ink)
        label(caption,(x,-2.77,.025),.34,color,1.35)
        calendars.append(set(scene.objects) - before)
    before = set(scene.objects)
    tile("Arrow", (0,0,.17), (1.15,.13,.18), turquoise)
    for sign in (-1, 1):
        arm = tile("Arrow tip", (.37,sign*.18,.17), (.64,.14,.18), turquoise)
        arm.rotation_euler.z = -sign*.72
    label("1 checklist    /    2 sources", (0,-3.8,.02), .43, paper, 1.1)

    wide |= set(scene.objects) - before
    for frame, hidden in ((1,set()), (50,wide | calendars[1]), (106,wide | calendars[0]), (151,set())):
        for obj in wide | calendars[0] | calendars[1]:
            obj.hide_render = obj in hidden
            obj.keyframe_insert(data_path="hide_render", frame=frame)

    for loc, power, size, color in (((-4,6,12),2100,8,(1,.91,.79)), ((7,-4,9),1250,6,(.74,.89,1))):
        bpy.ops.object.light_add(type="AREA",location=loc)
        light = bpy.context.object
        light.rotation_euler = (-light.location).to_track_quat("-Z","Y").to_euler()
        light.data.energy, light.data.size, light.data.color = power, size, color

    bpy.ops.object.camera_add()
    camera = scene.camera = bpy.context.object
    camera.data.type = "ORTHO"
    for frame, x, scale in ((1,0,17.2),(50,-3.38,10.8),(106,3.38,10.8),(151,0,17.2),(288,0,17.2)):
        camera.location = (x,-5,24)
        camera.rotation_euler = (Vector((x,0,0))-camera.location).to_track_quat("-Z","Y").to_euler()
        camera.keyframe_insert(data_path="location", frame=frame)
        camera.data.ortho_scale = scale
        camera.data.keyframe_insert(data_path="ortho_scale",frame=frame)
    scene.frame_set(1)
    if target.exists():
        raise ValueError("refusing overwrite")
    bpy.ops.wm.save_as_mainfile(filepath=str(target), check_existing=True)
elif mode == "render":
    scene = bpy.context.scene
    if (Path(bpy.data.filepath) != target or scene.get("source_job") != "wo-4964c78a7db1130a"
            or scene.cycles.device != "CPU" or bpy.data.libraries or bpy.data.texts):
        raise ValueError("wrong scene")
    for frame in (1, 50, 106):
        scene.frame_set(frame)
        scene.render.filepath = str(out / f"shot-{frame}.png")
        bpy.ops.render.render(write_still=True)
else:
    raise ValueError(mode)

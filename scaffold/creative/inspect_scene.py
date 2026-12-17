"""Fixed Blender operation for the private WO-06 adapter exercise."""
from pathlib import Path
import sys
import bpy

mode, = sys.argv[sys.argv.index("--")+1:]
scene = bpy.context.scene
root = Path.cwd()
expected = root/("source.blend" if mode == "save" else "review.blend")
if (Path(bpy.data.filepath) != expected or scene.get("source_job") != "wo-4964c78a7db1130a"
        or scene.render.engine != "CYCLES" or scene.cycles.device != "CPU"
        or bpy.data.libraries or bpy.data.texts or bpy.data.sounds
        or not {"07","08","Review deadline","1 checklist    /    2 sources"} <=
            {obj.data.body for obj in scene.objects if obj.type == "FONT"}):
    raise ValueError("unexpected calendar fixture")
if mode == "save":
    if (root/"review.blend").exists():
        raise ValueError("review already exists")
    scene.frame_set(106)
    bpy.ops.wm.save_as_mainfile(filepath=str(root/"review.blend"), check_existing=True)
elif mode == "verify":
    if scene.frame_current != 106 or abs(scene.camera.location.x-3.38) > .0001:
        raise ValueError("wrong review camera")
    print("W28-REOPEN-OK")
else:
    raise ValueError("wrong operation")

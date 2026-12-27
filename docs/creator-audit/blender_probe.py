"""Run inside Blender with --background --factory-startup --disable-autoexec --python-exit-code 1."""
from pathlib import Path
import hashlib
import json
import tempfile
import time
import bpy

if bpy.data.filepath or not bpy.app.background:
    raise SystemExit("Run on the factory test scene in background mode only")
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.render.resolution_x, scene.render.resolution_y = 640, 360
scene.render.resolution_percentage = 100
scene.cycles.samples = 8
scene.cycles.use_denoising = False
scene.cycles.device = "GPU"
prefs = bpy.context.preferences.addons["cycles"].preferences
with tempfile.TemporaryDirectory(prefix="hx-creator-", dir=Path.cwd()) as td:
    for backend in ("CUDA","OPTIX"):
        start = time.monotonic()
        prefs.compute_device_type = backend
        prefs.refresh_devices()
        for d in prefs.devices:
            d.use = d.type == backend and "5070 Ti" in d.name
        enabled = [(d.type, d.name) for d in prefs.devices if d.use]
        if not enabled or any(t != backend for t,_ in enabled):
            raise RuntimeError("Required GPU backend unavailable")
        path = Path(td)/(backend+".png")
        scene.render.filepath = str(path)
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError("Render failed")
        data = path.read_bytes()
        if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 4096:
            raise RuntimeError("Missing PNG")
        print("HX_RENDER "+json.dumps(dict(blender=bpy.app.version_string, devices=enabled,
          size=[640,360], samples=scene.cycles.samples, seconds=round(time.monotonic()-start,3),
          bytes=len(data), sha256=hashlib.sha256(data).hexdigest())), flush=True)

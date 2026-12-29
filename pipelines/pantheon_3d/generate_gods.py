"""Batch: board crops -> clean four-view references -> game-ready textured mesh, for every god in gods.json.

  <HIVE python> generate_gods.py refs|item-refs|mesh|item-mesh|face|rig [--god poseidon] [--seed 7] [--force]

`refs` writes assets/pantheon_refs/<god>/{front,left,back,right}.png. Look at them before `mesh`: it copies their mistakes.
Views you painted yourself can be dropped there instead. `mesh` writes work/<god>/mesh.glb. Existing outputs are skipped.
The GPU goes through HIVE's own swap lane (one owner at a time; the everyday model is unloaded, then restored even on error).
"""
import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from PIL import Image, ImageChops, ImageOps, ImageStat  # noqa: E402
from scaffold.gateway import media_lane as lane, vram_swap  # noqa: E402
from scaffold.sandbox import runner  # noqa: E402, F401  (ties the engine to us: a Python without it must fail here, before the card is touched)

import setup_env  # noqa: E402

ENGINE, HOME = "pantheon3d", setup_env.HOME
REFS, WORK = HERE.parents[1] / "assets/pantheon_refs", HERE / "work"
COORDINATION = Path("D:/myr5-work/modly-coordination.ndjson")
GODS = json.loads((HERE / "gods.json").read_text(encoding="utf8"))
VIEWS = ("front", "left", "back", "right")
BASE = f"http://127.0.0.1:{lane.COMFY_PORT}"
CLEAN = ("Smooth finely sculpted 3D game character render, natural painted skin, cloth and metal materials, no grid lines, no text pattern, "
         "even soft studio light, no cast shadows, plain flat light grey background.")
POSE = ("Full body from the top of the head to the soles of the feet, standing upright on both feet in a symmetrical A-pose, arms straight and held "
        "away from the body at 40 degrees, both hands empty and open with fingers visible, legs slightly apart, neutral calm face, mouth closed.")
TURN = {
    "left": "Rotate the same character 90 degrees: exact side profile, facing the left edge of the image, showing the left side of the body.",
    "back": "Rotate the same character 180 degrees: seen exactly from behind, showing the back of the head, the back and the heels. The face is not visible.",
    "right": "Rotate the same character 90 degrees: exact side profile, facing the right edge of the image, showing the right side of the body.",
}


def say(action, detail):
    row = {"ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "writer": "Claude pantheon-3d", "action": action, "detail": detail}
    with open(COORDINATION, "a", encoding="utf8") as f:
        f.write(json.dumps(row) + "\n")


def http(path, body=None, timeout=60):
    data = None if body is None else json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, data, {"Content-Type": "application/json"}), timeout=timeout) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{path}: {e.read().decode(errors='replace')[:3000]}") from e


def drop_reloaded_model():
    """A stray API call makes LM Studio reload the everyday model by itself, with an expiry the lane refuses. Unload only that idle copy."""
    rows = json.loads(vram_swap._run_lms("ps", "--json"))
    if len(rows) == 1 and rows[0]["identifier"] == vram_swap.INCIDENT_MODEL and rows[0]["status"] == "idle" and not rows[0]["queued"] and rows[0].get("ttlMs"):
        vram_swap._run_lms("unload", vram_swap.INCIDENT_MODEL)
        return True
    return False


class NotClean(Exception):
    """The card or the everyday model could not be put back; somebody has to."""


def verify_models(engine=None):
    """Every pinned model file, by SHA-256: in full the first time, then only when the file is no longer the one that was checked."""
    for m in setup_env.PINS["models"]:
        path = str(setup_env.target(m))
        lane.big_model._verify_pack({"path": path, "size_bytes": m["size"], "sha256": m["sha256"]},
                                    lane._data_dir() / "media-hashes" / f"{hashlib.sha256(path.encode()).hexdigest()[:24]}.json")


def take_card():
    """Start our engine, or raise with the card and the everyday model as they were. It ends with this process, however that ends."""
    with lane._lock(ENGINE):                    # held from the first look to the last repair: nobody can take the card in between
        vram_swap._check_lanes()
        vram_swap._check_priority()
        if lane.big_model.port_open(lane.COMFY_PORT):
            raise lane.big_model.Refused(f"port {lane.COMFY_PORT} is already in use")
        dropped = drop_reloaded_model()
        try:
            lane._start(ENGINE, tied=True)
        except BaseException as e:
            if lane._state_path(ENGINE).exists():       # none was there a moment ago, so it is ours and its own clean-up failed
                raise NotClean(str(e)) from e
            if dropped:
                try:
                    lane.big_model.restore_everyday()
                except Exception as again:
                    raise NotClean(str(again)) from e
            raise


def leave_card():
    """Only after take_card succeeded: _stop ends whichever engine the state file names."""
    with lane._lock(ENGINE):
        try:
            drop_reloaded_model()
        except Exception as e:                  # tidying up only; stopping our engine matters more
            print(f"  could not check for a reloaded model: {e}", file=sys.stderr, flush=True)
        lane._stop(ENGINE)


class CtrlC:
    """Ctrl-C ends the work, never the taking or giving back of the card: pressed then, it counts as soon as that is done."""
    working = pressed = False

    def __call__(self, *_):
        self.pressed = True
        if self.working:
            self.working = False
            raise KeyboardInterrupt

    def work(self, job, *args):
        self.working = True
        try:
            if self.pressed:
                raise KeyboardInterrupt
            job(*args)
        finally:
            self.working = False


def fix_mirrored_back(front, back):
    """The editor often paints a back onto the front's outline. A true back view is the front's mirror image, so flip it when it is not."""
    a, b = (Image.open(p).convert("RGB").resize((64, 82)) for p in (front, back))
    off = lambda x: sum(ImageStat.Stat(ImageChops.difference(b, x)).mean)
    if off(a) < off(ImageOps.mirror(a)):
        ImageOps.mirror(Image.open(back)).save(back)
        print("  back view was mirrored: flipped")


class Graph(dict):
    def add(self, kind, **inputs):
        key = str(len(self) + 1)
        self[key] = {"class_type": kind, "inputs": inputs}
        return lambda slot=0: [key, slot]


SERVED = []                                  # the models the engine says it used for the last graph


def run(graph, limit=3600):
    """Queue one graph and return the files it saved. Models are dropped from VRAM and RAM afterwards."""
    job = http("/prompt", {"prompt": graph})["prompt_id"]
    start = time.monotonic()
    while time.monotonic() - start < limit:
        try:
            done = http(f"/history/{job}").get(job)
        except TimeoutError:                    # the PC is busy, not the picture lost: ask again
            done = None
        if done:
            http("/free", {"unload_models": True, "free_memory": True})
            if done["status"]["status_str"] != "success":
                raise RuntimeError(json.dumps(done["status"])[-3000:])
            SERVED[:] = [n["inputs"]["unet_name"] for n in (done.get("prompt") or [0, 0, {}])[2].values() if n.get("class_type") == "UNETLoader"]
            files = [f for out in done["outputs"].values() for kind in out.values() if isinstance(kind, list)
                     for f in kind if isinstance(f, dict) and f.get("type") == "output"]
            print(f"  {time.monotonic() - start:.0f} s")
            return [lane.OUT_ROOT / "comfy" / f.get("subfolder", "") / f["filename"] for f in files]
        lane._check_commit(lane.OUT_ROOT / f"{ENGINE}-server.log")
        time.sleep(2)
    raise RuntimeError(f"job still running after {limit} s")


def upload(path, name):
    folder = HOME / "input"
    folder.mkdir(exist_ok=True)
    shutil.copy(path, folder / name)
    return name


def edit(prompt, images, seed, width, height):
    """FLUX.2 Klein 4B (distilled, 4 steps) editing from one or more reference images."""
    g = Graph()
    model = g.add("UNETLoader", unet_name="flux-2-klein-4b-fp8.safetensors", weight_dtype="default")
    clip = g.add("CLIPLoader", clip_name="qwen_3_4b_fp4_flux2.safetensors", type="flux2", device="default")
    vae = g.add("VAELoader", vae_name="flux2-vae.safetensors")
    good = g.add("CLIPTextEncode", text=prompt, clip=clip())
    bad = g.add("ConditioningZeroOut", conditioning=good())
    for name in images:
        pixels = g.add("ImageScaleToTotalPixels", image=g.add("LoadImage", image=name)(), upscale_method="lanczos", megapixels=1.0, resolution_steps=16)
        latent = g.add("VAEEncode", pixels=pixels(), vae=vae())
        good = g.add("ReferenceLatent", conditioning=good(), latent=latent())
        bad = g.add("ReferenceLatent", conditioning=bad(), latent=latent())
    guide = g.add("CFGGuider", model=model(), positive=good(), negative=bad(), cfg=1.0)
    out = g.add("SamplerCustomAdvanced", noise=g.add("RandomNoise", noise_seed=seed)(), guider=guide(),
                sampler=g.add("KSamplerSelect", sampler_name="euler")(),
                sigmas=g.add("Flux2Scheduler", steps=4, width=width, height=height)(),
                latent_image=g.add("EmptyFlux2LatentImage", width=width, height=height, batch_size=1)())
    g.add("SaveImage", images=g.add("VAEDecode", samples=out(), vae=vae())(), filename_prefix="pantheon/ref")
    return run(g)[0]


def refs(god, spec, seed, force):
    folder = REFS / god
    names = []
    for label, (x, y, w, h) in spec["crops"].items():
        crop = Image.open(folder / "board_emotions.jpg").convert("RGB").crop((x, y, x + w, y + h))
        crop.resize((w * 4, h * 4), Image.LANCZOS).save(folder / f"crop_{label}.png")
        names.append(upload(folder / f"crop_{label}.png", f"{god}_crop_{label}.png"))
    front = folder / "front.png"
    if force or not front.exists():
        print(god, "front", flush=True)
        shutil.move(edit(f"Redraw this character as a clean front view for 3D modelling. {spec['look']}. Facing the camera exactly. {spec.get('pose', POSE)} "
                         f"Remove every hand-held object. {spec.get('keep', 'Keep the same face, hair, outfit and colours as the reference images')}. {CLEAN}",
                         names, seed, 896, 1152), front)
    for view, turn in TURN.items():
        if view not in spec.get("views", VIEWS):
            continue
        path = folder / f"{view}.png"
        if force or not path.exists():
            print(god, view, flush=True)
            shutil.move(edit(f"{turn} Same character, same A-pose, same height in the frame, same outfit, same colours. {spec['look']}. "
                             f"Full body, both hands empty. {CLEAN}", [upload(front, f"{god}_front.png")], seed, 896, 1152), path)
            if view == "back":
                fix_mirrored_back(front, path)


def item_refs(god, spec, seed, force):
    for name, item in spec["items"].items():
        path = REFS / god / "items" / f"{name}.png"
        if path.exists() and not force:
            continue
        path.parent.mkdir(exist_ok=True)
        images = []
        if "crop" in item:          # items the boards never show clearly are described in words only
            x, y, w, h = item["crop"]
            grow = 1024 / max(w, h)
            Image.open(REFS / god / f"board_{item['board']}.jpg").convert("RGB").crop((x, y, x + w, y + h)).resize(
                (round(w * grow), round(h * grow)), Image.LANCZOS).save(path)
            images = [upload(path, f"{god}_{name}_crop.png")]
        print(god, name, flush=True)
        shutil.move(edit(f"One single {item['look']}. Only this object: no hands, no person, no stand, no pedestal. The whole object is visible from end to end, "
                         f"upright, centred, seen straight from the front. {CLEAN}", images, seed, 1024, 1024), path)


def mesh_graph(images, seed, faces, texture, prefix, target=1536, grid=768, pads={}):
    """Comfy-Org's published Pixal3D multi-view workflow, decimated to game size before the unwrap and bake."""
    g = Graph()
    cut = g.add("LoadBackgroundRemovalModel", bg_removal_name="birefnet.safetensors")
    views = {}
    for view, name in images.items():
        pixels = g.add("LoadImage", image=name)
        mask = g.add("RemoveBackground", bg_removal_model=cut(), image=pixels())
        views[view] = g.add("ImageCropToMask", images=pixels(), masks=mask(), width=1024, height=1024, pad_factor=pads.get(view, 1.1), grow_mask=0, background="#000000")()
    model = g.add("UNETLoader", unet_name="pixal3d_multiview_int8_convrot.safetensors", weight_dtype="default")
    shape_vae = g.add("VAELoader", vae_name="trellis_2_shape_vae_bf16.safetensors")
    texture_vae = g.add("VAELoader", vae_name="trellis_2_texture_vae_bf16.safetensors")
    cond = g.add("Pixal3DMultiViewConditioning", clip_vision_model=g.add("CLIPVisionLoader", clip_name="dino_v3_L_naf_fp32.safetensors")(), fov=20.0, **views)
    if float(os.environ.get("HIVE_COMFY_HEADROOM_GB", 0)):          # little memory: see comfy_nodes/
        cond = g.add("PantheonFeaturesOnDisk", positive=cond(0), negative=cond(1))

    def sample(model, stage, seed, steps, cfg, scheduler="normal"):
        return g.add("KSampler", model=model(), positive=stage[0], negative=stage[1], latent_image=stage[2], seed=seed, steps=steps, cfg=cfg,
                     sampler_name="euler", scheduler=scheduler, denoise=1.0)

    first = g.add("ModelSamplingSD3", shift=5.0, model=g.add("RescaleCFG", multiplier=0.7, model=g.add(
        "CFGOverride", model=model(), cfg=1.0, start_percent=0.667, end_percent=1.0)())())
    second = g.add("RescaleCFG", multiplier=0.5, model=g.add("CFGOverride", model=model(), cfg=1.0, start_percent=0.769, end_percent=1.0)())
    rough = sample(first, (cond(0), cond(1), g.add("EmptyTrellis2LatentStructure", batch_size=1)()), seed, 12, 7.5)
    voxel = g.add("VaeDecodeStructureTrellis2", samples=rough(), vae=shape_vae(), resolution="32")
    s1 = g.add("Trellis2ShapeStage", positive=cond(0), negative=cond(1), voxel=voxel())
    low = sample(second, (s1(0), s1(1), s1(2)), seed + 1, 20, 7.5)
    s2 = g.add("Trellis2UpsampleStage", positive=s1(0), negative=s1(1), shape_latent=low(), vae=shape_vae(), target_resolution=target)
    high = sample(second, (s2(0), s2(1), s2(2)), seed + 1, 12, 7.5, "simple")
    shape = g.add("VaeDecodeShapeTrellis", samples=high(), vae=shape_vae())
    s3 = g.add("Trellis2TextureStage", positive=s2(0), negative=s2(1), shape_latent=high())
    colour = g.add("VaeDecodeTextureTrellis", samples=sample(model, (s3(0), s3(1), s3(2)), seed + 2, 12, 1.0)(), vae=texture_vae(), shape_subdivides=shape(1))
    solid = g.add("RemeshMesh", **{"mesh": shape(), "resolution": grid, "sign_mode": "solid", "sign_mode.fill": 20.0, "sign_mode.qef": False, "band": 1.0,
                                   "project_back": 0.0, "fix_poles": False, "smooth_iters": 2, "drop_small_components": 0.01, "precluster_max_verts": 20000000})
    small = g.add("MeshSmoothNormals", mesh=g.add("DecimateMesh", mesh=solid(), target_face_count=faces, placement_mode="midpoint")(), crease_angle=180.0)
    uv = g.add("UnwrapMesh", mesh=small(), segmenter="pec", resolution=texture, padding=2, weld_distance=0.0002)
    pbr = g.add("BakeTextureFromVoxel", mesh=uv(), voxel_colors=colour(), texture_size=texture, reference_mesh=shape())
    normal = g.add("BakeNormalMapFromMesh", low_poly=uv(), high_poly=solid(), resolution=texture, cage_distance=0.05, ignore_backfaces=True)
    shade = g.add("BakeAmbientOcclusion", low_poly=uv(), high_poly=solid(), resolution=1024, samples=64, max_distance=0.71, strength=1.0, bias=0.01)
    done = g.add("ApplyTextureToMesh", mesh=uv(), base_color=pbr(0), metallic=pbr(1), roughness=pbr(2), occlusion=shade(), normal_map=normal())
    g.add("SaveGLB", mesh=done(), filename_prefix=prefix)
    return g


def mask(name):
    """The file with what the mesher's own cutter sees in an uploaded picture: white is the creature."""
    g = Graph()
    cut = g.add("RemoveBackground", bg_removal_model=g.add("LoadBackgroundRemovalModel", bg_removal_name="birefnet.safetensors")(), image=g.add("LoadImage", image=name)())
    g.add("SaveImage", images=g.add("MaskToImage", mask=cut())(), filename_prefix="pantheon/outline")
    return run(g)[0]


def outlines(images):
    """{view: (width, height)} of that in each picture."""
    boxes = {}
    for view, name in images.items():
        x0, y0, x1, y1 = Image.open(mask(name)).convert("L").point(lambda v: 255 * (v > 204)).getbbox()
        boxes[view] = x1 - x0, y1 - y0
    return boxes


def one_scale(boxes):
    """{view: pad_factor}. The mesher wants the same scale in every view, but its cutter fills the frame with each one: a long animal's side came out smaller
    than its front. It is equally tall in all of them, so the shorter outlines get more room round them."""
    widest = max(max(w, h) / h for w, h in boxes.values())
    pads = {view: round(1.1 * widest * h / max(w, h), 3) for view, (w, h) in boxes.items()}
    if max(pads.values()) > 2:                  # as far as the cutter goes
        raise SystemExit(f"it is {widest:.1f} times as long as it is high: the views cannot be brought to one scale")
    return pads


def mesh(god, spec, seed, force):
    out = WORK / god / "mesh.glb"
    if out.exists() and not force:
        return
    images = {v: upload(REFS / god / f"{v}.png", f"{god}_{v}.png") for v in spec.get("views", VIEWS) if (REFS / god / f"{v}.png").exists()}
    if "front" not in images:
        raise SystemExit(f"{god}: no front.png; run `refs` first")
    print(god, "mesh from", ", ".join(images), flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    pads = one_scale(outlines(images)) if spec.get("one_scale") else {}
    if pads:
        print(f"  room round each view: {pads}", flush=True)
    shutil.move(run(mesh_graph(images, seed, spec.get("faces", 25000), 2048, f"pantheon/{god}", pads=pads))[0], out)


def item_mesh(god, spec, seed, force):
    for name in spec["items"]:
        out = WORK / god / "items" / f"{name}.glb"
        if out.exists() and not force:
            continue
        print(god, name, flush=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        image = upload(REFS / god / "items" / f"{name}.png", f"{god}_{name}.png")
        shutil.move(run(mesh_graph({"front": image}, seed, 6000, 1024, f"pantheon/{god}_{name}", 1024, 512))[0], out)


def head_crop(front, out):
    """The head from the full-body front view, framed like optimize_glb.py frames the mesh's head."""
    image = Image.open(front).convert("RGB")
    ground = Image.new("RGB", image.size, image.getpixel((5, 5)))
    mask = ImageChops.difference(image, ground).convert("L").point(lambda v: 255 * (v > 40))
    left, top, right, bottom = mask.getbbox()
    size = round((bottom - top) * .26)
    x = (left + right) // 2 - size // 2         # the body's centre, not the head's: that is where the mesh is centred too
    y = top + round((bottom - top) * .115) - size // 2
    head = Image.new("RGB", (size, size), image.getpixel((5, 5)))         # a tall crown puts the window past the top edge: backdrop there, not black
    head.paste(image, (-x, -y))
    head.resize((1024, 1024), Image.LANCZOS).save(out)


def line_up(picture, raw):
    """Shift and scale the head picture by a few pixels until its edges match the mesh's own bake."""
    import numpy as np

    def edges(image, size=256):
        v = np.asarray(image.convert("L").resize((size, size), Image.LANCZOS), dtype=np.float32)
        gy, gx = np.gradient(v)
        e = np.hypot(gx, gy)
        return np.minimum(e, np.percentile(e, 97))

    image, target = Image.open(picture).convert("RGB"), edges(Image.open(raw))[70:215, 75:181]       # eyes to chin
    target = (target - target.mean()) / target.std()
    best = (-1, 1.0, 0, 0)
    for scale in np.arange(.92, 1.081, .02):
        size = round(256 * scale)
        e = np.pad(edges(image, size), 40, mode="edge")
        o = 40 + (size - 256) // 2
        for dy in range(-16, 17):
            for dx in range(-16, 17):
                w = e[o + 70 + dy:o + 215 + dy, o + 75 + dx:o + 181 + dx]
                score = float(((w - w.mean()) / (w.std() + 1e-6) * target).mean())
                best = max(best, (score, scale, dx, dy))
    score, scale, dx, dy = best
    print(f"  lined up: scale {scale:.2f}, {dx * 4:+d} {dy * 4:+d} px, match {score:.2f}")
    side = 1024 / scale
    x, y = 512 - side / 2 + dx * 4 / scale, 512 - side / 2 + dy * 4 / scale
    image.transform((1024, 1024), Image.AFFINE, (1 / scale, 0, x, 0, 1 / scale, y), Image.BICUBIC, fillcolor=image.getpixel((8, 8))).save(picture)


def face(god, spec, seed, force):
    """The front view's own head, which lines up with the mesh built from it. optimize_glb.py projects it onto the smeared bake."""
    out = WORK / god / "face.png"
    if "face_by_hand" in spec:                  # stone, beaks and muzzles bake cleanly, and the match below cannot follow them
        return
    if out.exists() and not force:
        return
    head_crop(REFS / god / "front.png", out)
    if not spec.get("face_as_framed"):          # judged by eye: these already line up, and the automatic match is weak on them
        line_up(out, WORK / god / "raw_face.png")
    if "face" in spec:          # something painted on the skin that would have become geometry in the full-body view
        print(god, "face paint", flush=True)
        shutil.move(edit(f"Keep this portrait exactly the same: same framing, position, face, hair and light. Only add this: {spec['face']}",
                         [upload(out, f"{god}_head.png")], seed, 1024, 1024), out)


STAGES = {"refs": refs, "face": face, "item-refs": item_refs, "mesh": mesh, "item-mesh": item_mesh}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("stage", choices=STAGES)
    p.add_argument("--god", choices=GODS, action="append")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--force", action="store_true")
    a = p.parse_args()
    if setup_env.missing():
        raise SystemExit("models are missing: run setup_env.py")
    lane.COMFY = HOME
    lane.ENGINES[ENGINE] = ("comfy", True, True)
    verify_models()                         # before anything is unloaded: a changed file must not cost the everyday model
    lane._verify = verify_models
    gods = a.god or list(GODS)
    failed, held, end, ctrl_c = [], False, "nothing was started", CtrlC()
    before = signal.signal(signal.SIGINT, ctrl_c)
    say("job-start", f"pantheon {a.stage} for {', '.join(gods)}; everyday model offline until job-done")
    try:
        take_card()
        held, end = True, "everyday model restored"
        for god in gods:
            for last in (False, False, False, True):         # what is finished stays, so every restart gets further
                try:
                    ctrl_c.work(STAGES[a.stage], god, GODS[god], a.seed, a.force)
                    break
                except RuntimeError as e:       # one bad god must not stop the batch
                    if last or "memory commit" not in str(e):
                        failed.append(god)
                        print(f"{god} FAILED: {e}", file=sys.stderr, flush=True)
                        break
                print("  the engine had filled the memory: restarting it", flush=True)      # it keeps some after every mesh
                leave_card()                    # no god to blame when these two fail: that ends the batch
                held = False
                if ctrl_c.pressed:
                    raise KeyboardInterrupt
                take_card()
                held = True
    except NotClean as e:
        end = f"NOT CLEAN, run `python -m scaffold.gateway.media_lane stop` in {HERE.parents[1].as_posix()}: {e}"
        raise
    finally:
        try:
            if held:
                leave_card()
        except BaseException as e:
            end = f"NOT CLEAN, run `python -m scaffold.gateway.media_lane stop` in {HERE.parents[1].as_posix()}: {e}"
            raise
        finally:
            say("job-done", f"pantheon {a.stage} finished; {end}")
            signal.signal(signal.SIGINT, before)
    sys.exit(bool(failed or ctrl_c.pressed))


if __name__ == "__main__":
    main()

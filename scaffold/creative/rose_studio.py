"""A headless botanical study. One parametric scene serves mesh, still, film and game.

EXTEND the petal model in exec_graph and the F16 Trimesh pipeline. The geometry
is made directly from closed sheets, including new folded rims and veins. No
DCC application, window, display server, GL context, generated code or GPU.
"""
from __future__ import annotations

import math
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageColor, ImageDraw

from scaffold.coordinator.genie_actions import ActionError

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def _faces(r, c, closed):
    grid = np.arange(r * c).reshape(r, c)
    a, b, d, e = (x.ravel() for x in (grid[:-1, :-1], grid[:-1, 1:], grid[1:, :-1], grid[1:, 1:]))
    f = np.concatenate((np.stack((a, b, d), 1), np.stack((d, b, e), 1)))
    if not closed:
        return f
    rim = np.concatenate((grid[0, :-1], grid[:-1, -1], grid[-1, :0:-1], grid[:0:-1, 0]))
    nxt = np.roll(rim, -1)
    n = r * c
    return np.concatenate((f, f[:, ::-1] + n, np.stack((nxt, rim, rim + n), 1),
                           np.stack((nxt, rim + n, nxt + n), 1)))


def _sheet(surface, thickness, closed):
    r, c, _ = surface.shape
    a, b = np.gradient(surface, axis=(0, 1))
    normal = np.cross(b, a)
    normal /= np.maximum(1e-10, np.linalg.norm(normal, axis=2, keepdims=True))
    if closed:
        surface = np.concatenate((surface + normal * thickness, surface - normal * thickness))
    return surface.reshape(-1, 3), _faces(r, c, closed)


def scene(p, *, opening=1., closed=True, fine=True):
    """Return groups of triangles, in right-handed coordinates with Z up."""
    n = p["petal_count"]
    color = np.array(ImageColor.getrgb(p["petal_color"]), dtype=float)
    u, v = np.mgrid[0:1:19j, -1:1:25j] if fine else np.mgrid[0:1:10j, -1:1:13j]
    for i in range(n):
        t = i / (n - 1)
        angle = 2.39996323 * i
        openness = .21 + .79 * np.clip(1.6 * opening - .55 * (1 - t), 0, 1)
        w = (.22 + .78 * np.sin(math.pi * (.016 + .743 * u))) * (2.05 - 1.12 * t)
        a = angle + v * w + .125 * (u - .5) + .016 * np.sin(i + v * 8) * u ** 4
        curl = u ** 5 * (.3 + .7 * (1 - v ** 2))
        radius = (.045 + .27 * t) * (.22 + .78 * np.sin(np.minimum(u * 3., math.pi / 2)))
        radius += (.028 + .465 * t * openness) * u ** 2 + (.04 + .2 * t) * curl * openness
        radius += .018 * v * u + .015 * np.sin(6 * v + i) * u ** 3
        z = (.69 + .102 * math.sin(t * math.pi) - .09 * t) * u * (1 - .185 * v ** 4)
        z -= openness * (.16 + .16 * t) * t * u ** 4
        z += (.024 * np.sin(v * 6 + i) - .021 * np.cos(10 * v)) * u ** 5
        coords = np.stack((radius * np.cos(a), radius * np.sin(a), z), 2)
        yield f"Petal-{i+1:02}", *_sheet(coords, .003, closed), np.clip(color * (.79 + .21 * t), 0, 255)
    # Continuous tapered stem, with a single pair of end caps.
    def bend(t):
        return -.22 * np.sin(3.9 * t) + .075 * np.sin(2.4 * t)
    rings, sides = (33, 16) if fine else (23, 10)
    t = np.linspace(0, 1, rings)[:, None]
    a = np.arange(sides)[None, :] * math.tau / sides
    rad = .021 + .026 * np.exp(-t * 15) + .006 * t
    verts = np.stack((rad * np.cos(a) + bend(t), rad * np.sin(a), -.008 - 2.35 * t + 0 * a), 2)
    verts = np.concatenate((verts.reshape(-1, 3), [[0, 0, -.008], [bend(1), 0, -2.358]]))
    face = []
    for j in range(sides):
        k = (j + 1) % sides
        last = (rings - 1) * sides
        face += [(sides * rings, j, k), (sides * rings + 1, k + last, j + last)]
        for i in range(0, last, sides):
            face += [(j + i, j + i + sides, k + i), (k + i, j + i + sides, k + i + sides)]
    yield "Stem", verts, np.asarray(face), np.array([54., 111., 78.])
    for i, (attach, ang, size) in enumerate(((.28, -.34, .99), (.49, 3.4, .83), (.71, .62, .75))):
        length = u * size
        width = (.006 + .24 * np.sin(u * math.pi) ** .88) * v * size
        x = bend(attach) + length * math.cos(ang) - width * math.sin(ang)
        y = length * math.sin(ang) + width * math.cos(ang)
        z = -attach * 2.35 + .46 * length - .24 * length ** 3 + .54 * width
        z += .08 * np.sin(math.pi * u) * (np.abs(v) + .055 * np.sin(28 * u - 8 * np.abs(v)))
        yield f"Leaf-{i+1}", *_sheet(np.stack((x, y, z), 2), .0024, closed), np.array([62., 148., 100.])
    for i in range(5):
        a = 1.25663706 * i + .5 * v * (1.1 - u)
        r = .023 + .39 * u
        coords = np.stack((r * np.cos(a), r * np.sin(a), -.04 + .17 * u ** 2 + .025 * v ** 2), 2)
        yield f"Sepal-{i+1}", *_sheet(coords, .003, closed), np.array([60., 119., 66.])


def mesh(p, dest, stop):
    import trimesh as tm
    from trimesh.visual.material import PBRMaterial
    flower = tm.Scene()
    count = 0
    for name, verts, faces, color in scene(p):
        if stop():
            raise ActionError("Stopped before mesh export.")
        v = verts[:, [0, 2, 1]].copy()
        v[:, 2] *= -1
        obj = tm.Trimesh(v, faces, process=False)
        if obj.volume < 0:
            obj.invert()
        if not obj.is_watertight or not obj.is_winding_consistent or (obj.area_faces < 1e-12).any():
            raise ActionError("A surface did not close. No model was exported.")
        material = PBRMaterial(name=name, baseColorFactor=[*color.round().astype(int).tolist(), 255],
                               roughnessFactor=.76, metallicFactor=0., doubleSided=False)
        obj.visual = tm.visual.TextureVisuals(material=material)
        flower.add_geometry(obj, node_name=name, geom_name=name)
        count += 1
    dest.write_bytes(tm.exchange.gltf.export_glb(flower, include_normals=True))
    reopened = tm.load(dest, force="scene", process=False)
    if len(reopened.geometry) != count or any(not g.is_watertight for g in reopened.geometry.values()):
        raise ActionError("The exported mesh failed its second read.")
    return dest


def backdrop(size, stop=lambda: False):
    if stop():
        raise ActionError("Rendering stopped.")
    y, x = np.ogrid[-1:1:size*1j, -1:1:size*1j]
    halo = np.exp(-1.8 * ((x + .24) ** 2 + (y + .31) ** 2))
    rng = np.random.default_rng(9746)
    paper = rng.normal(0, 1.6, (size, size))
    if stop():
        raise ActionError("Rendering stopped.")
    base = np.array([7, 12, 27]) + halo[..., None] * [32, 45, 54] + paper[..., None]
    image = Image.fromarray(base.clip(0, 255).astype("uint8"))
    draw = ImageDraw.Draw(image, "RGBA")
    for tx, ty, r, alpha in rng.random((size // 3, 4)):
        px, py = tx * size, ty * size
        radius = size * (.0005 + .0014 * r ** 3)
        draw.ellipse((px-radius, py-radius, px+radius, py+radius), fill=(255, 229, 166, int(95 * alpha)))
    for scale in (.313, .319):
        r, cx, cy = scale * size, size * .5, size * .41
        draw.ellipse((cx-r, cy-r, cx+r, cy+r), outline=(255, 215, 159, 52), width=max(1, size // 1000))
    return image


def draw_frame(p, bg, opening=1., angle=-1.24, fine=True, stop=lambda: False):
    """Project and shade the actual parametric scene, in depth order."""
    image = bg.copy()
    size = image.width
    el = .58 + .17 * opening
    eye = np.array([math.cos(angle)*math.cos(el), math.sin(angle)*math.cos(el), math.sin(el)])
    right = np.array([-math.sin(angle), math.cos(angle), 0.])
    up = np.cross(eye, right)
    cam = np.stack((right, -up, eye)).T
    light = np.array([-.51, -.68, .53])
    triangles, pigment = [], []
    for name, verts, faces, base in scene(p, opening=opening, closed=False, fine=fine):
        if fine and stop():
            raise ActionError("Rendering stopped.")
        tri = (verts @ cam)[faces]
        triangles.append(tri)
        pigment.append(np.broadcast_to(base, (len(tri), 3)))
    tri = np.concatenate(triangles)
    centers = tri.mean(axis=1)
    norm = np.cross(tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0])
    norm /= np.maximum(1e-12, np.linalg.norm(norm, axis=1, keepdims=True))
    norm *= np.where(norm[:, 2:] < 0, -1., 1.)
    incidence = np.clip(norm @ light, 0., 1.)[:, None]
    rim = np.power(1-np.abs(norm[:, 2:]), 2.)
    depth = np.clip((centers[:, 2:] + .16) * 1.6, 0., 1.)
    value = np.concatenate(pigment) * (.34 + .71 * incidence + .12 * depth)
    value += ([29, 19, 13] * incidence ** 4 + [133, 95, 71] * rim * (.2 + .8 * depth)
              + [10, 14, 25] * (1-incidence))
    rgb = value.clip(0, 255).astype(np.uint8).tolist()
    screen = tri[:, :, :2] * float(size * .304) + np.array([size*.5, size*.351])
    pts = screen.round().astype(int).reshape(-1, 6).tolist()
    order = centers[:, 2].argsort()
    draw = ImageDraw.Draw(image)
    for index, i in enumerate(order):
        if index % 4096 == 0 and stop():
            raise ActionError("Rendering stopped.")
        draw.polygon(pts[i], tuple(rgb[i]))
    return image


def _encode(command, folder, env, frames, stop):
    """Stream one frame at a time. Keep STOP responsive even with a full pipe."""
    from concurrent.futures import ThreadPoolExecutor, wait
    from contextlib import suppress
    import time
    from scaffold.capabilities.execution import stopped
    from scaffold.capabilities.process_lease import launch

    def transfer(fn, *args):
        stopped(stop)
        future = io.submit(fn, *args)
        deadline = time.monotonic() + 25
        while not wait((future,), timeout=.1).done:
            stopped(stop)
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(command, 25)
        stopped(stop)
        return future.result()

    pipe = None
    stopped(stop)
    try:
        # Reaping must precede joining the I/O thread to unblock a stalled write.
        with ThreadPoolExecutor(max_workers=1) as io, launch(
            command, folder, env, max_mib=2048, max_processes=4, stdin=subprocess.PIPE,
        ) as child:
            pipe = child.stdin
            for data in frames:
                if transfer(pipe.write, data) != len(data):
                    raise ActionError("The local video encoder stopped accepting frames.")
            transfer(pipe.close)
            if transfer(child.wait):
                raise ActionError("The local H.264 encoder could not complete this video.")
    finally:
        if pipe is not None:
            with suppress(OSError):
                pipe.close()


def film(p, out, stop):
    """Bloom the 3D source over time. Only expose a checked, complete clip."""
    import os
    import tempfile
    from scaffold.adapters_factory.media_paths import find_ffmpeg_binary
    from scaffold.capabilities.buildkit import offline_env
    from scaffold.capabilities.execution import stopped
    from scaffold.capabilities.process_lease import captured

    stopped(stop)
    try:
        ffmpeg, probe = find_ffmpeg_binary(), find_ffmpeg_binary("ffprobe")
    except FileNotFoundError:
        raise ActionError("The FFmpeg video tools are unavailable on this device.") from None
    fps = 24
    total = p["seconds"] * fps
    dest = out / "bloom.mp4"

    def frames():
        bg = backdrop(720, stop)
        for frame in range(total):
            stopped(stop)
            progress = frame / (total - 1)
            t = min(1., 1.15 * progress)
            angle = -2.18 + .94 * (.5 - .5 * math.cos(math.pi * progress))
            yield draw_frame(p, bg, t*t*(3-2*t), angle, fine=False, stop=stop).tobytes()

    with tempfile.TemporaryDirectory(prefix=".bloom-", dir=out) as scratch:
        stage = Path(scratch).resolve()
        env = offline_env(stage)
        clip = stage / dest.name
        command = [str(ffmpeg), "-nostdin", "-loglevel", "error", "-n", "-f", "rawvideo", "-s", "720x720",
                   "-framerate", str(fps), "-pix_fmt", "rgb24", "-i", "pipe:0", "-an", "-c:v", "libx264",
                   "-threads", "2", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags",
                   "+faststart", str(clip)]
        try:
            _encode(command, stage, env, frames(), stop)
            check = captured([str(probe), "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=width,height,nb_frames", "-of", "json", str(clip)],
                             stage, env, 20, check=stop, max_mib=1024, max_processes=4)
            check.check_returncode()
            stream = json.loads(check.stdout)["streams"][0]
            if int(stream["nb_frames"]) != total or stream["width"] != 720 or stream["height"] != 720:
                raise ActionError("The exported clip is incomplete. No video was saved.")
        except InterruptedError:
            raise
        except (subprocess.SubprocessError, OSError, ValueError, TypeError, KeyError, IndexError):
            stopped(stop)
            raise ActionError("The local video tools could not verify a complete clip.") from None
        stopped(stop)
        os.link(clip, dest)
    return dest


def create(name, params, out: Path, stop):
    if name == "rose":
        return mesh(params, out / "rose.glb", stop)
    if name == "illustration":
        dest = out / "rose.png"
        draw_frame(params, backdrop(2048, stop), stop=stop).resize((1024, 1024), Image.Resampling.LANCZOS).save(dest)
        with Image.open(dest) as check:
            check.verify()
        return dest
    if name == "film":
        return film(params, out, stop)
    if name == "game":
        from scaffold.creative.rose_game import game
        return game(params, out, stop)
    if name == "music":
        from scaffold.creative.instrumental import compose
        return compose(params, out, stop)
    raise ActionError("Choose an available local studio tool.")

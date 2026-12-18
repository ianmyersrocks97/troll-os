"""Generalized 3D, Video, Headless CAD, Local Image/Design, and External Media Connectors.

Charter enforcement (Charter §12 / Ranks 35, 36, 37):
- §3A (On-device state): All 3D scenes, video processing, CAD geometry, and image
  variations run locally within confined workspace roots; $0 paid spend.
- §3B (Graceful degradation): 100% offline by default; ComfyUI HTTP connector fails
  closed when offline or unreachable.
- §5.1 (Data classes): Personal media assets stay local (DATA_CLASS_MAX = "P1").
- §5A (Inspectable triggers): Every operation returns structured provenance including
  tool flags, SHA-256 input/output digests, and source-immutability proofs.
- §10.2 / §12 (Registry metadata): Declares HANDSFREE_LEVEL, DATA_CLASS_MAX,
  emits_provenance, interruption_class, risk_tier, and license boundaries.
- D13 (License boundary): Blender (GPL-3.0), FFmpeg/FFprobe (GPL-3.0), ComfyUI
  (GPL-3.0 external HTTP), and OpenMontage (AGPL-3.0 external subprocess only)
  are NEVER bundled or imported in-process; subprocesses strictly use shell=False.
- M6 / §10.7 (VRAM swap): Demand-loaded ComfyUI GPU execution is gated through
  scaffold.gateway.vram_swap.exclusive_gpu_session, preserving CPU voice compute.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw, ImageFont
import manifold3d
import numpy as np
import trimesh

from scaffold.gateway import vram_swap

CHARTER_SECTION = "§12"
HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

BLENDER_BIN = Path(r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe")
BLENDER_REQUIRED_FLAGS: tuple[str, ...] = (
    "--background",
    "--factory-startup",
    "--disable-autoexec",
    "--offline-mode",
)
DEFAULT_SUBPROCESS_TIMEOUT = 60

_WINGET_FFMPEG_BIN = (
    Path.home()
    / "AppData"
    / "Local"
    / "Microsoft"
    / "WinGet"
    / "Packages"
    / "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
    / "ffmpeg-9.0-full_build"
    / "bin"
)

COMFYUI_ROOT = Path(r"D:\External Tools\ComfyUI")
COMFYUI_DEFAULT_BASE = "http://127.0.0.1:8188"
SHOWTIME_ROOT = Path(r"D:\External Tools\showtime")
SHOWTIME_COMMIT = "1c13d77"
OPENMONTAGE_ROOT = Path(r"D:\External Tools\OpenMontage")

SUPPORTED_CAD_EXPORT_EXTS = frozenset({".stl", ".obj", ".glb"})
SUPPORTED_VIDEO_EXTS = frozenset({".mp4", ".mkv", ".mov", ".webm", ".avi"})
SUPPORTED_COVER_LAYOUTS = frozenset({"editorial", "split", "poster", "minimal", "badge", "grid"})
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None:
        return None


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "adapters_factory.media_3d",
    "role_id": "craft",
    "charter_section": CHARTER_SECTION,
    "charter_subsections": ["3A", "3B", "5.1", "5A", "10.2", "10.7", "12", "D13", "M6"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "batch",
    "risk_tier": 1,
    "tools": {
        "blender": {
            "path": str(BLENDER_BIN),
            "version": "4.5.10 LTS",
            "license": "GPL-3.0",
            "mode": "external-subprocess-only",
            "flags": list(BLENDER_REQUIRED_FLAGS),
        },
        "ffmpeg": {
            "version": "9.0",
            "license": "GPL-3.0-or-later",
            "mode": "external-subprocess-only",
        },
        "trimesh": {
            "version": getattr(trimesh, "__version__", "unknown"),
            "license": "MIT",
            "mode": "in-process",
        },
        "manifold3d": {
            "version": getattr(manifold3d, "__version__", "4.0.0"),
            "license": "Apache-2.0",
            "mode": "in-process",
        },
        "comfyui": {
            "path": str(COMFYUI_ROOT),
            "license": "GPL-3.0",
            "mode": "external-http-loopback-only",
            "base_url": COMFYUI_DEFAULT_BASE,
            "vram_gate": "scaffold.gateway.vram_swap.exclusive_gpu_session",
        },
        "showtime": {
            "path": str(SHOWTIME_ROOT),
            "commit": SHOWTIME_COMMIT,
            "license": "MIT",
            "mode": "external-adapter",
        },
        "openmontage": {
            "path": str(OPENMONTAGE_ROOT),
            "license": "AGPL-3.0",
            "mode": "external-subprocess-only-never-bundled",
        },
    },
}


class UnsafeMediaPathError(ValueError):
    """Raised when a media path escapes workspace_root or contains traversal tokens."""


class ComfyUIOfflineError(RuntimeError):
    """Raised fail-closed when ComfyUI is offline, unreachable, or non-loopback."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: str | os.PathLike[str]) -> str:
    """Stream-compute SHA-256 hex digest of a local file without mutating it."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def validate_workspace_root(workspace_root: str | os.PathLike[str]) -> Path:
    """Validate and resolve a confined workspace root directory."""
    if workspace_root is None:
        raise UnsafeMediaPathError("workspace_root is required")
    raw = os.fspath(workspace_root)
    if not raw or "\x00" in raw:
        raise UnsafeMediaPathError("invalid workspace_root")
    root = Path(raw).resolve(strict=True)
    if not root.is_dir():
        raise UnsafeMediaPathError(f"workspace_root is not a directory: {root}")
    return root


def confine_path(
    path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    must_exist: bool = False,
    allow_dir: bool = False,
) -> Path:
    """Resolve a path and enforce strict confinement inside workspace_root."""
    root = validate_workspace_root(workspace_root)
    if path is None:
        raise UnsafeMediaPathError("path is required")
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        raise UnsafeMediaPathError("empty or NUL-containing path")
    tail = raw[2:] if len(raw) >= 2 and raw[0].isalpha() and raw[1] == ":" else raw
    if ":" in tail:
        raise UnsafeMediaPathError(f"alternate data stream or colon path rejected: {raw}")
    raw_path = Path(raw)
    if ".." in raw_path.parts:
        raise UnsafeMediaPathError(f"path traversal rejected: {raw}")

    candidate = raw_path if raw_path.is_absolute() else (root / raw_path)
    if must_exist:
        try:
            resolved = candidate.resolve(strict=True)
        except OSError as exc:
            raise UnsafeMediaPathError(f"missing or unreadable path: {raw}") from exc
        if not allow_dir and not resolved.is_file():
            raise UnsafeMediaPathError(f"expected regular file: {raw}")
    else:
        resolved = candidate.resolve(strict=False)
        # Ensure no existing parent symlink escapes root
        probe = resolved
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        if probe.exists():
            real_probe = probe.resolve(strict=True)
            if not real_probe.is_relative_to(root):
                raise UnsafeMediaPathError(f"parent symlink escapes workspace_root: {raw}")

    if not resolved.is_relative_to(root):
        raise UnsafeMediaPathError(f"path escapes workspace_root ({root}): {raw}")
    return resolved


def _same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(str(a.resolve(strict=False))) == os.path.normcase(
        str(b.resolve(strict=False))
    )


def _assert_source_unchanged(source: Path, before_sha: str, context: str) -> str:
    after_sha = sha256_file(source)
    if after_sha != before_sha:
        raise RuntimeError(
            f"source immutability violated during {context}: {before_sha} != {after_sha}"
        )
    return after_sha


# ---------------------------------------------------------------------------
# 1. Generalized Blender 4.5.10 LTS Adapter (GPL-3.0 external subprocess ONLY)
# ---------------------------------------------------------------------------

def find_blender_binary(override: str | os.PathLike[str] | None = None) -> Path:
    """Locate Blender 4.5 executable without ever executing it via shell."""
    if override is not None:
        p = Path(override)
        if p.is_file():
            return p
        raise FileNotFoundError(f"Blender binary override not found: {p}")
    if BLENDER_BIN.is_file():
        return BLENDER_BIN
    found = shutil.which("blender")
    if found:
        return Path(found)
    raise FileNotFoundError(f"Blender 4.5 binary not found at {BLENDER_BIN} or PATH")


def _run_blender_script(
    script_body: str,
    payload: dict[str, Any],
    *,
    blender_bin: str | os.PathLike[str] | None = None,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Execute a Blender Python script strictly via external subprocess (shell=False)."""
    exe = find_blender_binary(blender_bin)
    with tempfile.TemporaryDirectory(prefix="hive_blender_") as tmp_dir:
        tmp = Path(tmp_dir)
        script_file = tmp / "runner.py"
        in_json = tmp / "input.json"
        out_json = tmp / "output.json"
        script_file.write_text(script_body, encoding="utf-8")
        in_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        cmd = [
            str(exe),
            *BLENDER_REQUIRED_FLAGS,
            "--python-exit-code",
            "1",
            "--python",
            str(script_file),
            "--",
            str(in_json),
            str(out_json),
        ]
        proc = subprocess.run(
            cmd,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or "")[-1200:]
            raise RuntimeError(f"Blender subprocess failed (rc={proc.returncode}): {tail}")
        if not out_json.is_file():
            raise RuntimeError(
                f"Blender subprocess did not produce output report. stdout={proc.stdout[-600:]}"
            )
        result = json.loads(out_json.read_text(encoding="utf-8"))
        result["blender_executable"] = str(exe)
        result["flags"] = list(BLENDER_REQUIRED_FLAGS)
        result["timeout_sec"] = timeout
        return result


_BLENDER_GENERATE_SCRIPT = r"""
import json
import math
import sys
import bpy

argv = sys.argv
idx = argv.index("--") + 1
in_path, out_path = argv[idx], argv[idx + 1]
with open(in_path, "r", encoding="utf-8") as fh:
    cfg = json.load(fh)

# Clear default factory scene completely
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

world = bpy.data.worlds.new("HiveWorld")
scene.world = world
bg = cfg.get("background_color", [0.08, 0.1, 0.14])
world.color = (float(bg[0]), float(bg[1]), float(bg[2]))

created_objects = []
for i, spec in enumerate(cfg.get("objects", [])):
    kind = str(spec.get("type", "cube")).lower()
    name = str(spec.get("name", f"obj_{i}_{kind}"))
    loc = tuple(float(v) for v in spec.get("location", [0.0, 0.0, 0.0]))
    rot = tuple(float(v) for v in spec.get("rotation", [0.0, 0.0, 0.0]))
    scale = tuple(float(v) for v in spec.get("scale", [1.0, 1.0, 1.0]))

    if kind in ("cube", "box"):
        size = float(spec.get("size", 2.0))
        bpy.ops.mesh.primitive_cube_add(size=size, location=loc, rotation=rot)
    elif kind in ("uv_sphere", "sphere"):
        radius = float(spec.get("radius", 1.0))
        segs = int(spec.get("segments", 24))
        rings = int(spec.get("ring_count", 16))
        bpy.ops.mesh.primitive_uv_sphere_add(
            segments=segs, ring_count=rings, radius=radius, location=loc, rotation=rot
        )
    elif kind == "icosphere":
        radius = float(spec.get("radius", 1.0))
        subdiv = int(spec.get("subdivisions", 2))
        bpy.ops.mesh.primitive_ico_sphere_add(
            subdivisions=subdiv, radius=radius, location=loc, rotation=rot
        )
    elif kind == "cylinder":
        radius = float(spec.get("radius", 1.0))
        depth = float(spec.get("depth", 2.0))
        verts = int(spec.get("vertices", 24))
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=verts, radius=radius, depth=depth, location=loc, rotation=rot
        )
    elif kind == "cone":
        radius1 = float(spec.get("radius1", spec.get("radius", 1.0)))
        radius2 = float(spec.get("radius2", 0.0))
        depth = float(spec.get("depth", 2.0))
        verts = int(spec.get("vertices", 24))
        bpy.ops.mesh.primitive_cone_add(
            vertices=verts, radius1=radius1, radius2=radius2, depth=depth, location=loc, rotation=rot
        )
    elif kind == "torus":
        major = float(spec.get("major_radius", 1.0))
        minor = float(spec.get("minor_radius", 0.25))
        bpy.ops.mesh.primitive_torus_add(
            major_radius=major, minor_radius=minor, location=loc, rotation=rot
        )
    elif kind == "plane":
        size = float(spec.get("size", 6.0))
        bpy.ops.mesh.primitive_plane_add(size=size, location=loc, rotation=rot)
    else:
        raise ValueError(f"Unsupported Blender primitive type: {kind}")

    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale

    color = spec.get("color")
    if color:
        mat = bpy.data.materials.new(name=f"{name}_mat")
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf is not None:
            rgba = (
                float(color[0]),
                float(color[1]),
                float(color[2]),
                float(color[3]) if len(color) > 3 else 1.0,
            )
            bsdf.inputs["Base Color"].default_value = rgba
        obj.data.materials.append(mat)

    created_objects.append(obj)

# Camera setup
cam_cfg = cfg.get("camera", {})
cam_loc = tuple(float(v) for v in cam_cfg.get("location", [6.0, -6.0, 4.5]))
cam_target = tuple(float(v) for v in cam_cfg.get("target", [0.0, 0.0, 0.5]))
cam_data = bpy.data.cameras.new("HiveCamera")
cam_data.lens = float(cam_cfg.get("lens_mm", 35.0))
cam_obj = bpy.data.objects.new("HiveCamera", cam_data)
scene.collection.objects.link(cam_obj)
cam_obj.location = cam_loc
from mathutils import Vector
direction = Vector(cam_target) - Vector(cam_loc)
cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
scene.camera = cam_obj

# Light setup
light_cfg = cfg.get("light", {})
light_data = bpy.data.lights.new(name="HiveLight", type=str(light_cfg.get("type", "AREA")).upper())
light_data.energy = float(light_cfg.get("energy", 350.0))
light_obj = bpy.data.objects.new("HiveLight", light_data)
scene.collection.objects.link(light_obj)
light_obj.location = tuple(float(v) for v in light_cfg.get("location", [4.0, -3.0, 6.0]))

# Render settings (CPU Cycles for reliable headless offline render without GPU contention)
res = cfg.get("resolution", [320, 240])
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = int(cfg.get("samples", 8))
scene.cycles.use_denoising = False
scene.render.resolution_x = int(res[0])
scene.render.resolution_y = int(res[1])
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"

bpy.context.view_layer.update()

mesh_stats = []
total_verts = 0
total_faces = 0
for obj in scene.objects:
    if obj.type == "MESH":
        me = obj.data
        nv = len(me.vertices)
        nf = len(me.polygons)
        ne = len(me.edges)
        total_verts += nv
        total_faces += nf
        mesh_stats.append({
            "name": obj.name,
            "vertices": nv,
            "edges": ne,
            "faces": nf,
            "dimensions": [round(float(d), 4) for d in obj.dimensions],
            "location": [round(float(v), 4) for v in obj.location],
        })

blend_out = cfg["output_blend"]
bpy.ops.wm.save_as_mainfile(filepath=blend_out)

rendered_png = None
if cfg.get("render_png"):
    rendered_png = cfg["render_png"]
    scene.render.filepath = rendered_png
    bpy.ops.render.render(write_still=True)

report = {
    "blender_version": bpy.app.version_string,
    "online_access": bool(bpy.app.online_access),
    "scene_name": cfg.get("scene_name", "parametric_scene"),
    "object_count": len(scene.objects),
    "mesh_count": len(mesh_stats),
    "total_vertices": total_verts,
    "total_faces": total_faces,
    "meshes": mesh_stats,
    "output_blend": blend_out,
    "render_png": rendered_png,
    "resolution": [scene.render.resolution_x, scene.render.resolution_y],
}
with open(out_path, "w", encoding="utf-8") as fh:
    json.dump(report, fh, indent=2)
"""

_BLENDER_INSPECT_SCRIPT = r"""
import json
import sys
import bpy

argv = sys.argv
idx = argv.index("--") + 1
in_path, out_path = argv[idx], argv[idx + 1]
with open(in_path, "r", encoding="utf-8") as fh:
    cfg = json.load(fh)

bpy.ops.wm.open_mainfile(filepath=cfg["blend_path"])
scene = bpy.context.scene
bpy.context.view_layer.update()

meshes = []
total_verts = 0
total_edges = 0
total_faces = 0
for obj in scene.objects:
    if obj.type == "MESH":
        me = obj.data
        nv = len(me.vertices)
        ne = len(me.edges)
        nf = len(me.polygons)
        total_verts += nv
        total_edges += ne
        total_faces += nf
        meshes.append({
            "name": obj.name,
            "vertices": nv,
            "edges": ne,
            "faces": nf,
            "dimensions": [round(float(d), 4) for d in obj.dimensions],
            "location": [round(float(v), 4) for v in obj.location],
        })

rendered_png = None
if cfg.get("render_png"):
    res = cfg.get("resolution", [320, 240])
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = int(cfg.get("samples", 8))
    scene.cycles.use_denoising = False
    scene.render.resolution_x = int(res[0])
    scene.render.resolution_y = int(res[1])
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    rendered_png = cfg["render_png"]
    scene.render.filepath = rendered_png
    bpy.ops.render.render(write_still=True)

report = {
    "blender_version": bpy.app.version_string,
    "online_access": bool(bpy.app.online_access),
    "object_names": [o.name for o in scene.objects],
    "object_count": len(scene.objects),
    "mesh_count": len(meshes),
    "total_vertices": total_verts,
    "total_edges": total_edges,
    "total_faces": total_faces,
    "meshes": meshes,
    "render_engine": scene.render.engine,
    "frame_range": [int(scene.frame_start), int(scene.frame_end)],
    "render_png": rendered_png,
}
with open(out_path, "w", encoding="utf-8") as fh:
    json.dump(report, fh, indent=2)
"""


def blender_generate_scene(
    scene_spec: dict[str, Any],
    output_blend: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    render_png: str | os.PathLike[str] | None = None,
    resolution: tuple[int, int] = (320, 240),
    samples: int = 8,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
    blender_bin: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Generate an arbitrary parametric Blender scene, export .blend (and optional PNG)."""
    if not isinstance(scene_spec, dict) or not scene_spec.get("objects"):
        raise ValueError("scene_spec must be a dict containing a non-empty 'objects' list")
    out_blend = confine_path(output_blend, workspace_root, must_exist=False)
    if out_blend.suffix.lower() != ".blend":
        raise UnsafeMediaPathError(f"output_blend must end with .blend: {out_blend.name}")
    out_blend.parent.mkdir(parents=True, exist_ok=True)

    out_png: Path | None = None
    if render_png is not None:
        out_png = confine_path(render_png, workspace_root, must_exist=False)
        if out_png.suffix.lower() != ".png":
            raise UnsafeMediaPathError(f"render_png must end with .png: {out_png.name}")
        out_png.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "scene_name": str(scene_spec.get("scene_name", "parametric_scene")),
        "objects": list(scene_spec["objects"]),
        "camera": dict(scene_spec.get("camera", {})),
        "light": dict(scene_spec.get("light", {})),
        "background_color": list(scene_spec.get("background_color", [0.08, 0.1, 0.14])),
        "output_blend": str(out_blend),
        "render_png": str(out_png) if out_png is not None else None,
        "resolution": [int(resolution[0]), int(resolution[1])],
        "samples": max(1, int(samples)),
    }

    report = _run_blender_script(
        _BLENDER_GENERATE_SCRIPT,
        payload,
        blender_bin=blender_bin,
        timeout=timeout,
    )
    if not out_blend.is_file():
        raise RuntimeError(f"Expected .blend output missing: {out_blend}")
    report["output_blend_sha256"] = sha256_file(out_blend)
    report["output_blend_bytes"] = out_blend.stat().st_size

    if out_png is not None:
        if not out_png.is_file():
            raise RuntimeError(f"Expected PNG render output missing: {out_png}")
        with Image.open(out_png) as img:
            report["render_png_size"] = list(img.size)
            report["render_png_mode"] = img.mode
        report["render_png_sha256"] = sha256_file(out_png)
        report["render_png_bytes"] = out_png.stat().st_size

    report["provenance"] = {
        "ts": _utc_now_iso(),
        "tool": "blender",
        "license": "GPL-3.0",
        "isolation": "external-subprocess-shell-false",
        "data_class": DATA_CLASS_MAX,
        "handsfree_level": HANDSFREE_LEVEL,
        "why_plain": "Generated parametric 3D scene locally in offline Blender subprocess.",
    }
    return report


def blender_inspect_blend(
    blend_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
    blender_bin: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Inspect any .blend file confined to workspace_root without modifying it."""
    src = confine_path(blend_path, workspace_root, must_exist=True)
    if src.suffix.lower() != ".blend":
        raise UnsafeMediaPathError(f"expected .blend file: {src.name}")
    before_sha = sha256_file(src)

    report = _run_blender_script(
        _BLENDER_INSPECT_SCRIPT,
        {"blend_path": str(src), "render_png": None},
        blender_bin=blender_bin,
        timeout=timeout,
    )
    after_sha = _assert_source_unchanged(src, before_sha, "blender_inspect_blend")
    report["source_path"] = str(src)
    report["source_sha256"] = after_sha
    report["source_immutable"] = True
    report["provenance"] = {
        "ts": _utc_now_iso(),
        "tool": "blender",
        "license": "GPL-3.0",
        "isolation": "external-subprocess-shell-false",
        "why_plain": "Inspected 3D scene mesh statistics in read-only offline Blender subprocess.",
    }
    return report


def blender_render_scene(
    blend_path: str | os.PathLike[str],
    output_png: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    resolution: tuple[int, int] = (320, 240),
    samples: int = 8,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
    blender_bin: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Render an existing .blend file confined to workspace_root to a PNG still."""
    src = confine_path(blend_path, workspace_root, must_exist=True)
    if src.suffix.lower() != ".blend":
        raise UnsafeMediaPathError(f"expected .blend file: {src.name}")
    dst = confine_path(output_png, workspace_root, must_exist=False)
    if dst.suffix.lower() != ".png":
        raise UnsafeMediaPathError(f"output_png must end with .png: {dst.name}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    before_sha = sha256_file(src)

    report = _run_blender_script(
        _BLENDER_INSPECT_SCRIPT,
        {
            "blend_path": str(src),
            "render_png": str(dst),
            "resolution": [int(resolution[0]), int(resolution[1])],
            "samples": max(1, int(samples)),
        },
        blender_bin=blender_bin,
        timeout=timeout,
    )
    after_sha = _assert_source_unchanged(src, before_sha, "blender_render_scene")
    if not dst.is_file():
        raise RuntimeError(f"Expected rendered PNG missing: {dst}")
    with Image.open(dst) as img:
        png_size = list(img.size)
        png_mode = img.mode
    report["source_path"] = str(src)
    report["source_sha256"] = after_sha
    report["source_immutable"] = True
    report["render_png_size"] = png_size
    report["render_png_mode"] = png_mode
    report["render_png_sha256"] = sha256_file(dst)
    report["provenance"] = {
        "ts": _utc_now_iso(),
        "tool": "blender",
        "license": "GPL-3.0",
        "isolation": "external-subprocess-shell-false",
        "why_plain": "Rendered .blend scene to PNG in offline Blender subprocess without modifying source.",
    }
    return report


# ---------------------------------------------------------------------------
# 2. Generalized FFmpeg 9.0 Video Adapter (GPL external subprocess ONLY)
# ---------------------------------------------------------------------------

def find_ffmpeg_binary(name: str = "ffmpeg") -> Path:
    """Locate external ffmpeg or ffprobe executable without shell execution."""
    if name not in {"ffmpeg", "ffprobe"}:
        raise ValueError(f"unsupported binary name: {name}")
    found = shutil.which(name)
    if found:
        return Path(found)
    candidate = _WINGET_FFMPEG_BIN / f"{name}.exe"
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(f"{name} executable not found on PATH or {_WINGET_FFMPEG_BIN}")


def _run_ffmpeg_cmd(
    binary: str,
    args: list[str],
    *,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
) -> subprocess.CompletedProcess[str]:
    exe = find_ffmpeg_binary(binary)
    return subprocess.run(
        [str(exe), *args],
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def generate_synthetic_video(
    output_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    duration_sec: float = 3.0,
    width: int = 320,
    height: int = 240,
    fps: int = 24,
    audio_freq: float = 440.0,
    silence_gap: tuple[float, float] | None = None,
    pattern: str = "testsrc2",
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Generate a confined synthetic video (with optional silence window) via FFmpeg."""
    dst = confine_path(output_path, workspace_root, must_exist=False)
    if dst.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
        raise UnsafeMediaPathError(f"unsupported video output extension: {dst.suffix}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    dur = max(0.5, float(duration_sec))
    w, h, r = int(width), int(height), int(fps)
    safe_pattern = pattern if pattern in {"testsrc", "testsrc2", "smptebars", "color"} else "testsrc2"
    v_src = (
        f"color=c=steelblue:s={w}x{h}:r={r}:d={dur}"
        if safe_pattern == "color"
        else f"{safe_pattern}=s={w}x{h}:r={r}:d={dur}"
    )

    if silence_gap is not None:
        g0, g1 = float(silence_gap[0]), float(silence_gap[1])
        a_filter = f"volume=enable='between(t,{g0:.3f},{g1:.3f})':volume=0"
    else:
        a_filter = "anull"

    args = [
        "-y",
        "-f", "lavfi", "-i", v_src,
        "-f", "lavfi", "-i", f"sine=frequency={float(audio_freq):.1f}:sample_rate=44100:duration={dur}",
        "-af", a_filter,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast",
        "-c:a", "aac", "-b:a", "96k",
        "-shortest",
        str(dst),
    ]
    proc = _run_ffmpeg_cmd("ffmpeg", args, timeout=timeout)
    if proc.returncode != 0 or not dst.is_file():
        raise RuntimeError(f"FFmpeg generate_synthetic_video failed: {proc.stderr[-800:]}")
    info = inspect_video(dst, workspace_root, timeout=timeout)
    return info


def inspect_video(
    video_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Inspect any video file confined to workspace_root via external ffprobe."""
    src = confine_path(video_path, workspace_root, must_exist=True)
    if src.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
        raise UnsafeMediaPathError(f"unsupported video extension: {src.suffix}")
    before_sha = sha256_file(src)

    proc = _run_ffmpeg_cmd(
        "ffprobe",
        ["-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(src)],
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed (rc={proc.returncode}): {proc.stderr[-600:]}")
    raw = json.loads(proc.stdout)
    streams = raw.get("streams", [])
    fmt = raw.get("format", {})
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    sub_streams = [s for s in streams if s.get("codec_type") == "subtitle"]

    fps_val = 0.0
    if v_stream and v_stream.get("avg_frame_rate"):
        num, _, den = str(v_stream["avg_frame_rate"]).partition("/")
        try:
            fps_val = float(num) / float(den or 1.0)
        except (ValueError, ZeroDivisionError):
            fps_val = 0.0

    after_sha = _assert_source_unchanged(src, before_sha, "inspect_video")
    return {
        "path": str(src),
        "sha256": after_sha,
        "source_immutable": True,
        "file_size_bytes": src.stat().st_size,
        "duration_sec": float(fmt.get("duration") or 0.0),
        "format_name": str(fmt.get("format_name", "")),
        "width": int(v_stream["width"]) if v_stream and "width" in v_stream else 0,
        "height": int(v_stream["height"]) if v_stream and "height" in v_stream else 0,
        "fps": round(fps_val, 3),
        "video_codec": v_stream.get("codec_name") if v_stream else None,
        "audio_codec": a_stream.get("codec_name") if a_stream else None,
        "has_audio": a_stream is not None,
        "subtitle_stream_count": len(sub_streams),
        "subtitle_codecs": [s.get("codec_name") for s in sub_streams],
        "provenance": {
            "ts": _utc_now_iso(),
            "tool": "ffprobe",
            "license": "GPL-3.0-or-later",
            "isolation": "external-subprocess-shell-false",
            "why_plain": "Inspected video streams and duration locally via external ffprobe.",
        },
    }


def trim_video(
    video_path: str | os.PathLike[str],
    output_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    start_sec: float,
    end_sec: float,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Trim any confined video to [start_sec, end_sec] into a new file; source stays immutable."""
    src = confine_path(video_path, workspace_root, must_exist=True)
    dst = confine_path(output_path, workspace_root, must_exist=False)
    if _same_path(src, dst):
        raise UnsafeMediaPathError("output_path must not overwrite source video")
    if dst.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
        raise UnsafeMediaPathError(f"unsupported output video extension: {dst.suffix}")
    if start_sec < 0 or end_sec <= start_sec:
        raise ValueError(f"invalid trim range: start_sec={start_sec}, end_sec={end_sec}")
    dst.parent.mkdir(parents=True, exist_ok=True)

    before_sha = sha256_file(src)
    duration = float(end_sec) - float(start_sec)
    args = [
        "-y",
        "-ss", f"{float(start_sec):.3f}",
        "-i", str(src),
        "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast",
        "-c:a", "aac", "-b:a", "96k",
        str(dst),
    ]
    proc = _run_ffmpeg_cmd("ffmpeg", args, timeout=timeout)
    if proc.returncode != 0 or not dst.is_file():
        raise RuntimeError(f"FFmpeg trim_video failed: {proc.stderr[-800:]}")
    after_sha = _assert_source_unchanged(src, before_sha, "trim_video")
    out_meta = inspect_video(dst, workspace_root, timeout=timeout)
    return {
        "operation": "trim_video",
        "source_path": str(src),
        "source_sha256_before": before_sha,
        "source_sha256_after": after_sha,
        "source_immutable": True,
        "start_sec": float(start_sec),
        "end_sec": float(end_sec),
        "output": out_meta,
        "provenance": {
            "ts": _utc_now_iso(),
            "tool": "ffmpeg",
            "license": "GPL-3.0-or-later",
            "isolation": "external-subprocess-shell-false",
            "why_plain": "Trimmed video clip to requested time range without altering source.",
        },
    }


def _detect_silences_ffmpeg(
    src: Path,
    *,
    noise_db: float = -35.0,
    min_silence_sec: float = 0.35,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
) -> list[tuple[float, float]]:
    proc = _run_ffmpeg_cmd(
        "ffmpeg",
        [
            "-i", str(src),
            "-af", f"silencedetect=noise={float(noise_db)}dB:d={float(min_silence_sec)}",
            "-f", "null",
            "-",
        ],
        timeout=timeout,
    )
    silences: list[tuple[float, float]] = []
    current_start: float | None = None
    for line in (proc.stderr or "").splitlines():
        if "silence_start:" in line:
            try:
                current_start = float(line.split("silence_start:")[1].strip().split()[0])
            except (IndexError, ValueError):
                current_start = None
        elif "silence_end:" in line and current_start is not None:
            try:
                end_val = float(line.split("silence_end:")[1].strip().split()[0])
                if end_val > current_start:
                    silences.append((current_start, end_val))
            except (IndexError, ValueError):
                pass
            current_start = None
    return silences


def cut_pauses_video(
    video_path: str | os.PathLike[str],
    output_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    noise_db: float = -35.0,
    min_silence_sec: float = 0.35,
    keep_segments: list[tuple[float, float]] | None = None,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Detect silent pauses via FFmpeg silencedetect and cut them into a new video file."""
    src = confine_path(video_path, workspace_root, must_exist=True)
    dst = confine_path(output_path, workspace_root, must_exist=False)
    if _same_path(src, dst):
        raise UnsafeMediaPathError("output_path must not overwrite source video")
    if dst.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
        raise UnsafeMediaPathError(f"unsupported output video extension: {dst.suffix}")
    dst.parent.mkdir(parents=True, exist_ok=True)

    before_sha = sha256_file(src)
    src_meta = inspect_video(src, workspace_root, timeout=timeout)
    total_dur = max(0.05, float(src_meta["duration_sec"]))

    detected_silences: list[tuple[float, float]] = []
    if keep_segments is not None:
        segments = [(max(0.0, float(a)), min(total_dur, float(b))) for a, b in keep_segments if b > a]
    else:
        detected_silences = _detect_silences_ffmpeg(
            src, noise_db=noise_db, min_silence_sec=min_silence_sec, timeout=timeout
        )
        segments = []
        cursor = 0.0
        for s_start, s_end in sorted(detected_silences):
            if s_start - cursor > 0.05:
                segments.append((cursor, s_start))
            cursor = max(cursor, s_end)
        if total_dur - cursor > 0.05:
            segments.append((cursor, total_dur))
        if not segments:
            segments = [(0.0, total_dur)]

    has_audio = bool(src_meta.get("has_audio"))
    filter_parts: list[str] = []
    concat_inputs: list[str] = []
    for idx, (seg_start, seg_end) in enumerate(segments):
        filter_parts.append(
            f"[0:v]trim=start={seg_start:.3f}:end={seg_end:.3f},setpts=PTS-STARTPTS[v{idx}]"
        )
        concat_inputs.append(f"[v{idx}]")
        if has_audio:
            filter_parts.append(
                f"[0:a]atrim=start={seg_start:.3f}:end={seg_end:.3f},asetpts=PTS-STARTPTS[a{idx}]"
            )
            concat_inputs.append(f"[a{idx}]")

    if has_audio:
        filter_parts.append(
            f"{''.join(concat_inputs)}concat=n={len(segments)}:v=1:a=1[vout][aout]"
        )
        map_args = ["-map", "[vout]", "-map", "[aout]"]
    else:
        filter_parts.append(f"{''.join(concat_inputs)}concat=n={len(segments)}:v=1:a=0[vout]")
        map_args = ["-map", "[vout]"]

    args = [
        "-y",
        "-i", str(src),
        "-filter_complex", ";".join(filter_parts),
        *map_args,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast",
        *(["-c:a", "aac", "-b:a", "96k"] if has_audio else []),
        str(dst),
    ]
    proc = _run_ffmpeg_cmd("ffmpeg", args, timeout=timeout)
    if proc.returncode != 0 or not dst.is_file():
        raise RuntimeError(f"FFmpeg cut_pauses_video failed: {proc.stderr[-800:]}")
    after_sha = _assert_source_unchanged(src, before_sha, "cut_pauses_video")
    out_meta = inspect_video(dst, workspace_root, timeout=timeout)
    return {
        "operation": "cut_pauses_video",
        "source_path": str(src),
        "source_sha256_before": before_sha,
        "source_sha256_after": after_sha,
        "source_immutable": True,
        "detected_silences": [[round(a, 3), round(b, 3)] for a, b in detected_silences],
        "kept_segments": [[round(a, 3), round(b, 3)] for a, b in segments],
        "input_duration_sec": total_dur,
        "output_duration_sec": out_meta["duration_sec"],
        "output": out_meta,
        "provenance": {
            "ts": _utc_now_iso(),
            "tool": "ffmpeg",
            "license": "GPL-3.0-or-later",
            "isolation": "external-subprocess-shell-false",
            "why_plain": "Removed silent pauses from video into a new file while keeping source immutable.",
        },
    }


def attach_captions_video(
    video_path: str | os.PathLike[str],
    captions_srt: str | os.PathLike[str],
    output_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Mux SRT captions into any confined video container without mutating the source video."""
    src = confine_path(video_path, workspace_root, must_exist=True)
    dst = confine_path(output_path, workspace_root, must_exist=False)
    if _same_path(src, dst):
        raise UnsafeMediaPathError("output_path must not overwrite source video")
    if dst.suffix.lower() not in {".mp4", ".mkv", ".mov"}:
        raise UnsafeMediaPathError(f"caption mux output must be .mp4, .mkv, or .mov: {dst.suffix}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    before_sha = sha256_file(src)

    temp_ctx = None
    try:
        if isinstance(captions_srt, Path) or (
            isinstance(captions_srt, str)
            and "\n" not in captions_srt
            and captions_srt.lower().endswith(".srt")
        ):
            srt_path = confine_path(captions_srt, workspace_root, must_exist=True)
        else:
            temp_ctx = tempfile.TemporaryDirectory(prefix="hive_srt_")
            srt_path = Path(temp_ctx.name) / "captions.srt"
            srt_path.write_text(str(captions_srt), encoding="utf-8")

        sub_codec = "mov_text" if dst.suffix.lower() in {".mp4", ".mov"} else "srt"
        args = [
            "-y",
            "-i", str(src),
            "-i", str(srt_path),
            "-c:v", "copy",
            "-c:a", "copy",
            "-c:s", sub_codec,
            "-map", "0:v",
            "-map", "0:a?",
            "-map", "1:0",
            str(dst),
        ]
        proc = _run_ffmpeg_cmd("ffmpeg", args, timeout=timeout)
        if proc.returncode != 0 or not dst.is_file():
            raise RuntimeError(f"FFmpeg attach_captions_video failed: {proc.stderr[-800:]}")
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()

    after_sha = _assert_source_unchanged(src, before_sha, "attach_captions_video")
    out_meta = inspect_video(dst, workspace_root, timeout=timeout)
    return {
        "operation": "attach_captions_video",
        "source_path": str(src),
        "source_sha256_before": before_sha,
        "source_sha256_after": after_sha,
        "source_immutable": True,
        "subtitle_codec": sub_codec,
        "output": out_meta,
        "provenance": {
            "ts": _utc_now_iso(),
            "tool": "ffmpeg",
            "license": "GPL-3.0-or-later",
            "isolation": "external-subprocess-shell-false",
            "why_plain": "Attached SRT subtitle track to video container without mutating source.",
        },
    }


def render_poster_frame(
    video_path: str | os.PathLike[str],
    output_png: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    timestamp_sec: float = 0.5,
    width: int | None = None,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Extract a single PNG poster frame at timestamp_sec without modifying source video."""
    src = confine_path(video_path, workspace_root, must_exist=True)
    dst = confine_path(output_png, workspace_root, must_exist=False)
    if dst.suffix.lower() != ".png":
        raise UnsafeMediaPathError(f"poster output must end with .png: {dst.name}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    before_sha = sha256_file(src)

    vf_args = ["-vf", f"scale={int(width)}:-1"] if width is not None and int(width) > 0 else []
    args = [
        "-y",
        "-ss", f"{max(0.0, float(timestamp_sec)):.3f}",
        "-i", str(src),
        "-frames:v", "1",
        *vf_args,
        str(dst),
    ]
    proc = _run_ffmpeg_cmd("ffmpeg", args, timeout=timeout)
    if proc.returncode != 0 or not dst.is_file():
        raise RuntimeError(f"FFmpeg render_poster_frame failed: {proc.stderr[-800:]}")
    after_sha = _assert_source_unchanged(src, before_sha, "render_poster_frame")
    with Image.open(dst) as img:
        png_size = list(img.size)
        png_mode = img.mode
    return {
        "operation": "render_poster_frame",
        "source_path": str(src),
        "source_sha256_before": before_sha,
        "source_sha256_after": after_sha,
        "source_immutable": True,
        "timestamp_sec": float(timestamp_sec),
        "poster_path": str(dst),
        "poster_sha256": sha256_file(dst),
        "poster_size": png_size,
        "poster_mode": png_mode,
        "provenance": {
            "ts": _utc_now_iso(),
            "tool": "ffmpeg",
            "license": "GPL-3.0-or-later",
            "isolation": "external-subprocess-shell-false",
            "why_plain": "Extracted PNG poster frame from video without modifying source.",
        },
    }


# ---------------------------------------------------------------------------
# 3. Headless CAD / 3D Engine (trimesh==5.2.5 + manifold3d==4.0.0)
# ---------------------------------------------------------------------------

def _bounded_int(val: Any, name: str, lo: int, hi: int, *, msg: str | None = None) -> int:
    if isinstance(val, bool) or (isinstance(val, float) and not val.is_integer()):
        raise ValueError(msg or f"{name} must be an integer in [{lo}, {hi}]")
    try:
        n = int(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(msg or f"{name} must be an integer in [{lo}, {hi}]") from exc
    if not lo <= n <= hi:
        raise ValueError(msg or f"{name} must be an integer in [{lo}, {hi}]")
    return n


def cad_create_solid(
    kind: str,
    params: dict[str, Any] | None = None,
    *,
    translation: tuple[float, float, float] | list[float] | None = None,
) -> trimesh.Trimesh:
    """Create a watertight parametric solid using trimesh."""
    p = dict(params or {})
    k = str(kind).strip().lower()
    if k in {"box", "cube"}:
        extents = p.get("extents")
        if extents is None:
            s = float(p.get("size", 2.0))
            extents = [s, s, s]
        mesh = trimesh.creation.box(extents=[float(x) for x in extents])
    elif k == "cylinder":
        mesh = trimesh.creation.cylinder(
            radius=float(p.get("radius", 1.0)),
            height=float(p.get("height", 2.0)),
            sections=_bounded_int(p.get("sections", 32), "sections", 3, 256),
        )
    elif k in {"sphere", "icosphere"}:
        mesh = trimesh.creation.icosphere(
            subdivisions=_bounded_int(p.get("subdivisions", 3), "subdivisions", 1, 5),
            radius=float(p.get("radius", 1.0)),
        )
    elif k == "cone":
        mesh = trimesh.creation.cone(
            radius=float(p.get("radius", 1.0)),
            height=float(p.get("height", 2.0)),
            sections=_bounded_int(p.get("sections", 32), "sections", 3, 256),
        )
    elif k == "capsule":
        mesh = trimesh.creation.capsule(
            height=float(p.get("height", 1.5)),
            radius=float(p.get("radius", 0.5)),
            count=[
                _bounded_int(p.get("count_lat", 16), "count_lat", 4, 64, msg="capsule counts must be integers in [4, 64]"),
                _bounded_int(p.get("count_lon", 16), "count_lon", 4, 64, msg="capsule counts must be integers in [4, 64]"),
            ],
        )
    elif k in {"annulus", "tube"}:
        mesh = trimesh.creation.annulus(
            r_min=float(p.get("r_min", 0.5)),
            r_max=float(p.get("r_max", 1.0)),
            height=float(p.get("height", 1.5)),
            sections=_bounded_int(p.get("sections", 32), "sections", 3, 256),
        )
    else:
        raise ValueError(f"Unsupported CAD solid kind: {kind!r}")

    if translation is not None:
        vec = [float(v) for v in translation]
        if len(vec) != 3:
            raise ValueError("translation must be a 3-element vector")
        mesh.apply_translation(vec)
    return mesh


def cad_boolean_csg(
    operation: str,
    mesh_a: trimesh.Trimesh,
    mesh_b: trimesh.Trimesh,
) -> trimesh.Trimesh:
    """Execute exact CSG boolean (union, difference, intersection) via manifold3d."""
    op = str(operation).strip().lower()
    if op == "union":
        res = trimesh.boolean.union([mesh_a, mesh_b], engine="manifold")
    elif op == "difference":
        res = trimesh.boolean.difference([mesh_a, mesh_b], engine="manifold")
    elif op == "intersection":
        res = trimesh.boolean.intersection([mesh_a, mesh_b], engine="manifold")
    else:
        raise ValueError(f"Unsupported CSG operation {operation!r}; expected union/difference/intersection")
    if not isinstance(res, trimesh.Trimesh) or len(res.faces) == 0:
        raise RuntimeError(f"manifold3d CSG {op} produced empty geometry")
    return res


def cad_inspect_mesh(mesh: trimesh.Trimesh) -> dict[str, Any]:
    """Return watertightness, volume, surface area, bounds, and topology stats."""
    if not isinstance(mesh, trimesh.Trimesh):
        raise TypeError("mesh must be a trimesh.Trimesh instance")
    bounds = mesh.bounds
    extents = mesh.extents
    return {
        "is_watertight": bool(mesh.is_watertight),
        "is_volume": bool(mesh.is_volume),
        "volume": round(float(mesh.volume), 6),
        "area": round(float(mesh.area), 6),
        "bounds": [[round(float(c), 6) for c in row] for row in bounds.tolist()],
        "extents": [round(float(x), 6) for x in extents.tolist()],
        "center_mass": [round(float(x), 6) for x in mesh.center_mass.tolist()],
        "vertex_count": int(len(mesh.vertices)),
        "face_count": int(len(mesh.faces)),
        "euler_number": int(mesh.euler_number),
        "trimesh_version": getattr(trimesh, "__version__", "unknown"),
        "manifold3d_available": hasattr(manifold3d, "Manifold"),
    }


def cad_export_mesh(
    mesh: trimesh.Trimesh,
    output_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Export a trimesh solid to STL, OBJ, or GLB strictly confined to workspace_root."""
    dst = confine_path(output_path, workspace_root, must_exist=False)
    ext = dst.suffix.lower()
    if ext not in SUPPORTED_CAD_EXPORT_EXTS:
        raise UnsafeMediaPathError(
            f"unsupported CAD export extension {ext!r}; allowed: {sorted(SUPPORTED_CAD_EXPORT_EXTS)}"
        )
    dst.parent.mkdir(parents=True, exist_ok=True)
    file_type = ext.lstrip(".")
    raw_bytes = mesh.export(file_type=file_type)
    if isinstance(raw_bytes, str):
        dst.write_text(raw_bytes, encoding="utf-8")
    else:
        dst.write_bytes(bytes(raw_bytes))
    stats = cad_inspect_mesh(mesh)
    return {
        "export_path": str(dst),
        "format": file_type,
        "bytes": dst.stat().st_size,
        "sha256": sha256_file(dst),
        "stats": stats,
        "provenance": {
            "ts": _utc_now_iso(),
            "tool": "trimesh+manifold3d",
            "license": "MIT+Apache-2.0",
            "why_plain": f"Exported parametric CAD mesh as {file_type.upper()} inside workspace.",
        },
    }


def cad_parametric_part(
    spec: dict[str, Any],
    *,
    output_path: str | os.PathLike[str] | None = None,
    workspace_root: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Build an arbitrary CSG parametric part from a declarative spec and optionally export it."""
    base_spec = spec.get("base")
    if not isinstance(base_spec, dict):
        raise ValueError("spec must contain a 'base' solid dict")
    current = cad_create_solid(
        base_spec["kind"],
        base_spec.get("params"),
        translation=base_spec.get("translation"),
    )
    ops_applied: list[str] = []
    for step in spec.get("operations", []):
        op = step["op"]
        tool_mesh = cad_create_solid(
            step["kind"],
            step.get("params"),
            translation=step.get("translation"),
        )
        current = cad_boolean_csg(op, current, tool_mesh)
        ops_applied.append(f"{op}:{step['kind']}")

    out: dict[str, Any] = {
        "part_name": str(spec.get("name", "parametric_part")),
        "operations_applied": ops_applied,
        "stats": cad_inspect_mesh(current),
    }
    if output_path is not None:
        if workspace_root is None:
            raise UnsafeMediaPathError("workspace_root is required when exporting CAD mesh")
        out["export"] = cad_export_mesh(current, output_path, workspace_root)
    return out


# ---------------------------------------------------------------------------
# 4. Local Image/Design Generator & External Connectors
# ---------------------------------------------------------------------------

def _deterministic_palette(prompt: str, variant_idx: int, seed: int) -> tuple[str, str, str, str]:
    digest = hashlib.sha256(f"{seed}:{variant_idx}:{prompt}".encode("utf-8")).digest()
    bg = f"#{digest[0] // 3 + 18:02x}{digest[1] // 3 + 22:02x}{digest[2] // 3 + 30:02x}"
    accent1 = f"#{digest[3] // 2 + 110:02x}{digest[4] // 2 + 90:02x}{digest[5] // 2 + 100:02x}"
    accent2 = f"#{digest[6] // 2 + 120:02x}{digest[7] // 2 + 110:02x}{digest[8] // 2 + 80:02x}"
    fg = "#f4f6f8"
    return bg, accent1, accent2, fg


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def generate_cover_variations(
    prompt: str,
    layout: str,
    output_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    size: tuple[int, int] = (640, 400),
    variations: int = 3,
    seed: int = 42,
    export_svg: bool = True,
) -> dict[str, Any]:
    """Deterministically generate offline Pillow PNG + SVG vector cover variations."""
    clean_prompt = str(prompt or "").strip()
    if not clean_prompt:
        raise ValueError("prompt must be non-empty")
    clean_layout = str(layout or "editorial").strip().lower()
    if clean_layout not in SUPPORTED_COVER_LAYOUTS:
        raise ValueError(
            f"unsupported layout {layout!r}; expected one of {sorted(SUPPORTED_COVER_LAYOUTS)}"
        )
    out_dir = confine_path(output_dir, workspace_root, must_exist=False, allow_dir=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    w, h = max(128, int(size[0])), max(128, int(size[1]))
    count = max(1, min(12, int(variations)))

    slug = hashlib.sha256(f"{clean_prompt}|{clean_layout}".encode("utf-8")).hexdigest()[:10]
    font = ImageFont.load_default()
    generated: list[dict[str, Any]] = []

    for idx in range(count):
        bg, accent1, accent2, fg = _deterministic_palette(clean_prompt, idx, seed)
        img = Image.new("RGB", (w, h), bg)
        draw = ImageDraw.Draw(img)

        svg_shapes: list[str] = [f'<rect width="{w}" height="{h}" fill="{bg}"/>']
        if clean_layout == "split":
            mid = int(w * (0.42 + 0.06 * idx))
            draw.rectangle([0, 0, mid, h], fill=accent1)
            draw.ellipse([mid - 60, h // 4, mid + 90, h // 4 + 150], fill=accent2)
            svg_shapes.append(f'<rect x="0" y="0" width="{mid}" height="{h}" fill="{accent1}"/>')
            svg_shapes.append(
                f'<circle cx="{mid + 15}" cy="{h // 4 + 75}" r="75" fill="{accent2}"/>'
            )
        elif clean_layout == "poster":
            band_h = h // 3
            draw.rectangle([0, h - band_h, w, h], fill=accent1)
            pts = [(w // 6, h // 5), (w - w // 6, h // 3), (w // 2, h - band_h + 20)]
            draw.polygon(pts, fill=accent2)
            svg_shapes.append(
                f'<rect x="0" y="{h - band_h}" width="{w}" height="{band_h}" fill="{accent1}"/>'
            )
            pts_str = " ".join(f"{x},{y}" for x, y in pts)
            svg_shapes.append(f'<polygon points="{pts_str}" fill="{accent2}"/>')
        elif clean_layout == "grid":
            cols, rows = 4, 3
            cw, ch = w // cols, h // rows
            for r in range(rows):
                for c in range(cols):
                    if (r + c + idx) % 2 == 0:
                        color = accent1 if (r + idx) % 2 == 0 else accent2
                        x0, y0 = c * cw + 6, r * ch + 6
                        draw.rectangle([x0, y0, x0 + cw - 12, y0 + ch - 12], fill=color)
                        svg_shapes.append(
                            f'<rect x="{x0}" y="{y0}" width="{cw - 12}" height="{ch - 12}" fill="{color}"/>'
                        )
        elif clean_layout == "badge":
            rad = min(w, h) // 3
            cx, cy = w // 2, h // 2
            draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=accent1)
            inner = rad - 24
            draw.ellipse([cx - inner, cy - inner, cx + inner, cy + inner], outline=accent2, width=6)
            svg_shapes.append(f'<circle cx="{cx}" cy="{cy}" r="{rad}" fill="{accent1}"/>')
            svg_shapes.append(
                f'<circle cx="{cx}" cy="{cy}" r="{inner}" fill="none" stroke="{accent2}" stroke-width="6"/>'
            )
        elif clean_layout == "minimal":
            y_bar = h // 2 + (idx - 1) * 20
            draw.rectangle([40, y_bar, w - 40, y_bar + 8], fill=accent1)
            svg_shapes.append(
                f'<rect x="40" y="{y_bar}" width="{w - 80}" height="8" fill="{accent1}"/>'
            )
        else:  # editorial
            draw.rectangle([28, 28, w - 28, h - 28], outline=accent1, width=4)
            draw.rectangle([48, 48, 48 + w // 3, 72], fill=accent2)
            svg_shapes.append(
                f'<rect x="28" y="28" width="{w - 56}" height="{h - 56}" fill="none" stroke="{accent1}" stroke-width="4"/>'
            )
            svg_shapes.append(
                f'<rect x="48" y="48" width="{w // 3}" height="24" fill="{accent2}"/>'
            )

        title = clean_prompt[:64]
        subtitle = f"{clean_layout.upper()} | VAR {idx + 1}/{count} | SEED {seed}"
        draw.text((48, h // 2 - 18), title, fill=fg, font=font)
        draw.text((48, h // 2 + 10), subtitle, fill=accent2, font=font)

        png_path = out_dir / f"cover_{clean_layout}_{slug}_v{idx + 1}.png"
        img.save(png_path, format="PNG")
        entry: dict[str, Any] = {
            "variant": idx + 1,
            "png_path": str(png_path),
            "png_sha256": sha256_file(png_path),
            "size": [w, h],
            "palette": {"bg": bg, "accent1": accent1, "accent2": accent2, "fg": fg},
        }
        if export_svg:
            svg_path = out_dir / f"cover_{clean_layout}_{slug}_v{idx + 1}.svg"
            svg_text = (
                f'<?xml version="1.0" encoding="UTF-8"?>\n'
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
                + "\n".join(f"  {s}" for s in svg_shapes)
                + f'\n  <text x="48" y="{h // 2 - 4}" fill="{fg}" font-family="sans-serif" font-size="18">{_xml_escape(title)}</text>\n'
                + f'  <text x="48" y="{h // 2 + 20}" fill="{accent2}" font-family="sans-serif" font-size="12">{_xml_escape(subtitle)}</text>\n'
                + "</svg>\n"
            )
            svg_path.write_text(svg_text, encoding="utf-8")
            entry["svg_path"] = str(svg_path)
            entry["svg_sha256"] = sha256_file(svg_path)
        generated.append(entry)

    return {
        "prompt": clean_prompt,
        "layout": clean_layout,
        "seed": int(seed),
        "variations": generated,
        "provenance": {
            "ts": _utc_now_iso(),
            "tool": "pillow+svg",
            "license": "HPND",
            "offline": True,
            "why_plain": "Generated deterministic offline cover variations as PNG and editable SVG.",
        },
    }


def validate_comfyui_base(base_url: str = COMFYUI_DEFAULT_BASE) -> urllib.parse.ParseResult:
    """Enforce strict loopback HTTP validation for external ComfyUI server."""
    parsed = urllib.parse.urlparse(base_url)
    if parsed.scheme != "http" or (parsed.hostname or "").lower() not in LOOPBACK_HOSTS:
        raise PermissionError(f"ComfyUI connector refuses non-loopback/non-http URL: {base_url!r}")
    if parsed.port is None:
        raise PermissionError(f"ComfyUI connector requires an explicit port: {base_url!r}")
    return parsed


class ComfyUIConnector:
    """Demand-loaded ComfyUI connector (GPL-3.0 external HTTP :8188, VRAM-gated, fail-closed)."""

    LICENSE = "GPL-3.0"
    MODE = "external-http-loopback-only"

    def __init__(
        self,
        *,
        repo_path: str | os.PathLike[str] = COMFYUI_ROOT,
        base_url: str = COMFYUI_DEFAULT_BASE,
        offline_mode: bool = False,
        timeout_sec: float = 2.0,
    ):
        validate_comfyui_base(base_url)
        self.repo_path = Path(repo_path)
        self.base_url = base_url.rstrip("/")
        self.offline_mode = bool(offline_mode)
        self.timeout_sec = float(timeout_sec)

    def probe_health(self) -> dict[str, Any]:
        """Non-destructive loopback health probe; fails closed when offline."""
        if self.offline_mode:
            return {
                "reachable": False,
                "fail_closed": True,
                "reason": "offline_mode_enabled",
                "base_url": self.base_url,
                "repo_present": self.repo_path.is_dir(),
                "license": self.LICENSE,
            }
        url = f"{self.base_url}/system_stats"
        try:
            with _NO_PROXY_OPENER.open(url, timeout=self.timeout_sec) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                return {
                    "reachable": True,
                    "fail_closed": False,
                    "base_url": self.base_url,
                    "repo_present": self.repo_path.is_dir(),
                    "license": self.LICENSE,
                    "system_stats": body,
                }
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {
                "reachable": False,
                "fail_closed": True,
                "reason": f"unreachable:{type(exc).__name__}",
                "base_url": self.base_url,
                "repo_present": self.repo_path.is_dir(),
                "license": self.LICENSE,
            }

    def run_workflow(
        self,
        workflow_graph: dict[str, Any],
        *,
        min_free_mib: int = 8000,
        restore_incumbent: bool = True,
        evidence_dir: str | os.PathLike[str] | None = None,
    ) -> dict[str, Any]:
        """Demand-load ComfyUI workflow strictly inside vram_swap.exclusive_gpu_session; fail closed offline."""
        if not isinstance(workflow_graph, dict) or not workflow_graph:
            raise ValueError("workflow_graph must be a non-empty dict")
        health = self.probe_health()
        if not health["reachable"]:
            raise ComfyUIOfflineError(
                f"ComfyUI fail-closed ({health['reason']}) at {self.base_url}; GPU untouched."
            )
        with vram_swap.exclusive_gpu_session(
            "comfyui-workflow",
            min_free_mib=min_free_mib,
            restore_incumbent=restore_incumbent,
            evidence_dir=evidence_dir,
        ) as session:
            req = urllib.request.Request(
                f"{self.base_url}/prompt",
                data=json.dumps({"prompt": workflow_graph}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with _NO_PROXY_OPENER.open(req, timeout=max(5.0, self.timeout_sec)) as resp:
                res = json.loads(resp.read().decode("utf-8"))
            return {
                "status": "submitted",
                "base_url": self.base_url,
                "response": res,
                "voice_slice_preserved": bool(session.get("voice_slice_preserved", True)),
                "vram_session_target": session["target_model"],
                "license": self.LICENSE,
            }


class ShowtimeConnector:
    """MIT (1c13d77) local showtime presentation/showcase external adapter."""

    LICENSE = "MIT"
    PINNED_COMMIT = SHOWTIME_COMMIT

    def __init__(self, repo_path: str | os.PathLike[str] = SHOWTIME_ROOT):
        self.repo_path = Path(repo_path)

    def inspect_installation(self) -> dict[str, Any]:
        present = self.repo_path.is_dir()
        return {
            "tool": "showtime",
            "repo_path": str(self.repo_path),
            "present": present,
            "pinned_commit": self.PINNED_COMMIT,
            "license": self.LICENSE,
            "mode": "external-adapter",
        }

    def build_showcase_manifest(
        self,
        title: str,
        asset_paths: list[str | os.PathLike[str]],
        workspace_root: str | os.PathLike[str],
    ) -> dict[str, Any]:
        confined_assets = [str(confine_path(p, workspace_root, must_exist=True)) for p in asset_paths]
        return {
            "tool": "showtime",
            "pinned_commit": self.PINNED_COMMIT,
            "license": self.LICENSE,
            "title": str(title),
            "assets": confined_assets,
            "offline": True,
        }


class OpenMontageConnector:
    """AGPL-3.0 external-subprocess-only adapter for OpenMontage (NEVER bundled/imported)."""

    LICENSE = "AGPL-3.0"
    MODE = "external-subprocess-only-never-bundled"

    def __init__(self, repo_path: str | os.PathLike[str] = OPENMONTAGE_ROOT):
        self.repo_path = Path(repo_path)

    def inspect_installation(self) -> dict[str, Any]:
        return {
            "tool": "OpenMontage",
            "repo_path": str(self.repo_path),
            "present": self.repo_path.is_dir(),
            "license": self.LICENSE,
            "mode": self.MODE,
            "in_process_import_forbidden": True,
        }

    def build_subprocess_plan(
        self,
        brief_path: str | os.PathLike[str],
        output_dir: str | os.PathLike[str],
        workspace_root: str | os.PathLike[str],
    ) -> dict[str, Any]:
        brief = confine_path(brief_path, workspace_root, must_exist=True)
        out_dir = confine_path(output_dir, workspace_root, must_exist=False, allow_dir=True)
        return {
            "tool": "OpenMontage",
            "license": self.LICENSE,
            "isolation": self.MODE,
            "shell": False,
            "cwd": str(self.repo_path),
            "brief_path": str(brief),
            "output_dir": str(out_dir),
            "argv": ["node", str(self.repo_path / "cli.js"), "--brief", str(brief), "--out", str(out_dir)],
            "requires_approval_before_exec": True,
        }


__all__ = [
    "BLENDER_BIN",
    "BLENDER_REQUIRED_FLAGS",
    "CHARTER_SECTION",
    "COMFYUI_DEFAULT_BASE",
    "COMFYUI_ROOT",
    "ComfyUIConnector",
    "ComfyUIOfflineError",
    "DATA_CLASS_MAX",
    "DEFAULT_SUBPROCESS_TIMEOUT",
    "HANDSFREE_LEVEL",
    "OPENMONTAGE_ROOT",
    "OpenMontageConnector",
    "REGISTRY_ENTRY",
    "SHOWTIME_COMMIT",
    "SHOWTIME_ROOT",
    "SUPPORTED_CAD_EXPORT_EXTS",
    "SUPPORTED_COVER_LAYOUTS",
    "SUPPORTED_VIDEO_EXTS",
    "ShowtimeConnector",
    "UnsafeMediaPathError",
    "attach_captions_video",
    "blender_generate_scene",
    "blender_inspect_blend",
    "blender_render_scene",
    "cad_boolean_csg",
    "cad_create_solid",
    "cad_export_mesh",
    "cad_inspect_mesh",
    "cad_parametric_part",
    "confine_path",
    "cut_pauses_video",
    "find_blender_binary",
    "find_ffmpeg_binary",
    "generate_cover_variations",
    "generate_synthetic_video",
    "inspect_video",
    "render_poster_frame",
    "sha256_file",
    "trim_video",
    "validate_comfyui_base",
    "validate_workspace_root",
]

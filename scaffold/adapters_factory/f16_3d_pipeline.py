"""Focus 16 Wave 1 — Lane 3: Local 3D Pipeline (Mesh Validation, LOD, Rigging & Connectors).

Charter & governance metadata:
- CHARTER_SECTION = "HIVE-261..300"
- HANDSFREE_LEVEL = "H0"
- DATA_CLASS_MAX = "P1"
- REGISTRY_ENTRY = "scaffold.adapters_factory.f16_3d_pipeline"

Security & license boundaries:
- 100% offline local processing; zero network calls, zero auto-downloaded weights, $0 spend.
- Imports read-only from scaffold.adapters_factory.media_3d (SHA-256 pinned).
- Reuses path confinement from scaffold.adapters_factory.f15_photo_v2 (_confine_photo_path)
  so every read and write path enforces traversal, UNC/device, ADS, reserved Windows name,
  trailing dot/space, 8.3 short name, BiDi/zero-width, symlink/junction/reparse-point,
  hardlink (st_nlink > 1), and protected-asset (v4_governance.retention.is_protected) guards.
- TripoSR (MIT, pinned 107cefd): offline-only local weights precheck; executes inside a single
  vram_swap.exclusive_gpu_session with HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1, shell=False.
- SimFoundry (Apache-2.0, pinned 9e34ebe): offline installation inspection & strict manifest
  validation; zero network calls, shell=False.
- 4DAnyone (Apache-2.0 first-party code, pinned f7da3ae): third-party model/schema/dataset
  license constraints block execution unconditionally (ALLOW_4DANYONE_EXECUTION = False).
- Blender (GPL-3.0) is invoked only via media_3d._run_blender_script (shell=False, offline flags).
"""
from __future__ import annotations

import hmac
import io
import json
import math
import ntpath
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
from typing import Any, Callable
import urllib.parse
import uuid

from scaffold.adapters_factory.f15_photo_v2 import (
    PhotoV2Error,
    ProtectedPhotoError,
    _assert_not_hardlink_file,
    _confine_photo_path,
    _has_bidi_or_zero_width,
    _has_control_or_nul,
    _has_unc_or_device_prefix,
    _path_is_link,
    _reject_links_between,
    _safe_atomic_write_bytes,
    _safe_read_bytes,
)
from scaffold.adapters_factory.media_3d import (
    BLENDER_REQUIRED_FLAGS,
    UnsafeMediaPathError,
    _run_blender_script,
    find_blender_binary,
    manifold3d,
    np,
    sha256_file,
    trimesh,
    validate_workspace_root,
    vram_swap,
)
from scaffold.v4_governance.retention import is_protected

CHARTER_SECTION = "HIVE-261..300"
HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"
REGISTRY_ENTRY = "scaffold.adapters_factory.f16_3d_pipeline"

TRIPOSR_ROOT = Path(r"D:\External Tools\TripoSR")
TRIPOSR_LICENSE = "MIT"
TRIPOSR_PINNED_COMMIT = "107cefd"

SIMFOUNDRY_ROOT = Path(r"D:\External Tools\SimFoundry")
SIMFOUNDRY_LICENSE = "Apache-2.0"
SIMFOUNDRY_PINNED_COMMIT = "9e34ebe"

FOUR_D_ANYONE_ROOT = Path(r"D:\External Tools\4DAnyone")
FOUR_D_ANYONE_CODE_LICENSE = "Apache-2.0"
FOUR_D_ANYONE_PINNED_COMMIT = "f7da3ae"
ALLOW_4DANYONE_EXECUTION = False

VALID_RIG_PRESETS: tuple[str, ...] = ("biped", "quadruped", "prop_hinge", "turntable")
SUPPORTED_MESH_EXTS: tuple[str, ...] = (".stl", ".obj", ".glb", ".gltf", ".ply")
SUPPORTED_LOD_EXPORT_EXTS: tuple[str, ...] = (".stl", ".obj", ".glb", ".ply")
SUPPORTED_IMAGE_EXTS: tuple[str, ...] = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
TRIPOSR_WEIGHT_EXTS: frozenset[str] = frozenset({".safetensors"})
_BANNED_PICKLE_WEIGHT_EXTS: frozenset[str] = frozenset({".ckpt", ".pt", ".pth", ".bin", ".pkl"})

MAX_LOD_LEVELS = 5
MAX_MESH_FACES = 500_000
MAX_MESH_FILE_BYTES = 32 * 1024 * 1024
MAX_MANIFEST_DEPTH = 16
MAX_SIMFOUNDRY_OBJECTS = 128
DEFAULT_TRIPOSR_TIMEOUT_SEC = 300

_SHA256_LOWER_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_GLB_MAGIC = 0x46546C67
_GLB_CHUNK_JSON = 0x4E4F534A
_TRIPOSR_ENV_ALLOWLIST: tuple[str, ...] = (
    "PATH",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "HOME",
    "USERPROFILE",
)

_REMOTE_URI_RE = re.compile(
    r"(?:https?|ftps?|s3|gs|file|wss?|smb|davs?)://",
    re.IGNORECASE,
)

# Exact third-party license constraints from D:\External Tools\4DAnyone\docs\THIRD_PARTY_NOTICES.md
FOUR_D_ANYONE_LICENSE_BLOCK_REASONS: tuple[str, ...] = (
    "GVHMR: educational, research, and non-profit purposes only; commercial use prohibited and modifications must be open source.",
    "Sapiens2 Goliath/MHR70 schema: prohibited uses include surveillance, biometric processing, identification or re-identification, deepfakes or deceptive content (section 1(b)(vi)).",
    "SAM 3D Body: governed by the separate SAM License, not the root Apache-2.0 license.",
    "SMPL-X body models: require separate official license acquisition from upstream site.",
    "DNA-Rendering dataset: regressor training frames require a separate signed dataset agreement.",
)

# Normalized bone templates (x, y, z) in [0, 1]^3 relative to mesh bounds (Z-up Blender frame).
_RIG_TEMPLATES: dict[str, tuple[tuple[str, str | None, tuple[float, float, float], tuple[float, float, float]], ...]] = {
    "biped": (
        ("root", None, (0.5, 0.5, 0.0), (0.5, 0.5, 0.12)),
        ("pelvis", "root", (0.5, 0.5, 0.48), (0.5, 0.5, 0.56)),
        ("spine", "pelvis", (0.5, 0.5, 0.56), (0.5, 0.5, 0.68)),
        ("chest", "spine", (0.5, 0.5, 0.68), (0.5, 0.5, 0.80)),
        ("neck", "chest", (0.5, 0.5, 0.80), (0.5, 0.5, 0.86)),
        ("head", "neck", (0.5, 0.5, 0.86), (0.5, 0.5, 1.0)),
        ("shoulder_l", "chest", (0.55, 0.5, 0.78), (0.72, 0.5, 0.76)),
        ("arm_l", "shoulder_l", (0.72, 0.5, 0.76), (0.95, 0.5, 0.50)),
        ("shoulder_r", "chest", (0.45, 0.5, 0.78), (0.28, 0.5, 0.76)),
        ("arm_r", "shoulder_r", (0.28, 0.5, 0.76), (0.05, 0.5, 0.50)),
        ("thigh_l", "pelvis", (0.60, 0.5, 0.48), (0.60, 0.5, 0.25)),
        ("shin_l", "thigh_l", (0.60, 0.5, 0.25), (0.60, 0.5, 0.0)),
        ("thigh_r", "pelvis", (0.40, 0.5, 0.48), (0.40, 0.5, 0.25)),
        ("shin_r", "thigh_r", (0.40, 0.5, 0.25), (0.40, 0.5, 0.0)),
    ),
    "quadruped": (
        ("root", None, (0.5, 0.5, 0.0), (0.5, 0.5, 0.15)),
        ("pelvis", "root", (0.5, 0.25, 0.55), (0.5, 0.35, 0.60)),
        ("spine", "pelvis", (0.5, 0.35, 0.60), (0.5, 0.60, 0.62)),
        ("chest", "spine", (0.5, 0.60, 0.62), (0.5, 0.78, 0.64)),
        ("neck", "chest", (0.5, 0.78, 0.64), (0.5, 0.88, 0.80)),
        ("head", "neck", (0.5, 0.88, 0.80), (0.5, 1.0, 0.85)),
        ("front_leg_l", "chest", (0.68, 0.75, 0.55), (0.68, 0.75, 0.0)),
        ("front_leg_r", "chest", (0.32, 0.75, 0.55), (0.32, 0.75, 0.0)),
        ("hind_leg_l", "pelvis", (0.68, 0.25, 0.55), (0.68, 0.25, 0.0)),
        ("hind_leg_r", "pelvis", (0.32, 0.25, 0.55), (0.32, 0.25, 0.0)),
        ("tail", "pelvis", (0.5, 0.25, 0.58), (0.5, 0.0, 0.48)),
    ),
    "prop_hinge": (
        ("base", None, (0.5, 0.5, 0.0), (0.5, 0.5, 0.35)),
        ("hinge_pivot", "base", (0.0, 0.5, 0.5), (1.0, 0.5, 0.5)),
        ("leaf", "hinge_pivot", (0.5, 0.5, 0.5), (0.5, 0.5, 1.0)),
    ),
    "turntable": (
        ("base", None, (0.5, 0.5, 0.0), (0.5, 0.5, 0.10)),
        ("turntable_pivot", "base", (0.5, 0.5, 0.10), (0.5, 0.5, 0.50)),
        ("subject_anchor", "turntable_pivot", (0.5, 0.5, 0.50), (0.5, 0.5, 1.0)),
    ),
}

_BLENDER_LOD_SCRIPT = r"""
import json
import sys
import bpy

argv = sys.argv
idx = argv.index("--") + 1
in_path, out_path = argv[idx], argv[idx + 1]
with open(in_path, "r", encoding="utf-8") as fh:
    cfg = json.load(fh)

bpy.ops.wm.read_factory_settings(use_empty=True)
src = cfg["src_path"]
src_ext = cfg["src_ext"]
export_ext = cfg["export_ext"]

if src_ext == ".stl":
    bpy.ops.wm.stl_import(filepath=src)
else:
    raise ValueError(f"Unsupported input extension (only sanitized .stl allowed): {src_ext}")

meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
if not meshes:
    raise ValueError("No mesh objects imported")

bpy.ops.object.select_all(action="DESELECT")
for m in meshes:
    m.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1:
    bpy.ops.object.join()
base_obj = bpy.context.view_layer.objects.active

outputs = []
for lvl in cfg["levels"]:
    dup = base_obj.copy()
    dup.data = base_obj.data.copy()
    bpy.context.scene.collection.objects.link(dup)
    bpy.ops.object.select_all(action="DESELECT")
    dup.select_set(True)
    bpy.context.view_layer.objects.active = dup

    ratio = float(lvl["ratio"])
    if ratio < 1.0:
        mod = dup.modifiers.new(name="HiveDecimate", type="DECIMATE")
        mod.ratio = ratio
        bpy.ops.object.modifier_apply(modifier=mod.name)

    dst = lvl["out_path"]
    if export_ext == ".stl":
        bpy.ops.wm.stl_export(filepath=dst, export_selected_objects=True)
    elif export_ext == ".obj":
        bpy.ops.wm.obj_export(filepath=dst, export_selected_objects=True)
    elif export_ext == ".glb":
        bpy.ops.export_scene.gltf(filepath=dst, export_format="GLB", use_selection=True)
    elif export_ext == ".ply":
        bpy.ops.wm.ply_export(filepath=dst, export_selected_objects=True)
    else:
        raise ValueError(f"Unsupported export extension: {export_ext}")

    outputs.append({
        "level": int(lvl["level"]),
        "target_ratio": ratio,
        "path": dst,
        "vertices": len(dup.data.vertices),
        "faces": len(dup.data.polygons),
    })
    bpy.data.objects.remove(dup, do_unlink=True)

report = {
    "blender_version": bpy.app.version_string,
    "online_access": bool(bpy.app.online_access),
    "outputs": outputs,
}
with open(out_path, "w", encoding="utf-8") as fh:
    json.dump(report, fh, indent=2)
"""


class Pipeline3DError(ValueError):
    """Raised on invalid 3D pipeline inputs, corrupt meshes, unsafe paths, or bad manifests."""


class WeightsLicenseGateError(PermissionError):
    """Raised fail-closed when third-party model/schema/dataset licenses are not cleared."""


class OfflineWeightsMissingError(FileNotFoundError):
    """Raised fail-closed when required local offline model weights are absent."""


# ---------------------------------------------------------------------------
# Path confinement (reuses f15_photo_v2._confine_photo_path identically)
# ---------------------------------------------------------------------------

def _confine_3d_path(
    path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    must_exist: bool = False,
    allow_dir: bool = False,
    write: bool = False,
) -> Path:
    try:
        return _confine_photo_path(
            path,
            workspace_root,
            must_exist=must_exist,
            allow_dir=allow_dir,
            write=write,
        )
    except ProtectedPhotoError:
        raise
    except PhotoV2Error as exc:
        raise Pipeline3DError(str(exc)) from exc


def _validate_external_dir(path: str | os.PathLike[str], label: str) -> Path:
    if path is None:
        raise Pipeline3DError(f"{label} is required")
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw.strip():
        raise Pipeline3DError(f"empty {label} rejected")
    if _has_control_or_nul(raw) or _has_bidi_or_zero_width(raw):
        raise Pipeline3DError(f"control or BiDi character rejected in {label}: {raw!r}")
    if _has_unc_or_device_prefix(raw):
        raise Pipeline3DError(f"UNC/device {label} refused: {raw!r}")
    if is_protected(raw):
        raise ProtectedPhotoError(f"protected {label} refused: {raw!r}")
    norm_parts = raw.replace("\\", "/").split("/")
    if ".." in Path(raw).parts or ".." in norm_parts:
        raise Pipeline3DError(f"path traversal rejected in {label}: {raw!r}")
    candidate = Path(raw)
    if candidate.exists():
        try:
            _reject_links_between(candidate)
        except PhotoV2Error as exc:
            raise Pipeline3DError(str(exc)) from exc
        resolved = candidate.resolve(strict=True)
        if is_protected(str(resolved)):
            raise ProtectedPhotoError(f"protected {label} refused: {resolved}")
        return resolved
    return candidate


def _finite_number(val: Any, name: str, *, lo: float | None = None, hi: float | None = None, strict_lo: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise Pipeline3DError(f"{name} must be a finite number (booleans rejected)")
    num = float(val)
    if not math.isfinite(num):
        raise Pipeline3DError(f"{name} must be finite")
    if lo is not None:
        if strict_lo and num <= lo:
            raise Pipeline3DError(f"{name} must be > {lo}, got {num}")
        if not strict_lo and num < lo:
            raise Pipeline3DError(f"{name} must be >= {lo}, got {num}")
    if hi is not None and num > hi:
        raise Pipeline3DError(f"{name} must be <= {hi}, got {num}")
    return num


class _ConfinedDictResolver(trimesh.resolvers.Resolver):
    """Read-only trimesh Resolver backed strictly by pre-validated confined bytes."""

    def __init__(self, assets: dict[str, bytes]) -> None:
        self._assets = dict(assets)

    def get(self, key: str) -> bytes:
        if key in self._assets:
            return self._assets[key]
        raise Pipeline3DError(f"unvalidated or missing mesh sidecar URI refused: {key!r}")

    def write(self, name: str, data: Any) -> None:
        raise Pipeline3DError("writes via mesh resolver are prohibited")

    def namespaced(self, namespace: str) -> "_ConfinedDictResolver":
        raise Pipeline3DError(f"namespaced mesh resolver access refused: {namespace!r}")

    def keys(self):
        return self._assets.keys()


def _assert_mesh_file_size_ok(path: Path) -> None:
    try:
        st = os.lstat(path)
    except OSError as exc:
        raise Pipeline3DError(f"cannot stat mesh file {path.name}: {exc}") from exc
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        raise Pipeline3DError(f"expected regular non-symlink file: {path}")
    if st.st_size > MAX_MESH_FILE_BYTES:
        raise Pipeline3DError(f"mesh file exceeds {MAX_MESH_FILE_BYTES} byte limit")


def _validate_safe_relative_ref(raw: Any, label: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise Pipeline3DError(f"{label} must be a non-empty string")
    if _has_control_or_nul(raw) or _has_bidi_or_zero_width(raw):
        raise Pipeline3DError(f"{label} contains invalid characters")
    if _has_unc_or_device_prefix(raw):
        raise Pipeline3DError(f"{label} UNC/device path refused")
    unquoted = urllib.parse.unquote(raw)
    for variant in (raw, unquoted):
        if _has_control_or_nul(variant) or _has_bidi_or_zero_width(variant):
            raise Pipeline3DError(f"{label} contains invalid characters")
        if _has_unc_or_device_prefix(variant):
            raise Pipeline3DError(f"{label} UNC/device path refused")
        if _REMOTE_URI_RE.search(variant):
            raise Pipeline3DError(f"{label} URL scheme refused")
        parts = urllib.parse.urlsplit(variant)
        if parts.scheme or parts.netloc or parts.query or parts.fragment:
            raise Pipeline3DError(f"{label} URL scheme or query/fragment refused")
        if ":" in variant:
            raise Pipeline3DError(f"{label} drive/scheme/ADS colon refused")
        if variant.startswith(("/", "\\")):
            raise Pipeline3DError(f"{label} absolute path refused")
        if Path(variant).is_absolute() or ntpath.isabs(variant) or ntpath.splitdrive(variant)[0]:
            raise Pipeline3DError(f"{label} absolute path refused")
        if ".." in variant.replace("\\", "/").split("/"):
            raise Pipeline3DError(f"{label} traversal rejected")
    return unquoted


def _build_confined_gltf_resolver(
    header: Any,
    parent_dir: Path,
    workspace_root: Path,
) -> _ConfinedDictResolver:
    if not isinstance(header, dict):
        raise Pipeline3DError("glTF header must be a JSON object")

    assets: dict[str, bytes] = {}
    cached_by_path: dict[Path, bytes] = {}
    for section in ("buffers", "images"):
        entries = header.get(section)
        if entries is None:
            continue
        if not isinstance(entries, list):
            raise Pipeline3DError(f"glTF {section} must be a list")
        for idx, item in enumerate(entries):
            if not isinstance(item, dict):
                raise Pipeline3DError(f"glTF {section}[{idx}] must be an object")
            if "uri" not in item or item["uri"] is None:
                continue
            uri = item["uri"]
            if not isinstance(uri, str) or not uri.strip():
                raise Pipeline3DError(f"glTF {section}[{idx}].uri must be a non-empty string")
            if uri.lower().startswith("data:"):
                if "\x00" in uri:
                    raise Pipeline3DError(f"glTF {section}[{idx}].uri contains NUL byte")
                if len(uri) > MAX_MESH_FILE_BYTES or len(uri.encode("utf-8")) > MAX_MESH_FILE_BYTES:
                    raise Pipeline3DError(f"mesh file exceeds {MAX_MESH_FILE_BYTES} byte limit")
                continue
            if "base64," in uri.lower():
                raise Pipeline3DError(f"glTF {section}[{idx}].uri unexpected base64 marker in non-data URI")
            rel_unquoted = _validate_safe_relative_ref(uri, f"glTF {section}[{idx}].uri")
            resolved_rel = parent_dir / Path(rel_unquoted)
            sidecar_p = _confine_3d_path(
                resolved_rel,
                workspace_root,
                must_exist=True,
                allow_dir=False,
                write=False,
            )
            if sidecar_p in cached_by_path:
                assets[uri] = cached_by_path[sidecar_p]
                continue
            _assert_mesh_file_size_ok(sidecar_p)
            sidecar_bytes = _safe_read_bytes(sidecar_p)
            if len(sidecar_bytes) > MAX_MESH_FILE_BYTES:
                raise Pipeline3DError(f"mesh file exceeds {MAX_MESH_FILE_BYTES} byte limit")
            cached_by_path[sidecar_p] = sidecar_bytes
            assets[uri] = sidecar_bytes

    return _ConfinedDictResolver(assets)


def _extract_glb_json_header(raw_bytes: bytes) -> dict[str, Any]:
    if len(raw_bytes) < 20:
        raise Pipeline3DError("invalid GLB file: truncated header")
    magic, version, total_length, chunk_length, chunk_type = struct.unpack_from("<5I", raw_bytes, 0)
    if magic != _GLB_MAGIC:
        raise Pipeline3DError("invalid GLB file: bad magic header")
    if version != 2:
        raise Pipeline3DError(f"unsupported GLB version: {version}")
    if chunk_type != _GLB_CHUNK_JSON:
        raise Pipeline3DError("invalid GLB file: first chunk is not JSON")
    if total_length > len(raw_bytes) or 20 + chunk_length > len(raw_bytes):
        raise Pipeline3DError("invalid GLB file: JSON chunk exceeds file bounds")
    json_slice = raw_bytes[20 : 20 + chunk_length]
    try:
        header = json.loads(json_slice.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise Pipeline3DError(f"invalid GLB JSON header: {exc}") from exc
    if not isinstance(header, dict):
        raise Pipeline3DError("invalid GLB JSON header: expected object")
    return header


def _strip_obj_material_directives(raw_bytes: bytes) -> bytes:
    text = raw_bytes.decode("utf-8", errors="replace")
    kept: list[str] = []
    for line in text.splitlines():
        head = line.lstrip().split(None, 1)
        if head and head[0].lower() in ("mtllib", "usemtl"):
            continue
        kept.append(line)
    return ("\n".join(kept) + ("\n" if kept else "")).encode("utf-8")


def _load_confined_mesh(path: Path, workspace_root: Path | None = None) -> trimesh.Trimesh:
    ext = path.suffix.lower()
    if ext not in SUPPORTED_MESH_EXTS:
        raise Pipeline3DError(
            f"unsupported mesh extension {ext!r}; supported: {list(SUPPORTED_MESH_EXTS)}"
        )
    try:
        _assert_mesh_file_size_ok(path)
        raw_bytes = _safe_read_bytes(path)
        if len(raw_bytes) > MAX_MESH_FILE_BYTES:
            raise Pipeline3DError(f"mesh file exceeds {MAX_MESH_FILE_BYTES} byte limit")

        if ext == ".gltf":
            if workspace_root is None:
                raise Pipeline3DError("workspace_root is required for glTF sidecar confinement")
            try:
                header = json.loads(raw_bytes.decode("utf-8"))
            except (UnicodeDecodeError, ValueError, RecursionError) as exc:
                raise Pipeline3DError(f"invalid glTF JSON in {path.name}: {exc}") from exc
            resolver = _build_confined_gltf_resolver(header, path.parent, workspace_root)
            loaded = trimesh.load(
                io.BytesIO(raw_bytes),
                file_type="gltf",
                resolver=resolver,
                force="mesh",
                process=True,
                skip_materials=True,
            )
        elif ext == ".glb":
            if workspace_root is None:
                raise Pipeline3DError("workspace_root is required for GLB sidecar confinement")
            header = _extract_glb_json_header(raw_bytes)
            resolver = _build_confined_gltf_resolver(header, path.parent, workspace_root)
            loaded = trimesh.load(
                io.BytesIO(raw_bytes),
                file_type="glb",
                resolver=resolver,
                force="mesh",
                process=True,
                skip_materials=True,
            )
        elif ext == ".obj":
            sanitized_bytes = _strip_obj_material_directives(raw_bytes)
            loaded = trimesh.load(
                io.BytesIO(sanitized_bytes),
                file_type="obj",
                resolver=_ConfinedDictResolver({}),
                force="mesh",
                process=True,
                skip_materials=True,
            )
        else:
            loaded = trimesh.load(
                io.BytesIO(raw_bytes),
                file_type=ext.lstrip("."),
                resolver=_ConfinedDictResolver({}),
                force="mesh",
                process=True,
            )
    except (Pipeline3DError, ProtectedPhotoError):
        raise
    except PhotoV2Error as exc:
        raise Pipeline3DError(str(exc)) from exc
    except Exception as exc:
        raise Pipeline3DError(f"failed to load mesh {path.name}: {exc}") from exc

    if not isinstance(loaded, trimesh.Trimesh):
        raise Pipeline3DError(f"loaded asset is not a triangle mesh: {type(loaded).__name__}")
    face_count = len(loaded.faces)
    if face_count <= 0 or len(loaded.vertices) <= 0:
        raise Pipeline3DError(f"mesh is empty: {path.name}")
    if face_count > MAX_MESH_FACES:
        raise Pipeline3DError(
            f"mesh face count {face_count} exceeds MAX_MESH_FACES ({MAX_MESH_FACES})"
        )
    return loaded


def _export_mesh_bytes(mesh: trimesh.Trimesh, export_ext: str) -> bytes:
    file_type = export_ext.lstrip(".")
    exported = mesh.export(file_type=file_type)
    if isinstance(exported, bytes):
        return exported
    if isinstance(exported, str):
        return exported.encode("utf-8")
    raise Pipeline3DError(f"unexpected trimesh export payload type: {type(exported).__name__}")


# ---------------------------------------------------------------------------
# Mesh validation
# ---------------------------------------------------------------------------

def validate_mesh_watertight(
    src_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Validate mesh watertightness, winding, degeneracy, bounds, and manifold3d construction."""
    p = _confine_3d_path(src_path, workspace_root, must_exist=True, allow_dir=False, write=False)
    root = validate_workspace_root(workspace_root)
    if p.suffix.lower() not in SUPPORTED_MESH_EXTS:
        raise Pipeline3DError(
            f"unsupported mesh extension {p.suffix.lower()!r}; supported: {list(SUPPORTED_MESH_EXTS)}"
        )
    _assert_mesh_file_size_ok(p)
    digest = sha256_file(p)
    mesh = _load_confined_mesh(p, root)

    is_watertight = bool(mesh.is_watertight)
    is_winding_consistent = bool(mesh.is_winding_consistent)
    euler_number = int(mesh.euler_number)
    degenerate_faces = int(np.count_nonzero(np.asarray(mesh.area_faces, dtype=np.float64) <= 1e-12))

    volume: float | None = None
    if is_watertight:
        try:
            raw_vol = float(mesh.volume)
            if math.isfinite(raw_vol) and raw_vol > 0.0:
                volume = raw_vol
        except (ValueError, RuntimeError):
            volume = None

    manifold_valid = False
    manifold_status = "empty"
    if len(mesh.vertices) > 0 and len(mesh.faces) > 0:
        try:
            m_mesh = manifold3d.Mesh(
                vert_properties=np.ascontiguousarray(mesh.vertices, dtype=np.float32),
                tri_verts=np.ascontiguousarray(mesh.faces, dtype=np.uint32),
            )
            mf = manifold3d.Manifold(m_mesh)
            status = mf.status()
            manifold_status = str(status)
            manifold_valid = bool(status == manifold3d.Error.NoError and not mf.is_empty())
        except Exception as exc:
            manifold_valid = False
            manifold_status = str(exc)

    return {
        "ok": True,
        "path": str(p),
        "sha256": digest,
        "vertices": int(len(mesh.vertices)),
        "faces": int(len(mesh.faces)),
        "is_watertight": is_watertight,
        "is_winding_consistent": is_winding_consistent,
        "euler_number": euler_number,
        "degenerate_faces": degenerate_faces,
        "volume": volume,
        "bounds": [[float(v) for v in row] for row in np.asarray(mesh.bounds, dtype=np.float64).tolist()],
        "extents": [float(v) for v in np.asarray(mesh.extents, dtype=np.float64).tolist()],
        "manifold_valid": manifold_valid,
        "manifold_status": manifold_status,
    }


# ---------------------------------------------------------------------------
# Deterministic offline LOD chain generation
# ---------------------------------------------------------------------------

def _validate_lod_ratios(ratios: list[float] | tuple[float, ...] | None) -> list[float]:
    if ratios is None:
        return [1.0, 0.5, 0.25]
    if not isinstance(ratios, (list, tuple)):
        raise Pipeline3DError("ratios must be a list of floats in (0.05, 1.0]")
    if not (1 <= len(ratios) <= MAX_LOD_LEVELS):
        raise Pipeline3DError(f"ratios must contain 1..{MAX_LOD_LEVELS} entries, got {len(ratios)}")
    return [
        _finite_number(val, f"ratios[{idx}]", lo=0.05, hi=1.0, strict_lo=True)
        for idx, val in enumerate(ratios)
    ]


def _voxel_cluster_at_resolution(
    verts: np.ndarray,
    faces: np.ndarray,
    bmin: np.ndarray,
    extent: float,
    grid_n: int,
) -> trimesh.Trimesh | None:
    cell_size = extent / float(grid_n)
    coords = np.floor((verts - bmin) / cell_size).astype(np.int64)
    coords = np.clip(coords, 0, grid_n)

    _, inverse = np.unique(coords, axis=0, return_inverse=True)
    n_clusters = int(inverse.max()) + 1
    new_verts = np.zeros((n_clusters, 3), dtype=np.float64)
    counts = np.zeros(n_clusters, dtype=np.int64)
    np.add.at(new_verts, inverse, verts)
    np.add.at(counts, inverse, 1)
    new_verts /= counts[:, None]

    remapped = inverse[faces]
    valid_mask = (
        (remapped[:, 0] != remapped[:, 1])
        & (remapped[:, 1] != remapped[:, 2])
        & (remapped[:, 0] != remapped[:, 2])
    )
    remapped = remapped[valid_mask]
    if len(remapped) == 0:
        return None

    sorted_tri = np.sort(remapped, axis=1)
    _, first_idx = np.unique(sorted_tri, axis=0, return_index=True)
    first_idx.sort()
    remapped = remapped[first_idx]

    used_ids, reindexed = np.unique(remapped.reshape(-1), return_inverse=True)
    compact_verts = new_verts[used_ids]
    compact_faces = reindexed.reshape(-1, 3)
    return trimesh.Trimesh(vertices=compact_verts, faces=compact_faces, process=False)


def _voxel_cluster_decimate(mesh: trimesh.Trimesh, target_faces: int) -> trimesh.Trimesh:
    """Deterministic pure-numpy spatial voxel/grid vertex-clustering decimation."""
    orig_faces = len(mesh.faces)
    if target_faces >= orig_faces or orig_faces <= 1:
        return mesh.copy()

    verts = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    bmin = verts.min(axis=0)
    bmax = verts.max(axis=0)
    extent = float(np.max(bmax - bmin))
    if not math.isfinite(extent) or extent <= 1e-12:
        return mesh.copy()

    lo = 1
    hi = min(512, max(8, int(math.ceil(len(verts) ** 0.5)) * 4))
    best_under: trimesh.Trimesh | None = None
    smallest_nonempty: trimesh.Trimesh | None = None

    while lo <= hi:
        mid = (lo + hi) // 2
        cand = _voxel_cluster_at_resolution(verts, faces, bmin, extent, mid)
        if cand is None or len(cand.faces) == 0:
            lo = mid + 1
            continue
        if smallest_nonempty is None or len(cand.faces) < len(smallest_nonempty.faces):
            smallest_nonempty = cand
        if len(cand.faces) <= target_faces:
            best_under = cand
            lo = mid + 1
        else:
            hi = mid - 1

    if best_under is not None:
        return best_under
    if smallest_nonempty is not None and len(smallest_nonempty.faces) <= orig_faces:
        return smallest_nonempty
    return mesh.copy()


def _decimate_mesh_deterministic(mesh: trimesh.Trimesh, ratio: float) -> tuple[trimesh.Trimesh, str]:
    orig_faces = len(mesh.faces)
    if ratio >= 1.0:
        return mesh.copy(), "identity"
    target_faces = max(4, int(round(orig_faces * ratio)))
    if target_faces >= orig_faces:
        return mesh.copy(), "identity"

    if hasattr(mesh, "simplify_quadric_decimation"):
        try:
            simplified = mesh.simplify_quadric_decimation(face_count=target_faces)
            if (
                isinstance(simplified, trimesh.Trimesh)
                and 0 < len(simplified.faces) <= orig_faces
                and len(simplified.vertices) > 0
            ):
                return simplified, "quadric_decimation"
        except (ImportError, ModuleNotFoundError, ValueError, RuntimeError, TypeError, AttributeError):
            pass

    return _voxel_cluster_decimate(mesh, target_faces), "voxel_cluster_numpy"


def _stage_sanitized_stl_for_blender(
    mesh: trimesh.Trimesh,
    dst_dir_p: Path,
    root: Path,
) -> Path:
    """Export an already-loaded geometry-only Trimesh to a confined temporary STL for Blender."""
    staged_in = _confine_3d_path(
        dst_dir_p / f"_blender_sanitized_in_{uuid.uuid4().hex[:8]}.stl",
        root,
        must_exist=False,
        allow_dir=False,
        write=True,
    )
    stl_bytes = _export_mesh_bytes(mesh, ".stl")
    try:
        _safe_atomic_write_bytes(staged_in, stl_bytes, root)
    except PhotoV2Error as exc:
        raise Pipeline3DError(str(exc)) from exc
    return staged_in


def generate_lod_chain(
    src_path: str | os.PathLike[str],
    dst_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    ratios: list[float] | None = None,
    export_ext: str = ".stl",
    use_blender: bool = False,
    blender_bin: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Generate a deterministic offline LOD mesh chain without mutating the source file."""
    if not isinstance(use_blender, bool):
        raise Pipeline3DError("use_blender must be a boolean")
    validated_ratios = _validate_lod_ratios(ratios)
    if not isinstance(export_ext, str):
        raise Pipeline3DError("export_ext must be a string")
    ext_norm = export_ext.strip().lower()
    if ext_norm not in SUPPORTED_LOD_EXPORT_EXTS:
        raise Pipeline3DError(
            f"unsupported export_ext {export_ext!r}; allowed: {list(SUPPORTED_LOD_EXPORT_EXTS)}"
        )

    root = validate_workspace_root(workspace_root)
    src_p = _confine_3d_path(src_path, root, must_exist=True, allow_dir=False, write=False)
    dst_dir_p = _confine_3d_path(dst_dir, root, must_exist=False, allow_dir=True, write=True)
    if dst_dir_p.exists() and not dst_dir_p.is_dir():
        raise Pipeline3DError(f"dst_dir is not a directory: {dst_dir_p}")

    _assert_mesh_file_size_ok(src_p)
    source_sha256_before = sha256_file(src_p)
    mesh = _load_confined_mesh(src_p, root)

    dst_dir_p.mkdir(parents=True, exist_ok=True)
    try:
        _reject_links_between(dst_dir_p, stop_at=root)
    except PhotoV2Error as exc:
        raise Pipeline3DError(str(exc)) from exc

    levels: list[dict[str, Any]] = []
    methods_used: list[str] = []

    if use_blender:
        planned = []
        for idx, ratio in enumerate(validated_ratios):
            out_p = _confine_3d_path(
                dst_dir_p / f"{src_p.stem}_lod{idx}{ext_norm}",
                root,
                must_exist=False,
                allow_dir=False,
                write=True,
            )
            planned.append({"level": idx, "ratio": ratio, "out_path": str(out_p)})

        staged_in = _stage_sanitized_stl_for_blender(mesh, dst_dir_p, root)
        try:
            report = _run_blender_script(
                _BLENDER_LOD_SCRIPT,
                {
                    "src_path": str(staged_in),
                    "src_ext": ".stl",
                    "export_ext": ext_norm,
                    "levels": planned,
                },
                blender_bin=blender_bin,
            )
        finally:
            staged_in.unlink(missing_ok=True)
        for item in report.get("outputs", []):
            out_p = _confine_3d_path(
                item["path"],
                root,
                must_exist=True,
                allow_dir=False,
                write=False,
            )
            levels.append({
                "level": int(item["level"]),
                "target_ratio": float(item["target_ratio"]),
                "path": str(out_p),
                "faces": int(item["faces"]),
                "vertices": int(item["vertices"]),
                "sha256": sha256_file(out_p),
            })
        methods_used.append("blender_decimate")
    else:
        for idx, ratio in enumerate(validated_ratios):
            out_p = _confine_3d_path(
                dst_dir_p / f"{src_p.stem}_lod{idx}{ext_norm}",
                root,
                must_exist=False,
                allow_dir=False,
                write=True,
            )
            lod_mesh, method = _decimate_mesh_deterministic(mesh, ratio)
            if method not in methods_used:
                methods_used.append(method)
            data_bytes = _export_mesh_bytes(lod_mesh, ext_norm)
            try:
                _safe_atomic_write_bytes(out_p, data_bytes, root)
            except PhotoV2Error as exc:
                raise Pipeline3DError(str(exc)) from exc
            levels.append({
                "level": idx,
                "target_ratio": ratio,
                "path": str(out_p),
                "faces": int(len(lod_mesh.faces)),
                "vertices": int(len(lod_mesh.vertices)),
                "sha256": sha256_file(out_p),
            })

    source_sha256_after = sha256_file(src_p)
    if source_sha256_after != source_sha256_before:
        raise RuntimeError(
            f"source immutability violated during generate_lod_chain: {source_sha256_before} != {source_sha256_after}"
        )

    return {
        "ok": True,
        "source_path": str(src_p),
        "source_sha256": source_sha256_before,
        "source_unchanged": True,
        "export_ext": ext_norm,
        "decimation_methods": methods_used,
        "levels": levels,
    }


# ---------------------------------------------------------------------------
# Deterministic rigging plan builder
# ---------------------------------------------------------------------------

def build_rig_plan(
    mesh_path: str | os.PathLike[str],
    rig_preset: str,
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Compute a normalized bone/joint hierarchy scaled to mesh bounds plus Blender CLI preview."""
    if not isinstance(rig_preset, str) or rig_preset not in VALID_RIG_PRESETS:
        raise Pipeline3DError(
            f"invalid rig_preset {rig_preset!r}; valid presets: {list(VALID_RIG_PRESETS)}"
        )

    p = _confine_3d_path(mesh_path, workspace_root, must_exist=True, allow_dir=False, write=False)
    root = validate_workspace_root(workspace_root)
    _assert_mesh_file_size_ok(p)
    digest = sha256_file(p)
    mesh = _load_confined_mesh(p, root)

    bounds = np.asarray(mesh.bounds, dtype=np.float64)
    bmin = bounds[0]
    bmax = bounds[1]
    extents = bmax - bmin

    def _scale_pt(norm_pt: tuple[float, float, float]) -> list[float]:
        return [
            round(float(bmin[i] + norm_pt[i] * extents[i]), 6)
            for i in range(3)
        ]

    bones: list[dict[str, Any]] = []
    for name, parent, head_norm, tail_norm in _RIG_TEMPLATES[rig_preset]:
        bones.append({
            "name": name,
            "parent": parent,
            "head": _scale_pt(head_norm),
            "tail": _scale_pt(tail_norm),
        })

    blender_available = False
    blender_exe = "blender"
    try:
        blender_exe = str(find_blender_binary())
        blender_available = True
    except FileNotFoundError:
        blender_available = False

    preview_cmd = [
        blender_exe,
        *BLENDER_REQUIRED_FLAGS,
        "--python-exit-code",
        "1",
        "--python",
        "<rig_apply_script.py>",
        "--",
        str(p),
        rig_preset,
    ]

    return {
        "ok": True,
        "mesh_path": str(p),
        "source_sha256": digest,
        "rig_preset": rig_preset,
        "bounds": [[float(v) for v in row] for row in bounds.tolist()],
        "extents": [float(v) for v in extents.tolist()],
        "bone_count": len(bones),
        "bones": bones,
        "blender_available": blender_available,
        "blender_command_preview": preview_cmd,
        "executed": False,
    }


# ---------------------------------------------------------------------------
# External connectors (TripoSR, SimFoundry, 4DAnyone)
# ---------------------------------------------------------------------------

def _scan_exact_weight_files(models_dir: Path) -> list[str]:
    if not models_dir.exists() or not models_dir.is_dir():
        return []
    found: list[str] = []
    for entry in sorted(models_dir.iterdir(), key=lambda x: x.name.lower()):
        if entry.suffix.lower() not in TRIPOSR_WEIGHT_EXTS:
            continue
        if _path_is_link(entry):
            continue
        try:
            st = os.lstat(entry)
        except OSError:
            continue
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            continue
        if st.st_nlink > 1:
            continue
        found.append(entry.name)
    return found


def _scan_banned_pickle_weight_files(models_dir: Path) -> list[str]:
    if not models_dir.exists() or not models_dir.is_dir():
        return []
    found: list[str] = []
    for entry in sorted(models_dir.iterdir(), key=lambda x: x.name.lower()):
        if entry.suffix.lower() not in _BANNED_PICKLE_WEIGHT_EXTS:
            continue
        if _path_is_link(entry):
            continue
        try:
            st = os.lstat(entry)
        except OSError:
            continue
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            continue
        found.append(entry.name)
    return found


class TripoSRConnector:
    """Offline-only connector for TripoSR (MIT, pinned 107cefd)."""

    def __init__(self, root: Path = TRIPOSR_ROOT) -> None:
        self.root = Path(root)

    def _resolve_models_dir(self, models_dir: str | os.PathLike[str] | None) -> Path:
        if models_dir is None:
            return self.root / "tsr" / "models"
        return _validate_external_dir(models_dir, "models_dir")

    def inspect_installation(self, models_dir: str | os.PathLike[str] | None = None) -> dict[str, Any]:
        root_exists = self.root.is_dir()
        run_py_present = (self.root / "run.py").is_file()
        license_present = (self.root / "LICENSE").is_file()
        search_dir = self._resolve_models_dir(models_dir)
        weight_files = _scan_exact_weight_files(search_dir)
        banned_weight_files = _scan_banned_pickle_weight_files(search_dir)
        weights_present = bool(weight_files)
        return {
            "available": bool(root_exists and run_py_present and weights_present and not banned_weight_files),
            "root": str(self.root),
            "root_exists": root_exists,
            "run_py_present": run_py_present,
            "license_present": license_present,
            "license": TRIPOSR_LICENSE,
            "pinned_commit": TRIPOSR_PINNED_COMMIT,
            "models_dir": str(search_dir),
            "weights_present": weights_present,
            "weight_files": weight_files,
            "banned_weight_files": banned_weight_files,
            "auto_download": False,
            "shell": False,
        }

    def reconstruct(
        self,
        image_path: str | os.PathLike[str],
        output_dir: str | os.PathLike[str],
        workspace_root: str | os.PathLike[str],
        *,
        models_dir: str | os.PathLike[str] | None = None,
        expected_sha256: str | None = None,
        runner: Callable[..., Any] | None = None,
        timeout: int = DEFAULT_TRIPOSR_TIMEOUT_SEC,
    ) -> dict[str, Any]:
        root = validate_workspace_root(workspace_root)
        img_p = _confine_3d_path(image_path, root, must_exist=True, allow_dir=False, write=False)
        if img_p.suffix.lower() not in SUPPORTED_IMAGE_EXTS:
            raise Pipeline3DError(
                f"unsupported image extension {img_p.suffix!r}; allowed: {list(SUPPORTED_IMAGE_EXTS)}"
            )
        out_p = _confine_3d_path(output_dir, root, must_exist=False, allow_dir=True, write=True)
        if out_p.exists() and not out_p.is_dir():
            raise Pipeline3DError(f"output_dir is not a directory: {out_p}")

        status = self.inspect_installation(models_dir=models_dir)
        if status["banned_weight_files"]:
            raise WeightsLicenseGateError(
                f"pickle weight formats {status['banned_weight_files']} are banned under AGENTS.md; "
                "only .safetensors with pinned SHA-256 is permitted"
            )
        if not status["weights_present"]:
            raise OfflineWeightsMissingError(
                f"TripoSR offline .safetensors weights missing in {status['models_dir']}; auto-download is disabled"
            )

        if not isinstance(expected_sha256, str) or not _SHA256_LOWER_HEX_RE.fullmatch(expected_sha256):
            raise Pipeline3DError(
                "expected_sha256 must be a 64-character lowercase hex SHA-256 digest"
            )

        confined_models_dir = Path(status["models_dir"])
        if len(status["weight_files"]) != 1:
            raise Pipeline3DError(
                f"expected exactly 1 .safetensors weight file in {confined_models_dir}, "
                f"found {len(status['weight_files'])}: {status['weight_files']}"
            )
        weight_file = confined_models_dir / status["weight_files"][0]
        try:
            _reject_links_between(weight_file)
            _assert_not_hardlink_file(weight_file)
        except PhotoV2Error as exc:
            raise Pipeline3DError(str(exc)) from exc
        actual_weight_sha256 = sha256_file(weight_file)
        if not hmac.compare_digest(actual_weight_sha256, expected_sha256):
            raise WeightsLicenseGateError(
                f"TripoSR weight SHA-256 mismatch for {weight_file.name}"
            )

        if runner is None and not (status["root_exists"] and status["run_py_present"]):
            raise OfflineWeightsMissingError(
                f"TripoSR installation incomplete at {self.root} (run.py missing)"
            )

        out_p.mkdir(parents=True, exist_ok=True)
        try:
            _reject_links_between(out_p, stop_at=root)
        except PhotoV2Error as exc:
            raise Pipeline3DError(str(exc)) from exc

        image_sha_before = sha256_file(img_p)

        env: dict[str, str] = {}
        for key in _TRIPOSR_ENV_ALLOWLIST:
            val = os.environ.get(key)
            if val is not None:
                env[key] = val
        env["HF_HUB_OFFLINE"] = "1"
        env["TRANSFORMERS_OFFLINE"] = "1"
        env["TORCH_HOME"] = str(confined_models_dir)
        env["U2NET_HOME"] = str(confined_models_dir)
        env["HF_HOME"] = str(confined_models_dir)

        venv_py = self.root / ".venv" / "Scripts" / "python.exe"
        py_exe = str(venv_py) if venv_py.is_file() else sys.executable
        cmd = [
            py_exe,
            str(self.root / "run.py"),
            str(img_p),
            "--no-remove-bg",
            "--output-dir",
            str(out_p),
            "--pretrained-model-name-or-path",
            str(confined_models_dir),
        ]

        invoke = runner if runner is not None else subprocess.run
        with vram_swap.exclusive_gpu_session("triposr-reconstruct"):
            proc = invoke(
                cmd,
                env=env,
                shell=False,
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout,
            )

        rc = getattr(proc, "returncode", None)
        if rc != 0:
            stderr_tail = str(getattr(proc, "stderr", "") or "")[-800:]
            raise Pipeline3DError(f"TripoSR reconstruction failed (rc={rc}): {stderr_tail}")

        image_sha_after = sha256_file(img_p)
        if image_sha_after != image_sha_before:
            raise RuntimeError(
                f"source immutability violated during TripoSR reconstruct: {image_sha_before} != {image_sha_after}"
            )

        return {
            "ok": True,
            "image_path": str(img_p),
            "image_sha256": image_sha_before,
            "source_unchanged": True,
            "output_dir": str(out_p),
            "models_dir": status["models_dir"],
            "weight_files": status["weight_files"],
            "weight_sha256": actual_weight_sha256,
            "license": TRIPOSR_LICENSE,
            "pinned_commit": TRIPOSR_PINNED_COMMIT,
            "auto_download": False,
            "shell": False,
            "env_offline": {
                "HF_HUB_OFFLINE": env["HF_HUB_OFFLINE"],
                "TRANSFORMERS_OFFLINE": env["TRANSFORMERS_OFFLINE"],
                "TORCH_HOME": env["TORCH_HOME"],
                "U2NET_HOME": env["U2NET_HOME"],
            },
            "vram_session": "triposr-reconstruct",
            "returncode": rc,
        }


def _scan_no_remote_uris(root_value: Any) -> None:
    # Iterative bounded traversal avoids RecursionError on deeply nested manifests.
    stack: list[tuple[Any, str, int]] = [(root_value, "manifest", 0)]
    while stack:
        value, path, depth = stack.pop()
        if depth > MAX_MANIFEST_DEPTH:
            raise Pipeline3DError(
                f"manifest nesting depth exceeds MAX_MANIFEST_DEPTH ({MAX_MANIFEST_DEPTH}) at {path}"
            )
        if isinstance(value, str):
            if _REMOTE_URI_RE.search(value):
                raise Pipeline3DError(f"remote URI refused at {path}: {value!r}")
            if _has_unc_or_device_prefix(value):
                raise Pipeline3DError(f"UNC/device path refused at {path}: {value!r}")
        elif isinstance(value, dict):
            next_depth = depth + 1
            for k, v in value.items():
                if next_depth > MAX_MANIFEST_DEPTH:
                    raise Pipeline3DError(
                        f"manifest nesting depth exceeds MAX_MANIFEST_DEPTH ({MAX_MANIFEST_DEPTH}) at {path}.{k}"
                    )
                stack.append((str(k), f"{path}.<key>", next_depth))
                stack.append((v, f"{path}.{k}", next_depth))
        elif isinstance(value, (list, tuple)):
            next_depth = depth + 1
            for i, item in enumerate(value):
                if next_depth > MAX_MANIFEST_DEPTH:
                    raise Pipeline3DError(
                        f"manifest nesting depth exceeds MAX_MANIFEST_DEPTH ({MAX_MANIFEST_DEPTH}) at {path}[{i}]"
                    )
                stack.append((item, f"{path}[{i}]", next_depth))


class SimFoundryConnector:
    """Offline installation inspector and rigid-body manifest validator for SimFoundry."""

    def __init__(self, root: Path = SIMFOUNDRY_ROOT) -> None:
        self.root = Path(root)

    def inspect_installation(self) -> dict[str, Any]:
        root_exists = self.root.is_dir()
        license_present = (self.root / "LICENSE").is_file()
        pkg_dir_present = (self.root / "simfoundry").is_dir()
        return {
            "available": bool(root_exists and pkg_dir_present),
            "root": str(self.root),
            "root_exists": root_exists,
            "license_present": license_present,
            "package_dir_present": pkg_dir_present,
            "pinned_commit": SIMFOUNDRY_PINNED_COMMIT,
            "license": SIMFOUNDRY_LICENSE,
            "shell": False,
            "network_calls": 0,
        }

    def validate_scene_manifest(self, manifest: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(manifest, dict):
            raise Pipeline3DError("manifest must be a dict")
        _scan_no_remote_uris(manifest)

        gravity_raw = manifest.get("gravity", [0.0, 0.0, -9.81])
        if not isinstance(gravity_raw, (list, tuple)) or len(gravity_raw) != 3:
            raise Pipeline3DError("gravity must be a 3-element numeric vector")
        gravity = [_finite_number(v, f"gravity[{i}]") for i, v in enumerate(gravity_raw)]

        timestep = _finite_number(manifest.get("timestep", 1.0 / 240.0), "timestep", lo=0.0, hi=0.1, strict_lo=True)

        objects_raw = manifest.get("objects")
        if not isinstance(objects_raw, list) or not (1 <= len(objects_raw) <= MAX_SIMFOUNDRY_OBJECTS):
            raise Pipeline3DError(
                f"objects must be a list of 1..{MAX_SIMFOUNDRY_OBJECTS} rigid-body descriptors"
            )

        seen_names: set[str] = set()
        validated_objects: list[dict[str, Any]] = []
        for idx, obj in enumerate(objects_raw):
            if not isinstance(obj, dict):
                raise Pipeline3DError(f"objects[{idx}] must be a dict")
            raw_name = obj.get("name", obj.get("id"))
            if not isinstance(raw_name, str) or not raw_name.strip():
                raise Pipeline3DError(f"objects[{idx}].name must be a non-empty string")
            if _has_control_or_nul(raw_name) or _has_bidi_or_zero_width(raw_name):
                raise Pipeline3DError(f"objects[{idx}].name contains invalid characters")
            if raw_name in seen_names:
                raise Pipeline3DError(f"duplicate object name in manifest: {raw_name!r}")
            seen_names.add(raw_name)

            mass = _finite_number(obj.get("mass"), f"objects[{idx}].mass", lo=0.0, strict_lo=True)
            friction = _finite_number(obj.get("friction", 0.5), f"objects[{idx}].friction", lo=0.0, hi=10.0)
            restitution = _finite_number(obj.get("restitution", 0.1), f"objects[{idx}].restitution", lo=0.0, hi=1.0)

            pose_raw = obj.get("pose", [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0])
            if isinstance(pose_raw, dict):
                pos_raw = pose_raw.get("position", [0.0, 0.0, 0.0])
                ori_raw = pose_raw.get("orientation", [0.0, 0.0, 0.0, 1.0])
                if not isinstance(pos_raw, (list, tuple)) or len(pos_raw) != 3:
                    raise Pipeline3DError(f"objects[{idx}].pose.position must have 3 elements")
                if not isinstance(ori_raw, (list, tuple)) or len(ori_raw) != 4:
                    raise Pipeline3DError(f"objects[{idx}].pose.orientation must have 4 elements")
                pos = [_finite_number(v, f"objects[{idx}].pose.position[{j}]") for j, v in enumerate(pos_raw)]
                ori = [_finite_number(v, f"objects[{idx}].pose.orientation[{j}]") for j, v in enumerate(ori_raw)]
                if math.sqrt(sum(c * c for c in ori)) <= 1e-9:
                    raise Pipeline3DError(f"objects[{idx}].pose.orientation quaternion has zero norm")
                pose_out: dict[str, Any] | list[float] = {"position": pos, "orientation": ori}
            elif isinstance(pose_raw, (list, tuple)) and len(pose_raw) in (3, 6, 7):
                pose_vals = [_finite_number(v, f"objects[{idx}].pose[{j}]") for j, v in enumerate(pose_raw)]
                if len(pose_vals) == 7:
                    qnorm = math.sqrt(sum(c * c for c in pose_vals[3:]))
                    if qnorm <= 1e-9:
                        raise Pipeline3DError(f"objects[{idx}].pose quaternion has zero norm")
                pose_out = pose_vals
            else:
                raise Pipeline3DError(
                    f"objects[{idx}].pose must be a 3/6/7-element list or {{position, orientation}} dict"
                )

            entry: dict[str, Any] = {
                "name": raw_name,
                "mass": mass,
                "friction": friction,
                "restitution": restitution,
                "pose": pose_out,
            }
            if "mesh_path" in obj and obj["mesh_path"] is not None:
                mp = obj["mesh_path"]
                _validate_safe_relative_ref(mp, f"objects[{idx}].mesh_path")
                entry["mesh_path"] = mp

            validated_objects.append(entry)

        return {
            "ok": True,
            "object_count": len(validated_objects),
            "objects": validated_objects,
            "gravity": gravity,
            "timestep": timestep,
            "license": SIMFOUNDRY_LICENSE,
            "pinned_commit": SIMFOUNDRY_PINNED_COMMIT,
            "shell": False,
            "network_calls": 0,
        }


class FourDAnyoneConnector:
    """License-gated connector stub for 4DAnyone (first-party Apache-2.0, pinned f7da3ae)."""

    DEFAULT_WEIGHTS_LICENSE_CLEARED = False
    LICENSE_BLOCK_REASONS = FOUR_D_ANYONE_LICENSE_BLOCK_REASONS

    def __init__(self, root: Path = FOUR_D_ANYONE_ROOT) -> None:
        self.root = Path(root)

    def inspect_installation(self) -> dict[str, Any]:
        return {
            "available": False,
            "root": str(self.root),
            "root_exists": self.root.is_dir(),
            "license_present": (self.root / "LICENSE").is_file(),
            "third_party_notices_present": (self.root / "docs" / "THIRD_PARTY_NOTICES.md").is_file(),
            "code_license": FOUR_D_ANYONE_CODE_LICENSE,
            "pinned_commit": FOUR_D_ANYONE_PINNED_COMMIT,
            "weights_license_cleared": self.DEFAULT_WEIGHTS_LICENSE_CLEARED,
            "server_execution_allowed": bool(ALLOW_4DANYONE_EXECUTION),
            "license_block_reasons": list(self.LICENSE_BLOCK_REASONS),
        }

    def run(
        self,
        video_path: str | os.PathLike[str],
        output_dir: str | os.PathLike[str],
        workspace_root: str | os.PathLike[str],
        *,
        weights_license_cleared: bool = False,
    ) -> dict[str, Any]:
        _ = (video_path, output_dir, workspace_root)
        if weights_license_cleared is not True:
            raise WeightsLicenseGateError(
                "4DAnyone execution refused: third-party weights/schema/dataset licenses are not cleared "
                "(GVHMR non-commercial, Sapiens2 MHR70 prohibited uses, SAM 3D Body, SMPL-X, DNA-Rendering)."
            )
        if not ALLOW_4DANYONE_EXECUTION:
            raise WeightsLicenseGateError(
                "4DAnyone execution blocked by server policy (ALLOW_4DANYONE_EXECUTION=False): "
                "caller cannot override third-party license gate."
            )
        raise WeightsLicenseGateError("4DAnyone execution is disabled in this build.")


# ---------------------------------------------------------------------------
# Status reporting
# ---------------------------------------------------------------------------

def pipeline3d_status(workspace_root: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Return Focus 16 3D pipeline availability, connectors, and governance metadata."""
    blender_available = False
    blender_path: str | None = None
    try:
        blender_path = str(find_blender_binary())
        blender_available = True
    except FileNotFoundError:
        blender_available = False

    info: dict[str, Any] = {
        "ok": True,
        "tool": "f16_3d",
        "trimesh_available": trimesh is not None,
        "manifold3d_available": manifold3d is not None,
        "blender_available": blender_available,
        "blender_path": blender_path,
        "triposr": TripoSRConnector().inspect_installation(),
        "simfoundry": SimFoundryConnector().inspect_installation(),
        "four_d_anyone": FourDAnyoneConnector().inspect_installation(),
        "supported_mesh_exts": list(SUPPORTED_MESH_EXTS),
        "rig_presets": list(VALID_RIG_PRESETS),
        "paid_usd": 0.0,
        "charter_section": CHARTER_SECTION,
        "handsfree_level": HANDSFREE_LEVEL,
        "data_class_max": DATA_CLASS_MAX,
        "registry_entry": REGISTRY_ENTRY,
    }
    if workspace_root is not None:
        try:
            info["workspace_root"] = str(validate_workspace_root(workspace_root))
        except UnsafeMediaPathError as exc:
            raise Pipeline3DError(str(exc)) from exc
    return info


__all__ = [
    "ALLOW_4DANYONE_EXECUTION",
    "CHARTER_SECTION",
    "DATA_CLASS_MAX",
    "FOUR_D_ANYONE_CODE_LICENSE",
    "FOUR_D_ANYONE_LICENSE_BLOCK_REASONS",
    "FOUR_D_ANYONE_PINNED_COMMIT",
    "FOUR_D_ANYONE_ROOT",
    "FourDAnyoneConnector",
    "HANDSFREE_LEVEL",
    "MAX_LOD_LEVELS",
    "MAX_MANIFEST_DEPTH",
    "MAX_MESH_FACES",
    "MAX_MESH_FILE_BYTES",
    "MAX_SIMFOUNDRY_OBJECTS",
    "OfflineWeightsMissingError",
    "Pipeline3DError",
    "REGISTRY_ENTRY",
    "SIMFOUNDRY_LICENSE",
    "SIMFOUNDRY_PINNED_COMMIT",
    "SIMFOUNDRY_ROOT",
    "SUPPORTED_LOD_EXPORT_EXTS",
    "SUPPORTED_MESH_EXTS",
    "SimFoundryConnector",
    "TRIPOSR_LICENSE",
    "TRIPOSR_PINNED_COMMIT",
    "TRIPOSR_ROOT",
    "TripoSRConnector",
    "VALID_RIG_PRESETS",
    "WeightsLicenseGateError",
    "build_rig_plan",
    "generate_lod_chain",
    "pipeline3d_status",
    "validate_mesh_watertight",
]

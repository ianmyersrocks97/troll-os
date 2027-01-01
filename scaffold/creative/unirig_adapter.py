"""UniRig-Only Auto-Rigging Adapter & Rig Sanity Gate (Phase 3 #31).

Reconciled with `pipelines/pantheon_3d/ADR.md`:
- SkinTokens was tried and explicitly DROPPED (variable bone counts 76->40, joints outside
  body, weights tying capes to arms, crushed heads, 5/7 gods failed). This module explicitly
  refuses SkinTokens and targets UniRig ONLY, keeping `pantheon_3d` as the safe fallback baseline.
- Enforces geometric rig sanity checks before any UniRig trial output can be promoted.
- Always records GPU coordination intent (`modly-coordination.ndjson` discipline) and never
  mutates the Home Room packs directly.
"""
from __future__ import annotations

import math
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

DEFAULT_UNIRIG_ROOT = Path(r"D:\External Tools\UniRig")
DROPPED_RIGGERS = frozenset({"skintokens", "skin_tokens", "skin-tokens"})


@dataclass(frozen=True)
class RigSanityReport:
    ok: bool
    bone_count: int
    out_of_bounds_bones: list[str]
    head_ratio: float | None
    issues: list[str]
    recommendation: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def probe_unirig_install(unirig_root: Path = DEFAULT_UNIRIG_ROOT) -> dict[str, Any]:
    """Read-only probe of local UniRig checkout and readiness for an isolated trial."""
    root = Path(unirig_root)
    run_py = root / "run.py"
    launch_dir = root / "launch"
    lic = root / "LICENSE"
    has_run = run_py.is_file()
    has_launch = launch_dir.is_dir()
    # Check for local checkpoint files (.ckpt / .safetensors / .pt / .pth) inside experiments/ or checkpoints/
    ckpts: list[str] = []
    for sub in ("experiments", "checkpoints", "ckpts", "weights"):
        d = root / sub
        if d.is_dir():
            for ext in ("*.ckpt", "*.safetensors", "*.pt", "*.pth"):
                ckpts.extend(str(p.relative_to(root)).replace("\\", "/") for p in d.rglob(ext))
    return {
        "installed": has_run and has_launch,
        "root": str(root),
        "run_py": str(run_py) if has_run else None,
        "license_present": lic.is_file(),
        "checkpoint_count": len(ckpts),
        "checkpoints_sample": ckpts[:10],
        "ready_for_live_trial": has_run and len(ckpts) > 0,
        "fallback_baseline": "pipelines/pantheon_3d/make_god.py",
    }


def validate_rig_against_mesh_bounds(
    *,
    bones: list[dict[str, Any]],
    mesh_bbox_min: tuple[float, float, float],
    mesh_bbox_max: tuple[float, float, float],
    min_bones: int = 16,
    max_bones: int = 68,
    margin_ratio: float = 0.06,
) -> RigSanityReport:
    """Validate predicted bone positions against mesh bounds to catch SkinTokens-style failures."""
    issues: list[str] = []
    oob: list[str] = []
    count = len(bones)
    if count < min_bones or count > max_bones:
        issues.append(f"bone count {count} outside expected humanoid range [{min_bones}, {max_bones}]")

    span = [max(1e-5, mesh_bbox_max[i] - mesh_bbox_min[i]) for i in range(3)]
    lo = [mesh_bbox_min[i] - span[i] * margin_ratio for i in range(3)]
    hi = [mesh_bbox_max[i] + span[i] * margin_ratio for i in range(3)]

    head_y_min: float | None = None
    head_y_max: float | None = None

    for b in bones:
        name = str(b.get("name") or "unnamed")
        pos = b.get("pos")
        if not isinstance(pos, (list, tuple)) or len(pos) != 3 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in pos):
            issues.append(f"bone '{name}' has invalid 3D position")
            oob.append(name)
            continue
        if any(pos[i] < lo[i] or pos[i] > hi[i] for i in range(3)):
            oob.append(name)
        if "head" in name.lower() or "neck" in name.lower():
            y = float(pos[1])
            head_y_min = y if head_y_min is None else min(head_y_min, y)
            head_y_max = y if head_y_max is None else max(head_y_max, y)

    if oob:
        issues.append(f"{len(oob)} bone(s) outside mesh body bounds: {oob[:5]}")

    # Crushed-head heuristic: if both neck & head exist, their vertical separation should be >= 3% of body height
    head_ratio: float | None = None
    if head_y_min is not None and head_y_max is not None and head_y_max > head_y_min:
        head_ratio = round((head_y_max - head_y_min) / span[1], 4)
        if head_ratio < 0.03:
            issues.append(f"head/neck vertical span ratio {head_ratio} indicates crushed head geometry")

    ok = len(issues) == 0
    return RigSanityReport(
        ok=ok,
        bone_count=count,
        out_of_bounds_bones=oob,
        head_ratio=head_ratio,
        issues=issues,
        recommendation="accept_unirig_trial" if ok else "fallback_to_pantheon_3d_baseline",
    )


def stage_relative_mesh(input_mesh: Path, output_dir: Path) -> Path:
    """Copy source mesh into `output_dir` cleanly (refusing symlinks) so raw_data.npz stays isolated."""
    raw_src = Path(input_mesh)
    if raw_src.is_symlink():
        raise PermissionError(f"refusing symlink input mesh: {raw_src}")
    src = raw_src.resolve()
    if not src.is_file():
        raise FileNotFoundError(f"input mesh does not exist: {src}")
    out = Path(output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    # Check raw destination path BEFORE resolving so an existing symlink cannot redirect unlink() to its target!
    raw_staged = out / src.name
    if raw_staged.parent.resolve() != out or raw_staged.name != src.name:
        raise PermissionError(f"staged mesh escaped output_dir: {raw_staged}")
    if raw_staged.is_symlink():
        raw_staged.unlink()
    staged = raw_staged.resolve()
    try:
        staged.relative_to(out)
    except ValueError as exc:
        raise PermissionError(f"staged mesh escaped output_dir: {staged}") from exc
    if src != staged:
        if staged.exists():
            staged.unlink()
        shutil.copy2(src, staged)
    return staged


def build_unirig_trial_plan(
    *,
    input_mesh: Path,
    output_dir: Path,
    engine: str = "unirig",
    unirig_root: Path = DEFAULT_UNIRIG_ROOT,
    python_exe: str = "python",
    run_stamp: str = "2026_12_31_00_00_00",
    stage_input: bool = False,
) -> dict[str, Any]:
    """Build an isolated UniRig-only trial execution plan (explicitly refusing SkinTokens)."""
    if engine.strip().lower() in DROPPED_RIGGERS:
        raise ValueError("SkinTokens is permanently dropped per pipelines/pantheon_3d/ADR.md:75; use UniRig or pantheon_3d baseline")
    if engine.strip().lower() != "unirig":
        raise ValueError(f"unsupported rigging engine: {engine!r}")

    probe = probe_unirig_install(unirig_root)
    in_path = Path(input_mesh)
    out_dir = Path(output_dir)
    staged_mesh: Path | None = None
    if stage_input:
        staged_mesh = stage_relative_mesh(in_path, out_dir)
        in_path = staged_mesh
    npz_dir = out_dir / "npz_tmp"
    skel_out = out_dir / f"{in_path.stem}_skeleton.fbx"
    skin_out = out_dir / f"{in_path.stem}_skin.fbx"
    merged_out = out_dir / f"{in_path.stem}_rigged.glb"

    return {
        "ok": True,
        "engine": "unirig",
        "probe": probe,
        "dry_run": not probe["ready_for_live_trial"],
        "requires_gpu_lease": True,
        "coordination_file": "modly-coordination.ndjson",
        "cwd": str(Path(unirig_root)),
        "staged_input_mesh": str(staged_mesh) if staged_mesh is not None else None,
        "relative_input_name": staged_mesh.name if staged_mesh is not None else in_path.name,
        "steps": [
            {
                "stage": "extract_mesh",
                "argv": [
                    python_exe, "-m", "src.data.extract",
                    "--config=configs/data/quick_inference.yaml",
                    "--require_suffix=obj,fbx,FBX,dae,glb,gltf,vrm",
                    "--force_override=true",
                    "--num_runs=1",
                    "--id=0",
                    f"--time={run_stamp}",
                    "--faces_target_count=50000",
                    f"--input={in_path}",
                    f"--output_dir={npz_dir}",
                ],
            },
            {
                "stage": "skeleton",
                "argv": [
                    python_exe,
                    str(Path(unirig_root) / "run.py"),
                    "--task=configs/task/quick_inference_skeleton_articulationxl_ar_256.yaml",
                    "--seed=12345",
                    f"--input={in_path}",
                    f"--output={skel_out}",
                    f"--npz_dir={npz_dir}",
                ],
            },
            {
                "stage": "extract_skeleton",
                "argv": [
                    python_exe, "-m", "src.data.extract",
                    "--config=configs/data/quick_inference.yaml",
                    "--require_suffix=obj,fbx,FBX,dae,glb,gltf,vrm",
                    "--force_override=true",
                    "--num_runs=1",
                    "--id=0",
                    f"--time={run_stamp}",
                    "--faces_target_count=50000",
                    f"--input={skel_out}",
                    f"--output_dir={npz_dir}",
                ],
            },
            {
                "stage": "skinning",
                "argv": [
                    python_exe,
                    str(Path(unirig_root) / "run.py"),
                    "--task=configs/task/quick_inference_unirig_skin.yaml",
                    "--seed=12345",
                    f"--input={skel_out}",
                    f"--output={skin_out}",
                    f"--npz_dir={npz_dir}",
                    "--data_name=raw_data.npz",
                ],
            },
            {
                "stage": "merge",
                "argv": [
                    python_exe, "-m", "src.inference.merge",
                    "--require_suffix=obj,fbx,FBX,dae,glb,gltf,vrm",
                    "--num_runs=1",
                    "--id=0",
                    f"--source={skin_out}",
                    f"--target={in_path}",
                    f"--output={merged_out}",
                ],
            },
        ],
        "post_gate": "validate_rig_against_mesh_bounds + pipelines/pantheon_3d/finish.py",
        "fallback_baseline": probe["fallback_baseline"],
    }

"""Wan2GP Host-Only 16 GB VRAM & D23 Disk Preflight Gate (Phase 3 #28).

Reconciled with owner decisions & Claude Code audit:
- `os_image_allowed` is ALWAYS `False` (Wan2GP is strictly host-only, never in Troll OS image).
- Enforces D23 disk floors (`C: >= 50 GiB`, `D: >= 25 GiB`) before admitting weight downloads
  or generation runs (blocks silently exhausting `D:` SATA HDD).
- Targets RTX 5070 Ti 16 GB using quantized LowVRAM offload profile (`--profile 4`) with
  mandatory GPU lease handoff (`notify_gpu_lease` / `llama-swap` unload) because Wan 2.2
  default matrix targets 24 GB VRAM.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

OS_IMAGE_ALLOWED = False
DEFAULT_WAN2GP_ROOT = Path(r"D:\External Tools\Wan2GP")
MIN_C_FREE_GIB = 50.0
MIN_D_FREE_GIB = 25.0
ESTIMATED_WAN22_WEIGHTS_GIB = 16.0


def _free_gib(path: Path) -> float | None:
    try:
        return round(shutil.disk_usage(path).free / (1024**3), 2)
    except OSError:
        return None


def probe_wan2gp_host(
    *,
    wan2gp_root: Path = DEFAULT_WAN2GP_ROOT,
    c_free_gib: float | None = None,
    d_free_gib: float | None = None,
    vram_total_gb: float = 16.0,
) -> dict[str, Any]:
    """Audit Wan2GP host-only installation, weights, D23 disk floors, and 16 GB profile."""
    root = Path(wan2gp_root)
    wgp_py = root / "wgp.py"
    venv_py = root / ".venv" / "Scripts" / "python.exe"
    if not venv_py.is_file():
        venv_py = root / ".venv" / "bin" / "python"

    weight_files: list[str] = []
    other_ckpts: list[str] = []
    for sub in ("ckpts", "models", "loras"):
        d = root / sub
        if d.is_dir():
            for ext in ("*.safetensors", "*.gguf", "*.pt", "*.pth", "*.bin"):
                for p in d.rglob(ext):
                    rel = str(p.relative_to(root)).replace("\\", "/")
                    if "wan" in p.name.lower():
                        weight_files.append(rel)
                    else:
                        other_ckpts.append(rel)

    c_free = _free_gib(Path("C:/")) if c_free_gib is None else float(c_free_gib)
    d_free = _free_gib(root if root.exists() else Path("D:/")) if d_free_gib is None else float(d_free_gib)

    blockers: list[str] = []
    if not wgp_py.is_file():
        blockers.append("wgp.py not found in Wan2GP root")
    if c_free is not None and c_free < MIN_C_FREE_GIB:
        blockers.append(f"C: free space ({c_free} GiB) is below D23 floor ({MIN_C_FREE_GIB} GiB)")
    if d_free is not None and d_free < MIN_D_FREE_GIB:
        blockers.append(f"D: free space ({d_free} GiB) is below floor ({MIN_D_FREE_GIB} GiB)")
    if not weight_files:
        blockers.append(f"no Wan2GP model weights found (~{ESTIMATED_WAN22_WEIGHTS_GIB} GiB needed for quantized Wan 2.2)")

    # Profile selection: 16 GB cards require LowVRAM quantized offload (profile 4) + GPU lease
    recommended_profile = 4 if vram_total_gb <= 16.5 else 3
    can_download_weights = (
        (c_free is None or c_free >= MIN_C_FREE_GIB)
        and (d_free is None or d_free >= MIN_D_FREE_GIB + ESTIMATED_WAN22_WEIGHTS_GIB)
    )

    return {
        "ok": len(blockers) == 0,
        "os_image_allowed": OS_IMAGE_ALLOWED,
        "host_only": True,
        "root": str(root),
        "wgp_present": wgp_py.is_file(),
        "venv_python": str(venv_py) if venv_py.is_file() else None,
        "weight_count": len(weight_files),
        "weights_sample": weight_files[:10],
        "other_installed_ckpts": len(other_ckpts),
        "disk": {"c_free_gib": c_free, "d_free_gib": d_free},
        "vram_total_gb": vram_total_gb,
        "recommended_profile": recommended_profile,
        "requires_gpu_lease": True,
        "can_download_weights": can_download_weights,
        "blockers": blockers,
    }


def build_wan2gp_benchmark_plan(
    *,
    prompt: str,
    output_dir: Path,
    wan2gp_root: Path = DEFAULT_WAN2GP_ROOT,
    c_free_gib: float | None = None,
    d_free_gib: float | None = None,
    vram_total_gb: float = 16.0,
) -> dict[str, Any]:
    """Build a gated host-only Wan2GP 16 GB smoke-benchmark command plan (never auto-downloads)."""
    clean_prompt = " ".join(str(prompt or "").split()).strip()
    if not clean_prompt:
        raise ValueError("prompt must be non-empty")
    probe = probe_wan2gp_host(
        wan2gp_root=wan2gp_root,
        c_free_gib=c_free_gib,
        d_free_gib=d_free_gib,
        vram_total_gb=vram_total_gb,
    )
    py = probe["venv_python"] or "python"
    return {
        "ok": probe["ok"],
        "os_image_allowed": False,
        "host_only": True,
        "dry_run": not probe["ok"],
        "probe": probe,
        "argv": [
            py,
            str(Path(wan2gp_root) / "wgp.py"),
            "--profile", str(probe["recommended_profile"]),
            "--server-name", "127.0.0.1",
        ],
        "output_dir": str(output_dir),
        "pre_step": "Acquire GPU lease via notify_gpu_lease() and unload resident llama-swap models before launch.",
    }

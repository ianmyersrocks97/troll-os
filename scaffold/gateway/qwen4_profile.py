"""Hardware-fit selector, D23 storage guard, and fail-closed admission helper for Qwen 4 & Strata.

Implements `D-LOCAL-MODEL-QWEN4` and Integration Build Order Step 0/Step 2 admission prep:
  * Refuses ANY model storage path on C: (`D23` >= 50 GB free floor on C:).
  * Selects hardware-appropriate quantization and MoE CPU-offload parameters for
    `Qwen/Qwen4-35B-A3B` (served by `llama.cpp b12977`, whose `llama.dll` includes
    `qwen4` / `qwen4exp` + PLE support) and reports Strata (`v0.1.40.3`) eligibility
    for the optional 125B MoE `Qwen/Qwen3.8-Flash-Next` heavy tier.
  * Performs fail-closed SHA-256 verification before admitting any model weights.
  * Builds strictly loopback-only (`127.0.0.1` / `localhost` / `::1`) startup commands
    for both `llama-server.exe` and Strata `serve/server.py` (defaulting Strata to port
    `8081` so it never collides with `llama-swap` on `:8080`).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

QWEN4_MODEL_ID = "Qwen/Qwen4-35B-A3B"
QWEN4_ALIAS = "qwen4-35b-a3b"
QWEN4_LICENSE = "Apache-2.0"
QWEN4_STORAGE_ROOT = Path("D:/Models/qwen4")

STRATA_HEAVY_MODEL_ID = "Qwen/Qwen3.8-Flash-Next"
STRATA_HEAVY_ALIAS = "strata-heavy"
STRATA_DEFAULT_ROOT = Path("D:/External Tools/Strata")
STRATA_PORT = 8081
LLAMA_SWAP_PORT = 8080

LLAMA_SERVER_EXE = Path("D:/Plans/hexGenieOS/runtime/tools/llama.cpp/b12977/llama-server.exe")
HARDWARE_PROFILE_PATH = Path(__file__).resolve().parents[1] / "config" / "hardware_profile.json"
MANIFEST_FILENAME = "admitted_manifest.json"

LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_WIN_DRIVE_RE = re.compile(r"^([A-Za-z]):")


def load_hardware_profile(path: str | Path = HARDWARE_PROFILE_PATH) -> dict[str, Any]:
    """Read and parse the Step 0 hardware profile JSON."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def validate_loopback_host(host: str) -> str:
    """Enforce loopback-only bind host (never 0.0.0.0 or remote addresses)."""
    if not isinstance(host, str) or not host.strip():
        raise PermissionError(f"refusing empty bind host: {host!r}")
    normalized = host.strip().lower()
    if normalized not in LOOPBACK_HOSTS:
        raise PermissionError(f"refusing non-loopback bind host {host!r}; allowed: {sorted(LOOPBACK_HOSTS)}")
    return normalized


def validate_model_storage_path(dest_path: str | Path) -> Path:
    """Enforce D23 model storage policy: strictly refuse ANY path on C:.

    Accepts canonical model storage roots on D: (or other non-C: local drives) and raises
    `PermissionError` for any path targeting `C:` (including drive-relative `C:foo`,
    forward/backslash `c:/...`, or resolved paths residing on `C:`).
    """
    raw = str(dest_path).strip()
    if not raw:
        raise PermissionError("D23: refusing empty model storage path")

    m = _WIN_DRIVE_RE.match(raw)
    if m and m.group(1).upper() == "C":
        raise PermissionError(f"D23: refusing model storage path on C: ({raw!r}); use D:\\Models\\qwen4")

    p = Path(raw)
    if p.drive.upper().startswith("C:"):
        raise PermissionError(f"D23: refusing model storage path on C: ({raw!r}); use D:\\Models\\qwen4")

    resolved = p.resolve()
    if resolved.drive.upper().startswith("C:"):
        raise PermissionError(
            f"D23: refusing model storage path resolving to C: ({str(resolved)!r}); use D:\\Models\\qwen4"
        )
    return resolved


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_weights_manifest(model_dir: str | Path, expected_sha256s: dict[str, str]) -> dict[str, Any]:
    """Fail-closed SHA-256 verification for every weight file before model admission.

    Raises:
      * `ValueError`: empty manifest, invalid hex digest, or any SHA-256 mismatch.
      * `PermissionError`: any filename escaping `model_dir` (path traversal / absolute path).
      * `FileNotFoundError`: missing `model_dir` or any listed weight file.
    """
    if not isinstance(expected_sha256s, dict) or not expected_sha256s:
        raise ValueError("expected_sha256s must be a non-empty mapping of filename -> sha256")

    root = Path(model_dir).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"model directory does not exist: {root}")

    verified_files: dict[str, dict[str, Any]] = {}
    for rel_name, expected in expected_sha256s.items():
        if not isinstance(rel_name, str) or not rel_name.strip():
            raise ValueError(f"invalid weight filename in manifest: {rel_name!r}")
        if not isinstance(expected, str) or not _SHA256_RE.match(expected.strip()):
            raise ValueError(f"invalid SHA-256 digest for {rel_name!r}: {expected!r}")

        candidate = Path(rel_name)
        if candidate.is_absolute() or _WIN_DRIVE_RE.match(rel_name):
            raise PermissionError(f"refusing absolute weight path in manifest: {rel_name!r}")

        target = (root / candidate).resolve()
        try:
            target.relative_to(root)
        except ValueError as exc:
            raise PermissionError(f"refusing path traversal outside {root}: {rel_name!r}") from exc

        if not target.is_file():
            raise FileNotFoundError(f"missing weight file for admission: {target}")

        actual = _sha256_file(target)
        expected_norm = expected.strip().lower()
        if actual != expected_norm:
            raise ValueError(
                f"SHA-256 mismatch for {rel_name!r}: expected {expected_norm}, got {actual}"
            )
        verified_files[rel_name] = {
            "path": str(target),
            "sha256": actual,
            "size_bytes": target.stat().st_size,
        }

    return {
        "verified": True,
        "model_dir": str(root),
        "files": verified_files,
    }


def _probe_weights_status(model_dir: Path) -> tuple[bool, bool, list[str]]:
    """Inspect model_dir read-only; never claim weights are present or verified unless proven."""
    if not model_dir.is_dir():
        return False, False, []
    ggufs = sorted(p.name for p in model_dir.glob("*.gguf") if p.is_file())
    weights_present = bool(ggufs)
    manifest_file = model_dir / MANIFEST_FILENAME
    sha256_verified = False
    if weights_present and manifest_file.is_file():
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            files = manifest.get("files") or {}
            expected = {
                name: info["sha256"]
                for name, info in files.items()
                if isinstance(info, dict) and isinstance(info.get("sha256"), str)
            }
            if expected:
                verify_weights_manifest(model_dir, expected)
                sha256_verified = True
        except Exception:
            sha256_verified = False
    return weights_present, sha256_verified, ggufs


def _strata_heavy_recommendation(vram_mib: int, system_ram_gb: float) -> dict[str, Any]:
    """Recommend optional Strata 125B MoE (`Qwen3.8-Flash-Next`) tier from RAM + VRAM."""
    if vram_mib < 12000 or system_ram_gb < 31.0:
        return {
            "eligible": False,
            "model_id": STRATA_HEAVY_MODEL_ID,
            "engine": "Strata",
            "recommended_quant": None,
            "quality_quant": None,
            "reason": f"requires >= 12000 MiB VRAM and >= 32 GB RAM (got {vram_mib} MiB, {system_ram_gb:.2f} GB)",
        }
    if system_ram_gb >= 90.0:
        rec, qual, tier = "IQ3_S", "UD-IQ4_XS", "ram-96gb-plus"
    elif system_ram_gb >= 60.0:
        # Windows reports 64 GB physical RAM as ~63.91 GiB; qualifies for Strata's 64 GB tier.
        rec, qual, tier = "IQ2_XS", "IQ3_S", "ram-64gb-tier"
    elif system_ram_gb >= 46.0:
        rec, qual, tier = "IQ2_XS", "Q2_0", "ram-48gb-tier"
    else:
        rec, qual, tier = "Coder", "Coder", "ram-32gb-coder-only"
    return {
        "eligible": True,
        "model_id": STRATA_HEAVY_MODEL_ID,
        "engine": "Strata",
        "tier": tier,
        "recommended_quant": rec,
        "quality_quant": qual,
        "port": STRATA_PORT,
    }


def select_qwen4_quant(
    vram_mib: int,
    system_ram_gb: float,
    *,
    model_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Select hardware-fit quant & MoE offload settings for `Qwen/Qwen4-35B-A3B` and Strata tier.

    Probes `model_dir` (default `D:\\Models\\qwen4`) read-only so `weights_present` and
    `sha256_verified` always reflect verified local state on disk.
    """
    target_dir = Path(model_dir) if model_dir is not None else QWEN4_STORAGE_ROOT
    weights_present, sha256_verified, gguf_files = _probe_weights_status(target_dir)
    strata_tier = _strata_heavy_recommendation(vram_mib, system_ram_gb)

    if vram_mib >= 24000 and system_ram_gb >= 32.0:
        fit_tier = "vram-24gb-plus-resident"
        fits = True
        quant = "Q4_K_M"
        alternate_quant = "UD-Q4_K_XL"
        n_cpu_moe = 0
        ctx_size = 65536
        notes = "Full Q4_K_M MoE weights and attention fit on >= 24 GB GPU."
    elif vram_mib >= 15000 and system_ram_gb >= 60.0:
        fit_tier = "vram-16gb-ram-64gb-moe-offload"
        fits = True
        quant = "Q4_K_M"
        alternate_quant = "UD-IQ4_XS"
        n_cpu_moe = 12
        ctx_size = 32768
        notes = (
            "16 GB Blackwell GPU + 64 GB RAM: keep attention, KV cache, and hot experts in VRAM "
            "with --fit on --fit-target 1024 and --n-cpu-moe 12 offloading cold MoE experts to RAM "
            "(or use UD-IQ4_XS for lower offload overhead)."
        )
    elif vram_mib >= 15000 and system_ram_gb >= 31.0:
        fit_tier = "vram-16gb-ram-32gb-moe-offload"
        fits = True
        quant = "UD-IQ4_XS"
        alternate_quant = "IQ3_S"
        n_cpu_moe = 16
        ctx_size = 16384
        notes = "16 GB VRAM + 32 GB RAM: prefer compact UD-IQ4_XS / IQ3_S with MoE CPU offload."
    elif vram_mib >= 11500 and system_ram_gb >= 31.0:
        fit_tier = "vram-12gb-ram-32gb-compact"
        fits = True
        quant = "IQ3_S"
        alternate_quant = "UD-IQ4_XS"
        n_cpu_moe = 20
        ctx_size = 8192
        notes = "12 GB VRAM + >= 32 GB RAM: compact IQ3_S with heavy MoE expert CPU offload."
    else:
        fit_tier = "insufficient-hardware"
        fits = False
        quant = None
        alternate_quant = None
        n_cpu_moe = None
        ctx_size = 0
        notes = (
            f"Hardware ({vram_mib} MiB VRAM, {system_ram_gb:.2f} GB RAM) below minimum "
            "12 GB VRAM + 32 GB RAM gate for Qwen4-35B-A3B."
        )

    return {
        "model_id": QWEN4_MODEL_ID,
        "alias": QWEN4_ALIAS,
        "license": QWEN4_LICENSE,
        "runtime_engine": "llama.cpp",
        "llama_cpp_build": "b12977",
        "fits": fits,
        "fit_tier": fit_tier,
        "quant": quant,
        "alternate_quant": alternate_quant,
        "n_cpu_moe": n_cpu_moe,
        "ctx_size": ctx_size,
        "fit_target_mib": 1024,
        "vram_mib": vram_mib,
        "system_ram_gb": system_ram_gb,
        "storage_root": str(target_dir),
        "weights_present": weights_present,
        "sha256_verified": sha256_verified,
        "gguf_files_found": gguf_files,
        "strata_heavy_tier": strata_tier,
        "notes": notes,
    }


def build_llama_server_cmd(
    model_path: str | Path,
    *,
    host: str = "127.0.0.1",
    port: int | str = "${PORT}",
    alias: str = QWEN4_ALIAS,
    ctx_size: int = 32768,
    n_cpu_moe: int | None = 12,
    fit: bool = True,
    fit_target_mib: int = 1024,
    mmproj_path: str | Path | None = None,
    reasoning_off: bool = True,
    llama_server_exe: str | Path = LLAMA_SERVER_EXE,
) -> list[str]:
    """Build a loopback-only `llama-server.exe` argv for Qwen4 on non-C: storage."""
    bind_host = validate_loopback_host(host)
    validated_model = validate_model_storage_path(model_path)
    validated_mmproj = validate_model_storage_path(mmproj_path) if mmproj_path is not None else None

    if isinstance(port, int) and not (1 <= port <= 65535):
        raise ValueError(f"invalid port: {port}")

    argv = [
        str(llama_server_exe),
        "--host",
        bind_host,
        "--port",
        str(port),
        "-m",
        str(validated_model),
    ]
    if validated_mmproj is not None:
        argv.extend(["--mmproj", str(validated_mmproj)])
    if fit:
        argv.extend(["--fit", "on", "--fit-target", str(fit_target_mib)])
    if n_cpu_moe is not None and n_cpu_moe > 0:
        argv.extend(["--n-cpu-moe", str(n_cpu_moe)])
    argv.extend(
        [
            "-c",
            str(ctx_size),
            "-np",
            "1",
            "--jinja",
            "--flash-attn",
            "auto",
        ]
    )
    if reasoning_off:
        argv.extend(["--reasoning", "off"])
    argv.extend(["--no-webui", "--alias", alias])
    return argv


def build_strata_cmd(
    config_path: str | Path,
    *,
    host: str = "127.0.0.1",
    port: int = STRATA_PORT,
    strata_root: str | Path = STRATA_DEFAULT_ROOT,
    python_exe: str | Path | None = None,
    idle_unload_s: int = 180,
    min_free_vram_mib: int = 10000,
    lazy: bool = True,
) -> list[str]:
    """Build a loopback-only Strata `serve/server.py` argv on a non-colliding port.

    Refuses non-loopback bind hosts (`PermissionError`) and port 8080 (`ValueError`)
    because `llama-swap` owns `127.0.0.1:8080`.
    """
    bind_host = validate_loopback_host(host)
    if not isinstance(port, int) or not (1 <= port <= 65535):
        raise ValueError(f"invalid Strata port: {port!r}")
    if port == LLAMA_SWAP_PORT:
        raise ValueError(
            f"port {LLAMA_SWAP_PORT} is reserved for llama-swap; bind Strata to {STRATA_PORT} instead"
        )

    root = Path(strata_root)
    server_script = root / "serve" / "server.py"
    if python_exe is None:
        venv_py = root / ".venv" / "Scripts" / "python.exe" if os.name == "nt" else root / ".venv" / "bin" / "python"
        py = str(venv_py)
    else:
        py = str(python_exe)

    argv = [
        py,
        str(server_script),
        "--engine",
        "strata",
        "--config",
        str(Path(config_path)),
        "--host",
        bind_host,
        "--port",
        str(port),
        "--min-free-vram-mib",
        str(min_free_vram_mib),
        "--idle-unload",
        str(idle_unload_s),
    ]
    if lazy:
        argv.append("--lazy")
    return argv


def admit_qwen4(
    model_dir: str | Path,
    expected_sha256s: dict[str, str],
    *,
    vram_mib: int = 16303,
    system_ram_gb: float = 63.91,
    primary_gguf: str | None = None,
    mmproj_file: str | None = None,
    write_manifest: bool = True,
) -> dict[str, Any]:
    """Fail-closed admission gate for `Qwen/Qwen4-35B-A3B` weights under `D:\\Models\\qwen4`.

    Checks in strict order:
      1. `D23` storage guard (`validate_model_storage_path`, refuses `C:`).
      2. Hardware-fit check (`select_qwen4_quant`).
      3. Fail-closed SHA-256 verification of every listed file (`verify_weights_manifest`).
      4. Builds loopback-only `llama-server.exe` command & `llama-swap` route entry.
      5. Optionally writes `admitted_manifest.json` inside `model_dir`.
    """
    validated_dir = validate_model_storage_path(model_dir)
    fit = select_qwen4_quant(vram_mib, system_ram_gb, model_dir=validated_dir)
    if not fit["fits"]:
        raise RuntimeError(f"hardware does not fit {QWEN4_MODEL_ID}: {fit['notes']}")

    verified = verify_weights_manifest(validated_dir, expected_sha256s)

    if primary_gguf is None:
        candidates = [
            name for name in expected_sha256s
            if name.lower().endswith(".gguf") and "mmproj" not in name.lower()
        ]
        if not candidates:
            raise ValueError("manifest must include at least one non-mmproj .gguf weight file")
        primary_gguf = candidates[0]
    elif primary_gguf not in verified["files"]:
        raise ValueError(f"primary_gguf {primary_gguf!r} is not in verified manifest files")

    if mmproj_file is not None and mmproj_file not in verified["files"]:
        raise ValueError(f"mmproj_file {mmproj_file!r} is not in verified manifest files")

    primary_path = Path(verified["files"][primary_gguf]["path"])
    mmproj_path = Path(verified["files"][mmproj_file]["path"]) if mmproj_file else None

    server_argv = build_llama_server_cmd(
        primary_path,
        host="127.0.0.1",
        port="${PORT}",
        alias=QWEN4_ALIAS,
        ctx_size=fit["ctx_size"],
        n_cpu_moe=fit["n_cpu_moe"],
        fit=True,
        fit_target_mib=fit["fit_target_mib"],
        mmproj_path=mmproj_path,
    )

    manifest: dict[str, Any] = {
        "schema": "hive/qwen4-admitted-manifest-v1",
        "admitted": True,
        "admitted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_id": QWEN4_MODEL_ID,
        "alias": QWEN4_ALIAS,
        "license": QWEN4_LICENSE,
        "storage_root": str(validated_dir),
        "primary_gguf": primary_gguf,
        "mmproj": mmproj_file,
        "files": verified["files"],
        "hardware_fit": {
            "vram_mib": vram_mib,
            "system_ram_gb": system_ram_gb,
            "fit_tier": fit["fit_tier"],
            "quant": fit["quant"],
            "n_cpu_moe": fit["n_cpu_moe"],
            "ctx_size": fit["ctx_size"],
            "runtime_engine": fit["runtime_engine"],
        },
        "llama_server_argv": server_argv,
        "llama_swap_entry": {
            "cmd": " ".join(server_argv),
            "ttl": 180,
            "aliases": ["local-qwen4"],
        },
    }

    if write_manifest:
        out_path = validated_dir / MANIFEST_FILENAME
        out_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        manifest["manifest_path"] = str(out_path)

    return manifest

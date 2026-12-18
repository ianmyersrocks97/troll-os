# Focus 5 Runtime Package & Binary Install Record

**Date:** 2026-12-18
**Authority:** `docs/genesis-1217/v2/OWNER_SETTINGS.md` (17 Dec INSTALL approval), `AGENTS.md` (Pins rule), `pins.yaml`
**Target Python Environment:** `D:\Plans\hexGenieOS\runtime\python\Scripts\python.exe` (Python 3.11.9 win_amd64)
**Requirements Input:** [`requirements-focus5.in`](../../../requirements-focus5.in)
**Hash Lockfile:** [`requirements-focus5.lock`](../../../requirements-focus5.lock) (`sha256: 5ad32ab903672020bf189c412337cb3bca3685a7a7770fe7dd736f65932053c7`)

## 1. Python Install Command Executed
```powershell
$env:UV_CACHE_DIR = 'D:\tmp\uv-cache'
uv --no-config pip compile --generate-hashes --python D:\Plans\hexGenieOS\runtime\python\Scripts\python.exe D:\hive-work\unified-v3\requirements-focus5.in -o D:\hive-work\unified-v3\requirements-focus5.lock
uv --no-config pip install --require-hashes --no-build --python D:\Plans\hexGenieOS\runtime\python\Scripts\python.exe -r D:\hive-work\unified-v3\requirements-focus5.lock
```

## 2. Newly Installed Focus 5 Python Wheels (All Hash-Verified, Zero `--no-build` Bypass)

| Package | Version | Installed Size | License | Notes |
|---|---|---:|---|---|
| `cedarpy` | `4.12.2` | `12.04 MiB` | `Apache-2.0` | Verified in `cedarpy-4.12.2.dist-info\licenses\LICENSE` |
| `manifold3d` | `4.0.0` | `3.13 MiB` | `Apache-2.0` | Verified PyPI classifier & metadata |
| `optuna` | `5.1.0` | `1.55 MiB` | `MIT` | Hyperparameter search for Rank 6 |
| `sympy` | `1.14.0` | `25.64 MiB` | `BSD` | Deterministic STEM verification & tutoring |
| `trimesh` | `5.2.5` | `2.03 MiB` | `MIT` | Headless mesh CAD / STL / OBJ / GLB |
| `colorlog` | `6.12.0` | `0.03 MiB` | `MIT` | Transitive dependency of `optuna` |
| `mpmath` | `1.3.0` | `1.86 MiB` | `BSD` | Transitive dependency of `sympy` |

- **Already installed & preserved compatible:** `numpy==2.4.6`, `sqlalchemy==2.0.59`, `dbos==3.7.0`, `librosa==0.11.0`, `faster-whisper==1.2.1`, `mcp==2.3.0` (`from mcp.server.mcpserver import MCPServer`).
- **Total newly installed Python site-packages footprint on `D:`:** `46.28 MiB`
- **GPL/AGPL Python wheels pulled:** None.

## 3. Pinned Binary Tools Extracted to `D:\Plans\hexGenieOS\runtime\tools\` (`pins.yaml`)

| Tool | Version | Source Archive SHA-256 (Verified Pre-Extract) | License | Installed Size | Verified Path & Check |
|---|---|---|---|---:|---|
| **ToolHive (`thv.exe`)** | `0.79.1` | `9c3f656aec6c5eece01a8380fa0859db5fc8c43d817f44a48940219dcb80e9be` | `Apache-2.0` | `140.42 MiB` | `D:\Plans\hexGenieOS\runtime\tools\toolhive\0.79.1\thv.exe` (`ToolHive v0.79.1`, commit `abfc8313...`) |
| **Anthropic `srt` (`sandbox-runtime`)** | `0.0.83` | `1be860bd2617d21bf67585dd10f92f781b2af5f5f27299f49badf63fe9848c85` | `Apache-2.0` | `11.20 MiB` | `D:\Plans\hexGenieOS\runtime\tools\srt\0.0.83\package\` (includes `vendor\srt-win\x64\srt-win.exe`) |

- **Existing host external GPL-3.0 binaries (`D13` subprocess-only):** Blender `4.5.10 LTS` (`C:\Program Files\Blender Foundation\Blender 4.5\blender.exe`), FFmpeg `9.0-full_build`.
- **Disk safety (`D23`):** `C:` free = `58.75 GB` (`>= 50 GB` floor), `D:` free = `276.98 GB`.

## 4. Exact Uninstall / Removal Steps
```powershell
uv --no-config pip uninstall --python D:\Plans\hexGenieOS\runtime\python\Scripts\python.exe cedarpy manifold3d optuna sympy trimesh colorlog mpmath
Remove-Item -Recurse -Force D:\Plans\hexGenieOS\runtime\tools\toolhive\0.79.1
Remove-Item -Recurse -Force D:\Plans\hexGenieOS\runtime\tools\srt\0.0.83
```

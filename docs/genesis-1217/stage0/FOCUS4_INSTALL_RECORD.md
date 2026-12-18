# Focus 4 Runtime Package Install Record

**Date:** 2026-12-18
**Authority:** `docs/genesis-1217/v2/OWNER_SETTINGS.md` (17 Dec INSTALL approval), `AGENTS.md` (Pins rule)
**Target Environment:** `D:\Plans\hexGenieOS\runtime\python\Scripts\python.exe` (Python 3.11.9 win_amd64)
**Requirements Input:** [`requirements-focus4.in`](../../../requirements-focus4.in)
**Hash Lockfile:** [`requirements-focus4.lock`](../../../requirements-focus4.lock)

## Install Command Executed
```powershell
$env:UV_CACHE_DIR = 'D:\tmp\uv-cache'
uv --no-config pip compile --generate-hashes --python D:\Plans\hexGenieOS\runtime\python\Scripts\python.exe D:\hive-work\unified-v3\requirements-focus4.in -o D:\hive-work\unified-v3\requirements-focus4.lock
uv --no-config pip install --require-hashes --no-build --python D:\Plans\hexGenieOS\runtime\python\Scripts\python.exe -r D:\hive-work\unified-v3\requirements-focus4.lock
```

## Installed / Updated Packages (All Hash-Verified Wheels, Zero `--no-build` Bypass)

| Package | Version | Installed Size | License |
|---|---|---:|---|
| `faster-whisper` | `1.2.1` | `1.32 MiB` | `MIT` |
| `librosa` | `0.11.0` | `0.95 MiB` | `ISC` |
| `scipy` | `1.17.1` | `105.02 MiB` | `BSD-3-Clause` |
| `audioread` | `3.1.0` | `0.06 MiB` | `MIT` |
| `av` | `18.1.1` | `77.16 MiB` | `BSD-3-Clause` |
| `cloudpickle` | `3.1.3` | `0.07 MiB` | `BSD-3-Clause` |
| `ctranslate2` | `4.9.4` | `66.62 MiB` | `MIT` |
| `decorator` | `5.3.2` | `0.03 MiB` | `BSD-2-Clause` |
| `filelock` | `4.6.2` | `1.10 MiB` | `MIT` |
| `flatbuffers` | `26.12.11` | `0.10 MiB` | `Apache-2.0` |
| `fsspec` | `2026.9.0` | `0.77 MiB` | `BSD-3-Clause` |
| `huggingface-hub` | `2.8.0` | `3.33 MiB` | `Apache-2.0` |
| `joblib` | `1.6.0` | `0.88 MiB` | `BSD-3-Clause` |
| `lazy-loader` | `0.6` | `0.02 MiB` | `BSD-3-Clause` |
| `llvmlite` | `0.50.0` | `115.90 MiB` | `BSD-2-Clause` (Anaconda Inc.) |
| `msgpack` | `1.2.4` | `0.18 MiB` | `Apache-2.0` |
| `narwhals` | `2.31.0` | `2.05 MiB` | `MIT` |
| `numba` | `0.68.1` | `11.69 MiB` | `BSD` |
| `onnxruntime` | `1.32.0` | `48.20 MiB` | `MIT` |
| `platformdirs` | `4.16.0` | `0.66 MiB` | `MIT` |
| `pooch` | `1.9.0` | `0.31 MiB` | `BSD-3-Clause` |
| `pyyaml` | `6.0.5` | `0.47 MiB` | `MIT` |
| `scikit-learn` | `1.9.1` | `25.94 MiB` | `BSD-3-Clause` |
| `soxr` | `1.2.0` | `1.00 MiB` | `LGPL-2.1-or-later` |
| `threadpoolctl` | `3.8.0` | `0.11 MiB` | `BSD-3-Clause` |
| `tqdm` | `4.70.2` | `0.27 MiB` | `MPL-2.0 AND MIT` |
| `urllib3` | `2.8.1` | `0.44 MiB` | `MIT` |

- **Total site-packages footprint of above packages on `D:`:** `464.63 MiB`
- **GPL/AGPL Python wheels pulled:** None (external `ffmpeg 9.0-full_build` runs strictly out-of-process via `subprocess.run(..., shell=False)` per `D13`).
- **Offline model verification:** `WhisperModel("small.en", device="cpu", compute_type="int8", local_files_only=True)` with `HF_HUB_OFFLINE=1` loaded cached `C:\Users\ianmy\.cache\huggingface\hub\models--Systran--faster-whisper-small.en` in `4531.0 ms` (zero network download).
- **Disk safety (`D23`):** `C:` free = `59.23 GB` (`>= 50 GB` floor), `D:` free = `277.25 GB`.

## Exact Uninstall / Removal Step
```powershell
uv --no-config pip uninstall --python D:\Plans\hexGenieOS\runtime\python\Scripts\python.exe faster-whisper librosa scipy audioread av ctranslate2 llvmlite numba onnxruntime pooch scikit-learn soxr threadpoolctl
```

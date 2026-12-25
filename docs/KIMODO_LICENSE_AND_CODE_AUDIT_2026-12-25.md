# Kimodo License & Custom-Code Security Audit (Read-Only)

- **Date:** 2026-12-25
- **Work Order:** `HX-MESH-V4-WAVE2-20261225`
- **Disposition:** `HOLD`
- **Legal Clearance:** `NOT_GRANTED` (`D13` requires counsel/owner sign-off; agents never clear licenses)
- **Sandbox Code Review:** `NOT_RUN` (no upstream code or weights downloaded, cloned, imported, or executed)
- **Hardware / Inference Testing:** `NOT_RUN`

> [!WARNING]
> This document records publicly available metadata findings only. It is **not** a legal opinion, **not** license clearance, and **not** approval to clone, install, or run any upstream Kimodo or adapter repository.

## 1. Upstream Components Reviewed (Metadata Only)

| Component | Declared License | Key Technical Facts (from public listings) |
|---|---|---|
| `nvidia/Kimodo-SOMA-RP-v1` / `v1.2` (Hugging Face motion weights) | **NVIDIA Open Model License** (`license:other` on HF — not an OSI-approved license) | Text-to-3D humanoid motion diffusion model ([HF model card](https://huggingface.co/nvidia/Kimodo-SOMA-RP-v1)); permits commercial digital human, simulation, and game-dev use subject to NVIDIA Open Model License terms, trustworthy-AI requirements, and redistribution conditions requiring counsel review under `D13`. |
| `nv-tlabs/kimodo` (GitHub runtime) | Upstream runtime repo ([GitHub repo](https://github.com/nv-tlabs/kimodo); check exact commit LICENSE during sandbox audit — not cloned here) | Referenced by adapter README via unpinned `git+https://github.com/nv-tlabs/kimodo.git`. |
| `ubaada/kimodo-qwen-adapter` (GitHub) / `ubaada/kimodo-qwen3-0.6b-adapter` (Hugging Face) | **Apache-2.0** (declared on [HF card](https://huggingface.co/ubaada/kimodo-qwen3-0.6b-adapter) and [GitHub repo](https://github.com/ubaada/kimodo-qwen-adapter)) | Swaps the Llama-3-8B text encoder for `Qwen3-Embedding-0.6B` with a ~67 MB adapter, cutting reported **total** VRAM (text encoder + Kimodo motion model) from ~17.2 GB down to ~2.43 GB fp16 (~0.85 GB in 4-bit via `bitsandbytes`); ships custom Python scripts `kimodo_qwen_encoder.py` and `kimodo_glb.py` for text-to-GLB character animation. |

*Metadata accessed via web search on 2026-12-25 (no repositories cloned, no weights downloaded, no code executed).*

## 2. Concrete Blockers Preventing Immediate Adoption

1. **Custom model code (`AGENTS.md` Pins HOLD):**
   - `kimodo_qwen_encoder.py` and `kimodo_glb.py` are third-party custom model/loader scripts. Under `AGENTS.md` Pins ("Custom model code is HOLD until reviewed in a sandbox", no `trust_remote_code`), neither file may be imported or executed until inspected inside an isolated sandbox at a pinned commit SHA.
2. **Unpinned supply-chain installation instructions:**
   - The adapter's published quickstart installs `requirements.txt`, `pygltflib`, `bitsandbytes`, and `git+https://github.com/nv-tlabs/kimodo.git` without commit SHAs, wheel hashes, or `--no-build`. That violates `AGENTS.md` Pins (`uv pip install --require-hashes --no-build -r <lock>` and `pins.yaml`).
3. **License composition & `D13` boundary:**
   - Combining an `Apache-2.0` adapter (`ubaada/kimodo-qwen3-0.6b-adapter`), `NVIDIA Open Model License` motion weights (`license:other`, non-OSI), `nv-tlabs/kimodo` runtime code, `Qwen3-Embedding-0.6B`, and transitive deps (`bitsandbytes`, `pygltflib`, SOMA skeleton/rigging terms) creates redistribution and attribution obligations that cannot be dispositioned by an agent.
   - Weight format integrity (confirming safetensors only, zero pickle `.pt`/`.pth`/`.bin` checkpoints outside the two exact owner exemptions) has **not** been inspected because no weights were fetched.
4. **7-day age & pin tracking (`A6.5`):**
   - No immutable commit SHA, release date, or SHA-256 weight digest has been pinned into `pins.yaml`.
5. **Existing verified alternative already in repo:**
   - The MotionBricks god-walk pipeline (`a2077ea`, `pipelines/pantheon_3d/`) already covers Pantheon character walk animations inside this repository without adding an unreviewed external motion stack.

## 3. Recommendation

Keep Kimodo and `ubaada/kimodo-qwen-adapter` at **`HOLD`**. Do not clone, install, or bundle either into HexGenieOS or any OS image.

## 4. Pre-Adoption Sandbox Checklist (If Owner Wants to Evaluate Later)

1. Pin exact commit SHAs for `ubaada/kimodo-qwen-adapter` and `nv-tlabs/kimodo` (confirm each commit satisfies the 7-day supply-chain age gate).
2. Perform a read-only fetch into an isolated, non-repo scratch directory with network disabled after download.
3. Run static/AST audit over `kimodo_qwen_encoder.py`, `kimodo_glb.py`, and `nv-tlabs/kimodo` checking for `pickle`, `torch.load(..., weights_only=False)`, `eval`/`exec`, `subprocess`, dynamic imports, and outbound network calls.
4. Inspect every weight artifact header and record SHA-256 digests; admit only GGUF or safetensors via `tools/admit_model.py` (reject any pickle files).
5. Build a hash-pinned requirements lockfile (`uv pip install --require-hashes --no-build`) and verify zero unapproved GPL/AGPL transitive libraries.
6. Obtain written owner/counsel sign-off (`D13`) on the NVIDIA Open Model License and redistribution terms before any shipping or bundling use.

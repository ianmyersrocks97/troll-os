# Kimodo adapter boundary (`HOLD`)

`nvidia/Kimodo-SOMA-RP` and `ubaada/kimodo-qwen-adapter` stay at **HOLD**.

Authoritative audit: `docs/KIMODO_LICENSE_AND_CODE_AUDIT_2026-12-25.md`

- Disposition: `HOLD`
- Legal clearance: `NOT_GRANTED` (`D13` requires counsel/owner sign-off)
- Sandbox code review: `NOT_RUN`
- Hardware / inference testing: `NOT_RUN`

This directory contains documentation only. It does **not** vendor, clone, download, import, or execute Kimodo runtime code, adapter scripts (`kimodo_qwen_encoder.py`, `kimodo_glb.py`), or model weights.

## What the factory does today

`pipeline/kimodo/batch_generate.py --backend procedural` (alias `--bake-procedural`) writes deterministic glTF 2.0 `.glb` clips for the four starter abilities. That path does not call Kimodo.

`--backend kimodo` exits with an explicit `HOLD` error unless **both** of these are present:

1. `--sandbox-override`
2. `--pinned-manifest` pointing at a local pin file

Even then the baker never downloads weights or packages. Missing local pins stay blocked.

## Pre-adoption sandbox checklist

Copied from the 2026-12-25 audit. Agents do not clear licenses.

1. Pin exact commit SHAs for `ubaada/kimodo-qwen-adapter` and `nv-tlabs/kimodo` (7-day supply-chain age gate).
2. Read-only fetch into an isolated, non-repo scratch directory; disable network after download.
3. Static/AST audit of `kimodo_qwen_encoder.py`, `kimodo_glb.py`, and `nv-tlabs/kimodo` for `pickle`, `torch.load(..., weights_only=False)`, `eval`/`exec`, `subprocess`, dynamic imports, and outbound network calls.
4. Inspect every weight artifact header, record SHA-256 digests, and admit only GGUF or safetensors via `tools/admit_model.py`. Reject pickle checkpoints.
5. Build a hash-pinned lockfile (`uv pip install --require-hashes --no-build`) and confirm zero unapproved GPL/AGPL transitive libraries.
6. Obtain written owner/counsel sign-off (`D13`) on the NVIDIA Open Model License and redistribution terms before any shipping or bundling use.

Until every item above is recorded as complete by the owner, keep using the procedural baker.

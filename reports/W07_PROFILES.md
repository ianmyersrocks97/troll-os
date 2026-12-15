# W07 offline profiles for the two S0-02 artifacts

**EXTEND** [the S0-05 checker](../ops/check_s0_05_routes.py) per [Acquisitions](../docs/ACQUISITIONS.md). LiteLLM still owns routing. [Admission](../tools/admit_model.py) remains separate. This command checks bytes and structure only. Runtime eligibility is unknown and inference is **NOT_RUN**.

## What was measured

Both exact local files matched the [pins](../pins.yaml#L3629-L3662), the immutable public S0-05 capture and the earlier W07 preflight. Both had GGUF v3 little-endian directories. These are counts of tensors, irrespective of size.

| Pinned artifact | Bytes | Architecture | Declared context | Attention / KV heads | File type | Fields / tensors | Directory counts |
|---|---:|---|---:|---:|---|---:|---|
| Nanbeige4.3-3B-Q4_K_M.gguf | 2,793,675,360 | nanbeige | 524,288 | 48 / 8 | 15 MOSTLY_Q4_K_M | 41 / 201 | 88 Q4_K, 12 Q5_K, 52 Q6_K, 4 Q8_0, 45 F32 |
| gpt-oss-20b-MXFP4.gguf | 12,109,565,632 | gpt-oss | 131,072 | 64 / 8 | 38 MOSTLY_MXFP4_MOE | 33 / 459 | 72 MXFP4, 98 Q8_0, 289 F32 |

| Artifact | Pinned upstream revision | Measured SHA-256 |
|---|---|---|
| Nanbeige | `fe50591c889c2beeb957f0bc39a9bec23783846f` | `13e6af49c47760a4f05cb438ca6d0828ff351f937e9f3fd78ae87a54b23c67d8` |
| GPT-OSS | `21f8a86825e36be34d24601e6d5ab45e2d366f4b` | `65d06d31a3977d553cb3af137b5c26b5f1e9297a6aaa29ae7caa98788cde53ab` |

The [GGUF specification](https://github.com/ggml-org/ggml/blob/master/docs/gguf.md) distinguishes the file declaration, training context and tensor directory. Interpret IDs using the pinned b12977 [file and tensor enums](https://github.com/ggml-org/llama.cpp/blob/1579b02545274244eb159d204218d8dfab37baf0/gguf-py/gguf/constants.py#L7523-L7610) and [GGML types](https://github.com/ggml-org/llama.cpp/blob/1579b02545274244eb159d204218d8dfab37baf0/ggml/include/ggml.h#L237). [Q5_K is type 13](https://github.com/ggml-org/llama.cpp/blob/1579b02545274244eb159d204218d8dfab37baf0/gguf-py/gguf/constants.py#L7535), which supplements the abbreviated preflight key. Neither file is uniform. These counts establish no effective precision, compute format, usable runtime window, throughput or memory requirement. No tensor values were decoded.

## What the gateway requests

The [LiteLLM configuration](../scaffold/config/litellm.config.yaml) maps `hive-default` to the incumbent first, with `local-second` as configured fallback. The direct alias `incumbent` targets the same primary. The projections are fixed to the exact two configuration digests shared by both captures. Config commands are inert.

| Route | LiteLLM model / backend ID | Configured local server | Context and thinking evidence |
|---|---|---|---|
| hive-default primary, incumbent | `openai/openai/gpt-oss-20b` / `openai/gpt-oss-20b` | LM Studio on loopback 1234 | The config comment mentions saved 8,192. Actual context, settings and thinking are unknown. |
| local-second | `openai/nanbeige4.3-3b` / `nanbeige4.3-3b` | [llama-swap v282 on loopback 8080 to llama-server b12977](../scaffold/config/llama-swap.yaml#L8-L23) | The command names the Nanbeige file, 4,096 context, one slot and reasoning off. Actual process, slot capacity and reasoning execution are unknown. |

The S0-05 checker expects `reasoning_effort=low` in a comparison request. The gateway permits parameter dropping. There is no evidence here that either server received or honored the request. Admission is the prior recorded S0-02 status only. No admission rerun, licensing decision, server identity check or model change occurred. A prior HTTP 200 and a single 352 MiB free GPU sample below the earlier 2,048 MiB floor in the preflight establish neither current health nor a scheduling decision.

## Historical public development controls

`historical()` checks `ledger/overseer/packets/S0-05/a1/s9-public-route-evidence.json` (SHA-256 `00702de20919f122f97426495709d6ea624d5db944914214e274a0aea574db55`). [S0-05 remains BLOCKED](../docs/S0_05_ROUTES.md). Each row is a reported aggregate. Current artifact hashes cannot identify what bytes a server used in a prior run.

| Observation | Requested | GPT-OSS | Nanbeige | Correct |
|---|---|---:|---:|---:|
| SQL baseline | hive-default | 13 | 3 | 16/16 |
| SQL direct control | local-second | 0 | 16 | 11/16 |
| Extraction baseline | hive-default | 14 | 0 | 0/14 |
| Extraction direct | local-second | 0 | 14 | 0/14 |
| SQL fault | hive-default | 5 | 11 | 11/16 |
| SQL metadata rerun | local-second | 0 | 16 | 11/16 |

The baseline was mixed. The fault receipt describes a graceful stop after five samples, eleven later Nanbeige responses, HTTP 200 throughout and identical restoration. The aggregate cannot independently establish sequence, per-sample identity, switching, crash behavior or recovery. Original fault OTLP retained startup tags. The metadata rerun covers the same task and cannot recover attribution. Repair and independent VERIFY remain outstanding. Historical wall times cover complete runs. GPU minutes and peak VRAM cover sampled whole-device activity. Token usage, TTFT, decode rate, OBS attribution and individual verdicts remain unknown.

## Repeat and limits

From the Windows worktree root with Python 3.11, run `python -IB ops/check_model_profiles.py` for the fixed JSON projection. It accepts no arguments. The packet `ledger/overseer/packets/W07/a1/s9-model-identity.json` must match SHA-256 `340aa0d4029e2bad271ecbb21c9529d7b2242c0c159791dcff00394b09059842`. Its digest anchors the public capture, both configs, pins and the two identities. Both files must be distinct, regular and single-linked. The check rejects reparse points and compares ancestor identities plus path and handle device, file ID, length and modification time across the comparison. These are point checks, with no atomic snapshot or future guarantee.

One real run streamed 14,903,240,992 model bytes sequentially in 11.473 s including checks. This timing depends on cache and host load. Reads use 1 MiB chunks and at most one 16 MiB prefix for parsing after digest verification. Each control is capped at 256 KiB. The checker bounds keys, strings, arrays, dimensions and products, requires unique names, and accounts for every aligned tensor span. It skips opaque string contents without interpreting templates or tokens. The format subset deliberately rejects unsupported structures. STOP markers at the root, `ledger/overseer` or this task packet and a 180 s deadline are checked cooperatively between reads. Peak RAM and VRAM were unmeasured.

Run `python -IB ops/test_model_profiles.py test` for one real pass. Replace `test` with `contract` or `security` for constructed directories, historical checks and in-memory tampering without reading weights. A missing, changed, substituted or aliased alternate refuses the entire pair with a nonzero exit. There is no substitute route. To revert to the earlier offline check, omit this companion and run `python -IB ops/test_s0_05_routes.py test` with the original public capture. This leaves runtime state, defaults and admission untouched.

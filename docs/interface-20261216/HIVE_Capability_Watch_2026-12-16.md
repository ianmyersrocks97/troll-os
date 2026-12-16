# HIVE Capability Watch — December 16, 2026

## Target environment

- RTX 5070 Ti, 16 GB VRAM; 64 GB RAM.
- Prioritize local/offline execution, small specialists, CPU offloading and reusable task engines.
- Preserve incumbent components and MOM Inc dependencies. No downloads or installations authorized by this report.

## Ranked candidates

| Rank | Technology | Capability | Priority |
|---|---|---|---|
| 1 | llama.cpp b13355 | CPU inference and context efficiency | Critical |
| 2 | Phonon 4.5M–13M | Lightweight speech synthesis | Very high; licensing restricted |
| 3 | Diffusers.js | Cross-device creative engines | Very high |
| 4 | Nemotron 3.5 Decision 8B | Agent routing and decision-making | High |

The preceding watch report identifies December 15, 2026 as the release date for all four candidates. This handoff transcribes that report; release claims and benchmarks have not been independently reverified during conversion.

## 1. llama.cpp b13355 — CPU inference

Tiled flash attention with quantized and mixed-precision KV caches on CPUs. No additional model weights required.

### Reported benchmarks

Qwen3-8B Q4_K_M, Xeon Silver 4210R, 10 threads, 4,096-token context, flash attention enabled:

| KV cache | Previous tokens/s | Updated tokens/s |
|---|---:|---:|
| Q8/Q8 | 10.33 | 30.76 |
| Q4/Q4 | 8.06 | 28.75 |
| Q8/Q4 | 7.96 | 29.90 |

| Hardware/model | Peak prefill improvement |
|---|---:|
| Xeon / Qwen3 8B | 3.76× |
| Xeon / Qwen3.5 4B | 2.57× |
| Snapdragon 8 Elite / Qwen3 8B | 2.48× |
| Snapdragon 8 Elite / Qwen3.5 4B | 1.72× |

Earlier b13344 Blackwell CUDA optimization reportedly achieved up to 8% faster MoE prefill on RTX PRO 6000. These results are not RTX 5070 Ti measurements; improvements principally concern prefill, not generation.

- **License:** MIT; commercial redistribution permitted with copyright and license notices.
- **Requirements:** Existing GGUF weights; Windows, Linux and ARM64 builds. No mandatory GPU allocation. Binary size and incremental memory unverified.
- **Role:** CPU specialists, persistent contexts, phone workers, reduced GPU contention.
- **Provenance:** Reported signed release commit and artifact attestations; prerelease. Verify before admission.
- **Validation:** Compare incumbent and isolated candidate at identical 2K, 4K, 8K and 16K contexts. Measure prefill, generation, cache memory, quality and concurrent throughput.

Sources: [Release/download](https://github.com/ggml-org/llama.cpp/releases/tag/b13355) · [CPU optimization](https://github.com/ggml-org/llama.cpp/pull/33664) · [Blackwell optimization](https://github.com/ggml-org/llama.cpp/pull/34769) · [License](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE)

## 2. Phonon — miniature speech synthesis

| Model | Quantized storage | Pi 5 single-core speed | iPhone 16 Pro ANE | Mac M5 Pro single-core | Pi 5 first audio |
|---|---:|---:|---:|---:|---:|
| 4.5M | 11.5 MB | 9.6× | 86.2× | 93.5× | 12 ms |
| 6.8M | 14.6 MB | 9.2× | 81.5× | 88.5× | 16 ms |
| 13M | 22.1 MB | 8.5× | 77.3× | 82× | 24 ms |

Reported developer measurements; speed is a multiple of real time. The 13M model reportedly reduces difficult-sentence WER from 2.08% to 1.83% against its larger predecessor.

- **License:** CC BY-NC 4.0 weights. Noncommercial redistribution with attribution under license terms; commercial distribution requires separate permission or replacement.
- **Requirements:** Q8 GGUF; CPU-capable; estimated 64–256 MB RAM allowance excluding host application. Python, browser, Swift, Android and C runtimes reported. English checkpoints; offline inference after acquisition.
- **Role:** Butler, Pantheon characters, phones, wearables, car assistants and robot companions.
- **Limitations:** Commercial licensing blocker; custom voice preparation may involve an online service. Verify runtime license separately.
- **Validation:** Compare Kokoro and Pocket TTS for intelligibility, pronunciation, first-audio latency, CPU usage and concurrent speech. Research only until license resolved.

Sources: [4.5M weights](https://huggingface.co/gradium/phonon-4.5m-en-9voices) · [6.8M weights](https://huggingface.co/gradium/phonon-6.8m-en) · [13M weights](https://huggingface.co/gradium/phonon-13m-en) · [Runtime source](https://github.com/gradium-ai/xn-ptts)

## 3. Diffusers.js — browser-native creative runtime

JavaScript/WebGPU engine for supported image, video and music generation, editing, upscaling, LoRA loading and modular pipelines. Proposed architecture: HexGenieOS interface → interchangeable creative runtime → local WebGPU compute.

| Model | Reported speed vs Python Diffusers |
|---|---:|
| FLUX.3 Klein | 1.18× |
| Qwen-Image 2.1 Turbo | 1.14× |
| Kandinsky ImageSR | 1.02× |
| DreamLite | 1.01× |
| Wan 2.1 | 1.00× |

Reported Apple M4 Max denoising-step benchmarks using experimental WebGPU features; exclude loading and encoding. Not evidence of superiority over NVIDIA CUDA.

- **License:** Apache 2.0 engine, MIT GGUF decoding components; retain notices. Individual model and adapter licenses separate.
- **Requirements:** WebGPU browser, JavaScript runtime; model-dependent memory and storage, typically several GB of weights. CPU offloading reported. Package footprint unverified.
- **Role:** Reusable creative engine across device clients, rather than separate applications for each modality.
- **Limitations:** Preview API; no confirmed RTX 5070 Ti benchmark. Do not enable unsafe browser features in production.
- **Validation:** Compare existing Python pipelines with identical checkpoints and seeds; measure startup, peak VRAM, quality, offline operation and memory recovery after unloading.

Sources: [Repository](https://github.com/huggingface/diffusers.js) · [npm](https://www.npmjs.com/package/@huggingface/diffusers) · [Technical announcement](https://huggingface.co/blog/diffusersjs)

## 4. Nemotron 3.5 Decision 8B — decision specialist

Selects among supplied options in a single forward pass instead of generating lengthy reasoning.

| Specification | Reported value |
|---|---|
| Parameters | 8.49B |
| Precision | Mixed NVFP4, FP8, BF16 |
| Weight storage | 7.09 GB / 6.60 GiB |
| Estimated runtime VRAM | 9–12 GiB at bounded contexts |
| Architecture | Bidirectional attention |
| Backends | vLLM, SGLang |
| Hardware | NVIDIA Blackwell |
| License | OpenMDW 1.1 |

| Evaluation | Reported score |
|---|---:|
| When2Call accuracy | 95% |
| BFCL exact accuracy | 98.05% |
| API-Bank accuracy | 92.32% |
| ToolRet nDCG@10 | 69.75% |

Reported separate Artificial Analysis and Hugging Face evaluations of NVFP4 in throughput mode. Scores across tasks are not directly comparable; contamination concerns apply.

- **License:** OpenMDW 1.1; commercial use, modification and redistribution permitted subject to license/origin notices, termination provisions and third-party rights obligations. Verify exact checkpoint terms.
- **Role:** Routing, tool selection, escalation, agent assignment and workflow decisions.
- **Limitations:** Large VRAM allocation for a router; cannot replace deterministic permissions or independent verification.
- **Security:** Pin and review runtime code; avoid unrestricted remote-code execution.
- **Validation:** Compare against Laya and smaller routers on at least 500 representative tasks. Measure accuracy, calibration, avoided large-model calls, total tokens and memory contention.

Sources: [NVFP4 weights](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Decision-8B-NVFP4) · [BF16 weights](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Decision-8B-BF16) · [License](https://github.com/OpenMDW/OpenMDW/blob/main/1.1/LICENSE.OpenMDW-1.1)

## Integration order and admission gates

1. llama.cpp: isolated benchmarking first.
2. Phonon: research only until commercial licensing is resolved.
3. Diffusers.js: evaluate as interchangeable creative runtime.
4. Nemotron Decision: challenge incumbent routing; promote only on net system benefit.

For every candidate, verify official artifact availability, release date, hashes, exact licensing, dependencies and benchmark methodology before acquisition. Inventory existing capabilities first to avoid duplication. Use bounded role packets, relevant retrieval only, rolling summaries, hard context/token limits and measurable token efficiency. Record peak RAM/VRAM, disk usage, latency, quality, concurrency and total token cost. Keep rollback paths and preserve protected dependencies. Do not promote on vendor benchmarks alone.

## Audit limitations

No downloads, installations, local tests or repository modifications were performed. Hardware allocations are estimates where indicated. Installed versions were not independently inspected. The original watch reported no additional sufficiently verified candidates in OCR, robotics, symbolic solvers, compilers, optimization or simulation. Previous findings were excluded unless materially updated. This Markdown conversion preserves the preceding report's claims and source URLs without independently verifying them.

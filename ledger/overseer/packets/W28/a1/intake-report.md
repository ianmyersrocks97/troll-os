# Acquisition results | 15 December 2026

**Eight new verified downloads, one verified reuse and two metadata-only records.** The [11-row ledger](intake.json) records paths, exact revisions, file hashes, upstream pins, source bytes, expanded sizes where measured, terms, fallbacks and admission tests. [Prior targets](queue-crosswalk.json) remain a separate inventory. [Intake limits](limits.json) and the [DMDR-only allocation](dmdr-limits.json) preceded their transfers.

The retained intake record accounts for 14,357,604,743 bytes of selected sources and metadata, excluding preexisting DeerFlow. The transfer wrote one private partial object and renamed it on verification. It did not duplicate model files into a package cache. No incumbent files were overwritten. Returning to the incumbent requires no restore bytes. Expanded sizes describe the downloaded objects, not runtime dependencies or inference memory. No cold material is in the Git repository.

| Watch | Selected revision | What was verified | What prevents a trial |
| --- | --- | --- | --- |
| [SPECTER3-small](https://huggingface.co/allenai/specter3-small) | `8a5075f07237` | 236 BF16 tensors, tokenizer and pooling configuration | Unadmitted CPU stack, incomplete model terms chain, no frozen in-domain labels. Keep Pantheon BM25. |
| [LangChain](https://pypi.org/project/langchain/1.7.0/) | 1.7.0 and 1.6.0 | Two 39-package no-build locks and selected wheels, with age and advisory review | Both releases were within seven days. No admitted isolated environment or independently labeled 500-entry set. Keep native permission-filtered lookup. |
| [Kanana](https://huggingface.co/kakaocorp/kanana-2-o-1.3b/blob/183742962bc66e7900ecb3250541bda00767eecb/LICENSE) | `183742962bc6` w4a16 | 2,398 stored tensors plus loader source and configuration | Custom code, vLLM plugin, media rights, GPU headroom and integration terms remain open. No perception benchmark. |
| [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13267) | b13267 / `fe1563f36b91` | Windows CUDA 13.5 archive and runtime pair | Current runner remains b12977. No admitted replacement, spare lease or reviewed serving template. [GGUF comparison](template-comparison.json) found an exact Nanbeige match and a different GPT-OSS template. Different text does not establish compromise. |
| [LongCat](https://huggingface.co/meituan-longcat/LongCat-AudioDiT2-AR-2.5B/tree/c4be98d96c6761c1a21e30a5eae24d27bd3adef9/dmdr) | `c4be98d96c67` | All three DMDR shards, tokenizer, index and notices. 11,894,689,260 bytes in the selected set. | No admitted synthesis stack, spare GPU lease or unseen timing set. Keep W13 Microsoft Zira Desktop. No audio generated. |

| Screenshot | Selected revision | What was verified | What prevents a trial |
| --- | --- | --- | --- |
| [DeerFlow](https://github.com/bytedance/deer-flow/releases/tag/v2.2.0) | v2.2.0 / `58fc5bd5b8e6` | Reused TGT-07. Rechecked commit, tree, Git integrity, dependency manifests and [release date](deerflow-date.json). | No approved runtime, project Docker boundary or digest-pinned sandbox image. Preserve HIVE research. |
| [LayerGen](https://github.com/cocktailpeanut/layergen/tree/73e6f2679e57b7f7a43dcdc0d3317d5d36f2fe12) | `73e6f2679e57` | Launcher archive and 39 source entries. Three model hashes checked against publisher metadata. | The 19,242,646,516-byte model set was not downloaded. No admitted ComfyUI stack, GPU lease or owned evaluation set. GPL distribution question separate. |
| [PicoClaw](https://github.com/sipeed/picoclaw/releases/tag/v0.3.1) | v0.3.1 / `2cf030d2fd3b` | Windows binary archive, checksums, Go manifests | [OSV](advisories.json) matched GO-2026-5187, GO-2026-5867 and CVE-2026-16081. Require a reviewed fixed build and proof that unwanted channels and tools are off. RSS unmeasured. |
| [Origin Pilot](https://qcloud.originqc.com.cn/document/origin-pilotos-en/rst/04.6_License_Verification.html) | HTTPS snapshot `b13e87ebceff` | Public documents only. No authenticated package. | Vendor activation and the [deployment stack](https://qcloud.originqc.com.cn/document/origin-pilotos-en/rst/02.2_Software_Dependencies.html) are out of scope. Simulator unrun. No backend or physical quantum device. |
| [Openjutsu](https://github.com/D3voz/openjutsu) | `7fe118bb5a61` | 103 source entries, including normalization confirmed against the publisher blob, plus lock | [H3 terms](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/12253298adb81e36757eabebb81d2ba1c0cc70cc/LICENSE) do not establish eligibility here. Seven advisory matches for Next 16.4.2. No H3 or SAM weights, media or swap. |
| [DeepSeek](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214) | `1589ebaad349` | License, card, config, shard index only | 510,311,320,090 listed repository bytes. Even ideal 2-bit packing for 552B parameters would require 138 GB before overhead. No shards or cloud fallback. |

**No candidate was installed, activated, benchmarked, admitted or cleared to redistribute.** The [owner installation rule](../../../../../decisions/OWNER_2026-12-12.md) is limited to S0-02 pins. No untrusted code was run. [Static review](static-review.json) inventories possible hooks and dependencies. [Tensor checks](tensor-audit.json) cover layout and index consistency. [OSV and release records](advisories.json) contain 136 queries. Neither these controls nor a blank result establishes supply-chain safety. Signatures remain unverified. No private keys were retained.

## Separate workflow finding

Installed CLI help advertised diagnostic and restricted-mode switches. No unknown slash command was run. No matched A/B data or attributable token counters were available for the proposed instruction comparison. The [evaluation plan](evaluation-freeze.json) records the metric. There is no savings estimate or adoption decision.

## Final readback

[Readback of all retained files](intake-recheck.json) matched 83 indexed objects, including six pieces of associated material and two generated lock files. The 14,357,604,743 transfer bytes plus 183,354 bytes of generated locks give 14,357,788,097 indexed bytes. Two lock inputs and two extra local copies of the same Origin documents account for another 49,760 bytes. Total file length on disk is 14,357,837,857 bytes, excluding prior DeerFlow. This is a content count. No inference-memory or filesystem allocation estimate is implied.

The first extra readback stopped on a lock record using the field `path`. The complete check normalized both path formats and compared all hashes to the saved inventory. It kept the original inventory unchanged.

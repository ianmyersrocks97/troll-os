# Focus 20 · Local measurements and evidence

## What was measured

The December 20 Windows trial used the RTX 5070 Ti with 16,303 MiB reported by the driver. The only model timed was the admitted Nanbeige4.3-3B Q4_K_M on llama-swap, 4,096 context and one slot. The trial saved the idle LM Studio instance, freed that instance, warmed up Nanbeige with two tokens, timed one 16-token response, stopped the trial service and restored the original instance. The restored model key, instance ID, MXFP4 variant, 8,192 context, parallelism of four, idle state, empty queue and lack of a TTL all matched. No model was installed.

| Observation | Value |
| --- | ---: |
| Free before swap | 3,816 MiB |
| Free after evicting the incumbent | 14,970 MiB |
| Free after load | 11,676 MiB |
| Warmup time to first token | 3,406 ms |
| Short response time to first token | 203.3 ms |
| Short response elapsed | 325.9 ms |
| Throughput including prompt time | 49.09 tokens/s |
| Free after probe | 11,685 MiB |
| Free after restoration | 3,815 MiB |

The short run is one observation. Longer prompts, additional models, media generation and simultaneous workloads still need their own measurements. The saved fit table records the trial while the incumbent was unloaded. Its measurements come from the Windows workstation. They do not demonstrate a GPU inside a Debian guest. The default table and the Model Seats API omit process names, weight paths, endpoints and open-ended server diagnostics. The roster supplies current license rules. A server's catalog can include weights with no resident instance. Only a positively identified, ready resident is eligible for timing. A response missing a valid usage count yields no throughput.

### Repeating the read-only checks

Use the pinned Python runtime in the repository root. Choose a fresh output path each time.

```sh
python -B tools/gpu_coexistence.py --out headroom.json
python -B tools/capability_tracker.py --id HIVE-298 --out ledger.json
```

The headroom report takes a lease, inspects local loopback services and connector state and samples available VRAM before and after. It performs no inference. The incumbent left 3,759 MiB free in the separate media check. The 2,048 MiB reserve precluded the 8,000 MiB ComfyUI and 10,000 MiB TripoSR requests. ComfyUI was unavailable and the TripoSR installation lacked the weights. Wan2GP is an external job plan. Fast-SAM-3D-Body is held for weight rights. All four generation results remain NOT_RUN.

For already admitted resident models, `python -B -m scaffold.gateway.model_fit_trial --live-probe --out trial.json` actively sends short timing requests. Use a fresh private output name outside the repository. An explicit diagnostic file includes local paths and server observations. Keep the accepted table intact. Foreground activity, voice priority and conflicting tenants can prevent measurement. This command does not perform the controlled eviction or prove restoration. Do not change an unrelated service to make a headroom test pass.

### License and artifact gates

The [base license](https://huggingface.co/Qwen/Qwen4-35B-A3B/blob/c93e56b88723044caa5fb44d752795e41f7a0cc8/LICENSE) is Apache-2.0. The [optional drafter model card](https://huggingface.co/Betelgeuse-AI/sagittarius-a/tree/94f939c574afbe8c33aee717997969d8315371c0) declares Apache-2.0. The record distinguishes each upstream source, revision and evidence type. Clearance of the exact quantized artifact and optional drafter still requires the review in [the checkpoint](../../handoffs/betelgeuse_openultron_checkpoint.md). The seat remains `blocked_pending_artifact_review`. Changing a table value cannot grant admission.

## Reading the 500-row report

The tracker extends the existing 620-entry catalog, 500-to-40 map and 40-rank ledger. It rechecks the identifiers, ordering, layer totals, assignments and actual callable references on every run. Use `--source <path>` for an additional comparison against Ian's original S07 Markdown. Output is created exclusively. Exit 0 means the catalog check succeeded, 1 means a catalog gate failed and 2 indicates invalid input or a reporting error.

* The original 500 entries map to 40 ranks. Seven example routes differ from the current catalog. The initial run had 130 resolvable bindings among those 500 and 370 without a binding. A resolved callable establishes importability only.
* Evidence on the existing ranks was 21 repeatably verified, 11 demonstrated, 6 connected and 2 proposed. These are rank totals. Per-capability task results stay NOT_RUN until individually supported. In particular HIVE-298 stays speech-only.
* Field evidence defaults to NOT_RUN. Use `--episodes-db` together with `--episode-public-key` only on an explicitly authorized, checkpointed local snapshot and the trusted verification key. The B1 thresholds are 100 eligible signed episodes including 30 declines across at least 5 source groups. Signatures identify the logger. Confirm actual human origin separately.
* `--verifier-db` reads a separate local checkpoint. Review independent accepts per verifier. For the 5% and 1% stages, the respective minimums are 59 and 299 with a one-sided 95% upper bound meeting the threshold. Same-family adjudication disqualifies the corresponding verifier. Counts alone cannot clear provenance. Never combine independent totals across verifiers.
* No synthetic exercise, project demo, mock provider response or automated CI run can supply the human counts. Input rows, case text and raw identities stay out of the aggregate report.

## Outstanding device checks

Collect the Pixel 10, pairing, phone timing and APK results together after the software work. Keep live capture, AVSR and hand gestures off until the owner initiates a session. Gesture approval remains unavailable. A physical boot or disk write requires a separate device and explicit authorization. The Debian VM checks leave Wi-Fi, Bluetooth, audio, GPU loading and owner-triggered app tests on actual hardware open.

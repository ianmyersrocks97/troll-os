# ANNEX A: Decisions (final for build a2)

| Item | Decision |
|---|---|
| Lift expiry | 30 December 2026, 23:59 America/Los_Angeles |
| Disk | Build may use up to 250 GB. Keep at least 150 GB free on the working volume. Delete disposable images and traces at each handoff |
| RAM | Measure host RAM. Reserve 8 GB for the owner's foreground. Do not run VM, Android emulator and GPU inference together if free RAM would fall below 4 GB |
| GPU | Admit work only when live free VRAM ≥ need + 1 GB |
| Spend | $25 total, $10 per provider, $10 per day, for metered API calls HIVE itself makes. Enforced in code: refuse the call at the limit. No new subscriptions, no purchases |
| External providers | Only those whose credentials already exist in the project router. Add none. Default off |
| Data that may leave the PC | Synthetic and redacted text only. No screen, audio or documents |
| Text models | HIVE ships none. It tests what is installed and assigns roles by measured results |
| Vision model | HIVE selects by fit test. Seed order: Qwen3.5-9B (Q4), Qwen3-VL-4B, Gemma 4 12B. Until one passes the grounding fixture, vision is OFF: accessibility text only |
| Speech | Local Whisper on CPU. English. Push-to-talk with a visible microphone indicator. Bystander audio not retained |
| Automated evaluator | A model family different from the builder, run under a separate OS account `hx-eval` that alone can read the sealed store |
| Human ratings | Owner, one optional 30-minute batch at the end. Marked pending until then. Nothing waits on it |
| Voice in proofs | Prerecorded audio files, labelled scripted. One optional live owner session at the end, labelled human |
| Host input | HIVE's existing UIA adapter may Drive on the host in allowlisted apps on disposable content after guest gates pass 5 consecutive runs. Freefall on the host is Guide and dry-run only this build |
| Allowlisted apps | The Notes workflow application (resolve from the repo and record its executable), Windows Notepad, the slide application used for workflow 2, HIVE and Genie fixture windows. Nothing else |
| Write scope | Repo worktrees, `<repo>/.deps/`, `<repo>/artifacts/`, `<repo>/guests/` (use existing repo conventions if they differ). Everything else on the machine is read-only |
| Named protected paths | User profile folders, OBS configuration, LM Studio configuration and models, every MOM Inc repository, asset and APK outside this repo |
| Overlay in OBS | Visible. Mask it out of perception frames instead of excluding it at OS level |
| OBS and Drive | Drive tests may run while OBS records. Never while it streams |
| Second computer | None. Cross-device means host, guest VM and Android emulator |
| Android | Dedicated API 35 emulator, debug key, app data cleared between runs. A physical device only if `adb devices` already lists it as authorized |
| Physical boot media | A removable USB drive with volume label `HEXGENIE-SPARE` and at least 64 GB is the only authorized write target. No label, no write. Internal disks are never written this build |
| Primary OS base | Fedora bootc: install, self-update and native rollback. Debian live-build is the try-without-installing image, checked for reset to pristine only |
| Transfer to internal disk | Not this build. Allowed only after Annex E2, E3 and E4 pass on real hardware and a full bundle exists on a drive that is not the target |
| Self-improvement order | Non-weight changes first (recipes, routing, prompts, skill files). Weight training only after one non-weight promotion has passed. The improver does not edit itself |
| Idle-learning data | Redacted consented traces, HIVE's own receipts and synthetic tasks. Never raw screen or audio |
| Promotion | Zero regressions on at least 30 retained tasks, candidate against incumbent |
| License | Apache-2.0 on HexGenieOS and HIVE source, with NOTICE entries for MIT components. MOM Inc brand assets stay all rights reserved. Nothing is published this build |
| Signing | Disposable self-signed key. No production signing |
| Release target | Private local staging only. No public push, registry publish or store upload |
| T3 Code | Latest stable release at build time, pinned by version and manifest hash. Supervised permission mode by default. Telemetry off. Remote access off until the owner pairs a device |
| Missing Letters | Implement the best traceable reading behind a switch that defaults to off. List every assumption in the spec |
| Freefall timebox | 3 distinct methods or 4 hours per OS. Then freeze Freefall on that OS and continue on the existing adapter |
| Trace retention | Redacted traces 14 days. Raw frames and audio never persisted |
| Threshold defaults | `thresholds.json` wins. Where it has no entry, use: stop latency 150 ms p95, MCP call deadline 5 s, pairing revoke 5 s. Label these `default-a2`. Any other metric without a threshold is report-only |

---


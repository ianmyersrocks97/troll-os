# OpenJarvis Architectural Audit Memo (Focus 14 / Phase 5)

**Date:** 2026-12-19  
**Upstream Target:** `https://github.com/open-jarvis/OpenJarvis`  
**Pinned Reference:** Commit `4faf0f1f140b8188908099da8d7f1072a8cc559e` · Release `desktop-v1.0.5` · License `Apache-2.0`  
**Disposition:** `AUDIT_ONLY` (read-only upstream doc/tree inspection; **zero clone, zero install, zero orchestrator import**)  
**Compared Against:** `docs/genesis-1217/v2/HIVE_GenieOS_Consolidated_Spec_v4.md`, `AGENTS.md`, `scaffold/v4_forge/skill_interop.py`, `scaffold/v4_governance/sqlite_ledger.py`, `scaffold/v4_governance/episodes_and_reports.py`, `scaffold/gateway/benchmark_receipt.py`

---

## 1. Executive Verdict

Do **not** import OpenJarvis's orchestrator (`SystemBuilder`), skill manager (`SkillManager`), or telemetry pipeline. HexGenieOS / HIVE v4 (`hx/unified-v3`) already implements stronger, zero-network, hash-pinned equivalents with Cedar `M1–M7`, `EffectFirewall`, Ed25519 user-signed grants (`D10`), and encrypted SQLCipher/AES-GCM memory (`hive-ai` `c199c54`).

Two upstream findings stand out:
1. **Skill contract (`agentskills.io`) is already covered and strictly stricter in HIVE:** `scaffold/v4_forge/skill_interop.py` (`AgentShieldScanner`, `export_promoted_skill`, `import_third_party_skill` with junction/reparse pruning and post-copy TOCTOU re-scan) plus `scaffold/adapters_factory/code_and_skills.py` (read-only 19-pack `SKILL.md` loader) and `AGENTS.md`'s sidecar `hive.capability.yaml` contract already satisfy `agentskills.io` without pulling in OpenJarvis's `SkillManager`, `Catalog XML`, or `Overlay Loader`.
2. **Per-rail energy telemetry (`cpu/gpu/dram/soc` + phase metrics) has one clean, low-risk schema takeaway — while OpenJarvis's default analytics beacon MUST be rejected:**
   - **Adoptable schema field (zero code import):** OpenJarvis separates per-phase energy (`phase_metrics.py`, `energy_nvidia.py`, `energy_rapl.py`, `tokens_per_joule`) into explicit hardware rails (`cpu_j`, `gpu_j`, `dram_j`, `soc_j`). Focus 14 adds an optional, nullable `phase_energy_j` dict (`{cpu_j, gpu_j, dram_j, soc_j}`) directly onto `scaffold/gateway/benchmark_receipt.py` (all rails stay `null` unless measured on local hardware).
   - **Hard security/privacy rejection:** OpenJarvis's `docs/telemetry.md` ships an external **PostHog analytics beacon** (enabled by pressing Enter in its `curl | bash` installer, 365-day remote retention with a persistent installation UUID). Both `curl | bash` installation and any remote analytics beacon directly violate `AGENTS.md` §Pins and Charter `R2` (offline-first, zero silent egress).

---

## 2. Detailed Comparison Matrix

| OpenJarvis Area | Upstream Component (`4faf0f1f`) | HexGenieOS / HIVE v4 Equivalent (`hx/unified-v3`) | Gap / Delta | Recommendation |
|---|---|---|---|---|
| **Skill Contract (`agentskills.io`)** | `src/openjarvis/skills/{types,parser,loader,manager,security}.py`, `docs/architecture/skills.md` (`SkillManifest`, `SkillTool`, `Catalog XML`) | `scaffold/v4_forge/skill_interop.py` (`AgentShieldScanner`, TOCTOU-checked `import_third_party_skill`, `export_promoted_skill`), `scaffold/adapters_factory/code_and_skills.py` (`SKILL.md` loader), `AGENTS.md` (`hive.capability.yaml` sidecar) | HIVE enforces string→string `metadata` + sidecar `hive.capability.yaml` + `AgentShieldScanner` + zero shell execution; OpenJarvis's `SkillManager` ties into its own `SystemBuilder` agent loop. | **SKIP / ALREADY_BUILT** — keep HIVE `skill_interop.py` authoritative. |
| **Continuous Monitor Operative** | `configs/openjarvis/examples/scheduled-monitor.toml`, `rust/crates/openjarvis-agents/src/monitor_operative.rs` | `scaffold/harmonia/{state_engine,maintenance_scheduler}.py` (HV4-06 coprime scheduler, Rotation Clock), `scaffold/v4_governance/needs_you_and_sensors.py` (`DEC-31` quiet hours, `B4` <=3 digest, `B15` RAM-only sensors) | HIVE's scheduler already enforces M6 voice-slice deferral, global `stop_latched`, and `DEC-31` quiet hours. | **SKIP / ALREADY_BUILT** — no second monitor daemon. |
| **Per-Rail Energy Telemetry** | `src/openjarvis/telemetry/{energy_nvidia,energy_rapl,energy_amd,phase_metrics,itl,efficiency}.py` (`cpu/gpu/dram/soc` Joules, `tokens_per_joule`, prefill vs decode ITL) | `scaffold/v4_governance/sqlite_ledger.py` (U11 hash-chained usage ledger), `scaffold/v4_governance/episodes_and_reports.py` (B16/B18), `scaffold/v4_governance/vram_broker.py` (NVML/PDH VRAM sampling), `scaffold/gateway/benchmark_receipt.py` | HIVE tracked tokens, latency, VRAM, and `$0` spend, but lacked a nullable per-rail Joule schema for matched local-engine benchmarks. | **ADOPT SCHEMA ONLY** — optional nullable `phase_energy_j: {cpu_j, gpu_j, dram_j, soc_j}` in `scaffold/gateway/benchmark_receipt.py`; do not import OpenJarvis Python/Rust crates. |
| **External Usage Telemetry** | `docs/telemetry.md` (PostHog endpoint, install UUID, `curl \| bash` prompt) | Offline-first `R2`, `offline_integrity_gate.py`, `P0`/`P1`/`P2` egress gate | Directly conflicts with zero-network default and supply-chain rules. | **REJECT_CONFLICT** — never import or enable. |

---

## 3. Summary of Adopted Schema Changes (Zero External Dependencies)
1. `scaffold/gateway/benchmark_receipt.py`: Added optional nullable `phase_energy_j: {"cpu_j": null, "gpu_j": null, "dram_j": null, "soc_j": null}` alongside strictly separated `prefill_tok_s` and `sustained_decode_tok_s`.
2. Zero new Python packages, zero Rust builds, zero Debian 13 OS payload changes (`os-image/` untouched).

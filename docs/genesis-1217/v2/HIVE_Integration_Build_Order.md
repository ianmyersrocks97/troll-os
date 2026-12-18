> **Integration Note (D-CHARTER & D-LOCAL-MODEL-QWEN4):** Amended by HexGenieOS_Interface_Charter.md §10 (Rule 11 Proposal membrane, registry fields, Step 5 P2 cap, Step 6 voice approval, Step 7 fallback, Step 8 Wyoming voice loop, Step 2 reserved voice slice) and OWNER_SETTINGS.md (D-LOCAL-MODEL-QWEN4: Qwen/Qwen4-35B-A3B goal local head model on D:\Models\qwen4).

# HIVE: External Repo Integration Build Order

- Date: 2026-12-17
- Audience: coding agents working on HIVE / HexGenieOS
- Scope: which outside repos get wired into HIVE, in what order, and how each one is proven done
- Out of scope: the GCPU tool and App Forge build prompts. Everything here registers beside them in the same registry.
- Assumption taken: system RAM is unknown, so Step 2 starts with a hardware gate.

Anything marked **VERIFY** was not confirmed from the upstream repo. Confirm it before building on it. If it turns out false, stop and report instead of working around it.

---

## 0. Rules for every agent

1. **Functionality first, consolidation second, optimization last.** An integration is not done until it is callable through HIVE's normal tool path. No standalone demos.
2. **Incorporate, don't rebuild.** Run the upstream project as-is behind a thin HIVE adapter. Do not fork it or rewrite it.
3. **One registry.** Every step ends with one registry entry (tool, engine, provider or model). Section 5 lists them.
4. **$0 by default.** Every call writes a row to `session-usage-ledger.jsonl` and `verify_chain` stays `True`. Anything that can cost money gets a hard cap enforced in code.
5. **Builder and reviewer are different models.** No model reviews its own step.
6. **No regression.** `test_hive_root.py` and the existing suite pass before and after. Each step adds at least one smoke test.
7. **Pin every upstream** to a release tag or commit. Record it in the registry entry.
8. **One GPU, one tenant at a time.** Anything that uses VRAM goes through `vram_swap.py`. Never start a second GPU-heavy process beside a loaded model.
9. **License gate.**
   - MIT / Apache-2.0: may be bundled.
   - AGPL, ELv2, custom: run as a separate process only. Never copy code into HIVE.
   - Model licenses bind whoever runs the model. HIVE ships no models.
10. **Read install scripts before running them.** Several of these repos are weeks old. No `irm | iex` or `.bat` runs unread.

---

## 1. Where HIVE is right now

Machine: single Windows workstation (`D:\`), RTX 5070 Ti with 16 GB VRAM, about 1.5 TB storage total, no second PC.

Done:

- Focus 0B committed: backup, hive-ai consolidated onto `build/prototype`, `test_hive_root.py` 10/10, external audit logged, independent re-review.
- Old hexGenieOS gateway stopped. `unified-v3` llama-swap is listening (HTTP 200).

In flight (Focus 1):

- 1A: G1 live free-text local LLM bridge (`g1_live_llm.py`)
- 1B: 27B model + mmproj gateway wiring and the 16 GB VRAM swapper (`llama-swap.yaml`, `litellm.config.yaml`, `vram_swap.py`)
- 1C: $0 / free CLI bridge via `usage_ledger.py` (`cli_bridge.py`). Stalled once, re-dispatched.

Open before any integration starts:

- LiteLLM gateway startup and model checks have not been shown passing.
- 1C has not landed.
- No end-to-end run exists yet. The three builders were file-disjoint.
- Step 1E reviews and the Focus 1 commit are pending.
- Step 1D was never mentioned. Confirm it exists or was dropped.
- Known risk: a 27B model at Q4_K_M is roughly 16 GB of weights before the vision projector and context. On a 16 GB card expect CPU offload and no room for a second model. (Estimate, not a measurement.)

---

## 2. Integration map

| # | Repo | Role in HIVE | Kind | License | Cost | Verdict |
|---|------|--------------|------|---------|------|---------|
| 1 | mksglu/context-mode | Keeps big tool output out of model context | Builder tool + pattern | ELv2 | $0 | Integrate as tool, copy the pattern |
| 2 | Niko1221/Strata (and VecSzn/PolyStrata) | Runs large MoE models on a small card | Inference engine | MIT (models separate) | $0 | Integrate, gated on RAM |
| 3 | mvanhorn/last30days-skill | Recent-web research brief | Skill / tool | MIT | $0 with zero keys | Integrate |
| 4 | LiquidAI/LFM3-VL-2B (+ adriandj3 Liquid-Fusion-VL-2B) | Small vision + tool-call models | Pool models | LFM Open License v1.0 | $0 | Evaluate into pool |
| 5 | Bytez + 12britz/awesome-free-models | Free remote routes, model audition | Provider + seed list | Service / CC0 | Free with a cap | Integrate with hard cap |
| 6 | n8n-io/nod | Browser and errand engine in a sandbox | Execution engine | Apache-2.0 | $0 on local model | Timeboxed spike |
| 7 | kunkundi/crossdesk | Phone-to-PC control, agent desktop hands | Remote tool | **VERIFY** | $0 | Integrate after verify |
| 8 | OpenWhispr/openwhispr | Local speech-to-text input | Input tool | **VERIFY** (MIT per third party) | $0 local | Integrate |
| 9 | erkamyaman/rust-anything | Verified rewrites, regression gate template | Dev tool + pattern | MIT | $0 | Defer to optimization phase |
| 10 | Tencent/WeKnora | Document knowledge base over MCP | Knowledge service | **VERIFY** | $0 self-host | Defer, heavy for one PC |
| 11 | agentes-chat/agentes-chat | Agent control plane with approvals | Reference | AGPL-3.0 | $0 self-host | Pattern only |
| 12 | zeekk0/OpenAmika | Voice loop + long-term memory companion | Reference | Custom | $0 | Pattern only |

**Why this order:** value first, with one swap. Step 1 is tiny and makes every later agent run cheaper, so it goes before the bigger Step 2.

**Parallel lanes:** Steps 1, 3 and 5 do not touch the gateway files and can run beside Step 2. Steps 2 and 4 both edit `llama-swap.yaml`, `litellm.config.yaml` and `vram_swap.py`, so run them one after the other.

---

## 3. Build order

### Step 0: Close Focus 1 and take a hardware reading (precondition)

Tasks:

- [ ] LiteLLM gateway up, model checks passing.
- [ ] 1A, 1B, 1C merged. 1C reviewed by a model that did not build it.
- [ ] Confirm Step 1D: done, pending, or dropped.
- [ ] Step 1E reviews complete. Focus 1 committed.
- [ ] End-to-end smoke test: free text → `g1_live_llm.py` → LiteLLM → llama-swap → model reply → ledger row at `$0.00`.
- [ ] Write a hardware profile file (suggested name `hardware_profile.json`): GPU and VRAM, **system RAM**, free disk on the model drive, CPU, llama.cpp build number, ports used by llama-swap and LiteLLM.
- [ ] Record the 27B model's measured numbers: VRAM used, layers on GPU, tokens/sec, time to first token after a swap.

Done when: the smoke test passes twice in a row and the hardware profile exists. Steps 2 and 4 read it.

---

### Step 1: context-mode on the OpenCode builders

- Repo: `mksglu/context-mode`
- Role: big tool outputs (logs, file dumps, page snapshots) go to a sandbox and a local index. Only a summary reaches the model.
- Why now: free tiers last longer, and small local models keep their short context for the task.
- Depends on: nothing.
- Size: small.

Tasks:

- [ ] Check Node.js is 22.5 or newer (or Bun is installed).
- [ ] Add to `opencode.json` in the project root (or `~/.config/opencode/opencode.json` for global):
  ```json
  {
    "$schema": "https://opencode.ai/config.json",
    "plugin": ["context-mode"]
  }
  ```
- [ ] Optional: copy `node_modules/context-mode/configs/opencode/AGENTS.md` to the project so models know why a raw command was rerouted.
- [ ] Restart OpenCode. Type `ctx stats` to confirm the tools loaded.
- [ ] Roll out to **one** builder first. Run one normal task.
- [ ] Compare input tokens in the ledger against a similar earlier task. Then enable for the rest.

Done when: `ctx stats` reports savings, one builder finishes a real task with it on, and the ledger shows lower input tokens.

Watch for:

- The plugin intercepts and reroutes raw commands. A weaker free model may stall on that. If one does, turn it off for that model and note it in the registry.
- If the config has both the `plugin` entry and an old `mcp.context-mode` entry, no tools load. Run `context-mode upgrade`.
- Install steps came from a copy of the README dated 2026-10-27. Re-check against the current README.

Do not: copy its code into HIVE. The badge says ELv2. Rebuild the idea natively (Section 4, pattern 1).

---

### Step 2: Strata engine (gated on RAM)

- Repos: `Niko1221/Strata` (default), `VecSzn/PolyStrata` (alternative built on Strata, more models)
- Role: one more inference engine behind LiteLLM. It keeps the busiest experts of a mixture-of-experts model on the GPU and the rest in system RAM.
- Why now: it may give HIVE a much stronger local "head" model than the 27B that currently fills the card.
- Depends on: Step 0 (hardware profile, working gateway).
- Size: medium.

**Gate. Read system RAM from the hardware profile:**

| System RAM | Path |
|------------|------|
| 64 GB or more | Qwen3.8-Flash-Next (125B MoE). Most published speed figures (60 to 95 tokens/sec) were reported with 64 GB. Needs a 12 GB+ card and about 80 GB of disk. |
| 32 to 63 GB | Qwen3.8-Flash-Next at its smallest size. 32 GB is the stated minimum. Expect lower speed. Same card and disk needs. |
| 18 to 31 GB | A smaller pack sized for the card instead (for example Qwen4 Strata Compact, built for 12 GiB cards, or Inkling 2 Mini SQ-15, built for 16 GiB cards). **VERIFY** each pack's RAM need; the Strata README does not state it. |
| Under 18 GB | Probably too little. Skip unless the README lists a pack that fits. Record the decision in the registry. |

Tasks:

- [ ] Pick the path from the gate. Record it.
- [ ] Read the installer before running it. Pin the release (the Windows installer was `0.2.33` when checked).
- [ ] Install. Terminal route on Windows: run the release's `install.ps1`, open a new terminal, run `strata launch`, pick the pack.
- [ ] Run `strata connect` and record the base URL and port. **VERIFY** the port. PolyStrata serves on `127.0.0.1:8080`, which may clash with llama-swap.
- [ ] Add it to `litellm.config.yaml` as an OpenAI-compatible backend (suggested alias `strata-heavy`).
- [ ] In `vram_swap.py`, register it as an **exclusive GPU tenant**: unload llama-swap models before starting it, stop it before loading llama-swap models.
- [ ] Benchmark on this machine: tokens/sec on a short prompt and on a ~24k-token prompt, VRAM and RAM peak, time to first token after a swap.
- [ ] Run the same eval tasks the 27B model ran. Record both side by side.
- [ ] **VERIFY** per model: tool calling, vision input, context length. The README does not state them.
- [ ] Decide its role (heavy reasoner / head operator, or rejected). Write the decision into the registry.

Done when: one HIVE request goes LiteLLM → Strata → reply, swapping in and out works twice in a row with no out-of-memory error, the ledger row is `$0.00`, and the benchmark and role decision are recorded.

Watch for:

- Each model has its own license, separate from the MIT engine.
- It does not replace the small-model pool. It is one more engine.
- Use PolyStrata only if you want a model Strata does not list, or its benchmark tool (`python polystrata.py benchmark --model <name> --prompt-tokens 24000`). Its Windows entry point is `START-HERE.bat`; its installer already checks GPU, RAM and disk and recommends a size.
- Skip Linger itself (the personal agent on top). It overlaps HIVE.

---

### Step 3: last30days research skill

- Repo: `mvanhorn/last30days-skill`
- Role: HIVE's research tool. Takes a topic, searches recent public discussion, returns one brief with sources.
- Depends on: an agent host that loads skills.
- Size: small.

Tasks:

- [ ] Install: `npx skills add mvanhorn/last30days-skill -g` (add `-a claude-code`, `-a codex`, `-a cursor` or `-a gemini-cli` for a specific host).
- [ ] **VERIFY** OpenCode loads it. If not, clone the repo into whichever skills directory your runner reads.
- [ ] Run it with **no keys**. Reddit, Hacker News, Polymarket and GitHub work without configuration.
- [ ] Leave paid sources off (X, YouTube and others need keys in `~/.config/last30days/.env`).
- [ ] Register as a HIVE tool (suggested id `research.last30days`). Input: topic. Output: brief plus source list, saved to the vault.
- [ ] Add it as an optional feed for the overnight job.

Done when: a topic sent through HIVE's tool path returns a brief with sources and the ledger row is `$0.00`.

---

### Step 4: Small vision and tool-call models into the pool

- Models: `LiquidAI/LFM3-VL-2B-GGUF` (official), `adriandj3/Liquid-Fusion-VL-2B` (community, **VERIFY** it exists and who published it)
- Role: candidates for screen reading, GUI understanding and tool-call routing. Small enough to sit beside other models.
- Depends on: Step 0. Run after Step 2 (same config files).
- Size: small to medium.

Tasks:

- [ ] Confirm llama.cpp is build `b11960` or newer.
- [ ] Pull the official model. With `-hf`, llama.cpp downloads the vision projector too, for example `llama serve -hf LiquidAI/LFM3-VL-2B-GGUF:Q4_0`.
- [ ] Add a `llama-swap.yaml` entry and a LiteLLM alias.
- [ ] Use the recommended sampling: temperature 0.1, top_p 1.0, top_k 50, min_p 0.0, repetition penalty 1.1.
- [ ] Test tool calls through the gateway. The model emits an XML tool-call format, so confirm the gateway parses it into normal tool-call objects.
- [ ] Measure VRAM so `vram_swap.py` knows what it can share the card with.
- [ ] Run HIVE's evaluator: tool-call accuracy, OCR and screenshot reading, GUI understanding. Compare against the current small models.
- [ ] Repeat for Liquid-Fusion-VL-2B only if the repo checks out. Its "67.1 tool calling, #1 on 4 of 10 tests" is the author's own claim.
- [ ] Assign a role or reject. Record scores in the registry.

Done when: the model answers through the gateway, the scores are recorded, and a role is assigned or the model is rejected.

Watch for: the LFM Open License. **VERIFY** its commercial terms. PolyStrata's README notes that the LFM2.5 license allows commercial use only by companies under $10 million in yearly revenue; check whether the same term applies here.

---

### Step 5: $0 provider registry (Bytez + awesome-free-models)

- Repos: `12britz/awesome-free-models` (list), Bytez (service)
- Role: more free routes for the 1C bridge, and a way to audition a model before spending disk on it.
- Depends on: 1C landed.
- Size: medium.

Tasks:

- [ ] Create a provider registry file (suggested name `free_providers.yaml`) with: name, base URL, key env var, free allowance, rate limit, hard cap, last verified date.
- [ ] Seed it from the list's "Free API Providers" section. The list was last checked 2026-07-17, so re-verify every row before enabling it.
- [ ] Add Bytez. Base URL per a third-party directory: `https://api.bytez.com/models/v2/openai/v1` (**VERIFY** in Bytez docs).
- [ ] Encode the Bytez limits: free plan is 100 credits a month and 1 credit is $0.01. Open models bill per second of instance time, starting when the instance boots.
- [ ] Enforce the cap in code: when the monthly allowance is spent, the route disables itself and the bridge falls back. A note in a config file is not enough.
- [ ] **VERIFY** concurrency. Bytez lists 10 requests/sec on the free plan; a third-party directory says 1 concurrent request for open models. Start at 1.
- [ ] Add an "audition" path: run the evaluator against a remote copy of a small open model, and download the GGUF only if it passes.

Done when: the registry loads, one Bytez call returns through LiteLLM with its credits logged, and a simulated exhausted allowance disables the route and falls back cleanly.

---

### Step 6: Nod as the browser and errand engine (timeboxed spike)

- Repo: `n8n-io/nod`
- Role: gives HIVE a sandboxed Linux workspace and Chromium browser for errands on real websites, with an approval check before unrequested actions.
- Depends on: Steps 0 and 2 (so it has a capable local model to use).
- Size: medium, and uncertain. Set a timebox before starting.

Tasks:

- [ ] **VERIFY first: is there a programmatic way to hand it a task?** The launch post only shows the app, Telegram, WhatsApp and an n8n connection. The self-host stack runs a server on `127.0.0.1:4310`.
- [ ] Install the Windows app, or self-host with Docker at a pinned release tag.
- [ ] Point it at a local model. Ollama is documented. **VERIFY** whether it accepts the LiteLLM endpoint as a custom OpenAI-compatible provider.
- [ ] Run one low-risk errand with approvals on. Use throwaway or low-stakes accounts only.
- [ ] If a task-intake path exists, wrap it as an engine (suggested id `engine.nod`): submit task → poll → result.
- [ ] Surface its approval prompts to the user. Never auto-approve.

Done when: HIVE submits one errand and receives a result object with no human copying text between them.

Stop rule: if no task-intake path is found inside the timebox, mark it "manual sidecar" in the registry and move on.

Watch for: it is a research preview and its docs warn of breaking changes. Any local model it calls must go through the swapper.

---

### Step 7: CrossDesk for phone access and agent desktop control

- Repo: `kunkundi/crossdesk`
- Role: control the workstation from a phone or browser. Optionally let an agent see and operate the desktop over MCP.
- Depends on: nothing. More valuable once HIVE spans a second device.
- Size: small for phone access, medium for MCP.

Tasks:

- [ ] **VERIFY** the MCP / agent mode and the license in the repo. The feature list here came from a third-party write-up.
- [ ] Install on the workstation. Set unattended access with a strong password.
- [ ] Connect from the Android phone. Prefer LAN direct mode on the home network.
- [ ] If MCP is confirmed: have an agent take one screenshot and make one click. Register as a tool (suggested id `desktop.remote`).
- [ ] Keep agent control **off by default**. The user turns it on per session.
- [ ] Later, optional: self-host the signaling server.

Done when: the phone controls the PC, and (if MCP is confirmed) one screenshot call returns through HIVE's tool path.

Reference only: its terminal client draws the remote screen in ANSI characters. Look at it when working on the HexGenieOS ASCII renderer.

---

### Step 8: OpenWhispr for speech input

- Repo: `OpenWhispr/openwhispr`
- Role: offline dictation into HIVE.
- Depends on: 1A (the free-text bridge is what the speech feeds).
- Size: small.

Tasks:

- [ ] Install the Windows build. Pick a local engine (Parakeet or Whisper).
- [ ] **VERIFY** it can run on CPU or a small model. If it must use the GPU, route it through `vram_swap.py`.
- [ ] Bind the hotkey so dictated text lands in HIVE's input.
- [ ] Register as an input tool (suggested id `input.speech`).
- [ ] **VERIFY** the license before bundling.

Done when: a spoken sentence arrives as text in HIVE with the network disconnected.

---

### Step 9: Deferred

Do not start these until the system above works as one unit.

- **rust-anything** (optimization phase): records what a component does, an agent rewrites it in Rust piece by piece, and nothing passes until the replay matches. Has a CLI and an MCP server. Its `record` step executes the original code on many generated inputs, so point it only at code that is safe to run repeatedly.
- **WeKnora** (knowledge layer): document knowledge base with an MCP server and Ollama embeddings. It is an enterprise-sized stack. Revisit when overnight ingestion needs more than files and an index.

---

## 4. Patterns to copy (no dependency added)

Write these natively in HIVE. Do not copy upstream code.

1. **Context sandbox** (from context-mode): large tool output goes to a sandbox and a local full-text index. The model gets a summary and a handle, plus a search tool to pull specifics. Small local models need this most.
2. **Hardware-fit selection** (from PolyStrata's installer and Linger's model picker): read GPU, RAM and disk, choose model, quantization and context length from a table, benchmark after install, store the result. This is HIVE's "which models fit this card" step.
3. **Approval gates and per-agent budgets** (from agentes.chat and Nod): sensitive actions wait for a human yes. Each agent has a spend cap. Extend `usage_ledger.py` with budgets instead of adding a new system.
4. **Record, diff, gate** (from rust-anything): record a component's behaviour before changing it, and block the merge unless the replay matches. This is the no-regression rule as a mechanism.
5. **Voice loop with long-term memory** (from OpenAmika): reference for the character layer. Custom license, so read-only.
6. **Desktop as ANSI characters** (from CrossDesk's terminal client): reference for the ASCII renderer.

---

## 5. Registry entries this file adds

IDs are suggestions. Keep whatever naming the registry already uses.

| Suggested id | Kind | Backed by | Step | Default |
|--------------|------|-----------|------|---------|
| `builder.context_mode` | Builder plugin | context-mode | 1 | On for builders that tolerate it |
| `engine.strata` | Inference engine | Strata | 2 | Off until gate and benchmark pass |
| `research.last30days` | Tool | last30days-skill | 3 | On, zero-key sources only |
| `model.lfm3_vl_2b` | Pool model | LFM3-VL-2B GGUF | 4 | On after eval |
| `model.liquid_fusion_vl_2b` | Pool model | community build | 4 | Off until verified |
| `provider.bytez` | Remote provider | Bytez | 5 | On with hard cap |
| `providers.free_registry` | Provider list | awesome-free-models seed | 5 | Rows on only after re-verify |
| `engine.nod` | Execution engine | Nod | 6 | Off until spike passes |
| `desktop.remote` | Tool | CrossDesk | 7 | Agent control off by default |
| `input.speech` | Input tool | OpenWhispr | 8 | On |

Each entry records: upstream repo, pinned version, license, GPU use (none / shared / exclusive), cost class, smoke test name, owner step.

---

## 6. Rejected. Do not integrate.

| Repo | Reason |
|------|--------|
| Linger (simplexai-labs) | A whole personal agent that overlaps HIVE. Take the engine underneath (Step 2). |
| Antigravity Context Mode | Only works in Google Antigravity. Use context-mode instead (Step 1). |
| Hermes Voice | Needs Hermes Agent and Home Assistant Assist. |
| Warp, OpenCircle | Apps for the owner, not components. |
| Image Blaster, Project Lyra, OpenGame, Motion2MixamoRig | 3D, game and animation generation. Belongs to game projects, not HIVE core. |
| FreeVideo | Local video generation. The demo run peaked near 29 GB of VRAM. |
| autoclip, Cal.com, Chatwoot, OpenProject, Cap, flowplan | Standalone business tools. |
| Glance, OpenDisplay, Pulsr, noura, Henge | Apple-only. |
| FreeMyTV, FBT Pods, VIctory | Device hacks, unrelated. |
| USB-LiDAR-VL53L9 | Hardware. A possible Hardware Foundry test device later. |
| ARTEX | Penetration-testing framework. Not a HIVE component. |
| Open Higgsfield, VoiceStudio, OpenSEO | Not checked. |

---

## 7. Open questions for the owner

1. How much system RAM is in the workstation? This decides the Step 2 path.
2. How much free disk is on the model drive? The 125B model needs about 80 GB.
3. If Strata beats the 27B model on the same evals, does the 27B stay in the pool?
4. Is Step 1D a real step?
5. Which accounts, if any, may Nod touch?
6. Is last30days strictly zero-key, or are paid sources allowed later?

---

## 8. Sources

Primary:

- Strata README: https://raw.githubusercontent.com/Niko1221/Strata/main/README.md
- PolyStrata README: https://raw.githubusercontent.com/VecSzn/PolyStrata/main/README.md
- context-mode: https://github.com/mksglu/context-mode
- LFM3-VL-2B model card: https://huggingface.co/LiquidAI/LFM3-VL-2B
- Bytez plans: https://bytez.com/api
- Nod launch post: https://blog.n8n.io/meet-nod
- rust-anything README: https://raw.githubusercontent.com/erkamyaman/rust-anything/main/README.md
- WeKnora: https://github.com/Tencent/WeKnora
- OpenWhispr: https://github.com/OpenWhispr

Secondary (treat as leads, not proof):

- Strata speeds and RAM: https://alphasignal.ai/news/strata-runs-a-125b-ai-model-on-a-regular-gaming-pc
- Strata RAM minimum: https://www.linuxcompatible.org/story/strata-v0138-runs-a-125billionmodel-llm-on-any-gaming-pc/
- Linger and PolyStrata: https://www.besthub.dev/articles/deepseek-alumni-launches-linger-open-source-personal-agent-runs-125b-model-on-12gb-gpu-8d4dae07ba9c
- Nod sandbox, license, providers: https://alphasignal.ai/news/n8n-open-sources-nod-a-local-ai-agent-that-blocks-unauthorized-actions
- Nod self-host layout: https://computingforgeeks.com/?p=203678
- Nod preview status: https://www.dsebastien.net/nod-ai/
- How Strata splits experts between GPU and RAM: https://flowtivity.ai/blog/strata-gaming-gpu/
- CrossDesk feature list: https://ai-bot.cn/crossdesk/
- last30days install and zero-key sources: https://agentskill.work/en/skills/mvanhorn/last30days-skill and https://claudekit.io/en/tools/last30days/
- Bytez OpenAI-compatible endpoint: https://free-llm.com/api/bytez
- awesome-free-models: https://www.sourcepulse.org/projects/31275591
- agentes.chat: https://alphasignal.ai/news/agentes-chat-turns-team-chat-into-an-open-source-ai-agent-control-plane
- OpenAmika: https://trendshift.io/repositories/339261

Current-state section: taken from the 2026-12-17 session screenshots, not from the repo itself.


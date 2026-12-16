# ANNEX F: Execution, metrics and handoff

- Follow existing Overseer leases and checkpoints. Persist cursor, input hashes, effect IDs, last verified state and next action after every durable transition. Recover abandoned leases after restart. After two identical failures switch method or isolate the cause. Keep other tracks moving.
- Use fresh role packets with task ID, permitted paths, relevant symbols, exact failure, evidence pointers and next action. Cap each packet at 4,000 tokens and rolling handoffs at 2,000, counted with the target model's tokenizer. The final handoff is exempt and paginated per track. Retrieve only changed sections. Never replay full transcripts or screen streams.
- Record measured input, output, cache reads, media cost, provider spend, tokens per verified task and context reuse. Mark missing counters unknown. Report p50 and p95 for observation, transport, inference, dispatch, app response and feedback, plus time to first useful action, stop latency, completion, wrong-target effects, RAM and peak VRAM. Report p95 only with at least 30 samples per condition; otherwise write "insufficient n". Compare cold and warm runs with OBS active and idle.
- Receipts are hash-chained and carry command, exit code, output hash, revision and environment fingerprint. A role that did not produce them re-runs a random 10%.
- Produce the machine receipt and a concise Markdown handoff with one row per track: actual action, revision, evidence path, status, remaining dependency, next runnable step. Separate fixture, live, virtual, physical and human evidence. Report G1, G2 and release independently. Continue while runnable work exists within the run budget. Never claim a background worker is running without a live process and heartbeat.

---

# Owner's hands (optional, never blocking)

1. Plug in a USB drive you do not need and name it `HEXGENIE-SPARE`. When the handoff says the image is written, restart the PC from that drive once, wait for "self-test done", then restart back into Windows.
2. Sign in to Codex or Claude Code inside T3 Code on the new system. Passwords are yours to type.
3. Click microphone and screen-capture permission prompts when they appear.
4. Rate the 20 sealed cases in one sitting, about 30 minutes.

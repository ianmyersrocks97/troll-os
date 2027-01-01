# Trollie Mobile

Standalone, full-screen **2.5D/2D voice-first mobile companion** for **Trollie** (Web + Android via Capacitor first; iOS via Capacitor last), designed for clean selective merge-back into Troll OS / HexGenieOS.

## What's Included

### Phase 1 — Full-Screen Living Visuals & Complete Transformations
- **Zero-Chrome Edge-to-Edge Viewport:** 3-layer full-screen stack (`#layer-webgl` SDF Goo + shaders, `#layer-body` 251-model 2.5D Morph3D / 40 2D Forms / Wisp / crisp eyes, `#layer-ripple` dedicated dual-wave style ripple canvas) with distance-based long-press / two-finger tap menu.
- **251 Baked 3D Morphable Models** (`src/engine/upstream/repertoire-3d.json` + `morph3d.mjs`) + **40 Traced 2D Forms** + **Lit Vector Wisp** + **17 Talking/Blinking ASCII Faces**.
- **13 Pantheon Visual Styles + Dual-Wave Style Ripples** + single-pass WebGL2 SDF Goo & Pantheon post shaders (`src/engine/goo/sdfGooRenderer.ts`) with WebGL context-loss recovery and 60Hz-aware `FrameGovernor` (Tier 2 ↔ Tier 1 ↔ Tier 0 CPU fallback).

### Phase 2 — Organic, Voice-First Conversation Loop (Anti-Interruption)
- **Upstream-Aligned Closed Grammar** (`src/voice/grammar.ts`, `pc-bridge/grammar.py`): Ported from Troll OS `scaffold/voice/grammar.py` — `"stop talking"`, `"stop everything"`, `"please stop"` trigger global STOP, while `"wait"` / `"hold on"` pause TTS only without latching PC STOP.
- **Multi-Pause Thinking Patience & Backchannel Suppression** (`src/voice/turnDetector.ts`, `src/voice/webrtcVoiceClient.ts`, `pc-bridge/smart_turn.py`): Accumulates multi-pause speech segments without losing words, waits up to `2.8s` on incomplete clauses, suppresses backchannels/self-echoes, and supports full-duplex Pipecat WebRTC (`pc-bridge/pipecat_pipeline.py`, pinned `pipecat-ai[webrtc,silero,local-smart-turn-v3]==0.0.95`).
- **Android Native Audio + TTS** (`android-shell/TrollieAudioPlugin.java`, `android-shell/TrollieTTSPlugin.java`, `android-shell/MainActivity.java`): Hardware AEC/NS routing (headset-aware) + native Android `TextToSpeech` (since Android WebView lacks `window.speechSynthesis`).

### Phase 3 — Hermes-Style Phone-to-Home-PC Bridge
- **Fail-Closed Auth & Private Network Guard** (`src/bridge/crypto.ts`, `src/bridge/hermesBridge.ts`, `pc-bridge/server.py`): Enforces private LAN / Tailscale HTTPS endpoints, requires a non-empty bridge token, checks Origin headers, and authenticates WebSockets via single-use 30s tickets (`POST /api/v4/phone/stream-ticket`) rather than URL tokens.
- **Durable Server-Side Jobs & Honest STOP Safety** (`pc-bridge/job_manager.py`): WAL SQLite persistence, startup crash recovery (`failed` state, never blindly replaying side effects), non-blocking `asyncio.to_thread` ntfy/UnifiedPush wakeups, persisted phone-side `pendingStop` delivered first on reconnect, and Troll OS STOP semantics (PC clears STOP; phone `/resume` returns `409` while latched).

## Development & Build

```bash
# Web / Mobile Frontend
npm install
npm test
npm run build
npm run dev

# Home PC Bridge (requires explicit token & real executor: `llm` or `coordinator`)
cd pc-bridge
pip install -r requirements.txt
pytest

# Run with local Ollama/LMStudio LLM executor + Tailscale HTTPS:
# TROLLIE_BRIDGE_TOKEN=change-me TROLLIE_EXECUTOR=llm TROLLIE_LLM_URL=http://127.0.0.1:11434/v1 \
#   uvicorn server:app_factory --factory --host 127.0.0.1 --port 8843
# tailscale serve --https=8843 http://127.0.0.1:8843
#
# Clear a latched STOP locally on the Home PC:
# python server.py clear-stop --db trollie_bridge.sqlite
# (or POST http://127.0.0.1:8843/api/v4/phone/pc/clear-stop with header X-HG-PC-Local: 1)

# Capacitor Android (first) & iOS (last)
npx cap add android
# Copy android-shell/*.java into android/app/src/main/java/dev/hexgenie/trollie/mobile/
# Merge android-shell/AndroidManifest.overlay.xml permissions
npm run cap:android
```

## Trollie Mobile OS (Local-First 3-Tier Architecture & 5-Phase Scaffold)
> **Status note:** The shared TS/Python Cartridge validator, RAM tiering, Sovereign Sync daemon/routes (including `offload_queue -> DurableJobManager` dispatch and `AsyncZeroconf` mDNS), Layer 0 Fast Gate, and Slot 2 Micro-Verifier are runnable and unit-tested today. The native Android Kotlin/C++ (`android-shell/`) and native iOS Swift (`ios-shell/`) modules are ready-to-link native scaffolds awaiting Capacitor/Gradle + Xcode/macOS app wiring and physical device verification.
- **Phase 1 — Sovereign Cartridge Protocol, RAM Auto-Tiers, Sync Daemon & Tier 1 PWA Guardrails:**
  - `shared/cartridge.schema.json`, `src/os/cartridge.ts`, `pc-bridge/cartridge.py` (strict versioned `cartridge.json` schema with `base_model_sha256` enforcement for `lora_persona` and CLI/local-port license isolation for GPL/AGPL runtimes).
  - `src/os/ramTier.ts` (Tier A 4–6 GB `n_ctx=2048`, Tier B 8 GB `n_ctx=4096`, Tier C 12 GB+ `n_ctx=8192`).
  - `src/os/pwaGuardrails.ts` (WebGPU 0.35B–1.5B Q4 cap, iOS Safari ~1.5 GB Jetsam dirty-memory guardrail & 7-day idle eviction warning).
  - `pc-bridge/sync_daemon.py` & `src/os/sovereignSync.ts` (LAN mDNS `_trollos._tcp.local.` + Tailscale fallback, downstream `/api/v4/sync/catalog`, upstream `/api/v4/sync/upstream` logs/memories/offload queue).
- **Phase 2 — Native Android 3-Slot `ModelSlotManager` (C++ NDK `llama.cpp` JNI) & "Slow Mode" Foreground Service:**
  - `src/os/modelSlotManager.ts`, `android-shell/kotlin/dev/hexgenie/trollie/mobile/slots/{RamTierDetector,LlamaSlotBridge,ModelSlotManager}.kt`, `android-shell/cpp/{CMakeLists.txt,llama_slot_jni.cpp}` (Slot 0 pinned orchestrator, Slot 1 exclusive heavy worker with LoRA hot-swapping & full cross-modality unload, Slot 2 on-demand micro-verifier with immediate RAM release).
  - `android-shell/kotlin/dev/hexgenie/trollie/mobile/service/SlowModeForegroundService.kt` + `android-shell/AndroidManifest.overlay.xml` (persistent progress notification with active slot, tokens/sec, Cancel & Offload-to-PC actions).
- **Phase 3 — Android ADPF Thermal Stepper & Optional Shizuku Turbo Safety:**
  - `android-shell/kotlin/dev/hexgenie/trollie/mobile/perf/AdpfController.kt` + `src/os/thermalAdapter.ts` (PerformanceHintManager hint session + single-threaded `>=10s` `getThermalHeadroom(0)` stepper: `>0.85` 30 FPS, `>0.95` pause 2.5D/3D -> lightweight 2D card view, `>1.0` throttle batch / offer PC offload, `0`/`NaN` auto-disable).
  - `android-shell/kotlin/dev/hexgenie/trollie/mobile/perf/ShizukuTurboManager.kt` + `src/os/shizukuPolicy.ts` (disabled by default behind opt-in Power User toggle, editable non-essential target list, hardcoded Never-Kill Safety List for launchers/SystemUI/Settings/Shizuku/alarms/Trollie, silent ADPF fallback on Wireless ADB / Android 16 screen-off disconnect).
- **Phase 4 — Layer 0 Fast Decision Gate & Slot 2 Micro-Verifier Loop:**
  - `src/os/fastDecisionGate.ts` & `pc-bridge/fast_gate.py` (sub-100ms deterministic + `<=50 MB` ONNX triage gate handling wake-word/gestures, false-positive blocking, and direct native tool dispatch without waking LLMs).
  - `src/os/microVerifier.ts` & `pc-bridge/micro_verifier.py` (zero-`eval` deterministic arithmetic/syntax auditor + Slot 2 specialist handoff that unloads Slot 1 on Tier A/B and frees Slot 2 RAM immediately).
- **Phase 5 — Tier 3 Native iOS Thin Shell (`ios-shell/`):**
  - Swift Package (`ios-shell/Package.swift`) porting `CartridgeManifest.swift`, `SovereignSyncClient.swift` (`NWBrowser` `_trollos._tcp` + Tailscale fallback), `IOSMemoryGuard.swift` (55% Jetsam ceiling via `os_proc_available_memory()`), and `MetalModelSlotManager.swift` (Metal/MLX/`llama.cpp`, zero Shizuku/process-killing code, PC-signed IPA / AltStore instructions in `ios-shell/ALTSTORE_SIDELOAD.md`).

## Upstream Merge-Back Notes (Troll OS / HexGenieOS)
- **Ready to merge directly:** `src/engine/upstream/*` (verified byte-exact via `npm run sync:upstream`), `src/engine/goo/*`, `src/engine/shaders/*`, `src/engine/transformationDirector.ts`, `src/engine/trollieStage.ts`, and `src/voice/grammar.ts` / `turnDetector.ts`.
- **Android APK integration:** When hosted inside Troll OS's `SingleGenieActivity`, `HermesPCBridge` routes `getState`, `sendCommand`, `approve`, `resume`, and `stop` through native `window.GenieAndroid.callAsync` (preserving Troll OS's Ed25519 request signing, SHA-256 cert pinning, Harmonia firewall, and `HandoffClient` receipts).
- **Standalone PC Bridge (`pc-bridge/`):** Designed as the standalone/dev Hermes bridge + Pipecat gateway; when merging into Troll OS, keep `scaffold/coordinator/routes_phone.py` + `PhoneCompanionStore` as the PC backend and port only the signed event stream + WebRTC signaling endpoints onto it.

## License

Dual-licensed under your choice of the [MIT License](LICENSE-MIT) or the [Apache License, Version 2.0](LICENSE-APACHE).

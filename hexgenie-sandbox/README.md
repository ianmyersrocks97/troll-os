# HexGenieOS: Infinite Ability Factory (`hexgenie-sandbox/`)

Decoupled offline **Ability Factory** (`pipeline/`) + 100% static **Three.js r187 WebGL2 Runtime** (`runtime/`) driven by a single declarative `AbilityManifest` (`assets/manifests/abilities.json`).

## Architecture Overview

- **`runtime/`**: Static-hostable Three.js r187 + Vite client (zero live GPU server required).
  - `src/abilities/AbilityManager.js` — loads & validates `assets/manifests/abilities.json`, preloads assets, orchestrates synchronized `[Animation + Effekseer VFX + ShaderVFX + OpenFX Sprites + Hitbox]` timelines.
  - `src/abilities/EffekseerBridge.js` — mounts `EffekseerForWebGL` (1.80.8 WASM) onto the active WebGL2 context (with procedural particle/beam fallback when local WASM/`.efkefc` binaries are not yet installed) and **strictly enforces `renderer.resetState()`** inside `try/finally` after every draw pass.
  - `src/abilities/ShaderVFXRegistry.js` — wraps procedural `.glsl` fragment shaders (`assets/shaders/`) with standardized uniforms (`uTime`, `uResolution`, `uIntensity`, `uOrigin`, `uProgress`, `uColor`) and a half-resolution `WebGLRenderTarget` pass.
  - `src/abilities/MotionController.js` — loads baked `.glb` skeletal animation clips and cross-fades them cleanly on the 7-bone dummy rig via `THREE.AnimationMixer`.
  - `src/abilities/SpriteFXLayer.js` — renders OpenFX PNG/JSON 2D hit-sparks and radial cooldown HUD badges.
  - `src/input/GestureRouter.js` — maps MediaPipe / MyR5 gestures (and keys `1`–`4`) to ability IDs.
  - `src/perf/EscalationGovernor.js` — rolling frame-time monitor; downscales shader resolution and caps concurrent emitters/ultimates when FPS drops below 55.
  - `src/magic/spell_compiler.js` — unrestricted 7-axis modular spell compiler (all 8 named compounds + hybrid blending, 5 tiers, `SpellMasteryTracker`, `RhythmCastBuffer`, and `compiledSpellToAbility()` adapter).
  - `src/magic/code_as_magic.js` — spoken `faster-whisper` phrase & 21-landmark MediaPipe pose parser.
  - `src/magic/pressure_test.js` — 26-spell combinatorial pressure test exercising all 8 named compounds, 5 tiers, all 6 `voxel_op` actions, rhythm fizzles, and VRAM/governor caps.
- **`pipeline/`**: Offline local factory (Aurora R14 RTX 5070 Ti) using the repo's pinned Python runtime (`D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe`).
  - `vram_guard.py` — `nvidia-ml-py` (`pynvml`) VRAM checker & managed unload guard.
  - `kimodo/batch_generate.py` — enforces the `HOLD` gate from `docs/KIMODO_LICENSE_AND_CODE_AUDIT_2026-12-25.md` and provides `--backend procedural` to bake spec-compliant glTF 2.0 `.glb` humanoid animation clips.
  - `effekseer/build_vfx.py` — validates VFX recipes and generates sidecar metadata while honestly reporting `awaiting_pinned_effekseer_cli` until a pinned Effekseer CLI is installed.
  - `openfx/export_sprites.py` — deterministically bakes OpenFX-compatible PNG sprite sheets + JSON atlases.
  - `validate_manifest.py` & `validate_spells.py` — validates `assets/manifests/abilities.json`, `assets/spells/` (`schema.json`, `compat_reference.json`, `starter_grimoire.json`), license policy gates, particle caps, and path safety.
- **`assets/`**: Static baked outputs (`manifests/`, `animations/`, `shaders/`, `sprites/`, `vfx/`).
- **`docs/ABILITY_SCHEMA.md`**: Shared manifest, uniform, and atlas schema contract.

## Commands to Run the Smoke Test & Verification

All commands reuse the repo's pinned `CITY_ROOT` (`three@0.187.0`, `vite@8.4.2`, `vitest@5.1.2`, `playwright-core`) and pinned Python (`pynvml`, `pytest`, `Pillow`) with zero unpinned package installs.

```powershell
# 1. Run Vite dev server (open printed http://127.0.0.1:5179/ URL and press keys 1-4)
$env:CITY_ROOT = 'D:\hive-work\city-pin-b42edd3'
npm --prefix D:\hive-work\hx-ability-factory-1225\hexgenie-sandbox\runtime run dev

# 2. Run runtime unit tests (Vitest)
npm --prefix D:\hive-work\hx-ability-factory-1225\hexgenie-sandbox\runtime test

# 3. Run real headless Chromium WebGL2 smoke test (Playwright)
npm --prefix D:\hive-work\hx-ability-factory-1225\hexgenie-sandbox\runtime run test:e2e

# 4. Build 100% static dist/ bundle (for local hosting / Cloudflare Pages / GitHub Pages)
npm --prefix D:\hive-work\hx-ability-factory-1225\hexgenie-sandbox\runtime run build

# 5. Validate AbilityManifest & run offline pipeline pytest suite
D:\Plans\hexGenieOS\runtime\python\Scripts\python.exe D:\hive-work\hx-ability-factory-1225\hexgenie-sandbox\pipeline\validate_manifest.py
D:\Plans\hexGenieOS\runtime\python\Scripts\python.exe -m pytest D:\hive-work\hx-ability-factory-1225\hexgenie-sandbox\pipeline\tests
```

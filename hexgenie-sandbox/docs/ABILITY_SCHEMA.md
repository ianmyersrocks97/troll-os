# HexGenieOS AbilityManifest Schema (`v1.0.0`)

This document defines the declarative contract shared between the offline **Ability Factory** (`hexgenie-sandbox/pipeline/`) and the zero-server **Three.js r187 WebGL2 Runtime** (`hexgenie-sandbox/runtime/`).

## Governance & License Boundary

- **Zero paid SaaS / Zero live GPU backend:** All runtime assets under `hexgenie-sandbox/assets/` are static, pre-baked files served directly to the browser.
- **Kimodo `HOLD` compliance:** Per `docs/KIMODO_LICENSE_AND_CODE_AUDIT_2026-12-25.md`, `nvidia/Kimodo-SOMA-RP` and `ubaada/kimodo-qwen-adapter` remain at `HOLD` until sandbox audit + D13 license clearance. Until cleared, `pipeline/kimodo/batch_generate.py` refuses unapproved upstream downloads and provides a deterministic procedural glTF 2.0 (`.glb`) humanoid motion baker (`--bake-procedural`) that produces real skeletal `AnimationClip` assets consumable by `MotionController.js`.
- **Effekseer & OpenFX boundaries:** `EffekseerForWebGL` (MIT) and `OpenFX` (MIT/ISC) are only invoked when locally pinned/installed; otherwise `EffekseerBridge.js` executes its WebGL2-safe procedural particle fallback while strictly enforcing `renderer.resetState()` after every draw pass, and `pipeline/openfx/export_sprites.py` bakes deterministic OpenFX-compatible PNG sprite sheets + JSON atlases locally.
- **GPL Isolation:** Any optional Blender / `OpenVibeModel` asset generation is strictly isolated to `pipeline/blender_isolated/` as an offline CLI producing static `.glb` outputs only.

## Top-Level Manifest Structure (`assets/manifests/abilities.json`)

```json
{
  "version": "1.0.0",
  "metadata": {
    "schema": "docs/ABILITY_SCHEMA.md",
    "targetEngine": "Three.js r187 WebGL2",
    "escalationTiers": [1, 2, 3, 4]
  },
  "abilities": [ /* AbilityEntry[] */ ]
}
```

## `AbilityEntry` Fields

| Field | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `string` | `^[a-z0-9_]{3,64}$`, unique | Canonical ability identifier |
| `name` | `string` | non-empty, <= 80 chars | Human-readable display name |
| `tier` | `integer` | `1 \| 2 \| 3 \| 4` | Escalation ladder tier (1=Street, 2=Superhuman, 3=Cosmic, 4=Kaiju) |
| `hotkey` | `string` | `"1"`–`"9"` | Direct keyboard trigger key for smoke test & desktop play |
| `gesture` | `string` | `^[A-Z0-9_]{3,64}$` | MediaPipe / MyR5 gesture key routed by `GestureRouter.js` |
| `cooldownMs` | `integer` | `>= 250`, `<= 120000` | Cooldown window before re-triggering |
| `durationMs` | `integer` | `>= 200`, `<= 30000` | Active timeline duration in milliseconds |
| `animation` | `object` | required | `{ clip: "/assets/animations/<file>.glb", blendInMs: 0..2000, loop: boolean }` |
| `vfx` | `object` | required | `{ type: "effekseer", path: "/assets/vfx/<file>.efkefc", scale: >0, attachBone: BoneName, fallbackColor: "#RRGGBB", fallbackKind: string }` |
| `ultimateShader` | `object` | required | `{ enabled: boolean, shaderId: string, shaderPath: "/assets/shaders/<file>.glsl", halfRes: boolean, intensity: >0 }` |
| `hud` | `object` | required | `{ iconSheet, iconAtlas, iconKey, hitSparkSheet, hitSparkAtlas, hitSparkKey, accentColor }` |
| `combat` | `object` | required | `{ hitboxType, range: >0, radius: >0, damagePerTick: >=0, tickIntervalMs: >=50 }` |

### Allowed Values

- **Rig Attach Bones (`vfx.attachBone`):** `"Root"`, `"Hips"`, `"Spine"`, `"Chest"`, `"Head"`, `"LeftHand"`, `"RightHand"`
- **Hitbox Types (`combat.hitboxType`):** `"ground_sphere"`, `"projectile_sphere"`, `"sweeping_capsule"`, `"sweeping_cylinder"`, `"cone_blast"`
- **Asset Paths:** Must begin with `/assets/`, contain no `..`, backslashes, drive prefixes, or query/fragment characters, and resolve inside `hexgenie-sandbox/assets/`.

## Standardized `ShaderVFXRegistry` Uniforms

Every shader in `assets/shaders/*.glsl` must declare and consume the standard uniform set:

```glsl
uniform float uTime;        // Seconds since ability activation
uniform vec2  uResolution;  // Active render target width, height in pixels
uniform float uIntensity;   // Scalar intensity modulated by EscalationGovernor
uniform vec2  uOrigin;      // Normalized screen-space origin [0..1, 0..1]
uniform float uProgress;    // Normalized timeline progress [0..1]
uniform vec3  uColor;       // Primary accent tint in linear/sRGB space
```

## OpenFX Sprite Atlas JSON Contract

Sprite atlases under `assets/sprites/*.json` follow a minimal OpenFX-compatible frame dictionary:

```json
{
  "meta": {
    "image": "/assets/sprites/ability_icons.png",
    "size": { "w": 256, "h": 64 },
    "format": "RGBA8888",
    "generator": "hexgenie-openfx-local"
  },
  "frames": {
    "atomic_beam_01": {
      "frame": { "x": 192, "y": 0, "w": 64, "h": 64 },
      "pivot": { "x": 0.5, "y": 0.5 }
    }
  }
}
```

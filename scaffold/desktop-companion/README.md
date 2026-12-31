# Trolly

Cross-platform, open-source fluid gooey blob desktop companion built with **Tauri v2 (Rust)** and **TypeScript + SVG Metaballs**.

## Highlights
- **Always On Screen & Always On Top:** Transparent, frameless overlay sized to the visible monitor work area with continuous on-screen clamping across core, satellite lobes, and split droplets.
- **Dynamic Selective Click-Through:** Empty pixels pass mouse events straight through to underlying apps; Trolly's body captures hover, petting, and putty drag-and-fling.
- **60 FPS SVG Metaball Goo:** Overlapping spring-connected circles inside a shared `feGaussianBlur` + `feColorMatrix` (`18 -7`) alpha-threshold filter, with crisp unfiltered cursor-tracking eyes rendered above the goo.
- **OS Window Ledge Awareness (Rust):** ~12 Hz visible window bounding-box poller (`EnumWindows` + `DwmGetWindowAttribute` on Windows; cross-platform stubs for macOS/Linux) so Trolly perches on title bars and falls naturally when windows move or minimize.
- **Organic Reactions & Autonomous Life Cycle:** Weighted transitions between `WANDER`, `PERCH_WINDOW`, `CLIMB_EDGE`, `CHASE_CURSOR`, `SLEEP_PUDDLE` (with floating `Zzz`), and toggleable `MISCHIEF` (fading slime trails + harmless cursor nudges), plus petting rubs, fast-cursor startled squishes, high-velocity droplet splitting/re-merging, and privacy-safe timing-only typing rhythm bounces.
- **System Tray Controls:** Calm Mode, Sleep Puddle, Mischief Mode, Typing Rhythm Bounce, 5 Color/Mood Presets, Call Trolly to Center, and Quit.

## Development
```bash
npm install
npm test          # Vitest physics & state-machine unit tests
npm run build     # TypeScript check + Vite bundle
npm run tauri dev # Launch native transparent Tauri v2 desktop overlay
```

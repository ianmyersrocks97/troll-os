# Troll OS effects

Open [Box World](http://127.0.0.1:8765/?sandbox=1) from the local release, or open `client/WorldTree.local.html` and press **H**. Press **F7** or tap **Effects**. The standalone village is `client/Spellcraft.local.html`. The ability sandbox uses the same controls and renderer. The CPU and 2D clients keep their original renderer.

| Look | What changes |
| --- | --- |
| Standard | Lit scene with no type, fiber or pixel resolve |
| ASCII Multi-Scale | Symbols forms the image with a screen grid of light and dark characters |
| Ripped Paper | 5–8 depth bands, directional shadows, torn cream edges and a five-color palette |
| 3D Pixel Art | Snapped world texels and a 2× or 4× feature-preserving resolve |
| Hybrid Mask | One of those treatments per surface, with independent per-material overrides |

The five buttons are exclusive. Clouds, the wizard tools, finger spells, impact frames and Flash-step have independent switches. They start off in Box World. The camera requires **Track hand**. Your Box World look, per-material overrides, type settings and pixel tuning survive a reload. Gameplay, camera use and the dummy do not restart automatically.

**Gore physics** loads the offline Rapier package on demand. Pick one of two targets in Box World.

- **Monsters & NPCs** follows combat across biomes. Hits splatter and defeats or knockouts break the character into moving pieces. Punch with **C** or cast a spell. Aim at a nearby character and press **E** to slice. Crew keep **E** for jobs, so use the panel's **Slice** button on them. Aim and use **Tear**, **Fracture**, **Carve** or **Splatter** for the other effects. These manual effects are temporary and leave HP, work assignments and saves alone. Tracked hands can pinch a limb and pull it away. Character hits stay local.
- **Spawn dummy** starts practice with the HIVE relay. Punch with **C**, slice with **E**, use the same five effects or pull a limb with a tracked hand. **Slice** and **Tear** act on the limb you aim at. A solid training block stands beside the dummy: **Carve** leaves craters in it, and it slices or fractures on its own. A three-hit combo shatters the target. Use **New dummy** after a cut.

Turn on **Grab** to pull without a camera. Hold the mouse or a finger on a limb and drag until it tears off. Start on the floor instead to drag a blood trail. Turn **Grab** off to look around by dragging again.

Switching targets, **Clear & stop**, **All off** or leaving Box World releases the previous simulation. Live meshes and skeletons remain owned by the game. The simulation partitions a copy of the current pose, with a size-matched fallback for loading or especially dense models. Physics uses one local ground plane. Moving the action to another area or elevation clears earlier debris and puddles.

**New dummy** at the same spot retires the broken target and its fragments. The floor stains, prepared shapes and HIVE subscription stay active until you move the practice spot or clear the effect.

## Try it in Windmill Hollow

| Control | Result |
| --- | --- |
| Drag, WASD, Shift | Look, walk and run. On a phone use the left movement pad and drag the view. |
| V or Overlook | Switch between the lane and a view of the whole scene. |
| 1, 2, 3 | Equip the palm, wand or hammer. |
| R or right click | Aim at a wall, floor or roof and choose king post, timber, plaster or masonry. |
| B, F, U | Cycle curved stairs, chair, table or wall. Place the glowing preview. Undo the latest change. |
| 4 | Raise the rocks. |
| 5 twice | Charge, then fire a rock if one is available, or fire the orb. |
| 6 | Step instantly to clear ground in front of you. |
| F7 or Effects | Adjust individual switches, depth bands, fibers, palette, glyphs, accent and impact duration. |
| I | Test an enabled impact. Flash effects start off. |

In Box World and the ability sandbox use the buttons in **Effects**. The numbered shortcuts above belong to the standalone scene. Existing host hotkeys keep their original meanings. **All off** hides the build and deactivates the new passes. In Box World the current host look remains available, including classic Symbols. Turn Build back on to restore your placements. The newest 128 actions fit in a session. Undo makes room when it fills. Reloading clears these temporary edits. The host save format is unchanged.

**Track hand** explicitly starts the local MediaPipe worker. Raise the index, middle and ring fingers with thumb and little finger tucked for a short hold. Pinch the thumb to the index or middle finger and flick the finger open. A sustained pinch charges the orb. Loss of tracking cancels the tracked charge. The controls work with the camera off. Box World shares its existing body and face tracker. Stopping the camera releases tracks, worker and temporary URLs. Models and WASM are verified at build time and no video is uploaded.

## Integrate another Three.js scene

The renderer and scene stay under host ownership. Pass the same Three.js r187 instance the host uses. The optional callbacks let the host validate endpoints and handle hits. A camera controlled by another system should receive movement through the host's own `move` callback.

```js
import {createSuite} from './index.js'

const suite = createSuite({
  THREE, scene, camera, renderer,
  lean: matchMedia('(pointer: coarse)').matches,
  reduced: matchMedia('(prefers-reduced-motion: reduce)').matches,
  move: (feet, previous) => actor.tryTeleport(feet, previous)
})
suite.configure({build:true, spells:true, flash:true, clouds:true})
suite.configure({mode:'paper', bands:7, fiber:3, palette:'eclipse'})
suite.configure({mode:'ascii', structuralMix:0, fineSymbols:true, cell:6, impact:true, frames:3, accent:'cyan'})

function frame(dtSeconds) {
  if (!suite.frozen) updateHost(dtSeconds)
  suite.update(dtSeconds)
  suite.render()
}
```

- `suite.impact(point, kind)` accepts world coordinates for a heavy hit, parry, spell or placement. `suite.flashStep(destination, previous)` accepts world-space foot positions. A host that already moved the player can call `afterStep(previous, destination)`. `withCamera(draw)` limits whip and FOV to the render and restores the original projection.
- `suite.landmarks(points, timestampMs)` takes 21 normalized MediaPipe landmarks, or null for tracking loss. `suite.wizard.setAim(x,y)` accepts normalized device coordinates. Pass pose data from one driver at a time.
- With an existing renderer, call `suite.effects.prepareFrame()` before the world capture and supply the resulting `frame` and complete MRT as `structure` to `suite.effects.apply()`. Restore the camera with `frame?.restore()` in a `finally` block. The native [post chain](../../../../scaffold/interface/genesis/arena/post.mjs) shows the full sequence.
- `suite.configure({mode:'standard'})` changes only the look. `disable()` also switches off gameplay. `dispose()` releases transient meshes, materials and GPU resources. Dispose the control host and stop its camera too.
- Clouds use a reduced-resolution mesh mask, sun scattering, depth fade and occluded radial shafts. Paper palettes are `parchment`, `eclipse` and `fjord`. Custom palettes take five six-digit hex colors ordered from dark to light.

## Symbols and structural materials

The [shared press](../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs) runs in World Tree, the realms, Box World, Arcane Arena, the ability sandbox and the village. Windmill Hollow opens in ASCII. At zero pattern mix, [Fine symbols](../../../../scaffold/interface/genesis/arena/ascii/fine.mjs) samples the lit center and four neighbors on the same material at similar depths. Brightness controls stroke weight and spacing. A sharp texture edge turns a stroke along the edge. The renderer fades between two fixed screen pitches with distance.

Village tiles follow the roof pitch. Timbers follow the long axis of each beam. Plaster stays upright. Box World planks follow the grain of the procedural boards. Grass grows in clusters that lean together according to their position in the world. Lit windows cast a soft halo. The sky stays clear. Untuned surfaces use the classic six alphabets, and protected artwork and spell overlays retain their original colors.

Raising the mix enables the optional surface renderer. It sorts 95 printable characters by ink coverage. [The stroke lookup](../../../../scaffold/interface/genesis/arena/ascii/type-cases.mjs) measures that font's 8×12 bitmaps and ranks similar shapes within each of 32 weight ranges. On a matched surface, a repeating joint, blade or strand picks the shape. The local light reading selects a heavier or lighter variant of that shape. The six Symbols families supply the untagged fallback. A 3×3 normal and linear-depth Sobel operator selects a directional edge stroke. Ink comes from a linear RGB MSDF of the pinned JetBrains Mono Bold outlines.

- In **Effects → ASCII Multi-Scale**, change **Material pattern mix**. At zero, uncheck **Fine symbols** to restore the classic grid. Above zero the characters follow the surface, and the slider controls how often material patterns choose their shape. **P** still switches between Symbols and the classic Engraved look.
- Expand **Material overrides** to search by name or catalog number, then change scale and density. Each slider honors that row’s limits. In **Hybrid Mask** assign a look to the selected material. Object overrides take precedence. In Arcane Arena use **G → Settings → Material patterns**.
- Use `mesh.userData.semanticId` or `material.userData.semanticId` for a one-based catalog number. The legacy `material_id` and `materialBank` pair is also accepted. Otherwise the longest known material, object or surface name matches. Box World and Arena instances route by block kind. A custom map stays protected by default. Set `preserveTexture: true` or `skipEffects: true` for a deliberate bypass. Set `semanticUV: true` for authored coordinates and `visualLayer` to `ascii`, `pixel`, `paper` or `standard` for a hybrid exception.
- Catalog entries live in [ascii_textures_300.md](../../../../scaffold/interface/genesis/arena/ascii/ascii_textures_300.md). The original [source list](../../../../scaffold/interface/genesis/arena/ascii/materials.md) and [family assignments](../../../../scaffold/interface/genesis/arena/ascii/families.json) remain available. Run `python client/tools/build-materials.py --check` to verify the catalog and atlas. Regeneration uses NumPy, Pillow, fontTools and the pinned font selected by `HG_FONT`.

### One geometry capture

`createStructure.capture` wraps the original material callbacks for one lit WebGL2 draw of each mesh. It preserves animation, instancing, UV transforms and alpha tests. It restores source material references after capture. A separately projected first-person viewmodel can use a second camera after a depth clear.

| Half-float attachment | Channels |
| --- | --- |
| 0 | Linear scene color with sharp bilinear texture sampling |
| 1 | Signed view normal XYZ and zero-based material ID 0–299. −1 is unmatched, −2 is protected artwork |
| 2 | Positive linear view depth (0 for sky), render mask, detail priority and auxiliary flags |
| 3 | Optional UV, overlay coverage and a sub-half-float depth residual for stable reconstruction |

Render-mask values are 1 for ASCII bypass, 2 for paper foreground in Hybrid, 4 for luminous effects and 8 for full protection. A separate bit (16) brings hands and crew faces into the classic grid while keeping them free of surface patterns. Bit 32 lets plain village instances supply a screen direction in the unused UV pair. Authored UVs take priority. The modes share the capture. Only Hybrid renders multiple candidates, then selects a single result at each pixel. Clouds precede the selected look. Impact frames and optional lens splatter follow it.

The optional surface renderer uses the inverse camera projection and dominant-axis projection. The tuned ranges are 0.120–0.140, 0.160–0.210 and 0.220–0.264 world units. The 2.2× spread also holds for live overrides. Solid architecture and characters have at least 92% cell density. Derivatives select a power-of-two octave near seven pixels of width. Close objects subdivide into smaller cells and oblique surfaces subdivide along their long axis.

The [pixel pass](../../../../scaffold/interface/genesis/arena/pixels/README.md) offers 480×270 and 640×360 reference grids. Non-integral displays adapt the logical extent for square integer pixel blocks. A detail mask can boost thin features. The default is three lighting bands and 2× supersampling. The palette, ordered dither, shadow motion and orthographic stabilization are optional.

The [standalone Unity 6 URP package](../../../../hexgenie-sandbox/unity6/README.md) and [physics package](../../../../hexgenie-sandbox/gore/README.md) are portable companions. Installation is independent of the Web release.

## Build and check

Use the existing pinned City dependency checkout, Node 24 and installed Chrome. Run from the repository root. `CITY_ROOT` selects that checkout. `HX_MEDIAPIPE` selects the verified 0.10.14 bundle containing the hand model, browser loader and WASM. World Tree also uses the pose model and the optional face model in `HX_FACE`. If the hand bundle is absent, the build keeps manual controls. The standalone lab and ability sandbox omit the unused pose model.

```powershell
node client/tools/build-spellcraft.mjs
node client/build.mjs
node scaffold/interface/genesis/arena/build-arena.mjs
node client/tools/build-spellcraft.mjs --check
node client/build.mjs --check
node scaffold/interface/genesis/arena/build-arena.mjs --check
$env:WIZARD_WEBGL = '1'
node --test client/test/*.test.js
node --test scaffold/interface/genesis/arena/*.test.mjs
node client/test/effects-modes.e2e.mjs
node client/test/pixel-engine.gpu.mjs
node client/test/gore-host.e2e.mjs
node client/test/gore-respawns.e2e.mjs
node client/test/gore-tools.e2e.mjs
node client/test/box-release.e2e.mjs
node client/test/box-frame-cost.e2e.mjs
node client/test/combined-symbols.e2e.mjs
node client/test/spellcraft.e2e.mjs
node client/test/visual-suite.gpu.mjs
$env:FP25D_PROOF = 'artifacts/visual-suite/cpu'
node --test client/test/fp25d.browser.test.mjs
node client/test/cloud-benchmark.mjs
node client/test/wizard-clip.mjs <path-to-10151.mp4>
node client/test/wizard-camera.e2e.mjs <path-to-10151.mp4>
npm --prefix hexgenie-sandbox/runtime run build
npm --prefix hexgenie-sandbox/runtime test
npm --prefix hexgenie-sandbox/runtime run test:e2e
```

The offline physics asset and dependency notices are pinned in `client/src/world/suite/optional`. If physics code changes, build `hexgenie-sandbox/gore`, run `node client/tools/pack-gore.mjs` and rebuild the client. Set `WORLD_URL` to the running local URL to exercise the signed loopback relay, and `UNITY_EVENT` to the Unity smoke test’s exported `haunt_ar.json` to use the exact serialized envelope.

The normal release check uses the launcher without a developer hash and tests both entrances. Live checks block outgoing room saves in the test browser. The optional frame check reports startup separately from steady timing, plus device-wide memory readings when available.

Set `CPU_GL=1` and `LEAN=1` for the SwiftShader fallback check. The clip tests use local video and a virtual stream. They never request the user's physical camera. Set `WIZARD_ROCK=1` for `wizard-clip.mjs` to replay every detected frame and tracking loss through the built game at the video's original timestamps. It requires a summon, charge and boulder launch in that order. The separate virtual camera check runs in real time and accepts either projectile.

The measured cloud comparison includes cloud drawing, shafts and their composite only. Its baseline is the bundled ray marcher, with the same atlas, camera, depth, pass sizes and light shafts. Results are specific to that GPU and scene.

`client/tools/export-village.mjs` exports this scene's geometry, placements and material classifications for the Unity companion. The reusable passes do not require the sample scene.

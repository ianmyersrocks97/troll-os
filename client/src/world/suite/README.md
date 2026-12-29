# Spellcraft

Open `client/Spellcraft.local.html` in a WebGL2 browser for the standalone village. To use Box World, open `client/WorldTree.local.html`, press **H**, then **F7**. The ability sandbox has the same **Spellcraft** button. The existing Symbols look includes the material patterns by default. Other modules in Box World and the ability sandbox start off. The CPU world and the small 2D client keep their existing controls and renderer.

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

In Box World and the ability sandbox use the buttons in **Spellcraft**. The numbered shortcuts above belong to the standalone scene. Existing host hotkeys keep their original meanings. **All off** hides the build and deactivates the new passes. In Box World the current host look remains available, including classic Symbols. Turn Build back on to restore your placements. The newest 128 actions fit in a session. Undo makes room when it fills. Reloading clears these temporary edits. The host save format is unchanged.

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
suite.configure({paper:true, bands:7, fiber:3, palette:'eclipse'})
suite.configure({ascii:true, structuralMix:1, cell:8, impact:true, frames:3, accent:'cyan'})

function frame(dtSeconds) {
  if (!suite.frozen) updateHost(dtSeconds)
  suite.update(dtSeconds)
  suite.render()
}
```

- `suite.impact(point, kind)` accepts world coordinates for a heavy hit, parry, spell or placement. `suite.flashStep(destination, previous)` accepts world-space foot positions. A host that already moved the player can call `afterStep(previous, destination)`. `withCamera(draw)` limits whip and FOV to the render and restores the original projection.
- `suite.landmarks(points, timestampMs)` takes 21 normalized MediaPipe landmarks, or null for tracking loss. `suite.wizard.setAim(x,y)` accepts normalized device coordinates. Pass pose data from one driver at a time.
- With a pre-existing scene color and depth target, use `suite.effects.apply({world:scene, camera, color, depth, width, height, encoded, into})`. A false return means to continue with the host draw. See `stage.js` and the sandbox runtime. Scene materials, override material, framebuffers and clear state are restored after each pass.
- `suite.configure({paper:false})` changes one pass without affecting others. `disable()` switches everything off. `dispose()` releases transient meshes, materials and GPU resources. If using `installSuiteControls`, dispose the control host and stop its camera too.
- Clouds use a reduced-resolution mesh mask, sun scattering, depth fade and occluded radial shafts. Paper consumes linear depth and octahedral normals. Its five-color palettes are `parchment`, `eclipse` and `fjord`. A custom palette is five six-digit hex colors ordered from dark to light. The final ink pass only renders on impact.

## Symbols and structural materials

The existing [Symbols renderer](../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs) now owns the catalog. World Tree, its realms, Box World, Arcane Arena, the ability sandbox and the standalone lab use the same fragment. One cell produces one glyph. The screen grid keeps the original depth scaling, smaller character cells, directional contours, atmosphere, bloom and pigment. On catalog surfaces the normal and depth gradients choose contour strokes. Lighting controls the ink color. The six existing alphabets still supply the fallback for unknown surfaces. Printed cloth, titan glyphs, hand marks and authored textures remain distinct.

- Press **M** or tap the Genie. Choose **World Tree → Arcane → Symbols → Fine-tune**. Move **Material patterns** to set the mix. Press **P** to switch between Symbols and Engraved. Box World also exposes pattern mix and cell width in **F7**. Switching off **Material patterns** there leaves the original Symbols look active. In the ability sandbox choose **Spellcraft → Symbols** and move **Pattern mix** to 0% to use only the six families. Preferences use a separate local key, leaving the game save intact.
- In Arcane Arena press **G** and choose **Settings → Material patterns**. The slider is saved in the arena settings.
- At 100% every matched surface uses structural type. Lower values distribute the two techniques in stable surface coordinates. At zero the native renderer returns to the original six families and frees the extra geometry targets. In the lab use **Effects → Symbols**. For code use `post.setRealmAscii({enabled:true, structuralMix:0.65})` or `suite.configure({ascii:true, structuralMix:0.65})`.
- The layer order is mesh clouds, paper, the selected look, then impact frames. The native Symbols and paper passes share a single geometry buffer.
- [families.json](../../../../scaffold/interface/genesis/arena/ascii/families.json) keeps the six alphabets, contour strokes, alpha markers and one-based catalog groups together. The generator writes the same assignments, material glyphs and bitmap atlas for Unity. The Unity **Looks → Mix** control selects structural coverage in 25% steps in both **Type grid** and **Wrap type**.

The original [300-entry list](../../../../scaffold/interface/genesis/arena/ascii/materials.md), compiled lookup data and 8 × 12 pixel font atlas live in `scaffold/interface/genesis/arena/ascii/`. Importers may set `mesh.userData.semanticId` or `material.userData.semanticId` to a one-based entry. Otherwise normalized material, object and surface names are matched by the longest known phrase. Box World uses the instanced `aKind` index. Arena uses its eight block kinds and the real grass vertex deformation. Its airborne blocks retain their existing crumble glyphs. The cloud mask uses entry 89. Use `preserveTexture: true` for a custom exception and `semanticUV: true` for authored UV coordinates.

Two integer RGBA8UI attachments hold local ID, bank marker, octahedral normal and 8.8 fixed-point surface coordinates. Entries 1–200 use bank 0. Entries 201–300 use bank 1. The public `material_id` is 0–199 within `materialBank`. The stored marker is bank + 1. Marker 0 is unmatched or sky, and marker 3 protects authored pixels. A glyph never spills into a different material at the cell boundary. Coordinate phase, normal and curvature choose a stroke. Lighting and shadows color it.

Run `python client/tools/build-materials.py --unity <VisualSuite>` after changing the list and its matching alias and pattern rows. Append `--check` for verification. The generator needs Pillow and the pinned JetBrains Mono Bold file selected by `HG_FONT`. The bitmap and its OFL notice travel inside the builds. The GLSL helpers are bundled from the [shader-skills library](https://github.com/gokayfem/shader-skills). Its notice is retained in `kit.glsl` and the generated source.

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

Set `CPU_GL=1` and `LEAN=1` for the SwiftShader fallback check. The clip tests use local video and a virtual stream. They never request the user's physical camera. The fixture reports describe the crop and timing. The measured cloud comparison includes cloud drawing, shafts and their composite only. Its baseline is the bundled ray marcher, with the same atlas, camera, depth, pass sizes and light shafts. Results are specific to that GPU and scene.

`client/tools/export-village.mjs` exports this scene's geometry, placements and material classifications for the Unity companion. The reusable passes do not require the sample scene.

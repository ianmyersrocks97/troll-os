# Board 05 · Materials and touch

In Forge, choose a material. Press into the Genie, drag until it stretches, then let go. Move two fingertips apart or hold Shift during a mouse drag to draw two lobes joined by a strand. Bring the fingertips closer together to compress the surface. Reduced motion shows a static pose for each input and restores the resting shape on release.

## Source and scope

`touch.mjs` retains City's pinned water, fabric, energy and glass definitions for water, cloth, fire and crystal. Jelly and paper retain their local glyph bands. The prior adapter provided a shared contact spring. The six original standalone touch solvers described in MAT-01 were unavailable in the supplied sources. The displacement, membrane and particle behavior in this build is a local implementation. It runs on the glyph stage. Web controls, device haptics and watch hardware have separate owners.

| Material | Visible response |
| --- | --- |
| Jelly | Compression follows the contact normal. A displaced grip narrows into a neck. A fling produces a dotted wake and a damped rebound. |
| Water | Pressure depresses the surface and lifts nearby water. An impact excites a two-dimensional wave grid and ballistic droplets. |
| Paper | Piecewise planar folds, pressure creases and a ragged edge move with the hand. |
| Cloth | Directional membrane stiffness carries ripples through a hanging fold pattern. |
| Fire | Upward phase motion shapes the flame. A lateral flick leans the tip, drives a heat pulse and sheds sparks. |
| Crystal | Triangular facets move together under pressure. Hard bevels and detached chips catch the light. |

## Adapter contract

`Contact.step(seconds, inputs, material, reduced = false)` consumes a batch before advancing time. Coordinates are relative to the stage center and its displayed glyph radius. Positive y points down. A down event supplies x and y. A move supplies x and y, optional signed pinch distance from the initial contact separation and optional axisX and axisY. The default separation axis is horizontal. An up event may include release velocity in stage radii per second. Cancel clears all contact state.

Stretch begins to separate at 0.42 radii and reaches full separation at 0.93. The separation decays on release. Motion time is capped at 60 ms per frame with substeps no longer than 1/120 second. Water and cloth share one 25 by 25 grid with pinned edges. Twelve particles rasterize into a 65 by 65 lookup once per active frame. Combined typed arrays use 22,140 bytes per contact, independent of display resolution. The renderer can reduce sampling density under load while continuing to process every input batch.

`Contact.sample(x, y, seconds, material, out)` reuses the caller's output object. The x and y fields are coordinates for the source density lookup. Density adjusts light, exterior contains detached ink in the range 0 through 1, and glyph is an optional printable ASCII accent for the mixed ramp. The renderer combines exterior with the body before discarding dim cells. Commands, history and colors stay outside the solver.

## Material silhouettes

`material-fields.mjs` draws five resting bodies using the same contact state. Jelly keeps the original inverse deformation. Menus, words, portraits and action shapes retain their own geometry. All five fields supply glyphs on the mixed ramp. The letter and symbol ramps retain the silhouettes and use their selected characters.

| Body | Geometry and ink |
| --- | --- |
| Water | Two curved sheets form a splash crown. Four elliptical rings cross the pool. Traveling membrane samples wrinkle the rim, with free droplets following an impact. |
| Paper | A mesh of thirty points carries mountain and valley creases. A broad diagonal flap crosses the front, with ragged fibers on the left and scraps below. |
| Cloth | A seam hangs between two high points. Curved rows of stitches follow the fold depth and the pleats reach a scalloped hem. |
| Fire | Twelve overlapping plumes rise from a bed of coals. Contact depresses the center and a sideways flick bends the curling tips and sparks. |
| Crystal | Seven interlocking prisms carry distinct light and dark planes. Each moves as one piece under pressure. Small faceted chips separate around the edges. |

Create one `MaterialField` per stage. For a non-jelly resting body, call `prepare(contact, material, seconds, cols, rows, radius, cellAspect, detail)` after the regular contact step. It returns false for an unsupported material or invalid grid. On success, `sample(index, x, y, out)` returns the caller's object with body intensity in `q` plus the same light, exterior and glyph fields as the adapter. Supply the cell index in row-major order. The engine combines `q` and `exterior` before applying its palette. Tear and pinch remap the lookup along the actual axis between contacts.

The additional field stores five bytes per glyph cell and 288 bytes for reusable vertex coordinates. Its typed arrays are capped at 180,288 bytes per stage for 36,000 cells. All marks and faces clip at the stage bounds. The lower detail level can sample the water, cloth and fire surfaces every second column. The planar meshes retain their sharp edges. Held contacts stay at full resolution. No canvas paths, images, new fonts or downloads supply any body.

## Verification

Run `node --test touch.test.mjs` from this folder for the pure solver suite. It checks the six release paths, pressure contours, split orientation, wave propagation, pool continuity, particles, matched 30/60/120 Hz traces, reduced motion, invalid inputs and bounded storage. The final diagnostic measures 36,000 sample calls per material. Timings vary by machine and omit rendering.

Run `node --test material-fields.test.mjs` for the silhouette suite. It compares pairwise occupied-cell masks independently of hue or glyph choice. It also checks input response, deterministic full-motion release, exact reduced-motion reset, split orientation, resize, clipping, stable storage and a maximum-size field benchmark. The benchmark includes field construction and all cell lookups. It excludes atlas drawing and browser composition.

Run `node --test touch.browser.test.mjs` against the standalone build, or set `HG_TOUCH_HTML` to an alternate local build path. Optional `HG_TOUCH_CAPTURES` points to an existing directory for canvas captures. The browser suite uses one offline Chrome instance with GPU acceleration disabled and checks visible ink changes, mouse and simulated touch input, release, and menu isolation. A compact browser viewport does not establish physical phone or watch performance.

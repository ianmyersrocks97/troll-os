# Board 01 · Word flight

The only source is the string explicitly submitted to the Word Engine. The module has no access to selected text, page content, files, commands or saved drafts. It imports the shipped Firebird data and keeps animation geometry in memory.

## Building the plan

Call `sentence(text, cols, rows, {shape, seed})` once at the start and again on resize. The optional fourth argument defaults to the bundled Firebird and seed zero. A seed is an unsigned 32-bit integer. A custom target can be a point file parsed as data or the result of `loadShape`. The bounds are 480 UTF-16 code units, at least two columns and one row, and at most 36,000 cells. This matches the command input's existing length limit.

Each frozen mark stores the exact grapheme in `g` and `glyph`, its source UTF-16 `index`, stable ordinal `owner`, whitespace-delimited `sourceWord`, and width `w`. Wide CJK and emoji clusters occupy two cells with one owner. Source positions use whole words where possible. A run longer than the measure breaks at a grapheme boundary. Colors are suggested palette indices, and the layer is the foreground overlay. The caller retains the original plan to finish or interrupt a flight.

`formation(marks)` returns frozen integer grid positions with intensity `q` between zero and one. The supplied Firebird uses its approved point order for both wings, head, body and tail. Other shapes remain point clouds. Giving another point cloud the same name does not grant it the Firebird topology. The allocator reserves horizontal runs for intact words, longest first, then expands near the contour when needed. If the grid cannot contain all owners simultaneously, they can share locations. The source string and order remain exact.

## Drawing the round trip

Cache the formation when creating or resizing a plan. Reuse that lookup for the frames of the same flight.

```js
const marks = sentence(text, cols, rows, {shape, seed: 0})
const target = new Float32Array(cols * rows)
for (const {x, y, q} of formation(marks)) target[y * cols + x] = q
```

Use `formationMix(phase)` to blend the underlying density field toward this mask. The mix is one from phase 0.42 through 0.58 and zero at both endpoints. Overlay the returned graphemes in `flight(marks, phase)` at cell coordinates `x` and `y`. Skip whitespace during painting only. Use the shipped atlas where possible and a fallback for full grapheme clusters. Maintain the original text separately for selection and accessibility.

Every cubic control lies within the usable rectangle for that mark's width. Each returning mark retraces the same path in reverse. `vx`, `vy` and `velocity` give the analytic derivative in cells per unit of normalized phase. Divide by the duration in seconds for cells per second. Both endpoints and the assembled hold have zero velocity. Reduced motion can go immediately to phase one. Reconstruct the exact string using `marks.map(m => m.g).join('')`.

Run `node --test words.test.mjs terminal.test.mjs` from this folder. The tests include 128 deterministic mixed-script layouts, two-cell and 36,000-cell extremes, full-width ownership, signed velocity checks, malformed shapes, mutation attempts, and the terminal renderer. Terminal safety filtering takes place before the word plan is created.

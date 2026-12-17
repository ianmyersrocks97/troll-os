# heads (BLOB-09)

Build-time, offline projection of the 48 City head GLBs into small ASCII density seeds. Private local dev only; the City heads are Ian's own Tripo output and **the licensing hold applies**: do not publish the seeds or the GLBs until the Tripo terms are confirmed. No GLBs, images, dependencies or names are bundled.

```js
import {buildHeads} from './heads.mjs'
const heads = buildHeads(cityRoot)   // sync; default CITY_ROOT or C:/Repos/hexgenie-city
// [{index, width, height, rows:[ 'equal-length ASCII', ... ]}] x 48, ~20 KB as JSON
```

- `rows`: `' '` empty, `'1'`..`'9'` density. Grid fits 30x20 glyphs (cell ~1:2), aspect kept, so wide flat heads are 30 columns by 5 to 13 rows and tall ones are narrower.
- Density = half coverage of the cell's 4x8 subsamples + half mean front-depth (nearest surface, 0 = back, 1 = front). Front view looks down -Z (heads face +Z), x right, y up. Only +, -, *, / and floor, so output is bit-stable.
- **Index** = position in City `src/scenes/characters/heads.json` `heads` (the array `build.mjs` already reads). `heads[i]` metadata pairs with `records[i]`. `heads-lock.json` stores `key = headKey(file stem)` (a hash, no names) so a caller can assert the pairing: `headKey(stem) === lock.heads[i].key`.
- **Pins** (`heads-lock.json`): sha256 of `heads.json` (same pin as `build.mjs`), of each GLB, and of each head's rows. Any changed byte, reorder, missing/extra file or projection change throws before output. The head directory must hold exactly the catalog's files.
- Rebuild the lock after a deliberate asset change: `node heads.mjs --write-lock [cityRoot]` (add `--show` to print the glyphs).
- Tests: `node --test heads.test.mjs` (real files, plus mutations on a temp copy; the lock test edits `heads-lock.json` and restores it, so do not run it in parallel with a build).

Ceilings: front view only (slab heads read as thin strips; a top view would suit them better); one pinned lock, no per-head overrides.

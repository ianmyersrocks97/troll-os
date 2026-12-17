# Extended glyph coverage (REN-05, REN-06)

`glyphs.mjs` is one isomorphic file (no imports, no network, no deps). Tests: `node --test glyphs.test.mjs` (10 tests; the three browser tests use local Chrome via City's playwright, offline, and skip if it is absent).

## API

Build time (`build.mjs`):

```js
import {stageFont} from './glyphs.mjs'
const staged = await stageFont(fontBytes)   // throws "Font changed: <sha>" unless it is the pinned v2.304 Bold
// inline JSON.stringify(staged) into the page, for example as a define next to __HEADS__
```

`stageGlyphs(bytes)` is the sync, hash-free variant. Staged data is about 3 KB:
`{v:1, key, font:{sha256,upm,advance,ascent,descent}, g:[{n,fit,r:[lo,hi,...]}], x:{missing,advance,blank,invisible}}`.
`g` lists what survived, per group, as flat inclusive ranges. `x` lists every dropped codepoint with its reason.

Browser:

```js
import {expand, measureGlyphs, EXT_BASE} from './glyphs.mjs'
const set = expand(staged)                  // validates; set.idOf(cp) -> EXT_BASE+i, or -1; set.cps, set.tile
const atlas = await measureGlyphs(staged, {family:'JetBrains', maxMs:8000})   // cached per staged.key
atlas.canvas      // grey atlas, R = ink, 24x36 cells, 1 px gutter, 64 columns (1536 x 540 for 928 glyphs, about 3 MB)
atlas.rect(id)    // {x,y,w:22,h:34} content box for an extended id
atlas.lookup(cp)  // {id, coverage, six:Float32Array(6)} or null if absent or rejected
atlas.coverage, atlas.six, atlas.ok, atlas.px, atlas.rejected, atlas.complete
```

`six(w,h,samples,scale)` is `shape.mts` `six()` verbatim (parity tested against it). `measurer({font,...}).measure(cp,'text'|'tile')` is the per-glyph probe the atlas uses, exported for calibration. `clearGlyphCache()` drops the cache.

## Rules

- **IDs.** Core ids 0..109 are untouched. `expand` refuses any codepoint below U+00A0. Extended glyph `i` (ascending codepoint) has id `110 + i`. Ids come from the staged list, not from measurement, so a glyph rejected at load keeps its id with `ok=0` and the shader can fall back.
- **Groups.** Latin-1 (A1-FF), Latin Extended A, B and Additional, Greek and Greek Extended, Cyrillic and Supplement, arrows (2190, 27F0, 2900), maths operators (2200, 27C0, 2980, 2A00), box drawing, blocks, geometric shapes, Braille.
- **Presence (REN-06).** Build: cmap (formats 4 and 12) must map to a non-zero glyph, with the mono advance (600/1000, which drops combining marks) and a non-empty outline. Soft hyphen is excluded as invisible. Browser: each glyph's `measureText` width must equal the mono advance, otherwise it was not drawn by the shipped face and is rejected (`width`).
- **Ink.** Same geometry as `make_atlas.py`: 22 x 34 content box, shared baseline (cap height centred), size 36 stepping down to 19 until the ink fits, 4x supersample and box downsample. Box, block and Braille glyphs are stretched from the font's line cell (advance by ascent plus descent) to the content box, so neighbours join. Six regions come straight from that 22 x 34 ink.
- **Bounds.** At most 4096 glyphs and a 4096 px atlas side (checked). 4x scratch canvas of 88 x 136 px. Measuring yields to the event loop every 12 ms and stops at `maxMs` (`complete:false`, not cached). `signal` aborts. Cache holds at most 2 atlases.

## Evidence (this font, 2026-12-17)

- Pinned font sha256 `5590990c...79dcb` matches `build.mjs`. Staged 928 of 2,847 wanted codepoints. fontTools independently gives the same 928 per range.
- Kept: Latin-1 94, Latin Ext-A 126, Ext-B 34, Latin Additional 97, Greek 79, Cyrillic 122, arrows 40, maths 133, box 128, blocks 32, geometry 43.
- Dropped: 1,918 missing (almost all of Latin Ext-B, Greek Extended, much of Latin Additional and of historic Cyrillic, many arrows and maths), 0 by advance or outline, 1 soft hyphen.
- **Braille is absent from JetBrains Mono Bold v2.304 (0 of 256).** It cannot be added without a second font. That would need a font owner decision, since the OFL notice and the pinned hash cover this font only.
- Browser calibration: the same measuring path reproduces City's `literalCoverage` for 11 ASCII glyphs (`@ # H A g j Q . - % _`) within 0.013 absolute. Canvas and PIL anti-alias differently, so it is close, not identical.
- Full measure of all 928 in headless Chrome: 0.8 to 1.2 s, nothing rejected. Full block coverage > 0.97, upper-half block six = `[1,1,.5,.5,0,0]` within tolerance, box horizontal and vertical symmetric, and canvas pixels round-trip to the table within 0.01.

## Limitations

- Ink here is canvas-rasterised, so values differ slightly from PIL output (above). Atlas ink for core ids 0..109 is still City's PNG.
- The width check catches fallback fonts with a different advance. A fallback that is also exactly 0.6 em wide would not be caught. The build-time cmap filter removes that case for this font, because only present glyphs are ever asked for.
- The `nofit` rejection path (no size 19..36 fits) is implemented but no glyph in this font triggers it, so it is untested.
- Rendering the extended atlas in the shader (a second texture, or merging it with the City PNG), ramps (REN-07) and `build.mjs` wiring are for the integrator. Nothing existing was changed.

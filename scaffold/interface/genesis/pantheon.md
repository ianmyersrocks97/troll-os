# S7 Pantheon Map

Integration: `import {createMap} from './pantheon.mjs'`, then `const map=createMap(api,change,re)` and call `map()` inside `show('map')`. It returns `[root]`. Remove the old `map()`, and the unused `#mapArt` rule in surface.css. Add `pantheon.css` to the `styles` list in build.mjs after `tiers.css`.

- Needs `api.state`, `api.navigate` and the places.mjs `change`. `re` is unused (the view redraws itself).
- Themes are data in `glyphMaps` (art) and world.mjs (names). Art is ASCII only; tiles are 9x3, scenery is 30 columns, scaled with `cqw` so it fits 200 px up.
- Every edit (rename, World, apply names) goes through `change()` and is saved to a local trail (20). Roll back restores theme, names and places only, never mood, material or glyphs.
- Names apply only after a preview. Import (`readNames`) is strict: exactly `{names, places}`, 1–32 plain characters, 4 KB cap.
- No model, permission or network state is read or written. "Doing now" always says unknown.

Test: `node --test pantheon.test.mjs` (`PAN_SHOTS=<dir>` saves screenshots; the browser block skips without Chrome).

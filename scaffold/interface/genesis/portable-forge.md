# Portable Forge

One strict, versioned JSON file that carries what you made in the Forge, plus a review-then-replace import with Cancel and Undo. Legacy look files keep working. Nothing here edits an existing module; the integrator wires it in (below).

## What the archive holds

```json
{ "format": "hexgenie-forge", "version": 1,
  "look":     { "theme","mood","material","ramp","names":{…5},"places":{…5} },
  "shapes":   { "items":[{"id","mask"}…≤12], "selected": "<id on the shelf>" | null },
  "meanings": { "active":bool, "haptic":bool, "links":{"idle","busy","saved","private","stream","document"} } }
```

- **look**: exactly the file `Export look` writes, validated by `readLook` (custom names stay: 1–32 characters, NFC, no control/format/private characters, no `<` `>`).
- **shapes**: the personal rack (`hexgenie.v1.forgeShapes`), validated by `readShelf` (13×13 masks of `.`/`#`, unique IDs, ≤ 12). `selected` must be an ID on the shelf or `null`. Built-in stamps and the bundled bird are never exported as "selected": only personal shapes are.
- **meanings**: the material meaning links (`hexgenie.v1.feel`), validated by `readMeaning` plus exact keys.
- **No user-defined glyph ramp exists.** `ramp` is one of `mixed | letters | symbols` and rides inside `look`. Nothing was invented for custom ramps.
- **Never carried:** licenses, GLB or private head geometry, credentials or tokens, names kept outside the look (the guide's name, drafts, messages), server capabilities, pack records or authority, commands, code, URLs, paths, permissions. The reader names the offending key and refuses (`heads`, `glb`, `license(s)`, `token`, `credentials`, `capabilities`, `permissions`, `pack(s)`, `draft(s)`, `server`, `command(s)`, `code`, `script`, `url`, `path`, …). The writer rebuilds from the three validators, so unknown fields cannot leak out.

Strictness: all five top-level keys and exact keys at every level, `version` must be 1 (newer versions are refused, not guessed), `__proto__`/`constructor`/`prototype` keys are refused, input is capped at 32,768 characters before parsing (a real archive is ~4 KB), and the result is always rebuilt as fresh plain objects. Round trip is exact: `writeArchive(readArchive(t)) === t`. A UTF-8 BOM is tolerated. JSON duplicate keys follow `JSON.parse` (last one wins), so they cannot add fields.

## API (`portable-forge.mjs`)

| Export | Purpose |
|---|---|
| `writeArchive({look,shapes,meanings})` → text · `readArchive(text)` · `readPortable(text)` | Schema write/read. `readPortable` also accepts a legacy look file and returns `{kind:'look'\|'archive', look, shapes:null\|…, meanings:null\|…}`. |
| `writeLegacyLook(look)` | Byte-identical to `places.mjs` "Export look". |
| `canonLook / canonShapes / canonMeanings` | The section validators (use the real project readers). |
| `readCurrent(adapter)` | Current state, canonical. A section that cannot be read is `null` with a reason in `problems`, and is never overwritten. |
| `exportForge(adapter)` | Archive text of the live state. Refuses if any section is unreadable. |
| `planImport(current, incoming)` | Pure preview: per section `same / changed / kept / blocked` with human lines (`Mood: violet → space`, `Adds shape "moth"`, `Removes shape "star" (not in the file)`). Touches nothing. |
| `applyImport(adapter, incoming, {expect})` | Replaces every changed section. Rolls back on failure. `expect` = `plan.fingerprint`; if state moved since the preview the result is `stale` and nothing is written. |
| `rollback(adapter, snapshot)` | Restores a snapshot from a result (re-validated first). Success is judged by reading the live state back, not by the setter's word. |
| `stateAdapter({...})`, `writeKey(storage,key,value)` | Ready-made adapter over `state` + `localStorage`; `writeKey` is true only if the exact text reads back. |
| `portablePanel(adapter, {ui, onChange, initial, file})` | UI creator, returns an **array of nodes** (export buttons, import, review, status, Undo). |

`applyImport` results: `status` is `applied | session-only | rolled-back | rollback-unsaved | rollback-incomplete | stale | nothing`, plus `message`, per-section `sections[{key,status,message}]` and `snapshot` (frozen). `session-only` means device storage did not keep it, and the message says it will be lost on reload. `rollback-incomplete` names the sections that could not be restored. `rollback-unsaved` means everything reads back as before in this session but device storage did not confirm it, so the imported version may return on reload; only `rolled-back` says "Nothing was replaced." A setter that throws is treated as not applied only if its section still reads back as before.

### Adapter contract

```js
{ getLook(), setLook(look),            // setLook may be places.mjs change(); see stateAdapter
  getShelf() -> items[], setShelf(items),
  getSelected() -> id|null, setSelected(id|null),
  getMeaning(), setMeaning(m) }
```
Setters get fresh copies and must return exactly `true` (stored on this device) or `false` (applied this session only), or throw (not applied). Anything else counts as a failure and is rolled back, because the app can no longer say whether it saved. A setter that throws is treated as not applied; `setSelected` throwing after `setShelf` succeeded restores the shelf.

## Integration (for places.mjs + main.mjs)

No change to `main.mjs` is required. `state.look` and `state.meaning` are mutated through the adapter, and `meaning` is changed **in place** because the material panel holds those objects. Include `portable-forge.css` next to `forge-studio.css` in the build.

`places.mjs`:

```js
import {portablePanel,stateAdapter} from './portable-forge.mjs'
import {toShape} from './forge-studio.mjs'
// …inside places(api):
let studio=createForgeStudio(api)            // was const
let lastPortable=null
const adapter=stateAdapter({
  state,
  applyLook:next=>change(next),              // change() stores the look; the adapter reads it back to check
  refresh,
  afterShelf:()=>{studio=createForgeStudio(api)},   // the studio reads storage once, at creation
  getSelected:()=>engine.shape,              // readCurrent keeps it only if it is a personal shape
  setSelected:id=>{
    if(id){const item=adapter.getShelf().find(s=>s.id===id);if(item)signal('custom','Showing '+id+'.',{shape:toShape(item)})}
    return true                              // selection is live-only, so there is no storage to fail
  }})
const portable=()=>portablePanel(adapter,{initial:lastPortable,onChange:r=>{lastPortable=r;re()}})
// in forge(): after studio(), before h('Save a look'):   ...portable(),
```

Why the re-render matters: the open shape studio keeps its shelf in a closure. After a shelf import it must be rebuilt (`afterShelf` + `re()`) or its next **Save shape** would write the old shelf over the imported one. `onChange` hands you `{message,sections,snapshot}`; passing it back as `initial` keeps the result and **Undo import** visible after the page redraws. Leaving Forge drops the Undo record (`lastPortable` can be cleared on `navigate` if you prefer).

## What the user sees

1. **Export Forge** / **Export look only** (legacy). Disabled with the standard note on the offline Android build.
2. **Import Forge or look** picks a file. Nothing is changed. A review opens and takes focus: each section says `will change`, `no change`, `untouched` (look files leave shapes and meanings alone) or `blocked` (the current shelf is damaged, so it is not replaced), with the exact lines. Replacing drops shapes that are not in the file, and says so.
3. **Replace with this file** (only if something would change) or **Cancel** (Escape works). Cancel changes nothing.
4. The result is announced in a status region, per section. **Undo import** restores the snapshot.

Accessibility: `role=status`, focus moves to the review, state is spelled out in text (colour and border are second cues), buttons are ≥ 2.75 em, narrow layout stacks buttons, high contrast (`data-hg-contrast=high`) and `forced-colors` are styled, user text is only set with `textContent`.

## Checks

`node --test portable-forge.test.mjs` (17 tests, no browser): round trip, legacy look, custom names and control characters, ~40 malformed inputs, prototype keys, private heads/licenses/credentials, oversize and depth bombs, preview/cancel/Escape, replace, undo, stale preview, partial failure at each step, failed rollback, silent storage failure, in-place meaning update and a source scan for `innerHTML`, `eval`, network and randomness. The UI tests use a tiny fake DOM. Browser behaviour was also checked offline in a scratch copy (320 px, 390 px high contrast, 1100 px; keyboard, Escape, confirm, undo, bad file, download); that scratch script is not part of the suite.

## Caveats

- Selection is live only: `getSelected` has no stored value in the current app, and an import sets the engine's shape but cannot persist it.
- A shelf import needs device storage (the studio can only show what it loads). If storage fails, the shelf is **not changed** and the rest is rolled back, instead of claiming "session only".
- Replacing is whole-section: an import never merges with the current shelf or meanings.
- Look import goes through `change()`, so it lands on the existing Undo look stack too.
- The undo record lives in memory: reloading the page drops it.
- The 12-shape cap, 13×13 grid and ID rule come from `forge-studio.mjs`; if those change, the archive follows automatically, but old files holding more than the new cap would be refused.

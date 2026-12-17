# S10 · Pack track

Offline Game Pass for the desk. It replaces the body of `packs()` in `places.mjs` with `createPacks(api, hooks)`. It reads and writes this browser's storage only. It never buys, downloads, installs, enables or learns anything, and it never opens Work drafts.

## Integration (one place, four lines)

```js
import {createPacks} from './pack-track.mjs'
// inside places(api), after change() and re() exist:
const packTrack=createPacks(api,{change,re})   // api needs {state,signal}; refresh/navigate only used by the defaults
function packs(){return packTrack.show()}      // returns an array of DOM children, like the old packs()
```

- Remove the old `pack`/`lookBeforePack` lets, `initial`, `readStock`, `describe` and the old `packs()` from `places.mjs`. The module owns the same storage keys (`pack`, `beforePack`) with the same validators, so saved sample packs keep working.
- Add `pack-track.css` after `rest.css` in `build.mjs`'s style list.
- `hooks.change(look)` must apply a look (same function as in `places.mjs`). `hooks.re()` repaints the page. Both have working defaults built from `api`.
- Required labels are unchanged: `Local · First light`, `Open local pack`, `Keep selected`, `Remove`, `Kept on this device`, `Shelf empty`, `Create local pack`, notice `Choose one or two items.`, items `Space colors` / `Crystal touch` / `Letters only`. Signals are still `speak` then `progress` for the sample.

## What the user sees

1. **Shelf.** The included sample (badge `SAMPLE · included with this desk`) and any imported pack (badge `IMPORTED FILE`, dashed border). Each card shows what it changes, size on disk, hardware, owner and source before anything is kept.
2. **Pack track.** A path of nodes: Open a pack, Keep your choice, Review in Rest, Import a pack file (optional), Remove something later (optional). `[#]` done, `[>]` next, `[ ]` later, `[-]` not tracked, always with a word. The count ("2 of 5 steps done") is computed from the nodes. Optional steps never become "next". Nothing is timed and nothing expires.
3. **Four crates.** Skill, Local, Community, Cosmetic: four distinct ASCII silhouettes (diamond, banded chest, basket of figures, ribboned gift), each with a closed and an open frame and its own palette colour. Each legend entry says plainly what is and is not possible offline and how many of that kind are on the shelf.
4. **Reveal.** Opening a pack makes the crate glyphs fly to the exact character positions of the item names. The real text is in the page the whole time (transparent while flying), so screen readers and copy work. **Skip animation** ends it. Under reduced motion (`api.state.reduced`, `html[data-hg-motion=reduce]` or no Web Animations) there is no flight: the open crate frame and "Revealed 3 items from the crate." appear at once. Focus moves to the first item.
5. **Ownership.** Each pack says: "You. Private to this browser on this device. No account, no sync, nothing sent." The "Who owns these" section lists the four storage keys.

## Truthfulness rules (G-12)

- **Sample vs real.** The sample is a fixed record written into the desk and says so ("not made from your activity"). Only packs imported from a file you chose are called imported, and the desk says it cannot tell who made them. Skill, community and cosmetic crates say none can be obtained here.
- **Import** takes sealed packs only, through `readPack` (strict: no code, links or permissions), max 8 KB, 8 packs, no sample id, no duplicates. Opening and keeping stay the user's choice. Keeping an imported pack records the choice and **applies nothing**. Only the sample applies a look, as before.
- **Size.** Disk and graphics memory are what the file declares, for the whole pack, and the desk says it does not test hardware and that the file gives no per-item sizes. The one measured number is the exact byte length of the record stored in this browser, now and (for local packs, live as you tick) after keeping.
- **Milestones.** Open/keep/import/remove come from the pack records plus a bounded local log (`hexgenie.v1.packtrack`: pack id, step, two counts; no text, no times). **Review in Rest** reads `hexgenie.v1.rest` through Rest's own `readRest` and counts decided sample changes. It is labelled "Saved Rest choices on this device. Not rechecked here." It is read, never written. **Work notes** and **Model learning** are shown as `[-] Not tracked` / `Not measured` with the reason: Work drafts are private, and no model is connected.
- A removed pack is not treated as proof it was opened.
- **Clear track history** empties the log only, after a question (see Destructive actions). Packs are untouched. Storage failures are reported in a notice and in the ownership section.

## Destructive actions (WORK-11)

Removing one kept item, removing a whole pack and clearing track history all ask first. Nothing is written until you choose the "Yes" button.

- **The question** sits where the button was (one at a time) and lists what is lost: the item or kept items, what happens to your look (sample only), whether the pack goes with its last item, what the track will note, and that Undo is offered. Imported packs say "Nothing on your desk changes. This file lists names only."; their items are inert and never touch the look, whatever they are called. History says how many events are forgotten (opened/kept/removed/imported), which steps would stop showing as done, and for which steps counts such as times opened or items kept would disappear.
- **Cancel.** "Keep item", "Keep pack", "Keep history" or **Escape** (it stops at the question, so the desk's own Escape-goes-home does not fire). Focus returns to the button that asked.
- **Keyboard.** Opening a question puts focus on its "Yes" button (`#pt-yes`); Tab reaches the Keep button.
- **Appearance (sample only).** A kept item goes back to the look saved when you kept (or the desk default if that was not saved) only if that value is still the one the pack set. If you changed it in Forge since, your value stays and the question says so. Other Forge edits are never touched. Whole-pack removal does this per kept item in one look change (one step in Undo look).
- **Undo.** After a removal or a history clear a notice at the top of the panel (inside "Who owns these" for history) takes focus and offers "Undo removal" / "Undo clear". Undo restores the pack record (same shelf position), the exact previous track log, and re-applies the look only for keys that still hold the value removal set. A later edit of yours is left alone and named in the notice. It is memory only: any later pack change (open, keep, import, create local pack, another removal), or a reload, drops it. No timer.
- **Notes.** `hexgenie.v1.beforePack` is kept after removal so Undo and the next removal use the same saved look. It is overwritten the next time the sample is kept.

## Existing checks that must change

`browser.test.mjs` ("Packs honor selection limits…") clicks `Remove` twice and expects the pack gone. Each click now only asks. Replace

```js
await button(p,'Remove').first().click()
await click(p,'Remove')
```

with

```js
await button(p,'Remove').first().click()
await click(p,'Yes, remove item')
await click(p,'Remove')
await click(p,'Yes, remove item')   // last item: the pack goes too
```

Item buttons keep the exact accessible name `Remove` (their item name is attached with `aria-describedby`). No other file in `scaffold/` clicks pack Remove, Remove whole pack or Clear track history.

## Storage

| Key | Content |
| --- | --- |
| `hexgenie.v1.pack` | sample pack record (unchanged format) |
| `hexgenie.v1.beforePack` | look before the sample was kept (unchanged) |
| `hexgenie.v1.packshelf` | `{format:'pack-shelf-v1',packs:[…]}` imported packs, canonical JSON, ≤ 8 |
| `hexgenie.v1.packtrack` | `{format:'pack-track-v1',events:[[id,step,n,n]…]}`, ≤ 60 events |

Readers reject anything that is not byte-for-byte what the module would have written.

## Exports

`createPacks(api,{change,re})` → `{show(), sample, shelf, log}`; pure and testable: `trackModel`, `sizeFacts`, `diskText`, `gpuText`, `itemName`, `crateArt`, `kinds`, `readLog`, `readShelf`, `restProgress`, `restorePlan`, `planText`, `historyLoss`, `SAMPLE_ID`, `SAMPLE_ITEMS`.

## Checks

```powershell
node --test scaffold/interface/genesis/pack-track.test.mjs   # 29 tests: 8 pure, 21 offline Chromium
$env:HG_PACK_SHOTS='D:/somewhere'                            # optional full-page screenshots
```

The browser tests cover keyboard use, reduced and full motion, skip, import and every refusal, removal with confirmation, cancel, focus return, Undo, preserved Forge edits, inert imports, persistence across reload, no writes on mount, no network, no page errors, and widths 240, 320, 390, 1180 and 1800 with high contrast and 130% text (no sideways scroll, 44 px targets, crate art not clipped).

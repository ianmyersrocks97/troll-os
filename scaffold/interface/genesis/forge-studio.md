# Forge · Shape studio

Open Forge, then expand **Shape studio** under the Shape rack. The studio edits a working copy. Existing themes, material choices, bundled shapes and opened files stay intact.

## Make a shape

1. Choose one of twelve starter silhouettes, choose **New blank**, or use **Edit shape file**. The live Genie shows each edit. The board has 13 rows and 13 columns. The center row and column carry small plus signs.
2. Choose **Draw** or **Erase** and drag across the cells. Choose **Scroll** to swipe over the drawing without editing it. **Mirror** reflects the stroke across the vertical centerline. **Zoom** enlarges the center or a corner to seven by seven cells. Coordinates and exported points still refer to the full grid.
3. Rotate clockwise, flip left to right, or compare the original with the working copy under **Before / after**. **Reset drawing** restores the opening design and ID. Undo and redo track forty edits. One drag makes one history entry, including interpolated cells and their mirror copies. A canceled touch rolls back the active stroke.
4. Choose a shape ID using 1–32 lowercase ASCII letters, digits or hyphens. **Save shape** keeps a copy on this device. An existing ID changes the action to **Update saved shape**. Use a different ID to keep both versions.
5. **Use for words** selects this drawing in the existing word engine and focuses the command field. Enter a sentence. The usual command names still work as commands. Full motion shows the glyph flight. Reduced motion retains the usual instant completion behavior.

Tab reaches one cell of the pad. Arrow keys move the cursor. Home and End select the row edges. Control plus Home or End selects the first or last cell. Moving outside a zoomed view returns to the full grid. Space or Enter applies the selected tool. Delete or Backspace erases. Control or Command plus Z undoes a stroke. Shift plus that shortcut redoes it. All transforms and history operations also have buttons.

## Files and storage

**Export shape** writes `HexGenie-<id>.json`. Use **Load shape** in the original rack to preview the full-resolution point file. **Edit shape file** rounds points to the nearest studio cell, merging any overlaps. The original file is never changed. The studio accepts JSON containing only `id` and `points`. The existing `loadShape` reader enforces the ID and 1–2048 finite coordinate pairs between −1 and 1. Input files are capped at 65,536 bytes by the existing file control. An invalid file leaves the working copy in place. On the offline Android wrapper the standard disabled file controls apply. Shapes remain separate from the existing look file.

The working copy and history live in the open session. Only an explicit save, update or removal writes the rack. The browser key `hexgenie.v1.forgeShapes` stores version 1 and up to twelve distinct IDs with 169-character row-major masks. Each mask contains only dots and number signs. Empty drawings cannot be saved or exported. Removing a saved design opens a working copy so it can be saved again. The previous drawing remains available through Undo. Unavailable storage or a damaged rack triggers a session-only warning. A damaged rack stays untouched.

## Integration and checks

`createForgeStudio(api)` returns the `studio()` factory for the Forge panel. Create it once beside the existing work editor. Include `forge-studio.css` in the standalone build. The studio calls the existing custom shape signal with an approved frozen shape. It schedules at most one stage update per animation frame and leaves navigation, appearance storage and the engine to their existing owners.

Run `node --test forge-studio.test.mjs` for the nine editor and schema tests. To exercise a built local page too, use a separate test copy and point `HG_FORGE_HTML` at its absolute path.

```powershell
$env:HG_FORGE_HTML = (Resolve-Path -LiteralPath './HexGenieOS.html').Path
node --test forge-studio.test.mjs
```

The optional browser test uses a disposable offline Chrome context with GPU acceleration disabled. It checks mouse and touch gestures, zoom, keyboard editing, file handoff to the existing loader, validation, persistence across reload, the damaged-rack fallback and compact layout. Simulated touch does not establish physical device performance.

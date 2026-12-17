# Vendored from the owner's coach-app (read-only copy)

These files are the owner's own code, copied byte for byte with their headers intact. Do not edit them here; take a new copy and update this table instead. They are used only through `touch-skin.mjs` (touch physics, slot M04, ruling R7) and `living-window.mjs` (tilt, slot M03).

Source repository: `D:/Repos/coach-app`, branch `w/r118-recovered`, commit `16618a6109a6aefb48bf3fae1441f436c431d279`. Read with `git show w/r118-recovered:<path>`; nothing in that repository was checked out, edited or committed.

| File | Source path | SHA-256 |
|---|---|---|
| `portal-board-jelly.mjs` | `modules/portal/portal-board-jelly.mjs` | `d41a0586bebc07a26e881cec7be4cf80f56977f15e0b851e97dd61e961a12606` |
| `character-phone-sensor.mjs` | `character-phone-sensor.mjs` | `36cf8e97bd041b8dad329a8773257906787021c376a9d544d4def70b8622172c` |

## Licence

`portal-board-jelly.mjs` carries its own `AGPL-3.0-or-later` header. `character-phone-sensor.mjs` has no header of its own; the repository root `LICENSE` is the GNU Affero General Public License v3 (SHA-256 of that `LICENSE` at the commit above: `e0eedba615d5cd1b986afb6c5b3a4b1ae33713e7e9dc74d19daec5e3221f9d2e`).

`AGENTS.md` says GPL and AGPL programs run as separate processes and are never bundled. These two files are bundled into `HexGenieOS.html` because the conductor directed it (owner's own code, Stage 1A working default, `stage0/OPEN_INPUTS.md` section 5). That conflict is open for the owner: Q-H in `OPEN_INPUTS.md`.

Removal: delete this folder, `touch-skin.mjs` and `living-window.mjs`'s import; the v1 glyph materials keep working without them.

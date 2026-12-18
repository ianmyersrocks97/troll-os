# Vendored from the owner's coach-app (read-only copy)

These files are the owner's own code (plus two MIT helper cores bundled inside `coach-app` with their license headers intact), copied byte for byte with their headers intact. Do not edit them here; take a new copy and update this table instead. They are used only through `touch-skin.mjs` (touch physics across all 6 boards: Jelly, Pond, Paper, Quilt, Wood, Ice — slot M04, rulings R7, Q-H, Q-J) and `living-window.mjs` (tilt, slot M03).

Source repository: `D:/Repos/coach-app`, branch `w/r118-recovered`, commit `16618a6109a6aefb48bf3fae1441f436c431d279` (confirmed canonical by owner ruling `Q-J`, 2026-12-17). Read with `git show w/r118-recovered:<path>`; nothing in that repository was checked out, edited or committed.

| File | Source path | SHA-256 |
|---|---|---|
| `portal-board-jelly.mjs` | `modules/portal/portal-board-jelly.mjs` | `d41a0586bebc07a26e881cec7be4cf80f56977f15e0b851e97dd61e961a12606` |
| `character-phone-sensor.mjs` | `character-phone-sensor.mjs` | `36cf8e97bd041b8dad329a8773257906787021c376a9d544d4def70b8622172c` |
| `portal-board-pond.mjs` | `modules/portal/portal-board-pond.mjs` | `51b42a332889e98c2500220a7c72ce69cf81271471b8b2980100dbbd8861a3e8` |
| `portal-board-paper.mjs` | `modules/portal/portal-board-paper.mjs` | `289ed2f0f1abfd95de7bc3f41d7a9795a3a26802832fd726cd78ff7018a4e345` |
| `portal-board.mjs` | `modules/portal/portal-board.mjs` | `4904b4fe669ae9a8526cd475d8f244ee513cefef31750655ba31f63546855ac3` |
| `portal-board-wood.mjs` | `modules/portal/portal-board-wood.mjs` | `121e0a2cbfccf1f58cb29aae1dd0b6446fbbee68e8bb83f4ff88da1aaccfdca8` |
| `portal-board-ice.mjs` | `modules/portal/portal-board-ice.mjs` | `b41b25accceb26baa9762c91d261a89a0925d138c860b3082356fa2ceedd2cfa` |
| `portal-shapes.mjs` | `modules/portal/portal-shapes.mjs` | `9ab6cfbde4ebab3a66f2f66ee65c24626b27abc762e1f39a9d16d5fb99071356` |
| `portal-cut.mjs` | `modules/portal/portal-cut.mjs` | `b0330bd9fde1acad88ece6bdfdf871523eac7825d40fd6a0da53bf03cb295422` |
| `portal-board-layout.mjs` | `modules/portal/portal-board-layout.mjs` | `77e7c7535baf03c6c831a5d6dfb4ecde5184bdd4734c7b34cd8f0cabaa564c4a` |
| `cracked-glass-core.mjs` | `modules/portal/cracked-glass-core.mjs` | `6b5a4a9c4254ce92863650f7b81b8d2d5459d96cdfa74111a47f706e9474a68f` |

## Licence

Owner's `portal-board-*.mjs`, `portal-board-layout.mjs`, and `portal-shapes.mjs` carry `AGPL-3.0-or-later` / repository root `LICENSE` (GNU Affero General Public License v3, SHA-256 `e0eedba615d5cd1b986afb6c5b3a4b1ae33713e7e9dc74d19daec5e3221f9d2e`). Bundling the owner's own AGPL-headered `coach-app` physics modules into `HexGenieOS.html` was explicitly approved by the owner (`Q-H`, 2026-12-17) and `w/r118-recovered` was confirmed canonical (`Q-J`, 2026-12-17).

Embedded MIT third-party cores:
- `cracked-glass-core.mjs` (`cracked-glass-core.LICENSE.txt`, SHA-256 `809a72927617b8fe924d5a9326707168e0569a5821bbbe8375c6231d7b28d764`): MIT License, Copyright (c) 2026 kossik.
- Cloth simulation solver inside `portal-board.mjs`: MIT License, Copyright (c) 2022 Matthias Müller (Ten Minute Physics).

Removal: delete this folder (or restore only the v1 stub) and remove `touch-skin.mjs` / `living-window.mjs`'s imports; the v1 glyph materials keep working without them.

# HexGenieOS terminal

REN-13 adds a local character display for a terminal, an SSH session or a container with a TTY. Verified with Node 24.19.0. No package installation, browser, GPU, provider or server is required. The static `desk.txt` remains independent.

From the project root, run

```sh
node scaffold/interface/genesis/terminal.mjs
```

An interactive terminal opens Home. Type `?` then Enter for the guide. Redirecting input or output, or setting `TERM=dumb`, selects a single plain 80×24 frame. For interactive use, allocate a TTY at both ends of the session and use an ANSI-capable terminal. `NO_COLOR` disables interactive colors. The cursor and alternate screen still use ANSI control sequences. Use `--plain` for a completely escape-free snapshot.

## Controls

Type a command and press Enter. F2, arrows, Page Up, Page Down and Escape work directly.

| What you want | What to do |
| --- | --- |
| Open a panel | Press F2 or enter `menu`. Choose 1 Settings, 2 Messages, 3 Phone or 4 Clock. Use up, left, right or down respectively, or enter the first letters of a panel name. |
| Return or exit | Escape or `home` returns home. `quit`, `exit`, Ctrl+C or Ctrl+D closes the session. |
| Read longer content | Use `next` or `prev` when a page count appears. Page Down and Page Up do the same and wrap at the ends. |
| Adjust the look | Try `mood city`, `ramp letters` or `motion off`. The guide lists the choices. |
| Keep a scratch line | `note Bring the map` replaces the draft. `messages` shows it. `clear` removes it while Messages is open. |
| Try the keypad | `phone 123` fills the display. Enter more digits, * or # up to 24 characters. `back` removes one. `clear` empties it. There are no calls. |
| Read the host clock | Enter `clock`. Interactive time uses the host's local clock and refreshes each minute. |
| Explore a tier or world | `tier genie` changes the view. `map roman` lists places and roles from the desk's theme data. Tiers grant no permissions and start no workers. |
| Send letters into the field | Enter `word Bring the map`. A short flight restores the original readable text. `motion off` skips the flight. |

The session keeps input in memory and drops it on exit. It never reads a transcript, starts a command, opens a network connection, sends a message or saves user data. Your host may separately record terminal input, output or command-line arguments. Use public sample text for snapshots.

## Repeatable snapshots

```sh
node scaffold/interface/genesis/terminal.mjs --help
node scaffold/interface/genesis/terminal.mjs --snapshot menu --size 62x20
node scaffold/interface/genesis/terminal.mjs --plain --snapshot guide --size 24x10 --sheet 2
node scaffold/interface/genesis/terminal.mjs --plain --snapshot clock --time 10:42
node scaffold/interface/genesis/terminal.mjs --plain --snapshot map --world greek --tier pantheon
node scaffold/interface/genesis/terminal.mjs --plain --text "A small constellation" --seed 7 --phase 0.5
```

Any option selects a single frame or help. `--snapshot` accepts `home`, `menu`, `settings`, `messages`, `phone`, `clock`, `tiers`, `map`, `guide` or `word`. Explicit snapshots use ANSI colors unless `--plain` is supplied. `--text` selects Word by default and also works with `--snapshot messages`. `--digits` selects Phone. `--sheet` is a one-based page number from 1 to 999 that wraps. `--world`, `--tier`, `--mood` and `--ramp` use the same choices as the guide.

Snapshot defaults are an 80×24 grid, sample time `00:00`, seed 1 and phase 1. The seed is an unsigned 32-bit integer. A phase from 0 through 1 controls the word flight. Both endpoints restore the same text. Invalid settings cause an error with exit code 2 without echoing the argument.

## Integration and checks

Keep `terminal.mjs` beside `fields.mjs`, `words.mjs`, `world.mjs`, `controls.mjs` and `shapes.json`. Only the shared clock formatting function is called from the browser controls. Importing the terminal module starts no session.

- `snapshot(args)` returns the requested frame as a string without a trailing newline. Empty arguments return plain Home.
- `initial()` creates a session. `submit(state, line)` returns the next state or `null` to quit. `frame({state, cols, rows, seed, phase, time, sample, plain, input})` draws a state.
- `interactive(input, output, signals)` accepts a Node TTY pair and a process-like event emitter. It returns a cleanup function. Inputs default to the current process.
- `size(cols, rows)` clamps the width to 360 and the total area to 36,000 cells. Interactive mode reserves the final terminal column to avoid automatic line wrapping. A 24×10 grid fits the compact menu. Smaller grids can clip labels.
- `safeText(line)` limits a line to 480 UTF-16 code units and replaces unsafe controls with question marks. CJK and emoji clusters use two cells. Physical glyph width can vary with terminal fonts. Only fixed palette sequences appear in colored snapshots. Interactive output adds fixed cursor, screen and erase operations.

Idle views wait for input or resize. The clock wakes once per minute. The word flight targets eight frames per second for 2.4 seconds and skips stale frames under output backpressure.

```sh
node --test scaffold/interface/genesis/terminal.test.mjs
```

# W15 | Focused action labels

**EXTEND** the accepted Textual 6.2.1 desk on `fc915fa73b8c7ea34f618c445b9e5a6148be44ea`. This is a local headless development check. HIVE retains the only Store, executor, permission and control paths.

## Reproduction and fix

With the original desk and the new regression, run `python -IB scaffold/workspace/test_pantheon_desk.py focus` at the integration root. In a fresh 62×20 profile on Plain and Standard, focus starts on Prints. Tab moves to Glass, then Plan, then Research. The third Tab showed the following first action row after collapsing whitespace.

```text
1 Prints 2 Glass P Plan > R D Do
```

`builder-red.log` records exit 1 and the first mismatch per action. Outputs and Settings also lost their names at Tab 11 and 13. The focus IDs were correct.

The screen reserves two columns for outer padding. Five equal buttons with zero minimum width each received 12 cells. The 11- and 12-character focused labels needed another two spaces around the text. In a single-line button, the final word disappeared. Each button now reserves its ASCII label length plus four cells for `> ` and the side spaces. The widest row needs 59 of the 60 available cells. Flexible widths still split the remaining space. All labels, accelerators, help, focus handling and dispatch are unchanged.

The same regression now sees the following complete rows at those three stops.

```text
1 Prints 2 Glass P Plan > R Research D Do
M Make > O Outputs T Status S Settings Q Quit
M Make O Outputs T Status > S Settings Q Quit
```

The regression compares all three compositor rows after each Pilot pause with fixed, ordered text. Collapsing whitespace preserves a required gap between actions. It also checks the literal spaced marker and focused name, focus ID and help. Each size uses a fresh profile. Tab and Shift+Tab each visit all 15 positions and wrap to Prints in Plain and Greek at Standard and High contrast. The first circuit pair runs on the opening screen. Keys 1, P and D then queue Prints. The other pairs check that display changes and navigation preserve the ticket and the closed profile tree. Each run covers 128 frames per size, including the initial positions and wraparounds.

## Builder evidence

From the assigned integration root on Windows Python 3.11, run `python -IB scaffold/workspace/test_pantheon_desk.py` followed by each group below. Logs are local under `ledger/overseer/packets/W15-FOCUS/a1/`. The last three commands ran concurrently. The original 55-second exercise and 70-second parent deadline apply separately to each child.

| Group | Log | Exit | Launcher seconds | Longest exercise, seconds |
| --- | --- | ---: | ---: | ---: |
| focus | builder-focus.log | 0 | 35.688 | 16.313 |
| test | builder-test.log | 0 | 97.390 | 20.172 |
| contract | builder-contract.log | 0 | 38.562 | 16.812 |
| security | builder-security.log | 0 | 61.281 | 14.891 |

Both `focus` and `test` passed the 256-frame walk. All four commands confirmed cleanup and 1,065 unchanged pins across their respective runs.

- Prints `wo-53642931a8b56d6c` held after its audit at 80×24. A second child reopened the checked profile at 62×20, refused Pack while held and resumed with the same audit manifest, permission and verdict. The 939-byte ZIP had SHA-256 `8215c33e13dd4a36801efe5b34b8da38be0cfe717e8a5b5e009de2da05488118`.
- Glass `wo-2ac011a020222799` used Tab and Enter. Its 966-byte ZIP had SHA-256 `4237d18e2b559c7ab3eb0cd4741e60bb286db79d60d80a042cf2793a476e6e8a`.
- Both HIVE jobs reached VERIFIED with one attempt at each stage, two permission receipts, a verdict, one recorded result and zero model calls or tokens. The unchanged reader checks the current tool descriptors, policy receipts and observations. W11 independently reads the outputs, checks the audit and compares all five ZIP members and metadata with the pinned fixture. Repeated Do and Pack preserved the job and archive. `builder-evidence.log` summarizes results.
- Direct fallback replay added zero steps and zero result receipts. Another Glass run ended BLOCKED by operator cancellation after one attempt. Hold and Store STOP allowed zero steps. The original refusal probes covered stale and conflicting claims, release of the wrong hold, policy elevation, forbidden database paths, synthetic socket, process and file events, altered inputs, bogus audit and ZIP contents, missing verification and corrupt output.

## W16 source pins

All three files used uniform CRLF. The launcher uses SHA-256 of LF-normalized W15 source. Reversing only the two new literals in memory recovered the original raw W16 digest byte for byte. See `builder-pins.log`.

| File and digest | Before | After |
| --- | --- | --- |
| pantheon_desk.py LF | `34c33821b42f6d60d3de9805f7c8a29a34d9b99efbd066fbfad64210dbab9b10` | `8d4a0a9c1b5219cdac42dac66cdc1c64bf70927261337c42fd5a6e0184c5467e` |
| test_pantheon_desk.py LF | `ebdbe40c241d9297e973177a3db4ca6f141ea7318a8169b5686bda4692104f83` | `4f5dca8c2327f529fe925bff5fbc070f536e3dcb10dc7f657e73418c718cbad5` |
| test_contained_preview.py raw | `6df8438d484b35a319e7afdc4dd19960e01d1435d53171ec80e8726c6512ae1b` | `0800310f3705c77bbff2db81ccb9f9301bdd70847dbf1e5608fad6b96b3f55f2` |

## Limits

Only headless Pilot and synthetic local profiles were exercised. Real terminals, human usability, assistive technology, other dimensions, W16 execution, activation and release remain untested here. Python audit hooks, fixture resource accounting and profile checks rely on a trusted host. They give no OS isolation or protection against arbitrary native code, hostile concurrent writes or forced parent termination. Builder subscription tokens and peak RAM and VRAM are unavailable.

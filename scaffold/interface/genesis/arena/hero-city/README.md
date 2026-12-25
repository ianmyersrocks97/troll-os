# Hero City

One more place inside the Arcane Arena: a garage, an endless town, and trouble that grows from a street gang to a giant.
`index.mjs` exports `createHeroCity({stage, titans, bytesOf, seed})`. It borrows the arena's renderer, sky, sun, fog, post and monsters, and gives them back in `leave()`.

| File | What |
|---|---|
| `maze.mjs` `drive.mjs` | the braided maze on a ring, lanes, the car, the autopilot |
| `ladder.mjs` `abilities.mjs` | who may be alive, the frame budget, cooldowns |
| `sigil.mjs` `pose-combat.mjs` | drawn signs, punches and leaning from 33 pose points |
| `kit.mjs` `blocks.mjs` `street.mjs` `mirror.mjs` `car-model.mjs` | how it looks |
| `town.mjs` `crowd.mjs` `figures.mjs` `foes.mjs` `fx.mjs` `view.mjs` | the town, its people, the fighters, effects, the camera |
| `dev.mjs` | a page of its own with keys, for work; not part of the arena |

## Input

- `input.move`: x right, y forward, -1..1. On foot it is taken from where the camera looks.
- `input.look`: a stick, -1..1, right and down are +. For a mouse or finger drag call `look(dx, dy)` in radians instead (the same numbers as the arena's `eye.turn`).
- `input.up` jumps, or takes off once flight is unlocked. `input.down` lands.
- `act('eject')` on foot, `act('drive_out')` and `act('autopilot')` bring the car to the hero. Punches use `punch_left` / `punch_right`; every fifth in a row throws.
- `act('customize:<part>:<value>')`: the values are in `hud().garage.parts`. Anything else is refused.
- `pose(landmarks, ms)` wants MediaPipe pose points of an unmirrored camera picture. This folder has no model and opens no camera.
  Ian's copy of the model: `C:/myr5-work/r119/vendor/mediapipe/0.10.14/pose_landmarker_lite.task`, SHA-256 `59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a`, Apache-2.0.

Signs: circle = rift, line up = blink, line across or `>` = push, Z = dash, `^` = flight. Direction does not matter to $P.

## Left out on purpose

- **Rapier.** It is not on this PC and nothing may be downloaded. The car is one arcade body on a flat plane, broken houses use `../pieces.mjs`. When `@dimforge/rapier3d-compat` (Apache-2.0) is pinned, replace `createCar` (raycast vehicle) and `createPieces`; both have small interfaces and nothing else needs to change.
- Broken pieces hit standing walls and the ground, not each other.
- The plan's loop of buffs and curses on passers-by. A cleared street heals the hero instead.
- Phones (`lean`): no street mirror, no picture inside a rift, no shadows, fewer people.

## Where things come from

- Cars, night colours and house styles: MOM Inc.'s own city (`city-pin-b42edd3/src/vehicles/build.ts`, `src/world/city/towers.ts`, `street.ts`, `src/tokens/index.ts`), rewritten as plain modules.
- Punch and lean rules: Ian's Coach / MYR5 (`arcade/cover/cover-input.mjs`, `arcade/runner/pose-input.mjs`).
- Monsters, text look, block physics: the arena itself.
- No code was copied from the repositories the plan names (three-pinata, Mesh-Swap, the raycast vehicle demos): they are not on this PC, so their licences could not be read here.

### $P Point-Cloud Recognizer

`sigil.mjs` is a new implementation of the published pseudocode. The algorithm comes under the New BSD License:

> Copyright (C) 2012, Radu-Daniel Vatavu, Lisa Anthony, and Jacob O. Wobbrock. All rights reserved. Last updated July 14, 2018.
>
> Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:
>
> - Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.
> - Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.
> - Neither the names of the University Stefan cel Mare of Suceava, University of Washington, nor UMBC, nor the names of its contributors may be used to endorse or promote products derived from this software without specific prior written permission.
>
> THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL Radu-Daniel Vatavu OR Lisa Anthony OR Jacob O. Wobbrock BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

// Per-god 3D Home Room registry: a builder for each of the 24. ../room-contract.mjs looks here first, checks what it gets
// against Room Contract v1, and falls back to ../temple.mjs.
//   createGodRoom(THREE, {god, lean, light}) -> {version, root, pedestal, anchors, zones, lights, dispose}
// To change a god's place, change his style (styles-first.mjs, styles-second.mjs); rooms.mjs puts it up.
// Realms of the World Tree (client/src/world/realms) build from the same styles, to a contract of their own.
import {STYLES} from './styles.mjs'
import {createGodRoom} from './rooms.mjs'

export const GOD_ROOMS = Object.freeze(Object.fromEntries(Object.keys(STYLES).map(god => [god, (THREE, options) => createGodRoom(THREE, {...options, god})])))

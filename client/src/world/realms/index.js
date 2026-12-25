// What stands round a god's realm. The piers, arches, emblem and things are those of his Home Room (one vocabulary a god,
// scaffold/.../god-rooms/styles-*.mjs), put up larger round the back of the platform; beyond it lies a country of his own.
// The contract with ../realm.js: nothing nearer to the middle than CLEAR (the god and the ring of slabs), nothing taller
// than a step before the camera's gate at the front, and dispose() takes everything away again.
import {makeWorkshop, dice, ring, line} from '../../../../scaffold/interface/genesis/spatial/god-rooms/workshop.mjs'
import {STYLES} from '../../../../scaffold/interface/genesis/spatial/god-rooms/styles.mjs'

const {sin, cos, PI} = Math, TAU = PI * 2
export const CLEAR = 6.2, GATE = 1.05      // GATE: radians to either side of the front that stay open
const RIM = 8.45, SIZE = 1.5

/** Builds at an angle from the front and a distance, facing the middle. */
const polar = (w, a, r, y, s, build, more) => w.at({x: sin(a) * r, y, z: cos(a) * r, turn: a + PI, s, ...more}, build)
/** n places in the country behind the platform: build(angle, distance, number, dice). */
function beyond(w, n, near, far, build, seed = 7) {
  const roll = dice(seed); n = w.full(n, Math.ceil(n * .65))
  for (let i = 0; i < n; i++) build(1.35 + (i + .2 + roll() * .6) / n * (TAU - 2.7), near + roll() * (far - near), i, roll)
}
/** A piece of land hanging in the sky, its top at height 0. */
const isle = (w, r, seed) => { const {stone} = w.p; w.at({s: [1, .3, 1]}, () => w.rock('marble', stone[1], [0, -r * .75, 0], [r, r * .8, r], seed)); w.rock('marble', stone[0], [0, -r * .75, 0], [r * .7, r * .75, r * .66], seed + 1); w.rock('marble', stone[0], [r * .1, -r * 1.35, 0], [r * .36, r * .6, r * .34], seed + 2) }
const cloud = (w, tints, r, seed) => w.puffs('leaf', tints, [0, 0, 0], [r, r * .3, r * .55], 9, seed)
const WHITE = [0xf4f5ff, 0xd5d9f4, 0xb2b7de]

// side: how many bays on either side of the emblem. country: what lies beyond.
export const COUNTRIES = {
  poseidon: {side: 3, country(w, style) {      // a drowned city: broken columns in a coral forest, bubbles rising
    beyond(w, 9, 13, 24, (a, r, i, roll) => polar(w, a, r, -3 - roll() * 2, 1.6 + roll(), () => { isle(w, 1.5, i); i % 3 ? style.prop(w, 0) : style.pier(w, i) }))
    beyond(w, 26, 11, 20, (a, r, i, roll) => polar(w, a, r, 1 + roll() * 11, 1, () => w.ball('light', i % 3 ? 0x4fb9b4 : w.p.spark, [0, 0, 0], .08 + roll() * .16, .6)), 5)
  }},
  daedalus: {side: 3, country(w) {      // the labyrinth seen from above, and the engines that turn it
    beyond(w, 8, 14, 21, (a, r, i, roll) => polar(w, a, r, 3 + roll() * 6, 1, () => w.gear('brass', i % 2 ? w.p.trim : w.p.stone[2], [0, 0, 0], 1.6 + roll() * 2.2, 14 + i * 2, .4, 6)))
    for (const [k, r] of [11, 13, 15, 17].entries()) for (let i = 0; i < 16; i++) if ((i * 5 + k * 3) % 7) { const a = 1.4 + (i + k % 2 * .5) / 16 * (TAU - 2.8); polar(w, a, r, -2.2, 1, () => w.block('marble', w.p.stone[(i + k) % 3], [0, 0, 0], [r * .24, 1.7, .4])) }
  }},
  hermes: {side: 2, country(w, style) {      // a road of stones across the sky, with a milestone at every turn
    for (let i = 0; i < w.full(44, 28); i++) { const t = i / w.full(44, 28), a = 1.5 + t * (TAU - 3), r = 14 + sin(t * 14) * 2.6; polar(w, a, r, -1.5 + sin(t * 9) * 1.6, 1, () => { w.block('marble', w.p.stone[i % 3], [0, 0, 0], [1.6, .3, 1.5], i * .7); w.gem('light', w.p.glow, [0, .5, 0], [.06, .14, .06]) }) }
    beyond(w, 6, 17, 22, (a, r, i, roll) => polar(w, a, r, roll() * 3, 2, () => { isle(w, 1.1, i); style.prop(w, i) }))
  }},
  athena: {side: 3, country(w, style) {      // temples on their hills
    beyond(w, 5, 17, 25, (a, r, i, roll) => polar(w, a, r, -1 + roll() * 4, 1.15, () => {
      isle(w, 4.2, i); for (const x of [-2.2, -.75, .75, 2.2]) w.at({x, z: 1}, () => style.pier(w, i)); w.block('marble', w.p.stone[2], [0, 4.1, 0], [5.4, .5, 2.8]); w.relief('marble', w.p.stone[1], [[-2.8, 4.35], [2.8, 4.35], [0, 5.7]], 2.4, [0, 0, -1.2]); w.block('marble', w.p.stone[0], [0, 1.9, -.7], [4, 3.8, 1])
    }))
  }},
  hephaestus: {side: 2, country(w) {      // chimneys over a lake of fire
    beyond(w, 11, 13, 23, (a, r, i, roll) => polar(w, a, r, -5, 1, () => { const h = 8 + roll() * 7; w.prism('marble', w.p.stone[i % 2], [0, 0, 0], 1.5, .8, h, 6, i); for (const q of [.5, .75, .97]) w.prism('brass', w.p.trim, [0, h * q, 0], 1.62 - q * .7, 1.6 - q * .7, .3, 6, i); w.flame([0, h, 0], 1.3) }))
    w.arc('light', w.p.accent, [0, -3.4, 0], 14, 1.6, PI * .02, PI * .98, [-PI / 2, 0, 0]); w.arc('light', w.p.glow, [0, -3.1, 0], 14, .9, PI * .02, PI * .98, [-PI / 2, 0, 0])
  }},
  apollo: {side: 3, country(w) {      // the ranks of the amphitheatre, and rays over them
    for (let k = 0; k < 6; k++) { const r = 11.5 + k * 1.3, n = w.full(24, 15); for (let i = 0; i < n; i++) { const a = 1.3 + (i + .5) / n * (TAU - 2.6); polar(w, a, r, -1.2 + k * .75, 1, () => w.block('marble', w.p.stone[(i + k) % 2 + 1], [0, 0, 0], [r * (TAU - 2.6) / n * .97, .75, 1.3])) } }
    for (let i = 0; i < 9; i++) polar(w, PI + (i - 4) * .24, 21, 6, 1, () => w.at({roll: (i - 4) * -.22}, () => w.relief('light', i % 2 ? w.p.glow : w.p.accent, [[-.14, 0], [.14, 0], [.5, 11], [-.5, 11]], .1)))
  }},
  hera: {side: 2, country(w, style) {      // peacock fans rise over the garden like hills
    beyond(w, 7, 14, 21, (a, r, i, roll) => polar(w, a, r, 1 + roll() * 2.5, 1.7 + roll() * .8, () => style.crown(w)))
    beyond(w, 7, 11.5, 13, (a, r, i) => polar(w, a, r, -1.4, 1.7, () => style.prop(w, 1)), 9)
  }},
  loki: {side: 3, country(w) {      // splinters of a broken sky, some of them mirrors
    beyond(w, 46, 12, 25, (a, r, i, roll) => polar(w, a, r, -4 + roll() * 15, 1, () => { const l = 1.4 + roll() * 3.4; w.crystal(i % 4 ? 'brass' : 'light', i % 4 ? w.p.stone[i % 3] : i % 8 ? w.p.glow : w.p.accent, [0, 0, 0], [(roll() - .5) * l, l * (roll() < .4 ? -1 : 1), (roll() - .5) * l], .22 + roll() * .4) }))
    beyond(w, 8, 13, 17, (a, r, i, roll) => polar(w, a, r, 3 + roll() * 6, 1, () => w.at({roll: roll() - .5}, () => { w.block('brass', w.p.trim, [0, 0, -.05], [2.2, 3.2, .16]); w.block('light', i % 2 ? 0x4b3f86 : 0x3b5f6e, [0, 0, .05], [1.9, 2.9, .06]); w.panel('light', 0x8f7fd0, [[-.9, .3, .1], [-.2, 1.4, .1], [.3, 1.4, .1], [-.9, -.5, .1]], [0, 2, 1, 0, 3, 2]) })), 11)
  }},
  genie: {side: 3, country(w, style) {      // spires of violet crystal, and lamps adrift
    beyond(w, 24, 12, 24, (a, r, i, roll) => polar(w, a, r, -5, 1, () => { const h = 5 + roll() * 10; w.crystal(i % 3 ? 'brass' : 'light', i % 3 ? w.p.stone[i % 2 + 1] : 0x5c2fc0, [0, 0, 0], [(roll() - .5) * 2, h, 0], .7 + roll() * .8); w.crystal('light', w.p.glow, [.9, 0, .4], [.6, h * .5, .2], .3) }))
    beyond(w, 7, 12, 16, (a, r, i, roll) => polar(w, a, r, 4 + roll() * 6, 1.5, () => { w.gem('light', w.p.accent, [0, 0, 0], [.14, .24, .14]); w.prism('brass', w.p.trim, [0, .2, 0], .22, .03, .24, 6); w.prism('brass', w.p.trim, [0, -.34, 0], .05, .2, .14, 6) }), 3)
  }},
  zeus: {side: 2, country(w) {      // Olympus stands in a sea of thunderheads
    beyond(w, 16, 13, 24, (a, r, i, roll) => polar(w, a, r, -3.5 + roll() * 6, 1, () => cloud(w, i % 3 ? WHITE : [0x7378ae, 0x9da1d2, 0x565a90], 3 + roll() * 2.4, i)))
    beyond(w, 6, 14, 19, (a, r, i, roll) => polar(w, a, r, 6 + roll() * 3, 1, () => { const p = [[0, 4, 0]]; for (let k = 1; k < 8; k++) p.push([p[k - 1][0] + (k % 2 ? .9 : -.6) * (.6 + roll()), 4 - k * 1.3, 0]); line(w, 'light', i % 2 ? w.p.accent : w.p.glow, p, .07) }), 4)
  }},
  brigid: {side: 3, country(w) {      // towers of books, and lights carried over green hills
    beyond(w, 12, 12.5, 20, (a, r, i, roll) => polar(w, a, r, -4, 1, () => { let y = 0; for (let k = 0; k < w.full(12, 8); k++) { const h = .5 + roll() * .4; w.block('bark', w.p.books[(i + k) % 5], [(roll() - .5) * .5, y + h / 2, 0], [2.6 + roll(), h, 1.8], (roll() - .5) * .5); w.block('marble', 0xf0dcae, [(roll() - .5) * .2, y + h / 2, .15], [2.4, h * .7, 1.75]); y += h } w.flame([0, y, 0], .9) }))
    beyond(w, 9, 19, 27, (a, r, i, roll) => polar(w, a, r, -7, 1, () => w.ball('leaf', [0x39592f, 0x4a6e3a, 0x2f4a34][i % 3], [0, 0, 0], [6, 4 + roll() * 3, 4], .8)), 8)
  }},
  ganesh: {side: 2, country(w, style) {      // lotuses open on dark water, hills of gold between them
    beyond(w, 7, 13, 20, (a, r, i, roll) => polar(w, a, r, -1 + roll() * 6, 1.1 + roll() * .8, () => style.crown(w)))
    beyond(w, 9, 12.5, 18, (a, r, i, roll) => polar(w, a, r, -4.5, 1, () => { w.column('brass', w.p.trim, [0, 0, 0], [[2.6, 0], [1.7, 1.3], [.7, 2.5], [0, 2.9]], w.full(14, 9)); for (let k = 0; k < 7; k++) w.ball('brass', 0xffe08a, [cos(k * 2.4) * (2 - k * .22), .8 + k * .3, sin(k * 2.4) * (2 - k * .22)], .22, .6); w.gem('light', roll() < .5 ? w.p.accent : w.p.glow, [0, 3.1, 0], [.3, .45, .3]) }), 5)
  }},
  thoth: {side: 3, country(w, style) {      // obelisks by the river, and the moon in all her shapes
    beyond(w, 11, 12.5, 22, (a, r, i, roll) => polar(w, a, r, -3.5, 2.4 + roll() * 1.4, () => style.prop(w, 0)))
    for (let k = -3; k <= 3; k++) polar(w, PI + k * .3, 20, 11.5 - Math.abs(k) * .9, 1.5, () => { if (k) w.arc('light', w.p.glow, [0, 0, 0], .75, .14, k < 0 ? -PI / 2 : PI / 2, k < 0 ? PI / 2 : PI * 1.5) })
  }},
  odin: {side: 3, country(w) {      // a circle of great runestones under the pines, ravens on the wind
    beyond(w, 9, 12.5, 16, (a, r, i, roll) => polar(w, a, r, -2, 2.4 + roll() * .9, () => STYLES.odin.prop(w, 0)))
    beyond(w, 20, 17, 26, (a, r, i, roll) => polar(w, a, r, -5, 1, () => { const h = 8 + roll() * 6; w.rod('bark', w.p.wood[0], [0, 0, 0], [0, h * .4, 0], .3); for (let k = 0; k < 4; k++) w.prism('leaf', k % 2 ? 0x2b4a4c : 0x24403f, [0, h * (.22 + k * .19), 0], 2.3 - k * .5, .1, h * .28, 7, k) }), 12)
  }},
  golem: {side: 2, country(w) {      // the quarry: terraces cut down into the clay, a crane over them
    for (let k = 0; k < 5; k++) { const r = 12 + k * 1.9, n = w.full(15, 11); for (let i = 0; i < n; i++) if ((i * 3 + k * 5) % 7) polar(w, 1.35 + (i + .5) / n * (TAU - 2.7), r, -3 + k * 1.25, 1, () => w.block('marble', w.p.stone[(i + k) % 3], [0, 0, 0], [r * .24, 1.25 + (i * k) % 3 * .5, 1.9])) }
    for (const s of [-1, 1]) polar(w, PI + s * .85, 15, -2, 1, () => { w.rod('brass', w.p.trim, [0, 0, 0], [0, 12, 0], .2); w.rod('brass', w.p.trim, [-3, 11, 0], [6, 11, 0], .16); w.rod('brass', 0x9b7440, [0, 12, 0], [6, 11, 0], .06); w.rod('brass', 0x9b7440, [5, 11, 0], [5, 7.4, 0], .05); w.block('marble', w.p.stone[2], [5, 6.7, 0], [1.6, 1.4, 1.4], .3) })
  }},
  pele: {side: 3, country(w) {      // craters burning in the dark, the sea of columns before them
    beyond(w, 5, 19, 25, (a, r, i, roll) => polar(w, a, r, -6, 1, () => { const h = 8 + roll() * 5; w.prism('marble', w.p.stone[0], [0, 0, 0], 6, 1.7, h, 9, i); w.prism('light', w.p.glow, [0, h - .02, 0], 1.45, 1.3, .1, 9, i); w.flame([0, h, 0], 1.7); for (const s of [-.35, .3]) { const at = q => [sin(s + q * .3) * (6 - 4.3 * q) * .97, h * q, cos(s + q * .3) * (6 - 4.3 * q) * .97 + .1]; line(w, 'light', s > 0 ? w.p.glow : w.p.accent, [at(1), at(.72), at(.45), at(.15)], .14) } }))
    beyond(w, 34, 11.5, 15.5, (a, r, i, roll) => polar(w, a, r, -4, 1, () => w.prism('marble', w.p.stone[i % 3], [0, 0, 0], .95, .9, 1.5 + roll() * 4.6, 6, roll())), 5)
  }},
  merlin: {side: 4, country(w) {      // the tower tops of a sleeping school, and the wheels of heaven
    beyond(w, 10, 14, 24, (a, r, i, roll) => polar(w, a, r, -7, 1, () => { const h = 9 + roll() * 6; w.prism('marble', w.p.stone[i % 2], [0, 0, 0], 1.5, 1.25, h, 8); w.prism('marble', w.p.stone[2], [0, h, 0], 1.45, 1.6, .5, 8); w.prism('brass', 0x5b3a86, [0, h + .5, 0], 1.6, .04, 3.6, 8); for (let k = 0; k < 3; k++) w.block('light', w.p.spark, [0, h * .55 + k * 1.3, 1.3], [.26, .6, .12]); w.gem('light', w.p.glow, [0, h + 4.3, 0], [.16, .34, .16]) }))
    for (const [r, x, y] of [[7, .35, .2], [6, -.4, .5], [5, .1, -.6]]) w.arc('brass', w.p.trim, [0, 8, -20], r, .11, 0, TAU, [x, y, 0])
    beyond(w, 30, 14, 26, (a, r, i, roll) => polar(w, a, r, 5 + roll() * 10, 1, () => w.gem('light', i % 3 ? w.p.spark : w.p.accent, [0, 0, 0], [.07, .2, .07])), 6)
  }},
  iris: {side: 3, country(w) {      // bridges of colour from cloud to cloud
    beyond(w, 14, 12.5, 23, (a, r, i, roll) => polar(w, a, r, -3 + roll() * 5, 1, () => cloud(w, WHITE, 2.4 + roll() * 1.8, i)))
    for (const [a, r, q] of [[PI, 22, 11], [PI - .95, 17, 5.5], [PI + .95, 17, 5.5]]) polar(w, a, r, -2, 1, () => w.p.hues.forEach((c, k) => w.arc('light', c, [0, 0, 0], q - k * q * .055, q * .026, 0, PI)))
  }},
  sun_wukong: {side: 2, country(w, style) {      // the peaks of Flower Fruit Mountain, falls and blossom on them
    beyond(w, 11, 14, 25, (a, r, i, roll) => polar(w, a, r, -7, 1, () => { const h = 9 + roll() * 8; for (let k = 0; k < 4; k++) w.rock('marble', w.p.stone[(i + k) % 3], [(roll() - .5) * .9, h * (.15 + k * .24), 0], [2.5 - k * .5, h * .2, 2.2 - k * .45], i * 5 + k); w.puffs('leaf', [w.p.accent, 0x6da35a, 0x4d8350], [0, h * 1.03, 0], [1.4, .7, 1.2], 7, i); if (i % 2) line(w, 'light', 0x9fe0ee, [[.3, h * .9, 1.3], [.4, h * .6, 1.9], [.35, h * .2, 2.4]], .17) }))
    beyond(w, 6, 12, 15, (a, r, i, roll) => polar(w, a, r, 1 + roll() * 7, 1.5, () => cloud(w, WHITE, 1.2, i)), 4)
  }},
  anubis: {side: 3, country(w, style) {      // pyramids on the plain, the great jackals before them
    beyond(w, 6, 19, 27, (a, r, i, roll) => polar(w, a, r, -4, 1, () => { const q = 5 + roll() * 3; w.prism('marble', w.p.stone[i % 2 + 1], [0, 0, 0], q * 1.41, .5, q * 1.25, 4, .5 * roll()); w.prism('brass', w.p.trim, [0, q * 1.25, 0], .55, 0, .8, 4) }))
    for (const s of [-1, 1]) for (const d of [.62, 1.35]) polar(w, PI + s * d, 13, -1.6, 3.6, () => style.prop(w, 0))
  }},
  cerberus: {side: 2, country(w) {      // the wall of the underworld, watch fires, chains into the dark
    for (let i = 0; i < w.full(15, 11); i++) { const n = w.full(15, 11), a = 1.35 + (i + .5) / n * (TAU - 2.7), h = 6 + i % 3 * 1.6; polar(w, a, 17, -4, 1, () => { w.block('marble', w.p.stone[i % 2], [0, h / 2, 0], [17 * (TAU - 2.7) / n + .1, h, 1.6]); for (const x of [-1.5, 0, 1.5]) w.block('marble', w.p.stone[1], [x, h + .4, 0], [.9, .9, 1.6]); w.block('brass', w.p.trim, [0, h * .7, .82], [4.6, .3, .1]); if (i % 3 === 0) w.flame([0, h + .8, 0], 1.6, [w.p.glow, w.p.spark, w.p.accent]) }) }
    for (const s of [-1, 1]) for (const d of [.5, 1.1]) w.chain(w.p.trim, [sin(PI + s * d) * 10, 9, cos(PI + s * d) * 10], [sin(PI + s * (d + .1)) * 17, 5, cos(PI + s * (d + .1)) * 17], 1.6, .34)
  }},
  prometheus: {side: 3, country(w) {      // bare peaks, a mind of stars strung between their tops
    const tops = []
    beyond(w, 13, 14, 24, (a, r, i, roll) => { const h = 10 + roll() * 8; polar(w, a, r, -8, 1, () => { w.rock('marble', w.p.stone[i % 2], [0, h * .3, 0], [3.4, h * .5, 3], i); w.rock('marble', w.p.stone[2], [.3, h * .7, 0], [1.6, h * .34, 1.5], i + 30) }); tops.push([sin(a) * r, h * .9 - 5, cos(a) * r]) })
    tops.forEach((p, k) => { w.gem('light', k % 3 ? w.p.glow : w.p.spark, p, [.32, .46, .32]); for (const d of [1, 2]) if (tops[k + d]) w.rod('light', d > 1 ? 0x6a4fae : w.p.glow, p, tops[k + d], .035) })
  }},
  gaia: {side: 3, country(w) {      // the old wood: trunks like towers, roots that come round, glowing sap
    beyond(w, 12, 13, 22, (a, r, i, roll) => polar(w, a, r, -5, 1, () => { const h = 13 + roll() * 5, q = .8 + roll() * .7, lean = roll() - .5; w.sweep('bark', w.p.root[i % 2], [[0, 0, 0], [lean * .6, h * .4, 0], [lean * 2, h, 0]], q * 1.5, q * .6, 9, 8); for (let k = 0; k < 4; k++) w.sweep('bark', w.p.root[1], [[lean, h * .3, 0], [cos(k * 1.6) * 1.8, h * .1, sin(k * 1.6) * 1.8], [cos(k * 1.6) * 3.6, -.2, sin(k * 1.6) * 3.6]], q * .5, .14, 6, 5); w.puffs('leaf', w.p.moss, [lean * 2, h, 0], [3.4, 1.7, 2.8], 8, i); line(w, 'light', w.p.glow, [[lean * .2, 1.4, q * 1.42], [lean * .5, h * .4, q * 1.2], [lean, h * .6, q * 1.05]], .05) }))
  }},
  atlas: {side: 3, country(w) {      // the ribs of the sky itself, on columns out of the bedrock
    for (const [k, turn] of [-.9, -.45, 0, .45, .9].entries()) w.at({z: -4, turn: turn * .9}, () => { w.arc('brass', k % 2 ? w.p.stone[1] : w.p.stone[2], [0, -2, -14 + Math.abs(turn) * 2], 13, .24, 0, PI); w.arc('light', k % 2 ? w.p.glow : w.p.accent, [0, -2, -13.7 + Math.abs(turn) * 2], 13, .05, 0, PI) })
    beyond(w, 8, 14, 21, (a, r, i, roll) => polar(w, a, r, -5, 2.4 + roll(), () => STYLES.atlas.pier(w, i)))
    ring(5, (a, i) => polar(w, PI + (i - 2) * .32, 19, 9 + i % 2 * 2, 1, () => { w.ball('marble', [0x5a5aa0, 0x9a7a9c, 0x4f8296][i % 3], [0, 0, 0], .9 + i % 3 * .4); w.arc('brass', w.p.trim, [0, 0, 0], 1.9 + i % 3 * .3, .06, 0, TAU, [1.2, .3, 0]) }))
  }},
}

/** The scenery of one realm: {root, god, dispose}. */
export function createScenery(THREE, god, {lean = false} = {}) {
  const style = STYLES[god], {side, country} = COUNTRIES[god], root = new THREE.Group(), w = makeWorkshop(THREE, {lean, palette: style.palette, name: `Realm of ${god}`})
  root.name = `Realm of ${god}: ${style.place}`
  w.solid = i => i % 2 === 1
  const inner = .44, step = (PI - GATE - .14 - inner) / side
  for (const s of [-1, 1]) for (let i = 0; i <= side; i++) {
    const a = PI + s * (inner + i * step), mid = a - s * step / 2
    polar(w, a, RIM, 0, SIZE, () => style.pier(w, i * 2 + (s > 0)))
    if (!i) continue
    polar(w, mid, RIM * cos(step / 2), 0, SIZE, () => style.span(w, RIM * sin(step / 2) / SIZE, i * 2 + (s > 0)))
    polar(w, mid, 7.35, 0, 1.12, () => style.prop(w, i + (s > 0)))
  }
  w.at({y: 5.3, z: -9.1, s: 1.5}, () => style.crown(w))
  country(w, style)
  const raze = w.finish(root)
  for (const mesh of root.children) if (!mesh.name.endsWith('light')) mesh.castShadow = mesh.receiveShadow = !lean
  return {root, god, dispose() { raze(); root.removeFromParent() }}
}

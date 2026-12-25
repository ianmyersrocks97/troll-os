// How each god builds: the other twelve. The words are explained in styles-first.mjs.
import {arch, dice, ring, disc, line, boxes} from './workshop.mjs'

const TAU = Math.PI * 2, {sin, cos, PI} = Math, flat = [PI / 2, 0, 0]
/** The hollow moulding under an Egyptian roof, h * 2 long. */
const cavetto = (w, tint, y, h) => w.at({y, turn: PI / 2}, () => w.relief('marble', tint, [[-.32, 0], [.32, 0], [.35, .2], [.52, .43], [.52, .52], [-.52, .52], [-.52, .43], [-.35, .2]], h * 2, [0, 0, -h]))
/** One of Odin's ravens, sitting, its beak to the side given. */
function raven(w, side, s) {
  const black = 0x2b2946
  w.at({s}, () => {
    w.ball('brass', black, [0, .12, 0], [.2, .15, .13], .8); w.ball('brass', black, [side * .17, .27, 0], .1, .7); w.relief('brass', 0x3d3a66, [[side * .02, .2], [-side * .5, -.06], [-side * .42, .1], [-side * .1, .26]], .1, [0, 0, -.02])
    w.at({x: side * .25, y: .26, roll: side * -PI / 2}, () => w.prism('brass', w.p.trim, [0, 0, 0], .045, 0, .16, 4)); w.gem('light', w.p.glow, [side * .2, .3, .09], [.022, .022, .015])
  })
}

export const SECOND = {
  thoth: {
    place: 'Hall of records', plan: 'row', sides: 4, floor: 'slabs',
    palette: {stone: [0x5a4d72, 0x8c7a93, 0xcbb491], trim: 0xe2b95e, glow: 0xa9b8ff, spark: 0xf2f0ff, accent: 0x54c7c2, floor: [0x3d3458, 0x4a3f66, 0x342c4c, 0x574a70], sky: 0xc4c0ff},
    pier(w, i) {      // a bundle of papyrus, opening at the top
      const {stone, trim, accent, glow} = w.p
      w.column('marble', stone[0], [0, 0, 0], [[0, 0], [.46, 0], [.44, .16], [0, .16]], 16); ring(8, a => w.column('marble', stone[2], [cos(a) * .19, 0, sin(a) * .19], [[.07, .16], [.12, .6], [.11, 1.8], [.085, 2.9]], 6)); w.column('marble', stone[2], [0, 0, 0], [[.2, .16], [.2, 2.9]], 8)
      for (let k = 0; k < 4; k++) w.arc('brass', k % 2 ? accent : trim, [0, 2.72 + k * .075, 0], .285 - k * .008, .035, 0, TAU, flat)
      w.column('marble', stone[1], [0, 0, 0], [[.24, 2.98], [.27, 3.2], [.4, 3.5], [.5, 3.62], [.47, 3.66], [0, 3.62]], 18); ring(12, (a, k) => w.rod('brass', k % 2 ? accent : trim, [cos(a) * .25, 3.02, sin(a) * .25], [cos(a) * .47, 3.56, sin(a) * .47], .018)); w.block('marble', stone[2], [0, 3.76, 0], [.54, .2, .54])
      for (let k = 0; k < 5; k++) w.block('light', glow, [((k * 3 + i) % 3 - 1) * .06, 1.1 + k * .22, .31], [.05 + k % 2 * .06, .07, .015])
    },
    span(w, h, i) {
      const {stone, trim, accent, glow, spark} = w.p, n = Math.round(h * 6)
      w.block('marble', stone[1], [0, 4.1, 0], [h * 2 + .02, .5, .6]); cavetto(w, stone[2], 4.36, h + .01)
      for (let k = 0; k < n; k++) { const x = -h + (k + .5) * h * 2 / n; w.rod('brass', [trim, accent, stone[0]][k % 3], [x, 4.4, .335], [x, 4.79, .5], .022) }
      for (let k = -2; k <= 2; k++) {      // the moon passes through its phases along the lintel
        const x = k * h * .38; if (!k) { disc(w, spark, [0, 4.1, .31], .15, 18); continue }
        w.arc('light', glow, [x, 4.1, .32], .13, .022, k < 0 ? PI / 2 : -PI / 2, k < 0 ? PI * 1.5 : PI / 2); w.arc('brass', trim, [x, 4.1, .31], .13, .012)
      }
      if (!w.solid(i)) return
      w.block('marble', stone[0], [0, 1.92, -.42], [h * 2 - .7, 3.84, .12])      // a wall of signs
      for (let r = 0; r < 7; r++) for (let c = 0; c < 4; c++) { const x = (c - 1.5) * h * .33, y = .7 + r * .42, k = (r * 5 + c * 3 + i) % 5; w.block(k ? 'brass' : 'light', k ? trim : glow, [x, y, -.34], k % 2 ? [.22, .05, .03] : [.07, .22, .03]); if (k > 2) w.gem('brass', accent, [x + .12, y + .06, -.33], [.045, .06, .02]) }
    },
    crown(w) {      // moon and crescent over spread wings
      const {stone, trim, glow, spark, accent} = w.p, bow = (r, q, from, to) => Array.from({length: 25}, (_, k) => { const a = from + k / 24 * (to - from); return [cos(a) * r, sin(a) * q] })
      const moon = s => [...bow(1.7 * s, 1.7 * s, PI * 1.02, PI * 1.98), ...bow(1.5 * s, 1.18 / s, -.06 * PI, -.94 * PI)]
      w.relief('brass', trim, moon(1), .14, [0, .35, 0]); w.relief('light', glow, moon(.955), .03, [0, .35, .14]); disc(w, spark, [0, .42, .05], .82, 36); w.arc('brass', trim, [0, .42, .06], .87, .055)
      for (const s of [-1, 1]) { w.sweep('brass', stone[2], [[s * .25, -1.45, .05], [s * .8, -1.7, .05], [s * 1.5, -1.5, .05], [s * 2, -.9, .05]], .08, .03, 12); w.wing('brass', [trim, accent], [s * .3, -1.5, .06], s, 1.3, 7) }
      w.gem('light', accent, [0, -1.5, .15], [.17, .24, .08])
    },
    prop(w, i) {
      const {stone, trim, glow, spark, accent} = w.p
      if (i % 2) {      // scrolls, stacked
        w.block('marble', stone[1], [0, .19, 0], [1.2, .36, .8]); w.block('brass', trim, [0, .34, .41], [1.1, .04, .02])
        for (let k = 0; k < 3; k++) for (let j = 0; j < 4 - k; j++) w.at({x: (j - (3 - k) / 2) * .29, y: .5 + k * .25, lean: PI / 2}, () => { w.column('marble', 0xecd9a8, [0, 0, 0], [[.12, -.42], [.12, .42], [0, .42]], 10); w.arc('brass', trim, [0, .4, 0], .1, .03, 0, TAU, flat) })
        return
      }
      w.block('marble', stone[1], [0, .15, 0], [.95, .3, .95]); w.prism('light', 0x5b63b4, [0, .3, 0], .34, .2, 2.1, 4); w.prism('light', spark, [0, 2.4, 0], .2, 0, .32, 4)      // an obelisk of crystal
      for (const s of [-1, 1]) w.rod('brass', trim, [s * .245, .3, .245], [s * .145, 2.4, .145], .022); for (let k = 0; k < 6; k++) w.block('light', k % 2 ? glow : accent, [0, .62 + k * .28, .235 - k * .0135], [.16 - k % 3 * .04, .06, .02])
    },
  },

  odin: {
    place: 'Great hall and runestone vault', plan: 'nave', sides: 4, floor: 'planks',
    palette: {stone: [0x3c3949, 0x5d5a6e, 0x9290a6], wood: [0x4a332f, 0x6b4a3d, 0x9a6e51], trim: 0xb8955c, glow: 0x9fb8ff, spark: 0xe6efff, accent: 0xffa85c, floor: [0x41302f, 0x4d3935, 0x38292a, 0x59423a], sky: 0xaebcff},
    pier(w, i) {
      const {stone, wood, trim, glow} = w.p
      w.rock('marble', stone[1], [0, .14, 0], [.5, .26, .48], i + 2); w.prism('bark', wood[1], [0, .2, 0], .27, .23, 3.5, 8); for (const y of [.55, 1.95, 3.2]) w.prism('brass', trim, [0, y, 0], .29, .28, .1, 8)
      for (const s of [-1, 1]) w.sweep('bark', wood[2], Array.from({length: 15}, (_, k) => [s * sin(k * 1.05) * .13, .75 + k * .165, .25 + cos(k * 2.1) * .02]), .032, .02, 32, 4)
      w.at({y: 3.62, z: .1}, () => {      // a dragon looks out from the head of the post
        w.sweep('bark', wood[2], [[0, -.3, 0], [0, 0, .16], [0, .22, .28], [0, .2, .46]], .13, .07, 9, 6)
        for (const s of [-1, 1]) { w.gem('light', glow, [s * .07, .24, .36], [.03, .03, .03]); w.sweep('brass', trim, [[s * .05, .3, .26], [s * .13, .42, .1], [s * .1, .5, -.05]], .03, .01, 6, 4) }
      })
    },
    span(w, h, i) {      // a king-post truss under a steep roof
      const {wood, trim, accent} = w.p, y = 3.9, top = y + Math.min(1.75, h * 1.15), n = Math.round(h * 2.4)
      w.block('bark', wood[1], [0, y, 0], [h * 2 + .36, .2, .26]); w.block('bark', wood[1], [0, (y + top) / 2, 0], [.17, top - y, .2])
      for (const s of [-1, 1]) {
        w.rod('bark', wood[2], [s * (h + .2), y, 0], [0, top, 0], .11); w.rod('bark', wood[1], [s * h * .1, y, 0], [s * h * .52, y + (top - y) * .5, 0], .06); w.rod('bark', wood[0], [s * h, 3, 0], [s * h * .62, y, 0], .065)
        w.sweep('bark', wood[2], [[0, top - .05, 0], [s * .22, top + .28, 0], [s * .5, top + .4, 0], [s * .55, top + .24, 0]], .07, .025, 8, 5)
      }
      for (let k = 0; k < n; k++) w.gem('brass', trim, [-h + (k + .5) * h * 2 / n, y, .14], [.05, .05, .03])
      if (i % 2) { w.rod('brass', trim, [0, y, 0], [0, y - .45, 0], .013); w.arc('brass', trim, [0, y - .5, 0], .2, .03, 0, TAU, flat); ring(3, a => w.gem('light', accent, [cos(a) * .2, y - .42, sin(a) * .2], [.03, .08, .03])) }
    },
    crown(w) {      // a round shield with the tree of nine worlds, and his two ravens
      const {stone, wood, trim, glow, spark} = w.p
      w.at({lean: PI / 2}, () => w.column('bark', wood[0], [0, 0, 0], [[1.5, -.05], [1.45, .05], [0, .12]], 32)); w.arc('brass', trim, [0, 0, .06], 1.5, .1); w.arc('brass', stone[2], [0, 0, .12], .62, .03)
      w.sweep('brass', trim, [[0, -1.1, .15], [.04, -.3, .16], [0, .5, .15]], .1, .05, 8); w.gem('light', spark, [0, .72, .17], [.08, .12, .05])
      for (const s of [-1, 1]) {
        for (const [y, l] of [[-.1, .85], [.25, .7], [.5, .45]]) { w.sweep('brass', trim, [[0, y, .15], [s * l * .6, y + .22, .15], [s * l, y + .5, .15]], .05, .02, 7, 5); w.gem('light', glow, [s * l, y + .56, .16], [.06, .08, .04]) }
        w.sweep('brass', trim, [[0, -.95, .15], [s * .4, -1.1, .15], [s * .75, -1, .15]], .06, .02, 7, 5); w.at({x: s * 1.35, y: 1.35, z: .1}, () => raven(w, -s, 1.5))
      }
    },
    prop(w, i) {
      const {stone, wood, glow} = w.p
      if (i % 2) {      // the perch
        w.rock('marble', stone[0], [0, .1, 0], [.5, .2, .45], 8); w.sweep('bark', wood[1], [[0, .1, 0], [.06, .9, 0], [-.04, 1.7, 0]], .09, .06, 8); w.sweep('bark', wood[2], [[-.5, 1.75, 0], [0, 1.68, .02], [.5, 1.82, 0]], .05, .04, 8)
        w.at({x: -.25, y: 1.9}, () => raven(w, 1, .8)); w.at({x: .3, y: 1.95}, () => raven(w, -1, .7))
        return
      }
      w.relief('marble', stone[1], [[-.42, 0], [.42, 0], [.46, 1.2], [.3, 1.95], [-.02, 2.2], [-.34, 1.85], [-.45, 1]], .28, [0, 0, -.14]); w.rock('marble', stone[0], [.06, .08, .1], [.52, .16, .42], 4)
      w.sweep('light', 0x6a86d8, [[-.26, .35, .16], [-.32, 1.1, .16], [-.18, 1.75, .16], [.06, 1.95, .16], [.26, 1.65, .16], [.32, 1, .16], [.26, .35, .16]], .022, .022, 24, 4)
      for (let k = 0; k < 5; k++) { const y = .45 + k * .27, x = .08 * (k % 2 ? 1 : -1) - .05; w.rod('light', glow, [-.05, y, .16], [-.05, y + .2, .16], .016); w.rod('light', glow, [-.05, y + .19, .16], [x, y + .1, .16], .014); if (k % 3) w.rod('light', glow, [-.05, y + .1, .16], [x, y + .02, .16], .014) }
    },
    extra(w) {      // the ridge and the rafters of the hall
      const {wood} = w.p
      for (const [z, y] of [[-2.6, 6.65], [-4.4, 6.75]]) for (const s of [-1, 1]) w.rod('bark', wood[1], [.8 + s * 5.9, 4.7, z], [.8, y, z], .12)
      w.rod('bark', wood[2], [.8, 6.7, -5.6], [.8, 6.62, -2.2], .13); for (const s of [-1, 1]) w.rod('bark', wood[0], [.8 + s * 3, 5.7, -5.6], [.8 + s * 3, 5.65, -2.2], .08)
    },
  },

  golem: {
    place: "Clay sculptor's quarry studio", plan: 'gate', sides: 4, floor: 'slabs',
    palette: {stone: [0x6b4c44, 0x9a7059, 0xcda07a], trim: 0xcfa04f, glow: 0xd29bff, spark: 0xf4e2ff, accent: 0x8fe0ff, floor: [0x57403f, 0x634945, 0x4b3739, 0x70544b], sky: 0xe6c4ff},
    pier(w, i) {
      const {stone, trim, glow} = w.p, roll = dice(17 + i * 5)
      for (let k = 0, y = 0; k < 5; k++) { const h = k === 4 ? 3.85 - y : .62 + roll() * .3, s = .88 - k * .05; w.block('marble', stone[(k + i) % 3], [(roll() - .5) * .12, y + h / 2, (roll() - .5) * .1], [s, h - .03, s * .92], (roll() - .5) * .16); y += h }
      for (const s of [-1, 1]) w.rod('brass', trim, [s * .3, .2, .47], [s * .3, 3.7, .43], .024)
      boxes(w, 'light', glow, [[[.05, 1.5, .47], [.2, .035, .02]], [[.14, 1.62, .47], [.03, .24, .02]], [[-.05, 1.4, .47], [.03, .22, .02]]])
    },
    span(w, h, i) {      // a gantry of brass over cut stone
      const {stone, trim, accent} = w.p, n = Math.max(4, Math.round(h * 2.6)), s = h * 2 / n, a = 4.05, b = 4.62, x = h * .2
      for (const z of [-.2, .2]) { for (const y of [a, b]) w.rod('brass', trim, [-h, y, z], [h, y, z], .045); for (let k = 0; k < n; k++) w.rod('brass', 0x9b7440, [-h + k * s, k % 2 ? b : a, z], [-h + (k + 1) * s, k % 2 ? a : b, z], .026) }
      w.block('marble', stone[2], [0, 4.88, 0], [h * 2 + .3, .3, .7]); w.block('marble', stone[0], [x, 5.18, 0], [h * 1.1, .28, .56], .02)
      if (i % 2) w.gem('light', accent, [0, a, .26], [.06, .06, .04])
      else { w.block('brass', trim, [x, a - .1, 0], [.3, .16, .5]); w.chain(trim, [x, a - .16, 0], [x + .02, a - .42, 0], 0, .06); w.arc('brass', trim, [x, a - .56, 0], .12, .03, -2.4, 1.2) }
    },
    crown(w) {      // the great calipers, and what they measure: a head roughly cut, half of it still a drawing
      const {stone, trim, glow, accent} = w.p
      for (const s of [-1, 1]) { w.sweep('brass', trim, [[0, 1.75, .1], [s * .95, 1.35, .1], [s * 1.45, .2, .1], [s * 1.2, -.95, .1], [s * .5, -1.5, .1]], .15, .05, 20); w.gem('light', glow, [s * .46, -1.54, .1], [.08, .14, .06], s * .8); w.block('light', accent, [s * .27, .3, .17], [.24, .1, .04]) }
      w.gear('brass', stone[2], [0, 1.75, .15], .36, 10, .16, 4); w.block('marble', stone[2], [-.02, .1, -.05], [1, 1.1, .4]); w.block('marble', stone[0], [0, -.32, .16], [.5, .07, .04])
      boxes(w, 'marble', stone[1], [[[0, .74, 0], [1.14, .26, .5]], [[0, -.6, -.02], [.72, .36, .4]], [[0, .05, .2], [.2, .4, .16]]]); line(w, 'light', glow, [[0, .9, .27], [.62, .9, .27], [.62, -.8, .27], [0, -.8, .27]], .014)
    },
    prop(w, i) {
      const {stone, trim, glow, accent} = w.p
      if (i % 2) {      // a terraced block, half worked
        boxes(w, 'marble', stone[1], [[[0, .2, 0], [1.1, .4, .9]], [[-.1, .6, -.06], [.8, .4, .7]]]); w.block('marble', stone[2], [-.18, 1, -.1], [.52, .4, .46], .1); w.gem('light', glow, [-.18, 1.34, -.1], [.11, .16, .11])
        w.rod('brass', trim, [.35, .42, .3], [.1, 1.3, .1], .03); w.block('brass', trim, [.38, .46, .3], [.18, .07, .1])
        return
      }
      w.prism('bark', 0x5b3d36, [0, 0, 0], .5, .44, .1, 10); w.rod('brass', trim, [0, .1, 0], [0, .7, 0], .07); w.prism('bark', 0x70503f, [0, .7, 0], .44, .44, .08, 12)
      boxes(w, 'marble', stone[2], [[[0, 1, 0], [.56, .44, .36]], [[-.4, 1.06, .02], [.18, .5, .22], .1], [[.4, 1.1, .02], [.18, .5, .22], -.1], [[0, 1.4, .02], [.34, .3, .3]]]); for (const s of [-1, 1]) w.block('light', accent, [s * .08, 1.43, .18], [.06, .04, .02])
    },
  },

  pele: {
    place: 'Volcanic obsidian shrine', plan: 'arc', sides: 6, floor: 'fissures',
    palette: {stone: [0x1f1a24, 0x352b36, 0x5b4650], trim: 0xb9542f, glow: 0xff6a1f, spark: 0xffc64a, accent: 0xff2f3f, floor: [0x1d171f, 0x261e27, 0x17121a, 0x30262d], sky: 0xff8a5c},
    pier(w, i) {
      const {stone, glow} = w.p, roll = dice(29 + i * 7), stand = (x, z, h, k) => { w.prism('marble', stone[k % 3 === 2 ? 2 : k % 2], [x, 0, z], .175, .17, h, 6, PI / 6); if (k % 3 === 1) w.prism('light', glow, [x, h, z], .11, .1, .02, 6) }
      stand(0, 0, 3.85, 0); ring(6, (a, k) => stand(cos(a) * .29, sin(a) * .29, 1.1 + roll() * 2.3, k + 1))
      line(w, 'light', glow, [[-.1, .1, .47], [.03, .5, .46], [-.06, .85, .46], [.05, 1.25, .44]], .025)
    },
    span(w, h, i) {      // hanging basalt, open below like the roof of a lava tube
      const {stone, glow, spark} = w.p, n = Math.max(5, Math.round(h * 3.4)), s = h * 2 / n
      for (let k = 0; k < n; k++) {
        const x = -h + (k + .5) * s, y = 3.55 + (1 - (x / h) ** 2) * 1.05 + (k * 5 + i) % 3 * .09
        w.prism('marble', stone[(k + i) % 3], [x, y, 0], s * .57, s * .57, 5.35 + (k * 7 + i) % 4 * .14 - y, 6, PI / 6); if ((k + i) % 3 === 1) w.gem('light', k % 2 ? glow : spark, [x, y - .05, 0], [.05, .16, .05])
      }
      w.block('light', glow, [0, 5, .2], [h * 1.8, .03, .02])
    },
    crown(w) {      // the caldera, looked into
      const {stone, glow, spark, accent} = w.p, p = (a, r, z) => [cos(a) * r, sin(a) * r * .8, z]
      ring(w.full(20, 15), (a, i) => w.rock('marble', stone[i % 3], p(a, 1.75, 0), [.42 + i % 3 * .08, .4, .3], i)); disc(w, accent, [0, 0, -.1], 1.45); disc(w, glow, [.05, -.05, -.06], 1.1); disc(w, spark, [.1, -.1, -.02], .55)
      ring(9, (a, i) => line(w, 'light', i % 2 ? glow : spark, [p(a, 1.3, .28), p(a + .12, 1.7, .33), p(a + .02, 2.15, .22)], .03))
    },
    prop(w, i) {
      const {stone, glow, spark, accent} = w.p, glass = [0x3a2c40, 0x2c2134]
      if (i % 2) { w.crystal('brass', glass[0], [0, 0, 0], [.05, 2.3, 0], .26); ring(5, (a, k) => w.crystal('brass', glass[k % 2], [cos(a) * .22, 0, sin(a) * .22], [cos(a) * .22, .7 + k % 3 * .3, sin(a) * .2], .15)); line(w, 'light', glow, [[0, .5, .25], [.06, 1, .27], [-.02, 1.4, .24]], .02); return }
      ring(7, (a, k) => w.prism('marble', stone[k % 3], [cos(a) * .4, 0, sin(a) * .4], .2, .19, .45 + k * 3 % 4 * .16, 6)); w.column('light', glow, [0, .48, 0], [[.36, 0], [0, .03]], 12); w.flame([0, .5, 0], .55, [glow, spark, accent])
    },
    extra(w) {      // the ridge of the caldera stands round the back
      const n = w.full(20, 13)
      for (let k = 0; k < n; k++) { const a = PI + (k + .5) / n * PI; w.prism('marble', w.p.stone[k % 3], [cos(a) * 7.1 + .1, -.3, -1.2 + sin(a) * 6.1], .5, .46, .8 + (k * 7) % 5 * .28, 6, k) }
    },
  },

  merlin: {
    place: 'Starlight observatory tower', plan: 'apse', sides: 12, floor: 'orbits',
    palette: {stone: [0x2c2c5a, 0x474a80, 0x7f83b8], trim: 0xd8ae5a, glow: 0xb083ff, spark: 0xfdf3c8, accent: 0x6fd0ff, floor: [0x20224a, 0x282b58, 0x1a1c3e, 0x323668], sky: 0xa8b4ff},
    pier(w, i) {
      const {stone, trim, glow, accent} = w.p, [c, d] = i % 2 ? [glow, accent] : [accent, glow]
      w.prism('marble', stone[0], [0, 0, 0], .42, .34, .5, 8); w.prism('marble', stone[1], [0, .5, 0], .2, .17, 3, 8); for (const y of [.52, 1.6, 2.7]) w.prism('brass', trim, [0, y, 0], .24, .24, .06, 8)
      w.prism('marble', stone[2], [0, 3.45, 0], .18, .32, .34, 8); w.crystal('light', c, [0, .5, .26], [0, .5, .05], .07); w.prism('marble', stone[1], [0, 3.78, 0], .22, .03, 1.5, 8); w.gem('light', d, [0, 5.42, 0], [.08, .17, .08])
    },
    span(w, h, i) {      // a pair of lancets with a star over them
      const {stone, trim, glow, spark, accent} = w.p, n = w.full(12, 8), q = h * .5, y = 3.5 + h * .88, roll = dice(i + 60)
      w.ribbon('marble', [stone[1], stone[2]], arch('pointed', h - .1, 3.5, h * 1.45, n), .17, .4); w.ribbon('brass', trim, arch('pointed', h - .13, 3.5, h * 1.42, n), .035, .46)
      for (const s of [-1, 1]) w.at({x: s * q * .93}, () => w.ribbon('marble', [stone[2]], arch('pointed', q * .82, 3.35, q * 1.35, w.full(8, 6)), .07, .16))
      w.arc('brass', trim, [0, y, 0], h * .23, .03); ring(5, a => w.rod('light', spark, [0, y, .02], [cos(a + PI / 2) * h * .2, y + sin(a + PI / 2) * h * .2, .02], .018))
      if (w.solid(i)) w.prism('marble', stone[2], [0, 0, 0], .07, .06, 3.75, 6)      // the mullion stands only where nobody walks
      for (let k = 0; k < 5; k++) w.gem('light', k % 2 ? glow : accent, [(roll() - .5) * h * 1.3, 3.3 + roll() * .9, 0], [.022, .04, .022])
    },
    crown(w) {      // the astrolabe
      const {stone, trim, glow, spark, accent} = w.p, n = w.full(48, 24)
      w.arc('brass', trim, [0, 0, 0], 2, .085); w.arc('brass', stone[2], [0, 0, 0], 1.86, .03); w.rod('brass', trim, [-1.3, -1.45, .1], [1.3, 1.45, .1], .03); w.ball('light', glow, [0, 0, 0], .4); w.arc('light', accent, [0, 0, 0], .62, .02, 0, TAU, [1.2, .2, 0])
      for (const [r, ...turn] of [[1.72, .63, .21, 0], [1.55, .6, -.52, 0], [1.36, .14, .73, .3], [1.12, .71, .07, .9]]) w.arc('brass', trim, [0, 0, 0], r, .04, 0, TAU, turn)
      ring(n, (a, k) => { const m = k % 4 === 0, r = m ? 2.2 : 2.06; w.rod('brass', m ? spark : trim, [cos(a) * 1.88, sin(a) * 1.88, 0], [cos(a) * r, sin(a) * r, 0], m ? .03 : .015) })
      ;[[1.3, .8], [-1.1, 1], [-1.4, -.5], [.7, -1.25], [1.5, -.35]].forEach(([x, y], k) => w.ball('light', k % 2 ? accent : spark, [x, y, .1], .07 + k % 3 * .03, .7))
    },
    prop(w, i) {
      const {stone, trim, glow, spark, accent} = w.p
      if (i % 2) { w.prism('marble', stone[1], [0, 0, 0], .44, .3, .9, 6); w.prism('brass', trim, [0, .9, 0], .34, .34, .06, 6); w.crystal('light', glow, [0, .96, 0], [0, 1, 0], .19); w.crystal('light', accent, [.1, .96, .1], [.2, .5, .1], .1); w.crystal('light', spark, [-.12, .96, .06], [-.2, .42, .06], .08); return }
      ring(3, a => w.rod('bark', 0x5b3b3c, [cos(a) * .5, 0, sin(a) * .5], [0, 1.25, 0], .04)); w.ball('brass', trim, [0, 1.3, 0], .12)      // the telescope
      w.at({y: 1.5, turn: -.5, lean: .75}, () => { w.column('brass', trim, [0, 0, 0], [[.08, -.7], [.08, -.2], [.12, -.2], [.12, .4], [.16, .4], [.16, .8], [.12, .8]], 12); w.column('light', accent, [0, .79, 0], [[.12, 0], [0, .01]], 12) })
    },
  },

  iris: {
    place: 'Rainbow sky gallery', plan: 'arc', sides: 64, floor: 'rainbow',
    palette: {stone: [0x6d6a9e, 0xa09dcc, 0xdedbf2], trim: 0xe8cf9a, glow: 0x8fe4ff, spark: 0xffffff, accent: 0xff9fd6, hues: [0xff6f7d, 0xffa95e, 0xffe06a, 0x7fe08a, 0x62c8f2, 0xa884f5], floor: [0x5a5890, 0x67659e, 0x4e4c82, 0x7472aa], sky: 0xd4e4ff},
    pier(w, i) {
      const {stone, hues, trim, spark} = w.p, a = hues[i % 6], b = hues[(i + 1) % 6]
      w.column('marble', stone[2], [0, 0, 0], [[0, 0], [.46, 0], [.46, .12], [.34, .2], [.36, .34], [.24, .42]], 16); w.prism('leaf', a, [0, .4, 0], .22, .19, 1.55, 6); w.prism('leaf', b, [0, 1.98, 0], .19, .22, 1.5, 6, .5); w.prism('brass', trim, [0, 1.92, 0], .25, .25, .08, 6)
      ring(3, t => { w.rod('light', a, [cos(t) * .23, .5, sin(t) * .23], [cos(t) * .2, 1.9, sin(t) * .2], .013); w.rod('light', b, [cos(t + .5) * .2, 2.05, sin(t + .5) * .2], [cos(t + .5) * .23, 3.4, sin(t + .5) * .23], .013) })
      w.column('marble', stone[2], [0, 0, 0], [[.22, 3.46], [.3, 3.6], [.44, 3.72], [.44, 3.84], [0, 3.84]], 16); w.gem('light', spark, [0, .75, .24], [.03, .2, .03])
    },
    span(w, h, i) {
      const {stone, hues, trim} = w.p, n = w.full(14, 9), top = Math.min(1.5, h * .8), m = Math.round(h * 4)
      hues.forEach((c, k) => w.ribbon(k % 2 ? 'leaf' : 'light', c, arch('round', h - .04 - k * .075, 3.9, top - k * .075, n), .06, .16 + k * .02)); w.ribbon('marble', [stone[2]], arch('round', h + .02, 3.9, top + .06, n), .1, .36); w.gem('brass', trim, [0, 4.02 + top, .2], [.09, .13, .05])
      if (!w.solid(i)) return
      w.block('marble', stone[2], [0, .95, 0], [h * 2 - .5, .1, .22]); w.block('marble', stone[1], [0, .12, 0], [h * 2 - .5, .14, .26])      // the balustrade of the terrace
      for (let k = 0; k < m; k++) w.column('marble', stone[2], [-h + .4 + (k + .5) * (h * 2 - .8) / m, 0, 0], [[.08, .18], [.045, .3], [.09, .55], [.045, .8], [.07, .9]], 8)
    },
    crown(w) {      // the bow itself, a winged letter under it
      const {hues, spark, trim, stone} = w.p, cloud = [0xffffff, 0xd9dcf6, 0xb9bfe6]
      hues.forEach((c, k) => w.arc('light', c, [0, -.75, 0], 2.15 - k * .14, .065, 0, PI)); for (const s of [-1, 1]) w.puffs('leaf', cloud, [s * 1.75, -.85, .1], [.65, .42, .25], 9, 4 + s)
      w.at({y: -.25, z: .1}, () => { w.block('marble', 0xfff4dc, [0, 0, 0], [.86, .56, .07]); line(w, 'brass', trim, [[-.42, .27, .05], [0, -.04, .05], [.42, .27, .05]], .022); w.gem('light', hues[0], [0, -.05, .07], [.1, .1, .04]); for (const s of [-1, 1]) w.wing('marble', [stone[2], 0xffffff], [s * .4, .02, 0], s, .72, 6) })
      ring(5, a => w.gem('light', spark, [cos(a), sin(a) * .75 + .1, .1], [.04, .1, .03]))
    },
    prop(w, i) {
      const {stone, hues, spark} = w.p
      if (i % 2) { w.puffs('leaf', [0xffffff, 0xd9dcf6, 0xb9bfe6], [0, .32, 0], [.36, .36, .3], 9, 12); w.crystal('leaf', hues[4], [0, .4, 0], [.05, 1.25, 0], .16); w.crystal('leaf', hues[0], [-.2, .4, .05], [-.22, .8, 0], .11); w.crystal('leaf', hues[2], [.2, .4, .06], [.25, .7, .05], .1); w.gem('light', spark, [.05, 1.85, 0], [.05, .13, .05]); return }
      w.block('marble', stone[1], [0, 1.05, -.12], [1.1, 2.1, .5]); w.block('marble', stone[2], [0, 2.16, -.1], [1.2, .13, .6]); w.block('marble', stone[2], [0, .08, -.08], [1.2, .16, .6])      // the couriers' pigeonholes
      for (let r = 0; r < 5; r++) for (let c = 0; c < 4; c++) {
        const x = (c - 1.5) * .25, y = .42 + r * .36, plain = (r + c) % 3; w.block('marble', 0x4b4880, [x, y, .135], [.2, .28, .02])
        if ((r * 3 + c * 5) % 4) w.block(plain ? 'marble' : 'light', plain ? 0xfff1d6 : hues[(r * 2 + c) % 6], [x, y - .05, .15], [.15, .13, .04], [0, 0, (plain - 1) * .1])
      }
    },
  },

  sun_wukong: {
    place: 'Flower Fruit Mountain palace', plan: 'gate', sides: 8, floor: 'slabs',
    palette: {stone: [0x5a4d58, 0x877884, 0xb9aca8], red: [0x8c2420, 0xc23a2a], trim: 0xf4c04a, glow: 0xffb84a, spark: 0xfff0b0, accent: 0xff9fb8, roof: [0x1f5f5a, 0x2c8274], floor: [0x4b414e, 0x574b58, 0x403743, 0x635563], sky: 0xffcfa0},
    pier(w) {
      const {stone, red, trim, glow} = w.p
      w.column('marble', stone[2], [0, 0, 0], [[0, 0], [.46, 0], [.48, .12], [.4, .26], [.3, .3]], 16); w.column('brass', red[1], [0, 0, 0], [[.25, .28], [.26, 1.8], [.24, 3.3]], 16); for (const y of [.36, .5, 2.95, 3.1]) w.arc('brass', trim, [0, y, 0], .265, .03, 0, TAU, flat)
      w.sweep('brass', trim, Array.from({length: 13}, (_, k) => [cos(k * .8) * .29, .75 + k * .165, sin(k * .8) * .29]), .055, .025, 28, 5); w.gem('light', glow, [cos(9.6) * .29, 2.8, sin(9.6) * .29], [.06, .06, .06])
      boxes(w, 'brass', red[0], [[[0, 3.36, 0], [.7, .12, .3]], [[0, 3.36, 0], [.3, .12, .7]], [[0, 3.52, 0], [.95, .12, .3]], [[0, 3.52, 0], [.3, .12, .9]]]); w.block('brass', trim, [0, 3.68, 0], [.8, .14, .7])
    },
    span(w, h, i) {      // a tiled roof whose eaves turn up at the ends, a lantern under it
      const {red, trim, roof} = w.p, H = h + .35, m = Math.round(h * 3), n = w.full(14, 9)
      w.block('brass', red[1], [0, 3.86, 0], [h * 2, .22, .3]); w.block('brass', red[0], [0, 4.18, 0], [h * 2, .12, .24]); for (let k = 0; k < m; k++) w.block('brass', k % 2 ? trim : 0x3a7f9a, [-h + (k + .5) * h * 2 / m, 4.03, .06], [.22, .12, .2])
      const eave = Array.from({length: n + 1}, (_, k) => { const x = -H + k / n * H * 2; return [x, 4.55 + (Math.abs(x) / H) ** 3 * .55] }), up = ([x, y]) => [x * .86, y * .2 + 4.34, -.12]; w.ribbon('brass', trim, eave, .07, .06, .52)
      for (let k = 0; k < n; k++) { const [a, b] = [eave[k], eave[k + 1]]; w.panel('leaf', roof[k % 2], [[...a, .52], [...b, .52], up(b), up(a)], [0, 1, 2, 0, 2, 3]); w.rod('leaf', roof[1], [a[0], a[1] + .05, .54], up(a), .045); w.gem('brass', trim, [a[0], a[1] + .03, .57], [.045, .045, .03]) }
      w.rod('leaf', roof[0], [-H * .88, 5.36, -.12], [H * .88, 5.36, -.12], .1); for (const s of [-1, 1]) w.sweep('brass', trim, [[s * H * .86, 5.36, -.12], [s * H * .95, 5.6, -.12], [s * H * .84, 5.76, -.12]], .07, .03, 7, 5)
      w.rod('brass', trim, [0, 3.76, .1], [0, 3.6, .1], .012); w.ball('light', i % 2 ? 0xff7a3a : 0xff5a3a, [0, 3.42, .1], [.17, .19, .17], .8); boxes(w, 'brass', trim, [[[0, 3.61, .1], [.16, .04, .16]], [[0, 3.22, .1], [.14, .04, .14]]])
    },
    crown(w) {      // the sun on its clouds, and the staff across it
      const {trim, glow, spark, red} = w.p, white = 0xf6ead8
      disc(w, 0xff7a3c, [0, .1, -.05], 1.35, 36); w.arc('brass', trim, [0, .1, 0], 1.42, .09); disc(w, glow, [0, .1, 0], 1.02, 32); w.arc('brass', trim, [0, .55, .24], .42, .05, .25, PI - .25)
      for (const [x, y, s, q] of [[-1.5, -.85, 1, .5], [-.7, -1.12, 1, .42], [1.45, -.8, -1, .52], [.65, -1.15, -1, .42], [-1.75, .5, 1, .3], [1.8, .62, -1, .32]]) w.sweep('marble', white, Array.from({length: 14}, (_, k) => { const a = k * .55, r = q * (1 - k / 15); return [x + s * cos(a) * r, y + sin(a) * r, .16] }), q * .21, .04, 22, 5)
      w.sweep('marble', white, [[-1.95, -1.15, .16], [-1, -1.5, .16], [0, -1.4, .16], [1, -1.5, .16], [1.95, -1.1, .16]], .09, .09, 16, 5)
      w.at({y: .1, z: .22, roll: -.72}, () => { w.rod('brass', red[1], [0, -1.75, 0], [0, 1.75, 0], .085); for (const s of [-1, 1]) { w.rod('brass', trim, [0, s * 1.3, 0], [0, s * 1.85, 0], .12); w.gem('light', spark, [0, s * 1.92, 0], [.08, .12, .08]) } })
    },
    prop(w, i) {
      const {stone, accent} = w.p, bark = 0x5b3a30
      if (i % 2) { for (let k = 0; k < 5; k++) w.rock('marble', stone[k % 3], [(k % 3 - 1) * .2, .3 + k * .38, (k % 2 - .5) * .18], [.38 - k * .04, .42, .36 - k * .04], k + 3); w.sweep('light', 0x9fe0ee, [[.1, 1.95, .1], [.16, 1.5, .38], [.14, .8, .46], [.18, .1, .5]], .05, .08, 10, 5); return }      // a crag with a fall
      w.rock('marble', stone[1], [0, .15, 0], [.52, .28, .46], 6); w.sweep('bark', bark, [[0, .2, 0], [.14, .75, 0], [-.06, 1.2, .04], [.1, 1.75, 0]], .12, .05, 12); w.sweep('bark', bark, [[-.03, 1.15, 0], [-.26, 1.5, .04], [-.34, 1.8, 0]], .06, .03, 7, 5)      // a peach tree
      w.puffs('leaf', [accent, 0xffc4d2, 0x6da35a], [.12, 2.02, 0], [.36, .34, .34], 9, 8); w.puffs('leaf', [accent, 0xffd6de], [-.3, 1.9, .02], [.22, .2, .2], 5, 9); for (let k = 0; k < 4; k++) w.ball('light', 0xffa26a, [-.33 + k * .22, 1.72 + k % 2 * .1, .24], .065, .6)
    },
  },

  anubis: {
    place: 'Pyramid hall of judgment', plan: 'nave', sides: 4, floor: 'slabs',
    palette: {stone: [0x6e5140, 0xa47d55, 0xd8b67c], dark: 0x2a2540, trim: 0xf0c04e, glow: 0xffd27a, spark: 0xfff4cc, accent: 0x7f9bff, floor: [0x574236, 0x654c3c, 0x4a3832, 0x745942], sky: 0xd8c0ff},
    pier(w, i) {      // a leaning pylon banded with gold, the jackal on its face
      const {stone, trim, dark, accent, glow} = w.p
      w.prism('marble', stone[1], [0, 0, 0], .66, .44, 3.45, 4); for (const y of [.3, 1.5, 2.7]) w.prism('brass', trim, [0, y, 0], .672 - y * .062, .667 - y * .062, .09, 4); w.prism('marble', stone[2], [0, 3.45, 0], .42, .58, .28, 4); w.block('brass', trim, [0, 3.79, 0], [.88, .12, .88])
      w.at({y: 2, z: .36, lean: -.05}, () => { w.relief('marble', dark, [[-.13, 0], [.13, 0], [.11, .3], [.17, .62], [.08, .42], [-.08, .42], [-.17, .62], [-.11, .3]], .06, [0, -.1, 0]); for (const s of [-1, 1]) w.gem('light', glow, [s * .05, .2, .07], [.022, .016, .01]) })
      for (let k = 0; k < 3; k++) w.block('light', (k + i) % 2 ? accent : glow, [0, .7 + k * .22, .435 - k * .013], [.2 - k * .05, .05, .02])
    },
    span(w, h, i) {
      const {stone, trim, accent, glow, dark} = w.p, door = [[-h * .42, .05], [-h * .36, 2.7], [h * .36, 2.7], [h * .42, .05]]
      w.block('marble', stone[1], [0, 4.1, 0], [h * 2 + .3, .5, .66]); cavetto(w, stone[2], 4.36, h + .15); w.block('brass', trim, [0, 4.36, .34], [h * 2 + .3, .06, .06])
      disc(w, glow, [0, 4.12, .34], .17, 18); for (const s of [-1, 1]) w.wing('brass', [trim, accent], [s * .16, 4.12, .34], s, Math.min(.85, h * .7), 6)
      if (!w.solid(i)) return
      w.masonry(stone, [-h + .25, h - .25], [0, 3.85], -.2, .3, .48, .9, .03); w.relief('marble', dark, [...door].reverse(), .02); w.ribbon('brass', trim, door, .07, .1, .02); disc(w, accent, [0, 2.2, .03], .12, 14)      // a false door
    },
    crown(w) {      // the scales: a heart against a feather
      const {stone, trim, glow, spark} = w.p
      w.relief('marble', stone[1], [[-2.1, -1.4], [2.1, -1.4], [0, 2]], .12, [0, 0, -.12]); w.ribbon('brass', trim, [[-2.2, -1.42], [0, 2.1], [2.2, -1.42]], .07, .2, -.04)
      w.rod('brass', trim, [0, -1.35, .12], [0, 1.1, .12], .06); w.sweep('brass', trim, [[-1.3, .62, .12], [-.6, .85, .12], [0, .78, .12], [.6, .85, .12], [1.3, .62, .12]], .05, .05, 14, 5); w.ball('light', glow, [0, 1.18, .14], .15)
      for (const s of [-1, 1]) { for (const d of [-.32, .32]) w.rod('brass', trim, [s * 1.3, .6, .12], [s * 1.3 + d, -.4, .12], .012); w.column('brass', trim, [s * 1.3, -.58, .12], [[0, 0], [.26, .05], [.38, .18], [.34, .18], [0, .08]], 14, [1, 1, .6]) }
      w.gem('light', 0xff6a5a, [-1.3, -.3, .14], [.13, .17, .08]); w.relief('light', spark, [[0, 0], [.06, .2], [.08, .55], [0, .68], [-.08, .55], [-.06, .2]], .03, [1.3, -.45, .14])
    },
    prop(w, i) {
      const {stone, trim, dark, glow} = w.p
      if (i % 2) {      // an obelisk
        w.block('marble', stone[1], [0, .14, 0], [.95, .28, .95]); w.prism('marble', stone[2], [0, .28, 0], .36, .23, 2.2, 4); w.prism('brass', trim, [0, 2.48, 0], .235, 0, .34, 4); for (const y of [.6, 1.4, 2.2]) w.prism('brass', trim, [0, y, 0], .378 - y * .056, .374 - y * .056, .07, 4)
        for (let k = 0; k < 5; k++) w.block('light', glow, [0, .85 + k * .1 + (k > 2 ? .3 : 0), .235 - k * .01], [.14 - k % 2 * .06, .035, .02])
        return
      }
      w.block('marble', stone[1], [0, .35, 0], [.6, .7, 1.05]); w.block('brass', trim, [0, .72, 0], [.68, .07, 1.1]); w.ball('brass', dark, [0, .98, -.12], [.19, .2, .4])      // the jackal lies on his shrine
      for (const s of [-1, 1]) { w.block('brass', dark, [s * .11, .82, .32], [.1, .1, .42]); w.prism('brass', dark, [s * .09, 1.68, .18], .07, .01, .34, 4); w.gem('light', glow, [s * .07, 1.63, .4], [.025, .02, .02]) }
      w.sweep('brass', dark, [[0, 1.02, .15], [0, 1.3, .24], [0, 1.56, .24]], .14, .11, 7); w.ball('brass', dark, [0, 1.6, .28], [.13, .13, .16], .8); w.block('brass', dark, [0, 1.55, .45], [.09, .08, .22]); w.arc('brass', trim, [0, 1.3, .23], .15, .035, 0, TAU, [PI / 2 - .2, 0, 0])
    },
  },

  cerberus: {
    place: 'Underworld iron gate vault', plan: 'grand', sides: 8, floor: 'locks',
    palette: {stone: [0x2b2634, 0x453d50, 0x6d627a], trim: 0x978a98, glow: 0xb06bff, spark: 0xecd4ff, accent: 0xff7a3a, floor: [0x221d2a, 0x2b2534, 0x1b1722, 0x352e40], sky: 0xa680e0},
    pier(w, i) {
      const {stone, trim, glow, accent} = w.p
      w.block('marble', stone[0], [0, .15, 0], [1, .3, 1]); w.block('marble', stone[1], [0, 1.95, 0], [.74, 3.3, .74]); w.block('marble', stone[2], [0, 3.72, 0], [.96, .24, .96])
      for (const y of [.55, 1.5, 2.45, 3.4]) { w.block('brass', trim, [0, y, 0], [.82, .15, .82]); for (const s of [-1, 1]) w.gem('brass', 0xc3b4bd, [s * .26, y, .42], [.05, .05, .04]) }
      w.arc('light', glow, [0, 1.98, .39], .16, .02); w.rod('light', glow, [0, 1.86, .39], [0, 2.1, .39], .018); w.rod('light', i % 2 ? glow : accent, [-.09, 1.98, .39], [.09, 1.98, .39], .018); for (const s of [-1, 1]) w.prism('brass', trim, [s * .32, 3.84, .3], .09, 0, .42, 4)
    },
    span(w, h) {      // an iron lintel with spikes, a portcullis drawn up, chains across
      const {stone, trim, glow} = w.p, n = Math.round(h * 4), m = Math.round(h * 3.2), iron = [0x9c90a2, 0x776d80]
      w.block('marble', stone[1], [0, 4.55, 0], [h * 2 + .2, .5, .7]); for (const y of [4.32, 4.78]) w.block('brass', trim, [0, y, 0], [h * 2 + .2, .09, .78]); for (let k = 0; k < n; k++) w.prism('brass', trim, [-h + (k + .5) * h * 2 / n, 4.8, .2], .06, 0, .4, 4)
      w.chain(iron[0], [-h + .3, 4.25, .1], [h - .3, 4.25, .1], .8, .1); w.chain(iron[1], [-h + .3, 4.25, -.12], [h * .1, 4.3, -.12], .55, .085); w.chain(iron[1], [h * .1, 4.3, -.12], [h - .3, 4.25, -.12], .55, .085)
      for (let k = 0; k < m; k++) { const x = -h + .4 + (k + .5) * (h * 2 - .8) / m, y = 3.72 + k % 2 * .1; w.rod('brass', stone[2], [x, 4.3, -.28], [x, y, -.28], .035); w.gem('brass', trim, [x, y - .06, -.28], [.055, .13, .055]) }
      w.gem('light', glow, [0, 4.55, .37], [.09, .15, .03])
    },
    crown(w) {      // three heads over one lock
      const {stone, trim, glow, spark, accent} = w.p
      w.arc('brass', trim, [0, -.45, 0], 1.45, .13); w.arc('light', glow, [0, -.45, .1], 1.22, .025); ring(8, a => w.block('brass', trim, [cos(a) * 1.45, -.45 + sin(a) * 1.45, .1], [.24, .24, .16], [0, 0, a]))
      w.relief('brass', stone[2], [[-.62, -.55], [.62, -.55], [.7, .5], [-.7, .5]], .2, [0, -.75, 0]); w.arc('brass', trim, [0, -.22, .08], .42, .09, 0, PI); disc(w, spark, [0, -.72, .22], .13, 16); w.relief('light', spark, [[-.1, -.38], [.1, -.38], [.05, 0], [-.05, 0]], .02, [0, -.74, .22])
      for (const s of [-1, 0, 1]) w.at({x: s * 1.05, y: 1.35 - Math.abs(s) * .22, z: .1, roll: -s * .28}, () => {
        w.relief('brass', stone[2], [[-.32, .1], [-.36, .62], [-.16, .4], [.16, .4], [.36, .62], [.32, .1], [.15, -.42], [-.15, -.42]], .22); w.relief('brass', stone[1], [[-.12, -.1], [.12, -.1], [.14, -.38], [-.14, -.38]], .16, [0, 0, .2])
        for (const d of [-1, 1]) { w.gem('light', s ? glow : accent, [d * .15, .13, .25], [.075, .045, .03], d * -.4); w.prism('light', 0xf4ecf4, [d * .09, -.52, .3], 0, .035, .15, 4) }
      })
    },
    prop(w, i) {
      const {stone, trim, glow, accent, spark} = w.p
      if (i % 2) {      // one stand, three fires
        ring(3, (a, k) => { const x = cos(a) * .32, z = sin(a) * .32, y = k ? 1.42 : 1.72; w.rod('brass', trim, [cos(a) * .48, 0, sin(a) * .48], [cos(a) * .14, 1.2, sin(a) * .14], .045); w.rod('brass', trim, [0, 1.15, 0], [x, y + .03, z], .04); w.column('brass', stone[2], [x, y, z], [[0, 0], [.16, .05], [.2, .2], [.16, .2]], 10); w.flame([x, y + .12, z], .34, [glow, spark, accent]) })
        return
      }
      w.block('brass', stone[1], [0, .5, 0], [1, 1, .76]); for (const x of [-.36, .36]) w.block('brass', trim, [x, .5, 0], [.12, 1.05, .82]); w.block('brass', trim, [0, 1.02, 0], [1.06, .1, .84]); w.chain(0x9c90a2, [-.48, 1.12, .28], [.48, 1.12, -.2], -.1, .09)      // the strongbox
      w.at({y: .55, z: .42}, () => { w.block('brass', 0xb39a72, [0, 0, 0], [.34, .3, .1]); w.arc('brass', trim, [0, .15, 0], .12, .035, 0, PI); w.block('light', spark, [0, -.02, .06], [.04, .12, .01]) })
    },
    extra(w) { for (const s of [-1, 1]) w.chain(0x8b7f92, [s * 4.6, 6.6, -3.4], [s * 2.9 + .4, 6.7, -5.2], .9, .13) },
  },

  prometheus: {
    place: 'Mountain-peak mind-smith forge', plan: 'arc', sides: 9, floor: 'nodes',
    palette: {stone: [0x3a3450, 0x5a5276, 0x8d85ac], trim: 0xc58a55, glow: 0xd38bff, spark: 0xffe6b0, accent: 0xff9a3c, floor: [0x2f2a45, 0x393353, 0x272239, 0x443d62], sky: 0xb7a4ff},
    pier(w, i) {      // a crag, with a constellation of crystal nodes grown up its face
      const {stone, glow, spark, accent} = w.p, roll = dice(53 + i * 3), n = w.full(7, 5)
      for (let k = 0; k < 6; k++) w.rock('marble', stone[(k + i) % 3], [(roll() - .5) * .14, .34 + k * .66, (roll() - .5) * .12], [.45 - k * .035, .5, .42 - k * .03], k + i * 7)
      w.block('marble', stone[2], [0, 3.76, 0], [.7, .18, .6], .15)
      for (let k = 0, last = null; k < n; k++) { const p = [(roll() - .5) * .46, .5 + k * 3 / n, .5 - k * .02]; w.gem('light', k % 3 ? glow : k % 2 ? accent : spark, p, [.055, .075, .05]); if (last) w.rod('light', 0x8a5fd0, last, p, .012); last = p }
    },
    span(w, h, i) {      // three layers of nodes, each joined to the next
      const {stone, trim, glow, spark, accent} = w.p, layers = [3, 4, 3], at = (l, k) => [(l - 1) * h * .72, 3.95 + (k + .5) / layers[l] * 1.35, 0]
      for (let l = 0; l < 2; l++) for (let a = 0; a < layers[l]; a++) for (let b = 0; b < layers[l + 1]; b++) { const strong = (a + b + i) % 3 === 0; if (!w.lean || (a + b + i) % 2) w.rod('light', strong ? accent : 0x6a4fae, at(l, a), at(l + 1, b), strong ? .014 : .009) }
      layers.forEach((n, l) => { for (let k = 0; k < n; k++) w.gem('light', (k + l + i) % 3 ? glow : spark, at(l, k), [.09, .11, .09]) })
      w.ribbon('marble', [stone[1], stone[0], stone[2]], [[-h, 5.4], [-h * .55, 5.72], [-h * .2, 5.5], [h * .25, 5.86], [h * .6, 5.55], [h, 5.5]], .26, .5); w.rod('brass', trim, [-h, 3.86, 0], [h, 3.86, 0], .05)
    },
    crown(w) {      // the stolen fire, and a mind about it
      const {trim, glow, spark, accent} = w.p, p = a => [cos(a) * 1.75, sin(a) * 1.75 - .1, .06]
      w.arc('brass', trim, [0, -.1, 0], 1.75, .1); ring(9, (a, i) => { w.rod('light', 0x7c55c6, p(a), p(a + TAU / 9 * (i % 2 ? 2 : 4)), .012); w.gem('light', i % 3 ? glow : spark, p(a), [.12, .15, .1]) })
      const tongue = s => [[0, -1.15], [.62, -.85], [.86, -.2], [.62, .35], [.66, .75], [.3, .5], [.12, 1.45], [-.18, .8], [-.4, 1.05], [-.62, .4], [-.84, -.25], [-.6, -.85]].map(([x, y]) => [x * s, (y + 1.1) * s - 1.1])
      w.relief('light', accent, tongue(1), .06, [0, 0, .1]); w.relief('light', 0xffc05a, tongue(.72), .05, [0, 0, .17]); w.relief('light', spark, tongue(.42), .04, [0, 0, .23])
    },
    prop(w, i) {
      const {stone, trim, glow, spark, accent} = w.p, n = w.full(13, 9)
      if (i % 2) { w.rock('marble', stone[1], [0, .3, 0], [.5, .4, .48], 2); w.rock('marble', stone[2], [.02, .75, 0], [.36, .4, .34], 5); w.column('brass', trim, [0, 1, 0], [[0, 0], [.3, .06], [.54, .34], [.47, .34], [0, .22]], 14); w.flame([0, 1.25, 0], .85, [accent, spark, glow]); return }
      const pts = Array.from({length: n}, (_, k) => { const y = 1 - 2 * (k + .5) / n, r = Math.sqrt(1 - y * y), a = k * 2.4; return [cos(a) * r * .46, 1.4 + y * .5, sin(a) * r * .46] })      // a model of a mind on its stone
      w.prism('marble', stone[1], [0, 0, 0], .5, .4, .7, 6); w.ball('light', accent, [0, 1.4, 0], .13, .7); pts.forEach((p, k) => { w.gem('light', k % 3 ? glow : spark, p, [.05, .06, .05]); for (const d of [2, 3]) w.rod('light', 0x8a5fd0, p, pts[(k + d) % n], .009) })
    },
    extra(w) {      // the peak falls away behind
      const n = w.full(13, 9)
      for (let k = 0; k < n; k++) { const a = PI + (k + .5) / n * PI; w.rock('marble', w.p.stone[k % 3], [cos(a) * 7.4 + .1, -.1 + k % 3 * .2, -1.2 + sin(a) * 6.3], [.85, .7 + (k * 5) % 4 * .35, .6], k + 11) }
    },
  },

  gaia: {
    place: 'Ancient root cavern', plan: 'arc', sides: 11, floor: 'moss',
    palette: {stone: [0x43392f, 0x6d5c45, 0x9c8a68], root: [0x563c2f, 0x7d5941], trim: 0xb59a5c, glow: 0x9cf07a, spark: 0xeaffc0, accent: 0xb98aff, moss: [0x39592f, 0x54803a, 0x7aa84c], floor: [0x37382b, 0x424432, 0x2d2f26, 0x4e4f38], sky: 0xcbe8a8},
    pier(w, i) {      // layers of the earth, held by roots
      const {stone, root, glow, moss} = w.p, r = k => .42 - sin(k * 1.3 + i) * .05
      ;[stone[0], stone[2], 0x86563c, stone[1], 0xb59a6a, stone[0], 0x7a4f3c, stone[1]].forEach((c, k) => w.prism('marble', c, [sin(k * 2 + i) * .04, k * .475, 0], r(k), r(k + 1) - .02, .475, 9, k))
      for (let k = 0; k < 4; k++) { const a = k * 1.6 + i, at = (q, t, y) => [cos(a + t) * q, y, sin(a + t) * q]; w.sweep('bark', root[k % 2], [at(.55, 0, .02), at(.48, .1, .3), at(.42, .7, 1.3), at(.4, 1, 2.4), at(.42, 1.7, 3.7)], .07, .045, 14, 5) }
      line(w, 'light', glow, [[-.1, .5, .45], [-.1, 1.1, .45], [.08, 1.25, .45], [.08, 1.9, .45], [-.04, 2.05, .45], [-.04, 2.6, .45]], .014); w.gem('light', glow, [-.04, 2.65, .45], [.04, .04, .03]); w.puffs('leaf', moss, [0, 3.86, 0], [.42, .16, .4], 5, i + 1)
    },
    span(w, h, i) {
      const {root, moss, glow, stone, spark} = w.p, roll = dice(i + 5)
      for (let k = 0; k < 3; k++) w.sweep('bark', root[k % 2], Array.from({length: 9}, (_, j) => { const a = PI * (1 - j / 8); return [cos(a) * (h + .05), 3.75 + sin(a) * (1.05 + k * .13) + sin(j * 2.1 + k * 2) * .07, cos(j * 1.8 + k * 2.1) * .16] }), .12 - k * .02, .09, 20, 6)
      for (let k = 0; k < 7; k++) { const x = (k / 6 - .5) * h * 1.7, y = 3.75 + Math.sqrt(1 - (x / h) ** 2) * 1.05, l = .25 + roll() * .5; w.sweep('bark', root[1], [[x, y, 0], [x + .04, y - l * .5, .03], [x - .02, y - l, 0]], .025, .008, 5, 4); if (k % 2) w.gem('light', k % 4 === 1 ? glow : spark, [x - .02, y - l - .03, 0], [.03, .055, .03]) }
      w.puffs('leaf', moss, [0, 5.2, 0], [h * .95, .22, .34], 11, i + 21); w.rock('marble', stone[1], [h * .3, 5.42, -.1], [h * .5, .22, .3], i)
    },
    crown(w) {      // the world in a ring of roots
      const {root, moss, glow, spark} = w.p, p = (a, r, z = .06) => [cos(a) * r, sin(a) * r, z]
      for (let k = 0; k < 4; k++) w.sweep('bark', root[k % 2], Array.from({length: 17}, (_, j) => { const a = j / 16 * TAU, t = a * 5 + k * 1.6; return p(a, 1.65 + sin(t) * .14, cos(t) * .12) }), .1, .1, 44, 5)
      disc(w, 0x2c4a3a, [0, 0, -.1], 1.45); w.ball('marble', 0x3f7f8a, [0, 0, -.1], [1, 1, .3], 1.4); for (const [x, y, sx, sy, k] of [[-.35, .35, .42, .28, 1], [-.1, -.3, .2, .4, 1], [.45, .2, .28, .36, 2], [.4, -.45, .22, .16, 2]]) w.ball('leaf', moss[k], [x, y, .1], [sx, sy, .12], .8)
      ring(8, (a, i) => { line(w, 'light', i % 2 ? glow : spark, [p(a, 1.05), p(a, 1.28), p(a + .16, 1.42)], .016); w.gem('light', glow, p(a + .16, 1.45, .08), [.045, .045, .03]) })
      ring(11, (a, i) => w.at({x: cos(a) * 1.85, y: sin(a) * 1.85, z: .1, roll: a - PI / 2 + .3}, () => w.relief('leaf', moss[i % 3], [[0, 0], [.13, .16], [0, .42], [-.13, .16]], .03)))
    },
    prop(w, i) {
      const {stone, moss, glow, spark, accent, root} = w.p
      if (i % 2) {      // mushrooms
        w.rock('marble', stone[1], [0, .28, 0], [.5, .4, .46], 3); w.puffs('leaf', moss, [0, .6, 0], [.38, .14, .34], 6, 3)
        for (const [x, z, h, r] of [[-.1, .05, 1.15, .32], [.24, .16, .68, .2], [-.34, .2, .5, .16], [.12, -.22, .85, .22]]) { w.sweep('marble', 0xe4d8bc, [[x, .5, z], [x + .03, .5 + h * .5, z], [x, .5 + h, z]], .055, .04, 5, 5); w.column('leaf', accent, [x, .5 + h, z], [[r * .3, -.02], [r, -.05], [r * .85, .09], [r * .4, .18], [0, .2]], 12); w.arc('light', glow, [x, .47 + h, z], r * .8, .016, 0, TAU, flat) }
        return
      }
      ;[stone[0], 0x86563c, stone[2], stone[1]].forEach((c, k) => w.prism('marble', c, [0, k * .3, 0], .5 - k * .05, .47 - k * .05, .3, 9, k * .4)); w.puffs('leaf', moss, [0, 1.25, 0], [.36, .14, .34], 6, 7); line(w, 'light', glow, [[-.2, .1, .5], [-.2, .5, .46], [.05, .65, .42], [.05, 1.1, .36]], .016)      // a seedling on cut earth
      w.sweep('bark', root[1], [[0, 1.2, 0], [.08, 1.7, 0], [-.05, 2.15, .02]], .07, .03, 8, 5); w.gem('light', spark, [-.05, 2.26, .02], [.06, .1, .06]); for (let k = 0; k < 6; k++) { const a = k * 2.4; w.at({x: cos(a) * .1, y: 1.75 + k * .09, z: sin(a) * .1, turn: -a}, () => w.relief('leaf', moss[2], [[0, 0], [.14, .1], [.4, .08], [.16, -.08]], .02)) }
    },
    extra(w) {      // great roots come in through the roof
      const {root, moss} = w.p
      for (const [x, r] of [[-5.6, .2], [-1.4, .16], [2.6, .18], [5.8, .2]]) w.sweep('bark', root[0], [[x, 5.2, -4.6], [x * .8, 6.2, -4.2], [x * .45 + .4, 6.75, -4.4]], r, .07, 12, 6)
      w.puffs('leaf', moss, [.7, 6.85, -4.8], [4.2, .3, .6], 18, 31)
    },
  },

  atlas: {
    place: 'Titanium observatory', plan: 'nave', sides: 16, floor: 'orbits',
    palette: {stone: [0x4a4f64, 0x767c94, 0xb3bbcf], trim: 0xc99462, glow: 0xb58cff, spark: 0xf0e8ff, accent: 0x7fd4ff, floor: [0x2f3246, 0x383c52, 0x272a3b, 0x444961], sky: 0xc4ccff},
    pier(w, i) {
      const {stone, trim, glow, accent} = w.p
      w.rock('marble', 0x4c4048, [0, .1, 0], [.54, .24, .52], i + 1); w.prism('brass', stone[0], [0, .2, 0], .46, .38, .32, 12); w.column('brass', stone[1], [0, 0, 0], [[.27, .5], [.27, 3.35]], 12); ring(w.full(10, 8), a => w.at({turn: a}, () => w.block('brass', stone[2], [0, 1.95, .29], [.05, 2.85, .09])))
      for (const y of [.62, 1.55, 2.48, 3.35]) w.arc('brass', trim, [0, y, 0], .345, .035, 0, TAU, flat); w.arc('light', i % 2 ? glow : accent, [0, 2, 0], .345, .016, 0, TAU, flat); w.prism('brass', stone[1], [0, 3.42, 0], .32, .5, .28, 12); w.prism('brass', stone[2], [0, 3.7, 0], .52, .52, .12, 12)
    },
    span(w, h) {      // the ribs of the sphere he carries
      const {stone, trim, glow, accent} = w.p, n = w.full(14, 9), top = Math.min(1.5, h * .85)
      for (const [k, z] of [[0, .26], [1, 0], [2, -.26]]) w.ribbon('brass', stone[2 - k % 2], arch('round', h, 3.84, top, n), .1, .1, z); w.ribbon('brass', trim, arch('round', h + .12, 3.84, top + .14, n), .05, .66)
      for (let k = 1; k < 8; k++) { const a = PI * k / 8, x = cos(a) * (h + .05), y = 3.84 + sin(a) * (top + .05); w.rod('brass', stone[1], [x, y, -.3], [x, y, .3], .035); w.gem('light', k % 2 ? glow : accent, [x, y, .34], [.04, .04, .025]) }
    },
    crown(w) {      // the heavens in their rings
      const {stone, trim, glow, spark, accent} = w.p
      w.ball('marble', 0x4a4a86, [0, .2, 0], [1.05, 1.05, .34], 1.5); for (let k = -2; k <= 2; k++) w.arc('brass', stone[2], [0, .2 + k * .36, 0], Math.sqrt(1.18 ** 2 - (k * .36) ** 2), .022, 0, TAU, [PI / 2 - .25, 0, 0])
      for (const x of [-.95, -.5, .5, .95]) w.sweep('brass', stone[2], Array.from({length: 9}, (_, k) => { const a = -PI / 2 + k / 8 * PI; return [x * cos(a) * 1.18, .2 + sin(a) * 1.18, .4] }), .024, .024, 14, 4)
      w.arc('brass', trim, [0, .2, 0], 1.95, .1); w.arc('brass', stone[1], [0, .2, 0], 1.7, .05, 0, TAU, [.3, .25, 0]); w.arc('light', glow, [0, .2, 0], 1.45, .022, 0, TAU, [.4, -.35, 0])
      ring(12, (a, i) => w.gem('light', i % 3 ? accent : spark, [cos(a) * 1.95, .2 + sin(a) * 1.95, .1], [.06, .08, .05])); for (const s of [-1, 1]) w.sweep('brass', trim, [[s * .15, -2.1, .05], [s * .85, -1.75, .05], [s * 1.2, -1.2, .05]], .17, .1, 9)
    },
    prop(w, i) {
      const {stone, trim, glow, accent, spark} = w.p
      if (i % 2) { w.rock('marble', 0x584a50, [0, .3, 0], [.54, .42, .5], 9); w.rock('marble', 0x6c5b5e, [.05, .72, 0], [.4, .3, .38], 4); w.crystal('light', glow, [0, .9, 0], [.02, .85, 0], .13); w.crystal('light', accent, [.16, .8, .1], [.18, .5, .06], .08); return }
      w.prism('brass', stone[1], [0, 0, 0], .5, .42, .18, 8); w.prism('brass', stone[0], [0, .18, 0], .2, .16, .75, 8); w.arc('brass', trim, [0, 1.5, 0], .56, .035); w.arc('brass', stone[2], [0, 1.5, 0], .52, .03, 0, TAU, [PI / 2, .2, 0]); w.arc('brass', stone[2], [0, 1.5, 0], .48, .022, 0, TAU, [.5, .9, 0]); w.ball('marble', 0x5a5aa0, [0, 1.5, 0], .3); w.gem('light', spark, [.42, 1.8, .06], [.05, .06, .05])
    },
  },
}

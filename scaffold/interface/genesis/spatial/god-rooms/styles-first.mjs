// How each god builds: the first twelve. One vocabulary a god, used at both scales: by his Home Room (rooms.mjs) and by
// his realm in the World Tree (client/src/world/realms). Everything stands at the origin of its own place and faces +z:
//   pier(w, i)      a support, 3.85 high, its foot within .55 of the origin
//   span(w, h, i)   what joins two piers that stand at x = -h and x = h; h is about .9 to 2.5
//   crown(w)        the great emblem, hung about the origin, some two units in radius, flat against its wall
//   prop(w, i)      a thing on the floor, within .65 of the origin and below 3 high
//   extra(w)        only for the Home Room, in the room's own coordinates
// palette: stone dark to light, trim (metal), glow and spark (light), accent (light of the second colour).
// w.solid(i) says whether the bay may be closed: nobody walks through it.
import {arch, dice, ring, disc, line, boxes} from './workshop.mjs'

const TAU = Math.PI * 2, {sin, cos, PI} = Math, flat = [PI / 2, 0, 0]
const base = w => w.column('marble', w.p.stone[1], [0, 0, 0], [[0, 0], [.42, 0], [.42, .16], [.36, .2], [.35, .34], [.29, .4]], 16)
function books(w, x0, x1, y, z, seed) {
  const roll = dice(seed)
  for (let x = x0; x < x1 - .06;) {
    const t = (.06 + roll() * .07) * (w.lean ? 1.7 : 1), h = .3 + roll() * .16, gilt = roll() < .12
    w.block(gilt ? 'light' : 'bark', gilt ? w.p.trim : w.p.books[Math.floor(roll() * w.p.books.length)], [x + t / 2, y + h / 2, z], [t * .88, h, .2], [0, 0, roll() < .15 ? .12 : 0])
    x += t
  }
}
/** Seats cut in a half circle behind the piers, with a gap where the guides go out on the left. */
function benches(w) {
  for (let k = 0; k < 3; k++) {
    const r = 6.35 + k * .55, y = .3 + k * .36, n = w.full(26, 17), l = PI * r / n * .96
    for (let i = 0; i < n; i++) {
      const a = PI + (i + .5) / n * PI, x = .1 + cos(a) * r, z = -1.2 + sin(a) * r * .92
      if (x > -4.9 || z < -3.9) w.block('marble', w.p.stone[(i + k) % 2 + 1], [x, y / 2 - .1, z], [l, y + .2, .56], -a - PI / 2)
    }
  }
}

export const FIRST = {
  poseidon: {
    place: 'Sunken coral colonnade', plan: 'arc', sides: 64, floor: 'waves',
    palette: {stone: [0x1f4454, 0x2f6572, 0x5d9a9c], trim: 0xb99a62, glow: 0x6fe6d8, spark: 0xd6fff2, accent: 0xff8f86, floor: [0x17394a, 0x1d4656, 0x153243, 0x22505c], sky: 0x8fd8ff},
    pier(w, i) {
      const {stone, trim, accent, glow} = w.p
      base(w)
      w.column('marble', stone[1], [0, 0, 0], [[.27, .38], [.24, .8], [.25, 1.6], [.21, 2.6], [.2, 3.3], [.3, 3.5]], 14)
      for (const k of [0, 1]) w.sweep(k ? 'marble' : 'brass', k ? accent : trim, Array.from({length: 13}, (_, j) => { const a = j * .85 + k * PI + i; return [cos(a) * .27, .4 + j * .235, sin(a) * .27] }), .055, .03, 30, 5)
      ring(7, a => w.relief('marble', stone[2], [[-.05, 0], [.05, 0], [.13, .3], [0, .4], [-.13, .3]], .05, [sin(a) * .24, 3.44, cos(a) * .24], [.38, a, 0]))
      ring(5, (a, k) => w.gem('light', k % 2 ? glow : accent, [cos(a) * .36, .42 + k * .07, sin(a) * .36], [.05, .09, .05], .3))
    },
    span(w, h, i) {
      const {stone, glow, trim} = w.p, m = w.full(15, 11)
      w.ribbon('leaf', [stone[1], 0x4fb3ac, stone[2], 0x3c8f95], arch('round', h, 3.85, .95, m), .24, .3)
      w.ribbon('brass', trim, arch('round', h - .03, 3.82, .93, m), .05, .38)
      // A breaking wave runs along the cornice.
      const n = Math.max(3, Math.round(h * 2.6)), s = h * 2 / n
      w.block('marble', stone[0], [0, 5.12, 0], [h * 2 + .06, .16, .4])
      for (let k = 0; k < n; k++) w.sweep('marble', stone[2], [[0, 0], [.42, .1], [.66, .34], [.46, .52], [.27, .4], [.4, .29]].map(([u, v]) => [-h + (k + u * 1.3) * s, 5.22 + v * .85, .06]), .085, .03, 12, 5)
      for (let k = 0; k < 5; k++) {
        const x = (k - 2) / 2.6 * h, y = 3.85 + .95 * Math.sqrt(1 - (x / h) ** 2), l = .22 + (k * 7 + i * 3) % 5 * .09
        w.rod('brass', trim, [x, y, 0], [x, y - l, 0], .012); w.gem('light', glow, [x, y - l - .06, 0], [.045, .1, .045])
      }
    },
    crown(w) {      // the great scallop and its pearl
      const {stone, trim, glow, spark} = w.p, step = (PI + .5) / 10
      for (let i = 0; i < 11; i++) {
        const a = -.25 + i * step, b = a + step / 2, c = a - step / 2, r = 1.95 + sin(a) * .15, at = (q, u) => [cos(u) * q, sin(u) * q - .8]
        w.relief('marble', i % 2 ? stone[2] : 0xe7b7a8, [at(.2, c), at(r * .94, c), at(r * 1.03, a), at(r * .94, b), at(.2, b)], .1 + i % 2 * .05, [0, 0, -.1])
        w.rod('light', glow, [...at(.35, a), .06], [...at(r * .9, a), .06], .018)
        w.gem('light', spark, [...at(r * 1.09, a), .02], [.05, .07, .04])
      }
      w.ball('light', spark, [0, -.72, .16], .24); w.arc('brass', trim, [0, -.72, .1], .32, .05)
    },
    prop(w, i) {
      const {stone, accent, glow, spark} = w.p
      if (i % 2) {      // a tidal basin
        w.column('marble', stone[2], [0, 0, 0], [[0, .02], [.34, .02], [.3, .2], [.2, .42], [.24, .7], [.52, .92], [.6, 1.02], [.54, 1.05], [.46, .95], [0, .9]], 20)
        w.column('light', glow, [0, .99, 0], [[.49, 0], [0, .012]], 20); w.arc('light', spark, [0, 1.01, 0], .26, .012, 0, TAU, flat)
        return
      }
      w.rock('marble', stone[0], [0, .14, 0], [.5, .24, .46], 3)
      const grow = ([x, y, z], a, l, r, d) => {
        const e = [x + cos(a) * l * .5, y + l, z + sin(a) * l * .35]
        w.sweep('bark', d % 2 ? accent : 0xd9606f, [[x, y, z], [x + cos(a) * l * .36, y + l * .4, z + sin(a) * l * .25], e], r, r * .6, 6, 5)
        if (d < 2) for (const k of [-1, 1]) grow(e, a + k * (1.1 + d * .4), l * .68, r * .62, d + 1)
        else w.ball('light', 0xffc2b4, e, r * 1.5, .6)
      }
      for (const a of w.lean ? [.3, 2.6] : [.3, 2.4, 4.3]) grow([0, .2, 0], a, .8, .085, 0)
    },
  },

  daedalus: {
    place: "Inventor's labyrinth workshop", plan: 'arc', sides: 8, floor: 'maze',
    palette: {stone: [0x4a3428, 0x74503a, 0xa97e58], trim: 0xd59a4e, glow: 0xffc26a, spark: 0xfff0c4, accent: 0x8fd0e8, floor: [0x3b2b26, 0x453128, 0x33252a, 0x4d382c], sky: 0xffcf9a},
    pier(w, i) {
      const {stone, trim, glow} = w.p, q = .2, at = .95 + i % 3 * .65
      w.block('marble', stone[0], [0, .12, 0], [.76, .24, .76]); w.block('bark', stone[2], [0, 3.74, 0], [.8, .16, .6])
      for (const x of [-q, q]) for (const z of [-q, q]) w.block('bark', stone[1], [x, 2, z], [.1, 3.6, .1])
      for (let k = 0; k < 5; k++) {
        const y = .35 + k * .66
        for (const z of [-q, q]) { w.rod('bark', stone[2], [-q, y, z], [q, y + .6, z], .03); w.rod('bark', stone[1], [q, y, z], [-q, y + .6, z], .03) }
        w.block('brass', trim, [0, y, 0], [.55, .05, .55])
      }
      w.gear('brass', trim, [0, at, .3], .27, 10, .08); w.gem('light', glow, [0, at, .37], [.06, .06, .04])
    },
    span(w, h, i) {
      const {stone, trim, accent} = w.p, r = h * .82, n = w.full(18, 9)
      for (const s of [-1, 1]) {      // two cantilevers that do not quite meet
        boxes(w, 'bark', stone[1], [[[s * h * .53, 4.02, 0], [h * .92, .16, .26]], [[s * h * .42, 4.42, 0], [h * .68 + .3, .13, .2]]])
        w.rod('bark', stone[2], [s * h, 3.1, .1], [s * h * .35, 3.95, .1], .055); w.rod('brass', trim, [s * h, 5.2, .1], [s * h * .12, 4.1, .1], .025); w.gem('brass', trim, [s * h * .08, 4.02, 0], [.07, .1, .07])
      }
      w.arc('brass', trim, [0, 3.95, .08], r, .035, 0, PI)      // the draughtsman's half circle, with its degrees
      for (let k = 0; k <= n; k++) { const a = k / n * PI, q = r * (k % 3 ? .92 : .84); w.rod('brass', k % 3 ? stone[2] : accent, [cos(a) * q, 3.95 + sin(a) * q, .08], [cos(a) * r, 3.95 + sin(a) * r, .08], .013) }
      w.block('bark', stone[0], [0, 5.35, 0], [h * 2 + .3, .2, .34])
      if (i % 2) { w.rod('brass', trim, [0, 5.3, .05], [0, 4.62, .05], .015); w.gem('brass', stone[2], [0, 4.5, .05], [.08, .2, .08]) }
    },
    crown(w) {
      const {stone, trim, glow, accent} = w.p
      w.gear('brass', trim, [-.35, .1, 0], 1.35, 26, .16, 7); w.gear('brass', stone[2], [1.42, .92, .05], .72, 14, .14, 5); w.gear('brass', 0xb87443, [1.2, -.78, .08], .58, 11, .14, 5); w.gear('brass', stone[2], [-1.55, -.98, .06], .5, 10, .12, 4)
      w.arc('light', accent, [-.35, .1, .12], .72, .02); disc(w, glow, [-.35, .1, .13], .17)
      for (const s of [-1, 1]) w.wing('brass', [stone[2], trim], [-.35 + s * .35, 1.5, .05], s, 1.15, 6)
    },
    prop(w, i) {
      const {stone, trim, accent} = w.p
      if (i % 2) {      // the tilted drawing board
        for (const s of [-1, 1]) { w.rod('bark', stone[1], [s * .42, 0, .25], [s * .34, 1.5, -.15], .045); w.rod('bark', stone[1], [s * .42, 0, -.38], [s * .36, 1.1, 0], .04) }
        w.at({y: 1.3, lean: -.62}, () => {
          w.block('bark', stone[2], [0, 0, 0], [1.1, .82, .06]); w.block('marble', 0x35537a, [0, 0, .04], [.94, .66, .02]); w.arc('light', accent, [-.1, 0, .06], .2, .01)
          w.rod('light', accent, [-.4, -.22, .06], [.4, .24, .06], .008); w.rod('light', accent, [-.4, .2, .06], [.36, .2, .06], .008)
        })
        return
      }
      w.block('bark', stone[1], [0, .72, 0], [1.05, .1, .7]); for (const x of [-.44, .44]) for (const z of [-.27, .27]) w.block('bark', stone[1], [x, .35, z], [.09, .7, .09])
      w.at({y: .8, x: -.1}, () => { w.gear('brass', trim, [0, .38, 0], .38, 12, .1); w.gear('brass', stone[2], [.4, .2, .1], .2, 8, .08, 4) })
      w.block('brass', stone[2], [-.42, .86, .15], [.16, .18, .16]); w.flame([-.42, .94, .15], .2)
    },
  },

  hermes: {
    place: 'Crossroads shrine', plan: 'grand', sides: 64, floor: 'cross',
    palette: {stone: [0x5a4a4e, 0x8a7466, 0xc4ab8c], trim: 0xe0b063, glow: 0xffd98a, spark: 0xffffff, accent: 0xaf9ffa, floor: [0x4a3d4a, 0x564752, 0x413646, 0x614f55], sky: 0xd9c4ff},
    pier(w, i) {      // a herm: a squared milestone that narrows to the foot, winged at the shoulder
      const {stone, trim, glow, accent} = w.p
      w.block('marble', stone[0], [0, .1, 0], [.86, .2, .86]); w.block('marble', stone[1], [0, .27, 0], [.68, .16, .68])
      w.prism('marble', stone[1], [0, .34, 0], .31, .4, 2.65, 4); w.block('brass', trim, [0, 3.02, 0], [.66, .09, .66]); w.prism('marble', stone[2], [0, 3.05, 0], .33, .4, .7, 4)
      for (const s of [-1, 1]) w.wing('marble', [stone[2], 0xeee0c8], [s * .27, 2.65, .06], s, .62, 6)
      for (let k = 0; k <= i % 4; k++) w.block('light', glow, [(k - i % 4 / 2) * .1, 1.9, .3], [.03, .24, .02])
      w.gem('light', accent, [0, 1.35, .28], [.07, .12, .03]); w.block('marble', stone[0], [0, 3.78, 0], [.84, .14, .84])
    },
    span(w, h) {
      const {stone, trim, spark, glow} = w.p, n = Math.round(h * 3)
      w.block('marble', stone[1], [0, 4.05, 0], [h * 2 + .84, .34, .6]); w.block('marble', stone[2], [0, 4.29, 0], [h * 2 + 1, .13, .76]); w.block('brass', trim, [0, 3.93, .31], [h * 2 + .5, .035, .03])
      for (let k = 0; k < n; k++) {      // the road of stars hangs under the lintel
        const x = (k + .5) / n * h * 1.7 - h * .85, y = 3.62 - ((k * 5) % 4) * .17, c = k % 3 ? glow : spark
        w.rod('brass', trim, [x, 3.9, 0], [x, y, 0], .009); w.gem('light', c, [x, y, 0], [.05, .1, .05]); w.gem('light', c, [x, y, 0], [.09, .035, .035])
      }
    },
    crown(w) {
      const {stone, trim, glow, spark} = w.p
      for (const s of [-1, 1]) w.wing('brass', [trim, stone[2], 0xf4e6cc], [s * .5, .35, 0], s, 1.75, 10)
      w.arc('brass', trim, [0, .1, .1], .74, .09); disc(w, 0x5b4fae, [0, .1, .06], .68)
      ring(8, (a, i) => { const r = i % 2 ? .36 : .62; w.rod('light', i % 2 ? glow : spark, [cos(a) * .1, .1 + sin(a) * .1, .12], [cos(a) * r, .1 + sin(a) * r, .12], .028) })
      for (const s of [-1, 1]) w.sweep('brass', stone[2], Array.from({length: 12}, (_, k) => [s * sin(k * .75) * (.12 + k * .012), -1.75 + k * .125, .1 + s * cos(k * .75) * .07]), .035, .06, 24, 5)
      w.rod('brass', trim, [0, -1.95, .1], [0, -.6, .1], .05)
    },
    prop(w, i) {
      const {stone, trim, glow} = w.p
      w.rock('marble', stone[0], [0, .1, 0], [.5, .2, .44], 5 + i)
      if (i % 2) {
        w.prism('marble', stone[2], [0, .1, 0], .36, .27, 1.25, 4); w.ball('marble', stone[2], [0, 1.5, 0], .21); for (const s of [-1, 1]) w.wing('brass', [trim], [s * .14, 1.5, 0], s, .42, 5)
        w.block('light', glow, [0, .9, .24], [.18, .03, .02]); w.block('light', glow, [0, .78, .25], [.1, .03, .02])
        return
      }
      w.rod('bark', stone[1], [0, 0, 0], [0, 2.75, 0], .065); w.gem('light', glow, [0, 2.88, 0], [.08, .14, .08])
      for (const [y, turn, s] of [[2.45, .25, 1], [2.05, -.5, -1], [1.65, .7, 1]]) w.at({y, turn}, () => {
        const board = [[-.12, -.12], [.4, -.12], [.58, 0], [.4, .12], [-.12, .12]].map(([u, v]) => [u * s, v])
        w.relief('bark', stone[2], board, .06, [0, 0, .05]); w.block('brass', trim, [.16 * s, 0, .13], [.34, .03, .02])
      })
    },
  },

  athena: {
    place: 'Strategy temple', plan: 'row', sides: 4, floor: 'checker',
    palette: {stone: [0x5b5f86, 0x8b90b4, 0xc9cde2], trim: 0xd8bb74, glow: 0xb9c6ff, spark: 0xffffff, accent: 0xffd98f, floor: [0x343861, 0x6a6f98], sky: 0xcdd6ff},
    pier(w) {      // Doric: no base, a shaft that swells, and flutes
      const {stone, trim} = w.p
      w.block('marble', stone[0], [0, .06, 0], [.98, .12, .98]); w.block('marble', stone[1], [0, .17, 0], [.84, .1, .84])
      w.column('marble', stone[2], [0, 0, 0], [[.36, .2], [.355, 1.2], [.32, 2.4], [.27, 3.3], [.28, 3.36], [.28, 3.4], [.4, 3.58], [.41, 3.64]], w.full(20, 12))
      ring(w.full(14, 9), a => w.rod('marble', stone[0], [cos(a) * .358, .24, sin(a) * .358], [cos(a) * .272, 3.28, sin(a) * .272], .021))
      w.block('marble', stone[2], [0, 3.74, 0], [.86, .2, .86]); w.arc('brass', trim, [0, 3.34, 0], .285, .018, 0, TAU, flat)
    },
    span(w, h, i) {
      const {stone, trim, accent, glow} = w.p, n = Math.max(3, Math.round(h * 2.2)), s = h * 2 / n, q = .15
      boxes(w, 'marble', stone[1], [[[0, 4, 0], [h * 2 + .02, .32, .62]], [[0, 4.46, -.04], [h * 2 + .02, .5, .5]]]); w.block('marble', stone[2], [0, 4.79, 0], [h * 2 + .02, .14, .84])
      for (let k = 0; k < n; k++) {      // three upright bars, then a panel with one figure of the loom's pattern
        const x = -h + (k + .5) * s, path = (...p) => p.map(([u, v]) => [x + u, 4.46 + v, .24])
        for (const d of [-.075, 0, .075]) w.block('marble', stone[2], [x - s * .5 + d, 4.46, .235], [.045, .44, .06])
        if ((k + i) % 2) line(w, 'brass', trim, path([-q, 0], [0, q], [q, 0], [0, -q], [-q, 0]), .018)
        else line(w, 'light', accent, path([-q, -.12], [-q, .12], [q, .12], [q, -.08], [-.04, -.08], [-.04, .02]), .016)
      }
      w.block('light', glow, [0, 4.19, .3], [h * 2, .018, .02])
    },
    crown(w) {      // a pediment with the owl in it, and a round loom under it
      const {stone, trim, accent, glow} = w.p
      w.relief('marble', stone[0], [[-2.5, -.2], [2.5, -.2], [0, 1.35]], .12, [0, .4, -.1])
      w.ribbon('marble', [stone[2]], [[-2.65, .15], [0, 1.78], [2.65, .15]], .16, .42); w.block('marble', stone[2], [0, .14, 0], [5.3, .16, .42])
      w.at({y: .78, z: .1, s: .62}, () => {
        w.ball('marble', stone[2], [0, -.1, 0], [.42, .6, .22]); w.ball('marble', stone[2], [0, .5, .02], [.4, .34, .24]); w.gem('brass', trim, [0, .38, .28], [.06, .12, .06])
        for (const s of [-1, 1]) { w.arc('brass', trim, [s * .17, .52, .24], .13, .035); disc(w, accent, [s * .17, .52, .25], .1, 16); w.wing('marble', [stone[1], stone[2]], [s * .26, .22, .02], s, 1.35, 7); w.prism('marble', stone[2], [s * .27, .7, 0], .1, 0, .26, 4) }
      })
      w.arc('light', glow, [0, -1, 0], 1.02, .02); w.arc('brass', trim, [0, -1, 0], 1.12, .045)
      ring(6, a => w.rod('brass', stone[2], [cos(a) * .2, -1 + sin(a) * .2, 0], [cos(a) * 1.1, -1 + sin(a) * 1.1, 0], .02))
    },
    prop(w, i) {
      const {stone, trim, accent} = w.p, wood = [0x6b4a43, 0x8a6252]
      if (i % 2) {      // the workflow loom
        for (const s of [-1, 1]) { w.rod('bark', wood[0], [s * .5, 0, 0], [s * .46, 2.2, 0], .05); w.block('bark', wood[0], [s * .5, .05, 0], [.12, .1, .6]) }
        w.rod('bark', wood[1], [-.58, 2.1, 0], [.58, 2.1, 0], .055); w.rod('bark', wood[1], [-.54, .5, 0], [.54, .5, 0], .045)
        for (let k = 0; k < 11; k++) { const x = -.4 + k * .08; w.rod('light', k % 3 ? 0x8d97d8 : accent, [x, .5, .03], [x, 2.08, .03], .008); if (k % 2) w.gem('marble', stone[1], [x, .34, .03], [.035, .08, .035]) }
        for (const [y, t] of [[1.75, trim], [1.6, 0x7c86c8], [1.45, trim]]) w.block('brass', t, [0, y, .04], [.84, .08, .03])
        return
      }
      w.column('marble', stone[2], [0, 0, 0], [[0, 0], [.4, 0], [.4, .12], [.26, .2], [.22, 1.3], [.36, 1.42], [.36, 1.52], [0, 1.52]], w.full(16, 10))
      w.ball('marble', stone[1], [0, 1.86, 0], [.22, .34, .2]); w.ball('marble', stone[2], [0, 2.24, .02], [.21, .19, .19]); w.gem('brass', trim, [0, 2.19, .22], [.03, .06, .04])
      for (const s of [-1, 1]) { w.ball('light', accent, [s * .09, 2.27, .18], .055, .6); w.prism('marble', stone[2], [s * .14, 2.34, 0], .06, 0, .16, 4); w.ball('marble', stone[0], [s * .2, 1.84, -.02], [.08, .3, .16], .7) }
    },
  },

  hephaestus: {
    place: 'Volcanic foundry', plan: 'gate', sides: 8, floor: 'fissures',
    palette: {stone: [0x2c2530, 0x4a3b42, 0x745a58], trim: 0xb4683f, glow: 0xff7a2e, spark: 0xffd27a, accent: 0xff4a24, floor: [0x2a2229, 0x352a30, 0x231d26, 0x3f3034], sky: 0xff9a66},
    pier(w, i) {      // a chimney, with a grate to look in by
      const {stone, trim, glow, spark} = w.p
      for (let k = 0; k < 8; k++) w.prism('marble', stone[(k + i) % 2], [(k % 3 - 1) * .015, k * .48, 0], .6 - k * .03, .585 - k * .03, .47, 4, k % 2 * .03)
      for (const y of [.72, 1.9, 3.1]) w.prism('brass', trim, [0, y, 0], .63 - y * .06, .63 - y * .06, .09, 4)
      w.block('light', glow, [0, 1.35, .4], [.2, .72, .05]); w.gem('light', spark, [0, 1.25, .42], [.07, .3, .03])
      for (const s of [-1, 1]) w.block('brass', stone[2], [s * .14, 1.35, .41], [.05, .84, .1])
      for (const y of [1.15, 1.55]) w.block('brass', stone[2], [0, y, .44], [.3, .04, .04])
    },
    span(w, h) {
      const {stone, trim, glow} = w.p, m = w.full(11, 9), n = Math.round(h * 4)
      w.ribbon('marble', [stone[1], stone[0], stone[2]], arch('round', h - .22, 3.75, .82, m), .5, .72)
      w.ribbon('light', [glow, 0xd94f1c], arch('round', h - .26, 3.73, .79, m), .045, .4); w.ribbon('brass', trim, arch('round', h - .1, 3.8, .98, m), .07, .82)
      w.block('marble', stone[0], [0, 5.28, 0], [h * 2 + .3, .26, .74]); for (let k = 0; k < n; k++) w.gem('brass', trim, [-h + (k + .5) * h * 2 / n, 5.28, .38], [.05, .05, .04])
    },
    crown(w) {      // the mouth of the furnace, two hammers over it
      const {stone, trim, glow, spark, accent} = w.p
      w.ribbon('marble', [stone[1], stone[2], stone[0]], arch('round', 1.5, -.6, 1.75, 13), .42, .5); boxes(w, 'marble', stone[1], [[[-1.7, -1.35, 0], [.46, 1.5, .5]], [[1.7, -1.35, 0], [.46, 1.5, .5]], [[0, -2, 0], [3.9, .26, .6]]])
      w.ribbon('brass', trim, arch('round', 1.42, -.6, 1.67, 13), .07, .62)
      for (const [c, h, y, r, z] of [[accent, 1.4, -.6, 1.62, -.2], [glow, 1.05, -.8, 1.3, -.15], [spark, .6, -1.1, .95, -.1]]) w.relief('light', c, [[-h, -1.9], [h, -1.9], ...arch('round', h, y, r, 12).reverse()], .02, [0, 0, z])
      for (let k = -2; k <= 2; k++) w.rod('brass', stone[0], [k * .5, -1.9, .05], [k * .5, -.75 + (2 - Math.abs(k)) * .1, .05], .04)
      for (const [roll, z, c] of [[-.5, .1, trim], [.5, .2, stone[2]]]) w.at({y: 1.75, roll}, () => { w.block('brass', c, [0, .5, z], [.95, .38, .3]); w.rod('bark', stone[2], [0, -.55, z], [0, .4, z], .07) })
    },
    prop(w, i) {
      const {stone, trim, glow, spark} = w.p
      if (i % 2) {      // a crucible in its cradle
        ring(3, a => w.rod('brass', stone[2], [cos(a) * .55, 0, sin(a) * .55], [cos(a) * .32, 1.05, sin(a) * .32], .05))
        w.column('brass', trim, [0, .55, 0], [[0, 0], [.22, .02], [.4, .3], [.46, .72], [.4, .72], [.36, .6]], 14); w.column('light', spark, [0, 1.2, 0], [[.4, 0], [0, .03]], 14); w.flame([0, 1.2, 0], .4)
        return
      }
      w.prism('bark', 0x4a3230, [0, 0, 0], .46, .42, .7, 9); w.arc('brass', trim, [0, .5, 0], .46, .03, 0, TAU, flat)
      w.relief('brass', stone[2], [[-.62, .62], [-.36, .45], [-.16, .36], [-.2, .14], [-.32, 0], [.32, 0], [.2, .14], [.16, .36], [.42, .42], [.5, .62]], .34, [0, .7, -.17])
      w.block('light', glow, [.08, 1.35, 0], [.44, .06, .1]); w.gem('light', spark, [.08, 1.38, 0], [.16, .05, .06])
    },
    extra(w) {      // the furnace stands on its hearth; channels of fire run from the walls to the rim
      w.masonry(w.p.stone, [-.6, 2.2], [0, 1.95], -4.95, .44, .39, .7)
      const path = [[5.4, -2.6], [4.5, -1.5], [4.8, .4], [3.9, 1.6], [4.1, 2.9]]
      for (const s of [-1, 1]) for (const [surface, tint, r, y, dx] of [['light', w.p.glow, .075, .01, 0], ['light', w.p.spark, .03, .065, 0], ['brass', w.p.trim, .035, .03, -.17], ['brass', w.p.trim, .035, .03, .17]]) line(w, surface, tint, path.map(([x, z]) => [s * (x + dx), y, z]), r)
    },
  },

  apollo: {
    place: 'Sunlit amphitheatre', plan: 'arc', sides: 64, floor: 'rays',
    palette: {stone: [0x8a6a58, 0xbd9877, 0xead0a4], trim: 0xf0bf55, glow: 0xffd978, spark: 0xfff7d6, accent: 0xffa7c4, floor: [0x6a4d50, 0x7a5a56, 0x5b434c, 0x8a675c], sky: 0xffe0a6},
    pier(w) {      // a harp as tall as the hall
      const {stone, trim, glow, spark} = w.p, n = w.full(7, 5)
      w.block('marble', stone[1], [0, .12, 0], [.86, .24, .7]); w.column('marble', stone[2], [0, 0, 0], [[.36, .24], [.36, .34], [.26, .42], [.24, .5]], 14)
      w.column('brass', trim, [-.24, 0, 0], [[.1, .4], [.075, .7], [.07, 3.3], [.12, 3.5], [.13, 3.62]], 10)
      w.sweep('brass', trim, [[-.24, 3.55, 0], [-.05, 3.8, 0], [.17, 3.5, 0], [.36, 3.52, 0], [.42, 3.72, 0]], .085, .06, 14); w.sweep('brass', stone[2], [[.38, 3.5, 0], [.33, 2.4, 0], [.2, 1.3, 0], [-.16, .5, 0]], .07, .12, 16)
      for (let k = 0; k < n; k++) { const t = (k + .5) / n, x = -.16 + t * .46; w.rod('light', k % 2 ? glow : spark, [x, .75 + t * t * 1.9, 0], [x, 3.6 - sin(t * PI) * .06, 0], .009) }
      w.gem('light', glow, [-.24, 3.72, 0], [.09, .13, .09]); w.block('marble', stone[2], [0, 3.84, 0], [.9, .1, .56])
    },
    span(w, h) {      // the shell that throws the sound forward: rib within rib
      const {stone, trim, glow} = w.p, m = w.full(12, 9)
      for (let k = 0; k < 4; k++) w.ribbon('marble', [stone[2 - k % 2], stone[1]], arch('round', h - k * .13, 3.9, 1.12 - k * .13, m), .1, .22, .24 - k * .16)
      w.ribbon('brass', trim, arch('round', h + .1, 3.9, 1.24, m), .05, .3, .26)
      for (let k = 1; k < 8; k++) { const a = PI * k / 8; w.gem('light', glow, [cos(a) * h, 3.95 + sin(a) * 1.14, .38], [.04, .04, .03]) }
    },
    crown(w) {      // the sun in its laurels
      const {stone, trim, glow, spark, accent} = w.p, b = .07
      disc(w, glow, [0, 0, 0], .82, 36); disc(w, spark, [0, 0, .03], .62, 32); w.arc('brass', trim, [0, 0, .04], .9, .09)
      ring(24, (a, i) => { const r = i % 2 ? 1.5 : 2.05; w.relief(i % 2 ? 'light' : 'brass', i % 2 ? accent : trim, [[cos(a - b) * 1.02, sin(a - b) * 1.02], [cos(a) * r, sin(a) * r], [cos(a + b) * 1.02, sin(a + b) * 1.02]], .08) })
      for (const s of [-1, 1]) for (let k = 0; k < 9; k++) { const a = -PI / 2 + s * (.25 + k * .24); w.at({x: cos(a) * 2.2, y: sin(a) * 2.2, roll: a + s * .9}, () => w.relief('brass', k % 2 ? stone[2] : 0xb9b26a, [[0, 0], [.16, .08], [.34, 0], [.16, -.08]], .05)) }
    },
    prop(w, i) {
      const {stone, trim, glow, spark} = w.p
      if (i % 2) {      // a tripod
        ring(3, a => w.sweep('brass', trim, [[cos(a) * .42, 0, sin(a) * .42], [cos(a) * .26, .7, sin(a) * .26], [cos(a) * .36, 1.45, sin(a) * .36]], .04, .03, 8, 5))
        w.column('brass', stone[2], [0, 1.35, 0], [[0, 0], [.3, .05], [.44, .24], [.38, .24], [0, .16]], 16); w.flame([0, 1.52, 0], .5); w.arc('brass', trim, [0, .7, 0], .26, .025, 0, TAU, flat)
        return
      }
      w.column('marble', stone[2], [0, 0, 0], [[0, 0], [.46, 0], [.46, .14], [.34, .2], [.32, .74], [.42, .84], [0, .84]], 18)
      w.at({y: .85}, () => {
        for (const s of [-1, 1]) w.sweep('brass', trim, [[0, .05, 0], [s * .34, .22, 0], [s * .4, .7, 0], [s * .24, 1.1, 0], [s * .4, 1.42, 0]], .06, .035, 14)
        w.rod('brass', stone[2], [-.4, 1.2, 0], [.4, 1.2, 0], .035); for (let k = -2; k <= 2; k++) w.rod('light', k % 2 ? glow : spark, [k * .08, .2, .02], [k * .1, 1.2, .02], .009)
      })
    },
    extra: benches,
  },

  hera: {
    place: 'Royal peacock throne hall', plan: 'gate', sides: 64, floor: 'rings',
    palette: {stone: [0x3d2a63, 0x5d4390, 0x9477bd], trim: 0xe6bd5c, glow: 0x4fe0c0, spark: 0xf6ecc0, accent: 0xb27bff, floor: [0x2c2150, 0x35285f, 0x251c45, 0x3f3070], sky: 0xc9b2ff},
    pier(w, i) {
      const {stone, trim, glow, accent} = w.p
      w.column('brass', trim, [0, 0, 0], [[0, 0], [.46, 0], [.46, .1], [.38, .14], [.4, .3], [.27, .44]], 18)
      w.column('marble', stone[1], [0, 0, 0], [[.25, .42], [.29, .9], [.22, 1.3], [.2, 3], [.17, 3.2]], 16); ring(6, a => w.rod('brass', trim, [cos(a) * .22, 1.3, sin(a) * .22], [cos(a) * .19, 3.05, sin(a) * .19], .018))
      for (const y of [1.3, 2.15, 3.05]) { w.arc('brass', trim, [0, y, 0], .235, .04, 0, TAU, flat); ring(6, (a, k) => w.gem('light', k % 2 ? glow : accent, [cos(a) * .27, y, sin(a) * .27], [.035, .05, .035])) }
      ring(8, a => w.relief('brass', trim, [[-.06, 0], [.06, 0], [.12, .35], [0, .52], [-.12, .35]], .04, [sin(a) * .15, 3.15, cos(a) * .15], [.5, a, 0]))
      w.block('marble', stone[2], [0, 3.76, 0], [.8, .14, .8]); w.gem('light', i % 2 ? glow : accent, [0, .72, .29], [.08, .15, .05])
    },
    span(w, h) {
      const {stone, trim, glow, accent} = w.p, n = w.full(13, 9), top = Math.min(1.45, h * .8)
      w.ribbon('marble', [stone[1], stone[2]], arch('round', h, 3.84, top, n), .2, .36); w.ribbon('brass', trim, arch('round', h + .2, 3.84, top + .2, n), .06, .44)
      for (let k = 0; k < 9; k++) {      // feathers fan out in the head of the arch
        const a = PI * (k + .5) / 9, [x, y] = [cos(a) * h, sin(a) * top]
        w.rod('brass', trim, [x * .18, 3.88 + y * .18, 0], [x * .8, 3.88 + y * .8, 0], .017)
        w.at({x: x * .8, y: 3.88 + y * .8, z: .03, roll: a - PI / 2}, () => { w.gem('leaf', 0x2f8f78, [0, 0, 0], [.11, .16, .03]); w.gem('light', glow, [0, -.01, .02], [.065, .09, .025]); w.gem('light', accent, [0, -.02, .04], [.032, .045, .02]) })
      }
      w.arc('brass', trim, [0, 3.88, 0], h * .18, .035, 0, PI); w.rod('brass', trim, [-h, 3.86, 0], [h, 3.86, 0], .035)
    },
    crown(w) {      // the whole fan, the diadem before it
      const {trim, glow, accent, spark} = w.p
      for (const [r, n, q, z] of [[2.1, 15, .2, -.1], [1.55, 12, .17, 0], [1.02, 9, .14, .1]]) for (let k = 0; k < n; k++) {
        const a = -.12 + (PI + .24) * k / (n - 1), x = cos(a) * r, y = sin(a) * r - .7
        w.rod('leaf', 0x2c7a70, [0, -.7, z], [x, y, z], .025)
        w.at({x, y, z, roll: a - PI / 2}, () => {
          w.relief('leaf', k % 2 ? 0x2c8a74 : 0x3aa588, [[-q * .5, -q * 1.4], [q * .5, -q * 1.4], [q, 0], [0, q * 1.3], [-q, 0]], .04)
          w.gem('brass', trim, [0, -.02, .05], [q * .7, q * .8, .03]); w.gem('light', glow, [0, -.03, .075], [q * .5, q * .6, .03]); w.gem('light', accent, [0, -.05, .1], [q * .25, q * .32, .025])
        })
      }
      w.at({y: -.95, z: .2}, () => { for (let i = -2; i <= 2; i++) w.gem('brass', trim, [i * .2, .28 - Math.abs(i) * .06, 0], [.07, .28 - Math.abs(i) * .05, .05]); w.block('brass', trim, [0, 0, 0], [1, .15, .16]); w.gem('light', spark, [0, .34, .05], [.06, .1, .04]) })
    },
    prop(w, i) {
      const {stone, trim, glow, accent} = w.p, silk = 0x7a3fa8
      if (i % 2) {      // an urn of feathers
        w.column('brass', trim, [0, 0, 0], [[0, 0], [.3, 0], [.3, .08], [.12, .2], [.12, .4], [.34, .75], [.4, 1.1], [.24, 1.4], [.32, 1.55], [.26, 1.55], [0, 1.3]], 18)
        for (let k = -2; k <= 2; k++) { const top = 2.42 - Math.abs(k) * .1; w.sweep('leaf', 0x2f8f78, [[0, 1.4, 0], [k * .1, 1.9, 0], [k * .24, top - .07, 0]], .02, .012, 8, 4); w.gem('leaf', 0x3aa588, [k * .24, top, 0], [.12, .18, .03]); w.gem('light', k % 2 ? glow : accent, [k * .24, top, .03], [.06, .09, .02]) }
        return
      }
      w.block('marble', stone[0], [0, .1, 0], [1.2, .2, 1.1]); w.block('marble', stone[1], [0, .5, .02], [.8, .6, .7]); w.block('leaf', silk, [0, .84, .05], [.66, .1, .6])
      w.relief('brass', trim, [[-.4, 0], [.4, 0], [.46, 1.2], [.2, 1.45], [0, 1.75], [-.2, 1.45], [-.46, 1.2]], .12, [0, .8, -.42]); w.relief('leaf', silk, [[-.3, .1], [.3, .1], [.33, 1.1], [0, 1.4], [-.33, 1.1]], .03, [0, .8, -.3])
      for (const s of [-1, 1]) { w.block('brass', trim, [s * .43, 1.08, .05], [.1, .08, .66]); w.rod('brass', trim, [s * .43, .8, .33], [s * .43, 1.06, .33], .04); w.gem('light', glow, [s * .43, 1.16, .34], [.06, .08, .06]) }
      w.gem('light', accent, [0, 2.4, -.28], [.09, .14, .04])
    },
  },

  loki: {
    place: 'Hall of mirrors and prism shards', plan: 'arc', sides: 7, floor: 'shards',
    palette: {stone: [0x241b38, 0x3f3060, 0x7461a0], trim: 0xb2aed0, glow: 0xb48cff, spark: 0xe9ddff, accent: 0x6fe3a4, floor: [0x1f1733, 0x2a1f45, 0x372a58, 0x181228], sky: 0xb89cff},
    pier(w, i) {
      const {stone, glow, spark} = w.p, roll = dice(41 + i * 13)
      w.crystal('brass', stone[1], [0, 0, 0], [(roll() - .5) * .25, 3.95, (roll() - .5) * .2], .34)
      for (let k = 0; k < w.full(7, 5); k++) { const a = k * 2.4 + i, h = .7 + roll() * 1.9, lit = k % 4 === 1; w.crystal(lit ? 'light' : 'brass', lit ? (k % 8 === 1 ? 0x7a55c8 : glow) : stone[k % 3], [cos(a) * .2, 0, sin(a) * .2], [cos(a) * h * .14, h, sin(a) * h * .14], .1 + roll() * .07) }
      w.gem('light', spark, [0, 2.4, .24], [.03, .35, .03], .2)
    },
    span(w, h, i) {
      const {stone, trim, glow, spark, accent} = w.p
      const mirror = (x, y, a, b, turn, roll, k) => w.at({x, y, turn, roll}, () => {
        w.block('brass', stone[0], [0, 0, 0], [a, b, .06]); w.block('light', k % 3 === 2 ? 0x3b5f6e : 0x4b3f86, [0, 0, .035], [a * .84, b * .88, .02])
        w.panel('light', k % 2 ? 0x8f7fd0 : 0x7fb7c4, [[-a * .4, b * .1, .05], [-a * .1, b * .43, .05], [a * .12, b * .43, .05], [-a * .4, -b * .2, .05]], [0, 2, 1, 0, 3, 2])
        for (const s of [-1, 1]) { w.block('brass', trim, [s * a / 2, 0, .02], [.05, b + .05, .1]); w.block('brass', trim, [0, s * b / 2, .02], [a, .05, .1]) }
      })
      // Mirrors hang at odd angles over the way, and shards between them.
      mirror(-h * .5, 4.35, .72, 1.05, .35, .16, i); mirror(h * .3, 4.6, .62, .95, -.4, -.2, i + 1); mirror(h * .88, 4.2, .4, .7, .2, .34, i + 2)
      w.relief('brass', stone[1], [[-h, 5.1], [-h * .4, 5.3], [h * .1, 5.12], [h, 5.42], [h, 5.55], [h * .1, 5.3], [-h * .4, 5.48], [-h, 5.26]], .2, [0, 0, -.1])
      for (let k = 0; k < 6; k++) w.gem('light', [glow, spark, accent][k % 3], [-h + (k + .5) * h / 3, 5.62 + k % 2 * .16, 0], [.06, .2, .05], (k - 2.5) * .15)
    },
    crown(w) {      // a mirror that has just broken
      const {stone, trim, glow, spark, accent} = w.p, corner = i => [cos(i / 7 * TAU + .3), sin(i / 7 * TAU + .3)]
      ring(14, (a, i) => { const r = 1.15 + i % 3 * .42, lit = i % 3 === 1; w.crystal(lit ? 'light' : 'brass', lit ? glow : stone[2 - i % 2], [cos(a) * .5, sin(a) * .5, 0], [cos(a) * r, sin(a) * r, .1], .15) })
      w.relief('light', 0x54459a, Array.from({length: 7}, (_, i) => corner(i).map(v => v * .85)), .05, [0, 0, .12])
      w.relief('light', spark, [[-.45, .1], [-.05, .62], [.12, .55], [-.35, -.1]], .03, [0, 0, .18]); w.relief('light', accent, [[.1, -.5], [.5, .1], [.56, -.06], [.24, -.56]], .03, [0, 0, .18])
      for (let i = 0; i < 7; i++) w.rod('brass', trim, [...corner(i).map(v => v * .87), .16], [...corner(i + 1).map(v => v * .87), .16], .05)
    },
    prop(w, i) {
      const {stone, trim, glow, spark, accent} = w.p, oval = (a, b) => Array.from({length: 20}, (_, k) => [cos(k / 20 * TAU) * a, sin(k / 20 * TAU) * b])
      if (i % 2) {
        for (let k = 0; k < 7; k++) { const a = k * 2.4, h = k ? .5 + k % 3 * .35 : 1.7, lit = k % 3 === 0; w.crystal(lit ? 'light' : 'brass', lit ? glow : stone[2], [cos(a) * .2, 0, sin(a) * .2], [cos(a) * .2, h, sin(a) * .15], .15) }
        w.gem('light', accent, [.1, 2.1, 0], [.07, .2, .05], .4)
        return
      }
      for (const s of [-1, 1]) { w.rod('brass', trim, [s * .5, 0, 0], [s * .5, 1.55, 0], .04); w.rod('brass', trim, [s * .5, .05, -.35], [s * .5, .05, .35], .035) }
      w.at({y: 1.35, lean: -.14}, () => {
        w.relief('brass', trim, oval(.45, 1.02), .06); w.relief('light', 0x5a4aa6, oval(.37, .92), .02, [0, 0, .06]); w.relief('light', 0x9fd6cf, [[-.3, 0], [.12, .72], [.24, .58], [-.26, -.24]], .01, [0, 0, .08]); w.gem('light', spark, [0, 1.08, .05], [.07, .12, .05])
      })
    },
  },

  genie: {
    place: 'Twilight obsidian lamp sanctum', plan: 'arc', sides: 64, floor: 'star',
    palette: {stone: [0x1c1530, 0x33264f, 0x5e4a86], trim: 0xc08a4a, glow: 0x9a5cff, spark: 0xe6ccff, accent: 0xffb45e, floor: [0x140f24, 0x1b1430, 0x100c1e, 0x231a3c], sky: 0xa678ff},
    pier(w, i) {      // four slim shafts bound together, crystals at the foot
      const {stone, trim, glow, spark} = w.p
      w.prism('marble', stone[1], [0, 0, 0], .48, .4, .4, 8)
      for (const [x, z] of [[-.15, 0], [.15, 0], [0, .15], [0, -.15]]) w.column('marble', stone[x ? 1 : 2], [x, 0, z], [[.11, .4], [.085, .6], [.085, 3.4], [.13, 3.6]], 8)
      for (const y of [.46, 1.7, 3.46]) w.prism('brass', trim, [0, y, 0], .29, .29, .07, 8)
      w.prism('marble', stone[1], [0, 3.55, 0], .28, .42, .3, 8); w.gem('light', spark, [0, 1.9, .26], [.035, .16, .03])
      for (let k = 0; k < 6; k++) { const a = k * 1.05 + i; w.crystal('light', k % 3 ? 0x6b3fc4 : glow, [cos(a) * .36, 0, sin(a) * .3], [cos(a) * .1, .35 + (k * 3 + i) % 4 * .2, sin(a) * .1], .07) }
    },
    span(w, h, i) {
      const {stone, trim, glow, spark} = w.p, n = w.full(14, 10), rise = Math.min(1.9, h * 1.35), y = 3.7 + rise * .42
      w.ribbon('marble', [stone[1], stone[2]], arch('pointed', h - .12, 3.7, rise, n), .22, .46); w.ribbon('brass', trim, arch('pointed', h - .16, 3.7, rise - .05, n), .05, .54); w.ribbon('light', [glow, 0x7a3fe0], arch('pointed', h - .34, 3.66, rise - .32, n), .035, .2, -.05)
      w.arc('marble', stone[2], [0, y, -.04], h * .27, .05); ring(6, a => w.gem('light', 0x6a35cc, [cos(a) * h * .15, y + sin(a) * h * .15, -.04], [h * .075, h * .1, .03], a)); w.gem('light', spark, [0, y, 0], [.05, .07, .04])
      w.prism('marble', stone[2], [0, 3.86 + rise, 0], .12, 0, .5, 4); w.gem('light', i % 2 ? glow : spark, [0, 4.44 + rise, 0], [.05, .1, .05])
      if (!w.solid(i)) return
      // A portal that is shut: violet deepening inwards.
      for (const [q, c] of [[.45, 0x24104c], [.62, 0x34186e], [.8, 0x4a2496]]) w.relief('light', c, [[-h + q, .05], [h - q, .05], ...arch('pointed', h - q, 3.4 - q * .6, rise - q * .9, n).reverse()], .02, [0, 0, -.5 + q * .2])
    },
    crown(w) {      // a rose of portals about the lamp
      const {stone, trim, glow, spark, accent} = w.p
      w.arc('marble', stone[2], [0, 0, 0], 2, .15); w.arc('brass', trim, [0, 0, .08], 1.82, .04); disc(w, 0x35206c, [0, 0, 0], .92)
      ring(12, (a, i) => w.at({x: cos(a) * 1.42, y: sin(a) * 1.42, roll: a - PI / 2}, () => { w.relief('light', i % 2 ? 0x5b2fb8 : glow, arch('pointed', .27, -.3, .62, 8).reverse(), .03); w.ribbon('marble', [stone[2]], arch('pointed', .29, -.3, .66, 8), .05, .12) }))
      w.at({y: -.18, z: .12, s: .85}, () => {
        w.column('brass', trim, [0, 0, 0], [[0, -.3], [.3, -.3], [.12, -.18], [.5, 0], [.55, .12], [.3, .3], [.1, .36], [.12, .42], [0, .52]], 20, [1, 1, .35])
        w.sweep('brass', trim, [[.45, .05, 0], [.75, .1, 0], [.92, .38, 0]], .1, .04, 10); w.arc('brass', trim, [-.6, .12, 0], .2, .035, .7, 5.5); w.flame([.96, .4, 0], .32, [accent, spark, glow])
      })
    },
    prop(w, i) {
      const {stone, glow, trim, accent, spark} = w.p
      if (i % 2) {      // a lesser lamp on its stone
        w.prism('marble', stone[1], [0, 0, 0], .42, .34, 1.05, 8); w.prism('brass', trim, [0, 1.03, 0], .4, .4, .06, 8)
        w.at({y: 1.25, s: .6}, () => { w.column('brass', trim, [0, 0, 0], [[0, -.25], [.26, -.25], [.12, -.14], [.44, .02], [.48, .12], [.26, .28], [0, .46]], 16); w.sweep('brass', trim, [[.4, .06, 0], [.66, .1, 0], [.82, .34, 0]], .09, .04, 8); w.flame([.84, .36, 0], .4, [accent, spark]) })
        return
      }
      for (let k = 0; k < 9; k++) { const a = k * 2.4; w.crystal('light', k === 6 ? spark : [glow, 0x5c2fc0, 0x7c49d8][k % 3], [cos(a) * .22, 0, sin(a) * .2], [cos(a) * .22, k ? .55 + k * 5 % 4 * .32 : 2.1, sin(a) * .18], k ? .12 : .19) }
    },
  },

  zeus: {
    place: 'Thunderhead throne room', plan: 'grand', sides: 64, floor: 'rings',
    palette: {stone: [0x4c4a78, 0x7f7dab, 0xc8c6e4], trim: 0xf0c35a, glow: 0x9fc4ff, spark: 0xffffff, accent: 0xffe07a, floor: [0x393864, 0x45447a, 0x2f2e56, 0x514f86], sky: 0xb8c8ff},
    pier(w, i) {
      const {stone, trim, glow, accent} = w.p
      w.block('marble', stone[0], [0, .09, 0], [1, .18, 1]); w.column('marble', stone[1], [0, 0, 0], [[.48, .18], [.48, .3], [.42, .36], [.44, .46], [.36, .54]], 20); w.column('marble', stone[2], [0, 0, 0], [[.36, .5], [.35, 2], [.3, 3.2]], w.full(20, 14))
      ring(w.full(12, 8), a => w.rod('marble', stone[1], [cos(a) * .36, .6, sin(a) * .36], [cos(a) * .305, 3.15, sin(a) * .305], .025)); w.arc('brass', trim, [0, 3.22, 0], .32, .045, 0, TAU, flat)
      ring(8, a => w.relief('brass', trim, [[-.09, 0], [.09, 0], [.13, .3], [0, .44], [-.13, .3]], .05, [sin(a) * .27, 3.24, cos(a) * .27], [.35, a, 0])); w.block('marble', stone[2], [0, 3.76, 0], [.92, .16, .92])
      line(w, 'light', i % 2 ? accent : glow, [[-.04, 3, .34], [.1, 2.45, .36], [-.09, 2.3, .37], [.08, 1.6, .38], [-.05, 1.5, .385], [.03, .85, .39]], .026)
    },
    span(w, h, i) {      // the entablature, and the weather that lies on it
      const {stone, trim, glow} = w.p, n = Math.round(h * 5)
      boxes(w, 'marble', stone[1], [[[0, 4.02, 0], [h * 2 + .02, .34, .7]], [[0, 4.42, 0], [h * 2 + .02, .42, .6]]]); w.block('marble', stone[2], [0, 4.7, 0], [h * 2 + .02, .16, .95]); w.block('brass', trim, [0, 4.21, .36], [h * 2, .04, .04])
      for (let k = 0; k < n; k++) w.block('marble', stone[2], [-h + (k + .5) * h * 2 / n, 4.58, .38], [.13, .1, .13])
      w.puffs('leaf', [0xb4b8e4, 0xeceeff, 0x9da1d2], [0, 5.12, 0], [h * .95, .34, .42], 10, 5 + i)
      if (i % 2) line(w, 'light', glow, [[-.1, 4.95, .3], [.12, 4.72, .52], [-.02, 4.6, .52], [.1, 4.25, .42]], .022)
    },
    crown(w) {      // a ring of cloud with the bolt through it
      const {trim, glow, accent} = w.p
      ring(w.full(18, 13), (a, i) => w.ball('leaf', [0xb4b8e4, 0xeceeff, 0x9da1d2][i % 3], [cos(a) * 1.75, sin(a) * 1.05 + .1, sin(i * 5) * .15], [.42 + i % 3 * .1, .32 + i % 2 * .09, .26], .8)); w.arc('light', glow, [0, .1, .1], 1.2, .025)
      w.relief('light', accent, [[.2, 1.5], [-.62, .02], [-.12, .05], [-.42, -1.3], [.6, .42], [.1, .36], [.62, 1.5]], .1, [0, 0, .15]); w.relief('brass', trim, [[.16, 1.62], [-.8, -.08], [-.24, -.06], [-.55, -1.6], [.8, .54], [.24, .46], [.8, 1.62]], .1, [0, 0, .02])
    },
    prop(w, i) {
      const {stone, trim, glow, spark, accent} = w.p
      if (i % 2) {      // a bowl of caught lightning
        w.column('marble', stone[2], [0, 0, 0], [[0, 0], [.42, 0], [.42, .12], [.2, .24], [.17, 1.2], [.3, 1.36], [0, 1.36]], 14); w.column('brass', trim, [0, 1.34, 0], [[0, 0], [.34, .06], [.52, .3], [.46, .3], [0, .2]], 18); w.ball('light', glow, [0, 1.62, 0], .16)
        ring(5, (a, k) => line(w, 'light', k % 2 ? glow : spark, [[0, 1.55, 0], [cos(a) * .2, 1.95, sin(a) * .2], [cos(a + .5) * .12, 2.1, sin(a + .5) * .12], [cos(a) * .32, 2.5, sin(a) * .3]], .02))
        return
      }
      w.block('marble', stone[1], [0, .1, 0], [1.24, .2, 1.1]); w.block('marble', stone[2], [0, .3, 0], [1.04, .2, 1]); w.block('marble', stone[2], [0, .75, 0], [.74, .7, .66])
      w.relief('marble', stone[2], [[-.42, 0], [.42, 0], [.5, 1.3], [0, 1.8], [-.5, 1.3]], .16, [0, .95, -.42]); w.relief('brass', trim, [[.08, 1.5], [-.24, .75], [-.04, .77], [-.16, .2], [.24, .94], [.05, .92], [.24, 1.5]], .04, [0, .95, -.25])
      for (const s of [-1, 1]) { w.block('brass', trim, [s * .43, 1.28, 0], [.12, .1, .64]); w.ball('light', accent, [s * .43, 1.4, .28], .08) }
    },
    extra(w) { for (let k = 0; k < 3; k++) { const r = 2.35 - k * .35, y = .17 * (k + 1); w.column('marble', w.p.stone[k % 2 + 1], [.9, 0, -5.35], [[0, .01], [r, .01], [r, y], [0, y]], w.full(40, 26), [1, 1, .26]) } },
  },

  brigid: {
    place: 'Illuminated scriptorium and hearth', plan: 'arc', sides: 64, floor: 'knot',
    palette: {stone: [0x5a4238, 0x856450, 0xb8956f], trim: 0xd9a24e, glow: 0xff9d4a, spark: 0xffe2a0, accent: 0xa982ee, books: [0x7d2f35, 0x355a4c, 0x3d3f78, 0x8a5a2a, 0x5b2f62], floor: [0x46332f, 0x543d34, 0x3b2b2b, 0x5f463a], sky: 0xffc48f},
    pier(w) {
      const {stone, trim, glow} = w.p
      for (let k = 0; k < 9; k++) w.block('marble', stone[k % 3 ? 1 : 2], [(k % 2 - .5) * .03, .2 + k * .4, 0], k ? [.6, .38, .58] : [.82, .38, .8])
      w.block('marble', stone[2], [0, 3.75, 0], [.78, .18, .74])
      for (const s of [-1, 1]) w.sweep('brass', trim, Array.from({length: 17}, (_, k) => [s * sin(k * PI / 2) * .15, .75 + k * .17, .31 + s * cos(k * PI / 2) * .02]), .024, .024, 40, 4)
      for (let k = 0; k < 4; k++) w.gem('light', glow, [0, 1.09 + k * .68, .32], [.035, .06, .02])
    },
    span(w, h, i) {
      const {stone, trim, glow} = w.p, n = w.full(13, 9), wood = 0x5a3626
      w.ribbon('marble', [stone[1], stone[2], stone[0]], arch('round', h - .16, 3.72, .98, n), .34, .56); w.ribbon('brass', trim, arch('round', h - .06, 3.74, 1.1, n), .035, .62)
      for (const s of [-1, 1]) w.sweep('brass', stone[2], Array.from({length: 15}, (_, k) => { const a = PI * k / 14, r = 1 + s * sin(k * PI / 2) * .045; return [cos(a) * (h + .02) * r, 3.76 + sin(a) * 1.16 * r, .32] }), .022, .022, 34, 4)
      if (!w.solid(i)) return
      w.block('marble', stone[0], [0, 1.95, -.5], [h * 2 - .3, 3.9, .1]); w.gem('light', glow, [0, 4.05, -.3], [.09, .14, .09])      // an alcove full of books
      for (let k = 0; k < 6; k++) { const y = .3 + k * .56; w.block('bark', wood, [0, y, -.3], [h * 2 - .5, .07, .34]); if (k < 5) books(w, -h + .32, h - .32, y + .035, -.3, i * 7 + k + 1) }
    },
    crown(w) {      // her cross: four woven arms about a square
      const {stone, trim, glow, spark, accent} = w.p
      w.arc('marble', stone[2], [0, 0, 0], 1.45, .17); w.arc('brass', trim, [0, 0, .12], 1.45, .05)
      for (let q = 0; q < 4; q++) w.at({roll: q * PI / 2}, () => {
        for (let k = 0; k < 5; k++) { const x = -.36 + k * .16, z = .16 + k % 2 * .02; w.rod('brass', k % 2 ? trim : 0xe9c27c, [x, -.36, z], [x, 1.95, z], .06) }
        w.block('bark', 0x8f3b2a, [-.04, 1.68, .16], [.82, .16, .2])
      })
      w.block('light', glow, [0, 0, .28], [.5, .5, .05], [0, 0, PI / 4]); w.gem('light', spark, [0, 0, .33], [.18, .18, .06]); ring(4, a => w.gem('light', accent, [cos(a + PI / 4) * 1.45, sin(a + PI / 4) * 1.45, .2], [.12, .12, .06]))
    },
    prop(w, i) {
      const {stone, trim, glow, spark} = w.p, wood = 0x6e4530
      if (i % 2) {      // the hearth
        w.masonry(stone, [-.6, .6], [0, .45], 0, .8, .22, .4); for (const s of [-1, 1]) w.block('marble', stone[1], [s * .5, .95, -.05], [.22, 1, .64])
        w.ribbon('marble', [stone[2], stone[1]], arch('round', .4, 1.4, .36, 7), .2, .64, -.05); w.block('marble', stone[0], [0, 1, -.34], [.8, 1.1, .1]); w.block('marble', stone[2], [0, 2.02, -.05], [1.24, .13, .8]); w.prism('marble', stone[1], [0, 2.08, -.1], .5, .34, .85, 4)
        for (const s of [-1, 1]) w.rod('bark', 0x4a2a20, [-.26 * s, .5, .05], [.26 * s, .62, -.12], .07)
        w.flame([0, .56, -.02], .62, [glow, spark, 0xff6a2a])
        return
      }
      w.prism('bark', 0x5a3626, [0, 0, 0], .4, .32, .14, 8); w.rod('bark', wood, [0, .1, 0], [0, 1.1, 0], .08)
      w.at({y: 1.25, lean: .5}, () => {
        w.block('bark', wood, [0, 0, 0], [.95, .07, .68]); for (const s of [-1, 1]) w.block('marble', 0xf0dcae, [s * .22, .07, 0], [.42, .06, .56], [0, 0, s * -.09])
        w.block('light', trim, [-.3, .12, -.16], [.12, .02, .14]); for (let k = 0; k < 4; k++) w.block('bark', 0x7b4b3a, [.22, .115, -.17 + k * .11], [.28, .01, .02])
      })
      w.rod('marble', 0xf3ead0, [.4, 1.5, -.2], [.4, 1.72, -.2], .035); w.gem('light', spark, [.4, 1.8, -.2], [.035, .08, .035])
    },
  },

  ganesh: {
    place: 'Golden treasury vault', plan: 'gate', sides: 8, floor: 'lotus',
    palette: {stone: [0x6b3a34, 0xa05f42, 0xdba561], trim: 0xf3c14f, glow: 0xffc648, spark: 0xfff0b8, accent: 0xe05d9a, floor: [0x4c2a38, 0x5c3240, 0x412433, 0x6d3d45], sky: 0xffcf80},
    pier(w) {
      const {stone, trim, glow, accent} = w.p
      const petals = (y, r, up, tint) => ring(10, a => w.relief('brass', tint, [[-.08, 0], [.08, 0], [.12, .16], [0, .32], [-.12, .16]], .035, [sin(a) * r, y, cos(a) * r], [up ? .55 : PI - .7, a, 0]))
      w.prism('marble', stone[0], [0, 0, 0], .5, .46, .26, 8); w.prism('marble', stone[2], [0, 3.55, 0], .36, .5, .3, 8)
      w.column('marble', stone[1], [0, 0, 0], [[.22, .3], [.26, .7], [.34, .9], [.34, 1.05], [.2, 1.2], [.2, 1.9], [.29, 2.05], [.29, 2.2], [.18, 2.35], [.18, 3.1], [.26, 3.25]], 16)
      petals(.26, .24, true, trim); petals(1.22, .2, false, accent); petals(2.3, .2, false, trim); petals(3.18, .2, true, trim)
      for (const [y, r] of [[.97, .35], [2.12, .3]]) ring(10, a => w.gem('light', glow, [cos(a) * r, y, sin(a) * r], [.035, .035, .035]))
    },
    span(w, h) {      // a many-lobed arch under a row of petals, and a bell
      const {stone, trim, glow, accent} = w.p, n = w.full(30, 20), top = Math.min(1.35, h * .95), k = Math.round(h * 3.4)
      w.ribbon('marble', [stone[1], stone[2]], arch('foils', h - .1, 3.72, top, n), .26, .44); w.ribbon('brass', trim, arch('foils', h - .14, 3.7, top - .04, n), .05, .52); w.block('marble', stone[2], [0, 4.2 + top, 0], [h * 2 + .3, .16, .5])
      for (let i = 0; i < k; i++) { const x = -h + (i + .5) * h * 2 / k; w.relief('brass', i % 2 ? trim : stone[2], [[-.12, 0], [.12, 0], [.15, .18], [0, .38], [-.15, .18]], .08, [x, 4.28 + top, 0]); w.gem('light', i % 2 ? glow : accent, [x, 4.2 + top, .26], [.04, .04, .03]) }
      w.rod('brass', trim, [0, 3.72 + top, 0], [0, 3.35 + top, 0], .014); w.column('brass', trim, [0, 3.05 + top, 0], [[.14, 0], [.12, .1], [.06, .26], [0, .32]], 10); w.gem('light', glow, [0, 3.03 + top, 0], [.05, .07, .05])
    },
    crown(w) {      // the lotus
      const {stone, trim, glow, spark, accent} = w.p
      for (const [r, n, l, tint, z] of [[1.25, 16, .8, trim, 0], [.85, 12, .68, accent, .1], [.45, 8, .55, 0xffe0a0, .2]]) ring(n, a => w.at({x: cos(a) * r, y: sin(a) * r, z, roll: a - PI / 2}, () => { w.relief('brass', tint, [[-.1, 0], [.1, 0], [.2, l * .45], [0, l], [-.2, l * .45]], .07); w.rod('light', glow, [0, .08, .08], [0, l * .7, .08], .014) }))
      disc(w, glow, [0, 0, .3], .42); disc(w, spark, [0, 0, .33], .24); w.arc('brass', trim, [0, 0, .3], .46, .05); w.arc('brass', stone[2], [0, 0, -.02], 2.1, .05)
    },
    prop(w, i) {
      const {stone, trim, glow, accent} = w.p, roll = dice(9)
      if (i % 2) {      // coins, counted into stacks
        w.block('marble', stone[1], [0, .16, 0], [1.1, .32, .9])
        for (let k = 0; k < w.full(11, 7); k++) {
          const a = k * 2.4, r = k ? .14 + .09 * (k % 4) : 0, n = Math.min(3 + Math.floor(roll() * 9), w.full(9, 5))
          for (let j = 0; j < n; j++) w.column('brass', j % 3 ? trim : 0xffdc86, [cos(a) * r + (roll() - .5) * .02, .32 + j * .1, sin(a) * r * .8], [[.105, 0], [.105, .08], [0, .085]], 9)
        }
        return
      }
      w.block('bark', 0x5a2f2a, [0, .38, 0], [1.05, .62, .68]); w.at({y: .7, z: -.3, lean: -.75}, () => w.ribbon('bark', [0x7b4433], arch('round', .5, 0, .3, 7), .06, .66, .34)); for (const x of [-.4, 0, .4]) w.block('brass', trim, [x, .38, .02], [.09, .66, .7])
      for (let k = 0; k < w.full(16, 9); k++) w.ball('brass', k % 3 ? trim : 0xffdf90, [(k % 6 - 2.5) * .16, .73 + k * 7 % 5 * .03, (k * 5 % 4 - 1.5) * .15], [.11, .07, .11], .6)
      w.gem('light', accent, [.1, .92, .1], [.09, .12, .09]); w.gem('light', glow, [-.2, .9, .05], [.07, .1, .07]); w.gem('brass', trim, [0, .52, .38], [.1, .12, .05])
    },
  },
}

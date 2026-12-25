// The floors. The deck is flat to within a hand's breadth of ink, because the guides walk on it: every inlay lies below .1,
// except in the back corners, where nobody goes.
import {dice, ring, line} from './workshop.mjs'

const TAU = Math.PI * 2, {sin, cos, PI} = Math, down = [-PI / 2, 0, 0]
export const DECK = Object.freeze({x: 0, z: -1.21, r: 6.45, squash: .92})      // r: from the middle to the middle of a side
const HUB = [.16, .05]      // the inlay is drawn about the table

/** Lays the deck of a style and the pattern in it. */
export function floor(w, style) {
  const {stone, trim, glow, spark, accent, floor: tints, hues} = w.p, {sides, floor: kind} = style, apothem = PI / sides
  w.at({x: DECK.x, z: DECK.z, s: [1, 1, DECK.squash]}, () => {
    const slab = (surface, tint, r, y, h) => w.prism(surface, tint, [0, y, 0], r / cos(apothem), r / cos(apothem), h, sides)
    slab('marble', stone[0], DECK.r + .3, -.42, .26); slab('brass', trim, DECK.r + .16, -.17, .05); slab('marble', stone[1], DECK.r + .1, -.12, .08); slab('marble', stone[0], DECK.r, -.05, .06)
  })
  const inside = (x, z) => { const a = Math.atan2(x - DECK.x, (z - DECK.z) / DECK.squash), r = Math.hypot(x - DECK.x, (z - DECK.z) / DECK.squash), side = TAU / sides; return r * cos(a - Math.round(a / side) * side) < DECK.r - .12 }
  const quad = (tint, corners) => corners.every(([x, z]) => inside(x, z)) && w.panel('marble', tint, corners.map(([x, z]) => [x, .018, z]), corners.length === 4 ? [0, 2, 1, 0, 3, 2] : corners.slice(2).flatMap((_, i) => [0, i + 2, i + 1]))
  const at = (r, a, y = .034) => [HUB[0] + cos(a) * r, y, HUB[1] + sin(a) * r]
  const hoop = (surface, tint, r, width) => w.arc(surface, tint, [HUB[0], .03, HUB[1]], r, width, 0, TAU, down)
  const joint = .012, roll = dice(19)

  const rows = (n, breaks) => {
    for (let k = 1; k < breaks.length; k++) for (let i = 0; i < n; i++) {
      const a = (i + k % 2 / 2) * TAU / n, b = a + TAU / n, p = (r, t) => [DECK.x + r * cos(t), DECK.z + r * sin(t) * DECK.squash]
      quad(tints[(i * 7 + k * 5 + (i >> 2)) % tints.length], [p(breaks[k - 1] + joint, a + .002), p(breaks[k - 1] + joint, b - .002), p(breaks[k] - joint, b - .002), p(breaks[k] - joint, a + .002)])
    }
  }
  const grid = (dx, dz, shift, pick) => {
    for (let r = -Math.ceil(8 / dz); r < 8 / dz; r++) for (let c = -Math.ceil(8 / dx) - 1; c < 8 / dx; c++) {
      const x = (c + (r & 1 ? shift : 0)) * dx, z = r * dz
      quad(tints[pick(r, c)], [[x + joint, z + joint], [x + dx - joint, z + joint], [x + dx - joint, z + dz - joint], [x + joint, z + dz - joint]])
    }
  }
  const cells = s => { for (let r = -9; r < 9; r++) for (let c = -9; c < 9; c++) { const x = (c + (r & 1) / 2) * s * 1.732, z = r * s * 1.5; quad(tints[Math.floor(roll() * tints.length)], Array.from({length: 6}, (_, k) => [x + sin(k * PI / 3) * s * .975, z + cos(k * PI / 3) * s * .975])) } }
  const wander = (from, to, tint, width, bends = 5) => {
    const path = Array.from({length: bends + 1}, (_, k) => { const t = k / bends, off = k % bends ? (roll() - .5) * .5 : 0; return [from[0] + (to[0] - from[0]) * t + off, .03, from[1] + (to[1] - from[1]) * t + off * .7] })
    line(w, 'light', tint, path, width)
  }
  const around = w.full(36, 24)

  if (['checker', 'slabs', 'planks'].includes(kind)) {
    if (kind === 'checker') grid(.92, .92, 0, (r, c) => (r + c) & 1)
    else if (kind === 'slabs') grid(1.5, .98, .5, (r, c) => (r * 5 + c * 3 + 80) % tints.length)
    else grid(2.6, .36, .37, (r, c) => (r * 7 + c * 5 + 120) % tints.length)
  } else if (['fissures', 'moss', 'nodes', 'shards'].includes(kind)) cells(kind === 'nodes' ? .7 : .58)
  else rows(around, kind === 'rainbow' ? [0, 1.5, 3, 4.4, 5.4, 6.4] : [0, 1.1, 2.2, 3.2, 4.15, 5, 5.75, 6.4])

  switch (kind) {
    case 'waves': for (const r of [2.2, 2.9, 3.6]) line(w, 'light', r === 2.9 ? glow : 0x2f9c98, Array.from({length: w.full(73, 49)}, (_, i, n = w.full(72, 48)) => at(r + sin(i / n * TAU * 12) * .12, i / n * TAU)), .016); hoop('brass', trim, 4.1, .025); break
    case 'maze': {
      for (const [k, r] of [1.9, 2.35, 2.8, 3.25, 3.7].entries()) { const gap = k * 2.3; w.arc('brass', trim, [HUB[0], .03, HUB[1]], r, .026, gap + .28, gap + TAU - .28, down); for (const a of [gap + .28, gap + 2.4, gap + 4.1]) if (k < 4) w.rod('brass', trim, at(r, -a, .03), at(r + .45, -a, .03), .024) }
      break
    }
    case 'cross': ring(4, a => { for (const s of [-.12, .12]) w.rod('brass', trim, at(1.5, a + s), at(4.3, a + s * .36), .024); for (let k = 0; k < 5; k++) w.gem('light', k % 2 ? accent : glow, at(1.9 + k * .55, a), [.07, .012, .07]) }); hoop('brass', trim, 1.62, .028); ring(8, (a, i) => w.panel('brass', i % 2 ? trim : stone[2], [at(1.55, a - .1, .036), at(i % 2 ? 2 : 2.6, a, .036), at(1.55, a + .1, .036)], [0, 1, 2])); break
    case 'checker': for (const r of [2, 2.2]) hoop('brass', trim, r, .022); ring(24, (a, i) => w.rod('brass', i % 2 ? trim : accent, at(2, a), at(2.2, a + TAU / 24), .015)); break
    case 'fissures': {
      const heat = [glow, accent, spark]
      ring(w.full(11, 8), (a, i) => wander([HUB[0] + cos(a) * 1.7, HUB[1] + sin(a) * 1.6], [DECK.x + cos(a + .2) * 5.9, DECK.z + sin(a + .2) * 5.2], heat[i % 2], .032 + i % 3 * .008, 6)); hoop('light', heat[0], 1.62, .03); hoop('brass', trim, 1.74, .04)
      break
    }
    case 'rays': ring(24, (a, i) => { const r = i % 2 ? 3 : 4.1; w.panel('brass', i % 2 ? stone[2] : trim, [at(1.6, a - .06, .036), at(r, a, .036), at(1.6, a + .06, .036)], [0, 1, 2]); w.gem('light', i % 2 ? accent : glow, at(r + .1, a), [.05, .012, .05]) }); hoop('brass', trim, 1.58, .035); hoop('brass', trim, 4.35, .02); break
    case 'rings': for (const [r, q] of [[1.75, .03], [2.9, .018], [3.02, .018], [4.1, .028]]) hoop('brass', trim, r, q); ring(24, (a, i) => w.gem('light', i % 3 ? glow : accent, at(i % 2 ? 2.96 : 3.55, a), [.06, .014, .06])); break
    case 'shards': for (let k = 0; k < w.full(26, 17); k++) { const a = k * 2.4, r = 1.8 + k * .11, t = roll() * TAU, q = .22 + roll() * .34; w.panel(k % 3 ? 'marble' : 'light', k % 3 ? stone[1 + k % 2] : k % 2 ? 0x5a3f9e : 0x2f6b62, [0, 2.3, 4].map(u => at(0, 0).map((v, j) => v + (j === 1 ? .002 + k * .0004 : 0)).map((v, j) => j === 0 ? v + cos(a) * r + cos(t + u) * q : j === 2 ? v + sin(a) * r + sin(t + u) * q : v)), [0, 2, 1]) } hoop('brass', trim, 1.6, .028); break
    case 'star': ring(8, a => { w.panel('light', 0x3a1f78, [at(1.5, a - .3, .03), at(3.7, a, .03), at(1.5, a + .3, .03)], [0, 1, 2]); w.rod('light', glow, at(1.5, a - .3), at(3.7, a), .014); w.rod('light', glow, at(1.5, a + .3), at(3.7, a), .014); w.gem('light', spark, at(3.8, a), [.06, .014, .06]) }); hoop('brass', trim, 1.56, .034); hoop('brass', trim, 4.05, .024); break
    case 'knot': for (const s of [0, 1, 2]) line(w, 'brass', s === 1 ? stone[2] : trim, Array.from({length: w.full(97, 65)}, (_, i, n = w.full(96, 64)) => at(2.7 + sin(i / n * TAU * 8 + s * TAU / 3) * .42, i / n * TAU)), .024); hoop('brass', trim, 2.08, .02); hoop('brass', trim, 3.32, .02); break
    case 'lotus': for (const [r, l, n, tint] of [[2.5, 1.3, 12, stone[2]], [1.6, 1.1, 12, trim]]) ring(n, a => { const o = a + (r > 2 ? PI / n : 0), y = r > 2 ? .03 : .036; w.panel('brass', tint, [at(r, o, y), at(r + l * .5, o - .2, y), at(r + l, o, y), at(r + l * .5, o + .2, y)], [0, 1, 2, 0, 2, 3]); w.gem('light', r > 2 ? accent : glow, at(r + l * .5, o), [.05, .014, .05]) }); hoop('brass', trim, 1.56, .035); hoop('brass', trim, 4, .025); break
    case 'slabs': hoop('brass', trim, 1.8, .03); ring(16, (a, i) => w.rod(i % 4 ? 'brass' : 'light', i % 4 ? trim : glow, at(1.8, a), at(i % 4 ? 2 : 2.35, a), .018)); hoop('brass', trim, 2.4, .02); break
    case 'planks': for (const r of [1.8, 2.5]) hoop('brass', trim, r, .03); for (let i = 0; i < 16; i++) { const a = i / 16 * TAU, m = (u, v) => at(1.95 + v * .4, a + u * .13); w.rod('light', glow, m(0, 0), m(0, 1), .014); w.rod('light', glow, m(0, i % 3 / 3 + .3), m(i % 2 ? 1 : -1, i % 3 / 3), .012) } break
    case 'orbits': for (const [k, r] of [1.8, 2.35, 3.05, 3.9].entries()) { hoop('brass', k % 2 ? stone[2] : trim, r, .018); const a = k * 2.2 + .5; w.ball('light', [glow, accent, spark][k % 3], at(r, a, .02), [.12, .03, .12], .8); w.arc('light', accent, at(r, a, .03), .2, .01, 0, TAU, down) } ring(w.full(48, 24), (a, i) => w.rod('brass', trim, at(3.9, a), at(i % 4 ? 4 : 4.15, a), .012)); break
    case 'rainbow': hues.forEach((c, k) => w.arc('light', c, [HUB[0], .024, HUB[1]], 2.1 + k * .13, .04, 0, TAU, down)); hoop('marble', stone[2], 1.98, .05); hoop('marble', stone[2], 2.9, .05); break
    case 'nodes': { const p = Array.from({length: 16}, (_, k) => at(1.9 + (k * 5 % 4) * .7, k * TAU / 16)); p.forEach((q, k) => { w.gem('light', k % 3 ? glow : accent, q, [.09, .018, .09]); w.rod('light', 0x6a4fae, q, p[(k + 1) % 16], .012); w.rod('light', 0x6a4fae, q, p[(k + 5) % 16], .009) }); hoop('brass', trim, 1.6, .03); break }
    case 'moss': for (let k = 0; k < w.full(9, 6); k++) { const a = k * TAU / w.full(9, 6), r = [1.7, 2.3, 2.9, 3.6]; line(w, 'light', k % 2 ? glow : 0x4f9a4a, [at(r[0], a), at(r[1], a), at(r[2], a + .22), at(r[3], a + .22)], .016); w.gem('light', spark, at(r[3], a + .22), [.055, .015, .055]) } for (let k = 0; k < w.full(16, 10); k++) { const a = k * 2.4, r = 4.6 + k % 4 * .35; w.ball('leaf', w.p.moss[k % 3], [DECK.x + cos(a) * r, .005, DECK.z + sin(a) * r * .9], [.34 + k % 3 * .1, .035, .3], .8) } hoop('brass', trim, 1.6, .025); break
    case 'locks': for (const r of [1.75, 2.75]) hoop('brass', trim, r, .04); ring(12, (a, i) => { const c = at(2.25, a); w.arc('light', i % 3 ? glow : accent, c, .17, .018, 0, TAU, down); w.rod('light', i % 3 ? glow : accent, at(2.25, a), at(2.62, a), .02) }); break
  }
}

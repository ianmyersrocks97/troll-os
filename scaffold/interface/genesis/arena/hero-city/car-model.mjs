// The cars, ported from MOM Inc.'s city: city-pin-b42edd3/src/vehicles/build.ts and scenes/characters/rides.json (own work).
// One lofted hull and one glasshouse from a side profile, so every ride has its own outline. Nose at -z, wheels on y = 0, metres.
import * as THREE from 'spatial-three'
import {parts} from './kit.mjs'

const PI = Math.PI
export const RIDES = Object.freeze({
  meridian: {len: 5.1, wid: 1.96, gc: .16, wr: .34, ww: .27, wb: 3, top: [[0, .78], [.2, .86], [.45, .8], [.78, .74], [.9, .6], [1, .46]], cab: [.2, .38, .6, .76, 1.16], fx: ['ducktail'], tail: .9, nose: .8, haunch: 1.05, gh: .95, lift: [.08, .1], lamps: 'strip'},
  starfall: {len: 5, wid: 2.12, gc: .14, wr: .34, ww: .31, wb: 3, top: [[0, .74], [.3, .76], [.6, .7], [.8, .68], [1, .42]], cab: [.3, .46, .62, .78, 1.12], fx: ['spoiler'], tail: .9, nose: .68, haunch: 1.07, gh: .88, lift: [.05, .08], lamps: 'cross'},
  bastion: {len: 4.7, wid: 2.04, gc: .3, wr: .4, ww: .3, wb: 2.9, top: [[0, 1], [.2, 1.02], [.55, 1], [.8, .96], [.94, .9], [1, .8]], cab: [.1, .14, .64, .76, 1.5], fx: ['rails', 'bullbar'], tail: .96, nose: .9, haunch: 1.03, gh: .92, lift: [.1, .16], lamps: 'blocks'},
  contrail: {len: 5.2, wid: 1.94, gc: .2, wr: .33, ww: .25, wb: 3.1, top: [[0, .74], [.3, .9], [.6, .8], [.82, .68], [1, .44]], cab: [.24, .38, .64, .8, 1.22], fx: ['fin'], tail: .85, nose: .7, haunch: 1.04, gh: .9, lift: [.06, .1], lamps: 'cluster'},
  tbeam: {len: 5.3, wid: 1.98, gc: .3, wr: .42, ww: .28, wb: 3.2, top: [[0, .82], [.4, .82], [.46, 1], [.8, .96], [1, .84]], cab: [.5, .54, .74, .88, 1.56], fx: ['bed'], tail: 1, nose: .92, haunch: 1.03, gh: .94, lift: [.1, .16], lamps: 'tee'},
  gibbous: {len: 4.5, wid: 1.94, gc: .22, wr: .36, ww: .26, wb: 2.7, top: [[0, .8], [.5, .86], [.8, .78], [1, .58]], cab: [.1, .3, .68, .86, 1.4], fx: [], tail: .92, nose: .84, haunch: 1.04, gh: .96, lift: [.06, .08], lamps: 'strip'},
  hingeline: {len: 5, wid: 2.02, gc: .28, wr: .38, ww: .28, wb: 3, top: [[0, 1.24], [.85, 1.24], [1, .94]], cab: [.04, .08, .84, .94, 1.7], fx: ['rails'], tail: .98, nose: .86, haunch: 1.02, gh: .94, lift: [.1, .14], lamps: 'blocks'},
})
export const GARAGE = Object.freeze({
  body: ['meridian', 'starfall', 'bastion', 'contrail', 'tbeam'], paint: ['crimson', 'violet', 'teal', 'gold', 'midnight', 'ivory', 'lime', 'ember'],
  wheels: ['spokes', 'slab', 'turbine', 'hex', 'star'], neon: ['cyan', 'pink', 'gold', 'lime', 'violet', 'off'], roof: ['none', 'siren', 'jets', 'radar', 'wing', 'genie'],
})
export const PAINTS = Object.freeze({crimson: '#c2183c', violet: '#6a35d6', teal: '#0c7f86', gold: '#e09a1c', midnight: '#151a3a', ivory: '#d9d2c4', lime: '#5fc21e', ember: '#e24a10'})
export const NEONS = Object.freeze({cyan: '#30e6ff', pink: '#ff3fb4', gold: '#ffb02e', lime: '#8dff3a', violet: '#9a5cff', off: '#000000'})

const lerpAt = (list, t) => { for (let i = 1; i < list.length; i++) if (t <= list[i][0]) { const [a, y] = list[i - 1], [b, z] = list[i]; return y + (z - y) * (t - a) / Math.max(1e-6, b - a) } return list.at(-1)[1] }
function loft(rings, pick, cap) {               // rings of points along the car, joined by flat faces
  const out = {}, all = rings.flatMap(r => r.p.map(([x, y]) => new THREE.Vector3(x, y, r.z))), c = all.reduce((m, v) => m.add(v), new THREE.Vector3()).multiplyScalar(1 / all.length)
  const tri = (key, p, q, r, from) => {
    const n = q.clone().sub(p).cross(r.clone().sub(p)), g = p.clone().add(q).add(r).multiplyScalar(1 / 3).sub(from), [u, v] = n.dot(g) < 0 ? [r, q] : [q, r]
    for (const a of [p, u, v]) (out[key] ??= []).push(a.x, a.y, a.z)
  }
  const at = (i, k) => { const [x, y] = rings[i].p[k % rings[i].p.length]; return new THREE.Vector3(x, y, rings[i].z) }
  for (let i = 0; i + 1 < rings.length; i++) {
    const k = rings[i].p.length, mid = new THREE.Vector3(0, [...rings[i].p, ...rings[i + 1].p].reduce((s, q) => s + q[1], 0) / (k * 2), (rings[i].z + rings[i + 1].z) / 2)
    for (let e = 0; e < k; e++) { const key = pick(i, e); if (key) { tri(key, at(i, e), at(i, e + 1), at(i + 1, e + 1), mid); tri(key, at(i, e), at(i + 1, e + 1), at(i + 1, e), mid) } }
  }
  if (cap) for (const i of [0, rings.length - 1]) for (let k = 1; k + 1 < rings[i].p.length; k++) tri(cap, at(i, 0), at(i, k), at(i, k + 1), c)
  return Object.fromEntries(Object.entries(out).map(([k, v]) => { const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(v, 3)); g.computeVertexNormals(); return [k, g] }))
}
function bar(a, b, th) {
  const d = new THREE.Vector3(...b).sub(new THREE.Vector3(...a)), g = new THREE.BoxGeometry(th, th, d.length())
  g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), d.clone().normalize()))
  return g.translate((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2)
}
const LAMPS = {                                 // [x, y, wide, high, turn] in half widths; mirrored
  strip: {mid: [[0, 0, 1.9, .07]], half: [[.95, 0, .08, .17]]}, cross: {mid: [], half: [[.62, 0, .5, .055, .42], [.62, 0, .5, .055, -.42]]},
  blocks: {mid: [], half: [[.34, 0, .19, .12], [.58, 0, .19, .12], [.82, 0, .19, .12]]}, cluster: {mid: [], half: [[.45, .05, .12, .08], [.65, .05, .12, .08], [.85, .05, .12, .08], [.55, -.06, .3, .04]]},
  tee: {mid: [[0, .09, 1.7, .07]], half: [[.86, -.02, .1, .2]]},
}
const PAINT = {metal: .55, rough: .24, paint: 1}, TRIM = {metal: .3, rough: .55}, NEON = {glow: 2.4, paint: 2}

export function buildBody(name, {wheels = false} = {}) {
  const e = RIDES[name], {len: L, wid: W, gc, top, cab: [c0, c1, c2, c3, roofY], tail, nose, haunch, gh, fx} = e, k = parts(), z = t => L / 2 - t * L, belt = t => lerpAt(top, t)
  const tR = .5 - e.wb / (2 * L), tF = .5 + e.wb / (2 * L), wide = [[0, tail], [tR, haunch], [.5, 1], [tF, 1 + (haunch - 1) * .6], [1, nose]]
  const plan = t => { for (let i = 1; i < 5; i++) if (t <= wide[i][0]) { const [a, p] = wide[i - 1], [b, q] = wide[i], u = (t - a) / (b - a); return (p + (q - p) * u * u * (3 - 2 * u)) * W / 2 } return nose * W / 2 }
  const lift = t => e.lift[0] * Math.max(0, 1 - t / .05) + e.lift[1] * Math.max(0, (t - .95) / .05), glass = t => plan(t) * .78 * gh
  const ts = [...new Set([0, .03, .05, tR - .09, tR - .045, tR, tR + .045, tR + .09, .5, tF - .09, tF - .045, tF, tF + .045, tF + .09, .95, .97, 1, ...top.map(p => p[0])].map(t => Math.round(Math.min(1, Math.max(0, t)) * 1000) / 1000))].sort((a, b) => a - b)
  // Wheel arches: the sill rises over each wheel.
  const arch = t => Math.max(0, ...[tR, tF].map(a => { const d = (t - a) * L, r = e.wr * 1.18; return Math.abs(d) < r ? Math.sqrt(r * r - d * d) + e.wr - gc : 0 }))
  const hull = loft(ts.map(t => {
    const w = plan(t), h = belt(t), y0 = gc + lift(t), d = h - y0, low = Math.min(h - .12, y0 + arch(t)), at = y => Math.max(low, y), half = [[w * .86, low], [w, at(y0 + d * .22)], [w, at(y0 + d * .62)], [w * .96, at(y0 + d * .86)], [w * .78, h]]
    return {z: z(t), p: [...half, ...half.map(([x, y]) => [-x, y]).reverse()]}
  }), (_, n) => n === 9 ? null : 'body', 'body')
  const house = loft([c0, c1, c2, c3].map((t, i) => { const w = glass(t), y = i === 1 || i === 2 ? roofY : belt(t) - .02, wt = i === 1 || i === 2 ? w * .74 : w; return {z: z(t), p: [[w, belt(t) - .02], [wt, y], [-wt, y], [-w, belt(t) - .02]]} }), (seg, n) => n === 3 ? null : n === 1 && seg === 1 ? 'roof' : 'glass', null)
  k.add(hull.body, '#fff', PAINT); k.add(house.roof, '#fff', PAINT); k.add(house.glass, '#05070d', {metal: .7, rough: .07})
  for (const s of [-1, 1]) {
    k.add(bar([s * glass(c3), belt(c3), z(c3)], [s * glass(c2) * .74, roofY, z(c2)], .08), '#fff', PAINT); k.add(bar([s * glass(c0), belt(c0), z(c0)], [s * glass(c1) * .74, roofY, z(c1)], .1), '#fff', PAINT)
    k.add(bar([s * glass(.45) * .97, belt(.45), z((c1 + c2) / 2 - .02)], [s * glass(.5) * .75, roofY, z((c1 + c2) / 2)], .07), '#fff', PAINT)
    k.slab(.12, .09, .16, s * (glass(c3) + .12), belt(c3) + .16, z(c3) + .08, '#fff', PAINT)
    k.slab(.02, .025, .2, s * (plan(.45) + .004), belt(.45) - .16, z(.42), '#d8d8e0', {metal: .9, rough: .2})
    k.slab(.012, belt(.5) - gc - .22, .022, s * (plan(c3) + .003), (belt(.5) + gc) / 2, z(c3 - .01), '#020204', TRIM); k.slab(.012, belt(.5) - gc - .22, .022, s * (plan(.35) + .003), (belt(.5) + gc) / 2, z(c1 - .02), '#020204', TRIM)
    k.slab(.05, .07, e.wb - e.wr * 2.5, s * (plan(.5) - .02), gc + .03, 0, '#0b0a10', TRIM); k.slab(.03, .03, e.wb - e.wr * 2.6, s * (plan(.5) + .015), gc + .02, 0, '#fff', NEON)
    for (const t of [tR, tF]) k.add(new THREE.CylinderGeometry(e.wr * 1.1, e.wr * 1.1, .5, 16, 1, false).rotateZ(PI / 2), '#020204', {rough: 1, at: [s * (plan(t) - .34), e.wr, z(t)]})
  }
  k.slab(W * tail * .94, .13, .16, 0, gc + lift(0) + .06, L / 2 - .03, '#0b0a10', TRIM); k.slab(W * nose * .94, .13, .16, 0, gc + lift(1) + .06, -L / 2 + .03, '#0b0a10', TRIM)
  k.slab(W * nose * .5, .11, .05, 0, gc + lift(1) + (belt(1) - gc) * .3, -L / 2 - .01, '#050508', TRIM)
  k.slab(W * nose * .62, .025, .04, 0, gc + lift(1) + .01, -L / 2 - .03, '#fff', NEON); k.slab(W * tail * .62, .025, .04, 0, gc + lift(0) + .01, L / 2 + .03, '#fff', NEON)
  for (const [end, way, y, c, glow] of [[nose, -1, gc + (top.at(-1)[1] - gc) * .68, '#fff0d8', 5], [tail, 1, gc + (top[0][1] - gc) * .66, '#ff1a22', 3.2]]) {
    const hw = W * end / 2 * .84, {mid, half} = LAMPS[e.lamps]
    for (const [x, dy, w, h, turn = 0] of [...mid, ...half, ...half.map(([x, dy, w, h, t = 0]) => [-x, dy, w, h, -t])]) k.add(new THREE.BoxGeometry(w * hw, h, .05), c, {glow, at: [x * hw, y + dy, way * (L / 2 + .015)], turn: [0, 0, turn]})
  }
  const tr = top[0][1], paint = (...a) => k.slab(...a, '#fff', PAINT)
  for (const f of fx) {
    if (f === 'spoiler') { paint(plan(.06) * 1.8, .06, .34, 0, tr + .3, L / 2 - .15); for (const s of [-1, 1]) paint(.07, .3, .2, s * plan(.06) * .68, tr + .14, L / 2 - .15) }
    if (f === 'fin') { paint(.06, .46, .95, 0, tr + .25, L / 2 - .6); paint(W * .5, .05, .36, 0, tr + .48, L / 2 - .35) }
    if (f === 'ducktail') k.add(new THREE.BoxGeometry(plan(.04) * 1.8, .05, .34), '#fff', {...PAINT, at: [0, tr + .045, L / 2 - .12], turn: [-.28, 0, 0]})
    if (f === 'rails') for (const s of [-1, 1]) k.slab(.06, .07, (c2 - c1) * L * 1.05, s * glass(c2) * .7, roofY + .1, (z(c1) + z(c2)) / 2, '#15141c', TRIM)
    if (f === 'bullbar') { k.slab(W * nose * .8, .07, .09, 0, gc + .38, -L / 2 - .2, '#a5a5b5', {metal: .9, rough: .25}); for (const s of [-1, 1]) k.slab(.07, .3, .09, s * W * nose * .3, gc + .22, -L / 2 - .19, '#a5a5b5', {metal: .9, rough: .25}) }
    if (f === 'bed') { for (const s of [-1, 1]) paint(.06, .2, c0 * L, s * (plan(.2) - .05), tr + .1, (L / 2 + z(c0)) / 2); paint(plan(.02) * 1.9, .2, .06, 0, tr + .1, L / 2 - .03) }
  }
  if (wheels) for (const w of wheelPlaces(name)) wheelParts(k, 'slab', e.wr, e.ww, w)
  return k.bake()
}
export const wheelPlaces = name => { const e = RIDES[name]; return [[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([x, z]) => [x * (e.wid / 2 - e.ww / 2 + .02), e.wr, z * e.wb / 2]) }
export const roofPlace = name => { const e = RIDES[name], t = (e.cab[1] + e.cab[2]) / 2; return [0, e.cab[4], e.len / 2 - t * e.len] }
function wheelParts(k, style, r, w, [x, y, z] = [0, 0, 0]) {
  const RIM = {metal: .95, rough: .22}, axle = g => g.rotateZ(PI / 2), at = [x, y, z]
  k.add(axle(new THREE.CylinderGeometry(r, r, w, 22)), '#0a0a0d', {rough: .9, metal: 0, at}); k.add(axle(new THREE.CylinderGeometry(r * .72, r * .72, w + .012, 22)), '#17161f', {...RIM, rough: .5, at})
  for (const s of [-1, 1]) {
    const face = x + s * (w / 2 + .014), spoke = (a, r0, r1, th, skew = 0) => k.add(bar([face, y + r0 * Math.sin(a), z + r0 * Math.cos(a)], [face, y + r1 * Math.sin(a + skew), z + r1 * Math.cos(a + skew)], th), '#c9c9d6', RIM)
    if (style === 'spokes') for (let i = 0; i < 5; i++) spoke(i * PI * .4 + PI / 2, .03, r * .7, .042)
    if (style === 'turbine') for (let i = 0; i < 9; i++) spoke(i * PI * 2 / 9, r * .16, r * .7, .034, .5)
    if (style === 'star') for (let i = 0; i < 10; i++) spoke(i * PI * .2, .03, r * .74, i % 2 ? .022 : .05)
    if (style === 'hex') for (let i = 0; i < 6; i++) { const a = i * PI / 3, b = a + PI / 3; k.add(bar([face, y + r * .66 * Math.sin(a), z + r * .66 * Math.cos(a)], [face, y + r * .66 * Math.sin(b), z + r * .66 * Math.cos(b)], .045), '#c9c9d6', RIM); spoke(a, .02, r * .3, .04) }
    if (style === 'slab') k.add(axle(new THREE.CylinderGeometry(r * .62, r * .58, .03, 22)), '#a8a8b8', {...RIM, at: [face, y, z]})
    k.add(new THREE.TorusGeometry(r * .75, .013, 5, 26).rotateY(PI / 2), '#fff', {...NEON, at: [face, y, z]}); k.add(axle(new THREE.CylinderGeometry(r * .12, r * .12, .05, 10)), '#fff', {...NEON, glow: 1, at: [face, y, z]})
  }
}
export function buildWheel(name, style) { const k = parts(), e = RIDES[name]; wheelParts(k, style, e.wr, e.ww); return k.bake() }
export function buildRoof(gadget) {
  const k = parts(), dark = '#14131b', chrome = {metal: .9, rough: .25}
  if (gadget === 'siren') { k.slab(1, .06, .26, 0, .04, 0, dark, TRIM); k.slab(.42, .13, .2, -.26, .13, 0, '#ff1f2e', {glow: 3.4}); k.slab(.42, .13, .2, .26, .13, 0, '#2f6bff', {glow: 3.8}) }
  if (gadget === 'jets') for (const s of [-1, 1]) { k.tube(.13, .16, 1, s * .32, .17, .1, '#8d8da0', {...chrome, turn: [PI / 2, 0, 0], sides: 16}); k.tube(.1, .1, .02, s * .32, .17, .61, '#ff8a2a', {glow: 6, turn: [PI / 2, 0, 0], sides: 16}); k.slab(.04, .1, .5, s * .32, .04, .1, dark, TRIM) }
  if (gadget === 'radar') { k.tube(.05, .09, .22, 0, .1, 0, dark, TRIM); k.add(new THREE.SphereGeometry(.34, 18, 8, 0, PI * 2, 0, 1), '#d8d8e4', {...chrome, at: [0, .02, 0], turn: [.0, 0, 0]}); k.ball(.05, 0, .5, 0, '#fff', NEON); k.tube(.012, .012, .3, 0, .34, 0, '#ddd', chrome) }
  if (gadget === 'wing') { k.slab(1.75, .05, .42, 0, .42, .5, '#fff', PAINT); for (const s of [-1, 1]) { k.slab(.05, .4, .26, s * .5, .2, .5, dark, TRIM); k.slab(.04, .22, .46, s * .87, .42, .5, '#fff', PAINT) } k.slab(1.6, .02, .03, 0, .45, .72, '#fff', NEON) }
  if (gadget === 'genie') { const gold = {metal: 1, rough: .22}; k.add(new THREE.SphereGeometry(.24, 20, 12), '#e2a63a', {...gold, at: [0, .2, 0], size: [1, .62, 1.35]}); k.tube(.09, .17, .08, 0, .04, 0, '#e2a63a', {...gold, sides: 18}); k.add(new THREE.ConeGeometry(.085, .42, 14), '#e2a63a', {...gold, at: [0, .27, -.42], turn: [-1.15, 0, 0]}); k.add(new THREE.TorusGeometry(.13, .026, 8, 20), '#e2a63a', {...gold, at: [0, .24, .36], turn: [0, PI / 2, 0]}); k.ball(.055, 0, .4, 0, '#e2a63a', gold); k.ball(.05, 0, .37, -.62, '#fff', NEON) }
  if (gadget === 'none') k.slab(.001, .001, .001, 0, 0, 0, dark)
  return k.bake()
}

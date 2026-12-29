// Things to mess with about the house, in the city and on the meadow: the 50 roster aliens as figures, things and furniture from Haunt, a chess table.
// This file says what they are and where they stand; holdables.js lets his hands at them. Placed from a seed, so they are where they were last time.
import {ALIENS, ITEMS} from './toy-list.js'
import {loadBody} from './still-body.js'

/** Colours of the owner's roster board. Meditation is black there; here lilac, or it would be a hole in the picture. */
export const GROUPS = {Meditation: '#b9a2ee', Cardio: '#ff8a2a', 'Arms + Shoulders': '#4fd15a', Chest: '#3f8cff', Glutes: '#a24dff', Quads: '#ff6fc0', Yoga: '#ff4548', 'Martial Arts': '#ffd83a'}
export const LAMP_COLOURS = ['#ffc27a', '#70f5ff', '#ff6fc0', '#8dff6a', '#a07bff']
const clamp = (v, a, b) => Math.min(b, Math.max(a, v)), shapes = new Map()
/** Fingers are fitted once per shape: things of nearly the same size share one. */
const share = s => { const k = JSON.stringify(s); if (!shapes.has(k)) shapes.set(k, s); return shapes.get(k) }, mm = v => Math.round(v / .004) * .004

/** How a hand takes a thing of this size: a long one like a handle, any other from around it, one that lies flat from above. long: its longest side in metres. */
export function kindOf({name, size, long, heavy = .2, bounce = .2, colour = '#fff', ...rest}) {
  const s = long / Math.max(...size), [x, y, z] = size.map(v => v * s), [a, b, c] = [x, y, z].sort((p, q) => q - p), out = {name, heavy, bounce, colour, roll: 6, stays: true, high: y, rest: y / 2, ...rest}
  if (a > b * 1.45) return {...out, lie: a !== y, along: a === y ? 'y' : a === x ? 'x' : 'z', shape: share({kind: 'rod', grip: 'bar', r: mm(clamp((b + c) * .23, .012, .044)), h: mm(a / 2)})}
  const flat = y < b * .5, half = v => mm(clamp(v * .43, .02, .052))
  return {...out, shape: share({kind: 'orb', grip: 'orb', radii: [half(x), half(y), half(z)], ...(flat && {flat})})}
}
const alien = ([name, group, body, size]) => kindOf({name, group, size, long: .18, bounce: .45, heavy: .15, colour: GROUPS[group], body: 'toy-' + body, proper: true})
const item = ([id, name, long, heavy, bounce, , size]) => kindOf({name, size, long, heavy, bounce, body: 'toy-' + id, painted: true})

// ---------------------------------------------------------------- chess
const FOOT = [[0, 0], [.019, 0], [.019, .006], [.012, .012]], MEN = {
  pawn: {h: .056, top: [[.007, .036], [.012, .04], [.012, .05], [.006, .056], [0, .056]]}, rook: {h: .064, top: [[.009, .046], [.015, .05], [.015, .064], [.009, .064], [.009, .058], [0, .058]]},
  knight: {h: .07, top: [[.01, .034], [.013, .038], [0, .04]], head: true}, bishop: {h: .078, top: [[.007, .05], [.012, .056], [.009, .068], [.003, .074], [.003, .078], [0, .078]]},
  queen: {h: .088, top: [[.008, .06], [.016, .08], [.01, .08], [.005, .088], [0, .088]]}, king: {h: .096, top: [[.008, .062], [.015, .08], [.006, .084], [.006, .096], [0, .096]]},
}
export const SQUARE = .064
const man = (type, white) => ({...kindOf({name: `${white ? 'white' : 'black'} ${type}`, size: [.036, MEN[type].h, .036], long: MEN[type].h, heavy: .1, bounce: .15, colour: white ? '#fff0d0' : '#8a6bff', man: type, snap: SQUARE}), rest: MEN[type].h / 2, high: MEN[type].h})
function manGeometry(THREE, type) {
  const m = MEN[type], V2 = ([x, y]) => new THREE.Vector2(x, y), g = new THREE.LatheGeometry([...FOOT, ...m.top].map(V2), 14)
  if (!m.head) return g.translate(0, -m.h / 2, 0)
  // A horse looks one way: neck and nose as one bent slab.
  const s = new THREE.Shape([[-.012, 0], [.01, 0], [.006, .012], [.018, .018], [.016, .026], [.002, .034], [-.012, .026]].map(V2)), head = new THREE.ExtrudeGeometry(s, {depth: .012, bevelEnabled: false}).translate(0, .036, -.006)
  const a = g.toNonIndexed(), out = new THREE.BufferGeometry(); for (const k of ['position', 'normal']) out.setAttribute(k, new THREE.BufferAttribute(new Float32Array([...a.attributes[k].array, ...head.attributes[k].array]), 3))
  a.dispose(); g.dispose(); head.dispose()
  return out.translate(0, -m.h / 2, 0)
}

// ---------------------------------------------------------------- what stands where
/** half, tall: its flat top, nothing at all for a bare place on the ground. room: how much ground it wants about its middle. */
const SORTS = {
  figures: {half: .44, tall: .82, room: 1.5, stop: .72}, chess: {half: .3, tall: .8, room: 1.4, stop: .62}, cabinet: {half: .3, tall: 1.2, room: 1.2, stop: .62}, door: {half: 0, tall: 0, room: 1.5, stop: .5}, chair: {half: 0, tall: 0, room: 1.1, stop: .55},
  crate: {half: .32, tall: .56, room: .95, stop: .62}, lamp: {half: 0, tall: 0, room: .7, stop: .3}, shrub: {half: 0, tall: 0, room: .9, stop: .45}, ground: {half: 0, tall: 0, room: .4, stop: 0},
}
/** Three neighbourhoods. Big things choose their place first, small ones go on the crates and what is left lies between. */
export const ZONES = [
  {at: 'h', x: 32, z: 42, r: 14, groups: ['Quads', 'Glutes', 'Cardio'], sorts: {chess: 1, cabinet: 1, door: 1, chair: 1, crate: 3, lamp: 2, shrub: 3}},
  {at: 'c', x: -40, z: -11, r: 22, groups: ['Martial Arts', 'Arms + Shoulders'], sorts: {cabinet: 1, door: 1, chair: 1, crate: 3, lamp: 3, shrub: 3}},
  {at: 'm', x: 46, z: -14, r: 20, groups: ['Meditation', 'Yoga', 'Chest'], sorts: {cabinet: 1, door: 1, chair: 2, crate: 3, lamp: 2, shrub: 6}},
]
const random = seed => () => { seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296 }
const rows = (list, wide, step) => list.map((k, i) => { const across = Math.min(wide, list.length - Math.floor(i / wide) * wide); return [k, (i % wide - (across - 1) / 2) * step, (Math.floor(i / wide) - (Math.ceil(list.length / wide) - 1) / 2) * step] })
/** free(x, z, r): may something stand there. keep: [{x, z, r}] stays empty. A place that is not free is left out, never forced. */
export function placeToys({free = () => true, keep = [], seed = 1228} = {}) {
  const out = []; keep = keep.filter(k => Number.isFinite(k.x + k.z + k.r))      // a new player has no place yet
  const spot = (zone, sort, n) => {                                // every thing throws its own dice: one that has to move does not move the others
    const R = random(seed + n * 7919 + zone.at.charCodeAt(0) * 104729), r = SORTS[sort].room
    for (let i = 0; i < 90; i++) {
      const a = R() * 2 * Math.PI, d = Math.sqrt(R()) * zone.r * Math.min(1, .45 + i / 60), x = zone.x + Math.cos(a) * d, z = zone.z + Math.sin(a) * d, yaw = R() * 2 * Math.PI
      if ([...keep, ...out].every(o => Math.hypot(o.x - x, o.z - z) > r + (o.room ?? o.r)) && free(x, z, r * .7)) return {x, z, yaw}
    }
    return null
  }
  const cups = ITEMS.filter(i => i[5] === 'b').map(item)
  ZONES.forEach((zone, z) => {
    let n = 0
    const put = (sort, more = {}) => { const at = spot(zone, sort, ++n); if (at) out.push({sort, ...SORTS[sort], on: [], ...at, ...more}); return !!at }
    const loose = ITEMS.filter(i => i[5] === zone.at).map(item)
    for (const g of zone.groups) { const all = ALIENS.filter(a => a[1] === g).map(alien); put('figures', {label: g, colour: GROUPS[g], on: rows(all, all.length > 4 ? all.length > 9 ? 4 : 3 : 2, .22)}) }
    for (const [sort, count] of Object.entries(zone.sorts)) for (let i = 0; i < count; i++) {
      if (sort === 'chess') { const back = ['rook', 'knight', 'bishop', 'queen', 'king', 'bishop', 'knight', 'rook'], at = v => (v - 3.5) * SQUARE; put(sort, {on: back.flatMap((t, x) => [[man(t, false), at(x), at(0)], [man('pawn', false), at(x), at(1)], [man('pawn', true), at(x), at(6)], [man(t, true), at(x), at(7)]])}) }
      else if (sort === 'cabinet') { const mine = cups.filter((_, i) => i % ZONES.length === z); put(sort, {on: mine.map((k, i) => [k, (i - (mine.length - 1) / 2) * .17, .02, .66])}) }
      else if (sort === 'crate') { const take = loose.splice(0, 4); if (!put(sort, {on: rows(take, 2, .27)})) loose.push(...take) }
      else put(sort, {lit: i % 2 === 0})
    }
    for (const k of loose) put('ground', {on: [[k, 0, 0, 0]]})
  })
  return out
}

/** The shape of one thing, in metres, its middle on 0; the long side of what is held like a handle runs along y. */
export function toyGeometry({THREE, loader, bytesOf}) {
  return async k => {
    if (k.man) return manGeometry(THREE, k.man)
    const g = await loadBody({THREE, loader, bytesOf, id: k.body, painted: k.painted})
    g.scale(k.high, k.high, k.high)
    if (k.rest) g.translate(0, -k.high / 2, 0)
    if (k.along === 'z') g.rotateY(Math.PI / 2)
    if (k.lie) g.rotateZ(-Math.PI / 2)
    return g
  }
}

/** Builds what stands there into s.group. Gives back what a hand can work: {name, verb, at: [x, y, z], show(k, dt)}; k glides to 1 when it is on. later(kind, material, parent) brings a loaded body. */
export function furnish({THREE, s, paint, later, lean}) {
  const wood = paint(s.sort === 'crate' ? '#c08a4e' : '#8a5a34', {cell: 7}), dark = paint('#4d3550', {cell: 7}), {group} = s
  wood.userData.surface = s.sort === 'crate' ? 'Shipping Crate' : 'Wooden Plank Flooring'
  dark.userData.surface = 'Wooden Plank Flooring'
  const slab = (w, h, d, x, y, z, m = wood, to = group) => { const o = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); o.position.set(x, y, z); o.castShadow = o.receiveShadow = !lean; to.add(o); return o }
  const turned = (x, y, z) => { const c = Math.cos(s.yaw), n = Math.sin(s.yaw); return [x * c + z * n, y, z * c - x * n] }
  if (s.sort === 'figures') {
    const own = paint(s.colour, {glow: .18, cell: 7}), w = s.half * 2
    slab(w * .7, .1, w * .7, 0, .05, 0, dark); slab(w * .5, s.tall - .2, w * .5, 0, s.tall / 2, 0, dark); slab(w, .06, w, 0, s.tall - .03, 0, dark)
    for (const k of [-1, 1]) { slab(w + .02, .03, .02, 0, s.tall - .03, k * s.half, own); slab(.02, .03, w + .02, k * s.half, s.tall - .03, 0, own) }
  }
  if (s.sort === 'chess') {
    slab(.4, .06, .4, 0, .03, 0); slab(.12, s.tall - .1, .12, 0, s.tall / 2, 0); slab(.6, .04, .6, 0, s.tall - .024, 0)
    for (const [odd, m] of [[0, paint('#b07b4c', {cell: 5})], [1, dark]]) {      // 32 squares of a colour in one piece
      const p = [], n = []; for (let i = 0; i < 64; i++) { if ((i + (i >> 3)) % 2 !== odd) continue; const x = ((i & 7) - 4) * SQUARE, z = ((i >> 3) - 4) * SQUARE, q = SQUARE; p.push(x, 0, z, x, 0, z + q, x + q, 0, z + q, x, 0, z, x + q, 0, z + q, x + q, 0, z); for (let k = 0; k < 6; k++) n.push(0, 1, 0) }
      const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(p, 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute(n, 3)); const o = new THREE.Mesh(g, m); o.position.y = s.tall; o.receiveShadow = !lean; group.add(o)
    }
  }
  if (s.sort === 'crate') {
    slab(.6, s.tall - .04, .6, 0, s.tall / 2, 0); const rim = paint('#8a5a34', {cell: 7})
    rim.userData.surface = 'Wooden Plank Flooring'
    rim.userData.detailMask = .65
    for (const y of [.05, s.tall - .05]) for (const k of [-1, 1]) { slab(.64, .08, .03, 0, y, k * .305, rim); slab(.03, .08, .64, k * .305, y, 0, rim) }
    for (const x of [-1, 1]) for (const z of [-1, 1]) slab(.05, s.tall, .05, x * .3, s.tall / 2, z * .3, rim)
  }
  if (s.sort === 'cabinet') {
    const t = s.tall
    slab(.6, .04, .5, 0, t - .02, 0); slab(.6, .3, .5, 0, .15, 0); slab(.6, .03, .5, 0, .645, 0); slab(.6, t - .3, .03, 0, t / 2 + .15, -.235); for (const k of [-1, 1]) slab(.03, t - .3, .5, k * .285, t / 2 + .15, 0)
    const leaf = new THREE.Group(); leaf.position.set(-.28, 0, .26); group.add(leaf)
    slab(.56, t - .34, .025, .28, t / 2 + .15, 0, paint('#a8703f', {cell: 7}), leaf); slab(.4, t - .52, .012, .28, t / 2 + .15, .016, wood, leaf); slab(.03, .1, .03, .5, .82, .03, paint('#f0b541', {metal: true, glow: .1}), leaf)
    return {name: 'cabinet', verb: 'open', shut: 'close', at: [.22, .82, .3], show: k => { leaf.rotation.y = -k * 1.95 }}
  }
  group.rotation.y = s.yaw
  if (s.sort === 'door') {
    const w = 1.1, h = 2.05, frame = paint('#c79a5b', {cell: 7}), leaf = new THREE.Group(); for (const k of [-1, 1]) slab(.12, h + .1, .16, k * (w / 2 + .06), h / 2 + .05, 0, frame); slab(w + .24, .12, .16, 0, h + .12, 0, frame); slab(w + .24, .04, .5, 0, .02, 0, frame)
    leaf.position.set(-w / 2, .04, 0); group.add(leaf); later({body: 'toy-door', high: h, painted: true}, {}, leaf, m => { m.scale.set(w / (.67 * h), 1, .35); m.position.x = w / 2 })
    return {name: 'door', verb: 'open', shut: 'close', at: turned(.4, 1.05, .1), show: (k, dt, t) => { leaf.rotation.y = -k * 1.8; s.stop = t.on ? 0 : .5 }}
  }
  if (s.sort === 'chair') {
    later({body: 'toy-chair', high: 1.05}, {colour: '#b07a45'}, group); let swing = 0, a = 0
    return {name: 'rocking chair', verb: 'rock', once: true, at: turned(0, .8, 0), tap: () => { swing = 1 }, show: (k, dt) => { swing *= Math.exp(-dt * .45); a += dt * 3.2; group.rotation.set(0, s.yaw, 0); group.rotateX(Math.sin(a) * .2 * swing) }}
  }
  if (s.sort === 'lamp') {
    const iron = paint('#6b5a80', {metal: true, cell: 6}); slab(.3, .06, .3, 0, .03, 0, iron); slab(.06, 1.75, .06, 0, .9, 0, iron); slab(.05, .05, .34, 0, 1.72, .15, iron)
    const at = turned(0, 1.45, .28), glass = []; later({body: 'toy-crescent-lantern', high: .46, painted: true}, {}, group, m => { m.position.set(0, 1.23, .28); glass.push(m.material) })
    let mode = s.lit ? 0 : -1
    const o = {name: 'lantern', verb: 'change', once: true, at, get colour() { return mode < 0 ? null : LAMP_COLOURS[mode] }, tap: () => { mode = mode + 1 >= LAMP_COLOURS.length ? -1 : mode + 1 }, show() { for (const m of glass) { if (o.colour) m.emissive.set(o.colour); m.userData.glow = o.colour ? .85 : 0 } }}
    return o
  }
  if (s.sort === 'shrub') {
    const R = random(Math.round(s.x * 131 + s.z * 17)), greens = ['#4f9a52', '#6fbf57'].map(c => paint(c, {cell: 9})), bloom = paint(LAMP_COLOURS[Math.floor(R() * 5)], {glow: .2})
    for (const foliage of greens) foliage.userData.surface = 'Broadleaf Forest Canopy'
    bloom.userData.surface = 'Wildflower Patch'
    bloom.userData.detailMask = .72
    for (let i = 0; i < 6; i++) { const a = i / 5 * 2 * Math.PI, r = i ? .26 : 0, o = new THREE.Mesh(new THREE.IcosahedronGeometry(i ? .2 + R() * .1 : .36, 1), greens[i % 2]); o.position.set(Math.cos(a) * r, i ? .2 : .36, Math.sin(a) * r); o.castShadow = !lean; group.add(o) }
    for (let i = 0; i < 7; i++) { const a = R() * 6.283, u = .3 + R() * .9; slab(.05, .05, .05, Math.cos(a) * Math.cos(u) * .39, .36 + Math.sin(u) * .37, Math.sin(a) * Math.cos(u) * .39, bloom) }
  }
  return null
}

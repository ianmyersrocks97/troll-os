// Small things that lie about where he walks, and what his hands do with them: take, carry, throw, catch, pinch, twist.
// Nothing is kept or saved. What goes missing comes home by itself. Sizes are real, in metres; the long axis of a thing is its y.
import {applyAsciiKeyLight} from './myr5-shading.js'
import {furnish} from './toys.js'
import {pickTarget} from '../../input/combatTracker.js'
import {createGrip, throwSpeed} from '../../input/handGrip.js'

const G = 9.8, STAND = {half: .3, tall: .95}
/** shape: what the fingers feel (gapTo in player-hands.js). rest: how high its middle lies. heavy: 0..1, the wrist gives. lie: it comes to rest on its side. */
export const KINDS = {
  stone: {name: 'stone', shape: {kind: 'orb', grip: 'orb', radii: [.043, .036, .038]}, rest: .036, heavy: 1, bounce: .14, roll: 5, colour: '#8f8aa0'},
  ball: {name: 'ball', shape: {kind: 'orb', grip: 'orb', radii: [.041, .041, .041]}, rest: .041, heavy: .15, bounce: .66, roll: 1.1, colour: '#e4572e'},
  crystal: {name: 'crystal', shape: {kind: 'rod', grip: 'bar', r: .021, h: .06, n: 6}, rest: .021, heavy: .35, bounce: .25, roll: 6, lie: true, colour: '#62e4d8', glow: .25},
  ring: {name: 'ring', shape: {kind: 'ring', grip: 'pinch', R: .026, t: .0045, flat: true, seat: [.139, .029, .05]}, rest: .0045, heavy: 0, bounce: .3, roll: 4, colour: '#f0b541', metal: true},
  coin: {name: 'coin', shape: {kind: 'rod', grip: 'pinch', r: .028, h: .0025, flat: true, seat: [.13, .029, .05]}, rest: .0025, heavy: 0, bounce: .3, roll: 4, colour: '#ffd166', metal: true},
  jar: {name: 'jar', shape: {kind: 'rod', grip: 'bar', r: .038, h: .048, seat: [.097, .02, .036]}, rest: .048, heavy: .5, bounce: .1, roll: 7, colour: '#3f8f86'},
  dial: {name: 'dial', shape: {kind: 'rod', grip: 'rim', r: .04, h: .012, flat: true}, fixed: true, heavy: 0, colour: '#c98f3c', metal: true},
}
const KNOB = {kind: 'orb', grip: 'orb', radii: [.036, .036, .036]}
const LID = {kind: 'rod', grip: 'rim', r: .04, h: .012, flat: true}, LID_UP = .06
/** Where they belong: a table by the house, one in the city, one on the meadow, a dial on a post. [kind, right, back] on the table. */
export const PLACES = [
  {x: 33.3, z: 43.2, on: [['jar', .13, -.1], ['ball', -.14, -.06], ['crystal', .02, .15]]}, {x: 30.9, z: 43.3, post: true, on: [['dial', 0, 0]]},
  {x: -40.3, z: -13, on: [['coin', -.12, .12], ['ring', .1, .14], ['stone', 0, -.12]]},
  {x: 47.6, z: -15.7, on: [['ball', -.13, .08], ['stone', .14, .06], ['crystal', 0, -.14]]},
]

// How his right hand comes to a thing and how it carries it: at, the thing's middle before his eyes; f, where the fingers point; p, where the palm looks. The left hand is its mirror.
const COME = {orb: {f: [-.15, -.45, -.9], p: [-.1, -.9, .45]}, bar: {f: [-.45, -.2, -.87], p: [-.85, -.1, .5]}, pinch: {f: [-.2, -.55, -.8], p: [-.1, -.8, .55]}}
const CARRY = {orb: {at: [.17, -.1, -.55], f: [-.35, .3, -.9], p: [-.75, .55, .35]}, bar: {at: [.15, -.1, -.55], f: [-.5, .25, -.83], p: [-.83, .05, .55]}, pinch: {at: [.13, -.05, -.5], f: [-.4, .8, -.45], p: [-.45, .15, .88]}}
const S = 1.1, REACH = 2.05, STOOP = 2.7, ARM = 1.15, SHUT_S = .15, WRIST = 1.5     // his hands are drawn a tenth larger than life (fp-viewmodel.js); a wrist turns no further
const smooth = k => k <= 0 ? 0 : k >= 1 ? 1 : k * k * (3 - 2 * k)

/** One step of falling, bouncing, rolling and lying still. b: {p, v, kind}. floor(x, z, y): the ground under it. wall(from, to): the axis it runs into, 'x', 'z' or null. */
export function fall(b, dt, floor, wall) {
  const {rest, bounce, roll} = b.kind, far = Math.hypot(b.v.x, b.v.y, b.v.z) * dt, n = Math.min(40, Math.max(1, Math.ceil(far / .03))), h = dt / n
  let hit = 0
  for (let i = 0; i < n; i++) {
    b.v.y -= G * h
    const to = {x: b.p.x + b.v.x * h, y: b.p.y + b.v.y * h, z: b.p.z + b.v.z * h}, w = wall(b.p, to)
    if (w) { hit = Math.max(hit, Math.abs(b.v[w])); b.v[w] *= -bounce; to[w] = b.p[w] }
    const g = floor(to.x, to.z, b.p.y) + rest
    if (to.y <= g) {
      to.y = g
      if (b.v.y < 0) { hit = Math.max(hit, -b.v.y); b.v.y = b.v.y < -.6 ? -b.v.y * bounce : 0 }
      const k = Math.exp(-roll * h); b.v.x *= k; b.v.z *= k
    }
    b.p.x = to.x; b.p.y = to.y; b.p.z = to.z
    b.low = to.y - g < .004
  }
  if (b.low && b.v.y === 0 && Math.hypot(b.v.x, b.v.z) < .06) { b.v.x = b.v.z = 0; b.still = true }
  return hit
}

export function createHoldables({THREE, scene, room, ground, lean = false, camera = null, viewmodel = null, clear = () => 1, onSound = () => {}, calm = () => false}) {
  const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z), q1 = new THREE.Quaternion(), v1 = V(), UP = V(0, 1, 0)
  const paint = (colour, {metal = false, glow = 0, painted = false} = {}) => {
    const m = applyAsciiKeyLight(new THREE.MeshStandardMaterial({color: painted ? '#fff' : colour, vertexColors: painted, roughness: metal ? .3 : .6, metalness: metal ? .6 : .05, emissive: colour, emissiveIntensity: glow}), .5)
    m.userData.glow = glow
    if (painted) m.userData.preserveTexture = true
    return m
  }
  const inYard = (x, z) => x >= 0 && x < 64 && z >= 0 && z < 64, bare = (x, z, y) => inYard(x, z) ? room.top(x, z, y + .1) : ground(x, z)
  const stands = [], things = [], stone = paint('#8b7f9c', {cell: 8}), box = (x, y, z) => new THREE.BoxGeometry(x, y, z)       // real sizes: symbols are printed in the thing's own metres
  stone.userData.surface = 'Ashlar Cut Stone Wall'
  stone.userData.detailMask = .4
  /** The ground, or the table top for what is above it. */
  const floor = (x, z, y) => { for (const s of stands) if (!s.post && y > s.y + s.tall - .03 && Math.abs(x - s.x) < s.half && Math.abs(z - s.z) < s.half) return s.y + s.tall; return bare(x, z, y) }
  const wall = (a, b) => {
    for (const k of ['x', 'z']) {
      const x = k === 'x' ? b.x : a.x, z = k === 'z' ? b.z : a.z
      if (inYard(x, z) && room.solid(Math.floor(x), Math.floor(a.y), Math.floor(z)) || stands.some(s => a.y < s.y + s.tall - .03 && a.y > s.y && Math.max(Math.abs(x - s.x), Math.abs(z - s.z)) < (s.post ? .08 : s.half))) return k
    }
    return null
  }

  function build(kind) {
    const g = new THREE.Group(), k = KINDS[kind], mats = [], add = (geo, m, y = 0) => { const o = new THREE.Mesh(geo, m); o.position.y = y; o.castShadow = o.receiveShadow = !lean; if (!mats.includes(m)) mats.push(m); g.add(o); return o }, own = paint(k.colour, k), s = k.shape
    if (kind === 'stone') {
      const geo = new THREE.IcosahedronGeometry(1, 2), p = geo.attributes.position
      for (let i = 0; i < p.count; i++) { v1.fromBufferAttribute(p, i); const n = 1 - .025 * (1 + Math.sin(v1.x * 7 + v1.y * 5) * Math.cos(v1.z * 6 - v1.y * 3)); p.setXYZ(i, v1.x * s.radii[0] * n, v1.y * s.radii[1] * n, v1.z * s.radii[2] * n) }
      geo.computeVertexNormals(); add(geo, own)
    }
    if (kind === 'ball') { add(new THREE.SphereGeometry(s.radii[0], 28, 18), own); add(new THREE.CylinderGeometry(.0413, .0413, .012, 28, 1, true), paint('#fff0c8')) }
    if (kind === 'crystal') { const R = s.r / Math.cos(Math.PI / 6), flat = geo => { const o = geo.toNonIndexed(); o.computeVertexNormals(); return o }; add(flat(new THREE.CylinderGeometry(R, R, .076, 6)), own); add(flat(new THREE.ConeGeometry(R, .022, 6)), own, .049); add(flat(new THREE.ConeGeometry(R, .022, 6).rotateX(Math.PI)), own, -.049) }
    if (kind === 'ring') add(new THREE.TorusGeometry(s.R, s.t, 10, 36).rotateX(Math.PI / 2), own)
    if (kind === 'coin') { add(new THREE.CylinderGeometry(s.r, s.r, s.h * 2, 32), own); const mark = paint('#a86f1c', {metal: true}); add(new THREE.TorusGeometry(.021, .0008, 6, 32).rotateX(Math.PI / 2), mark, .0025); add(new THREE.TorusGeometry(.021, .0008, 6, 32).rotateX(Math.PI / 2), mark, -.0025); for (const y of [.0026, -.0026]) add(new THREE.CylinderGeometry(.012, .012, .001, 5), mark, y) }
    if (kind === 'jar') { add(new THREE.CylinderGeometry(s.r, s.r, .096, 28), own); for (const y of [-.03, .03]) add(new THREE.CylinderGeometry(.0383, .0383, .006, 28, 1, true), paint('#e8d9a8'), y); g.userData.turns = turning(LID, '#c98f3c', LID_UP, add) }
    if (kind === 'dial') g.userData.turns = turning(s, k.colour, 0, add)
    if (g.userData.turns) g.add(g.userData.turns)
    g.userData.mats = mats
    return g
  }
  /** A round grip with a ridge across it and a red mark at the edge, so its angle can be seen. */
  function turning(s, colour, y, add) {
    const g = new THREE.Group(); g.position.y = y
    const top = add(new THREE.CylinderGeometry(s.r, s.r, s.h * 2, 32), paint(colour, {metal: true})), ridge = add(box(.012, .006, .066), paint('#ffe6b0', {metal: true})), mark = add(box(.012, .008, .016), paint('#ff3b5c', {glow: .5}))
    ridge.position.set(0, s.h + .002, 0); mark.position.set(0, s.h + .003, -.03)
    g.add(top, ridge, mark)
    return g
  }

  for (const at of PLACES) {
    const s = {...STAND, stop: at.post ? .4 : .62, ...at, y: 0, group: new THREE.Group()}, slab = (y, w, h, m = stone, d = w) => { const o = new THREE.Mesh(box(w, h, d), m); o.position.y = y; o.castShadow = o.receiveShadow = !lean; s.group.add(o); return o }
    if (s.post) { slab(.05, .34, .1); slab(.5, .12, .84); slab(.935, .2, .03); const ticks = paint('#ffe6b0'); for (let i = 0; i < 12; i++) { const o = slab(.952, .006, .006, ticks, i % 3 ? .012 : .024), a = i / 12 * 2 * Math.PI; o.position.x = Math.sin(a) * .082; o.position.z = -Math.cos(a) * .082; o.rotation.y = -a } } else { slab(.05, .5, .1); slab(.48, .34, .78); slab(.91, STAND.half * 2, .08) }
    scene.add(s.group); stands.push(s)
    for (const [kind, right, back] of s.on) lay(s, KINDS[kind], build(kind), {right, back})
  }
  function lay(s, k, mesh, more) {
    const t = {id: things.length, name: k.name, kind: k, mesh, turns: mesh.userData.turns ?? null, stand: s, up: null, p: V(), v: V(), spin: V(), q: mesh.quaternion, state: 'home', still: true, low: true, angle: 0, lit: 0, want: 0, away: 0, ...more}
    if (!mesh.parent) scene.add(mesh)
    things.push(t); return t
  }
  const flat = t => { const e = new THREE.Euler().setFromQuaternion(t.q, 'YXZ'); q1.setFromAxisAngle(UP, e.y); return t.kind.lie ? q1.multiply(new THREE.Quaternion().setFromAxisAngle(v1.set(0, 0, 1), Math.PI / 2)) : q1 }
  function home(t) {
    const s = t.stand; if (t.work) { t.p.set(s.x + t.work.at[0], s.y + t.work.at[1], s.z + t.work.at[2]); return }
    t.p.set(s.x + t.right, s.y + (s.post ? .955 + t.kind.shape.h : (t.up ?? s.tall) + t.kind.rest), s.z + t.back); t.v.set(0, 0, 0); t.spin.set(0, 0, 0)
    t.q.setFromAxisAngle(UP, t.kind.lie ? .5 : 0); if (t.kind.lie) t.q.multiply(new THREE.Quaternion().setFromAxisAngle(V(0, 0, 1), Math.PI / 2))
    t.state = 'home'; t.still = true; t.away = 0; t.mesh.position.copy(t.p)
  }
  /** Tables stand on whatever is there now: he may have built or dug. */
  function settle() { for (const s of stands) { const y = bare(s.x, s.z, 4); if (y === s.y) continue; s.y = y; s.group.position.set(s.x, y, s.z); for (const t of things) if (t.stand === s && t.state === 'home') home(t) } }
  settle(); for (const t of things) home(t)

  function tumble(t, dt) {
    if (t.kind.shape.radii && !t.kind.stays && t.low) { const w = Math.hypot(t.v.x, t.v.z); if (w > .02) t.q.premultiply(q1.setFromAxisAngle(v1.set(t.v.z / w, 0, -t.v.x / w), w * dt / t.kind.rest)); return }
    if (!t.low) { const w = t.spin.length(); if (w > .01) t.q.premultiply(q1.setFromAxisAngle(v1.copy(t.spin).divideScalar(w), w * dt)); return }
    t.spin.multiplyScalar(.8); t.q.slerp(flat(t), 1 - Math.exp(-dt * 14))
  }

  /** Brings a body and puts it on. A body that is missing or broken leaves its place empty. */
  function wear(s, kind, material, to, then) {
    s.geometryOf(kind).then(g => { const m = new THREE.Mesh(g, material); m.castShadow = m.receiveShadow = !lean; to.add(m); then?.(m) }, () => material.dispose())
  }

  // ---------------------------------------------------------------- his hands
  const over = new THREE.Group(), v2 = V(), v3 = V(), m1 = new THREE.Matrix4(), LP = V(), LQ = new THREE.Quaternion(), one = V(), deep = () => S * Math.tan(camera.fov * Math.PI / 360) / Math.tan(viewmodel.camera.fov * Math.PI / 360)
  if (viewmodel) viewmodel.scene.add(over)
  // The hands have a picture of their own with another lens. A thing keeps its place and size on the screen when it changes over.
  const toHands = (p, out) => { out.copy(p).applyMatrix4(m1.copy(camera.matrixWorld).invert()); return out.set(out.x * S, out.y * S, out.z * deep()) }
  const toWorld = (p, out) => out.set(p.x / S, p.y / S, p.z / deep()).applyMatrix4(camera.matrixWorld)
  /** The palm's turn for fingers along f and the palm looking along p. */
  const palmTo = (f, p, s, out) => { const x = v1.copy(f).normalize(), z = v2.copy(p).addScaledVector(x, -x.dot(p)).normalize().multiplyScalar(-s), y = v3.crossVectors(z, x); return out.setFromRotationMatrix(m1.makeBasis(x, y, z)) }
  const side = (list, s, out) => out.set(list[0] * s, list[1], list[2])
  const makeHand = name => ({name, s: name === 'left' ? -1 : 1, grip: createGrip(), at: V(), sees: false, target: null, seenTarget: null, took: null, last: null, k: 0, off: 1, roll: 0, quiet: 0, gave: false, sag: 0, sagV: 0, armed: 0, clock: 0, trail: [], seat: V(.3, -.2, -.6), turn: new THREE.Quaternion(), key: false})
  const hands = {left: makeHand('left'), right: makeHand('right')}, F = V(), P = V(), seat = V(), turn = new THREE.Quaternion(), turn2 = new THREE.Quaternion(), was = V()
  const shapeOf = o => o.part === 'lid' ? LID : o.t.kind.shape
  /** Where the camera sees his hand, before his eyes. */
  const handAt = (h, out) => out.set(Math.max(-.5, Math.min(.5, h.at.x * 1.05)), Math.max(-.32, Math.min(.3, h.at.y * .9 + .02)), -.52 + h.at.z)

  /** The way from his shoulder to a place before his eyes: an arm never comes from above. */
  const from = (p, s) => { p.x -= s * .2; p.y += .5; p.z -= .1; return p }

  function pick(h) {
    const other = hands[h.name === 'left' ? 'right' : 'left'], list = [], byCam = h.grip.seen
    for (const t of things) {
      if (hidden(t)) continue
      const o = {t, x: t.p.x, y: t.p.y, z: t.p.z}
      if (t.state !== 'held') list.push(o)
      else if (byCam && t.by === other && other.took?.up) list.push(t.turns ? {...o, part: 'lid'} : o)
    }
    v1.set(0, 0, -1); if (byCam) { handAt(h, v1); v1.set(v1.x / S, v1.y / S, v1.z / deep()) }
    v1.normalize().applyQuaternion(camera.quaternion)
    const flying = list.filter(o => o.t.state === 'loose' && !o.t.low && o.t.away > .2)
    const o = pickTarget(camera.position, v1, flying, {cone: 28, far: REACH + .2}) ?? pickTarget(camera.position, v1, list, {cone: byCam ? 20 : 26, far: REACH})
      ?? pickTarget(camera.position, v1, list.filter(o => o.t.state !== 'held' && camera.position.y - o.y > 1.25), {cone: byCam ? 20 : 26, far: STOOP})     // what lies on the ground: he bends down for it
    if (!o) return null
    if (h.seenTarget !== o.t) { const d = v2.set(o.x, o.y, o.z).distanceTo(camera.position); if (o.t.state !== 'held' && (1 - clear(camera.position, v2)) * d > .4) return null; h.seenTarget = o.t }   // not through a wall
    return o
  }
  /** Doors, lamps and the like: the closing hand works them and stays empty. */
  function use(h, t) { t.on = !t.on; t.work.tap?.(); h.armed = 0; h.quiet = .5; h.target = null; onSound('gear') }
  /** What is in a shut cupboard is out of sight and reach. */
  const hidden = t => t.state === 'home' && t.up !== null && t.stand.work && t.stand.work.open < .15
  function take(h, o, quick = false) {
    const {t} = o; if (t.work) return use(h, t)
    const free = t.by; if (o.part !== 'lid' && free) { free.took = null; free.off = 0; free.gave = true }      // the hand that gave it is no fist until it has opened
    const flying = t.state === 'loose' && !t.low, hard = flying ? Math.min(1, t.v.length() / 8) : 0
    h.took = {t, part: o.part ?? (t.kind.fixed ? 'dial' : 'body'), age: 0, from: t.state === 'held' ? null : V().copy(t.p), reach: flying ? .05 : quick ? .18 : .26, angle: t.angle, up: false, turn: t.q.clone(), hard, own: false, came: h.k > .3 && {seat: h.seat.clone(), turn: h.turn.clone()}}
    h.last = h.took; h.off = 1; h.roll = 0; h.trail.length = 0; h.armed = 0; h.target = null
    if (h.took.part !== 'lid') { h.took.was = t.state; t.state = 'held'; t.by = h }
    onSound(flying ? 'gear' : 'tick')
  }
  /** Into the picture of the hands, or back among the things of the world. */
  function change(t, to) { (to ? over : scene).add(t.mesh); t.mesh.scale.setScalar(to ? S : 1) }
  function drop(h, how = 'open') {
    const o = h.took; h.armed = 0; if (!o) return
    const {t} = o; h.took = null; h.quiet = .8; h.off = o.own || o.part === 'lid' ? 0 : 1
    if (o.part === 'lid') return
    t.by = null; if (hands.left.took?.t === t) drop(hands.left); if (hands.right.took?.t === t) drop(hands.right)
    if (!o.own) { t.state = o.was; if (t.state === 'loose') t.still = false; return }
    toWorld(t.mesh.position, t.p); t.q.premultiply(camera.quaternion); change(t, false)
    if (o.part === 'dial') { t.state = 'home'; t.p.copy(o.from); t.q.copy(o.turn); t.mesh.position.copy(t.p); return }
    if (inYard(t.p.x, t.p.z) && room.solid(Math.floor(t.p.x), Math.floor(t.p.y), Math.floor(t.p.z))) t.p.copy(camera.position)
    for (const s of stands) if (!s.post && Math.max(Math.abs(t.p.x - s.x), Math.abs(t.p.z - s.z)) < s.half && t.p.y < s.y + s.tall + t.kind.rest) t.p.y = s.y + s.tall + t.kind.rest
    t.mesh.position.copy(t.p); api.loose(t, how === 'open' ? v1.copy(throwSpeed(h.trail, h.clock)) : v1.set(0, 0, 0))
  }

  /** Called by fp-viewmodel.js when the arm has its everyday place: brings it to the thing and shuts the fingers. True when the fingers are done. */
  function act(h, slot, dt) {
    const {root} = slot.rig, o = h.took, T = h.last, near = !o && h.off >= 1 && h.grip.seen && h.target, s = h.s
    if (!slot.fingers) return false
    slot.full = !!(o || near)                                      // a stacked spell steps back, it is not lost
    let bend = 0, shut = 0, squeeze = 0, want = 0, rate = 8
    if (o) {
      o.age += dt; want = 1; rate = o.reach < .1 ? 60 : 5.5 / o.reach
      const {t} = o, sh = shapeOf(o), g = sh.grip, a = o.age - o.reach, heavy = t.kind.heavy, up = smooth((a - SHUT_S - .05) / (.3 + .25 * heavy)); shut = smooth(a / SHUT_S)
      // Tighter just before it leaves the table.
      if (!calm()) squeeze = smooth(a / SHUT_S - .6) * (.5 + .5 * heavy + Math.max(0, 1 - Math.abs(a - SHUT_S - .06) / .1)); if (up >= 1) o.up = true
      if (o.part === 'body') {
        const c = CARRY[g], b = COME[g]
        if (h.grip.seen || h.grip.state !== 'open') handAt(h, seat); else side(c.at, s, seat)
        // It hangs a little while and settles: heavy things more, a caught one with the speed it came with.
        if (a > 0 && !o.felt) { o.felt = true; h.sagV += o.hard * 9 }
        const load = heavy * up; if (calm()) h.sag = load; else { h.sagV += ((load - h.sag) * 110 - h.sagV * 11) * dt; h.sag += h.sagV * dt }
        seat.y -= h.sag * .035; seat.x += root.position.x - slot.anchor.x; seat.y += (root.position.y - slot.anchor.y) * .8
        if (o.from) from(toHands(o.from, F), s); else side(b.f, s, F)
        palmTo(F, side(b.p, s, P), s, turn)
        side(c.f, s, F).y -= h.sag * .22; F.normalize(); palmTo(F, side(c.p, s, P), s, turn2); turn2.premultiply(q1.setFromAxisAngle(F, h.roll))
        const other = hands[h.name === 'left' ? 'right' : 'left'], helped = other.took?.part === 'lid' || other.target?.part === 'lid'; o.tip = (o.tip ?? 0) + ((helped ? 1 : 0) - (o.tip ?? 0)) * (1 - Math.exp(-dt * 9)); turn2.premultiply(q1.setFromAxisAngle(v1.set(1, 0, 0), o.tip * .7))      // he shows the lid to the hand that turns it
        turn.slerp(turn2, up)
        if (up < 1 && o.from) {
          toHands(o.from, was); v1.set(s * .2, -.3, 0); const d = was.distanceTo(v1); if (d > ARM) was.sub(v1).multiplyScalar(ARM / d).add(v1)       // no arm is longer; the last bit the thing comes by itself
          seat.lerpVectors(was, seat, up)
        }
      } else {
        const lid = o.part === 'lid'
        if (lid) { seat.set(0, LID_UP, 0); t.mesh.localToWorld(seat); P.set(0, -1, 0).applyQuaternion(t.mesh.quaternion) } else { toHands(o.from, seat); P.set(0, -1, 0).applyQuaternion(turn2.copy(camera.quaternion).invert()) }
        if (lid) from(F.copy(seat), s).normalize(); else side([-.3, .1, -.9], s, F); F.addScaledVector(P, -F.dot(P)).applyAxisAngle(P, h.roll); palmTo(F, P, s, turn)
        if (shut >= 1) t.angle = o.angle + h.roll
        bend = h.roll * .55                                          // half of it comes from the wrist: the arm does not swing round with the hand
      }
      if (o.came && a < 0) { const k = smooth(o.age / o.reach); seat.lerpVectors(o.came.seat, seat, k); turn.copy(turn2.copy(o.came.turn).slerp(turn, k)) }     // from where the camera saw it hover
      h.seat.copy(seat); h.turn.copy(turn)
    } else if (h.off < 1) { h.off = Math.min(1, h.off + dt / .26); want = .6 * (1 - h.off); rate = 7; shut = 1 }
    else if (near) { want = .92; const b = COME[shapeOf(near).grip] ?? COME.orb; handAt(h, h.seat); palmTo(from(F.copy(h.seat), s), side(b.p, s, P), s, h.turn); shut = Math.min(.5, h.grip.shut * .6) }
    h.k += (want - h.k) * (1 - Math.exp(-dt * rate)); if (o && o.age > o.reach) h.k = Math.max(h.k, smooth(shut))
    if (h.k < .004 && !want) { h.k = 0; slot.hold = null; return false }

    const what = o ?? (h.off < 1 ? T : near), sh = what && shapeOf(what), fit = slot.fingers.fit(sh || shapeOf(T ?? {t: things[0]})), {palm} = slot.fingers
    if (what) slot.fingers.hold(dt, {shape: sh, shut, squeeze, bend, off: !o && h.off < 1 ? h.off : 0})
    // The root that puts the thing's place in this hand where it has to be.
    root.updateMatrixWorld(true); m1.copy(root.matrixWorld).invert().multiply(palm.matrixWorld).decompose(LP, LQ, one)
    turn.copy(h.turn).multiply(turn2.copy(LQ).invert()); v1.copy(fit.pos).applyQuaternion(LQ).add(LP).multiplyScalar(S).applyQuaternion(turn); seat.copy(h.seat).sub(v1)
    root.position.lerp(seat, h.k); root.quaternion.slerp(turn, h.k); root.updateMatrixWorld(true)

    if (o && o.part !== 'lid' && shut > 0) {
      const {t} = o, {mesh} = t
      if (!o.own) { o.own = true; if (mesh.parent !== over) change(t, true); o.start = o.from ? null : {p: mesh.position.clone(), q: mesh.quaternion.clone()} }
      if (o.start) { was.copy(o.start.p); turn2.copy(o.start.q) } else { toHands(o.from, was); turn2.copy(camera.quaternion).invert().multiply(o.turn) }
      if (o.part === 'dial') { mesh.position.copy(was); mesh.quaternion.copy(turn2) } else {
        seat.copy(fit.pos).applyMatrix4(palm.matrixWorld); palm.getWorldQuaternion(turn).multiply(fit.quat)
        mesh.position.lerpVectors(was, seat, shut); mesh.quaternion.slerpQuaternions(turn2, turn, shut)
        toWorld(mesh.position, t.p); h.trail.push({x: t.p.x, y: t.p.y, z: t.p.z, t: h.clock}); while (h.trail.length > 60) h.trail.shift()
      }
      mesh.updateMatrixWorld(true)
    }
    return !!what
  }

  let look = 0
  const api = {
    things, stands, home, floor, hands,
    /** Sets out what placeToys chose. geometryOf(kind) brings a body; it is asked only when he comes near. */
    furnish(places, geometryOf) {
      for (const at of places) {
        const s = {...at, y: NaN, group: new THREE.Group(), later: []}; scene.add(s.group); stands.push(s)
        const work = furnish({THREE, s, paint, lean, later: (k, look, to, then) => s.later.push({k, look, to, then})})
        if (work) { s.work = lay(s, {name: work.name, shape: KNOB, fixed: true, heavy: 0}, new THREE.Group(), {work, on: false, open: 0}); s.work.mesh.userData.mats = [] }
        for (const [k, right, back, up = null] of s.on) { const g = new THREE.Group(); g.userData.mats = []; lay(s, k, g, {right, back, up, body: false}) }
        s.geometryOf = geometryOf
      }
      settle(); look = 0
    },
    /** Lit lamps, for the lights of the house. */
    get lamps() { return stands.filter(s => s.work?.work.colour).map(s => Object.assign(s.work.p.clone(), {colour: s.work.work.colour})) },
    /** What is written over the tables of figures. */
    tags: () => stands.filter(s => s.label && s.group.visible).map(s => ({x: s.x, y: s.y + s.tall + .55, z: s.z, text: s.label, small: `${s.on.length} aliens`, colour: s.colour, far: 13})),
    /** This hand has a thing, has just let go of one, or the camera sees it beside one: it makes no signs and throws no punch. */
    busy: name => !!hands[name].took || hands[name].quiet > 0 || hands[name].grip.seen && !!hands[name].target, holds: name => !!hands[name].took,
    get near() { const o = hands.right.took ? null : hands.right.target; return o && {name: o.t.name, proper: o.t.kind.proper, verb: o.t.work && (o.t.on && o.t.work.shut || o.t.work.verb), t: Math.hypot(o.x - camera.position.x, o.y - camera.position.y, o.z - camera.position.z)} },
    /** The key: takes with the right hand; a thing on its way to him may be a moment late. */
    press() { const h = hands.right; h.key = true; if (h.took) return; if (h.target) take(h, h.target); else h.armed = .35 },
    release() { const h = hands.right; if (!h.key) return; h.key = false; drop(h) },
    dropAll() { for (const h of [hands.left, hands.right]) { h.key = false; drop(h, 'lost'); h.target = null } },
    /** Every picture, before the arms move. seen: {left, right} as the camera has them, or nothing. twist: -1, 0 or 1 by key. */
    control(dt, {seen = null, middle, may = true, twist = 0} = {}) {
      over.visible = viewmodel.hands; for (const t of things) t.want = 0
      const {left, right} = hands
      if (twist && right.took?.up && right.took.t.turns && right.took.part === 'body' && !left.took && !left.grip.seen) { take(left, {t: right.took.t, part: 'lid'}); left.byKey = true }
      if (!twist && left.byKey) { left.byKey = false; drop(left) }
      for (const h of [right, left]) {
        h.clock += dt; h.gave &&= h.grip.state !== 'open'; h.quiet = h.gave ? .8 : Math.max(0, h.quiet - dt); h.armed = Math.max(0, h.armed - dt)
        const news = h.grip.see(seen?.[h.name], dt, middle)
        if (h.grip.seen) h.at.lerp(h.grip.at, h.sees ? 1 - Math.exp(-dt * 16) : 1); h.sees = h.grip.seen        // the camera looks about ten times a second, the picture moves in between
        if (h.took) {
          const o = h.took, turner = h === left ? h.byKey : !left.byKey && h.key
          if (h.grip.state !== 'open') h.roll += (Math.max(-WRIST, Math.min(WRIST, h.grip.roll)) - h.roll) * (1 - Math.exp(-dt * 16)); else if (turner && twist) h.roll = Math.max(-WRIST, Math.min(WRIST, h.roll + twist * dt * 2.2))
          if (news === 'open' || news === 'lost') drop(h, news); else if (o.part === 'dial' && o.from.distanceTo(camera.position) > REACH + .5) drop(h, 'lost')
          continue
        }
        h.target = may && h.off >= 1 && (h === right || h.grip.seen) ? pick(h) : null; if (!h.target) h.seenTarget = null
        if (h.target) h.target.t.want = 1
        if (news === 'grab' || news === 'pinch') h.armed = .35
        if (h.armed && h.target && (h.key || h.grip.state !== 'open')) take(h, h.target, h.grip.seen)
      }
      for (const h of [left, right]) if (h.took || h.off < 1 || h.k || h.grip.seen && h.target) viewmodel.slots[h.name].hold ??= (slot, dt) => act(h, slot, dt)
    },
    /** Throws it, or lets it drop: v in metres a second. */
    loose(t, v) { t.v.copy(v); t.still = t.low = false; t.state = 'loose'; t.away = 0; t.spin.set(v.z, 0, -v.x).multiplyScalar(t.kind.shape.radii ? 3 : 1.6) },
    /** Tables stand in his way. */
    push(p) { for (const s of stands) { const dx = p.x - s.x, dz = p.z - s.z, d = Math.hypot(dx, dz), r = s.stop; if (d < r && d > .01 && Math.abs(p.y - s.y) < 1) { p.x = s.x + dx / d * r; p.z = s.z + dz / d * r } } },
    update(dt, eye) {                                             // the things' own time
      if ((look -= dt) < 0) { look = .6; settle(); for (const t of things) if (t.state === 'loose' && t.still && Math.abs(floor(t.p.x, t.p.z, t.p.y + .02) + t.kind.rest - t.p.y) > .02) t.still = false }
      for (const s of stands) {
        const d = Math.hypot(s.x - eye.x, s.z - eye.z); s.group.visible = d < (s.sort ? 45 : 60)
        if (d < 30 && s.later?.length) for (const o of s.later.splice(0)) wear(s, o.k, paint(o.look.colour ?? '#8a7a66', o.k), o.to, o.then)
        const w = s.work; if (w && d < 45) { w.open += (w.on - w.open) * (1 - Math.exp(-dt * 6)); w.work.show(w.open, dt, w) }
      }
      for (const t of things) {
        const near = Math.hypot(t.p.x - eye.x, t.p.z - eye.z), d = t.want - t.lit
        t.mesh.visible = near < (t.stand.sort ? 18 : 40) && !hidden(t); if (t.body === false && near < 22) { t.body = true; const m = paint(t.kind.colour, t.kind); t.mesh.userData.mats.push(m); wear(t.stand, t.kind, m, t.mesh) }
         if (Math.abs(d) > .002) { t.lit += d * (1 - Math.exp(-dt * 10)); for (const m of t.mesh.userData.mats) m.emissiveIntensity = m.userData.glow + t.lit * .8 }
        if (t.turns) t.turns.rotation.y = -t.angle
        if (t.state !== 'loose') continue
        if (!t.still && dt > 0) {
          const from = {x: t.p.x, y: t.p.y, z: t.p.z}, fast = Math.hypot(t.v.x, t.v.z), hit = fall(t, dt, floor, wall)
          // Houses of the city: one look along the way it went this time.
          if (fast > 1.5 && !inYard(t.p.x, t.p.z) && t.p.y > ground(t.p.x, t.p.z) + .3 && clear(from, t.p) < 1) { t.p.set(from.x, from.y, from.z); t.v.x *= -t.kind.bounce; t.v.z *= -t.kind.bounce }
          if (hit > 1 && near < 14) onSound(t.kind.heavy > .8 && hit > 3 ? 'hit' : 'tick')
          tumble(t, dt)
        } else if (t.low && !t.kind.shape.radii) t.q.slerp(flat(t), 1 - Math.exp(-dt * 14))
        t.mesh.position.copy(t.p); t.away += dt
        if (t.kind.snap && t.still && !t.set) { t.set = true; for (const s of stands) if (s.sort === 'chess' && Math.max(Math.abs(t.p.x - s.x), Math.abs(t.p.z - s.z)) < 4 * t.kind.snap && t.p.y > s.y + s.tall - .02) for (const a of ['x', 'z']) t.p[a] = s[a] + (Math.floor((t.p[a] - s[a]) / t.kind.snap) + .5) * t.kind.snap } else if (!t.still) t.set = false      // a chessman comes to rest on a square
        // Lost, or left lying: it goes home when he is not beside it.
        if (!(t.p.y > -20 && Math.abs(t.p.x) < 400 && Math.abs(t.p.z) < 400) || t.away > 40 && near > 6 || Math.hypot(t.p.x - t.stand.x, t.p.z - t.stand.z) > 30 && near > 12) home(t)
      }
    },
    dispose() { for (const o of [...stands.map(s => s.group), ...things.map(t => t.mesh)]) { o.traverse(m => { if (m.isMesh) { m.geometry.dispose(); m.material.dispose() } }); o.removeFromParent() } },
  }
  return api
}

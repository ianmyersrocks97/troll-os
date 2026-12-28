// Small things that lie about where he walks, and what his hands do with them: take, carry, throw, catch, pinch, twist.
// Nothing is kept or saved. What goes missing comes home by itself. Sizes are real, in metres; the long axis of a thing is its y.
import {applyAsciiKeyLight} from './myr5-shading.js'
import {printBody} from './printed-body.js'

const G = 9.8, STAND = {half: .3, tall: .95}
/** shape: what the fingers feel (gapTo in player-hands.js). rest: how high its middle lies. heavy: 0..1, the wrist gives. lie: it comes to rest on its side. */
export const KINDS = {
  stone: {name: 'stone', shape: {kind: 'orb', grip: 'orb', radii: [.043, .036, .038]}, rest: .036, heavy: 1, bounce: .14, roll: 5, colour: '#8f8aa0'},
  ball: {name: 'ball', shape: {kind: 'orb', grip: 'orb', radii: [.041, .041, .041]}, rest: .041, heavy: .15, bounce: .66, roll: 1.1, colour: '#e4572e'},
  crystal: {name: 'crystal', shape: {kind: 'rod', grip: 'bar', r: .021, h: .06, n: 6}, rest: .021, heavy: .35, bounce: .25, roll: 6, lie: true, colour: '#62e4d8', glow: .25},
  ring: {name: 'ring', shape: {kind: 'ring', grip: 'pinch', R: .026, t: .0045, flat: true, seat: [.139, .029, .05]}, rest: .0045, heavy: 0, bounce: .3, roll: 4, colour: '#f0b541', metal: true},
  coin: {name: 'coin', shape: {kind: 'rod', grip: 'pinch', r: .028, h: .0025, flat: true, seat: [.13, .029, .05]}, rest: .0025, heavy: 0, bounce: .3, roll: 4, colour: '#ffd166', metal: true},
  jar: {name: 'jar', shape: {kind: 'rod', grip: 'bar', r: .038, h: .048}, rest: .048, heavy: .5, bounce: .1, roll: 7, colour: '#3f8f86'},
  dial: {name: 'dial', shape: {kind: 'rod', grip: 'rim', r: .04, h: .012, flat: true}, fixed: true, heavy: 0, colour: '#c98f3c', metal: true},
}
const LID = {kind: 'rod', grip: 'rim', r: .04, h: .012, flat: true}, LID_UP = .06
/** Where they belong: a table by the house, one in the city, one on the meadow, a dial on a post. [kind, right, back] on the table. */
export const PLACES = [
  {x: 33.3, z: 43.2, on: [['jar', .13, -.1], ['ball', -.14, -.06], ['crystal', .02, .15]]}, {x: 30.9, z: 43.3, post: true, on: [['dial', 0, 0]]},
  {x: -40.3, z: -13, on: [['coin', -.12, .12], ['ring', .1, .14], ['stone', 0, -.12]]},
  {x: 47.6, z: -15.7, on: [['ball', -.13, .08], ['stone', .14, .06], ['crystal', 0, -.14]]},
]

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

export function createHoldables({THREE, scene, room, ground, lean = false, clear = () => 1, onSound = () => {}}) {
  const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z), q1 = new THREE.Quaternion(), v1 = V(), UP = V(0, 1, 0)
  const paint = (colour, {metal = false, glow = 0, cell} = {}) => {
    const m = applyAsciiKeyLight(new THREE.MeshStandardMaterial({color: colour, roughness: metal ? .3 : .6, metalness: metal ? .6 : .05, emissive: colour, emissiveIntensity: glow}), .5)
    m.userData.glow = glow
    return printBody(m, {skin: 1, lean, ...(cell && {cellPx: cell})})
  }
  const inYard = (x, z) => x >= 0 && x < 64 && z >= 0 && z < 64, bare = (x, z, y) => inYard(x, z) ? room.top(x, z, y + .1) : ground(x, z)
  const stands = [], things = [], stone = paint('#8b7f9c', {cell: 8}), box = (x, y, z) => new THREE.BoxGeometry(x, y, z)       // real sizes: symbols are printed in the thing's own metres
  /** The ground, or the table top for what is above it. */
  const floor = (x, z, y) => { for (const s of stands) if (!s.post && y > s.y + STAND.tall - .03 && Math.abs(x - s.x) < STAND.half && Math.abs(z - s.z) < STAND.half) return s.y + STAND.tall; return bare(x, z, y) }
  const wall = (a, b) => {
    for (const k of ['x', 'z']) {
      const x = k === 'x' ? b.x : a.x, z = k === 'z' ? b.z : a.z
      if (inYard(x, z) && room.solid(Math.floor(x), Math.floor(a.y), Math.floor(z)) || stands.some(s => a.y < s.y + STAND.tall - .03 && a.y > s.y && Math.max(Math.abs(x - s.x), Math.abs(z - s.z)) < (s.post ? .08 : STAND.half))) return k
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
    const s = {...at, y: 0, group: new THREE.Group()}, slab = (y, w, h, m = stone, d = w) => { const o = new THREE.Mesh(box(w, h, d), m); o.position.y = y; o.castShadow = o.receiveShadow = !lean; s.group.add(o); return o }
    if (s.post) { slab(.05, .34, .1); slab(.5, .12, .84); slab(.935, .2, .03); const ticks = paint('#ffe6b0'); for (let i = 0; i < 12; i++) { const o = slab(.952, .006, .006, ticks, i % 3 ? .012 : .024), a = i / 12 * 2 * Math.PI; o.position.x = Math.sin(a) * .082; o.position.z = -Math.cos(a) * .082; o.rotation.y = -a } } else { slab(.05, .5, .1); slab(.48, .34, .78); slab(.91, STAND.half * 2, .08) }
    scene.add(s.group); stands.push(s)
    for (const [kind, right, back] of s.on) {
      const mesh = build(kind), k = KINDS[kind], t = {id: things.length, name: k.name, kind: k, mesh, turns: mesh.userData.turns ?? null, stand: s, right, back, p: V(), v: V(), spin: V(), q: mesh.quaternion, state: 'home', still: true, low: true, angle: 0, lit: 0, want: 0, away: 0}
      scene.add(mesh); things.push(t)
    }
  }
  const flat = t => { const e = new THREE.Euler().setFromQuaternion(t.q, 'YXZ'); q1.setFromAxisAngle(UP, e.y); return t.kind.lie ? q1.multiply(new THREE.Quaternion().setFromAxisAngle(v1.set(0, 0, 1), Math.PI / 2)) : q1 }
  function home(t) {
    const s = t.stand
    t.p.set(s.x + t.right, s.y + (s.post ? .955 + t.kind.shape.h : STAND.tall + t.kind.rest), s.z + t.back); t.v.set(0, 0, 0); t.spin.set(0, 0, 0)
    t.q.setFromAxisAngle(UP, t.kind.lie ? .5 : 0); if (t.kind.lie) t.q.multiply(new THREE.Quaternion().setFromAxisAngle(V(0, 0, 1), Math.PI / 2))
    t.state = 'home'; t.still = true; t.away = 0; t.mesh.position.copy(t.p)
  }
  /** Tables stand on whatever is there now: he may have built or dug. */
  function settle() { for (const s of stands) { const y = bare(s.x, s.z, 4); if (y === s.y) continue; s.y = y; s.group.position.set(s.x, y, s.z); for (const t of things) if (t.stand === s && t.state === 'home') home(t) } }
  settle(); for (const t of things) home(t)

  function tumble(t, dt) {
    if (t.kind.shape.radii && t.low) { const w = Math.hypot(t.v.x, t.v.z); if (w > .02) t.q.premultiply(q1.setFromAxisAngle(v1.set(t.v.z / w, 0, -t.v.x / w), w * dt / t.kind.rest)); return }
    if (!t.low) { const w = t.spin.length(); if (w > .01) t.q.premultiply(q1.setFromAxisAngle(v1.copy(t.spin).divideScalar(w), w * dt)); return }
    t.spin.multiplyScalar(.8); t.q.slerp(flat(t), 1 - Math.exp(-dt * 14))
  }
  let look = 0
  const api = {
    things, stands, home, floor, get lit() { return things.filter(t => t.want) },
    /** Throws it, or lets it drop: v in metres a second. */
    loose(t, v) { t.v.copy(v); t.still = t.low = false; t.state = 'loose'; t.away = 0; t.spin.set(v.z, 0, -v.x).multiplyScalar(t.kind.shape.radii ? 3 : 1.6) },
    /** Tables stand in his way. */
    push(p) { for (const s of stands) { const dx = p.x - s.x, dz = p.z - s.z, d = Math.hypot(dx, dz), r = s.post ? .4 : .62; if (d < r && d > .01 && Math.abs(p.y - s.y) < 1) { p.x = s.x + dx / d * r; p.z = s.z + dz / d * r } } },
    update(dt, eye) {
      if ((look -= dt) < 0) { look = .6; settle(); for (const t of things) if (t.state === 'loose' && t.still && Math.abs(floor(t.p.x, t.p.z, t.p.y + .02) + t.kind.rest - t.p.y) > .02) t.still = false }
      for (const s of stands) s.group.visible = Math.hypot(s.x - eye.x, s.z - eye.z) < 60
      for (const t of things) {
        const near = Math.hypot(t.p.x - eye.x, t.p.z - eye.z), d = t.want - t.lit
        t.mesh.visible = near < 40; if (Math.abs(d) > .002) { t.lit += d * (1 - Math.exp(-dt * 10)); for (const m of t.mesh.userData.mats) m.emissiveIntensity = m.userData.glow + t.lit * .8 }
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
        // Lost, or left lying: it goes home when he is not beside it.
        if (!(t.p.y > -20 && Math.abs(t.p.x) < 400 && Math.abs(t.p.z) < 400) || t.away > 40 && near > 6 || Math.hypot(t.p.x - t.stand.x, t.p.z - t.stand.z) > 30 && near > 12) home(t)
      }
    },
    dispose() { for (const o of [...stands.map(s => s.group), ...things.map(t => t.mesh)]) { o.traverse(m => { if (m.isMesh) { m.geometry.dispose(); m.material.dispose() } }); o.removeFromParent() } },
  }
  return api
}

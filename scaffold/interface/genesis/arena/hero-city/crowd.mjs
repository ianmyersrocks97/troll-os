// Who else is in town: square guys and aliens on the pavements, and cars on the lanes. Everybody lives round the viewer; whoever is left
// far behind turns up again ahead. Pavement walk is a graph of street corners, so nobody needs a map or a search.
import {rng} from '../clips.mjs'
import {CELL, DIRS, KERB, LANE, cellAt, lane} from './maze.mjs'
import {parts, INK} from './kit.mjs'
import {buildBody, PAINTS, NEONS} from './car-model.mjs'
import {pushOut} from './drive.mjs'

const SIDE = 11.2, FAR = 118                     // the walking line on a pavement; beyond FAR nobody is looked after
const pick = (r, list) => list[Math.floor(r() * list.length)]
const yawTo = (dx, dz) => Math.atan2(-dx, -dz)
export const turnTo = (from, to, most) => { const d = Math.atan2(Math.sin(to - from), Math.cos(to - from)); return from + Math.max(-most, Math.min(most, d)) }

function squareGuy() {                           // a head like a box, a suit, a tie; the copy paints the suit (tint) and the skin glows a little
  const skin = '#d9a27c', k = parts(), LEG = [[1, .8], [2, .8]], ARM = [[3, 1.36], [4, 1.36]]
  k.box(.5, .56, .3, 0, 1.1, 0, '#fff', {paint: 1}).slab(.1, .34, .02, 0, 1.16, -.16, INK.crimson).slab(.2, .3, .015, 0, 1.2, -.155, '#e8e2d8').slab(.08, .32, .02, 0, 1.17, -.17, '#b01e44')
  k.box(.44, .44, .42, 0, 1.63, 0, skin, {bevel: .035}).slab(.46, .1, .44, 0, 1.87, .01, '#1c1418').slab(.46, .2, .1, 0, 1.76, .19, '#1c1418')
  for (const s of [-1, 1]) { k.slab(.075, .06, .02, s * .1, 1.67, -.215, '#0a0810').slab(.12, .02, .02, s * .1, 1.735, -.215, '#1c1418') }
  k.slab(.16, .025, .02, 0, 1.52, -.215, '#7a3a34')
  ;[-1, 1].forEach((s, i) => {
    k.box(.17, .74, .2, s * .13, .43, 0, '#1b1a26', {limb: LEG[i]}).box(.18, .1, .32, s * .13, .05, -.05, '#0b0a10', {limb: LEG[i]})
    k.box(.14, .5, .18, s * .33, 1.1, 0, '#fff', {paint: 1, limb: ARM[i]}).box(.13, .13, .13, s * .33, .79, 0, skin, {limb: ARM[i]})
  })
  return k.bake({limbs: true})
}
function alien() {                               // long head, black eyes, two lamps on stalks in the copy's light
  const k = parts(), skin = '#8fd9a0', LEG = [[1, .7], [2, .7]], ARM = [[3, 1.2], [4, 1.2]]
  k.box(.36, .5, .22, 0, .98, 0, '#fff', {paint: 1, bevel: .08}).tube(.05, .06, .14, 0, 1.27, 0, skin)
  k.ball(.25, 0, 1.55, 0, skin, {fine: 2, size: [.92, 1.18, 1], rough: .45})
  for (const s of [-1, 1]) k.ball(.085, s * .1, 1.54, -.2, '#050409', {fine: 1, size: [.8, 1.25, .5], rough: .1, turn: [0, 0, s * -.35]}).tube(.012, .016, .24, s * .1, 1.9, 0, skin, {sides: 5, turn: [0, 0, s * -.3]}).ball(.04, s * .14, 2.02, 0, '#fff', {fine: 1, glow: 3, paint: 2})
  k.slab(.3, .05, .02, 0, 1.06, -.115, '#fff', {glow: 1.6, paint: 2})
  ;[-1, 1].forEach((s, i) => {
    k.box(.11, .68, .13, s * .1, .36, 0, skin, {limb: LEG[i]}).box(.13, .07, .26, s * .1, .035, -.05, '#1d1530', {limb: LEG[i]})
    k.box(.08, .62, .1, s * .24, .92, 0, skin, {limb: ARM[i]})
  })
  return k.bake({limbs: true})
}

export function createCrowd({kit, maze, town, lean, group}) {
  const r = rng(maze.seed ^ 0xc0de), each = lean ? 22 : 60, tones = ['#3b4a78', '#7a2f4c', '#41604f', '#6b5a86', '#a2763c', '#2d2f45', '#8a3b2a', '#c9b9a0', '#35707a']
  const kinds = [kit.batch(squareGuy(), each, {walk: true}), kit.batch(alien(), each, {walk: true})]
  const folk = []
  kinds.forEach((b, kind) => { group.add(b.mesh); for (let n = 0; n < each; n++) { folk.push({b, n, kind, x: 0, z: 0, yaw: 0, pace: 1.1 + r() * .6, phase: r() * 6, swing: 1, i: 0, j: 0, sx: 1, sz: 1, off: (r() - .5) * 1.3, mood: 'walk', time: 0, fx: 0, fz: 0, size: .92 + r() * .16, out: true}); b.tint(n, pick(r, tones)); b.light(n, pick(r, [INK.cyan, INK.pink, INK.lime, INK.gold])) } })
  const corner = p => [p.i * CELL + p.sx * (SIDE + p.off * .6), p.j * CELL + p.sz * (SIDE + p.off * .6)]
  function place(p, focus, from, to) {           // on a pavement between two corners, somewhere in a ring round the viewer
    for (let tries = 0; tries < 12; tries++) {
      const a = r() * Math.PI * 2, l = from + (to - from) * Math.sqrt(r()), i = cellAt(focus.x + Math.cos(a) * l), j = cellAt(focus.z + Math.sin(a) * l), d = pick(r, maze.exits(i, j))
      Object.assign(p, {i, j, sx: DIRS[d][0] || (r() < .5 ? -1 : 1), sz: DIRS[d][1] || (r() < .5 ? -1 : 1), mood: 'walk', out: false})
      const [x, z] = corner(p), along = r() * (CELL - 2 * SIDE)
      p.x = x + DIRS[d][0] * along; p.z = z + DIRS[d][1] * along
      const far = Math.hypot(p.x - focus.x, p.z - focus.z)
      if (far > from * .8 && far < FAR - 4) return
    }
    p.out = true
  }
  function onward(p, time) {                     // at a corner: along an open street, or over the crossing's zebra when its light is red for cars
    const ways = []
    for (const d of [p.sx > 0 ? 1 : 3, p.sz > 0 ? 2 : 0]) if (maze.has(p.i, p.j, d)) ways.push({i: p.i + DIRS[d][0], j: p.j + DIRS[d][1], sx: DIRS[d][0] ? -p.sx : p.sx, sz: DIRS[d][1] ? -p.sz : p.sz})
    for (const across of [0, 1]) {               // 0: along x, in front of the arm to the north or south
      const arm = across ? p.sx > 0 ? 1 : 3 : p.sz > 0 ? 2 : 0, open = maze.has(p.i, p.j, arm)
      ways.push({i: p.i, j: p.j, sx: across ? p.sx : -p.sx, sz: across ? -p.sz : p.sz, zebra: open, axis: arm % 2})
    }
    const on = pick(r, ways.filter(w => !(w.i === p.pi && w.j === p.pj && w.sx === p.psx && w.sz === p.psz)))
    if (on.zebra && maze.degree(p.i, p.j) > 2 && (town.axisGreen(time) === on.axis || time % 9 > 2.5)) { p.mood = 'wait'; p.time = .5 + r(); return }
    Object.assign(p, {pi: p.i, pj: p.j, psx: p.sx, psz: p.sz, i: on.i, j: on.j, sx: on.sx, sz: on.sz, hurry: on.zebra ? 1.7 : 1})
  }
  function walk(p, dt, time, scares) {
    for (const s of scares) {
      const dx = p.x - s.x, dz = p.z - s.z, l = dx * dx + dz * dz
      if (l < s.r * s.r) { const m = Math.sqrt(l) || 1; if (p.mood !== 'flee') p.pace2 = 4.6 + r() * 1.6; p.mood = 'flee'; p.time = 2 + r() * 2.5; p.fx = dx / m; p.fz = dz / m; break }
    }
    let speed = p.pace * (p.hurry ?? 1), tx, tz
    if (p.mood === 'flee') {
      speed = p.pace2; tx = p.x + p.fx * 5; tz = p.z + p.fz * 5; p.time -= dt
      if (p.time <= 0) { Object.assign(p, {mood: 'back', time: 6, i: cellAt(p.x), j: cellAt(p.z)}); p.sx = Math.sign(p.x - p.i * CELL) || 1; p.sz = Math.sign(p.z - p.j * CELL) || 1 }
    } else {
      if (p.mood === 'wait') { p.time -= dt; if (p.time <= 0) { p.mood = 'walk'; onward(p, time) } }
      ;[tx, tz] = corner(p)
      if (p.mood === 'back') { speed = 2.4; p.time -= dt; if (p.time < 0) p.out = true }
    }
    const dx = tx - p.x, dz = tz - p.z, l = Math.hypot(dx, dz)
    if (p.mood === 'wait' || l < .01) { p.swing += (0 - p.swing) * Math.min(1, dt * 8) }
    else {
      const go = Math.min(l, speed * dt)
      p.x += dx / l * go; p.z += dz / l * go; p.yaw = turnTo(p.yaw, yawTo(dx, dz), dt * (p.mood === 'flee' ? 14 : 6)); p.phase += speed * dt * 3.6 / p.size
      p.swing += ((p.mood === 'flee' ? 1.25 : Math.min(.75, .32 + speed * .17)) - p.swing) * Math.min(1, dt * 8)
      if (p.mood !== 'walk') pushOut(p, .35, town.near(p.x, p.z, 1))
      if (l < .5 && p.mood !== 'flee') { p.mood = 'walk'; onward(p, time) }
    }
  }

  // ---- traffic
  const models = ['gibbous', 'hingeline', 'bastion'], per = lean ? 3 : 7, cars = [], paints = Object.values(PAINTS)
  models.forEach((name, m) => {
    const b = kit.batch(buildBody(name, {wheels: true}), per)
    group.add(b.mesh)
    for (let n = 0; n < per; n++) { cars.push({b, n, mood: 'drive', out: true, parks: n % 7 > 4, x: 0, y: 0, z: 0, yaw: 0, speed: 0, top: 9 + r() * 4, vx: 0, vy: 0, vz: 0, tilt: 0, roll: 0, turn: 0, time: 0, stuck: 0, pts: [], at: 0, i: 0, j: 0, d: 0}); b.tint(n, m === 1 ? pick(r, ['#d9a21c', '#d9d2c4', '#2c7c84']) : pick(r, paints)); b.light(n, pick(r, [NEONS.off, NEONS.off, NEONS.cyan, NEONS.pink])) }
  })
  function enterLane(c) { const from = c.d; c.i += DIRS[from][0]; c.j += DIRS[from][1]; c.d = pick(r, maze.exits(c.i, c.j).filter(d => d !== (from + 2) % 4)); c.from = from; c.pts = lane(c.i, c.j, from, c.d); c.at = 0 }
  function placeCar(c, focus, from, to) {
    for (let tries = 0; tries < 14; tries++) {
      const a = r() * Math.PI * 2, l = from + (to - from) * r(), i = cellAt(focus.x + Math.cos(a) * l), j = cellAt(focus.z + Math.sin(a) * l), d = pick(r, maze.exits(i, j)), [dx, dz] = DIRS[d]
      const along = c.parks ? 17 + r() * 25 : 30, side = c.parks ? 6.7 : LANE, x = i * CELL + dx * along - dz * side, z = j * CELL + dz * along + dx * side, far = Math.hypot(x - focus.x, z - focus.z)
      if (far < from * .7 || far > to + 24 || cars.some(o => o !== c && !o.out && Math.hypot(o.x - x, o.z - z) < 9)) continue
      Object.assign(c, {x, z, y: 0, i, j, d, yaw: yawTo(dx, dz), speed: c.parks ? 0 : 6, mood: c.parks ? 'park' : 'drive', out: false, tilt: 0, roll: 0, stuck: 0})
      if (!c.parks) enterLane(c)
      return
    }
    c.out = true
  }
  const matrix = kit.matrix
  function drive(c, dt, time, blocks) {
    // What is in the way: a few metres of lane ahead, two metres wide.
    const fx = -Math.sin(c.yaw), fz = -Math.cos(c.yaw)
    let gap = 40
    const see = (x, z, l) => { const dx = x - c.x, dz = z - c.z, f = dx * fx + dz * fz, s = Math.abs(dx * -fz + dz * fx); if (f > 0 && f < 22 && s < 1.9) gap = Math.min(gap, f - l) }
    for (const o of cars) if (o !== c && !o.out) see(o.x, o.z, 5.4)
    for (const o of blocks) see(o.x, o.z, o.l ?? 4)
    if (c.stuck > 5) gap = 40
    const left = 14.2 - c.at * 2, red = left > -1.5 && maze.degree(c.i, c.j) > 2 && (town.axisGreen(time) !== c.from % 2 || town.amber(time) && left > 5)
    if (red) gap = Math.min(gap, Math.max(0, left))
    const bend = c.from !== c.d && c.at > 4 && c.at < 22 ? .55 : 1, want = Math.min(c.top * bend, Math.max(0, gap - 1) * 1.1)
    c.speed += Math.max(-13 * dt, Math.min(4.5 * dt, want - c.speed))
    c.stuck = c.speed < .4 && !red ? c.stuck + dt : Math.max(0, c.stuck - dt * 2)
    let go = c.speed * dt
    while (go > 0) {
      const k = Math.floor(c.at), a = c.pts[k], b = c.pts[k + 1]
      if (!b) { const keep = c.at - k; enterLane(c); c.at = Math.max(0, keep); break }
      const l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, room = (1 - (c.at - k)) * l
      if (go < room) { c.at += go / l; go = 0 } else { c.at = k + 1; go -= room }
    }
    const k = Math.min(c.pts.length - 1, Math.floor(c.at)), a = c.pts[k], b = c.pts[k + 1] ?? [a[0] + fx * 2, a[1] + fz * 2], t = c.at - k, m = c.pts[Math.min(c.pts.length - 1, k + 2)]
    c.x = a[0] + (b[0] - a[0]) * t; c.z = a[1] + (b[1] - a[1]) * t
    if (Math.hypot(m[0] - c.x, m[1] - c.z) > .6) c.yaw = turnTo(c.yaw, yawTo(m[0] - c.x, m[1] - c.z), dt * c.speed * .32)
  }
  function tumble(c, dt) {
    c.vy -= 20 * dt; c.x += c.vx * dt; c.z += c.vz * dt; c.y += c.vy * dt; c.yaw += c.turn * dt; c.roll += c.spin * dt
    if (c.y <= 0) { c.y = 0; if (c.vy < -4) c.vy *= -.3; else c.vy = 0; const k = Math.exp(-dt * 2.4); c.vx *= k; c.vz *= k; c.turn *= k; const flat = Math.round(c.roll / Math.PI) * Math.PI; c.roll += (flat - c.roll) * Math.min(1, dt * 7); c.spin *= Math.exp(-dt * 6) }
    const hit = pushOut(c, 1.5, town.near(c.x, c.z, 2)), into = hit ? -(c.vx * hit.nx + c.vz * hit.nz) : 0
    if (into > 0) { c.vx += hit.nx * into * 1.4; c.vz += hit.nz * into * 1.4; if (into > 19) town.collapse(hit.box, c.x, c.z, 7, 3) }
  }
  return {
    folk, cars,
    /** A blow, a ram, a wave: the car leaves its lane for good. */
    knock(c, vx, vy, vz) { Object.assign(c, {mood: 'loose', vx, vy, vz, turn: (r() - .5) * 7, spin: vy > 5 ? (r() - .5) * 9 : 0, time: 0}) },
    shift(x, z) { const di = Math.round(x / CELL), dj = Math.round(z / CELL); for (const p of [...folk, ...cars]) { p.x += x; p.z += z; p.i += di; p.j += dj; if (p.pi !== undefined) { p.pi += di; p.pj += dj } p.pts?.forEach(q => { q[0] += x; q[1] += z }) } },
    settle(focus) { for (const p of folk) place(p, focus, 8, 100); for (const c of cars) placeCar(c, focus, 30, 110) },
    /** scares: [{x, z, r}] what people run from. blocks: [{x, z, l}] what cars stop for. eye: the camera; nobody is drawn with their head in it. */
    update(dt, time, focus, scares, blocks, eye) {
      for (const p of folk) {
        if (p.out || Math.abs(p.x - focus.x) + Math.abs(p.z - focus.z) > FAR * 1.4 || Math.hypot(p.x - focus.x, p.z - focus.z) > FAR) place(p, focus, 62, 108)
        if (p.out) { p.b.hide(p.n); continue }
        walk(p, dt, time, scares)
        if (eye.y < 4 && Math.hypot(p.x - eye.x, p.z - eye.z) < 3.2) { p.b.hide(p.n); continue }
        p.b.put(p.n, p.x, maze.road(p.x, p.z) ? 0 : KERB, p.z, p.yaw, p.size); p.b.gait.setXY(p.n, p.phase, p.swing)
      }
      for (const b of kinds) b.gait.needsUpdate = true
      for (const c of cars) {
        if (c.out || Math.hypot(c.x - focus.x, c.z - focus.z) > 135 || c.mood === 'loose' && (c.time += dt) > 9) placeCar(c, focus, 78, 116)
        if (c.out) { c.b.hide(c.n); continue }
        if (c.mood === 'drive') drive(c, dt, time, blocks); else if (c.mood === 'loose') tumble(c, dt)
        const flip = Math.abs(Math.sin(c.roll / 2))
        c.b.set(c.n, matrix(c.x, c.y + flip * 1.45, c.z, c.yaw, 0, c.roll))
      }
    },
  }
}

// The car: an arcade body on a flat plane. It has a heading and a speed but no height and no roll of its own, so it cannot flip or take off;
// what leans is only the picture. Also the driver that follows the lanes by itself. No Three.js.
// ponytail: single body, box walls. Rapier's raycast vehicle is the way up once it may be installed.
import {CELL, DIRS, cellAt, lane} from './maze.mjs'

export const STEP = 1 / 120, TOP = 30, TOP_BOOST = 47, LONG = 1.45, WIDE = 1.05
const clamp = (x, a, b) => Math.min(b, Math.max(a, x))

/** A round thing against upright boxes: moved out in place. Returns the deepest contact {nx, nz, box} or null. */
export function pushOut(p, r, boxes) {
  let hit = null, deep = 0
  for (const b of boxes) {
    const dx = p.x - b.nx, dz = p.z - b.nz, qx = clamp(dx, -b.hw, b.hw), qz = clamp(dz, -b.hd, b.hd), ox = dx - qx, oz = dz - qz, l = Math.hypot(ox, oz)
    if (l >= r) continue
    let nx, nz, depth
    if (l > 1e-6) { nx = ox / l; nz = oz / l; depth = r - l }
    else {                                      // the middle is inside: out through the nearest wall
      const ex = b.hw - Math.abs(dx), ez = b.hd - Math.abs(dz)
      if (ex < ez) { nx = Math.sign(dx) || 1; nz = 0; depth = ex + r } else { nx = 0; nz = Math.sign(dz) || 1; depth = ez + r }
    }
    p.x += nx * depth; p.z += nz * depth
    if (depth > deep) { deep = depth; hit = {nx, nz, box: b} }
  }
  return hit
}

/** near(x, z, r): the boxes round a place. onHit(speed, box, boost): true when the wall gave way. */
export function createCar({x = 0, z = 0, yaw = 0, near = () => [], onHit = () => false} = {}) {
  let left = 0
  const car = {
    x, z, yaw, y: 0, vx: 0, vz: 0, steer: 0, pitch: 0, roll: 0, spin: 0, skid: 0,
    get speed() { return -car.vx * Math.sin(car.yaw) - car.vz * Math.cos(car.yaw) },
    place(nx, nz, nyaw) { Object.assign(car, {x: nx, z: nz, yaw: nyaw, vx: 0, vz: 0, steer: 0, pitch: 0, roll: 0}); left = 0 },
    /** want: {steer -1..1 (right is +), throttle -1..1, boost, brake} */
    update(dt, want) { left += Math.min(dt, .1); while (left >= STEP) { step(want); left -= STEP } },
  }
  function step({steer = 0, throttle = 0, boost = false, brake = false}) {
    if (![steer, throttle].every(Number.isFinite)) steer = throttle = 0
    steer = clamp(steer, -1, 1); throttle = clamp(throttle, -1, 1)
    car.steer += (steer - car.steer) * (1 - Math.exp(-STEP * 11))
    const fx = -Math.sin(car.yaw), fz = -Math.cos(car.yaw), rx = -fz, rz = fx
    let ahead = car.vx * fx + car.vz * fz, side = car.vx * rx + car.vz * rz
    const top = boost ? TOP_BOOST : TOP, before = ahead
    if (boost && throttle >= 0) throttle = 1
    if (throttle > 0) ahead += throttle * (ahead < 0 ? 30 : (boost ? 26 : 15) * Math.max(0, 1 - ahead / top)) * STEP
    if (throttle < 0) ahead = Math.max(Math.min(ahead, -9), ahead + throttle * (ahead > 0 ? 32 : 9) * STEP)
    const drift = brake && Math.abs(car.steer) > .3 && ahead > 9
    if (brake) ahead -= Math.sign(ahead) * Math.min(Math.abs(ahead), (drift ? 9 : 34) * STEP)
    ahead *= Math.exp(-STEP * (throttle === 0 ? .55 : .06))
    // Less lock at speed; the turn is also limited by what tyres hold.
    const angle = car.steer * .62 / (1 + Math.abs(ahead) / 15), hold = (drift ? 34 : 24) / Math.max(6, Math.abs(ahead))
    const turn = clamp(ahead * Math.tan(angle) / 2.9 * (drift ? 1.55 : 1), -hold, hold)
    car.yaw -= turn * STEP
    side *= Math.exp(-STEP * (drift ? 1.6 : 8.5))
    // The way it moves follows the nose; a slide keeps some of its old way.
    const gx = -Math.sin(car.yaw), gz = -Math.cos(car.yaw), ox = fx * ahead + rx * side, oz = fz * ahead + rz * side
    const grip = 1 - Math.exp(-STEP * (drift ? 2.2 : 16)), size = Math.hypot(ox, oz) * Math.sign(ahead || 1)
    car.vx = ox + (gx * size - ox) * grip; car.vz = oz + (gz * size - oz) * grip
    car.skid = Math.min(1, Math.abs(car.vx * -gz + car.vz * gx) / 7)
    car.x += car.vx * STEP; car.z += car.vz * STEP; car.spin += ahead * STEP / .36
    for (const end of [LONG, -LONG]) {
      const p = {x: car.x + gx * end, z: car.z + gz * end}, ax = p.x, az = p.z, hit = pushOut(p, WIDE, near(p.x, p.z, 4))
      if (!hit) continue
      const into = -(car.vx * hit.nx + car.vz * hit.nz)
      if (into > 0 && onHit(into, hit.box, boost)) { car.vx *= .72; car.vz *= .72; continue }        // it went through
      car.x += p.x - ax; car.z += p.z - az
      if (into <= 0) continue
      car.vx += hit.nx * into * 1.18; car.vz += hit.nz * into * 1.18
      const slip = (hit.nx * -gz + hit.nz * gx) * end                                     // a nose against a wall swings along it
      car.yaw -= clamp(slip * into * .0016, -.03, .03)
    }
    car.pitch += (clamp((ahead - before) / STEP * .0032, -.06, .05) - car.pitch) * (1 - Math.exp(-STEP * 7))
    car.roll += (clamp(turn * ahead * .0036, -.08, .08) - car.roll) * (1 - Math.exp(-STEP * 6))
  }
  return car
}

/** Drives for ever: a point ahead on the lane is chased, and at every crossing one of the ways on is drawn. */
export function createAutopilot({maze, random}) {
  let pts = [], at = 0, i = 0, j = 0, heading = 0, stuck = 0, back = 0
  function grow() {
    const [dx, dz] = DIRS[heading], from = heading
    i += dx; j += dz
    const ways = maze.exits(i, j).filter(d => d !== (from + 2) % 4)
    heading = ways[Math.floor(random() * ways.length)]
    pts.push(...lane(i, j, from, heading))
  }
  /** Find a lane from wherever the car stands. */
  function join(car) {
    i = cellAt(car.x); j = cellAt(car.z); at = 0; pts = []
    const u = car.x - i * CELL, v = car.z - j * CELL, fx = -Math.sin(car.yaw), fz = -Math.cos(car.yaw), face = d => DIRS[d][0] * fx + DIRS[d][1] * fz
    const arm = Math.max(Math.abs(u), Math.abs(v)) < 9 ? -1 : Math.abs(u) > Math.abs(v) ? u > 0 ? 1 : 3 : v < 0 ? 0 : 2
    const outward = arm < 0 || maze.has(i, j, arm) && face(arm) >= 0
    const best = list => list.reduce((a, b) => face(b) > face(a) ? b : a)
    heading = arm >= 0 && outward ? arm : best(maze.exits(i, j).filter(d => d !== arm))
    const way = lane(i, j, arm >= 0 && !outward ? (arm + 2) % 4 : heading, heading)
    let from = 0, low = Infinity
    way.forEach(([x, z], k) => { const l = Math.hypot(x - car.x, z - car.z); if (l < low) { low = l; from = k } })
    pts = way.slice(Math.min(way.length - 1, from + 1))
    while (pts.length < 80) grow()
  }
  return {
    join, get route() { return pts.slice(at) },
    shift(x, z) { for (const p of pts) { p[0] += x; p[1] += z } i += Math.round(x / CELL); j += Math.round(z / CELL) },
    /** gap: metres of free road ahead (a car in front). */
    update(car, dt, gap = Infinity) {
      if (pts.length - at < 2) join(car)
      const range = k => Math.hypot(pts[k][0] - car.x, pts[k][1] - car.z)
      for (let k = at, low = range(at); k < Math.min(pts.length, at + 14); k++) if (range(k) < low) { low = range(k); at = k }
      if (range(at) > 16) join(car)
      if (at > 200) { pts.splice(0, at); at = 0 }
      while (pts.length - at < 60) grow()
      const speed = car.speed, ahead = Math.min(pts.length - 1, at + Math.round((5 + Math.max(0, speed) * .42) / 2))
      const [x, z] = pts[ahead], dx = x - car.x, dz = z - car.z, fx = -Math.sin(car.yaw), fz = -Math.cos(car.yaw)
      const side = dx * -fz + dz * fx, front = dx * fx + dz * fz, l2 = Math.max(4, dx * dx + dz * dz)
      let steer = clamp(Math.atan(2 * 2.9 * side / l2) * (1 + Math.abs(speed) / 15) / .62, -1, 1)
      if (front < 0) steer = side < 0 ? -1 : 1
      // How much does the lane turn in the next stretch?
      const [a, b, c] = [3, 8, 13].map(k => pts[Math.min(pts.length - 1, at + k)]), ux = b[0] - a[0], uz = b[1] - a[1], wx = c[0] - b[0], wz = c[1] - b[1]
      const bend = Math.abs(Math.atan2(ux * wz - uz * wx, ux * wx + uz * wz))
      const want = Math.min(front < 0 ? 5 : 15.5 - Math.min(1, bend + Math.abs(steer) * .5) * 7.5, Math.max(0, (gap - 7) * .9))
      stuck = Math.abs(speed) < .8 && want > 2 ? stuck + dt : 0
      if (stuck > 1.6) { back = 1.3; stuck = 0 }
      if (back > 0) { back -= dt; return {steer: -steer, throttle: -1} }
      return {steer, throttle: clamp((want - speed) * .4, -1, .85), brake: want < .5 && speed > 0}
    },
  }
}

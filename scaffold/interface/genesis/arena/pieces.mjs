// Everything that can be knocked down: blocks in one draw call, with just enough physics to fall, tumble, roll to rest and be put back.
// Arithmetic only (no Three.js), so the same code is tested in Node. A block stands while a chain of neighbours holds it up.
export const FIXED = 0, MOVING = 1, RESTING = 2, RETURNING = 3
const G = 22, SLEEP = .35                        // a little heavier than Earth: big things should fall like big things

export function createPieces(capacity, ground) {
  const pos = new Float32Array(capacity * 3), rot = new Float32Array(capacity * 4), size = new Float32Array(capacity * 3)
  const vel = new Float32Array(capacity * 3), spin = new Float32Array(capacity * 3), state = new Uint8Array(capacity), still = new Float32Array(capacity)
  const homePos = new Float32Array(capacity * 3), homeRot = new Float32Array(capacity * 4), home = new Uint8Array(capacity)
  const structure = new Int32Array(capacity).fill(-1), base = new Uint8Array(capacity)
  const structures = []                          // {ids, near: Map(id -> ids), x, z, r}
  const moving = new Set(), dirty = new Set()
  let count = 0
  function turn(i, x, y, z, dt) {                // q += dt/2 * (w,0) * q
    const o = i * 4, a = rot[o], b = rot[o + 1], c = rot[o + 2], w = rot[o + 3], h = dt / 2
    const q = [a + h * (x * w + y * c - z * b), b + h * (y * w + z * a - x * c), c + h * (z * w + x * b - y * a), w - h * (x * a + y * b + z * c)]
    const l = Math.hypot(...q)
    for (let k = 0; k < 4; k++) rot[o + k] = q[k] / l
  }
  /** blocks: [{x, y, z, w, h, d, yaw?, base?, key: [i, j, k]}]. Blocks with neighbouring keys hold each other. */
  function add(blocks, {hidden = false} = {}) {
    if (count + blocks.length > capacity) return null
    const ids = [], byKey = new Map(), id = structures.length
    for (const b of blocks) {
      const i = count++, yaw = (b.yaw ?? 0) / 2
      pos.set([b.x, b.y, b.z], i * 3); size.set([b.w, b.h, b.d], i * 3); rot.set([0, Math.sin(yaw), 0, Math.cos(yaw)], i * 4)
      homePos.set(pos.subarray(i * 3, i * 3 + 3), i * 3); homeRot.set(rot.subarray(i * 4, i * 4 + 4), i * 4)
      structure[i] = id; base[i] = b.base ? 1 : 0; home[i] = hidden ? 0 : 1
      ids.push(i); byKey.set(b.key.join(), i); dirty.add(i)
    }
    const near = new Map()
    blocks.forEach((b, n) => {
      const [x, y, z] = b.key, list = []
      for (const [dx, dy, dz] of [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]]) {
        const other = byKey.get([x + dx, y + dy, z + dz].join())
        if (other !== undefined) list.push(other)
      }
      near.set(ids[n], list)
    })
    const xs = blocks.map(b => b.x), zs = blocks.map(b => b.z), x = (Math.min(...xs) + Math.max(...xs)) / 2, z = (Math.min(...zs) + Math.max(...zs)) / 2
    structures.push({ids, near, x, z, r: Math.max(...blocks.map(b => Math.hypot(b.x - x, b.z - z) + Math.max(b.w, b.d)))})
    return ids
  }
  function loosen(i, vx, vy, vz, tumble = 2) {
    const o = i * 3
    if (state[i] === FIXED) { vel[o] = vel[o + 1] = vel[o + 2] = 0 }
    state[i] = MOVING; still[i] = 0
    vel[o] += vx; vel[o + 1] += vy; vel[o + 2] += vz
    const n = Math.sin(i * 12.9898) * tumble, m = Math.cos(i * 78.233) * tumble
    spin[o] += n; spin[o + 1] += (n + m) * .3; spin[o + 2] += m
    moving.add(i)
  }
  // Whatever no longer reaches the ground through standing neighbours comes down.
  function settle(hit) {
    for (const s of hit) {
      const {ids, near} = structures[s], held = new Set(ids.filter(i => base[i] && state[i] === FIXED)), queue = [...held]
      while (queue.length) for (const n of near.get(queue.pop())) if (state[n] === FIXED && !held.has(n)) { held.add(n); queue.push(n) }
      for (const i of ids) if (state[i] === FIXED && !held.has(i)) loosen(i, 0, 0, 0, .5)
    }
  }
  /** Everything within r of a point flies out. Returns how many standing blocks broke loose. */
  function blast(x, y, z, r, force) {
    const hit = new Set()
    let broke = 0
    structures.forEach((s, id) => {
      for (const i of s.ids) {
        const o = i * 3, dx = pos[o] - x, dy = pos[o + 1] - y, dz = pos[o + 2] - z, l = Math.hypot(dx, dy, dz)
        if (l > r || home[i] === 0 && state[i] === FIXED) continue
        const push = force * (1 - l / r * .7) / Math.max(.6, l)
        if (state[i] === FIXED) { broke++; hit.add(id) }
        loosen(i, dx * push, Math.abs(dy) * push * .6 + force * .35, dz * push, 4)
      }
    })
    settle(hit)
    return broke
  }
  /** A pull towards a point; blocks near its heart come off the wall. */
  function pull(x, y, z, r, force, dt) {
    const hit = new Set()
    structures.forEach((s, id) => {
      if (Math.hypot(s.x - x, s.z - z) > r + s.r + 30) return
      for (const i of s.ids) {
        const o = i * 3, dx = x - pos[o], dy = y - pos[o + 1], dz = z - pos[o + 2], l = Math.hypot(dx, dy, dz)
        if (l > r) continue
        if (state[i] === FIXED) { if (l > r * .45 || !home[i]) continue; hit.add(id) }
        const f = force * dt * (1 - l / r) / Math.max(1, l), swirl = f * .8
        loosen(i, dx * f + dz * swirl, dy * f + G * dt * .9, dz * f - dx * swirl, .15)
        for (let k = 0; k < 3; k++) vel[o + k] *= 1 - dt * 1.4
      }
    })
    settle(hit)
  }
  /** Cut along a plane inside a segment's reach: blocks on the line split off to their own side. */
  function cut(from, to, normal, height) {
    const hit = new Set(), ax = to[0] - from[0], az = to[2] - from[2], len = Math.hypot(ax, az) || 1
    let broke = 0
    structures.forEach((s, id) => {
      for (const i of s.ids) {
        const o = i * 3, px = pos[o] - from[0], py = pos[o + 1] - from[1], pz = pos[o + 2] - from[2]
        const along = (px * ax + pz * az) / len, off = px * normal[0] + py * normal[1] + pz * normal[2]
        if (along < -2 || along > len + 2 || Math.abs(off) > size[o] * .75 || Math.abs(py) > height || home[i] === 0 && state[i] === FIXED) continue
        const way = off >= 0 ? 1 : -1
        if (state[i] === FIXED) { broke++; hit.add(id) }
        loosen(i, normal[0] * way * 5, normal[1] * way * 5 + 3, normal[2] * way * 5, 3)
      }
    })
    settle(hit)
    return broke
  }
  function goHome(i) { state[i] = RETURNING; moving.add(i) }
  /** Fallen blocks within r fly back to where they stood. */
  function mend(x, z, r) {
    let n = 0
    for (let i = 0; i < count; i++) if (state[i] !== FIXED && home[i] && Math.hypot(homePos[i * 3] - x, homePos[i * 3 + 2] - z) < r) { goHome(i); n++ }
    return n
  }
  function step(dt) {
    for (const i of moving) {
      const o = i * 3
      dirty.add(i)
      if (state[i] === RETURNING) {
        const k = 1 - Math.exp(-dt * 5)
        let left = 0
        for (let a = 0; a < 3; a++) { const d = homePos[o + a] - pos[o + a]; pos[o + a] += d * k; left += Math.abs(d) }
        for (let a = 0; a < 4; a++) rot[i * 4 + a] += (homeRot[i * 4 + a] - rot[i * 4 + a]) * k
        if (left < .03) { restore(i); moving.delete(i) }
        continue
      }
      vel[o + 1] -= G * dt
      for (let a = 0; a < 3; a++) pos[o + a] += vel[o + a] * dt
      turn(i, spin[o], spin[o + 1], spin[o + 2], dt)
      const floor = ground(pos[o], pos[o + 2]) + Math.min(size[o], size[o + 1], size[o + 2]) * .5
      if (pos[o + 1] < floor) {
        pos[o + 1] = floor
        const hard = -vel[o + 1]
        vel[o + 1] = hard > 2.5 ? hard * .28 : 0
        const grip = Math.exp(-dt * (hard > 2.5 ? 3 : 9))
        for (const a of [0, 2]) vel[o + a] *= grip
        for (let a = 0; a < 3; a++) spin[o + a] *= grip
        if (Math.hypot(vel[o], vel[o + 1], vel[o + 2]) < SLEEP) still[i] += dt; else still[i] = 0
        if (still[i] > .3) { state[i] = RESTING; vel.fill(0, o, o + 3); spin.fill(0, o, o + 3); moving.delete(i) }
      }
    }
  }
  function restore(i) {
    const o = i * 3
    pos.set(homePos.subarray(o, o + 3), o); rot.set(homeRot.subarray(i * 4, i * 4 + 4), i * 4)
    vel.fill(0, o, o + 3); spin.fill(0, o, o + 3); state[i] = FIXED; dirty.add(i)
  }
  /** Resting blocks fall again when the ground under them is taken away. */
  function wake(x, z, r) {
    const hit = new Set()
    for (let i = 0; i < count; i++) {
      const o = i * 3
      if (Math.hypot(pos[o] - x, pos[o + 2] - z) > r) continue
      if (state[i] === RESTING) loosen(i, 0, 0, 0, .3)
      else if (state[i] === FIXED && base[i] && home[i] && pos[o + 1] - size[o + 1] / 2 - ground(pos[o], pos[o + 2]) > .9) { hit.add(structure[i]); loosen(i, 0, 0, 0, .3) }
    }
    settle(hit)
  }
  function reset() { moving.clear(); for (let i = 0; i < count; i++) if (state[i] !== FIXED) restore(i) }
  /** Forget everything added after the mark (raised walls, a former world). */
  function rewind(mark) {
    for (let i = mark.count; i < count; i++) { moving.delete(i); state[i] = FIXED; size.fill(0, i * 3, i * 3 + 3); dirty.add(i); structure[i] = -1 }
    count = mark.count; structures.length = mark.structures
  }
  return {pos, rot, size, state, home, add, blast, pull, cut, mend, step, wake, reset, rewind, loosen, dirty, moving,
    mark: () => ({count, structures: structures.length}), get count() { return count },
    standing: () => { let n = 0; for (let i = 0; i < count; i++) if (state[i] === FIXED) n++; return n }}
}

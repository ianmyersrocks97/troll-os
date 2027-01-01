// +Y up, +Z towards the viewer. The two renderers share the same surface, pose and anchor math.
import DATA from './repertoire-3d.json' with {type: 'json'}
import {createRepertoire3D, decodeModelPoints, LOCOMOTIONS, POINT_COUNT} from './model3d-sampler.mjs'

export const repertoire = createRepertoire3D(DATA)
// Home has a single companion and a separate, room-clock-driven cloud.
export const homeForm = {entry: null, pose: null, style: null}
const clamp = (x, a, b) => Math.max(a, Math.min(b, x))
const mix = (x, y, k) => x + (y - x) * k
export const smooth = t => t * t * (3 - 2 * t)
const faceKeys = ['x', 'y', 'z', 'w', 'h']
const blankFace = () => ({x: 0, y: 0, z: 0, w: 0, h: 0})
const points = () => new Float32Array(POINT_COUNT * 6)
const modes = () => new Float32Array(LOCOMOTIONS.length)
export function surfacePoints(entry) {
  return repertoire.get(entry.id) === entry ? repertoire.points(entry.id) : entry.points ?? decodeModelPoints(entry.pts)
}

export function createMorph3DState(entry = null) {
  const state = {
    entry: null, fromPts: points(), toPts: points(), curPts: points(),
    fromFace: blankFace(), toFace: blankFace(), curFace: blankFace(),
    fromModes: modes(), weights: modes(), mode: 0, morphT: 1, morphDuration: .55,
  }
  if (entry) setMorph3D(state, entry)
  return state
}

// An interrupted curl is itself a valid starting mesh. Snapshot the gait weights too,
// so a wing, stride or tail wave cannot suddenly switch on at the first frame.
export function setMorph3D(s, entry) {
  if (entry === s.entry) return s
  if (!entry) { s.entry = null; return s }
  const pts = surfacePoints(entry)
  const first = !s.entry
  s.fromPts.set(first ? pts : s.curPts)
  Object.assign(s.fromFace, first ? entry.faceAnchor : s.curFace)
  s.toPts.set(pts)
  Object.assign(s.toFace, entry.faceAnchor)
  s.mode = Math.max(0, LOCOMOTIONS.indexOf(entry.locomotion))
  if (first) {
    s.curPts.set(pts)
    Object.assign(s.curFace, entry.faceAnchor)
    s.weights.fill(0)
    s.weights[s.mode] = 1
  }
  s.fromModes.set(s.weights)
  s.entry = entry
  s.morphT = first ? 1 : 0
  return s
}

export function stepMorph3D(s, dt, calm = false, progress) {
  if (!s.entry) return s
  const t = calm ? 1 : clamp(progress ?? (s.morphT + dt / s.morphDuration), 0, 1)
  if (t === s.morphT) return s
  s.morphT = t
  const k = smooth(t), wave = Math.sin(Math.PI * t)
  for (let j = 0; j < s.weights.length; j++) s.weights[j] = mix(s.fromModes[j], +(s.mode === j), k)
  if (t === 0 || t === 1) {
    s.curPts.set(t ? s.toPts : s.fromPts)
    Object.assign(s.curFace, t ? s.toFace : s.fromFace)
    return s
  }
  const a = s.fromPts, b = s.toPts, c = s.curPts
  for (let i = 0; i < c.length; i += 6) {
    const x = mix(a[i], b[i], k), y = mix(a[i+1], b[i+1], k), z = mix(a[i+2], b[i+2], k)
    const twist = wave * (.24 + .18 * y), cs = Math.cos(twist), sn = Math.sin(twist), r = 1 + wave * .08
    c[i] = (cs * x + sn * z) * r
    c[i+1] = y
    c[i+2] = (cs * z - sn * x) * r
    const u = mix(a[i+3], b[i+3], k), v = mix(a[i+4], b[i+4], k), w = mix(a[i+5], b[i+5], k)
    const len = Math.hypot(u, v, w)
    if (len < 1e-6) { c[i+3] = a[i+3]; c[i+4] = a[i+4]; c[i+5] = a[i+5] }
    else { c[i+3] = (u * cs + w * sn) / len; c[i+4] = v / len; c[i+5] = (w * cs - u * sn) / len }
  }
  const f = s.curFace
  for (let i = 0; i < faceKeys.length; i++) {
    const key = faceKeys[i]
    f[key] = mix(s.fromFace[key], s.toFace[key], k)
  }
  const twist = wave * (.24 + .18 * f.y), cs = Math.cos(twist), sn = Math.sin(twist), x = f.x
  f.x = (x * cs + f.z * sn) * (1 + wave * .08)
  f.z = (f.z * cs - x * sn) * (1 + wave * .08)
  return s
}

// Compute trig once per frame. Pass the previous pose as out to smooth changes of direction.
export function computeBodyPose3D(p, locomotion, out = {}) {
  const t = p.time ?? 0, vx = p.vx ?? 0, vy = p.vy ?? 0
  const amplitude = p.calm ? 0 : clamp(p.breathe ?? 1, 0, 1)
  const speed = Math.min(1, Math.hypot(vx, vy) / 230)
  const w = typeof locomotion === 'string' ? null : locomotion
  out.biped = amplitude * (w ? w[0] : +(locomotion === 'biped'))
  out.quad = amplitude * (w ? w[1] : +(locomotion === 'quadruped'))
  out.wing = amplitude * (w ? w[2] : +(locomotion === 'winged'))
  out.snake = amplitude * (w ? w[3] : +(locomotion === 'serpentine'))
  out.hop = amplitude * (w ? w[4] : +(locomotion === 'bouncy_prop'))
  out.relic = amplitude * (w ? w[5] : +(locomotion === 'floating_relic'))
  const gaze = p.stare || p.state === 'FOURTH_WALL_STARE' ? 0 : amplitude
  const ease = amplitude && p.dt != null ? 1 - Math.exp(-Math.max(0, p.dt) * 10) : 1
  const yaw = gaze * clamp((p.look?.[0] ?? 0) * .44 + vx * .0015 + out.relic * .21 * Math.sin(t * 1.3), -.65, .65)
  const pitch = gaze * clamp((p.look?.[1] ?? 0) * .26 + vy * .001, -.38, .38)
  const roll = amplitude * clamp(-vx * .0012, -.28, .28)
  out.yaw = mix(out.yaw ?? yaw, yaw, ease)
  out.pitch = mix(out.pitch ?? pitch, pitch, ease)
  out.roll = mix(out.roll ?? roll, roll, ease)
  out.cy = Math.cos(out.yaw); out.sy = Math.sin(out.yaw)
  out.cp = Math.cos(out.pitch); out.sp = Math.sin(out.pitch)
  out.cr = Math.cos(out.roll); out.sr = Math.sin(out.roll)
  out.time = t; out.speed = speed; out.scale = p.scale ?? 1
  const sq = clamp(p.squash ?? 0, -.8, .85) * amplitude
  const stir = amplitude * (p.stir ?? 0)
  out.stir = mix(out.stir ?? stir, stir, ease)
  const hop = Math.abs(Math.sin(t * 3.6)), joy = 1 + .7 * out.stir + Math.abs(sq)
  out.stretch = 1 - sq * .54 + out.hop * (hop - .55) * .14
  out.radial = 1 / Math.sqrt(out.stretch)
  out.lean = out.hop * clamp(vx * .00046, -.14, .14)
  out.pulse = 1 + out.relic * .038 * Math.sin(t * 2.6)
  out.chest = out.biped * .052 * Math.sin(t * 2.8)
  out.stride = out.biped * Math.sin(t * 8) * (.035 + speed * .22)
  out.flap = out.wing * Math.sin(t * 5.2) * (.48 + speed * .24)
  out.bob = out.biped * (.012 + .05 * speed) * Math.sin(t * 16) +
    out.quad * (.02 + speed * .067) * Math.sin(t * 9) +
    out.wing * .082 * Math.sin(t * 2.6) + out.snake * .055 * Math.sin(t * 2) +
    out.hop * hop * .15 * joy + out.relic * .098 * Math.sin(t * 1.7)
  return out
}

function rotate(x, y, z, p, out) {
  const a = p.cy * x + p.sy * z, b = p.cy * z - p.sy * x, c = p.cp * y - p.sp * b
  out.x = p.cr * a - p.sr * c
  out.y = p.sr * a + p.cr * c
  out.z = p.sp * y + p.cp * b
  return out
}

export function deformPoint3D(x, y, z, p, out = {}) {
  const t = p.time
  let dx = p.lean * y, dy = p.bob, dz = 0
  if (p.biped) {
    const swell = p.chest * Math.max(0, 1 - Math.abs(y - .35) * 4)
    dx += x * swell; dz += z * swell
    dz += p.stride * clamp(x * 9, -1, 1) * clamp((-.15 - y) * 1.8, 0, 1)
    const twist = p.stride * Math.max(0, y - .1)
    dx += twist * z; dz -= twist * x
  }
  if (p.quad) dy += p.quad * ((.026 + .075 * p.speed) * Math.sin(t * 9 - z * 3.5) + Math.max(z, 0) * p.speed * .13)
  if (p.wing) dy += p.flap * Math.max(0, Math.abs(x) - .22)
  if (p.snake) {
    dx += p.snake * .14 * Math.sin(t * 3.4 - y * 3.8)
    dz += p.snake * .085 * Math.sin(t * 3.4 - y * 4.6 + 1.4)
  }
  const radial = p.radial * p.pulse * p.scale
  return rotate((x + dx) * radial, (y * p.stretch + dy) * p.scale, (z + dz) * radial, p, out)
}

export function createProjection3D(count = 1024) {
  return {cells: new Float32Array(count * 3), face: blankFace(), point: {}, pose: {}}
}

// Cache the directions for five passes over the same 256 surface samples.
const jitter = new Float32Array(POINT_COUNT * 5 * 3)
for (let i = POINT_COUNT; i < jitter.length / 3; i++) {
  const a = i * 2.399963
  jitter[i*3] = Math.cos(a); jitter[i*3+1] = Math.sin(a); jitter[i*3+2] = Math.sin(a * .71)
}

// Extra glyphs occupy stable tangent-plane offsets, never new random samples between frames.
export function projectModel3DToCells(curPts, curFace, locomotion, tall, p = {}, out = createProjection3D(p.count)) {
  const pose = computeBodyPose3D(p, locomotion, out.pose), q = out.point, cells = out.cells
  const size = tall * .5
  for (let i = 0; i < cells.length / 3; i++) {
    const j = (i % POINT_COUNT) * 6, nx = curPts[j+3], ny = curPts[j+4], nz = curPts[j+5]
    let x = curPts[j], y = curPts[j+1], z = curPts[j+2]
    if (i >= POINT_COUNT) {
      const k = (i - POINT_COUNT) * 3 % (jitter.length - POINT_COUNT * 3) + POINT_COUNT * 3
      const u = jitter[k], v = jitter[k+1], w = jitter[k+2], dot = u * nx + v * ny + w * nz
      x += (u - nx * dot) * .061; y += (v - ny * dot) * .061; z += (w - nz * dot) * .061
    }
    deformPoint3D(x, y, z, pose, q)
    const depth = q.z, factor = size * 3.4 / Math.max(1, 3.4 - depth)
    cells[i*3] = q.x * factor; cells[i*3+1] = -q.y * factor
    rotate(nx, ny, nz, pose, q)
    const key = Math.max(0, -.48 * q.x + .64 * q.y + .6 * q.z)
    const rim = (1 - Math.abs(q.z)) ** 2
    cells[i*3+2] = clamp(Math.round(2.4 + key * 4.3 + rim * 2 + depth * 1.5 + Math.min(0, q.z) * 1.8), 0, 8)
  }
  const f = out.face
  deformPoint3D(curFace.x, curFace.y, curFace.z, pose, q)
  const factor = size * 3.4 / Math.max(1, 3.4 - q.z)
  f.x = q.x * factor; f.y = -q.y * factor; f.z = q.z
  f.yaw = pose.yaw; f.roll = -pose.roll
  f.w = Math.max(26, curFace.w * factor * pose.scale * pose.radial * Math.cos(pose.yaw * .55))
  f.h = Math.max(13, curFace.h * factor * pose.scale * pose.stretch)
  return out
}

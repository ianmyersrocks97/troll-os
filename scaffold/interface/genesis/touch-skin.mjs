// Charter: 3B offline / M4 stop / R7 + Q-H + Q-J (HANDSFREE_LEVEL = H0).
// The one adapter between the glyph orb and all six owner coach-app w/r118-recovered
// touch-physics boards (Jelly, Pond=water, Paper=paper, Quilt=cloth, Wood=fire, Ice=crystal).
// Every board owns its own physics constants, ripple/cloth/ember/fracture rules, and trail;
// this module feeds pointer events, advances clocks, and samples displacement/light fields for glyphs.
import {jelly, gashWidth} from './vendor/coach-portal/portal-board-jelly.mjs'
import {emberColor, emberFade, dwellAlpha, COOL_MS, FADE_MS, FADE_OUT_MS, woodSecretInit, woodSecret} from './vendor/coach-portal/portal-board-wood.mjs'
import {BIG, TRAIL, crackT, crackAlpha, trailReach, trailLife, crackShape, visible, newSecret as newIceSecret, iceSecret} from './vendor/coach-portal/portal-board-ice.mjs'
import {generateFracture} from './vendor/coach-portal/cracked-glass-core.mjs'
import {HOLD} from './hold-settings.mjs'

export const BOARD_MATERIALS = Object.freeze(['jelly', 'water', 'paper', 'cloth', 'fire', 'crystal'])
export const PROVIDERS = Object.freeze({jelly, water: 'pond', paper: 'paper', cloth: 'cloth', fire: 'wood', crystal: 'ice'})

const {exp, sin, cos, hypot, min, max, floor, round, abs} = Math
const clamp = (v, a = 0, b = 1) => max(a, min(b, v))
const FACE = {min: [-1, -1], size: [2, 2]}
const toUV = (x, y) => [clamp((x + 1) / 2), clamp((y + 1) / 2)]

let threeHookReady = false
async function ensureThreeHook() {
  if (threeHookReady) return
  threeHookReady = true
  if (typeof process !== 'undefined' && process.versions?.node) {
    try {
      const modId = 'node:' + 'module'
      const mod = await import(/* @vite-ignore */ modId)
      if (typeof mod.registerHooks === 'function') {
        const threeUrl = new URL('./vendor/coach-portal/three-headless.mjs', import.meta.url).href
        mod.registerHooks({
          resolve(specifier, context, nextResolve) {
            if (specifier === 'three') return {url: threeUrl, shortCircuit: true}
            return nextResolve(specifier, context)
          }
        })
      }
    } catch { /* Vite/browser path uses resolve.alias */ }
  }
}

export function boardConstants(board = jelly) {
  const s = board.vertexDecls, num = (re, name) => {
    const m = s.match(re)
    if (!m) throw Error('Board shader changed: ' + name)
    return m.slice(1).map(Number)
  }
  const [dentRad] = num(/rad=uDentRadius\*([\d.]+)/, 'dent radius')
  const [dentAmt] = num(/h=uDent\*([\d.]+)\*t\.z/, 'dent amount')
  const [maxAge] = num(/age>([\d.]+)\)continue/, 'ripple age')
  const [decay, spread] = num(/exp\(-age\*([\d.]+)\)\*exp\(-dn\*([\d.]+)\)/, 'ripple decay')
  const [k, w] = num(/phase=dn\*([\d.]+)-age\*([\d.]+)/, 'ripple phase')
  const [slosh] = num(/dir\*env\*([\d.]+)\*cs/, 'slosh')
  return Object.freeze({dentRad, dentAmt, maxAge, decay, spread, k, w, slosh})
}

const vec = n => ({x: 0, y: 0, z: 0, w: 0, set(...a) { ['x', 'y', 'z', 'w'].slice(0, n).forEach((k, i) => this[k] = a[i]); return this }})
function headless() {
  class Vector2 { constructor(x = 0, y = 0) { Object.assign(this, vec(2)); this.x = x; this.y = y } }
  class Vector4 { constructor(x = 0, y = 0, z = 0, w = 0) { Object.assign(this, vec(4)); this.set(x, y, z, w) } }
  class Box3 {
    constructor() { this.max = {x: -Infinity, y: -Infinity, z: -Infinity} }
    union(b) { for (const k of 'xyz') this.max[k] = max(this.max[k], b.max[k]); return this }
  }
  class DirectionalLight { constructor() { this.position = vec(3) } }
  return {Vector2, Vector4, Box3, DirectionalLight}
}

function makeJellyAdapter(getUnitPx) {
  const C = boardConstants(jelly)
  const uniforms = Object.fromEntries(Object.entries(jelly.uniforms).map(([k, v]) => [k, {value: v.value}]))
  uniforms.uTime = {value: 0}
  return {
    constants: C,
    async init() {
      const own = Object.getOwnPropertyDescriptor(globalThis, 'matchMedia')
      globalThis.matchMedia = () => ({matches: false})
      let started
      try {
        started = jelly.init({
          THREE: headless(), uniforms, material: {}, scene: {add() {}},
          mesh: {isMesh: true, geometry: {computeBoundingBox() {}, boundingBox: {max: {x: 1, y: 1, z: .2}}}},
          face: {w: 2, h: 2}, toWorld: (u, v) => [(u * 2 - 1) * getUnitPx(), (v * 2 - 1) * getUnitPx()], wake() {}
        })
      } finally { if (own) Object.defineProperty(globalThis, 'matchMedia', own); else delete globalThis.matchMedia }
      await started
    },
    reset() {
      jelly.dispose?.()
      uniforms.uRipple.value = []; uniforms.uTrail.value = []; uniforms.uTrailN.value = 0
    },
    press(u, v) { jelly.press(1, u, v) },
    move(u, v, lu, lv) { jelly.move(1, u, v, lu, lv) },
    release(u, v) { jelly.release(1, u, v) },
    step(dt, frameNow, elapsedS) {
      uniforms.uTime.value = elapsedS
      return jelly.step(dt, frameNow)
    },
    ripples() {
      const t = uniforms.uTime.value
      return uniforms.uRipple.value.filter(r => r.w > 0 && t - r.z < C.maxAge).length
    },
    live(down) {
      if (down) return true
      const time = uniforms.uTime.value
      for (const r of uniforms.uRipple.value) if (r.w > 0 && time - r.z >= 0 && time - r.z <= C.maxAge) return true
      return false
    },
    field(x, y, down, out) {
      const px = x, py = -y, time = uniforms.uTime.value, fw = FACE.size[0]
      if (down) {
        const cx = FACE.min[0] + down.u * FACE.size[0], cy = FACE.min[1] + (1 - down.v) * FACE.size[1]
        const vx = px - cx, vy = py - cy, dd = hypot(vx, vy), rad = HOLD.jelly.dentRadius * C.dentRad
        if (dd < rad) {
          const s = 1 - dd / rad, f = s * s * (3 - 2 * s), h = HOLD.jelly.dent * C.dentAmt
          out.dz -= h * f * f
          if (dd > 1e-4) { const g = h * 12 * f * s * (1 - s) / rad; out.gx += vx / dd * g; out.gy += vy / dd * g }
        }
      }
      for (const r of uniforms.uRipple.value) {
        if (r.w <= 0) continue
        const age = time - r.z
        if (age < 0 || age > C.maxAge) continue
        const cx = FACE.min[0] + r.x * FACE.size[0], cy = FACE.min[1] + (1 - r.y) * FACE.size[1]
        const vx = px - cx, vy = py - cy, dist = hypot(vx, vy), dn = dist / fw
        const env = r.w * exp(-age * C.decay) * exp(-dn * C.spread), phase = dn * C.k - age * C.w, sn = sin(phase), cs = cos(phase)
        out.dz += env * sn
        if (dist > 1e-4) {
          const ux = vx / dist, uy = vy / dist, t = min(1, max(0, dn / .1)), sm = t * t * (3 - 2 * t)
          out.dx += ux * env * C.slosh * cs * sm; out.dy += uy * env * C.slosh * cs * sm
          const g = env * (C.k * cs - C.spread * sn) / fw
          out.gx += ux * g; out.gy += uy * g
        }
      }
      out.dy = -out.dy; out.gy = -out.gy
      return out
    },
    trailCount: () => uniforms.uTrailN.value,
    trailLive: () => {
      const n = uniforms.uTrailN.value, time = uniforms.uTime.value, pts = uniforms.uTrail.value
      for (let i = 0; i < n; i++) if (gashWidth(time - pts[i].z) > 0) return true
      return false
    },
    eachTrail(fn) {
      const n = uniforms.uTrailN.value, time = uniforms.uTime.value, pts = uniforms.uTrail.value
      for (let i = 0; i < n; i++) { const p = pts[i]; fn(p.x * 2 - 1, p.y * 2 - 1, gashWidth(time - p.z) * 2, time - p.z, p.w) }
    }
  }
}

function makePondAdapter() {
  let mod = null, P = null, cols = 32, rows = 57, waves = null, fishS = null, timeS = 0
  const trail = [], sl = [0, 0]
  const pushTrail = (u, v) => { trail.push({x: u, y: v, z: timeS, w: .035}); if (trail.length > 48) trail.shift() }
  const makeFishState = () => ({
    fish: mod.makeFish(P.fish, P.aspect, () => 0.42),
    A: P.aspect,
    rand: () => 0.42,
    touch: null,
    lastTouch: 0,
    trail: mod.makeTrail(P.trailCap),
    members: 0,
    releaseUntil: 0,
    releaseX: 0,
    releaseY: 0,
    phase: 'wander',
  })
  return {
    constants: null,
    async init() {
      await ensureThreeHook()
      mod = await import('./vendor/coach-portal/portal-board-pond.mjs')
      P = mod.POND
      cols = 32; rows = round(cols * P.aspect)
      this.constants = Object.freeze({aspect: P.aspect, bend: P.glass.bend, damping: P.wave.damping, press: P.wave.press})
      waves = mod.makeWaves(cols, rows)
      fishS = makeFishState()
    },
    reset() {
      if (mod && P) { waves = mod.makeWaves(cols, rows); fishS = makeFishState() }
      trail.length = 0; timeS = 0
    },
    press(u, v, t) { timeS = t; mod.disturb(waves, u, v, 0.9); const p = mod.pondPoint(u, v); mod.fishTouch(fishS, p.x, p.y, t * 1000); pushTrail(u, v) },
    move(u, v, _lu, _lv, t) { timeS = t; mod.disturb(waves, u, v, 0.45); const p = mod.pondPoint(u, v); mod.fishTouch(fishS, p.x, p.y, t * 1000); pushTrail(u, v) },
    release(u, v, t) { timeS = t; mod.disturb(waves, u, v, 0.65); mod.fishRelease(fishS, t * 1000) },
    step(dt, _frameNow, t) {
      timeS = t
      if (!mod || !waves || !fishS) return false
      const steps = max(1, min(4, round(dt * 60)))
      for (let i = 0; i < steps; i++) mod.stepWaves(waves, 0.955)
      mod.stepFish(fishS, dt, t * 1000, P)
      return waves.energy > 1e-4
    },
    ripples: () => (waves && waves.energy > 1e-4 ? 1 : 0),
    live: down => down || (waves ? waves.energy > 1e-4 : false),
    field(x, y, down, out) {
      if (!mod || !waves) return out
      const [u, v] = toUV(x, y)
      const ix = clamp(round(u * (waves.cols - 1)), 0, waves.cols - 1)
      const iy = clamp(round(v * (waves.rows - 1)), 0, waves.rows - 1)
      const h = waves.cur[iy * waves.cols + ix]
      mod.slopeAt(waves, u, v, sl)
      out.dz += clamp(h * 0.6, -0.5, 0.5)
      out.dx += clamp(sl[0] * P.glass.bend * 2.5, -0.3, 0.3)
      out.dy += clamp(sl[1] * P.glass.bend * 2.5, -0.3, 0.3)
      out.gx += clamp(sl[0] * 4, -2, 2)
      out.gy += clamp(sl[1] * 4, -2, 2)
      for (let i = max(0, trail.length - 8); i < trail.length; i++) {
        const p = trail[i], age = max(0, timeS - p.z)
        if (age > 1.2) continue
        const px = p.x * 2 - 1, py = p.y * 2 - 1, rx = x - px, ry = y - py, d = hypot(rx, ry)
        if (d < 0.6) {
          const w = exp(-d * d * 10) * (1 - age / 1.2) * cos(d * 18 - age * 14)
          out.dz += w * 0.08 * P.glass.bend * 5
          if (d > 1e-4) { out.dx += (rx / d) * w * P.glass.bend * 0.35; out.dy += (ry / d) * w * P.glass.bend * 0.35 }
        }
      }
      if (down) {
        const rx = x - (down.u * 2 - 1), ry = y - (down.v * 2 - 1), d = hypot(rx, ry)
        if (d < 0.45) {
          const m = 1 - d / 0.45
          out.dz -= 0.09 * m
          if (d > 1e-4) { out.dx += (rx / d) * 0.04 * m; out.dy += (ry / d) * 0.04 * m }
        }
      }
      return out
    },
    trailCount: () => trail.length,
    trailLive: () => trail.some(p => timeS - p.z < 1.2),
    eachTrail(fn) {
      for (const p of trail) { const age = timeS - p.z; if (age < 1.2) fn(p.x * 2 - 1, p.y * 2 - 1, max(0, p.w * (1 - age / 1.2)) * 2, age, p.w) }
    }
  }
}

function makePaperAdapter() {
  let mod = null, sec = null, timeS = 0, releaseT = -10, lastPt = {u: .5, v: .5}
  const glue = []
  return {
    constants: Object.freeze({splitMs: 850, startX: .20, startY: .78, glueLifeS: 2.7}),
    async init() {
      await ensureThreeHook()
      mod = await import('./vendor/coach-portal/portal-board-paper.mjs')
      sec = mod.paperSecretInit()
    },
    reset() { sec = mod?.paperSecretInit() ?? null; glue.length = 0; releaseT = -10; timeS = 0 },
    press(u, v, t) {
      timeS = t; lastPt = {u, v}
      sec = mod.paperSecret(sec, {type: 'down', id: 1, x: u, y: v})
      glue.push({x: u, y: v, z: t}); if (glue.length > 48) glue.shift()
    },
    move(u, v, _lu, _lv, t) {
      timeS = t; lastPt = {u, v}
      sec = mod.paperSecret(sec, {type: 'move', id: 1, x: u, y: v})
      glue.push({x: u, y: v, z: t}); if (glue.length > 48) glue.shift()
    },
    release(u, v, t) { timeS = t; releaseT = t; sec = mod.paperSecret(sec, {type: 'up', id: 1, x: u, y: v}) },
    step(_dt, _frameNow, t) { timeS = t; return t - releaseT < 0.45 },
    ripples: () => (timeS - releaseT < 0.45 ? 1 : 0),
    live: down => down || timeS - releaseT < 0.45,
    field(x, y, down, out) {
      const seam = mod?.paperSeam(sec)
      if (down) {
        const d = hypot(x - (down.u * 2 - 1), y - (down.v * 2 - 1))
        if (d < 0.55) {
          const k = 1 - d / 0.55
          // Stiff sheet resistance: sharp crisp crease, minimal lateral slosh
          out.dz -= 0.06 * k * k
          out.dx += (down.u - 0.5) * 0.04 * k
          out.dy += (down.v - 0.5) * 0.04 * k
          out.gx += (x - (down.u * 2 - 1)) * 0.8 * k
          out.gy += (y - (down.v * 2 - 1)) * 0.8 * k
        }
      }
      for (const g of glue) {
        const age = max(0, timeS - g.z)
        if (age >= 2.7) continue
        const d = hypot(x - (g.x * 2 - 1), y - (g.y * 2 - 1))
        if (d < 0.5) {
          const fall = (1 - age / 2.7) * (1 - d / 0.5)
          out.dz += 0.03 * fall
        }
      }
      if (seam) {
        const diag = (x + y) * 0.5
        out.dx += 0.08 * seam.progress * (diag > 0 ? 1 : -1)
        out.dz += 0.09 * seam.progress * exp(-abs(diag) * 6)
      } else if (timeS - releaseT < 0.45) {
        const age = timeS - releaseT, env = exp(-age * 7) * sin(age * 28)
        const d = hypot(x - (lastPt.u * 2 - 1), y - (lastPt.v * 2 - 1))
        out.dz += 0.05 * env * exp(-d * 3)
      }
      return out
    },
    trailCount: () => glue.length,
    trailLive: () => glue.some(g => timeS - g.z < 2.7),
    eachTrail(fn) {
      for (const g of glue) { const age = timeS - g.z; if (age < 2.7) fn(g.x * 2 - 1, g.y * 2 - 1, 0.04 * (1 - age / 2.7), age, 1) }
    }
  }
}

function makeClothAdapter() {
  let mod = null, Q = null, timeS = 0, lastDrag = {dx: 0, dy: 0}
  const N = 13, count = N * N
  const pos = new Float32Array(count * 2), vel = new Float32Array(count * 2), z = new Float32Array(count), vz = new Float32Array(count)
  const trail = []
  const idx = (i, j) => j * N + i
  const resetGrid = () => { pos.fill(0); vel.fill(0); z.fill(0); vz.fill(0); trail.length = 0; timeS = 0 }
  return {
    constants: null,
    async init() {
      await ensureThreeHook()
      mod = await import('./vendor/coach-portal/portal-board.mjs')
      Q = mod.QUILT
      this.constants = Q
      resetGrid()
    },
    reset: resetGrid,
    press(u, v, t) {
      timeS = t; lastDrag = {dx: 0, dy: 0}
      const gi = clamp(round(u * (N - 1)), 1, N - 2), gj = clamp(round(v * (N - 1)), 1, N - 2)
      z[idx(gi, gj)] -= 0.45
      trail.push({x: u, y: v, z: t}); if (trail.length > 48) trail.shift()
    },
    move(u, v, lu, lv, t) {
      timeS = t; lastDrag = {dx: u - lu, dy: v - lv}
      const gi = clamp(round(u * (N - 1)), 1, N - 2), gj = clamp(round(v * (N - 1)), 1, N - 2)
      const k = idx(gi, gj)
      pos[2 * k] = clamp(pos[2 * k] + lastDrag.dx * Q.drag, -0.35, 0.35)
      pos[2 * k + 1] = clamp(pos[2 * k + 1] + lastDrag.dy * Q.drag, -0.35, 0.35)
      z[k] -= 0.25
      trail.push({x: u, y: v, z: t}); if (trail.length > 48) trail.shift()
    },
    release() { lastDrag = {dx: 0, dy: 0} },
    step(dt, _frameNow, t) {
      timeS = t
      if (!Q) return false
      const sdt = clamp(dt, 1 / 120, 1 / 30) / Q.substeps
      let energy = 0
      for (let s = 0; s < Q.substeps; s++) {
        for (let j = 1; j < N - 1; j++) for (let i = 1; i < N - 1; i++) {
          const k = idx(i, j)
          // Anisotropic weave: warp (x) stiffer than weft (y) matching quilt stitched cloth
          const lx = (pos[2 * idx(i - 1, j)] + pos[2 * idx(i + 1, j)] - 2 * pos[2 * k]) * 1.4
          const ly = (pos[2 * idx(i, j - 1) + 1] + pos[2 * idx(i, j + 1) + 1] - 2 * pos[2 * k + 1]) * 0.8
          const lz = (z[idx(i - 1, j)] + z[idx(i + 1, j)] - 2 * z[k]) * 0.9 + (z[idx(i, j - 1)] + z[idx(i, j + 1)] - 2 * z[k]) * 0.55
          vel[2 * k] = (vel[2 * k] + (lx - pos[2 * k] * Q.restore * 6) * sdt * 24) * Q.damping
          vel[2 * k + 1] = (vel[2 * k + 1] + (ly - pos[2 * k + 1] * Q.restore * 6) * sdt * 24) * Q.damping
          vz[k] = (vz[k] + (lz - z[k] * Q.restore * 5) * sdt * 24) * Q.damping
          pos[2 * k] += vel[2 * k] * sdt
          pos[2 * k + 1] += vel[2 * k + 1] * sdt
          z[k] += vz[k] * sdt
          energy += abs(pos[2 * k]) + abs(pos[2 * k + 1]) + abs(z[k]) + abs(vel[2 * k]) + abs(vz[k])
        }
      }
      return energy > 1e-3
    },
    ripples: () => (z.some(v => abs(v) > 1e-3) ? 1 : 0),
    live: down => down || z.some(v => abs(v) > 1e-3),
    field(x, y, down, out) {
      const [u, v] = toUV(x, y)
      const i = clamp(round(u * (N - 1)), 0, N - 1), j = clamp(round(v * (N - 1)), 0, N - 1)
      const k = idx(i, j)
      out.dx += clamp(pos[2 * k], -0.35, 0.35)
      out.dy += clamp(pos[2 * k + 1], -0.35, 0.35)
      out.dz += clamp(z[k], -0.45, 0.45)
      if (i > 0 && i < N - 1) out.gx += (z[idx(i + 1, j)] - z[idx(i - 1, j)]) * 1.5
      if (j > 0 && j < N - 1) out.gy += (z[idx(i, j + 1)] - z[idx(i, j - 1)]) * 1.5
      if (down) {
        const d = hypot(x - (down.u * 2 - 1), y - (down.v * 2 - 1))
        if (d < 0.35) out.dz -= 0.08 * (1 - d / 0.35)
      }
      return out
    },
    trailCount: () => trail.length,
    trailLive: () => trail.some(p => timeS - p.z < 1.5),
    eachTrail(fn) {
      for (const p of trail) { const age = timeS - p.z; if (age < 1.5) fn(p.x * 2 - 1, p.y * 2 - 1, 0.05 * (1 - age / 1.5), age, 1) }
    }
  }
}

function makeWoodAdapter() {
  const embers = []
  let sec = woodSecretInit(), lastStampMs = 0, timeMs = 0
  const maxLife = FADE_MS + FADE_OUT_MS
  const pushEmber = (u, v, nowMs) => {
    const heat = dwellAlpha(nowMs - lastStampMs)
    lastStampMs = nowMs
    embers.push({u, v, t0: nowMs, heat})
    if (embers.length > 96) embers.shift()
  }
  return {
    constants: Object.freeze({COOL_MS, FADE_MS, FADE_OUT_MS}),
    async init() {},
    reset() { embers.length = 0; sec = woodSecretInit(); lastStampMs = 0; timeMs = 0 },
    press(u, v, t) { timeMs = t * 1000; lastStampMs = timeMs; sec = woodSecret(sec, {t: 'down', id: 1, x: u * 400, y: v * 400, w: 400, h: 400, edge: false}, timeMs); pushEmber(u, v, timeMs) },
    move(u, v, _lu, _lv, t) { timeMs = t * 1000; sec = woodSecret(sec, {t: 'move', id: 1, x: u * 400, y: v * 400, w: 400, h: 400, edge: false}, timeMs); pushEmber(u, v, timeMs) },
    release(u, v, t) { timeMs = t * 1000; sec = woodSecret(sec, {t: 'up', id: 1, x: u * 400, y: v * 400, w: 400, h: 400, edge: false}, timeMs) },
    step(_dt, _frameNow, t) {
      timeMs = t * 1000
      while (embers.length && timeMs - embers[0].t0 >= maxLife) embers.shift()
      return embers.length > 0
    },
    ripples: () => embers.length,
    live: down => down || embers.length > 0,
    field(x, y, down, out) {
      for (const e of embers) {
        const age = max(0, timeMs - e.t0)
        const fade = emberFade(age)
        if (fade <= 0) continue
        const ex = e.u * 2 - 1, ey = e.v * 2 - 1
        const d = hypot(x - ex, y - ey)
        if (d > 0.55) continue
        const c = emberColor(age), lum = (c.r + c.g * 0.6) / 318
        const fall = exp(-d * 6) * fade * e.heat * (0.25 + 0.75 * lum)
        // Thermal shimmer rises upward (-y in stage y-down)
        out.dz += 0.28 * fall
        out.dy -= 0.04 * fall * sin(timeMs * 0.015 + d * 12)
        out.dx += 0.02 * fall * cos(timeMs * 0.012 + ex * 8)
        out.gx += (x - ex) * fall
        out.gy += (y - ey) * fall
      }
      if (down) {
        const d = hypot(x - (down.u * 2 - 1), y - (down.v * 2 - 1))
        if (d < 0.18) out.dz += 0.12 * (1 - d / 0.18)
      }
      return out
    },
    trailCount: () => embers.length,
    trailLive: () => embers.length > 0,
    eachTrail(fn) {
      for (const e of embers) {
        const age = max(0, timeMs - e.t0), fade = emberFade(age)
        if (fade > 0) fn(e.u * 2 - 1, e.v * 2 - 1, 0.06 * fade * e.heat, age / 1000, e.heat)
      }
    }
  }
}

function makeIceAdapter() {
  let sec = newIceSecret(), timeMs = 0, lastU = .5, lastV = .5
  const big = [], cracks = []
  const lifeMs = trailLife(false, TRAIL)
  const bigMax = BIG.grow + BIG.hold + BIG.shrink
  // Pre-seed deterministic radial fracture geometry from vendored MIT cracked-glass-core
  const templateFracture = generateFracture({mode: 'radial', width: 256, height: 256, seed: 42, ...BIG.opts})
  return {
    constants: Object.freeze({BIG, TRAIL, rays: templateFracture?.rays?.length ?? BIG.opts.rays.count}),
    async init() {},
    reset() { big.length = 0; cracks.length = 0; sec = newIceSecret(); timeMs = 0 },
    press(u, v, t) {
      timeMs = t * 1000; lastU = u; lastV = v
      sec = iceSecret(sec, {type: 'press'}, timeMs)
      big.push({u, v, t0: timeMs}); if (big.length > 14) big.shift()
    },
    move(u, v, _lu, _lv, t) {
      timeMs = t * 1000
      const dist = hypot((u - lastU) * 330, (v - lastV) * 330)
      sec = iceSecret(sec, {type: 'move', dist}, timeMs)
      const kinds = ['V', 'Y', 'Z']
      const shape = crackShape(kinds[cracks.length % kinds.length], () => 0.45)
      cracks.push({u, v, t0: timeMs, ang: Math.atan2(v - lastV, u - lastU), shape})
      if (cracks.length > TRAIL.max) cracks.shift()
      lastU = u; lastV = v
    },
    release(_u, _v, t) { timeMs = t * 1000; sec = iceSecret(sec, {type: 'release'}, timeMs) },
    step(_dt, _frameNow, t) {
      timeMs = t * 1000
      while (big.length && timeMs - big[0].t0 >= bigMax) big.shift()
      while (cracks.length && timeMs - cracks[0].t0 >= lifeMs) cracks.shift()
      return big.length > 0 || cracks.length > 0
    },
    ripples: () => big.length + cracks.length,
    live: down => down || big.length > 0 || cracks.length > 0,
    field(x, y, down, out) {
      for (const b of big) {
        const age = max(0, timeMs - b.t0)
        const reach = crackT(age, false, BIG), alpha = crackAlpha(age, false, BIG)
        if (alpha <= 0) continue
        const bx = b.u * 2 - 1, by = b.v * 2 - 1, d = hypot(x - bx, y - by)
        const maxR = BIG.frac * 1.4 * (0.25 + 0.75 * reach)
        if (d < maxR) {
          const facet = abs(sin(Math.atan2(y - by, x - bx) * 7 + d * 14))
          const amp = alpha * (1 - d / maxR) * (0.3 + 0.7 * facet)
          out.dz += 0.22 * amp
          out.gx += (x - bx) * 1.4 * amp
          out.gy += (y - by) * 1.4 * amp
        }
      }
      for (const c of cracks) {
        const age = max(0, timeMs - c.t0)
        const reach = trailReach(age, false, TRAIL)
        if (reach <= 0) continue
        const cx = c.u * 2 - 1, cy = c.v * 2 - 1, d = hypot(x - cx, y - cy)
        if (d < 0.25 * reach) {
          const seg = visible(c.shape[0], reach).length
          out.dz += 0.14 * reach * (seg > 0 ? 1 : 0.5) * (1 - d / 0.25)
        }
      }
      if (down) {
        const d = hypot(x - (down.u * 2 - 1), y - (down.v * 2 - 1))
        if (d < 0.45) out.dz -= 0.045 * (1 - d / 0.45)
      }
      return out
    },
    trailCount: () => cracks.length,
    trailLive: () => cracks.some(c => trailReach(max(0, timeMs - c.t0), false, TRAIL) > 0),
    eachTrail(fn) {
      for (const c of cracks) {
        const age = max(0, timeMs - c.t0), r = trailReach(age, false, TRAIL)
        if (r > 0) fn(c.u * 2 - 1, c.v * 2 - 1, 0.055 * r, age / 1000, r)
      }
    }
  }
}

export function createSkin({provider = 'jelly', vibrate = globalThis.navigator?.vibrate?.bind(globalThis.navigator), now = () => performance.now()} = {}) {
  let activeName = provider
  const makeAdapter = name => {
    if (!BOARD_MATERIALS.includes(name)) throw Error('Unknown touch provider ' + name)
    if (name === 'jelly') return makeJellyAdapter(() => unitPx)
    if (name === 'water') return makePondAdapter()
    if (name === 'paper') return makePaperAdapter()
    if (name === 'cloth') return makeClothAdapter()
    if (name === 'fire') return makeWoodAdapter()
    return makeIceAdapter()
  }
  let adapter = makeAdapter(activeName)
  const start = now()
  let ready = false, pending = [], down = null, haptic = true, unitPx = 100, elapsedS = 0
  const stats = {provider: activeName, presses: 0, releases: 0, snaps: 0, vibrations: 0, ripples: 0, lastInputMs: null}
  let generation = 0
  const boot = () => {
    const mine = ++generation
    const target = adapter
    return (async () => {
      await target.init()
      if (mine !== generation) return
      ready = true
      for (const e of pending.splice(0)) apply(e)
    })()
  }
  let init = boot()

  function apply(e) {
    const t = now()
    elapsedS = (t - start) / 1000
    if (e.type === 'down') {
      const [u, v] = toUV(e.x, e.y)
      down = {u, v, t0: t}
      adapter.press(u, v, elapsedS)
      stats.presses++
    } else if (e.type === 'move' && down) {
      const [u, v] = toUV(e.x, e.y)
      adapter.move(u, v, down.u, down.v, elapsedS)
      down.u = u; down.v = v
    } else if ((e.type === 'up' || e.type === 'cancel') && down) {
      adapter.release(down.u, down.v, elapsedS, e.type === 'cancel')
      stats.releases++
      if (e.type === 'up' && haptic) {
        stats.snaps++
        if (typeof vibrate === 'function') { try { if (vibrate(HOLD.haptic.tickMs)) stats.vibrations++ } catch {} }
      }
      down = null
    }
    stats.lastInputMs = t
  }

  return {
    ready: () => init,
    get provider() { return activeName },
    setProvider(next) {
      if (next === activeName) return init
      const nextAdapter = makeAdapter(next)
      down = null; pending.length = 0; ready = false
      adapter.reset()
      activeName = next; stats.provider = next
      adapter = nextAdapter
      init = boot()
      return init
    },
    reset() {
      down = null; pending.length = 0; ready = false
      adapter.reset()
      init = boot()
      return init
    },
    get stats() { return {...stats, provider: activeName, ripples: ready ? adapter.ripples() : 0, down: !!down} },
    get down() { return !!down },
    get pending() { return pending.length },
    get constants() { return adapter.constants },
    live() { return ready && adapter.live(!!down) },
    set haptic(on) { haptic = !!on }, get haptic() { return haptic },
    set unit(px) { if (px > 0) unitPx = px },
    input(events) { for (const e of events) { if (ready) apply(e); else pending.push(e) } },
    step(frameNow = now()) {
      if (!ready) return false
      const nextS = (frameNow - start) / 1000
      const dt = min(1 / 30, max(0, nextS - elapsedS))
      elapsedS = nextS
      return adapter.step(dt, frameNow, elapsedS)
    },
    field(x, y, out = {dx: 0, dy: 0, dz: 0, gx: 0, gy: 0}) {
      out.dx = out.dy = out.dz = out.gx = out.gy = 0
      if (!ready) return out
      return adapter.field(x, y, down, out)
    },
    displace(x, y, sample, lx = -.6, ly = -.8, scratch = {}) {
      const f = this.field(x, y, scratch)
      if (!f.dx && !f.dy && !f.dz) return false
      sample.x -= f.dx; sample.y -= f.dy
      sample.density = (sample.density || 0) + (f.gx * lx + f.gy * ly) * HOLD.jelly.light + f.dz * HOLD.jelly.heave
      return true
    },
    trail() { const out = []; this.eachTrail((x, y, width, age, back) => out.push({x, y, age, back, width})); return out },
    trailCount: () => (ready ? adapter.trailCount() : 0),
    trailLive: () => (ready ? adapter.trailLive() : false),
    eachTrail(fn) { if (ready) adapter.eachTrail(fn) },
    dispose() { adapter.reset() }
  }
}

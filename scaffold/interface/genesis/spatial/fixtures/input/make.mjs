// Regenerate the synthetic landmark recordings: node spatial/fixtures/input/make.mjs
// Hands are 21 MediaPipe-ordered points in normalized image coordinates (y down),
// built from a palm span of 1 and scaled. 30 fps. No camera was used.
import {writeFileSync} from 'node:fs'

const FPS_MS = 33
const r4 = n => Math.round(n * 1e4) / 1e4
// Deterministic jitter (mulberry32) so the files are byte-stable.
function rng(seed) {
  return () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed)
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296 }
}

/** gap: thumb-index tip distance in palm spans (null = thumb out, open hand). fan: finger spread in degrees. */
export function hand({x = 0.5, y = 0.6, s = 0.12, gap = null, fan = 15, noise = 0, rand = Math.random} = {}) {
  const P = Array(21)
  P[0] = [0, 0]
  const mcp = [[-0.25, -0.95], [0, -1], [0.22, -0.95], [0.42, -0.85]]
  mcp.forEach((m, f) => {
    const a = (f - 1) * fan * Math.PI / 180, dx = Math.sin(a), dy = -Math.cos(a), base = 5 + f * 4
    P[base] = m
    P[base + 1] = [m[0] + dx * 0.45, m[1] + dy * 0.45]
    P[base + 2] = [m[0] + dx * 0.75, m[1] + dy * 0.75]
    P[base + 3] = [m[0] + dx * 1.0, m[1] + dy * 1.0]
  })
  const tip = gap === null ? [-0.95, -0.75] : [P[8][0] - gap, P[8][1]]
  P[1] = [-0.3, -0.25]
  P[2] = [-0.5, -0.42]
  P[3] = [(P[2][0] + tip[0]) / 2, (P[2][1] + tip[1]) / 2]
  P[4] = tip
  return P.map(([u, v]) => [r4(x + u * s + (rand() - 0.5) * noise), r4(y + v * s + (rand() - 0.5) * noise), 0])
}
const ramp = (a, b, n) => Array.from({length: n}, (_, i) => a + (b - a) * (i + 1) / n)
const frames = (rows, confidence = 0.97) => rows.map((value, i) => ({t: i * FPS_MS, confidence, value}))
const handFrames = (specs, confidence) => frames(specs.map(list => ({hands: list.map(spec => hand(spec))})), confidence)

const gaps = [...Array(5).fill(0.8), ...ramp(0.8, 0.1, 4), ...Array(6).fill(0.1), ...ramp(0.1, 0.8, 4), ...Array(4).fill(0.8)]
const pinch = gaps.map(gap => [{gap, fan: 5}])
const drag = gaps.map((gap, i) => [{gap, fan: 5, x: 0.4 + 0.2 * Math.min(1, Math.max(0, (i - 9) / 7))}])
const palm = Array(12).fill([{fan: 15}])
const apart = [...Array(4).fill(0.2), ...ramp(0.2, 0.35, 10), ...Array(6).fill(0.35), ...ramp(0.35, 0.16, 10), ...Array(6).fill(0.16)]
const zoom = apart.map(d => [{gap: 0.1, fan: 5, x: 0.5 - d / 2}, {gap: 0.1, fan: 5, x: 0.5 + d / 2}])
const rand = rng(21)
const jitter = Array.from({length: 60}, () => [{gap: 0.33 + rand() * 0.09, fan: 5, noise: 0.006, rand}])

const out = {
  'pinch.json': {source: 'hand', expect: [['proposal', 'activate', 'pinch']], frames: handFrames(pinch)},
  'pinch-drag.json': {source: 'hand', expect: [['proposal', 'move', 'pinch_drag']], frames: handFrames(drag)},
  'open-palm.json': {source: 'hand', expect: [['event', 'stop', 'open_palm']], frames: handFrames(palm)},
  'two-hand-zoom.json': {source: 'hand', expect: [['event', 'zoom_in', 'two_hand_spread'], ['event', 'zoom_out', 'two_hand_close']], frames: handFrames(zoom)},
  'jitter.json': {source: 'hand', expect: [], frames: handFrames(jitter)},
  'low-confidence-pinch.json': {source: 'hand', expect: [['drop', 'low_confidence', 'pinch']], frames: handFrames(pinch, 0.94)},
}
if (process.argv[1]?.endsWith('make.mjs')) {
  for (const [name, body] of Object.entries(out)) writeFileSync(new URL(name, import.meta.url), JSON.stringify(body) + '\n')
}
export const FIXTURES = out

// Signs drawn in the air. The $P Point-Cloud Recognizer, written new from the published pseudocode (algorithm: New BSD licence).
//   Vatavu, R.-D., Anthony, L. and Wobbrock, J.O. (2012). Gestures as point clouds: A $P recognizer for user interface prototypes. ICMI '12.
//   Copyright (c) 2012, Radu-Daniel Vatavu, Lisa Anthony and Jacob O. Wobbrock. All rights reserved. Conditions in README.md.
const COUNT = 32, MOST = 2000
const gap = (a, b) => Math.hypot(a.x - b.x, a.y - b.y)

function resample(points) {
  let length = 0
  for (let i = 1; i < points.length; i++) if (points[i].stroke === points[i - 1].stroke) length += gap(points[i], points[i - 1])
  if (!(length > 0)) return null
  const step = length / (COUNT - 1), out = [points[0]]
  let run = 0
  for (let i = 1; i < points.length; i++) {
    if (points[i].stroke !== points[i - 1].stroke) continue
    let from = points[i - 1], l = gap(from, points[i])
    while (run + l >= step && out.length < COUNT) {
      const t = (step - run) / l, p = {x: from.x + (points[i].x - from.x) * t, y: from.y + (points[i].y - from.y) * t}
      out.push(p); l -= step - run; run = 0; from = p
    }
    run += l
  }
  while (out.length < COUNT) out.push(points.at(-1))
  return out
}
/** Any drawing as 32 points around zero, one unit large. Null when it is not a drawing. */
export function cloud(points) {
  if (!Array.isArray(points) || points.length < 2 || points.length > MOST) return null
  if (Array.from(points).some(p => !p || !Number.isFinite(p.x) || !Number.isFinite(p.y))) return null
  const all = resample(points.map(p => ({x: p.x, y: p.y, stroke: p.stroke ?? 0})))
  if (!all) return null
  const xs = all.map(p => p.x), ys = all.map(p => p.y), size = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys))
  if (!(size > 0)) return null
  const mx = xs.reduce((a, b) => a + b) / COUNT, my = ys.reduce((a, b) => a + b) / COUNT
  return Object.assign(all.map(p => ({x: (p.x - mx) / size, y: (p.y - my) / size})), {size})
}
function match(a, b, start) {                    // each point takes the nearest free one; early ones count more
  const free = new Set(b.keys())
  let i = start, sum = 0
  do {
    let low = Infinity, pick = 0
    for (const j of free) { const d = gap(a[i], b[j]); if (d < low) { low = d; pick = j } }
    free.delete(pick)
    sum += (1 - (i - start + COUNT) % COUNT / COUNT) * low
    i = (i + 1) % COUNT
  } while (i !== start)
  return sum
}
function apart(a, b) {
  const step = Math.floor(COUNT ** .5)
  let low = Infinity
  for (let i = 0; i < COUNT; i += step) low = Math.min(low, match(a, b, i), match(b, a, i))
  return low
}
const turn = (from, to, n = 40) => Array.from({length: n + 1}, (_, i) => { const a = from + (to - from) * i / n; return {x: Math.cos(a) / 2, y: Math.sin(a) / 2} })
const poly = (...xy) => xy.map(([x, y]) => ({x, y}))
/** Screen space: y grows downward. */
export const SIGILS = Object.freeze({
  circle: turn(0, Math.PI * 2), rise: poly([0, 1], [0, 0]), thrust: poly([0, 0], [1, 0]), zigzag: poly([0, 0], [1, 0], [0, 1], [1, 1]),
  wing: poly([0, 1], [.5, 0], [1, 1]), chevron: poly([0, 0], [1, .5], [0, 1]),
})
export const SIGIL_CASTS = Object.freeze({circle: 'portal', rise: 'blink', thrust: 'push', chevron: 'push', zigzag: 'dash', wing: 'fly'})
const CLOUDS = Object.entries(SIGILS).map(([name, points]) => [name, cloud(points)])
export const ENOUGH = .62, SMALLEST = .05

/** [{x, y, t, stroke}] in 0..1 of the screen -> {name, score 0..1} or null. */
export function readSigil(points) {
  const drawn = cloud(points)
  if (!drawn || drawn.size < SMALLEST) return null
  let best = null, low = Infinity
  for (const [name, shape] of CLOUDS) { const d = apart(drawn, shape); if (d < low) { low = d; best = name } }
  const score = Math.max(0, 1 - low / 4)
  return score >= ENOUGH ? {name: best, score: Math.round(score * 1000) / 1000} : null
}

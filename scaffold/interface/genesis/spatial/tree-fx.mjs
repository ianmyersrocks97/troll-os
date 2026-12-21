// World Tree zoom effects as pure functions (no WebGL, no timers). The dolly
// length, the prune/grow factors and the glyph-dissolve amount all come from
// here, so the stage, the chart and the tests read one definition.
//
// Plan stage H2 (PLAN.md section 5): "prune/grow; 0.35 s dolly; glyph-dissolve".
// The plan gives no formulas, so the minimal reading built here is:
//  - prune: a view being left shrinks its branches into the hub. Branches the
//    layout's shownNodes(layout, focus).dissolve marks as not shown at the new
//    focus go first; the focused branch is held, then hands off at the end.
//  - grow: the view being entered grows its branches out of the hub.
//  - glyph dissolve: the existing ink reveal (ink.mjs, key<entrance*195) is
//    scaled by the share of layout nodes the new focus dissolves.
import {shownNodes} from './tree-layout.mjs'

// Plan text says 0.35 s; 300 because a transition must be observed settled within 350 ms and a 350 ms dolly cannot be (owner may change it).
export const DOLLY_MS = 300

const unit = x => Number.isFinite(x) ? Math.min(1, Math.max(0, x)) : 1
const smooth = t => t * t * (3 - 2 * t)
const STEPS = 32   // factors are quantised so a settled branch stops rewriting its buffer
const quant = f => Math.round(f * STEPS) / STEPS

// The stage's entrance is (1 - elapsed/DOLLY_MS)^2, 1 -> 0. Linear progress 0 -> 1.
export const progressOf = entrance => 1 - Math.sqrt(1 - unit(1 - entrance))

// The layout's own answer for a focus ('Z0', a region id, a place id): what is
// shown and what dissolves. null when the layout rejects the focus.
export function fxOf(layout, focus) {
  const r = shownNodes(layout, focus)
  if (!r.ok) return null
  return Object.freeze({focus, shown: Object.freeze([...r.shown]), dissolve: Object.freeze([...r.dissolve]),
    share: layout.nodes.length ? r.dissolve.length / layout.nodes.length : 0})
}

// Factor per chart node id, 0 (collapsed into the hub) .. 1 (full), for linear
// progress 0..1. `into` is the view being entered, `from` the one being left,
// `fx` the destination focus from fxOf. Each is an id list (start at 0 for into,
// 1 for from) or an {id: startFactor} map: a dolly interrupted mid-way starts the
// next one from where each chart visibly is, so nothing pops. Reduced motion or
// effects off: the end state.
const starts = (x, rest) => Array.isArray(x) ? x.map(id => [id, rest]) : Object.entries(x ?? {}).map(([id, s]) => [id, unit(s)])
export function pruneGrow({from = [], into = [], fx = null, progress, reduced = false}) {
  const p = reduced ? 1 : unit(progress)
  const grow = smooth(p), dissolving = new Set(fx?.dissolve ?? [])
  const hold = 1 - smooth(unit(2 * p - 1)), out = {}, inn = {}
  for (const [id, s] of starts(into, 0)) inn[id] = quant(s + (1 - s) * grow)
  for (const [id, s] of starts(from, 1)) out[id] = quant(s * (dissolving.has(id) ? 1 - grow : hold))
  return {from: out, into: inn}
}

// The hand-off between dollies, pure (no WebGL): it remembers which charts are
// on screen, and when a new dolly starts it snapshots each one's current levels
// (`levelOf(key)` -> {id: factor} or null if hidden), so the new dolly continues
// from the visible state. `frame` returns {done, release, factors}: factors is a
// Map key -> {id: factor} for every chart to draw; done (progress >= 1, reduced)
// means: only `key` is visible at rest and `release` lists the keys to hide.
export function createFlow() {
  let to = null, last = 1, members = new Set(), start = new Map(), into0 = null
  return {
    frame({key, ids, progress, fx = null, returning = true, levelOf, reduced = false}) {
      const release = []
      if (reduced || !(progress < 1)) {
        for (const k of members) if (k !== key) release.push(k)
        to = key; members = new Set([key]); start = new Map(); last = 1
        return {done: true, release, factors: null}
      }
      if (to !== key || progress < last || !returning) {
        const prior = returning ? [...members] : []   // a view left via Home has nothing to prune
        for (const k of members) if (!returning && k !== key) release.push(k)
        start = new Map(); into0 = null
        for (const k of prior) {
          const levels = levelOf(k)
          if (!levels) continue
          if (k === key) into0 = levels
          else start.set(k, levels)
        }
        members = new Set([key, ...start.keys()])
      }
      to = key; last = progress
      const factors = new Map([[key, pruneGrow({into: into0 ?? ids, fx, progress}).into]])
      for (const [k, levels] of start) factors.set(k, pruneGrow({from: levels, fx, progress}).from)
      return {done: false, release, factors}
    }
  }
}

// Writes a flow step to the charts (`get(key)` -> {root:{visible}, setFactors}):
// released charts are reset and hidden; at rest `key` is full and visible;
// during a dolly each chart gets its factors, and a fully collapsed one is hidden
// (so the first frame of a dolly writes nothing). Factors are only written then.
export function applyStep(step, get, key) {
  for (const k of step.release) { const item = get(k); if (item) { item.root.visible = false; item.setFactors(null) } }
  if (step.done) { const item = get(key); item.setFactors(null); item.root.visible = true; return }
  for (const [k, factors] of step.factors) {
    const item = get(k)
    if (!item) continue
    const live = Object.values(factors).some(f => f > 0)
    item.root.visible = live
    if (live) item.setFactors(factors)
  }
}

// The amount handed to the glyph press in place of the raw entrance.
export const glyphAmount = (entrance, fx, reduced = false) =>
  reduced ? 0 : unit(entrance) * (typeof fx?.share === 'number' ? fx.share : 1)

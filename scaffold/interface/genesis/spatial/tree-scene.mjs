// Pure bridge from the deterministic World Tree layout (tree-layout.mjs) to the
// chart's unit-square points. No titles, packs or locale are read, so a theme
// swap cannot move a node. It never throws: a malformed layout is {ok:false}.
//
// Z0 (region = null) shows the four regions; a region view shows that region's
// places. Both use the layout's Z0 plane (y up, root at the origin), flipped to
// screen y. Z0 scales so the farthest region lands on the chart envelope (the
// same half-extents the old hand-set bearings used). A region view frames its
// own places instead: the orrery hub stays at the chart centre (the root), and
// each axis gets the largest scale at which every place AND the reach of its
// satellite fan (and label) still sits inside the padded chart. It is an affine
// fit of the layout's own positions, so order and arrangement are preserved,
// and it reads only geometry (ring counts, z0), never text.
import {CHART_HALF} from './orrery.mjs'
const CX = .5, CY = .496, RX = .33, RY = .326
const PAD = .025         // unit margin kept clear on every side
const MAX_STRETCH = 3    // world-space x:y (or y:x) scale ratio the fit may use
const EPS = 1e-9
// Reach of a place's satellite fan from its anchor, in world units: the node's
// own orbitals (.45), or the fan lift plus gem size (.78, +.34 per extra ring).
// A tight view shrinks its fans by FANS[i] (orrery `fan`) until the closest two
// anchors are MIN_WORLD apart (world units; 1.2 is 44 px on a 360 px phone
// and 80 px on a 1280 px desktop stage); if even the last step falls short
// the best one is kept.
const FANS = [1, .85, .7, .55], MIN_WORLD = 1.2
// A place's label sits centred under its diamond: keep this much clear each side.
const LABEL_X = .07
const reach = (rings, fan) => rings > 0 ? .3 + (.48 + (rings - 1) * .34) * fan : .45
const round6 = n => Math.round(n * 1e6) / 1e6
const fin = p => !!p && Number.isFinite(p.x) && Number.isFinite(p.y)

// Largest scale for one axis so that position (c + k*v) and its satellite reach
// both stay in [PAD, 1-PAD]. v is the signed coordinate, off the signed reach,
// side a minimum clearance on both sides (the label).
function axisLimit(v, off, c, side = 0) {
  if (Math.abs(v) < EPS) return Infinity
  const room = v > 0 ? 1 - PAD - c - Math.max(off, 0, side) : c - PAD - Math.max(-off, 0, side)
  return Math.max(room, .01) / Math.abs(v)
}

// {sx, sy}: unit-square scale per layout unit for these places, hub pinned at
// (CX, CY). An axis with no extent borrows the other axis at equal world scale;
// no extent at all (empty region, a lone place on the hub) gives scale 0.
function fitRegion(shown, fan) {
  const ux = 1 / (2 * CHART_HALF.x), uy = 1 / (2 * CHART_HALF.y)   // unit per world
  let sx = Infinity, sy = Infinity
  for (const {z0, rings} of shown) {
    const len = Math.hypot(z0.x, z0.y)
    if (!(len > EPS)) continue
    const r = reach(rings.length, fan)
    sx = Math.min(sx, axisLimit(z0.x, z0.x / len * r * ux, CX, LABEL_X))
    sy = Math.min(sy, axisLimit(-z0.y, -z0.y / len * r * uy, CY))
  }
  if (!Number.isFinite(sx) && !Number.isFinite(sy)) return {sx: 0, sy: 0, fan, closest: Infinity}
  if (!Number.isFinite(sx)) sx = sy * ux / uy
  if (!Number.isFinite(sy)) sy = sx * uy / ux
  const wx = sx / ux, wy = sy / uy   // world units per layout unit
  if (wx > MAX_STRETCH * wy) sx = MAX_STRETCH * wy * ux
  if (wy > MAX_STRETCH * wx) sy = MAX_STRETCH * wx * uy
  let closest = Infinity   // nearest two anchors, in world units
  for (const [i, a] of shown.entries()) for (const b of shown.slice(i + 1)) {
    closest = Math.min(closest, Math.hypot((a.z0.x - b.z0.x) * sx / ux, (a.z0.y - b.z0.y) * sy / uy))
  }
  return {sx, sy, fan, closest}
}

const fitFans = shown => {
  let best = null
  for (const fan of FANS) {
    const fit = fitRegion(shown, fan)
    if (fit.closest >= MIN_WORLD) return fit
    if (!best || fit.closest > best.closest) best = fit
  }
  return best
}

export function sceneTree(layout, region = null) {
  try {
    if (!layout || !Array.isArray(layout.nodes)) return {ok: false, reason: 'invalid_layout'}
    const byId = new Map()
    for (const node of layout.nodes) {
      if (!node || typeof node.id !== 'string' || byId.has(node.id) || !fin(node.z0) || !Array.isArray(node.rings)) {
        return {ok: false, reason: 'invalid_layout'}
      }
      byId.set(node.id, node)
    }
    const shown = region === null
      ? layout.nodes.filter(node => node.kind === 'region')
      : layout.nodes.filter(node => node.kind === 'place' && node.parent === region)
    const scale = Math.max(0, ...shown.map(node => Math.hypot(node.z0.x, node.z0.y)))
    if (region === null && shown.length && !(scale > 0)) return {ok: false, reason: 'invalid_layout'}
    const frame = region === null ? null : fitFans(shown)
    const nodes = shown.map(node => {
      // A place's children come ring by ring (the layout's overflow rule); a
      // region's children are its places, which the layout never rings.
      const rings = region === null
        ? [layout.nodes.filter(item => item.parent === node.id).map(item => item.id)]
        : node.rings
      const children = []
      for (const [ring, ids] of rings.entries()) {
        if (!Array.isArray(ids) || ids.some(id => !byId.has(id))) throw new Error('invalid_layout')
        ids.forEach((id, index) => children.push({id, ring, index, size: ids.length}))
      }
      const point = frame
        ? [round6(CX + node.z0.x * frame.sx), round6(CY - node.z0.y * frame.sy)]
        : [round6(CX + node.z0.x / scale * RX), round6(CY - node.z0.y / scale * RY)]
      return frame ? {id: node.id, point, children, fan: frame.fan} : {id: node.id, point, children}
    })
    return {ok: true, nodes}
  } catch { return {ok: false, reason: 'invalid_layout'} }
}

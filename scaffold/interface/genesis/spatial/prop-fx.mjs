// Light that answers a guide's item: seven ways to behave, the parcel of work, and the motes that
// cover a change on the pedestal. One pooled jewel, drawn many times in a single call. The room is
// printed in cells of about 4 x 6 pixels, so every piece is several cells large, bright and opaque.
// Where a piece is depends only on the age of its burst; nothing is random, nothing is remembered.
import {HIT_MS} from './staging.mjs'

export const KINDS = Object.freeze(['strike', 'ripple', 'bolt', 'sound', 'write', 'glow', 'orbit'])
export const POOL = 72
const TAU = Math.PI * 2, GOLDEN = 2.399963
const swell = t => Math.sin(Math.PI * Math.min(1, Math.max(0, t)))
const out = t => 1 - (1 - t) ** 2
// Every row is [x, y, z, width, height, depth, tilt, heat]: offsets in room units; heat 0 is the guide's colour, 1 white.
const shapes = {
  // Sparks thrown up and out, falling back.
  strike: t => Array.from({length: 12}, (_, i) => {
    const a = i * GOLDEN, r = out(t) * (.5 + .13 * (i % 4)), s = .085 * (1 - t) + .02
    return [Math.cos(a) * r, .2 + out(t) * (.35 + .12 * (i % 3)) - 1.1 * t * t, Math.sin(a) * r * .7, s, s * 2.1, s, -Math.cos(a) * .9, .4 * (1 - t)]
  }).concat([[0, .05, .05, .17 * (1 - t) ** 2, .17 * (1 - t) ** 2, .12 * (1 - t) ** 2, 0, .8]]),
  // Two rings running out along the floor.
  ripple: t => [0, .3].flatMap(late => {
    const u = (t - late) / (1 - late)
    return u <= 0 ? [] : Array.from({length: 18}, (_, i) => {
      const a = (i + late) * TAU / 18, r = .25 + 1.25 * out(u), s = .1 * (1 - u) + .02
      return [Math.cos(a) * r, 0, Math.sin(a) * r, s * 1.5, s, s, 0, .7 * (1 - u)]
    })
  }),
  // One jagged stroke from above into the item, struck twice, and a flash where it lands.
  bolt: t => {
    const on = t < .28 || t > .36 && t < .62 ? 1 : 0, bend = t < .3 ? 1 : -1, rows = []
    let x = 0, y = 0
    for (let i = 0; i < 8; i++) {
      const nx = bend * [.16, -.1, .22, .02, .3, .12, .36, .2][i], ny = (i + 1) * .2
      const dx = nx - x, dy = ny - y
      if (on) rows.push([(x + nx) / 2, (y + ny) / 2, 0, .055, Math.hypot(dx, dy) * .62, .055, -Math.atan2(dx, dy), 1 - i * .06])
      x = nx; y = ny
    }
    const f = swell(t / .8) * .26
    return rows.concat([[0, 0, .05, f, f, f * .6, 0, 1]], Array.from({length: 6}, (_, i) => {
      const a = i * TAU / 6 + .4, r = .15 + .55 * out(t), s = .07 * (1 - t)
      return [Math.cos(a) * r, Math.sin(a) * r, .1, s, s, s, 0, .5]
    }))
  },
  // Three arcs opening away on both sides, like a struck string.
  sound: t => [0, .2, .4].flatMap(late => {
    const u = (t - late) / (1 - late)
    return u <= 0 || u >= 1 ? [] : Array.from({length: 10}, (_, i) => {
      const side = i < 5 ? 0 : Math.PI, a = side + (i % 5 - 2) * .27, r = .28 + .95 * out(u), s = .11 * (1 - u) + .015
      return [Math.cos(a) * r, Math.sin(a) * r, .1, s * .75, s * 1.6, s, a, .35 * (1 - u)]
    })
  }),
  // Five little signs of two strokes each, drawn one after the other and drifting up.
  write: t => Array.from({length: 5}, (_, i) => {
    const u = (t - i * .11) / (1 - i * .11), s = u <= 0 ? 0 : swell(Math.min(1, u * 1.15)) * .13
    const x = (i - 2) * .27, y = .16 + .08 * Math.sin(i * 2.1) + .2 * Math.max(0, u)
    return s <= 0 ? [] : [[x, y, .1, s * .32, s, s * .3, [0, .7, 0, -.7, 0][i], .8], [x, y + s * [.75, 0, -.75, 0, .2][i], .1, s * .85, s * .3, s * .3, [0, .7, .5, .8, 0][i], .5]]
  }).flat(),
  // A bright heart that swells and fades inside a ring of rays.
  glow: t => {
    const s = swell(t)
    return [[0, 0, .05, .24 * s, .32 * s, .2 * s, 0, 1]].concat(Array.from({length: 10}, (_, i) => {
      const a = i * TAU / 10 + .3 * t, r = .3 + .34 * s
      return [Math.cos(a) * r, Math.sin(a) * r, 0, .045 * s, .15 * s, .045 * s, a - Math.PI / 2, .3]
    }))
  },
  // Seven motes going once round the item on a leaning ring.
  orbit: t => Array.from({length: 7}, (_, i) => {
    const a = i * TAU / 7 + t * 4.2, s = .1 * swell(t) + .01
    return [Math.cos(a) * .58, Math.sin(a) * .2 + Math.cos(a) * .16, Math.sin(a) * .5, s, s * 1.3, s, 0, i % 3 ? .15 : .9]
  }),
  // The work itself: a faceted light with three satellites. t runs with the clock and size comes from the plan.
  parcel: t => [[0, 0, 0, .19, .27, .19, .25 * Math.sin(t * 5), .3], [0, 0, .16, .11, .17, .1, 0, 1], [0, 0, 0, .3, .08, .3, 0, 0]].concat(Array.from({length: 3}, (_, i) => {
    const a = i * TAU / 3 + t * 5
    return [Math.cos(a) * .36, Math.sin(a) * .14, Math.sin(a) * .36, .06, .08, .06, 0, .1]
  })),
  // The change on the pedestal happens inside this.
  veil: t => Array.from({length: 30}, (_, i) => {
    const a = i * GOLDEN + t * 3, up = (i / 30 * 1.7 + t * .5) - .95, s = swell(t) * (.07 + .025 * (i % 3))
    return [Math.cos(a) * .5, up, .28 + Math.sin(a) * .3, s * .8, s * 1.5, s, 0, i % 4 ? 0 : .8]
  }),
}

/** The pieces of one burst at `age` ms, or none when it is over. */
export function pieces(kind, age, life = HIT_MS) {
  if (!Object.hasOwn(shapes, kind) || !(age >= 0) || kind !== 'parcel' && age >= life) return []
  return shapes[kind](kind === 'parcel' ? age / 1000 : age / life).filter(row => row[3] > .004)
}

export function createPropFx(THREE) {
  const geometry = new THREE.OctahedronGeometry(1), material = new THREE.MeshBasicMaterial({toneMapped: false})
  const root = new THREE.InstancedMesh(geometry, material, POOL)
  root.name = 'Prop light'
  root.frustumCulled = false
  root.count = 0
  root.visible = false
  const matrix = new THREE.Matrix4(), place = new THREE.Vector3(), size = new THREE.Vector3(), turn = new THREE.Quaternion()
  const front = new THREE.Vector3(0, 0, 1), tint = new THREE.Color(), white = new THREE.Color(1, .97, .9)
  const live = []                         // [x, y, z, radius] of every piece drawn, for the partial redraw
  let closed = false
  return {
    root,
    /** bursts: {kind, age, at, colour, size, life}. An empty list hides everything. */
    draw(bursts) {
      live.length = 0
      for (const {kind, age, at, colour, size: big = 1, life} of bursts) for (const [x, y, z, w, h, d, tilt, heat] of pieces(kind, age, life)) {
        if (live.length === POOL || big <= 0) break
        place.set(at.x + x * big, Math.max(.05, at.y + y * big), at.z + z * big)
        matrix.compose(place, turn.setFromAxisAngle(front, tilt), size.set(w * big, h * big, d * big))
        root.setMatrixAt(live.length, matrix)
        root.setColorAt(live.length, tint.copy(colour).lerp(white, .75 * Math.min(1, Math.max(0, heat))))
        live.push([place.x, place.y, place.z, Math.max(w, h, d) * big])
      }
      root.count = live.length
      root.visible = live.length > 0
      root.instanceMatrix.needsUpdate = true
      if (root.instanceColor) root.instanceColor.needsUpdate = true
    },
    * outline(point) { for (const [x, y, z, r] of live) yield [point.set(x, y, z), r] },
    dispose() {
      if (closed) return
      closed = true
      live.length = 0
      root.removeFromParent()
      root.dispose()
      geometry.dispose()
      material.dispose()
    },
  }
}

// A Home Room for a god: the shared furniture in the shared places, and round it his own floor, piers, arches and things.
// What may stand where is Room Contract v1 (../room-contract.mjs): the guides' walks and the view of guide, book,
// tree and pedestal stay free. god-rooms.test.mjs measures both.
import {defaultZones} from '../room-contract.mjs'
import {PEDESTAL_TOP} from '../temple.mjs'
import {makeWorkshop} from './workshop.mjs'
import {worktable, bookToken, worldTree, propPedestal} from './furniture.mjs'
import {floor} from './floors.mjs'
import {STYLES} from './styles.mjs'

export const PEDESTAL = Object.freeze([3.11, PEDESTAL_TOP, .43])
// Where the piers stand, from the left front round the back to the right front, and how large they are.
// The guides go in and out through the bays named open.
const PLANS = {
  arc: {s: 1, open: [0, 2], piers: [[-6.15, -1.35], [-5.7, -4], [-3.8, -5], [-1.55, -5.65], [.83, -5.7], [3.15, -5.1], [5, -3.8], [6, -1.6]]},
  row: {s: 1, open: [0, 2], piers: [[-6.3, -1.2], [-5.9, -3.7], [-3.95, -5.5], [-1.5, -5.5], [.95, -5.5], [3.4, -5.5], [5.6, -4.9], [6.2, -2.9], [6.3, -.9]]},
  gate: {s: 1, open: [0, 2, 3], piers: [[-6.15, -1.35], [-5.7, -4], [-3.75, -5.1], [-1.5, -5.6], [3.1, -5.6], [5.1, -4.1], [6.1, -1.7]]},
  grand: {s: 1.2, open: [0, 1], piers: [[-6.55, -1.3], [-5.2, -4.7], [-1.5, -5.7], [3.4, -5.6], [6.1, -2.6]]},
  nave: {s: 1.05, open: [0, 2], piers: [[-6.2, -1.2], [-5.7, -3.8], [-3.9, -5.2], [-1.5, -6.1], [3.1, -6.1], [5.1, -3.9], [5.9, -1.4]]},
  apse: {s: 1, open: [0, 2], piers: [[-6.2, -1.2], [-5.75, -3.85], [-4.05, -5], [-1.75, -5.75], [-.2, -5.9], [1.3, -5.8], [2.8, -5.4], [4.2, -4.7], [5.3, -3.5], [6, -1.8]]},
}
const FRONT = [[-4.95, .45], [5, .45]], CROWN = [.8, 4.05, -4.95], PROPS = [[4.5, -1.75, 0, -.5], [-4.95, -.5, 1, .55], [2.65, -3.6, 1, -.2]]

/** Everything of a room that is the god's own, without the furniture. */
export function raise(w, style) {
  const plan = PLANS[style.plan]
  w.solid = i => !plan.open.includes(i)
  floor(w, style)
  plan.piers.forEach(([x, z], i) => {
    w.at({x, z, turn: -x * .13, s: plan.s}, () => style.pier(w, i))
    if (!i) return
    const [px, pz] = plan.piers[i - 1], dx = x - px, dz = z - pz
    w.at({x: (x + px) / 2, z: (z + pz) / 2, turn: -Math.atan2(dz, dx), s: plan.s}, () => style.span(w, Math.hypot(dx, dz) / 2 / plan.s, i - 1))
  })
  FRONT.forEach(([x, z], i) => w.at({x, z, turn: -x * .07, s: .96}, () => {
    style.pier(w, i + 20)
    w.column('brass', w.p.trim, [0, 3.84, 0], [[0, 0], [.3, 0], [.26, .08], [.14, .14], [.2, .3], [.16, .3], [0, .22]], w.full(14, 9)); w.gem('light', w.p.spark, [0, 4.28, 0], [.1, .2, .1]); w.gem('light', w.p.glow, [0, 4.22, 0], [.15, .15, .15])
  }))
  const [x, y, z] = CROWN; w.at({x, y, z}, () => style.crown(w))
  for (const [px, pz, i, turn] of PROPS) w.at({x: px, z: pz, turn}, () => style.prop(w, i))
  style.extra?.(w)
}

// The guide's light is the temple's: only its colour leans to the god's.
function lights(THREE, root, {sky, glow, accent, stone}) {
  const tint = (from, to, by) => new THREE.Color(from).lerp(new THREE.Color(to), by), stand = (light, ...at) => { light.position.set(...at); root.add(light); return light }
  root.add(new THREE.HemisphereLight(tint(0xffddd4, sky, .4), tint(0x534879, stone[1], .4), 1.12))
  const key = stand(new THREE.DirectionalLight(tint(0xffd4aa, sky, .3), 2.25), 3.5, 6.6, 6), fill = stand(new THREE.DirectionalLight(tint(0x9da6ff, sky, .35), .95), -4.1, 4.3, 3.8)
  stand(new THREE.DirectionalLight(tint(0xa38fff, glow, .4), 1.49), 1.1, 5.1, -6.2)
  stand(new THREE.PointLight(tint(0xffb46f, accent, .3), 4.1, 4.2), 1.56, 2.7, 1.68); stand(new THREE.PointLight(tint(0xffe0b6, sky, .2), 11.2, 4.3), -2.84, 3.24, 3.02)
  const rim = stand(new THREE.PointLight(tint(0xbfa1ff, glow, .5), 8.6, 3.35), -3.37, 3.23, .12)
  for (const light of [key, fill, rim]) light.userData.baseIntensity = light.intensity
  return {key, fill, rim}
}

/** Room Contract v1. The pedestal is empty: space.mjs stands the god's own thing on it. */
export function createGodRoom(THREE, {god, lean = false} = {}) {
  const style = STYLES[god], {stone, trim} = style.palette, root = new THREE.Group()
  root.name = style.place; root.userData.relic = null
  const w = makeWorkshop(THREE, {lean, palette: style.palette, name: style.place}), pale = new THREE.Color(trim).lerp(new THREE.Color(0xffffff), .25), deep = new THREE.Color(trim).multiplyScalar(.35)
  raise(w, style)
  w.dyed({marble: [stone[0], stone[2]], brass: [deep, pale]}, () => { worktable(w, lean, style.sides < 12 ? style.sides * 2 : 0); propPedestal(w, PEDESTAL[0], PEDESTAL[2]) })
  bookToken(w); worldTree(w, lean)
  const lit = lights(THREE, root, style.palette), raze = w.finish(root)
  let gone = false
  return {
    version: 1, root, pedestal: [...PEDESTAL], lights: lit, zones: defaultZones(THREE),
    anchors: {tree: new THREE.Vector3(.74, 3.12, .37), book: new THREE.Vector3(.1, 1.43, 1.1), prop: new THREE.Vector3(PEDESTAL[0], PEDESTAL_TOP + .85, PEDESTAL[2])},
    dispose() { if (gone) return; gone = true; raze(); root.clear(); root.removeFromParent() },
  }
}

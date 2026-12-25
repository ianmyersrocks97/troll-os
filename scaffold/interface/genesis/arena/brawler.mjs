// Bodies that fight. A move is a few key poses for hips, chest, hands and feet; two-bone reach works out the elbows and knees,
// so the same move fits every god and the chrome adversary. All poses are fixed tables: nothing is simulated.
import * as THREE from 'spatial-three'
import {tagClarityMaterial} from './realm-ascii-shader.mjs'
export {tagClarityMaterial}

// Hands: from the middle of the shoulders, in arm lengths (x to the body's own left, y up, z forward).
// Feet: from where the foot stands at rest, in leg lengths. hips: offset in leg lengths. turn/lean/tilt: the trunk, in radians.
const G = {lh: [.2, -.12, .52], rh: [-.17, -.2, .38], lf: [.02, 0, .22], rf: [-.05, 0, -.24], hips: [0, -.09, 0], turn: -.35, lean: .1, tilt: 0}
const at = (o = {}) => ({...G, ...o})
const STAND = {lh: [.3, -.93, .08], rh: [-.3, -.93, .08], lf: [0, 0, 0], rf: [0, 0, 0], hips: [0, 0, 0], turn: 0, lean: 0, tilt: 0}
const up = (o = {}) => ({...STAND, ...o})
/** name: [seconds, [[k 0..1, pose], ...], forward metres] */
export const MOVES = Object.freeze({
  guard: [1.4, [[0, G], [.5, at({hips: [0, -.115, 0], lh: [.2, -.14, .5]})], [1, G]]],
  ready: [1.8, [[0, G], [.5, at({hips: [0, -.12, 0], turn: -.42})], [1, G]]],
  jab: [.42, [[0, G], [.22, at({turn: -.6, lh: [.16, -.1, .3]})], [.42, at({turn: .15, lh: [-.02, .02, .99], rh: [-.16, -.12, .3], hips: [0, -.1, .1], lf: [.02, 0, .34]})], [1, G]], .35],
  cross: [.52, [[0, G], [.25, at({turn: -.85, rh: [-.2, -.14, .2]})], [.48, at({turn: .95, rh: [.06, .02, 1], lh: [.16, -.1, .3], hips: [0, -.13, .16], rf: [-.05, .03, -.12]})], [1, G]], .45],
  hook: [.56, [[0, G], [.28, at({turn: -.95, lh: [.62, -.04, .3]})], [.5, at({turn: .75, lh: [-.12, .03, .62], tilt: .12, hips: [0, -.14, .1]})], [1, G]], .3],
  uppercut: [.66, [[0, G], [.32, at({turn: -.7, rh: [-.12, -.72, .22], hips: [0, -.3, .02], lean: .3})], [.55, at({turn: .7, rh: [.02, .52, .56], hips: [0, .06, .16], lean: -.2, rf: [-.05, .06, -.06]})], [1, G]], .4],
  elbow: [.5, [[0, G], [.25, at({turn: -.8, rh: [-.35, .05, .16]})], [.5, at({turn: 1.15, rh: [.26, .06, .3], hips: [0, -.13, .24]})], [1, G]], .6],
  kick: [.74, [[0, G], [.25, at({turn: -.5, rf: [.0, .5, .12], hips: [0, -.03, 0]})], [.48, at({turn: .9, lean: -.38, rf: [.25, 1.0, .9], lh: [.3, .02, .3], rh: [-.5, -.4, .05], hips: [0, .02, .06]})], [.7, at({rf: [0, .4, .3]})], [1, G]], .3],
  sweep: [.8, [[0, G], [.3, at({hips: [0, -.42, 0], lean: .5, rf: [-.35, .03, -.2]})], [.6, at({hips: [.05, -.45, .02], lean: .55, turn: 1.2, rf: [.55, .03, .75], lh: [.45, -.6, .3]})], [1, G]], .2],
  lunge: [.66, [[0, G], [.25, at({hips: [0, -.2, -.1], turn: -.8, rh: [-.24, -.2, .1]})], [.52, at({hips: [0, -.26, .42], turn: .8, rh: [.02, 0, 1], lf: [.02, 0, .62], rf: [-.05, .02, -.35], lh: [.4, -.3, -.2]})], [1, G]], .9],
  parry: [.44, [[0, G], [.35, at({lh: [-.12, .06, .52], turn: .3, hips: [0, -.1, -.06]})], [1, G]], -.15],
  slip: [.46, [[0, G], [.4, at({tilt: -.5, hips: [-.12, -.16, 0], turn: -.6})], [1, G]]],
  duck: [.5, [[0, G], [.42, at({hips: [0, -.42, -.04], lean: .55, lh: [.16, .02, .36], rh: [-.16, .02, .34]})], [1, G]]],
  block: [.5, [[0, G], [.3, at({lh: [.1, .14, .34], rh: [-.1, .14, .32], lean: .16, hips: [0, -.16, -.1]})], [.7, at({lh: [.1, .1, .3], rh: [-.1, .1, .3], hips: [0, -.18, -.16]})], [1, G]], -.35],
  hop: [.6, [[0, G], [.2, at({hips: [0, -.26, 0], lean: .3})], [.5, at({hips: [0, .32, 0], lf: [.03, .62, .1], rf: [-.03, .58, -.05]})], [1, G]]],
  dodge: [.8, [[0, G], [.2, at({hips: [0, -.3, 0], tilt: -.3})], [.5, at({hips: [0, .1, 0], tilt: -.5, lf: [.2, .3, 0], rf: [-.1, .2, 0], lh: [.7, -.1, .2], rh: [-.6, -.3, .1]})], [.8, at({hips: [0, -.34, 0], lean: .35, rh: [-.3, -.95, .3]})], [1, G]]],
  reel: [.9, [[0, G], [.2, at({lean: -.62, turn: .5, hips: [0, -.06, -.2], lh: [.7, .1, .1], rh: [-.7, 0, 0]})], [.6, at({lean: -.3, hips: [0, -.2, -.24], rf: [-.05, 0, -.5]})], [1, G]], -1.1],
  throw: [1.1, [[0, G], [.2, at({lh: [.1, -.15, .85], rh: [-.1, -.15, .85], hips: [0, -.2, .1]})], [.45, at({lh: [.1, -.5, .5], rh: [-.1, -.5, .5], hips: [0, -.4, 0], lean: .5, turn: -1})], [.7, at({lh: [.5, .45, .5], rh: [.2, .5, .6], hips: [0, .02, 0], turn: 1.3, lean: -.2})], [1, G]]],
  thrown: [1.5, [[0, G], [.2, at({hips: [0, .7, -.3], lean: -1.1, lh: [.8, .3, 0], rh: [-.8, .3, 0], lf: [.1, .9, .5], rf: [-.1, 1, .3]})], [.5, at({hips: [0, -.72, -.6], lean: -1.35, lh: [.9, 0, -.1], rh: [-.9, 0, -.1], lf: [.1, .1, .7], rf: [-.1, .05, .6]})], [1, at({hips: [0, -.82, -.6], lean: -1.4, lh: [.85, -.3, -.2], rh: [-.9, -.2, -.2], lf: [.1, 0, .7], rf: [-.15, 0, .55]})]], -5],
  bound: [1, [[0, G], [.4, at({hips: [0, -.55, 0], lean: .5, lh: [.12, -.85, -.12], rh: [-.12, -.85, -.12], lf: [.02, 0, .1], rf: [-.05, 0, -.5], turn: 0})], [1, at({hips: [0, -.55, 0], lean: .42, lh: [.1, -.86, -.12], rh: [-.1, -.86, -.12], lf: [.02, 0, .1], rf: [-.05, 0, -.5], turn: 0})]]],
  arrive: [1, [[0, at({hips: [0, .1, 0], lf: [.05, .4, .1], rf: [-.05, .5, -.1], lh: [.75, .2, 0], rh: [-.75, .2, 0]})], [.45, at({hips: [0, -.52, 0], lean: .6, rh: [-.2, -1, .3], lh: [.7, -.2, -.3]})], [1, G]]],
  // Casting: the body says what the hands did.
  thrust: [.95, [[0, up()], [.35, at({turn: -.6, lh: [.1, -.25, .22], rh: [-.12, -.22, .2], hips: [0, -.18, -.08]})], [.52, at({turn: .1, lh: [.12, .05, .98], rh: [-.12, .05, .98], hips: [0, -.16, .16], lean: .2})], [.78, at({turn: .1, lh: [.12, .05, .94], rh: [-.12, .05, .94], hips: [0, -.15, .14]})], [1, up()]]],
  hurl: [.95, [[0, up()], [.35, at({turn: -1.1, rh: [-.45, .55, -.35], lh: [.2, .1, .8], lean: -.22, hips: [0, -.1, -.12]})], [.52, at({turn: .9, rh: [.05, .1, .98], lh: [.4, -.5, 0], lean: .3, hips: [0, -.2, .2]})], [.75, at({turn: .8, rh: [.05, .02, .95], lean: .25})], [1, up()]]],
  raise: [1.3, [[0, up()], [.3, up({lh: [.35, -.7, .4], rh: [-.35, -.7, .4], hips: [0, -.16, 0], lean: .25})], [.6, up({lh: [.42, .85, .2], rh: [-.42, .85, .2], lean: -.16, hips: [0, .02, 0]})], [.82, up({lh: [.44, .83, .18], rh: [-.44, .83, .18], lean: -.14})], [1, up()]]],
  slash: [.85, [[0, up()], [.32, at({turn: -1, rh: [-.3, .75, .1], lean: -.15})], [.55, at({turn: 1, rh: [.4, -.45, .75], lean: .3, hips: [0, -.18, .14]})], [.78, at({turn: .9, rh: [.42, -.5, .6]})], [1, up()]]],
  smash: [1.05, [[0, up()], [.4, at({lh: [.08, .9, -.05], rh: [-.08, .92, -.05], lean: -.3, hips: [0, .06, 0], turn: 0})], [.58, at({lh: [.1, -.75, .62], rh: [-.1, -.75, .62], lean: .75, hips: [0, -.4, .1], turn: 0})], [.8, at({lh: [.1, -.76, .6], rh: [-.1, -.76, .6], lean: .72, hips: [0, -.4, .1], turn: 0})], [1, up()]]],
  clap: [.95, [[0, up()], [.35, up({lh: [.8, .15, .5], rh: [-.8, .15, .5], lean: -.12})], [.5, up({lh: [.03, .08, .72], rh: [-.03, .08, .72], lean: .14, hips: [0, -.08, 0]})], [.75, up({lh: [.03, .08, .7], rh: [-.03, .08, .7]})], [1, up()]]],
  hold: [1.6, [[0, up()], [.25, up({lh: [.12, .02, .5], rh: [-.12, .02, .5], hips: [0, -.05, 0]})], [.8, up({lh: [.1, .05, .52], rh: [-.1, .05, .52], hips: [0, -.06, 0]})], [1, up()]]],
  point: [1.1, [[0, up()], [.3, up({rh: [-.08, .12, .98], turn: .35})], [.8, up({rh: [-.02, .14, .98], turn: .4})], [1, up()]]],
  // Off duty and between fights.
  gear: [2.8, [[0, up()], [.2, up({lh: [-.2, -.3, .4], rh: [.12, -.42, .42], lean: .12})], [.4, up({lh: [.12, -.4, .42], rh: [-.2, -.3, .4], lean: .12})], [.6, up({lh: [.55, .5, .1], rh: [-.55, .5, .1], lean: -.2})], [.78, at({lh: [.08, -.05, .42], rh: [-.08, -.05, .4], turn: 0, hips: [0, -.14, 0]})], [1, up()]]],
  stretch: [3.4, [[0, up()], [.3, up({lh: [.18, 1, -.05], rh: [-.18, 1, -.05], lean: -.2, hips: [0, .02, 0]})], [.5, up({lh: [-.3, .92, .05], rh: [-.55, .8, .05], tilt: .32})], [.7, up({lh: [.55, .8, .05], rh: [.3, .92, .05], tilt: -.32})], [1, up()]]],
  sit: [2, [[0, up({hips: [0, -.44, -.18], lf: [.05, 0, .32], rf: [-.05, 0, .32], lh: [.2, -.62, .5], rh: [-.2, -.62, .5], lean: .12})], [.5, up({hips: [0, -.44, -.18], lf: [.05, 0, .32], rf: [-.05, 0, .32], lh: [.2, -.6, .5], rh: [-.2, -.62, .52], lean: .16})], [1, up({hips: [0, -.44, -.18], lf: [.05, 0, .32], rf: [-.05, 0, .32], lh: [.2, -.62, .5], rh: [-.2, -.62, .5], lean: .12})]]],
  meditate: [4, [[0, up({hips: [0, -.16, 0], lh: [.42, -.55, .42], rh: [-.42, -.55, .42]})], [.5, up({hips: [0, -.13, 0], lh: [.42, -.52, .42], rh: [-.42, -.52, .42], lean: -.03})], [1, up({hips: [0, -.16, 0], lh: [.42, -.55, .42], rh: [-.42, -.55, .42]})]]],
  cheer: [1.1, [[0, up({hips: [0, -.1, 0], lean: .1})], [.35, up({hips: [0, .1, 0], rh: [-.25, .98, .1], lh: [.5, -.2, .3], lf: [0, .14, 0], rf: [0, .14, 0], lean: -.12})], [.65, up({hips: [0, -.07, 0], rh: [-.2, .8, .2], lh: [.45, -.25, .3]})], [1, up({hips: [0, -.1, 0], lean: .1})]]],
  high_five: [1.1, [[0, up()], [.35, up({rh: [-.3, .6, .1], lean: -.08})], [.5, up({rh: [-.02, .5, .78], lean: .1, turn: .3})], [.65, up({rh: [-.1, .55, .55]})], [1, up()]]],
  present: [2.6, [[0, up()], [.3, up({lh: [.12, -.18, .55], rh: [-.12, -.18, .55]})], [.6, up({lh: [.16, .02, .75], rh: [-.16, .02, .75], lean: .06})], [1, up({lh: [.16, .02, .75], rh: [-.16, .02, .75], lean: .06})]]],
})
const KEYS = ['lh', 'rh', 'lf', 'rf', 'hips']
export function samplePose(name, k, out = {}) {
  const frames = MOVES[name][1]
  let i = 0
  while (i < frames.length - 2 && k > frames[i + 1][0]) i++
  const [a, from] = frames[i], [b, to] = frames[i + 1], t = Math.min(1, Math.max(0, (k - a) / (b - a))), s = t * t * (3 - 2 * t)
  for (const key of KEYS) out[key] = from[key].map((v, j) => v + (to[key][j] - v) * s)
  for (const key of ['turn', 'lean', 'tilt']) out[key] = from[key] + (to[key] - from[key]) * s
  return out
}
export function mixPose(a, b, s) {
  const out = {}
  for (const key of KEYS) out[key] = a[key].map((v, j) => v + (b[key][j] - v) * s)
  for (const key of ['turn', 'lean', 'tilt']) out[key] = a[key] + (b[key] - a[key]) * s
  return out
}

/** Any skeleton whose bones rest unturned (all the god packs, and the adversary below). root may be scaled and moved freely. */
export function createRig(root) {
  const bone = n => root.getObjectByName('J_Bip_' + n), b = {}
  for (const n of ['Hips', 'Spine', 'Chest', 'UpperChest', 'Neck', 'Head']) b[n] = bone('C_' + n)
  const q = new THREE.Quaternion(), v = new THREE.Vector3(), inv = new THREE.Matrix4(), e = new THREE.Euler(), full = new THREE.Quaternion(), was = new THREE.Quaternion(), old = new THREE.Vector3()
  const saved = new Map()
  root.traverse(o => { if (o.isBone || o.name.startsWith('J_Bip')) { saved.set(o, o.quaternion.clone()); o.quaternion.identity() } })
  root.updateMatrixWorld(true); inv.copy(root.matrixWorld).invert()
  const place = o => o.getWorldPosition(new THREE.Vector3()).applyMatrix4(inv)
  const limbs = {}
  for (const [key, side, names] of [['lh', 'L', ['UpperArm', 'LowerArm', 'Hand']], ['rh', 'R', ['UpperArm', 'LowerArm', 'Hand']], ['lf', 'L', ['UpperLeg', 'LowerLeg', 'Foot']], ['rf', 'R', ['UpperLeg', 'LowerLeg', 'Foot']]]) {
    const bones = names.map(n => bone(side + '_' + n)), p = bones.map(place)
    limbs[key] = {bones, start: p[0], end: p[2], a: p[0].distanceTo(p[1]), c: p[1].distanceTo(p[2]), first: p[1].clone().sub(p[0]).normalize(), second: p[2].clone().sub(p[1]).normalize(), arm: key[1] === 'h', side: side === 'L' ? 1 : -1}
  }
  const hipsRest = b.Hips.position.clone(), arm = limbs.lh.a + limbs.lh.c, leg = limbs.lf.a + limbs.lf.c
  const shoulders = limbs.lh.start.clone().add(limbs.rh.start).multiplyScalar(.5)
  for (const [o, r] of saved) o.quaternion.copy(r)
  const target = new THREE.Vector3(), base = new THREE.Vector3(), dir = new THREE.Vector3(), hint = new THREE.Vector3(), mid = new THREE.Vector3(), chestQ = new THREE.Quaternion(), rootQ = new THREE.Quaternion()
  const local = (o, out) => o.getWorldPosition(out).applyMatrix4(inv)
  // Turn a bone so that its resting direction points along dir, seen from the root.
  function aim(o, rest, w) {
    full.setFromUnitVectors(rest, dir)
    o.parent.getWorldQuaternion(q).premultiply(was.copy(rootQ).invert()).invert()
    o.quaternion.slerp(q.multiply(full), w)
    o.updateMatrixWorld(true)
  }
  function reach(limb, w) {
    const [hip, knee] = limb.bones
    local(hip, base)
    mid.copy(target).sub(base)
    const d = Math.min(Math.max(mid.length(), .12 * (limb.a + limb.c)), (limb.a + limb.c) * .998)
    mid.normalize()
    // Elbows fall down and outwards, knees go forwards.
    if (limb.arm) hint.set(limb.side * .55, -.8, -.25); else hint.set(limb.side * .12, .05, 1)
    hint.addScaledVector(mid, -hint.dot(mid)).normalize()
    const cos = Math.min(1, Math.max(-1, (limb.a ** 2 + d ** 2 - limb.c ** 2) / (2 * limb.a * d))), sin = Math.sqrt(1 - cos * cos)
    dir.copy(mid).multiplyScalar(cos).addScaledVector(hint, sin).normalize()
    v.copy(base).addScaledVector(dir, limb.a)
    const joint = v.clone()
    aim(hip, limb.first, w)
    dir.copy(base).addScaledVector(mid, d).sub(joint).normalize()
    aim(knee, limb.second, w)
  }
  return {
    arm, leg,
    /** Lay a pose over whatever the bones do now. w 0..1. */
    apply(pose, w) {
      if (w <= .001) return
      root.updateMatrixWorld(true); inv.copy(root.matrixWorld).invert(); root.getWorldQuaternion(rootQ)
      old.copy(hipsRest); old.x += pose.hips[0] * leg; old.y += pose.hips[1] * leg; old.z += pose.hips[2] * leg
      b.Hips.position.lerp(old, w)
      const low = Math.abs(pose.lean) > .9 ? .8 : .22                          // falling over takes the hips along
      b.Hips.quaternion.slerp(full.setFromEuler(e.set(pose.lean * low, pose.turn * .4, pose.tilt * .3, 'YXZ')), w)
      const parts = [b.Spine, b.Chest, b.UpperChest].filter(Boolean), n = parts.length
      for (const p of parts) p.quaternion.slerp(full.setFromEuler(e.set(pose.lean * (1 - low) / n, pose.turn * .6 / n, pose.tilt * .7 / n, 'YXZ')), w)
      b.Neck?.quaternion.slerp(full.setFromEuler(e.set(-pose.lean * .35, -pose.turn * .45, -pose.tilt * .4, 'YXZ')), w)
      b.Head?.quaternion.slerp(full.setFromEuler(e.set(-pose.lean * .35, -pose.turn * .5, -pose.tilt * .4, 'YXZ')), w)
      b.Hips.updateMatrixWorld(true)
      const chest = b.UpperChest ?? b.Chest
      chest.getWorldQuaternion(chestQ).premultiply(was.copy(rootQ).invert())
      // The hands follow the lean of the trunk but only half its turn, so a punch still lands where it was aimed.
      e.setFromQuaternion(chestQ, 'YXZ'); chestQ.setFromEuler(e.set(e.x, e.y * .25, e.z, 'YXZ'))
      local(limbs.lh.bones[0], base); local(limbs.rh.bones[0], hint)
      const centre = base.clone().add(hint).multiplyScalar(.5)
      for (const key of ['lh', 'rh']) { target.fromArray(pose[key]).multiplyScalar(arm).applyQuaternion(chestQ).add(centre); reach(limbs[key], w) }
      for (const key of ['lf', 'rf']) {
        target.fromArray(pose[key]).multiplyScalar(leg).add(limbs[key].end)
        reach(limbs[key], w)
        const foot = limbs[key].bones[2]                                       // soles stay flat, toes drop in the air
        foot.parent.getWorldQuaternion(q).premultiply(was.copy(rootQ).invert()).invert()
        foot.quaternion.slerp(q.multiply(full.setFromEuler(e.set(Math.min(.7, pose[key][1] * .8), 0, 0))), w)
      }
      root.updateMatrixWorld(true)
    },
    hand: (side, out) => limbs[side].bones[2].getWorldPosition(out),
    shoulders,
  }
}

/** The adversary: nobody inside. Black chrome plates over light, two metres tall; also Wukong's copies, in gold. */
/** A soft light from the camera on characters only, so nobody is a black shape against the sun. */
export function keyLight(m, k = .5) {
  if (!m.isMeshStandardMaterial || m.userData.keyed) return m
  const before = m.onBeforeCompile, key = m.customProgramCacheKey()
  m.userData.keyed = true
  m.onBeforeCompile = function (s, r) { before.call(this, s, r); s.fragmentShader = s.fragmentShader.replace('#include <opaque_fragment>', `{float n=clamp(dot(normal,normalize(vViewPosition)),0.,1.);outgoingLight+=diffuseColor.rgb*vec3(1.,.93,.9)*${k.toFixed(2)}*(.25+.75*n)+mix(diffuseColor.rgb,vec3(1.,.75,.6),.35)*pow(1.-n,3.)*.55;}\n#include <opaque_fragment>`) }
  m.customProgramCacheKey = () => key + 'key' + k
  return m
}

export function createAdversary({colour = '#48e6ff', plate = '#14161f', ghost = false} = {}) {
  const root = new THREE.Group(), owned = []
  const metal = ghost ? new THREE.MeshStandardMaterial({color: colour, emissive: colour, emissiveIntensity: .9, transparent: true, opacity: .42, depthWrite: false, roughness: .3})
    : keyLight(new THREE.MeshStandardMaterial({color: plate, metalness: .92, roughness: .24}), .9)
  const glow = new THREE.MeshStandardMaterial({color: '#000', emissive: colour, emissiveIntensity: ghost ? 1.4 : 3.2, transparent: ghost, opacity: ghost ? .6 : 1}), under = ghost ? metal : new THREE.MeshStandardMaterial({color: '#262a38', metalness: .5, roughness: .5})
  owned.push(metal, glow, under)
  const joint = (name, x, y, z, parent) => { const o = new THREE.Bone(); o.name = 'J_Bip_' + name; o.position.set(x, y, z); parent.add(o); return o }
  // A plate is a tapered six-sided shell: wide end, narrow end, squeezed front to back.
  const shell = (parent, r0, r1, h, x, y, z, {sx = 1, sz = 1, mat = metal, rx = 0, rz = 0, n = 6} = {}) => {
    const g = new THREE.CylinderGeometry(r0, r1, h, n, 3).toNonIndexed(), p = g.attributes.position
    for (let i = 0; i < p.count; i++) { const k = 1 + .16 * Math.cos((p.getY(i) / h) * Math.PI); p.setX(i, p.getX(i) * k); p.setZ(i, p.getZ(i) * k) }
    g.computeVertexNormals(); owned.push(g)
    const m = new THREE.Mesh(g, mat)
    m.position.set(x, y, z); m.scale.set(sx, 1, sz); m.rotation.set(rx, Math.PI / 6, rz); m.castShadow = !ghost
    parent.add(m)
    return m
  }
  const hips = joint('C_Hips', 0, 1.04, 0, root), spine = joint('C_Spine', 0, .12, 0, hips), chest = joint('C_Chest', 0, .14, 0, spine), upper = joint('C_UpperChest', 0, .15, 0, chest), neck = joint('C_Neck', 0, .2, 0, upper), head = joint('C_Head', 0, .1, 0, neck)
  shell(hips, .16, .1, .2, 0, 0, 0, {sz: .72}); shell(hips, .12, .13, .07, 0, .1, 0, {sz: .7, mat: glow})
  shell(spine, .125, .12, .17, 0, .07, 0, {sz: .7, mat: under})
  shell(chest, .2, .135, .2, 0, .07, 0, {sz: .68}); shell(upper, .17, .23, .2, 0, .08, .0, {sz: .66})
  shell(upper, .055, .02, .13, 0, .03, .135, {mat: glow, sz: .4}); shell(upper, .03, .012, .3, 0, .0, -.15, {mat: glow, sz: .5})
  shell(neck, .05, .06, .12, 0, .03, 0, {mat: under})
  shell(head, .075, .1, .11, 0, .15, 0, {sz: 1.15}); shell(head, .1, .055, .15, 0, .03, .012, {sz: 1.1}); shell(head, .085, .08, .024, 0, .082, .05, {mat: glow, sz: .95, sx: .92})
  for (const s of [1, -1]) {
    const S = s > 0 ? 'L' : 'R', sh = joint(S + '_Shoulder', s * .06, .13, 0, upper), a = joint(S + '_UpperArm', s * .16, .0, 0, sh), down = [.62, -.785]
    const lower = joint(S + '_LowerArm', s * .29 * down[0], .29 * down[1], 0, a), hand = joint(S + '_Hand', s * .27 * down[0], .27 * down[1], .02, lower), tilt = s * Math.atan2(down[0], -down[1])
    shell(a, .1, .075, .16, 0, .0, 0, {rz: tilt * .6, sz: .9})
    shell(a, .065, .05, .24, s * .15 * down[0], .15 * down[1], 0, {rz: tilt, mat: under}); shell(a, .07, .055, .15, s * .17 * down[0], .17 * down[1], .008, {rz: tilt})
    shell(lower, .046, .046, .035, 0, 0, 0, {mat: glow, rz: tilt}); shell(lower, .068, .042, .23, s * .13 * down[0], .13 * down[1], .01, {rz: tilt})
    shell(hand, .042, .05, .1, s * .03, -.045, .008, {rz: tilt * .8, sz: .8})
    const thigh = joint(S + '_UpperLeg', s * .1, -.05, 0, hips), shin = joint(S + '_LowerLeg', s * .015, -.46, .012, thigh), foot = joint(S + '_Foot', 0, -.45, -.03, shin)
    joint(S + '_ToeBase', 0, -.05, .13, foot)
    shell(thigh, .1, .062, .4, s * .01, -.21, .004, {}); shell(shin, .05, .05, .035, 0, .0, .012, {mat: glow}); shell(shin, .078, .045, .38, 0, -.2, -.006, {sz: 1.1})
    shell(foot, .05, .065, .07, 0, -.035, .05, {sz: 2.1})
  }
  root.updateMatrixWorld(true)
  const rig = createRig(root), rest = new Map()
  root.traverse(o => { if (o.isBone) rest.set(o, o.position.clone()) })
  return {
    root, rig, metal, glow,
    pose(p) { for (const [o, at] of rest) { o.position.copy(at); o.quaternion.identity() } rig.apply(p, 1) },
    fade(k) { for (const m of [metal, glow, under]) { m.transparent = ghost || k < 1; m.opacity = (ghost ? .5 : 1) * k } },
    dispose() { root.removeFromParent(); for (const o of owned) o.dispose() },
  }
}

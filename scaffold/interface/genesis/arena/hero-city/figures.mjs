// The hero and the people the hero fights: jointed figures of bevelled blocks, all of them in one draw call.
// A pose is nineteen numbers. Every figure slides towards the numbers of what it is doing, so nothing ever snaps and there are no clips to ship.
import * as THREE from 'spatial-three'
import {parts, INK} from './kit.mjs'

// lift, pitch (whole body, + is forward), roll, chest pitch, chest twist, head pitch, head turn, then each arm: forward, out, elbow; each leg: forward, out, knee.
const BLANK = [0, 0, 0, 0, 0, 0, 0, .1, .12, .25, .1, .12, .25, 0, .05, .05, 0, .05, .05]
const P = (...n) => n
const POSES = {
  stand: BLANK,
  guard: P(-.1, 0, 0, .16, -.35, -.05, .3, 1.15, .12, 1.9, .75, .2, 2.1, .42, .1, .5, -.3, .12, .45),
  jab: P(-.12, .1, 0, .2, .75, -.1, -.6, 1.62, -.12, .02, .6, .3, 2.2, .7, .1, .6, -.6, .12, .3),
  cross: P(-.12, .16, 0, .25, -.95, -.1, .8, .7, .25, 2.2, 1.62, -.16, .02, .75, .1, .7, -.75, .12, .25),
  hook: P(-.12, .05, .12, .15, .95, 0, -.8, 1.55, -.5, .9, .8, .3, 2.1, .4, .2, .5, -.4, .2, .4),
  upper: P(.12, -.16, 0, -.25, -.7, -.3, .5, .3, .3, 1.6, 2.7, .05, .5, .2, .1, .3, -.5, .1, .9),
  kick: P(.02, -.42, .1, -.1, -.5, .3, .5, .6, .7, 1.2, -.4, .7, 1, -.15, .05, .1, 1.95, .1, .05),
  smash: P(-.3, .55, 0, .6, 0, -.6, 0, .9, .15, .15, .9, .15, .15, 1, .25, 1.25, -.35, .25, 1.1),
  raise: P(-.05, -.1, 0, -.25, 0, .1, 0, 2.9, .25, .5, 2.9, .25, .5, .3, .2, .4, -.2, .2, .4),
  reel: P(-.08, -.34, .1, -.45, .3, -.5, -.3, .7, .8, .5, .4, .9, .6, .35, .15, .3, -.45, .1, .5),
  tumble: P(0, 0, 0, .1, .2, .3, 0, 1.6, .9, .5, 2, .8, .7, .9, .3, .9, .1, .3, .6),
  down: P(-.86, -1.5, 0, -.05, .1, .1, .4, .1, 1.1, .3, .2, .9, .4, .1, .2, .1, .35, .15, .7),
  fly: P(0, 1.28, 0, -.1, .12, -.85, 0, 2.95, .1, .04, -.15, .14, .15, -.05, .04, .1, .05, .04, .35),
  hover: P(.05, .06, 0, -.05, 0, 0, 0, .15, .32, .5, .15, .32, .5, .12, .08, .3, .45, .06, 1.05),
  land: P(-.42, .35, 0, .3, 0, -.3, 0, .8, .5, .2, .3, .8, .5, 1.3, .2, 1.9, -.2, .2, 1.5),
  slipL: P(-.24, .05, -.55, .1, -.4, 0, .3, 1.3, .1, 2.2, 1.1, .1, 2.2, .5, .3, .9, -.1, .5, .2),
  slipR: P(-.24, .05, .55, .1, .4, 0, -.3, 1.3, .1, 2.2, 1.1, .1, 2.2, .5, .5, .2, -.1, .3, .9),
  cast: P(-.08, .08, 0, .1, 0, -.05, 0, 1.55, .12, .1, 1.55, .12, .1, .5, .15, .5, -.4, .15, .4),
  jeer: P(-.02, -.08, 0, -.12, .15, -.12, 0, 2.6, .5, .9, .1, .4, 1.5, .1, .18, .15, -.05, .2, .15),
}
const SPEED = {jab: 34, cross: 34, hook: 32, upper: 30, kick: 28, smash: 26, reel: 30, slipL: 26, slipR: 26, land: 24, down: 10, tumble: 14}
function gait(out, phase, k) {                   // k: 0 walk .. 1 sprint
  const s = Math.sin(phase), c = Math.cos(phase), a = .5 + k * .62, b = .3 + k * .95
  out.set([Math.abs(c) * .06 * (1 + k) - .06, .06 + k * .2, 0, .06 + k * .12, s * .3, -.1 - k * .2, -s * .2,
    -s * b, .12, .45 + k * 1.15, s * b, .12, .45 + k * 1.15, s * a, .03, .12 + Math.max(0, -c) * (.7 + k), -s * a, .03, .12 + Math.max(0, c) * (.7 + k)])
}

// Boxes on bones: [bone, w, h, d, x, y, z, colour]. Colours: a word is taken from the figure's own set; '*x' shines.
const PELVIS = 0, CHEST = 1, HEAD = 2, UL = 3, FL = 4, UR = 5, FR = 6, TL = 7, SL = 8, TR = 9, SR = 10, CAPE = 11
const limbs = (arm, leg, more = {}) => [
  ...[UL, UR].flatMap(b => [[b, arm, .32, arm * 1.05, 0, -.15, 0, more.sleeve ?? 'suit']]), ...[FL, FR].flatMap(b => [[b, arm * .92, .27, arm, 0, -.13, 0, more.fore ?? 'suit'], [b, arm * 1.2, .17, arm * 1.25, 0, -.32, 0, more.fist ?? 'trim']]),
  ...[TL, TR].flatMap(b => [[b, leg, .42, leg * 1.1, 0, -.2, 0, more.thigh ?? 'suit']]), ...[SL, SR].flatMap(b => [[b, leg * .86, .36, leg * .95, 0, -.18, 0, more.shin ?? 'trim'], [b, leg * .95, .11, leg * 1.9, 0, -.38, -.06, more.shin ?? 'trim']]),
]
const STYLES = {
  hero: {reach: .52, wide: .27, hips: .11, height: .88, chest: .5, parts: [
    [PELVIS, .32, .2, .22, 0, .02, 0, 'suit'], [PELVIS, .35, .07, .25, 0, .11, 0, 'gold'], [PELVIS, .1, .09, .03, 0, .11, -.13, '*glow'],
    [CHEST, .34, .22, .21, 0, .1, 0, 'suit'], [CHEST, .5, .28, .27, 0, .32, 0, 'suit'], [CHEST, .2, .2, .03, 0, .33, -.14, 'gold'], [CHEST, .11, .11, .03, 0, .33, -.155, '*glow'],
    [CHEST, .17, .13, .25, -.29, .43, 0, 'gold'], [CHEST, .17, .13, .25, .29, .43, 0, 'gold'], [CHEST, .13, .1, .13, 0, .5, 0, 'skin'],
    [HEAD, .23, .27, .25, 0, .14, 0, 'skin'], [HEAD, .245, .13, .265, 0, .2, .002, 'mask'], [HEAD, .18, .035, .02, 0, .165, -.135, '*eyes'], [HEAD, .25, .1, .27, 0, .29, .02, 'hair'], [HEAD, .25, .2, .08, 0, .2, .12, 'hair'],
    ...limbs(.135, .17, {fist: 'gold', fore: 'trim'}),
    ...[0, 1, 2, 3, 4].map(k => [CAPE + k, .46 + k * .045, .27, .025, 0, -.13, 0, k === 4 ? 'gold' : 'cape'])]},
  goon: {reach: .5, wide: .25, hips: .1, height: .85, chest: .44, parts: [
    [PELVIS, .3, .2, .22, 0, .02, 0, 'trim'], [CHEST, .42, .46, .25, 0, .22, 0, 'suit'], [CHEST, .06, .4, .02, .1, .24, -.135, '*glow'], [CHEST, .3, .12, .12, 0, .42, .13, 'trim'],
    [HEAD, .36, .36, .34, 0, .16, 0, 'skin'], [HEAD, .3, .07, .02, 0, .19, -.175, '*eyes'], [HEAD, .38, .08, .36, 0, .35, 0, 'trim'], [HEAD, .16, .03, .02, 0, .05, -.175, 'trim'],
    ...limbs(.13, .16)]},
  alien: {reach: .56, wide: .2, hips: .08, height: .9, chest: .42, parts: [
    [PELVIS, .22, .16, .17, 0, .02, 0, 'suit'], [CHEST, .32, .42, .2, 0, .21, 0, 'suit'], [CHEST, .2, .05, .02, 0, .3, -.11, '*glow'], [CHEST, .2, .05, .02, 0, .2, -.11, '*glow'],
    [HEAD, .3, .28, .3, 0, .16, 0, 'skin'], [HEAD, .24, .2, .24, 0, .34, .03, 'skin'], [HEAD, .1, .13, .03, -.08, .16, -.15, '*eyes'], [HEAD, .1, .13, .03, .08, .16, -.15, '*eyes'], [HEAD, .02, .22, .02, -.08, .5, .02, 'trim'], [HEAD, .02, .22, .02, .08, .5, .02, 'trim'], [HEAD, .06, .06, .06, -.08, .62, .02, '*glow'], [HEAD, .06, .06, .06, .08, .62, .02, '*glow'],
    ...limbs(.09, .11, {sleeve: 'skin', fore: 'skin', fist: 'skin'})]},
  bruiser: {reach: .6, wide: .42, hips: .15, height: .8, chest: .6, parts: [
    [PELVIS, .42, .24, .32, 0, .02, 0, 'trim'], [CHEST, .5, .3, .36, 0, .12, 0, 'suit'], [CHEST, .78, .38, .46, 0, .42, .02, 'suit'], [CHEST, .34, .3, .03, 0, .4, -.22, 'trim'], [CHEST, .2, .2, .03, 0, .4, -.235, '*glow'],
    [CHEST, .3, .2, .42, -.46, .55, 0, 'trim'], [CHEST, .3, .2, .42, .46, .55, 0, 'trim'], [CHEST, .05, .16, .05, -.46, .7, 0, 'gold'], [CHEST, .05, .16, .05, .46, .7, 0, 'gold'],
    [HEAD, .3, .28, .3, 0, .1, -.06, 'skin'], [HEAD, .24, .06, .02, 0, .13, -.215, '*eyes'], [HEAD, .32, .1, .16, 0, .0, -.14, 'trim'], [HEAD, .07, .2, .07, -.15, .3, -.06, 'gold'], [HEAD, .07, .2, .07, .15, .3, -.06, 'gold'],
    ...limbs(.25, .25, {fore: 'trim', fist: 'gold'})]},
}
const HERO = {suit: '#32206e', trim: '#d8325f', gold: '#f0a93c', cape: '#c21f4e', skin: '#c98a66', mask: '#32206e', hair: '#17101f', glow: INK.cyan, eyes: '#e8fbff'}
export const LOOKS = {
  hero: [HERO],
  goon: [{suit: '#3a3552', trim: '#14111c', skin: '#d8a884', gold: '#c98a2c', glow: INK.crimson, eyes: '#ff3b4e'}, {suit: '#6b2230', trim: '#191016', skin: '#c08a6a', gold: '#c98a2c', glow: INK.orange, eyes: '#ff7a2c'}, {suit: '#2c4a3e', trim: '#10181a', skin: '#e0b896', gold: '#c98a2c', glow: INK.gold, eyes: '#ffd23c'}],
  alien: [{suit: '#4a2a7a', trim: '#1c1230', skin: '#76c98a', glow: INK.lime, eyes: '#b6ff4a'}, {suit: '#1f4e66', trim: '#101c28', skin: '#b08ad8', glow: INK.pink, eyes: '#ff5fc8'}],
  bruiser: [{suit: '#5a2434', trim: '#1b1420', skin: '#a8563f', gold: '#d99a2c', glow: '#ff5a1c', eyes: '#ffcf3c'}, {suit: '#33305c', trim: '#141220', skin: '#7a8fb8', gold: '#b8bccf', glow: INK.violet, eyes: '#d9a0ff'}],
}

export function createFigures({kit, group, capacity = 420}) {
  const batch = kit.batch(parts().box(1, 1, 1, 0, 0, 0, '#fff', {paint: 3, bevel: .09, rough: .58, metal: .12}).bake(), capacity), spare = Array.from({length: capacity}, (_, i) => capacity - 1 - i)
  group.add(batch.mesh)
  const M = () => new THREE.Matrix4(), bones = Array.from({length: 16}, M), root = M(), a = M(), box = M(), e = new THREE.Euler(0, 0, 0, 'YXZ'), q = new THREE.Quaternion(), p = new THREE.Vector3(), one = new THREE.Vector3(1, 1, 1), s = new THREE.Vector3(), want = new Float32Array(19), c = new THREE.Color(), white = new THREE.Color('#ffffff')
  const joint = (into, from, x, y, z, rx, ry, rz) => into.multiplyMatrices(from, a.compose(p.set(x, y, z), q.setFromEuler(e.set(rx, ry, rz)), one))
  const all = new Set()
  return {
    all,
    get room() { return spare.length },
    add(style, look = 0, size = 1) {
      const shape = STYLES[style], set = LOOKS[style][look % LOOKS[style].length]
      if (spare.length < shape.parts.length) return null
      const slots = shape.parts.map(() => spare.pop()), own = new Float32Array(BLANK)
      const f = {
        style, size, x: 0, y: 0, z: 0, yaw: 0, pose: 'stand', pace: 0, phase: Math.random() * 6, spin: 0, glow: 0, hurt: 0, hidden: false, set, own, slots, wave: Math.random() * 9, wind: 0, lean: 0, heat: null,
        /** Where a part of the body is, good for fists and sparks. */
        spot: new THREE.Vector3(),
        remove() { if (!all.delete(f)) return; for (const i of slots) { batch.hide(i); spare.push(i) } },
      }
      f.paint = () => shape.parts.forEach(([, , , , , , , key], k) => {
        const lit = key[0] === '*', base = c.set(set[lit ? key.slice(1) : key] ?? '#888')
        if (lit) { batch.light(slots[k], base.multiplyScalar(2.6 + f.glow * 5)); batch.tint(slots[k], '#0a0a0a') }
        else { batch.tint(slots[k], base.lerp(white, f.hurt * .45)); batch.light(slots[k], f.hurt > 0 ? c.set('#ff9a7a').multiplyScalar(f.hurt * .75) : f.heat ? c.set(f.heat).multiplyScalar(f.glow * (.16 + .12 * Math.sin(f.wave * 24))) : '#000') }
      })
      f.paint(); f.last = ''
      all.add(f)
      return f
    },
    update(dt) {
      for (const f of all) {
        const shape = STYLES[f.style], own = f.own
        if (f.hurt > 0 || f.glow > 0 || f.last) { f.hurt = Math.max(0, f.hurt - dt * 5); const key = f.hurt > 0 || f.glow > 0 ? 'on' : ''; f.paint(); f.last = key }
        if (f.hidden) { for (const i of f.slots) batch.hide(i); continue }
        f.wave += dt
        if (f.pose === 'run') { f.phase += f.pace * dt * 1.75 / f.size; gait(want, f.phase, Math.min(1, Math.max(0, (f.pace / f.size - 2) / 7))) }
        else { want.set(POSES[f.pose] ?? BLANK); if (f.pose === 'guard' || f.pose === 'stand' || f.pose === 'hover' || f.pose === 'jeer') { const b = Math.sin(f.wave * 2.6); want[0] += b * .012; want[3] += b * .03; want[7] += b * .05; want[10] -= b * .05; if (f.pose === 'jeer') { want[7] += Math.sin(f.wave * 11) * .5; want[4] += Math.sin(f.wave * 5) * .25 } if (f.pose === 'hover') { want[0] += b * .06; want[13] += Math.sin(f.wave * 1.7) * .1 } } }
        const k = 1 - Math.exp(-dt * (f.pose === 'run' ? 18 : SPEED[f.pose] ?? 11))
        for (let i = 0; i < 19; i++) own[i] += (want[i] - own[i]) * k
        const hip = shape.height, arm = shape.reach * .56, thigh = .4
        // The body turns about its middle, so tumbling does not swing it round its feet.
        root.compose(p.set(f.x, f.y, f.z), q.setFromEuler(e.set(0, f.yaw, 0)), s.setScalar(f.size))
        joint(bones[PELVIS], root, 0, hip + own[0], 0, -(own[1] + f.spin), 0, -own[2] - f.lean)
        joint(bones[CHEST], bones[PELVIS], 0, .12, 0, -own[3], own[4], 0)
        joint(bones[HEAD], bones[CHEST], 0, shape.chest + .06, 0, -own[5], own[6], 0)
        joint(bones[UL], bones[CHEST], -shape.wide - .04, shape.chest - .04, 0, own[7], 0, -own[8]); joint(bones[FL], bones[UL], 0, -arm, 0, own[9], 0, 0)
        joint(bones[UR], bones[CHEST], shape.wide + .04, shape.chest - .04, 0, own[10], 0, own[11]); joint(bones[FR], bones[UR], 0, -arm, 0, own[12], 0, 0)
        joint(bones[TL], bones[PELVIS], -shape.hips, -.04, 0, own[13], 0, -own[14]); joint(bones[SL], bones[TL], 0, -thigh, 0, -own[15], 0, 0)
        joint(bones[TR], bones[PELVIS], shape.hips, -.04, 0, own[16], 0, own[17]); joint(bones[SR], bones[TR], 0, -thigh, 0, -own[18], 0, 0)
        if (f.style === 'hero') {                // the cape hangs, or streams out behind with the wind
          const blow = Math.min(1.35, f.wind * .085), t = f.wave * (5 + f.wind * .5)
          for (let n = 0; n < 5; n++) joint(bones[CAPE + n], n ? bones[CAPE + n - 1] : bones[CHEST], 0, n ? -.255 : .46, n ? 0 : .16, n ? -blow * .1 + Math.sin(t - n * 1.1) * (.06 + blow * .13) : -(.12 + blow * (1 - Math.min(.8, own[1] * .62)) + own[3] * -1), 0, Math.sin(t * .6 - n * .7) * .04)
        }
        shape.parts.forEach(([b, w, h, d, x, y, z], n) => batch.set(f.slots[n], box.multiplyMatrices(bones[b], a.makeScale(w, h, d).setPosition(x, y, z))))
        f.spot.setFromMatrixPosition(bones[/cross|upper/.test(f.pose) ? FR : f.pose === 'kick' ? SR : FL])
      }
    },
  }
}

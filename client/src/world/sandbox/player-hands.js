// His real hands: the skinned hands of Handcraft (Kevin Ngo, MIT; tools/hands.py made the pack) in place of the boxes and tubes of fp-viewmodel.js.
// A sign is still a curl per finger. Here curl 0 is a straight finger, 1 the finger of a real closed fist, and fingers glide from sign to sign.
// With nothing to do they breathe, and now and then one hand stretches, plays with its thumb or rolls its fingers.
const FINGERS = ['thumb', 'index', 'middle', 'ring', 'pinky'], WHIMS = ['Fidget', 'Ripple', 'Stretch']
const RATE = 20                                                  // finger clips are kept at 20 frames a second
/** How a hand takes something: Handcraft's clip, the pictures where it is open and where it is shut, and where the thing's middle sits in metres
 *  (x to the fingertips, y to the thumb, z out of the palm). palm: it is pressed home into the palm first. loose: these fingers only follow the clip. */
const GRIPS = {
  orb: {clip: 'Catch', open: 11, shut: 28, seat: [.1, 0, .048], palm: true}, bar: {clip: 'Handle', open: 12, shut: 21, seat: [.097, 0, .036], palm: true},
  rim: {clip: 'Dial', open: 12, shut: 21, seat: [.116, .008, .045]}, pinch: {clip: 'Token', open: 15, shut: 23, seat: [.113, .029, .05], loose: [2, 3, 4]},
}
/** Metres from a point to the thing's skin, below zero inside. Its long axis is y. orb: three radii; rod: r, half height h, n sides or round; ring: R, and t the thickness of the wire. */
export function gapTo(shape, x, y, z) {
  if (shape.kind === 'orb') { const [a, b, c] = shape.radii, k = Math.hypot(x / a, y / b, z / c), g = Math.hypot(x / a / a, y / b / b, z / c / c); return g < 1e-9 ? -Math.min(a, b, c) : k * (k - 1) / g }
  if (shape.kind === 'ring') return Math.hypot(Math.hypot(x, z) - shape.R, y) - shape.t
  let out = Math.hypot(x, z)
  if (shape.n) { out = 0; for (let i = 0; i < shape.n; i++) { const a = (i + .5) / shape.n * 2 * Math.PI; out = Math.max(out, x * Math.sin(a) + z * Math.cos(a)) } }
  const u = out - shape.r, v = Math.abs(y) - shape.h
  return Math.min(Math.max(u, v), 0) + Math.hypot(Math.max(u, 0), Math.max(v, 0))
}

export function wearHands({THREE, gltf, slots, mats}) {
  const q = new THREE.Quaternion(), q2 = new THREE.Quaternion(), turn = new THREE.Quaternion(), Z = new THREE.Vector3(0, 0, 1)
  const clips = Object.fromEntries(gltf.animations.map(a => [a.name, a]))
  for (const slot of [slots.left, slots.right]) {
    const l = slot.side === 'left' ? 'l' : 'r', s = slot.sideSign, {wrist} = slot.rig, arm = gltf.scene.getObjectByName('lowerarm_' + l), shell = gltf.scene.getObjectByName('Shell_' + l)
    // Handcraft: x to the fingertips, y to the thumb, z out of the back of the right hand and the palm of the left. Here the fingers point to -z, the back up.
    arm.position.set(0, 0, 0); arm.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(new THREE.Vector3(0, 0, -1), new THREE.Vector3(-s, 0, 0), new THREE.Vector3(0, s, 0)))
    for (const o of [...wrist.children]) if (o !== slot.rings.root) o.visible = false
    const hold = new THREE.Group(); hold.name = 'real-hand'; hold.position.z = .06; hold.add(arm, shell); wrist.add(hold)
    // The thin lines light up in the colour of the sign. alpha 2.5: printed already (ink.mjs).
    const glow = new THREE.MeshBasicMaterial(); glow.color = slot.sigilMat.color
    glow.onBeforeCompile = p => { p.fragmentShader = p.fragmentShader.replace('#include <dithering_fragment>', 'gl_FragColor.a=2.5;') }
    // Always-floating disconnected hands: never attach a forearm sleeve AND strip any forearm triangles behind the wrist.
    const sleeve = slot.rig.forearm
    if (sleeve) sleeve.visible = false
    shell.traverse(o => {
      if (!o.isMesh) return
      o.frustumCulled = false
      o.material = mats[o.material.name] ?? glow
      // Clip any forearm vertices behind the wrist plane (x < -0.020 in Handcraft hand space) so the hand floats cleanly detached.
      const geom = o.geometry, pos = geom?.attributes?.position
      if (pos) {
        if (geom.index) {
          const idx = geom.index.array, keep = []
          for (let i = 0; i < idx.length; i += 3) {
            const a = idx[i], b = idx[i + 1], c = idx[i + 2]
            if (pos.getX(a) >= -0.020 && pos.getX(b) >= -0.020 && pos.getX(c) >= -0.020) keep.push(a, b, c)
          }
          if (keep.length && keep.length < idx.length) geom.setIndex(keep)
        } else {
          // Non-indexed fallback: collapse behind-wrist triangles cleanly
          for (let i = 0; i < pos.count; i += 3) {
            if (pos.getX(i) < -0.020 || pos.getX(i + 1) < -0.020 || pos.getX(i + 2) < -0.020) {
              pos.setXYZ(i, 0, 0, 0); pos.setXYZ(i + 1, 0, 0, 0); pos.setXYZ(i + 2, 0, 0, 0)
            }
          }
          pos.needsUpdate = true
        }
      }
    })

    const joints = [], tracks = name => clips[`${name}_${l}`]
    for (const [f, name] of FINGERS.entries()) for (const k of [1, 2, 3]) {
      const bone = arm.getObjectByName(`${name}_0${k}_${l}`)
      joints.push({bone, f, k, bind: bone.quaternion.clone(), fist: new THREE.Quaternion(), track: {}})
    }
    for (const c of ['Rest', 'Gather', ...WHIMS, 'Toss', ...Object.values(GRIPS).map(g => g.clip)]) for (const j of joints) j.track[c] = tracks(c).tracks.find(t => t.name.startsWith(j.bone.name + '.')).values
    const at = (j, c, t) => {                                    // the finger in clip c, t seconds in, round and round
      const v = j.track[c], n = v.length / 4, x = t * RATE % n, i = Math.floor(x)
      return q2.fromArray(v, i * 4).slerp(turn.fromArray(v, (i + 1) % n * 4), x - i)
    }
    // The tightest moment of the closing hand is the fist.
    const frames = joints[0].track.Gather.length / 4; let best = 0, most = -1
    for (let i = 0; i < frames; i++) { let sum = 0; for (const j of joints) if (j.f) sum += j.bind.angleTo(q.fromArray(j.track.Gather, i * 4)); if (sum > most) { most = sum; best = i } }
    for (const j of joints) j.fist.fromArray(j.track.Gather, best * 4)

    const palm = arm.getObjectByName('hand_' + l)
    // The skin on the gripping side, bone by bone, thinned to one point every 3 mm: what may touch a thing.
    const skin = new Map([palm, ...joints.map(j => j.bone)].map(b => [b, []])), near = new Set(), v = new THREE.Vector3()
    shell.traverse(o => {
      if (!o.isMesh) return
      const {position, skinIndex, skinWeight} = o.geometry.attributes, {bones, boneInverses} = o.skeleton
      for (let i = 0; i < position.count; i++) for (let k = 0; k < 4; k++) if (skinWeight.getComponent(i, k) > .5) {
        const n = skinIndex.getComponent(i, k), list = skin.get(bones[n]); if (!list) continue
        v.fromBufferAttribute(position, i).applyMatrix4(o.bindMatrix).applyMatrix4(boneInverses[n])
        const key = n + ':' + v.toArray().map(c => Math.round(c / .003)); if (-s * v.z < -.002 || near.has(key)) continue
        near.add(key); list.push(v.clone())
      }
    })
    const fits = new Map(), one = new THREE.Vector3(1, 1, 1), m = new THREE.Matrix4(), pose = (j, clip, i, to = new THREE.Quaternion()) => to.fromArray(j.track[clip], Math.min(i, j.track[clip].length / 4 - 1) * 4)
    /** Closes every finger joint by joint until its own skin meets the thing: a small thing is held by a nearly shut hand, a big one by an open one. */
    function fit(shape) {
      if (fits.has(shape)) return fits.get(shape)
      const g = GRIPS[shape.grip], [x, y, z] = shape.seat ?? g.seat, pos = new THREE.Vector3(x, y, -s * z), quat = new THREE.Quaternion(), back = new THREE.Quaternion()
      if (shape.flat) quat.setFromAxisAngle(new THREE.Vector3(1, 0, 0), Math.PI / 2)
      back.copy(quat).invert()
      const gap = (bone, at) => { let d = 1; for (const p of skin.get(bone)) { v.copy(p); if (at) v.applyMatrix4(at); v.sub(pos).applyQuaternion(back); d = Math.min(d, gapTo(shape, v.x, v.y, v.z)) } return d }
      if (g.palm) { let lo = 0, hi = .12; for (let i = 0; i < 16; i++) { pos.z = -s * (lo + hi) / 2; gap(palm) > 0 ? hi = (lo + hi) / 2 : lo = (lo + hi) / 2 } pos.z = -s * hi }
      const out = {pos, quat, q: [], touch: [], grip: g}
      for (let f = 0; f < 5; f++) {
        const three = joints.filter(j => j.f === f), at = three.map(() => new THREE.Matrix4())
        // Past the clip's own grip a finger goes on towards the fist; the thumb goes there or on the way it was going, whichever meets the thing.
        const set = (u, on) => three.map((j, k) => {
          const w = pose(j, g.clip, g.open); pose(j, g.clip, g.shut, q)
          if (u[k] <= 1) w.slerp(q, u[k]); else if (on) w.copy(turn.identity().slerp(w.invert().multiply(q), u[k] - 1).premultiply(q)); else w.copy(q).slerp(j.fist, u[k] - 1)
          at[k].compose(j.bone.position, w, one); if (k) at[k].premultiply(at[k - 1])
          return w
        })
        const close = on => {
          const u = [0, 0, 0]; let from = 0, touch = 0, best = Infinity, there = null
          for (const step of [.04, .005]) {                          // coarse, then a step back and fine
            if (step < .04) { if (!touch) { u.splice(0, 3, ...there); break } from = 0; for (let k = 0; k < 3; k++) u[k] = Math.max(0, u[k] - .04) }
            while (from < 3 && u[2] < 2) {
              for (let k = from; k < 3; k++) u[k] += step
              set(u, on); let hit = 0; for (let k = 0; k < 3; k++) { const d = gap(three[k].bone, at[k]); if (d < 0) hit = k + 1; if (k === 2 && d < best) { best = d; there = [...u] } }
              if (hit) { for (let k = from; k < 3; k++) u[k] -= step; from = Math.max(from + 1, hit); touch = Math.max(touch, hit) }
            }
          }
          const turned = set(u, on); return {turned, touch, tip: Math.abs(gap(three[2].bone, at[2]))}
        }
        const r = g.loose?.includes(f) ? {turned: set([.5, .5, .5]), touch: 0} : [close(false), ...(f ? [] : [close(true)])].sort((a, b) => a.tip - b.tip)[0]
        out.q.push(...r.turned); out.touch.push(r.touch)
      }
      fits.set(shape, out)
      return out
    }
    let whim = null, whimT = 0, next = 6 + slot.phaseOffset * 4, t = slot.phaseOffset, first = true
    slot.fingers = {
      joints, fit, palm,
      /** Around a thing. shut: 0 open for it, 1 on its skin. off: 0..1 the fingers of a throw peeling away, the outer ones first. squeeze: a little harder. bend: the hand turned against its arm, towards where the palm looks. */
      hold(dt, {shape, shut = 1, squeeze = 0, off = 0, bend = 0}) {
        const g = fit(shape), {clip, open, shut: end} = g.grip, ease = 1 - Math.exp(-dt * 45); whim = null; next = Math.max(next, t + 5)
        for (const [i, j] of joints.entries()) {
          pose(j, clip, Math.round(open + (end - open) * shut), q).slerp(g.q[i], shut * shut)
          if (squeeze && j.k > 1 && g.touch[j.f]) q.slerp(j.fist, squeeze * .03)
          if (off) q.slerp(pose(j, 'Toss', Math.round(14 + off * 9), q2), Math.min(1, off * 1.6))
          j.bone.quaternion.slerp(q, ease)
        }
        palm.quaternion.setFromAxisAngle(Z, -s * bend)
      },
      /** Direct per-finger articulation from live user hand motion-control tracking (MediaPipe / WebXR / mocap). */
      applyMotion(dt, {fingerCurls, fingerJoints, fingerSpreads} = {}, weight = 1) {
        if (!Array.isArray(fingerCurls) || weight <= 0.001) return
        const ease = 1 - Math.exp(-dt * 28)
        for (const j of joints) {
          const jointCurl = fingerJoints?.[j.f]?.[j.k - 1] ?? fingerCurls[j.f] ?? 0.2
          q.copy(j.bind).slerp(j.fist, Math.min(1, Math.max(0, jointCurl)))
          if (j.k === 1 && j.f && Array.isArray(fingerSpreads)) {
            const spread = fingerSpreads[j.f] ?? 0
            q.premultiply(turn.setFromAxisAngle(Z, spread * .24))
          }
          j.bone.quaternion.slerp(q, Math.min(1, ease * weight + (weight >= 0.99 ? 0 : 0)))
        }
      },
      /** pose: a sign's freeze frame. idle: nothing is being signed or hit. lag: how far the view is turning. */
      update(dt, pose, idle, lag) {
        t += dt
        if (!idle) { whim = null; next = Math.max(next, t + 5) } else if (!whim && t > next) { whim = WHIMS[Math.floor(Math.random() * WHIMS.length)]; whimT = 0 }
        const long = whim ? joints[0].track[whim].length / 4 / RATE : 0
        if (whim && (whimT += dt) >= long) { whim = null; next = t + 9 + Math.random() * 14 }
        const show = whim ? Math.min(1, whimT * 3, (long - whimT) * 3) : 0, ease = first ? 1 : 1 - Math.exp(-dt * (idle ? 9 : 26)); first = false
        for (const j of joints) {
          if (idle) { q.copy(at(j, 'Rest', t)); if (show > 0) q.slerp(at(j, whim, whimT), show) } else {
            q.copy(j.bind).slerp(j.fist, pose.finger_curl_mask[j.f] ?? .2)
            if (j.k === 1 && j.f) q.premultiply(turn.setFromAxisAngle(Z, (2.2 - j.f) * pose.finger_spread * .22))
            q.slerp(at(j, 'Rest', t), .06)                      // a held sign is still a living hand
          }
          j.bone.quaternion.slerp(q, ease)
        }
        palm.quaternion.setFromAxisAngle(Z, s * lag.yaw * 1.6)   // the hand comes after the arm
      },
    }
  }
}

// His real hands: the skinned hands of Handcraft (Kevin Ngo, MIT; tools/hands.py made the pack) in place of the boxes and tubes of fp-viewmodel.js.
// A sign is still a curl per finger. Here curl 0 is a straight finger, 1 the finger of a real closed fist, and fingers glide from sign to sign.
// With nothing to do they breathe, and now and then one hand stretches, plays with its thumb or rolls its fingers.
const FINGERS = ['thumb', 'index', 'middle', 'ring', 'pinky'], WHIMS = ['Fidget', 'Ripple', 'Stretch']
const RATE = 20                                                  // finger clips are kept at 20 frames a second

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
    const sleeve = slot.rig.forearm; sleeve.visible = true
    shell.traverse(o => { if (o.isMesh) { o.frustumCulled = false; o.material = mats[o.material.name] ?? glow } })

    const joints = [], tracks = name => clips[`${name}_${l}`]
    for (const [f, name] of FINGERS.entries()) for (const k of [1, 2, 3]) {
      const bone = arm.getObjectByName(`${name}_0${k}_${l}`)
      joints.push({bone, f, k, bind: bone.quaternion.clone(), fist: new THREE.Quaternion(), track: {}})
    }
    for (const c of ['Rest', 'Gather', ...WHIMS]) for (const j of joints) j.track[c] = tracks(c).tracks.find(t => t.name.startsWith(j.bone.name + '.')).values
    const at = (j, c, t) => {                                    // the finger in clip c, t seconds in, round and round
      const v = j.track[c], n = v.length / 4, x = t * RATE % n, i = Math.floor(x)
      return q2.fromArray(v, i * 4).slerp(turn.fromArray(v, (i + 1) % n * 4), x - i)
    }
    // The tightest moment of the closing hand is the fist.
    const frames = joints[0].track.Gather.length / 4; let best = 0, most = -1
    for (let i = 0; i < frames; i++) { let sum = 0; for (const j of joints) if (j.f) sum += j.bind.angleTo(q.fromArray(j.track.Gather, i * 4)); if (sum > most) { most = sum; best = i } }
    for (const j of joints) j.fist.fromArray(j.track.Gather, best * 4)

    const palm = arm.getObjectByName('hand_' + l)
    let whim = null, whimT = 0, next = 6 + slot.phaseOffset * 4, t = slot.phaseOffset, first = true
    slot.fingers = {
      joints,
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

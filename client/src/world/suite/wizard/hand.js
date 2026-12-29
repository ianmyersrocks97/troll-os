const SPEC = [
  ['thumb',  -.061, -.005, -.014, [.043, .032, .024], .017],
  ['index',  -.044,  .006, -.073, [.039, .033, .025], .013],
  ['middle', -.013,  .009, -.081, [.046, .037, .027], .014],
  ['ring',    .017,  .007, -.077, [.041, .032, .025], .013],
  ['pinky',   .043,  .001, -.067, [.033, .027, .022], .011],
]
const POSES = {
  palm: [.23, .12, .17, .26, .43],
  wand: [.32, .54, .74, .85, .91],
  hammer: [.48, .79, .84, .86, .90],
  charge: [.56, .43, .25, .74, .87],
  recoil: [.31, .03, .04, .30, .58],
}
const MCP_INDEX = [1, 5, 9, 13, 17]

// Keep the first-person rig in front of world geometry while preserving its own depth order.
const viewmodelDepth = 'gl_Position.z = mix(-gl_Position.w, gl_Position.z, .005);'

function cel(THREE, color, bright = false) {
  return new THREE.ShaderMaterial({
    uniforms: {ink: {value: new THREE.Color(color)}, brightness: {value: bright ? .8 : 0}},
    vertexShader: `varying vec3 n;
      void main() {
        n = normalize(normalMatrix * normal);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
        ${viewmodelDepth}
      }`,
    fragmentShader: `uniform vec3 ink; uniform float brightness; varying vec3 n;
      void main() {
        vec3 normal = normalize(n);
        float sun = dot(normal, normalize(vec3(-.55,.72,.48)));
        float bands = .43 + .29 * smoothstep(-.06,.015,sun) + .28 * smoothstep(.51,.56,sun);
        float rim = pow(1.0 - clamp(normal.z,0.0,1.0), 3.0);
        vec3 shade = ink * (bands + brightness) + vec3(.11,.095,.23) * rim;
        gl_FragColor = vec4(shade,1.);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  })
}

export function createWizardHand(THREE, parent, camera, low, resources) {
  const geometry = shape => (resources.add(shape), shape)
  const material = item => (resources.add(item), item)
  const porcelain = material(cel(THREE, '#bfcaff'))
  const nail = material(cel(THREE, '#e2e9ff'))
  const shell = material(cel(THREE, '#69639f'))
  const leather = material(cel(THREE, '#252746'))
  const copper = material(cel(THREE, '#dba873'))
  const glaze = material(cel(THREE, '#75e8ff', true))
  const pearl = material(cel(THREE, '#d4faff', true))
  const edge = material(new THREE.MeshBasicMaterial({color: '#100a27', side: THREE.BackSide}))
  edge.onBeforeCompile = shader => {
    shader.vertexShader = shader.vertexShader.replace('#include <project_vertex>', '#include <project_vertex>\n' + viewmodelDepth)
  }
  const root = new THREE.Group()
  root.name = 'Wizard · detached viewmodel'
  root.userData.preserveTexture = true
  root.userData.wizardIgnore = true
  parent.add(root)

  const bead = geometry(new THREE.SphereGeometry(1, low ? 8 : 12, low ? 6 : 8))
  const crystal = geometry(new THREE.OctahedronGeometry(1))
  const ring = geometry(new THREE.TorusGeometry(1, .085, 6, low ? 18 : 28))
  const box = geometry(new THREE.BoxGeometry(1, 1, 1, 1, 1, 1))

  function mesh(name, into, shape, mat, x, y, z, sx, sy, sz, outline = 0) {
    const group = new THREE.Group()
    group.name = name
    group.position.set(x, y, z)
    group.userData.preserveTexture = true
    into.add(group)
    const fill = new THREE.Mesh(shape, mat)
    fill.name = name
    fill.userData.preserveTexture = true
    fill.scale.set(sx, sy, sz)
    fill.renderOrder = 7
    group.add(fill)
    if (outline) {
      const silhouette = new THREE.Mesh(shape, edge)
      silhouette.name = name + ' silhouette'
      silhouette.userData.preserveTexture = true
      silhouette.scale.set(sx + outline, sy + outline, sz + outline)
      silhouette.renderOrder = 6
      group.add(silhouette)
    }
    return group
  }

  mesh('Porcelain palm', root, bead, porcelain, 0, 0, -.028, .062, .027, .067, .0035)
  mesh('Indigo wrist mantle', root, bead, leather, 0, -.004, .047, .057, .032, .045, .004)
  mesh('Copper wrist cuff', root, ring, copper, 0, -.004, .072, .057, .033, .032, .002)
  mesh('Cuff light', root, ring, glaze, 0, -.004, .082, .048, .027, .018)
  mesh('Knuckle collar', root, bead, shell, 0, .011, -.066, .054, .016, .023, .002)
  const medallion = mesh('Palm sigil', root, ring, copper, 0, .028, -.026, .019, .019, .019)
  medallion.rotation.x = -Math.PI / 2
  mesh('Palm prism', root, crystal, glaze, 0, .031, -.026, .011, .006, .015)

  // Same negative-Z forward rig and curl convention as the sandbox first-person hands.
  const fingers = SPEC.map(([name, x, y, z, lengths, radius], i) => {
    let joint = new THREE.Group()
    joint.name = name + ' MCP'
    joint.position.set(x, y, z)
    root.add(joint)
    const joints = []
    for (const [j, length] of lengths.entries()) {
      joints.push(joint)
      const r = radius * (1 - j * .12)
      mesh(name + ' phalanx', joint, bead, j ? porcelain : shell, 0, 0, -length * .47, r, r * .85, length * .66, .0024)
      if (j === 0) mesh(name + ' knuckle plate', joint, bead, copper, 0, r * .66, -.006, r * .76, r * .30, .010)
      if (j === 2) mesh(name + ' fingertip plate', joint, bead, nail, 0, r * .63, -length * .63, r * .70, r * .37, length * .37)
      const next = new THREE.Group()
      next.name = j === 2 ? name + ' tip' : name + (j === 0 ? ' PIP' : ' DIP')
      next.position.z = -length
      joint.add(next)
      joint = next
    }
    return {joints, tip: joint, curl: POSES.palm[i]}
  })
  const wand = new THREE.Group(), hammer = new THREE.Group()
  wand.name = 'Astral prism wand'
  hammer.name = 'Runed construction hammer'
  hammer.userData.semanticId = 125
  root.add(wand, hammer)
  wand.position.set(.012, -.030, -.096)
  hammer.position.set(.012, -.032, -.073)
  wand.rotation.set(.37, .58, -.33)
  hammer.rotation.set(.36, .24, -.29)

  const rod = geometry(new THREE.CylinderGeometry(1, .75, 1, 8))
  const shaft = mesh('Wand obsidian shaft', wand, rod, leather, 0, 0, -.058, .011, .22, .011, .002)
  shaft.rotation.x = Math.PI / 2
  for (let i = 0; i < 4; i++) mesh('Wand brass fitting', wand, ring, copper, 0, 0, .045 - .060 * i, .013 - .001 * i, .013 - .001 * i, .014)
  mesh('Wand focus crystal', wand, crystal, glaze, 0, 0, -.196, .022, .019, .043, .002)
  mesh('Wand crystal heart', wand, crystal, pearl, 0, .010, -.195, .009, .010, .022)
  const wandTip = new THREE.Object3D()
  wandTip.position.z = -.230
  wand.add(wandTip)
  const handle = mesh('Hammer wrapped shaft', hammer, rod, leather, 0, 0, -.025, .016, .19, .016, .002)
  handle.rotation.x = Math.PI / 2
  for (let i = 0; i < 5; i++) mesh('Hammer grip binding', hammer, ring, i === 4 ? copper : shell, 0, 0, .054 - .020 * i, .015, .015, .016)
  const head = mesh('Runed construction hammer', hammer, box, shell, 0, 0, -.129, .136, .059, .054, .003)
  head.traverse(o => { o.userData.semanticId = 125 })
  for (const side of [-1, 1]) {
    mesh('Hammer striking face', hammer, box, copper, side * .066, 0, -.129, .020, .066, .065, .002)
    mesh('Hammer face stone', hammer, crystal, glaze, side * .078, 0, -.129, .007, .019, .019)
  }
  mesh('Hammer focus', hammer, crystal, glaze, 0, .031, -.129, .026, .009, .020)
  const hammerTip = new THREE.Object3D()
  hammerTip.position.set(0, .035, -.150)
  hammer.add(hammerTip)

  const worldQ = new THREE.Quaternion(), priorQ = new THREE.Quaternion()
  const relative = new THREE.Quaternion(), poseQ = new THREE.Quaternion()
  const local = new THREE.Vector3(), cameraAt = new THREE.Vector3()
  const velocity = new THREE.Vector3(), step = new THREE.Vector3(), offset = new THREE.Vector3()
  const sway = new THREE.Vector3(), euler = new THREE.Euler(0, 0, 0, 'YXZ')
  const palmForward = new THREE.Vector3(), palmAcross = new THREE.Vector3(), palmNormal = new THREE.Vector3()
  const rawBone = new THREE.Vector3(), direction = new THREE.Vector3(), alongRig = new THREE.Vector3(0, 0, -1)
  const boneEuler = new THREE.Euler(), boneRotation = new THREE.Quaternion()
  const parentRotation = new THREE.Quaternion(), absoluteRotation = new THREE.Quaternion()
  let phase = 0, recoil = 0, first = true, tool = 'palm'

  function difference(out, a, b) {
    return out.set(a.x - b.x, b.y - a.y, b.z - a.z)
  }

  function frameOfPalm(points, scale) {
    difference(palmForward, points[9], points[0]).normalize()
    difference(palmAcross, points[17], points[5])
    palmAcross.addScaledVector(palmForward, -palmAcross.dot(palmForward))
    if (palmAcross.lengthSq() < scale * scale * .015) return false
    palmAcross.normalize()
    palmNormal.crossVectors(palmAcross, palmForward).normalize()
    return true
  }

  function update(dt, {enabled, hand, chosenTool, charging, working}) {
    root.visible = enabled
    if (!enabled) { first = true; return }
    phase += dt
    recoil *= Math.exp(-dt * 9)
    tool = chosenTool
    wand.visible = tool === 'wand'
    hammer.visible = tool === 'hammer'
    camera.getWorldPosition(cameraAt)
    camera.getWorldQuaternion(worldQ)
    if (first) { priorQ.copy(worldQ); sway.set(0, 0, 0); velocity.set(0, 0, 0); first = false }
    else if (dt > 0) priorQ.slerp(worldQ, 1 - Math.exp(-dt * 15))
    euler.setFromQuaternion(relative.copy(worldQ).invert().multiply(priorQ), 'YXZ')
    const yaw = Math.max(-.32, Math.min(.32, euler.y))
    const pitch = Math.max(-.29, Math.min(.29, euler.x))
    const aspect = Math.max(.52, Math.min(2, camera.aspect || 1))
    const trackedX = hand ? Math.max(-.06, Math.min(.06, (hand.wrist.x - .50) * -.17)) : 0
    const trackedY = hand ? Math.max(-.04, Math.min(.035, (.56 - hand.wrist.y) * .16)) : 0
    local.set(.202 * Math.min(1.4, aspect) + yaw * .12 + trackedX + Math.sin(phase * 2.2) * .008,
      -.198 + trackedY - pitch * .11 + Math.cos(phase * 2.5) * .007 + recoil * .047,
      -.59 + recoil * .079 + (working ? -.018 : 0))
    if (!sway.lengthSq()) sway.copy(local)
    else {
      // Closed-form critically damped spring. Stable across both AR and desktop frame rates.
      const omega = 34, decay = Math.exp(-omega * dt)
      offset.subVectors(sway, local)
      step.copy(velocity).addScaledVector(offset, omega)
      sway.copy(local).addScaledVector(offset, decay).addScaledVector(step, dt * decay)
      velocity.addScaledVector(step, -omega * dt).multiplyScalar(decay)
    }
    root.position.copy(sway).applyQuaternion(worldQ).add(cameraAt)
    euler.set(.52 + pitch * .5 + recoil * .47, -.22 + yaw * .85,
      -.19 + (hand?.roll ?? Math.sin(phase * 1.3) * .13) * .54)
    root.quaternion.copy(worldQ).multiply(poseQ.setFromEuler(euler))
    root.scale.setScalar(.9)
    const pose = recoil > .17 ? POSES.recoil : charging ? POSES.charge : POSES[tool]
    const usingJoints = tool === 'palm' && recoil < .17 && hand?.landmarks && frameOfPalm(hand.landmarks, hand.scale)
    const ease = 1 - Math.exp(-dt * 25)
    for (const [i, finger] of fingers.entries()) {
      const live = tool === 'palm' && recoil < .17 ? hand?.curls[i] : undefined
      const goal = live ?? (pose[i] + Math.sin(phase * 2.8 + i * .78) * .055)
      finger.curl += (goal - finger.curl) * ease
      const spread = hand?.spread ?? .25
      const fingerFan = [.02, .90, .05, -.60, -1.30][i] * (.11 + spread * .25)
      parentRotation.identity()
      for (const [joint, bone] of finger.joints.entries()) {
        const fold = joint === 0 ? .9 : joint === 1 ? (i ? 1.36 : .80) : .76
        const fan = joint === 0 ? (i === 0 ? .85 - finger.curl * 1.06 : fingerFan) : 0
        boneRotation.setFromEuler(boneEuler.set(-finger.curl * fold, fan, 0))
        if (usingJoints) {
          const index = MCP_INDEX[i] + joint
          const points = hand.landmarks
          // Project each measured bone into the tracked palm's local frame before retargeting it.
          difference(rawBone, points[index + 1], points[index])
          if (rawBone.lengthSq() > hand.scale * hand.scale * .0016) {
            direction.set(rawBone.dot(palmAcross), rawBone.dot(palmNormal), -rawBone.dot(palmForward)).normalize()
            absoluteRotation.setFromUnitVectors(alongRig, direction)
            boneRotation.copy(parentRotation).invert().multiply(absoluteRotation)
          }
        }
        bone.quaternion.slerp(boneRotation, ease)
        parentRotation.multiply(boneRotation)
      }
    }
    root.updateWorldMatrix(true, true)
  }

  function tips(out, other, forcePalm = false) {
    const two = tool === 'palm' || forcePalm
    ;(two ? fingers[1].tip : tool === 'wand' ? wandTip : hammerTip).getWorldPosition(out)
    ;(two ? fingers[2].tip : tool === 'wand' ? wandTip : hammerTip).getWorldPosition(other)
  }

  const pinchThumb = new THREE.Vector3()
  function pinch(out, tipNumber) {
    fingers[0].tip.getWorldPosition(pinchThumb)
    fingers[tipNumber === 12 ? 2 : 1].tip.getWorldPosition(out)
    return out.lerp(pinchThumb, .5)
  }

  return {root, update, tips, pinch, recoil() { recoil = 1 }}
}

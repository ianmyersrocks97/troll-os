import test from 'node:test'
import assert from 'node:assert/strict'
import {registerHooks} from 'node:module'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'

const city = process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3'
const THREE = await import(pathToFileURL(join(city, 'node_modules/three/build/three.module.js')).href)
const {GLTFLoader} = await import(pathToFileURL(join(city, 'node_modules/three/examples/jsm/loaders/GLTFLoader.js')).href)

const hooks = registerHooks({
  load(url, context, next) {
    if (url.endsWith('.glsl?raw')) {
      return {
        format: 'module',
        shortCircuit: true,
        source: 'export default ' + JSON.stringify(readFileSync(new URL(url), 'utf8')),
      }
    }
    return next(url, context)
  },
})
const {createEffects, RenderMode, modeChanges} = await import('../src/world/suite/effects.js')
hooks.deregister()

const {createDynamicCamera, CAMERA_PERSPECTIVE} = await import('../src/world/sandbox/dynamic-camera.js')
const {createCastCamera} = await import('../src/world/sandbox/cast-camera.js')
const {extractFingerJoints, mapLandmarksToFloatingPose, createHandMotionMapper} = await import('../src/input/handMotionMapper.js')
const {createFirstPersonViewmodel} = await import('../src/world/sandbox/fp-viewmodel.js')
const {createPlayerBody} = await import('../src/world/sandbox/player-body.js')
const {disposeMyr5ShadingCache} = await import('../src/world/sandbox/myr5-shading.js')

function fakeHandLandmarks(curls = [0.1, 0.05, 0.05, 0.85, 0.85], {wristX = 0.35, wristY = 0.5, scale = 0.16} = {}) {
  const lm = Array.from({length: 21}, () => ({x: wristX, y: wristY, z: 0}))
  lm[0] = {x: wristX, y: wristY, z: 0}
  lm[5] = {x: wristX - scale * 0.34, y: wristY - scale * 0.9, z: -0.02}
  lm[9] = {x: wristX, y: wristY - scale, z: -0.02}
  lm[17] = {x: wristX + scale * 0.4, y: wristY - scale * 0.85, z: -0.01}

  // Thumb chain 1..4
  lm[1] = {x: wristX - scale * 0.28, y: wristY - scale * 0.22, z: -0.01}
  lm[2] = {x: wristX - scale * 0.45, y: wristY - scale * 0.46, z: -0.02}
  const tc = curls[0]
  lm[3] = {x: lm[2].x - scale * (0.24 - tc * 0.14), y: lm[2].y - scale * (0.22 - tc * 0.12), z: -0.02 - tc * 0.04}
  lm[4] = {x: lm[3].x - scale * (0.20 - tc * 0.26), y: lm[3].y - scale * (0.18 - tc * 0.22), z: -0.02 - tc * 0.08}

  const bases = [5, 9, 13, 17]
  const xOffs = [-0.34, -0.06, 0.18, 0.40]
  for (let i = 0; i < 4; i++) {
    const c = curls[i + 1]
    const b = bases[i]
    const mcp = {x: wristX + scale * xOffs[i], y: wristY - scale * 0.95, z: -0.02}
    lm[b] = mcp
    const ang1 = c * 1.15
    const ang2 = c * 2.15
    const ang3 = c * 2.85
    lm[b + 1] = {x: mcp.x, y: mcp.y - Math.cos(ang1) * scale * 0.42, z: mcp.z - Math.sin(ang1) * scale * 0.42}
    lm[b + 2] = {x: lm[b + 1].x, y: lm[b + 1].y - Math.cos(ang2) * scale * 0.30, z: lm[b + 1].z - Math.sin(ang2) * scale * 0.30}
    lm[b + 3] = {x: lm[b + 2].x, y: lm[b + 2].y - Math.cos(ang3) * scale * 0.24, z: lm[b + 2].z - Math.sin(ang3) * scale * 0.24}
  }
  return lm
}

test('AAA Realistic filter & Depth of Field pipeline configure, chain cleanly, honor reduced motion, and release targets', () => {
  assert.equal(RenderMode.AAA_REALISTIC, 'realistic')
  const normalized = modeChanges({mode: 'realistic'}, 'standard')
  assert.equal(normalized.mode, 'realistic')
  assert.equal(normalized.realistic, true)
  assert.equal(normalized.paper, false)

  const live = new Set()
  const drawnPasses = []
  let lastUniforms = null
  const canvas = new EventTarget()
  const lib = {
    ...THREE,
    WebGLRenderTarget: class extends THREE.WebGLRenderTarget {
      constructor(...args) {
        super(...args)
        this.addEventListener('dispose', () => live.delete(this))
      }
    },
  }
  const renderer = {
    domElement: canvas,
    autoClear: false,
    rt: null,
    getRenderTarget() { return this.rt },
    setRenderTarget(t) { this.rt = t; if (t) live.add(t) },
    getScissorTest() { return false },
    getClearAlpha() { return 1 },
    getClearColor(c) { return c.set(0x101010) },
    setClearColor() {}, getViewport() {}, setViewport() {}, getScissor() {}, setScissor() {}, setScissorTest() {}, clear() {},
    render(scene) {
      const m = scene.children[0]?.material
      if (m) {
        drawnPasses.push(m.name)
        if (m.uniforms) lastUniforms = m.uniforms
      }
    },
  }

  const fx = createEffects(lib, renderer, {lean: false})
  const source = new THREE.Texture(), depth = new THREE.Texture()
  const cam = new THREE.PerspectiveCamera(72, 16 / 9, 0.08, 700)
  cam.position.set(0, 5, 10)
  cam.updateMatrixWorld()
  const args = {
    world: new THREE.Scene(),
    camera: cam,
    color: source,
    depth,
    structure: {textures: [source, {}, depth, {}]},
    width: 1280,
    height: 720,
    print() {},
  }

  // Switching to AAA Realistic activates realistic + default DoF pass
  fx.configure({mode: 'realistic', aaaShadows: 0.9, aaaReflections: 0.85, aaaAtmosphere: 0.8, motionBlur: 0.65})
  assert.equal(fx.mode, 'realistic')
  assert.equal(fx.active, true)
  assert.ok(fx.status.dofStrength > 0.3, 'AAA Realistic enables subtle DoF by default')

  fx.apply(args)
  assert.deepEqual(drawnPasses, ['realistic', 'dof'])
  assert.equal(lastUniforms.hasPrevMatrix.value, true, 'stores previous ViewProj for next frame velocity motion blur')
  assert.equal(lastUniforms.aaaShadows.value, 0.9)
  assert.equal(lastUniforms.aaaReflections.value, 0.85)
  assert.equal(lastUniforms.aaaAtmosphere.value, 0.8)

  // Reduced motion zeroes effective motion blur while keeping stored slider setting
  fx.setFrameHints({focusDistance: 18.5, isNight: true, reduced: true})
  drawnPasses.length = 0
  fx.apply(args)
  assert.equal(lastUniforms.motionBlur.value, 0)
  assert.equal(lastUniforms.aaaNight.value, 1)
  assert.ok(lastUniforms.dofResolvedFocus.value > 11, 'auto-focus tracks live action focusDistance')

  // Depth of Field slider works even in Standard mode and releases targets when set back to 0
  fx.configure({mode: 'standard', dofStrength: 0.72, dofAutoFocus: false, dofFocus: 14, dofRange: 9})
  assert.equal(fx.active, true)
  assert.equal(fx.status.dofStrength, 0.72)
  assert.equal(fx.status.dofFocus, 14)
  assert.equal(fx.status.dofAutoFocus, false)
  drawnPasses.length = 0
  fx.apply(args)
  assert.deepEqual(drawnPasses, ['dof'])

  fx.configure({dofStrength: 0})
  assert.equal(fx.active, false)
  assert.equal(live.size, 0, 'all stage targets freed when DoF and modes are off')

  // WebGL context loss resets previous matrix and disposes cleanly
  fx.configure({mode: 'realistic', dofStrength: 0.4})
  fx.apply(args)
  canvas.dispatchEvent(new Event('webglcontextlost'))
  assert.equal(lastUniforms.hasPrevMatrix.value, false)
  assert.equal(live.size, 0)

  fx.dispose()
})

test('Dynamic camera supports First & Third Person, centers active action, pulls out farther during combat, and respects walls', () => {
  const cam = createDynamicCamera({initialPerspective: CAMERA_PERSPECTIVE.FIRST, pullback: 1.2, dynamicFraming: true})
  const eye = {x: 0, y: 5.6, z: 0}
  const forward = {x: 0, y: 0, z: -1}

  // Starts in First Person
  const fp = cam.step(0.016, {eye, forward})
  assert.equal(fp.perspective, 'first')
  assert.equal(fp.showBody, false)
  assert.equal(fp.showFpHands, true)

  // Switch to Third Person and step until settled
  cam.togglePerspective()
  assert.equal(cam.perspective, 'third')
  let tpCalm = null
  for (let i = 0; i < 90; i++) tpCalm = cam.step(1 / 60, {eye, forward})
  assert.equal(tpCalm.showBody, true)
  assert.equal(tpCalm.showFpHands, false)
  assert.ok(tpCalm.pullbackDistance > 5.5, `Third person should pull back generously, got ${tpCalm.pullbackDistance}`)

  // Trigger combat with off-axis enemy & spell burst -> pulls out MUCH farther & centers action!
  const enemy = {x: 6, y: 4.5, z: -14, arch: {height: 2.5}}
  cam.noteAction({x: 6, y: 5, z: -14}, {intensity: 1.2, duration: 2.5})
  let tpAction = null
  for (let i = 0; i < 60; i++) {
    tpAction = cam.step(1 / 60, {eye, forward, target: enemy, enemies: [enemy], inCombat: true, casting: true, punching: true})
  }
  assert.ok(tpAction.pullbackDistance > tpCalm.pullbackDistance + 2.5,
    `Action pullback (${tpAction.pullbackDistance.toFixed(2)}) must pull out farther than calm (${tpCalm.pullbackDistance.toFixed(2)})`)
  assert.ok(tpAction.to.x > 1.2, `Center-frame aim must shift toward off-axis action (to.x=${tpAction.to.x.toFixed(2)})`)
  assert.ok(tpAction.fov > tpCalm.fov, 'Dynamic FOV widens during intense action')
  assert.ok(tpAction.focusDistance > 4 && tpAction.focusDistance < 40)

  // Wall collision shortens the boom arm cleanly
  const walled = createDynamicCamera({clear: () => 0.35, initialPerspective: CAMERA_PERSPECTIVE.THIRD})
  let wStep = null
  for (let i = 0; i < 45; i++) wStep = walled.step(1 / 60, {eye, forward})
  assert.ok(wStep.pullbackDistance < 3.2, `Boom must shorten before wall, got ${wStep.pullbackDistance}`)

  // Cast camera pullbackScale > 1 pulls shoulder cast farther and frames cast point
  const wideCast = createCastCamera({pullbackScale: 1.6})
  wideCast.cast(3, {at: {x: 8, y: 4, z: -18}})
  let cs = null
  for (let i = 0; i < 30; i++) cs = wideCast.step(1 / 60, eye, forward)
  assert.ok(cs.pos.z > 3.8, `Wide cast pullback should exceed default 2.5m, got ${cs.pos.z}`)
  assert.ok(cs.to.x > 1.5, 'Wide cast frames the cast action center')
})

test('Floating hands stay completely disconnected (zero forearms in 1P & 3P) and map MediaPipe + 6-DoF motion control cleanly', async () => {
  const vm = createFirstPersonViewmodel({THREE})
  assert.equal(vm.floating, true)

  // Verify no forearm cylinder is visible before wearing GLB
  for (const side of ['left', 'right']) {
    const slot = vm.slots[side]
    assert.equal(slot.rig.forearm.visible, false, `${side} forearm must remain hidden/disconnected`)
    assert.equal(slot.rig.root.userData.floatingHand, true)
    assert.equal(slot.rig.root.userData.disconnected, true)
  }

  // Wear real GLB hands and confirm forearm sleeve stays hidden!
  const b = readFileSync(new URL('../../scaffold/interface/genesis/arena/bodies/player-hands.glb', import.meta.url))
  const gltf = await new GLTFLoader().parseAsync(b.buffer.slice(b.byteOffset, b.byteOffset + b.length), '')
  vm.wear(gltf)
  for (const side of ['left', 'right']) {
    assert.equal(vm.slots[side].rig.forearm.visible, false, `${side} sleeve must stay hidden after wear()`)
  }

  // MediaPipe 21-landmark motion mapping extracts finger curls & drives floating hand pose
  const lmOpen = fakeHandLandmarks([0.05, 0.05, 0.05, 0.05, 0.05], {wristX: 0.25, wristY: 0.42, scale: 0.18})
  const lmFist = fakeHandLandmarks([0.85, 0.90, 0.90, 0.90, 0.90], {wristX: 0.72, wristY: 0.36, scale: 0.19})
  const jOpen = extractFingerJoints(lmOpen)
  const jFist = extractFingerJoints(lmFist)
  assert.ok(jFist.grip > jOpen.grip + 0.3, `Fist grip (${jFist.grip}) should exceed open palm (${jOpen.grip})`)

  const mapped = mapLandmarksToFloatingPose(THREE, 'right', lmOpen)
  assert.ok(mapped && mapped.fingerCurls.length === 5 && mapped.fingerJoints.length === 5)

  // Feed live MediaPipe landmarks + external 6-DoF pose stream into viewmodel
  for (let i = 0; i < 20; i++) {
    const ts = 1000 + i * 16
    vm.setMotionLandmarks({left: lmOpen}, ts)
    vm.setExternalHandPose('right', {
      position: {x: 0.28, y: 0.05, z: -0.45},
      quaternion: {x: 0, y: 0, z: 0, w: 1},
      fingerCurls: [0.2, 0.9, 0.9, 0.9, 0.9],
      confidence: 1,
    }, ts)
    vm.update(1 / 60, {motionNow: ts})
  }

  const state = vm.getFloatingState()
  assert.equal(state.floating, true)
  assert.equal(state.left.motionActive, true)
  assert.equal(state.right.motionActive, true)
  assert.ok(Math.abs(state.right.position.x - 0.28) < 0.05, 'Right floating hand tracks external 6-DoF X position')
  assert.ok(Math.abs(state.right.position.y - 0.05) < 0.05, 'Right floating hand tracks external 6-DoF Y position')

  // Verify Third-Person player-body mirrors floating disconnected world hands!
  const scene = new THREE.Scene()
  const body = createPlayerBody({THREE, scene, lean: true})
  assert.equal(body.loaded, true)
  body.show(true, {x: 10, y: 4, z: 12}, 0.5, 1 / 60, {walkSpeed: 2, handState: state})
  assert.equal(body.shown, true)
  assert.equal(body.floatingHands.left.root.userData.floatingHand, true)
  assert.equal(body.floatingHands.right.root.userData.disconnected, true)
  assert.ok(Math.abs(body.floatingHands.right.root.position.x - state.right.position.x * 1.95) < 0.02)

  // Stale tracking decays smoothly back to procedural floating sway
  for (let i = 0; i < 60; i++) vm.update(1 / 60, {motionNow: 3000 + i * 16})
  const after = vm.getFloatingState()
  assert.equal(after.right.motionActive, false)

  // Direct standalone mapper check
  const mapper = createHandMotionMapper(THREE)
  mapper.setLandmarks({right: lmFist}, 100)
  mapper.update(0.05, 110)
  assert.equal(mapper.snapshot().right.active, true)

  body.dispose()
  vm.dispose()
  disposeMyr5ShadingCache()
})

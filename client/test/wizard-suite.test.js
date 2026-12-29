import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {readFile} from 'node:fs/promises'
import {dirname, resolve} from 'node:path'
import test from 'node:test'
import {pathToFileURL} from 'node:url'

import {cloudAtlas, cloudHull} from '../src/world/suite/cloud-layout.js'
import {createWizard} from '../src/world/suite/wizard/index.js'
import {readWizardHand} from '../src/world/suite/wizard/gestures.js'
import {createWizardTargets} from '../src/world/suite/wizard/targets.js'

const city = process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3'
const threeFile = resolve(city, 'node_modules/three/build/three.module.js')
const THREE = await import(pathToFileURL(threeFile).href)

test('cloud LOD shares a curved hull with baked optical thickness, occlusion and front profile', () => {
  for (const lean of [false, true]) {
    const {texture} = cloudAtlas(THREE, lean)
    const hull = cloudHull(THREE, lean, texture)
    try {
      const {color,position} = hull.attributes
      assert.equal(position.count,lean ? 9 : 35)
      assert.equal(color.count,position.count)
      assert.equal(color.normalized,true)
      assert.ok(color.array instanceof Uint8Array)
      const center = (position.count - 1) / 2
      assert.ok(color.getX(center) > .5 && color.getY(center) > .05 && color.getZ(center) > .25)
      assert.ok(position.getZ(center) > .37)
      assert.ok(position.getZ(0) < .005 && color.getX(0) === 0)
    } finally {
      hull.dispose()
      texture.dispose()
    }
  }
})

const open = [
  [0, 0, 0],
  [-.32, -.32, -.02], [-.53, -.56, -.04], [-.78, -.71, -.055], [-1.02, -.81, -.05],
  [-.34, -.89, .025], [-.45, -1.37, .02], [-.50, -1.67, .014], [-.53, -1.91, .01],
  [-.02, -1, 0], [-.05, -1.51, -.02], [-.06, -1.83, -.036], [-.064, -2.07, -.05],
  [.28, -.96, .045], [.31, -1.42, .01], [.33, -1.72, -.018], [.35, -1.91, -.04],
  [.54, -.82, .08], [.64, -1.18, .06], [.71, -1.43, .028], [.75, -1.60, .02],
]
const foldedPinky = [[.61, -1.03, -.24], [.58, -.88, -.39], [.52, -.63, -.29]]
const tuckedThumb = [[-.08, -.62, -.3], [.12, -.66, -.31]]
const pinchedMiddle = [[-.04, -1.34, -.29], [-.19, -1.32, -.56], [-.38, -1.12, -.57]]
const pinchedIndex = [[-.49, -1.23, -.23], [-.44, -1.17, -.46], [-.40, -.96, -.44]]

// Anatomical MediaPipe-order sequences, with camera translation, scale and Z on every joint.
function pose(kind = 'open', {scale = .14, offset = 0, alpha = 1, middle = false} = {}) {
  const positions = open.map(p => [...p])
  function change(start, replacement) {
    for (const [i, end] of replacement.entries()) {
      const begin = open[i + start]
      positions[i + start] = begin.map((n, j) => n + (end[j] - n) * alpha)
    }
  }
  if (kind === 'summon') {
    change(3, tuckedThumb)
    change(18, foldedPinky)
  } else if (kind === 'pinch') {
    change(middle ? 10 : 6, middle ? pinchedMiddle : pinchedIndex)
    change(3, middle ? [[-.46, -.90, -.40], [-.37, -1.10, -.57]] : [[-.53, -.76, -.33], [-.39, -.95, -.43]])
  }
  return positions.map(([x, y, z]) => ({x: .51 + x * scale + offset, y: .66 + y * scale, z: z * scale}))
}

function fixture(quality = 'high') {
  const scene = new THREE.Scene()
  const camera = new THREE.PerspectiveCamera(55, 1.5, .08, 100)
  const floor = new THREE.Mesh(new THREE.BoxGeometry(30, 1, 30), new THREE.MeshStandardMaterial())
  floor.name = 'Ground'
  floor.position.y = -.5
  const wall = new THREE.Mesh(new THREE.BoxGeometry(12, 4, .35), new THREE.MeshStandardMaterial())
  wall.position.set(0, 2, -7)
  scene.add(floor, wall)
  camera.position.set(0, 1.65, 3)
  camera.lookAt(0, 1.65, -7)
  const impacts = [], messages = []
  const wizard = createWizard({THREE, scene, camera, quality, onImpact: p => impacts.push(p), onChange: p => messages.push(p)})
  return {scene, camera, floor, wall, wizard, impacts, messages}
}

function step(wizard, frames = 1, duration = .016) {
  for (let i = 0; i < frames; i++) wizard.update(duration)
}

test('Three r187 desktop hand, GPU ribbons, grid previews, all pieces and reversible edit history', () => {
  const {scene, camera, wall, wizard, impacts} = fixture()
  assert.equal(THREE.REVISION, '187')
  const root = scene.getObjectByName('Wizard suite')
  const hand = root.children.find(entry => entry.name.includes('viewmodel'))
  assert.equal(hand.visible, false)
  assert.equal(wizard.place(), false)

  wizard.setEnabled({build: true})
  camera.lookAt(0, 0, 1)
  const pieces = ['stairs', 'chair', 'table', 'wall']
  for (const [i, piece] of pieces.entries()) {
    assert.equal(wizard.setPiece(piece), true)
    camera.lookAt((i - 1.5) * 1.7, 0, 1)
    step(wizard, 16)
    const ghost = scene.getObjectByName('Wizard placement ghost · ' + piece)
    assert.equal(ghost.visible, true)
    assert.equal(ghost.userData.wizardIgnore, true)
    assert.equal(scene.getObjectByName('Wizard construction grid').visible, true)
    assert.equal(wizard.place(), true)
    assert.equal(wizard.place(), false)
    const built = scene.getObjectByName('Wizard construction · ' + piece)
    assert.ok(built.children.length >= 10)
    assert.equal(built.position.x * 4, Math.round(built.position.x * 4))
    assert.equal(built.position.z * 4, Math.round(built.position.z * 4))
    if (piece === 'stairs') {
      assert.equal(built.children.filter(mesh => mesh.geometry.type === 'ExtrudeGeometry').length, 13)
      assert.equal(built.children.filter(mesh => mesh.geometry.type === 'TubeGeometry').length, 2)
    }
    assert.ok(built.children.some(mesh => mesh.userData.semanticId > 0))
  }
  assert.equal(impacts.length, 4)
  assert.equal(wizard.getState().placements, 4)
  assert.equal(wizard.setTool('wand'), true)
  step(wizard)
  assert.equal(scene.getObjectByName('Astral prism wand').visible, true)
  assert.equal(wizard.setTool('hammer'), true)
  assert.equal(scene.getObjectByName('Astral prism wand').visible, false)
  assert.equal(scene.getObjectByName('Runed construction hammer').visible, true)
  assert.ok(hand.visible)
  assert.equal(hand.userData.preserveTexture, true)
  assert.equal(wizard.setTool('__proto__'), false)
  const streams = root.getObjectByName('Wizard visual effects').children.filter(node => node.name.includes('energy ribbon'))
  assert.equal(streams.length, 5)
  for (const strand of streams) {
    assert.ok(strand.visible && strand.geometry.index.count > 50)
    assert.equal(strand.material.blending, THREE.AdditiveBlending)
    assert.equal(strand.material.depthWrite, false)
    assert.match(strand.material.fragmentShader, /vUV\.x.+clock/)
    assert.ok(strand.geometry.attributes.position.array.some(n => n !== 0))
  }
  const thread = streams[0]
  const clock = thread.material.uniforms.clock.value
  const originalPose = hand.position.clone()
  camera.position.x += .7
  wizard.update(0)
  assert.equal(thread.material.uniforms.clock.value, clock)
  assert.deepEqual(hand.position.toArray(), originalPose.toArray())
  wizard.update(.05)
  assert.ok(hand.position.distanceTo(originalPose) > .5)

  for (const _ of pieces) assert.equal(wizard.undo(), true)
  assert.equal(wizard.getState().placements, 0)
  assert.equal(wizard.undo(), false)
  assert.ok(scene.children.includes(wall))
  wizard.dispose()
})

test('Instance selection freezes the exact hit, keeps source attributes, and restores the prior finish', () => {
  const {scene, camera, wall, wizard} = fixture('low')
  wall.removeFromParent()
  const geometry = new THREE.BoxGeometry()
  geometry.setAttribute('aKind', new THREE.InstancedBufferAttribute(new Float32Array([3, 7, 9]), 1))
  const material = new THREE.MeshStandardMaterial({color: 'red'})
  const blocks = new THREE.InstancedMesh(geometry, material, 3)
  const matrix = new THREE.Matrix4()
  blocks.setMatrixAt(0, matrix.makeTranslation(-.5, 1.5, -2.5))
  blocks.setMatrixAt(1, matrix.makeTranslation(.5, 1.5, -2.5))
  blocks.setMatrixAt(2, matrix.makeTranslation(1.5, 1.5, -2.5))
  blocks.instanceMatrix.needsUpdate = true
  scene.add(blocks)
  const kindBefore = blocks.geometry.getAttribute('aKind').array.slice()
  const matrixBefore = blocks.instanceMatrix.array.slice()
  wizard.setEnabled({build: true, spells: true})
  camera.lookAt(.50, 1.52, -2.5)
  const target = wizard.selectSurface()
  assert.equal(target.instanceId, 1)
  assert.ok(target.position.distanceTo(new THREE.Vector3(.5, 1.5, -2)) < .024)
  assert.deepEqual(target.normal.toArray(), [0, 0, 1])

  camera.lookAt(1.52, 1.60, -2.5)
  step(wizard, 5)
  assert.equal(wizard.restyle('stone'), true)
  const stone = scene.getObjectByName('Wizard surface finish · stone')
  const box = new THREE.Box3().setFromObject(stone)
  assert.ok(box.min.x >= 0 && box.max.x <= 1)
  assert.ok(box.min.y >= 1 && box.max.y <= 2)
  assert.ok(stone.children.filter(child => child.userData.semanticId === 9).length >= 6)
  assert.equal(blocks.material, material)
  assert.equal(blocks.geometry, geometry)
  assert.deepEqual(blocks.instanceMatrix.array, matrixBefore)
  assert.deepEqual(blocks.geometry.getAttribute('aKind').array, kindBefore)

  camera.lookAt(.5, 1.52, -2.5)
  for (const value of ['truss', 'timber', 'plaster']) {
    assert.equal(wizard.selectSurface().instanceId, 1)
    assert.equal(wizard.restyle(value), true)
    assert.ok(scene.getObjectByName('Wizard surface finish · ' + value))
    assert.equal(wizard.getState().finishes, 1)
  }
  for (const value of ['timber', 'truss', 'stone']) {
    assert.equal(wizard.undo(), true)
    assert.ok(scene.getObjectByName('Wizard surface finish · ' + value))
  }
  assert.equal(wizard.undo(), true)
  assert.equal(wizard.getState().finishes, 0)
  assert.equal(stone.parent, null)
  assert.ok(wizard.selectSurface())
  assert.ok(wizard.cancelSurface())
  assert.equal(wizard.restyle('stone'), false)
  assert.ok(wizard.selectSurface())
  wizard.setPiece('wall')
  wizard.cancelSurface()
  assert.equal(wizard.place(), true)
  const wallPiece = scene.getObjectByName('Wizard construction · wall')
  assert.ok(Math.abs(wallPiece.position.z + 2 - .157) < .001)
  assert.equal(wizard.setEnabled({build: false}), undefined)
  assert.equal(wizard.getState().spells, true)
  assert.ok(wallPiece.parent)
  wizard.dispose()
  assert.deepEqual(blocks.instanceMatrix.array, matrixBefore)
  assert.equal(scene.getObjectByName('Wizard suite'), undefined)
})

test('Transform-aware instance fallback, invisible helper exclusions and unit-box lookup refresh', () => {
  const {scene, camera, floor, wall, wizard} = fixture()
  floor.removeFromParent()
  wall.removeFromParent()
  const geo = new THREE.BoxGeometry()
  geo.setAttribute('aKind', new THREE.InstancedBufferAttribute(new Float32Array([4, 5]), 1))
  const batch = new THREE.InstancedMesh(geo, new THREE.MeshStandardMaterial(), 2)
  const transform = new THREE.Matrix4()
  batch.setMatrixAt(0, transform.makeTranslation(.5, 1.5, -.5))
  batch.setMatrixAt(1, transform.makeTranslation(.5, 1.5, -2.5))
  scene.add(batch)
  const targets = createWizardTargets(THREE, scene, camera, false)
  const a = new THREE.Vector3(.5, 1.4, 2), dir = new THREE.Vector3(0, 0, -1)
  assert.equal(targets.trace(a, dir, 10).instanceId, 0)
  batch.setMatrixAt(0, transform.makeTranslation(2.5, 1.5, -.5))
  batch.instanceMatrix.needsUpdate = true
  assert.equal(targets.trace(a, dir, 10).instanceId, 1)
  batch.setMatrixAt(1, transform.makeRotationY(Math.PI / 5).setPosition(.5, 1.5, -1.5))
  batch.instanceMatrix.needsUpdate = true
  if (batch.boundingSphere) batch.computeBoundingSphere()
  const angled = targets.trace(a, dir, 10)
  assert.equal(angled.instanceId, 1)
  assert.ok(Math.abs(angled.normal.x) > .3)
  batch.visible = false
  assert.equal(targets.trace(a, dir, 10), null)
  wizard.dispose()
})

test('Camera-free controls launch swept boulders and bolts, hit cooldowns, stop spells independently and release resources', () => {
  const {scene, camera, wizard, impacts} = fixture('low')
  const root = scene.getObjectByName('Wizard suite')
  assert.equal(wizard.summon(), false)
  assert.equal(wizard.charge(), false)
  wizard.setEnabled({build: true, spells: true})
  assert.equal(wizard.summon(), true)
  assert.equal(wizard.summon(), false)
  assert.equal(wizard.getState().rocks, 3)
  const ground = scene.getObjectByName('Wizard ground fracture')
  assert.equal(ground.visible, true)
  assert.equal(wizard.charge(), true)
  assert.equal(wizard.charge(), false)
  step(wizard, 10)
  const orb = scene.getObjectByName('Wizard charged pinch orb')
  assert.equal(orb.visible, true)
  assert.ok(orb.position.distanceTo(camera.position) < .9)
  assert.equal(wizard.flick(), true)
  assert.equal(wizard.flick(), false)
  assert.equal(wizard.getState().rocks, 2)
  step(wizard, 15, .08)
  assert.equal(wizard.getState().projectiles, 0)
  assert.equal(impacts.length, 1)
  assert.ok(Math.abs(impacts[0].z + 6.825) < .03)

  wizard.setEnabled({spells: false})
  assert.equal(wizard.getState().rocks, 0)
  assert.equal(wizard.getState().build, true)
  assert.equal(orb.visible, false)
  assert.equal(ground.visible, false)
  wizard.setEnabled({spells: true})
  assert.equal(wizard.charge(), true)
  step(wizard)
  assert.equal(wizard.flick(), true)
  step(wizard, 9, .07)
  assert.equal(impacts.length, 2)
  const disposed = new Set()
  root.traverse(node => {
    if (node.geometry) node.geometry.addEventListener('dispose', () => disposed.add(node.geometry))
    if (node.material) node.material.addEventListener('dispose', () => disposed.add(node.material))
  })
  wizard.dispose()
  wizard.dispose()
  assert.ok(disposed.size > 20)
  assert.equal(wizard.getState().disposed, true)
  assert.equal(root.parent, null)
})

test('Both toggles off hide all wizard geometry and active effects while retaining undo and owned GPU resources', () => {
  const {scene, camera, wizard} = fixture()
  const root = scene.getObjectByName('Wizard suite')
  const floorTarget = new THREE.Vector3(0, 0, .5)
  camera.lookAt(floorTarget)
  wizard.setEnabled({build: true, spells: true})
  wizard.setPiece('table')
  step(wizard, 2)
  assert.equal(wizard.place(), true)
  assert.equal(wizard.summon(), true)
  assert.equal(wizard.charge(), true)
  step(wizard, 4)
  assert.equal(wizard.flick(), true)
  step(wizard, 2)
  assert.ok(root.getObjectByName('Wizard spark pool').visible)
  const changes = [];
  function gpuResources() {
    const current = new Set()
    root.traverse(o => {
      if (o.geometry) current.add(o.geometry)
      if (o.material) current.add(o.material)
    })
    return current
  }
  const original = gpuResources()
  for (const item of original) item.addEventListener('dispose', () => changes.push(item.id))
  const main = scene.children.filter(child => child !== root)
  for (let i = 0; i < 4; i++) {
    wizard.setEnabled({build: false, spells: false})
    assert.equal(root.visible, false)
    assert.equal(root.getObjectByName('Wizard spark pool').visible, false)
    assert.equal(root.getObjectByName('Wizard impact wave').visible, false)
    assert.equal(root.getObjectByName('Wizard ground fracture').visible, false)
    assert.equal(root.getObjectByName('Wizard charged pinch orb').visible, false)
    assert.equal(wizard.getState().projectiles, 0)
    assert.equal(wizard.getState().undoCount, 1)
    assert.deepEqual(scene.children.filter(child => child !== root), main)
    wizard.setEnabled({build: true, spells: true})
    step(wizard, 2)
    assert.equal(root.visible, true)
    assert.equal(root.getObjectByName('Wizard construction · table').visible, true)
    assert.deepEqual(gpuResources(), original)
  }
  assert.deepEqual(changes, [])
  assert.equal(wizard.undo(), true)
  assert.equal(wizard.getState().undoCount, 0)
  wizard.dispose()
})

test('Tracking retargets individual bones even when their aggregate curl is unchanged', () => {
  const {scene, wizard} = fixture()
  const initial = pose()
  const shifted = initial.map(point => ({...point}))
  shifted[7].x += .034
  shifted[7].z -= .053
  assert.deepEqual(readWizardHand(initial).curls, readWizardHand(shifted).curls)
  wizard.setEnabled({build: true})
  const rig = scene.getObjectByName('Wizard suite').children.find(o => o.name.includes('viewmodel'))
  const distalJoint = rig.getObjectByName('index DIP')
  const secondFinger = rig.getObjectByName('middle DIP')
  function settle(sample, start) {
    for (let i = 0; i < 14; i++) {
      wizard.landmarks(sample, start + i * 16)
      step(wizard)
    }
  }
  settle(initial, 0)
  const indexBefore = distalJoint.quaternion.clone()
  const middleBefore = secondFinger.quaternion.clone()
  settle(shifted, 250)
  assert.ok(distalJoint.quaternion.angleTo(indexBefore) > .50)
  assert.ok(secondFinger.quaternion.angleTo(middleBefore) < .02)
  wizard.landmarks(null, 500)
  step(wizard, 14)
  assert.ok(distalJoint.quaternion.angleTo(indexBefore) < 1.2)
  wizard.dispose()
})

test('21-point MediaPipe frames distinguish held three-finger summon and index or middle pinch, flick only on a release pulse', () => {
  const {wizard, messages} = fixture()
  wizard.setEnabled({spells: true})
  assert.equal(readWizardHand(pose('summon', {scale: .065})).summon, true)
  assert.equal(readWizardHand(pose('summon', {scale: .21})).summon, true)
  assert.equal(readWizardHand(pose('open')).summon, false)
  assert.ok(readWizardHand(pose('pinch', {scale: .08})).pinch < .23)
  assert.equal(readWizardHand(pose('pinch', {middle: true})).pinchTip, 12)
  assert.equal(readWizardHand(pose('pinch')).pinchTip, 8)
  let now = 0
  function send(sample, frames, spacing = 30) {
    for (let i = 0; i < frames; i++) {
      now += spacing
      wizard.landmarks(sample, now)
      wizard.update(spacing / 1000)
    }
  }
  send(pose('summon'), 4)
  assert.equal(wizard.getState().rocks, 0)
  send(pose('summon'), 5)
  assert.equal(wizard.getState().rocks, 5)
  send(pose('summon'), 40)
  assert.equal(messages.filter(text => text === 'Boulders summoned').length, 1)
  send(pose('open'), 5)
  send(pose('summon'), 7)
  assert.equal(messages.filter(text => text === 'Boulders summoned').length, 2)
  send(pose('pinch', {middle: true}), 7)
  assert.equal(wizard.getState().charging, true)

  for (let i = 1; i <= 12; i++) send(pose('pinch', {middle: true, alpha: 1 - i / 12}), 1, 47)
  assert.equal(wizard.getState().projectiles, 0)
  assert.equal(wizard.getState().charging, true)
  wizard.landmarks(null, now + 10)
  assert.equal(wizard.getState().tracking, false)
  assert.equal(wizard.getState().charging, false)
  send(pose('pinch', {middle: true}), 7)
  assert.equal(wizard.getState().charging, true)
  send(pose('open', {offset: .075}), 1, 26)
  assert.equal(wizard.getState().charging, false)
  assert.equal(wizard.getState().projectiles, 1)
  send(pose('open'), 3)
  assert.equal(wizard.getState().projectiles, 1)
  step(wizard, 4, .09)
  assert.equal(wizard.getState().tracking, false)
  wizard.dispose()
})

test('Missing, malformed, repeated and gapped landmark samples cannot complete held gestures', () => {
  const {wizard} = fixture()
  wizard.setEnabled({spells: true})
  const invalid = [null, {}, [], pose('pinch').slice(0, 20), [...pose('pinch'), null]]
  for (const field of ['x', 'y', 'z']) {
    const points = pose('pinch')
    points[19][field] = Infinity
    invalid.push(points)
  }
  invalid.push(Array.from({length: 21}, () => ({x: .45, y: .66, z: 0})))
  for (const points of invalid) assert.equal(wizard.landmarks(points, 150), false)
  assert.equal(wizard.landmarks(pose('pinch'), NaN), false)
  for (const t of [150, 151, 150, 151, 650, 665, 900, 930]) wizard.landmarks(pose('pinch'), t)
  assert.equal(wizard.getState().charging, false)
  assert.equal(wizard.charge(), true)
  wizard.landmarks(null, 940)
  assert.equal(wizard.getState().charging, true)
  wizard.setEnabled({spells: false})
  assert.equal(wizard.getState().charging, false)
  wizard.dispose()
})

test('Wizard shaders compile and render an active handheld tool, restyled wall and orbiting rocks in offline Chromium', {
  skip: process.env.WIZARD_WEBGL !== '1',
}, async t => {
  const require = createRequire(resolve(city, 'package.json'))
  const browser = await require('playwright').chromium.launch({
    channel: 'chrome', args: ['--disable-background-networking', '--disable-extensions', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  })
  t.after(() => browser.close())
  const context = await browser.newContext({offline: true, serviceWorkers: 'block'})
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', item => { if (item.type() === 'error') errors.push(item.text()) })
  const source = resolve(import.meta.dirname, '../src')
  const entry = `
    import * as THREE from '/three/three.module.js';
    import {createWizard} from '/src/world/suite/wizard/index.js';
    globalThis.wizardGpu = () => {
      const renderer = new THREE.WebGLRenderer({preserveDrawingBuffer:true, antialias:true});
      renderer.setSize(640, 400);
      const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(55, 1.6, .08, 100);
      scene.background = new THREE.Color('#191d39');
      scene.add(new THREE.HemisphereLight('#c3dfff','#51445f',2.1));
      const floor = new THREE.Mesh(new THREE.BoxGeometry(18, .2, 18), new THREE.MeshStandardMaterial({color:'#455572'}));
      floor.position.y = -.1;
      const wall = new THREE.Mesh(new THREE.BoxGeometry(6, 3, .2), new THREE.MeshStandardMaterial({color:'#426848'}));
      wall.position.set(0,1.5,-4);
      scene.add(floor,wall);
      camera.position.set(0,1.7,3);
      camera.lookAt(0,1.3,-4);
      const gl = renderer.getContext();
      const draw = () => {
        renderer.render(scene,camera);
        const pixels = new Uint8Array(640*400*4);
        gl.readPixels(0,0,640,400,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
        return pixels;
      };
      const original=draw();
      const wizard = createWizard({THREE,scene,camera});
      wizard.setEnabled({build:true,spells:true});
      wizard.setTool('hammer');
      wizard.selectSurface();
      wizard.restyle('stone');
      wizard.summon();
      // Construction ribbons yield to the pinch orb while charging. Warm both modes
      // before comparing allocations across toggles.
      wizard.update(.016);
      draw();
      const ribbon = scene.getObjectByName('Wizard energy ribbon 0');
      const ribbonBeforeCharge = ribbon.visible;
      wizard.charge();
      for(let i=0; i<38; i++) wizard.update(.016);
      const pixels=draw();
      let lit = 0;
      for(let i=0; i<pixels.length; i+=4) if(pixels[i+2]>180 && pixels[i+2]>pixels[i]) lit++;
      const result = {lit, ribbonBeforeCharge, ribbonWhileCharging:ribbon.visible, programs:renderer.info.programs.length, glError:gl.getError(), state:wizard.getState()};
      const geometryCount=renderer.info.memory.geometries;
      wizard.setEnabled({build:false,spells:false});
      const off=draw();
      result.identical = off.every((value,index) => value===original[index]);
      wizard.setEnabled({build:true,spells:true});
      wizard.update(.016);
      draw();
      result.sameGeometryCount = renderer.info.memory.geometries===geometryCount;
      wizard.dispose();
      renderer.dispose();
      return result;
    };
  `
  await page.route('**/*', async route => {
    const url = new URL(route.request().url())
    if (url.hostname !== 'wizard.invalid') return route.abort()
    if (url.pathname === '/') return route.fulfill({contentType: 'text/html', body: '<script type="module" src="/test.js"></script>'})
    if (url.pathname === '/test.js') return route.fulfill({contentType: 'text/javascript', body: entry})
    if (url.pathname === '/scaffold/interface/genesis/arena/ascii/layers.mjs') {
      return route.fulfill({contentType:'text/javascript',
        body:await readFile(resolve(source, '../../scaffold/interface/genesis/arena/ascii/layers.mjs'), 'utf8')})
    }
    const lib = /^\/three\/(three\.(?:module|core)\.js)$/.exec(url.pathname)
    const local = /^\/src\/(world\/suite\/wizard\/[a-z]+\.js|input\/handSigns\.js)$/.exec(url.pathname)
    const file = lib ? resolve(dirname(threeFile), lib[1]) : local ? resolve(source, local[1]) : null
    return file ? route.fulfill({contentType: 'text/javascript', body: await readFile(file, 'utf8')}) : route.abort()
  })
  await page.goto('https://wizard.invalid/')
  await page.waitForFunction(() => Boolean(globalThis.wizardGpu), null, {timeout: 10000})
  const result = await page.evaluate(() => globalThis.wizardGpu())
  assert.deepEqual(errors, [])
  assert.equal(result.glError, 0)
  assert.equal(result.ribbonBeforeCharge, true)
  assert.equal(result.ribbonWhileCharging, false)
  assert.ok(result.lit > 400)
  assert.ok(result.programs >= 8)
  assert.equal(result.state.finishes, 1)
  assert.equal(result.state.rocks, 5)
  assert.equal(result.identical, true)
  assert.equal(result.sameGeometryCount, true)
})

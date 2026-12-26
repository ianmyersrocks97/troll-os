import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {createFirstPersonViewmodel} from '../src/world/sandbox/fp-viewmodel.js'

const city = (process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3') + '/node_modules/three/', load = f => import(pathToFileURL(city + f).href)
const THREE = await load('build/three.module.js'), {GLTFLoader} = await load('examples/jsm/loaders/GLTFLoader.js')

const pack = async () => { const b = readFileSync(new URL('../../scaffold/interface/genesis/arena/bodies/player-hands.glb', import.meta.url)); return new GLTFLoader().parseAsync(b.buffer.slice(b.byteOffset, b.byteOffset + b.length), '') }
const bend = (slot, f, k) => { const j = slot.fingers.joints.find(j => j.f === f && j.k === k); return j.bone.quaternion.angleTo(j.bind) }
const run = (vm, secs) => { for (let t = 0; t < secs; t += 1 / 60) vm.update(1 / 60) }

test('the real hands make the signs: a fist closes every finger, the flight sign leaves the little finger out, and nothing jumps', async () => {
  const vm = createFirstPersonViewmodel({THREE}); vm.update(.016); vm.wear(await pack())
  for (const side of ['left', 'right']) {
    const s = vm.slots[side]; run(vm, .2)
    vm.setHandSign(side, 'fist_guard'); const before = bend(s, 1, 2); vm.update(1 / 60)
    assert.ok(Math.abs(bend(s, 1, 2) - before) < 1, 'fingers glide'); run(vm, .5)
    for (const f of [1, 2, 3, 4]) assert.ok(bend(s, f, 2) > 1.2, side + f)
    vm.setHandSign(side, 'cast_sky_t1'); run(vm, .5)
    assert.ok(bend(s, 4, 2) < .3 && bend(s, 2, 2) > 1.2, side)
    // Fingers point away from him and bend towards the palm, thumbs inside.
    vm.setHandSign(side, 'idle_open'); run(vm, 1); vm.scene.updateMatrixWorld(true)
    const at = n => s.rig.root.getObjectByName(n + (side === 'left' ? '_l' : '_r')).getWorldPosition(new THREE.Vector3())
    assert.ok(at('middle_03').z < at('hand').z - .1); assert.ok((at('thumb_03').x - at('hand').x) * s.sideSign < 0)
    vm.setHandSign(side, 'fist_guard'); run(vm, .5); s.rig.wrist.rotation.set(0, 0, 0); s.rig.root.rotation.set(0, 0, 0); vm.scene.updateMatrixWorld(true); assert.ok(at('middle_02').y < at('middle_01').y, 'towards the palm')
  }
  vm.triggerPunch(2); run(vm, 1); vm.dispose()
})

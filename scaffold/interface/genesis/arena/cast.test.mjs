import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {registerHooks} from 'node:module'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'

const three = pathToFileURL(join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3', 'node_modules/three/build/three.module.js')).href
registerHooks({resolve: (name, context, next) => name === 'spatial-three' ? {url: three, shortCircuit: true} : next(name, context)})
const {createCast} = await import('./cast.mjs')

test('the Arena opens only the lean pack of the god it asked for', async () => {
  function Reached() { throw Error('admitted') }
  const call = file => createCast({GLTFLoader: Reached, stage: {lean: false}, bytesOf: () => new Uint8Array(readFileSync(new URL('../spatial/' + file, import.meta.url))).buffer}).call('poseidon')
  await assert.rejects(call('poseidon.glb'), /another guide or quality/)
  await assert.rejects(call('zeus-lean.glb'), /another guide or quality/)
  await assert.rejects(call('poseidon-lean.glb'), /admitted/)
})

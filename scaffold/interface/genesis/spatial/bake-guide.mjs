// The pinned Three.js used by the offline 2.5D bake. The room's 3D pack itself is made by
// pipelines/pantheon_3d/pack_home.py from the rigged model.
import {createHash} from 'node:crypto'
import {readFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import lock from './pack-lock.json' with {type: 'json'}

export const cityRoot = resolve(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3')
const threeRoot = resolve(cityRoot, 'node_modules/three')
const digest = bytes => createHash('sha256').update(bytes).digest('hex')

export async function pinnedThree() {
  const [installed, packageLock] = await Promise.all([
    readFile(resolve(threeRoot, 'package.json'), 'utf8'),
    readFile(resolve(cityRoot, 'package-lock.json'), 'utf8'),
  ])
  const spec = JSON.parse(installed)
  const pinned = JSON.parse(packageLock).packages['node_modules/three']
  if (spec.version !== lock.three.version || pinned?.integrity !== lock.three.integrity ||
    pinned.version !== lock.three.version || pinned.license !== lock.three.license) {
    throw new Error('Missing pinned MIT Three installation')
  }
  await Promise.all(Object.entries(lock.three.files).map(async ([file, hash]) => {
    if (digest(await readFile(resolve(threeRoot, file))) !== hash) throw new Error(`Three input changed: ${file}`)
  }))
  const load = file => import(pathToFileURL(resolve(threeRoot, file)))
  const [THREE, {GLTFExporter}, {GLTFLoader}] = await Promise.all([
    load('build/three.module.js'),
    load('examples/jsm/exporters/GLTFExporter.js'),
    load('examples/jsm/loaders/GLTFLoader.js'),
  ])
  return {THREE, GLTFExporter, GLTFLoader}
}

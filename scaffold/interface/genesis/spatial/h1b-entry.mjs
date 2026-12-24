// Test harness entry (never part of the Home Room or kiosk bundle): real three 0.187.0 + the H1b slice.
import * as THREE from 'spatial-three'
import {GLTFLoader} from 'spatial-loader'
import {GLTFExporter} from 'spatial-exporter'
import {createGodSlice} from './god-slice.mjs'
import {reassembleChunks} from './chunks.mjs'
import {ADMIT_POLICY, admitPack} from './admit.mjs'

async function* fromArray(chunks) { for (const c of chunks) yield c }
const logs = []
window.h1b = {
  THREE, GLTFLoader, GLTFExporter, admitPack, reassembleChunks, logs, slice: null,
  async start(chunks, size) {
    const host = document.getElementById('host')
    this.slice = await createGodSlice({THREE, GLTFLoader, source: fromArray(chunks), host, size, log: m => logs.push(m)})
    return {path: this.slice.path, source: this.slice.source, reason: this.slice.reason}
  },
}
document.title = 'h1b-ready'

// Reimport helper for the round-trip test: same image-element texture path as pack.mjs, no pin check.
window.h1b.roundTrip = async function (bytes) {
  const manager = new THREE.LoadingManager()
  const parse = async buffer => {
    const loader = new GLTFLoader(manager)
    loader.register(parser => { parser.textureLoader = new THREE.TextureLoader(manager); return {name: 'rt'} })
    return loader.parseAsync(buffer, '')
  }
  const first = await parse(bytes)
  const root = first.scene.children[0]
  const exported = await new GLTFExporter().parseAsync(root, {binary: true, animations: first.animations, onlyVisible: false})
  const second = await parse(exported)
  const pick = r => {
    const face = r.getObjectByName('guide-face-uv')
    return {
      extras: JSON.parse(JSON.stringify(r.userData)), frontUV: face.userData.frontUV,
      uv: Array.from(face.geometry.getAttribute('uv').array), texture: [face.material.map?.image?.naturalWidth ?? 0, face.material.map?.image?.naturalHeight ?? 0],
    }
  }
  // GLTFExporter writes the sparse face moves out in full, so this copy alone may pass the 4 MiB limit. The original must not.
  const verdict = window.h1b.admitPack(bytes), roomy = {...ADMIT_POLICY, maxBytes: 2 * ADMIT_POLICY.maxBytes}
  return {a: pick(root), b: pick(second.scene.children[0]), admitted: verdict, reAdmitted: window.h1b.admitPack(exported, roomy), exportedBytes: exported.byteLength, clips: [first.animations.length, second.animations.length]}
}

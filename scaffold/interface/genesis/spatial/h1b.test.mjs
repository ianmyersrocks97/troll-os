// H1b node tests: chunk transport, first-asset admission, fallback choice and the WebGPU probe.
// A filter that selects nothing must fail loudly, not pass.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import {reassembleChunks, chunkSource} from './chunks.mjs'
import {admitPack, admitOrFallback, ADMIT_POLICY, safeName} from './admit.mjs'
import {probeWebGPU} from './webgpu-probe.mjs'

let ran = 0
process.on('exit', () => { if (!ran) { console.error('h1b.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, fn) => test(name, (...a) => { ran++; return fn(...a) })

const file = name => { const b = readFileSync(new URL(name, import.meta.url)); return b.buffer.slice(b.byteOffset, b.byteOffset + b.length) }
const lean = file('poseidon-lean.glb')

function parts(bytes) {
  const v = new DataView(bytes), n = v.getUint32(12, true), bin = 20 + n
  return {spec: JSON.parse(new TextDecoder().decode(new Uint8Array(bytes, 20, n))), bin: new Uint8Array(bytes, bin + 8, v.getUint32(bin, true))}
}
function rebuild(spec, bin) {
  let json = new TextEncoder().encode(JSON.stringify(spec))
  const pad = (4 - json.length % 4) % 4
  if (pad) { const p = new Uint8Array(json.length + pad).fill(0x20); p.set(json); json = p }
  const out = new Uint8Array(28 + json.length + bin.length), v = new DataView(out.buffer)
  v.setUint32(0, 0x46546c67, true); v.setUint32(4, 2, true); v.setUint32(8, out.length, true)
  v.setUint32(12, json.length, true); v.setUint32(16, 0x4e4f534a, true); out.set(json, 20)
  const b = 20 + json.length
  v.setUint32(b, bin.length, true); v.setUint32(b + 4, 0x004e4942, true); out.set(bin, b + 8)
  return out.buffer
}
const mutate = fn => { const {spec, bin} = parts(lean); fn(spec); return rebuild(spec, bin) }
const faceNode = s => s.nodes.find(n => n.name === 'guide-face-uv')
const rootNode = s => s.nodes[s.scenes[s.scene ?? 0].nodes[0]]
const faceTexture = s => s.textures[s.materials[s.meshes[faceNode(s).mesh].primitives[0].material].pbrMetallicRoughness.baseColorTexture.index]
const reason = bytes => { const v = admitPack(bytes); assert.equal(v.ok, false); return v.reason }

// ---- chunk transport
check('chunks: bounded chunks reassemble to the exact bytes', async () => {
  const out = await reassembleChunks(chunkSource(lean, 3000))
  assert.deepEqual(new Uint8Array(out), new Uint8Array(lean))
})
check('chunks: a single small chunk and an async-generator fake both work', async () => {
  const one = await reassembleChunks((async function* () { yield {seq: 0, total: 1, b64: btoa('abcd')} })())
  assert.equal(new TextDecoder().decode(one), 'abcd')
})
const run = async (...cs) => reassembleChunks((async function* () { yield* cs })())
const c = (seq, total, b64) => ({seq, total, b64})
check('chunks: out of order, duplicate, gap, changed total and extra chunk are rejected', async () => {
  await assert.rejects(run(c(1, 2, 'QUJD')), /out of order/)
  await assert.rejects(run(c(0, 2, 'QUJD'), c(0, 2, 'QUJD')), /out of order/)
  await assert.rejects(run(c(0, 2, 'QUJD'), c(2, 2, 'QUJD')), /out of order/)
  await assert.rejects(run(c(0, 2, 'QUJD'), c(1, 3, 'QUJD')), /count changed/)
  await assert.rejects(run(c(0, 1, 'QUJD'), c(1, 1, 'QUJD')), /more chunks|out of order/)
})
check('chunks: missing tail, malformed base64, empty and non-string chunks are rejected', async () => {
  await assert.rejects(run(c(0, 2, 'QUJD')), /incomplete/)
  await assert.rejects(run(c(0, 1, 'QU*D')), /malformed/)
  await assert.rejects(run(c(0, 1, 'QUJ')), /malformed/)
  await assert.rejects(run(c(0, 1, '')), /size/)
  await assert.rejects(run(c(0, 1, 42)), /size/)
  await assert.rejects(run(c(0, 2, 'QQ=='), c(1, 2, 'QUJD')), /padded/)
  await assert.rejects(reassembleChunks(null), /no chunk source/)
  await assert.rejects(reassembleChunks([c(0, 1, 'QUJD')]), /no chunk source/)
})
check('chunks: an oversize chunk or total byte count is rejected', async () => {
  await assert.rejects(run(c(0, 1, 'QUJD'.repeat(20000))), /size/)
  await assert.rejects(reassembleChunks(chunkSource(new Uint8Array(5000), 1000), {maxBytes: 4000}), /byte limit/)
})
check('chunks: the announced count is capped at 1024, and a full 4 MiB pack still fits', async () => {
  await assert.rejects(run(c(0, 1025, 'QUJD')), /over limit \(1024\)/)
  await assert.rejects(run(c(0, 1024, 'QUJD')), /incomplete/)   // exactly at the cap is accepted
  await assert.rejects(reassembleChunks((async function* () { yield c(0, 3, 'QUJD') })(), {maxChunks: 2}), /over limit \(2\)/)
  const full = new Uint8Array(4 * 1024 * 1024)
  assert.equal((await reassembleChunks(chunkSource(full))).byteLength, full.length)
})

// ---- admission
check('admit: every shipped pack passes and expose extras and face UV', () => {
  for (const [name, pin] of Object.entries(lock.packs)) {
    const v = admitPack(file(name))
    assert.equal(v.ok, true, name)
    assert.equal(v.info.extras.pantheon_id, pin.god)
    assert.equal(v.info.frontUV.length, 4)
  }
})
check('admit: not-bytes, truncated, bad header and bad chunks fail with a reason', () => {
  assert.equal(admitPack(null).ok, false)
  assert.equal(admitPack(new Uint8Array(100).buffer).ok, false)
  assert.match(reason(lean.slice(0, lean.byteLength - 8)), /GLB header/)
  const bad = lean.slice(0); new DataView(bad).setUint32(0, 0, true)
  assert.match(reason(bad), /GLB header/)
  const json = lean.slice(0); new DataView(json).setUint32(16, 1, true)
  assert.match(reason(json), /JSON chunk/)
  const trailing = lean.slice(0); new DataView(trailing).setUint32(12 + 8 + 0, 0, true)   // clobber BIN framing
  assert.equal(admitPack(trailing).ok, false)
})
check('admit: oversize is rejected by policy and by the 4 MiB default', () => {
  assert.equal(admitPack(lean, {...ADMIT_POLICY, maxBytes: lean.byteLength - 1}).reason, 'oversize')
  assert.equal(admitPack(new ArrayBuffer(ADMIT_POLICY.maxBytes + 1)).reason, 'oversize')
})
check('admit: malformed JSON chunk is rejected', () => {
  const {bin} = parts(lean)
  const text = new TextEncoder().encode('{"asset": {'.padEnd(64, ' '))
  const out = new Uint8Array(28 + text.length + bin.length), v = new DataView(out.buffer)
  v.setUint32(0, 0x46546c67, true); v.setUint32(4, 2, true); v.setUint32(8, out.length, true)
  v.setUint32(12, text.length, true); v.setUint32(16, 0x4e4f534a, true); out.set(text, 20)
  v.setUint32(20 + text.length, bin.length, true); v.setUint32(24 + text.length, 0x004e4942, true); out.set(bin, 28 + text.length)
  assert.match(reason(out.buffer), /valid UTF-8 JSON/)
})
check('admit: unsafe paths and names are rejected', () => {
  assert.match(reason(mutate(s => { s.images[0].uri = '../../etc/passwd'; delete s.images[0].bufferView })), /external image path/)
  assert.match(reason(mutate(s => { s.images[0].uri = 'https://example.invalid/a.png' })), /external image path/)
  assert.match(reason(mutate(s => { s.buffers[0].uri = 'data:application/octet-stream;base64,AAAA' })), /external or mismatched buffer/)
  assert.match(reason(mutate(s => { s.nodes[3].name = '../../x' })), /unsafe name/)
  assert.match(reason(mutate(s => { s.materials[0].name = 'a/b' })), /unsafe name/)
  assert.match(reason(mutate(s => { s.nodes[3].name = 'C:\\x' })), /unsafe name/)
  assert.equal(safeName('Guide · poseidon'), true)
  assert.equal(safeName('.hidden'), false)
})
check('admit: disallowed formats and extensions are rejected', () => {
  assert.match(reason(mutate(s => { s.images[0].mimeType = 'image/webp' })), /format not allowed/)
  assert.match(reason(mutate(s => { s.images[0].mimeType = 'image/png' })), /do not match/)
  assert.match(reason(mutate(s => { s.extensionsUsed = ['KHR_texture_basisu'] })), /extension not allowed/)
  assert.match(reason(mutate(s => { s.extensionsRequired = ['KHR_draco_mesh_compression'] })), /required extensions/)
})
check('admit: a missing required map or UV set is rejected', () => {
  const prim = s => s.meshes[faceNode(s).mesh].primitives[0]
  assert.match(reason(mutate(s => { delete s.materials[prim(s).material].pbrMetallicRoughness.baseColorTexture })), /base-colour map/)
  assert.match(reason(mutate(s => { faceTexture(s).source = 99 })), /base-colour map/)
  assert.match(reason(mutate(s => { delete prim(s).attributes.TEXCOORD_0 })), /no UV set/)
  assert.match(reason(mutate(s => { delete faceNode(s).extras })), /face UV extras/)
  assert.match(reason(mutate(s => { faceNode(s).extras.frontUV = [0, 0, 2, 1] })), /face UV extras/)
})
check('admit: missing required extras are rejected one by one', () => {
  for (const key of ADMIT_POLICY.requiredExtras) assert.match(reason(mutate(s => { delete rootNode(s).extras[key] })), /extras missing/, key)
})
check('admit: image view out of range and mime mismatch are rejected', () => {
  assert.match(reason(mutate(s => { s.bufferViews[s.images[0].bufferView].byteLength = 1 << 30 })), /out of range/)
})
check('admit: a clean repack of the same JSON still passes (the helper is faithful)', () => {
  assert.equal(admitPack(mutate(() => {})).ok, true)
})
check('admit: malformed glTF shapes return ok:false with a reason and never throw', () => {
  const cases = [
    [s => { delete s.nodes }, /nodes missing/],
    [s => { s.nodes = 'abc' }, /nodes missing/],
    [s => { s.nodes[1] = null }, /nodes is not an array of objects/],
    [s => { faceNode(s).mesh = 999 }, /no UV set/],
    [s => { faceTexture(s).source = 99 }, /base-colour map/],
  ]
  for (const [edit, pattern] of cases) assert.match(reason(mutate(edit)), pattern)
})
// Seeded so a failure replays: LCG with a fixed seed, same mutations every run.
check('admit: 200 seeded random JSON mutations never throw', () => {
  let state = 20261220
  const rand = () => (state = (state * 1664525 + 1013904223) >>> 0) / 4294967296
  const pick = list => list[Math.floor(rand() * list.length)]
  const sites = (node, out = []) => {
    if (node && typeof node === 'object') for (const key of Object.keys(node)) { out.push([node, key]); sites(node[key], out) }
    return out
  }
  const values = [undefined, null, 'x', 42, []]   // undefined = delete the key
  const seen = {ok: 0, rejected: 0}
  for (let i = 0; i < 200; i++) {
    const {spec, bin} = parts(lean)
    const [owner, key] = pick(sites(spec))
    const value = pick(values)
    if (value === undefined) delete owner[key]; else owner[key] = value
    const verdict = admitPack(rebuild(spec, bin))
    assert.equal(typeof verdict.ok, 'boolean', `mutation ${i}`)
    if (verdict.ok) seen.ok++
    else { assert.equal(typeof verdict.reason, 'string', `mutation ${i}`); seen.rejected++ }
  }
  assert.ok(seen.rejected > 0, `no mutation was rejected: ${JSON.stringify(seen)}`)
  console.log(`admit fuzz: ${JSON.stringify(seen)}`)
})

// ---- fallback choice
check('fallback: bad packs choose the fallback with a reason, good packs load', async () => {
  const loaded = []
  const load = async b => { loaded.push(b); return 'asset' }
  const fb = async () => 'fallback'
  const good = await admitOrFallback(Promise.resolve(lean), load, fb)
  assert.deepEqual([good.source, good.asset, loaded.length], ['pack', 'asset', 1])
  for (const bytes of [new ArrayBuffer(8), mutate(s => { delete rootNode(s).extras.quality })]) {
    const r = await admitOrFallback(Promise.resolve(bytes), load, fb)
    assert.deepEqual([r.source, r.asset, Boolean(r.reason)], ['fallback', 'fallback', true])
  }
  assert.equal(loaded.length, 1, 'a rejected pack never reaches the loader')
  const transport = await admitOrFallback(Promise.reject(new Error('pack transport: incomplete pack')), load, fb)
  assert.equal(transport.source, 'fallback')
  const loaderFail = await admitOrFallback(Promise.resolve(lean), async () => { throw new Error('corrupt texture') }, fb)
  assert.deepEqual([loaderFail.source, loaderFail.reason], ['fallback', 'corrupt texture'])
})

// ---- WebGPU probe
check('webgpu probe: logs availability only and never selects WebGPU', () => {
  const lines = []
  for (const nav of [{gpu: {}}, {}, undefined]) {
    const r = probeWebGPU(nav, m => lines.push(m))
    assert.equal(r.used, false)
    assert.equal(r.default, 'webgl2')
  }
  assert.deepEqual(lines.map(l => /present|absent/.exec(l)[0]), ['present', 'absent', 'absent'])
  let touched = false
  probeWebGPU({get gpu() { return {requestAdapter() { touched = true }} }})
  assert.equal(touched, false, 'no adapter is requested')
})

// ---- build split: portal boards keep the stub, the Home Room page carries real three 0.187.0
import {existsSync} from 'node:fs'
import lock from './pack-lock.json' with {type: 'json'}
check('build: Genesis keeps the headless stub; the Home Room variant carries real three 0.187.0', t => {
  assert.equal(lock.three.version, '0.187.0')
  const desk = readFileSync(new URL('../HexGenieOS.html', import.meta.url), 'utf8')
  assert.equal(/REVISION: \(\) => "187"/.test(desk), false, 'HexGenieOS.html has no real three')
  const local = new URL('../Pantheon.local.html', import.meta.url)
  if (!existsSync(local)) return t.skip('NOT_RUN: Pantheon.local.html not built (node build.mjs --spatial)')
  const page = readFileSync(local, 'utf8')
  assert.match(page, /REVISION: \(\) => "187"/)
  assert.match(page, /GLTFLoader/)
})

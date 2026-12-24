// Home Room god-slice mount: admission, fallback label, dispose, zero rest frames.
// A filter that selects nothing must fail loudly, not pass.
import assert from 'node:assert/strict'
import {existsSync, readFileSync} from 'node:fs'
import {test} from 'node:test'
import {admitPack} from './admit.mjs'
import {createGodMount, FALLBACK_LABEL, LOADING_LABEL, MOUNT_LABEL, packTemplateId} from './god-mount.mjs'

let ran = 0
process.on('exit', () => { if (!ran) { console.error('god-mount.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, fn) => test(name, (...a) => { ran++; return fn(...a) })

const file = name => { const b = readFileSync(new URL(name, import.meta.url)); return b.buffer.slice(b.byteOffset, b.byteOffset + b.length) }
const lean = file('poseidon-lean.glb')

function fakeHost() {
  return {hidden: true, dataset: {}, replaceChildren() {}, append() {}}
}
function fakeLabel() {
  return {hidden: true, textContent: ''}
}
function fakeSlice({source = 'pack', path = 'webgl2', reason = ''} = {}) {
  const listeners = []
  const slice = {
    source, path, reason, disposed: 0,
    glCanvas: {
      addEventListener(type, fn) { if (type === 'webglcontextlost') listeners.push(fn) },
      lose() { for (const fn of listeners) fn() },
    },
    dispose() { slice.disposed++ },
  }
  return slice
}

check('admitted pack mounts through admitPack and the god-slice loader', async () => {
  assert.equal(admitPack(lean).ok, true)
  const host = fakeHost(), labelEl = fakeLabel(), view = {dataset: {}}
  let loaded = 0
  const slice = fakeSlice()
  const mount = createGodMount({
    host, labelEl, view, THREE: {}, GLTFLoader: function () {},
    createSlice: async ({source}) => {
      loaded++
      assert.equal(labelEl.textContent, LOADING_LABEL, 'no admitted-pack claim while the asset is still loading')
      assert.equal(view.dataset.godSlice, 'loading')
      const chunks = []
      for await (const chunk of source) chunks.push(chunk)
      assert.ok(chunks.length >= 1)
      return slice
    },
  })
  const state = await mount.offer(lean)
  assert.equal(loaded, 1)
  assert.equal(state.source, 'pack')
  assert.equal(state.path, 'webgl2')
  assert.equal(host.hidden, false)
  assert.equal(labelEl.textContent, MOUNT_LABEL)
  assert.equal(view.dataset.godSlice, 'pack')
  mount.dispose()
})

check('rejected pack falls back with the honest label and never loads', async () => {
  const host = fakeHost(), labelEl = fakeLabel(), view = {dataset: {}}
  let loaded = 0
  const mount = createGodMount({
    host, labelEl, view, THREE: {}, GLTFLoader: function () {},
    createSlice: async () => { loaded++; return fakeSlice() },
  })
  const bad = lean.slice(0, 16)
  assert.equal(admitPack(bad).ok, false)
  const state = await mount.offer(bad)
  assert.equal(loaded, 0, 'a rejected pack never reaches the loader')
  assert.equal(state.source, 'fallback')
  assert.equal(state.path, 'fallback')
  assert.match(labelEl.textContent, new RegExp(FALLBACK_LABEL.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')))
  assert.equal(view.dataset.godSlice, 'fallback')
  assert.equal(host.hidden, true)

  const missing = await mount.offer(null)
  assert.equal(missing.reason, 'missing pack')
  assert.match(labelEl.textContent, /God slice unavailable/)

  const oversize = await mount.offer(new ArrayBuffer(4 * 1024 * 1024 + 1))
  assert.equal(oversize.source, 'fallback')
  assert.match(labelEl.textContent, /byte limit|oversize/)
  mount.dispose()
})

check('replacement disposes the old asset', async () => {
  const host = fakeHost(), labelEl = fakeLabel()
  const first = fakeSlice(), second = fakeSlice()
  const queue = [first, second]
  const mount = createGodMount({
    host, labelEl, THREE: {}, GLTFLoader: function () {},
    createSlice: async () => queue.shift(),
  })
  await mount.offer(lean)
  assert.equal(first.disposed, 0)
  await mount.offer(lean)
  assert.equal(first.disposed, 1)
  assert.equal(second.disposed, 0)
  assert.equal(mount.current, second)
  mount.dispose()
  assert.equal(second.disposed, 1)
})

check('teardown disposes the loaded asset', async () => {
  const slice = fakeSlice()
  const mount = createGodMount({
    host: fakeHost(), labelEl: fakeLabel(), THREE: {}, GLTFLoader: function () {},
    createSlice: async () => slice,
  })
  await mount.offer(lean)
  mount.dispose()
  assert.equal(slice.disposed, 1)
  assert.equal(mount.current, null)
})

check('rest schedules zero frames', async () => {
  let raf = 0, timers = 0
  const origRaf = globalThis.requestAnimationFrame
  const origTimeout = globalThis.setTimeout
  const origInterval = globalThis.setInterval
  globalThis.requestAnimationFrame = () => { raf++; return 1 }
  globalThis.setTimeout = (...args) => { timers++; return origTimeout(...args) }
  globalThis.setInterval = (...args) => { timers++; return origInterval(...args) }
  try {
    const mount = createGodMount({
      host: fakeHost(), labelEl: fakeLabel(), THREE: {}, GLTFLoader: function () {},
      createSlice: async () => fakeSlice(),
    })
    await mount.offer(lean)
    assert.equal(raf, 0)
    assert.equal(timers, 0)
    mount.dispose()
    assert.equal(raf, 0)
    assert.equal(timers, 0)
  } finally {
    globalThis.requestAnimationFrame = origRaf
    globalThis.setTimeout = origTimeout
    globalThis.setInterval = origInterval
  }
})

check('absent 3D and context loss fall back with the label', async () => {
  const labelEl = fakeLabel()
  const flat = fakeSlice({path: 'canvas2d', source: 'pack'})
  const mount = createGodMount({
    host: fakeHost(), labelEl, THREE: {}, GLTFLoader: function () {},
    createSlice: async () => flat,
  })
  const absent = await mount.offer(lean)
  assert.equal(absent.source, 'fallback')
  assert.match(absent.reason, /3D unavailable/)
  assert.equal(flat.disposed, 1)
  assert.match(labelEl.textContent, /God slice unavailable/)

  const live = fakeSlice()
  const mount2 = createGodMount({
    host: fakeHost(), labelEl, THREE: {}, GLTFLoader: function () {},
    createSlice: async () => live,
  })
  await mount2.offer(lean)
  live.glCanvas.lose()
  assert.equal(live.disposed, 1)
  assert.equal(mount2.state.path, 'fallback')
  assert.match(labelEl.textContent, /WebGL context lost/)
  mount.dispose()
  mount2.dispose()
})

check('pack template ids cover every pinned god and nobody else', () => {
  assert.equal(packTemplateId('poseidon', 'Fine'), 'poseidon-full')
  assert.equal(packTemplateId('poseidon', 'Lean'), 'poseidon-lean')
  assert.equal(packTemplateId('loki', 'Fine'), 'loki-full')
  for (const id of ['nobody', 'constructor', '../poseidon', undefined]) assert.equal(packTemplateId(id, 'Fine'), null)
})

check('build: plain Genesis omits the mount; the Home Room bundle includes H1b', t => {
  const desk = readFileSync(new URL('../HexGenieOS.html', import.meta.url), 'utf8')
  assert.equal(desk.includes('createGodMount'), false)
  assert.equal(desk.includes('admitPack'), false)
  const local = new URL('../Pantheon.local.html', import.meta.url)
  if (!existsSync(local)) return t.skip('NOT_RUN: Pantheon.local.html not built (node build.mjs --spatial)')
  const page = readFileSync(local, 'utf8')
  assert.match(page, /createGodMount/)
  assert.match(page, /admitPack/)
  assert.match(page, /reassembleChunks/)
  assert.match(page, /createGodSlice/)
})

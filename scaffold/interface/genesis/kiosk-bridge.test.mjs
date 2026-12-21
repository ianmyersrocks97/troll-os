// H1a page adapter + kiosk transport. Fake window.webkit.messageHandlers.hg.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import {createCoordinatorClient} from './coordinator-client.mjs'
import {createKioskTransport, hasKioskBridge} from './kiosk-bridge.mjs'
import {chromeOnly, KIOSK_ENGINE} from './kiosk-features.mjs'
import {loafSupported, startFrameHook} from './kiosk-perf.mjs'

let ran = 0
process.on('exit', () => { if (!ran) { console.error('kiosk-bridge.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, fn, options = {}) => test(name, options, (...args) => { ran++; return fn(...args) })

function fakeDoc() {
  const listeners = new Map()
  const attrs = new Map()
  const documentElement = {
    getAttribute: k => (attrs.has(k) ? attrs.get(k) : null),
    setAttribute: (k, v) => { attrs.set(k, String(v)) },
  }
  return {
    documentElement,
    addEventListener(type, fn) {
      const list = listeners.get(type) || []
      list.push(fn)
      listeners.set(type, list)
    },
    removeEventListener(type, fn) {
      listeners.set(type, (listeners.get(type) || []).filter(x => x !== fn))
    },
    dispatchEvent(ev) {
      for (const fn of listeners.get(ev.type) || []) fn(ev)
      return true
    },
  }
}

function installAdapter(doc, handlers, cap) {
  const window = {webkit: {messageHandlers: handlers}, __hgKioskReply: null}
  const src = readFileSync(new URL('../../../os-image/debian13_desktop/rootfs_overlay/usr/libexec/hexgenie/kiosk_inject.js', import.meta.url), 'utf8')
    .replace('__HG_CAP__', cap)
  const fn = new Function('window', 'document', 'CustomEvent', src)
  fn(window, doc, CustomEvent)
  return window
}

check('kiosk engine is recorded as WebKitGTK 2.52.6 and Chrome-only APIs are feature-tested', () => {
  assert.equal(KIOSK_ENGINE.name, 'WebKitGTK')
  assert.equal(KIOSK_ENGINE.version, '2.52.6')
  assert.equal(chromeOnly('long-animation-frame', {PerformanceObserver: {supportedEntryTypes: ['longtask']}}), false)
  assert.equal(chromeOnly('scheduler.yield', {}), false)
  assert.equal(chromeOnly('webgpu', {navigator: {}}), false)
  assert.equal(chromeOnly('long-animation-frame', {PerformanceObserver: {supportedEntryTypes: ['long-animation-frame']}}), true)
})

check('PerformanceObserver uses long-animation-frame when present and falls back otherwise', async () => {
  assert.equal(loafSupported({supportedEntryTypes: ['longtask']}), false)
  const fallback = startFrameHook({
    PO: function () {},
    raf: cb => setTimeout(() => cb(16), 0),
    now: () => 0,
  })
  await new Promise(r => setTimeout(r, 10))
  assert.equal(fallback.mode, 'raf-fallback')
  assert.equal(fallback.samples[0].kind, 'raf-fallback')
  fallback.stop()

  class FakePO {
    static supportedEntryTypes = ['long-animation-frame']
    constructor(cb) { this.cb = cb }
    observe() { this.cb({getEntries: () => [{duration: 12, startTime: 1}]}) }
    disconnect() { this.stopped = true }
  }
  const loaf = startFrameHook({PO: FakePO})
  assert.equal(loaf.mode, 'long-animation-frame')
  assert.equal(loaf.samples[0].kind, 'long-animation-frame')
  loaf.stop()
})

check('adapter posts typed messages through fake webkit.messageHandlers.hg and host reply resolves', async () => {
  const doc = fakeDoc()
  const posted = []
  const handlers = {
    hg: {postMessage(msg) { posted.push(msg) }},
    hgSway: {postMessage(msg) { posted.push({sway: msg}) }},
  }
  const cap = 'cap-live-1'
  const win = installAdapter(doc, handlers, cap)
  assert.equal(hasKioskBridge(doc), true)
  const transport = createKioskTransport({doc, timeoutMs: 1000})
  const pending = transport.req('/api/health')
  await new Promise(r => setTimeout(r, 10))
  assert.equal(posted.length, 1)
  assert.deepEqual(Object.keys(posted[0]).sort(), ['body', 'cap', 'id', 'method', 'path', 'v'])
  assert.equal(posted[0].cap, cap)
  assert.equal(posted[0].path, '/api/health')
  assert.equal(posted[0].method, 'GET')
  win.__hgKioskReply({v: 1, id: posted[0].id, cap, ok: true, result: {ok: true}, error: null})
  assert.deepEqual(await pending, {ok: true})
  transport.close()
})

check('stale capability reply is ignored by the adapter; effects stay a host refuse', async () => {
  const doc = fakeDoc()
  const posted = []
  const handlers = {hg: {postMessage(msg) { posted.push(msg) }}, hgSway: {postMessage() {}}}
  const win = installAdapter(doc, handlers, 'cap-new')
  const transport = createKioskTransport({doc, timeoutMs: 200})
  const pending = transport.req('/api/health')
  await new Promise(r => setTimeout(r, 10))
  win.__hgKioskReply({v: 1, id: posted[0].id, cap: 'cap-old', ok: true, result: {ok: true}, error: null})
  await assert.rejects(() => pending, /Offline mode|kiosk bridge/)
  transport.close()
})

check('stale error with a colliding id never resolves the live pending call', async () => {
  const doc = fakeDoc()
  const posted = []
  const handlers = {hg: {postMessage(msg) { posted.push(msg) }}, hgSway: {postMessage() {}}}
  const win = installAdapter(doc, handlers, 'cap-new')
  const transport = createKioskTransport({doc, timeoutMs: 400})
  const pending = transport.req('/api/health')
  await new Promise(r => setTimeout(r, 10))
  const id = posted[0].id
  win.__hgKioskReply({v: 1, id, cap: 'cap-old', ok: false, result: null, error: 'stale_capability'})
  let settled = false
  pending.then(() => { settled = true }, () => { settled = true })
  await new Promise(r => setTimeout(r, 30))
  assert.equal(settled, false)
  win.__hgKioskReply({v: 1, id, cap: 'cap-new', ok: true, result: {ok: true, live: true}, error: null})
  assert.deepEqual(await pending, {ok: true, live: true})
  transport.close()
})

check('file:// without the kiosk attribute stays offline; HTTP transport tests still own loopback', async () => {
  const boomFetch = () => { throw Error('fetch must not be called when offline') }
  const offline = createCoordinatorClient({
    doc: {querySelector: () => null, documentElement: {getAttribute: () => null}},
    loc: {protocol: 'file:', hostname: ''},
    fetchImpl: boomFetch,
  })
  assert.equal(offline.isLive(), false)
  await assert.rejects(() => offline.health(), /Offline mode/)
})

check('kiosk transport chosen by feature test; disconnect falls back offline; HTTP path unused', async () => {
  const doc = fakeDoc()
  doc.documentElement.setAttribute('data-hg-kiosk', '1')
  const posted = []
  const handlers = {hg: {postMessage(msg) { posted.push(msg) }}, hgSway: {postMessage() {}}}
  const win = installAdapter(doc, handlers, 'cap-k')
  const client = createCoordinatorClient({
    doc: Object.assign(doc, {querySelector: () => null}),
    loc: {protocol: 'file:', hostname: ''},
    fetchImpl: () => { throw Error('fetch must not run on the kiosk bridge') },
  })
  assert.equal(client.isLive(), true)
  const pending = client.health()
  await new Promise(r => setTimeout(r, 10))
  win.__hgKioskReply({v: 1, id: posted[0].id, cap: 'cap-k', ok: true, result: {ok: true, mode: 'live'}, error: null})
  assert.equal((await pending).mode, 'live')

  const down = client.snapshot()
  await new Promise(r => setTimeout(r, 10))
  win.__hgKioskReply({v: 1, id: posted.at(-1).id, cap: 'cap-k', ok: false, result: null, error: 'disconnect'})
  await assert.rejects(() => down, /Offline mode/)
  assert.equal(client.isLive(), false)
})

check('resync asks the host for broker snapshot plus task state', async () => {
  const doc = fakeDoc()
  const posted = []
  const handlers = {hg: {postMessage(msg) { posted.push(msg) }}, hgSway: {postMessage() {}}}
  const win = installAdapter(doc, handlers, 'cap-r')
  const transport = createKioskTransport({doc, timeoutMs: 1000})
  const pending = transport.resync()
  await new Promise(r => setTimeout(r, 10))
  assert.equal(posted[0].path, '/api/kiosk/resync')
  win.__hgKioskReply({
    v: 1, id: posted[0].id, cap: 'cap-r', ok: true, error: null,
    result: {steps: ['agui_snapshot', 'authenticated_task_state'], agui_snapshot: {type: 'STATE_SNAPSHOT'}, authenticated_task_state: {tasks: [{id: 'pre-1'}]}},
  })
  const got = await pending
  assert.deepEqual(got.steps, ['agui_snapshot', 'authenticated_task_state'])
  assert.equal(got.authenticated_task_state.tasks[0].id, 'pre-1')
  transport.close()
})

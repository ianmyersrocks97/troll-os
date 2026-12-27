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
  const fn = new Function('window', 'document', 'CustomEvent', src)
  fn(window, doc, CustomEvent)
  assert.equal(hasKioskBridge(doc), false)
  if (cap) assert.equal(window.__hgKioskInstall(cap, 1), true)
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

check('a late install and a failed snapshot leave native drafts separate from approval', async () => {
  const doc = fakeDoc()
  const drafts = [], calls = []
  const win = installAdapter(doc, {
    hg: {postMessage(msg) { calls.push(msg) }},
    hgIntent: {postMessage(msg) { drafts.push(msg) }},
  })
  const client = createCoordinatorClient({doc, loc: {protocol: 'file:'}, fetchImpl: assert.fail})
  assert.equal(client.isLive(), false)
  await assert.rejects(() => client.health(), /Offline mode/)
  assert.equal(calls.length, 0)
  assert.equal(win.__hgKioskInstall('native-cap', 1), true)
  assert.equal(client.isLive(), true)
  const pending = client.snapshot()
  win.__hgKioskReply({v: 1, id: calls[0].id, cap: 'native-cap', ok: false, error: 'disconnect'})
  await assert.rejects(() => pending, /Offline mode/)
  assert.equal(client.isLive(), false)
  assert.equal(client.baseUrl, 'kiosk://native')
  const offer = () => doc.dispatchEvent(new CustomEvent('hg-kiosk-intent', {detail: 'a private draft'}))
  offer()
  doc.dispatchEvent({type: 'keydown', key: 'Enter', isTrusted: false})
  offer()
  assert.equal(drafts.length, 0)
  // Simulated event targets exercise the isolated adapter. The guest uses real WebKit.
  doc.dispatchEvent({type: 'keydown', key: 'Enter', isTrusted: true})
  offer()
  offer()
  assert.deepEqual(drafts, [{v: 1, cap: 'native-cap', text: 'a private draft'}])
  assert.equal(calls.length, 1)
  assert.equal(client.isLive(), false)
  const next = client.health()
  assert.equal(client.isLive(), false)
  win.__hgKioskReply({v: 1, id: calls[1].id, cap: 'native-cap', ok: true, result: {ok: true}})
  assert.deepEqual(await next, {ok: true})
  assert.equal(client.isLive(), true)
  doc.documentElement.setAttribute('data-hg-kiosk', '0')
  assert.equal(client.baseUrl, null)
  await assert.rejects(() => client.snapshot(), /Offline mode/)
  assert.equal(calls.length, 2)
})

check('read-only polling resumes after a transport error and drops replies after close', async () => {
  const doc = fakeDoc(), events = [], errors = []
  let second, third
  const resumed = new Promise(resolve => { second = resolve })
  const inflight = new Promise(resolve => { third = resolve })
  let calls = 0
  const win = installAdapter(doc, {hg: {postMessage(msg) {
    calls++
    const reply = () => win.__hgKioskReply({...msg, ok: calls > 1, error: calls === 1 ? 'disconnect' : null, result: {n: calls}})
    if (calls === 3) third(reply)
    else reply()
  }}}, 'local')
  const client = createCoordinatorClient({doc, loc: {protocol: 'file:'}, fetchImpl: assert.fail})
  const close = client.connectEvents(event => { events.push(event); second() },
    {reconnectMs: 5, onError: err => errors.push(err.code)})
  try {
    await resumed
    assert.equal(client.isLive(), true)
    assert.deepEqual(errors, ['disconnect'])
    const finish = await inflight
    close()
    finish()
    await new Promise(r => setTimeout(r, 15))
    assert.equal(calls, 3)
    assert.deepEqual(events, [{type: 'snapshot', snapshot: {n: 2}}])
  } finally { close() }
}, {timeout: 2000})

check('late installation starts speech and both read streams once, even through a host restart', async () => {
  const {attachSpeech} = await import('./speech-input.mjs')
  const oldDocument = globalThis.document, oldWindow = globalThis.window
  const doc = fakeDoc(), prompt = {value: 'a private draft'}, calls = [], toggles = [], drafts = []
  const responses = [], errors = [], closes = []
  let started = 0, finish
  const seen = new Promise(resolve => { finish = resolve })
  const retry = ['missing_token', 'stale_token', 'coordinator_error', 'malformed', 'not_ready']
  const win = installAdapter(doc, {
    hg: {postMessage(msg) {
      calls.push(msg)
      const attempt = calls.filter(c => c.path === msg.path).length
      const error = retry[attempt - 1] || null
      const result = {attempt}
      win.__hgKioskReply({...msg, ok: !error, result, error})
    }},
    hgIntent: {postMessage(msg) { drafts.push(msg) }},
  })
  try {
    globalThis.document = doc
    globalThis.window = fakeDoc()
    doc.createElement = () => ({append() {}, setAttribute() {}})
    doc.getElementById = id => id === 'go' ? {before(t) { toggles.push(t) }} : prompt
    const c = createCoordinatorClient({doc, loc: {protocol: 'file:'}, fetchImpl: assert.fail})
    const speech = attachSpeech(c, {})
    assert.equal(c.isKiosk(), true)
    assert.equal(c.isLive(), false)
    assert.equal(speech.fromFile, undefined)
    const receive = (kind, data) => {
      if (!responses.some(row => row.kind === kind)) responses.push({kind, data})
      if (responses.length === 2) finish()
    }
    const options = {reconnectMs: 5, onError: e => errors.push(e.code)}
    c.whenReady(assert.fail)()
    c.whenReady(() => {
      started++
      closes.push(c.connectEvents(ev => receive('snap', ev.snapshot), options))
      closes.push(c.connectAgUiEvents(ev => receive('agui', ev), options))
    })
    doc.dispatchEvent({type: 'hg-kiosk-ready'})
    assert.equal(started, 0)
    assert.equal(toggles.length + calls.length, 0)
    assert.equal(win.__hgKioskInstall('private', 1), true)
    doc.dispatchEvent({type: 'hg-kiosk-ready'})
    assert.equal(started, 1)
    assert.deepEqual(toggles, [speech.toggle])
    assert.equal(calls.length, 2)
    await seen
    assert.equal(c.isLive(), true)
    assert.deepEqual(errors.sort(), retry.concat(retry).sort())
    assert.ok(responses.every(row => row.data.attempt === retry.length + 1))
    assert.ok(calls.every(m => m.method === 'GET' && ['/api/snapshot', '/api/kiosk/resync'].includes(m.path)))
    doc.dispatchEvent({type: 'click', isTrusted: true, button: 0})
    speech.toggle.onclick({isTrusted: true})
    assert.deepEqual(drafts, [{v: 1, cap: 'private', text: prompt.value}])
    doc.documentElement.setAttribute('data-hg-kiosk', '0')
    speech.toggle.onclick({isTrusted: true})
    assert.equal(drafts.length, 1)
  } finally {
    closes.forEach(fn => fn())
    if (oldWindow === undefined) delete globalThis.window
    else globalThis.window = oldWindow
    if (oldDocument === undefined) delete globalThis.document
    else globalThis.document = oldDocument
  }
}, {timeout: 3000})

check('policy denials and consumer exceptions stop polling without retry', async () => {
  const {pollKiosk} = await import('./kiosk-bridge.mjs')
  for (const denied of [true, false]) {
    let reads = 0, failures = 0
    const error = Object.assign(new Error(), {code: denied ? 'forbidden' : 'disconnect'})
    const close = pollKiosk({markOffline: assert.fail}, async () => {
      reads++
      if (denied) throw error
      return {}
    }, () => { throw error }, {reconnectMs: 2, onError: err => { assert.equal(err, error); failures++ }})
    await new Promise(resolve => setTimeout(resolve, 20))
    close()
    assert.equal(reads, 1)
    assert.equal(failures, 1)
  }
})

// Charter: 3B offline / M2 auth / §5 loopback SSE contract.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createCoordinatorClient, readCoordinatorMeta} from './coordinator-client.mjs'

const makeDoc = metaContent => ({
  querySelector(sel) {
    if (sel !== 'meta[name="hg-coordinator"]' || metaContent == null) return null
    return {getAttribute: k => (k === 'content' ? metaContent : null)}
  },
})

test('file:// and non-loopback origins stay strictly dormant with zero network calls', async () => {
  const boomFetch = () => { throw Error('fetch must not be called when offline') }
  const offline = createCoordinatorClient({
    doc: makeDoc(JSON.stringify({baseUrl: 'http://127.0.0.1:8765', token: 'secret'})),
    loc: {protocol: 'file:', hostname: ''},
    fetchImpl: boomFetch,
  })
  assert.equal(offline.isLive(), false)
  assert.equal(offline.baseUrl, null)
  const stop = offline.connectEvents(() => { throw Error('unreachable') })
  stop()
  await assert.rejects(() => offline.health(), /Offline mode/)

  for (const loc of [
    {protocol: 'https:', hostname: '127.0.0.1'},
    {protocol: 'http:', hostname: '10.0.0.5'},
    {protocol: 'http:', hostname: 'example.com'},
  ]) {
    assert.equal(readCoordinatorMeta(makeDoc(JSON.stringify({baseUrl: 'http://127.0.0.1:8765', token: 'abc'})), loc), null)
  }
  // Reject non-loopback meta baseUrl even on loopback page
  assert.equal(
    readCoordinatorMeta(makeDoc(JSON.stringify({baseUrl: 'http://evil.example:8765', token: 'abc'})), {protocol: 'http:', hostname: '127.0.0.1'}),
    null,
  )
})

test('Live loopback client sends X-HG-Token in headers, uploads base64, and parses SSE stream', async () => {
  const seen = []
  const fakeFetch = async (url, init = {}) => {
    seen.push({url, init})
    if (url.endsWith('/api/events')) {
      const enc = new TextEncoder()
      const stream = new ReadableStream({
        start(ctrl) {
          ctrl.enqueue(enc.encode('data: {"type":"ready"}\n\n: keepalive\n\n'))
          ctrl.enqueue(enc.encode('data: {"type":"task","task":{"id":"t1"}}\n\n'))
          ctrl.close()
        },
      })
      return {ok: true, status: 200, body: stream}
    }
    return {
      ok: true,
      status: 200,
      headers: {get: () => 'application/json'},
      json: async () => ({ok: true, received: init.body ? JSON.parse(init.body) : null}),
    }
  }

  const client = createCoordinatorClient({
    doc: makeDoc(JSON.stringify({baseUrl: 'http://127.0.0.1:9123/ignored', token: 'tok-xyz'})),
    loc: {protocol: 'http:', hostname: '127.0.0.1'},
    fetchImpl: fakeFetch,
  })
  assert.equal(client.isLive(), true)
  assert.equal(client.baseUrl, 'http://127.0.0.1:9123')

  const h = await client.health()
  assert.equal(h.ok, true)
  assert.equal(seen[0].init.headers['X-HG-Token'], 'tok-xyz')
  assert.equal(seen[0].url, 'http://127.0.0.1:9123/api/health')

  const up = await client.uploadFile('t1', 'sample.png', new Uint8Array([1, 2, 3, 4]))
  assert.equal(up.received.data_b64, 'AQIDBA==')
  const blobRun = await client.runTile('tile-1', [new Blob([new Uint8Array([1, 2, 3, 4])], {type: 'image/png'})], 'Tile Blob test')
  assert.equal(blobRun.received.files[0].data_b64, 'AQIDBA==')
  await client.stopNow()
  assert.equal(seen.at(-1).url, 'http://127.0.0.1:9123/api/stop')

  const events = []
  const close = client.connectEvents(ev => events.push(ev))
  await new Promise(r => setTimeout(r, 25))
  close()
  assert.equal(events.length, 2)
  assert.equal(events[0].type, 'ready')
  assert.equal(events[1].task.id, 't1')
  assert.equal(seen.find(s => s.url.endsWith('/api/events')).init.headers['X-HG-Token'], 'tok-xyz')
})

test('Focus 17: every contract client name sends its method and path; onProfileChange fires after profile changes', async () => {
  const {readFileSync} = await import('node:fs')
  const contract = JSON.parse(readFileSync(new URL('./fixtures/focus17-contract.json', import.meta.url), 'utf8'))
  const seen = []
  const fakeFetch = async (url, init = {}) => {
    seen.push({url, init})
    return {ok: true, status: 200, json: async () => ({ok: true})}
  }
  const client = createCoordinatorClient({
    doc: makeDoc(JSON.stringify({baseUrl: 'http://127.0.0.1:9123', token: 'tok-f17'})),
    loc: {protocol: 'http:', hostname: '127.0.0.1'},
    fetchImpl: fakeFetch,
  })
  const names = []
  for (const [key, spec] of Object.entries(contract.routes)) {
    const [method, path] = key.split(' ')
    names.push(spec.client)
    assert.equal(typeof client[spec.client], 'function', spec.client)
    seen.length = 0
    let want = 'http://127.0.0.1:9123' + path
    if (spec.path) {
      await client[spec.client]('a b/c')
      want = want.replace('{course_id}', encodeURIComponent('a b/c'))
    } else if (spec.query) {
      await client[spec.client]('m&x=1')
      want += '?deck=' + encodeURIComponent('m&x=1')
    } else if (method === 'POST') {
      await client[spec.client]({probe: 1})
    } else {
      await client[spec.client]()
    }
    assert.equal(seen.length, 1, spec.client)
    assert.equal(seen[0].url, want, spec.client)
    assert.equal(seen[0].init.method, method, spec.client)
    assert.equal(seen[0].init.headers['X-HG-Token'], 'tok-f17')
    if (method === 'GET') assert.equal(seen[0].init.body, undefined, spec.client)
    else assert.deepEqual(JSON.parse(seen[0].init.body), {probe: 1}, spec.client)
    if (method === 'POST') {  // POST bodies default to {}
      seen.length = 0
      await client[spec.client]()
      assert.deepEqual(JSON.parse(seen[0].init.body), {}, spec.client)
    }
  }
  assert.equal(names.filter(n => n.startsWith('f17')).length, 15)
  assert.equal(new Set(names).size, 17)

  const heard = []
  const off = client.onProfileChange(r => heard.push(r))
  client.onProfileChange(() => { throw Error('a bad listener never breaks the call') })
  await client.profileSwitch({profile_id: 'p_1'})
  await client.guestEnter()
  await client.guestExit()
  assert.deepEqual(heard, ['profile', 'guest', 'guest'])
  await client.profilesList()
  assert.deepEqual(heard, ['profile', 'guest', 'guest'])
  off()
  await client.profileSwitch({profile_id: 'p_1'})
  assert.equal(heard.length, 3)

  const failing = createCoordinatorClient({
    doc: makeDoc(JSON.stringify({baseUrl: 'http://127.0.0.1:9123', token: 'tok-f17'})),
    loc: {protocol: 'http:', hostname: '127.0.0.1'},
    fetchImpl: async () => ({ok: false, status: 409, json: async () => ({detail: 'no'})}),
  })
  const none = []
  failing.onProfileChange(r => none.push(r))
  await assert.rejects(() => failing.profileSwitch({profile_id: 'p_1'}))
  await assert.rejects(() => failing.guestEnter())
  assert.deepEqual(none, [])
})

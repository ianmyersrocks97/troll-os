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

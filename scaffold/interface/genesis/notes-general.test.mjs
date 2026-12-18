// Focus 3 coordinator-client endpoints + buildGeneralComparisonPreview.
// Runs in Node with a minimal document stub (no browser, no network).
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createCoordinatorClient, readCoordinatorMeta} from './coordinator-client.mjs'
import {buildGeneralComparisonPreview} from './notes-live.mjs'

const makeDoc = metaContent => ({
  querySelector(sel){
    if(sel !== 'meta[name="hg-coordinator"]' || metaContent == null) return null
    return {getAttribute: k => (k === 'content' ? metaContent : null)}
  },
})

const offlineMethods = [
  'rememberMemory','searchMemory','forgetMemory','rollbackMemory',
  'ingestDocs','compareDocs','editDocClaim','deriveChecklist','buildDeck',
  'analyzeTable','setOfflineSwitch','clearStop','gracefulExitExport','getRank',
]

test('Focus 3 endpoints stay dormant on file:// with zero network calls', async () => {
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
  for (const m of offlineMethods) {
    await assert.rejects(() => offline[m]('x'), /Offline mode/)
  }
  await assert.rejects(() => offline.rememberMemory({}), /Offline mode/)
  await assert.rejects(() => offline.searchMemory('q'), /Offline mode/)
  await assert.rejects(() => offline.getRank(), /Offline mode/)
  // Non-loopback origins resolve to null meta too
  for (const loc of [
    {protocol: 'https:', hostname: '127.0.0.1'},
    {protocol: 'http:', hostname: '10.0.0.5'},
    {protocol: 'http:', hostname: 'example.com'},
  ]) {
    assert.equal(readCoordinatorMeta(makeDoc(JSON.stringify({baseUrl: 'http://127.0.0.1:8765', token: 'abc'})), loc), null)
  }
})

test('Focus 3 endpoints hit loopback endpoints with X-HG-Token when live', async () => {
  const seen = []
  const fakeFetch = async (url, init = {}) => {
    seen.push({url, init: init || {}})
    return {
      ok: true, status: 200,
      headers: {get: () => 'application/json'},
      json: async () => ({ok: true}),
    }
  }
  const client = createCoordinatorClient({
    doc: makeDoc(JSON.stringify({baseUrl: 'http://127.0.0.1:9123/ignored', token: 'tok-xyz'})),
    loc: {protocol: 'http:', hostname: '127.0.0.1'},
    fetchImpl: fakeFetch,
  })
  assert.equal(client.isLive(), true)
  assert.equal(client.baseUrl, 'http://127.0.0.1:9123')

  const byPath = (path) => seen.find(s => s.url === 'http://127.0.0.1:9123' + path)
  const tokenOf = (s) => s.init.headers['X-HG-Token']

  await client.rememberMemory({key: 'k', data_class: 'P0', content: 'c'})
  assert.ok(byPath('/api/memory/remember'), 'rememberMemory')
  assert.equal(tokenOf(byPath('/api/memory/remember')), 'tok-xyz')

  await client.searchMemory('query text', 'proj-1', 7)
  assert.ok(seen.some(s => s.url.includes('/api/memory/search') && s.url.includes('project_id=proj-1') && s.url.includes('limit=7') && s.init.headers['X-HG-Token'] === 'tok-xyz'), 'searchMemory')

  await client.forgetMemory('k', 'proj-1', 'user_forget')
  assert.ok(byPath('/api/memory/forget'), 'forgetMemory')
  assert.equal(tokenOf(byPath('/api/memory/forget')), 'tok-xyz')

  await client.rollbackMemory('commit-abc', 'rollback')
  assert.ok(byPath('/api/memory/rollback'), 'rollbackMemory')

  await client.ingestDocs({})
  assert.ok(byPath('/api/docs/ingest'), 'ingestDocs')
  await client.compareDocs({})
  assert.ok(byPath('/api/docs/compare'), 'compareDocs')
  await client.editDocClaim({})
  assert.ok(byPath('/api/docs/edit'), 'editDocClaim')
  await client.deriveChecklist({})
  assert.ok(byPath('/api/docs/checklist'), 'deriveChecklist')
  await client.buildDeck({})
  assert.ok(byPath('/api/docs/deck'), 'buildDeck')
  await client.analyzeTable({})
  assert.ok(byPath('/api/docs/analyze'), 'analyzeTable')
  await client.setOfflineSwitch(true)
  assert.ok(byPath('/api/system/offline-switch'), 'setOfflineSwitch')
  await client.clearStop()
  assert.ok(byPath('/api/system/clear-stop'), 'clearStop')
  await client.gracefulExitExport({})
  assert.ok(byPath('/api/system/graceful-exit'), 'gracefulExitExport')
  await client.getRank()
  assert.ok(byPath('/api/rank'), 'getRank')

  for (const s of seen) {
    assert.equal(s.init.headers['X-HG-Token'], 'tok-xyz', 'every live request carries X-HG-Token: ' + s.url)
    assert.ok(!String(s.url).includes('token'), 'token never in query string: ' + s.url)
  }
})

test('buildGeneralComparisonPreview preserves arbitrary citations and original quotes', async t => {
  const prior = globalThis.document
  t.after(() => { if (prior) globalThis.document = prior; else delete globalThis.document })
  class Element {
    constructor(tag){ this.tag = tag; this.tagName = tag.toUpperCase(); this.children = []; this.attrs = {} }
    setAttribute(k, v){ this.attrs[k] = String(v) }
    append(...parts){ for (const part of parts){ if (part instanceof Element) part.parent = this; this.children.push(part) } }
    replaceChildren(...parts){ this.children = []; this.append(...parts) }
    get textContent(){ return this.children.map(c => typeof c === 'string' ? c : c.textContent).join('') }
    set textContent(value){ this.replaceChildren(String(value)) }
    get isConnected(){ return true }
    contains(node){ return node === this || this.children.some(c => c instanceof Element && c.contains(node)) }
  }
  globalThis.document = {createElement: tag => new Element(tag)}

  const comparison = {
    pair: 'arbitrary',
    recipe: 'compare',
    changes: [
      {
        id: 'X1', kind: 'Changed',
        before: {text: 'The meeting was on March 1.', file: 'arb-v1.txt', line: 3, offset: 10, length: 23},
        after: {text: 'The meeting was on April 1.', file: 'arb-v2.txt', line: 3, offset: 10, length: 23},
      },
      {
        id: 'X2', kind: 'Added',
        before: null,
        after: {text: 'A brand new passage appears here.', file: 'arb-v2.txt', line: 9, offset: 40, length: 33},
      },
      {
        id: 'X3', kind: 'Removed',
        before: {text: 'Obsolete line to drop.', file: 'arb-v1.txt', line: 12, offset: 55, length: 23},
        after: null,
      },
    ],
  }

  const preview = buildGeneralComparisonPreview(comparison)
  const text = preview.textContent
  assert.ok(preview.tag === 'section', 'returns a section')
  assert.ok(text.includes('The meeting was on March 1.'), 'preserves before quote')
  assert.ok(text.includes('The meeting was on April 1.'), 'preserves after quote')
  assert.ok(text.includes('A brand new passage appears here.'), 'preserves added quote')
  assert.ok(text.includes('Obsolete line to drop.'), 'preserves removed quote')
  assert.ok(text.includes('arb-v1.txt') && text.includes('arb-v2.txt'), 'preserves file citations')
  assert.ok(text.includes('line 3') && text.includes('line 9') && text.includes('line 12'), 'preserves line citations')
  assert.ok(text.includes('Changed') && text.includes('Added') && text.includes('Removed'), 'labels each change kind')
  // A missing side is reported without leaking diagnostics
  const bare = buildGeneralComparisonPreview({changes: [{id: 'Z', kind: 'Changed', before: null, after: null}]})
  assert.ok(bare.textContent.includes('no passage cited'), 'handles missing sides gracefully')
})

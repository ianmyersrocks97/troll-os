// Focus 17 Genesis UI panel tests (Motion & Gestures, Speaking Avatar, Teaching Studio).
// Node only: a small DOM shim, a contract-validated mock coordinator, no network, no browser.
// Run: node --test scaffold/interface/genesis/focus17-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import * as focus17 from './focus17-panels.mjs'
import { createMotionPanel, createAvatarPanel, createTeachPanel, createScope, plotToCanvas } from './focus17-panels.mjs'

// ---------------------------------------------------------------- DOM shim
const registry = {}
const TRAPS = ['innerHTML', 'outerHTML']
function makeEl(tag) {
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), attributes: {}, childNodes: [], parent: null,
    listeners: [], style: {}, onclick: null, onchange: null, hidden: false, disabled: false, value: '', options: [],
  }
  for (const trap of TRAPS) {
    Object.defineProperty(node, trap, { get: () => '', set() { throw new Error('XSS violation: ' + trap + ' assignment') }, configurable: true })
  }
  node.insertAdjacentHTML = () => { throw new Error('XSS violation: insertAdjacentHTML') }
  Object.defineProperty(node, 'id', {
    get() { return node.attributes.id ?? '' },
    set(v) { node.attributes.id = String(v); registry[v] = node },
    configurable: true,
  })
  Object.defineProperty(node, 'textContent', {
    get() { return node.childNodes.map((c) => (c.nodeType === 3 ? c.data : c.textContent)).join('') },
    set(v) { for (const c of node.childNodes) c.parent = null; node.childNodes = String(v) === '' ? [] : [{ nodeType: 3, data: String(v), parent: node }] },
    configurable: true,
  })
  Object.defineProperty(node, 'children', { get: () => node.childNodes.filter((c) => c.nodeType === 1) })
  const detach = (k) => { if (k.parent) k.parent.childNodes = k.parent.childNodes.filter((c) => c !== k); k.parent = null }
  node.append = (...kids) => {
    for (const k of kids) {
      const c = k && typeof k === 'object' && typeof k.nodeType === 'number' ? k : { nodeType: 3, data: String(k), parent: null }
      detach(c)
      c.parent = node
      node.childNodes.push(c)
    }
  }
  node.replaceChildren = (...kids) => { for (const c of node.childNodes) c.parent = null; node.childNodes = []; node.append(...kids) }
  node.add = (opt) => node.append(opt)
  node.setAttribute = (k, v) => { node.attributes[k] = String(v); if (k === 'id') registry[v] = node }
  node.getAttribute = (k) => (Object.prototype.hasOwnProperty.call(node.attributes, k) ? node.attributes[k] : null)
  node.addEventListener = (type, fn, capture = false) => { node.listeners.push({ type, fn, capture: capture === true }) }
  node.focus = () => {}
  node.click = () => {
    const path = []
    for (let n = node; n; n = n.parent) path.push(n)
    const chain = path.slice().reverse()
    for (const n of chain) for (const l of n.listeners) if (l.type === 'click' && l.capture) l.fn({ target: node })
    for (const l of node.listeners) if (l.type === 'click' && !l.capture) l.fn({ target: node })
    const out = node.onclick ? node.onclick() : undefined
    for (const n of path.slice(1)) for (const l of n.listeners) if (l.type === 'click' && !l.capture) l.fn({ target: node })
    return out
  }
  return node
}
const recorderCtx = () => {
  const calls = []
  const target = { calls }
  return new Proxy(target, {
    get(t, key) { if (key in t) return t[key]; return (...a) => { calls.push([key, ...a]) } },
    set(t, key, v) { t[key] = v; return true },
  })
}
globalThis.document = {
  createElement(tag) {
    const n = makeEl(tag)
    if (n.tagName === 'CANVAS') { const ctx = recorderCtx(); n.ctx = ctx; n.getContext = () => ctx }
    return n
  },
  getElementById(id) { return registry[id] ?? (registry[id] = makeEl('div')) },
}
globalThis.Option = function Option(text, value) { const n = makeEl('option'); n.value = value; n.textContent = text; return n }

const walk = (node, fn) => { fn(node); for (const c of node.childNodes ?? []) if (c.nodeType === 1) walk(c, fn) }
const byId = (root, id) => { let hit = null; walk(root, (n) => { if (!hit && n.attributes.id === id) hit = n }); return hit }
const allNodes = (root) => { const out = []; walk(root, (n) => out.push(n)); return out }
const textOf = (n) => n.textContent
const flush = async () => { for (let i = 0; i < 6; i++) await new Promise((r) => setImmediate(r)) }
const deferred = () => { let resolve; let reject; const promise = new Promise((a, b) => { resolve = a; reject = b }); return { promise, resolve, reject } }

// ---------------------------------------------------------------- contract tools
const GEN = import.meta.dirname
const FIXTURE = resolve(GEN, 'fixtures/focus17-contract.json')
const C = JSON.parse(readFileSync(FIXTURE, 'utf8'))
const clone = (x) => JSON.parse(JSON.stringify(x))

function validate(t, v, path = '$', errs = []) {
  const bad = (m) => errs.push(path + ': ' + m)
  if (typeof t === 'string') {
    if (t === 'str') { if (typeof v !== 'string') bad('not a string') }
    else if (t === 'int') { if (typeof v !== 'number' || !Number.isInteger(v)) bad('not an int') }
    else if (t === 'num') { if (typeof v !== 'number' || !Number.isFinite(v)) bad('not a finite number') }
    else if (t === 'bool') { if (typeof v !== 'boolean') bad('not a bool') }
    else if (t === 'null') { if (v !== null) bad('not null') }
    else if (t === 'any') { /* request-only */ }
    else bad('unknown scalar ' + t)
    return errs
  }
  if ('const' in t) { if (JSON.stringify(v) !== JSON.stringify(t.const)) bad('not const ' + JSON.stringify(t.const)); return errs }
  if ('enum' in t) { if (!t.enum.some((e) => e === v)) bad('not in enum'); return errs }
  if ('nullable' in t) { if (v !== null) validate(t.nullable, v, path, errs); return errs }
  if ('ref' in t) return validate(C.types[t.ref], v, path, errs)
  if ('list' in t) {
    if (!Array.isArray(v)) { bad('not a list'); return errs }
    if (t.min !== undefined && v.length < t.min) bad('shorter than ' + t.min)
    if (t.max !== undefined && v.length > t.max) bad('longer than ' + t.max)
    v.forEach((item, i) => validate(t.list, item, path + '[' + i + ']', errs))
    return errs
  }
  if ('tuple' in t) {
    if (!Array.isArray(v) || v.length !== t.tuple.length) { bad('wrong tuple length'); return errs }
    t.tuple.forEach((tt, i) => validate(tt, v[i], path + '[' + i + ']', errs))
    return errs
  }
  if ('map' in t) {
    if (!v || typeof v !== 'object' || Array.isArray(v)) { bad('not a map'); return errs }
    for (const k of Object.keys(v)) validate(t.map, v[k], path + '.' + k, errs)
    return errs
  }
  if ('tagged' in t) {
    if (!v || typeof v !== 'object') { bad('not an object'); return errs }
    const variant = t.variants[v[t.tagged]]
    if (!variant) { bad('unknown tag ' + String(v[t.tagged])); return errs }
    return validate(variant, v, path, errs)
  }
  if ('obj' in t) {
    if (!v || typeof v !== 'object' || Array.isArray(v)) { bad('not an object'); return errs }
    const optional = new Set(t.optional ?? [])
    for (const k of Object.keys(t.obj)) {
      if (k in v) validate(t.obj[k], v[k], path + '.' + k, errs)
      else if (!optional.has(k)) bad('missing ' + k)
    }
    if (!t.open) for (const k of Object.keys(v)) if (!(k in t.obj)) bad('extra key ' + k)
    return errs
  }
  bad('unknown type form')
  return errs
}

// An object that throws when code reads a key the contract does not declare.
function strict(x) {
  if (Array.isArray(x)) return new Proxy(x.map(strict), {})
  if (x && typeof x === 'object') {
    const target = {}
    for (const k of Object.keys(x)) target[k] = strict(x[k])
    return new Proxy(target, {
      get(t, key, r) {
        if (typeof key === 'symbol' || key in t || key === 'then' || key === 'toJSON') return Reflect.get(t, key, r)
        throw new Error('read of undeclared key ' + key)
      },
    })
  }
  return x
}

const byClient = {}
for (const [route, r] of Object.entries(C.routes)) byClient[r.client] = { route, ...r }
const exRes = (client, name) => clone(byClient[client].examples.find((e) => e.name === name).response)
const httpError = (status, detail) => Object.assign(new Error(detail), { status })
const exThrow = (client, name) => {
  const e = byClient[client].examples.find((x) => x.name === name)
  throw httpError(e.status ?? 200, e.response.detail)
}
const GET_ARG = { f17TeachCourse: 'str', f17TeachCardsDue: 'str' }

function makeCoordinator(script = {}, scope = null) {
  const log = []
  const violations = []
  const coord = { isLive: () => true, log, violations }
  for (const [name, r] of Object.entries(byClient)) {
    coord[name] = async (...args) => {
      const entry = { name, args: clone(args), gen: scope ? scope.gen : null }
      log.push(entry)
      if (name in GET_ARG) {
        if (typeof args[0] !== 'string') violations.push(name + ': argument is not a string')
      } else if (r.body) {
        for (const m of validate(r.body, args[0])) violations.push(name + ' request ' + m)
      } else if (args.length) violations.push(name + ': unexpected argument')
      let out
      if (script[name]) out = await script[name](args, entry)
      else {
        const ok200 = r.examples.filter((e) => (e.status ?? 200) === 200)
        const pick = ok200.find((e) => e.path?.course_id === args[0] || e.query?.deck === args[0]) ?? ok200[0]
        out = exRes(name, pick.name)
      }
      for (const m of validate(r.ok, out)) violations.push(name + ' response ' + m)
      return strict(out)
    }
  }
  return coord
}

// ---------------------------------------------------------------- harness
function avatarStub() {
  const instances = []
  return {
    instances,
    createGlyphAvatar(opts) {
      const inst = { opts, calls: [], destroyed: false }
      inst.speak = (frames) => { inst.calls.push(['speak', frames]); return Promise.resolve('completed') }
      inst.stop = () => { inst.calls.push(['stop']) }
      inst.pose = (v) => { inst.calls.push(['pose', v]) }
      inst.destroy = () => { inst.destroyed = true; inst.calls.push(['destroy']) }
      instances.push(inst)
      return inst
    },
  }
}

async function build({ script = {}, avatar = true, coordinator = true } = {}) {
  const scope = createScope()
  const saves = []
  const stub = avatarStub()
  const coord = makeCoordinator(script, scope)
  const api = { scope, download: (...a) => saves.push(a) }
  if (coordinator) api.coordinator = coord
  if (avatar) api.avatar = { createGlyphAvatar: stub.createGlyphAvatar }
  const motion = createMotionPanel(api)
  const avatarPanel = createAvatarPanel(api)
  const teach = createTeachPanel(api)
  const roots = { m: motion.panel()[0], a: avatarPanel.panel()[0], t: teach.panel()[0] }
  await flush()
  coord.log.length = 0
  const h = {
    scope, saves, stub, coord, api, motion, avatarPanel, teach, roots,
    node: (id) => {
      const n = byId(roots.m, id) ?? byId(roots.a, id) ?? byId(roots.t, id)
      assert.ok(n, 'no node ' + id)
      return n
    },
    has: (id) => !!(byId(roots.m, id) ?? byId(roots.a, id) ?? byId(roots.t, id)),
    text: (id) => textOf(h.node(id)),
    set: (id, value) => { h.node(id).value = value },
    click: async (id) => { await h.node(id).click(); await flush() },
    fire: (id) => { const p = h.node(id).click(); return p },
    calls: (name) => coord.log.filter((c) => c.name === name),
    pick: async (rowId, file) => {
      const rowNode = h.node(rowId)
      rowNode.childNodes[0].click()
      const input = rowNode.childNodes[1]
      input.files = [file]
      await input.onchange()
      await flush()
    },
  }
  return h
}
const file = (text, size) => ({ size: size ?? Buffer.byteLength(text), text: () => Promise.resolve(text) })
const handFile = JSON.stringify(C.examples_wire.hand_file)
const poseFile = JSON.stringify(C.examples_wire.pose_file)
const resultNodes = (h) => [...allNodes(h.roots.m), ...allNodes(h.roots.a), ...allNodes(h.roots.t)].filter((n) => n.attributes['data-state'] !== undefined)

const X51 = /\bstreak|\bcountdown\b|\bbadge|\bfomo\b|\bxp\b|\bleaderboard|\btroph|\bachievement|\bunlock|\blocked\b|overdue|daily bonus|limited time|act now|don't miss|last chance|hurry|\breward|\bprize|level up|prerequisite|\b(your|high|top|final|total)\s+score\b|\b(earn|win|gain|collect|get)\s+(\d+\s+)?(points?|pts|stars?|coins?|gems?)\b|\b\d+\s*%\s*scored?\b|\bscore\s*(of\s*)?\d+\s*%/i

// A full pass over every action, used by several tests.
async function driveAll(h) {
  await h.click('hgF17MotionRefreshBtn')
  await h.click('hgF17MotionCameraOnBtn')
  await h.pick('hgF17MotionHandsFile', file(handFile))
  await h.pick('hgF17MotionPoseFile', file(poseFile))
  await h.click('hgF17MotionKillBtn')
  h.set('hgF17AvatarText', 'hello')
  await h.click('hgF17AvatarRefreshBtn')
  await h.click('hgF17AvatarSpeakBtn')
  await h.click('hgF17TeachRefreshBtn')
  await h.click('hgF17TeachOpen-python-first-steps')
  await h.click('hgF17TeachOpen-lines-and-slopes')
  await h.click('hgF17TeachPackageBtn-slope')
  h.set('hgF17TeachPlotExpr', 'x^2')
  await h.click('hgF17TeachPlotBtn')
  h.set('hgF17TeachDeck', 'maths')
  h.set('hgF17TeachCardFront', 'slope of 2*x+1')
  h.set('hgF17TeachCardBack', '2')
  h.set('hgF17TeachCardTags', 'lines')
  await h.click('hgF17TeachCardAddBtn')
  await h.click('hgF17TeachDueBtn')
  await h.click('hgF17TeachGrade-c-0001-5')
  await h.click('hgF17TeachExportBtn')
}

// ================================================================= 1
test('mocks come from the contract', async () => {
  // self-test: the Proxy throws on an invented key
  const s = strict({ a: 1, list: [{ b: 2 }] })
  assert.equal(s.a, 1)
  assert.equal(s.list[0].b, 2)
  assert.throws(() => s.invented, /undeclared key invented/)
  assert.throws(() => s.list[0].nope, /undeclared key nope/)
  // self-test: the validator
  assert.deepEqual(validate({ obj: { a: 'int' } }, { a: 1 }), [])
  assert.ok(validate({ obj: { a: 'int' } }, { a: 1, extra: 2 }).length, 'extra key rejected')
  assert.ok(validate({ obj: { a: 'int' } }, { a: true }).length, 'bool where int is expected rejected')
  assert.ok(validate('num', true).length)
  assert.ok(validate({ ref: 'Step' }, { id: 'x', kind: 'nope', text: 't' }).length, 'wrong tag rejected')
  assert.ok(validate({ ref: 'Step' }, { id: 'x', kind: 'explain', text: 't' }).length === 0)
  assert.ok(validate({ const: true }, 1).length, 'true is not 1')
  // every 200 example validates against ok; every request against the route body; every error against Error
  for (const r of Object.values(byClient)) {
    for (const e of r.examples) {
      if ((e.status ?? 200) === 200) assert.deepEqual(validate(r.ok, e.response), [], r.client + '/' + e.name)
      else assert.deepEqual(validate(C.types.Error, e.response), [], r.client + '/' + e.name)
      if ((e.status ?? 200) === 200 && e.request && r.body) assert.deepEqual(validate(r.body, e.request), [], r.client + '/' + e.name + ' request')
    }
  }
  // everything the UI sends in a full pass validates
  const h = await build()
  await driveAll(h)
  assert.deepEqual(h.coord.violations, [])
  const seen = new Set(h.coord.log.map((c) => c.name))
  for (const name of ['f17MotionStatus', 'v4SensorToggle', 'v4SensorKill', 'f17MotionDetect', 'f17MotionRepsCount',
    'f17AvatarStatus', 'f17AvatarLipsync', 'f17TeachStatus', 'f17TeachCourse', 'f17TeachExercises', 'f17TeachPlot',
    'f17TeachCardAdd', 'f17TeachCardsDue', 'f17TeachCardReview', 'f17TeachCardsExport', 'f17TeachLessonPackage']) {
    assert.ok(seen.has(name), 'the full pass called ' + name)
  }
  assert.equal(h.saves.length, 0, 'nothing is saved without a Save click')
})

// ================================================================= 2
test('exports, panel roots, unique ids, offline fallback', async () => {
  assert.deepEqual(Object.keys(focus17).sort(), ['createAvatarPanel', 'createMotionPanel', 'createScope', 'createTeachPanel', 'plotToCanvas'])
  const h = await build()
  assert.equal(h.roots.m.getAttribute('data-f17-panel'), 'motionstudio')
  assert.equal(h.roots.a.getAttribute('data-f17-panel'), 'avatarstudio')
  assert.equal(h.roots.t.getAttribute('data-f17-panel'), 'teachstudio')
  for (const key of ['panel', 'dispose', 'reset']) {
    for (const p of [h.motion, h.avatarPanel, h.teach]) assert.equal(typeof p[key], 'function', key)
  }
  assert.equal(h.node('hgF17AvatarCanvas').getAttribute('role'), 'img')
  await h.click('hgF17TeachOpen-python-first-steps')
  const ids = []
  for (const root of Object.values(h.roots)) walk(root, (n) => { if (n.attributes.id) ids.push(n.attributes.id) })
  assert.equal(new Set(ids).size, ids.length, 'ids are unique: ' + ids.filter((x, i) => ids.indexOf(x) !== i))
  for (const id of ['hgF17MotionKill', 'hgF17MotionStatus', 'hgF17MotionDetect', 'hgF17MotionReps', 'hgF17AvatarSpeak', 'hgF17TeachPlot']) assert.ok(h.has(id), id)
  for (const n of resultNodes(h)) {
    assert.ok(n.getAttribute('data-seq') !== null && n.getAttribute('data-state') !== null)
  }

  // offline: no coordinator, a coordinator that is not live, and no avatar module
  for (const api of [{}, { coordinator: { isLive: () => false } }, { coordinator: { isLive: () => true } }]) {
    const panels = [createMotionPanel(api), createAvatarPanel(api), createTeachPanel(api)]
    const roots = panels.map((p) => p.panel()[0])
    await flush()
    for (const id of ['hgF17MotionStatus', 'hgF17AvatarStatus', 'hgF17TeachStatus']) {
      const hit = roots.map((r) => byId(r, id)).find(Boolean)
      assert.match(textOf(hit), /Offline on this device/)
    }
    for (const root of roots) for (const b of allNodes(root).filter((n) => n.tagName === 'BUTTON')) await b.click()
    assert.match(textOf(roots[1]), /Avatar not loaded in this build\./)
    for (const p of panels) { p.reset('guest'); p.dispose() }
  }
  // no avatar module but a live coordinator: the vowel text still shows
  const g = await build({ avatar: false })
  assert.match(textOf(g.roots.a), /Avatar not loaded in this build\./)
  g.set('hgF17AvatarText', 'hello')
  await g.click('hgF17AvatarSpeakBtn')
  assert.match(g.text('hgF17AvatarSpeak'), /Vowels/)
  assert.match(g.text('hgF17AvatarSpeak'), /n e o/)
  assert.equal(g.stub.instances.length, 0)
})

// ================================================================= 3
test('test_motion_status_says_gesture_approval_unavailable', async () => {
  const h = await build()
  const t = h.text('hgF17MotionStatus')
  assert.match(t, /Gesture approval is not available in this build/)
  assert.match(t, /Gestures detected from recorded files only/)
  assert.match(t, /No face, mood or identity inference/)
  assert.match(t, /Live camera capture: NOT_RUN/)
  assert.match(t, /Analysis is closed/)
  const status = exRes('f17MotionStatus', 'status')
  assert.ok(t.includes(status.fast_sam_3d_body.status))
  for (const reason of status.fast_sam_3d_body.block_reasons) assert.ok(t.includes(reason), reason)
  for (const root of Object.values(h.roots)) assert.ok(!/\bapprove[sd]?\b/i.test(textOf(root)), 'no approve wording')
  await driveAll(h)
  for (const root of Object.values(h.roots)) assert.ok(!/\bapprove[sd]?\b/i.test(textOf(root)), 'no approve wording after a full pass')
})

// ================================================================= 4
test('kill bumps scope then calls kill then status', async () => {
  const open = exRes('f17MotionStatus', 'status')
  open.camera.analysis_open = true
  const h = await build({ script: { f17MotionStatus: async () => clone(open) } })
  await h.click('hgF17MotionRefreshBtn')
  assert.match(h.text('hgF17MotionStatus'), /Analysis is open/)
  h.coord.log.length = 0
  const before = h.scope.gen
  await h.click('hgF17MotionKillBtn')
  assert.deepEqual(h.coord.log.map((c) => c.name), ['v4SensorKill', 'f17MotionStatus'])
  assert.ok(h.coord.log[0].gen > before, 'scope was bumped before the kill call')
  assert.deepEqual(h.coord.log[0].args, [{ reason: 'user_kill_switch' }])
  // the fault (still open after the kill) is shown, not hidden
  assert.match(h.text('hgF17MotionStatus'), /Analysis is open/)
  assert.doesNotMatch(h.text('hgF17MotionStatus'), /Analysis is closed/)
  assert.match(h.text('hgF17MotionKill'), /Stop sent\. killed: true/)
  assert.equal(h.node('hgF17MotionKill').getAttribute('data-state'), 'done')
  assert.deepEqual(h.coord.violations, [])
})

// ================================================================= 5
test('test_oversize_file_refused_without_request', async () => {
  const h = await build()
  const TOO_LONG = /This recording is too long for one request\. Record a shorter clip\./
  const cases = []
  // 601 hand frames
  cases.push(['hgF17MotionHandsFile', 'hgF17MotionDetect', file(JSON.stringify({ frames: Array.from({ length: 601 }, (_, i) => ({ t: i / 15, hands: [] })) })), true])
  // 1801 pose frames
  cases.push(['hgF17MotionPoseFile', 'hgF17MotionReps', file(JSON.stringify({ frames: Array.from({ length: 1801 }, (_, i) => ({ t: i / 15, pose: [] })) })), true])
  // a pose file under 2 MiB on disk that re-serialises over 2 MiB: exponent numbers grow (1e20 becomes 21 digits)
  const pt = '[1e20,1e20,1e20]'
  const poseFrame = (i) => '{"t":' + i + ',"pose":[' + Array(33).fill(pt).join(',') + ']}'
  const bigPose = '{"frames":[' + Array.from({ length: 1800 }, (_, i) => poseFrame(i)).join(',') + ']}'
  assert.ok(Buffer.byteLength(bigPose) < 2097152, 'pose file is under 2 MiB on disk')
  assert.ok(Buffer.byteLength(JSON.stringify(JSON.parse(bigPose))) > 2097152, 'pose body is over 2 MiB')
  cases.push(['hgF17MotionPoseFile', 'hgF17MotionReps', file(bigPose), true])
  // a hand file under 1 MiB on disk that re-serialises over 1 MiB
  const hand = '[' + Array(21).fill(pt).join(',') + ']'
  const handFrame = (i) => '{"t":' + i + ',"hands":[' + hand + ',' + hand + ']}'
  const bigHand = '{"frames":[' + Array.from({ length: 600 }, (_, i) => handFrame(i)).join(',') + ']}'
  assert.ok(Buffer.byteLength(bigHand) < 1048576)
  assert.ok(Buffer.byteLength(JSON.stringify(JSON.parse(bigHand))) > 1048576)
  cases.push(['hgF17MotionHandsFile', 'hgF17MotionDetect', file(bigHand), true])
  // multi-byte padding: fewer than 1 MiB of UTF-16 units, more than 1 MiB of UTF-8 bytes. The size the
  // file reports is understated on purpose, so only the encoded-body check can catch it.
  const pad = '€'.repeat(600)
  const padded = JSON.stringify({ frames: Array.from({ length: 600 }, (_, i) => ({ t: i, hands: [], pad })) })
  assert.ok(padded.length < 1048576 && Buffer.byteLength(padded) > 1048576)
  cases.push(['hgF17MotionHandsFile', 'hgF17MotionDetect', file(padded, 1000), true])
  for (const [rowId, nodeId, f] of cases) {
    h.coord.log.length = 0
    await h.pick(rowId, f)
    assert.deepEqual(h.coord.log, [], 'no request for ' + nodeId)
    assert.match(h.text(nodeId), TOO_LONG)
    assert.equal(h.node(nodeId).getAttribute('data-state'), 'error')
  }
  // controls: a good file goes through, a non-landmark file does not
  h.coord.log.length = 0
  await h.pick('hgF17MotionHandsFile', file(handFile))
  assert.equal(h.calls('f17MotionDetect').length, 1)
  await h.pick('hgF17MotionHandsFile', file('{"frames":[{"t":0}]}'))
  await h.pick('hgF17MotionPoseFile', file('not json'))
  assert.equal(h.calls('f17MotionDetect').length, 1)
  assert.equal(h.calls('f17MotionRepsCount').length, 0)
  assert.match(h.text('hgF17MotionReps'), /not a recorded landmark file/)
})

// ================================================================= 6
test('count reps renders count message events; 409 and 423 texts', async () => {
  const reps = exRes('f17MotionRepsCount', 'still')
  reps.count = 3
  reps.message = 'Three clean reps.'
  reps.events = [{ n: 1, t: 0.5 }, { n: 2, t: 1.5 }, { n: 3, t: 2.5 }]
  const h = await build({ script: { f17MotionRepsCount: async () => clone(reps) } })
  h.set('hgF17MotionRepMode', 'pushup')
  await h.pick('hgF17MotionPoseFile', file(poseFile))
  const t = h.text('hgF17MotionReps')
  assert.match(t, /Reps counted: 3/)
  assert.match(t, /Three clean reps\./)
  assert.match(t, /Rep 1 at 0\.5 s/)
  assert.match(t, /Rep 3 at 2\.5 s/)
  assert.deepEqual(h.calls('f17MotionRepsCount')[0].args[0].mode, 'pushup')

  const closed = await build({ script: { f17MotionRepsCount: async () => exThrow('f17MotionRepsCount', 'closed') } })
  await closed.pick('hgF17MotionPoseFile', file(poseFile))
  assert.match(closed.text('hgF17MotionReps'), /Camera is off or was stopped\./)
  assert.ok(closed.text('hgF17MotionReps').includes(C.details.motion_closed))
  const stopped = await build({ script: { f17MotionRepsCount: async () => exThrow('f17MotionRepsCount', 'stopped') } })
  await stopped.pick('hgF17MotionPoseFile', file(poseFile))
  assert.match(stopped.text('hgF17MotionReps'), /STOP is on\./)
  assert.equal(stopped.node('hgF17MotionReps').getAttribute('data-state'), 'error')
})

// ================================================================= 7
test('test_delayed_speak_then_stop_never_speaks', async () => {
  const gate = deferred()
  const h = await build({ script: { f17AvatarLipsync: async () => { await gate.promise; return exRes('f17AvatarLipsync', 'hello') } } })
  h.set('hgF17AvatarText', 'hello')
  const pending = h.fire('hgF17AvatarSpeakBtn')
  await flush()
  assert.equal(h.node('hgF17AvatarSpeak').getAttribute('data-state'), 'busy')
  await h.click('hgF17AvatarStopBtn')
  gate.resolve()
  await pending
  await flush()
  const puppet = h.stub.instances[0]
  assert.ok(puppet.calls.some((c) => c[0] === 'stop'))
  assert.ok(!puppet.calls.some((c) => c[0] === 'speak'), 'speak was never called')
  assert.equal(h.node('hgF17AvatarSpeak').getAttribute('data-state'), 'idle')
  assert.equal(h.text('hgF17AvatarSpeak'), '')
  // control: without a Stop the same response speaks, and the vowel text shows
  const ok = await build()
  ok.set('hgF17AvatarText', 'hello')
  await ok.click('hgF17AvatarSpeakBtn')
  const speaks = ok.stub.instances[0].calls.filter((c) => c[0] === 'speak')
  assert.equal(speaks.length, 1)
  assert.deepEqual(speaks[0][1], exRes('f17AvatarLipsync', 'hello').frames)
  assert.match(ok.text('hgF17AvatarSpeak'), /n e o/)
})

// ================================================================= 8
test('test_scope_bumps_on_stop_kill_dispose_reset', async () => {
  // the scope itself
  const s = createScope()
  assert.equal(s.gen, 0)
  const tok = s.capture()
  assert.ok(s.live(tok))
  assert.equal(s.bump('x'), 1)
  assert.equal(s.gen, 1)
  assert.ok(!s.live(tok))
  assert.ok(s.live(s.capture()))
  assert.ok(!s.live(null))

  // every event raises gen, and what was captured earlier is dropped
  const events = [
    ['stop', (h) => h.click('hgF17AvatarStopBtn')],
    ['kill', (h) => h.click('hgF17MotionKillBtn')],
    ['dispose', (h) => h.teach.dispose()],
    ['reset profile', (h) => h.teach.reset('profile')],
    ['reset guest', (h) => h.avatarPanel.reset('guest')],
  ]
  for (const [name, fire] of events) {
    const gates = { lipsync: deferred(), plot: deferred(), detect: deferred(), export: deferred() }
    const h = await build({
      script: {
        f17AvatarLipsync: async () => { await gates.lipsync.promise; return exRes('f17AvatarLipsync', 'hello') },
        f17TeachPlot: async () => { await gates.plot.promise; return exRes('f17TeachPlot', 'parabola') },
        f17MotionDetect: async () => { await gates.detect.promise; return exRes('f17MotionDetect', 'one_confirm') },
        f17TeachCardsExport: async () => { await gates.export.promise; return exRes('f17TeachCardsExport', 'exported') },
      },
    })
    h.set('hgF17AvatarText', 'hello')
    h.set('hgF17TeachPlotExpr', 'x^2')
    h.set('hgF17TeachDeck', 'maths')
    const pend = [h.fire('hgF17AvatarSpeakBtn'), h.fire('hgF17TeachPlotBtn'), h.fire('hgF17TeachExportBtn')]
    const detectUpload = h.pick('hgF17MotionHandsFile', file(handFile))
    await flush()
    const before = h.scope.gen
    await fire(h)
    assert.ok(h.scope.gen > before, name + ' raised gen')
    for (const g of Object.values(gates)) g.resolve()
    await Promise.all(pend)
    await detectUpload
    await flush()
    assert.ok(!h.stub.instances[0].calls.some((c) => c[0] === 'speak'), name + ': no speak')
    assert.deepEqual(h.saves, [], name + ': no download')
    for (const id of ['hgF17AvatarSpeak', 'hgF17TeachPlot', 'hgF17TeachExport', 'hgF17MotionDetect']) {
      assert.ok(!/Vowels|Graph of|Deck export|Gestures found/.test(h.text(id)), name + ': ' + id + ' not rendered')
      assert.notEqual(h.node(id).getAttribute('data-state'), 'busy', name + ': ' + id + ' not stuck busy')
    }
  }
})

// ================================================================= 9
test('test_dispose_destroys_puppet_and_drops_late_plot', async () => {
  const gate = deferred()
  const h = await build({ script: { f17TeachPlot: async () => { await gate.promise; return exRes('f17TeachPlot', 'parabola') } } })
  h.set('hgF17TeachPlotExpr', 'x^2')
  const pending = h.fire('hgF17TeachPlotBtn')
  await flush()
  h.avatarPanel.dispose()
  h.teach.dispose()
  assert.equal(h.stub.instances[0].destroyed, true)
  gate.resolve()
  await pending
  await flush()
  assert.equal(h.text('hgF17TeachPlot'), '')
  assert.equal(h.node('hgF17TeachPlot').getAttribute('data-state'), 'idle')
  assert.equal(allNodes(h.node('hgF17TeachPlot')).filter((n) => n.tagName === 'CANVAS').length, 0)
  // a new panel() after dispose builds a fresh puppet that works
  h.avatarPanel.panel()
  await flush()
  assert.equal(h.stub.instances.length, 2)
  assert.equal(h.stub.instances[1].destroyed, false)
})

// ================================================================= 10
test('test_reset_profile_clears_private_panels_and_drops_late_responses', async () => {
  const gate = deferred()
  let n = 0
  const h = await build({ script: { f17TeachPlot: async () => { n += 1; if (n === 2) await gate.promise; return exRes('f17TeachPlot', 'parabola') } } })
  await driveAll(h)
  h.set('hgF17TeachPlotExpr', 'x^2')
  const pending = h.fire('hgF17TeachPlotBtn')
  await flush()
  // private state exists before the reset
  assert.match(h.text('hgF17TeachCardsDue'), /Ready to review/)
  const saveButton = h.node('hgF17TeachExportSave')
  const packageHtml = h.node('hgF17TeachSaveHtml')
  h.teach.reset('profile')
  h.avatarPanel.reset('profile')
  h.motion.reset('profile')
  gate.resolve()
  await pending
  await flush()
  for (const id of ['hgF17TeachDeck', 'hgF17TeachCardFront', 'hgF17TeachCardBack', 'hgF17TeachCardTags', 'hgF17TeachPlotExpr', 'hgF17AvatarText']) {
    assert.equal(h.node(id).value, '', id + ' is empty')
  }
  for (const n2 of resultNodes(h).filter((x) => x.className === 'f17-result')) {
    assert.equal(n2.getAttribute('data-state'), 'idle', n2.attributes.id + ' idle')
    assert.equal(textOf(n2), '', n2.attributes.id + ' empty')
  }
  assert.equal(allNodes(h.roots.t).filter((x) => x.className === 'f17-card').length, 0, 'due cards are gone')
  assert.equal(allNodes(h.roots.t).filter((x) => x.tagName === 'CANVAS').length, 0, 'late plot never drew')
  // old save buttons do nothing now
  h.saves.length = 0
  saveButton.click()
  packageHtml.click()
  assert.deepEqual(h.saves, [])
  assert.ok(h.stub.instances[0].calls.some((c) => c[0] === 'stop'))
})

// ================================================================= 11
test('test_busy_asserted_inside_mock_at_dispatch', async () => {
  const seen = {}
  let h
  const probe = (key, id) => () => { seen[key] = { state: h.node(id).getAttribute('data-state'), seq: h.node(id).getAttribute('data-seq'), text: h.text(id) } }
  const script = {
    f17TeachPlot: async () => { probe('plot', 'hgF17TeachPlot')(); return exRes('f17TeachPlot', 'parabola') },
    f17AvatarLipsync: async () => { probe('speak', 'hgF17AvatarSpeak')(); return exRes('f17AvatarLipsync', 'hello') },
    v4SensorKill: async () => { probe('kill', 'hgF17MotionKill')(); return exRes('v4SensorKill', 'killed') },
    f17MotionRepsCount: async () => { probe('reps', 'hgF17MotionReps')(); return exRes('f17MotionRepsCount', 'still') },
  }
  h = await build({ script })
  h.set('hgF17TeachPlotExpr', 'x^2')
  await h.click('hgF17TeachPlotBtn')
  h.set('hgF17AvatarText', 'hello')
  await h.click('hgF17AvatarSpeakBtn')
  await h.click('hgF17MotionKillBtn')
  await h.pick('hgF17MotionPoseFile', file(poseFile))
  for (const key of ['plot', 'speak', 'kill', 'reps']) {
    assert.equal(seen[key].state, 'busy', key + ' is busy inside the mock')
    assert.equal(seen[key].seq, '1', key + ' data-seq was already bumped')
    assert.equal(seen[key].text, '', key + ' text was already cleared')
  }
  await h.click('hgF17TeachPlotBtn')
  assert.equal(seen.plot.seq, '2')
  assert.equal(h.node('hgF17TeachPlot').getAttribute('data-seq'), '2')
  assert.equal(h.node('hgF17TeachPlot').getAttribute('data-state'), 'done')
})

// ================================================================= 12
test('two quick clicks render only the second', async () => {
  for (const order of [[0, 1], [1, 0]]) {
    const gates = [deferred(), deferred()]
    const answers = [exRes('f17TeachPlot', 'gap'), exRes('f17TeachPlot', 'parabola')]
    let n = 0
    const h = await build({ script: { f17TeachPlot: async () => { const i = n++; await gates[i].promise; return clone(answers[i]) } } })
    h.set('hgF17TeachPlotExpr', '1/x')
    const a = h.fire('hgF17TeachPlotBtn')
    await flush()
    h.set('hgF17TeachPlotExpr', 'x^2')
    const b = h.fire('hgF17TeachPlotBtn')
    await flush()
    assert.equal(h.node('hgF17TeachPlot').getAttribute('data-seq'), '2')
    for (const i of order) { gates[i].resolve(); await flush() }
    await Promise.all([a, b])
    const t = h.text('hgF17TeachPlot')
    assert.match(t, /Graph of x \*\* 2/)
    assert.doesNotMatch(t, /Graph of 1 \/ x/)
    assert.equal(h.node('hgF17TeachPlot').getAttribute('data-seq'), '2')
    assert.equal(h.node('hgF17TeachPlot').getAttribute('data-state'), 'done')
    assert.equal(allNodes(h.node('hgF17TeachPlot')).filter((x) => x.tagName === 'TR').length, 1 + 5, 'the second plot has 5 rows plus the header')
  }
})

// ================================================================= 13
test('exercises show NOT_RUN and the reason; no Run button', async () => {
  const h = await build()
  await h.click('hgF17TeachOpen-python-first-steps')
  const course = exRes('f17TeachCourse', 'python')
  const exercises = exRes('f17TeachExercises', 'list').exercises
  const reason = exRes('f17TeachStatus', 'status').code_sandbox.reason
  const steps = allNodes(h.node('hgF17TeachCourse')).filter((n) => n.className === 'f17-step')
  const codeSteps = course.course.lessons[0].steps.filter((s) => s.kind === 'code')
  assert.equal(codeSteps.length, 2)
  for (const step of codeSteps) {
    const ex = exercises.find((e) => e.id === step.exercise_id)
    const box = steps.find((s) => textOf(s).includes(ex.title))
    assert.ok(box, 'step shows ' + ex.title)
    const t = textOf(box)
    assert.ok(t.includes(ex.prompt))
    assert.ok(t.includes(ex.starter))
    assert.match(t, /Running code: NOT_RUN in this build/)
    assert.ok(t.includes(reason))
  }
  for (const root of Object.values(h.roots)) {
    for (const b of allNodes(root).filter((n) => n.tagName === 'BUTTON')) {
      assert.doesNotMatch(textOf(b), /\brun\b/i, 'no Run button: ' + textOf(b))
    }
  }
  assert.ok(!allNodes(h.roots.t).some((n) => n.attributes.type === 'checkbox' || n.type === 'checkbox'), 'no done checkboxes')
})

// ================================================================= 14
test('plot segments and nothing-to-draw', () => {
  const strokes = (name) => {
    const ctx = recorderCtx()
    const segments = plotToCanvas(ctx, exRes('f17TeachPlot', name), { width: 320, height: 200 })
    return { segments, strokes: ctx.calls.filter((c) => c[0] === 'stroke').length, calls: ctx.calls }
  }
  const parabola = strokes('parabola')
  assert.equal(parabola.strokes, 1)
  assert.equal(parabola.segments, 1)
  assert.equal(parabola.calls.filter((c) => c[0] === 'lineTo').length, 5 + 0, 'one lineTo per point (the first doubles as a dot)')
  const gap = strokes('gap')
  assert.equal(gap.strokes, 2)
  assert.equal(gap.segments, 2)
  const nothing = strokes('nothing')
  assert.equal(nothing.strokes, 0)
  assert.equal(nothing.segments, 0)
  assert.equal(plotToCanvas(null, exRes('f17TeachPlot', 'parabola'), { width: 10, height: 10 }), 0)
  // every drawn coordinate stays inside the canvas
  for (const [name, x, y] of parabola.calls.filter((c) => c[0] === 'moveTo' || c[0] === 'lineTo')) {
    assert.ok(x >= 0 && x <= 320 && y >= 0 && y <= 200, name + ' in range')
  }
})

// ================================================================= 15
test('export and package save via download only while live', async () => {
  const h = await build()
  h.set('hgF17TeachDeck', 'maths')
  await h.click('hgF17TeachExportBtn')
  const exp = exRes('f17TeachCardsExport', 'exported')
  assert.match(h.text('hgF17TeachExport'), new RegExp('Rows: ' + exp.rows))
  assert.match(h.text('hgF17TeachExport'), new RegExp('Bytes: ' + exp.bytes))
  assert.deepEqual(h.saves, [], 'nothing saved before the click')
  await h.click('hgF17TeachExportSave')
  assert.deepEqual(h.saves, [[exp.filename, exp.text]])

  await h.click('hgF17TeachOpen-lines-and-slopes')
  await h.click('hgF17TeachPackageBtn-slope')
  const pkg = exRes('f17TeachLessonPackage', 'packaged')
  assert.deepEqual(h.calls('f17TeachLessonPackage')[0].args, [{ course_id: 'lines-and-slopes', lesson_id: 'slope' }])
  const t = h.text('hgF17TeachPackage')
  assert.ok(t.includes(pkg.csp))
  assert.match(t, /Language: en; headings in order: true; images without text: 0; text version: true/)
  h.saves.length = 0
  await h.click('hgF17TeachSaveHtml')
  await h.click('hgF17TeachSaveText')
  assert.deepEqual(h.saves.map((s) => s.slice(0, 2)), [[pkg.filename_html, pkg.html], [pkg.filename_txt, pkg.txt]])
  assert.equal(h.saves[0][2], 'text/html')

  // a reset before the response: no Save button appears, and nothing downloads
  const gate = deferred()
  const late = await build({ script: { f17TeachCardsExport: async () => { await gate.promise; return exRes('f17TeachCardsExport', 'exported') } } })
  late.set('hgF17TeachDeck', 'maths')
  const pending = late.fire('hgF17TeachExportBtn')
  await flush()
  late.teach.reset('guest')
  gate.resolve()
  await pending
  await flush()
  assert.equal(allNodes(late.node('hgF17TeachExport')).some((n) => n.attributes.id === 'hgF17TeachExportSave'), false)
  assert.deepEqual(late.saves, [])
  // a reset after the response: the old button does nothing
  const done = await build()
  done.set('hgF17TeachDeck', 'maths')
  await done.click('hgF17TeachExportBtn')
  const old = done.node('hgF17TeachExportSave')
  done.teach.reset('profile')
  await old.click()
  assert.deepEqual(done.saves, [])
  // a kill or stop raises the shared scope without clearing the panel: the save is refused while the scope has moved on
  const moved = await build()
  moved.set('hgF17TeachDeck', 'maths')
  await moved.click('hgF17TeachExportBtn')
  await moved.click('hgF17MotionKillBtn')
  await moved.node('hgF17TeachExportSave').click()
  assert.deepEqual(moved.saves, [])
})

// ================================================================= 16
test('test_calm_error_renders_calm_text', async () => {
  const h = await build({ script: { f17TeachCardAdd: async () => { throw httpError(400, C.details.calm) } } })
  h.set('hgF17TeachDeck', 'maths')
  h.set('hgF17TeachCardFront', 'Earn XP fast')
  h.set('hgF17TeachCardBack', 'x')
  await h.click('hgF17TeachCardAddBtn')
  assert.equal(h.text('hgF17TeachCardAdd'), C.details.calm)
  assert.equal(h.node('hgF17TeachCardAdd').getAttribute('data-state'), 'error')
  assert.ok(!X51.test(h.text('hgF17TeachCardAdd')), 'the calm text passes the X51 regex')
  assert.ok(h.text('hgF17TeachCardFront') === '' && h.node('hgF17TeachCardFront').value === 'Earn XP fast', 'the person keeps what they typed')
  assert.match('Earn XP fast', X51)
})

// ================================================================= 17
test('XSS renders literally', async () => {
  const evil = '<img src=x onerror=alert(1)><script>globalThis.__f17Xss=1</script>'
  const status = exRes('f17MotionStatus', 'status')
  status.fast_sam_3d_body.block_reasons = [evil]
  const teachStatus = exRes('f17TeachStatus', 'status')
  teachStatus.code_sandbox.reason = evil
  teachStatus.courses[0].title = evil
  const course = exRes('f17TeachCourse', 'python')
  course.course.title = evil
  course.course.summary = evil
  course.course.lessons[0].title = evil
  course.course.lessons[0].steps[0].text = evil
  course.course.lessons[0].steps[0].id = evil
  course.course.lessons[0].steps[3].front = evil
  course.course.lessons[0].steps[3].back = evil
  const exercises = exRes('f17TeachExercises', 'list')
  exercises.exercises[0].title = evil
  exercises.exercises[0].starter = evil
  const lines = exRes('f17TeachCourse', 'lines')
  lines.course.lessons[0].steps[2].alt = evil
  const h = await build({
    script: {
      f17MotionStatus: async () => clone(status),
      f17TeachStatus: async () => clone(teachStatus),
      f17TeachCourse: async (args) => clone(args[0] === 'lines-and-slopes' ? lines : course),
      f17TeachExercises: async () => clone(exercises),
      f17MotionRepsCount: async () => { throw httpError(409, evil) },
    },
  })
  await h.pick('hgF17MotionPoseFile', file(poseFile))
  await h.click('hgF17TeachOpen-python-first-steps')
  assert.ok(h.text('hgF17MotionStatus').includes(evil))
  assert.ok(h.text('hgF17MotionReps').includes(evil))
  assert.ok(h.text('hgF17TeachStatus').includes(evil))
  assert.ok(h.text('hgF17TeachCourse').includes(evil))
  await h.click('hgF17TeachRefreshBtn')
  await h.click('hgF17TeachOpen-lines-and-slopes')
  await h.click('hgF17Step-lines-and-slopes-graph-plotBtn')
  const canvas = allNodes(h.node('hgF17TeachCourse')).find((n) => n.tagName === 'CANVAS')
  assert.equal(canvas.getAttribute('aria-label'), evil, 'alt text is an attribute value, not markup')
  assert.equal(globalThis.__f17Xss, undefined)
  const forbidden = new Set(['SCRIPT', 'IMG', 'SVG', 'IFRAME', 'A', 'OBJECT', 'EMBED'])
  for (const root of Object.values(h.roots)) {
    for (const n of allNodes(root)) {
      assert.ok(!forbidden.has(n.tagName), 'no dangerous tag: ' + n.tagName)
      if (n.attributes.id) assert.match(n.attributes.id, /^[A-Za-z0-9_-]+$/, 'ids are safe')
    }
  }
})

// ================================================================= 18
test('static policy', async () => {
  const src = readFileSync(resolve(GEN, 'focus17-panels.mjs'), 'utf8')
  assert.match(src, /^\/\/ Charter: .*HANDSFREE_LEVEL = H3/)
  const imports = [...src.matchAll(/^\s*import\s+[^;]+?\s+from\s+['"]([^'"]+)['"]/gm)].map((m) => m[1])
  assert.deepEqual(imports, ['./controls.mjs'])
  const banned = {
    innerHTML: /innerHTML/, outerHTML: /outerHTML/, insertAdjacentHTML: /insertAdjacentHTML/, 'document.write': /document\.write/,
    eval: /\beval\b/, 'new Function': /\bnew\s+Function\b/, fetch: /\bfetch\b/, XMLHttpRequest: /XMLHttpRequest/, WebSocket: /WebSocket/,
    setInterval: /setInterval/, setTimeout: /setTimeout/, getUserMedia: /getUserMedia/, Worker: /\bWorker\b/,
    webgl: /getContext\(\s*['"]webgl/, FaceLandmarker: /FaceLandmarker/, mediapipe: /mediapipe/i,
  }
  for (const [name, re] of Object.entries(banned)) assert.ok(!re.test(src), 'source has no ' + name)
  assert.ok(!/[a-z][a-z0-9+.-]*:\/\/\S/i.test(src) && !/\bwww\./i.test(src), 'zero URLs')
  assert.ok(!X51.test(src), 'source passes the X51 regex: ' + (X51.exec(src) ?? [''])[0])
  // rendered UI chrome after a full pass (the fixtures here carry only calm wording)
  const h = await build()
  await driveAll(h)
  for (const root of Object.values(h.roots)) {
    const m = X51.exec(textOf(root))
    assert.equal(m, null, 'rendered text passes X51: ' + (m && m[0]))
  }
  for (const root of Object.values(h.roots)) {
    for (const n of allNodes(root)) {
      for (const v of Object.values(n.attributes)) assert.ok(!X51.test(v), 'attribute passes X51: ' + v)
    }
  }
})

// ================================================================= 19
test('fixture hash equals PINS.sha256', () => {
  const PINNED = '6a2dd6777327e9d1057207986f131db673a06a593fa81ec1c1a2b975bb927c12'
  const actual = createHash('sha256').update(readFileSync(FIXTURE)).digest('hex')
  assert.equal(actual, PINNED)
  const pins = readFileSync('D:/hive-work/focus17-briefs/wave0/PINS.sha256', 'utf8').split(/\r?\n/)
  const line = pins.find((l) => /\bfocus17-contract\.json\b/.test(l) && !/\bfixtures\//.test(l))
  assert.ok(line, 'PINS.sha256 lists focus17-contract.json')
  assert.equal(line.trim().split(/\s+/)[0], actual)
})

// ================================================================= 20
test('test_pending_file_read_and_private_reset', async () => {
  const motionTransitions = {
    kill: (h) => h.click('hgF17MotionKillBtn'),
    dispose: async (h) => { h.motion.dispose(); h.teach.dispose(); h.avatarPanel.dispose() },
    reset: async (h) => { h.motion.reset('profile'); h.teach.reset('profile'); h.avatarPanel.reset('profile') },
  }
  const sensorCalls = (h) => h.coord.log.filter((c) => c.name === 'f17MotionDetect' || c.name === 'f17MotionRepsCount').length
  for (const [name, transition] of Object.entries(motionTransitions)) {
    for (const [rowId, text] of [['hgF17MotionHandsFile', handFile], ['hgF17MotionPoseFile', poseFile]]) {
      const h = await build()
      // private state to be cleared
      h.set('hgF17TeachDeck', 'maths')
      h.set('hgF17TeachCardFront', 'front')
      h.set('hgF17TeachCardBack', 'back')
      h.set('hgF17TeachCardTags', 'a,b')
      h.set('hgF17TeachPlotExpr', 'x^2')
      h.set('hgF17AvatarText', 'hello')
      await h.click('hgF17TeachDueBtn')
      await h.click('hgF17TeachExportBtn')
      const save = h.node('hgF17TeachExportSave')
      // the person activates the file control; the file read is still pending
      const gate = deferred()
      const rowNode = h.node(rowId)
      rowNode.childNodes[0].click()
      const input = rowNode.childNodes[1]
      input.files = [{ size: Buffer.byteLength(text), text: () => gate.promise }]
      const reading = input.onchange()
      await flush()
      h.coord.log.length = 0
      await transition(h)
      gate.resolve(text)
      await reading
      await flush()
      assert.equal(sensorCalls(h), 0, name + '/' + rowId + ': no request after the read')
      if (name !== 'kill') {
        for (const id of ['hgF17TeachDeck', 'hgF17TeachCardFront', 'hgF17TeachCardBack', 'hgF17TeachCardTags', 'hgF17TeachPlotExpr', 'hgF17AvatarText']) {
          assert.equal(h.node(id).value, '', name + ': ' + id + ' is empty')
        }
        for (const n of resultNodes(h).filter((x) => x.className === 'f17-result')) {
          assert.equal(n.getAttribute('data-state'), 'idle', name + ': ' + n.attributes.id + ' idle')
          assert.equal(textOf(n), '')
        }
        h.saves.length = 0
        save.click()
        assert.deepEqual(h.saves, [], name + ': no saved export remains')
      }
      if (name === 'dispose') {
        h.avatarPanel.panel()
        await flush()
        h.set('hgF17AvatarText', 'hello again')
        await h.click('hgF17AvatarSpeakBtn')
        assert.equal(h.stub.instances.length, 2)
        assert.equal(h.stub.instances[1].calls.filter((c) => c[0] === 'speak').length, 1, 'the new puppet speaks')
        assert.ok(h.stub.instances[0].destroyed)
      }
    }
  }
  // both file types are judged on the full encoded request body, after a live read
  const h = await build()
  const pt = '[1e20,1e20,1e20]'
  const bigPose = '{"frames":[' + Array.from({ length: 1800 }, (_, i) => '{"t":' + i + ',"pose":[' + Array(33).fill(pt).join(',') + ']}').join(',') + ']}'
  const hand = '[' + Array(21).fill(pt).join(',') + ']'
  const bigHand = '{"frames":[' + Array.from({ length: 600 }, (_, i) => '{"t":' + i + ',"hands":[' + hand + ',' + hand + ']}').join(',') + ']}'
  h.coord.log.length = 0
  await h.pick('hgF17MotionHandsFile', file(bigHand))
  await h.pick('hgF17MotionPoseFile', file(bigPose))
  assert.equal(sensorCalls(h), 0)
  assert.match(h.text('hgF17MotionDetect'), /too long for one request/)
  assert.match(h.text('hgF17MotionReps'), /too long for one request/)
  // and a read that was never preceded by an activation sends nothing
  const rowNode = h.node('hgF17MotionHandsFile')
  rowNode.childNodes[1].files = [file(handFile)]
  await rowNode.childNodes[1].onchange()
  await flush()
  assert.equal(sensorCalls(h), 0)
})

// ================================================================= 21
test('test_calm_math_and_grammar_compatible_corpus', async () => {
  const accepted = ['z-score', 'score the line', 'points on the line', '90% confidence interval', 'rank of a matrix']
  const refused = ['Earn XP fast', 'Unlock the next level', 'Collect 50 points today', 'Your score: 90%', 'Hurry, last chance']
  for (const phrase of accepted) assert.ok(!X51.test(phrase), phrase + ' is accepted prose')
  for (const phrase of refused) assert.match(phrase, X51)

  const course = exRes('f17TeachCourse', 'lines')
  course.course.lessons[0].steps = [
    { id: 'a', kind: 'explain', text: 'Compute the ' + accepted[0] + ' and ' + accepted[1] + '.' },
    { id: 'b', kind: 'explain', text: 'Mark ' + accepted[2] + '; read the ' + accepted[3] + '; find the ' + accepted[4] + '.' },
    { id: 'c', kind: 'card', text: 'Remember this.', front: accepted[0], back: accepted[2] },
  ]
  const due = exRes('f17TeachCardsDue', 'one')
  due.cards[0].front = accepted[4]
  due.cards[0].back = accepted[3]
  const h = await build({
    script: {
      f17TeachCourse: async () => clone(course),
      f17TeachCardsDue: async () => clone(due),
      f17TeachCardAdd: async () => { throw httpError(400, C.details.calm) },
    },
  })
  await h.click('hgF17TeachOpen-lines-and-slopes')
  h.set('hgF17TeachDeck', 'maths')
  await h.click('hgF17TeachDueBtn')
  const t = textOf(h.roots.t)
  for (const phrase of accepted) assert.ok(t.includes(phrase), 'verbatim: ' + phrase)
  assert.equal(X51.exec(t), null, 'rendered text passes: ' + (X51.exec(t) ?? [''])[0])
  // refused prose is not echoed; the calm text renders instead
  for (const phrase of refused) {
    h.set('hgF17TeachCardFront', phrase)
    h.set('hgF17TeachCardBack', 'x')
    await h.click('hgF17TeachCardAddBtn')
    assert.equal(h.text('hgF17TeachCardAdd'), C.details.calm)
    assert.ok(!h.text('hgF17TeachCardAdd').includes(phrase))
    assert.ok(!X51.test(h.text('hgF17TeachCardAdd')))
  }
})

test('the file read belongs to the activation that began it, including after cancellation', async () => {
  for (const [row, text, method] of [
    ['hgF17MotionPoseFile', poseFile, 'f17MotionRepsCount'],
    ['hgF17MotionHandsFile', handFile, 'f17MotionDetect'],
  ]) for (const transition of ['profile', 'kill', 'dispose', 'cancel', 'reselect']) for (const oldFirst of [true, false]) {
    const h = await build()
    const pending = deferred(), next = deferred()
    const old = h.pick(row, { size: text.length, text: () => pending.promise })
    if (transition === 'profile') h.motion.reset('profile')
    if (transition === 'kill') await h.click('hgF17MotionKillBtn')
    if (transition === 'dispose') { h.motion.dispose(); h.motion.panel() }
    const [btn, input] = h.node(row).childNodes
    if (transition === 'cancel') {
      btn.click()
      input.oncancel()
      input.files = [file(text)]
      await input.onchange()
      assert.equal(h.calls(method).length, 0)
    }
    const current = h.pick(row, { size: text.length, text: () => next.promise })
    const stale = JSON.parse(text)
    stale.frames[0].t = 0.00001
    if (oldFirst) {
      pending.resolve(JSON.stringify(stale))
      await old
      assert.equal(h.calls(method).length, 0, transition)
    }
    next.resolve(text)
    await current
    if (!oldFirst) { pending.resolve(JSON.stringify(stale)); await old }
    assert.equal(h.calls(method).length, 1, transition)
    assert.deepEqual(h.calls(method)[0].args[0].frames, JSON.parse(text).frames)
  }
})

test('saving a card does not erase the new draft', async () => {
  const save = deferred()
  const h = await build({ script: { f17TeachCardAdd: () => save.promise } })
  h.set('hgF17TeachDeck', 'maths')
  h.set('hgF17TeachCardFront', 'first')
  h.set('hgF17TeachCardBack', 'answer')
  h.set('hgF17TeachCardTags', 'lines')
  const done = h.fire('hgF17TeachCardAddBtn')
  h.set('hgF17TeachCardFront', 'second')
  save.resolve(exRes('f17TeachCardAdd', 'added'))
  await done
  assert.deepEqual(['Front', 'Back', 'Tags'].map(key => h.node('hgF17TeachCard' + key).value), ['second', 'answer', 'lines'])
})

test('parallel grades reconcile their own cards and do not resurrect a stale due response', async () => {
  const due = exRes('f17TeachCardsDue', 'one')
  due.cards.push({ ...due.cards[0], id: 'c-0002', front: 'next' })
  const first = deferred(), second = deferred(), refresh = deferred()
  let count = 0
  const h = await build({ script: {
    f17TeachCardsDue: () => ++count === 1 ? clone(due) : refresh.promise,
    f17TeachCardReview: ([body]) => body.card_id === due.cards[0].id ? first.promise : second.promise,
  } })
  h.set('hgF17TeachDeck', 'maths')
  await h.click('hgF17TeachDueBtn')
  const btn = h.node('hgF17TeachGrade-c-0001-5')
  const a = btn.click()
  btn.click()
  assert.equal(h.calls('f17TeachCardReview').length, 1)
  assert.equal(h.node('hgF17TeachGrade-c-0001-5').disabled, true)
  const b = h.fire('hgF17TeachGrade-c-0002-4')
  assert.equal(h.calls('f17TeachCardReview').length, 2)
  const res = exRes('f17TeachCardReview', 'reviewed')
  second.resolve({ ...res, card: { ...res.card, id: 'c-0002' } })
  await b
  assert.match(h.text('hgF17TeachCardsDue'), /Ready to review: 1/)
  assert.equal(h.has('hgF17TeachGrade-c-0002-4'), false)
  const requery = h.fire('hgF17TeachDueBtn')
  first.resolve(res)
  await a
  refresh.resolve({ ...due, cards: [due.cards[0]] })
  await requery
  assert.match(h.text('hgF17TeachCardsDue'), /Ready to review: 0/)
  assert.match(h.text('hgF17TeachCardsDue'), /No cards are ready/)
})

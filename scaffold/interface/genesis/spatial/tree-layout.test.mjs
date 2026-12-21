import assert from 'node:assert/strict'
import {test} from 'node:test'
import {readFileSync} from 'node:fs'
import catalog from './world.json' with {type: 'json'}
import {offlineWorld, WORLD_THEMES} from './world.mjs'
import {EVENTS, REST, step} from './scene.mjs'
import {
  BOUNDS, HISTORY_COMMANDS, HOME_ID, INPUT_GATE, MIN_DISTANCE, PROGRAMMATIC, RING_CAP, TRANSITIONS, TYPED_COMMANDS, destinationsOf,
  layoutWorld, overflowReport, reachability, serialiseLayout, shownNodes,
} from './tree-layout.mjs'

let ran = 0
process.on('exit', () => { if (!ran) { console.error('tree-layout.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, fn, options = {}) => test(name, options, (...args) => { ran++; return fn(...args) })

const goldenPath = new URL('./tree-layout.golden.json', import.meta.url)
const real = () => layoutWorld(catalog.world)
const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y)
const finiteInside = point => Number.isFinite(point.x) && Number.isFinite(point.y) &&
  point.x >= BOUNDS.minX && point.x <= BOUNDS.maxX &&
  point.y >= BOUNDS.minY && point.y <= BOUNDS.maxY

function reverseKeys(value) {
  if (Array.isArray(value)) return value.map(reverseKeys)
  if (value && typeof value === 'object') {
    const out = {}
    for (const key of Object.keys(value).reverse()) out[key] = reverseKeys(value[key])
    return out
  }
  return value
}

function cloneCatalog() {
  return structuredClone(catalog.world)
}

check('layout of the real world is accepted and serialises identically across two runs', () => {
  const first = real()
  const second = real()
  assert.equal(first.ok, true)
  assert.equal(second.ok, true)
  assert.equal(serialiseLayout(first.layout), serialiseLayout(second.layout))
})

check('shuffled object key order does not change the serialised layout', () => {
  const base = serialiseLayout(real().layout)
  assert.equal(serialiseLayout(layoutWorld(reverseKeys(catalog.world)).layout), base)
  assert.equal(serialiseLayout(layoutWorld(reverseKeys(offlineWorld('plain', 'pantheon'))).layout), base)
})

check('every committed theme pack yields the same layout bytes', () => {
  assert.deepEqual(WORLD_THEMES, Object.keys(catalog.titles))
  const bytes = WORLD_THEMES.map(theme => serialiseLayout(layoutWorld(offlineWorld(theme, 'pantheon')).layout))
  for (const item of bytes) assert.equal(item, bytes[0])
  const greek = offlineWorld('greek', 'pantheon')
  greek.theme = 'plain'
  greek.places[0].title = 'not-a-layout-input'
  assert.equal(serialiseLayout(layoutWorld(greek).layout), bytes[0])
})

check('every slot is placed exactly once with finite in-bounds positions', () => {
  const {layout} = real()
  const ids = layout.nodes.map(node => node.id)
  assert.equal(new Set(ids).size, ids.length)
  assert.equal(ids.length, 1 + 4 + 14 + 21 + 9)
  const expected = ['world', 'above', 'center', 'below', 'edge']
  for (const region of Object.values(catalog.world.regions)) {
    for (const place of region.places) {
      expected.push(place.slot_id, ...place.positions.map(seat => seat.slot_id),
        ...place.domains.map(domain => domain.slot_id))
    }
  }
  assert.deepEqual([...ids].sort(), [...expected].sort())
  for (const node of layout.nodes) {
    assert.equal(finiteInside(node.z0), true, node.id + ' z0')
    assert.equal(finiteInside(node.z1), true, node.id + ' z1')
  }
})

check('no two Z0 nodes, and no two nodes on one Z1 branch, sit closer than the stated minimum', () => {
  const {layout} = real()
  for (let i = 0; i < layout.nodes.length; i++) {
    for (let j = i + 1; j < layout.nodes.length; j++) {
      assert.ok(dist(layout.nodes[i].z0, layout.nodes[j].z0) >= MIN_DISTANCE,
        layout.nodes[i].id + ' ' + layout.nodes[j].id)
    }
  }
  for (const place of layout.nodes.filter(node => node.kind === 'place')) {
    const branch = [place, ...layout.nodes.filter(node => node.parent === place.id)]
    for (let i = 0; i < branch.length; i++) {
      for (let j = i + 1; j < branch.length; j++) {
        assert.ok(dist(branch[i].z1, branch[j].z1) >= MIN_DISTANCE, branch[i].id + ' ' + branch[j].id)
      }
    }
  }
})

check('P04 keeps all 8 children reachable and respects the ring cap', () => {
  const {layout} = real()
  const report = overflowReport(layout)
  assert.equal(report.length, 1)
  assert.equal(report[0].parent, 'slot:place:P04')
  assert.equal(report[0].childCount, 8)
  assert.equal(report[0].cap, RING_CAP)
  assert.equal(RING_CAP, 6)
  assert.deepEqual(report[0].reachable, [
    'slot:position:S10', 'slot:position:S16', 'slot:position:S17',
    'slot:domain:D01', 'slot:domain:D02', 'slot:domain:D05',
    'slot:domain:D06', 'slot:domain:D08',
  ])
  for (const place of layout.nodes.filter(node => node.kind === 'place')) {
    for (const ring of place.rings) assert.ok(ring.length <= RING_CAP, place.id)
    const kids = layout.nodes.filter(node => node.parent === place.id).map(node => node.id)
    assert.deepEqual(place.rings.flat().slice().sort(), kids.slice().sort())
  }
  const shown = shownNodes(layout, 'slot:place:P04')
  for (const id of report[0].reachable) assert.ok(shown.z1.includes(id), id)
})

check('reachability: measured worst case over user-operable transitions is 2 and the 2-input gate holds', () => {
  const {layout} = real()
  const result = reachability(layout)
  const destinations = destinationsOf(layout)
  assert.equal(destinations.length, 23)
  assert.equal(result.starts.length, 2 + 4 + 23)
  assert.equal(result.pairs.length, result.starts.length * destinations.length)
  assert.equal(INPUT_GATE, 2)
  assert.equal(result.gate, 2)
  assert.equal(result.worst, 2)
  assert.equal(result.met, true)
  assert.equal(result.withTyped.worst, 1)
  const inputs = (start, destination) => result.pairs.find(p => p.start === start && p.destination === destination).inputs
  assert.equal(inputs('Z2', HOME_ID), 0)
  assert.equal(inputs('Z2', 'slot:place:P05'), 1)
  assert.equal(inputs('Z2', 'slot:domain:D01'), 2)
  assert.equal(inputs('Z0', 'slot:place:P04'), 2)
  assert.equal(inputs('slot:place:P04', 'slot:domain:D05'), 1)
  for (const pair of result.pairs) assert.ok([0, 1, 2].includes(pair.inputs), pair.start + ' -> ' + pair.destination)
  assert.ok(result.worstPairs.some(p => p.start === 'Z2' && p.destination === 'slot:domain:D01'))
})

check('the Back-to-place control is accounted for outside the bound: cited, listed, and the 2-input worst case is untouched', () => {
  const {layout} = real()
  const result = reachability(layout)
  assert.deepEqual(result.history.map(r => r.id), ['resume_work'])
  assert.equal(TRANSITIONS.some(r => r.event === 'resume_work'), false, 'its target is a cursor the reducer state does not carry')
  assert.equal(TYPED_COMMANDS.some(r => r.event === 'resume_work'), false)
  assert.ok(HISTORY_COMMANDS.every(r => r.emit.length > 0))
  assert.equal(result.worst, 2); assert.equal(result.withTyped.worst, 1)
})

// A cite is a pointer, not a position: it holds while the token is anywhere in the named file, so
// unrelated growth above or below it never breaks the test, and it fails only when the token is gone.
const citeHolds = (source, token) => source.split(/\r?\n/).some(text => text.includes(token))

check('an emitter cite survives source growth and fails when its token is gone', () => {
  const source = ['a', "const INPUT_KEYS=['+']", 'b'].join('\n')
  assert.equal(citeHolds(source, 'const INPUT_KEYS'), true)
  assert.equal(citeHolds('x\n'.repeat(500) + source, 'const INPUT_KEYS'), true, 'moved 500 lines: still holds')
  assert.equal(citeHolds(source.replace('INPUT_KEYS', 'KEYS'), 'const INPUT_KEYS'), false, 'token removed: fails')
  assert.equal(citeHolds('', 'const INPUT_KEYS'), false)
})

check('every user transition names an emitter, and each cited token is in its committed source file', () => {
  const files = {}
  const holds = (owner, cite) => {
    files[cite.file] ??= readFileSync(new URL('../' + cite.file, import.meta.url), 'utf8')
    assert.ok(citeHolds(files[cite.file], cite.token), owner + ' ' + cite.file + ' lacks ' + cite.token)
  }
  for (const row of TRANSITIONS) {
    assert.ok(Array.isArray(row.emit) && row.emit.length > 0, row.id + ' has no emitter')
    for (const cite of row.emit) holds(row.id, cite)
  }
  for (const item of [...TYPED_COMMANDS, ...HISTORY_COMMANDS, ...PROGRAMMATIC]) if (item.emit) for (const cite of item.emit) holds(item.id, cite)
  for (const item of PROGRAMMATIC) {
    assert.equal(item.emit, undefined, item.id)
    for (const cite of item.cites) holds(item.id, cite)
  }
  const keys = files['spatial/room.mjs'].split(/\r?\n/).filter(text => text.includes('const INPUT_KEYS'))
  assert.equal(keys.length, 1, 'room.mjs declares INPUT_KEYS once')
  assert.equal(keys[0].includes("'Home'"), false, 'room.mjs INPUT_KEYS must not carry Home')
  const userEvents = new Set(TRANSITIONS.map(row => row.event))
  for (const item of PROGRAMMATIC) assert.equal(userEvents.has(item.event), false, item.id)
})

check('scene reducer owns the user events it should, and synthetic events stay programmatic', () => {
  const jump = {placeId: 'slot:place:P04', domainId: 'slot:domain:D05'}
  for (const row of TRANSITIONS) {
    if (EVENTS.includes(row.event)) {
      const from = row.event === 'resume_view' ? step(REST, 'stop') : REST
      assert.notEqual(step(from, row.event), null, row.id)
    }
  }
  for (const item of PROGRAMMATIC) {
    assert.notEqual(step(REST, item.event, item.event === 'jump' ? jump : undefined), null, item.id)
  }
  assert.equal(step(REST, 'not_a_room_event'), null)
})

check('malformed input is rejected with a reason and does not throw', () => {
  const duplicate = cloneCatalog()
  duplicate.regions.above.places[1].slot_id = duplicate.regions.above.places[0].slot_id
  const unknown = cloneCatalog()
  unknown.regions.above.places[0].region = 'sky'
  const missing = {slots: [
    {id: 'world', kind: 'root', parent: null, order: 0},
    {id: 'above', kind: 'region', parent: 'world', region: 'above', order: 0},
    {id: 'slot:place:P01', kind: 'place', parent: 'above', region: 'above'},
  ]}
  const cyclic = {slots: [
    {id: 'world', kind: 'root', parent: null, order: 0},
    {id: 'above', kind: 'region', parent: 'world', region: 'above', order: 0},
    {id: 'center', kind: 'region', parent: 'world', region: 'center', order: 1},
    {id: 'below', kind: 'region', parent: 'world', region: 'below', order: 2},
    {id: 'edge', kind: 'region', parent: 'world', region: 'edge', order: 3},
    {id: 'slot:place:P01', kind: 'place', parent: 'slot:place:P06', region: 'above', order: 0},
    {id: 'slot:place:P06', kind: 'place', parent: 'slot:place:P01', region: 'above', order: 1},
  ]}
  const nonString = cloneCatalog()
  nonString.regions.above.places[0].slot_id = 12
  const proto = cloneCatalog()
  proto.regions.above.places[0].slot_id = '__proto__'
  const ctorRegion = cloneCatalog()
  ctorRegion.regions.constructor = {region: 'constructor', places: []}
  const protoRegion = JSON.parse(JSON.stringify(catalog.world))
  Object.defineProperty(protoRegion.regions, '__proto__', {value: {region: 'x', places: []}, enumerable: true})
  const cases = [
    [duplicate, 'duplicate_slot'],
    [unknown, 'unknown_region'],
    [missing, 'missing_order'],
    [cyclic, 'cyclic_parent'],
    [nonString, 'invalid_world'],
    [proto, 'invalid_world'],
    [ctorRegion, 'unknown_region'],
    [protoRegion, 'unknown_region'],
  ]
  for (const [input, reason] of cases) {
    let result
    assert.doesNotThrow(() => { result = layoutWorld(input) })
    assert.equal(result.ok, false)
    assert.equal(result.reason, reason)
    assert.equal(result.layout, undefined)
  }
})

check('golden layout of the real world data stays byte-identical', () => {
  const golden = readFileSync(goldenPath, 'utf8').replaceAll('\r\n', '\n').trimEnd()
  assert.equal(serialiseLayout(real().layout), golden)
})

check('prune and grow lists the Z0 overview and the focused Z1 branch', () => {
  const {layout} = real()
  const overview = shownNodes(layout, 'Z0')
  assert.equal(overview.z0.length, 1 + 4 + 14)
  assert.deepEqual(overview.z1, [])
  assert.ok(overview.dissolve.includes('slot:domain:D08'))
  const branch = shownNodes(layout, 'slot:domain:D08')
  assert.equal(branch.ok, true)
  assert.ok(branch.z1.includes('slot:place:P04'))
  assert.ok(branch.z1.includes('slot:domain:D06'))
  assert.ok(branch.dissolve.includes('slot:place:P01'))
})

function deepFreeze(value) {
  if (value && typeof value === 'object' && !Object.isFrozen(value)) {
    Object.freeze(value)
    for (const item of Object.values(value)) deepFreeze(item)
  }
  return value
}

check('unknown focus is rejected and shownNodes does not mutate a frozen layout', () => {
  const {layout} = real()
  const frozen = deepFreeze(structuredClone(layout))
  const before = serialiseLayout(frozen)
  for (const focus of ['missing', '__proto__', 'constructor', 12, 'Z9']) {
    const result = shownNodes(frozen, focus)
    assert.equal(result.ok, false)
    assert.equal(result.reason, 'unknown_focus')
    assert.equal(result.shown, undefined)
  }
  const overview = shownNodes(frozen, 'Z0')
  assert.equal(overview.ok, true)
  assert.equal(serialiseLayout(frozen), before)
})

function pad2(n) { return String(n).padStart(2, '0') }

function slotsWithChildren(count) {
  const slots = [
    {id: 'world', kind: 'root', parent: null, order: 0},
    {id: 'above', kind: 'region', parent: 'world', region: 'above', order: 0},
    {id: 'center', kind: 'region', parent: 'world', region: 'center', order: 1},
    {id: 'below', kind: 'region', parent: 'world', region: 'below', order: 2},
    {id: 'edge', kind: 'region', parent: 'world', region: 'edge', order: 3},
    {id: 'slot:place:P01', kind: 'place', parent: 'above', region: 'above', order: 0},
  ]
  for (let i = 0; i < count; i++) {
    if (i < 100) {
      slots.push({id: 'slot:position:S' + pad2(i), kind: 'position', parent: 'slot:place:P01',
        region: 'above', order: i})
    } else {
      slots.push({id: 'slot:domain:D' + pad2(i - 100), kind: 'domain', parent: 'slot:place:P01',
        region: 'above', order: i})
    }
  }
  return {slots}
}

function assertPacked(layout, count) {
  const place = layout.nodes.find(node => node.id === 'slot:place:P01')
  const kids = layout.nodes.filter(node => node.parent === place.id)
  assert.equal(kids.length, count)
  assert.deepEqual(place.rings.flat().slice().sort(), kids.map(node => node.id).sort())
  for (const ring of place.rings) assert.ok(ring.length <= RING_CAP)
  const shown = shownNodes(layout, place.id)
  assert.equal(shown.ok, true)
  for (const kid of kids) assert.ok(shown.z1.includes(kid.id), kid.id)
  for (const node of layout.nodes) {
    assert.equal(finiteInside(node.z0), true, node.id + ' z0')
    assert.equal(finiteInside(node.z1), true, node.id + ' z1')
  }
  for (let i = 0; i < layout.nodes.length; i++) {
    for (let j = i + 1; j < layout.nodes.length; j++) {
      assert.ok(dist(layout.nodes[i].z0, layout.nodes[j].z0) >= MIN_DISTANCE,
        layout.nodes[i].id + ' ' + layout.nodes[j].id)
    }
  }
  const branch = [place, ...kids]
  for (let i = 0; i < branch.length; i++) {
    for (let j = i + 1; j < branch.length; j++) {
      assert.ok(dist(branch[i].z1, branch[j].z1) >= MIN_DISTANCE, branch[i].id + ' ' + branch[j].id)
    }
  }
}

check('overflow keeps 0, 1, 7, 13 and the grammar-maximum child count reachable and in bounds', () => {
  for (const count of [0, 1, 7, 13, 200]) {
    const result = layoutWorld(slotsWithChildren(count))
    assert.equal(result.ok, true, 'count ' + count + ' ' + result.reason)
    assertPacked(result.layout, count)
  }
})

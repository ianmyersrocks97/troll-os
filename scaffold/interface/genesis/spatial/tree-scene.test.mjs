import assert from 'node:assert/strict'
import {test} from 'node:test'
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {offlineWorld, WORLD_THEMES, WORLD_EDITIONS} from './world.mjs'
import {layoutWorld, RING_CAP} from './tree-layout.mjs'
import {sceneTree} from './tree-scene.mjs'
import {CHART_HALF} from './orrery.mjs'
import {branchLayout} from './navigation.mjs'

let ran = 0
process.on('exit', () => { if (!ran) { console.error('tree-scene.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, fn) => test(name, (...args) => { ran++; return fn(...args) })

const layoutOf = (theme, edition = 'pantheon') => layoutWorld(offlineWorld(theme, edition)).layout
const views = [null, 'above', 'center', 'below', 'edge']
// Positions and slot links only: no titles, hints or record text.
const geometry = world => JSON.stringify(views.map(region => branchLayout(world, region).map(n =>
  ({id: n.id, point: n.point, fan: n.fan, slots: n.slots.map(s => [s.id, s.ring, s.ringIndex, s.ringSize])}))))

check('mapped positions are byte-identical across every theme pack', () => {
  assert.ok(WORLD_THEMES.length >= 2)
  const bytes = WORLD_THEMES.map(theme => JSON.stringify(views.map(region => sceneTree(layoutOf(theme), region))))
  for (const item of bytes) assert.equal(item, bytes[0])
  const scene = WORLD_THEMES.map(theme => geometry(offlineWorld(theme, 'pantheon')))
  for (const item of scene) assert.equal(item, scene[0])
  // Two themes really do differ in the text the chart carries.
  const [a, b] = ['plain', 'greek'].map(theme => offlineWorld(theme, 'pantheon'))
  assert.notEqual(JSON.stringify(branchLayout(a, 'center')), JSON.stringify(branchLayout(b, 'center')))
})

check('the mapping is deterministic and rounds to six places', () => {
  const layout = layoutOf('plain')
  assert.equal(JSON.stringify(sceneTree(layout, 'center')), JSON.stringify(sceneTree(structuredClone(layout), 'center')))
  for (const region of views) {
    const out = sceneTree(layout, region)
    assert.equal(out.ok, true)
    for (const node of out.nodes) for (const n of node.point) assert.equal(n, Math.round(n * 1e6) / 1e6)
  }
})

check('Z0 regions and Z1 places take their positions from the layout', () => {
  const layout = layoutOf('plain')
  const z0 = sceneTree(layout, null).nodes
  assert.deepEqual(z0.map(n => n.id).sort(), ['above', 'below', 'center', 'edge'])
  const at = id => z0.find(n => n.id === id).point
  assert.deepEqual(at('above'), [.5, .17])
  assert.deepEqual(at('center'), [.17, .496])
  assert.ok(at('edge')[0] > .8 && at('below')[1] > .8)
  const center = sceneTree(layout, 'center').nodes
  assert.equal(center.length, 5)
  // A region view is an affine fit about the hub: one x scale and one y scale
  // for every place, so order and arrangement are the layout's own.
  const sx = (center[0].point[0] - .5) / layout.nodes.find(n => n.id === center[0].id).z0.x
  const sy = (.496 - center[0].point[1]) / layout.nodes.find(n => n.id === center[0].id).z0.y
  assert.ok(sx > 0 && sy > 0)
  for (const node of center) {
    const z = layout.nodes.find(n => n.id === node.id).z0
    assert.ok(Math.abs(node.point[0] - (.5 + z.x * sx)) < 1e-5)
    assert.ok(Math.abs(node.point[1] - (.496 - z.y * sy)) < 1e-5)
    assert.ok(node.point.every(n => n > 0 && n < 1))
  }
  assert.equal(new Set(center.map(n => n.point.join())).size, center.length)
})

// Anchor-to-anchor distance on screen is proportional to this world distance
// (about 37 px per unit on a 360 px phone, 67 on a 1280 px desktop stage).
const world = (a, b) => Math.hypot((a[0] - b[0]) * 2 * CHART_HALF.x, (a[1] - b[1]) * 2 * CHART_HALF.y)

check('every region view fills its frame: anchors at least 44 px apart on a phone, all inside the chart', () => {
  for (const edition of WORLD_EDITIONS) for (const theme of WORLD_THEMES) {
    const w = offlineWorld(theme, edition)
    for (const region of w.regions) {
      const nodes = branchLayout(w, region)
      for (const [i, a] of nodes.entries()) {
        assert.ok(a.point.every(n => n > .02 && n < .98), `${edition}/${theme}/${region} ${a.id} ${a.point}`)
        for (const b of nodes.slice(i + 1)) assert.ok(world(a.point, b.point) >= 1.19,
          `${edition}/${theme}/${region} ${a.id}-${b.id} ${world(a.point, b.point)}`)
      }
    }
  }
  const [min] = ['above', 'center', 'below', 'edge'].map(r => branchLayout(offlineWorld('plain', 'pantheon'), r))
    .map(nodes => Math.min(...nodes.flatMap((a, i) => nodes.slice(i + 1).map(b => world(a.point, b.point)))))
    .sort((a, b) => a - b)
  assert.ok(min * 37 >= 44 && min * 67 >= 64, String(min))
  // Z0 keeps its envelope placement (old half-extents), not a fitted one.
  const z0 = branchLayout(offlineWorld('plain', 'pantheon'), null)
  assert.ok(Math.abs(Math.max(...z0.map(n => Math.abs(n.point[0] - .5))) - .33) < 1e-6)
})

check('a crowded view pulls its satellite fans in; an easy one keeps them', () => {
  const w = offlineWorld('plain', 'pantheon')
  assert.ok(branchLayout(w, 'center').every(n => n.fan < 1))
  assert.ok(branchLayout(w, 'below').every(n => n.fan === 1))
  assert.ok(branchLayout(w, null).every(n => n.fan === undefined))
})

check('degenerate regions map without throwing or dividing by zero', () => {
  const place = (id, x, y, rings = [[]]) => ({id, kind: 'place', parent: 'r', z0: {x, y}, rings})
  const run = places => sceneTree({nodes: places}, 'r')
  const finite = out => {
    assert.equal(out.ok, true)
    for (const n of out.nodes) assert.ok(n.point.every(v => Number.isFinite(v) && v >= 0 && v <= 1), JSON.stringify(n))
    return out.nodes
  }
  assert.deepEqual(finite(run([])), [])
  // one place, with and without children, and on the hub itself
  const [lone] = finite(run([place('a', 0, 4.2)]))
  assert.equal(lone.point[0], .5)
  assert.ok(lone.point[1] < .5 && lone.point[1] > .1)
  finite(run([place('a', 3, 0)]))
  const [home] = finite(run([place('a', 0, 0)]))
  assert.deepEqual(home.point, [.5, .496])
  // straight vertical, horizontal and diagonal lines: zero-width or zero-height box
  const vertical = finite(run([place('a', 0, 4), place('b', 0, 2), place('c', 0, -3)]))
  assert.ok(vertical.every(n => n.point[0] === .5))
  assert.ok(vertical[0].point[1] < vertical[1].point[1] && vertical[1].point[1] < vertical[2].point[1])
  const horizontal = finite(run([place('a', 4, 0), place('b', -2, 0), place('c', 1, 0)]))
  assert.ok(horizontal.every(n => n.point[1] === .496))
  assert.ok(horizontal[0].point[0] > horizontal[2].point[0] && horizontal[2].point[0] > horizontal[1].point[0])
  finite(run([place('a', 2, 2), place('b', -2, -2)]))
  // coincident places and a place with many rings stay finite
  finite(run([place('a', 1, 1), place('b', 1, 1)]))
  finite(run([place('a', 0, 4, [[], [], [], []])]))
  // the fit reads only geometry: the same shape under different ids maps the same
  const one = run([place('a', 1, 3), place('b', -2, 1)]).nodes.map(n => n.point)
  const two = run([place('zz', 1, 3), place('yy', -2, 1)]).nodes.map(n => n.point)
  assert.deepEqual(one, two)
})

check('P04 keeps all 8 children on the layout overflow rings', () => {
  const world = offlineWorld('plain', 'pantheon')
  const [p04] = branchLayout(world, 'center').filter(n => n.id === 'slot:place:P04')
  assert.equal(p04.slots.length, 8)
  assert.deepEqual(p04.slots.map(s => s.ring), [0, 0, 0, 0, 0, 0, 1, 1])
  assert.deepEqual(p04.slots.map(s => s.ringSize), [6, 6, 6, 6, 6, 6, 2, 2])
  assert.equal(RING_CAP, 6)
  for (const s of p04.slots) assert.ok(s.title, s.id + ' keeps its label')
  const ids = p04.slots.map(s => s.id)
  assert.equal(new Set(ids).size, 8)
  assert.ok(ids.includes('slot:position:S10') && ids.includes('slot:domain:D08'))
  for (const region of ['above', 'below', 'edge'])
    for (const node of branchLayout(world, region)) assert.ok(node.slots.every(s => s.ring === 0))
})

check('every edition and theme maps without throwing, and a chart is built once per world', () => {
  for (const edition of WORLD_EDITIONS) for (const theme of WORLD_THEMES) {
    const world = offlineWorld(theme, edition)
    const first = branchLayout(world, null)
    assert.ok(first.length > 0, `${theme}/${edition} has regions`)
    assert.equal(branchLayout(world, null), first, 'same array, no new layout work')
    for (const region of world.regions) for (const n of branchLayout(world, region)) {
      assert.ok(n.point.every(Number.isFinite))
    }
  }
})

check('a malformed layout is rejected with a reason and never throws', () => {
  const good = layoutOf('plain')
  const bad = [undefined, null, 7, 'x', [], {}, {nodes: 'no'}, {nodes: [null]},
    {nodes: [{id: 'a', z0: {x: NaN, y: 0}, rings: []}]},
    {nodes: [{id: 'a', z0: {x: 1, y: 0}}]},
    {nodes: [{id: 'a', kind: 'region', z0: {x: 1, y: 0}, rings: []}, {id: 'a', kind: 'region', z0: {x: 1, y: 0}, rings: []}]},
    {nodes: good.nodes, get nodesBroken() { throw new Error('x') }, rings: undefined}]
  for (const layout of bad) for (const region of [null, 'center']) {
    let out
    assert.doesNotThrow(() => { out = sceneTree(layout, region) })
    if (layout === bad[bad.length - 1]) continue
    assert.deepEqual(out, {ok: false, reason: 'invalid_layout'}, JSON.stringify(layout))
  }
  for (const rings of [[['missing']], [[{}]], 'no']) {
    const layout = {nodes: [{id: 'p', kind: 'place', parent: 'center', z0: {x: 1, y: 0}, rings}]}
    assert.deepEqual(sceneTree(layout, 'center'), {ok: false, reason: 'invalid_layout'}, JSON.stringify(rings))
  }
  // Regions all at the origin cannot be scaled; a region view with no places is simply empty.
  const flat = {nodes: [{id: 'center', kind: 'region', z0: {x: 0, y: 0}, rings: []}]}
  assert.deepEqual(sceneTree(flat, null), {ok: false, reason: 'invalid_layout'})
  assert.deepEqual(sceneTree(flat, 'center'), {ok: true, nodes: []})
  const throwing = {get nodes() { throw new Error('boom') }}
  assert.deepEqual(sceneTree(throwing, null), {ok: false, reason: 'invalid_layout'})
})

check('the layout golden file is untouched', () => {
  const sha = createHash('sha256').update(readFileSync(new URL('./tree-layout.golden.json', import.meta.url))).digest('hex')
  assert.ok(sha.startsWith('165d9176') && sha.endsWith('712f'), sha)
})

// In-place edits must not return the layout (or charts) held for the old contents.
const fresh = (world, region) => JSON.stringify(branchLayout(structuredClone(world), region))
const same = world => { for (const r of views) assert.equal(JSON.stringify(branchLayout(world, r)), fresh(world, r), String(r)) }

check('an in-place edit of the world rebuilds the held layout and its charts', () => {
  const world = offlineWorld('plain', 'pantheon')
  same(world)
  const before = Object.fromEntries(views.map(r => [r, branchLayout(world, r)]))
  assert.equal(branchLayout(world, 'center'), before.center, 'unchanged world keeps its chart')

  // 1. add a child to a place
  const p03 = world.places.find(p => p.id === 'slot:place:P03')
  const lens = before.center.find(n => n.id === p03.id).slots.length
  world.domains.push({id: 'slot:domain:D99', key: 'NEW', title: 'Extra', plain: 'Extra', region: p03.region, parent: p03.id})
  const grown = branchLayout(world, 'center').find(n => n.id === p03.id)
  assert.equal(grown.slots.length, lens + 1)
  assert.ok(grown.slots.some(s => s.id === 'slot:domain:D99'))
  assert.notEqual(branchLayout(world, 'center'), before.center)
  assert.notEqual(JSON.stringify(branchLayout(world, 'center')), JSON.stringify(before.center), 'new chart identity')
  same(world)

  // 2. reorder places
  const order = JSON.stringify(branchLayout(world, 'center').map(n => [n.id, n.point]))
  world.places.reverse()
  same(world)
  assert.notEqual(JSON.stringify(branchLayout(world, 'center').map(n => [n.id, n.point])), order, 'reorder moves points')

  // 3. move a region member
  const mover = world.places.find(p => p.region === 'center' && p.id !== p03.id)
  for (const r of [mover, ...world.domains, ...world.positions]) if (r === mover || r.parent === mover.id) r.region = 'edge'
  assert.ok(!branchLayout(world, 'center').some(n => n.id === mover.id))
  assert.ok(branchLayout(world, 'edge').some(n => n.id === mover.id))
  same(world)

  // 4. a label edit changes what the chart carries
  mover.title = 'Renamed in place'
  assert.equal(branchLayout(world, 'edge').find(n => n.id === mover.id).title, 'Renamed in place')
  same(world)
})

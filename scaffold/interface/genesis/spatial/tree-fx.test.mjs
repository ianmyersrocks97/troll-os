import assert from 'node:assert/strict'
import {test} from 'node:test'
import {readFileSync} from 'node:fs'
import {dirname, join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {offlineWorld, WORLD_THEMES} from './world.mjs'
import {layoutWorld, shownNodes} from './tree-layout.mjs'
import {branchLayout, chartFx} from './navigation.mjs'
import {chartIdentity} from './chart-cache.mjs'
import {createOrrery} from './orrery.mjs'
import {DOLLY_MS, progressOf, fxOf, pruneGrow, glyphAmount, createFlow, applyStep} from './tree-fx.mjs'

const THREE = await import(pathToFileURL(join(dirname(cityRequire.resolve('three')), 'three.module.js')))
let ran = 0
process.on('exit', () => { if (!ran) { console.error('tree-fx.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, fn) => test(name, (...args) => { ran++; return fn(...args) })
const read = name => readFileSync(new URL(name, import.meta.url), 'utf8')
const layoutOf = theme => layoutWorld(offlineWorld(theme, 'pantheon')).layout
const steps = Array.from({length: 41}, (_, i) => i / 40)

check('the dolly is 300 ms (ruling: settle observed within 350 ms) and is read from one constant', () => {
  assert.equal(DOLLY_MS, 300)
  assert.ok(DOLLY_MS < 350, 'must leave room under the 350 ms settle gate')
  assert.match(read('tree-fx.mjs'), /DOLLY_MS = 300/)
  const stage = read('stage.mjs')
  assert.match(stage, /import \{DOLLY_MS\} from '\.\/tree-fx\.mjs'/)
  assert.match(stage, /\/DOLLY_MS\)/)
  assert.doesNotMatch(stage, /travelMs|\b265\b|\b300\b|\b350\b/)
  for (const file of ['space.mjs', 'ink.mjs', 'orrery.mjs', 'navigation.mjs']) assert.doesNotMatch(read(file), /\b265\b|\b300\b|\b350\b|travelMs/, file)
})

check('stage entrance maps back to linear progress and ends exactly at the dolly time', () => {
  const entrance = ms => Math.pow(Math.max(0, 1 - ms / DOLLY_MS), 2)   // stage.mjs formula
  assert.equal(progressOf(entrance(0)), 0)
  assert.equal(progressOf(entrance(DOLLY_MS)), 1)
  assert.equal(progressOf(entrance(DOLLY_MS + 40)), 1)
  assert.ok(Math.abs(progressOf(entrance(DOLLY_MS / 2)) - .5) < 1e-12)
  for (const bad of [NaN, undefined, null, -3, 0]) assert.equal(progressOf(bad), 1, String(bad))
  assert.equal(progressOf(7), 0)
  let last = -1
  for (let ms = 0; ms <= DOLLY_MS; ms += 5) { const p = progressOf(entrance(ms)); assert.ok(p >= last); last = p }
})

check('fx comes straight from the layout shownNodes dissolve set', () => {
  const layout = layoutOf('plain')
  for (const focus of ['Z0', 'above', 'center', 'below', 'edge']) {
    const want = shownNodes(layout, focus), got = fxOf(layout, focus)
    assert.deepEqual([...got.dissolve], want.dissolve)
    assert.deepEqual([...got.shown], want.shown)
    assert.equal(got.share, want.dissolve.length / layout.nodes.length)
    assert.ok(got.share > 0 && got.share < 1)
  }
  assert.equal(fxOf(layout, 'nowhere'), null)
  assert.equal(fxOf(null, 'Z0'), null)
  assert.ok(Object.isFrozen(fxOf(layout, 'center')))
})

check('prune/grow: start state, end state, monotonic, clamped', () => {
  const layout = layoutOf('plain'), fx = fxOf(layout, 'center')
  const from = layout.nodes.filter(n => n.kind === 'region').map(n => n.id)
  const into = layout.nodes.filter(n => n.kind === 'place' && n.parent === 'center').map(n => n.id)
  const at = progress => pruneGrow({from, into, fx, progress})
  const start = at(0), end = at(1)
  for (const id of into) { assert.equal(start.into[id], 0); assert.equal(end.into[id], 1) }
  for (const id of from) { assert.equal(start.from[id], 1); assert.equal(end.from[id], 0) }
  let prev = null
  for (const p of steps) {
    const now = at(p)
    for (const v of [...Object.values(now.into), ...Object.values(now.from)]) assert.ok(v >= 0 && v <= 1)
    if (prev) {
      for (const id of into) assert.ok(now.into[id] >= prev.into[id])
      for (const id of from) assert.ok(now.from[id] <= prev.from[id])
    }
    prev = now
  }
  assert.deepEqual(at(-5), start)
  assert.deepEqual(at(99), end)
  assert.deepEqual(at(NaN), end)
  // Layout-dissolved branches go first; the focused region is held to the hand-off.
  const mid = at(.5)
  assert.ok(fx.dissolve.includes('above') && !fx.dissolve.includes('center'))
  assert.ok(mid.from.above < mid.from.center)
  assert.equal(mid.from.center, 1)
})

check('reduced motion jumps to the end state whatever the progress', () => {
  const layout = layoutOf('plain'), fx = fxOf(layout, 'above')
  const from = ['center', 'edge'], into = ['slot:place:P02']
  const end = pruneGrow({from, into, fx, progress: 1})
  for (const p of [0, .3, .99, NaN, -1]) assert.deepEqual(pruneGrow({from, into, fx, progress: p, reduced: true}), end)
  assert.equal(glyphAmount(1, fx, true), 0)
  assert.equal(glyphAmount(.4, fx, true), 0)
})

check('glyph dissolve is the existing entrance scaled by the layout dissolve share', () => {
  const layout = layoutOf('plain'), fx = fxOf(layout, 'center')
  assert.equal(glyphAmount(1, fx), fx.share)
  assert.equal(glyphAmount(0, fx), 0)
  assert.equal(glyphAmount(.5, fx), .5 * fx.share)
  assert.equal(glyphAmount(.5, null), .5)
  assert.equal(glyphAmount(9, fx), fx.share)
  assert.ok(glyphAmount(1, fxOf(layout, 'Z0')) < glyphAmount(1, fxOf(layout, 'center')), 'a region view dissolves more than Z0')
})

check('navigation finds the layout answer by chart identity, so a copied node list still dissolves', () => {
  for (const theme of WORLD_THEMES) {
    const world = offlineWorld(theme, 'pantheon'), layout = layoutWorld(world).layout
    for (const region of [null, ...world.regions]) {
      const nodes = branchLayout(world, region), want = fxOf(layout, region ?? 'Z0')
      assert.deepEqual(chartFx(chartIdentity(nodes)), want)
      assert.equal(branchLayout(world, region), nodes)
      assert.ok(!JSON.stringify(nodes).includes('dissolve'))
      assert.ok(!('fx' in nodes), 'nothing is hung on the array any more')
      for (const copy of [[...nodes], nodes.slice(), structuredClone(nodes), JSON.parse(JSON.stringify(nodes))])
        assert.deepEqual(chartFx(chartIdentity(copy)), want, 'a copy keeps the dissolve data')
    }
  }
  assert.equal(chartFx('not a chart'), null, 'an unknown chart gets no layout data (plain entrance), never a stale answer')
})

check('fx and prune/grow factors are byte-identical across theme packs', () => {
  const run = theme => {
    const layout = layoutOf(theme), regions = layout.nodes.filter(n => n.kind === 'region').map(n => n.id)
    return JSON.stringify(['Z0', ...regions].map(focus =>
      [fxOf(layout, focus), steps.map(progress => pruneGrow({from: regions, into: regions, fx: fxOf(layout, focus), progress}))]))
  }
  const all = WORLD_THEMES.map(run)
  assert.ok(all.length >= 2)
  for (const item of all) assert.equal(item, all[0])
})

check('orrery setFactors collapses one branch into the hub and restores it exactly', () => {
  const world = offlineWorld('plain', 'pantheon'), nodes = branchLayout(world, null)
  const orrery = createOrrery(THREE, nodes)
  try {
    const metal = orrery.root.getObjectByName('Filigree paths'), gems = orrery.root.getObjectByName('Cut stars')
    const pos = metal.geometry.attributes.position, rest = Float32Array.from(pos.array), restGems = Float32Array.from(gems.instanceMatrix.array)
    assert.deepEqual(orrery.ids, nodes.map(n => n.id))
    assert.equal(orrery.setFactors(null), 1)
    assert.deepEqual(pos.array, rest)
    const [gone, kept] = [nodes[0].id, nodes[1].id]
    const top = orrery.setFactors({[gone]: 0})
    assert.equal(top, 1)
    assert.notDeepEqual(pos.array, rest)
    let moved = 0
    for (let i = 0; i < rest.length; i += 3) if (pos.array[i] !== rest[i] || pos.array[i + 1] !== rest[i + 1] || pos.array[i + 2] !== rest[i + 2]) {
      moved++
      assert.ok(Math.abs(pos.array[i]) < 1e-6 && Math.abs(pos.array[i + 1]) < 1e-6 && Math.abs(pos.array[i + 2] - .18) < 1e-6, 'collapsed vertex sits on the hub')
    }
    assert.ok(moved > 100)
    assert.notDeepEqual(gems.instanceMatrix.array, restGems)
    assert.ok(orrery.setFactors({[gone]: 0, [kept]: .5}) === 1 || nodes.length === 2)
    assert.equal(orrery.setFactors(Object.fromEntries(nodes.map(n => [n.id, 0]))), 0)
    assert.equal(orrery.setFactors(null), 1)
    assert.deepEqual(pos.array, rest)
    assert.deepEqual(gems.instanceMatrix.array, restGems)
  } finally { orrery.dispose() }
})

// --- Interrupted dolly: the hand-off (createFlow + applyStep, as space.mjs runs them) ---
function fakeScene(defs) {   // key -> {ids}; items mimic orrery: visible flag + applied levels
  const items = new Map()
  for (const [key, ids] of Object.entries(defs)) {
    const item = {ids, root: {visible: false}, lv: Object.fromEntries(ids.map(id => [id, 1])), writes: 0}
    item.setFactors = f => { item.writes++; for (const id of ids) item.lv[id] = f ? f[id] ?? 1 : 1 }
    item.levels = () => ({...item.lv})
    items.set(key, item)
  }
  return items
}
// One render() of drawChart: bindChart's hide/show happens between flow.frame and applyStep.
function drive(scene, flow, state, {key, progress, fx = null, returning = true, reduced = false}) {
  const item = scene.get(key)
  const step = flow.frame({key, ids: item.ids, progress, fx, returning, reduced, levelOf: k => scene.get(k)?.root.visible ? scene.get(k).levels() : null})
  if (state.chart && state.chart !== key) scene.get(state.chart).root.visible = false
  item.root.visible = true; state.chart = key
  applyStep(step, k => scene.get(k), key)
  return step
}
const shown = scene => [...scene].filter(([, it]) => it.root.visible).map(([k]) => k)
const mean = (it, ids = it.ids) => ids.reduce((a, id) => a + it.lv[id], 0) / ids.length

check('interrupted dolly: the incoming chart continues from its current level, no pop', () => {
  const scene = fakeScene({Z0: ['a', 'b'], R: ['c', 'd']}), flow = createFlow(), st = {chart: null}
  scene.get('Z0').root.visible = true; st.chart = 'Z0'
  drive(scene, flow, st, {key: 'Z0', progress: 1})
  // Z0 -> R, interrupted at p = .75 (the held Z0 branches have started to hand off)
  for (const p of [0, .25, .5, .75]) drive(scene, flow, st, {key: 'R', progress: p})
  const R = scene.get('R'), Z0 = scene.get('Z0')
  const rMid = mean(R), zMid = mean(Z0)
  assert.ok(rMid > 0 && rMid < 1 && zMid > 0 && zMid < 1)
  // ... and back to Z0 right away: the chart being left (R) starts exactly where it is, Z0 continues from where it is
  drive(scene, flow, st, {key: 'Z0', progress: 0})
  assert.equal(mean(R), rMid, 'outgoing chart does not jump back to full size')
  assert.equal(mean(Z0), zMid, 'incoming chart does not jump either')
  let prevR = mean(R), prevZ = mean(Z0)
  for (let p = .05; p <= .951; p += .05) {
    drive(scene, flow, st, {key: 'Z0', progress: p})
    assert.ok(mean(R) <= prevR + 1e-9 && mean(Z0) >= prevZ - 1e-9, 'monotonic after the interruption')
    prevR = mean(R); prevZ = mean(Z0)
  }
  drive(scene, flow, st, {key: 'Z0', progress: 1})
  assert.deepEqual(shown(scene), ['Z0']); assert.equal(mean(Z0), 1); assert.equal(R.lv.c, 1, 'hidden chart is reset to rest')
})

check('interrupted dolly: three charts in play all end correct, none stuck half-pruned', () => {
  const scene = fakeScene({A: ['a1', 'a2'], B: ['b1', 'b2'], C: ['c1']}), flow = createFlow(), st = {chart: 'A'}
  scene.get('A').root.visible = true
  drive(scene, flow, st, {key: 'A', progress: 1})
  drive(scene, flow, st, {key: 'B', progress: .1}); drive(scene, flow, st, {key: 'B', progress: .6})
  drive(scene, flow, st, {key: 'C', progress: 0}); drive(scene, flow, st, {key: 'C', progress: .5})   // A and B both still leaving
  assert.deepEqual(shown(scene).sort(), ['A', 'B', 'C'].filter(k => mean(scene.get(k)) > 0))
  let last = 0
  for (const p of [.7, .9, 1]) { drive(scene, flow, st, {key: 'C', progress: p}); last = p }
  assert.equal(last, 1); assert.deepEqual(shown(scene), ['C'])
  assert.equal(mean(scene.get('C')), 1)
  for (const k of ['A', 'B']) assert.equal(mean(scene.get(k)), 1, k + ' reset to rest while hidden')
})

check('rapid alternation Z0 -> region -> Z0 -> region ends in the correct final state, zero writes at rest', () => {
  const scene = fakeScene({Z0: ['a', 'b'], R: ['c', 'd', 'e']}), flow = createFlow(), st = {chart: 'Z0'}
  scene.get('Z0').root.visible = true
  drive(scene, flow, st, {key: 'Z0', progress: 1})
  const dolly = Math.sqrt(1 - 100 / DOLLY_MS)   // 100 ms in: linear progress
  for (const key of ['R', 'Z0', 'R', 'Z0', 'R']) {
    for (const p of [0, .12, .24, 1 - dolly]) drive(scene, flow, st, {key, progress: p})
    const levels = [...scene.values()].map(it => it.levels())
    for (const lv of levels) for (const v of Object.values(lv)) assert.ok(v >= 0 && v <= 1)
  }
  for (const p of [.5, .9, 1]) drive(scene, flow, st, {key: 'R', progress: p})
  assert.deepEqual(shown(scene), ['R'])
  assert.equal(mean(scene.get('R')), 1)
  assert.equal(mean(scene.get('Z0')), 1, 'the hidden chart is back at rest, not half pruned')
  const before = [...scene.values()].map(it => it.writes)
  for (let i = 0; i < 10; i++) drive(scene, flow, st, {key: 'R', progress: 1})
  assert.equal(scene.get('Z0').writes, before[0], 'no hidden chart is touched at rest')
})

check('hand-off continuity (progress at the interruption point) for every p', () => {
  for (const cut of [.05, .2, .33, .5, .71, .9]) {
    const scene = fakeScene({A: ['a1', 'a2'], B: ['b1', 'b2']}), flow = createFlow(), st = {chart: 'A'}
    scene.get('A').root.visible = true
    drive(scene, flow, st, {key: 'A', progress: 1})
    for (let p = 0; p < cut; p += .01) drive(scene, flow, st, {key: 'B', progress: p})
    const a0 = scene.get('A').levels(), b0 = scene.get('B').levels()
    drive(scene, flow, st, {key: 'A', progress: 0})
    assert.deepEqual(scene.get('A').levels(), a0, 'A (now entering) at the cut'); assert.deepEqual(scene.get('B').levels(), b0, 'B (now leaving) at the cut')
  }
})

check('reduced motion and effects off still jump to the end state, also after an interruption', () => {
  const scene = fakeScene({A: ['a1'], B: ['b1']}), flow = createFlow(), st = {chart: 'A'}
  scene.get('A').root.visible = true
  drive(scene, flow, st, {key: 'B', progress: .3}); drive(scene, flow, st, {key: 'A', progress: .1})
  drive(scene, flow, st, {key: 'B', progress: .4, reduced: true})
  assert.deepEqual(shown(scene), ['B']); assert.equal(mean(scene.get('B')), 1); assert.equal(scene.get('A').lv.a1, 1)
})

check('a view left via Home starts clean: no leaving chart, stale leavers hidden', () => {
  const scene = fakeScene({A: ['a1'], B: ['b1']}), flow = createFlow(), st = {chart: 'A'}
  scene.get('A').root.visible = true
  drive(scene, flow, st, {key: 'B', progress: .3})
  drive(scene, flow, st, {key: 'B', progress: 0, returning: false})   // came back from Home
  assert.deepEqual(shown(scene), [], 'B starts collapsed (hidden), A is not drawn as a leaver')
  assert.equal(scene.get('A').lv.a1, 1)
})

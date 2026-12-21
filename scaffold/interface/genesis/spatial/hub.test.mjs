// H1c hub tests (node): plain command list, per-panel truth, hub geometry and safe
// reading area, command equivalence and the actor-only stepped clock.
// A filter that selects nothing must fail loudly, not pass.
import assert from 'node:assert/strict'
import {test} from 'node:test'
import {offlineWorld, WORLD_EDITIONS, WORLD_THEMES} from './world.mjs'
import {placeMarkers} from './navigation.mjs'
import {parseScene, TRUTH} from './scene.mjs'
import {COMMANDS, HUB, PANELS, PANEL_TRUTH, SCENE_TRUTH, commandProblems, godPlacement, hubRects, intersects, panelTruths,
  plainCommandIds, plainList} from './hub.mjs'
import {CADENCE, POSE_MS, cadenceFor, createActorClock} from './actor-clock.mjs'

let ran = 0
process.on('exit', () => { if (!ran) { console.error('hub.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, fn) => test(name, (...a) => { ran++; return fn(...a) })

// ---- plain list ----------------------------------------------------------------------------
check('plain list: every place, child domain and control of every theme and edition is listed once', () => {
  for (const edition of WORLD_EDITIONS) for (const theme of WORLD_THEMES) {
    const world = offlineWorld(theme, edition)
    const ids = plainCommandIds(plainList(world))
    const want = [...world.places.map(p => p.id), ...world.domains.map(d => d.id),
      ...Object.keys(world.controls).map(id => 'control:' + id)]
    assert.deepEqual([...ids].sort(), want.sort(), `${theme}/${edition}`)
    assert.equal(new Set(ids).size, ids.length, `${theme}/${edition} duplicates`)
  }
})
check('plain list: the Pantheon edition lists 14 places, 9 domains and 7 controls, and every control has a listed host', () => {
  const world = offlineWorld('plain', 'pantheon')
  const list = plainList(world)
  const slots = list.sections.flatMap(s => s.items)
  assert.equal(slots.filter(i => !i.child).length, 14)
  assert.equal(slots.filter(i => i.child).length, 9)
  assert.equal(list.controls.length, 7)
  assert.ok(list.controls.some(c => c.id === 'stop'))
  const listed = new Set(slots.map(i => i.id))
  for (const c of list.controls) assert.ok(listed.has(c.placeId), `${c.id} host ${c.placeId} is not in the list`)
})
check('plain list: each child follows its own place, regions keep the world order, and the value is frozen', () => {
  const world = offlineWorld('greek', 'pantheon')
  const list = plainList(world)
  assert.deepEqual(list.sections.map(s => s.region), world.regions.filter(r => world.places.some(p => p.region === r)))
  for (const section of list.sections) {
    section.items.forEach((item, i) => {
      if (item.child) assert.equal(world.domains.find(d => d.id === item.id).parent, section.items.slice(0, i).findLast(x => !x.child).id)
    })
  }
  assert.ok(Object.isFrozen(list) && Object.isFrozen(list.sections[0]) && Object.isFrozen(list.sections[0].items))
})
check('plain list: a restricted live map lists only what it holds, never the full menu', () => {
  const basic = offlineWorld('plain', 'butler')
  const trimmed = {...basic, places: basic.places.filter(p => p.id === 'slot:place:P01'), domains: [], positions: [], controls: {}}
  assert.deepEqual(plainCommandIds(plainList(trimmed)), ['slot:place:P01'])
})

// ---- per-panel truth ---------------------------------------------------------------------------
const base = {map: 'Local map', art: 'ready', frame: {actual: '3D'}, god: 'pack', zone: 'Z2'}
check('truth: offline is fixture, a connected map is live, and nothing claims live without the coordinator', () => {
  const offline = panelTruths(base)
  for (const p of PANELS) assert.ok(Object.hasOwn(PANEL_TRUTH, offline[p].truth), p)
  assert.equal(offline.map.truth, 'fixture')
  assert.equal(offline.workspace.truth, 'fixture')
  assert.ok(PANELS.every(p => offline[p].truth !== 'live'))
  const live = panelTruths({...base, map: 'HIVE connected'})
  assert.equal(live.map.truth, 'live')
  assert.equal(live.workspace.truth, 'live')
  // art, stage and the god slice are always local, even when connected
  assert.deepEqual(['guide', 'scene', 'stage', 'godslice'].map(p => live[p].truth), ['fixture', 'fixture', 'fixture', 'fixture'])
})
check('truth: a connecting, failed, missing or not-yet-drawn panel says unavailable', () => {
  for (const map of ['Connecting', 'Map unavailable']) {
    const t = panelTruths({...base, map})
    assert.equal(t.map.truth, 'unavailable')
    assert.equal(t.workspace.truth, 'unavailable')
  }
  assert.equal(panelTruths({...base, art: 'missing'}).guide.truth, 'unavailable')
  assert.equal(panelTruths({...base, art: 'loading'}).scene.truth, 'unavailable')
  assert.equal(panelTruths({...base, frame: null}).stage.truth, 'unavailable')
  for (const god of ['loading', 'fallback', undefined]) assert.equal(panelTruths({...base, god}).godslice.truth, 'unavailable')
})
check('truth: every word maps onto the hive.scene.v1 vocabulary and the result parses as a scene', () => {
  assert.deepEqual(Object.keys(SCENE_TRUTH).sort(), Object.keys(PANEL_TRUTH).sort())
  assert.ok(Object.values(SCENE_TRUTH).every(t => TRUTH.includes(t)))
  const t = panelTruths({...base, map: 'Connecting', god: 'fallback'})
  const parsed = parseScene({version: 'hive.scene.v1', place: 'Z2', depth: 0, slot_id: 'slot:place:P01', cursor: null,
    panels: PANELS.map(p => ({panel: p, truth: SCENE_TRUTH[t[p].truth], age_ms: 0}))})
  assert.equal(parsed.ok, true)
})

// ---- geometry --------------------------------------------------------------------------------------
const THEATRES = []
for (let w = 202; w <= 1740; w += 53) for (const h of [142, 184, 202, 211, 235, 300, 378, 520, 795]) THEATRES.push([w, h])
check('geometry: the god slice and its label never touch the reading band and stay inside the theatre', () => {
  for (const [w, h] of THEATRES) {
    const {reading, godSlice, label} = hubRects(w, h)
    assert.ok(reading.h <= h && reading.h >= Math.min(h, HUB.reading.minHeight), `${w}x${h} band`)
    if (godSlice) {
      assert.ok(godSlice.x >= 0 && godSlice.y >= 0 && godSlice.x + godSlice.w <= w && godSlice.y + godSlice.h <= h, `${w}x${h} slice inside`)
      assert.equal(intersects(godSlice, reading), false, `${w}x${h} slice vs reading`)
    }
    assert.ok(label.x + label.w <= w && label.y + label.h <= reading.h, `${w}x${h} label inside the band`)
  }
})
check('geometry: the two required viewports keep the full-size god slice', () => {
  // floors of the theatre sizes hub.browser.test.mjs measures at 1280x720 (904x378..384) and 360x640 (338x221)
  for (const [w, h] of [[900, 370], [330, 215]]) {
    const {godSlice} = hubRects(w, h)
    assert.deepEqual([godSlice.w, godSlice.h], [HUB.godSlice.w, HUB.godSlice.h], `${w}x${h}`)
  }
})
check('geometry: godPlacement is inside the theatre, clear of the band, every box and the hub; null when nothing is clear', () => {
  const boxes = [{x: 140, y: 80, w: 44, h: 44}, {x: 20, y: 90, w: 60, h: 44}, {x: 140, y: 160, w: 44, h: 44}, {x: 240, y: 90, w: 60, h: 44}]
  const at = godPlacement(338, 221, boxes)
  assert.ok(at && at.w <= 169 && at.h <= 110.5, JSON.stringify(at))
  const {reading} = hubRects(338, 221)
  assert.equal(intersects(at, reading), false)
  assert.ok(at.x >= 0 && at.y >= 0 && at.x + at.w <= 338 && at.y + at.h <= 221)
  for (const b of [...boxes, {x: 141, y: 82.5, w: 56, h: 56}]) assert.equal(intersects(at, b), false, JSON.stringify(b))
  assert.deepEqual(godPlacement(904, 378, []), {x: 736, y: 250, w: 160, h: 120}, 'an empty stage keeps the full-size bottom-right slice')
  assert.equal(godPlacement(338, 221, [{x: 0, y: 0, w: 338, h: 221}]), null)
})
check('geometry: godPlacement is null for a non-finite or non-positive stage, and for any non-finite box (never a NaN rectangle)', () => {
  for (const bad of [NaN, Infinity, -Infinity, -5, 0]) {
    assert.equal(godPlacement(bad, 221, []), null, 'w=' + bad)
    assert.equal(godPlacement(338, bad, []), null, 'h=' + bad)
  }
  for (const b of [{x: NaN, y: 10, w: 44, h: 44}, {x: 10, y: NaN, w: 44, h: 44}, {x: 10, y: 10, w: NaN, h: 44}, {x: 10, y: 10, w: 44, h: Infinity}])
    assert.equal(godPlacement(338, 221, [b]), null, JSON.stringify(b))
})
check('geometry: markers placed with the band as their floor never enter it', () => {
  const items = [{point: [.5, .02], w: 90, h: 44}, {point: [.52, .04], w: 90, h: 44}, {point: [.1, .0], w: 120, h: 44},
    {point: [.9, .1], w: 70, h: 44}, {point: [.5, .5], w: 90, h: 44}]
  for (const [w, h] of [[324, 212], [1100, 400], [640, 340]]) {
    const {reading} = hubRects(w, h)
    for (const {x, y, hh} of placeMarkers(items, w, h, reading.h)) {
      assert.ok(y - hh >= reading.h, `${w}x${h} marker top ${y - hh} < band ${reading.h}`)
    }
  }
})
check('geometry: the default floor is unchanged for existing callers', () => {
  const [a] = placeMarkers([{point: [.5, 0], w: 90, h: 44}], 400, 300)
  assert.equal(a.y, 24)
})

// ---- command equivalence ----------------------------------------------------------------------------
check('commands: every hub command has a keyboard-operable path, real key and gesture names, and a reason when it has no gesture', () => {
  assert.deepEqual(commandProblems(), [])
  assert.deepEqual(COMMANDS.map(c => c.id), ['stop', 'resume_view', 'zoom_in', 'zoom_out', 'home', 'jump'])
  for (const c of COMMANDS) assert.ok(Object.isFrozen(c), c.id)
})
check('commands: a missing path, unknown key, unknown gesture or unexplained gap is reported', () => {
  const bad = [{id: 'a', key: ['NoSuchKey'], gesture: 'nope'}, {id: 'b', key: [], gesture: null},
    {id: 'c', key: ['Pause'], gesture: null}, {id: 'd', key: ['Pause'], gesture: 'open_palm'}]
  assert.deepEqual(commandProblems(bad), ['a: unknown key NoSuchKey', 'a: unknown gesture nope',
    'b: no keyboard-operable path', 'b: no gesture and no reason', 'c: no gesture and no reason'])
})

// ---- actor clock -------------------------------------------------------------------------------------
check('actor clock: exposures are quantized to the cadence and the 3D pose time is held to 12 Hz', () => {
  const clock = createActorClock()
  clock.begin(1000, POSE_MS['3D'])
  assert.deepEqual([0, 82, 83, 84, 166, 167, 749].map(ms => clock.beat(1000 + ms, 12)), [0, 0, 0, 1, 1, 2, 8])
  assert.equal(clock.seconds(1000 + 90), 1 / 12)
  assert.equal(clock.seconds(1000 + 5000), 9 / 12)
  assert.equal(clock.seconds(900), 0)
  assert.equal(cadenceFor('3D'), CADENCE['3D'])
  assert.equal(cadenceFor('2.5D'), CADENCE.other)
})
check('actor clock: the wake-up delay lands on the next exposure and is null after the pose window, so the room sleeps', () => {
  const clock = createActorClock()
  clock.begin(0, 500)
  assert.equal(clock.active(499), true)
  assert.equal(clock.delay(0, 10), 100)
  assert.ok(Math.abs(clock.delay(30, 10) - 70) < 1e-9)
  assert.equal(clock.delay(99.5, 10), 4)               // never a busy loop
  assert.equal(clock.delay(500, 10), null)
  assert.equal(clock.active(500), false)
  // a chain of wake-ups from the first exposure ends in finitely many steps
  let t = 0, wakes = 0
  for (let d = clock.delay(t, 10); d !== null; d = clock.delay(t, 10)) { t += d; wakes++; assert.ok(wakes < 20) }
  assert.equal(wakes, 5)
})
check('actor clock: stop clears the pose at once and an unused clock never schedules', () => {
  const clock = createActorClock()
  assert.equal(clock.delay(123456, 12), null)
  clock.begin(0, 750)
  assert.ok(clock.delay(10, 12) > 0)
  clock.stop()
  assert.equal(clock.delay(10, 12), null)
  assert.equal(clock.active(10), false)
})

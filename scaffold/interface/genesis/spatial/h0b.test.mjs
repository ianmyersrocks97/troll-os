// Focus 21 H0b contract tests against FOCUS21-H0a-r3 and the intake SPATIAL.md H0b row.
import assert from 'node:assert/strict'
import {test} from 'node:test'
import {createHash} from 'node:crypto'
import {existsSync, readFileSync} from 'node:fs'
import {LAUNCH_ROLES, createRoleRegistry} from '../role-registry.mjs'
import {GUIDES, LOCAL_PACK} from './boards.mjs'
import {
  createBeatCursor, legacyAffectToPose, parseBeat, parseStageBeat, poseToLegacyAffect, projectBeatEvent,
  v2Actions, zooms,
} from './beat.mjs'
import {terminalText} from './ink.mjs'
import {offlineWorld, resolveAlias, WORLD_EDITIONS, WORLD_THEMES} from './world.mjs'
import {
  ACTIVITY, EVENTS, INTENTS, INTERNAL_EVENTS, POWER, REST, SCENE_LIMITS, STAGES,
  intentResult, parseFraming, parseScene, projectSceneEvent, step,
} from './scene.mjs'
import v1 from './stagebeat-v1.json' with {type: 'json'}

// Focus 18 standard: a filter that selects nothing must fail loudly, not pass.
let ran = 0
process.on('exit', () => { if (!ran) { console.error('h0b.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, fn, options = {}) => test(name, options, (...args) => { ran++; return fn(...args) })

const V1_SHA = '5bfa7f42f39b7c9d84e686980a6ffb16daef55e7057cc53a0de37e88cac86fef'
const sha = bytes => createHash('sha256').update(bytes).digest('hex')
const pair = LOCAL_PACK[0]
const beatOf = (action, extra = {}) => ({version: 2, action, god_id: pair.god_id, room_id: pair.room_id,
  emotion_index: 0, camera_shot: 'DESK_MEDIUM', dialogue: '',
  ...(action === 'SET_MODE' ? {mode: 'GENIE'} : action === 'ADD_PROP' ? {prop_id: pair.props[0]} : {}), ...extra})
const opts = {pack: LOCAL_PACK, currentRoom: pair.room_id}
const sceneOf = (extra = {}) => ({version: 'hive.scene.v1', place: 'Z2', depth: 0, slot_id: 'slot:place:P01',
  cursor: 'task:1', panels: [{panel: 'resources', truth: 'live', age_ms: 0}], ...extra})
const frame = (extra = {}) => ({scene_id: 'home-01', camera_anchor: [0.5, 0.4], subject_pivot: [0.5, 0.6],
  ui_left_safe: [0, 0, 0.25, 1], ui_right_safe: [0.75, 0, 0.25, 1], base16_palette_seed: '1a2b3c',
  beat_enter: 0, beat_peak: 400, beat_hold: 400, beat_exit: 1200, ...extra})

check('StageBeat v1 matches the byte-exact owner source and stays compatible', () => {
  const fixture = readFileSync(new URL('./fixtures/stagebeat-v1.source.json', import.meta.url))
  assert.equal(sha(fixture), V1_SHA)
  assert.ok(fixture.equals(readFileSync(new URL('./stagebeat-v1.json', import.meta.url))))
  const source = JSON.parse(fixture)
  assert.deepEqual(source.required, ['action', 'god_id', 'room_id', 'emotion_index', 'camera_shot', 'dialogue'])
  assert.deepEqual([source.properties.action.enum.length, source.properties.god_id.enum.length,
    source.properties.room_id.enum.length], [4, 9, 6])
  assert.deepEqual([source.properties.emotion_index.minimum, source.properties.emotion_index.maximum,
    source.properties.dialogue.maxLength], [0, 10, 180])
  for (const action of source.properties.action.enum) for (const god_id of source.properties.god_id.enum) {
    const beat = {action, god_id, room_id: source.properties.room_id.enum[0], emotion_index: 10,
      camera_shot: 'CLOSE_UP', dialogue: 'x'.repeat(180)}
    assert.equal(parseStageBeat(beat).ok, true)
    assert.equal(parseBeat(beat).error, 'pack_unavailable') // parsing alone never selects an asset
    assert.equal(parseStageBeat({...beat, version: 2}).ok, true) // structural only; binding is separate
    assert.equal(parseBeat({...beat, version: 2}, opts).error, 'invalid_binding')
  }
})

check('closed input, pack, scene and framing schemas reject unknown, wrong-type, out-of-range and oversize', () => {
  const beat = beatOf('STAGE_INTRO')
  for (const bad of [{extra: 1}, {emotion_index: '1'}, {emotion_index: 1.5}, {emotion_index: 11}, {emotion_index: -1},
    {version: '2'}, {version: true}, {version: 3}, {dialogue: 'x'.repeat(181)}, {dialogue: 7}, {camera_shot: 'WIDE'},
    {place: 'Z4'}, {place: 'slot:place:P01'}, {realm: 'kernel_drivers'}, {theme: 'Greek'}, {god_id: '../x'}]) {
    assert.equal(parseBeat({...beat, ...bad}, opts).ok, false, JSON.stringify(bad))
  }
  assert.equal(parseStageBeat(JSON.stringify(beat).replace('}', ',"pad":"' + 'x'.repeat(8192) + '"}')).ok, false)
  assert.equal(parseStageBeat(JSON.stringify(beat).replace('{', '{"action":"STAGE_OUTRO",')).ok, false) // duplicate key
  // pack: missing, unknown field, wrong type, oversize
  assert.equal(parseBeat(beat, {}).error, 'pack_unavailable')
  for (const pack of [[{...pair, role: 'image'}], [{...pair, props: 'hammer'}], [{...pair, props: [1]}],
    [pair, ...Array.from({length: 256}, (_, i) => ({god_id: 'g', room_id: 'r' + i, props: []}))],
    [{...pair, props: Array.from({length: 129}, (_, i) => 'p' + i)}], [pair, pair]]) {
    assert.equal(parseBeat(beat, {pack}).error, 'invalid_binding')
  }
  // scene
  assert.equal(parseScene(sceneOf()).ok, true)
  for (const bad of [{confidence: 0.99}, {action: 'launch'}, {app_id: 'x'}, {context: 'x'}, {depth: '1'}, {depth: 7},
    {depth: -1}, {place: 'Z5'}, {slot_id: 'slot:place:P15'}, {slot_id: 'Workshop'}, {cursor: 3}, {role: 'zeus'},
    {skin: 'fantasy'}, {version: 'hive.scene.v2'},
    {panels: Array.from({length: SCENE_LIMITS.panels + 1}, (_, i) => ({panel: 'p' + i, truth: 'live', age_ms: 0}))},
    {panels: [{panel: 'a', truth: 'live', age_ms: -1}]}, {panels: [{panel: 'a', truth: 'true', age_ms: 0}]},
    {panels: [{panel: 'a', truth: 'live', age_ms: 0, grant: 1}]},
    {panels: [{panel: 'a', truth: 'live', age_ms: 0}, {panel: 'a', truth: 'mock', age_ms: 0}]}]) {
    assert.equal(parseScene(sceneOf(bad)).ok, false, JSON.stringify(bad))
  }
  assert.equal(parseScene(JSON.stringify(sceneOf({cursor: 'x'.repeat(90), panels: Array.from({length: 8},
    (_, i) => ({panel: 'panel' + i, truth: 'replay', age_ms: 86_400_000}))})) + ' '.repeat(SCENE_LIMITS.bytes)).ok, false)
  // framing
  assert.deepEqual(parseFraming(frame()), {ok: true, occupancy: null, onPixels: 'NOT_RUN'})
  for (const bad of [{extra: 1}, {camera_anchor: [0.5]}, {camera_anchor: [1.2, 0]}, {subject_pivot: ['0', 0]},
    {ui_left_safe: [0, 0, 0.6, 1]}, {ui_right_safe: [0.2, 0, 0.3, 1]}, {ui_left_safe: [0, 0, 0, 1]},
    {base16_palette_seed: 'zzzzzz'}, {beat_peak: -1}, {beat_hold: 300}, {beat_exit: 1.5}, {scene_id: '../x'}]) {
    assert.equal(parseFraming(frame(bad)).ok, false, JSON.stringify(bad))
  }
})

check('framing admits 25-45% MICRO occupancy, keeps safe areas free and leaves watch pixels NOT_RUN', () => {
  const raster = (crop, cols, rows, fill) => {
    const cells = new Uint8Array(cols * rows)
    for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) cells[y * cols + x] = fill(x / cols, y / rows) ? 1 : 0
    return {crop, cells}
  }
  const band = (lo, hi) => (x, y) => x >= 0.25 && x < 0.75 && y >= lo && y < hi
  assert.equal(parseFraming(frame(), raster('MICRO', 24, 24, band(0, 0.5))).ok, true) // 12x12 / 576 = 25%
  assert.equal(parseFraming(frame(), raster('MICRO', 24, 24, band(0, 0.5 - 1 / 24))).error, 'occupancy')
  assert.equal(parseFraming(frame(), raster('MICRO', 24, 24, (x, y) => x >= 0.25 && x < 0.75 && y < 0.95)).error, 'occupancy')
  assert.equal(parseFraming(frame(), raster('MICRO', 24, 24, (x, y) => x < 0.5 && y < 0.6)).error, 'subject_in_safe_area')
  const watch = parseFraming(frame(), raster('WATCH', 20, 12, band(0, 0.75)))
  assert.equal(watch.ok, true)
  assert.equal(watch.onPixels, 'NOT_RUN')
  assert.equal(parseFraming(frame(), {crop: 'MICRO', cells: new Uint8Array(10)}).error, 'invalid_raster')
  assert.equal(parseFraming(frame(), {crop: 'HUGE', cells: new Uint8Array(576)}).error, 'invalid_raster')
})

// Every event with every admissible argument class.
const ARGS = {beat: Array.from({length: 11}, (_, i) => i),
  device: ['aod', 'watch', 'xr'].flatMap(tier => [{tier, proven: false}, {tier, proven: true}]),
  jump: [null, {placeId: 'slot:place:P04', domainId: 'slot:domain:D05'}]}
const moves = state => EVENTS.flatMap(event => (ARGS[event] ?? [undefined]).map(arg => [event, arg, step(state, event, arg)]))
const key = s => JSON.stringify(s)
function explore(filter = () => true) {
  const seen = new Map([[key(REST), REST]])
  const edges = new Map()
  const queue = [REST]
  while (queue.length) {
    const s = queue.shift()
    const out = moves(s).filter(([event, arg]) => filter(event, arg))
    edges.set(key(s), out)
    for (const [, , next] of out) {
      assert.ok(next, 'admissible event refused')
      if (!seen.has(key(next))) { seen.set(key(next), next); queue.push(next) }
    }
  }
  return {seen, edges}
}

check('exhaustive four-region walk: no stuck state, no unbounded loop, STOP and recovery preempt everywhere', () => {
  const {seen, edges} = explore()
  assert.ok(seen.size > 100 && seen.size <= ACTIVITY.length * 3 * 11 * POWER.length * zooms.length)
  const restKey = key(REST)
  for (const s of seen.values()) {
    assert.ok(ACTIVITY.includes(s.activity) && POWER.includes(s.power) && zooms.includes(s.place))
    assert.ok(['DORMANT', 'IDLE', 'ATTENTIVE'].includes(s.resume) && Number.isInteger(s.pose))
    const stopped = step(s, 'stop')
    assert.equal(stopped.activity, 'STOPPED')
    assert.equal(stopped.pose, 0)
    assert.equal(step(stopped, 'beat', 5).pose, 0) // no animation starts while stopped
    const recovered = step(s, 'recover')
    assert.equal(recovered.pose, 0)
    assert.equal(recovered.activity, s.activity === 'STOPPED' ? 'STOPPED' : s.resume) // view restart keeps STOP
    assert.equal(step(s, 'nonsense'), null)
    assert.equal(step(s, 'beat', 11), null)
    assert.equal(step(s, 'device', {tier: 'phone', proven: true}), null)
    assert.equal(step(s, 'jump', 'slot:place:P04'), null) // raw text never navigates
    // Closed arguments (GPT review I1): extra keys, unknown slots and non-boolean proofs fail closed.
    const ok = {placeId: 'slot:place:P04', domainId: null}
    assert.notEqual(step(s, 'jump', ok), null)
    for (const bad of [{...ok, extra: 1}, {placeId: 'slot:place:P04'}, {placeId: 'slot:place:P99', domainId: null},
      {placeId: 'P04', domainId: null}, {placeId: 'slot:place:P04', domainId: 'slot:domain:D99'},
      {placeId: 'slot:place:P04', domainId: 7}, Object.create(ok), [ok]]) assert.equal(step(s, 'jump', bad), null)
    for (const bad of [{tier: 'watch'}, {tier: 'watch', proven: 1}, {tier: 'watch', proven: 'true'},
      {tier: 'watch', proven: true, extra: 1}, Object.create({tier: 'watch', proven: true})]) assert.equal(step(s, 'device', bad), null)
  }
  // No stuck state: REST is reachable from every state.
  const back = new Map([...seen.keys()].map(k => [k, []]))
  for (const [from, out] of edges) for (const [, , next] of out) back.get(key(next)).push(from)
  const reach = new Set([restKey])
  const queue = [restKey]
  while (queue.length) for (const prev of back.get(queue.shift())) if (!reach.has(prev)) { reach.add(prev); queue.push(prev) }
  assert.equal(reach.size, seen.size)
  // No unbounded loop: timer-driven events alone always settle (no cycle other than a fixed point).
  for (const s of seen.values()) {
    const path = new Set()
    const visit = node => {
      const k = key(node)
      assert.ok(!path.has(k), 'internal cycle at ' + k)
      path.add(k)
      for (const event of INTERNAL_EVENTS) {
        const next = step(node, event)
        if (key(next) !== k) visit(next)
      }
      path.delete(k)
    }
    visit(s)
  }
})

check('an alert restores the previous idle substate; device tiers need a recorded device proof', () => {
  for (const [bus, idle] of [['rest', 'IDLE'], ['listen', 'ATTENTIVE'], ['quiet', 'DORMANT']]) {
    for (const busy of [[], ['progress'], ['speak'], ['progress', 'speak']]) {
      let s = step(REST, bus)
      for (const event of busy) s = step(s, event)
      s = step(s, 'alert')
      assert.equal(s.activity, 'ALERTING')
      assert.equal(step(s, 'alert_clear').activity, idle)
    }
  }
  const {seen} = explore((event, arg) => event !== 'device' || arg.proven === false)
  assert.ok([...seen.values()].every(s => ['DESKTOP_REACTIVE', 'CALM', 'SUSPENDED'].includes(s.power)))
})

check('device power tiers on real hardware', () => {}, {skip: 'NOT_RUN: AOD_LOWBIT, WATCH_ACTIVE and XR_STEREO need device proof'})

check('all 13 realm aliases in source order 0-12 resolve by stable ID, deferred rows leave the view unchanged', () => {
  const expected = [ // SPATIAL.md table: [alias, host place, domain target]
    ['hive_core', 'P01', null], ['creative_studio', 'P04', null], ['nav_browser', 'P03', 'D03'],
    ['notes_archive', 'P05', null], ['system_telemetry', 'P12', null], ['file_trunk', 'P05', null],
    ['security_vault', 'P10', null], ['arcade_games', 'P04', null], ['sound_audio', 'P04', 'D01'],
    ['comms_harbor', 'P01', 'D09'], ['backup_history', null, null], ['kernel_drivers', null, null],
    ['terminal_forge', 'P04', 'D05']]
  let supported = 0
  for (const theme of WORLD_THEMES) for (const edition of WORLD_EDITIONS) {
    const base = offlineWorld(theme, edition)
    // Reordered arrays and replaced titles, themes or boards cannot move a route.
    const scrambled = {...base, places: [...base.places].reverse().map(p => ({...p, title: 'Apollo', key: 'X'})),
      domains: [...base.domains].reverse().map(d => ({...d, title: 'Poseidon', key: 'X'}))}
    expected.forEach(([alias, host, domain], index) => {
      const want = host ? {placeId: 'slot:place:' + host, domainId: domain && 'slot:domain:' + domain} : null
      for (const world of [base, scrambled]) {
        assert.deepEqual(resolveAlias(world, alias), want, alias)
        assert.deepEqual(resolveAlias(world, index), want, alias)
      }
      const view = step(step(REST, 'zoom_out'), 'jump', resolveAlias(base, alias))
      assert.equal(view.place, want ? 'Z3' : 'Z1', alias)
      if (want && theme === 'plain' && edition === 'pantheon') supported++
    })
    for (const label of ['Workshop', 'The Forge', 'Apollo', 'poseidon', 'P04', 'slot:place:P04', 13, -1, '0'])
      assert.equal(resolveAlias(base, label), null, String(label))
  }
  assert.equal(supported, 11)
  // Authorization denial: a server-hidden place or domain fails closed and the view stays put.
  const world = offlineWorld()
  const denied = {...world, places: world.places.filter(p => p.id !== 'slot:place:P04')}
  for (const alias of ['creative_studio', 'arcade_games', 'sound_audio', 'terminal_forge']) {
    assert.equal(resolveAlias(denied, alias), null)
    assert.deepEqual(step(REST, 'jump', resolveAlias(denied, alias)), REST)
  }
  assert.equal(resolveAlias({...world, domains: world.domains.filter(d => d.id !== 'slot:domain:D05')}, 'terminal_forge'), null)
})

check('twelve intents map to their owner and first permitted result; nothing before its stage grants an effect', () => {
  const first = {'01_STATUS_GLANCE': 'H1a', '02_NOTIFY_TRIAGE': 'H3', '03_APP_LAUNCH': 'H3', '04_CMD_DELEGATE': 'H4',
    '05_FOCUS_GUARD': null, '06_NAV_GUIDE': 'H2', '07_MEDIA_TRANSPORT': 'H4', '08_TIMER_ALARM': 'H3',
    '09_SYSTEM_RECOVERY': 'H1a', '10_PERSONA_SWAP': 'H1c', '11_TIER_HANDOFF': 'H1a', '12_PLAY_MINIGAME': 'H2'}
  assert.deepEqual(INTENTS.map(i => i.id), Object.keys(first))
  // Pinned copy of every row (GPT review I2): a change in scene.mjs must be made here too, on purpose.
  const expected = {
    '01_STATUS_GLANCE': ['/api/health + authorized snapshot + P12', 'local status with age', null, []],
    '02_NOTIFY_TRIAGE': ['NeedsYouQueue + Harmonia digest', 'observe', 'H4', []],
    '03_APP_LAUNCH': ['Focus 19 app isolation + approved launch adapter', 'observe a harness-launched surface', 'H4', ['focus19_confinement']],
    '04_CMD_DELEGATE': ['task API + S13 routing', 'show a Proposal', 'H4', []],
    '05_FOCUS_GUARD': ['Membrane.override + voice Quiet + manual lock', 'immediate local user override', null, []],
    '06_NAV_GUIDE': ['World Mapper + existing menu', 'opt-in highlights with plain-language alternatives', null, []],
    '07_MEDIA_TRANSPORT': ['existing local media controls', 'authorized player actions', 'H4', []],
    '08_TIMER_ALARM': ['Focus 13 FocusChronometer', 'read timers', 'H4', []],
    '09_SYSTEM_RECOVERY': ['host reload + Sway supervision', 'local view recovery only', null, []],
    '10_PERSONA_SWAP': ['RoleRegistry + presenter + skin selection', 'visual change only', 'H4', []],
    '11_TIER_HANDOFF': ['paired-device mesh + redacted snapshot', 'read-only mirror', null, ['pairing', 'revocation']],
    '12_PLAY_MINIGAME': ['Focus 16 Game Forge + isolated launcher', 'project view only', 'H4', ['isolation_signoff', 'trap_save_stop_restore']],
  }
  const all = {authorized: true, proofs: ['focus19_confinement', 'pairing', 'revocation', 'isolation_signoff', 'trap_save_stop_restore']}
  for (const intent of INTENTS) {
    assert.equal(intent.first, first[intent.id])
    assert.deepEqual([intent.owner, intent.result, intent.effect, intent.needs], expected[intent.id], intent.id)
    for (const stage of STAGES) {
      const at = STAGES.indexOf(stage)
      const full = intentResult(intent.id, {stage, ...all})
      const before = intent.first !== null && at < STAGES.indexOf(intent.first)
      assert.equal(full.ok, !before, intent.id + stage)
      if (full.ok) assert.deepEqual([full.owner, full.result], [intent.owner, intent.result])
      assert.equal(full.effect, intent.effect !== null && at >= STAGES.indexOf(intent.effect))
      assert.equal(intentResult(intent.id, {stage, proofs: all.proofs}).effect, false) // denial fails closed
      assert.equal(intentResult(intent.id, {stage, authorized: 'yes', proofs: all.proofs}).effect, false)
      if (intent.needs.length) assert.equal(intentResult(intent.id, {stage, authorized: true}).effect, false)
    }
    assert.equal(intentResult(intent.id).effect, false) // H0b grants nothing
  }
  assert.ok(INTENTS.every(i => i.effect === null || STAGES.indexOf(i.effect) >= STAGES.indexOf('H4')))
  assert.equal(intentResult('05_FOCUS_GUARD').ok, true)
  assert.equal(intentResult('11_TIER_HANDOFF', {stage: 'H6'}).ok, false) // read-only mirror needs pairing + revocation
  for (const bad of ['13_EXTRA', 'STATUS_GLANCE', '__proto__', 1]) assert.equal(intentResult(bad, {stage: 'H6', ...all}).ok, false)
  assert.equal(intentResult('01_STATUS_GLANCE', {stage: 'H9'}).ok, false)
})

check('six Forge role bindings hold and visual keys never grant a role', () => {
  const pairs = {craft: 'Hephaestus', image: 'Poseidon', model3d: 'Daedalus', plan: 'Athena', device: 'Hermes', sound: 'Apollo'}
  assert.deepEqual(Object.fromEntries(LAUNCH_ROLES.map(r => [r.id, r.display_name])), pairs)
  assert.deepEqual(Object.fromEntries(GUIDES.filter(g => g.role).map(g => [g.role, g.name])), pairs)
  for (const g of GUIDES.filter(g => !g.role)) assert.equal(createRoleRegistry().get(g.name.toLowerCase()), null, 'a guide without a role stays without one')
  const registry = createRoleRegistry()
  const visual = [...new Set([...GUIDES.map(g => g.id), ...LOCAL_PACK.flatMap(p => [p.god_id, p.room_id, ...p.props]),
    ...v1.properties.god_id.enum, ...WORLD_THEMES, ...Object.values(pairs)])]
  for (const id of visual) assert.equal(registry.get(id), null, id)
  for (const action of v2Actions) {
    const parsed = parseBeat(beatOf(action), opts)
    assert.deepEqual(Object.keys(parsed).sort(), ['affect', 'beat', 'ok'])
    assert.ok(!('role' in parsed.beat))
    assert.equal(parseBeat(beatOf(action, {role: 'image'}), opts).ok, false)
  }
  const greek = offlineWorld('greek')
  assert.equal(greek.domains.find(d => d.id === 'slot:domain:D01').title, 'Apollo')
  assert.ok([...greek.places, ...greek.domains].every(r => !('role' in r)))
})

check('seven presentational StageBeat v2 actions, bad pairs, missing packs and structural overrides', () => {
  assert.deepEqual(v2Actions, ['STAGE_INTRO', 'PLAY_BANTER', 'STAGE_OUTRO', 'FACE_SWAP', 'CHANGE_ROOM', 'SET_MODE', 'ADD_PROP'])
  const other = LOCAL_PACK.find(p => p.god_id !== pair.god_id)
  for (const action of v2Actions) {
    assert.equal(parseBeat(beatOf(action), opts).ok, true, action)
    assert.equal(parseBeat(beatOf(action, {god_id: other.god_id}), opts).error, 'invalid_binding')
    assert.equal(parseBeat(beatOf(action, {room_id: other.room_id}), {...opts, currentRoom: other.room_id}).error, 'invalid_binding')
    assert.equal(parseBeat(beatOf(action)).error, 'pack_unavailable')
    for (const override of [{slot_id: 'slot:place:P08'}, {grant: true}, {url: 'http://x'}, {path: '../x'}, {command: 'rm'},
      {mode: 'PARODY'}, {prop_id: 'x'}, {html: '<b>'}]) {
      if (Object.keys(override)[0] === 'mode' && action === 'SET_MODE') continue
      if (Object.keys(override)[0] === 'prop_id' && action === 'ADD_PROP') continue
      assert.equal(parseBeat(beatOf(action, override), opts).ok, false, action + JSON.stringify(override))
    }
  }
  assert.equal(parseBeat(beatOf('SET_MODE', {mode: 'PARODY'}), opts).ok, false) // post-H5 director, unavailable
  assert.equal(parseBeat(beatOf('ADD_PROP', {prop_id: other.props[0]}), opts).error, 'invalid_binding')
  assert.equal(parseBeat(beatOf('STAGE_INTRO', {dialogue: '<script>'}), opts).ok, false)
})

check('expression conversion keeps the canonical ID; glyph substitutions keep one cell each', () => {
  const table = [[0, 'NEUTRAL', 0], [1, 'HAPPY', 1], [2, 'ANGRY', 1], [3, 'SAD', 1], [4, 'FEAR', 1], [5, 'HAPPY', 0.65],
    [6, 'CURIOUS_THINK', 1], [7, 'HAPPY', 1], [8, 'RELAXED', 1], [9, 'SAD', 0.30], [10, 'HAPPY', 0.85]]
  for (const [index, legacy, weight] of table) {
    const out = poseToLegacyAffect(index, 1)
    assert.equal(out.index, index) // round trip keeps the exact board index
    assert.equal(out.legacy, legacy)
    assert.ok(Math.abs(out.weight - (index === 0 ? 0 : weight)) < 1e-12)
    const back = legacyAffectToPose(out.legacy, 1)
    if ([0, 1, 2, 3, 4, 6, 8].includes(index)) assert.equal(back.index, index)
    else assert.notEqual(back.index, index) // lossy for display only; the canonical index travels separately
  }
  for (const [legacy, index] of [['CURIOUS_THINK', 6], ['FOCUSED_ALERT', 8], ['SURPRISED', 4], ['DISGUST', 0],
    ['CONTEMPT', 0], ['RELAXED', 8], ['HAPPY', 1], ['SAD', 3], ['ANGRY', 2], ['FEAR', 4], ['NEUTRAL', 0]]) {
    assert.equal(legacyAffectToPose(legacy, 0.5).index, index, legacy)
  }
  for (const bad of [['JOY', 1], ['HAPPY', 2], ['HAPPY', NaN], ['__proto__', 1]]) assert.equal(legacyAffectToPose(...bad).index, 0)
  const ascii = [65, 0x4e00, 0x1f30d, 0x0301, 9, 66]
  const text = terminalText({cols: ascii.length, rows: 1, ascii})
  assert.equal(text, 'A????B\n')
  assert.equal([...text.trimEnd()].length, ascii.length)
})

check('stale, duplicate and out-of-order events and profile or session changes are dropped; Z4 never emitted', () => {
  const beat = beatOf('PLAY_BANTER')
  const scene = sceneOf()
  for (const [project, payload, name] of [[projectBeatEvent, beat, 'beat'], [projectSceneEvent, scene, 'scene']]) {
    const ev = (sequence, extra = {}) => ({profile: 'home', generation: 2, sequence, source: 'coord', event_id: 'e' + sequence,
      [name]: payload, ...extra})
    let cursor = createBeatCursor({profile: 'home', generation: 2, sequence: 0})
    const first = project(ev(1), cursor, opts)
    assert.equal(first.ok, true)
    cursor = first.cursor
    assert.equal(project(ev(1), cursor, opts).error, 'duplicate_event')
    assert.equal(project(ev(1, {event_id: 'other'}), cursor, opts).error, 'stale_sequence')
    assert.equal(project(ev(2, {generation: 1}), cursor, opts).error, 'stale_generation')
    assert.equal(project(ev(2, {profile: 'guest'}), cursor, opts).error, 'stale_generation')
    assert.equal(project(ev(2, {extra: 1}), cursor, opts).error, 'invalid_event')
    const gap = project(ev(3), cursor, opts)
    assert.equal(gap.error, 'snapshot_required')
    assert.deepEqual(gap.resync, ['agui_snapshot', 'authenticated_task_state'])
    assert.equal(project(ev(2), gap.cursor, opts).error, 'snapshot_required') // latched until a fresh cursor
    const next = project(ev(1, {generation: 3, event_id: 'n1'}), createBeatCursor({profile: 'home', generation: 3, sequence: 0}), opts)
    assert.equal(next.ok, true)
    assert.equal(project(ev(2), next.cursor, opts).error, 'stale_generation') // old session's pending events drop
  }
  const profile = step(step(step(REST, 'zoom_in'), 'beat', 7), 'profile_change')
  assert.deepEqual([profile.place, profile.pose], ['Z2', 0])
  assert.ok(!zooms.includes('Z4'))
  assert.deepEqual([parseScene(sceneOf({place: 'Z4', depth: 1})).scene.place, parseScene(sceneOf({place: 'Z4', depth: 1})).scene.depth], ['Z3', 4])
  assert.equal(step(REST, 'legacy_z4').place, 'Z3')
  assert.equal(parseBeat(beatOf('STAGE_INTRO', {place: 'Z4'}), opts).ok, false)
})

const LIVE = process.env.HG_LIVE_PACK
check('live coordinator visual pack binds every pair', () => {
  const pack = JSON.parse(readFileSync(LIVE, 'utf8'))
  for (const entry of pack) assert.equal(parseBeat(beatOf('STAGE_INTRO', {god_id: entry.god_id, room_id: entry.room_id}), {pack}).ok, true)
}, {skip: !(LIVE && existsSync(LIVE)) && 'NOT_RUN: no live coordinator pack on this host (set HG_LIVE_PACK); the local pack is not a substitute'})

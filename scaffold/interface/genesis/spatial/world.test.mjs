import assert from 'node:assert/strict'
import test from 'node:test'
import catalog from './world.json' with {type: 'json'}
import {offlineWorld, projectWorld, readLiveWorld, resolveAlias, WORLD_EDITIONS, WORLD_THEMES} from './world.mjs'

const expectedControls = ['stop', 'permissions', 'activity', 'memory', 'data_export', 'limits', 'why_result']
const place = code => `slot:place:${code}`
const domain = code => `slot:domain:${code}`

function mapperResponse(theme = 'plain', edition = 'pantheon', custom = {}) {
  const editionId = `edition.${edition}`
  const world_map = structuredClone(catalog.world)
  const menus = structuredClone(catalog.menus[editionId])
  const titles = {...catalog.titles[theme], ...custom}
  function applyTitle(slot) {
    slot.title = titles[slot.slot_id] ?? slot.title
  }
  for (const [region, {places}] of Object.entries(world_map.regions)) {
    for (const item of places) {
      applyTitle(item)
      item.positions.forEach(applyTitle)
      item.domains.forEach(applyTitle)
    }
    menus.regions[region].forEach(applyTitle)
  }
  menus.positions.forEach(applyTitle)
  menus.domains.forEach(applyTitle)
  world_map.domains.forEach(applyTitle)
  for (const item of Object.values(menus.controls)) {
    item.place_title = titles[item.place_id] ?? item.place_title
  }
  menus.pack = world_map.pack = theme
  return {ok: true, pack: theme, edition: editionId, packs: WORLD_THEMES, menus, world_map, custom_labels: custom}
}

test('all packs and editions reproduce the raw Python mapper and menus', () => {
  assert.deepEqual(WORLD_THEMES, ['plain', 'greek', 'starship'])
  assert.deepEqual(WORLD_EDITIONS, ['butler', 'genie', 'pantheon'])
  for (const theme of WORLD_THEMES) {
    for (const edition of WORLD_EDITIONS) {
      const world = offlineWorld(theme, edition)
      assert.deepEqual(projectWorld(mapperResponse(theme, edition)), world)
      assert.deepEqual(world.regions, ['above', 'center', 'below', 'edge'])
      assert.deepEqual(Object.keys(world.controls), expectedControls)
      assert.equal(world.domains.length, 9)
      assert.equal(world.places.length, {butler: 10, genie: 12, pantheon: 14}[edition])
      assert.equal(world.positions.length, edition === 'pantheon' ? 21 : 12)
      assert.ok(world.positions.every(seat => ['locked', 'split', 'open'].includes(seat.lock) &&
        typeof seat.job === 'string' && typeof seat.advanced === 'boolean' &&
        world.places.some(parent => parent.id === seat.parent && parent.region === seat.region)))
      for (const item of Object.values(world.controls)) {
        assert.equal(item.reachable, true)
        assert.ok(world.places.find(parent => parent.id === item.placeId).controls.includes(item.id))
      }
    }
  }
})

test('all 13 import aliases preserve stable targets in all skins and editions', () => {
  const table = [
    ['hive_core', 'P01', null],
    ['creative_studio', 'P04', null],
    ['nav_browser', 'P03', 'D03'],
    ['notes_archive', 'P05', null],
    ['system_telemetry', 'P12', null],
    ['file_trunk', 'P05', null],
    ['security_vault', 'P10', null],
    ['arcade_games', 'P04', null],
    ['sound_audio', 'P04', 'D01'],
    ['comms_harbor', 'P01', 'D09'],
    ['backup_history', null, null],
    ['kernel_drivers', null, null],
    ['terminal_forge', 'P04', 'D05'],
  ]
  for (const theme of WORLD_THEMES) {
    for (const edition of WORLD_EDITIONS) {
      const world = offlineWorld(theme, edition)
      table.forEach(([alias, host, target], index) => {
        const expected = host ? {placeId: place(host), domainId: target ? domain(target) : null} : null
        assert.deepEqual(resolveAlias(world, alias), expected)
        assert.deepEqual(resolveAlias(world, index), expected)
      })
      assert.equal(resolveAlias(world, 'Workshop'), null)
      assert.equal(resolveAlias(world, '__proto__'), null)
    }
  }
})

test('menus define visibility and a hidden parent never gives access to a domain or seat', () => {
  const response = mapperResponse()
  response.menus.regions.center = response.menus.regions.center.filter(slot => slot.slot_id !== place('P03'))
  assert.equal(response.menus.domains.length, 9)
  const world = projectWorld(response)
  assert.equal(resolveAlias(world, 'nav_browser'), null)
  assert.ok(!world.domains.some(slot => slot.parent === place('P03')))
  assert.ok(!world.positions.some(slot => slot.parent === place('P03')))
  world.domains.push({id: domain('D03'), parent: place('P04')})
  assert.equal(resolveAlias(world, 'nav_browser'), null)
  response.menus.positions = response.menus.positions.filter(slot => slot.slot_id !== 'slot:position:S10')
  assert.ok(!projectWorld(response).positions.some(slot => slot.id === 'slot:position:S10'))
})

test('projection accepts cosmetic names and ordering without copying extra authority fields', () => {
  const response = mapperResponse('starship', 'genie', {[place('P06')]: 'Private results'})
  const center = response.world_map.regions.center.places
  const job = center.find(slot => slot.slot_id === place('P02'))
  job.canExecute = true
  job.role_id = 'unverified'
  job.positions[0].permissions = ['grant']
  response.menus.controls.stop.effect = 'run-now'
  center.reverse()
  response.menus.domains.reverse()
  const world = projectWorld(response)
  assert.equal(world.controls.why_result.placeTitle, 'Private results')
  assert.equal(world.places.find(slot => slot.id === place('P06')).title, 'Private results')
  assert.equal(world.places.find(slot => slot.id === place('P02')).role_id, undefined)
  assert.equal(world.places.find(slot => slot.id === place('P02')).canExecute, undefined)
  assert.equal(world.positions[0].permissions, undefined)
  assert.equal(world.controls.stop.effect, undefined)
})

test('malformed topology, out-of-edition visibility, and extra controls fail closed', () => {
  const edits = [
    response => { response.ok = false },
    response => { response.edition = 'edition.unknown' },
    response => { response.world_map.counts.domains = 10 },
    response => { response.world_map.regions.extra = {region: 'extra', places: []} },
    response => { response.world_map.regions.above.places[0].region = 'below' },
    response => { response.world_map.regions.above.places[0].slot_id = place('P42') },
    response => { response.world_map.regions.above.places[0].positions.pop() },
    response => { response.world_map.regions.above.places[0].positions[0].lock = 'bogus' },
    response => { response.world_map.domains[0].place_id = place('P14') },
    response => { response.menus.domains[0].slot_id = response.menus.domains[1].slot_id },
    response => { response.menus.regions.above[0].title = '<img>' },
    response => {
      const hidden = catalog.menus['edition.pantheon'].regions.edge.find(slot => slot.slot_id === place('P11'))
      response.menus.regions.edge.push(hidden)
    },
    response => {
      response.menus.positions.push(catalog.menus['edition.pantheon'].positions.find(slot => slot.advanced))
    },
    response => { response.menus.controls.extra = {label: 'Launch'} },
    response => { response.menus.controls.stop.place_id = place('P05') },
    response => {
      response.menus.regions.center = response.menus.regions.center.filter(slot => slot.slot_id !== place('P02'))
    },
  ]
  for (const edit of edits) {
    const response = mapperResponse('plain', 'butler')
    edit(response)
    assert.throws(() => projectWorld(response), TypeError, edit.toString())
  }
  assert.throws(() => offlineWorld('invented'), TypeError)
  assert.throws(() => offlineWorld('plain', 'admin'), TypeError)
})

function delayedMap(t, replies, kiosk=true) {
  t.mock.timers.enable({apis: ['setTimeout']})
  let run
  const seen=[], requests=[]
  const cancel=readLiveWorld({
    isKiosk:()=>kiosk,
    whenReady(fn){run=fn;return ()=>{run=null}},
    async getSlotsWorld(theme){
      requests.push(theme)
      const next=replies.shift()
      if(next instanceof Error) throw next
      return next
    },
  },'plain',data=>seen.push(data))
  return {ready:()=>run?.(), seen, requests, cancel, async advance(ms=0){
    t.mock.timers.tick(ms)
    await new Promise(resolve=>setImmediate(resolve))
  }}
}

test('a late kiosk can install its bridge before the first authorized read', async t=>{
  const x=delayedMap(t,[mapperResponse('plain','butler')])
  await x.advance(5200)
  assert.deepEqual([x.seen,x.requests],[[],[]])
  x.ready()
  await x.advance()
  assert.equal(x.seen[0].edition,'butler')
  x.ready()
  await x.advance(21000)
  assert.deepEqual(x.requests,['plain'])
  assert.equal(x.seen.length,1)
})

for(const code of ['stale_token','malformed','missing_token','not_ready','disconnect'])
  test('map read recovers through a kiosk restart after '+code,async t=>{
  const x=delayedMap(t,[Object.assign(Error(),{code}),mapperResponse()])
  x.ready()
  await x.advance()
  assert.deepEqual(x.seen,[])
  await x.advance(999)
  assert.equal(x.requests.length,1)
  await x.advance(1)
  assert.equal(x.seen[0].edition,'pantheon')
  assert.deepEqual(x.requests,['plain','plain'])
})

for(const value of [Object.assign(Error(),{code:'forbidden_method'}), {ok:true,world_map:null}])
  test('failed policy or invalid map does not retry or supply an offline world ('+(value.code||'shape')+')',async t=>{
    const x=delayedMap(t,[value,mapperResponse()])
    x.ready()
    await x.advance()
    await x.advance(21000)
    assert.deepEqual(x.seen,[null])
    assert.equal(x.requests.length,1)
  })

for(const phase of ['waiting','read','retry'])test('revoking the room cancels its map during '+phase,async t=>{
  const x=delayedMap(t,[phase==='retry'?Object.assign(Error(),{code:'disconnect'}):mapperResponse()])
  if(phase!=='waiting')x.ready()
  if(phase==='retry')await x.advance()
  x.cancel()
  x.ready()
  await x.advance(21000)
  assert.equal(x.requests.length,phase==='waiting'?0:1)
  assert.deepEqual(x.seen,[])
})

test('a cold Coordinator can arrive several seconds after WebKit', async t=>{
  const pending=Object.assign(Error(),{code:'malformed'})
  const x=delayedMap(t,[pending,pending,pending,mapperResponse()])
  x.ready()
  await x.advance()
  for (const delay of [1000,2000,4000]) {
    await x.advance(delay-1)
    assert.deepEqual(x.seen,[])
    await x.advance(1)
  }
  await x.advance(21000)
  assert.deepEqual(x.requests,Array(4).fill('plain'))
  assert.equal(x.seen.length,1)
  assert.equal(x.seen[0].edition,'pantheon')
})

test('unavailable kiosks stop after six retries inside the original deadline',async t=>{
  const failure=Object.assign(Error(),{code:'coordinator_error'})
  const x=delayedMap(t,[...Array(7).fill(failure),mapperResponse()])
  x.ready()
  for(const step of [0,1000,2000,4000,4000,4000,4000,21000])await x.advance(step)
  assert.equal(x.requests.length,7)
  assert.deepEqual(x.seen,[null])
})

for(const end of ['deadline','cancel','denial'])test('a later map retry cannot outlive '+end,async t=>{
  const pending=Object.assign(Error(),{code:'not_ready'})
  const denied=Object.assign(Error(),{code:'forbidden_path'})
  const x=delayedMap(t,[pending,pending,denied,mapperResponse()])
  if(end==='deadline')await x.advance(18000)
  x.ready()
  await x.advance()
  await x.advance(1000)
  if(end==='cancel')x.cancel()
  await x.advance(2000)
  await x.advance(21000)
  assert.equal(x.requests.length,end==='denial'?3:2)
  assert.deepEqual(x.seen,end==='cancel'?[]:[null])
})
for (const kiosk of [true,false])test('late reads after the '+(kiosk?'kiosk':'HTTP')+' deadline are ignored', async t=>{
  const x=delayedMap(t,[mapperResponse()],kiosk)
  await x.advance(kiosk?20000:4000)
  x.ready()
  await x.advance()
  assert.deepEqual(x.seen,[null])
  assert.equal(x.requests.length,kiosk?0:1)
})

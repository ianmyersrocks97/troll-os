import assert from 'node:assert/strict'
import test from 'node:test'
import {HOME, HIT_MS, STRIDE, blows, changePlan, handPlan, shine, splitPlan, taskPlan, walk} from './staging.mjs'
import {KINDS, POOL, pieces} from './prop-fx.mjs'

const near = (a, b, by = 1e-6) => Math.abs(a - b) <= by
const apart = (a, b) => Math.hypot(a.x - b.x, a.z - b.z)
const works = [2.4, 3.2, 4].map(duration => ({duration, hit: [duration * .4, duration * .8], kind: 'strike'}))
const TABLE = {x: .68, z: .2}, PIER = {x: -4.57, z: .62}, LAMP = {x: -3.37, z: .12}
const scan = (plan, see, step = 1000 / 24) => { for (let ms = 0; ms < plan.total; ms += step) see(plan.at(ms), ms) }

test('a walk covers its route at a steady pace, turns the short way and ends with feet together', () => {
  const way = walk([[0, 0], [0, 4]], 3, .1)
  assert.deepEqual([way.at(0).x, way.at(0).z, way.at(0).yaw, way.at(0).walk], [0, 0, 3, 0])
  const end = way.at(way.total)
  assert.ok(near(end.z, 4) && near(end.yaw, .1) && end.walk === 0 && end.strides === 8 && end.shade === 1)
  let last = way.at(0)
  for (let ms = 20; ms <= way.total; ms += 20) {
    const now = way.at(ms), moved = apart(now, last)
    assert.ok(moved <= .033, 'never faster than his pace')
    assert.ok(Math.abs(now.yaw - last.yaw) < .16, 'never spins')
    // Every bit of ground at full stride is matched by the legs, so the feet do not slide.
    if (last.walk === 1 && now.walk === 1 && ms > 900) assert.ok(near((now.strides - last.strides) * STRIDE, moved, 2e-3))
    last = now
  }
})

test('changing guide: the old one leaves, the new one comes, they stay apart and only the new one remains', () => {
  for (const old of [HOME, {x: -2.7, z: -2, yaw: .2}, {x: -2.82, z: -3.83, yaw: 0}]) {
    const plan = changePlan(old)
    assert.ok(plan.total < 4800, String(plan.total))
    assert.deepEqual([plan.at(0).other.x, plan.at(0).other.z, plan.at(0).other.yaw], [old.x, old.z, old.yaw])
    let dressed = false
    scan(plan, ({lead, other, dress}) => {
      assert.ok(!dressed || dress, 'the pedestal changes once')
      dressed = dress
      if (other && !lead.hidden && other.shade > .2 && lead.shade > .2 && old === HOME) assert.ok(apart(lead, other) > 1.4, 'they do not meet')
      assert.ok(apart(lead, TABLE) > 1.9 && (!other || apart(other, LAMP) > .8), 'clear of the table and the lamp')
    })
    const end = plan.at(plan.total)
    assert.ok(end.done && end.dress && end.other === null)
    assert.ok(near(end.lead.x, HOME.x) && near(end.lead.z, HOME.z) && near(end.lead.yaw, HOME.yaw) && end.lead.walk === 0 && end.lead.shade === 1)
  }
  assert.equal(changePlan(null).at(0).other, null)
})

test('show task: two loops, a blow at every hit, then the plain pose', () => {
  for (const work of works) {
    const plan = taskPlan(work), seen = new Set()
    scan(plan, ({lead}) => {
      for (const {id, age} of lead.blows ?? []) { seen.add(id); assert.ok(age >= 0 && age < HIT_MS) }
      if (lead.act) assert.ok(lead.act.name === 'WORK' && lead.act.weight >= 0 && lead.act.weight <= 1)
    })
    assert.equal(seen.size, 4)
    const hit = plan.at(work.hit[0] * 1000)
    assert.equal(hit.lead.act.weight, 1)
    assert.ok(hit.lead.glow > .99 && hit.lead.blows.some(b => b.id === 0))
    assert.ok(plan.at(plan.total).done)
    assert.equal(plan.at(plan.total - 1).lead.act, undefined)
  }
  assert.equal(shine(works[0], works[0].duration * 5, 2), 0)
  assert.deepEqual(blows(works[0], .1, 2), [])
})

test('hand over: 9 to 13 seconds, clear of each other and the furniture, the work passes once', () => {
  for (const giver of works) for (const taker of works) for (const reach of [1.2, 2.2, 3.5]) {
    const plan = handPlan({giver, taker, reach})
    assert.ok(plan.total > 9000 && plan.total < 13000, String(plan.total))
    let way = 0, taken = false, wasNear = 0, gone = false
    const gives = [], takes = []
    scan(plan, (cue, ms) => {
      const {giver: g, taker: t, parcel} = cue
      if (g && !t.hidden) assert.ok(apart(g, t) > 1.4, `they stand clear at ${ms | 0} ms: ${apart(g, t)}`)
      for (const one of [g, t]) if (one) {
        assert.ok(apart(one, TABLE) > 1.85, `clear of the table at ${ms | 0} ms`)
        assert.ok(apart(one, PIER) > 1.1 && apart(one, LAMP) > .8, `clear of the pier and the lamp at ${ms | 0} ms`)
        assert.ok([one.x, one.z, one.yaw, one.walk, one.strides, one.shade].every(Number.isFinite))
      }
      if (parcel) { assert.ok(parcel.way >= way); way = parcel.way }
      if (g?.act?.name === 'GIVE') gives.push(g.act.time)
      if (t.act?.name === 'TAKE') takes.push(t.act.time)
      assert.ok(!taken || cue.taken); taken = cue.taken
      assert.ok(Math.abs(cue.near - wasNear) < .08, 'a gentle camera'); wasNear = cue.near
      assert.ok(!gone || !g); gone = !g
    })
    assert.equal(way, 1)
    assert.ok(taken && gone && Math.max(...gives) > 1.5 && Math.max(...takes) > 1.5)
    const {spots} = plan, met = plan.at(plan.meet)
    assert.ok(near(met.giver.x, spots.giver.x, .02) && near(met.taker.x, spots.taker.x, .02) && met.giver.walk < .1 && met.taker.walk < .1)
    const end = plan.at(plan.total)
    assert.ok(end.done && end.giver === null && end.near === 0 && near(end.taker.x, HOME.x) && near(end.taker.yaw, HOME.yaw))
    // The same moment always gives the same picture.
    assert.deepEqual(plan.at(5000), handPlan({giver, taker, reach}).at(5000))
  }
})

test('every kind of light is bold, bounded, deterministic and over in time', () => {
  assert.equal(KINDS.length, 7)
  for (const kind of [...KINDS, 'veil', 'parcel']) {
    let most = 0
    for (let age = 0; age < HIT_MS; age += 20) {
      const rows = pieces(kind, age)
      assert.deepEqual(rows, pieces(kind, age))
      assert.ok(rows.flat().every(Number.isFinite) && rows.length <= POOL / 2, `${kind} ${rows.length}`)
      for (const [x, y, z, w, h, d] of rows) assert.ok(Math.hypot(x, y, z) < 2 && Math.max(w, h, d) < .5)
      most = Math.max(most, ...rows.map(r => Math.max(r[3], r[4])))
    }
    assert.ok(most >= .1, `${kind} is large enough to print: ${most}`)
    if (kind !== 'parcel') assert.deepEqual(pieces(kind, HIT_MS), [])
  }
  assert.deepEqual(pieces('constructor', 1), [])
  assert.deepEqual(pieces('strike', -1), [])
})

test('lightning split: centered on x ~ -1.95, clear of furniture and each other, settles cleanly on godA', () => {
  for (const reach of [1.4, 2.1, 3.0]) {
    const plan = splitPlan({reach})
    assert.ok(plan.total > 4000 && plan.total < 9000, String(plan.total))
    assert.ok(near(plan.center.x, -1.95, 0.05))
    let sawBolt = false, sawShock = false, sawMist = false, sawContact = false, dressed = false
    scan(plan, (cue, ms) => {
      if (cue.bolt != null) sawBolt = true
      if (cue.shockwave != null) sawShock = true
      if (cue.mist != null) sawMist = true
      if (cue.contact != null) sawContact = true
      assert.ok(!dressed || cue.dress, 'room changes once')
      dressed = cue.dress
      const {godA, godB} = cue
      if (godA && godB && !godA.hidden && !godB.hidden) {
        assert.ok(apart(godA, godB) > 1.4, `gods stay apart at ${ms | 0} ms: ${apart(godA, godB)}`)
      }
      for (const one of [godA, godB]) if (one && !one.hidden) {
        assert.ok(apart(one, TABLE) > 1.85, `clear of table at ${ms | 0} ms`)
        assert.ok(apart(one, PIER) > 1.1 && apart(one, LAMP) > 0.8, `clear of pier and lamp at ${ms | 0} ms`)
        assert.ok([one.x, one.z, one.yaw, one.walk, one.strides, one.shade].every(Number.isFinite))
      }
    })
    assert.ok(sawBolt && sawShock && sawMist && sawContact)
    const end = plan.at(plan.total)
    assert.ok(end.done && end.dress && end.godB === null && end.condense === 0)
    assert.ok(near(end.godA.x, HOME.x) && near(end.godA.z, HOME.z) && near(end.godA.yaw, HOME.yaw))
    assert.deepEqual(plan.at(1500), splitPlan({reach}).at(1500))
  }
})

import {test} from 'node:test'
import assert from 'node:assert/strict'
import {STAGE_BRANCH, ZONE_BY_ID, stagesOf} from '../src/world/zones.js'

test('a branch shows only the real stages it was given, and none without data', () => {
  assert.ok(Object.values(STAGE_BRANCH).every(id => ZONE_BY_ID[id]))
  const real = [{area: 'jobs', title: 'Order of waiting jobs', stage: 'Keep'}, {area: 'scout', title: 'Model Scout', stage: 'Suggest'}]
  assert.deepEqual(stagesOf('kernel', real), [real[0]])
  assert.deepEqual(stagesOf('hive_ai', real), [real[1]])
  assert.deepEqual(stagesOf('sound', real), [])
  for (const bad of [undefined, null, {}, [null], [{area: 'jobs', title: 'x', stage: 'Perfect'}], [{area: 'constructor', title: 'x', stage: 'Keep'}]]) assert.deepEqual(stagesOf('kernel', bad), [])
})

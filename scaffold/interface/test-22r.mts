import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {profiles,roles} from './profiles.mts'
assert.ok(Object.isFrozen(profiles.genie)&&Object.isFrozen(roles.sound))
console.log('PASS immutable roles | eight direction preset')

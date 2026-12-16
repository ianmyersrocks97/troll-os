import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {resources,resource} from './resources.mts'
assert.match(resource(resources[0]),/Free 211/)
assert.match(resource(resources[1]),/\?{24}/)
assert.match(resource({...resources[1],used:3,free:2,total:10}),/#######\?{13}\.\.\.\./)
assert.throws(()=>resource({...resources[0],free:20000}))
console.log('PASS 32 | historical | unknown capacity | invalid totals')

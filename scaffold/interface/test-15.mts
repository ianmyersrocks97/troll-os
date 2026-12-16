import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {stationView,nextStation} from './stations.mts'
const run=replay(new URL('forge.json',import.meta.url),1797411607000)
assert.equal(nextStation(run.frames,0),4)
assert.match(stationView(run.frames[4]),/STOP .*Expected RGBA/)
assert.equal(nextStation(run.frames,4),6)
assert.equal(run.final.tasks[0].state,'failed')
assert.equal(run.final.tasks[1].state,'done')
console.log('PASS 15 | encounter stops | repair is separate attempt')

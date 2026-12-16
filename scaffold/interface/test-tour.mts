import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {instruction} from './guide.mts'
import {journeys} from './journeys.mts'
const tour=replay(new URL('tour.json',import.meta.url),1797411607000)
assert.deepEqual(tour.frames.slice(1).map(f=>f.tasks[0].kind),Object.keys(journeys))
assert.equal(new Set(tour.frames.slice(1).map(f=>instruction(f.tasks[0]))).size,6)
assert.ok(tour.frames.every(f=>f.tasks[0].truth==='simulated'))
console.log('PASS tour | six roles | six journey stages | replay only')

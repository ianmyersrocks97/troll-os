import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {regions,routes,projectMap} from './regions.mts'
const s=structuredClone(sample.final)
s.tasks.push({...s.tasks[0],attempt:1,state:'failed',blocker:'Failure retained'})
assert.deepEqual(projectMap(regions,s),projectMap([...regions].reverse(),s))
assert.match(routes(s),/Failure retained/)
assert.match(routes(s),/G1.*1\/2/)
assert.throws(()=>projectMap([...regions,regions[0]],s))
console.log('PASS 16 | stable regions | attempts | gate checks')

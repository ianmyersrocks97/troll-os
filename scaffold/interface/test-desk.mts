import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {latestTask} from './stations.mts'
assert.equal(latestTask({...sample.final,tasks:[]}),undefined)
const alpha=replay(new URL('forge.json',import.meta.url),1797411607000)
assert.equal(latestTask(alpha.final)?.attempt,2)
console.log('PASS desk | empty and multi-attempt frame')

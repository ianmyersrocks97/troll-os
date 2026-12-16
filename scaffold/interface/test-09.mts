import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {inventory,readiness,tiles} from './inventory.mts'
readiness.forEach((s,i)=>{
 assert.ok(inventory(i+1).includes(s))
 assert.ok(inventory(i+1).includes(tiles[i][1]))
 assert.equal(inventory(i+1).split('[').length,2)
})
assert.throws(()=>inventory(7))
console.log('PASS 09 | six states | providers | fixture labels')

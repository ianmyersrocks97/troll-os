import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {sector} from './wheel.mts'
for(const n of [6,8])for(let i=0;i<n;i++){
 const a=i*2*Math.PI/n
 assert.equal(sector(Math.sin(a)*90,-Math.cos(a)*90,n),i)
}
assert.equal(sector(0,0),-1)
console.log('PASS 22 | clockwise 6 and 8 | center cancel')

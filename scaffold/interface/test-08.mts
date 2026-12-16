import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {direct} from './director.mts'
const cursor={source:'overseer',run:'synthetic-15',task:'G1',attempt:0}
const device={cols:80,rows:24,plain:true,kind:'desktop',showsPrivate:true}
for(const depth of [0,3] as const){
 const scene=direct(sample.final,cursor,depth,device)
 assert.deepEqual(scene,direct(sample.final,cursor,depth,device))
 assert.deepEqual(scene.cursor,cursor)
 assert.equal(scene.rows[0].reason,'CPU admission evidence missing')
 assert.equal(scene.truth,'simulated')
 assert.ok(!JSON.stringify(direct(sample.final,cursor,depth,{...device,showsPrivate:false})).includes('CPU admission'))
}
console.log('PASS 08 | same cursor | G1 both depths | restricted detail')

import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {roles,profiles,presenter} from './profiles.mts'
import {layout} from './layout.mts'
const base=layout(80,24)
for(const level of Object.keys(profiles) as (keyof typeof profiles)[]){
 for(const role of Object.keys(roles) as (keyof typeof roles)[]){
  assert.equal(presenter(level,role,true).id,'self')
  assert.equal(presenter(level,role).id,level==='pantheon'?role:'self')
  assert.deepEqual(layout(80,24),base)
 }
}
console.log('PASS 18 | 3 profiles | 6 static poses | home')

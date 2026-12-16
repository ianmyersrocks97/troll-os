import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {View,journeys} from './journeys.mts'
const v=new View()
const rev=v.select('image')
v.report(rev,'data','ready')
assert.ok(v.can('data','controls')&&!v.can('provider'))
const stages=Object.keys(journeys) as (keyof typeof journeys)[]
const play=(motion:boolean)=>stages.map((s,i)=>{v.show(s,i,motion);return v.caption})
assert.deepEqual(play(false),play(true))
v.show('load',6,true,3);v.show('wait',7,true,1)
assert.equal(v.effect?.stage,'load')
v.pose(300);assert.equal(v.effect,null);assert.equal(v.can('result'),false)
v.select('craft');v.select('sound')
assert.equal(v.report(rev,'result','ready'),false)
assert.equal(v.selected,'sound')
v.show('render',301,true);v.report(v.revision,'provider','unavailable','Offline')
assert.equal(v.pose(302),'error')
console.log('PASS 14 | six captions | priority | stale results | provider offline')

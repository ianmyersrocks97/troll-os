import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {regions,projectMap} from './regions.mts'
import {stationView} from './stations.mts'
import {recipeBook} from './recipes.mts'
import {workbench} from './graph.mts'
const loop=structuredClone(regions)
loop[0].needs=['Alpha']
assert.throws(()=>projectMap(loop,sample.final),/cycle/)
const mixed=structuredClone(sample.final)
mixed.tasks.push({...mixed.tasks[0],run:'other'})
assert.throws(()=>projectMap(regions,mixed),/streams/)
const testRun=replay(new URL('forge.json',import.meta.url),1797411607000)
testRun.final.tasks.reverse()
assert.match(stationView(testRun.final),/Attempt 2/)
assert.match(recipeBook(),/compatible no/)
assert.throws(()=>workbench('bad',false,false))
console.log('PASS graph scope | order | incompatible | unsupported output')

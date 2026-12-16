import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {links,socket,trace,workbench} from './graph.mts'
assert.equal(new Set(links.map(l=>socket(l).slice(0,3))).size,5)
assert.deepEqual(trace(links,'Alpha').map(l=>l.from),['Mesh','Render','Writer'])
const first=workbench('Alpha',false,false)
assert.match(first,/Expected RGBA, received RGB/)
assert.match(workbench('Alpha',true,false),/3 links/)
assert.doesNotMatch(workbench('Alpha',false,true),/incompatible/)
assert.equal(workbench('Alpha',false,false),first)
console.log('PASS 10 | five states | reverse trace | copy isolated | restore')

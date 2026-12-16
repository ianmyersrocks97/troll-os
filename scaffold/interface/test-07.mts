import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {Grid,ring} from './widgets.mts'
import {capture} from './capture.mts'
import {readFileSync} from 'node:fs'
assert.equal(capture,readFileSync(new URL('widgets.txt',import.meta.url),'utf8').replaceAll('\r',''))
assert.match(capture,/^[ -~\n]+$/)
for(const v of [NaN,Infinity,-1,4])assert.match(ring(v,3),/unknown/)
assert.match(ring(0,0),/unknown/)
const grid=new Grid(8,1)
grid.text(0,0,' ~');assert.deepEqual(grid.cells.slice(0,2).map(c=>c.id),[15,109])
assert.equal(grid.dirty().length,1);assert.deepEqual(grid.dirty(),[])
console.log('PASS 07 | golden 32 62 80 | ASCII | unknown progress')

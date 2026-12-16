import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {golden} from './verify.mts'
import {capture} from './capture.mts'
import {direct,stepCursor} from './director.mts'
golden('widgets.txt',capture)
assert.throws(()=>golden('widgets.txt',capture.replace('G1','G2')), {code:'ERR_ASSERTION'})
const device={cols:62,rows:20,kind:'desktop',plain:false,showsPrivate:true}
const snap=structuredClone(sample.final)
snap.tasks.push({...snap.tasks[0],attempt:1})
const cursor=stepCursor(snap,snap.tasks[0],1)
assert.equal(cursor.attempt,1)
assert.deepEqual(direct(snap,cursor,0,device).rows.map(r=>r.selected),[false,true])
snap.tasks[0].truth='live'
assert.throws(()=>direct(snap,cursor,0,device))
console.log('PASS 34 | one-cell mutation rejected | cursor identity | simulated only')

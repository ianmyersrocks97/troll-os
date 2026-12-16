import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {session15,receipts} from './session15.mts'
import {direct,cursorOf} from './director.mts'
import {routes} from './regions.mts'
import {stationView} from './stations.mts'
const replay=session15()
assert.deepEqual(replay,session15())
assert.equal(replay.frames.length,5)
assert.deepEqual(replay.final.tasks.map(t=>t.task),['G1','Headroom','Disk','Output','Verifier'])
assert.doesNotMatch(JSON.stringify(replay),/trial-|wo-|AMBER|ValueError|workflow|[A-Za-z]:\\|@/)
for(const name of Object.keys(receipts)){
  assert.throws(()=>session15(file=>file===name?Buffer.from('{}'):
    readFileSync(new URL('../../ledger/overseer/packets/HX-MASTER/a2/'+file,import.meta.url))),/evidence changed/)
}
const device={cols:80,rows:24,plain:true,kind:'desktop',showsPrivate:true}
for(const [i,frame] of replay.frames.entries()){
  assert.equal(frame.tasks.length,i+1)
  assert.equal(frame.tasks[0].state,'blocked')
  assert.match(routes(frame),/Controller refused inference/)
  assert.doesNotMatch(routes(frame),/simulated/)
  const cursor=cursorOf(frame.tasks[i])
  const map=direct(frame,cursor,0,device)
  const thread=direct(frame,cursor,3,device)
  assert.deepEqual(map.rows[i],{...thread.rows[0],artifact:undefined})
  assert.equal(map.truth,'verified')
  assert.match(stationView(frame),i?/STOP .*Fault test/:/STOP .*Controller/)
}
const mixed=structuredClone(replay.final)
mixed.tasks[0].truth='simulated'
assert.throws(()=>direct(mixed,cursorOf(mixed.tasks[0]),0,device),/provenance/)
console.log('PASS Session 15 | pinned redaction | controller refusal + four fault observations | map + thread')

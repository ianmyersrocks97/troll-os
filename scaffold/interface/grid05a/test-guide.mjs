import assert from 'node:assert/strict'
import {guideStream,guideCard} from './guide.mjs'
import {Grid} from '../widgets.mts'

const grid = new Grid(78,16)
const box = {x:3,y:3,w:37,h:7}
const event = {source:'hive',run:'a2',task:'private',attempt:1,seq:9,state:'running',
  truth:'simulated',kind:'verify',progress:{done:1,total:4},blocker:'private',actions:['private']}
const receive = guideStream()
const frame = receive(event)
assert.equal(frame[3],'[###.........] 25%')
assert.equal(frame[2],'>> Review result')
assert(!JSON.stringify(frame).includes('private'))
guideCard(grid,box,frame)
assert(grid.lines().some(line=>line.includes('>> Review result')))
for (const delta of [{seq:8},{seq:9},{seq:10,attempt:2},{seq:10,state:'invalid'},
  {seq:10,progress:{done:7,total:4}},{seq:10,truth:'<script>'}])
  assert.equal(receive({...event,...delta}),null)
assert.equal(receive({...event,seq:10,state:'blocked'})[1],'! Blocked')
const stop = receive({...event,seq:11,state:'cancelled'})
guideCard(grid,box,stop)
assert(grid.lines().some(line=>line.includes('X Cancelled')))
assert(!grid.lines().some(line=>line.includes('>>')))
assert.equal(receive({...event,seq:12}),null)
assert.equal(guideStream()({...event,state:'failed'})[1],'! Failed')
console.log('PASS Guide CPU grid | progress | cancellation | error | stale and cross-attempt refusal')

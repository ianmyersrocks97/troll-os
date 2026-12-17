import assert from 'node:assert/strict'
import {LetterPool, publicWord, type Layout} from './letters.mts'

assert.equal(process.permission.has('fs.write'),false)
const layout = (key:string, xs:number[]):Layout => ({
  level:'pantheon', key, positions:xs.map(x => ({x,y:0.5}))
})
const a = layout('sound',[0,1,2,4,3,5]) // Apollo, repeated l and o
const b = layout('sound',[0,1,5,3,3,2])
assert.equal(publicWord(a),'Apollo')
assert.equal(publicWord({level:'butler',key:'name'}),'Butler')
assert.equal(publicWord({level:'genie',key:'map'}),'Map')
for (const key of ['constructor','__proto__','toString','', 'other']) {
  for (const level of ['butler','genie','pantheon'] as const)
    assert.equal(publicWord({level,key}),null)
}

const inert = new LetterPool()
assert(inert.start(1,a,b,true))
assert.equal(inert.result,'Apollo')
assert.equal(inert.copies.length,0)
assert.deepEqual(inert.sample(1,0.5,8,2),[])

const pool = new LetterPool(32, {lettersV1:true})
assert(pool.start(1,a,b,true))
assert.equal(pool.result,'Apollo')
const first = pool.copies
assert.deepEqual(first.map(c => [c.from?.index,c.to?.index]),[[0,0],[1,1],[2,5],[4,3],[3,4],[5,2]])
assert(first.every(c => c.mode==='move' && c.from?.glyph === c.to?.glyph))
assert(Object.isFrozen(first) && Object.isFrozen(first[0]) && Object.isFrozen(first[0].to))
pool.release(1)
assert.equal(pool.copies.length,0)
assert.equal(pool.result,'Apollo')
assert(!pool.start(1,a,b,true))
assert(pool.start(2,a,b,true))
assert.deepEqual(pool.copies,first)
pool.release(1)
assert.deepEqual(pool.copies,first)
assert(!pool.start(0,b,layout('craft',[]),true))
assert.equal(pool.result,'Apollo')

// A resize replaces copies without mutating previously returned snapshots.
const resized = layout('sound',[1,2,3,4,5,6])
assert(pool.start(3,a,resized,true))
assert.equal(pool.copies[0].to?.x,1)
assert.equal(first[0].to?.x,0)
const off = {...b,get positions():never {throw Error('Motion off accessed layout')}}
assert(pool.start(4,off,off,false))
assert.equal(pool.copies.length,0)
assert.equal(pool.result,'Apollo')
assert(pool.start(5,layout('sound',[]),layout('sound',[]),true))
assert.equal(pool.copies.length,0)
assert(pool.start(6,a,layout('plan',[0]),true))
assert.equal(pool.copies.filter(c => c.mode==='fade-out').length,5)
assert.equal(pool.result,'Athena')
assert(pool.start(7,layout('plan',[NaN]),b,true))
assert.equal(pool.copies.length,6)
assert(pool.copies.every(c => c.mode==='fade-in'))
assert(pool.start(8,b,layout('unknown',[]),true))
assert.equal(pool.result,null)
assert.equal(pool.copies.length,0)
assert(pool.start(9,a,b,true))
pool.dispose()
assert(!pool.start(10,a,b,true))
assert.equal(pool.copies.length,0)
assert.equal(pool.result,'Apollo')

for (const n of [-1,0.5,257,Infinity]) assert.throws(() => new LetterPool(n),RangeError)
for (const n of [0,1,2,5]) {
  const limited = new LetterPool(n, {lettersV1:true})
  limited.start(1,a,b,true)
  assert.equal(limited.result,'Apollo')
  assert.deepEqual(limited.copies,first.slice(0,n))
}
const flight = new LetterPool(32, {lettersV1:true})
flight.start(1,a,b,true)
const halfway = flight.sample(1,0.5,8,2)
assert.deepEqual(halfway.map(q => q.x),[0,1,2,3,3.5,5])
assert(Object.isFrozen(halfway) && Object.isFrozen(halfway[0]))
flight.sample(1,0.75,8,2)
assert.deepEqual(flight.sample(1,0.5,8,2),halfway)
assert.deepEqual(flight.sample(1,NaN,8,2),[])
assert.deepEqual(flight.sample(1,0.5,0,2),[])
flight.start(2,layout('sound',[0,1]),layout('plan',[2,3]),true)
assert.deepEqual(flight.sample(1,1,8,2),[]) // A stale landing cannot clear a new flight.
assert.deepEqual(flight.sample(2,0.25,8,2).map(q=>[q.glyph,q.x,q.alpha]),
  [['A',0.5,1],['p',1,0.75],['t',3,0.25]])
assert.deepEqual(flight.sample(2,1,8,2),[])
assert.equal(flight.copies.length,0)
assert.equal(flight.result,'Athena')
assert.deepEqual(flight.sample(2,0.5,8,2),[])

const edges = {...a,positions:[{x:-0.25,y:-0.5},{x:1.5,y:1.75},{x:2,y:1},{x:-1,y:0}]}
flight.start(3,edges,edges,true)
assert.deepEqual(flight.sample(3,0.5,2,2),[
  {slot:0,glyph:'A',alpha:1,x:0,y:0,width:0.75,height:0.5,u:0.25,v:0.5},
  {slot:3,glyph:'p',alpha:1,x:1.5,y:1.75,width:0.5,height:0.25,u:0,v:0}
])
flight.release(3)
assert.deepEqual(flight.sample(3,0.5,8,2),[])
flight.start(4,a,b,false)
assert.deepEqual(flight.sample(4,0.5,8,2),[])
flight.start(5,a,b,true)
flight.dispose()
assert.deepEqual(flight.sample(5,0.5,8,2),[])
console.log('PASS CPU letters | public labels | repeats | overflow | replay | clipping | fades | landing | cancellation | motion off')

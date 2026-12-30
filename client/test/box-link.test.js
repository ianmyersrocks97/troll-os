import test from 'node:test'
import assert from 'node:assert/strict'
import {createLink} from '../src/world/link.js'
import {createKeeper} from '../src/world/keeper.js'
import {createRoom} from '../src/world/room.js'

const flush=()=>new Promise(done=>setImmediate(done))
async function fixture(t){
  const sockets=[],open=[]
  t.mock.timers.enable({apis:['setTimeout','setInterval']})
  class WS{
    constructor(){this.readyState=1;this.sent=[];sockets.push(this);queueMicrotask(()=>this.onopen())}
    send(s){this.sent.push(JSON.parse(s))}
    deliver(msg){this.onmessage({data:JSON.stringify(msg)})}
    close(){this.readyState=3} // intentionally no close event
  }
  const location={protocol:'http:',host:'127.0.0.1:10575',hostname:'127.0.0.1',port:'10575'}
  const link=createLink({onData(){},onOpen:value=>open.push(value),location,WS,
    fetchImpl:async()=>({ok:true,json:async()=>({token:'synthetic-session-only'})})})
  t.after(()=>link.close())
  await flush()
  return {link,sockets,open,tick:async ms=>{t.mock.timers.tick(ms);await flush()}}
}

test('An open socket with telemetry cannot stall startup or deliver a late save into a later request',async t=>{
  const {link,sockets,open,tick}=await fixture(t)
  const first=sockets[0]
  const load=link.load(),save=link.save({rev:1})
  await tick(4999)
  first.deliver({type:'telemetry'})
  assert(link.open)
  await tick(1)
  for(const result of await Promise.all([load,save]))assert.deepEqual(result,{ok:false,error:'offline'})
  assert.equal(first.readyState,3)
  assert(!link.open)
  await tick(1000)
  const fresh=sockets[1]
  let settled=false
  const next=link.save({rev:3}).then(r=>{settled=true;return r})
  first.deliver({type:'world_saved',ok:true,rev:2})
  first.onopen()
  first.onclose()
  await tick(100)
  assert(!settled)
  assert.deepEqual(open,[true,false,true])
  fresh.deliver({type:'world_saved',ok:true,rev:4})
  assert.equal((await next).rev,4)
  await tick(6000)
  assert(link.open)
  assert.equal(sockets.length,2)
  fresh.send=()=>{throw Error('connection failed')}
  assert.equal((await link.load()).error,'offline')
  assert(!link.open)
  await tick(1000)
  const pending=link.save({})
  link.close()
  assert.equal((await pending).error,'offline')
  await tick(30000)
  assert.equal(sockets.length,3)
})

test('Timed-out saves keep dirty edits and preserve a conflict until the player chooses',async t=>{
  const {link,sockets,tick}=await fixture(t)
  const room=createRoom()
  const local={set(v){this.data=structuredClone(v);return true},get(){return this.data}}
  let choice=null
  const keeper=createKeeper({room,file:()=>room.state(),local,link,adopt:s=>room.load(s),
    ask:q=>{choice=q;return ()=>{choice=null}}})
  const opened=keeper.open()
  await tick(5000)
  assert.deepEqual(await opened,{state:null})
  await tick(1000)
  room.run({cmd:'block.set',x:3,y:15,z:8,block:'gold'})
  keeper.touched()
  const save=keeper.save()
  await tick(5000)
  await save
  assert(keeper.dirty && local.data.dirty)
  await tick(1000)
  const reconcile=keeper.reconcile(),theirs={...createRoom().state(),rev:2}
  sockets[2].deliver({type:'world',ok:true,state:theirs})
  await reconcile
  assert(choice && room.solid(3,15,8))
  const stale=choice.theirs()
  await tick(5000)
  assert.equal(await stale,false)
  assert(choice && keeper.dirty && room.solid(3,15,8))
  await tick(1000)
  const choose=choice.theirs()
  sockets[3].deliver({type:'world',ok:true,state:theirs})
  assert(await choose)
  assert.equal(choice,null)
  assert.equal(keeper.dirty,false)
  assert(!room.solid(3,15,8))
})

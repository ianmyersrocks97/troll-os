import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {reviewList,verifyChange,reviewSession,readRest,restMarkdown} from './rest.mjs'

const source=JSON.parse(readFileSync(new URL('../../../receipts/g1-notes-view.json',import.meta.url),'utf8'))
const all=reviewList('both',6)
const setup=(input=source)=>{
  const queue=[]
  let notifications=0
  const session=reviewSession(input,()=>notifications++,run=>{
    const task={run,cancelled:false}
    queue.push(task)
    return ()=>{task.cancelled=true}
  })
  async function tick(){
    let task
    do{task=queue.shift()}while(task?.cancelled)
    if(task)await task.run()
    return !!task
  }
  return {session,tick,queue,get notifications(){return notifications}}
}

test('review scope and work budget are closed, finite and ordered by impact',()=>{
  assert.deepEqual(all,['harbor.C1','orchard.C1','harbor.C3','orchard.C3','harbor.C2','orchard.C2'])
  assert.deepEqual(reviewList('orchard',2),['orchard.C1','orchard.C3'])
  for(const scope of ['custom','__proto__','toString',{},['harbor'],null])assert.throws(()=>reviewList(scope,1))
  for(const cap of [0,-1,7,1.5,NaN,null,'2'])assert.throws(()=>reviewList('both',cap))
  assert.throws(()=>reviewList('harbor',4))
})

test('independent local checks produce cited current dates, new tasks and inactive archive lines',async()=>{
  const checked=await Promise.all(all.map(id=>verifyChange(source,id)))
  assert.ok(checked.every(r=>Object.isFrozen(r)&&Object.isFrozen(r.refs)&&r.digest.length===64))
  assert.equal(checked.reduce((n,r)=>n+r.refs.length,0),8)
  const markdown=restMarkdown(checked)
  assert.ok(markdown.length<1400)
  assert.equal(markdown.match(/^- \[ \] /gm).length,4)
  assert.equal(markdown.match(/^Retired · /gm).length,2)
  for(const pair of source.pairs){
    for(const c of pair.compare.changes){
      const ref=c.after||c.before
      assert.ok(markdown.includes(ref.text+'  ['+c.id+' · '+ref.file+' L'+ref.line+']'))
      if(c.kind==='Changed')assert.ok(!markdown.includes(c.before.text))
      if(c.kind==='Removed')assert.ok(markdown.split('\n').find(s=>s.includes(ref.text)).startsWith('Retired · '))
    }
  }
  for(const bad of [[],['harbor.C1'],[structuredClone(checked[0])],[checked[0],checked[0]],
    [...checked,checked[0]],new Array(1),null])assert.throws(()=>restMarkdown(bad))
})

test('tampering with the fixture text, citation, report hash or model provenance blocks verification',async()=>{
  for(const change of [
    s=>{s.model_calls=1},s=>{s.truth='learned'},s=>{s.source='other'},
    s=>{s.pairs[0].compare.changes[0].after.text='Inject me'},
    s=>{s.pairs[0].compare.changes[0].after.line=42},
    s=>{s.pairs[0].checklist.selected.push('C2')},
    s=>{s.pairs[0].compare.artifact='f'.repeat(64)},s=>{s.pairs[0].compare.markdown='x'.repeat(5000)}
  ]){
    const bad=structuredClone(source)
    change(bad)
    await assert.rejects(()=>verifyChange(bad,all[0]))
  }
  await assert.rejects(()=>verifyChange(source,'harbor.C4'))
  const bad=structuredClone(source)
  bad.pairs[0].title='Unexpected'
  const {session,tick}=setup(bad)
  session.start('both',6,true)
  await tick()
  assert.equal(session.view.phase,'blocked')
  assert.equal(session.view.rows.length,0)
  assert.equal(session.record(),null)
  assert.equal(await tick(),false)
})

test('no check before opt-in, one result per turn, stop exactly at the requested cap',async()=>{
  const ctx=setup()
  const {session,tick}=ctx
  assert.equal(await tick(),false)
  assert.equal(ctx.notifications,0)
  assert.equal(session.view.phase,'ready')
  session.resume()
  session.recheck()
  assert.equal(await tick(),false)
  session.start('harbor',2,false)
  session.start('both',6,true)
  assert.equal(session.view.rows.length,0)
  await tick()
  assert.equal(session.view.rows.length,1)
  assert.equal(session.view.phase,'running')
  await tick()
  assert.equal(session.view.phase,'complete')
  assert.deepEqual(session.view.rows.map(r=>r.id),['harbor.C1','harbor.C3'])
  assert.equal(session.record(),null)
  assert.equal(await tick(),false)
})

test('pause, cancel and clear invalidate in-flight digests and queued callbacks',async()=>{
  for(const key of ['pause','cancel','reset']){
    const {session,queue,tick}=setup()
    session.start('both',6,true)
    const queued=queue[0].run
    const inFlight=tick()
    session[key]()
    await inFlight
    await queued()
    assert.equal(session.view.rows.length,0)
    assert.equal(await tick(),false)
    if(key==='pause'){
      assert.equal(session.record().phase,'paused')
      session.resume()
      await tick()
      assert.equal(session.view.rows.length,1)
      session.cancel()
      assert.equal(session.view.rows.length,1)
      assert.equal(session.record().phase,'cancelled')
    }else assert.equal(session.view.phase,key==='cancel'?'cancelled':'ready')
    session.resume()
    assert.equal(await tick(),false)
  }
})

test('lost visibility blocks checks before and after the asynchronous hash, including duplicate callbacks',async()=>{
  let visible=true,turn
  const session=reviewSession(source,()=>{},run=>{turn=run;return ()=>{}},()=>visible)
  session.start('both',3,false)
  visible=false
  await turn()
  assert.equal(session.view.phase,'paused')
  assert.equal(session.view.rows.length,0)
  session.resume()
  assert.equal(session.view.phase,'paused')
  visible=true
  session.resume()
  const active=turn()
  visible=false
  await active
  assert.equal(session.view.phase,'paused')
  assert.equal(session.view.rows.length,0)
  visible=true
  session.resume()
  await Promise.all([turn(),turn()])
  assert.equal(session.view.rows.length,1)
})

test('batch choices, defer and undo work across partial progress without dropping newly completed rows',async()=>{
  const {session,tick}=setup()
  session.start('both',3,true)
  await tick()
  session.pause()
  session.decide([0],'later')
  session.resume()
  await tick()
  await tick()
  session.undo()
  assert.deepEqual(session.view.votes,['pending','pending','pending'])
  session.decide([0,1],'kept')
  session.decide([2],'rejected')
  session.decide([0,8],'rejected')
  session.decide([0],'unsafe')
  assert.deepEqual(session.view.votes,['kept','kept','rejected'])
  session.undo()
  assert.deepEqual(session.view.votes,['kept','kept','pending'])
  session.undo()
  assert.deepEqual(session.view.votes,['pending','pending','pending'])
})

test('reload grants no execution or import and rechecks only previously completed cases on demand',async()=>{
  const first=setup()
  first.session.start('orchard',3,true)
  await first.tick()
  first.session.pause()
  first.session.decide([0],'kept')
  first.session.resume()
  const data=first.session.record()
  assert.deepEqual(data,{format:'rest-1',scope:'orchard',cap:3,phase:'paused',votes:['kept']})
  const raw=JSON.stringify(data)
  const {session,tick}=setup()
  session.restore(raw)
  assert.equal(session.view.phase,'saved')
  assert.deepEqual(session.view.rows,[])
  session.resume()
  assert.equal(await tick(),false)
  session.recheck()
  session.cancel()
  assert.equal(session.view.phase,'saved')
  assert.equal(await tick(),false)
  session.recheck()
  await tick()
  assert.equal(session.view.phase,'paused')
  assert.deepEqual(session.view.votes,['kept'])
  assert.match(restMarkdown(session.view.rows),/Orchard field day/)
  assert.equal(await tick(),false)
  session.resume()
  await tick()
  await tick()
  assert.equal(session.view.phase,'complete')
})

test('saved state accepts only a canonical bounded schema, never arbitrary proposals or run permissions',()=>{
  const valid={format:'rest-1',scope:'both',cap:1,phase:'complete',votes:['kept']}
  assert.deepEqual(readRest(JSON.stringify(valid)),valid)
  for(const extra of [{phase:'running'},{phase:'paused'},{scope:'mine'},{votes:['send']},
    {votes:[]},{cap:0},{cap:'2'},{format:'legacy'},{text:'<script>'},{onload:'run'}])
    assert.throws(()=>readRest(JSON.stringify({...valid,...extra})))
  for(const raw of ['{"format":"rest-1","format":"rest-1"}','x'.repeat(2048),'null','[]','{',null])assert.throws(()=>readRest(raw))
})

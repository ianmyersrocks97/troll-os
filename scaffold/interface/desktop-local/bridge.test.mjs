import {test} from 'node:test'
import assert from 'node:assert/strict'
import {PassThrough} from 'node:stream'
import {EventEmitter} from 'node:events'
import {collect,decode,environment,request,session,checkedBytes} from './bridge.mjs'
import {guard,url} from './host.mjs'

const schema = 'typed-bridge-v1'
const a = job('a'), b = job('b')
function job(char) { return 'wo-'+char.repeat(16) }
const status = {schema,action:'status'}
const open = {schema,action:'open',job:a}
const comparison = {schema,action:'compare',pair:'harbor'}
const cite = {schema,action:'cite',job:a,change:'C1',side:'before'}
const list = {schema,action:'checklist',job:a,selected:['C1','C3']}
const reply = {action:'status',activation:false,fixture:true,model_calls:0,ok:true,
  production_admission:'BLOCKED',result:{jobs:[]},schema}
const canonical = Buffer.from(JSON.stringify(reply)+'\n')
const jobCard = {job:a,pair:'harbor',recipe:'compare',selected:[],state:'ACCEPTED',verified:true,attempts:1}

test('only the exact six sample commands are accepted',()=>{
  for (const packet of [status,open,comparison,cite,list,{schema,action:'restart'}]) {
    assert.deepEqual(request(packet),packet)
    assert.ok(Object.isFrozen(request(packet)))
    assert.throws(()=>request({...packet,path:'C:/'}))
    assert.throws(()=>request({...packet,schema:'not-v1'}))
  }
  const copy = request(list)
  assert.ok(Object.isFrozen(copy.selected))
  assert.notEqual(copy.selected,list.selected)
  for (const bad of [null,true,'',[],{}, {action:'status'}, {schema,action:'toString'},
    {schema,action:'delete'},{...status,model:true},{...open,job:a+'\n'},{...open,job:a.toUpperCase()},
    {...open,job:['wo-aaaaaaaaaaaaaaaa']},{...cite,side:'where'},{...cite,change:'C4'},
    {...comparison,pair:'Orchard'},{...comparison,pair:'../../'},{...comparison,pair:{}}]) {
    assert.throws(()=>request(bad))
  }
  for (const selected of [null,[],['C1'],['C2','C2'],['C3','C1'],['C1','C3','C2'],[, 'C3']]) {
    assert.throws(()=>request({...list,selected}))
  }
})
test('accessors, inherited fields and hidden fields never run or cross',()=>{
  let calls = 0
  const get = ()=>{ calls++; return 'status' }
  const obj = Object.defineProperty({schema},'action',{get,enumerable:true})
  const trap = Object.defineProperty(['C1','C2'],0,{get,enumerable:true})
  for (const bad of [obj,{...list,selected:trap},Object.create(status),
    Object.defineProperty({...open},'key',{value:1}),{...open,[Symbol('extra')]:true}]) {
    assert.throws(()=>request(bad))
  }
  assert.equal(calls,0)
})
test('the worker environment is allowlisted and limited to the sample profile',()=>{
  const old = process.env.NOTES_TEST_SENTINEL
  try {
    process.env.NOTES_TEST_SENTINEL = 'not-in-child'
    const env = environment()
    assert.ok(!Object.values(env).includes('not-in-child'))
    assert.deepEqual(env.HOME,env.TEMP)
    assert.match(env.USERPROFILE,/trial-bd9e1217$/)
    assert.equal(env.HOME,env.HIVE_STATE_DIR)
    assert.ok(Object.keys(env).every(k=>!/(PROXY|TOKEN|KEY|PASSWORD|NODE_|PYTHON|SECRET)/i.test(k)))
    assert.equal(env.OTEL_SDK_DISABLED,'true')
  } finally {
    if (old === undefined) delete process.env.NOTES_TEST_SENTINEL
    else process.env.NOTES_TEST_SENTINEL = old
  }
})
test('decode is one canonical, bounded reply with a matching exit',()=>{
  assert.deepEqual(decode(canonical,0),reply)
  const changed = canonical.toString().replace('"model_calls":0','"model_calls":3,"model_calls":0')
  for (const [bad,code] of [[canonical,2],[canonical,1],[canonical,null],[Buffer.alloc(24577),0],
    [Buffer.from(changed),0],[canonical.subarray(0,-1),0],[Buffer.concat([canonical,canonical]),0],
    [Buffer.from('{"ok":true}\r\n'),0],[Buffer.from('{"ok":true, "x":1}\n'),0],
    [Buffer.from('{"ok":true,"x":"☃"}\n'),0]]) {
    assert.throws(()=>decode(bad,code))
  }
})
function child() {
  const p = new EventEmitter()
  p.stdio = [new PassThrough(),new PassThrough(),new PassThrough()]
  ;[p.stdin,p.stdout,p.stderr] = p.stdio
  p.exitCode = null
  p.kill = ()=>{p.killed = true}
  return p
}
test('only a clean exit after exact pipe data succeeds',async()=>{
  const c = child(), input = Buffer.from(JSON.stringify(status))
  const pending = collect(c,input,50)
  assert.deepEqual(c.stdin.read(),input)
  assert.ok(c.stdin.writableEnded)
  c.stdout.write(canonical.subarray(0,2))
  c.stdout.write(canonical.subarray(2))
  c.emit('close',0,null)
  assert.deepEqual(await pending,reply)
})
test('bounded pipe refuses a hang, signal, stderr, oversize, malformed output or child errors',async()=>{
  for (const defect of [()=>{},p=>p.emit('close',0,'signal'),p=>p.stderr.write('secret'),
    p=>p.stdout.write(Buffer.alloc(24577)),p=>p.emit('close',0,null),
    p=>p.emit('error',Error('sensitive')),p=>p.stdin.emit('error',Error('sensitive'))]) {
    const c = child()
    const pending = collect(c,Buffer.from('test'),30)
    defect(c)
    await assert.rejects(pending,{message:'Sample could not be checked'})
    assert.equal(c.killed,true)
  }
})
test('no unknown job, stale history, or citation before checking the report',async()=>{
  let calls = 0
  const dispatch = await session(async()=>{
    calls++
    return {...reply,result:{jobs:calls === 1 ? [jobCard] : []}}
  })
  await assert.rejects(dispatch(open))
  assert.equal(calls,0)
  const r = await dispatch(status)
  assert.equal(r.result.jobs[0].job,a)
  await assert.rejects(dispatch(cite))
  await assert.rejects(dispatch(list))
  await assert.rejects(dispatch({...open,job:b}))
  assert.equal(calls,1)
  await dispatch(status)
  await assert.rejects(dispatch(open))
  assert.equal(calls,2)
})
test('bad provenance never enters the window cache',async()=>{
  for (const patch of [{activation:true},{model_calls:1},{production_admission:'PASS'},
    {action:'restart'},{fixture:false},{debug:'path'}, {result:{jobs:[{...jobCard,state:'WITHDRAWN'}]}}]) {
    const dispatch = await session(async()=>({...reply,...patch}))
    await assert.rejects(dispatch(status))
    await assert.rejects(dispatch(open))
  }
})
test('concurrent operations are refused without launching a second worker',async()=>{
  let done, calls = 0
  const dispatch = await session(()=>new Promise(resolve=>{calls++; done = resolve}))
  const pending = dispatch(status)
  await assert.rejects(dispatch(status))
  assert.equal(calls,1)
  done(reply)
  await pending
})
test('other tabs, worlds, frames and navigation lose authority',()=>{
  const frame = {url:()=>url}, page = {mainFrame:()=>frame,url:()=>url,isClosed:()=>false}, context = {}
  const source = {frame,context,page}
  assert.equal(guard(source,true,page,context),true)
  assert.equal(guard(source,false,page,context),false)
  for (const key of Object.keys(source)) assert.equal(guard({...source,[key]:{}},true,page,context),false)
  frame.url = ()=>url+'?other'
  assert.equal(guard(source,true,page,context),false)
  frame.url = ()=>url
  page.isClosed = ()=>true
  assert.equal(guard(source,true,page,context),false)
})
test('non-matching programs and oversized inputs are refused before use',()=>{
  assert.throws(()=>checkedBytes(import.meta.filename,'0'.repeat(64)))
  assert.throws(()=>checkedBytes(import.meta.filename,'0'.repeat(64),1))
})

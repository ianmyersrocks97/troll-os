import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {liveNotes,checkNotesReply} from './notes-live.mjs'

const hash=text=>createHash('sha256').update(text).digest('hex')
const archive=readFileSync(new URL('../../../receipts/g1-notes-view.json',import.meta.url),'utf8').replaceAll('\r','')
assert.equal(hash(archive),'a740eae5a24bba9428e26755d5b9aab37fa72a9a4d2409af7020eac45e5b8abb')
const examples=JSON.parse(archive).pairs
const selections=[[],['C1','C2'],['C1','C3'],['C2','C3']]
const schema='typed-bridge-v1'
const flags={schema,fixture:true,activation:false,production_admission:'BLOCKED',model_calls:0}
const packet=(action,args={})=>({schema,action,...args})
const ok=(action,result)=>({...flags,ok:true,action,result})
const busy={...flags,ok:false,error:'busy',message:'A local Notes operation is already running. Try status shortly.'}
const id=(pair,selected=[])=>'wo-'+hash(pair+selected.join('')).slice(0,16)

// Build stubs from the independent sealed view. The public view omits the
// desktop job line. Put it back without using the code under test.
function example(pair='harbor',selected=[]){
  const fixture=examples.find(p=>p.id===pair).compare
  const [heading,...parts]=fixture.markdown.trimEnd().split('\n\n## ')
  const job=id(pair,selected)
  const chunks=selected.length?parts.filter(s=>selected.includes(s.slice(0,2))):parts
  const text=selected.length?heading.replace(' / Compare',' / Checklist'):heading
  const markdown=text+'\n'+job+'\n\n'+chunks.map(s=>(selected.length?'- [ ] ':'## ')+s).join('\n\n')+'\n'
  return {job,state:'ACCEPTED',verified:true,pair,recipe:selected.length?'checklist':'compare',
    selected:[...selected],parent:selected.length?id(pair):null,
    changes:structuredClone(fixture.changes.filter(c=>!selected.length||selected.includes(c.id))),
    markdown,markdown_sha256:hash(markdown),receipt_sha256:hash('test receipt '+job)}
}
function card({job,state,verified,pair,recipe,selected}){
  return {job,state,verified,pair,recipe,selected:[...selected],attempts:1}
}
const all=()=>examples.flatMap(({id})=>selections.map(s=>example(id,s)))
const compare=packet('compare',{pair:'harbor'})
const refuse=(req,data,...context)=>assert.rejects(checkNotesReply(req,data,...context),/Unverified Notes reply/)

test('both sample pairs and all six checklists verify, including every available source',async()=>{
  for(const r of all()){
    const parent=r.selected.length?example(r.pair):undefined
    const request=parent?packet('checklist',{job:parent.job,selected:r.selected}):packet('compare',{pair:r.pair})
    const result=await checkNotesReply(request,ok(request.action,r),parent)
    assert.deepEqual(result.result,r)
    assert.ok(Object.isFrozen(result.result.changes[0]))
    assert.deepEqual((await checkNotesReply(packet('open',{job:r.job}),ok('open',r),card(r),parent)).result,r)
    for(const c of r.changes)for(const side of ['before','after']){
      const args={job:r.job,change:c.id,side}
      const data=ok('cite',{...args,source:c[side],verified:true})
      if(c[side])assert.deepEqual((await checkNotesReply(packet('cite',args),data,r)).result.source,c[side])
      else await refuse(packet('cite',args),data,r)
    }
  }
})

test('rejects altered envelope flags, action swaps, extra fields and forged failures',async()=>{
  for(const fields of [{schema:'v2'},{fixture:1},{activation:true},{production_admission:'ALLOWED'},
    {model_calls:1},{action:'open'},{ok:'true'},{job:id('harbor')},{message:'unexpected'}]){
    await refuse(compare,{...ok('compare',example()),...fields})
  }
  assert.deepEqual(await checkNotesReply(compare,busy),busy)
  for(const fields of [{error:'unknown'},{message:'unreviewed message'},{result:{}},{fixture:false}]){
    await refuse(compare,{...busy,...fields})
  }
  await refuse(compare,JSON.stringify(ok('compare',example())))
  await refuse(compare,null)
})

test('checks original LF Markdown, recipe, IDs, exact sources and both digest fields',async()=>{
  for(const edit of [
    r=>r.job+='\n',r=>r.state='HELD',r=>r.verified=1,r=>r.pair='orchard',r=>r.parent=id('orchard'),
    r=>r.selected=['C1'],r=>r.recipe='checklist',r=>r.changes.reverse(),r=>r.changes.pop(),
    r=>r.changes[0].kind='Added',r=>r.changes[0].id='C2',r=>r.changes[2].before={},
    r=>r.changes[0].after=null,r=>r.receipt_sha256='X'.repeat(64),r=>r.receipt_sha256=undefined,
    r=>r.markdown_sha256='1'.repeat(64),r=>r.markdown='x'.repeat(8193),
    r=>{r.markdown=r.markdown.replaceAll('\n','\r\n');r.markdown_sha256=hash(r.markdown)},
    r=>{r.markdown+='[link](javascript:bad)';r.markdown_sha256=hash(r.markdown)},
    r=>r.changes[0].before.offset++,r=>r.changes[0].before.length++,r=>r.changes[0].before.line++,
    r=>r.changes[0].before.file='../harbor-v1.txt',r=>r.changes[0].before.sha256='0'.repeat(64),
    r=>r.changes[1].before.path='hidden',r=>r.changes[0].before.text='<iframe>',
    r=>{const s=r.changes[0].before
      r.markdown=r.markdown.replace(s.text,s.text.replace('-12.','-13.'))
      s.text=s.text.replace('-12.','-13.')
      r.markdown_sha256=hash(r.markdown)}
  ]){
    const r=example()
    edit(r)
    await refuse(compare,ok('compare',r))
  }
})

test('rejects getters, inherited objects and sparse or oversized data without executing getters',async()=>{
  let reads=0
  const withGetter=ok('compare',example())
  Object.defineProperty(withGetter.result,'markdown',{get(){reads++;return ''}})
  await refuse(compare,withGetter)
  assert.equal(reads,0)
  const malformed=[new Array(3),Array(9).fill(null),Object.assign([1],{extra:0})]
  for(const jobs of malformed)await refuse(packet('status'),ok('status',{jobs}))
  for(const raw of [Object.create(ok('compare',example())),Object.defineProperty(ok('compare',example()),'x',{value:1}),
    {...ok('compare',example()),[Symbol('bad')]:1}]){
    await refuse(compare,raw)
  }
})

test('checks jobs and parentage when creating, opening and rechecking checklists',async()=>{
  const child=example('harbor',['C1','C3']),parent=example()
  const request=packet('checklist',{job:parent.job,selected:child.selected})
  const open=packet('open',{job:child.job})
  for(const other of [undefined,child,example('orchard'),{...parent,verified:false},{...parent,state:'CANCELLED'}]){
    await refuse(request,ok('checklist',child),other)
    await refuse(open,ok('open',child),card(child),other)
  }
  assert.deepEqual((await checkNotesReply({...request,selected:['C3','C1']},ok('checklist',child),parent)).result,child)
  for(const selected of [['C1','C1'],['C2','C3'],['C1','C2','C3']]){
    await refuse({...request,selected},ok('checklist',child),parent)
  }
  for(const fields of [{parent:null},{parent:child.job},{parent:id('orchard')},{job:parent.job},
    {recipe:'compare'},{selected:['C3','C1']}])await refuse(open,ok('open',{...child,...fields}),card(child),parent)
  await refuse(open,ok('open',child),card(parent),parent)
  await refuse(open,ok('open',{...child,receipt_sha256:hash('changed')}),child,parent)
  await refuse(packet('open',{job:parent.job}),ok('open',child),child,parent)
})

test('citations must match the selected report, job, change, version and exact passage',async()=>{
  const r=example('harbor',['C1','C3'])
  const args={job:r.job,change:'C1',side:'after'}
  const req=packet('cite',args),result={...args,verified:true,source:r.changes[0].after}
  for(const fields of [{change:'C3'},{side:'before'},{job:id('orchard')},{verified:1},{source:null},
    {source:r.changes[0].before},{source:example('orchard').changes[0].after},{source:{...result.source,offset:32}}]){
    await refuse(req,ok('cite',{...result,...fields}),r)
  }
  const removed={job:r.job,change:'C2',side:'before'}
  await refuse(packet('cite',removed),ok('cite',{...removed,verified:true,source:example().changes[1].before}),r)
})

test('status and restart accept eight distinct cards with exact state and attempt bounds',async()=>{
  const jobs=all().map(card)
  for(const action of ['status','restart']){
    const data=ok(action,{jobs})
    assert.deepEqual(await checkNotesReply(packet(action),data),data)
    for(const state of ['QUEUED','CLAIMED','STAGED','HELD','PARKED','CANCELLED','WITHDRAWN']){
      const list=[{...jobs[0],state,verified:false,attempts:0}]
      assert.deepEqual((await checkNotesReply(packet(action),ok(action,{jobs:list}))).result.jobs,list)
    }
  }
  const first=jobs[0]
  for(const changed of [{attempts:4},{attempts:0},{attempts:1.1},{attempts:false},{verified:false},
    {job:first.job.toUpperCase()},{recipe:'open'},{state:'UNAVAILABLE'},{pair:'atlas'},{selected:['C3','C2']}]){
    await refuse(packet('status'),ok('status',{jobs:[{...first,...changed}]}))
  }
  for(const list of [[first,first],[first,{...jobs[1],job:first.job}],[first,{...first,job:id('orchard')}]])
    await refuse(packet('status'),ok('status',{jobs:list}))
})

test('a host object changed during asynchronous hashing cannot change the checked copy',async()=>{
  const r=example(),raw=ok('compare',r)
  const pending=checkNotesReply(compare,raw)
  r.markdown='late edit'
  r.changes[0].before.text='late edit'
  raw.fixture=false
  const checked=await pending
  assert.deepEqual(checked.result,example())
  assert.throws(()=>{checked.result.changes[0].before.text='late edit'},TypeError)
})

// Lightweight DOM doubles exercise only public labels, actions and text. The
// host is a closed stub. No desktop profile or worker is started by this suite.
class Element {
  constructor(tag){
    this.tag=tag;this.children=[];this.attrs={};this.disabled=false
  }
  setAttribute(k,v){this.attrs[k]=String(v)}
  append(...parts){
    for(const part of parts){
      if(part instanceof Element)part.parent=this
      this.children.push(part)
    }
  }
  replaceChildren(...parts){
    for(const c of this.children)if(c instanceof Element)c.parent=null
    this.children=[]
    this.append(...parts)
  }
  get textContent(){return this.children.map(c=>typeof c==='string'?c:c.textContent).join('')}
  set textContent(value){this.replaceChildren(value)}
  get isConnected(){return this===document.body||Boolean(this.parent?.isConnected)}
  get label(){return this.attrs['aria-label']||this.textContent}
  contains(node){return node===this||this.children.some(c=>c instanceof Element&&c.contains(node))}
  find(tag,label){
    if(this.tag===tag&&this.label===label)return this
    for(const c of this.children){
      const hit=c instanceof Element&&c.find(tag,label)
      if(hit)return hit
    }
  }
  focus(){document.activeElement=this}
}

function harness(t,override,change){
  const prior=globalThis.document
  t.after(()=>{if(prior)globalThis.document=prior;else delete globalThis.document})
  const body=new Element('body')
  globalThis.document={body,activeElement:body,createElement:tag=>new Element(tag)}
  const requests=[],inserts=[],signals=[],reports=all()
  function stub(req){
    const r=reports.find(r=>r.job===req.job)
    if(req.action==='status'||req.action==='restart')return ok(req.action,{jobs:reports.map(card)})
    if(req.action==='compare')return ok('compare',example(req.pair))
    if(req.action==='checklist')return ok('checklist',example(r.pair,req.selected))
    if(req.action==='open')return ok('open',r)
    if(req.action==='cite'){
      const {job,change,side}=req
      return ok('cite',{job,change,side,verified:true,source:r.changes.find(c=>c.id===change)[side]})
    }
    throw Error('Unexpected action')
  }
  const root=liveNotes({
    async send(req){
      requests.push(structuredClone(req))
      return override?override(req,stub):stub(req)
    },
    insert(s){inserts.push(s);return change?.(s)},
    signal(type,text){signals.push([type,text])}
  })
  body.append(root)
  function find(tag,name){
    const node=root.find(tag,name)
    assert.ok(node,'Expected '+tag+' '+name)
    return node
  }
  const button=name=>find('button',name)
  const tick=(name,checked=true)=>{
    const box=find('input','Select '+name)
    assert.equal(box.disabled,false)
    box.checked=checked
    box.onchange()
  }
  const click=name=>button(name).onclick()
  return {root,body,requests,inserts,signals,find,button,tick,click}
}

test('controls are inert without an injected desktop host, and do nothing until asked',t=>{
  const view=harness(t)
  assert.equal(liveNotes().hidden,true)
  assert.equal(liveNotes({send:()=>{}}).hidden,true)
  assert.equal(view.requests.length,0)
  assert.equal(view.inserts.length,0)
  assert.equal(view.signals.length,0)
  assert.equal(view.root.find('button','Add to draft'),undefined)
})

test('select two, inspect real sides, build, recheck and copy once with no draft sent back',async t=>{
  const v=harness(t)
  await v.click('Compare Harbor')
  assert.equal(v.button('Create checklist').disabled,true)
  assert.equal(v.root.find('button','C2 after source'),undefined)
  assert.equal(v.root.find('button','C3 before source'),undefined)
  await v.click('C1 before source')
  assert.match(v.root.textContent,/harbor-v1\.txt · line 2/)
  await v.click('C1 after source')
  assert.match(v.root.textContent,/harbor-v2\.txt · line 2/)
  v.tick('C3 Added')
  await v.click('Create checklist')
  assert.equal(v.requests.length,3)
  v.tick('C1 Changed')
  assert.equal(v.find('input','Select C2 Removed').disabled,true)
  v.tick('C3 Added',false)
  assert.equal(v.find('input','Select C2 Removed').disabled,false)
  v.tick('C3 Added')
  assert.equal(v.button('Create checklist').disabled,false)
  await v.click('Create checklist')
  assert.equal(v.root.find('button','Create checklist'),undefined)
  assert.equal(v.root.find('button','C2 before source'),undefined)
  const r=example('harbor',['C1','C3'])
  assert.equal(v.find('pre','Saved report').textContent,r.markdown)
  assert.equal(v.inserts.length,0)
  await v.click('Add to draft')
  assert.deepEqual(v.inserts,[r.markdown])
  assert.deepEqual(v.requests,[compare,packet('cite',{job:r.parent,change:'C1',side:'before'}),
    packet('cite',{job:r.parent,change:'C1',side:'after'}),
    packet('checklist',{job:r.parent,selected:r.selected}),packet('open',{job:r.job}),packet('open',{job:r.parent})])
  assert.match(v.root.textContent,/Undo removes this addition/)
  await v.click('Open original comparison')
  assert.ok(v.button('Create checklist').disabled)
})

test('history reopens verified comparisons and child jobs, with explicit restart only',async t=>{
  const v=harness(t)
  await v.click('Check status')
  assert.deepEqual(v.requests,[packet('status')])
  await v.click('Open Orchard · Checklist · C2 + C3')
  const r=example('orchard',['C2','C3'])
  assert.deepEqual(v.requests.slice(1),[packet('open',{job:r.job}),packet('open',{job:r.parent})])
  assert.equal(v.find('pre','Saved report').textContent,r.markdown)
  await v.click('Restart samples')
  assert.deepEqual(v.requests.at(-1),packet('restart'))
  await v.click('Open Harbor · Comparison')
  assert.deepEqual(v.requests.at(-1),packet('open',{job:id('harbor')}))
  assert.equal(v.inserts.length,0)
})

test('a closed parent makes a checklist unavailable in history',async t=>{
  const parent={...card(example()),verified:false,state:'WITHDRAWN'}
  const child=card(example('harbor',['C1','C2']))
  const v=harness(t,()=>ok('status',{jobs:[child,parent]}))
  await v.click('Check status')
  assert.match(v.root.textContent,/Original comparison unavailable/)
  assert.equal(v.root.find('button','Open Harbor · Checklist · C1 + C2'),undefined)
  assert.equal(v.root.find('button','Open Harbor · Comparison'),undefined)
})

test('unverified, stale and refused replies never expose returned diagnostics or enable an edit',async t=>{
  const v=harness(t,(req,stub)=>{
    if(req.action==='status')throw Error('sensitive external detail')
    if(req.action==='restart')return busy
    const response=stub(req)
    if(req.action==='open')response.result.receipt_sha256=hash('new receipt')
    return response
  })
  await v.click('Compare Orchard')
  await v.click('Add to draft')
  assert.equal(v.inserts.length,0)
  assert.equal(v.root.find('button','Add to draft'),undefined)
  await v.click('Check status')
  assert.doesNotMatch(v.root.textContent,/sensitive external detail/)
  await v.click('Restart samples')
  assert.match(v.root.textContent,/working on another request/)
  assert.equal(v.signals.at(-1)[0],'failure')
})

test('no duplicate sends or follow-up opens after a detached view',async t=>{
  let resume
  const v=harness(t,(req,stub)=>{
    if(req.action==='open')return new Promise(resolve=>{resume=()=>resolve(stub(req))})
    return stub(req)
  })
  await v.click('Check status')
  const pending=v.click('Open Harbor · Checklist · C1 + C2')
  await v.click('Compare Orchard')
  assert.equal(v.requests.length,2)
  v.body.replaceChildren()
  const signalCount=v.signals.length
  resume()
  await pending
  assert.equal(v.requests.length,2)
  assert.equal(v.signals.length,signalCount)
  assert.equal(v.inserts.length,0)
})

test('leaving during an insertion check cannot write into another view',async t=>{
  let resume
  const v=harness(t,(req,stub)=>req.action==='open'?
    new Promise(resolve=>{resume=()=>resolve(stub(req))}):stub(req))
  await v.click('Compare Orchard')
  const pending=v.click('Add to draft')
  v.body.replaceChildren()
  resume()
  await pending
  assert.equal(v.inserts.length,0)
})

test('a full editor can decline a copy without a false success message',async t=>{
  const v=harness(t,undefined,()=>false)
  await v.click('Compare Harbor')
  await v.click('Add to draft')
  assert.match(v.root.textContent,/could not add this copy/)
  assert.doesNotMatch(v.root.textContent,/Undo removes this addition/)
  assert.equal(v.signals.at(-1)[0],'failure')
})

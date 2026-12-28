// Model Scout, Self-Tuning and work map panels against a pretend coordinator.
// Run: node --test scaffold/interface/genesis/show-it-ui.test.mjs
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {createScoutPanel,createSelfTunePanel,createWorkMapPanel} from './show-it-panels.mjs'
import {names} from './genie/pages.mjs'

class Node{
  constructor(tag){this.tagName=tag.toUpperCase();this.kids=[];this.attributes={}}
  setAttribute(k,v){this.attributes[k]=String(v)}
  append(...k){this.kids.push(...k)}
  replaceChildren(...k){this.kids=k}
  focus(){}
  set innerHTML(_){throw Error('innerHTML is forbidden')}
  get text(){return this.kids.map(k=>k instanceof Node?k.text:String(k)).join(' ')}
  all(tag){return this.kids.flatMap(k=>k instanceof Node?[...(k.tagName===tag?[k]:[]),...k.all(tag)]:[])}
}
globalThis.document={createElement:t=>new Node(t)}
const tick=()=>new Promise(r=>setImmediate(r))
const press=(root,label,e={isTrusted:true,detail:1})=>{
  const b=root.all('BUTTON').find(b=>b.text===label)
  assert.ok(b,'no button '+label+' in: '+root.text)
  assert.ok(!b.disabled,label+' is disabled')
  return b.onclick(e)
}
const has=(root,label)=>root.all('BUTTON').some(b=>b.text===label)
async function open(create,coordinator){
  const calls=[]
  const spy=Object.fromEntries(Object.entries(coordinator).map(([k,f])=>[k,(...a)=>{if(!/^is/.test(k))calls.push([k,...a]);return f(...a)}]))
  const panel=create({coordinator:{isLive:()=>true,isKiosk:()=>false,...spy},navigate(){}})
  const [root]=panel.panel()
  await tick()
  return {panel,root,calls,sent:name=>calls.filter(c=>c[0]===name)}
}

const EMPTY={problem:'',at:null,note:'',needs:[{title:'Punctuation',rejected:0,why:'',found:null}],candidates:[],in_use:[],trial:null,can_keep:false,can_remove:null}
const REV='a'.repeat(40)
const FOUND={...EMPTY,at:'2026-12-27T10:00:00',needs:[{title:'Punctuation',rejected:3,why:'No licence.',found:2}],candidates:[
  {number:1,need:'Punctuation',repo:'maker/punct',revision:REV,size:'570 MB',licence:'MIT',adds:'full stops',claims:'',based_on:'',obstacle:''},
  {number:2,need:'Punctuation',repo:'maker/big',revision:REV,size:'2.00 GB',licence:'MIT',adds:'full stops',claims:'F1 0.9',based_on:'',obstacle:'It needs a library that is not installed: PyTorch. I did not download it.'}]}
const planned=why=>({status:'planned',why_line:why,plan_sha256:'sha',t2_proposal:{id:'prop'}})
const scout=(more={})=>({showScout:async()=>FOUND,planIntent:async()=>planned(`Download maker/punct at revision ${REV} (570 MB).`),
  confirmIntent:async()=>({task:{id:'j',state:'done',outputs:[{name:'x.md'}]}}),intentOutput:async()=>({bytes:new TextEncoder().encode('PASS. It got 5 of 5 right.')}),...more})

test('scout: the empty state says so and opening the page only reads',async()=>{
  const {root,calls}=await open(createScoutPanel,scout({showScout:async()=>EMPTY}))
  assert.match(root.text,/I have not looked yet/)
  assert.match(root.text,/No model from the Scout is kept/)
  assert.match(root.text,/each model says if its ability is connected/)
  assert.ok(root.text.includes('Punctuation')&&!has(root,'Yes')&&!has(root,'Keep it')&&!has(root,'Remove it'))
  assert.deepEqual(calls.map(c=>c[0]),['showScout'])
})
test('scout: without a way to the internet no search and no download is offered, only the reason',async()=>{
  for(const isKiosk of [()=>false,()=>true]){
    const asks=async more=>(await open(createScoutPanel,scout({isKiosk,showScout:async()=>({...FOUND,...more})}))).root.text
    assert.match(await asks({can_look:true}),/look for new models/i)
    const text=await asks({can_look:false,problem:'The download service is not running.'})
    assert.ok(text.includes('The download service is not running.'))
    assert.doesNotMatch(text,/look for new models|download and test|try number/i)
  }
})
test('scout: size, licence, reason and the known obstacle are shown; nothing is approved without a real click on Yes',async()=>{
  const {root,sent}=await open(createScoutPanel,scout())
  for(const s of ['570 MB','Licence: MIT','it would add full stops','I did not download it.'])assert.ok(root.text.includes(s),s)
  assert.equal(root.all('BUTTON').filter(b=>b.text==='Download and test').length,1,'no button for a model that cannot be tried')
  await press(root,'Download and test')
  assert.deepEqual(sent('planIntent'),[['planIntent','try number 1']])
  assert.ok(root.text.includes(REV)&&sent('confirmIntent').length===0)
  await press(root,'Yes',{isTrusted:false,detail:1})
  assert.equal(sent('confirmIntent').length,0,'a script cannot say yes')
  await press(root,'No')
  assert.ok(root.text.includes('Nothing was done.')&&!has(root,'Yes')&&sent('confirmIntent').length===0)
  await press(root,'Download and test')
  await press(root,'Yes',{isTrusted:true,detail:0})
  assert.deepEqual(sent('confirmIntent'),[['confirmIntent','prop','keyboard','sha']])
  assert.ok(root.text.includes('PASS. It got 5 of 5 right.'))
})
test('scout: refusals keep the words of the backend, at the plan, at the yes and at the end of the job',async()=>{
  let {root}=await open(createScoutPanel,scout({planIntent:async()=>({status:'needs_input',why_line:'It must leave 20 GB free.'})}))
  await press(root,'Download and test')
  assert.ok(root.text.includes('It must leave 20 GB free.')&&!has(root,'Yes'))
  ;({root}=await open(createScoutPanel,scout({confirmIntent:async()=>{throw Error('STOP is latched.')}})))
  await press(root,'Download and test');await press(root,'Yes')
  assert.ok(root.text.includes('STOP is latched.'))
  ;({root}=await open(createScoutPanel,scout({confirmIntent:async()=>({task:{id:'j',state:'failed',message:'Troll OS is set to offline, so nothing was sent.'}})})))
  await press(root,'Look for new models')
  await press(root,'Yes')
  assert.ok(root.text.includes('set to offline, so nothing was sent.'))
})
test('scout: a changed list or a left page takes the yes away',async()=>{
  const other=await open(createScoutPanel,scout({planIntent:async()=>planned('Download other/model at revision '+REV)}))
  await press(other.root,'Download and test')
  assert.ok(other.root.text.includes('The list changed')&&!has(other.root,'Yes'))
  const left=await open(createScoutPanel,scout())
  await press(left.root,'Download and test')
  const yes=left.root.all('BUTTON').find(b=>b.text==='Yes')
  left.panel.reset('profile')
  await yes.onclick({isTrusted:true,detail:1})
  assert.equal(left.sent('confirmIntent').length,0)
  assert.ok(!left.root.text.includes('maker/punct'),'nothing of the old profile stays')
})
test('scout: keep and remove each ask on their own',async()=>{
  const state={...FOUND,trial:{title:'Punctuation',repo:'maker/punct',passed:true,why:'It got 5 of 5 right.'},can_keep:true,
    in_use:[{title:'Names',repo:'maker/ner',licence:'MIT',size:'1 MB',use:'Kept, but not connected: its ability does not use it yet.'},
      {title:'Tables',repo:'maker/grid',licence:'MIT',size:'1 MB',use:'Connected: this ability uses it.'}],can_remove:'maker/ner'}
  const says={'keep it':'Keep maker/punct.','remove that model':'Remove maker/ner.'}
  const {root,sent}=await open(createScoutPanel,scout({showScout:async()=>state,planIntent:async t=>planned(says[t])}))
  assert.ok(root.text.includes('not connected: its ability')&&root.text.includes('Connected: this ability uses it.'))
  await press(root,'Keep it');await press(root,'Remove it')
  assert.deepEqual(sent('planIntent').map(c=>c[1]),['keep it','remove that model'])
  assert.ok(root.text.includes('Remove maker/ner.')&&!root.text.includes('Keep maker/punct.')&&root.all('BUTTON').filter(b=>b.text==='Yes').length===1)
  assert.equal(sent('confirmIntent').length,0)
})

const TUNING={message:'Self-tuning is watching.',undo:null,proposals:[],records:[],learned_router:'The learned router is not watching yet.',settings:[
  {key:'job-order',title:'Order of jobs',on:true,state:'live',now:'first come, first served',lacks:'',waiting_for:'3 of 20 jobs had to wait.'},
  {key:'router-cutoff',title:'How sure',on:true,state:'waiting',now:'60% sure',lacks:'Today no answer says that.',waiting_for:'0 of 45'},
  {key:'speech-threads',title:'Threads',on:false,state:'off',why_off:'It has no thread setting.'}]}
test('self-tuning: the empty state is honest and there is nothing to undo',async()=>{
  const {root,calls}=await open(createSelfTunePanel,{selfTuneStatus:async()=>TUNING})
  for(const s of ['Order of jobs · On','How sure · Waiting for data','Today no answer says that.','Threads · Off','It has no thread setting.','There is nothing to undo.'])
    assert.ok(root.text.includes(s),s)
  const undo=root.all('BUTTON').filter(b=>b.text==='Undo')
  assert.ok(undo.length===1&&undo[0].disabled)
  assert.deepEqual(calls.map(c=>c[0]),['selfTuneStatus'])
})
test('self-tuning: Undo sends the exact entry that is shown, and a refusal is shown',async()=>{
  const kept={at:1,setting:'Order of jobs',changed:'quick jobs first (was: first come)',why:'Jobs waited less.',before:{'average wait':'9 seconds'},after:null,outcome:'kept'}
  const now={...TUNING,undo:{entry:'kept:7',says:'Order of jobs goes back to: first come.'},records:[kept,{...kept,outcome:'put back',why:'No better.'}]}
  let refuse=false
  const {root,sent}=await open(createSelfTunePanel,{selfTuneStatus:async()=>now,
    selfTuneUndo:async()=>{if(refuse)throw Error('That is no longer the last change.');return {message:'Rolled back.',saved:true}}})
  assert.ok(root.text.includes('goes back to: first come.')&&root.text.includes('average wait: 9 seconds')&&root.text.includes('No better.'))
  await press(root,'Undo')
  assert.deepEqual(sent('selfTuneUndo'),[['selfTuneUndo','kept:7']])
  assert.ok(root.text.includes('Rolled back.'))
  refuse=true
  await press(root,'Undo')
  assert.ok(root.text.includes('That is no longer the last change.'))
})

test('self-tuning in the Troll OS window: it only reads, and says how to undo',async()=>{
  const {root,calls}=await open(createSelfTunePanel,{isKiosk:()=>true,selfTuneStatus:async()=>({...TUNING,undo:{entry:'kept:7',says:'Order goes back.'}})})
  assert.ok(root.text.includes('Order goes back.')&&root.text.includes('say “roll back the last tuning”')&&!has(root,'Undo'))
  assert.deepEqual(calls.map(c=>c[0]),['selfTuneStatus'])
})

const job=(id,title)=>({id,title})
const MAP={projects:[{id:'p',name:'Garden'}],project:'p',done:1,next:[job('a','Dig')],doing:[],blocked:[{...job('b','Plant'),waits_for:['Dig'],by_you:false}],
  order:[[job('a','Dig')],[job('b','Plant')]],hidden:0,path:null,path_note:'No measured minutes.',circle:'',changed:null,affected:null}
test('work map: empty, next, blocked, and what one change affects',async()=>{
  const none=await open(createWorkMapPanel,{showWorkMap:async()=>({projects:[],project:null})})
  assert.ok(none.root.text.includes('There is no project yet.'))
  const {root,sent}=await open(createWorkMapPanel,{showWorkMap:async(p,c)=>c?{...MAP,changed:job('a','Dig'),affected:[{...job('b','Plant'),because_of:'Dig'}]}:MAP})
  assert.ok(root.text.includes('Plant: waits for Dig')&&root.text.includes('No measured minutes.'))
  await press(root,'Dig')
  assert.deepEqual(sent('showWorkMap').at(-1),['showWorkMap','p','a'])
  assert.ok(root.text.includes('Plant (because of Dig)'))
})

test('all three: offline shows nothing invented, a late answer is dropped, and the pages are reachable',async()=>{
  for(const create of [createScoutPanel,createSelfTunePanel,createWorkMapPanel]){
    const [root]=create({coordinator:{isLive:()=>false}}).panel()
    assert.ok(root.text.includes('nothing real to show')&&root.all('BUTTON').length===0)
  }
  let answer
  const {root,panel}=await open(createSelfTunePanel,{selfTuneStatus:()=>new Promise(r=>{answer=r})})
  panel.reset();answer(TUNING);await tick()
  assert.ok(!root.text.includes('Order of jobs'))
  const read=f=>readFileSync(resolve(import.meta.dirname,f),'utf8')
  for(const [key,title] of [['scout','Model Scout'],['selftune','Self-Tuning'],['workmap','Work map']]){
    assert.equal(names[key],title)
    assert.ok(read('places.mjs').includes(key+':create')&&read('main.mjs').includes(key+':1'),key)
  }
  assert.ok(!/innerHTML|\bfetch\s*\(|https?:\/\//.test(read('show-it-panels.mjs')))
})

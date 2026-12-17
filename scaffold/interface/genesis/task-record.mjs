// Stage 1B item 7, slot M06: one task record. Goal, relevant preferences,
// inputs, authorized actions, observed events, outputs, corrections and a
// recovery point, in one plain object that visuals, keys and the batch runner
// all read. Pure: storage is task-store.mjs. Events are appended, never edited.
import {PHOTO} from './photo-settings.mjs'
import {readParams} from './photo-ops.mjs'

export const MODES=['do','show','teach','reuse']
export const MODE_NAMES=Object.freeze({do:'Do it',show:'Show me',teach:'Teach me',reuse:'Make this reusable'})
const KINDS=['created','opened','photo','mode','params','exported','correction','version','restored','revoked',
  'prediction','tool-saved','batch-start','batch-pause','batch-resume','batch-done','batch-failed','renamed']
const ITEM=['pending','done','failed']

export const newId=(prefix='t')=>prefix+'-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,8)
export const cleanName=(s,max=PHOTO.records.nameMax)=>String(s??'').replace(/[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/g,' ').replace(/\s+/g,' ').trim().slice(0,max)

export function createRecord({id=newId(),now=Date.now(),goal,kind='photo',params,preferences={}}){
  // rev counts the writes of this record: a tab that saw an older rev is behind.
  const rec={v:1,id,rev:0,kind,created:now,updated:now,goal:cleanName(goal)||'Resize a photo',mode:'show',
    preferences:{reading:preferences.reading==='plain'?'plain':'standard',metadata:'strip-all'},
    inputs:{files:[],params:readParams(params)},
    authorized:[],events:[],trimmed:0,outputs:[],corrections:[],versions:[],
    recovery:{mode:'show',step:'choose',version:0},run:null}
  addEvent(rec,'created',{kind},now)
  return rec
}

// ponytail: the event log keeps the newest maxEvents; older ones are dropped
// and counted in `trimmed`. A full history would need a second store.
export function addEvent(rec,kind,data={},now=Date.now()){
  if(!KINDS.includes(kind))throw Error('Unknown event')
  const seq=(rec.events.at(-1)?.seq??rec.trimmed)+1
  rec.events.push({seq,at:now,kind,data:JSON.parse(JSON.stringify(data))})
  if(rec.events.length>PHOTO.records.maxEvents){rec.trimmed+=rec.events.length-PHOTO.records.maxEvents;rec.events.splice(0,rec.events.length-PHOTO.records.maxEvents)}
  rec.updated=now
  return rec
}
export function authorize(rec,action,detail,now=Date.now()){
  rec.authorized.push({action,detail:cleanName(detail,120),granted:now,revoked:null})
}
export function revoke(rec,action,now=Date.now()){
  let n=0
  for(const a of rec.authorized)if(a.action===action&&a.revoked===null){a.revoked=now;n++}
  if(n)addEvent(rec,'revoked',{action},now)
  return n
}
// A change made after a result exists is a correction of that result.
export function setParams(rec,next,now=Date.now()){
  const before=rec.inputs.params,after=readParams(next)
  const changed=Object.keys(after).filter(k=>JSON.stringify(after[k])!==JSON.stringify(before[k]))
  if(!changed.length)return false
  rec.inputs.params=after
  addEvent(rec,'params',{changed},now)
  if(rec.outputs.length)for(const k of changed)rec.corrections.push({at:now,field:k,from:before[k],to:after[k]})
  rec.recovery.step=rec.inputs.files.length?'edit':'choose'
  return true
}
export function setMode(rec,mode,now=Date.now()){
  if(!MODES.includes(mode)||rec.mode===mode)return false
  addEvent(rec,'mode',{from:rec.mode,to:mode},now)
  rec.mode=rec.recovery.mode=mode
  return true
}
export function keepVersion(rec,why,now=Date.now()){
  const n=(rec.versions.at(-1)?.n??0)+1
  rec.versions.push({n,at:now,why,params:rec.inputs.params})
  if(rec.versions.length>PHOTO.records.maxVersions)rec.versions.shift()
  rec.recovery.version=n
  addEvent(rec,'version',{n,why},now)
  return n
}
export function restoreVersion(rec,n,now=Date.now()){
  const v=rec.versions.find(x=>x.n===n)
  if(!v)return false
  rec.inputs.params=readParams(v.params)
  rec.recovery.version=n
  addEvent(rec,'restored',{n},now)
  return true
}

// Records come back from storage: check every field before use.
const isObj=v=>v!==null&&typeof v==='object'&&!Array.isArray(v)
const str=(v,max=400)=>typeof v==='string'&&v.length<=max
const num=v=>typeof v==='number'&&Number.isFinite(v)
export function readRecord(r){
  const bad=()=>{throw Error('Invalid task record')}
  if(!isObj(r)||r.v!==1||!str(r.id,64)||!['photo','batch'].includes(r.kind)||!num(r.created)||!num(r.updated)||!str(r.goal,PHOTO.records.nameMax)||!MODES.includes(r.mode))bad()
  if(Object.hasOwn(r,'rev')&&!(Number.isInteger(r.rev)&&r.rev>=0))bad()
  if(!isObj(r.inputs)||!Array.isArray(r.inputs.files)||!Array.isArray(r.events)||!Array.isArray(r.outputs)||!Array.isArray(r.corrections)||!Array.isArray(r.versions)||!Array.isArray(r.authorized))bad()
  readParams(r.inputs.params)
  for(const f of r.inputs.files)if(!isObj(f)||!str(f.id,64)||!str(f.name,300)||!num(f.bytes)||!num(f.width)||!num(f.height))bad()
  for(const e of r.events)if(!isObj(e)||!Number.isInteger(e.seq)||!num(e.at)||!KINDS.includes(e.kind)||!isObj(e.data))bad()
  for(const o of r.outputs)if(!isObj(o)||!str(o.name,300)||!num(o.width)||!num(o.height))bad()
  for(const v of r.versions){if(!isObj(v)||!Number.isInteger(v.n))bad();readParams(v.params)}
  if(!isObj(r.recovery)||!MODES.includes(r.recovery.mode))bad()
  if(r.run!==null){
    if(!isObj(r.run)||!['running','paused','done'].includes(r.run.state)||!Array.isArray(r.run.items))bad()
    readParams(r.run.params)
    if(Object.hasOwn(r.run,'from')&&r.run.from!==null&&!str(r.run.from,64))bad()
    for(const it of r.run.items)if(!isObj(it)||!str(it.id,64)||!ITEM.includes(it.status))bad()
  }
  return r
}

// The record as JSON lines: one header line, then one line per event.
export function toLines(r){
  const {events,...head}=r
  return [JSON.stringify(head),...events.map(e=>JSON.stringify(e))].join('\n')+'\n'
}
export const doneCount=run=>run?run.items.filter(i=>i.status==='done').length:0

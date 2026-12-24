// S2 Genie Core, data side: the shape-file contract and event contract of
// spec §5, a shape library, the BLOB-06 state machine, one event bus and a
// mock coordinator that replays recorded scripts. Pure, no DOM, no network.
// HIVE is not wired (ruling R5): the only sources are 'mock' (recorded,
// labelled as mock on screen) and 'device' (this person's own input).
import {loadShape} from './words.mjs'
import {FIELDS} from './fields.mjs'

const freeze=Object.freeze
const own=(o,k)=>Object.getOwnPropertyDescriptor(o,k)?.value
const isObject=v=>!!v&&typeof v==='object'&&!Array.isArray(v)
export const FAMILIES=freeze(['express','explain','progress','direction','preview.code','preview.game','menu','system'])
export const SOURCES=freeze(['field','points','frames'])
export const RAMPS=freeze(['symbols','letters','mixed'])
// The City renderer's ORIENT list (src/renderer/materials.ts), in its order.
export const MOTIONS=freeze(['hash','normal','flow','wind','ripple','pulse','glitch'])
export const MATERIALS=freeze(['inherit','jelly','water','paper','cloth','fire','crystal'])
export const STATES=freeze(['idle','listening','thinking','speaking','acting','showing','unsure','error','sleeping','waking'])
// Event type -> built-in shape trigger. 'showing' changes state only.
export const TRIGGERS=freeze({idle:'rest',listening:'listen',thinking:'think',speaking:'speak',acting:'acting',
  unsure:'unknown',error:'failure',sleeping:'sleep',waking:'wake',progress:'progress',steps:'steps',
  explain:'explain',compare:'compare',sequence:'history',direction:'navigate','preview.code':'code',
  'preview.game':'game',split:'split'})
const stateOf=freeze({progress:'acting',steps:'acting',split:'acting',explain:'showing',compare:'showing',
  sequence:'showing',direction:'showing','preview.code':'showing','preview.game':'showing'})
// [P] Below this confidence the state reads 'unsure' and edges fray (BLOB-12).
export const LOW_CONFIDENCE=.5
const ORIGINS=freeze(['mock','device','hive'])
const FRAME_INK=' .:-=+*#%@'

function pick(value,key,list,fallback){
  const v=own(value,key)??fallback
  if(!list.includes(v))throw Error('Shape '+key+' must be one of: '+list.join(', ')+'.')
  return v
}
// Spec §5 shape file. Built-ins and dropped-in files pass the same check.
export function readShapeFile(value){
  if(!isObject(value))throw Error('A shape file is one JSON object.')
  const id=own(value,'id')
  if(typeof id!=='string'||!/^[a-z0-9][-a-z0-9.]{0,47}$/.test(id))throw Error('Shape id: up to 48 lower-case letters, digits, dots or dashes.')
  const family=pick(value,'family',FAMILIES)
  const source=pick(value,'source',SOURCES)
  const ramp=pick(value,'ramp',RAMPS)
  const motion=pick(value,'motion',MOTIONS)
  const material=pick(value,'material',MATERIALS,'inherit')
  const hold=own(value,'hold')??'until-next'
  if(hold!=='until-next'&&!(Number.isInteger(hold)&&hold>=100&&hold<=60000))throw Error('Shape hold is "until-next" or 100 to 60000 ms.')
  const on=own(value,'on')
  if(on!==undefined&&(typeof on!=='string'||!/^[a-z][a-z0-9.-]{0,31}$/.test(on)))throw Error('Shape trigger "on": up to 32 lower-case letters, digits, dots or dashes.')
  if(on!==undefined&&on in Object.prototype)throw Error('Shape trigger "on" cannot be "'+on+'".')
  const head=own(value,'head')
  if(head!==undefined&&(typeof head!=='string'||!/^[a-z0-9-]{1,32}$/.test(head)))throw Error('Shape head must name a head model.')
  const shape={id,family,source,ramp,motion,material,hold,on,head}
  if(source==='field'){
    const field=own(value,'field')
    if(!FIELDS.includes(field))throw Error('Shape field must be one of the built-in fields.')
    shape.field=field
  }else if(source==='points'){
    shape.field='points'
    shape.points=loadShape({id:'points',points:own(value,'points')}).points
  }else{
    const frames=own(value,'frames'),fps=own(value,'fps')??4
    if(!Array.isArray(frames)||!frames.length||frames.length>12)throw Error('Frames: 1 to 12 frames.')
    const rows=frames.map(f=>{
      if(!Array.isArray(f)||!f.length||f.length>48)throw Error('Each frame has 1 to 48 rows.')
      return freeze(f.map(r=>{
        if(typeof r!=='string'||r.length>96||[...r].some(c=>!FRAME_INK.includes(c)))
          throw Error('Frame rows use only " .:-=+*#%@", at most 96 characters.')
        return r
      }))
    })
    if(!Number.isInteger(fps)||fps<1||fps>12)throw Error('Frames fps is 1 to 12.')
    Object.assign(shape,{field:'frames',frames:freeze(rows),fps})
    // Optional ASCII face: up to three short rows inside [x0,y0,x1,y1] of the -1..1 frame.
    const face=own(value,'face')
    if(face!==undefined){
      const lines=isObject(face)&&own(face,'rows'),box=isObject(face)&&own(face,'box')
      if(!Array.isArray(lines)||!lines.length||lines.length>3||lines.some(r=>typeof r!=='string'||!/^[!-~ ]{1,8}$/.test(r)))throw Error('Face: 1 to 3 rows of up to 8 plain characters.')
      if(!Array.isArray(box)||box.length!==4||box.some(v=>!Number.isFinite(v)||v< -1||v>1)||box[0]>=box[2]||box[1]>=box[3])throw Error('Face box is [left, top, right, bottom] within -1 to 1.')
      shape.face=freeze({rows:freeze([...lines]),box:freeze([...box])})
    }
  }
  return freeze(shape)
}
// The file form of a shape, for storage. readShapeFile(toFile(s)) equals s.
export function toFile(s){
  const {field,points,frames,fps,on,head,...rest}=s
  return {...rest,...(on?{on}:{}),...(head?{head}:{}),
    ...(s.source==='field'?{field}:s.source==='points'?{points:points.map(p=>[...p])}:{frames:frames.map(f=>[...f]),fps})}
}

// Built-ins keep their triggers. A loaded shape may add a new trigger, never
// take over a built-in one or an event type.
export function createLibrary(builtins,saved=[]){
  const shapes=new Map(),triggers=new Map(),fixed=new Set()
  for(const raw of builtins){
    const s=readShapeFile(raw)
    shapes.set(s.id,s);fixed.add(s.id)
    if(s.on)triggers.set(s.on,s)
  }
  function add(raw){
    const s=readShapeFile(raw)
    if(fixed.has(s.id))throw Error('Shape '+s.id+' is built in. Choose another id.')
    if(s.on&&(Object.hasOwn(TRIGGERS,s.on)||STATES.includes(s.on)||[...fixed].some(id=>shapes.get(id).on===s.on)))
      throw Error('Trigger '+s.on+' belongs to a built-in shape.')
    const old=shapes.get(s.id)
    if(old?.on)triggers.delete(old.on)
    if(s.on){const other=triggers.get(s.on);if(other)shapes.delete(other.id);triggers.set(s.on,s)}
    shapes.set(s.id,s)
    return s
  }
  const rejected=[]
  for(const raw of Array.isArray(saved)?saved.slice(0,64):[]){try{add(raw)}catch(e){rejected.push(e.message)}}
  return {add,rejected,
    get:id=>shapes.get(id),
    trigger:on=>triggers.get(on),
    builtin:id=>fixed.has(id),
    added:()=>[...shapes.values()].filter(s=>!fixed.has(s.id)),
    forEvent(type){return Object.hasOwn(TRIGGERS,type)?triggers.get(TRIGGERS[type]):triggers.get(type)}}
}

const clean=s=>s.replace(/[\p{C}]/gu,'').trim()
// Spec §5 event, read-only from the coordinator: {type,value,label,position,confidence}.
export function readEvent(raw,known){
  if(!isObject(raw))throw Error('An event is one object.')
  const type=own(raw,'type')
  if(typeof type!=='string'||!(type==='showing'||known(type)))throw Error('Unknown event type.')
  const value=own(raw,'value'),label=own(raw,'label'),position=own(raw,'position'),confidence=own(raw,'confidence')
  if(value!==undefined&&!Number.isFinite(value))throw Error('Event value must be a number.')
  if((type==='progress'||type==='steps')&&!(value>=0&&value<=1))throw Error('Progress needs a real value from 0 to 1.')
  if(type==='speaking'&&value!==undefined&&!(value>=0&&value<=200))throw Error('Speaking value is a token rate, 0 to 200 per second.')
  if(type==='split'&&!(Number.isInteger(value)&&value>=2&&value<=12))throw Error('Split needs 2 to 12 active positions.')
  if(label!==undefined&&(typeof label!=='string'||label.length>160))throw Error('Event label is text up to 160 characters.')
  if(position!==undefined&&(typeof position!=='string'||!/^[a-z][a-z0-9.-]{0,39}$/.test(position)))throw Error('Event position is an id.')
  if(confidence!==undefined&&!(Number.isFinite(confidence)&&confidence>=0&&confidence<=1))throw Error('Confidence is 0 to 1.')
  return freeze({type,value,label:label===undefined?undefined:clean(label),position,confidence})
}

// BLOB-06 transition rules. Returns the next state, or null when refused.
export function nextState(state,type,confidence){
  // SF-1: own properties only; "constructor" is a shape trigger, not a state.
  const to=STATES.includes(type)?type:Object.hasOwn(stateOf,type)?stateOf[type]:'showing'
  if(state==='sleeping'&&!['waking','error','sleeping'].includes(to))return null
  if(to==='waking'&&state!=='sleeping')return null
  if(confidence!==undefined&&confidence<LOW_CONFIDENCE&&!['error','sleeping','waking'].includes(to))return 'unsure'
  return to
}
// BLOB-15: only the Pantheon tier splits. Butler and Genie stay one body.
export const splitAllowed=tier=>tier==='pantheon'

export function createBus(library,{allow}={}){
  let state='idle'
  const listeners=new Set()
  return {
    on(fn){listeners.add(fn);return()=>listeners.delete(fn)},
    get state(){return state},
    // SF-4: a stopped recording or a person's own command returns to idle.
    reset(){state='idle'},
    emit(raw,origin){
      if(!ORIGINS.includes(origin))return {ok:false,reason:'Unknown event source.'}
      let event
      try{event=readEvent(raw,type=>!!library.forEvent(type))}catch(e){return {ok:false,reason:e.message}}
      const veto=allow?.(event)
      if(veto)return {ok:false,reason:veto}
      const to=nextState(state,event.type,event.confidence)
      if(!to)return {ok:false,reason:'Not while '+state+'.'}
      state=to
      const out=freeze({...event,origin,state,shape:event.type==='showing'?null:library.forEvent(event.type)})
      for(const fn of listeners)fn(out)
      return {ok:true,event:out}
    }
  }
}

// A recorded script is mock data. It must say so, and it can only replay.
export function readScript(raw){
  if(!isObject(raw)||own(raw,'mock')!==true)throw Error('A recording must be marked "mock": true.')
  const id=own(raw,'id'),label=own(raw,'label'),events=own(raw,'events')
  if(typeof id!=='string'||!/^[a-z0-9-]{1,40}$/.test(id)||typeof label!=='string'||!label||label.length>80)throw Error('A recording needs an id and a label.')
  if(!Array.isArray(events)||!events.length||events.length>200)throw Error('A recording has 1 to 200 events.')
  let last=0
  return freeze({id,label,mock:true,events:freeze(events.map(e=>{
    const at=own(e,'at'),event=own(e,'event')
    if(!Number.isInteger(at)||at<last||at>600000||!isObject(event))throw Error('Recorded events need rising "at" times in ms.')
    last=at
    return freeze({at,event:freeze({...event})})
  }))})
}
export function play(script,emit,{timer=setTimeout,clear=clearTimeout}={}){
  const handles=[],results=[]
  let stop
  const done=new Promise(resolve=>{
    stop=()=>{handles.forEach(clear);resolve(results)}
    script.events.forEach(({at,event},i)=>handles.push(timer(()=>{
      results.push(emit(event,'mock'))
      if(i===script.events.length-1)resolve(results)
    },at)))
  })
  return {done,stop:()=>stop()}
}

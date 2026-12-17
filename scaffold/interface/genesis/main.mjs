import {engine as createEngine} from './engine.mjs'
import {lobes} from './fields.mjs'
import {places,pageTitle} from './places.mjs'
import {makeLook,readLook} from './world.mjs'
import {$,button,restored,simpleClock} from './controls.mjs'
import {progress} from './words.mjs'

const html=document.documentElement
const reduced=matchMedia('(prefers-reduced-motion:reduce)')
const fallback={motion:'auto',contrast:false,size:1}
const state={look:restored('look',readLook,makeLook()),page:'',menu:false,
  ...restored('access',s=>{
    const a=JSON.parse(s)
    if(!['reduce','auto','full'].includes(a.motion)||![1,1.15,1.3].includes(a.size)||typeof a.contrast!=='boolean')return fallback
    return {motion:a.motion,contrast:a.contrast,size:a.size}
  },fallback)}
let engine,panels
const heart=$('heart'),cmd=$('command'),buds=$('buds'),meter=$('meter')
const mode={rest:'Ready',listen:'Listening',speak:'Speaking',unknown:'Unsure',progress:'Saved',steps:'Steps',explain:'Explaining',compare:'Comparing',code:'Preview',game:'Preview',materialize:'Word engine',history:'History',navigate:'Guide',menu:'Menu',sleep:'Resting',wake:'Welcome back',failure:'Check input',custom:'Shape'}
function refresh(){
  state.reduced=state.motion==='reduce'||state.motion==='auto'&&reduced.matches
  html.dataset.hgMotion=state.reduced?'reduce':'full'
  html.dataset.hgContrast=state.contrast?'high':'normal'
  html.dataset.mood=state.look.mood
  html.style.setProperty('--size',state.size)
  $('face').textContent=panels?.name||'Butler'
  engine?.wake()
}
function signal(type,message,data={}){
  if(type==='steps'&&data.value===undefined)data={value:panels.step/4}
  if(!engine.signal(type,data))return
  meter.hidden=type!=='progress'
  if(!meter.hidden)meter.textContent=progress(data.value)+'%'
  $('action').textContent=mode[type]
  $('response').textContent=message
}
function panelState(key){
  state.page=key
  document.body.classList.toggle('open',!!key)
  $('surface').hidden=$('return').hidden=!key
  if(!key)window.scrollTo(0,0)
  $('place').textContent=(pageTitle(key)||'Home').toUpperCase()
  $('notice').textContent=''
  if(state.menu)cmd.value=''
  state.menu=false
  buds.hidden=true
  heart.setAttribute('aria-expanded','false')
  heart.setAttribute('aria-label',key?'Return home':'Open the Genie menu')
  cmd.placeholder='Type a sentence or a command'
}
function home(){
  panelState('');$('content').replaceChildren()
  signal('rest','Hold the Genie or type “menu” to begin.')
  heart.focus({preventScroll:true})
}
function navigate(key,focus=true){
  if(!pageTitle(key))return
  panelState(key)
  $('title').textContent=pageTitle(key)
  $('content').replaceChildren(...panels.show(key))
  const [type,phrase]=({
    work:['code','Edit the copy. Your source stays intact.'],
    messages:['speak','Write a private draft on this device.'],
    map:['explain','Choose a place or rename a role.'],
    setup:['steps','Let’s take it one step at a time.'],
    sleep:['sleep','Resting locally.'],
    inbox:['wake','Here’s what happened while you were away.'],
    packs:['speak','Your local collection.'],
    forge:['rest','Try a material and pull the letters.'],
    clock:['history','Your local time.']
  })[key]||['navigate','Choose a setting or a place.']
  signal(type,phrase,{value:panels.step/4,rate:14})
  if(focus){$('title').focus({preventScroll:true});window.scrollTo(0,0)}
}
function menu(){
  panelState('')
  state.menu=true
  heart.setAttribute('aria-expanded','true');heart.setAttribute('aria-label','Close menu')
  buds.hidden=false
  for(const b of buds.children)b.dataset.match=''
  cmd.value='';cmd.placeholder='Filter the four places'
  signal('menu','Choose a place. Press Escape to return.')
  buds.firstElementChild.focus({preventScroll:true})
}
function tick(){
  const d=new Date()
  $('clock').textContent=d.toTimeString().slice(0,5)
  if($('watch'))$('watch').textContent=simpleClock(d)
}
function run(){
  const typed=cmd.value
  const key=typed.trim().toLowerCase()
  cmd.value=''
  if(key==='menu')return menu()
  if(key==='home'||key==='close')return home()
  if(key==='?'||key==='guide')return navigate('help')
  if(pageTitle(key)&&Object.hasOwn({settings:1,messages:1,phone:1,clock:1,map:1,work:1,packs:1,forge:1,setup:1,help:1,sleep:1,inbox:1,text:1},key))return navigate(key)
  if(state.menu){
    const matches=lobes.filter(([place])=>place.startsWith(key))
    if(matches.length===1)return navigate(matches[0][0])
    if(!key)return home()
    cmd.value=typed;signal('menu','Try Settings, Messages, Phone or Clock.',{filter:key});return
  }
  if(['game','code','compare','history','explain'].includes(key))return signal(key,'Glyph illustration · '+key)
  if(!key)return signal('unknown','Type a phrase or “?” for the guide.')
  if(state.page)panelState('')
  $('action').textContent=mode.materialize
  $('response').textContent=typed
  meter.hidden=true;engine.words(typed)
}
function interact(){
  let hold=0,held=false,moved=false,start,last,velocity={},multi=false
  const points=new Map()
  let separation=0
  const local=e=>{
    const rect=$('stage').getBoundingClientRect()
    const unit=Math.min(.385*rect.width,.44*rect.height)
    return {x:(e.clientX-rect.left-rect.width/2)/unit,y:(e.clientY-rect.top-rect.height/2)/unit,t:e.timeStamp}
  }
  const distance=()=>{const [a,b]=points.values();return Math.hypot(a.x-b.x,a.y-b.y)}
  heart.onpointerdown=e=>{
    if(e.button!==0||points.size>=2)return
    e.preventDefault()
    heart.setPointerCapture(e.pointerId)
    const p=local(e)
    points.set(e.pointerId,p)
    if(points.size===2){
      clearTimeout(hold);multi=moved=true;separation=distance();return
    }
    held=moved=multi=false;velocity={};start=last=p
    engine.contact({...p,type:'down'})
    if(!state.page&&!state.menu)hold=setTimeout(()=>{held=true;engine.contact({type:'cancel'});menu()},560)
  }
  heart.onpointermove=e=>{
    if(!points.has(e.pointerId)||held)return
    const p=local(e),dt=Math.max(.012,(p.t-last.t)/1000)
    points.set(e.pointerId,p)
    if(Math.hypot(start.x-p.x,start.y-p.y)>.056){clearTimeout(hold);moved=true}
    velocity={vx:(p.x-last.x)/dt,vy:(p.y-last.y)/dt};last=p
    engine.contact({...p,type:'move',pinch:points.size>1?distance()-separation:0})
  }
  const release=e=>{
    if(!points.delete(e.pointerId))return
    clearTimeout(hold)
    if(points.size)return
    engine.contact({type:e.type==='pointercancel'?'cancel':'up',...velocity})
    if(held||moved||multi||e.type==='pointercancel')return
    if(state.page||state.menu)return home()
    if(!['breathe','perk'].includes(engine.shape))return signal('listen','Ready. Type a sentence below.')
    menu()
  }
  heart.onpointerup=heart.onpointercancel=release
  heart.onclick=e=>{if(!e.detail){if(state.menu||state.page)home();else menu()}}
  heart.oncontextmenu=e=>e.preventDefault()
  document.addEventListener('keydown',e=>{
    if(e.isComposing)return
    if(e.key==='Escape'||e.key==='F2'){
      e.preventDefault()
      if(e.key==='Escape'||state.menu)home();else menu()
      return
    }
    if(['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName)||e.ctrlKey||e.metaKey||e.altKey)return
    if(state.menu&&['ArrowUp','ArrowLeft','ArrowRight','ArrowDown'].includes(e.key)){
      e.preventDefault()
      buds.children[['ArrowUp','ArrowLeft','ArrowRight','ArrowDown'].indexOf(e.key)].focus()
    }else if(e.key.length===1&&e.key!==' '){cmd.focus()}
  })
  cmd.oninput=()=>{
    if(state.menu){
      const filter=cmd.value.trim().toLowerCase()
      for(const b of buds.children)b.dataset.match=filter?b.dataset.place.startsWith(filter)?'yes':'no':''
      engine.signal('menu',{filter})
    }else if(!state.page)signal('listen','Press Enter to shape your words.')
  }
}
async function start(){
  refresh()
  engine=await createEngine(document.querySelector('canvas'),()=>state,text=>signal('rest',text))
  panels=places({state,refresh,navigate,signal,home,engine})
  refresh()
  for(const [key,x,y] of lobes){
    const b=button(key.toUpperCase(),()=>navigate(key))
    b.dataset.place=key;b.style.left=x*100+'%';b.style.top=y*100+'%';buds.append(b)
  }
  $('prompt').onsubmit=e=>{e.preventDefault();run()}
  $('close').onclick=$('return').onclick=home
  interact()
  reduced.addEventListener('change',refresh)
  tick();setInterval(tick,1000)
  document.addEventListener('visibilitychange',()=>{if(!document.hidden){tick();engine.wake()}})
  document.body.dataset.ready='true'
  // Public diagnostics expose counts only. Never include user-entered text.
  Object.defineProperty(window,'genieStats',{get:()=>engine.stats})
}
start().catch(error=>{$('response').textContent='The local glyph engine could not start.';throw error})

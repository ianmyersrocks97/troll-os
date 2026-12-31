// Charter: 1A-5B, M1-M7, HV4-05, HV4-09 (HANDSFREE_LEVEL = H3).
// Main entry: boots Genesis engine, local loopback HIVE Coordinator client (dormant on file://),
// extensible Pantheon RoleRegistry, 6 coach-app touch boards, Focus 4 voice/audio panels, and closed-grammar Charter overrides.
import {engine as createEngine} from './engine.mjs'
import {places,pageTitle} from './places.mjs'
import {makeLook,readLook} from './world.mjs'
import {createIntentRunner} from './intent-runner.mjs'
import {attachSpeech} from './speech-input.mjs'
import {$,button,restored,simpleClock,store} from './controls.mjs'
import {progress} from './words.mjs'
import {savedMeaning,vibrate} from './material-controls.mjs'
import {selectedTier,selectedTierId} from './tiers.mjs'
import {createLibrary,createBus,readShapeFile,readScript,play,splitAllowed,toFile} from './genie-core.mjs'
import forms from './shapes.json'
import genieForms from './genie-forms.json'
import {createHold} from './orb-hold.mjs'
import {createPhoto} from './photo-task.mjs'
import {createCoordinatorClient} from './coordinator-client.mjs'
import {startFrameHook} from './kiosk-perf.mjs'
import {createGenie} from './genie/index.mjs'
import {askedPage} from './genie/menu.mjs'
import {createRoleRegistry} from './role-registry.mjs'
import {detectGpuGuardrails,bindContextRecovery,applyAgUiEvent,createInitialAgUiState,connectAgUiStream} from './powervr-agui-adapter.mjs'
import {createUnifiedController,PADDLE_KEY_FALLBACKS} from './unified-input.mjs'

const html=document.documentElement
const reduced=matchMedia('(prefers-reduced-motion:reduce)')
const fallback={motion:'auto',contrast:false,size:1,calm:false,devMode:false}
const state={look:restored('look',readLook,makeLook()),page:'',menu:false,meaning:savedMeaning(),activeSelection:null,
  ...restored('access',s=>{
    const a=JSON.parse(s)
    // Preferences saved before Calm/devMode existed must keep their motion, text
    // size and contrast. Reject a supplied Calm or devMode field of the wrong type.
    if(!['reduce','auto','full'].includes(a.motion)||![1,1.15,1.3].includes(a.size)||typeof a.contrast!=='boolean'||
      (Object.hasOwn(a,'calm')&&typeof a.calm!=='boolean')||
      (Object.hasOwn(a,'devMode')&&typeof a.devMode!=='boolean'))return fallback
    return {motion:a.motion,contrast:a.contrast,size:a.size,calm:a.calm??fallback.calm,devMode:a.devMode??fallback.devMode}
  },fallback)}
let engine,panels,room
// The floating Genie and his ring: the same one as in the World Tree and the Arena.
let helper
// One shape library: built-ins plus shape files the person loaded (BLOB-08).
const library=createLibrary(forms,restored('shapes',s=>JSON.parse(s),[]))
const saveShapes=()=>store('shapes',library.added().map(toFile))
const hold=createHold()
// Stage 1B: the Photo task and Local control pages.
const photo=createPhoto()
const coordinator=createCoordinatorClient()
const genieRunner=createIntentRunner(coordinator,navigate,state)
const speech=attachSpeech(coordinator,genieRunner)
const roleRegistry=createRoleRegistry()
let stopEventEpoch=0,snapshotSeq=0,appliedSnapshotSeq=0,clearEpoch=0,knownStopGen=-1,localStopGenFloor=-1,awaitingLocalStopGen=false
const extractStopLatched=snap=>{
  if(!snap||typeof snap!=='object')return null
  if(typeof snap.control_state?.stop_latched==='boolean')return snap.control_state.stop_latched
  if(typeof snap.stop_latched==='boolean')return snap.stop_latched
  return null
}
const extractStopGen=obj=>{
  if(!obj||typeof obj!=='object')return null
  for(const v of [obj.stop_generation,obj.control_state?.stop_generation,obj.result?.stop_generation]){
    if(typeof v==='number'&&Number.isFinite(v))return v
  }
  return null
}
const unifiedInput=createUnifiedController({
  context:'everywhere',
  onStop(){
    stopLocal()
    if(coordinator.isLive())coordinator.voiceBargeIn(state.activeSelection).then(r=>{const g=extractStopGen(r);if(g!=null)applyStopState(true,{kind:'server_stop',gen:g});photo.refreshLive?.()}).catch(()=>coordinator.stopNow().then(r=>{const g=extractStopGen(r);if(g!=null)applyStopState(true,{kind:'server_stop',gen:g});photo.refreshLive?.()}).catch(()=>{}))
    signal('rest','Stopped immediately.')
  },
  onAction(ev){
    if(ev.action==='voice_ptt_hold'&&ev.phase==='down'){
      helper?.ring.close()
      cmd.focus({preventScroll:true})
      signal('listen','Voice draft active. Nothing runs without Plan Review.')
    }else if(ev.action==='clarify_or_readback'){
      helper?.ring.close()
      cmd.focus({preventScroll:true})
      signal('explain',ev.mode==='edit_draft'?'Edit your draft in Ask Trollie. Nothing runs until you confirm.':'Readback / clarify requested in Ask Trollie.')
    }else if(ev.action==='toggle_gesture_bridge'){
      navigate('motionstudio')
    }else if(ev.action==='context_actions'){
      menu()
    }else if(ev.action==='cancel_or_back'){
      if(state.menu)helper?.ring.close(true);else home()
    }else if(ev.action==='toggle_inspector'){
      navigate('controls')
    }else if(ev.action==='undo_or_prev'){
      navigate('control')
    }
  }
})
// Home's long-press timer. Module level so a page change clears it (SF-G5-2).
let longPress=0
// interact() shadows `hold` with its long-press timer.
const holdTap=()=>hold.tap(),holdPointer=(e,gen)=>hold.pointer(e,gen)
const bus=createBus(library,{allow:e=>e.type==='split'&&!splitAllowed(selectedTierId())?'One body at this tier.':null})
// The Genie sheets: emotions, idles, god disguises and bodies, by name ("joy", "as zeus", "lanky").
const genie=new Map(genieForms.map(raw=>[raw.on,readShapeFile(raw)]))
const IDLES=['yawn','tapping','juggling','yo-yo','whistle','bubblegum','headstand','snooze','wiping','chasing']
// A Genie left alone at rest does one idle for a few seconds. The engine's 15 fps means 30 s without input.
let idleTurn=0,idleEnd=0
function idleAct(){
  if(document.hidden||clockParam||state.page||state.menu||state.reduced||state.calm||cmd.value||bus.state!=='idle'||engine?.shape!=='breathe'||engine.stats.targetFPS!==15)return
  const shape=genie.get(IDLES[idleTurn++%IDLES.length])
  engine.signal('custom',{shape})
  idleEnd=setTimeout(()=>{if(engine.shape===shape.id)engine.signal('rest')},7000)
}
const recordings=builtinRecordings.map(readScript)
const stateLabel={idle:'Ready',listening:'Listening',thinking:'Thinking',speaking:'Speaking',acting:'Working',showing:'Showing',
  unsure:'Unsure',error:'Check input',sleeping:'Resting',waking:'Welcome back'}
const clockParam=new URLSearchParams(location.search).get('clock')
const heart=$('heart'),cmd=$('command'),meter=$('meter')
const mode={rest:'Ready',listen:'Listening',speak:'Speaking',unknown:'Unsure',progress:'Saved',steps:'Steps',explain:'Explaining',compare:'Comparing',code:'Preview',game:'Preview',materialize:'Word engine',history:'History',navigate:'Guide',menu:'Menu',sleep:'Resting',wake:'Welcome back',failure:'Check input',custom:'Shape'}
Object.assign(mode,{show:'Showing',think:'Thinking',acting:'Working',watch:'Clock',dial:'Keypad'})
let flightLayer
function transit(from,to,text){
  flightLayer?.remove()
  if(!from||!to||state.reduced||!Element.prototype.animate)return
  const layer=flightLayer=document.createElement('div')
  layer.setAttribute('aria-hidden','true')
  layer.className='travelling'
  document.body.append(layer)
  const count=Math.min(54,Math.max(18,text.length*4))
  const promises=[]
  for(let n=0;n<count;n++){
    const glyph=document.createElement('span')
    glyph.textContent=(text+' +:.')[n%(text.length+4)]
    layer.append(glyph)
    const point=(rect,spread)=>{
      const x=rect.left+rect.width*(.5+Math.sin(n*2.4)*spread)
      const y=rect.top+rect.height*(.5+Math.cos(n*2.4)*spread)
      return [x,y]
    }
    const a=point(from,.4),b=point(to,.45)
    const shift=([x,y])=>'translate('+x+'px,'+y+'px)'
    const mid=[(a[0]+b[0])*.5+Math.sin(n*1.5)*32,(a[1]+b[1])*.5+Math.cos(n*2.15)*45]
    const anim=glyph.animate([{transform:shift(a)},{transform:shift(mid)},{transform:shift(b)}],
      {duration:240+(n%9)*12,delay:(n%7)*6,easing:'cubic-bezier(.43,.02,.32,1)'})
    promises.push(anim.finished)
  }
  Promise.allSettled(promises).then(()=>layer.remove())
}
function showConnection(){
  const live=coordinator.isLive()
  const label=(live?'HIVE Coordinator · ':'Local tools · ')+selectedTier()
  if($('offline').textContent!==label)$('offline').textContent=label
  const hint=live?'Ask Trollie':'Type a sentence or a command'
  if(cmd.placeholder!==hint)cmd.placeholder=hint
}
function refresh(){
  state.reduced=hold.still||state.motion==='reduce'||state.motion==='auto'&&reduced.matches
  html.dataset.hgMotion=state.reduced?'reduce':'full'
  html.dataset.hgContrast=state.contrast?'high':'normal'
  html.dataset.mood=state.look.mood
  html.style.setProperty('--size',state.size)
  $('face').textContent=panels?.name||'Butler'
  showConnection()
  if(state.reduced)flightLayer?.remove()
  hold.sync()
  photo.sync()
  room?.refresh()
  engine?.wake()
}
function signal(type,message,data={},{queue=false,mock=false,state}={}){
  clearTimeout(idleEnd)                // the same shape may now be here because somebody asked for it
  if(type==='steps'&&data.value===undefined)data={value:panels.step/4}
  // SF-3: captions, state and meter change when the shape starts, not when it
  // is only queued; a queued event that gets replaced never shows its text.
  const show=()=>{
    meter.hidden=type!=='progress'
    // G-12: a number from a recording says it is mock.
    if(!meter.hidden)meter.textContent=progress(data.value)+'%'+(mock?' · mock':'')
    $('action').textContent=state?stateLabel[state]:mode[type]
    $('response').textContent=message
  }
  const started=engine.signal(type,data,{queue,onStart:show})
  if(!started)return false
  if(started!=='queued')show()
  return true
}
// Events from the bus drive the blob. Mock events queue behind a running morph.
bus.on(e=>{
  const mock=e.origin==='mock'
  const text=(mock?'Mock coordinator · ':'')+(e.label||stateLabel[e.state])
  if(!e.shape){$('action').textContent=stateLabel[e.state];$('response').textContent=text;return}
  const built=library.builtin(e.shape.id)
  const data={value:e.value,confidence:e.confidence,shape:e.shape,rate:e.type==='speaking'?e.value:undefined}
  signal(built?e.shape.on:'custom',text,data,{queue:mock,mock,state:e.state})
})
let replay=null
function mockPlay(id){
  replay?.stop()
  const script=recordings.find(r=>r.id===id)
  if(!script)return
  document.body.dataset.mock='playing'
  const run=replay=play(script,(event,origin)=>bus.emit(event,origin))
  run.done.then(results=>{
    if(replay!==run)return
    replay=null;document.body.dataset.mock='done'
    const refused=results.filter(r=>!r.ok)
    $('notice').textContent='Mock recording finished · '+results.length+' events, '+refused.length+' refused'+
      (refused.length?' ('+[...new Set(refused.map(r=>r.reason))].join(' ')+')':'')+'.'
  })
}
// SF-4: stopping a recording ends its session; the bus does not stay asleep.
// Stop playback and pending local reads before a network round trip or SSE event.
function applyStopState(latched,req=null){
  if(typeof latched!=='boolean')return false
  const gen=req&&typeof req.gen==='number'&&Number.isFinite(req.gen)?req.gen:null
  if(req?.kind==='local_stop'){
    stopEventEpoch++;clearEpoch++
    awaitingLocalStopGen=true
    localStopGenFloor=Math.max(localStopGenFloor,knownStopGen+1,1)
    unifiedInput.setStopped(true)
    return true
  }
  if(req?.kind==='server_stop'){
    stopEventEpoch++;clearEpoch++
    if(gen!==null){
      if(gen>=localStopGenFloor)awaitingLocalStopGen=false
      knownStopGen=Math.max(knownStopGen,gen)
      localStopGenFloor=Math.max(localStopGenFloor,gen)
    }
    unifiedInput.setStopped(true)
    return true
  }
  if(req?.kind==='clear'){
    if(req.ev!==stopEventEpoch||req.clear!==clearEpoch)return false
    if(latched===false&&gen!==null&&gen<localStopGenFloor)return false
    stopEventEpoch++;clearEpoch++;awaitingLocalStopGen=false
    if(gen!==null){knownStopGen=Math.max(knownStopGen,gen);localStopGenFloor=Math.max(localStopGenFloor,gen)}
    unifiedInput.setStopped(latched)
    return true
  }
  if(req?.kind==='sse_clear'){
    if(latched===false){
      if(gen!==null&&(gen<localStopGenFloor||gen<knownStopGen))return false
      if(gen===null&&(awaitingLocalStopGen||knownStopGen>=1||localStopGenFloor>=1))return false
    }
    stopEventEpoch++;clearEpoch++;awaitingLocalStopGen=false
    if(gen!==null){knownStopGen=Math.max(knownStopGen,gen);localStopGenFloor=Math.max(localStopGenFloor,gen)}
    unifiedInput.setStopped(latched)
    return true
  }
  if(req!==null){
    if(req.ev!==stopEventEpoch)return false
    if(req.seq!=null&&req.seq<=appliedSnapshotSeq)return false
    if(latched===false){
      if(gen!==null&&gen<localStopGenFloor)return false
      if(gen===null&&awaitingLocalStopGen)return false
    }
    if(req.seq!=null)appliedSnapshotSeq=req.seq
    if(gen!==null){
      knownStopGen=Math.max(knownStopGen,gen)
      if(latched===true){localStopGenFloor=Math.max(localStopGenFloor,gen);clearEpoch++}
      if(gen>=localStopGenFloor)awaitingLocalStopGen=false
    }else if(latched===true){clearEpoch++}
    unifiedInput.setStopped(latched)
    return true
  }
  if(latched===true)return applyStopState(true,{kind:'local_stop'})
  stopEventEpoch++;clearEpoch++
  unifiedInput.setStopped(latched)
  return true
}
function stopLocal(){
  applyStopState(true,{kind:'local_stop'})
  panels?.resetPrivate('stop')
  speech.cancel()
  genieRunner.reset()
  room?.reset('stop')
  hold.rest?.('stop')
  mockStop()
}
function mockStop(){replay?.stop();replay=null;document.body.dataset.mock='stopped';bus.reset()}
let forgeTap=0
function panelState(key){
  if(state.page==='room' && key!=='room')room?.close()
  if(!key)panels?.leave()
  state.page=key
  document.body.dataset.page=key
  document.body.classList.toggle('open',!!key)
  $('surface').hidden=$('return').hidden=!key
  if(!key)window.scrollTo(0,0)
  $('place').textContent=key==='room'?'HOME ROOM':(pageTitle(key)||'Home').toUpperCase()
  $('notice').textContent=''
  if(state.menu)cmd.value=''
  helper?.ring.close()
  heart.setAttribute('aria-label',key==='forge'?'Press the material':key?'Return home':'Open the Pocket Troll Menu')
  showConnection()
  clearTimeout(forgeTap);forgeTap=0
  clearTimeout(longPress);longPress=0
  hold.sync()
  photo.sync()
}
// On the OS kiosk (its adapter marks the document) Home is the Home Room; elsewhere it is the desk.
function kiosk(){return !!room&&document.documentElement.hasAttribute('data-hg-kiosk')}
function home(){
  if(kiosk()&&state.page==='room'&&room.jump('room home'))return
  restart()
}
// Also the room's own profile reset: it must leave and rebuild, never keep the old room.
function restart(){leave();if(kiosk())navigate('room')}
function leave(){
  const origin=state.page?$('surface').getBoundingClientRect():null
  // A workspace heading may contain a household's custom map label. Never
  // copy it into the independent flight animation that outlives the panel.
  const label=state.page==='room'?'HOME ROOM':$('place').textContent
  panelState('');$('content').replaceChildren()
  if(origin)transit(origin,heart.getBoundingClientRect(),label)
  signal('rest','Hold Trollie or type “menu” to begin.')
  heart.focus({preventScroll:true})
}
function navigate(key,focus=true){
  if(key==='room'&&room){
    if(state.page!=='room'){
      panels?.leave()
      engine.cancel()
      panelState('room')
      $('title').textContent='Home Room'
      $('content').replaceChildren(room.open())
      if(focus){$('title').focus({preventScroll:true});window.scrollTo(0,0)}
    }
    return
  }
  if(!pageTitle(key))return
  state.activeSelection={page:key,label:pageTitle(key)||key}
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
    2048:['explain','Slide equal tiles together. There is no hurry.'],
    games:['explain','Pick one. They wait for you.'],
    sort:['steps','One picture at a time. Your files stay where they are.'],
    packs:['speak','Your local collection.'],
    forge:['rest','Try a material and pull the letters.'],
    hold:['rest','Tilt, press and pull the orb.'],
    photo:['steps','Choose a photo. The original stays untouched.'],
    control:['explain','What your tasks use, and how to take it back.'],
    phone:['dial','Offline dial pad.'],
    clock:['watch','Your local time.'],
    inspect:['explain','Inspect routing, weekly report, and user overrides.'],
    holding:['rest','30-day holding queue and restore drawer.'],
    models:['explain','Local 16 GB VRAM model seat roster and limits.'],
    onboarding:['steps','12-act onboarding, theme pack, and edition settings.'],
    sensors:['explain','Needs-you digest, quiet hours, and sensor privacy contract.'],
    projection:['explain','Public projection registry and verifier calibration floors.'],
    coverage:['explain','W09c capability coverage smoke, schedule dependency gate, and recipe graph.'],
    reforge:['explain','W15 bounded Reforge proposals, R3 grant verification, and 1-step rollback.'],
    mesh:['explain','W14 device mesh pairing, worker leases, and W07a cosmetic slot editor.'],
    foundry:['explain','W13 LoRA adapter foundry and W08a MS3 compounding evaluation harness.'],
    publish:['explain','W12 26-capability smoke coverage and W07c local publication staging.'],
    sidetask:['explain','W10 isolated side-tasks, R2 offline mail drafts, and calm X51 milestones.'],
    files:['explain','Confined local file browser, checksums, deduplication, archives, and dry-run sync.'],
    office:['explain','Offline DOCX/PDF studio, mail-merge, OCR sidecars, and local Ed25519 signing.'],
    comms:['explain','Encrypted local P0 mail, contacts, calendar vault, and consented meeting minutes.'],
    utils:['explain','Offline calculators, user-rate currency, pure-Python QR, chronometer, and RAM clipboard.'],
    photo2:['explain','Non-destructive photo adjustment stack, EXIF scrub, and allowlisted offline background removal.'],
    nle:['explain','Multi-track JSON EDL video studio using external FFmpeg with immutable sources and blocked broadcast.'],
    mediagen:['explain','A6.7 consent-gated image and video router with host-only Wan2GP and zero-socket bridge spec.'],
    gameforge:['explain','Offline Game Forge with strict-CSP HTML/PWA export, text-only Godot/Unity export, and deterministic HIVE-398 playtesting.'],
    pipeline3d:['explain','Watertightness mesh checker, deterministic LOD chain, rig planner, offline TripoSR/SimFoundry, and license-gated 4DAnyone.'],
    motionstudio:['explain','Gestures and rep counts from recorded landmark files, processed in memory and dropped. Gesture approval is not available in this build. Fast-SAM-3D-Body is blocked.'],
    avatarstudio:['explain','A first-party speaking glyph avatar driven by text lip-sync, with no face tracking and no WebGL.'],
    scout:['explain','Models that could help. Nothing is downloaded without your yes.'],
    selftune:['explain','What I noticed, tried and kept. You can take it back.'],
    workmap:['explain','What is stuck, and what can start now.'],
    professions:['explain','Choose a studio and make a local draft, see the steps, or practice the method.'],
    teachstudio:['explain','Open courses, a Canvas plotter, offline spaced repetition, Anki text export and accessible lesson files you save yourself. Code exercises report NOT_RUN until an isolation boundary is verified.']
  })[key]||['navigate','Choose a setting or a place.']
  signal(type,phrase,{value:panels.step/4,rate:14})
  if(focus){$('title').focus({preventScroll:true});window.scrollTo(0,0)}
}
function menu(){
  cmd.value='';helper.openRing()
}
function tick(){
  if(coordinator.isKiosk())showConnection()
  const d=new Date()
  const hhmm=d.toTimeString().slice(0,5)
  // A once-per-second DOM replacement repaints a static clock even when
  // both the desk and the Home Room renderers are asleep.
  if($('clock').textContent!==hhmm)$('clock').textContent=hhmm
  // HV4-09: in Calm mode the 1 s tick pulse does not wake the engine unless the
  // clock page is open, so the renderer draws 0 frames while idle.
  if(state.calm&&state.page!=='clock')return
  if($('watch')&&$('localTime').textContent!==$('clock').textContent){
    $('watch').textContent=simpleClock(d)
    $('localTime').textContent=$('clock').textContent
    engine.wake(false)
  }
}
function run(){
  speech.cancel()
  const typed=cmd.value
  const key=typed.trim().toLowerCase()
  if(cmd.readOnly&&!['stop','cancel'].includes(key))return
  cmd.value=''
  if(key==='menu')return menu()
  if(coordinator.isLive()&&coordinator.baseUrl!=='kiosk://native'&&['continue my work','resume my work','try a rose'].includes(key)){
    panelState('')
    return key==='try a rose'?genieRunner.tryRose():genieRunner.resume()
  }
  if(key==='home'||key==='close')return home()
  if(room&&['room','pantheon','world tree','ascii'].includes(key)){
    navigate('room')
    if(key==='world tree')room.overview()
    if(key==='ascii')room.style('Extreme ASCII')
    return
  }
  if(state.page==='room'&&room?.jump(key))return
  if(key==='?'||key==='guide')return navigate('help')
  if(pageTitle(key)&&Object.hasOwn({create:1,circles:1,settings:1,messages:1,phone:1,clock:1,map:1,work:1,packs:1,forge:1,skills:1,resources:1,workorders:1,controls:1,hold:1,photo:1,control:1,setup:1,help:1,sleep:1,inbox:1,text:1,tiers:1,docs:1,memory:1,voice:1,audio:1,story:1,learning:1,studio3d:1,profiles:1,2048:1,games:1,sort:1,covers:1,planning:1,inspect:1,holding:1,models:1,onboarding:1,sensors:1,projection:1,coverage:1,reforge:1,mesh:1,foundry:1,publish:1,sidetask:1,files:1,office:1,comms:1,utils:1,photo2:1,nle:1,mediagen:1,gameforge:1,pipeline3d:1,motionstudio:1,avatarstudio:1,teachstudio:1,professions:1,ops:1,scout:1,selftune:1,workmap:1,hearth:1},key))return navigate(key)
  // Charter §3.3 closed-grammar commands (works offline; wired to HIVE + Membrane when live).
  if(key==='stop'||key==='cancel'||key==='pause'){
    stopLocal()
    if(coordinator.isLive())coordinator.voiceBargeIn(state.activeSelection).then(()=>photo.refreshLive?.()).catch(()=>coordinator.stopNow().then(()=>photo.refreshLive?.()).catch(()=>{}))
    return signal('rest','Stopped immediately.')
  }
  if(key==='go quiet'){
    if(coordinator.isLive())coordinator.setVoiceQuiet(true).catch(()=>{})
    return signal('rest','Quiet mode enabled.')
  }
  if(key==='speak again'){
    if(coordinator.isLive())coordinator.setVoiceQuiet(false).catch(()=>{})
    return signal('rest','Speech output resumed.')
  }
  if(key==='later'){
    if(coordinator.isLive())coordinator.harmoniaOverride('later').catch(()=>{})
    return signal('rest','Moved to next digest.')
  }
  if(key==='wind down'){
    if(coordinator.isLive())coordinator.harmoniaWindDown({mode:'wind_down'}).catch(()=>{})
    return navigate('voice')
  }
  if(key==='what was i doing'||key==='what are we doing'||key==='digest'){
    return navigate('voice')
  }
  if(key==='why'){
    if(coordinator.isLive()){
      coordinator.harmoniaWhy().then(res=>{
        const w=Array.isArray(res.why)?res.why[0]:res.why
        if(w)$('response').textContent='Rule '+(w.rule_id||'M1')+' → '+(w.action||'allow')+': '+(w.why_plain||'')
      }).catch(()=>{})
    }
    return navigate('controls')
  }
  if(key==='too much'){
    if(coordinator.isLive())coordinator.harmoniaOverride('too_much').catch(()=>{})
    return signal('rest','Density lowered.')
  }
  if(key==='not now'){
    if(coordinator.isLive())coordinator.harmoniaOverride('not_now').catch(()=>{})
    return signal('rest','Non-urgent notifications held.')
  }
  if(key==='manual mode'){
    if(coordinator.isLive())coordinator.harmoniaState({manual_lock:true}).catch(()=>{})
    return signal('rest','Manual mode locked on.')
  }
  if(key==='auto mode'){
    if(coordinator.isLive())coordinator.harmoniaState({manual_lock:false}).catch(()=>{})
    return signal('rest','Automatic pacing resumed.')
  }
  if(key==='show me how'){
    navigate('photo')
    photo.switchMode?.('teach')
    return
  }
  if(key==='undo')return navigate('control')
  // SF-2: an own-property lookup, so "constructor" reaches the word engine.
  const typedEvents={game:'preview.game',code:'preview.code',compare:'compare',history:'sequence',explain:'explain',think:'thinking',acting:'acting',unknown:'unsure'}
  if(Object.hasOwn(typedEvents,key)){
    // SF-4: the person typing is awake; a stale mock sleep does not swallow it.
    if(!replay&&bus.state==='sleeping')bus.reset()
    const r=bus.emit({type:typedEvents[key],label:'Glyph illustration · '+key},'device')
    if(!r.ok)signal('failure','Not now: '+r.reason)
    return
  }
  if(!key)return signal('unknown','Type a phrase or “?” for the guide.')
  const form=genie.get(key.replaceAll(' ','-'))
  if(form&&!library.trigger(key)){
    if(state.page)panelState('')
    if(!replay&&bus.state==='sleeping')bus.reset()
    return signal('custom','Trollie · '+key,{shape:form},{state:'showing'})
  }
  if(state.page && state.page!=='room')panelState('')
  if(state.page!=='room'){
    $('action').textContent=mode.materialize
    $('response').textContent=typed
    meter.hidden=true;engine.words(typed)
  }
  // runIntent handles native draft delivery first and ignores an offline desk.
  return genieRunner.runIntent(typed)
}
function interact(){
  let held=false,moved=false,start,last,velocity={},multi=false
  const points=new Map()
  let separation=0,lastRelease=-Infinity
  const local=e=>{
    const rect=$('stage').getBoundingClientRect()
    const unit=Math.min(.385*rect.width,.44*rect.height)
    return {x:(e.clientX-rect.left-rect.width/2)/unit,y:(e.clientY-rect.top-rect.height/2)/unit,t:e.timeStamp}
  }
  const distance=()=>{const [a,b]=points.values();return Math.hypot(a.x-b.x,a.y-b.y)}
  // gesture: the engine generation this pointer gesture began in. After an
  // exit (orb-hold rest() moves the generation on) its events are stale and
  // dropped. On Hold every Genie event goes through the hold's one owner.
  let gesture=0
  const send=e=>state.page==='hold'?holdPointer(e,gesture):engine.contact(e,gesture)
  heart.onpointerdown=e=>{
    // A pointer from an interrupted gesture is not a second finger.
    if(gesture!==engine.generation)points.clear()
    if(e.button!==0||points.size>=2)return
    e.preventDefault()
    // Android accessibility can activate a button without an active pointer.
    try{heart.setPointerCapture(e.pointerId)}
    catch(error){if(error.name==='NotFoundError')return;throw error}
    const p=local(e)
    points.set(e.pointerId,p)
    if(points.size===2){
      clearTimeout(longPress);multi=moved=true;separation=distance();return
    }
    held=moved=multi=false;velocity={};start=last=p
    gesture=engine.generation
    send({...p,type:'down'})
    // The hold page ticks once, on snap-back, from the jelly board.
    if(state.page!=='hold')vibrate(state)
    // The long press opens the menu only if its gesture is still current.
    // SF-G5-2: it also stands down if a page opened, the menu opened or the tab hid meanwhile.
    if(!state.page&&!state.menu)longPress=setTimeout(()=>{longPress=0;if(gesture!==engine.generation||state.page||state.menu||document.hidden)return;held=true;send({type:'cancel'});menu()},560)
  }
  heart.onpointermove=e=>{
    // SF-G5-3: a stale pointer (its gesture was interrupted) moves nothing and wakes nothing.
    if(!points.has(e.pointerId)||held||gesture!==engine.generation)return
    const p=local(e),dt=Math.max(.012,(p.t-last.t)/1000)
    points.set(e.pointerId,p)
    if(Math.hypot(start.x-p.x,start.y-p.y)>.056){clearTimeout(longPress);moved=true}
    velocity={vx:(p.x-last.x)/dt,vy:(p.y-last.y)/dt};last=p
    const [a,b]=points.values()
    const axisX=b?b.x-a.x:p.x-start.x,axisY=b?b.y-a.y:p.y-start.y
    send({...p,type:'move',axisX,axisY,pinch:b?distance()-separation:e.shiftKey?Math.hypot(axisX,axisY):0})
  }
  const release=e=>{
    if(!points.delete(e.pointerId))return
    lastRelease=performance.now()
    clearTimeout(longPress)
    if(points.size)return
    // A capture lost with no pointerup (SF-G5-1) ends the gesture like a cancel.
    const up=e.type==='pointerup'
    send({type:up?'up':'cancel',...velocity})
    if(held||moved||multi||!up||gesture!==engine.generation)return
    if(state.page==='forge'||state.page==='hold')return
    if(state.menu)return helper.ring.close()
    if(state.page)return home()
    if(!['breathe','perk'].includes(engine.shape))return signal('listen','Ready. Type a sentence below.')
    menu()
  }
  heart.onpointerup=heart.onpointercancel=heart.onlostpointercapture=release
  heart.onclick=e=>{
    // On Android a tap can deliver pointerup and then a click with detail=0.
    // Consume that one echo, while retaining a stand-alone accessibility click.
    if(performance.now()-lastRelease<650){lastRelease=-Infinity;return}
    // A pointer click that ends an interrupted gesture is stale like its other events.
    if(e.detail&&gesture!==engine.generation)return
    if(state.page==='hold')holdTap()
    else if(state.page==='forge'){
      engine.contact({type:'down',x:0,y:-.24})
      vibrate(state)
      const gen=engine.generation
      clearTimeout(forgeTap);forgeTap=setTimeout(()=>{if(!points.size)engine.contact({type:'up',vy:2},gen)},230)
    }else if(state.menu)helper.ring.close();else if(state.page)home();else menu()
  }
  heart.onkeydown=()=>{lastRelease=-Infinity}
  heart.oncontextmenu=e=>e.preventDefault()
  document.addEventListener('hg-focus-intent',()=>{
    helper.ring.close()
    cmd.focus({preventScroll:true})
  })
  addEventListener('keydown',e=>{
    if(e.isComposing||!Object.hasOwn(PADDLE_KEY_FALLBACKS,e.code))return
    e.preventDefault()
    if(!e.repeat)unifiedInput.handleKey(e.code,true,0)
  },true)
  addEventListener('keyup',e=>{
    if(!Object.hasOwn(PADDLE_KEY_FALLBACKS,e.code))return
    unifiedInput.handleKey(e.code,false,0)
  },true)
  document.addEventListener('keydown',e=>{
    if(e.isComposing||e.defaultPrevented)return
    if(Object.hasOwn(PADDLE_KEY_FALLBACKS,e.code))return
    if((e.ctrlKey||e.metaKey)&&e.key===' '){
      e.preventDefault()
      helper.ring.close()
      cmd.focus({preventScroll:true})
      return
    }
    if(e.key==='Escape'||e.key==='F2'){
      e.preventDefault()
      if(state.menu)helper.ring.close(true);else if(e.key==='Escape')home();else menu()
      return
    }
    if(['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName)||e.ctrlKey||e.metaKey||e.altKey)return
    if(e.key==='Home'&&kiosk()){e.preventDefault();home();return}
    if(e.key.length===1&&e.key!==' '){helper.ring.close();cmd.focus()}
  })
  document.addEventListener('keyup',e=>{
    if(Object.hasOwn(PADDLE_KEY_FALLBACKS,e.code))return
  })
  window.addEventListener?.('blur',()=>unifiedInput.clearKeyboard())
  window.addEventListener?.('gamepaddisconnected',e=>unifiedInput.disconnectGamepad(e.gamepad?.index))
  cmd.oninput=()=>{
    if(!state.page)signal('listen','Press Enter to shape your words.')
  }
}
function float(){
  const type=words=>()=>{cmd.value=words;run()}
  // In the room he waits at the left edge of the scene, the one place without a button of the room on any screen.
  helper=createGenie({place:'home',lean:matchMedia('(pointer:coarse)').matches,spot:room?{side:'left',get k(){return innerWidth>innerHeight?.54:.32}}:{side:'right',k:.8},
    size:()=>{const m=Math.min(innerWidth,innerHeight);return Math.min(112,m*.25,Math.max(84,m*.15))},
    still:()=>state.reduced||state.calm,
    // Nobody wants jokes while writing.
    busy:()=>['INPUT','SELECT','TEXTAREA'].includes(document.activeElement?.tagName),
    // His bubble would lie on the text of the page.
    reading:()=>!!state.page&&state.page!=='room'&&!state.menu,
    menu:{title:room?'Home Room':'Desk',live:coordinator.isLive(),kiosk:()=>html.hasAttribute('data-hg-kiosk'),openPage:navigate,stop:type('stop'),
      own:()=>[
        {id:'home',label:kiosk()?'Home':'Desk',hint:'Back to the start',run:home},
        ...(room?[{id:'room',label:'Home Room',hint:'The room in 3D',run:()=>navigate('room')},
          {id:'overview',label:'Whole room',hint:'Seen from far off',run:type('world tree')},
          {id:'ascii',label:'Extreme ASCII',hint:'The room in symbols',run:type('ascii')}]:[]),
        {id:'type',label:'Type to me',hint:'A sentence or a command',run:()=>cmd.focus({preventScroll:true})}]},
    onPoke(page){helper.react('poke');page?navigate(page):menu()},
    onRing(on){state.menu=on;if(on)panels?.rest();heart.setAttribute('aria-expanded',on);if(!state.page)heart.setAttribute('aria-label',on?'Close menu':'Open the Pocket Troll Menu')}})
}
async function start(createRoom){
  refresh()
  engine=await createEngine(document.querySelector('canvas'),()=>state,text=>signal('rest',text),
    {clock:/^\d{1,9}$/.test(clockParam||'')?+clockParam:null,hold:hold.hooks})
  panels=places({genieRunner,speech,stopLocal,onStopState:applyStopState,getStopEpoch:()=>({kind:'clear',ev:stopEventEpoch,clear:clearEpoch}),runRecipe:genieRunner.runRecipe,runIntent:genieRunner.runIntent,state,refresh,navigate,signal,home,engine,bus,library,saveShapes,recordings,mockPlay,mockStop,hold,photo,heart,coordinator,roleRegistry})
  hold.bind({engine,state,refresh,navigate,signal,heart})
  photo.bind({engine,state,refresh,navigate,signal,hold,coordinator})
  if(createRoom){
    room=createRoom({state,coordinator,navigate,home:restart,pageTitle,
      stop(){cmd.value='stop';run()}})
    const launch=button('Home Room',()=>navigate('room'),'roomLaunch')
    $('place').before(launch)
    Object.defineProperty(window,'genieRoom',{get:()=>room.stats})
    coordinator.onProfileChange(reason=>room.reset(reason))
  }
  float()
  genieRunner.starters()
  const quick=$('keyHelp')
  quick.after(button('Create',()=>navigate('create')),button('Circles',()=>navigate('circles')))
  coordinator.onProfileChange(()=>{
    $('command').value=''
    $('response').textContent=''
    signal('rest','Ready for a new request.')
    if(['create','workorders','circles','control','controls','photo'].includes(state.page))home()
  })
  const waiting=await photo.open()
  let aguiState=createInitialAgUiState()
  const syncStopSnapshot=(snap,req=null)=>{
    applyStopState(extractStopLatched(snap),req?{...req,gen:extractStopGen(snap)}:{kind:'snapshot',ev:stopEventEpoch,gen:extractStopGen(snap)})
  }
  if(coordinator.isLive()&&!coordinator.isKiosk()){
    const req={seq:++snapshotSeq,ev:stopEventEpoch}
    try{
      const snap=await coordinator.snapshot()
      if(snap?.roles)roleRegistry.sync(snap.roles)
      syncStopSnapshot(snap,req)
    }catch{}
  }
  const cancelInstall=coordinator.whenReady(()=>{
    // Poll snapshots even if the first read failed before startup. AG-UI
    // needs a live connection, so also start it on the first good poll.
    let aguiStream
    function connectAgUi(){
      if(!aguiStream&&coordinator.isLive())aguiStream=connectAgUiStream(coordinator,{
        initialState:aguiState,
        reconnectMs:1000,
        onState:next=>{aguiState=next},
      })
    }
    showConnection()
    connectAgUi()
    const closeSse=coordinator.connectEvents(ev=>{
      if(!ev||typeof ev!=='object')return
      if(ev.type==='ready'){
        const req={seq:++snapshotSeq,ev:stopEventEpoch}
        coordinator.snapshot().then(snap=>{
          if(snap?.roles)roleRegistry.sync(snap.roles)
          syncStopSnapshot(snap,req)
        }).catch(()=>{})
      }
      if(ev.type==='snapshot'){
        if(coordinator.isKiosk())connectAgUi()
        if(ev.snapshot?.roles)roleRegistry.sync(ev.snapshot.roles)
        syncStopSnapshot(ev.snapshot,ev.requestToken??null)
      }
      if(ev.type==='intent_tasks_changed'){
        photo.refreshLive?.()
        if(state.page==='workorders')navigate('workorders',false)
      }
      if(ev.type==='roles'&&ev.roles)roleRegistry.sync(ev.roles)
      // HV4-09: an incoming Proposal or state event wakes the engine once so
      // Calm mode redraws and then returns to idle stillness.
      if(ev.type==='proposal'||ev.type==='task'||ev.type==='biological_state'||ev.type==='override'||ev.type==='voice'||ev.type==='wind_down')engine.wake()
      if(ev.type==='stop'||(ev.type==='voice'&&ev.payload?.command==='stop')||(ev.type==='override'&&ev.result?.override==='stop')){
        applyStopState(true,{kind:'server_stop',gen:extractStopGen(ev)})
        genieRunner.reset()
        panels.resetPrivate('stop')
        room?.reset('stop')
      }
      if(ev.type==='override'&&ev.kind==='clear_stop'){
        applyStopState(extractStopLatched(ev),{kind:'sse_clear',gen:extractStopGen(ev)})
      }
      if(ev.type==='stop'||ev.type==='sensor_kill'||ev.type==='voice'&&(ev.payload?.mic_enabled===false||ev.payload?.command==='stop'))speech.cancel()
      if(ev.type==='voice')panels.voicePanel?.handleVoiceEvent?.(ev)
      if(ev.type==='task'){
        photo.refreshLive?.()
        const t=ev.task
        if(t?.run?.items?.length){
          const d=t.run.items.filter(i=>i.status==='done').length,n=t.run.items.length
          bus.emit({type:'progress',value:Math.min(1,Math.max(0,d/n)),label:t.goal||'HIVE batch'},'hive')
        }
      }else if(ev.type==='tile'){
        photo.refreshLive?.()
        bus.emit({type:'explain',label:'Saved Forge tile: '+(ev.tile?.name||'')},'hive')
      }else if(ev.type==='stop'){
        hold.rest?.('stop');photo.refreshLive?.();signal('rest','Stopped immediately.')
      }else if(ev.type==='biological_state'||ev.type==='intent'||ev.type==='override'){
        if(state.page==='controls')navigate('controls',false)
      }
    },{reconnectMs:1000,getRequestToken:()=>({seq:++snapshotSeq,ev:stopEventEpoch})})
    window.addEventListener?.('pagehide',()=>{closeSse();aguiStream?.close()},{once:true})
  })
  window.addEventListener?.('pagehide',cancelInstall,{once:true})
  refresh()
  $('prompt').onsubmit=e=>{e.preventDefault();run()}
  cmd.disabled=false
  $('go').disabled=false
  $('close').onclick=$('return').onclick=home
  interact()
  reduced.addEventListener('change',refresh)
  document.addEventListener('hexgenie-tier-change',refresh)
  tick();setInterval(tick,1000)
  setInterval(idleAct,45000)
  let lastGamepadAt=performance.now()
  const gamepadTimer=setInterval(()=>{
    if(document.hidden){lastGamepadAt=performance.now();unifiedInput.clearKeyboard();unifiedInput.pollGamepad(null,0);return}
    const now=performance.now(),dtMs=Math.min(250,Math.max(0,now-lastGamepadAt));lastGamepadAt=now
    const gp=globalThis.navigator?.getGamepads?.()?.find?.(Boolean)??null
    unifiedInput.pollGamepad(gp,dtMs)
    unifiedInput.tick(dtMs)
  },60)
  window.addEventListener?.('pagehide',()=>clearInterval(gamepadTimer),{once:true})
  document.addEventListener('visibilitychange',()=>{if(document.hidden){clearTimeout(longPress);longPress=0;unifiedInput.clearKeyboard();unifiedInput.pollGamepad(null,0)}else{tick();engine.wake()}})
  document.body.dataset.ready='true'
  if(waiting)signal('steps',waiting)
  if(room&&location.hash!=='#desk')navigate('room',false)
  // Another screen's ring asked for a page.
  const asked=askedPage(location.hash)
  if(asked){history.replaceState(null,'',location.pathname+location.search);navigate(asked)}
  else setTimeout(()=>helper.talk('hello'),1200)
  // Public diagnostics expose counts only. Never include user-entered text.
  Object.defineProperty(window,'genieStats',{get:()=>({...engine.stats,state:bus.state})})
  // Stage 1A diagnostics: counts and settings only, never content.
  Object.defineProperty(window,'genieHold',{get:()=>hold.stats})
  Object.defineProperty(window,'genieHoldText',{get:()=>hold.text})
  // Stage 1B diagnostics: counts, sizes and states, never photo content.
  Object.defineProperty(window,'geniePhoto',{get:()=>photo.stats})
  Object.defineProperty(window,'geniePhotoApi',{value:Object.freeze({blob:k=>photo.blob(k),records:()=>photo.records(),keys:k=>photo.keys(k)})})
  // V4 additive PowerVR/AG-UI adapter hook (Canvas 2D engine unchanged; WebGL guards dormant until WebGL2).
  startFrameHook()
  const gpuGuardrails=detectGpuGuardrails('')
  const canvasEl=document.querySelector('canvas')
  if(canvasEl)bindContextRecovery(canvasEl,{onLost:()=>{},onRestored:()=>engine?.wake?.()})
  Object.defineProperty(window,'genieAgUi',{get:()=>({state:aguiState,guardrails:gpuGuardrails,apply:ev=>{const next=applyAgUiEvent(aguiState,ev);if(next.applied)aguiState=next;return next}})})
}
export function launch(factory){
  start(factory).catch(error=>{$('response').textContent='The local glyph engine could not start.';throw error})
}

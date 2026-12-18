// Charter: 1A-5B, M1-M7 (HANDSFREE_LEVEL = H0).
// Surface router for all Genesis places, 6 Forge workspaces (map, forge, skills, resources, workorders, controls),
// Harmonia Membrane/Provenance controls, and Local Control.
import {fileButton,$,el,p,h,row,line,choice,button,input,say,store,restored,upload,uploadFolder,download,simpleClock} from './controls.mjs'
import {themes,makeLook,readLook,moods,materials,ramps} from './world.mjs'
import {createMap,forgeRolesSection} from './pantheon.mjs'
import {FORGE_WORKSPACES} from './role-registry.mjs'
import {loadShape} from './words.mjs'
import {editor} from './work.mjs'
import {phoneKeys,clockFace} from './instruments.mjs'
import {materialPanel} from './material-controls.mjs'
import {tierPanel} from './tiers.mjs'
import {createForgeStudio} from './forge-studio.mjs'
import {createPacks} from './pack-track.mjs'
import {createRest} from './rest.mjs'

const keyOf=s=>s[0].toUpperCase()+s.slice(1)
const names={settings:'Settings',messages:'Messages',clock:'Clock',phone:'Phone',work:'Work',map:'World map',forge:'Forge',skills:'Skills',resources:'Resources',workorders:'Work orders',controls:'Controls',hold:'Hold the orb',photo:'Photo tool',control:'Local control',packs:'Packs',help:'Guide',setup:'First steps',sleep:'Rest',inbox:'On return',text:'Text view',tiers:'Tiers'}
export const pageTitle=k=>Object.hasOwn(names,k)?names[k]:undefined
const check=(label,checked,fn)=>{
  const c=el('input',{type:'checkbox',checked})
  c.onchange=()=>fn(c.checked)
  return el('label',{className:'line'},label,c)
}
const readText=s=>{
  const x=JSON.parse(s)
  if(typeof x!=='string'||x.length>2000)throw Error('Invalid text')
  return x
}

export function places(api){
  const {state,refresh,navigate,signal,home,engine,library,saveShapes,recordings,mockPlay,mockStop}=api
  let recording=recordings[0]?.id
  const work=editor()
  const studio=createForgeStudio(api)
  const rest=createRest({navigate,appendToWork:work.appendRest})
  const back=[]
  let number='',message=restored('message',readText,'')
  let step=restored('step',s=>{const n=JSON.parse(s);return Number.isInteger(n)&&n>=0&&n<=4?n:0},0)
  let avatar=restored('name',readText,'Butler')
  const link=(key,label=names[key])=>button(label,()=>navigate(key))
  const re=()=>navigate(state.page,false)
  function change(next,record=true){
    const look=readLook(JSON.stringify(next))
    if(record){back.push(state.look);if(back.length>40)back.shift()}
    state.look=look;refresh()
    if(!store('look',look))say('Appearance changed for this session only.')
  }
  function settings(){
    const pref=(k,v)=>{state[k]=v;refresh();store('access',{motion:state.motion,contrast:state.contrast,size:state.size})}
    return [
      h('Reading'),
      choice('Motion',state.motion,[['auto','Use system'],['full','Full'],['reduce','Reduced']],v=>pref('motion',v)),
      check('High contrast',state.contrast,v=>pref('contrast',v)),
      choice('Text size',String(state.size),[['1','Standard'],['1.15','Large'],['1.3','Largest']],v=>pref('size',+v)),
      ...api.hold.accessControls(),
      h('Appearance'),row(link('hold'),link('forge'),link('map'),link('packs'),link('text')),
      h('On this device'),row(link('photo'),link('control'),link('work'),link('tiers'),link('setup'),link('inbox'),link('sleep'),link('help')),
      p('No external accounts, microphone or background scans. Only files you open are read.','quiet'),
      el('details',{},el('summary',{},'Local storage and permissions'),
        rest.settings(),
        p('Preferences, a saved draft and local packs stay in this browser. File selection grants a single read. The Genie cannot reopen a source file by itself.'),
        button('Forget saved drafts',()=>{
          if(!confirm('Remove both saved message and work drafts from this browser? Open working copies will remain.'))return
          try{localStorage.removeItem('hexgenie.v1.draft');localStorage.removeItem('hexgenie.v1.message');say('Saved drafts removed.')}catch{say('Could not clear local storage.')}
        })),
      el('details',{},el('summary',{},'Font license'),el('pre',{id:'fontInfo'},$('license').content.textContent))
    ]
  }
  function forge(){
    const l=state.look
    const update=k=>v=>{change({...state.look,[k]:v});signal('rest',keyOf(v)+' applied.')}
    return [
      h('Anvil / live appearance'),
      choice('Material',l.material,materials,update('material')),
      choice('Mood',l.mood,moods,update('mood')),
      choice('Glyphs',l.ramp,ramps,update('ramp')),
      p('Press the Genie, drag and release. Stretch with two fingers or hold Shift while dragging.','quiet'),
      ...materialPanel(api),
      h('Shape rack'),
      row(...builtinPoints.map(s=>button(keyOf(s.id),()=>signal('custom','Showing '+s.id+'.',{shape:s}))),
        upload('Load shape','.json',65536,s=>{
          try{const shape=loadShape(JSON.parse(s));signal('custom','Showing '+shape.id+'.',{shape})}
          catch(e){signal('failure','Shape rejected. Choose a valid point file.');throw e}
        })),
      // BLOB-08: shape files added at run time, no rebuild. They persist on this device.
      p('A shape folder holds shape files (spec §5). Each file is checked; accepted shapes stay on this device.','quiet'),
      row(...library.added().map(s=>button(keyOf(s.id),()=>signal('custom','Showing '+s.id+'.',{shape:s}))),
        uploadFolder('Load shape folder',65536,files=>{
          const refused=[]
          let added=0
          for(const {name,text} of files){
            try{if(text===null)throw Error('File is too large.');library.add(JSON.parse(text));added++}
            catch(e){refused.push(name+': '+e.message)}
          }
          if(added&&!saveShapes())refused.push('Saved for this session only.')
          re()
          say('Shape folder: '+added+' added, '+refused.length+' refused.'+(refused.length?' '+refused.join(' '):''))
        })),
      studio(),
      h('Forge workspaces'),
      row(...FORGE_WORKSPACES.map(k=>link(k))),
      h('Save a look'),
      row(button('Undo look',()=>{if(back.length){change(back.pop(),false);re()}else say('No earlier look in this session.')}),
        button('Reset to stock',()=>{change(makeLook());re()}),
        fileButton('Export look',()=>download('HexGenie-look.json',JSON.stringify(state.look,null,2),'application/json'),'primary'),
        upload('Import look','.json',16384,s=>{change(readLook(s));re();say('Look restored.')})),
      row(link('map','Edit places and names'),link('packs'))
    ]
  }
  const map=createMap(api,change,re)
  const packTrack=createPacks(api,{change,re})
  function packs(){return packTrack.show()}
  function setup(){
    const titles=['Welcome','Your guide','Your files','Your world','First task']
    const scenes=[
      ()=>p('I’m your local guide. Hold me to find the four starting places. Tap me to come home.'),
      ()=>input('Call me',avatar,(v,f)=>{avatar=v.trim().slice(0,24)||'Butler';f.value=avatar;store('name',avatar);refresh()}),
      ()=>p('I can read the sample reports here. To use your own text, choose one file in Work. I do not scan your folders.'),
      ()=>choice('Choose a world',state.look.theme,Object.keys(themes),v=>change({...makeLook(v),mood:state.look.mood,material:state.look.material,ramp:state.look.ramp})),
      ()=>p('Open Work, type your tasks on separate lines and choose Make checklist. Save on device when ready.')
    ]
    const go=i=>{step=i;store('step',i);re()}
    return [h((step+1)+' / 5 · '+titles[step]),scenes[step](),row(...(step?[button('Previous',()=>go(step-1))]:[]),step===4?link('work','Open Work'):button('Next',()=>go(step+1),'primary'),button('Resume later',home))]
  }
  function skills(){
    return [
      h('Forge workspaces'),
      row(...FORGE_WORKSPACES.map(k=>link(k))),
      p('Skill trees map each Forge role to bounded local capabilities and UI lenses. Nothing here runs an untrusted external call.'),
      ...forgeRolesSection(api),
      row(link('photo'),link('hold'),link('forge')),
    ]
  }
  function resources(){
    const coord=api.coordinator
    const status=p(coord?.isLive?.()?'Checking loopback HIVE Coordinator and DBOS runtime…':'Offline mode: local browser storage only. No local Coordinator attached.','quiet')
    if(coord?.isLive?.()){
      coord.health().then(d=>{
        if(status.isConnected)status.textContent='Loopback HIVE Coordinator online ('+coord.baseUrl+') · DBOS: '+(d.dbos?'active':'disabled')+' · Handsfree level: '+(d.handsfree_level||'H0')
      }).catch(()=>{if(status.isConnected)status.textContent='Loopback HIVE Coordinator unreachable.'})
    }
    return [
      h('Forge workspaces'),
      row(...FORGE_WORKSPACES.map(k=>link(k))),
      h('Runtime & egress policy'),
      status,
      p('Egress gate: P0/P1 data stays strictly local; only P2 scrubbed summaries may traverse explicit CLI bridge routes.','quiet'),
      row(link('control'),link('tiers'),link('controls')),
    ]
  }
  function workorders(){
    const coord=api.coordinator
    const listBox=el('div',{id:'workordersList'},p(coord?.isLive?.()?'Loading HIVE work orders & Forge tiles…':'Offline mode: open Photo tool or Work to queue browser-local tasks.','quiet'))
    if(coord?.isLive?.()){
      coord.snapshot().then(snap=>{
        if(!listBox.isConnected)return
        const tasks=snap.tasks||[],tiles=snap.tiles||[]
        const items=[]
        items.push(h('Active tasks ('+tasks.length+')'))
        if(!tasks.length)items.push(p('No HIVE tasks yet. Open Photo tool to create one.','quiet'))
        for(const t of tasks){
          const st=t.run?.state||t.mode
          const rEl=el('div',{className:'hold-frame'},
            el('strong',{},t.goal+' ('+t.id+')'),
            p('Mode: '+t.mode+' · Role: '+t.role_id+' · Outputs: '+(t.outputs?.length||0)+' · State: '+st,'quiet'))
          items.push(rEl)
        }
        items.push(h('Forge tiles ('+tiles.length+')'))
        if(!tiles.length)items.push(p('No saved Forge tiles yet. Save one in Photo tool → Make this reusable.','quiet'))
        for(const tl of tiles){
          items.push(el('div',{className:'hold-frame'},el('strong',{},tl.name+' ('+tl.id+')'),p('Role: '+(tl.role_id||'craft')+' · Editable: '+(tl.editable||[]).join(', '),'quiet')))
        }
        listBox.replaceChildren(...items)
      }).catch(e=>{if(listBox.isConnected)listBox.replaceChildren(p(e.message))})
    }
    return [
      h('Forge workspaces'),
      row(...FORGE_WORKSPACES.map(k=>link(k))),
      listBox,
      row(link('photo'),link('work')),
    ]
  }
  function controlsPanel(){
    const coord=api.coordinator
    const live=!!coord?.isLive?.()
    const bioBox=p(live?'Reading Harmonia biological state…':'Offline mode: Harmonia live overrides require the loopback Coordinator. Closed-grammar commands still rest local gestures.','quiet')
    bioBox.id='harmoniaBio'
    const whyList=el('div',{id:'harmoniaWhyList'})
    const intentInput=el('input',{placeholder:'What are we finishing right now?',maxLength:120,'aria-label':'Current intent'})
    const doneInput=el('input',{placeholder:'Done when...',maxLength:120,'aria-label':'Done condition'})
    const intentStatus=p('No active intent anchor.','quiet')
    intentStatus.id='harmoniaIntentStatus'
    let activeIntentId=null
    let manualLock=false
    const manualBtn=button('Manual mode: Off',async()=>{
      if(!live)return say('Offline: live Membrane state requires the loopback Coordinator.')
      try{
        const res=await coord.harmoniaState({manual_lock:!manualLock})
        manualLock=!!res.biological_state?.manual_lock
        manualBtn.textContent='Manual mode: '+(manualLock?'On':'Off')
        bioBox.textContent='Mode: '+res.biological_state.mode+' · Manual lock: '+(manualLock?'on':'off')
        say(manualLock?'Manual mode locked on.':'Automatic biological pacing resumed.')
      }catch(e){say(e.message)}
    })
    manualBtn.id='harmoniaManual'
    const refreshControls=async()=>{
      if(!live)return
      try{
        const snap=await coord.snapshot()
        const bio=snap.biological_state||{}
        manualLock=!!bio.manual_lock
        manualBtn.textContent='Manual mode: '+(manualLock?'On':'Off')
        bioBox.textContent='Mode: '+(bio.mode||'normal')+' · Solar: '+(bio.solar_phase||'day')+' · Cycle minute: '+(bio.cycle_minute??0)+' · Manual lock: '+(manualLock?'on':'off')
        if(snap.active_intent){
          activeIntentId=snap.active_intent.id
          intentStatus.textContent='Pinned intent #'+activeIntentId+': '+snap.active_intent.intent+(snap.active_intent.done_when?' · Done when: '+snap.active_intent.done_when:'')
        }else{
          activeIntentId=null
          intentStatus.textContent='No active intent anchor.'
        }
      }catch{}
    }
    if(live)refreshControls()
    const loadWhy=async()=>{
      if(!live){whyList.replaceChildren(p('Offline mode: local photo/hold operations run purely inside browser code with zero proposals.'));return}
      try{
        const res=await coord.harmoniaWhy()
        const raw=res.why
        const items=Array.isArray(raw)?raw:raw?[raw]:[]
        whyList.replaceChildren(...(items.length?items.slice(0,8).map(w=>el('div',{className:'hold-frame'},
          el('strong',{},'Rule '+(w.rule_id||'M1')+' → '+(w.action||'allow')+(w.proposal_id?' · '+w.proposal_id:'')),
          p((w.why_plain||'No explanation')+(w.override?' · Override: '+w.override:''),'quiet'))):[p('No Membrane provenance entries recorded yet.','quiet')]))
      }catch(e){say(e.message)}
    }
    const stopBtn=button('Stop everything (M4)',async()=>{
      api.hold?.rest?.('stop')
      if(live){
        const r=await coord.stopNow()
        signal('rest','Stopped immediately.')
        say('Stopped immediately. Paused tasks: '+(r.paused_tasks?.length||0)+'.')
      }else{
        signal('rest','Stopped immediately.')
        say('Active gestures stopped.')
      }
    },'primary')
    stopBtn.id='harmoniaStop'
    const whyBtn=button('Why?',loadWhy);whyBtn.id='harmoniaWhy'
    const tooMuchBtn=button('Too much (M4)',async()=>{
      if(!live)return say('Density reduction requires the Coordinator in live mode.')
      await coord.harmoniaOverride('too_much')
      refreshControls()
      say('Density lowered.')
    });tooMuchBtn.id='harmoniaTooMuch'
    const notNowBtn=button('Not now (M4)',async()=>{
      if(!live)return say('Deferred queue requires the Coordinator in live mode.')
      await coord.harmoniaOverride('not_now')
      refreshControls()
      say('Non-urgent proposals held.')
    });notNowBtn.id='harmoniaNotNow'
    const flushBtn=button('Flush transition (M4)',async()=>{
      if(!live)return say('Offline: nothing held.')
      const res=await coord.harmoniaFlush()
      say('Flushed queued notices: '+(res.delivered?.length??res.flushed?.length??0)+'.')
    });flushBtn.id='harmoniaFlush'
    const pinBtn=button('Pin intent anchor',async()=>{
      if(!live)return say('Connect the Coordinator to pin intent anchors.')
      try{
        const res=await coord.harmoniaIntent(intentInput.value,doneInput.value)
        activeIntentId=res.intent?.id??null
        refreshControls()
        say('Intent pinned.')
      }catch(e){say(e.message)}
    });pinBtn.id='harmoniaPinIntent'
    const closeIntentBtn=button('Complete intent',async()=>{
      if(!live||activeIntentId==null)return say('No active intent to close.')
      await coord.harmoniaCloseIntent(activeIntentId,'done')
      activeIntentId=null
      refreshControls()
      say('Intent closed.')
    });closeIntentBtn.id='harmoniaCloseIntent'
    return [
      h('Forge workspaces'),
      row(...FORGE_WORKSPACES.map(k=>link(k))),
      h('Harmonia Membrane & Provenance (M1–M7, 1A, 5A, 5B)'),
      bioBox,
      row(stopBtn,whyBtn,tooMuchBtn,notNowBtn,flushBtn,manualBtn),
      whyList,
      h('Intent anchor (M2 / §3.5)'),
      intentStatus,
      el('label',{className:'line'},'Intent',intentInput),
      el('label',{className:'line'},'Done when',doneInput),
      row(pinBtn,closeIntentBtn),
      h('Data & task revocation'),
      row(link('control'),link('settings')),
    ]
  }
  function show(key){
    if(key==='settings')return settings()
    if(key==='tiers')return tierPanel(api)
    if(key==='forge')return forge()
    if(key==='skills')return skills()
    if(key==='resources')return resources()
    if(key==='workorders')return workorders()
    if(key==='controls')return controlsPanel()
    if(key==='hold')return api.hold.panel()
    if(key==='photo')return api.photo.panel()
    if(key==='control')return api.photo.control()
    if(key==='map')return api.coordinator?.isLive?.()?[...map(),...forgeRolesSection(api)]:map()
    if(key==='packs')return packs()
    if(key==='work')return work(api)
    if(key==='setup')return setup()
    if(key==='messages'){
      const box=el('textarea',{value:message,maxLength:2000,'aria-label':'Local message',placeholder:'Write a message to yourself.'})
      box.oninput=()=>{message=box.value}
      return [p('Local drafts only. Nothing is sent.'),box,row(button('Save draft',()=>say(store('message',message)?'Draft saved on this device.':'Storage unavailable.'),'primary'),link('work'),link('map'),link('packs'))]
    }
    if(key==='phone'){
      const out=el('div',{id:'digits',className:'center','aria-live':'polite'},number)
      const press=k=>{number=(number+k).slice(0,24);out.textContent=number;signal('dial','Dial pad · On this device.',{key:k})}
      return [p('Offline dial pad. Calls are unavailable.'),out,
        phoneKeys(press),row(button('Backspace',()=>{number=number.slice(0,-1);press('')}),button('Clear',()=>{number='';press('')}))]
    }
    if(key==='clock')return [clockFace(new Date()),p(new Date().toLocaleDateString(undefined,{weekday:'long',year:'numeric',month:
'long',day:'numeric'}),'center'),p('Device time','quiet center')]
    if(key==='sleep'||key==='inbox')return rest.show(key)
    if(key==='text'){
      const snapshot=engine.text()
      return [p('Current glyph buffer · selectable text'),el('pre',{id:'plainArt'},snapshot),fileButton('Export text',()=>download('genie.txt',snapshot))]
    }
    const liveCoord=!!api.coordinator?.isLive?.()
    return [
      h('Try a sentence'),p('Type a phrase below. Watch the letters gather and return. Tap the Genie to interrupt.'),
      h('Local commands'),p('Hold or press F2 for the menu. Type the name of a place or select one here. Typed Harmonia commands: stop, why, too much, not now, manual mode, auto mode, show me how, undo. Escape returns home.'),
      row(...Object.keys(names).filter(k=>!['help','sleep','inbox','text'].includes(k)).map(k=>link(k))),
      h(liveCoord?'HIVE Coordinator (live loopback)':'Mock coordinator'),
      p(liveCoord?'Connected to the local loopback HIVE Coordinator + HIVE SQLite Store + DBOS runtime with zero external egress. You can still replay sample recordings below.':'Recorded events from a mock coordinator drive the Genie the way HIVE events will. HIVE is not connected: nothing here is a real result.','quiet'),
      choice('Recording',recording,recordings.map(r=>[r.id,r.label]),v=>{recording=v}),
      row(button('Play mock events',()=>mockPlay(recording)),button('Stop mock events',mockStop)),
      h('What is connected'),p(liveCoord?'Local HIVE Coordinator is active on loopback with real DBOS photo batches, Harmonia Membrane provenance, Forge tiles, and all 6 touch boards.':'The editor, appearance tools and local packs work here. HIVE generated the sample reports from fixed test files without a model. Live AI, calls and message delivery are off.'),
      p('Type “compare”, “history”, “code” or “game” for a glyph illustration. No program will be executed.','quiet')]
  }
  return {show,get name(){return avatar},get step(){return step}}
}

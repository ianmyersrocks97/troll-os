// Charter: 1A-5B, M1-M7, HV4-05, HV4-09 (HANDSFREE_LEVEL = H3).
// Surface router for all Genesis places, 6 Forge workspaces (map, forge, skills, resources, workorders, controls),
// Harmonia Membrane/Provenance controls, Focus 4 Voice & Audio Studio panels, and Local Control.
import {fileButton,$,el,p,h,row,line,choice,button,input,say,store,restored,upload,uploadFolder,download,simpleClock} from './controls.mjs'
import {themes,makeLook,readLook,moods,materials,ramps} from './world.mjs'
import {createMap,forgeRolesSection} from './pantheon.mjs'
import {FORGE_WORKSPACES} from './role-registry.mjs'
import {loadShape} from './words.mjs'
import {editor} from './work.mjs'
import {createProgressPanel} from './play-progress.mjs'
import {create2048} from './play-2048.mjs'
import {createGames} from './play-games.mjs'
import {createSort} from './play-sort.mjs'
import {phoneKeys,clockFace} from './instruments.mjs'
import {materialPanel} from './material-controls.mjs'
import {tierPanel} from './tiers.mjs'
import {createForgeStudio} from './forge-studio.mjs'
import {createPacks} from './pack-track.mjs'
import {createRest} from './rest.mjs'
import {createVoicePanel} from './voice-panel.mjs'
import {createAudioPanel} from './audio-panel.mjs'
import {createStoryPanel,createLearningPanel,createStudio3DPanel} from './focus5-panels.mjs'
import {createProfilesPanel,createCoversPanel,createPlanningPanel} from './stage6-panels.mjs'
import {createInspectPanel,createHoldingPanel,createModelSeatsPanel} from './focus9-panels.mjs'
import {createOnboardingPanel,createNeedsYouSensorsPanel,createProjectionPanel} from './focus10-panels.mjs'
import {createCoveragePanel,createReforgePanel,createMeshPanel} from './focus11-panels.mjs'
import {createFoundryPanel,createPublishPanel,createSideTaskPanel} from './focus12-panels.mjs'
import {createFilesPanel,createOfficePanel,createCommsPanel,createUtilsPanel} from './focus13-panels.mjs'
import {createPhotoV2Panel,createVideoNlePanel,createMediaGenPanel} from './focus15-panels.mjs'
import {createGameForgePanel,createPipeline3DPanel} from './focus16-panels.mjs'
import {createMotionPanel,createAvatarPanel,createTeachPanel} from './focus17-panels.mjs'
import {createHarnessPanel} from './harness-panel.mjs'
import {createGlyphAvatar} from './glyph-avatar.mjs'
import {createProfessionPanel} from './professions.mjs'
import {createOpsPanel} from './ops-panels.mjs'
import {createCirclesPanel} from './circles.mjs'
import {createHearthPanel} from './hearth-panels.mjs'
import {createScoutPanel,createSelfTunePanel,createWorkMapPanel} from './show-it-panels.mjs'
import {names,pageTitle} from './genie/pages.mjs'

const keyOf=s=>s[0].toUpperCase()+s.slice(1)
export {pageTitle}
export const DEV_ONLY_PLACES=new Set(['inspect','holding','models','projection','coverage','reforge','mesh','foundry','publish','sidetask','harness','tiers','covers','onboarding','photo2','nle','mediagen','gameforge','pipeline3d','motionstudio','avatarstudio','teachstudio','professions','story','learning','studio3d'])
export const ALWAYS_VISIBLE_PLACES=new Set(['create','circles','photo','voice','audio','files','office','comms','utils','planning','docs','memory','work','2048','games','sort','profiles','sensors','controls','control','ops','hearth','scout','selftune','workmap','inbox','sleep','setup','help'])
const RESOURCE_PROFILES=[['desk','Desk (Work)'],['create','Create'],['play','Play']]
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
  const work=editor(api.coordinator)
  const studio=createForgeStudio(api)
  const rest=createRest({navigate,appendToWork:work.appendRest})
  const voicePanel=createVoicePanel(api)
  const audioPanel=createAudioPanel(api)
  const storyPanel=createStoryPanel(api)
  const learningPanel=createLearningPanel(api)
  const studio3DPanel=createStudio3DPanel(api)
  const profilesPanel=createProfilesPanel(api)
  const progressPanel=createProgressPanel(api)
  const game2048=create2048(api),games=createGames(api),pictureSort=createSort(api)
  api.profilesSeen=id=>progressPanel.seen(id)
  const coversPanel=createCoversPanel(api)
  const planningPanel=createPlanningPanel(api)
  const inspectPanel=createInspectPanel(api)
  const holdingPanel=createHoldingPanel(api)
  const modelSeatsPanel=createModelSeatsPanel(api)
  const onboardingPanel=createOnboardingPanel(api)
  const needsYouSensorsPanel=createNeedsYouSensorsPanel(api)
  const projectionPanel=createProjectionPanel(api)
  const coveragePanel=createCoveragePanel(api)
  const reforgePanel=createReforgePanel(api)
  const meshPanel=createMeshPanel(api)
  const foundryPanel=createFoundryPanel(api)
  const publishPanel=createPublishPanel(api)
  const sideTaskPanel=createSideTaskPanel(api)
  const filesPanel=createFilesPanel(api)
  const officePanel=createOfficePanel(api)
  const commsPanel=createCommsPanel(api)
  const utilsPanel=createUtilsPanel(api)
  const photoV2Panel=createPhotoV2Panel(api)
  const videoNlePanel=createVideoNlePanel(api)
  const mediaGenPanel=createMediaGenPanel(api)
  const gameForgePanel=createGameForgePanel(api)
  const pipeline3DPanel=createPipeline3DPanel(api)
  const harnessPanel=createHarnessPanel(api)
  // Focus 17: one panel per place; dispose() when show() leaves it, reset() after a profile or guest change.
  const privatePanels={circles:createCirclesPanel(api),motionstudio:createMotionPanel(api),avatarstudio:createAvatarPanel({...api,avatar:{createGlyphAvatar}}),teachstudio:createTeachPanel(api),professions:createProfessionPanel(api),ops:createOpsPanel(api),hearth:createHearthPanel(api),scout:createScoutPanel(api),selftune:createSelfTunePanel(api),workmap:createWorkMapPanel(api)}
  let privateShown=null
  let resetControls=null
  const resetPrivate = reason => {resetControls?.();games.rest();audioPanel.reset();Object.values(privatePanels).forEach(p=>p.reset(reason))}
  api.coordinator?.onProfileChange?.(resetPrivate)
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
    const pref=(k,v)=>{state[k]=v;refresh();store('access',{motion:state.motion,contrast:state.contrast,size:state.size,calm:state.calm,devMode:!!state.devMode})}
    const switchProfile=pName=>{
      if(!api.coordinator?.isLive?.()){
        say('Offline mode: resource profiles need the local HIVE Coordinator.')
        return
      }
      api.coordinator.switchCompProfile(pName).then(res=>{
        say('Resource profile set to '+(res?.profile||pName)+'.')
      }).catch(err=>{
        say('Profile switch refused: '+(err?.message||String(err)))
      })
    }
    const coreLinks=[...[...ALWAYS_VISIBLE_PLACES].filter(k=>k!=='ops'&&Object.hasOwn(names,k)).map(k=>link(k)),link('ops')]
    const devLinks=state.devMode?[link('inspect'),link('holding'),link('models'),link('projection'),link('coverage'),link('reforge'),link('mesh'),link('foundry'),link('publish'),link('sidetask'),link('harness'),link('tiers'),link('covers'),link('onboarding'),link('photo2'),link('nle'),link('mediagen'),link('gameforge'),link('pipeline3d'),link('motionstudio'),link('avatarstudio'),link('teachstudio'),link('professions'),link('story'),link('learning'),link('studio3d')]:[]
    return [
      h('Reading'),
      choice('Motion',state.motion,[['auto','Use system'],['full','Full'],['reduce','Reduced']],v=>pref('motion',v)),
      check('High contrast',state.contrast,v=>pref('contrast',v)),
      choice('Text size',String(state.size),[['1','Standard'],['1.15','Large'],['1.3','Largest']],v=>pref('size',+v)),
      check('Calm mode (0 idle redraw)',state.calm,v=>pref('calm',v)),
      check('Developer Mode (show inspector panels)',!!state.devMode,v=>{pref('devMode',v);re()}),
      ...api.hold.accessControls(),
      h('Resource profile'),
      row(...RESOURCE_PROFILES.map(([id,label])=>button(label,()=>switchProfile(id)))),
      h('Appearance'),row(link('hold'),link('forge'),link('map'),link('packs'),link('text')),
      h('On this device'),row(...coreLinks),
      ...(state.devMode?[h('Developer & Inspector'),row(...devLinks)]:[]),
      p('No external accounts, background scans or persistent voice uploads. Voice stays local & opt-in; only files you open are read.','quiet'),
      el('details',{},el('summary',{},'Local storage and permissions'),
        rest.settings(),
        p('Preferences, a saved draft and local packs stay in this browser. File selection grants a single read. Trollie cannot reopen a source file by itself.'),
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
      p('Press Trollie, drag and release. Stretch with two fingers or hold Shift while dragging.','quiet'),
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
          const st=t.run?.state||t.state||t.mode
          const rEl=el('div',{className:'hold-frame'},
            el('strong',{},t.goal+' ('+t.id+')'),
            p('Mode: '+t.mode+' · Role: '+t.role_id+' · Outputs: '+(t.outputs?.length||0)+' · State: '+st,'quiet'))
          if(t.kind==='intent')rEl.append(p(t.message||st,'quiet'),api.genieRunner.taskActions(t))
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
    let offlineSwitch=false
    const calmBtn=button('Calm mode: '+(state.calm?'On':'Off'),()=>{
      state.calm=!state.calm
      refresh()
      store('access',{motion:state.motion,contrast:state.contrast,size:state.size,calm:state.calm})
      calmBtn.textContent='Calm mode: '+(state.calm?'On':'Off')
      say(state.calm?'Calm mode on · zero idle redraw while idle.':'Calm mode off.')
    });calmBtn.id='hgCalmMode'
    const offlineBtn=button('Offline Switch: Off',async()=>{
      if(!live)return say('Offline Switch requires the loopback Coordinator.')
      try{
        const res=await coord.setOfflineSwitch(!offlineSwitch)
        offlineSwitch=res.offline_switch!==undefined?!!res.offline_switch:!offlineSwitch
      }catch(e){say(e.message);return}
      offlineBtn.textContent='Offline Switch: '+(offlineSwitch?'On':'Off')
      say(offlineSwitch?'Offline Switch on · no remote routes attempted.':'Offline Switch off.')
    });offlineBtn.id='hgOfflineSwitch'
    const exitPhrase='export my data'
    let review=null,loadNumber=0
    const exitOut=el('div',{id:'hgExitOut','aria-live':'polite'})
    const exitInput=el('input',{placeholder:'Type “export my data” to confirm','aria-label':'Graceful exit confirmation',maxLength:80})
    const exitBtn=button('Graceful Exit Export (T2)',async()=>{
      if(!live)return say('Graceful Exit requires the loopback Coordinator.')
      const reviewed=review,phrase=exitInput.value.trim()
      if(!reviewed||phrase.toLowerCase()!==exitPhrase)return say('Review the export and type the confirmation phrase.')
      try{
        exitInput.value='';exitBtn.disabled=true
        const res=await coord.gracefulExitExport({confirm_t2:true,readback_phrase:phrase,...reviewed,data_class:'P0',reason:'user_graceful_exit'})
        if(review!==reviewed)return
        exitOut.replaceChildren(p('Graceful Exit exported · '+(res&&(res.dest||res.manifest||res.download)||'done'),'quiet'))
        say('Graceful Exit exported.')
      }catch(e){if(review===reviewed){exitOut.replaceChildren(p(e.message));say(e.message)}}
    },'primary');exitBtn.id='hgGracefulExit';exitBtn.disabled=true
    exitInput.oninput=()=>{exitBtn.disabled=!review||exitInput.value.trim().toLowerCase()!==exitPhrase}
    const guild=[{display_name:'The Sentinel'},{display_name:'The Steward'},{display_name:'The Wayfinder'},{display_name:'The Guildmaster'},{display_name:'The Apothecary'},{display_name:'The Chronicler'}]
    const rankLabel=n=>n<2?'Initiate':n<3?'Apprentice':n<4?'Journeyman':'Master'
    const rankBox=p('Rank: '+rankLabel(state.step||0),'')
    rankBox.id='hgRank'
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
    const forgetReview=()=>{
      review=null;activeIntentId=null
      for(const field of [exitInput,intentInput,doneInput]){field.value='';field.disabled=true}
      exitOut.replaceChildren()
      intentStatus.textContent='No active intent anchor.'
      pinBtn.disabled=closeIntentBtn.disabled=exitBtn.disabled=true
    }
    const refreshControls=async()=>{
      if(!live)return
      const load=++loadNumber
      try{
        const snap=await coord.snapshot()
        if(load!==loadNumber)return
        const bio=snap.biological_state||{}
        manualLock=!!bio.manual_lock
        manualBtn.textContent='Manual mode: '+(manualLock?'On':'Off')
        const latched=!!snap.control_state?.stop_latched
        bioBox.textContent='Mode: '+(bio.mode||'normal')+' · Solar: '+(bio.solar_phase||'day')+' · Cycle minute: '+(bio.cycle_minute??0)+' · Manual lock: '+(manualLock?'on':'off')+(latched?' · Stop: latched':'')
        if(snap.control_state?.offline_switch!==undefined){
          offlineSwitch=!!snap.control_state.offline_switch
          offlineBtn.textContent='Offline Switch: '+(offlineSwitch?'On':'Off')
        }
        const {profile_generation,stop_generation}=snap
        if(latched||!Number.isSafeInteger(profile_generation)||!Number.isSafeInteger(stop_generation)){
          forgetReview()
          return
        }
        if(review?.profile_generation!==profile_generation||review.stop_generation!==stop_generation){
          forgetReview()
          review={profile_generation,stop_generation}
        }
        for(const field of [exitInput,intentInput,doneInput])field.disabled=false
        pinBtn.disabled=false
        exitInput.oninput()
        if(snap.active_intent){
          activeIntentId=snap.active_intent.id
          intentStatus.textContent='Pinned intent #'+activeIntentId+': '+snap.active_intent.intent+(snap.active_intent.done_when?' · Done when: '+snap.active_intent.done_when:'')
        }else{
          activeIntentId=null
          intentStatus.textContent='No active intent anchor.'
        }
        closeIntentBtn.disabled=activeIntentId==null
        try{
          const r=await coord.getRank()
          if(load===loadNumber&&typeof r?.rank==='string')rankBox.textContent='Rank: '+r.rank
        }catch{}
      }catch{if(load===loadNumber)forgetReview()}
    }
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
      if(api.stopLocal)api.stopLocal({expectAck:live,offline:!live})
      else {api.onStopState?.(true,{kind:'local_stop',expectAck:live,offline:!live});resetPrivate('stop');api.hold?.rest?.('stop')}
      if(live){
        try{
          const r=await coord.stopNow()
          const stopGen=typeof r?.stop_generation==='number'&&Number.isFinite(r.stop_generation)?r.stop_generation:(typeof r?.control_state?.stop_generation==='number'&&Number.isFinite(r.control_state.stop_generation)?r.control_state.stop_generation:null)
          const coreId=typeof r?.core_id==='string'&&r.core_id?r.core_id:(typeof r?.control_state?.core_id==='string'&&r.control_state.core_id?r.control_state.core_id:null)
          api.onStopState?.(true,{kind:'local_stop_ack',gen:stopGen,coreId})
          signal('rest','Stopped immediately.')
          say('Stopped immediately. Paused tasks: '+(r.paused_tasks?.length||0)+'.')
        }catch(e){
          const p=e?.payload
          const stopGen=typeof p?.stop_generation==='number'&&Number.isFinite(p.stop_generation)?p.stop_generation:(typeof p?.control_state?.stop_generation==='number'&&Number.isFinite(p.control_state.stop_generation)?p.control_state.stop_generation:null)
          const coreId=typeof p?.core_id==='string'&&p.core_id?p.core_id:(typeof p?.control_state?.core_id==='string'&&p.control_state.core_id?p.control_state.core_id:null)
          api.onStopState?.(true,stopGen!==null?{kind:'local_stop_ack',gen:stopGen,coreId}:{kind:'local_stop_failed'})
          signal('rest','Stopped locally.')
          say('Stopped locally. '+e.message)
        }
      }else{
        signal('rest','Stopped immediately.')
        say('Active gestures stopped.')
      }
    },'primary')
    stopBtn.id='harmoniaStop'
    const clearStopBtn=button('Clear stop',async()=>{
      api.hold?.rest?.('clear')
      if(!live)return say('Clear stop requires the loopback Coordinator.')
      const reqEpoch=api.getStopEpoch?.()??null
      try{
        const res=await coord.clearStop()
        const latched=typeof res?.control_state?.stop_latched==='boolean'
          ?res.control_state.stop_latched
          :(typeof res?.stop_latched==='boolean'?res.stop_latched:null)
        const stopGen=typeof res?.stop_generation==='number'&&Number.isFinite(res.stop_generation)
          ?res.stop_generation
          :(typeof res?.control_state?.stop_generation==='number'&&Number.isFinite(res.control_state.stop_generation)?res.control_state.stop_generation:null)
        const coreId=typeof res?.core_id==='string'&&res.core_id
          ?res.core_id
          :(typeof res?.control_state?.core_id==='string'&&res.control_state.core_id?res.control_state.core_id:null)
        const applied=latched!==null?api.onStopState?.(latched,reqEpoch?{...reqEpoch,gen:stopGen,coreId}:{kind:'clear',ev:0,clear:0,gen:stopGen,coreId}):false
        refreshControls()
        say(applied&&latched===false?'Stop latch cleared; local writes resumed.':'Stop state refreshed.')
      }catch(e){say(e.message)}
    });clearStopBtn.id='hgClearStop'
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
      const reviewed=review
      if(!live||!reviewed)return say('Select a local profile to pin an intent.')
      try{
        const res=await coord.harmoniaIntent(intentInput.value,doneInput.value,reviewed)
        if(review!==reviewed)return
        activeIntentId=res.intent?.id??null
        refreshControls()
        say('Intent pinned.')
      }catch(e){if(review===reviewed)say(e.message)}
    });pinBtn.id='harmoniaPinIntent'
    const closeIntentBtn=button('Complete intent',async()=>{
      const reviewed=review
      if(!live||!reviewed||activeIntentId==null)return say('No active intent to close.')
      try{
        await coord.harmoniaCloseIntent(activeIntentId,'done',reviewed)
        if(review!==reviewed)return
        activeIntentId=null
        refreshControls()
        say('Intent closed.')
      }catch(e){if(review===reviewed)say(e.message)}
    });closeIntentBtn.id='harmoniaCloseIntent'
    resetControls=()=>{++loadNumber;forgetReview();whyList.replaceChildren()}
    forgetReview()
    if(live)refreshControls()
    return [
      h('Forge workspaces'),
      row(...FORGE_WORKSPACES.map(k=>link(k))),
      h('Harmonia Membrane & Provenance (M1–M7, 1A, 5A, 5B)'),
      bioBox,
      row(stopBtn,clearStopBtn,whyBtn,tooMuchBtn,notNowBtn,flushBtn,manualBtn),
      whyList,
      h('Intent anchor (M2 / §3.5)'),
      intentStatus,
      el('label',{className:'line'},'Intent',intentInput),
      el('label',{className:'line'},'Done when',doneInput),
      row(pinBtn,closeIntentBtn),
      h('System controls'),
      row(calmBtn,offlineBtn,exitBtn),
      p('Graceful Exit creates an unencrypted backup of all local profiles, memories, tasks and notes. Anyone with the folder can read it. An adult profile is required. Profile selection does not verify identity.'),
      el('label',{className:'line'},'Graceful exit confirmation',exitInput),
      exitOut,
      h('Guild Role Pack + Rank (label only · no counters or streaks)'),
      p('Forge: '+(api.roleRegistry?.list?.().map(r=>r.display_name).join(', ')||'—')+' · Guild: '+guild.map(g=>g.display_name).join(', ')),
      rankBox,
      h('Data & task revocation'),
      row(link('voice'),link('audio'),link('control'),link('settings')),
    ]
  }
  function docsView(api){
    const coord=api.coordinator
    const live=!!coord?.isLive?.()
    let lastWorkspaceId=null
    let lastClaims=[]
    const before=el('textarea',{placeholder:'Paste document A / original','aria-label':'Document A',rows:6})
    const after=el('textarea',{placeholder:'Paste document B / revised','aria-label':'Document B',rows:6})
    const out=el('div',{id:'docsOut','aria-live':'polite'})
    const compareBtn=button('Compare documents',async()=>{
      if(!live){out.replaceChildren(p('Document compare requires the loopback Coordinator.','quiet'));return}
      out.replaceChildren(p('Comparing…','quiet'))
      try{
        const res=await coord.compareDocs({before:before.value,after:after.value})
        lastWorkspaceId=res.workspace_id||null
        lastClaims=Array.isArray(res?.claims)?res.claims:[]
        out.replaceChildren(
          p('Compared ('+lastClaims.length+' claims)'+(lastWorkspaceId?' · ws '+lastWorkspaceId:''),'quiet'),
          ...lastClaims.slice(0,6).map(c=>el('div',{className:'hold-frame'},el('strong',{},c.id+' · '+c.kind),p(c.quote||'','quiet'))))
      }catch(e){out.replaceChildren(p(e.message))}
    })
    const dateInput=el('input',{placeholder:'Original quote','aria-label':'Original quote',maxLength:200})
    const dateCorrection=el('input',{placeholder:'Corrected date','aria-label':'Corrected date',maxLength:40})
    const dateOut=el('div',{id:'docsDateOut'})
    const dateBtn=button('Correct date inline',async()=>{
      const origQuote=dateInput.value||lastClaims[0]?.quote||'〈no original quote〉'
      let shownQuote=origQuote
      let shownFact=dateCorrection.value||'〈none〉'
      let note='Original quote and citation stay visible above the correction.'
      if(live&&lastWorkspaceId&&lastClaims.length&&dateCorrection.value.trim()){
        try{
          const targetClaim=lastClaims.find(c=>c.date_changed)||lastClaims[0]
          const res=await coord.editDocClaim({workspace_id:lastWorkspaceId,action:'correct_date',claim_id:targetClaim.id,new_date:dateCorrection.value.trim()})
          const item=res?.state?.items?.find(i=>i.id===targetClaim.id)
          if(item){
            shownQuote=item.quote||origQuote
            shownFact=item.fact||shownFact
          }
        }catch(e){note='Local overlay ('+e.message+'). Original quote stays visible.'}
      }
      dateOut.replaceChildren(
        el('blockquote',{},shownQuote),
        el('p',{},'Corrected: '+shownFact),
        p(note,'quiet'))
    })
    const checklistInput=el('textarea',{placeholder:'Text to turn into a checklist','aria-label':'Checklist source',rows:4})
    const checklistOut=el('div',{id:'docsChecklistOut'})
    const checklistBtn=button('Derive checklist',async()=>{
      if(!live){checklistOut.replaceChildren(p('Checklist derive requires the loopback Coordinator.','quiet'));return}
      try{
        const res=await coord.deriveChecklist({workspace_id:lastWorkspaceId,text:checklistInput.value})
        const items=Array.isArray(res?.items)?res.items:[]
        checklistOut.replaceChildren(
          p('Checklist derived ('+items.length+' items)','quiet'),
          ...items.slice(0,8).map(it=>el('div',{className:'hold-frame'},el('strong',{},it.id||'item'),p(it.task||it.fact||JSON.stringify(it),'quiet'))))
      }catch(e){checklistOut.replaceChildren(p(e.message))}
    })
    const deckOut=el('div',{id:'docsDeckOut','aria-label':'Deck preview',style:'max-height:260px;overflow:auto;border:1px solid var(--border,#444);padding:8px'})
    const deckBtn=button('Preview 5-slide offline deck',async()=>{
      if(!live){deckOut.replaceChildren(p('Deck build requires the loopback Coordinator.','quiet'));return}
      try{
        const res=await coord.buildDeck({workspace_id:lastWorkspaceId,slides:5})
        deckOut.replaceChildren(renderDeck(res))
      }catch(e){deckOut.replaceChildren(p(e.message))}
    })
    function renderDeck(res){
      const slides=Array.isArray(res?.slides)?res.slides:[res]
      return el('div',{className:'deck'},...slides.map((s,i)=>{
        const title=typeof s==='object'&&s?.heading?'Slide '+(s.index||i+1)+': '+s.heading:'Slide '+(i+1)
        const body=typeof s==='string'?s:(Array.isArray(s?.lines)?s.lines.join('\n'):JSON.stringify(s))
        return el('div',{className:'deck-slide'},el('strong',{},title),el('pre',{className:'quiet',style:'white-space:pre-wrap;margin:4px 0'},body))
      }))
    }
    return [
      h('Notes & Docs'),
      p('Compare documents, correct a date inline, derive a checklist, or preview a 5-slide offline deck.','quiet'),
      h('Compare'),before,after,row(compareBtn),out,
      h('Correct a date (original quote + citation stay visible)'),row(dateInput,dateCorrection,dateBtn),dateOut,
      h('Derive checklist'),checklistInput,row(checklistBtn),checklistOut,
      h('Offline deck (finite preview)'),row(deckBtn),deckOut,
      row(link('controls'),link('memory')),
    ]
  }
  function memoryView(api){
    const coord=api.coordinator
    const live=!!coord?.isLive?.()
    const projectInput=el('input',{value:'default',placeholder:'Project id','aria-label':'Project',maxLength:80})
    const keyInput=el('input',{placeholder:'Memory key','aria-label':'Memory key',maxLength:200})
    let selectedClass='P0'
    const dataClass=choice('Data class',selectedClass,[['P0','P0'],['P1','P1'],['P2','P2']],v=>{selectedClass=v})
    const bodyInput=el('textarea',{placeholder:'Memory content','aria-label':'Memory content',rows:4})
    const saveOut=el('div',{id:'memSaveOut','aria-live':'polite'})
    const saveBtn=button('Save memory',async()=>{
      if(!live){saveOut.replaceChildren(p('Memory save requires the loopback Coordinator.','quiet'));return}
      try{
        const res=await coord.rememberMemory({key:keyInput.value,project_id:projectInput.value||'default',data_class:selectedClass,content:bodyInput.value})
        saveOut.replaceChildren(p('Memory saved · commit '+(res&&res.commit_id),'quiet'))
      }catch(e){saveOut.replaceChildren(p(e.message))}
    })
    const searchInput=el('input',{placeholder:'Semantic + FTS search','aria-label':'Memory search',maxLength:200})
    const searchOut=el('div',{id:'memSearchOut'})
    const searchBtn=button('Search memory',async()=>{
      if(!live){searchOut.replaceChildren(p('Memory search requires the loopback Coordinator.','quiet'));return}
      try{
        const res=await coord.searchMemory(searchInput.value,projectInput.value||'default',10)
        const hits=Array.isArray(res?.hits)?res.hits:[]
        searchOut.replaceChildren(...(hits.length?hits.map(h=>el('div',{className:'hold-frame'},el('strong',{},h.key||h.id),p(h.text??JSON.stringify(h),'quiet'))):[p('Zero hits. Nothing matches.','quiet')]))
      }catch(e){searchOut.replaceChildren(p(e.message))}
    })
    const forgetKey=el('input',{placeholder:'Key to forget','aria-label':'Forget key',maxLength:200})
    const forgetReason=el('input',{value:'user_forget',placeholder:'Reason','aria-label':'Forget reason',maxLength:120})
    const forgetOut=el('div',{id:'memForgetOut','aria-live':'polite'})
    const forgetBtn=button('Forget memory',async()=>{
      if(!live){forgetOut.replaceChildren(p('Forget requires the loopback Coordinator.','quiet'));return}
      try{
        const res=await coord.forgetMemory(forgetKey.value,projectInput.value||'default',forgetReason.value||'user_forget')
        forgetOut.replaceChildren(p('Forget processed · '+(res&&res.hits===0?'zero hits confirmed':JSON.stringify(res).slice(0,200)),'quiet'))
      }catch(e){forgetOut.replaceChildren(p(e.message))}
    })
    const rollbackInput=el('input',{placeholder:'Commit id','aria-label':'Rollback commit',maxLength:200})
    const rollbackOut=el('div',{id:'memRollbackOut','aria-live':'polite'})
    const rollbackBtn=button('Rollback to commit',async()=>{
      if(!live){rollbackOut.replaceChildren(p('Rollback requires the loopback Coordinator.','quiet'));return}
      try{
        const res=await coord.rollbackMemory(rollbackInput.value,'rollback')
        rollbackOut.replaceChildren(p('Rolled back · '+JSON.stringify(res).slice(0,300),'quiet'))
      }catch(e){rollbackOut.replaceChildren(p(e.message))}
    })
    return [
      h('Memory'),
      p('Save a memory with a data class, search semantically + by text, forget with zero-hit confirmation, or rollback to a commit.','quiet'),
      el('label',{className:'line'},'Project',projectInput),
      h('Save'),row(keyInput,dataClass),bodyInput,row(saveBtn),saveOut,
      h('Search'),row(searchInput),row(searchBtn),searchOut,
      h('Forget'),row(forgetKey,forgetReason),row(forgetBtn),forgetOut,
      h('Rollback'),row(rollbackInput),row(rollbackBtn),rollbackOut,
      row(link('controls'),link('docs')),
    ]
  }
  function leave(){
    resetControls?.()
    resetControls=null
    games.rest()
    if(privateShown){privatePanels[privateShown].dispose();privateShown=null}
  }
  function show(key){
    if(privateShown!==key)leave()
    if(key==='create')return api.genieRunner.panel()
    if(Object.hasOwn(privatePanels,key)){privateShown=key;return privatePanels[key].panel()}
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
    if(key==='docs')return docsView(api)
    if(key==='memory')return memoryView(api)
    if(key==='voice')return voicePanel.panel()
    if(key==='audio')return audioPanel.panel()
    if(key==='story')return storyPanel.panel()
    if(key==='learning')return learningPanel.panel()
    if(key==='studio3d')return studio3DPanel.panel()
    if(key==='profiles')return [...profilesPanel.panel(),...progressPanel.panel()]
    if(key==='2048')return game2048.panel()
    if(key==='games')return games.panel()
    if(key==='sort')return pictureSort.panel()
    if(key==='covers')return coversPanel.panel()
    if(key==='planning')return planningPanel.panel()
    if(key==='inspect')return inspectPanel.panel()
    if(key==='holding')return holdingPanel.panel()
    if(key==='models')return modelSeatsPanel.panel()
    if(key==='onboarding')return onboardingPanel.panel()
    if(key==='sensors')return needsYouSensorsPanel.panel()
    if(key==='projection')return projectionPanel.panel()
    if(key==='coverage')return coveragePanel.panel()
    if(key==='reforge')return reforgePanel.panel()
    if(key==='mesh')return meshPanel.panel()
    if(key==='foundry')return foundryPanel.panel()
    if(key==='publish')return publishPanel.panel()
    if(key==='sidetask')return sideTaskPanel.panel()
    if(key==='files')return filesPanel.panel()
    if(key==='office')return officePanel.panel()
    if(key==='comms')return commsPanel.panel()
    if(key==='utils')return utilsPanel.panel()
    if(key==='photo2')return photoV2Panel.panel()
    if(key==='nle')return videoNlePanel.panel()
    if(key==='mediagen')return mediaGenPanel.panel()
    if(key==='gameforge')return gameForgePanel.panel()
    if(key==='pipeline3d')return pipeline3DPanel.panel()
    if(key==='harness')return harnessPanel.panel()
    const liveCoord=!!api.coordinator?.isLive?.()
    return [
      h('Try a sentence'),p('Type a phrase below. Watch the letters gather and return. Tap Trollie to interrupt.'),
      h('Local commands'),p('Hold or press F2 for the menu. Type the name of a place or select one here. Typed Harmonia commands: stop, why, too much, not now, manual mode, auto mode, show me how, undo. Escape returns home.'),
      row(...Object.keys(names).filter(k=>!['help','sleep','inbox','text'].includes(k)).map(k=>link(k))),
      h(liveCoord?'HIVE Coordinator (live loopback)':'Mock coordinator'),
      p(liveCoord?'Connected to the local loopback HIVE Coordinator + HIVE SQLite Store + DBOS runtime with zero external egress. You can still replay sample recordings below.':'Recorded events from a mock coordinator drive Trollie the way HIVE events will. HIVE is not connected: nothing here is a real result.','quiet'),
      choice('Recording',recording,recordings.map(r=>[r.id,r.label]),v=>{recording=v}),
      row(button('Play mock events',()=>mockPlay(recording)),button('Stop mock events',mockStop)),
      h('What is connected'),p(liveCoord?'Local HIVE Coordinator is active on loopback with real DBOS photo batches, Harmonia Membrane provenance, Forge tiles, and all 6 touch boards.':'The editor, appearance tools and local packs work here. HIVE generated the sample reports from fixed test files without a model. Live AI, calls and message delivery are off.'),
      p('Type “compare”, “history”, “code” or “game” for a glyph illustration. No program will be executed.','quiet')]
  }
  return {show,leave,rest:games.rest,resetPrivate,get name(){return avatar},get step(){return step},voicePanel}
}
